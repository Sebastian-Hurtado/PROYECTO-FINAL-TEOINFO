export const $ = (id) => document.getElementById(id);

const decimals = new Intl.NumberFormat("es-CO", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const spacing = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 3 });
export const number = (value) => value == null ? "—" : decimals.format(value);
export const precise = (value) => spacing.format(value);
export const windowLabel = (size) => size === 8192 ? "8192" : "32 768";
export const capitalize = (text) => text[0].toUpperCase() + text.slice(1);
export const signed = (value) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${number(Math.abs(value))}`;

export const statusText = {
  silencio: "Silencio o señal muy débil",
  sin_pico: "Sin pico en el intervalo de búsqueda",
  muestras_insuficientes: "Muestras insuficientes",
};

export function setMessage(id, text = "", state = "") {
  const node = $(id);
  node.textContent = text;
  node.hidden = !text;
  node.dataset.state = state;
}

export function node(tag, text = "", className = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

export async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("No se pudo conectar al servidor local. Revisa que el afinador esté abierto.");
  }
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    const error = new Error(details.error || `La operación no se completó (HTTP ${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return response;
}

export async function getJSON(path, options) {
  return (await request(path, options)).json();
}

export function putJSON(data) {
  return { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

export function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = node("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

export async function downloadFile(path, name) {
  const response = await request(path);
  downloadBlob(await response.blob(), name);
}

export function tableRow(values) {
  const row = node("tr");
  row.append(...values.map((value) => value instanceof HTMLElement ? value : node("td", String(value ?? "—"))));
  return row;
}

export function readNumber(input, label) {
  const value = input.value.trim().replace(/^−/, "-").replace(",", ".");
  if (!value) return null;
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value) || !Number.isFinite(Number(value))) {
    input.focus();
    throw new Error(`Ingresa un número válido en ${label}.`);
  }
  return Number(value);
}
