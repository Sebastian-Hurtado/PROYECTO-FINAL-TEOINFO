from contextlib import closing
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sqlite3
from statistics import mean, median

from .dsp import (
    EXPERIMENT_RATE, NOTE_NAMES, WINDOWS, InputError, cents_between, compare_windows,
    experiment_wav, harmonics, note_frequency, note_name, pitch, read_wav,
)


SOURCES = ("guitarra", "piano")
METHODS = ("Python", "Audacity")
TARGET_NOTES = (57, 60, 64, 69, 72)
EXPERIMENT_REPETITION = 1


@dataclass(frozen=True)
class Slot:
    source: str
    midi: int
    repetition: int

    @property
    def key(self) -> str:
        return f"{self.source}-{note_name(self.midi).lower()}-{self.repetition}"

    def describe(self) -> dict:
        return {
            "id": self.key,
            "source": self.source,
            "note": note_name(self.midi),
            "nominal_hz": note_frequency(self.midi),
            "repetition": self.repetition,
        }


SLOTS = {
    slot.key: slot
    for slot in (Slot(source, midi, rep) for source in SOURCES for midi in TARGET_NOTES for rep in (1, 2, 3))
}
EXPERIMENT_SLOTS = {key: slot for key, slot in SLOTS.items() if slot.repetition == EXPERIMENT_REPETITION}


class ConflictError(Exception):
    """La toma cambió desde que se abrió en la interfaz."""


def valid_hz(value: object) -> float | None:
    if value is None:
        return None
    if type(value) not in (float, int) or not 1 <= value <= 20000:
        raise InputError("Cada frecuencia debe ser un número entre 1 y 20 000 Hz.")
    return float(value)


def normalize_reading(reading: object) -> dict | None:
    if reading is None:
        return None
    if isinstance(reading, dict) and reading.get("name") is not None:
        name = reading["name"]
        octave = reading.get("octave")
        cents = reading.get("cents")
        if (
            name not in NOTE_NAMES or type(octave) is not int or not -1 <= octave <= 9
            or type(cents) not in (float, int) or not -100 <= cents <= 100
        ):
            raise InputError("Completa la nota, la octava y la desviación entre −100 y +100 cents.")
        midi = 12 * (octave + 1) + NOTE_NAMES.index(name)
        hz = note_frequency(midi) * 2 ** (cents / 1200)
        return {"name": name, "octave": octave, "cents": cents, "hz": hz}
    if isinstance(reading, dict) and "hz" in reading and reading["hz"] is not None:
        return {"hz": valid_hz(reading["hz"])}
    raise InputError("Ingresa cada lectura como frecuencia o como nota, octava y cents.")


@dataclass(frozen=True)
class Take:
    slot: Slot
    version: int
    filename: str
    origin: str
    center: int
    measurements: dict
    audacity: dict
    phone: list
    wav: bytes | None

    @property
    def phone_hz(self) -> float | None:
        if all(reading is not None for reading in self.phone):
            return float(median(reading["hz"] for reading in self.phone))
        return None

    def describe(self, *, detail: bool = False) -> dict:
        data = self.slot.describe()
        data.update(
            version=self.version,
            filename=self.filename,
            origin=self.origin,
            center=self.center,
            audacity=self.audacity,
            phone_count=sum(reading is not None for reading in self.phone),
            phone_hz=self.phone_hz,
            python_results=self.measurements,
        )
        if detail:
            data["phone"] = self.phone
        return data


TAKE_COLUMNS = "slot, version, filename, origin, center, measurements, audacity, phone"


def as_take(row: sqlite3.Row) -> Take:
    return Take(
        slot=SLOTS[row["slot"]], version=row["version"], filename=row["filename"], origin=row["origin"],
        center=row["center"], measurements=json.loads(row["measurements"]),
        audacity=json.loads(row["audacity"]), phone=json.loads(row["phone"]),
        wav=row["wav"] if "wav" in row.keys() else None,
    )


class Store:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS takes (
                    slot TEXT PRIMARY KEY,
                    version INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    origin TEXT NOT NULL,
                    center INTEGER NOT NULL,
                    wav BLOB NOT NULL,
                    measurements TEXT NOT NULL,
                    audacity TEXT NOT NULL DEFAULT '{}',
                    phone TEXT NOT NULL DEFAULT '[null,null,null]'
                )
            """)

    def get(self, slot: Slot) -> Take | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM takes WHERE slot = ?", (slot.key,)).fetchone()
        return as_take(row) if row is not None else None

    def all(self, *, include_wav: bool = False) -> dict[str, Take]:
        query = "SELECT * FROM takes" if include_wav else f"SELECT {TAKE_COLUMNS} FROM takes"
        with closing(self.connect()) as db:
            return {row["slot"]: as_take(row) for row in db.execute(query)}

    def save_audio(
        self, slot: Slot, data: bytes, center: int | None, filename: str, origin: str, version: int
    ) -> None:
        wav, audio, center = experiment_wav(data, center)
        measurements = json.dumps(compare_windows(audio, center))
        values = (filename, origin, center, wav, measurements)
        with closing(self.connect()) as db, db:
            if version == 0:
                cursor = db.execute("""
                    INSERT INTO takes (slot, version, filename, origin, center, wav, measurements)
                    VALUES (?, 1, ?, ?, ?, ?, ?)
                    ON CONFLICT(slot) DO NOTHING
                """, (slot.key, *values))
            else:
                cursor = db.execute("""
                    UPDATE takes SET version = version + 1, filename = ?, origin = ?, center = ?, wav = ?,
                        measurements = ?, audacity = '{}', phone = '[null,null,null]'
                    WHERE slot = ? AND version = ?
                """, (*values, slot.key, version))
            if cursor.rowcount != 1:
                raise ConflictError

    def save_center(self, slot: Slot, center: int, version: int) -> None:
        take = self.get(slot)
        if take is None or take.version != version:
            raise ConflictError
        audio = read_wav(take.wav)
        half = WINDOWS[-1] // 2
        if not half <= center <= len(audio.samples) - half:
            raise InputError("Elige un centro donde quepan las dos ventanas.")
        results = compare_windows(audio, center)
        with closing(self.connect()) as db, db:
            cursor = db.execute("""
                UPDATE takes SET version = version + 1, audacity = CASE WHEN center = ? THEN audacity ELSE '{}' END,
                    center = ?, measurements = ? WHERE slot = ? AND version = ?
            """, (center, center, json.dumps(results), slot.key, version))
            if cursor.rowcount != 1:
                raise ConflictError

    def save_references(self, slot: Slot, audacity: object, phone: object, version: int) -> None:
        if not isinstance(audacity, dict) or not isinstance(phone, list) or len(phone) != 3:
            raise InputError("Indica dos valores de Audacity y hasta tres lecturas del celular.")
        audacity = {str(size): valid_hz(audacity.get(str(size))) for size in WINDOWS}
        phone = [normalize_reading(reading) for reading in phone]
        with closing(self.connect()) as db, db:
            cursor = db.execute("""
                UPDATE takes SET version = version + 1, audacity = ?, phone = ?
                WHERE slot = ? AND version = ?
            """, (json.dumps(audacity), json.dumps(phone), slot.key, version))
            if cursor.rowcount != 1:
                raise ConflictError


def measurement_rows(takes: dict[str, Take]) -> list[dict]:
    rows = []
    for slot in EXPERIMENT_SLOTS.values():
        take = takes.get(slot.key)
        reference = pitch(take.phone_hz) if take and take.phone_hz else None
        phone = take.phone if take else [None, None, None]
        for size in WINDOWS:
            result = take.measurements[str(size)] if take else {}
            for method in METHODS:
                measured = result.get("pitch")
                status = result.get("status", "falta_wav")
                if method == "Audacity" and take:
                    frequency = take.audacity.get(str(size))
                    measured = pitch(frequency) if frequency else None
                    status = "ok" if measured else "falta_lectura_audacity"

                complete = measured is not None and reference is not None
                same_note = measured["midi"] % 12 == reference["midi"] % 12 if complete else None
                exact = measured["midi"] == reference["midi"] if complete else None
                error = cents_between(measured["frequency_hz"], reference["frequency_hz"]) if complete else None
                rows.append({
                    "toma": slot.key, "fuente": slot.source, "nota_prevista": note_name(slot.midi),
                    "nominal_prevista_hz": note_frequency(slot.midi), "repeticion": slot.repetition,
                    "archivo_wav": f"wav/{slot.key}.wav" if take else None,
                    "origen_audio": take.origin if take else None,
                    "fs_hz": EXPERIMENT_RATE, "n_muestras": size, "delta_f_hz": EXPERIMENT_RATE / size,
                    "muestra_centro": take.center if take else None, "muestra_inicio": result.get("start"),
                    "muestra_fin_exclusiva": result.get("stop"), "ventana": "Hann",
                    "metodo": method, "estado_estimacion": status,
                    "estado_comparacion": "completa" if complete else status if not measured else "falta_referencia_celular",
                    "estimacion_hz": measured["frequency_hz"] if measured else None,
                    "nota_estimada": measured["note"] if measured else None,
                    **{f"celular_{index}_hz": reading["hz"] if reading else None for index, reading in enumerate(phone, 1)},
                    "referencia_hz": reference["frequency_hz"] if reference else None,
                    "nota_referencia": reference["note"] if reference else None,
                    "error_cents": error, "error_absoluto_cents": abs(error) if error is not None else None,
                    "acierto_nota": same_note, "acierto_nota_octava": exact,
                    "confusion_octava": bool(same_note and not exact) if complete else None,
                })
    return rows


def summarize(rows: list[dict]) -> list[dict]:
    groups = []
    for source in SOURCES:
        for method in METHODS:
            for size in WINDOWS:
                planned = [row for row in rows if (row["fuente"], row["metodo"], row["n_muestras"]) == (source, method, size)]
                valid = [row for row in planned if row["estado_comparacion"] == "completa"]
                errors = [row["error_absoluto_cents"] for row in valid]
                groups.append({
                    "fuente": source, "metodo": method, "n_muestras": size, "comparaciones": len(valid),
                    "previstas": len(planned), "mae_cents": mean(errors) if errors else None,
                    "mediana_absoluta_cents": median(errors) if errors else None,
                    "aciertos_nota": sum(row["acierto_nota"] for row in valid),
                    "aciertos_nota_octava": sum(row["acierto_nota_octava"] for row in valid),
                    "confusiones_octava": sum(row["confusion_octava"] for row in valid),
                })
    return groups


def paired_summary(rows: list[dict]) -> list[dict]:
    groups = []
    for source in SOURCES:
        for method in METHODS:
            short, long = [
                {row["toma"]: row["error_absoluto_cents"] for row in rows
                 if (row["fuente"], row["metodo"], row["n_muestras"]) == (source, method, size)
                 and row["estado_comparacion"] == "completa"}
                for size in WINDOWS
            ]
            common = sorted(short.keys() & long.keys())
            groups.append({
                "fuente": source, "metodo": method, "pares": len(common),
                "mae_8192_cents": mean(short[key] for key in common) if common else None,
                "mae_32768_cents": mean(long[key] for key in common) if common else None,
                "cambio_mae_larga_menos_corta_cents": mean(long[key] - short[key] for key in common) if common else None,
            })
    return groups


def timbre(takes: dict[str, Take], choices: dict[str, int]) -> list[dict]:
    series = []
    for source in SOURCES:
        repetition = choices.get(source, EXPERIMENT_REPETITION)
        key = Slot(source, 57, repetition).key
        if key not in EXPERIMENT_SLOTS:
            raise InputError(f"El experimento usa la toma {EXPERIMENT_REPETITION} de La3 por instrumento.")
        take = takes.get(key)
        report = {"source": source, "repetition": repetition, "take_id": take.slot.key if take else None, "points": [], "status": ""}
        if not take:
            report["status"] = "Falta el WAV."
        elif not take.phone_hz:
            report["status"] = "Faltan las tres lecturas del celular."
        elif pitch(take.phone_hz)["midi"] != 57:
            report["status"] = "La referencia del celular no corresponde a La3."
        else:
            report["reference_hz"] = take.phone_hz
            try:
                report["points"] = harmonics(read_wav(take.wav), take.center, take.phone_hz)
            except InputError as exc:
                report["status"] = str(exc)
        series.append(report)
    return series
