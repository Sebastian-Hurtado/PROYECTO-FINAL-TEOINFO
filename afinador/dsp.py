from dataclasses import dataclass
from functools import lru_cache
import io
import math
import struct
import warnings

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly


WINDOWS = (8192, 32768)
LIVE_WINDOW = WINDOWS[0]
EXPERIMENT_RATE = 44100
RECORD_SECONDS = 3
SEARCH_MIN_HZ = 100
SEARCH_MAX_HZ = 1200
QUIET_RMS = 0.001
SPECTRUM_MAX_HZ = 4000
NOTE_NAMES = ("Do", "Do♯", "Re", "Re♯", "Mi", "Fa", "Fa♯", "Sol", "Sol♯", "La", "La♯", "Si")


class InputError(ValueError):
    """El usuario puede corregir el dato antes de volver a enviarlo."""


@dataclass(frozen=True)
class Audio:
    samples: np.ndarray
    rate: int


def note_name(midi: int) -> str:
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


def note_frequency(midi: int) -> float:
    return 440 * 2 ** ((midi - 69) / 12)


def cents_between(measured: float, reference: float) -> float:
    return 1200 * math.log2(measured / reference)


def pitch(frequency: float) -> dict:
    midi = math.floor(69 + 12 * math.log2(frequency / 440) + 0.5)
    nominal = note_frequency(midi)
    return {
        "frequency_hz": frequency,
        "note": note_name(midi),
        "note_name": NOTE_NAMES[midi % 12],
        "octave": midi // 12 - 1,
        "midi": midi,
        "nominal_hz": nominal,
        "cents": cents_between(frequency, nominal),
    }


def read_wav(data: bytes) -> Audio:
    try:
        with warnings.catch_warnings(action="ignore", category=wavfile.WavFileWarning):
            rate, samples = wavfile.read(io.BytesIO(data))
    except (ValueError, EOFError, OSError, NotImplementedError, OverflowError, struct.error) as exc:
        raise InputError("No se pudo leer el audio. Selecciona un WAV PCM o de punto flotante válido.") from exc

    if not samples.size or samples.ndim not in (1, 2) or not 1000 <= rate <= 384000:
        raise InputError("El WAV no contiene muestras utilizables o tiene una tasa de muestreo inválida.")

    kind = samples.dtype.kind
    values = samples.astype(np.float32)
    if kind == "u":
        half_scale = float(2 ** (8 * samples.itemsize - 1))
        values = (values - half_scale) / half_scale
    elif kind == "i":
        values /= float(2 ** (8 * samples.itemsize - 1))
    if not np.all(np.isfinite(values)):
        raise InputError("El WAV contiene valores de audio no válidos.")
    np.clip(values, -1, 1, out=values)
    if values.ndim == 2:
        values = np.mean(values, axis=1)
    return Audio(values, int(rate))


def write_wav(audio: Audio) -> bytes:
    pcm = np.rint(audio.samples * 32768).clip(-32768, 32767).astype("<i2")
    buffer = io.BytesIO()
    wavfile.write(buffer, audio.rate, pcm)
    return buffer.getvalue()


def center_limits(sample_count: int) -> tuple[int, int]:
    half = next((size // 2 for size in reversed(WINDOWS) if size <= sample_count), 0)
    return half, sample_count - half


def check_center(audio: Audio, center: int | None) -> int:
    count = len(audio.samples)
    if center is None:
        return count // 2
    if not 0 <= center <= count:
        raise InputError("El centro debe estar dentro de la grabación.")
    return center


def segment(audio: Audio, center: int, size: int) -> Audio:
    start = center - size // 2
    stop = start + size
    if start < 0 or stop > len(audio.samples):
        raise InputError(f"No caben {size} muestras alrededor de ese centro.")
    return Audio(audio.samples[start:stop], audio.rate)


def experiment_wav(data: bytes, center: int | None) -> tuple[bytes, Audio, int]:
    audio = read_wav(data)
    center = check_center(audio, center)
    length = RECORD_SECONDS * audio.rate
    if len(audio.samples) < length:
        raise InputError("Para guardar una toma se requieren al menos tres segundos de audio.")

    start = max(0, min(center - length // 2, len(audio.samples) - length))
    values = audio.samples[start:start + length]
    if audio.rate != EXPERIMENT_RATE:
        divisor = math.gcd(audio.rate, EXPERIMENT_RATE)
        values = resample_poly(values, EXPERIMENT_RATE // divisor, audio.rate // divisor)

    # Analizar los mismos valores PCM16 que se guardan y se abren en Audacity.
    data = write_wav(Audio(values, EXPERIMENT_RATE))
    center = round((center - start) * EXPERIMENT_RATE / audio.rate)
    lo, hi = center_limits(len(values))
    return data, read_wav(data), min(max(center, lo), hi)


@lru_cache(maxsize=len(WINDOWS))
def hann(size: int) -> np.ndarray:
    return np.hanning(size)


def spectrum(values: np.ndarray) -> tuple[np.ndarray, float]:
    centered = values - np.mean(values, dtype=np.float64)
    rms = float(np.sqrt(np.mean(centered ** 2)))
    window = hann(len(values))
    amplitude = np.abs(np.fft.rfft(centered * window)) * (2 / window.sum())
    amplitude[0] /= 2
    amplitude[-1] /= 2  # All configured windows have even length.
    return amplitude, rms


def measure(audio: Audio, *, plot: bool = False) -> dict:
    size = len(audio.samples)
    spacing = audio.rate / size
    amplitudes, rms = spectrum(audio.samples)
    first = math.ceil(SEARCH_MIN_HZ / spacing)
    last = min(math.floor(SEARCH_MAX_HZ / spacing), len(amplitudes) - 1)
    result = {"status": "ok", "size": size, "bin_hz": spacing, "rms": rms, "pitch": None}
    if rms < QUIET_RMS:
        result["status"] = "silencio"
    elif first > last or not np.any(amplitudes[first:last + 1]):
        result["status"] = "sin_pico"
    else:
        peak = first + int(np.argmax(amplitudes[first:last + 1]))
        result["pitch"] = pitch(peak * spacing)

    if plot:
        stop = min(len(amplitudes), math.floor(SPECTRUM_MAX_HZ / spacing) + 1)
        result["spectrum_db"] = np.round(20 * np.log10(np.maximum(amplitudes[:stop], 1e-5)), 2).tolist()
    return result


def compare_windows(audio: Audio, center: int, *, plot: bool = False) -> dict:
    results = {}
    for size in WINDOWS:
        start, stop = center - size // 2, center + size // 2
        if start >= 0 and stop <= len(audio.samples):
            result = measure(segment(audio, center, size), plot=plot)
            result.update(start=start, stop=stop)
        else:
            result = {"status": "muestras_insuficientes", "size": size, "bin_hz": audio.rate / size, "pitch": None}
        results[str(size)] = result
    return results


def waveform(values: np.ndarray) -> dict:
    step = max(1, math.ceil(len(values) / 720))
    starts = np.arange(0, len(values), step)
    return {
        "step": step,
        "min": np.round(np.minimum.reduceat(values, starts), 4).tolist(),
        "max": np.round(np.maximum.reduceat(values, starts), 4).tolist(),
    }


def describe_audio(audio: Audio, center: int | None) -> dict:
    center = check_center(audio, center)
    count = len(audio.samples)
    lo, hi = center_limits(count)
    return {
        "rate": audio.rate,
        "samples": count,
        "duration": count / audio.rate,
        "center": center,
        "center_min": lo,
        "center_max": hi,
        "waveform": waveform(audio.samples),
        "windows": compare_windows(audio, center, plot=True),
    }


def harmonics(audio: Audio, center: int, reference_hz: float) -> list[dict]:
    excerpt = segment(audio, center, WINDOWS[-1])
    amplitudes, rms = spectrum(excerpt.samples)
    if rms < QUIET_RMS:
        raise InputError("El tramo elegido es silencioso.")

    spacing = audio.rate / len(excerpt.samples)
    peaks = []
    for number in range(1, 5):
        target = number * reference_hz
        radius = max(2 * spacing, 0.015 * target)
        lo = max(1, math.ceil((target - radius) / spacing))
        hi = min(len(amplitudes) - 1, math.floor((target + radius) / spacing))
        if hi < lo:
            raise InputError("La referencia queda fuera del espectro de la toma.")
        index = lo + int(np.argmax(amplitudes[lo:hi + 1]))
        peaks.append((target, index * spacing, float(amplitudes[index])))

    fundamental = peaks[0][2]
    if fundamental < QUIET_RMS:
        raise InputError("El tramo no presenta un pico medible cerca de la fundamental de referencia.")
    return [
        {"harmonic": number, "target_hz": target, "peak_hz": frequency, "relative_amplitude": amplitude / fundamental}
        for number, (target, frequency, amplitude) in enumerate(peaks, 1)
    ]
