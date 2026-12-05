import { $, capitalize, downloadFile, getJSON, node, number, setMessage, signed, tableRow, windowLabel } from "./ui.js";

const SOURCES = ["guitarra", "piano"];

export function setupResults() {
  const choices = {};
  let currentRequest;

  function showChart(container, hasData, path, alt, missing) {
    if (!hasData) {
      container.replaceChildren(node("p", missing, "empty-chart"));
      return;
    }
    const image = node("img");
    image.alt = alt;
    image.width = 800;
    image.height = 440;
    image.src = path;
    container.replaceChildren(image);
  }

  function render(data) {
    const fresh = `v=${Date.now()}`;
    $("result-progress").textContent = `${data.valid} de ${data.planned} comparaciones completas.`;
    $("summary-rows").replaceChildren(...data.summary.map((group) => {
      const n = group.comparaciones;
      return tableRow([
        capitalize(group.fuente), group.metodo, windowLabel(group.n_muestras), `${n} / ${group.previstas}`,
        number(group.mae_cents), number(group.mediana_absoluta_cents), n ? `${group.aciertos_nota} / ${n}` : "—",
        n ? `${group.aciertos_nota_octava} / ${n}` : "—", n ? group.confusiones_octava : "—",
      ]);
    }));
    $("paired-rows").replaceChildren(...data.paired.map((group) => tableRow([
      capitalize(group.fuente), group.metodo, group.pares, number(group.mae_8192_cents), number(group.mae_32768_cents),
      group.pares ? signed(group.cambio_mae_larga_menos_corta_cents) : "—",
    ])));
    showChart($("error-chart"), data.valid > 0, `/api/exportar/errores.png?${fresh}`, "Error absoluto medio por fuente, método y tamaño de ventana",
      "Agrega las lecturas del celular para calcular las comparaciones.");

    const harmonicPaths = new URLSearchParams();
    $("harmonic-sources").replaceChildren(...data.harmonics.map((report) => {
      $(`${report.source}-repetition`).value = report.repetition;
      harmonicPaths.set(report.source, report.repetition);
      const item = node("div");
      const name = `${capitalize(report.source)} · toma ${report.repetition}`;
      item.append(node("h3", name));
      item.append(node("p", report.status || `Fundamental de referencia · ${number(report.reference_hz)} Hz`));
      if (report.take_id) {
        const audio = node("audio");
        audio.controls = true;
        audio.preload = "none";
        audio.setAttribute("aria-label", `Escuchar ${name}`);
        audio.src = `/api/tomas/${report.take_id}/wav`;
        item.append(audio);
      }
      return item;
    }));
    $("download-harmonics").href = `/api/exportar/armonicos.png?${harmonicPaths}`;
    showChart($("harmonic-chart"), data.harmonics.some((report) => report.points.length),
      `/api/exportar/armonicos.png?${harmonicPaths}&${fresh}`, "Amplitud relativa a la fundamental de los primeros cuatro armónicos de La3",
      "Registra una toma de La3 y su referencia para calcular los armónicos.");
  }

  async function refresh() {
    currentRequest?.abort();
    const controller = new AbortController();
    currentRequest = controller;
    setMessage("results-message");
    try {
      const data = await getJSON(`/api/resultados?${new URLSearchParams(choices)}`, { signal: controller.signal });
      if (currentRequest === controller) render(data);
    } catch (error) {
      if (error.name !== "AbortError") setMessage("results-message", error.message, "error");
    }
  }

  SOURCES.forEach((source) => $(`${source}-repetition`).addEventListener("change", (event) => {
    choices[source] = event.target.value;
    void refresh();
  }));

  $("download-zip").addEventListener("click", async () => {
    const button = $("download-zip");
    button.disabled = true;
    setMessage("results-message", "Preparando CSV, WAV y gráficas…");
    try {
      const selections = new URLSearchParams(SOURCES.map((source) => [source, $(`${source}-repetition`).value]));
      await downloadFile(`/api/exportar/experimento.zip?${selections}`, "experimento-afinador.zip");
      setMessage("results-message", "Exportación lista.", "ok");
    } catch (error) {
      setMessage("results-message", error.message, "error");
    } finally {
      button.disabled = false;
    }
  });
  return { refresh };
}
