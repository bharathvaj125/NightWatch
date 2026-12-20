// Shared vector-map helpers for the Command, Drive and Report apps.
// MapLibre GL draws everything on the GPU, so hundreds of stretches and pins
// stay smooth while zooming, rotating and tilting.
import { PATHS, KIND_NAME } from "/shared/icons.js?v=1";

export const ML = window.maplibregl;
// Google's own palette: traffic green / orange / red, link blue.
export const COLORS = { red: "#ea4335", amber: "#f57c00", green: "#34a853", grey: "#80868b", blue: "#1a73e8" };

// CARTO basemaps (free, no key). Voyager is the clean light map that looks most like Google Maps.
const CARTO = "https://basemaps.cartocdn.com/gl/";
const GLYPHS = "https://tiles.basemaps.cartocdn.com/fonts/{fontstack}/{range}.pbf";
export const FONT = ["Montserrat Medium", "Open Sans Regular", "Noto Sans Regular", "Noto Sans CJK JP Regular"];
export const FONT_BOLD = ["Montserrat SemiBold", "Open Sans Bold", "Noto Sans Regular", "Noto Sans CJK JP Regular"];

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
  map: { label: "Map", style: CARTO + "voyager-gl-style/style.json", dark: false, swatch: "linear-gradient(135deg,#f5f1e8 0 45%,#fbd38d 45% 52%,#f5f1e8 52% 70%,#aad3df 70%)" },
  satellite: { label: "Satellite", style: SATELLITE, dark: true, swatch: "radial-gradient(circle at 30% 30%,#7d8f5a,#24331d)" },
  night: { label: "Night", style: CARTO + "dark-matter-gl-style/style.json", dark: true, swatch: "radial-gradient(circle at 30% 30%,#3a4656,#0c0c0c)" },
};
export const savedBase = (fallback = "map") => (BASEMAPS[localStorage.np_map] ? localStorage.np_map : fallback);
export function rememberBase(name) { localStorage.np_map = name; document.body.classList.toggle("map-dark", !!BASEMAPS[name]?.dark); }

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
    properties: { id: h.id, kind: KIND_NAME[h.kind] ? h.kind : "other", tone: toneOf(h), title: h.title, status: h.status,
      prio: h.priority || 0, urgent: !!(h.owner?.urgent && !["closed", "rejected"].includes(h.status)),
      closed: h.status === "closed" },
    geometry: { type: "Point", coordinates: [h.lon, h.lat] },
  })));
}

// Draw one of our line icons centred on (x, y).
function drawIcon(g, name, x, y, size, color) {
  g.save(); g.translate(x - size / 2, y - size / 2); g.scale(size / 24, size / 24);
  g.strokeStyle = color; g.lineWidth = 2.4; g.lineCap = g.lineJoin = "round"; g.stroke(new Path2D(PATHS[name])); g.restore();
}

// The one big marker: a Google-style teardrop, used only for the selected hazard.
export function pinImage(name, color) {
  const r = 2, W = 28 * r, H = 38 * r, cx = W / 2, cy = 13 * r, R = 11.5 * r;
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const g = c.getContext("2d");
  g.fillStyle = "rgba(0,0,0,.25)"; g.beginPath(); g.ellipse(cx, H - 2.5 * r, 4.5 * r, 1.6 * r, 0, 0, 7); g.fill();
  g.beginPath(); g.moveTo(cx, H - 3 * r);
  g.bezierCurveTo(cx - 3 * r, cy + R * 0.95, cx - R, cy + R * 0.6, cx - R, cy);
  g.arc(cx, cy, R, Math.PI, 0);
  g.bezierCurveTo(cx + R, cy + R * 0.6, cx + 3 * r, cy + R * 0.95, cx, H - 3 * r);
  g.closePath();
  g.fillStyle = color; g.fill(); g.lineWidth = 1.5 * r; g.strokeStyle = "rgba(0,0,0,.18)"; g.stroke();
  g.beginPath(); g.arc(cx, cy, R - 3 * r, 0, 7); g.fillStyle = "#fff"; g.fill();
  drawIcon(g, name, cx, cy, 12.5 * r, color);
  return g.getImageData(0, 0, W, H);
}

// Small round badge with the hazard's icon, shown only when zoomed in close.
export function badgeImage(name, color) {
  const r = 2, S = 22 * r, h = S / 2;
  const c = document.createElement("canvas"); c.width = c.height = S;
  const g = c.getContext("2d");
  g.beginPath(); g.arc(h, h + 0.6 * r, h - 1.2 * r, 0, 7); g.fillStyle = "rgba(0,0,0,.22)"; g.fill();
  g.beginPath(); g.arc(h, h, h - 1.5 * r, 0, 7); g.fillStyle = "#fff"; g.fill();
  g.beginPath(); g.arc(h, h, h - 3.2 * r, 0, 7); g.fillStyle = color; g.fill();
  drawIcon(g, name, h, h, 11.5 * r, "#fff");
  return g.getImageData(0, 0, S, S);
}

// Two rings that expand and fade, like a hazard light. Re-drawn every frame by MapLibre.
export function pulsingDot(map, rgb = "234,67,53", size = 56) {
  return {
    width: size, height: size, data: new Uint8Array(size * size * 4),
    onAdd() { const c = document.createElement("canvas"); c.width = c.height = size; this.ctx = c.getContext("2d", { willReadFrequently: true }); },
    render() {
      const t = (performance.now() % 1800) / 1800, g = this.ctx, h = size / 2;
      g.clearRect(0, 0, size, size);
      for (const k of [t, (t + 0.5) % 1]) {
        g.beginPath(); g.arc(h, h, h * 0.3 + h * 0.66 * k, 0, 7);
        g.strokeStyle = `rgba(${rgb},${(1 - k) * 0.8})`; g.lineWidth = 2.5; g.stroke();
      }
      this.data = g.getImageData(0, 0, size, size).data;
      map.triggerRepaint();
      return true;
    },
  };
}

// Markers are created on demand: icon-image "pin-<kind>-<tone>" / "badge-<kind>-<tone>" draws itself the first time.
export function installImages(map, { pulse = true } = {}) {
  map.on("styleimagemissing", (e) => {
    if (map.hasImage(e.id)) return;
    const m = /^(pin|badge)-([a-z_]+)-([a-z]+)$/.exec(e.id);
    if (m) map.addImage(e.id, (m[1] === "pin" ? pinImage : badgeImage)(KIND_NAME[m[2]] || "dot", COLORS[m[3]] || COLORS.grey), { pixelRatio: 2 });
    else if (e.id === "pulse" && pulse) map.addImage("pulse", pulsingDot(map), { pixelRatio: 2 });
  });
}

// Our lines go under the basemap's place labels, the way Google keeps town names readable.
export function labelAnchor(map) {
  const ls = map.getStyle().layers;
  // The first label above the last road / area layer (some styles put a water label low in the stack).
  const lastShape = ls.findLastIndex((l) => l.type === "line" || l.type === "fill" || l.type === "fill-extrusion");
  return (ls.slice(lastShape + 1).find((l) => l.type === "symbol") || ls.find((l) => l.id === "labels"))?.id;
}

export function setData(map, id, data) { const s = map.getSource(id); if (s) s.setData(data); }

// 3D buildings, extruded from the basemap's own building footprints.
export function add3dBuildings(map, dark) {
  if (map.getLayer("np-bld")) return;
  const b = map.getStyle().layers.find((l) => l.type === "fill" && /building/.test(l.id) && l["source-layer"]);
  if (!b) return;
  map.addLayer({ id: "np-bld", type: "fill-extrusion", source: b.source, "source-layer": b["source-layer"], minzoom: 14,
    paint: { "fill-extrusion-color": dark ? "#2a3440" : "#e6dfd4", "fill-extrusion-opacity": 0.9,
      "fill-extrusion-height": ["coalesce", ["get", "render_height"], ["get", "height"], 9],
      "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], ["get", "min_height"], 0] } }, labelAnchor(map));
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
    this.el.querySelector(".np-layers-btn .np-sw").style.background = BASEMAPS[this.base === "satellite" ? "map" : "satellite"].swatch;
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
