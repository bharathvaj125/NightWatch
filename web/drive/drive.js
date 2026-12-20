import { icon, api, form, $, esc, KIND_ICON, toast, fmtDist, gauge, animateGauges } from "/shared/api.js?v=5";
import { ML, COLORS, BASEMAPS, ll, fc, hazardFC, installImages, labelAnchor, setData, boundsOf, savedBase, rememberBase } from "/shared/map.js?v=8";

const st = { watch: null, sim: null, spoken: new Set(), last: 0, pos: null, speed: null, heading: null, rec: null,
  adv: null, advPos: null, routes: [], segments: [], hazards: [], fitted: false, banner: "" };
const SIM_ROUTE = "tn-chennai-krishnagiri", SIM_FROM_M = 108000; // NH-48 near Vellore: humps, a pothole, two dark trucks
const nav = { active: false, follow: true, cur: null, from: null, to: null, t0: 0, dur: 600, last: 0, followAt: 0, loop: false };
const ROUND = { "line-cap": "round", "line-join": "round" };
const zw = (a, b, c) => ["interpolate", ["exponential", 1.5], ["zoom"], 7, a, 13, b, 17, c];
const TONE_COLOR = ["match", ["get", "tone"], "red", COLORS.red, "amber", COLORS.amber, "green", COLORS.green, COLORS.grey];
// All roads as runs of same-coloured stretches (from /api/network): light enough for a phone.
const segFC = () => fc(st.segments.map((g) => ({ type: "Feature", properties: { status: g.status }, geometry: { type: "LineString", coordinates: g.line.map(ll) } })));
const allBounds = () => boundsOf(st.routes.flatMap((r) => r.line.map(ll)));
let map = null, puck = null;

async function init() {
  const cfg = await api("/api/config");
  $("#brand").textContent = cfg.brand;
  if (cfg.demo_rows > 0) $("#demo").hidden = false;
  document.querySelectorAll(".bottomnav button").forEach((b) => (b.onclick = () => {
    document.querySelectorAll(".bottomnav button").forEach((x) => x.classList.toggle("on", x === b));
    ["drive", "check", "record"].forEach((t) => ($("#t-" + t).hidden = t !== b.dataset.t));
    if (b.dataset.t === "drive") map?.resize();
  }));
  $("#gps").onclick = startGps;
  $("#sim").onclick = startSim;
  $("#end").onclick = endDrive;
  $("#recenter").onclick = recenter;
  $("#camon").onclick = openCam;
  $("#snap").onclick = torchCheck;
  $("#up").onclick = () => check($("#f1").files[0], $("#f2").files[0]);
  $("#rec").onclick = startRec;
  $("#stop").onclick = stopRec;
  $("#veh").onchange = () => { st.last = 0; loadRoad(); };
  new ResizeObserver(() => document.body.style.setProperty("--sheet-h", $("#sheet").offsetHeight + "px")).observe($("#sheet"));
  setupMap();
  loadRoad();
}

// ------------------------------------------------------------------ map
function setupMap() {
  if (!ML) { $("#nmap").innerHTML = '<div class="nomap">The map needs internet the first time. Speeds and voice alerts still work.</div>'; return; }
  const base = savedBase("map"); rememberBase(base);
  map = new ML.Map({ container: "nmap", style: BASEMAPS[base].style, center: [78.6, 10.9], zoom: 6.2, attributionControl: false, maxPitch: 70, fadeDuration: 100 });
  map.__dark = BASEMAPS[base].dark;
  window.npMap = map; // handy from the browser console
  map.addControl(new ML.AttributionControl({ compact: true }), "bottom-right");
  installImages(map, { pulse: false });
  map.on("style.load", () => { addLayers(); paintRoad(); });
  // Keep the credits folded behind the (i) button so they never cover the speed signs.
  map.on("load", () => document.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"));
  map.on("dragstart", breakFollow);
  map.on("rotatestart", (e) => { if (e.originalEvent) breakFollow(); });
  const el = document.createElement("div"); el.className = "puck";
  el.innerHTML = `<svg viewBox="0 0 40 40" width="40" height="40"><circle cx="20" cy="20" r="18" fill="#1a73e826"/>
    <path d="M20 5 L32 32 L20 25.5 L8 32 Z" fill="#1a73e8" stroke="#fff" stroke-width="2.6" stroke-linejoin="round"/></svg>`;
  puck = new ML.Marker({ element: el, rotationAlignment: "map", pitchAlignment: "map" });
}

function addLayers() {
  const before = labelAnchor(map), dark = map.__dark;
  map.addSource("st", { type: "geojson", data: segFC() });
  map.addSource("hz", { type: "geojson", data: hazardFC(st.hazards.filter((h) => h.status !== "closed")) });
  map.addSource("next", { type: "geojson", data: fc([]) });
  // Navigation look: clear road blue, orange and red only where the safe speed drops.
  map.addLayer({ id: "st-case", type: "line", source: "st", layout: ROUND,
    paint: { "line-color": dark ? "#000" : "#fff", "line-opacity": dark ? 0.75 : 1, "line-width": zw(3, 11, 26) } }, before);
  map.addLayer({ id: "st-line", type: "line", source: "st", layout: ROUND,
    paint: { "line-color": ["match", ["get", "status"], "red", COLORS.red, "amber", COLORS.amber, COLORS.blue], "line-width": zw(1.6, 7, 18) } }, before);
  map.addLayer({ id: "next", type: "circle", source: "next",
    paint: { "circle-radius": 15, "circle-color": "rgba(234,67,53,.18)", "circle-stroke-color": COLORS.red, "circle-stroke-width": 2.5 } });
  map.addLayer({ id: "hz-dot", type: "circle", source: "hz", maxzoom: 14,
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 3.5, 14, 6], "circle-color": TONE_COLOR, "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
  map.addLayer({ id: "hz", type: "symbol", source: "hz", minzoom: 14,
    layout: { "icon-image": ["concat", "badge-", ["get", "kind"], "-", ["get", "tone"]], "icon-allow-overlap": true,
      "icon-size": ["interpolate", ["linear"], ["zoom"], 14, 0.85, 17, 1.05], "icon-pitch-alignment": "viewport" } });
}

async function loadRoad() {
  try {
    if (!st.routes.length) st.routes = await api("/api/routes");
    const net = await api("/api/network?" + new URLSearchParams({ vehicle: $("#veh").value, night: isNight() }));
    st.segments = net.segments;
    st.hazards = await api("/api/hazards");
    paintRoad();
  } catch { /* offline: speeds still come from /api/advice when back */ }
}

function paintRoad() {
  if (!map?.getSource("st")) return;
  setData(map, "st", segFC());
  setData(map, "hz", hazardFC(st.hazards.filter((h) => h.status !== "closed")));
  if (!nav.active && !st.fitted && st.routes.length) { st.fitted = true; map.fitBounds(allBounds(), { padding: pad(), duration: 0 }); }
}

const sheetH = () => $("#sheet").offsetHeight;
const pad = () => ({ top: 110, bottom: sheetH() + 30, left: 30, right: 30 });
const navPad = () => ({ top: Math.round(innerHeight * 0.36), bottom: sheetH(), left: 0, right: 0 });
const navZoom = () => (st.sim ? 15.6 : 16.6);

// The camera glides between GPS fixes instead of jumping, and turns with the road (heading up).
function moveTo(lng, lat, brg) {
  if (!map) return;
  const now = performance.now();
  if (!nav.cur) {
    nav.cur = { lng, lat, brg: brg ?? 0 };
    puck.setLngLat([lng, lat]).setRotation(nav.cur.brg).addTo(map);
    map.easeTo({ center: [lng, lat], zoom: navZoom(), pitch: 60, bearing: nav.cur.brg, padding: navPad(), duration: 1500 });
    nav.followAt = now + 1550;
  }
  nav.from = { ...nav.cur };
  nav.to = { lng, lat, brg: brg ?? nav.cur.brg };
  nav.dur = nav.last ? Math.min(2000, Math.max(250, now - nav.last)) : 500;
  nav.last = now; nav.t0 = now;
  if (!nav.loop) { nav.loop = true; requestAnimationFrame(frame); }
}
function frame(now) {
  if (!nav.active || !nav.to) { nav.loop = false; return; }
  const k = Math.min(1, (now - nav.t0) / nav.dur), a = nav.from, b = nav.to;
  const d = ((b.brg - a.brg + 540) % 360) - 180;
  nav.cur = { lng: a.lng + (b.lng - a.lng) * k, lat: a.lat + (b.lat - a.lat) * k, brg: (a.brg + d * k + 360) % 360 };
  puck.setLngLat([nav.cur.lng, nav.cur.lat]).setRotation(nav.cur.brg);
  if (nav.follow && now >= nav.followAt) map.jumpTo({ center: [nav.cur.lng, nav.cur.lat], bearing: nav.cur.brg });
  requestAnimationFrame(frame);
}
function breakFollow() { if (nav.active && nav.follow) { nav.follow = false; $("#recenter").hidden = false; } }
function recenter() {
  nav.follow = true; $("#recenter").hidden = true;
  if (nav.cur) map.easeTo({ center: [nav.cur.lng, nav.cur.lat], bearing: nav.cur.brg, zoom: navZoom(), pitch: 60, padding: navPad(), duration: 800 });
  nav.followAt = performance.now() + 820;
}

// ------------------------------------------------------------------ advice
async function update(lat, lon, kmh, heading) {
  if ((heading == null || Number.isNaN(heading)) && st.pos && hav(st.pos, [lat, lon]) > 6) heading = brg(st.pos, [lat, lon]);
  if (heading == null || Number.isNaN(heading)) heading = st.heading;
  st.pos = [lat, lon]; st.speed = kmh; st.heading = heading;
  $("#spd").textContent = kmh != null ? Math.round(kmh) : "--";
  moveTo(lon, lat, heading);
  overSpeed(); banner();
  const now = Date.now();
  if (now - st.last < 2500) return;
  st.last = now;
  const q = new URLSearchParams({ lat, lon, vehicle: $("#veh").value, night: isNight() });
  if (heading != null) q.set("heading", heading);
  let a;
  try { a = await api("/api/advice?" + q); } catch (e) { $("#why").textContent = "No network: " + e.message; return; }
  st.adv = a; st.advPos = [lat, lon];
  if (a.on_route) {
    $("#legal").textContent = a.legal_kmh;
    $("#posted").textContent = a.posted_kmh ?? "--";
    const safe = a.advisory_kmh != null ? Math.round(a.advisory_kmh) : null;
    $("#safe").textContent = safe ?? "--";
    $("#safe-sg").classList.toggle("ok", safe != null && a.posted_kmh != null && safe >= a.posted_kmh);
    $("#why").textContent = a.stretch.binding ? a.stretch.binding.text : `${a.route.name}, km ${(a.chainage_m / 1000).toFixed(1)}`;
  } else $("#why").textContent = a.message || "Not on a monitored road.";
  overSpeed(); banner();
  for (const x of a.alerts || []) {
    if (!x.say || st.spoken.has(x.hazard_id) || x.distance_m > 600) continue;
    st.spoken.add(x.hazard_id);
    say(x.say);
  }
}
function overSpeed() {
  const safe = +$("#safe").textContent;
  $("#now").classList.toggle("over", st.speed != null && safe > 0 && st.speed > safe + 3);
}
function setBanner(cls, ico, big, text) {
  const key = cls + ico + big + text; if (key === st.banner) return; st.banner = key;
  $("#banner").className = "banner " + cls; $("#b-ico").innerHTML = ico; $("#b-big").textContent = big; $("#b-text").textContent = text;
}
// Distance to the next hazard counts down between server lookups, from how far the car has moved.
function banner() {
  const a = st.adv;
  if (!a) { setNext(null); return setBanner("calm", nav.active ? icon("signal", 26) : icon("road", 26), nav.active ? "Finding your road" : "Ready", nav.active ? "Looking up the road you are on" : "Start GPS, or try a demo night drive on NH-48 near Vellore"); }
  if (!a.on_route) { setNext(null); $("#next").hidden = true; return setBanner("calm", icon("pin", 26), "Off the pilot roads", a.message || ""); }
  const moved = st.advPos && st.pos ? hav(st.advPos, st.pos) : 0;
  const al = (a.alerts || []).map((x) => ({ ...x, d: Math.max(0, x.distance_m - moved) })).filter((x) => x.d < 2500 && x.distance_m - moved > -40);
  const x = al[0], y = al[1];
  $("#next").hidden = !y; if (y) $("#next").textContent = `Then: ${y.title} in ${fmtDist(y.d)}`;
  if (!x) { setNext(null); return setBanner("clear", icon("check", 26), "Road clear", `No reported hazard in the next 2.5 km · km ${(a.chainage_m / 1000).toFixed(1)}`); }
  const danger = ["dark_vehicle", "obstruction"].includes(x.kind);
  const slow = a.slow_to_kmh && st.speed && st.speed > a.slow_to_kmh + 3 ? ` · slow to ${Math.round(a.slow_to_kmh)}` : "";
  setBanner(danger ? "danger" : "warn", KIND_ICON[x.kind] || icon("sign", 26), fmtDist(x.d), `${x.title}${x.side ? ` on the ${x.side}` : ""}${slow}`);
  setNext(x.hazard_id);
}
function setNext(id) {
  if (!map?.getSource("next")) return;
  const h = id && st.hazards.find((z) => z.id === id);
  setData(map, "next", fc(h ? [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [h.lon, h.lat] } }] : []));
}
const isNight = () => { const h = new Date().getHours(); return h >= 18 || h < 6 || st.sim != null; };
function say(text) {
  if (!$("#voice").checked || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text); u.rate = 1.05; speechSynthesis.speak(u);
}

function driving(on) {
  nav.active = on;
  $("#gps").hidden = on; $("#sim").hidden = on; $("#end").hidden = !on;
  if (!on) {
    nav.cur = null; nav.to = null; nav.follow = true; puck?.remove(); $("#recenter").hidden = true;
    st.adv = null; st.pos = null; st.speed = null; $("#spd").textContent = "--"; $("#now").classList.remove("over"); banner();
    if (map) map.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });
    if (map && st.routes.length) map.fitBounds(allBounds(), { padding: pad(), pitch: 0, bearing: 0, duration: 1200 });
  }
}

function startGps() {
  stopSim();
  if (!navigator.geolocation) return toast("No GPS on this device.", "err");
  if (st.watch) navigator.geolocation.clearWatch(st.watch);
  driving(true); banner();
  st.watch = navigator.geolocation.watchPosition(
    (p) => update(p.coords.latitude, p.coords.longitude, p.coords.speed != null ? p.coords.speed * 3.6 : null, p.coords.heading),
    (e) => toast("GPS: " + e.message, "err"), { enableHighAccuracy: true, maximumAge: 1000 });
  try { navigator.wakeLock?.request("screen"); } catch { /* optional */ }
}

// Simulated night drive along the demo corridor, 10x real time.
async function startSim() {
  if (st.watch) navigator.geolocation.clearWatch(st.watch), (st.watch = null);
  stopSim();
  if (!st.routes.length) st.routes = await api("/api/routes");
  const r = st.routes.find((x) => x.id === SIM_ROUTE) || st.routes[0], line = r.line, cum = [0];
  for (let i = 1; i < line.length; i++) cum.push(cum[i - 1] + hav(line[i - 1], line[i]));
  let d = r.id === SIM_ROUTE ? SIM_FROM_M : 2000, kmh = 70;
  st.spoken.clear(); st.last = 0;
  st.sim = setInterval(() => {
    d += (kmh / 3.6) * 0.5 * 10;
    if (d >= cum.at(-1)) { toast("Demo drive finished", "ok"); return endDrive(); }
    let i = cum.findIndex((c) => c > d); if (i < 1) i = 1;
    const f = (d - cum[i - 1]) / (cum[i] - cum[i - 1] || 1);
    const lat = line[i - 1][0] + f * (line[i][0] - line[i - 1][0]), lon = line[i - 1][1] + f * (line[i][1] - line[i - 1][1]);
    const target = +$("#safe").textContent || 70;
    kmh += Math.max(-4, Math.min(2, target - kmh)) * 0.5;
    const j = Math.min(line.length - 1, i + 2);
    update(lat, lon, kmh, brg(line[i - 1], line[j]));
  }, 500);
  driving(true); banner();
  toast(`Simulating ${r.name.split(" (")[0]}, night, 10x speed`);
  loadRoad();
}
function stopSim() { if (st.sim) clearInterval(st.sim); st.sim = null; }
function endDrive() {
  stopSim();
  if (st.watch) navigator.geolocation.clearWatch(st.watch), (st.watch = null);
  speechSynthesis?.cancel?.();
  driving(false);
}
const rad = (x) => (x * Math.PI) / 180;
function hav(a, b) { const dLa = rad(b[0] - a[0]), dLo = rad(b[1] - a[1]); const h = Math.sin(dLa / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLo / 2) ** 2; return 12742000 * Math.asin(Math.sqrt(h)); }
function brg(a, b) { const y = Math.sin(rad(b[1] - a[1])) * Math.cos(rad(b[0])); const x = Math.cos(rad(a[0])) * Math.sin(rad(b[0])) - Math.sin(rad(a[0])) * Math.cos(rad(b[0])) * Math.cos(rad(b[1] - a[1])); return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360; }

// ---------------------------------------------------------- self-check
let stream = null;
async function openCam() {
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1920 } }, audio: false });
    $("#cam").srcObject = stream; await $("#cam").play(); $("#snap").disabled = false; $("#vf-empty").hidden = true;
    const caps = stream.getVideoTracks()[0].getCapabilities?.() || {};
    if (!caps.torch) $("#res").innerHTML = `<div class="small muted">This browser cannot switch the torch. Use “two photos” above instead.</div>`;
  } catch (e) { toast("Camera: " + e.message, "err"); }
}
const frame2 = () => new Promise((ok) => {
  const v = $("#cam"), c = document.createElement("canvas");
  c.width = v.videoWidth; c.height = v.videoHeight; c.getContext("2d").drawImage(v, 0, 0);
  c.toBlob((b) => ok(new File([b], "f.jpg", { type: "image/jpeg" })), "image/jpeg", 0.92);
});
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function torchCheck() {
  const track = stream.getVideoTracks()[0];
  $("#res").innerHTML = '<span class="spinner"></span> hold still...';
  try {
    await track.applyConstraints({ advanced: [{ torch: false }] }); await wait(500);
    const nf = await frame2();
    await track.applyConstraints({ advanced: [{ torch: true }] }); await wait(700);
    const fl = await frame2();
    await track.applyConstraints({ advanced: [{ torch: false }] });
    await check(fl, nf);
  } catch (e) { $("#res").textContent = "Torch: " + e.message; }
}
async function check(fl, nf) {
  if (!fl) return toast("Need a flash photo.", "err");
  $("#res").innerHTML = '<span class="spinner"></span> checking...';
  try {
    const r = await api("/api/visibility/check", { method: "POST", body: form({ flash: fl, noflash: nf, vehicle_class: $("#vc").value, save: false }) });
    $("#res").innerHTML = `<div class="card"><div class="gauge">${gauge(r.score, r.verdict, 84)}<div><span class="pill ${r.verdict}">${r.verdict}</span>
        ${r.seeing?.est_seeing_m ? `<div class="small" style="margin-top:6px">A driver on low beam sees this rear at about <b>${Math.round(r.seeing.est_seeing_m)} m</b>.</div>` : ""}</div></div>
      <ul class="small">${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      ${r.annotated_url ? `<img class="evidence" src="${r.annotated_url}" alt="checked photo">` : ""}
      <div class="small muted">${r.warnings.map(esc).join("<br>")}</div></div>
      ${nf ? `<div class="card small"><b>Field test:</b> what do your own eyes say, up close? This saves both photos to the phone with your answer in the file name.
        <div class="row" style="margin-top:8px"><button data-truth="yes">Tape is good</button><button data-truth="no">Bad, fake or missing</button></div></div>` : ""}`;
    animateGauges($("#res"));
    $("#res").querySelectorAll("[data-truth]").forEach((btn) => (btn.onclick = () => saveField(btn, fl, nf)));
  } catch (e) { $("#res").textContent = e.message; }
}

// Field samples: names that scripts/import_field.py understands (np_<time>_<compliant>_<class>_<which>.jpg).
async function saveField(btn, fl, nf) {
  const d = new Date(), two = (n) => String(n).padStart(2, "0");
  const base = `np_${two(d.getDate())}${two(d.getHours())}${two(d.getMinutes())}${two(d.getSeconds())}_${btn.dataset.truth}_${$("#vc").value.replace("_", "-")}`;
  for (const [f, which] of [[fl, "flash"], [nf, "noflash"]]) {
    const a = document.createElement("a"); a.href = URL.createObjectURL(f); a.download = `${base}_${which}.jpg`;
    document.body.append(a); a.click(); a.remove(); await wait(600);
  }
  btn.parentElement.innerHTML = "Saved two photos to Downloads. Next vehicle.";
}

// --------------------------------------------------------- road record
async function startRec() {
  if (typeof DeviceMotionEvent?.requestPermission === "function") {
    try { if ((await DeviceMotionEvent.requestPermission()) !== "granted") return; } catch { return; }
  }
  st.rec = { rows: [], fix: null, t0: performance.now(), dev: [], bumps: 0, lastBump: 0 };
  st.rec.gw = navigator.geolocation?.watchPosition((p) => (st.rec.fix = p.coords), null, { enableHighAccuracy: true });
  st.rec.h = (e) => {
    const a = e.accelerationIncludingGravity; if (!a || a.x == null) return;
    const R = st.rec, f = R.fix, t = (performance.now() - R.t0) / 1000;
    R.rows.push([t.toFixed(3), a.x.toFixed(4), a.y.toFixed(4), a.z.toFixed(4), f ? f.latitude.toFixed(6) : "", f ? f.longitude.toFixed(6) : "", f && f.speed != null ? f.speed.toFixed(2) : ""]);
    const dev = (Math.hypot(a.x, a.y, a.z) - 9.81) / 9.81;
    R.dev.push(dev); if (R.dev.length > 400) R.dev.shift();
    if (Math.abs(dev) > 0.35 && t - R.lastBump > 0.8) { R.bumps++; R.lastBump = t; }
  };
  window.addEventListener("devicemotion", st.rec.h);
  $("#rec").disabled = true; $("#stop").disabled = false; $("#recs").textContent = "Recording. Drive normally.";
  requestAnimationFrame(recTick);
}
function recTick() {
  const R = st.rec; if (!R || !$("#rec").disabled) return;
  const t = (performance.now() - R.t0) / 1000;
  $("#r-time").textContent = `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  $("#r-n").textContent = R.rows.length; $("#r-bumps").textContent = R.bumps;
  $("#r-gps").textContent = R.fix ? `±${Math.round(R.fix.accuracy)} m` : "waiting";
  const cv = $("#spark"), W = cv.clientWidth, H = cv.clientHeight, dpr = Math.min(2, devicePixelRatio || 1);
  if (cv.width !== W * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  g.strokeStyle = "#ffffff14"; g.beginPath(); g.moveTo(0, H / 2); g.lineTo(W, H / 2); g.stroke();
  g.strokeStyle = COLORS.blue; g.lineWidth = 1.5; g.beginPath();
  R.dev.forEach((v, i) => { const x = (i / 400) * W, y = H / 2 - Math.max(-1, Math.min(1, v / 0.8)) * (H / 2 - 4); i ? g.lineTo(x, y) : g.moveTo(x, y); });
  g.stroke();
  requestAnimationFrame(recTick);
}
async function stopRec() {
  window.removeEventListener("devicemotion", st.rec.h);
  if (st.rec.gw != null) navigator.geolocation.clearWatch(st.rec.gw);
  $("#rec").disabled = false; $("#stop").disabled = true;
  const rows = st.rec.rows.filter((r) => r[4] !== "");
  if (rows.length < 500) return ($("#recs").textContent = "Too short or no GPS: nothing uploaded.");
  const csv = "t,ax,ay,az,lat,lon,speed\n" + rows.map((r) => r.join(",")).join("\n");
  $("#recres").innerHTML = '<span class="spinner"></span> uploading...';
  try {
    const r = await api("/api/vibration/ingest", { method: "POST", body: form({ motion: new File([csv], "drive.csv", { type: "text/csv" }), night: isNight() }) });
    $("#recres").innerHTML = `<div class="card small">Found ${r.events.length} event(s): ${r.events.map((e) => `${e.kind} (${e.peak_g} g)`).join(", ") || "none"}. ${r.hazards.length} update(s) sent to the road authority's ledger. Thank you.</div>`;
    toast("Drive uploaded", "ok");
  } catch (e) { $("#recres").textContent = e.message; }
}

init().catch((e) => ($("#why").textContent = e.message));

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/drive/sw.js", { scope: "/drive/" }).catch(() => {});
