// Small helpers shared by the Command, Drive and Report apps.
export async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  const ct = res.headers.get("content-type") || "";
  const body = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok && res.status !== 422) throw new Error((body && body.detail) || res.statusText);
  return body;
}
export function form(obj) {
  const f = new FormData();
  for (const [k, v] of Object.entries(obj)) {
    if (v === undefined || v === null) continue;
    if (Array.isArray(v)) v.forEach((x) => f.append(k, x));
    else f.append(k, v);
  }
  return f;
}
export const $ = (s, el = document) => el.querySelector(s);
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const KIND_ICON = { dark_vehicle: "🚛", hump: "〰", pothole: "🕳", surface: "▦", tape_fail: "⚠", obstruction: "⛔",
  missing_sign: "🚧", damaged_road: "🕳", other: "•" };
export const ago = (ts) => { const h = (Date.now() / 1000 - ts) / 3600; return h < 1 ? `${Math.round(h * 60)} min` : h < 48 ? `${Math.round(h)} h` : `${Math.round(h / 24)} d`; };
export async function fetchFile(url, name) {
  const b = await (await fetch(url)).blob();
  return new File([b], name || url.split("/").pop(), { type: b.type });
}
