import { api, form, $, esc, ago } from "/shared/api.js";
import { signReport, reporterId } from "/shared/sign.js";

const st = { kind: null, stream: null, blob: null, meta: null, motion: [] };
const QKEY = "nightproof_queue_v1";

async function init() {
  try { const cfg = await api("/api/config"); $("#brand").textContent = cfg.brand; if (cfg.demo_rows > 0) $("#demo").hidden = false; } catch {}
  document.querySelectorAll("#kinds button").forEach((b) => b.onclick = () => {
    document.querySelectorAll("#kinds button").forEach((x) => x.classList.toggle("on", x === b));
    st.kind = b.dataset.k; ready();
  });
  $("#open").onclick = openCam;
  $("#take").onclick = take;
  $("#send").onclick = send;
  window.addEventListener("devicemotion", (e) => {
    const a = e.accelerationIncludingGravity; if (!a || a.x == null) return;
    st.motion.push([+a.x.toFixed(3), +a.y.toFixed(3), +a.z.toFixed(3)]); if (st.motion.length > 60) st.motion.shift();
  });
  window.addEventListener("online", flush);
  renderQueue(); flush(); mine();
}
const ready = () => ($("#send").disabled = !(st.kind && st.blob));

async function openCam() {
  if (typeof DeviceMotionEvent?.requestPermission === "function") { try { await DeviceMotionEvent.requestPermission(); } catch {} }
  try {
    st.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1600 } }, audio: false });
    const v = $("#cam"); v.hidden = false; $("#shot").hidden = true; v.srcObject = st.stream; await v.play();
    $("#take").disabled = false;
  } catch (e) { $("#out").textContent = "Camera: " + e.message; }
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
  st.blob = await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.9));
  $("#shot").src = URL.createObjectURL(st.blob); $("#shot").hidden = false; v.hidden = true;
  st.stream.getTracks().forEach((t) => t.stop()); $("#take").disabled = true;
  $("#out").innerHTML = '<span class="spinner"></span> getting location...';
  try {
    const g = await where();
    st.meta = { lat: g.latitude, lon: g.longitude, accuracy_m: g.accuracy, capture_ts: ts, captured_in_app: true, motion: st.motion.slice(-30) };
    $("#out").textContent = `Location ±${Math.round(g.accuracy)} m.`;
  } catch (e) { st.blob = null; $("#out").textContent = e.message; }
  ready();
}

async function send() {
  $("#send").disabled = true;
  const meta = await signReport(st.blob, { ...st.meta, kind: st.kind, note: $("#note").value.trim() });
  const item = { meta, img: await toB64(st.blob) };
  st.blob = null; $("#shot").hidden = true; $("#note").value = "";
  if (!navigator.onLine) { queue(item); $("#out").textContent = "Offline: saved, will send when you are back online (within 72 h)."; return; }
  await upload(item, true);
}

async function upload(item, show) {
  const blob = await (await fetch(item.img)).blob();
  try {
    const r = await api("/api/reports", { method: "POST", body: form({ photo: new File([blob], "r.jpg", { type: "image/jpeg" }), meta: JSON.stringify(item.meta) }) });
    if (show) $("#out").innerHTML = r.accepted
      ? `<div class="card"><b style="color:var(--pass)">Received.</b> Hazard H${r.hazard_id}${r.merged ? " (others reported it too: it gets stronger)" : ""}.<div style="margin-top:6px">${checks(r.checks)}</div></div>`
      : `<div class="card"><b style="color:var(--fail)">Not accepted.</b>${checks(r.checks)}</div>`;
    mine();
    return true;
  } catch (e) {
    if (show) { queue({ ...item, meta: { ...item.meta, queued_offline: true } }); $("#out").textContent = "Could not reach the server; saved to send later."; }
    return false;
  }
}
const checks = (cs) => cs.map((c) => `<div class="check small"><span class="s ${c.status}">${c.status.toUpperCase()}</span><span>${esc(c.name)}: ${esc(c.detail)}</span></div>`).join("");
const toB64 = (b) => new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(b); });

function queue(item) {
  item.meta.queued_offline = true;
  const q = JSON.parse(localStorage.getItem(QKEY) || "[]"); q.push(item);
  try { localStorage.setItem(QKEY, JSON.stringify(q.slice(-10))); } catch { $("#out").textContent = "Phone storage full; report not saved."; }
  renderQueue();
}
function renderQueue() {
  const q = JSON.parse(localStorage.getItem(QKEY) || "[]");
  $("#queue").textContent = q.length ? `${q.length} report(s) waiting for network.` : "none";
}
async function flush() {
  if (!navigator.onLine) return;
  const q = JSON.parse(localStorage.getItem(QKEY) || "[]"), left = [];
  for (const it of q) if (!(await upload(it, false))) left.push(it);
  localStorage.setItem(QKEY, JSON.stringify(left)); renderQueue();
}
async function mine() {
  try {
    const rows = await api("/api/reports/mine?reporter=" + (await reporterId()));
    $("#mine").innerHTML = rows.map((h) => `<div class="row"><span class="pill ${h.status}">${h.status}</span> H${h.id} ${esc(h.title)} <span class="muted">${ago(h.created_at)} ago</span></div>`).join("") || '<span class="muted">none yet</span>';
  } catch {}
}

init();

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/report/sw.js", { scope: "/report/" }).catch(() => {});
