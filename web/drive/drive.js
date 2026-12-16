import { api, form, $, esc } from "/shared/api.js";

const st = { watch: null, sim: null, spoken: new Set(), last: 0, pos: null, speed: null, heading: null, rec: null };

async function init() {
  const cfg = await api("/api/config");
  $("#brand").textContent = cfg.brand;
  if (cfg.demo_rows > 0) $("#demo").hidden = false;
  document.querySelectorAll(".tabs button").forEach((b) => b.onclick = () => {
    document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
    ["drive", "check", "record"].forEach((t) => ($("#t-" + t).hidden = t !== b.dataset.t));
  });
  $("#gps").onclick = startGps;
  $("#sim").onclick = startSim;
  $("#camon").onclick = openCam;
  $("#snap").onclick = torchCheck;
  $("#up").onclick = () => check($("#f1").files[0], $("#f2").files[0]);
  $("#rec").onclick = startRec;
  $("#stop").onclick = stopRec;
}

// ------------------------------------------------------------- advice
async function update(lat, lon, kmh, heading) {
  st.pos = [lat, lon]; st.speed = kmh; st.heading = heading;
  $("#spd").textContent = kmh != null ? Math.round(kmh) : "--";
  const now = Date.now();
  if (now - st.last < 2500) return;
  st.last = now;
  const q = new URLSearchParams({ lat, lon, vehicle: $("#veh").value, night: isNight() });
  if (heading != null && !Number.isNaN(heading)) q.set("heading", heading);
  let a;
  try { a = await api("/api/advice?" + q); } catch (e) { $("#status").textContent = e.message; return; }
  if (!a.on_route) { $("#status").textContent = a.message; return; }
  $("#legal").textContent = a.legal_kmh;
  $("#posted").textContent = a.posted_kmh ?? "--";
  $("#safe").textContent = a.advisory_kmh != null ? Math.round(a.advisory_kmh) : "--";
  $("#now").classList.toggle("over", kmh != null && a.advisory_kmh && kmh > a.advisory_kmh + 3);
  $("#why").textContent = a.stretch.binding ? `${a.route.name}, km ${(a.chainage_m / 1000).toFixed(1)}: ${a.stretch.binding.text}` : `${a.route.name}, km ${(a.chainage_m / 1000).toFixed(1)}`;
  $("#alerts").innerHTML = a.alerts.filter((x) => x.say).slice(0, 3).map((x) => `<div class="alert">${esc(x.say)}</div>`).join("");
  for (const x of a.alerts) {
    if (!x.say || st.spoken.has(x.hazard_id) || x.distance_m > 600) continue;
    st.spoken.add(x.hazard_id);
    say(x.say);
  }
}
const isNight = () => { const h = new Date().getHours(); return h >= 18 || h < 6 || st.sim != null; };
function say(text) {
  if (!$("#voice").checked || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text); u.rate = 1.05; speechSynthesis.speak(u);
}

function startGps() {
  stopSim();
  if (!navigator.geolocation) return ($("#status").textContent = "No GPS on this device.");
  if (st.watch) navigator.geolocation.clearWatch(st.watch);
  st.watch = navigator.geolocation.watchPosition(
    (p) => update(p.coords.latitude, p.coords.longitude, p.coords.speed != null ? p.coords.speed * 3.6 : null, p.coords.heading),
    (e) => ($("#status").textContent = "GPS: " + e.message), { enableHighAccuracy: true, maximumAge: 1000 });
  $("#status").textContent = "Following GPS.";
}

// Simulated drive along the demo corridor, 10x real time.
async function startSim() {
  if (st.watch) navigator.geolocation.clearWatch(st.watch), (st.watch = null);
  stopSim();
  const r = (await api("/api/routes"))[0];
  const line = r.line, cum = [0];
  for (let i = 1; i < line.length; i++) cum.push(cum[i - 1] + hav(line[i - 1], line[i]));
  let d = 10500, kmh = 70; st.spoken.clear(); st.last = 0;
  $("#status").textContent = `Simulating ${r.name} at 10x speed from km 10.5.`;
  st.sim = setInterval(() => {
    d += (kmh / 3.6) * 0.5 * 10;
    if (d >= cum.at(-1)) return stopSim();
    let i = cum.findIndex((c) => c > d); if (i < 1) i = 1;
    const f = (d - cum[i - 1]) / (cum[i] - cum[i - 1] || 1);
    const lat = line[i - 1][0] + f * (line[i][0] - line[i - 1][0]), lon = line[i - 1][1] + f * (line[i][1] - line[i - 1][1]);
    const target = +$("#safe").textContent || 70;
    kmh += Math.max(-4, Math.min(2, target - kmh)) * 0.5;
    update(lat, lon, kmh, brg(line[i - 1], line[i]));
  }, 500);
}
function stopSim() { if (st.sim) clearInterval(st.sim); st.sim = null; }
const rad = (x) => (x * Math.PI) / 180;
function hav(a, b) { const dLa = rad(b[0] - a[0]), dLo = rad(b[1] - a[1]); const h = Math.sin(dLa / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLo / 2) ** 2; return 12742000 * Math.asin(Math.sqrt(h)); }
function brg(a, b) { const y = Math.sin(rad(b[1] - a[1])) * Math.cos(rad(b[0])); const x = Math.cos(rad(a[0])) * Math.sin(rad(b[0])) - Math.sin(rad(a[0])) * Math.cos(rad(b[0])) * Math.cos(rad(b[1] - a[1])); return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360; }

// ---------------------------------------------------------- self-check
let stream = null;
async function openCam() {
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1920 } }, audio: false });
    $("#cam").srcObject = stream; await $("#cam").play(); $("#snap").disabled = false;
    const caps = stream.getVideoTracks()[0].getCapabilities?.() || {};
    if (!caps.torch) $("#res").innerHTML = `<div class="small muted">This browser cannot switch the torch. Use the two photo buttons below instead.</div>`;
  } catch (e) { $("#res").textContent = "Camera: " + e.message; }
}
const frame = () => new Promise((ok) => {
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
    const nf = await frame();
    await track.applyConstraints({ advanced: [{ torch: true }] }); await wait(700);
    const fl = await frame();
    await track.applyConstraints({ advanced: [{ torch: false }] });
    await check(fl, nf);
  } catch (e) { $("#res").textContent = "Torch: " + e.message; }
}
async function check(fl, nf) {
  if (!fl) return ($("#res").textContent = "Need a flash photo.");
  $("#res").innerHTML = '<span class="spinner"></span> checking...';
  try {
    const r = await api("/api/visibility/check", { method: "POST", body: form({ flash: fl, noflash: nf, vehicle_class: $("#vc").value, save: false }) });
    $("#res").innerHTML = `<div class="card"><div class="row"><span class="pill ${r.verdict}">${r.verdict}</span><b>${r.score != null ? r.score + "/100" : "no score"}</b></div>
      <ul class="small">${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      ${r.seeing?.est_seeing_m ? `<div class="small">A driver on low beam sees this rear at about <b>${Math.round(r.seeing.est_seeing_m)} m</b>.</div>` : ""}
      ${r.annotated_url ? `<img class="evidence" src="${r.annotated_url}">` : ""}
      <div class="small muted">${r.warnings.map(esc).join("<br>")}</div></div>`;
  } catch (e) { $("#res").textContent = e.message; }
}

// --------------------------------------------------------- road record
async function startRec() {
  if (typeof DeviceMotionEvent?.requestPermission === "function") {
    try { if ((await DeviceMotionEvent.requestPermission()) !== "granted") return; } catch { return; }
  }
  st.rec = { rows: [], fix: null, t0: performance.now() };
  st.rec.gw = navigator.geolocation?.watchPosition((p) => (st.rec.fix = p.coords), null, { enableHighAccuracy: true });
  st.rec.h = (e) => {
    const a = e.accelerationIncludingGravity; if (!a || a.x == null) return;
    const f = st.rec.fix, t = (performance.now() - st.rec.t0) / 1000;
    st.rec.rows.push([t.toFixed(3), a.x.toFixed(4), a.y.toFixed(4), a.z.toFixed(4), f ? f.latitude.toFixed(6) : "", f ? f.longitude.toFixed(6) : "", f && f.speed != null ? f.speed.toFixed(2) : ""]);
    if (st.rec.rows.length % 250 === 0) $("#recs").textContent = `${Math.round(t)} s recorded, ${st.rec.rows.length} samples${f ? "" : ", waiting for GPS"}`;
  };
  window.addEventListener("devicemotion", st.rec.h);
  $("#rec").disabled = true; $("#stop").disabled = false; $("#recs").textContent = "Recording...";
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
  } catch (e) { $("#recres").textContent = e.message; }
}

init().catch((e) => ($("#status").textContent = e.message));

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/drive/sw.js", { scope: "/drive/" }).catch(() => {});
