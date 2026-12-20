import { icon, api, form, $, esc, KIND_ICON, ago, fetchFile, toast, fmtDist, gauge, animateGauges } from "/shared/api.js?v=5";
import { ML, COLORS, BASEMAPS, FONT_BOLD, ll, fc, stretchFC, hazardFC, toneOf, installImages, labelAnchor, setData, add3dBuildings,
  LayersControl, ButtonControl, boundsOf, savedBase, rememberBase } from "/shared/map.js?v=8";

const S = { cfg: null, routes: [], route: null, hazards: [], stretches: [], network: { segments: [], roads: [] }, tab: "queue", chat: [], busy: false,
  base: savedBase("map"), heat: false, pins: true, km: true, threeD: false,
  selH: null, selS: null, filter: "all", fitDone: true, profHover: null, acct: null, scope: "mine", ver: null, lastId: null, touring: false };
const STATUS_TEXT = { open: "Open", confirmed: "Confirmed", assigned: "Assigned", fix_reported: "Fix reported", closed: "Verified fixed", reopened: "Reopened", rejected: "Rejected" };
const SHORT = { dark_vehicle: "Dark trucks", hump: "Humps", pothole: "Potholes", surface: "Rough road", tape_fail: "Bad tape",
  obstruction: "Obstructions", missing_sign: "Signs", damaged_road: "Broken road", other: "Other" };
// Why each kind matters to the driver coming up behind.
const WHY = { dark_vehicle: "Drivers on low beam will not see it in time to stop.", hump: "Drivers meet it without warning and brake hard.",
  pothole: "Drivers swerve or lose control when they hit it at speed.", surface: "Broken surface takes away grip and control.",
  tape_fail: "Its tape is too dim for drivers behind to see.", obstruction: "It blocks the lane and is hard to see at night.",
  missing_sign: "Drivers get no warning of what is ahead.", damaged_road: "Drivers swerve or lose control when they hit it at speed." };
// Measurement names in plain words. Anything not listed is shown as it was recorded.
const ATTR = { conspicuity: ["Tape brightness", (v) => `${Math.round(v * 100)}% of a good rear`], seeing_m: ["Drivers see it from", (v) => `${Math.round(v)} m`],
  camera_first_seen_m: ["Dashcam saw it from", (v) => `${Math.round(v)} m`], side: ["Side of road", (v) => v], peak_g: ["Jolt", (v) => `${(+v).toFixed(2)} g`],
  score: ["Tape score", (v) => `${Math.round(v)} / 100`], note: ["Note", (v) => v || "-"], marked: ["Marked", (v) => (v ? "yes" : "no")] };
const HIDE = new Set(["darkness", "trust"]);
const ROUND = { "line-cap": "round", "line-join": "round" };
const zw = (a, b, c) => ["interpolate", ["exponential", 1.5], ["zoom"], 7, a, 12, b, 17, c];
const pt = (c, props = {}) => ({ type: "Feature", properties: props, geometry: { type: "Point", coordinates: c } });
// A 200 m piece is less than a pixel when the whole state is in view, so unsafe pieces are drawn wider there and on top.
const worse = (bad, ok) => ["match", ["get", "status"], "red", bad, "amber", (bad + ok) / 2, ok];
const ROUND_WORST = { "line-cap": "round", "line-join": "round", "line-sort-key": ["match", ["get", "status"], "red", 2, "amber", 1, 0] };
const STATUS_COLOR = ["match", ["get", "status"], "red", COLORS.red, "amber", COLORS.amber, COLORS.green];
const TONE_COLOR = ["match", ["get", "tone"], "red", COLORS.red, "amber", COLORS.amber, "green", COLORS.green, COLORS.grey];
const HZ_LAYERS = ["hz-dot", "hz-badge"];

// Short road label for lists: "NH-48", or "Salem–Madurai" when no single highway number covers the road.
function roadName(id) {
  const r = S.routes.find((x) => x.id === id); if (!r) return "";
  const m = /^(NH-\d+)/.exec(r.name); if (m) return m[1];
  const t = r.name.replace(/\s*\(.*\)$/, "").split(" – ");
  return t.length > 1 ? `${t[0]}–${t.at(-1)}` : r.name;
}

// ================================================================= map
const M = !!ML;
const HAD_HASH = !!location.hash; // a shared link keeps its view; otherwise open on the whole state
rememberBase(S.base);
const map = M ? new ML.Map({ container: "map", style: BASEMAPS[S.base].style, center: [78.6, 10.9], zoom: 6.4, hash: true,
  attributionControl: false, maxPitch: 75, fadeDuration: 120 }) : null;

if (M) {
  map.addControl(new ML.AttributionControl({ compact: true }), "bottom-right");
  map.addControl(new ML.NavigationControl({ visualizePitch: true }), "top-right");
  map.addControl(new ML.GeolocateControl({ positionOptions: { enableHighAccuracy: true }, trackUserLocation: true }), "top-right");
  map.addControl(new ML.FullscreenControl({ container: $("#mapwrap") }), "top-right");
  map.addControl(new ButtonControl([{ title: "Tilt to 3D (or right-drag to rotate)", html: "3D", onClick: toggle3d }]), "top-right");
  map.addControl(new ML.ScaleControl({ unit: "metric" }), "bottom-right");
  map.addControl(new LayersControl({ base: S.base, onBase: setBase, toggles: [
    { id: "pins", label: "Hazards", on: true, onChange: (v) => { S.pins = v; vis(); } },
    { id: "heat", label: "Hazard heatmap", on: false, onChange: (v) => { S.heat = v; vis(); } },
    { id: "km", label: "Kilometre markers", on: true, onChange: (v) => { S.km = v; vis(); } },
    { id: "profile", label: "Speed profile", on: true, onChange: (v) => { $("#profile").hidden = !v; $("#mapwrap").classList.toggle("with-profile", v); if (v) drawProfile(); } },
  ] }), "bottom-left");
  installImages(map);
  map.on("style.load", () => { addOverlays(); if (S.threeD) add3dBuildings(map, BASEMAPS[S.base].dark); });
  if (innerWidth < 860) map.on("load", () => document.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"));
  bindMapEvents();
  window.npMap = map; // handy from the browser console
} else {
  $("#map").innerHTML = '<div class="card" style="margin:90px auto;max-width:360px">The map library could not load (no internet?). The list and tools on the right still work.</div>';
}

function setBase(name) {
  S.base = name; rememberBase(name); themeMeta();
  map.setStyle(BASEMAPS[name].style, { diff: false });
  drawProfile();
}
// The whole Command screen follows the map: light panels on the Map style, dark on Night and Satellite.
function themeMeta() {
  const m = document.querySelector('meta[name="theme-color"]');
  if (m) m.content = document.body.classList.contains("map-dark") ? "#0b0f14" : "#ffffff";
}
themeMeta();
const cssVar = (k, d) => getComputedStyle(document.body).getPropertyValue(k).trim() || d;

function toggle3d(btn) {
  S.threeD = !S.threeD; btn.classList.toggle("on", S.threeD);
  if (S.threeD) add3dBuildings(map, BASEMAPS[S.base].dark); else if (map.getLayer("np-bld")) map.removeLayer("np-bld");
  map.easeTo({ pitch: S.threeD ? 62 : 0, bearing: S.threeD ? -20 : 0, duration: 1400 });
}

const routesFC = () => fc(S.routes.map((r) => ({ type: "Feature", properties: { id: r.id, name: r.name }, geometry: { type: "LineString", coordinates: r.line.map(ll) } })));
const netFC = () => fc(S.network.segments.map((g, i) => ({ type: "Feature", properties: { i, route: g.route_id, status: g.status },
  geometry: { type: "LineString", coordinates: g.line.map(ll) } })));
const kmFC = () => fc(S.stretches.filter((s) => s.start_m % 1000 === 0 && s.start_m > 0)
  .map((s) => pt(ll(s.line[0]), { label: `${s.start_m / 1000} km`, major: s.start_m % 5000 === 0 })));

function addOverlays() {
  if (map.getSource("stretches")) return;
  const before = labelAnchor(map), dark = BASEMAPS[S.base].dark, ink = dark ? "#000" : "#fff";
  map.addSource("routes", { type: "geojson", data: routesFC() });
  map.addSource("network", { type: "geojson", data: netFC(), tolerance: 0 });
  map.addSource("stretches", { type: "geojson", data: stretchFC(S.stretches), promoteId: "id", tolerance: 0 });
  map.addSource("hazards", { type: "geojson", data: hazardFC(S.hazards), cluster: true, clusterMaxZoom: 11, clusterRadius: 38,
    clusterProperties: { urgent: ["+", ["case", ["get", "urgent"], 1, 0]] } });
  map.addSource("heat", { type: "geojson", data: hazardFC(S.hazards.filter((h) => h.status !== "closed")) });
  map.addSource("km", { type: "geojson", data: kmFC() });
  map.addSource("cursor", { type: "geojson", data: fc([]) });
  const other = ["!=", ["get", "route"], S.route || ""];

  // The chosen road gets a soft blue band underneath, like a selected route in Google Maps.
  map.addLayer({ id: "route-sel", type: "line", source: "routes", layout: ROUND, filter: ["==", ["get", "id"], S.route || ""],
    paint: { "line-color": COLORS.blue, "line-opacity": dark ? 0.45 : 0.25, "line-width": zw(8, 15, 32) } }, before);
  // Every other road in the state: thin traffic-style lines (green / orange / red by safe speed).
  map.addLayer({ id: "net-case", type: "line", source: "network", layout: ROUND, filter: other,
    paint: { "line-color": ink, "line-opacity": dark ? 0.6 : 0.95, "line-width": zw(3.6, 6, 13) } }, before);
  map.addLayer({ id: "net-line", type: "line", source: "network", layout: ROUND_WORST, filter: other,
    paint: { "line-color": STATUS_COLOR, "line-width": zw(worse(6, 2), worse(6, 3.8), 9) } }, before);
  map.addLayer({ id: "st-casing", type: "line", source: "stretches", layout: ROUND,
    paint: { "line-color": ink, "line-opacity": dark ? 0.7 : 0.95, "line-width": zw(4.4, 7.5, 16) } }, before);
  const hov = (a, b) => ["case", ["boolean", ["feature-state", "hover"], false], b, a];
  map.addLayer({ id: "st-line", type: "line", source: "stretches", layout: ROUND_WORST,
    paint: { "line-color": STATUS_COLOR, "line-width": zw(hov(worse(6.5, 2.6), 7), hov(worse(6.5, 4.8), 8), hov(11, 16)) } }, before);
  map.addLayer({ id: "st-sel", type: "line", source: "stretches", layout: ROUND, filter: ["==", ["get", "id"], S.selS || ""],
    paint: { "line-color": COLORS.blue, "line-width": 2.5, "line-gap-width": zw(4, 7, 16) } }, before);
  map.addLayer({ id: "km-dot", type: "circle", source: "km", minzoom: 12,
    paint: { "circle-radius": 2.5, "circle-color": "#fff", "circle-stroke-color": "#5f6368", "circle-stroke-width": 1.2 } });
  for (const [id, major, minzoom] of [["km-major", true, 11], ["km-minor", false, 13.5]])
    map.addLayer({ id, type: "symbol", source: "km", minzoom, filter: ["==", ["get", "major"], major],
      layout: { "text-field": ["get", "label"], "text-font": FONT_BOLD, "text-size": major ? 11 : 10, "text-anchor": "left", "text-offset": [0.6, 0] },
      paint: { "text-color": dark ? "#e8eaed" : "#3c4043", "text-halo-color": dark ? "#000" : "#fff", "text-halo-width": 1.4 } });
  map.addLayer({ id: "heat", type: "heatmap", source: "heat", maxzoom: 17,
    paint: { "heatmap-weight": ["interpolate", ["linear"], ["get", "prio"], 0, 0.25, 80, 1],
      "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 6, 1, 15, 2.5],
      "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 6, 12, 15, 40],
      "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(0,0,0,0)", 0.2, "rgba(26,115,232,.4)", 0.45, "#fbbc04", 0.75, "#ea4335", 1, "#a50e0e"],
      "heatmap-opacity": 0.8 } });
  // Hazards: grouped into small counters when zoomed out, small coloured dots in between, icon badges up close.
  map.addLayer({ id: "hz-cluster", type: "circle", source: "hazards", filter: ["has", "point_count"],
    paint: { "circle-color": dark ? "#263241" : "#fff", "circle-radius": ["step", ["get", "point_count"], 11, 10, 14, 30, 17],
      "circle-stroke-width": 2.5, "circle-stroke-color": ["case", [">", ["get", "urgent"], 0], COLORS.red, dark ? "#8ab4f8" : COLORS.blue] } });
  map.addLayer({ id: "hz-cluster-n", type: "symbol", source: "hazards", filter: ["has", "point_count"],
    layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": FONT_BOLD, "text-size": 11, "text-allow-overlap": true },
    paint: { "text-color": dark ? "#fff" : "#202124" } });
  map.addLayer({ id: "hz-pulse", type: "symbol", source: "hazards", filter: ["all", ["!", ["has", "point_count"]], ["get", "urgent"]],
    layout: { "icon-image": "pulse", "icon-allow-overlap": true, "icon-ignore-placement": true } });
  map.addLayer({ id: "hz-dot", type: "circle", source: "hazards", maxzoom: 13.5, filter: ["!", ["has", "point_count"]],
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 4, 13, 6], "circle-color": TONE_COLOR,
      "circle-stroke-color": "#fff", "circle-stroke-width": 1.6, "circle-opacity": ["case", ["get", "closed"], 0.6, 1],
      "circle-stroke-opacity": ["case", ["get", "closed"], 0.6, 1] } });
  map.addLayer({ id: "hz-badge", type: "symbol", source: "hazards", minzoom: 13.5, filter: ["!", ["has", "point_count"]],
    layout: { "icon-image": ["concat", "badge-", ["get", "kind"], "-", ["get", "tone"]], "icon-allow-overlap": true,
      "icon-size": ["interpolate", ["linear"], ["zoom"], 13.5, 0.85, 17, 1.05], "symbol-sort-key": ["get", "prio"] },
    paint: { "icon-opacity": ["case", ["get", "closed"], 0.6, 1] } });
  map.addLayer({ id: "hz-sel", type: "symbol", source: "hazards", filter: ["==", ["get", "id"], S.selH ?? -1],
    layout: { "icon-image": ["concat", "pin-", ["get", "kind"], "-", ["get", "tone"]], "icon-anchor": "bottom",
      "icon-allow-overlap": true, "icon-ignore-placement": true } });
  map.addLayer({ id: "cursor", type: "circle", source: "cursor",
    paint: { "circle-radius": 8, "circle-color": "rgba(26,115,232,.25)", "circle-stroke-color": COLORS.blue, "circle-stroke-width": 2.5 } });
  vis();
}

function vis() {
  if (!M || !map.getLayer("hz-dot")) return;
  const v = (on) => (on ? "visible" : "none");
  for (const id of ["hz-cluster", "hz-cluster-n", "hz-pulse", "hz-dot", "hz-badge", "hz-sel"]) map.setLayoutProperty(id, "visibility", v(S.pins));
  map.setLayoutProperty("heat", "visibility", v(S.heat));
  for (const id of ["km-dot", "km-major", "km-minor"]) map.setLayoutProperty(id, "visibility", v(S.km));
}

function updateSources() {
  if (!M || !map.getSource("stretches")) return;
  setData(map, "routes", routesFC());
  setData(map, "network", netFC());
  setData(map, "stretches", stretchFC(S.stretches));
  setData(map, "hazards", hazardFC(S.hazards));
  setData(map, "heat", hazardFC(S.hazards.filter((h) => h.status !== "closed")));
  setData(map, "km", kmFC());
  const other = ["!=", ["get", "route"], S.route || ""];
  map.setFilter("route-sel", ["==", ["get", "id"], S.route || ""]);
  map.setFilter("net-case", other); map.setFilter("net-line", other);
}

const padding = () => ({ top: 80, left: 50, right: 60, bottom: $("#profile").hidden ? 50 : 150 });
function cursorAt(c) { if (M) setData(map, "cursor", c ? fc([pt(c)]) : fc([])); }
function selFilters() {
  if (!M || !map.getLayer("hz-sel")) return;
  map.setFilter("hz-sel", ["==", ["get", "id"], S.selH ?? -1]);
  map.setFilter("st-sel", ["==", ["get", "id"], S.selS || ""]);
}

// Open another road (from the network lines, a search result or a hazard on it).
function selectRoute(id, { fit = true, keepPane = false } = {}) {
  if (!id || id === S.route) return Promise.resolve();
  S.route = id; $("#route").value = id; S.selS = null; S.fitDone = !fit;
  return refresh({ keepPane });
}

const stretchTip = (s) => `<div class="pop-t">${esc(roadName(s.route_id))} · km ${(s.start_m / 1000).toFixed(1)}</div>
  <div>Safe speed <b style="color:${COLORS[s.status]}">${s.safe_kmh != null ? Math.round(s.safe_kmh) : s.advisory_kmh ?? "-"} km/h</b>, limit ${s.posted_kmh ?? "-"}</div>
  ${s.binding?.text ? `<div class="pop-s">${esc(s.binding.text)}</div>` : ""}`;

function bindMapEvents() {
  const pop = new ML.Popup({ closeButton: false, closeOnClick: false, className: "np-pop", offset: 12, maxWidth: "300px" });
  let hoverId = null;
  const onHazard = (e) => map.queryRenderedFeatures(e.point, { layers: [...HZ_LAYERS, "hz-cluster"].filter((l) => map.getLayer(l)) }).length > 0;
  const unhover = () => { if (hoverId != null && map.getSource("stretches")) map.setFeatureState({ source: "stretches", id: hoverId }, { hover: false }); hoverId = null; };
  map.on("mousemove", "st-line", (e) => {
    if (onHazard(e)) return;
    const f = e.features[0], s = S.stretches.find((x) => x.id === f.properties.id); if (!s) return;
    if (hoverId !== f.id) { unhover(); hoverId = f.id; map.setFeatureState({ source: "stretches", id: hoverId }, { hover: true }); }
    pop.setLngLat(e.lngLat).setHTML(stretchTip(s)).addTo(map);
    map.getCanvas().style.cursor = "pointer";
    S.profHover = s; drawProfile();
  });
  map.on("mouseleave", "st-line", () => { unhover(); pop.remove(); map.getCanvas().style.cursor = ""; S.profHover = null; drawProfile(); });
  map.on("click", "st-line", (e) => {
    if (onHazard(e)) return;
    const s = S.stretches.find((x) => x.id === e.features[0].properties.id); if (s) showStretch(s);
  });
  // Other roads: point to see the worst safe speed on that run, click to open the road.
  map.on("mousemove", "net-line", (e) => {
    if (onHazard(e) || map.queryRenderedFeatures(e.point, { layers: ["st-line"] }).length) return;
    const g = S.network.segments[e.features[0].properties.i]; if (!g) return;
    const r = S.routes.find((x) => x.id === g.route_id);
    pop.setLngLat(e.lngLat).setHTML(`<div class="pop-t">${esc(r?.name || g.route_id)}</div>
      <div>km ${(g.from_m / 1000).toFixed(1)}–${(g.to_m / 1000).toFixed(1)} · lowest safe speed <b style="color:${COLORS[g.status]}">${g.min_safe != null ? Math.round(g.min_safe) : "-"} km/h</b>, limit ${g.posted ?? "-"}</div>
      <div class="pop-s">Click to open this road</div>`).addTo(map);
    map.getCanvas().style.cursor = "pointer";
  });
  map.on("mouseleave", "net-line", () => { pop.remove(); map.getCanvas().style.cursor = ""; });
  map.on("click", "net-line", (e) => {
    if (onHazard(e) || map.queryRenderedFeatures(e.point, { layers: ["st-line"] }).length) return;
    const g = S.network.segments[e.features[0].properties.i]; if (g) { pop.remove(); selectRoute(g.route_id); }
  });
  for (const layer of HZ_LAYERS) {
    map.on("mouseenter", layer, (e) => {
      const p = e.features[0].properties;
      map.getCanvas().style.cursor = "pointer";
      pop.setLngLat(e.features[0].geometry.coordinates)
        .setHTML(`<div class="pop-t">${KIND_ICON[p.kind] || ""} H${p.id} ${esc(p.title)}</div><div class="pop-s">${STATUS_TEXT[p.status] || p.status} · priority ${Math.round(p.prio)}${p.urgent ? " · <b style='color:var(--fail)'>urgent</b>" : ""}</div>`).addTo(map);
    });
    map.on("mouseleave", layer, () => { pop.remove(); map.getCanvas().style.cursor = ""; });
    map.on("click", layer, (e) => showHazard(e.features[0].properties.id));
  }
  map.on("mouseenter", "hz-cluster", () => (map.getCanvas().style.cursor = "zoom-in"));
  map.on("mouseleave", "hz-cluster", () => (map.getCanvas().style.cursor = ""));
  map.on("click", "hz-cluster", async (e) => {
    const f = e.features[0];
    const z = await map.getSource("hazards").getClusterExpansionZoom(f.properties.cluster_id);
    map.easeTo({ center: f.geometry.coordinates, zoom: z + 0.4, duration: 700 });
  });
  map.on("contextmenu", (e) => whatsHere(e.lngLat));
}

// Right-click anywhere: coordinates, the safe speed there tonight, and Google Maps / Street View links.
let whPop = null;
async function whatsHere(at) {
  const la = at.lat.toFixed(5), lo = at.lng.toFixed(5);
  whPop?.remove();
  whPop = new ML.Popup({ maxWidth: "320px", offset: 6 }).setLngLat(at).setHTML(`<div class="wh">
    <div class="co">${la}, ${lo} <button type="button" class="wh-copy">Copy</button></div>
    <div class="wh-adv muted"><span class="spinner"></span> safe speed here...</div>
    <div class="links-row"><a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query=${la},${lo}">Google Maps ↗</a>
      <a target="_blank" rel="noopener" href="https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${la},${lo}">Street View ↗</a></div></div>`).addTo(map);
  const el = whPop.getElement();
  el.querySelector(".wh-copy").onclick = () => { navigator.clipboard?.writeText(`${la}, ${lo}`); toast("Coordinates copied", "ok"); };
  const out = el.querySelector(".wh-adv");
  try {
    const a = await api("/api/advice?" + new URLSearchParams({ lat: at.lat, lon: at.lng, vehicle: $("#vehicle").value, night: $("#night").checked }));
    if (!a.on_route) { out.textContent = a.message || "Not on a monitored road."; return; }
    const s = a.stretch, safe = a.advisory_kmh ?? a.posted_kmh;
    out.classList.remove("muted");
    out.innerHTML = `<div><b>${esc(a.route.name)}</b>, km ${(a.chainage_m / 1000).toFixed(2)}</div>
      <div style="margin-top:3px">Safe speed <b style="color:${COLORS[s.status]}">${safe != null ? Math.round(safe) : "-"} km/h</b>, limit ${a.posted_kmh ?? "-"}</div>
      ${s.binding ? `<div class="pop-s">${esc(s.binding.text)}</div>` : ""}
      ${a.alerts?.[0] ? `<div class="pop-s">Ahead: ${esc(a.alerts[0].title)} in ${fmtDist(a.alerts[0].distance_m)}</div>` : ""}
      <div style="margin-top:4px"><a href="#" class="wh-open">See why</a></div>`;
    out.querySelector(".wh-open").onclick = async (e) => {
      e.preventDefault();
      await selectRoute(a.route.id, { fit: false });
      const x = S.stretches.find((y) => y.id === s.id); if (x) showStretch(x);
    };
  } catch (e) { out.textContent = e.message; }
}

// ================================================================= speed profile
const prof = {};
function drawProfile() {
  const cv = $("#p-cv"); if (!cv || $("#profile").hidden) return;
  const W = cv.clientWidth, H = cv.clientHeight, dpr = Math.min(2, devicePixelRatio || 1);
  if (!W) return;
  if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const ss = S.stretches; if (!ss.length) return;
  const L = ss.at(-1).end_m, pl = 30, pr = 10, pt0 = 10, pb = 16;
  const vmax = Math.ceil(Math.max(60, ...ss.map((s) => Math.max(s.posted_kmh || 0, s.v85_kmh || 0, s.legal_kmh || 0))) / 20) * 20 + 5;
  const X = (m) => pl + (m / L) * (W - pl - pr), Y = (v) => pt0 + (1 - v / vmax) * (H - pt0 - pb);
  Object.assign(prof, { X, L, pl, pr, W });
  const ink = { grid: cssVar("--grid", "#ffffff10"), muted: cssVar("--muted", "#8b98a8"), posted: cssVar("--posted", "#e6edf3b0"), cursor: cssVar("--text", "#fff") };
  g.font = "10px Inter, system-ui, sans-serif"; g.lineWidth = 1;
  for (let v = 20; v < vmax; v += 20) {
    g.strokeStyle = ink.grid; g.beginPath(); g.moveTo(pl, Math.round(Y(v)) + 0.5); g.lineTo(W - pr, Math.round(Y(v)) + 0.5); g.stroke();
    g.fillStyle = ink.muted; g.fillText(v, 6, Y(v) + 3);
  }
  const stepKm = [1, 2, 5, 10, 20, 25, 50, 100].find((k) => L / 1000 / k <= Math.max(3, (W - pl - pr) / 70)) || 100;
  g.fillStyle = ink.muted;
  for (let km = 0; km * 1000 <= L; km += stepKm) g.fillText(km + " km", Math.min(Math.max(pl, X(km * 1000) - 10), W - pr - 30), H - 3);
  for (const s of ss) {
    // Anything safe above the limit is drawn at the limit, so only the dips stand out.
    const v = Math.min(s.safe_kmh ?? s.advisory_kmh ?? s.posted_kmh ?? 0, s.posted_kmh ?? 999), x0 = X(s.start_m), w = Math.max(1, X(s.end_m) - x0 + 0.5);
    const hi = S.profHover?.id === s.id || S.selS === s.id;
    g.fillStyle = COLORS[s.status] + (hi ? "cc" : "3a"); g.fillRect(x0, Y(v), w, Y(0) - Y(v));
    g.fillStyle = COLORS[s.status]; g.fillRect(x0, Y(v) - 1, w, 2);
  }
  g.setLineDash([4, 3]); g.strokeStyle = ink.posted; g.beginPath();
  ss.forEach((s, i) => { const y = Y(s.posted_kmh || 0); if (i) g.lineTo(X(s.start_m), y); else g.moveTo(X(s.start_m), y); g.lineTo(X(s.end_m), y); });
  g.stroke(); g.setLineDash([]);
  g.strokeStyle = COLORS.blue; g.lineWidth = 1.6; g.beginPath(); let on = false;
  // Average over about 6 px, so a long road reads as a line and not as noise.
  const win = Math.round((ss.length / (W - pl - pr)) * 6);
  for (let i = 0; i < ss.length; i++) {
    const s = ss[i], near = ss.slice(Math.max(0, i - win), i + win + 1).filter((q) => q.v85_kmh != null);
    if (s.v85_kmh == null) { on = false; continue; }
    const x = X((s.start_m + s.end_m) / 2), y = Y(near.reduce((t, q) => t + q.v85_kmh, 0) / near.length);
    if (on) g.lineTo(x, y); else g.moveTo(x, y); on = true;
  }
  g.stroke();
  for (const h of S.hazards) {
    if (h.route_id !== S.route || h.chainage_m == null || ["closed", "rejected"].includes(h.status)) continue;
    g.fillStyle = COLORS[toneOf(h)]; g.beginPath(); g.arc(X(h.chainage_m), pt0 - 3, 2.6, 0, 7); g.fill();
  }
  const c = S.profHover;
  if (c) { const x = Math.round(X((c.start_m + c.end_m) / 2)) + 0.5; g.strokeStyle = ink.cursor; g.lineWidth = 1; g.beginPath(); g.moveTo(x, pt0 - 6); g.lineTo(x, H - pb); g.stroke(); }
  $("#p-sub").textContent = `${S.routes.find((r) => r.id === S.route)?.name || ""} · ${$("#vehicle").selectedOptions[0].text.toLowerCase()}, ${$("#night").checked ? "night" : "day"}${$("#wet").checked ? ", rain" : ""}`;
}

function setupProfile() {
  const body = $(".pbody"), tip = $("#p-tip");
  const at = (e) => {
    if (!prof.X) return null;
    const x = e.clientX - body.getBoundingClientRect().left, m = ((x - prof.pl) / (prof.W - prof.pl - prof.pr)) * prof.L;
    return { x, s: S.stretches.find((s) => s.start_m <= m && m < s.end_m) };
  };
  body.addEventListener("mousemove", (e) => {
    const r = at(e); if (!r?.s) { tip.hidden = true; return; }
    const s = r.s;
    S.profHover = s; drawProfile();
    tip.hidden = false; tip.style.left = Math.min(Math.max(r.x, 110), prof.W - 110) + "px";
    tip.innerHTML = `km ${(s.start_m / 1000).toFixed(1)} · safe speed <b style="color:${COLORS[s.status]}">${s.safe_kmh != null ? Math.round(s.safe_kmh) : s.advisory_kmh}</b> km/h, limit ${s.posted_kmh}${s.v85_kmh != null ? `, drivers do ${Math.round(s.v85_kmh)}` : ""}`;
    cursorAt(ll(s.line[Math.floor(s.line.length / 2)]));
  });
  body.addEventListener("mouseleave", () => { tip.hidden = true; S.profHover = null; drawProfile(); cursorAt(null); });
  body.addEventListener("click", (e) => { const r = at(e); if (r?.s) showStretch(r.s); });
  new ResizeObserver(() => drawProfile()).observe(body);
}

// ================================================================= search
let placeMarker = null;
function setupSearch() {
  const inp = $("#q-search"), box = $("#q-results");
  let items = [], sel = 0, timer = null, seq = 0;
  const paintSel = () => box.querySelectorAll(".res").forEach((el) => el.classList.toggle("sel", +el.dataset.i === sel));
  const show = (groups) => {
    groups = groups.filter((g) => g.items.length);
    items = groups.flatMap((g) => g.items);
    box.hidden = false;
    if (!items.length) { box.innerHTML = `<div class="empty">No match yet. Try “H12”, “km 112”, “pothole”, “urgent” or a town like Vellore.</div>`; return; }
    let i = 0;
    box.innerHTML = groups.map((g) => `<div class="grp">${g.name}</div>` + g.items.map((it) => `<div class="res" data-i="${i++}">
      <div class="i">${it.icon}</div><div><div>${esc(it.title)}</div><div class="s">${esc(it.sub || "")}</div></div><div class="s">${esc(it.meta || "")}</div></div>`).join("")).join("");
    box.querySelectorAll(".res").forEach((el) => {
      el.onmousedown = (e) => { e.preventDefault(); pick(items[+el.dataset.i]); };
      el.onmouseenter = () => { sel = +el.dataset.i; paintSel(); };
    });
    paintSel();
  };
  const pick = (it) => { if (!it) return; box.hidden = true; inp.value = it.title; $("#q-clear").hidden = false; inp.blur(); it.go(); };
  const local = (q) => {
    const ql = q.toLowerCase(), hs = [], ss = [];
    const mH = /^h\s*(\d+)$/i.exec(q) || /^(\d+)$/.exec(q);
    if (mH) { const h = S.hazards.find((x) => x.id === +mH[1]); if (h) hs.push(h); }
    const mK = /^(?:km\s*)?(\d+(?:\.\d+)?)\s*(?:km)?$/i.exec(q);
    if (mK) { const m = +mK[1] * 1000, s = S.stretches.find((x) => x.start_m <= m && m < x.end_m); if (s) ss.push(s); }
    for (const h of S.hazards) {
      if (hs.length >= 6) break;
      const hay = `${h.title} ${S.cfg.kinds[h.kind] || ""} ${SHORT[h.kind] || ""} ${h.status} ${h.owner?.urgent ? "urgent" : ""}`.toLowerCase();
      if (h.status !== "rejected" && !hs.includes(h) && ql.length > 1 && hay.includes(ql)) hs.push(h);
    }
    for (const s of S.stretches) if (ss.length < 3 && ql.length > 2 && s.id.includes(ql) && !ss.includes(s)) ss.push(s);
    return [
      { name: "Hazards", items: hs.map((h) => ({ icon: KIND_ICON[h.kind] || "•", title: `H${h.id} ${h.title}`,
        sub: `${STATUS_TEXT[h.status] || h.status} · priority ${Math.round(h.priority)}${h.chainage_m != null ? ` · ${roadName(h.route_id)} km ${(h.chainage_m / 1000).toFixed(1)}` : ""}`,
        meta: h.owner?.urgent && h.status !== "closed" ? "urgent" : "", go: () => showHazard(h.id) })) },
      { name: "Road", items: ss.map((s) => ({ icon: icon("gauge"), title: `${roadName(s.route_id)} km ${(s.start_m / 1000).toFixed(1)}`,
        sub: `safe speed ${s.safe_kmh != null ? Math.round(s.safe_kmh) : s.advisory_kmh} km/h, limit ${s.posted_kmh}`, meta: s.status, go: () => showStretch(s) })) },
    ];
  };
  inp.addEventListener("input", () => {
    const q = inp.value.trim(); $("#q-clear").hidden = !q; $("#q-kbd").hidden = !!q; sel = 0;
    clearTimeout(timer);
    if (!q) { box.hidden = true; return; }
    const groups = local(q); show(groups);
    if (q.length < 3 || /^(h\s*)?\d+$/i.test(q) || /^km/i.test(q) || !M) return;
    timer = setTimeout(async () => {
      const my = ++seq, c = map.getCenter();
      try {
        const r = await (await fetch(`https://photon.komoot.io/api/?q=${encodeURIComponent(q)}&limit=5&lang=en&bbox=76.0,7.9,80.6,13.7&lat=${c.lat.toFixed(2)}&lon=${c.lng.toFixed(2)}`)).json();
        if (my !== seq || inp.value.trim() !== q) return;
        show([...groups, { name: "Places", items: r.features.map((f) => {
          const p = f.properties;
          return { icon: icon("pin"), title: p.name || q, sub: [p.city, p.county, p.state, p.country].filter((x, i, a) => x && x !== p.name && a.indexOf(x) === i).slice(0, 3).join(", "),
            meta: (p.osm_value || "").replace(/_/g, " "), go: () => goPlace(f) };
        }) }]);
      } catch { /* offline: local results stay */ }
    }, 260);
  });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { sel = Math.min(items.length - 1, sel + 1); paintSel(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { sel = Math.max(0, sel - 1); paintSel(); e.preventDefault(); }
    else if (e.key === "Enter") pick(items[sel]);
    else if (e.key === "Escape") { box.hidden = true; inp.blur(); }
  });
  inp.addEventListener("focus", () => { if (inp.value.trim()) inp.dispatchEvent(new Event("input")); });
  inp.addEventListener("blur", () => setTimeout(() => (box.hidden = true), 120));
  $("#q-clear").onclick = () => { inp.value = ""; inp.dispatchEvent(new Event("input")); placeMarker?.remove(); inp.focus(); };
  document.addEventListener("keydown", (e) => {
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
    if (e.key === "/" && !typing) { e.preventDefault(); inp.focus(); }
    if (e.key === "Escape" && !typing && $("#back")) $("#back").click();
  });
}

function goPlace(f) {
  const [lon, lat] = f.geometry.coordinates, ext = f.properties.extent;
  placeMarker?.remove();
  placeMarker = new ML.Marker({ color: COLORS.blue }).setLngLat([lon, lat])
    .setPopup(new ML.Popup({ offset: 30 }).setHTML(`<b>${esc(f.properties.name || "")}</b><div class="pop-s">Right-click near the road for the safe speed.</div>`)).addTo(map);
  if (ext) map.fitBounds([[ext[0], ext[3]], [ext[2], ext[1]]], { padding: padding(), maxZoom: 15, duration: 1400 });
  else map.flyTo({ center: [lon, lat], zoom: 14, speed: 1.4, essential: true });
}

// ================================================================= data
async function init() {
  const params = new URLSearchParams(location.search), autoTour = params.has("tour");
  const [me, cfg] = await Promise.all([api("/api/me"), api("/api/config")]);
  S.cfg = cfg; S.acct = me.username ? office(me) : null;
  paintAccount(); wireChrome();
  if (!S.acct && !autoTour && !params.get("route")) openWelcome();
  $("#brand").textContent = S.cfg.brand;
  document.title = `${S.cfg.brand} Command`;
  if (S.cfg.demo_rows > 0) $("#demo").hidden = false;
  S.routes = await api("/api/routes");
  $("#route").innerHTML = S.routes.map((r) => `<option value="${r.id}">${esc(r.name)}</option>`).join("");
  // ?route=<id> (from the story page's live map) opens that road, zoomed to it.
  const asked = new URLSearchParams(location.search).get("route");
  const linked = S.routes.some((r) => r.id === asked);
  S.route = linked ? asked : S.routes[0]?.id; $("#route").value = S.route;
  if (linked) { S.fitDone = false; history.replaceState(null, "", location.pathname + location.hash); }
  $("#route").addEventListener("change", () => { S.route = $("#route").value; S.fitDone = false; S.selS = null; refresh(); });
  for (const id of ["vehicle", "night", "wet"]) $("#" + id).addEventListener("change", () => refresh());
  document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
  if (M) {
    setupSearch(); setupProfile();
    // First visit: the whole Tamil Nadu network in view.
    if (!HAD_HASH && !linked && S.routes.length) map.fitBounds(boundsOf(S.routes.flatMap((r) => r.line.map(ll))), { padding: 40, duration: 0 });
  }
  await refresh();
  if (!$("#welcome").hidden) openWelcome(); // fill in each account's counts
  if (autoTour) { history.replaceState(null, "", location.pathname); setTimeout(startTour, 1500); }
  setInterval(poll, 5000);
}

async function refresh({ keepPane = false } = {}) {
  const v = { vehicle: $("#vehicle").value, night: $("#night").checked, wet: $("#wet").checked };
  const q = new URLSearchParams({ route: S.route, ...v });
  let ver;
  [S.stretches, S.hazards, S.network, ver] = await Promise.all([api("/api/stretches?" + q), api("/api/hazards?limit=2000"),
    api("/api/network?" + new URLSearchParams(v)), api("/api/version").catch(() => null)]);
  if (ver) S.ver = ver.version;
  const maxId = S.hazards.reduce((m, h) => Math.max(m, h.id), 0);
  if (S.lastId != null && maxId > S.lastId) announce(S.hazards.filter((h) => h.id > S.lastId));
  S.lastId = maxId;
  if (M) {
    updateSources();
    if (!S.fitDone && S.stretches.length) {
      S.fitDone = true;
      map.fitBounds(boundsOf(S.stretches.flatMap((s) => s.line.map(ll))), { padding: padding(), duration: 1200 });
    }
  }
  const active = S.hazards.filter((h) => !["closed", "rejected"].includes(h.status));
  $("#b-queue").textContent = active.filter((h) => h.owner?.urgent).length || "";
  $("#b-stretch").textContent = S.stretches.filter((s) => s.status === "red").length || "";
  drawProfile();
  if (!keepPane) render();
}

function setTab(t, draw = true) {
  S.tab = t;
  document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x.dataset.tab === t));
  if (draw) render();
}

function render() {
  const p = $("#pane");
  if (S.tab === "queue") return renderQueue(p);
  if (S.tab === "stretch") return renderStretchList(p);
  if (S.tab === "analyse") return renderAnalyse(p);
  if (S.tab === "copilot") return renderCopilot(p);
  if (S.tab === "proof") return renderProof(p);
}

// ================================================================= queue
function renderQueue(p) {
  const a = acct(), own = a && a.id !== "state", allActive = S.hazards.filter(isActive);
  const active = own && S.scope === "mine" ? allActive.filter(a.mine) : allActive;
  const urgent = active.filter((h) => h.owner?.urgent);
  const kinds = {}; active.forEach((h) => (kinds[h.kind] = (kinds[h.kind] || 0) + 1));
  let list = S.filter === "all" ? active : S.filter === "urgent" ? urgent : active.filter((h) => h.kind === S.filter);
  list = [...list].sort((a, b) => ((b.owner?.urgent ? 1 : 0) - (a.owner?.urgent ? 1 : 0)) || b.priority - a.priority).slice(0, 80);
  const maxP = Math.max(1, ...active.map((h) => h.priority || 0));
  const chip = (f, label, n) => `<button class="chip ${S.filter === f ? "on" : ""}" data-f="${f}">${label}<b>${n}</b></button>`;
  const net = S.network.roads.reduce((a, r) => ({ roads: a.roads + 1, km: a.km + r.km, red: a.red + r.red, stretches: a.stretches + r.stretches }),
    { roads: 0, km: 0, red: 0, stretches: 0 });
  const top = list[0] && active.length ? [...active].sort((a, b) => ((b.owner?.urgent ? 1 : 0) - (a.owner?.urgent ? 1 : 0)) || b.priority - a.priority)[0] : null;
  p.innerHTML = `
    ${top ? `<div class="brief"><h2>${urgent.length ? `${urgent.length} hazard${urgent.length > 1 ? "s need" : " needs"} someone now` : `${active.length} hazards to fix`}</h2>
      <p>Start with the ${esc(top.title.toLowerCase())} at ${esc(roadName(top.route_id))} km ${(top.chainage_m / 1000).toFixed(1)}. ${WHY[top.kind] || ""}</p>
      <button class="primary" id="brief-go">Show me</button></div>` : ""}
    ${own ? `<div class="scope"><button data-sc="mine" class="${S.scope === "mine" ? "on" : ""}"><i style="background:${a.color}">${a.ini}</i>My list <b>${allActive.filter(a.mine).length}</b></button>
      <button data-sc="all" class="${S.scope === "all" ? "on" : ""}">All Tamil Nadu <b>${allActive.length}</b></button></div>` : ""}
    <div class="kpis">
      <div class="card kpi ${urgent.length ? "hot" : ""}"><div class="stat">${urgent.length}</div><div class="muted small">urgent</div></div>
      <div class="card kpi"><div class="stat">${active.filter((h) => h.kind === "dark_vehicle").length}</div><div class="muted small">dark trucks stopped</div></div>
      <div class="card kpi"><div class="stat">${net.red}<span class="muted small"> / ${net.stretches}</span></div><div class="muted small">unsafe 200 m pieces</div></div>
    </div>
    <div class="small muted">Tamil Nadu pilot: ${net.roads} roads, ${Math.round(net.km).toLocaleString("en-IN")} km watched in 200 m stretches.</div>
    <div class="chips">${chip("all", "All", active.length)}${chip("urgent", "Urgent", urgent.length)}${Object.entries(kinds).sort((a, b) => b[1] - a[1]).map(([k, n]) => chip(k, `${KIND_ICON[k] || "•"} ${SHORT[k] || k}`, n)).join("")}</div>
    <div class="small muted" title="Priority = severity × (speed ÷ 100)² × number of reports">Most dangerous first. Point at a row to find it on the map.</div>
    <div id="list">${list.map((h, i) => `
      <div class="item ${h.owner?.urgent ? "urgent" : ""}" data-id="${h.id}" style="animation-delay:${Math.min(i, 12) * 28}ms">
        <div class="ic ${toneOf(h)}">${KIND_ICON[h.kind] || "•"}</div>
        <div><div class="t">H${h.id} ${esc(h.title)}</div>
          <div class="s"><span class="pill ${h.status}">${STATUS_TEXT[h.status] || h.status}</span> ${h.reports} report${h.reports === 1 ? "" : "s"} · ${ago(h.created_at)} ago${h.chainage_m != null ? ` · ${esc(roadName(h.route_id))} km ${(h.chainage_m / 1000).toFixed(1)}` : ""}</div></div>
        <div class="prio">${Math.round(h.priority)}<small>priority</small></div>
        <div class="bar" style="width:${((h.priority / maxP) * 100).toFixed(0)}%"></div>
      </div>`).join("") || `<div class="muted">Nothing open in this filter.</div>`}</div>`;
  if (top) $("#brief-go").onclick = () => showHazard(top.id);
  p.querySelectorAll(".chip").forEach((c) => (c.onclick = () => { S.filter = c.dataset.f; renderQueue(p); }));
  p.querySelectorAll("[data-sc]").forEach((c) => (c.onclick = () => { S.scope = c.dataset.sc; S.filter = "all"; renderQueue(p); }));
  p.querySelectorAll(".item").forEach((el) => {
    const h = S.hazards.find((x) => x.id === +el.dataset.id);
    el.onclick = () => showHazard(h.id);
    el.onmouseenter = () => cursorAt([h.lon, h.lat]);
    el.onmouseleave = () => cursorAt(null);
  });
}

// ================================================================= hazard
async function showHazard(id) {
  let h;
  try { h = await api(`/api/hazards/${id}`); } catch (e) { return toast(e.message, "err"); }
  S.selH = id; S.selS = null; selFilters(); cursorAt(null); drawProfile();
  if (h.route_id) selectRoute(h.route_id, { fit: false, keepPane: true });
  if (M) map.flyTo({ center: [h.lon, h.lat], zoom: Math.max(map.getZoom(), 15.5), speed: 1.3, curve: 1.4, essential: true, padding: padding() });
  setTab("queue", false);
  const p = $("#pane"), tone = toneOf(h), la = h.lat.toFixed(5), lo = h.lon.toFixed(5);
  const step = { assigned: 1, fix_reported: 2, closed: 3 }[h.status] ?? 0;
  const ev = h.evidence.map((e) => `
    <div class="card">
      <div class="row small"><b>${esc(e.source)}</b><span class="muted">${new Date(e.ts * 1000).toLocaleString()}</span>${e.demo ? '<span class="pill" style="color:var(--demo)">demo</span>' : ""}</div>
      ${e.media ? `<img class="evidence" src="${e.media}" alt="evidence" loading="lazy" style="margin-top:6px">` : ""}
      ${e.checks ? `<div>${e.checks.map((c) => `<div class="check"><span class="s ${c.status}">${c.status.toUpperCase()}</span><span>${esc(c.name)}: ${esc(c.detail)}</span></div>`).join("")}</div>` : ""}
      ${e.measurement ? `<details><summary class="small muted">measurement</summary><pre class="small">${esc(JSON.stringify(e.measurement, null, 1)).slice(0, 2500)}</pre></details>` : ""}
    </div>`).join("");
  p.innerHTML = `
    <div class="row"><button class="ghost" id="back">← To do</button><span class="muted small">Esc</span></div>
    <div class="card hero"><div class="ic ${tone}">${KIND_ICON[h.kind] || "•"}</div>
      <div><h3>H${h.id} ${esc(h.title)}</h3><div class="row"><span class="pill ${h.status}">${STATUS_TEXT[h.status] || h.status}</span>${h.owner?.urgent && h.status !== "closed" ? '<span class="pill FAIL">urgent</span>' : ""}${acct() && acct().role !== "state" && acct().mine(h) ? '<span class="pill mine">your list</span>' : ""}<span class="small muted">priority ${h.priority}</span></div></div></div>
    ${WHY[h.kind] && h.status !== "closed" ? `<p class="why">${WHY[h.kind]}</p>` : ""}
    <div class="card"><div class="track"><span class="bar" style="width:${step * 25}%"></span>
      ${["Reported", "Assigned", "Fix reported", "Verified fixed"].map((t, i) => `<div class="${i <= step ? "done" : ""}"><i>${i <= step ? icon("check", 12) : i + 1}</i>${t}</div>`).join("")}</div></div>
    <div class="links-row">
      <a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query=${la},${lo}">${icon("pin", 14)} Google Maps</a>
      <a target="_blank" rel="noopener" href="https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${la},${lo}">${icon("eye", 14)} Street View</a>
      <a target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=${la},${lo}">${icon("navigate", 14)} Directions</a>
    </div>
    <div class="kv small card">
      <div>Where</div><div>${la}, ${lo}${h.chainage_m != null ? ` · ${esc(roadName(h.route_id))} km ${(h.chainage_m / 1000).toFixed(2)}` : ""}</div>
      <div>Owner</div><div>${esc(h.owner.primary)}${h.owner.also?.length ? `<br><span class="muted">also ${esc(h.owner.also.join(", "))}</span>` : ""}</div>
      <div>Sent by</div><div>${esc(h.owner.channel || "-")}</div>
      ${Object.entries(h.attrs).filter(([k, v]) => !HIDE.has(k) && v !== null && v !== "").map(([k, v]) => `<div>${esc(ATTR[k]?.[0] || k.replace(/_/g, " "))}</div><div>${esc(ATTR[k] ? ATTR[k][1](v) : typeof v === "number" ? +v.toFixed(3) : v)}</div>`).join("")}
    </div>
    ${h.status === "closed" ? `<div class="card tool"><h4>Fixed and checked</h4><div class="small">A later measurement showed this hazard is gone. A new report at this place starts a new item.</div></div>` : !canAct(h) ? `<div class="card tool"><h4>Who can change this</h4><div class="small">${acct() ? `Only ${esc(h.owner.primary)}${h.owner.urgent ? " or the Highway Patrol" : ""} can change this item. You can read everything on it.` : "Sign in as the office that owns it to assign work or confirm a fix."}</div>${acct() ? "" : `<button class="primary" id="need-si" style="margin-top:8px">Sign in</button>`}</div>` : `<div class="card tool"><h4>Actions</h4>
      <div class="row"><button data-s="assigned">Assign</button><button data-s="fix_reported">Fix reported</button><button data-s="rejected">Reject</button></div>
      <div class="row" style="margin-top:8px">
        <select id="vm"><option value="patrol_pass">Verify: patrol pass</option><option value="flash_check">Verify: flash check photo</option>
          <option value="vibration">Verify: vibration drive</option><option value="marking_photo">Verify: hump marking photo</option></select>
        <span id="vx"></span><button class="primary" id="verify">Verify fix</button>
      </div>
      <div class="small muted">Only a new measurement can close an item. A failed check reopens it.</div>
      <div id="vres" class="small"></div>
    </div>`}
    <div class="card"><h4>Draft notice</h4><pre class="small" style="white-space:pre-wrap">${esc(h.draft)}</pre><button id="copy">Copy notice</button></div>
    <h4>Evidence (${h.evidence.length})</h4>${ev}
    <h4>Timeline</h4><div class="timeline small">${h.events.map((e) => `<div><b>${esc(e.action)}</b> ${esc(e.actor || "")} <span class="muted">${new Date(e.ts * 1000).toLocaleString()}</span> ${esc(e.note || "")}</div>`).join("")}</div>`;
  p.scrollTop = 0;
  $("#back").onclick = () => { S.selH = null; selFilters(); setTab("queue"); };
  if ($("#need-si")) $("#need-si").onclick = openWelcome;
  $("#copy").onclick = () => { navigator.clipboard?.writeText(h.draft); toast("Notice copied", "ok"); };
  p.querySelectorAll("[data-s]").forEach((b) => (b.onclick = async () => {
    try { await api(`/api/hazards/${id}/status`, { method: "POST", body: form({ status: b.dataset.s }) }); toast(`H${id}: ${STATUS_TEXT[b.dataset.s]}`, "ok"); await Promise.all([showHazard(id), refresh({ keepPane: true })]); }
    catch (e) { toast(e.message, "err"); }
  }));
  const vx = () => {
    const m = $("#vm").value;
    $("#vx").innerHTML = m === "patrol_pass" ? `<label class="small"><input type="checkbox" id="vdark"> truck still there</label>`
      : m === "flash_check" ? `<input type="file" id="vf1" accept="image/*" title="flash"><input type="file" id="vf2" accept="image/*" title="no flash">`
      : m === "vibration" ? `<input type="file" id="vf1" accept=".csv">`
      : `<input type="file" id="vf1" accept="image/*"><label class="small"><input type="checkbox" id="vmark"> marking present</label>`;
  };
  if (!$("#vm")) return;
  $("#vm").onchange = vx; vx();
  $("#verify").onclick = async () => {
    const m = $("#vm").value, f = { method: m };
    if (m === "patrol_pass") f.dark_found = $("#vdark").checked;
    if (m === "flash_check") { f.flash = $("#vf1").files[0]; f.noflash = $("#vf2").files[0]; }
    if (m === "vibration") f.motion = $("#vf1").files[0];
    if (m === "marking_photo") { f.photo = $("#vf1").files[0]; f.marked = $("#vmark").checked; }
    $("#vres").innerHTML = '<span class="spinner"></span> verifying...';
    try {
      const r = await api(`/api/hazards/${id}/verify`, { method: "POST", body: form(f) });
      toast(`H${id}: ${STATUS_TEXT[r.status] || r.status}`, r.status === "closed" ? "ok" : "err"); await Promise.all([showHazard(id), refresh({ keepPane: true })]);
    } catch (e) { $("#vres").textContent = e.message; }
  };
}

// ================================================================= stretches
function renderStretchList(p) {
  const worst = [...S.stretches].filter((s) => s.safe_kmh != null).sort((a, b) => a.safe_kmh - b.safe_kmh).slice(0, 30);
  p.innerHTML = `<div class="small muted">The pieces of this road where the limit is furthest above the safe speed, for a ${$("#vehicle").selectedOptions[0].text.toLowerCase()} (${$("#night").checked ? "night" : "day"}${$("#wet").checked ? ", rain" : ""}). Click one to see why.</div>
    <div id="list">${worst.map((s, i) => `<div class="item" data-id="${s.id}" style="animation-delay:${Math.min(i, 12) * 28}ms">
      <div class="ic ${s.status}" style="font-size:12px;font-weight:800">${Math.round(s.safe_kmh)}</div>
      <div><div class="t">km ${(s.start_m / 1000).toFixed(1)} to ${(s.end_m / 1000).toFixed(1)}</div><div class="s">${esc(s.binding?.text || "")}</div></div>
      <div class="prio">${s.posted_kmh}<small>limit</small></div></div>`).join("") || '<div class="muted">No measured limits on this road.</div>'}</div>`;
  p.querySelectorAll(".item").forEach((el) => {
    const s = S.stretches.find((x) => x.id === el.dataset.id);
    el.onclick = () => showStretch(s);
    el.onmouseenter = () => { S.profHover = s; drawProfile(); cursorAt(ll(s.line[Math.floor(s.line.length / 2)])); };
    el.onmouseleave = () => { S.profHover = null; drawProfile(); cursorAt(null); };
  });
}

function showStretch(s) {
  S.selS = s.id; S.selH = null; selFilters(); cursorAt(null); drawProfile();
  if (M) map.fitBounds(boundsOf(s.line.map(ll)), { maxZoom: 16, padding: padding(), duration: 1000 });
  setTab("stretch", false);
  const safe = s.safe_kmh != null ? Math.round(s.safe_kmh) : s.advisory_kmh ?? "-";
  $("#pane").innerHTML = `
    <div class="row"><button class="ghost" id="back">← All unsafe pieces</button><span class="pill ${s.status}">${{ red: "unsafe at the limit", amber: "slightly too fast", green: "safe" }[s.status]}</span></div>
    <h3>${esc(roadName(s.route_id))}, km ${(s.start_m / 1000).toFixed(1)} to ${(s.end_m / 1000).toFixed(1)}</h3>
    <div class="signs card">
      <div><div class="sign legal">${s.legal_kmh}</div><div class="l">legal for this vehicle</div></div>
      <div><div class="sign">${s.posted_kmh ?? "-"}</div><div class="l">speed limit here</div></div>
      <div><div class="sign ${s.status === "green" ? "ok" : s.status === "red" ? "red" : "safe"}">${safe}</div><div class="l">safe speed</div></div>
    </div>
    <div class="card"><b>Why:</b> ${esc(s.binding?.text || "No measured hazard limits this stretch.")}
      ${s.binding?.hazard_id ? `<br><a href="#" id="hz">Open H${s.binding.hazard_id} →</a>` : ""}</div>
    <div class="card small">${s.constraints.map((c) => `<div>${Math.round(c.kmh)} km/h · ${esc(c.text)}</div>`).join("") || "No constraints."}</div>
    <div class="card small">How fast people drive here at night: ${s.v85_kmh != null ? `85 in 100 stay under <b>${Math.round(s.v85_kmh)} km/h</b>, ${s.gap_kmh > 0 ? `<b style="color:var(--fail)">${Math.round(s.gap_kmh)} km/h above the safe speed</b>` : "within safe"}` : "no samples yet"}. ${s.lit ? "Street-lit." : "Unlit."}</div>
    <div class="small muted">The safe speed is the highest one that still lets a driver stop in the distance they can see (IRC stopping distance, 2.5 s reaction).</div>`;
  $("#pane").scrollTop = 0;
  $("#back").onclick = () => { S.selS = null; selFilters(); drawProfile(); setTab("stretch"); };
  if (s.binding?.hazard_id) $("#hz").onclick = (e) => { e.preventDefault(); showHazard(s.binding.hazard_id); };
}

// ================================================================= analyse
function renderAnalyse(p) {
  p.innerHTML = `
    <div class="card tool"><h4>Check a truck's tape from two photos</h4>
      <div class="small muted">Two photos of a vehicle rear, a second apart: one with the phone torch, one without. The number plate is the brightness ruler.</div>
      <div class="row"><label class="small">Flash <input type="file" id="fl" accept="image/*"></label><label class="small">No flash <input type="file" id="nf" accept="image/*"></label></div>
      <div class="row"><select id="vc">${Object.keys(S.cfg.vehicle_classes).map((k) => `<option value="${k}">${esc(S.cfg.vehicle_classes[k].label)}</option>`).join("")}</select>
        <button id="smp1">Sample: fake tape</button><button id="smp2">Sample: genuine</button><button class="primary" id="go1">Check</button></div>
      <div id="r1"></div></div>
    <div class="card tool"><h4>Find dark trucks in a dashcam clip</h4>
      <div class="small muted">Night video from a patrol car and its GPS log (CSV: t, lat, lon, speed). It finds stopped trucks that reflect too little light.</div>
      <div class="row"><label class="small">Video <input type="file" id="pv" accept="video/*"></label><label class="small">GPS <input type="file" id="pg" accept=".csv"></label></div>
      <div class="row"><label class="small">Patrol speed <input type="number" id="pe" value="60" style="width:70px"> km/h</label>
        <button id="smp3">Use demo clip</button><button class="primary" id="go2">Find dark trucks</button></div>
      <div id="r2"></div></div>
    <div class="card tool"><h4>Find humps and potholes from a phone's motion log</h4>
      <div class="small muted">A motion and GPS file from a phone in a bus or van. Works with our Drive app, Sensor Logger and phyphox.</div>
      <div class="row"><label class="small">Motion <input type="file" id="vf" accept=".csv"></label><label class="small">GPS file, if separate <input type="file" id="vg" accept=".csv"></label></div>
      <div class="row"><button id="smp4">Use sample drive</button><button class="primary" id="go3">Find hazards</button></div>
      <div id="r3"></div></div>`;
  let s1 = null, s3 = null, s4 = null;
  const pickSample = (btns, on) => btns.forEach((b) => b.classList.toggle("on", b === on));
  const clear = (...ids) => ids.forEach((id) => ($(id).value = ""));
  // One press on a sample runs it.
  $("#smp1").onclick = (e) => { s1 = "fake"; clear("#fl", "#nf"); pickSample([$("#smp1"), $("#smp2")], e.target); $("#go1").onclick(); };
  $("#smp2").onclick = (e) => { s1 = "genuine"; clear("#fl", "#nf"); pickSample([$("#smp1"), $("#smp2")], e.target); $("#go1").onclick(); };
  $("#smp3").onclick = () => { s3 = true; clear("#pv", "#pg"); $("#go2").onclick(); };
  $("#smp4").onclick = () => { s4 = true; clear("#vf", "#vg"); $("#go3").onclick(); };
  const once = (id, fn) => ($(id).onclick = async () => {
    if ($(id).disabled) return;
    $(id).disabled = true;
    try { await fn(); } finally { if ($(id)) $(id).disabled = false; }
  });
  once("#go1", async () => {
    const box = $("#r1"); box.innerHTML = '<span class="spinner"></span> checking...';
    try {
      const fl = $("#fl").files[0] || (s1 && await fetchFile(`/samples/rear_${s1}_flash.jpg`));
      const nf = $("#nf").files[0] || (s1 && await fetchFile(`/samples/rear_${s1}_noflash.jpg`));
      if (!fl) throw new Error("Choose a flash photo or a sample.");
      const r = await api("/api/visibility/check", { method: "POST", body: form({ flash: fl, noflash: nf, vehicle_class: $("#vc").value, save: false }) });
      box.innerHTML = `<div class="gauge">${gauge(r.score, r.verdict)}<div><span class="pill ${r.verdict}">${r.verdict}</span>
          ${r.seeing ? `<div class="small" style="margin-top:4px">Seen at about <b>${Math.round(r.seeing.est_seeing_m)} m</b> on low beam → safe approach <b>${Math.round(r.seeing.safe_kmh)} km/h</b>.</div>` : ""}</div></div>
        <ul class="small">${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        ${r.warnings.length ? `<div class="small muted">${r.warnings.map(esc).join("<br>")}</div>` : ""}
        ${r.annotated_url ? `<img class="evidence" src="${r.annotated_url}" alt="annotated">` : ""}`;
      animateGauges(box);
    } catch (e) { box.textContent = e.message; }
  });
  once("#go2", async () => {
    const box = $("#r2"); box.innerHTML = '<span class="spinner"></span> analysing (about 30 s on a laptop, up to 90 s on the free online server)...';
    try {
      const v = $("#pv").files[0] || (s3 && await fetchFile("/demo-assets/patrol_demo.mp4"));
      const g = $("#pg").files[0] || (s3 && await fetchFile("/demo-assets/patrol_gps.csv"));
      if (!v) throw new Error("Choose a video or the demo clip.");
      const r = await api("/api/patrol/analyse", { method: "POST", body: form({ video: v, gps: g, ego_kmh: $("#pe").value }) });
      box.innerHTML = `<div class="small">${r.vehicles.length} vehicle(s) tracked, <b>${r.hazards.length} dark and stopped</b>, added to the map.</div>` +
        r.vehicles.map((x) => `<div class="small">• track ${x.track}: ${x.stopped ? "stopped" : x.oncoming ? "oncoming" : "moving"}, reflects ${Math.round(x.conspicuity * 100)}% of what a good rear does${x.dark ? " <b style='color:var(--fail)'>DARK</b>" : ""}${x.hazard_id ? ` → <a href="#" data-h="${x.hazard_id}">H${x.hazard_id}</a>` : ""}</div>`).join("");
      box.querySelectorAll("[data-h]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); showHazard(+a.dataset.h); }));
      toast(`${r.hazards.length} dark stopped trucks added to the map`, "ok");
      await refresh({ keepPane: true });
    } catch (e) { box.textContent = e.message; }
  });
  once("#go3", async () => {
    const box = $("#r3"); box.innerHTML = '<span class="spinner"></span> reading the drive...';
    try {
      const f = $("#vf").files[0] || (s4 && await fetchFile("/samples/drive_rural_demo.csv"));
      if (!f) throw new Error("Choose a CSV or the sample.");
      const r = await api("/api/vibration/ingest", { method: "POST", body: form({ motion: f, gps: $("#vg").files[0] }) });
      box.innerHTML = `<div class="small">${r.events.length} event(s), ${r.segments.filter((s) => s.class !== "smooth").length} rough part(s). ${r.hazards.length} hazard(s) added or confirmed on the map.</div>` +
        r.events.map((e) => `<div class="small">• ${e.kind} ${e.peak_g} g at ${Math.round(e.speed_kmh)} km/h</div>`).join("");
      toast(`${r.hazards.length} hazards added or confirmed`, "ok");
      await refresh({ keepPane: true });
    } catch (e) { box.textContent = e.message; }
  });
}

// ================================================================= copilot
function renderCopilot(p) {
  p.innerHTML = `
    <div class="small muted">Ask about the hazards on record or the rules. Every answer shows its source.${S.cfg.copilot_engine === "claude" ? "" : " Tamil and Hindi answers need the AI service, which is off on this server."}</div>
    <div class="chips">${["Which dark trucks are stopped tonight?", "Which stretch has the lowest safe speed?", "Open humps on this road", "What does Rule 104 say about tape?"].map((q) => `<button class="chip sug">${q}</button>`).join("")}</div>
    <div class="chat" id="chat">${S.chat.map((m) => `<div class="msg ${m.q ? "q" : "a"}">${esc(m.text)}${m.cites?.length ? `<div class="small muted">cites: ${m.cites.map(esc).join(", ")}</div>` : ""}${m.note ? `<div class="small muted">${esc(m.note)}</div>` : ""}</div>`).join("")}
      ${S.busy ? '<div class="msg a typing"><span></span><span></span><span></span></div>' : ""}</div>
    <div class="row"><input id="q" style="flex:1" placeholder="Ask, or 'draft notice for H12'"><select id="lang"><option>English</option><option>Tamil</option><option>Hindi</option></select><button class="primary" id="ask">Ask</button></div>`;
  const lang = S.lang || "English"; $("#lang").value = lang; $("#lang").onchange = () => (S.lang = $("#lang").value);
  const ask = async (q) => {
    if (!q || S.busy) return;
    S.chat.push({ q: true, text: q }); S.busy = true; renderCopilot(p); p.scrollTop = 1e9;
    try {
      const r = await api("/api/copilot", { method: "POST", body: form({ question: q, lang: S.lang || "English" }) });
      S.chat.push({ text: r.answer, cites: r.citations, note: r.note });
    } catch (e) { S.chat.push({ text: "Error: " + e.message }); }
    S.busy = false;
    if (S.tab === "copilot") { renderCopilot(p); p.scrollTop = 1e9; $("#q").focus(); }
  };
  p.querySelectorAll(".sug").forEach((b) => (b.onclick = () => ask(b.textContent)));
  $("#ask").onclick = () => ask($("#q").value.trim());
  $("#q").onkeydown = (e) => { if (e.key === "Enter") ask($("#q").value.trim()); };
}

// ================================================================= proof
async function renderProof(p) {
  p.innerHTML = '<div class="skel"></div><div class="skel"></div>';
  const r = await api(`/api/proof?route=${S.route}`);
  if (S.tab !== "proof") return;
  const st = r.stretches || {};
  p.innerHTML = `
    <div class="small muted">A hazard counts as fixed only when a later measurement shows it fixed.</div>
    <div class="grid2">
      <div class="card"><div class="stat">${r.closed}<span class="muted small"> / ${r.total}</span></div><div class="muted small">hazards fixed and re-checked</div></div>
      <div class="card"><div class="stat">${st.red_before ?? "-"} → ${st.red_now ?? "-"}</div><div class="muted small">unsafe pieces, before and now</div></div>
    </div>
    <div class="card"><h4>Fixed vs found, by kind</h4><div class="bars">${Object.entries(r.by_kind).map(([k, v]) => `
      <div class="b" style="grid-template-columns:120px 1fr 96px"><span>${KIND_ICON[k] || ""} ${esc(SHORT[k] || k)}</span>
        <div class="track2"><i style="width:0;background:var(--pass)" data-w="${v.found ? (v.fixed / v.found) * 100 : 0}"></i></div>
        <span class="small">${v.fixed}/${v.found}${v.median_days_to_fix != null ? ` · ${v.median_days_to_fix} d` : ""}</span></div>`).join("")}</div>
      <div class="small muted" style="margin-top:8px">Right column: fixed / found · median days to a verified fix. ${Object.values(r.by_kind).reduce((a, v) => a + v.open, 0)} still open.</div></div>
    <div class="card small">Crashes: ${esc(r.crash_note)}</div>`;
  requestAnimationFrame(() => requestAnimationFrame(() => p.querySelectorAll("[data-w]").forEach((i) => (i.style.width = i.dataset.w + "%"))));
}

// ================================================================= motion
// Count numbers up whenever a stat card appears, so changes are noticed.
function countUp(el) {
  const node = [...el.childNodes].find((n) => n.nodeType === 3 && /\d/.test(n.textContent));
  if (!node || el.dataset.counted === node.textContent) return;
  const target = node.textContent, nums = target.match(/\d+(\.\d+)?/g) || [];
  const t0 = performance.now();
  const tick = (now) => {
    const k = Math.min(1, (now - t0) / 900), e = 1 - Math.pow(1 - k, 3);
    let i = 0;
    node.textContent = target.replace(/\d+(\.\d+)?/g, () => { const n = +nums[i++]; return Number.isInteger(n) ? Math.round(n * e) : (n * e).toFixed(1); });
    if (k < 1) requestAnimationFrame(tick); else { node.textContent = target; el.dataset.counted = target; }
  };
  requestAnimationFrame(tick);
}
new MutationObserver(() => $("#pane").querySelectorAll(".stat, .sign, .big").forEach(countUp)).observe($("#pane"), { childList: true, subtree: true });

// ================================================================= sign-in
// The server decides what an office may change (nightproof/auth.py). canAct() mirrors that rule so the
// right buttons show; mine() picks the hazards in an office's own list.
const STYLE = { state: ["TN", "#1a73e8"], "nhai-vellore": ["NV", "#188038"], patrol: ["HP", "#c5221f"], "rural-roads": ["RD", "#b06000"], rto: ["RT", "#6a3bc0"] };
const MINE = { state: () => true, owner: (h, a) => (h.owner?.primary || "").includes(a.route === "tn-rural-krishnagiri" ? "Rural" : a.name.split(" ").pop()),
  patrol: (h) => !!h.owner?.urgent || ["dark_vehicle", "obstruction"].includes(h.kind), rto: (h) => h.kind === "tape_fail" };
const office = (u) => ({ ...u, id: u.username, ini: STYLE[u.username]?.[0] || u.name.slice(0, 2).toUpperCase(), color: STYLE[u.username]?.[1] || "#5f6368", mine: (h) => MINE[u.role](h, u) });
function isActive(h) { return !["closed", "rejected"].includes(h.status); }
function acct() { return S.acct; }
function canAct(h) { return !!S.acct && S.acct.mine(h); }
function stateBounds() {
  const pts = S.routes.flatMap((r) => r.line.map(ll));
  return pts.length ? boundsOf(pts) : [[76.2, 8.0], [80.4, 13.5]]; // roads still loading: frame Tamil Nadu
}

function paintAccount() {
  const a = acct();
  $("#acct").innerHTML = a ? `<i style="background:${a.color}">${a.ini}</i><span>${esc(a.name)}</span>${icon("chevron", 13)}` : `${icon("user", 16)}<span>Sign in</span>`;
  $("#acct").title = a ? `Signed in as ${a.name}` : "Sign in to your office";
}

function setAccount(user, hello = true) {
  S.acct = user ? office(user) : null; S.scope = "mine"; S.filter = "all"; S.selH = null;
  paintAccount(); selFilters?.();
  const a = acct();
  if (a?.route && a.route !== S.route) selectRoute(a.route);
  else if (a?.route) { S.fitDone = false; refresh(); }
  else { if (M && S.routes.length) map.fitBounds(stateBounds(), { padding: padding(), duration: 1400 }); setTab("queue"); }
  if (hello && a) toast(`Signed in as ${a.name}`, "ok");
}

function accountMenu() {
  if ($("#acct-menu")) return $("#acct-menu").remove();
  const a = acct(), m = document.createElement("div"); m.id = "acct-menu"; m.className = "np-chrome";
  m.innerHTML = `<b>${esc(a.name)}</b><span>${esc(a.org || "")}</span><button id="am-switch">Use another office</button><button id="am-out">Sign out</button>`;
  document.body.append(m);
  $("#am-switch").onclick = () => { m.remove(); openWelcome(); };
  $("#am-out").onclick = async () => { m.remove(); await api("/api/logout", { method: "POST" }); setAccount(null); openWelcome(); };
}

function openWelcome() {
  const w = $("#welcome"), d = S.cfg?.demo_logins, act = S.hazards.filter(isActive);
  $("#si-demo").hidden = !d;
  if (d) {
    $("#si-demo-pass").textContent = d.password;
    $("#wl-grid").innerHTML = d.users.map(office).map((a) => {
      const mine = act.filter(a.mine), urg = mine.filter((h) => h.owner?.urgent).length;
      return `<button type="button" class="wl-acct" data-id="${a.id}" style="--c:${a.color}"><i>${a.ini}</i><span class="tx"><b>${esc(a.name)}</b><span class="o">${esc(a.org)}</span></span>
        <em>${S.hazards.length ? `<b>${mine.length}</b> open${urg ? `, <u>${urg} urgent</u>` : ""}` : '<span class="spinner"></span>'}</em></button>`;
    }).join("");
    $("#wl-grid").querySelectorAll(".wl-acct").forEach((b) => (b.onclick = () => {
      $("#si-user").value = b.dataset.id; $("#si-pass").value = d.password; $("#si-err").textContent = "";
      $("#wl-grid").querySelectorAll(".wl-acct").forEach((x) => x.classList.toggle("cur", x === b)); $("#si-go").focus();
    }));
  }
  if (w.hidden) { w.hidden = false; requestAnimationFrame(() => w.classList.add("on")); }
}
function closeWelcome() { const w = $("#welcome"); if (w.hidden) return; w.classList.remove("on"); setTimeout(() => (w.hidden = true), 250); }

function openGuide() { $("#guide").hidden = false; $("#gd-ok").focus(); }
function closeGuide() { $("#guide").hidden = true; try { localStorage.np_guide = "1"; } catch { /* private window */ } }
const firstGuide = () => { let seen; try { seen = localStorage.np_guide; } catch { seen = "1"; } if (!seen && !S.touring) openGuide(); };

function wireChrome() {
  $("#acct").onclick = (e) => { e.stopPropagation(); if (acct()) accountMenu(); else openWelcome(); };
  $("#si-form").onsubmit = async (e) => {
    e.preventDefault(); $("#si-go").disabled = true; $("#si-err").textContent = "";
    try {
      const u = await api("/api/login", { method: "POST", body: form({ username: $("#si-user").value, password: $("#si-pass").value }) });
      $("#si-pass").value = ""; closeWelcome(); setAccount(u); firstGuide();
    } catch (err) { $("#si-err").textContent = err.message; }
    $("#si-go").disabled = false;
  };
  $("#help-btn").onclick = openGuide; $("#gd-ok").onclick = $("#gd-x").onclick = closeGuide;
  $("#gd-tour").onclick = () => { closeGuide(); startTour(); };
  $("#guide").onclick = (e) => { if (e.target.id === "guide") closeGuide(); };
  const lg = (open) => { $("#lg-b").hidden = !open; $("#lg-t").setAttribute("aria-expanded", String(open)); };
  $("#lg-t").onclick = () => lg($("#lg-b").hidden); if (innerWidth < 860) lg(false);
  $("#demo-btn").onclick = () => startTour();
  $("#phone-btn").onclick = (e) => { e.stopPropagation(); phonePop(); };
  $("#wl-skip").onclick = () => { closeWelcome(); firstGuide(); };
  $("#welcome").addEventListener("click", (e) => { if (e.target.id === "welcome" && S.acct) closeWelcome(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#guide").hidden) return closeGuide();
    if (e.key === "Escape" && !$("#welcome").hidden) closeWelcome();
    if (!S.touring || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) return;
    if (e.key === "Escape") endTour();
    if (e.key === "ArrowRight") goStep(T.i + 1);
    if (e.key === "ArrowLeft") goStep(Math.max(0, T.i - 1));
    if (e.key === " ") { e.preventDefault(); pauseTour(); }
  });
  document.addEventListener("click", (e) => { const pp = $("#phone-pop"); if (pp && !pp.contains(e.target)) pp.remove(); const am = $("#acct-menu"); if (am && !am.contains(e.target)) am.remove(); });
}

// ================================================================= live updates
// Every 5 s Command asks for the ledger's change marker; when it moves (a phone report, another office
// closing an item) the map and queue refresh and new reports pop in with a ping on the map.
async function poll() {
  if (document.hidden || S.touring || S.busy || S.ver == null || S.polling) return;
  S.polling = true;
  try {
    const v = await api("/api/version");
    if (v.version !== S.ver) await refresh({ keepPane: S.tab !== "queue" || S.selH != null });
  } catch { /* offline for a moment */ }
  S.polling = false;
}
function announce(list) {
  list.slice(-3).forEach((h, i) => setTimeout(() => {
    const el = document.createElement("div"); el.className = "live-card";
    el.innerHTML = `<span class="lv">LIVE</span><div class="lt"><b>New report · H${h.id} ${esc(h.title)}</b>
      <span>${h.chainage_m != null ? `${esc(roadName(h.route_id))} km ${(h.chainage_m / 1000).toFixed(1)} · ` : ""}${esc(h.owner?.primary || "")}</span></div><button>View</button>`;
    el.querySelector("button").onclick = () => { el.remove(); showHazard(h.id); };
    $("#live-stack").append(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 400); }, 10000);
    if (M && h.lat != null) {
      const d = document.createElement("div"); d.className = "live-ping"; d.innerHTML = "<i></i><i></i>";
      const mk = new ML.Marker({ element: d }).setLngLat([h.lon, h.lat]).addTo(map);
      setTimeout(() => mk.remove(), 10000);
    }
  }, i * 700));
}

// ================================================================= try it on a phone (QR codes)
const QR_JS = "https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/qrcode.js";
const loadQR = () => new Promise((ok, no) => {
  if (window.qrcode) return ok();
  const t = document.createElement("script"); t.src = QR_JS; t.crossOrigin = "anonymous";
  t.integrity = "sha384-8FWZA6BGMXhsfO+BLtrJK0We6gg5o1JyO8xQm6peWDEUs17ACA5ziE/NIAkl9z2k"; t.onload = ok; t.onerror = no; document.head.append(t);
});
async function phonePop() {
  if ($("#phone-pop")) return $("#phone-pop").remove();
  const pop = document.createElement("div"); pop.id = "phone-pop"; pop.className = "np-chrome";
  let qr = () => "";
  try { await loadQR(); qr = (path) => { const q = window.qrcode(0, "M"); q.addData(location.origin + path); q.make(); return q.createSvgTag(4, 2); }; } catch { /* links still work */ }
  pop.innerHTML = `<div class="pp-t">Try it on a phone</div>
    <div class="pp-g">
      <a href="/report/" target="_blank" rel="noopener"><span class="qr">${qr("/report/")}</span><b>Report</b><span>Send a hazard with a photo. Watch it land on this map within seconds.</span></a>
      <a href="/drive/" target="_blank" rel="noopener"><span class="qr">${qr("/drive/")}</span><b>Drive</b><span>Spoken alerts and the safe speed for the stretch ahead.</span></a>
    </div><div class="pp-s">Scan with the phone camera. Both work offline after the first visit.</div>`;
  pop.addEventListener("click", (e) => e.stopPropagation());
  document.body.append(pop);
}

// ================================================================= guided demo
// A self-running, 75-second walk through the real app (no data is changed). Space pauses, arrows step, Esc exits.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const T = { i: 0, steps: [], tok: 0, timer: null, paused: false, cur: null };
function hl(sel) {
  document.querySelectorAll(".tour-hl").forEach((e) => e.classList.remove("tour-hl"));
  const el = sel && document.querySelector(sel);
  if (el) { el.classList.add("tour-hl"); if ($("#pane").contains(el)) el.scrollIntoView({ block: "center", behavior: "smooth" }); }
}
async function typeAsk(q) {
  const inp = $("#q"); if (!inp) return;
  inp.value = ""; inp.focus();
  for (const ch of q) { inp.value += ch; await sleep(32); }
  $("#ask").click();
  for (let k = 0; k < 40 && S.busy; k++) await sleep(150);
}
function tourSteps() {
  const act = S.hazards.filter(isActive);
  const dark = act.filter((h) => h.kind === "dark_vehicle").sort((a, b) => b.priority - a.priority)[0] || act[0];
  const redSum = () => S.network.roads.reduce((a, r) => a + r.red, 0);
  const km = Math.round(S.network.roads.reduce((a, r) => a + r.km, 0)).toLocaleString("en-IN");
  let dry = 0;
  return [
    { t: "Tamil Nadu, tonight", ms: 7000, hl: "#legend",
      d: `${S.routes.length} roads, ${km} km, cut into 200 m stretches. Each one is coloured by the safe night speed for a loaded truck: green means the speed limit is safe, red means it is more than 10 km/h too fast.`,
      run: async () => { S.selH = null; S.filter = "all"; S.scope = "all"; setTab("queue"); if (M) map.fitBounds(stateBounds(), { padding: padding(), duration: 1800 }); await sleep(900); } },
    { t: "One list for every office", ms: 6500, hl: "#pane .kpis",
      d: `${act.length} open hazards from four sensors anyone already has, ranked by severity × speed² × number of reports. Urgent patrol items always go first.` },
    { t: "A dark truck, seen by a patrol dashcam", ms: 7000, hl: "#pane .hero",
      d: "A truck stopped on the highway with no working tape: the dashcam pipeline flags it and it is on the map within seconds, marked urgent.",
      run: async () => { await showHazard(dark.id); await sleep(2200); } },
    { t: "The evidence", ms: 6500, hl: "#pane img.evidence",
      d: "The frame, the measurement and every check, with the time. The plate is blanked." },
    { t: "Routed to the right owner", ms: 6500, hl: "#pane .kv",
      d: "The routing rules pick the office that owns this kilometre, copy the Highway Patrol, and draft the notice." },
    { t: "A safe speed for every 200 m", ms: 7500, hl: "#profile",
      d: "Curves, sight distance at night and measured hazards set a safe speed for each stretch. The chart puts it against the posted limit and real night speeds.",
      run: async () => { S.selH = null; selFilters(); setTab("stretch"); if (M && S.stretches.length) map.fitBounds(boundsOf(S.stretches.flatMap((s) => s.line.map(ll))), { padding: padding(), duration: 1600 }); await sleep(1200); } },
    { t: "Then it rains", ms: 7000, hl: "#wet-sw",
      d: () => `Wet road, less grip, longer stopping: red stretches across the state go from ${dry} to ${redSum()}. Every speed updates at once.`,
      run: async () => { dry = redSum(); $("#wet").checked = true; await refresh({ keepPane: true }); if (S.tab === "stretch") render(); if (M) map.fitBounds(stateBounds(), { padding: padding(), duration: 1600 }); await sleep(800); },
      done: async () => { $("#wet").checked = false; await refresh({ keepPane: true }); } },
    { t: "The night shift", ms: 6000, hl: null,
      d: "Switch the map to Night and the whole screen follows: easier on the eyes in a control room at 2 am.",
      run: async () => { T.base = S.base; if (M) setBase("night"); await sleep(900); },
      done: async () => { if (M && T.base && S.base !== T.base) setBase(T.base); } },
    { t: "Fixed means checked again", ms: 7000, hl: "#pane .grid2",
      d: "An item closes only when a fresh measurement passes: a new photo, a patrol pass or a smoother drive. Here is what changed on this road.",
      run: async () => { setTab("proof"); for (let k = 0; k < 20 && !$("#pane .grid2"); k++) await sleep(150); } },
    { t: "Ask in English, Tamil or Hindi", ms: 8000, hl: "#chat",
      d: "It answers only from the ledger and the rules, and cites them.",
      run: async () => { setTab("copilot"); await sleep(400); await typeAsk("Which dark trucks are stopped tonight?"); } },
    { t: "That is the whole loop", ms: 0, hl: null, final: true,
      d: "Find it, fix it, check it again. Explore on your own, or press Phone apps to try the Drive and Report apps.",
      run: async () => { setTab("queue"); if (M) map.fitBounds(stateBounds(), { padding: padding(), duration: 1800 }); } },
  ];
}
async function startTour() {
  closeWelcome(); $("#phone-pop")?.remove();
  if (S.touring) return goStep(0);
  if (!S.hazards.length) { toast("Still loading the map data…"); return; }
  S.touring = true; T.steps = tourSteps(); T.cur = null; T.paused = false;
  // Warm the rain view on the server now, so the rain step does not wait for it.
  const wet = { vehicle: $("#vehicle").value, night: $("#night").checked, wet: true };
  api("/api/network?" + new URLSearchParams(wet)).catch(() => {});
  document.body.classList.add("touring");
  $("#tour").hidden = false; requestAnimationFrame(() => $("#tour").classList.add("on"));
  await goStep(0);
}
async function goStep(i) {
  if (!S.touring) return;
  clearTimeout(T.timer);
  if (i >= T.steps.length) return endTour();
  const tok = ++T.tok;
  if (T.cur?.done && T.cur !== T.steps[i]) { const d = T.cur.done; T.cur = null; await d(); }
  T.i = i; const s = (T.cur = T.steps[i]);
  $("#tr-n").textContent = `${i + 1} / ${T.steps.length}`;
  $("#tr-t").textContent = s.t;
  $("#tr-d").textContent = typeof s.d === "function" ? "…" : s.d;
  $("#tr-final").hidden = !s.final;
  $("#tr-pause").hidden = !!s.final; $("#tr-next").hidden = !!s.final;
  $("#tour").classList.remove("swap"); void $("#tour").offsetWidth; $("#tour").classList.add("swap");
  const bar = $("#tr-bar"); bar.style.transition = "none"; bar.style.width = "0";
  hl(null);
  try { await s.run?.(); } catch (e) { console.warn("tour step", e); }
  if (tok !== T.tok || !S.touring) return;
  if (typeof s.d === "function") $("#tr-d").textContent = s.d();
  hl(s.hl);
  if (!s.final) arm(s.ms);
}
function arm(ms) {
  const bar = $("#tr-bar");
  requestAnimationFrame(() => { bar.style.transition = `width ${ms}ms linear`; bar.style.width = "100%"; });
  T.timer = setTimeout(() => goStep(T.i + 1), ms);
  T.paused = false; $("#tr-pause").innerHTML = icon("pause", 14);
}
function pauseTour() {
  if (!S.touring || T.cur?.final) return;
  if (T.paused) return arm(T.cur.ms);
  clearTimeout(T.timer); T.paused = true; $("#tr-pause").innerHTML = icon("play", 14);
  const bar = $("#tr-bar"), w = getComputedStyle(bar).width; bar.style.transition = "none"; bar.style.width = w;
}
async function endTour() {
  clearTimeout(T.timer); T.tok++;
  if (T.cur?.done) { const d = T.cur.done; T.cur = null; await d(); }
  S.touring = false; hl(null); document.body.classList.remove("touring");
  $("#tour").classList.remove("on"); setTimeout(() => ($("#tour").hidden = true), 300);
}
$("#tr-next").onclick = () => goStep(T.i + 1);
$("#tr-prev").onclick = () => goStep(Math.max(0, T.i - 1));
$("#tr-pause").onclick = pauseTour;
$("#tr-exit").onclick = endTour;
$("#tr-explore").onclick = endTour;
$("#tr-again").onclick = () => goStep(0);

init().catch((e) => { $("#pane").textContent = "Could not load: " + e.message; });
