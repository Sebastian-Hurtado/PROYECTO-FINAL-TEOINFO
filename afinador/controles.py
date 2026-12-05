"""Genera WAV sintéticos de control y los comparte con la interfaz."""

from functools import lru_cache
from pathlib import Path

import numpy as np

from .dsp import Audio, EXPERIMENT_RATE, RECORD_SECONDS, write_wav


CONTROLS = {
    "tono_la4": {"label": "La4 puro · 440 Hz", "hint": "Comprueba el error de discretización de la FFT."},
    "la4_grave": {"label": "La4 grave · −10 cents", "hint": "La desviación estimada debe ser negativa."},
    "la4_agudo": {"label": "La4 agudo · +10 cents", "hint": "La desviación estimada debe ser positiva."},
    "silencio": {"label": "Silencio", "hint": "Ambas ventanas deben quedar sin nota."},
    "error_octava": {
        "label": "La3 con segundo armónico dominante",
        "hint": "La fundamental está en 220 Hz. El pico más fuerte cerca de 440 Hz hace que se detecte La4.",
    },
}


@lru_cache(maxsize=len(CONTROLS))
def control_wav(name: str) -> bytes:
    rate = EXPERIMENT_RATE
    time = np.arange(rate * RECORD_SECONDS) / rate
    if name == "silencio":
        values = np.zeros_like(time)
    elif name == "error_octava":
        values = 0.18 * np.sin(2 * np.pi * 220 * time) + 0.58 * np.sin(2 * np.pi * 440 * time)
    else:
        offset = {"tono_la4": 0, "la4_grave": -10, "la4_agudo": 10}[name]
        values = 0.65 * np.sin(2 * np.pi * (440 * 2 ** (offset / 1200)) * time)

    # Suavizar los extremos para evitar clics al escuchar los controles.
    ramp = np.linspace(0, 1, rate // 100)
    values[:len(ramp)] *= ramp
    values[-len(ramp):] *= ramp[::-1]
    return write_wav(Audio(values, rate))


def main() -> None:
    folder = Path("audios_prueba")
    folder.mkdir(exist_ok=True)
    for name in CONTROLS:
        (folder / f"{name}.wav").write_bytes(control_wav(name))
    print(f"Se generaron {len(CONTROLS)} WAV de control en {folder.resolve()}.")


if __name__ == "__main__":
    main()
