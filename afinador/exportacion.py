import csv
import io
from threading import Lock
from zipfile import ZIP_DEFLATED, ZipFile

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

from .dsp import WINDOWS, read_wav, segment, write_wav
from .experimento import EXPERIMENT_SLOTS, METHODS, SOURCES, measurement_rows, paired_summary, summarize, timbre


PLOT_LOCK = Lock()
COLORS = ("#176d5c", "#ae542c")
HARMONIC_FIELDS = ("fuente", "toma", "referencia_hz", "armonico", "objetivo_hz", "pico_hz", "amplitud_relativa")


def csv_bytes(rows: list[dict], fields=None) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields if fields is not None else list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def plot_png(draw, data) -> bytes:
    with PLOT_LOCK:
        fig = Figure(figsize=(8, 4.4), layout="constrained", facecolor="#ffffff")
        ax = fig.subplots()
        draw(ax, data)
        ax.spines[["top", "right"]].set_visible(False)
        buf = io.BytesIO()
        FigureCanvasAgg(fig).print_png(buf)
        return buf.getvalue()


def empty_plot(ax, label: str) -> None:
    ax.set_axis_off()
    ax.text(0.5, 0.5, label, ha="center", va="center", transform=ax.transAxes, color="#43564d")


def draw_errors(ax, summary: list[dict]) -> None:
    ax.set_title("Error absoluto medio frente al afinador del celular", loc="left", pad=14)
    if not any(row["comparaciones"] for row in summary):
        empty_plot(ax, "Aún no hay comparaciones completas.")
        return
    groups = [(source, method) for source in SOURCES for method in METHODS]
    for step, (size, color) in enumerate(zip(WINDOWS, COLORS)):
        valid = [(groups.index((row["fuente"], row["metodo"])), row) for row in summary
                 if row["n_muestras"] == size and row["comparaciones"]]
        positions = [index + (step - 0.5) * 0.36 for index, _ in valid]
        bars = ax.bar(positions, [row["mae_cents"] for _, row in valid], width=0.34, color=color, label=f"N = {size:,}".replace(",", " "))
        ax.bar_label(bars, labels=[f"n={row['comparaciones']}" for _, row in valid], padding=3, fontsize=9)
    ax.set_xticks(range(len(groups)), [f"{source.capitalize()}\n{method}" for source, method in groups])
    ax.set_ylabel("Error absoluto medio (cents)")
    ax.set_ylim(bottom=0)
    ax.margins(y=0.17)
    ax.grid(axis="y", alpha=0.23)
    ax.set_axisbelow(True)
    ax.legend(frameon=False)


def draw_harmonics(ax, series: list[dict]) -> None:
    ax.set_title("Primeros cuatro armónicos de La3", loc="left", pad=14)
    if not any(report["points"] for report in series):
        empty_plot(ax, "Registra el WAV y la referencia del celular de una toma de La3.")
        return
    for step, (report, color) in enumerate(zip(series, COLORS)):
        points = report["points"]
        if points:
            label = f"{report['source'].capitalize()} · toma {report['repetition']}"
            ax.bar(np.arange(1, 5) + (step - 0.5) * 0.36, [100 * p["relative_amplitude"] for p in points],
                   width=0.34, color=color, label=label)
    ax.set_xticks(range(1, 5), ["H1", "H2", "H3", "H4"])
    ax.set_ylabel("Amplitud relativa a H1 (%)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.23)
    ax.set_axisbelow(True)
    ax.legend(frameon=False)


def experiment_zip(takes: dict, choices: dict) -> bytes:
    rows = measurement_rows(takes)
    summary = summarize(rows)
    series = timbre(takes, choices)
    harmonic_rows = [
        dict(zip(HARMONIC_FIELDS, (
            report["source"], report["take_id"], report["reference_hz"], point["harmonic"],
            point["target_hz"], point["peak_hz"], point["relative_amplitude"],
        )))
        for report in series for point in report["points"]
    ]
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("mediciones.csv", csv_bytes(rows))
        archive.writestr("resumen.csv", csv_bytes(summary))
        archive.writestr("comparaciones_pareadas.csv", csv_bytes(paired_summary(rows)))
        archive.writestr("armonicos.csv", csv_bytes(harmonic_rows, HARMONIC_FIELDS))
        archive.writestr("graficas/errores.png", plot_png(draw_errors, summary))
        archive.writestr("graficas/armonicos.png", plot_png(draw_harmonics, series))
        for name in EXPERIMENT_SLOTS:
            take = takes.get(name)
            if take is None:
                continue
            archive.writestr(f"wav/{name}.wav", take.wav)
            audio = read_wav(take.wav)
            for size in WINDOWS:
                archive.writestr(f"recortes/{name}-{size}.wav", write_wav(segment(audio, take.center, size)))
        archive.writestr("LEEME.txt", (
            "Afinador de instrumentos\n\n"
            f"El experimento comprende {len(EXPERIMENT_SLOTS)} tomas, una por nota e instrumento.\n"
            f"mediciones.csv tiene {len(rows)} filas previstas. Las celdas vacías indican datos pendientes.\n"
            "Cada referencia es la mediana de tres lecturas del mismo WAV en el celular, con La4 = 440 Hz.\n"
            "Los resultados describen las grabaciones incluidas en el experimento.\n"
            "resumen.csv agrupa por fuente, método y N. El resumen pareado usa las mismas tomas para ambos N.\n"
            "Los índices de muestras parten de cero y el índice final es exclusivo.\n"
            "Los WAV guardados son mono PCM16, 44100 Hz, tres segundos. Los recortes tienen N muestras.\n"
            "En armonicos.csv, amplitud_relativa = 1 equivale al 100 % de la fundamental.\n"
            "Los CSV usan UTF-8, coma como separador de columnas y punto decimal.\n"
        ))
    return buffer.getvalue()
