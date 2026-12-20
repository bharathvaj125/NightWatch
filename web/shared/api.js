// Small helpers shared by the Command, Drive and Report apps.
import { icon, KIND_NAME } from "/shared/icons.js?v=1";
export { icon };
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
export const KIND_ICON = Object.fromEntries(Object.entries(KIND_NAME).map(([k, n]) => [k, icon(n)]));
export const ago = (ts) => { const h = (Date.now() / 1000 - ts) / 3600; return h < 1 ? `${Math.round(h * 60)} min` : h < 48 ? `${Math.round(h)} h` : `${Math.round(h / 24)} d`; };
export async function fetchFile(url, name) {
  const b = await (await fetch(url)).blob();
  return new File([b], name || url.split("/").pop(), { type: b.type });
}
export function toast(msg, kind = "") {
  let box = document.getElementById("toasts");
  if (!box) { box = document.createElement("div"); box.id = "toasts"; document.body.appendChild(box); }
  const t = document.createElement("div"); t.className = "toast " + kind; t.textContent = msg; box.appendChild(t);
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 300); }, kind === "err" ? 5000 : 3000);
}
export const fmtDist = (m) => (m >= 1000 ? `${(m / 1000).toFixed(m >= 10000 ? 0 : 1)} km` : `${Math.round(m / 10) * 10} m`);
// Ring gauge for a 0-100 score; call animateGauges(container) after inserting it.
export function gauge(score, verdict, size = 72) {
  const c = { PASS: "#3ccf6e", WARN: "#f5a524", FAIL: "#f0484a" }[verdict] || "#6b7785", h = size / 2, r = h - 9, L = 2 * Math.PI * r;
  const k = Math.max(0, Math.min(1, (score ?? 0) / 100));
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><circle cx="${h}" cy="${h}" r="${r}" fill="none" stroke="#243040" stroke-width="7"/>
    <circle class="g-arc" cx="${h}" cy="${h}" r="${r}" fill="none" stroke="${c}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${L}" stroke-dashoffset="${L}"
      transform="rotate(-90 ${h} ${h})" style="transition:stroke-dashoffset 1.1s cubic-bezier(.2,.7,.2,1)" data-to="${L * (1 - k)}"/>
    <text x="${h}" y="${h + 6}" text-anchor="middle" fill="#e6edf3" font-size="${Math.round(size / 4.2)}" font-weight="800">${score != null ? Math.round(score) : "–"}</text></svg>`;
}
export const animateGauges = (el) => requestAnimationFrame(() => requestAnimationFrame(() => el.querySelectorAll(".g-arc").forEach((a) => (a.style.strokeDashoffset = a.dataset.to))));
