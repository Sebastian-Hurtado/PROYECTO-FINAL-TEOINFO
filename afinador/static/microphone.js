import { $, number, precise, setMessage, signed, statusText } from "./ui.js";

function wavFile(samples, rate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const bytes = new Uint8Array(buffer);
  const encoder = new TextEncoder();
  bytes.set(encoder.encode("RIFF"), 0);
  view.setUint32(4, buffer.byteLength - 8, true);
  bytes.set(encoder.encode("WAVEfmt "), 8);
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  bytes.set(encoder.encode("data"), 36);
  view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const scaled = Math.round(samples[i] * 32768);
    view.setInt16(44 + i * 2, Math.max(-32768, Math.min(32767, scaled)), true);
  }
  return new File([buffer], "grabacion-microfono.wav", { type: "audio/wav" });
}

function socketOpened(socket, signal) {
  return new Promise((resolve, reject) => {
    function clean() {
      socket.removeEventListener("open", opened);
      socket.removeEventListener("error", failed);
      socket.removeEventListener("close", failed);
      signal.removeEventListener("abort", cancel);
    }
    function opened() {
      clean();
      resolve();
    }
    function failed() {
      clean();
      reject(new Error("No se pudo conectar el micrófono con el servidor local."));
    }
    function cancel() {
      clean();
      reject(new DOMException("Micrófono detenido", "AbortError"));
    }
    socket.addEventListener("open", opened);
    socket.addEventListener("error", failed);
    socket.addEventListener("close", failed);
    signal.addEventListener("abort", cancel);
  });
}

function showPitch(result, status) {
  const pitch = result?.pitch;
  $("live-note").textContent = pitch?.note_name ?? "—";
  $("live-octave").textContent = pitch?.octave ?? "";
  $("live-hz").textContent = `${number(pitch?.frequency_hz)} Hz`;
  $("live-cents").textContent = `${pitch ? signed(pitch.cents) : "—"} cents`;
  $("tuning-needle").hidden = !pitch;
  if (pitch) {
    $("tuning-needle").style.setProperty("--position", `${Math.max(0, Math.min(100, pitch.cents + 50))}%`);
    $("live-reading").textContent = pitch.cents < -5 ? "Grave" : pitch.cents > 5 ? "Aguda" : "Cerca de la referencia";
  } else {
    $("live-reading").textContent = statusText[result?.status] || status;
  }
  const rms = result?.rms ?? 0;
  $("mic-level").value = Math.min(1, Math.sqrt(rms));
}

function micError(error) {
  if (error.name === "NotAllowedError" || error.name === "SecurityError") {
    return "El navegador bloqueó el micrófono. Permite el acceso a localhost y vuelve a activarlo.";
  }
  if (error.name === "NotFoundError") return "No se encontró un micrófono disponible.";
  if (error.name === "NotReadableError") return "No se pudo usar el micrófono. Revisa que esté conectado y disponible.";
  return error.message || "No se pudo iniciar el micrófono.";
}

export function setupMicrophone(onRecording) {
  let session = null;
  let recording = null;

  function displayState(state) {
    const active = state === "active";
    $("start-mic").disabled = state !== "off";
    $("stop-mic").disabled = state === "off";
    $("record-mic").disabled = !active || recording !== null;
    $("live-badge").classList.toggle("active", active);
    $("live-badge").textContent = active ? "Micrófono activo" : state === "starting" ? "Conectando…" : "Micrófono apagado";
  }

  function stop(message = "") {
    if (!session) return;
    const current = session;
    session = null;
    current.controller.abort();
    if (current.worklet) {
      current.worklet.port.onmessage = null;
      current.worklet.disconnect();
    }
    current.stream?.getTracks().forEach((track) => track.stop());
    current.context?.close().catch(() => {});
    current.socket?.close();
    setMessage("record-message", recording ? "Se interrumpió la grabación." : "Activa el micrófono para grabar.");
    recording = null;
    $("record-progress").hidden = true;
    $("live-window").textContent = "8192 muestras · Hann";
    displayState("off");
    showPitch(null, "En espera");
    setMessage("mic-message", message, message ? "error" : "");
  }

  function capture(buffer, current) {
    if (session !== current) return;
    if (current.socket.readyState !== WebSocket.OPEN || current.socket.bufferedAmount > 262144) {
      stop("La conexión local se interrumpió. Vuelve a activar el micrófono.");
      return;
    }
    current.socket.send(buffer);
    if (!recording) return;
    const samples = new Float32Array(buffer);
    const count = Math.min(samples.length, recording.samples.length - recording.length);
    recording.samples.set(samples.subarray(0, count), recording.length);
    recording.length += count;
    $("record-progress").value = recording.length / recording.samples.length;
    if (recording.length === recording.samples.length) {
      const file = wavFile(recording.samples, current.context.sampleRate);
      recording = null;
      $("record-progress").hidden = true;
      displayState("active");
      setMessage("record-message", "Grabación lista.", "ok");
      onRecording(file);
    }
  }

  async function start() {
    if (session) return;
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext || !window.AudioWorkletNode) {
      setMessage("mic-message", "Abre el afinador desde localhost en Chrome o Edge para usar el micrófono.", "error");
      return;
    }
    const current = { controller: new AbortController() };
    session = current;
    displayState("starting");
    setMessage("mic-message", "Esperando el permiso del navegador…");
    try {
      current.context = new AudioContext();
      const resume = current.context.resume();
      // El contexto puede cerrarse mientras el permiso del micrófono está pendiente.
      resume.catch(() => {});
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: { ideal: 1 }, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
      if (session !== current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      current.stream = stream;
      stream.getTracks().forEach((track) => track.addEventListener("ended", () => {
        if (session === current) stop("El micrófono se desconectó.");
      }));
      await resume;
      await current.context.audioWorklet.addModule("/static/pcm-worklet.js");
      if (session !== current) return;
      const address = new URL("/ws/afinar", location.href);
      address.protocol = location.protocol === "https:" ? "wss:" : "ws:";
      current.socket = new WebSocket(address);
      await socketOpened(current.socket, current.controller.signal);
      if (session !== current) return;
      current.socket.addEventListener("close", () => {
        if (session === current) stop("El servidor cerró la conexión de audio. Vuelve a activar el micrófono.");
      });
      current.socket.addEventListener("message", (event) => {
        if (session !== current) return;
        const data = JSON.parse(event.data);
        if (data.type === "pitch") showPitch(data, "Esperando señal");
        if (data.type === "error") stop(data.error);
      });
      current.socket.send(JSON.stringify({ rate: current.context.sampleRate }));
      const source = current.context.createMediaStreamSource(stream);
      current.worklet = new AudioWorkletNode(current.context, "mic-pcm", { channelCount: 1, channelCountMode: "explicit" });
      current.worklet.port.onmessage = (event) => capture(event.data, current);
      // El procesador solo envía muestras al puerto. Su salida de audio es silenciosa.
      source.connect(current.worklet).connect(current.context.destination);
      displayState("active");
      $("live-window").textContent = `8192 muestras · ${precise(current.context.sampleRate)} Hz`;
      showPitch(null, "Esperando señal");
      setMessage("mic-message");
      setMessage("record-message");
    } catch (error) {
      if (session === current) stop(micError(error));
    }
  }

  $("start-mic").addEventListener("click", start);
  $("stop-mic").addEventListener("click", () => stop());
  $("record-mic").addEventListener("click", () => {
    if (!session || recording) return;
    recording = { samples: new Float32Array(session.context.sampleRate * 3), length: 0 };
    $("record-progress").value = 0;
    $("record-progress").hidden = false;
    setMessage("record-message", "Grabando…");
    displayState("active");
  });
  window.addEventListener("pagehide", () => stop());
  return { stop };
}
