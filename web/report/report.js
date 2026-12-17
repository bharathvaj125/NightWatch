import { api, form, $, esc, ago, KIND_ICON, toast, fmtDist } from "/shared/api.js?v=4";
import { ML, COLORS, BASEMAPS, fc, hazardFC, installImages, setData, circle, savedBase, rememberBase } from "/shared/map.js?v=7";
import { signReport, reporterId } from "/shared/sign.js";

const st = { kind: null, stream: null, blob: null, meta: null, motion: [], sent: false, hazards: null };
const QKEY = "nightproof_queue_v1";
const STATUS_TEXT = { open: "Open", confirmed: "Confirmed", assigned: "Assigned", fix_reported: "Fix reported", closed: "Verified fixed", reopened: "Reopened", rejected: "Not accepted" };
let map = null;

async function init() {
  try { const cfg = await api("/api/config"); $("#brand").textContent = cfg.brand; if (cfg.demo_rows > 0) $("#demo").hidden = false; } catch {}
  document.querySelectorAll("#kinds button").forEach((b) => (b.onclick = () => {
    document.querySelectorAll("#kinds button").forEach((x) => x.classList.toggle("on", x === b));
    st.kind = b.dataset.k; st.sent = false; ready();
  }));
  $("#open").onclick = openCam;
  $("#take").onclick = take;
  $("#retake").onclick = () => { st.blob = null; st.meta = null; $("#shot").hidden = true; $("#retake").hidden = true; $("#loc").hidden = true; ready(); openCam(); };
  $("#send").onclick = send;
  window.addEventListener("devicemotion", (e) => {
    const a = e.accelerationIncludingGravity; if (!a || a.x == null) return;
    st.motion.push([+a.x.toFixed(3), +a.y.toFixed(3), +a.z.toFixed(3)]); if (st.motion.length > 60) st.motion.shift();
  });
  const net = () => { $("#net").textContent = navigator.onLine ? "online" : "offline: will queue"; $("#net").classList.toggle("off", !navigator.onLine); };
  window.addEventListener("online", () => { net(); flush(); });
  window.addEventListener("offline", net); net();
  renderQueue(); flush(); mine(); ready();
}

function ready() {
  $("#send").disabled = !(st.kind && st.blob && st.meta);
  const step = st.sent ? 4 : !st.kind ? 1 : !(st.blob && st.meta) ? 2 : 3;
  document.querySelectorAll("#steps li").forEach((li) => {
    const s = +li.dataset.s;
    li.classList.toggle("done", s < step); li.classList.toggle("on", s === step);
  });
}

async function openCam() {
  if (typeof DeviceMotionEvent?.requestPermission === "function") { try { await DeviceMotionEvent.requestPermission(); } catch {} }
  try {
    st.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1600 } }, audio: false });
    const v = $("#cam"); v.hidden = false; $("#shot").hidden = true; $("#vf-empty").hidden = true; $("#corners").hidden = false;
    v.srcObject = st.stream; await v.play();
    $("#take").disabled = false;
  } catch (e) { toast("Camera: " + e.message, "err"); }
}

function where() {
  return new Promise((ok, no) => navigator.geolocation ? navigator.geolocation.getCurrentPosition(
    (p) => ok(p.coords), (e) => no(new Error("Location: " + e.message)), { enableHighAccuracy: true, timeout: 15000, maximumAge: 5000 })
    : no(new Error("No location on this device")));
}

async function take() {
  const v = $("#cam"), c = document.createElement("canvas");
  c.width = v.videoWidth; c.height = v.videoHeight; c.getContext("2d").drawImage(v, 0, 0);
  const ts = Date.now();
  $("#flash").classList.remove("go"); void $("#flash").offsetWidth; $("#flash").classList.add("go");
  st.blob = await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.9));
  $("#shot").src = URL.createObjectURL(st.blob); $("#shot").hidden = false; v.hidden = true; $("#corners").hidden = true;
  st.stream.getTracks().forEach((t) => t.stop()); $("#take").disabled = true; $("#retake").hidden = false;
  $("#loc").hidden = false; $("#loc").innerHTML = '<span class="spinner"></span> getting location...';
  try {
    const g = await where();
    st.meta = { lat: g.latitude, lon: g.longitude, accuracy_m: g.accuracy, capture_ts: ts, captured_in_app: true, motion: st.motion.slice(-30) };
    $("#loc").textContent = `📍 ±${Math.round(g.accuracy)} m · ${new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
    showMap(g.latitude, g.longitude, g.accuracy);
  } catch (e) { st.meta = null; $("#loc").textContent = "⚠ " + e.message; toast(e.message, "err"); }
  ready();
}

// A small map of where you are, with hazards others already reported nearby (yours will merge with them).
async function showMap(lat, lon, acc) {
  $("#mapbox").hidden = false;
  try { st.hazards = st.hazards || await api("/api/hazards"); } catch { st.hazards = []; }
  const near = st.hazards.filter((h) => !["closed", "rejected"].includes(h.status))
    .map((h) => ({ ...h, d: hav([lat, lon], [h.lat, h.lon]) })).filter((h) => h.d < 800).sort((a, b) => a.d - b.d);
  $("#nearby").innerHTML = near.length
    ? `<b>${near.length} open hazard${near.length > 1 ? "s" : ""} within 800 m.</b> If yours is the same one, it adds weight to it.<br>` +
      near.slice(0, 3).map((h) => `${KIND_ICON[h.kind] || "•"} H${h.id} ${esc(h.title)} · ${fmtDist(h.d)} · ${STATUS_TEXT[h.status] || h.status}`).join("<br>")
    : '<span class="muted">No open hazards reported within 800 m. Yours will be the first.</span>';
  if (!ML) return;
  const me = [lon, lat], acc_ = Math.max(10, Math.min(acc || 30, 500));
  const draw = () => {
    setData(map, "me", fc([{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: me } }]));
    setData(map, "acc", fc([circle(me, acc_)]));
    setData(map, "hz", hazardFC(near));
    map.jumpTo({ center: me, zoom: near.length ? 15 : 16 });
  };
  if (map) return draw();
  const base = savedBase("map"); rememberBase(base);
  map = new ML.Map({ container: "rmap", style: BASEMAPS[base].style, center: me, zoom: 15.5, attributionControl: false, interactive: true, dragRotate: false });
  map.addControl(new ML.AttributionControl({ compact: true }), "bottom-right");
  installImages(map, { pulse: false });
  map.on("load", () => {
    document.querySelector("#rmap .maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show");
    map.addSource("acc", { type: "geojson", data: fc([]) });
    map.addSource("me", { type: "geojson", data: fc([]) });
    map.addSource("hz", { type: "geojson", data: fc([]) });
    map.addLayer({ id: "acc", type: "fill", source: "acc", paint: { "fill-color": COLORS.blue, "fill-opacity": 0.15 } });
    map.addLayer({ id: "acc-l", type: "line", source: "acc", paint: { "line-color": COLORS.blue, "line-opacity": 0.5 } });
    map.addLayer({ id: "hz", type: "symbol", source: "hz", layout: { "icon-image": ["concat", "badge-", ["get", "kind"], "-", ["get", "tone"]], "icon-allow-overlap": true, "icon-size": 0.9 } });
    map.addLayer({ id: "me", type: "circle", source: "me", paint: { "circle-radius": 8, "circle-color": COLORS.blue, "circle-stroke-color": "#fff", "circle-stroke-width": 3 } });
    draw();
  });
}

async function send() {
  $("#send").disabled = true;
  const meta = await signReport(st.blob, { ...st.meta, kind: st.kind, note: $("#note").value.trim() });
  const item = { meta, img: await toB64(st.blob) };
  st.blob = null; st.meta = null; $("#note").value = "";
  if (!navigator.onLine) { queue(item); done(); $("#out").innerHTML = `<div class="card result">📥 <b>Saved on this phone.</b> It will send itself when you are back online (within 72 h).</div>`; return; }
  $("#out").innerHTML = '<span class="spinner"></span> sending...';
  await upload(item, true);
  done();
}
function done() {
  st.sent = true; $("#shot").hidden = true; $("#retake").hidden = true; $("#loc").hidden = true; $("#vf-empty").hidden = false;
  st.kind = null; document.querySelectorAll("#kinds button").forEach((x) => x.classList.remove("on"));
  ready();
}

async function upload(item, show) {
  const blob = await (await fetch(item.img)).blob();
  try {
    const r = await api("/api/reports", { method: "POST", body: form({ photo: new File([blob], "r.jpg", { type: "image/jpeg" }), meta: JSON.stringify(item.meta) }) });
    if (show) {
      $("#out").innerHTML = r.accepted
        ? `<div class="card result"><b style="color:var(--pass)">✓ Received.</b> Hazard H${r.hazard_id}${r.merged ? " (others reported it too, so it gets stronger)" : ""}. The road authority sees it now.<div style="margin-top:6px">${checks(r.checks)}</div></div>`
        : `<div class="card result"><b style="color:var(--fail)">Not accepted.</b>${checks(r.checks)}</div>`;
      if (r.accepted) toast("Report received", "ok");
    }
    mine();
    return true;
  } catch (e) {
    if (show) { queue({ ...item, meta: { ...item.meta, queued_offline: true } }); $("#out").innerHTML = `<div class="card result">Could not reach the server; saved on this phone to send later.</div>`; }
    return false;
  }
}
const checks = (cs) => cs.map((c) => `<div class="check small"><span class="s ${c.status}">${c.status.toUpperCase()}</span><span>${esc(c.name)}: ${esc(c.detail)}</span></div>`).join("");
const toB64 = (b) => new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(b); });

function queue(item) {
  item.meta.queued_offline = true;
  const q = JSON.parse(localStorage.getItem(QKEY) || "[]"); q.push(item);
  try { localStorage.setItem(QKEY, JSON.stringify(q.slice(-10))); } catch { toast("Phone storage full; report not saved.", "err"); }
  renderQueue();
}
function renderQueue() {
  const q = JSON.parse(localStorage.getItem(QKEY) || "[]");
  $("#queue").textContent = q.length ? `📥 ${q.length} report(s) waiting for network.` : "";
}
async function flush() {
  if (!navigator.onLine) return;
  const q = JSON.parse(localStorage.getItem(QKEY) || "[]"), left = [];
  for (const it of q) if (!(await upload(it, false))) left.push(it);
  localStorage.setItem(QKEY, JSON.stringify(left)); renderQueue();
  if (q.length && left.length < q.length) toast(`${q.length - left.length} saved report(s) sent`, "ok");
}
// Each report shows where it is on the way to a verified fix, like a parcel tracker.
async function mine() {
  try {
    const rows = await api("/api/reports/mine?reporter=" + (await reporterId()));
    $("#mine").innerHTML = rows.map((h) => {
      const step = { assigned: 1, fix_reported: 2, closed: 3 }[h.status] ?? 0;
      return `<div class="card rep"><div class="top"><span>${KIND_ICON[h.kind] || "•"} <b>H${h.id}</b> ${esc(h.title)}</span><span class="pill ${h.status}">${STATUS_TEXT[h.status] || h.status}</span></div>
        <div class="small muted">${ago(h.created_at)} ago</div>
        ${h.status === "rejected" ? "" : `<div class="track"><span class="bar" style="width:${step * 25}%"></span>${["Reported", "Assigned", "Fix reported", "Verified fixed"].map((t, i) => `<div class="${i <= step ? "done" : ""}"><i>${i <= step ? "✓" : i + 1}</i>${t}</div>`).join("")}</div>`}</div>`;
    }).join("") || '<span class="small muted">None yet. Your reports and their progress show here.</span>';
  } catch {}
}
const rad = (x) => (x * Math.PI) / 180;
function hav(a, b) { const dLa = rad(b[0] - a[0]), dLo = rad(b[1] - a[1]); const h = Math.sin(dLa / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLo / 2) ** 2; return 12742000 * Math.asin(Math.sqrt(h)); }

init();

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/report/sw.js", { scope: "/report/" }).catch(() => {});
