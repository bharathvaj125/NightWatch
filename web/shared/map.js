// Shared vector-map helpers for the Command, Drive and Report apps.
// MapLibre GL draws everything on the GPU, so hundreds of stretches and pins
// stay smooth while zooming, rotating and tilting.
import { KIND_ICON } from "/shared/api.js?v=4";

export const ML = window.maplibregl;
export const COLORS = { red: "#f0484a", amber: "#f5a524", green: "#3ccf6e", grey: "#6b7785", blue: "#4aa8ff" };

const OFM = "https://tiles.openfreemap.org/styles/";
const GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
export const FONT = ["Noto Sans Regular"];

const esri = (p) => `https://server.arcgisonline.com/ArcGIS/rest/services/${p}/MapServer/tile/{z}/{y}/{x}`;
const SATELLITE = {
  version: 8, glyphs: GLYPHS,
  sources: {
    sat: { type: "raster", tiles: [esri("World_Imagery")], tileSize: 256, maxzoom: 19,
      attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics" },
    roads: { type: "raster", tiles: [esri("Reference/World_Transportation")], tileSize: 256, maxzoom: 19 },
    labels: { type: "raster", tiles: [esri("Reference/World_Boundaries_and_Places")], tileSize: 256, maxzoom: 19 },
  },
  layers: [
    { id: "sat", type: "raster", source: "sat" },
    { id: "roads", type: "raster", source: "roads", paint: { "raster-opacity": 0.55 } },
    { id: "labels", type: "raster", source: "labels" },
  ],
};

export const BASEMAPS = {
  night: { label: "Night", style: OFM + "dark", dark: true, swatch: "radial-gradient(circle at 30% 30%,#3a4656,#0c0c0c)" },
  day: { label: "Day", style: OFM + "liberty", dark: false, swatch: "radial-gradient(circle at 30% 30%,#fff,#a9d3df)" },
  satellite: { label: "Satellite", style: SATELLITE, dark: true, swatch: "radial-gradient(circle at 30% 30%,#7d8f5a,#24331d)" },
};

export const ll = ([lat, lon]) => [lon, lat];
export const fc = (features) => ({ type: "FeatureCollection", features });

// Hazard state -> pin colour.
export function toneOf(h) {
  if (h.status === "closed") return "green";
  if (["assigned", "fix_reported"].includes(h.status)) return "amber";
  return "red";
}

export function stretchFC(stretches) {
  return fc(stretches.map((s) => ({
    type: "Feature",
    properties: { id: s.id, idx: s.index ?? 0, status: s.status, safe: s.safe_kmh != null ? Math.round(s.safe_kmh) : null,
      posted: s.posted_kmh, km: +(s.start_m / 1000).toFixed(1) },
    geometry: { type: "LineString", coordinates: s.line.map(ll) },
  })));
}

export function hazardFC(hazards) {
  return fc(hazards.filter((h) => h.status !== "rejected").map((h) => ({
    type: "Feature",
    properties: { id: h.id, kind: KIND_ICON[h.kind] ? h.kind : "other", tone: toneOf(h), title: h.title, status: h.status,
      prio: h.priority || 0, urgent: !!(h.owner?.urgent && !["closed", "rejected"].includes(h.status)),
      closed: h.status === "closed" },
    geometry: { type: "Point", coordinates: [h.lon, h.lat] },
  })));
}

// A Google-style teardrop pin with the hazard's icon, drawn once per kind and colour.
export function pinImage(emoji, color) {
  const r = 2, W = 34 * r, H = 44 * r, cx = W / 2, cy = 16 * r, R = 14.5 * r;
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const g = c.getContext("2d");
  g.fillStyle = "rgba(0,0,0,.35)"; g.beginPath(); g.ellipse(cx, H - 3 * r, 6 * r, 2.2 * r, 0, 0, 7); g.fill();
  g.beginPath(); g.moveTo(cx, H - 4 * r);
  g.bezierCurveTo(cx - 4 * r, cy + R * 0.95, cx - R, cy + R * 0.6, cx - R, cy);
  g.arc(cx, cy, R, Math.PI, 0);
  g.bezierCurveTo(cx + R, cy + R * 0.6, cx + 4 * r, cy + R * 0.95, cx, H - 4 * r);
  g.closePath();
  g.fillStyle = color; g.fill(); g.lineWidth = 2 * r; g.strokeStyle = "rgba(255,255,255,.95)"; g.stroke();
  g.beginPath(); g.arc(cx, cy, R - 4 * r, 0, 7); g.fillStyle = "#0b0f14"; g.fill();
  g.font = `${14 * r}px "Segoe UI Emoji","Apple Color Emoji","Noto Color Emoji",system-ui,sans-serif`;
  g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = "#fff"; g.fillText(emoji, cx, cy + r);
  return g.getImageData(0, 0, W, H);
}

// Two rings that expand and fade, like a hazard light. Re-drawn every frame by MapLibre.
export function pulsingDot(map, rgb = "240,72,74", size = 96) {
  return {
    width: size, height: size, data: new Uint8Array(size * size * 4),
    onAdd() { const c = document.createElement("canvas"); c.width = c.height = size; this.ctx = c.getContext("2d", { willReadFrequently: true }); },
    render() {
      const t = (performance.now() % 1800) / 1800, g = this.ctx, h = size / 2;
      g.clearRect(0, 0, size, size);
      for (const k of [t, (t + 0.5) % 1]) {
        g.beginPath(); g.arc(h, h, h * 0.22 + h * 0.74 * k, 0, 7);
        g.strokeStyle = `rgba(${rgb},${(1 - k) * 0.95})`; g.lineWidth = 4; g.stroke();
      }
      this.data = g.getImageData(0, 0, size, size).data;
      map.triggerRepaint();
      return true;
    },
  };
}

// Pins are created on demand: icon-image "pin-<kind>-<tone>" draws itself the first time it is needed.
export function installImages(map, { pulse = true } = {}) {
  map.on("styleimagemissing", (e) => {
    if (map.hasImage(e.id)) return;
    const m = /^pin-([a-z_]+)-([a-z]+)$/.exec(e.id);
    if (m) map.addImage(e.id, pinImage(KIND_ICON[m[1]] || "•", COLORS[m[2]] || COLORS.grey), { pixelRatio: 2 });
    else if (e.id === "pulse" && pulse) map.addImage("pulse", pulsingDot(map), { pixelRatio: 2 });
  });
}

// Our lines go under the basemap's place labels, the way Google keeps town names readable.
export function labelAnchor(map) {
  const ls = map.getStyle().layers;
  return (ls.find((l) => l.type === "symbol") || ls.find((l) => l.id === "labels"))?.id;
}

export function setData(map, id, data) { const s = map.getSource(id); if (s) s.setData(data); }

// 3D buildings for vector basemaps (the Day style already has its own).
export function add3dBuildings(map, dark) {
  if (!map.getSource("openmaptiles") || map.getLayer("building-3d") || map.getLayer("np-bld")) return;
  map.addLayer({ id: "np-bld", type: "fill-extrusion", source: "openmaptiles", "source-layer": "building", minzoom: 14,
    paint: { "fill-extrusion-color": dark ? "#202b38" : "#d9d3c9", "fill-extrusion-opacity": 0.85,
      "fill-extrusion-height": ["coalesce", ["get", "render_height"], 8],
      "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0] } }, labelAnchor(map));
}

// Bottom-left "Layers" button with basemap thumbnails and overlay switches.
export class LayersControl {
  constructor({ base, onBase, toggles = [] }) { this.base = base; this.onBase = onBase; this.toggles = toggles; }
  onAdd() {
    const el = (this.el = document.createElement("div"));
    el.className = "maplibregl-ctrl np-layers";
    el.innerHTML = `<button class="np-layers-btn" type="button" title="Map type and layers" aria-expanded="false">
        <span class="np-sw"></span><span class="np-lbl">Layers</span></button>
      <div class="np-layers-pop" hidden>
        <div class="np-bases">${Object.entries(BASEMAPS).map(([k, b]) => `<button type="button" data-b="${k}"><span class="np-sw" style="background:${b.swatch}"></span>${b.label}</button>`).join("")}</div>
        ${this.toggles.length ? `<div class="np-tog">${this.toggles.map((t) => `<label><input type="checkbox" data-t="${t.id}" ${t.on ? "checked" : ""}> ${t.label}</label>`).join("")}</div>` : ""}
      </div>`;
    const btn = el.querySelector(".np-layers-btn"), pop = el.querySelector(".np-layers-pop");
    btn.onclick = () => { pop.hidden = !pop.hidden; btn.setAttribute("aria-expanded", String(!pop.hidden)); };
    el.querySelectorAll("[data-b]").forEach((b) => b.onclick = () => { this.base = b.dataset.b; this.paint(); this.onBase(this.base); });
    el.querySelectorAll("[data-t]").forEach((c) => c.onchange = () => this.toggles.find((t) => t.id === c.dataset.t).onChange(c.checked));
    document.addEventListener("click", (e) => { if (!el.contains(e.target)) { pop.hidden = true; btn.setAttribute("aria-expanded", "false"); } });
    this.paint();
    return el;
  }
  paint() {
    // Like Google: the button previews the map type you would switch to.
    this.el.querySelector(".np-layers-btn .np-sw").style.background = BASEMAPS[this.base === "satellite" ? "night" : "satellite"].swatch;
    this.el.querySelectorAll("[data-b]").forEach((b) => b.classList.toggle("on", b.dataset.b === this.base));
  }
  onRemove() { this.el.remove(); }
}

// Small round map buttons (3D, recentre) that sit with the zoom buttons.
export class ButtonControl {
  constructor(buttons) { this.buttons = buttons; }
  onAdd() {
    const el = (this.el = document.createElement("div"));
    el.className = "maplibregl-ctrl maplibregl-ctrl-group";
    for (const b of this.buttons) {
      const x = document.createElement("button"); x.type = "button"; x.className = "np-btn " + (b.cls || "");
      x.title = b.title; x.innerHTML = b.html; x.onclick = () => b.onClick(x); el.appendChild(x);
    }
    return el;
  }
  onRemove() { this.el.remove(); }
}

// Circle polygon (for GPS accuracy), radius in metres.
export function circle([lon, lat], r, n = 48) {
  const pts = [], dLat = r / 111320, dLon = r / (111320 * Math.cos((lat * Math.PI) / 180));
  for (let i = 0; i <= n; i++) { const a = (i / n) * 2 * Math.PI; pts.push([lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]); }
  return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [pts] } };
}

export function boundsOf(coords) {
  const b = new ML.LngLatBounds(coords[0], coords[0]);
  for (const c of coords) b.extend(c);
  return b;
}
