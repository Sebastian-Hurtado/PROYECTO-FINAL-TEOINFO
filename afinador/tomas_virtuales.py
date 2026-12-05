"""Reproduce el conjunto experimental con dos instrumentos SoundFont locales."""

import argparse
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path

import numpy as np

from .dsp import EXPERIMENT_RATE, RECORD_SECONDS, Audio, compare_windows, note_frequency, note_name, write_wav
from .experimento import SLOTS, Slot


RATE = EXPERIMENT_RATE
LENGTH = RATE * RECORD_SECONDS
NOTE_ON = round(0.15 * RATE)
NOTE_OFF = round(2.80 * RATE)
CENTER = round(0.90 * RATE)
VELOCITIES = (60, 80, 100)
FADE = round(0.04 * RATE)


def render_takes(banks: dict[str, Path]) -> tuple[dict[Slot, np.ndarray], dict[str, dict]]:
    try:
        from tinysoundfont import Synth
    except ImportError as error:
        raise RuntimeError("Instala tinysoundfont==0.3.7 para regenerar los audios.") from error

    takes = {}
    provenance = {}
    for source, path in banks.items():
        soundfont = path.read_bytes()
        synth = Synth(samplerate=RATE)
        bank_id = synth.sfload(soundfont)
        preset = synth.sfpreset_name(bank_id, 0, 0)
        if not preset:
            raise ValueError(f"El primer programa de {path.name} no está disponible.")
        synth.program_select(0, bank_id, 0, 0)
        provenance[source] = {"timbre": preset, "banco_sf2": path.name, "sha256_banco": sha256(soundfont).hexdigest()}

        for slot in SLOTS.values():
            if slot.source != source:
                continue
            synth.sounds_off(0)
            synth.generate(NOTE_ON)
            if not synth.noteon(0, slot.midi, VELOCITIES[slot.repetition - 1]):
                raise RuntimeError(f"No se pudo sintetizar {slot.key}.")
            sustain = np.frombuffer(synth.generate(NOTE_OFF - NOTE_ON), dtype=np.float32).reshape(-1, 2)
            synth.noteoff(0, slot.midi)
            tail = np.frombuffer(synth.generate(LENGTH - NOTE_OFF), dtype=np.float32).reshape(-1, 2)

            samples = np.zeros(LENGTH, dtype=np.float32)
            samples[NOTE_ON:NOTE_OFF] = sustain.mean(axis=1)
            samples[NOTE_OFF:] = tail.mean(axis=1)
            samples[-FADE:] *= np.linspace(1, 0, FADE)
            takes[slot] = samples
        synth.sfunload(bank_id)
    return takes, provenance


def save_takes(destination: Path, banks: dict[str, Path]) -> None:
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(f"La carpeta {destination} ya existe. Elige otra ruta con --salida.")
    takes, provenance = render_takes(banks)
    peak = max(float(np.max(np.abs(samples))) for samples in takes.values())
    if not np.isfinite(peak) or peak <= 0:
        raise ValueError("Los instrumentos no produjeron audio válido.")
    gain = 10 ** (-3 / 20) / peak

    files = {}
    rows = []
    for slot in SLOTS.values():
        samples = takes[slot] * gain
        audio = Audio(samples, RATE)
        if any(window["status"] != "ok" for window in compare_windows(audio, CENTER).values()):
            raise ValueError(f"La toma {slot.key} no tiene señal suficiente en el centro sugerido.")
        relative_wav = Path(slot.source) / f"{slot.key}.wav"
        files[relative_wav] = write_wav(audio)
        rows.append({
            "toma": slot.key,
            "fuente": slot.source,
            "nota": note_name(slot.midi),
            "repeticion": slot.repetition,
            "nota_midi": slot.midi,
            "velocidad_midi": VELOCITIES[slot.repetition - 1],
            "nominal_hz": round(note_frequency(slot.midi), 6),
            "centro_sugerido_s": CENTER / RATE,
            "tasa_muestreo_hz": RATE,
            "duracion_s": RECORD_SECONDS,
            "origen": "Instrumento virtual SoundFont",
            **provenance[slot.source],
            "wav": relative_wav.as_posix(),
        })
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    files[Path("registro.csv")] = buffer.getvalue().encode("utf-8-sig")

    destination.mkdir(parents=True)
    written = []
    directories = []
    try:
        for source in banks:
            subfolder = destination / source
            subfolder.mkdir()
            directories.append(subfolder)
        for name, data in files.items():
            target = destination / name
            with target.open("xb") as file:
                written.append(target)
                file.write(data)
    except OSError:
        for target in written:
            target.unlink()
        for subfolder in directories:
            subfolder.rmdir()
        destination.rmdir()
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guitarra", required=True, type=Path, help="archivo SF2 de la guitarra clásica")
    parser.add_argument("--piano", required=True, type=Path, help="archivo SF2 del piano vertical")
    parser.add_argument("--salida", type=Path, default=Path("grabaciones_virtuales"), help="carpeta para los WAV y el registro")
    args = parser.parse_args()
    try:
        save_takes(args.salida, {"guitarra": args.guitarra, "piano": args.piano})
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))
    print(f"Se generaron {len(SLOTS)} tomas en {args.salida.resolve()}.")


if __name__ == "__main__":
    main()
