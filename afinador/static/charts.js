import { $, node, number, precise, signed, statusText, windowLabel } from "./ui.js";

const SHORT = "#176d5c";
const LONG = "#ae542c";

function setup(canvas) {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  if (w < 40 || h < 40) return null;
  const dpr = Math.min(window.devicePixelRatio || 1, 3);
  const ctx = canvas.getContext("2d");
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  ctx.scale(dpr, dpr);
  ctx.fillStyle = "#fbfdfb";
  ctx.fillRect(0, 0, w, h);
  ctx.font = "12px Segoe UI, system-ui, sans-serif";
  return { ctx, w, h };
}

export function drawWaveform(canvas, audio, center) {
  const frame = setup(canvas);
  if (!frame) return;
  const { ctx, w, h } = frame;
  const x = (sample) => sample * w / audio.samples;
  const y = (amplitude) => h * (0.5 - amplitude * 0.45);

  for (const [size, color] of [[32768, "#ae542c20"], [8192, "#2c9a6260"]]) {
    const start = center - size / 2;
    const stop = center + size / 2;
    if (start < 0 || stop > audio.samples) continue;
    ctx.fillStyle = color;
    ctx.fillRect(x(start), 0, x(size), h);
  }
  ctx.strokeStyle = "#b8c8bc";
  ctx.beginPath();
  ctx.moveTo(0, h / 2);
  ctx.lineTo(w, h / 2);
  ctx.stroke();

  const { step, min, max } = audio.waveform;
  const blockX = (index) => Math.min(w, x((index + 0.5) * step));
  ctx.fillStyle = "#257459be";
  ctx.strokeStyle = "#257459";
  ctx.lineWidth = 0.7;
  ctx.beginPath();
  ctx.moveTo(0, y(max[0]));
  max.forEach((value, i) => ctx.lineTo(blockX(i), y(value)));
  ctx.lineTo(w, y(max[max.length - 1]));
  ctx.lineTo(w, y(min[min.length - 1]));
  for (let i = min.length - 1; i >= 0; i--) ctx.lineTo(blockX(i), y(min[i]));
  ctx.lineTo(0, y(min[0]));
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.strokeStyle = "#184437";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(x(center), 0);
  ctx.lineTo(x(center), h);
  ctx.stroke();
}

export function connectWaveform(prefix, getAudio, onChange) {
  const canvas = $(`${prefix}-waveform`);
  const slider = $(`${prefix}-center`);
  const output = $(`${prefix}-center-position`);
  function render() {
    const audio = getAudio();
    if (!audio) return;
    const center = Number(slider.value);
    output.textContent = `${precise(center / audio.rate)} s · muestra ${center.toLocaleString("es-CO")}`;
    slider.setAttribute("aria-valuetext", output.textContent);
    drawWaveform(canvas, audio, center);
  }
  slider.addEventListener("input", () => {
    render();
    onChange(false);
  });
  slider.addEventListener("change", () => onChange(true));
  canvas.addEventListener("click", (event) => {
    const audio = getAudio();
    if (!audio) return;
    const rect = canvas.getBoundingClientRect();
    const target = Math.round((event.clientX - rect.left) / rect.width * audio.samples);
    slider.value = Math.min(Number(slider.max), Math.max(Number(slider.min), target));
    render();
    onChange(true);
  });
  new ResizeObserver(render).observe(canvas);
  return (audio) => {
    slider.min = audio.center_min;
    slider.max = audio.center_max;
    slider.step = 1;
    slider.value = audio.center;
    slider.disabled = audio.center_min === audio.center_max;
    render();
  };
}

export function drawSpectrum(canvas, audio) {
  const frame = setup(canvas);
  if (!frame) return;
  const { ctx, w, h } = frame;
  const left = 46, right = w - 19, top = 26, bottom = h - 39;
  const limit = Math.min(4000, audio.rate / 2);
  const x = (hz) => left + (right - left) * hz / limit;
  const y = (db) => bottom - (bottom - top) * (db + 100) / 103;

  ctx.fillStyle = "#eaf3ed";
  ctx.fillRect(x(100), top, Math.max(0, x(Math.min(1200, limit)) - x(100)), bottom - top);
  ctx.textAlign = "right";
  for (let db = -100; db <= 0; db += 20) {
    const row = y(db);
    ctx.strokeStyle = "#dce6df";
    ctx.beginPath();
    ctx.moveTo(left, row);
    ctx.lineTo(right, row);
    ctx.stroke();
    ctx.fillStyle = "#435a50";
    ctx.fillText(String(db), left - 7, row + 4);
  }
  ctx.textAlign = "center";
  const tick = w > 680 ? 500 : 1000;
  for (let hz = 0; hz <= limit; hz += tick) ctx.fillText(String(hz), x(hz), bottom + 17);
  ctx.fillText("Frecuencia (Hz)", (left + right) / 2, h - 7);
  ctx.textAlign = "left";
  ctx.fillText("dBFS", 8, 15);

  let plotted = false;
  for (const [size, color] of [[8192, SHORT], [32768, LONG]]) {
    const result = audio.windows[size];
    if (!result.spectrum_db) continue;
    plotted = true;
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, right - left, bottom - top + 1);
    ctx.clip();
    ctx.lineWidth = size === 8192 ? 1.8 : 1.2;
    ctx.strokeStyle = color;
    ctx.beginPath();
    result.spectrum_db.forEach((db, index) => {
      const px = x(index * result.bin_hz);
      if (index === 0) ctx.moveTo(px, y(db));
      else ctx.lineTo(px, y(db));
    });
    ctx.stroke();
    if (result.pitch) {
      const hz = result.pitch.frequency_hz;
      const peak = result.spectrum_db[Math.round(hz / result.bin_hz)];
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x(hz), y(peak), 3.6, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }
  if (plotted) {
    const labelX = Math.max(left, w - 186);
    ctx.fillStyle = SHORT;
    ctx.fillText("8192 muestras", labelX, 15);
    ctx.fillStyle = LONG;
    ctx.fillText("32 768 muestras", labelX + 86, 15);
  } else {
    ctx.textAlign = "center";
    ctx.fillStyle = "#435a50";
    ctx.fillText("Muestras insuficientes para calcular la FFT.", (left + right) / 2, h / 2);
  }
}

export function showWindows(container, audio, onDownload, pending = false) {
  container.replaceChildren(...Object.values(audio.windows).map((result) => {
    const card = node("div", "", "window-card");
    const pitch = result.pitch;
    const description = pitch ? `${pitch.note} · ${number(pitch.frequency_hz)} Hz` : statusText[result.status];
    card.append(node("h3", `${windowLabel(result.size)} muestras`), node("p", description, "window-pitch"));
    const detail = [`Δf ${precise(result.bin_hz)} Hz`, `${number(1000 * result.size / audio.rate)} ms`];
    if (pitch) detail.push(`${signed(pitch.cents)} cents`);
    card.append(node("p", detail.join(" · ")));
    if (result.start !== undefined) {
      const button = node("button", "Descargar recorte", "button secondary small");
      button.type = "button";
      button.disabled = pending;
      button.setAttribute("aria-label", `Descargar recorte de ${windowLabel(result.size)} muestras`);
      button.addEventListener("click", () => onDownload(result.size));
      card.append(button);
    }
    return card;
  }));
}
