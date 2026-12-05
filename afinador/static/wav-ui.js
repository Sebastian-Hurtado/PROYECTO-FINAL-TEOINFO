import { connectWaveform, drawSpectrum, showWindows } from "./charts.js";
import { $, capitalize, downloadBlob, getJSON, number, precise, request, setMessage } from "./ui.js";

export function setupWav(onSaved) {
  let controls = {};
  let draft = null;
  let audio = null;
  let playerUrl = null;
  let analyzing = null;
  let loadingControl = null;
  let saving = false;

  function selectedCenter() {
    return Number($("wav-center").value);
  }

  function currentAnalysis() {
    return !!audio && !analyzing && selectedCenter() === audio.center;
  }

  function updateActions() {
    const ready = currentAnalysis();
    $("save-spectrum").disabled = !ready;
    $("save-take").disabled = !ready || audio.duration < 3 || !$("wav-slot").value || saving;
    $("save-take-note").textContent = audio && audio.duration < 3
      ? "Selecciona una grabación que dure al menos tres segundos para guardarla como toma."
      : "Se guarda un WAV mono de 16 bits a 44,1 kHz. Si dura más de tres segundos, se recorta alrededor del punto elegido.";
    $("wav-windows").querySelectorAll("button").forEach((button) => { button.disabled = !ready; });
  }

  const setWaveform = connectWaveform("wav", () => audio, (settled) => {
    if (!audio || !draft) return;
    if (settled) {
      if (!currentAnalysis()) void analyze(selectedCenter());
    } else {
      analyzing?.abort();
      analyzing = null;
      setMessage("wav-message");
      updateActions();
    }
  });

  function clear() {
    analyzing?.abort();
    analyzing = null;
    loadingControl?.abort();
    loadingControl = null;
    $("load-control").disabled = !Object.keys(controls).length;
    draft = null;
    audio = null;
    if (playerUrl) URL.revokeObjectURL(playerUrl);
    playerUrl = null;
    $("wav-player").removeAttribute("src");
    $("wav-player").load();
    $("wav-inspector").hidden = true;
    setMessage("wav-message");
    setMessage("save-take-message");
  }

  async function analyze(center) {
    analyzing?.abort();
    const controller = new AbortController();
    analyzing = controller;
    const initial = !audio;
    const params = center == null ? "" : `?centro=${center}`;
    updateActions();
    setMessage("wav-message", "Calculando los espectros…");
    try {
      const data = await getJSON(`/api/wav/analizar${params}`, {
        method: "POST", body: draft.file, signal: controller.signal,
      });
      if (analyzing !== controller) return;
      audio = data;
      if (initial) {
        $("wav-name").textContent = draft.label ?? draft.file.name;
        $("wav-metadata").textContent = `${precise(data.rate)} Hz · ${number(data.duration)} s · ${data.samples.toLocaleString("es-CO")} muestras`;
        playerUrl = URL.createObjectURL(draft.file);
        $("wav-player").src = playerUrl;
        $("control-hint").hidden = !draft.hint;
        $("control-hint").textContent = draft.hint || "";
        $("save-take-card").hidden = draft.origin === "control";
        $("wav-inspector").hidden = false;
      }
      setWaveform(data);
      showWindows($("wav-windows"), data, saveSegment);
      drawSpectrum($("spectrum"), data);
      setMessage("wav-message");
    } catch (error) {
      if (analyzing === controller && error.name !== "AbortError") setMessage("wav-message", error.message, "error");
    } finally {
      if (analyzing === controller) {
        analyzing = null;
        updateActions();
      }
    }
  }

  async function open(file, origin = "archivo", details = {}) {
    clear();
    if (file.size > 24 * 1024 * 1024) {
      setMessage("wav-message", "El WAV supera el límite de 24 MiB.", "error");
      return;
    }
    draft = { file, origin, ...details, fallback: false };
    await analyze(null);
  }

  async function saveSegment(size) {
    if (!currentAnalysis()) return;
    try {
      const response = await request(`/api/wav/segmento/${size}?centro=${audio.center}`, { method: "POST", body: draft.file });
      downloadBlob(await response.blob(), `segmento-${size}.wav`);
    } catch (error) {
      setMessage("wav-message", error.message, "error");
    }
  }

  async function saveTake() {
    if (!currentAnalysis() || saving || !draft || draft.origin === "control") return;
    const id = $("wav-slot").value;
    const { file, origin } = draft;
    const center = audio.center;
    if (!id) return;
    saving = true;
    updateActions();
    setMessage("save-take-message", "Guardando la grabación…");
    try {
      const { tomas } = await getJSON("/api/tomas");
      const take = tomas.find((item) => item.id === id);
      if (take.version && !window.confirm(`¿Reemplazar el WAV de ${capitalize(take.source)} · ${take.note} · toma ${take.repetition}? Se borrarán las lecturas registradas para ese audio.`)) {
        setMessage("save-take-message");
        return;
      }
      const params = new URLSearchParams({ centro: center, nombre: file.name, origen: origin, version: take.version || 0 });
      await request(`/api/tomas/${id}/audio?${params}`, { method: "PUT", body: file });
      setMessage("save-take-message", "Toma guardada.", "ok");
      await onSaved(id);
    } catch (error) {
      setMessage("save-take-message", error.message, "error");
    } finally {
      saving = false;
      updateActions();
    }
  }

  $("pick-wav").addEventListener("click", () => $("wav-file").click());
  $("wav-file").addEventListener("change", (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (file) void open(file);
  });
  $("load-control").addEventListener("click", async () => {
    const name = $("wav-control").value;
    if (!controls[name]) return;
    loadingControl?.abort();
    const controller = new AbortController();
    loadingControl = controller;
    $("load-control").disabled = true;
    setMessage("wav-message", "Cargando el control…");
    try {
      const response = await request(`/api/controles/${name}`, { signal: controller.signal });
      const blob = await response.blob();
      if (loadingControl === controller) {
        await open(new File([blob], `${name}.wav`, { type: "audio/wav" }), "control", controls[name]);
      }
    } catch (error) {
      if (error.name !== "AbortError") setMessage("wav-message", error.message, "error");
    } finally {
      if (loadingControl === controller) {
        loadingControl = null;
        $("load-control").disabled = false;
      }
    }
  });

  $("wav-player").addEventListener("error", async () => {
    const current = draft;
    if (!current || !audio || !$("wav-player").getAttribute("src")) return;
    if (current.fallback) {
      setMessage("wav-message", "El navegador no pudo reproducir este WAV. El análisis sigue disponible.", "error");
      return;
    }
    current.fallback = true;
    try {
      const url = await request("/api/wav/escuchar", { method: "POST", body: current.file });
      const blob = await url.blob();
      if (draft !== current) return;
      URL.revokeObjectURL(playerUrl);
      playerUrl = URL.createObjectURL(blob);
      $("wav-player").src = playerUrl;
    } catch (error) {
      if (draft === current) setMessage("wav-message", error.message, "error");
    }
  });
  $("wav-slot").addEventListener("change", updateActions);
  $("save-take").addEventListener("click", saveTake);
  $("save-spectrum").addEventListener("click", () => {
    if (currentAnalysis()) $("spectrum").toBlob((blob) => { if (blob) downloadBlob(blob, "espectros-fft.png"); });
  });
  new ResizeObserver(() => { if (audio) drawSpectrum($("spectrum"), audio); }).observe($("spectrum"));

  return {
    open, clear,
    choose: (id) => { $("wav-slot").value = id; updateActions(); },
    configure(config) {
      controls = config.controls;
      $("wav-control").replaceChildren(...Object.entries(controls).map(([name, data]) => new Option(data.label, name)));
      $("wav-control").disabled = false;
      $("load-control").disabled = false;
      $("wav-slot").replaceChildren(new Option("Selecciona la toma", ""), ...config.slots.map((slot) => (
        new Option(`${capitalize(slot.source)} · ${slot.note} · toma ${slot.repetition}`, slot.id)
      )));
      $("wav-slot").disabled = false;
    },
  };
}
