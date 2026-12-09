import { connectWaveform, showWindows } from "./charts.js";
import { $, capitalize, downloadFile, getJSON, node, number, precise, putJSON, readNumber, setMessage, tableRow } from "./ui.js";

const HZ_LABELS = ["8192", "32 768"];

function progressCard(label, value, total) {
  const card = node("div", "", "card progress-card");
  const progress = node("progress");
  progress.setAttribute("aria-label", label);
  progress.max = total;
  progress.value = value;
  card.append(node("span", label), node("strong", `${value} / ${total}`), progress);
  return card;
}

function mark(value, ready) {
  return node("td", value, ready ? "cell-ready" : "cell-pending");
}

function decimalInput(value) {
  return value == null ? "" : String(value).replace(".", ",");
}

function buildPhoneFields(notes, readings) {
  $("phone-readings").replaceChildren(...readings.map((reading, index) => {
    const row = $("phone-template").content.firstElementChild.cloneNode(true);
    row.querySelector("legend").textContent = `Lectura ${index + 1}`;
    const mode = row.querySelector(".phone-mode");
    const hz = row.querySelector(".phone-hz input");
    const name = row.querySelector(".phone-name");
    name.replaceChildren(new Option("Elige", ""), ...notes.map((note) => new Option(note, note)));
    mode.value = reading?.name ? "note" : "hz";
    if (reading?.name) {
      name.value = reading.name;
      row.querySelector(".phone-octave").value = reading.octave;
      row.querySelector(".phone-cents").value = decimalInput(reading.cents);
    } else {
      hz.value = decimalInput(reading?.hz);
    }
    function showMode() {
      row.querySelector(".phone-note").hidden = mode.value !== "note";
      row.querySelector(".phone-hz").hidden = mode.value !== "hz";
    }
    mode.addEventListener("change", showMode);
    showMode();
    return row;
  }));
}

function readPhoneFields() {
  return [...$("phone-readings").children].map((row, index) => {
    const label = `la lectura ${index + 1} del celular`;
    if (row.querySelector(".phone-mode").value === "hz") {
      const hz = readNumber(row.querySelector(".phone-hz input"), label);
      return hz === null ? null : { hz };
    }
    const name = row.querySelector(".phone-name").value;
    const octave = readNumber(row.querySelector(".phone-octave"), `la octava de ${label}`);
    const cents = readNumber(row.querySelector(".phone-cents"), `los cents de ${label}`);
    if (!name && octave === null && cents === null) return null;
    if (!name || octave === null || cents === null) throw new Error(`Completa la nota, la octava y los cents de ${label}.`);
    return { name, octave, cents };
  });
}

export function setupTakes({ onImport, onRecord }) {
  let config;
  let dataset;
  let details = null;
  let currentSlot = null;
  let openedFrom = null;
  let selectionRequest;
  let listRequest;
  let dirty = false;

  function showList() {
    const sourceFilter = $("filter-source").value;
    const noteFilter = $("filter-note").value;
    const visible = dataset.tomas.filter((take) => (!sourceFilter || take.source === sourceFilter) && (!noteFilter || take.note === noteFilter));
    $("take-rows").replaceChildren(...visible.map((take) => {
      const registered = !!take.version;
      const audacityCount = Object.values(take.audacity || {}).filter((freq) => freq != null).length;
      const missingSize = take.audacity?.[8192] == null ? HZ_LABELS[0] : HZ_LABELS[1];
      const audacity = audacityCount === 1 ? `Falta ${missingSize}` : `${audacityCount} / 2`;
      const openButton = node("button", registered ? "Abrir" : "Registrar", "button secondary small");
      openButton.type = "button";
      openButton.setAttribute("aria-label", `${openButton.textContent} ${capitalize(take.source)} ${take.note} toma ${take.repetition}`);
      openButton.addEventListener("click", () => { openedFrom = openButton; void open(take.id); });
      const action = node("td");
      action.append(openButton);
      return tableRow([
        capitalize(take.source), take.note, take.repetition, mark(registered ? "Guardado" : "Pendiente", registered),
        mark(audacity, audacityCount === 2), mark(`${take.phone_count ?? 0} / 3`, take.phone_count === 3), action,
      ]);
    }));
    const values = [
      ["Grabaciones", dataset.tomas.filter((take) => take.version).length, dataset.tomas.length],
      ["Lecturas de Audacity", dataset.tomas.reduce((sum, take) => sum + Object.values(take.audacity || {}).filter((hz) => hz != null).length, 0), dataset.lecturas_audacity_previstas],
      ["Referencias del celular", dataset.tomas.filter((take) => take.phone_count === 3).length, dataset.tomas.length],
      ["Comparaciones válidas", dataset.comparaciones, dataset.comparaciones_previstas],
    ];
    $("takes-progress").replaceChildren(...values.map(([label, value, total]) => progressCard(label, value, total)));
  }

  async function refresh() {
    listRequest?.abort();
    const controller = new AbortController();
    listRequest = controller;
    if (!dataset) setMessage("takes-message", "Cargando las tomas…");
    try {
      const data = await getJSON("/api/tomas", { signal: controller.signal });
      if (listRequest !== controller) return;
      dataset = data;
      showList();
      setMessage("takes-message");
    } catch (error) {
      if (error.name !== "AbortError") setMessage("takes-message", error.message, "error");
    }
  }

  const setWaveform = connectWaveform("take", () => details?.audio, () => {
    if (!details) return;
    const changed = Number($("take-center").value) !== details.center;
    $("save-center").disabled = !changed;
    $("take-windows").querySelectorAll("button").forEach((button) => { button.disabled = changed; });
    setMessage("center-message", changed ? "Aplica el centro para actualizar la FFT y habilitar los recortes." : "");
  });

  async function downloadSegment(size) {
    if (!details || Number($("take-center").value) !== details.center) return;
    const { id, version } = details;
    try {
      await downloadFile(`/api/tomas/${id}/segmento/${size}?version=${version}`, `${id}-${size}.wav`);
    } catch (error) {
      setMessage("center-message", error.message, "error");
    }
  }

  function showDetails(data) {
    details = data;
    dirty = false;
    $("take-known").hidden = false;
    $("take-metadata").textContent = `${number(data.audio.duration)} s · ${precise(data.audio.rate)} Hz · mono PCM16 · ${data.origin}`;
    $("take-player").src = `/api/tomas/${data.id}/wav?version=${data.version}`;
    $("take-download").href = `/api/tomas/${data.id}/wav?descarga=1`;
    setWaveform(data.audio);
    $("save-center").disabled = true;
    showWindows($("take-windows"), data.audio, downloadSegment);
    $("audacity-short").value = decimalInput(data.audacity[8192]);
    $("audacity-long").value = decimalInput(data.audacity[32768]);
    buildPhoneFields(config.note_names, data.phone);
    $("phone-median").textContent = data.phone_hz == null
      ? `Mediana pendiente · ${data.phone_count} de 3 lecturas guardadas`
      : `Mediana · ${number(data.phone_hz)} Hz`;
  }

  async function open(id, { focus = true } = {}) {
    const slot = config?.slots.find((entry) => entry.id === id);
    if (!slot) return;
    selectionRequest?.abort();
    const controller = new AbortController();
    selectionRequest = controller;
    currentSlot = slot;
    details = null;
    dirty = false;
    $("takes-list").hidden = true;
    $("take-detail").hidden = false;
    $("take-empty").hidden = true;
    $("take-known").hidden = true;
    $("take-heading").textContent = `${capitalize(slot.source)} · ${slot.note} · toma ${slot.repetition}`;
    $("take-nominal").textContent = `Frecuencia nominal de ${number(slot.nominal_hz)} Hz`;
    setMessage("takes-message");
    setMessage("center-message");
    setMessage("reference-message");
    if (focus) $("take-heading").focus();
    try {
      const data = await getJSON(`/api/tomas/${id}`, { signal: controller.signal });
      if (selectionRequest === controller) showDetails(data);
    } catch (error) {
      if (selectionRequest !== controller || error.name === "AbortError") return;
      if (error.status === 404) $("take-empty").hidden = false;
      else setMessage("takes-message", error.message, "error");
    }
  }

  async function saveCenter() {
    if (!details) return;
    if (dirty) {
      setMessage("center-message", "Guarda las lecturas que estás editando antes de cambiar el centro.", "error");
      return;
    }
    const { id, version, audacity } = details;
    const center = Number($("take-center").value);
    if (Object.values(audacity).some((value) => value != null)
      && !window.confirm("¿Aplicar el nuevo centro? Los recortes cambian y tendrás que volver a registrar las lecturas de Audacity.")) return;
    $("save-center").disabled = true;
    setMessage("center-message", "Actualizando el tramo…");
    try {
      await getJSON(`/api/tomas/${id}/centro`, putJSON({ center, version }));
      if (currentSlot?.id !== id) return;
      await open(id, { focus: false });
      setMessage("center-message", "Centro actualizado. Descarga los recortes para usar este tramo.", "ok");
    } catch (error) {
      setMessage("center-message", error.message, "error");
      $("save-center").disabled = false;
    }
  }

  async function saveReferences(event) {
    event.preventDefault();
    if (!details) return;
    const { id, version } = details;
    $("save-references").disabled = true;
    try {
      const phone = readPhoneFields();
      const audacity = {
        8192: readNumber($("audacity-short"), "la lectura de Audacity de 8192 muestras"),
        32768: readNumber($("audacity-long"), "la lectura de Audacity de 32 768 muestras"),
      };
      await getJSON(`/api/tomas/${id}/referencias`, putJSON({ version, audacity, phone }));
      if (currentSlot?.id !== id) return;
      await open(id, { focus: false });
      setMessage("reference-message", "Lecturas guardadas.", "ok");
    } catch (error) {
      setMessage("reference-message", error.message, "error");
    } finally {
      $("save-references").disabled = false;
    }
  }

  function mayLeave() {
    return !dirty || window.confirm("¿Salir de esta toma? Hay lecturas que aún no has guardado.");
  }

  $("reference-form").addEventListener("input", () => { dirty = true; });
  $("reference-form").addEventListener("submit", saveReferences);
  $("save-center").addEventListener("click", saveCenter);
  $("back-takes").addEventListener("click", () => {
    if (!mayLeave()) return;
    selectionRequest?.abort();
    currentSlot = null;
    details = null;
    dirty = false;
    $("take-player").pause();
    $("take-detail").hidden = true;
    $("takes-list").hidden = false;
    openedFrom?.focus();
    void refresh();
  });
  ["take-import", "take-replace"].forEach((id) => $(id).addEventListener("click", () => {
    if (currentSlot && mayLeave()) onImport(currentSlot.id);
  }));
  $("take-live").addEventListener("click", () => { if (currentSlot) onRecord(currentSlot.id); });
  ["filter-source", "filter-note"].forEach((id) => $(id).addEventListener("change", () => { if (dataset) showList(); }));

  return {
    configure(configuration) {
      config = configuration;
      const notes = new Set(config.slots.map((slot) => slot.note));
      $("filter-note").append(...[...notes].map((note) => new Option(note, note)));
    },
    open,
    refresh,
  };
}
