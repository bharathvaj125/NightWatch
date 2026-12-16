import { api, form, $, esc, KIND_ICON, ago, fetchFile } from "/shared/api.js";

const S = { cfg: null, routes: [], route: null, hazards: [], stretches: [], tab: "queue", layers: {}, chat: [] };
const map = L.map("map", { zoomControl: true }).setView([20.05, 85.5], 11);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19, className: "dark-tiles", attribution: "&copy; OpenStreetMap contributors" }).addTo(map);
const stretchLayer = L.layerGroup().addTo(map);
const hazardLayer = L.layerGroup().addTo(map);
const COLORS = { red: "#f0484a", amber: "#f5a524", green: "#3ccf6e" };

async function init() {
  S.cfg = await api("/api/config");
  $("#brand").textContent = S.cfg.brand;
  document.title = `${S.cfg.brand} Command`;
  if (S.cfg.demo_rows > 0) $("#demo").hidden = false;
  S.routes = await api("/api/routes");
  $("#route").innerHTML = S.routes.map((r) => `<option value="${r.id}">${esc(r.name)}</option>`).join("");
  S.route = S.routes[0]?.id;
  for (const id of ["route", "vehicle", "night", "wet"]) $("#" + id).addEventListener("change", () => {
    S.route = $("#route").value; refresh(true);
  });
  document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
    S.tab = b.dataset.tab; render();
  }));
  await refresh(true);
}

async function refresh(fit = false) {
  const q = new URLSearchParams({ route: S.route, vehicle: $("#vehicle").value, night: $("#night").checked, wet: $("#wet").checked });
  [S.stretches, S.hazards] = await Promise.all([api("/api/stretches?" + q), api("/api/hazards")]);
  drawMap(fit);
  render();
}

function drawMap(fit) {
  stretchLayer.clearLayers(); hazardLayer.clearLayers();
  const all = [];
  for (const s of S.stretches) {
    const pl = L.polyline(s.line, { color: COLORS[s.status], weight: 6, opacity: 0.9, className: "st-line st-" + s.status }).addTo(stretchLayer);
    pl.bindTooltip(`${s.id}: safe ${s.safe_kmh ?? "-"} / posted ${s.posted_kmh} km/h`);
    pl.on("click", () => showStretch(s));
    all.push(...s.line);
  }
  for (const h of S.hazards) {
    if (h.status === "rejected") continue;
    const hot = h.owner?.urgent && !["closed", "rejected"].includes(h.status);
    const icon = L.divIcon({ className: "hz-icon" + (hot ? " hot" : "") + (h.status === "closed" ? " done" : ""), html: `<span style="opacity:${h.status === "closed" ? 0.35 : 1}">${KIND_ICON[h.kind] || "•"}</span>`, iconSize: [20, 20] });
    L.marker([h.lat, h.lon], { icon }).addTo(hazardLayer).bindTooltip(`H${h.id} ${h.title} (${h.status})`).on("click", () => showHazard(h.id));
  }
  if (fit && all.length) map.fitBounds(all, { padding: [20, 20] });
}

function render() {
  const p = $("#pane");
  if (S.tab === "queue") return renderQueue(p);
  if (S.tab === "stretch") return renderStretchList(p);
  if (S.tab === "analyse") return renderAnalyse(p);
  if (S.tab === "copilot") return renderCopilot(p);
  if (S.tab === "proof") return renderProof(p);
}

// ---------------------------------------------------------------- queue
function renderQueue(p) {
  const active = S.hazards.filter((h) => !["closed", "rejected"].includes(h.status));
  const kinds = {};
  active.forEach((h) => (kinds[h.kind] = (kinds[h.kind] || 0) + 1));
  p.innerHTML = `
    <div class="grid2">
      <div class="card"><div class="stat">${active.filter((h) => h.kind === "dark_vehicle").length}</div><div class="muted small">dark stopped trucks open</div></div>
      <div class="card"><div class="stat">${S.stretches.filter((s) => s.status === "red").length}<span class="muted small"> / ${S.stretches.length}</span></div><div class="muted small">stretches with safe speed &gt;10 below posted</div></div>
    </div>
    <div class="row small muted">Sorted by priority = severity × (speed/100)² × reports. Urgent patrol items first.</div>
    <div id="list"></div>`;
  const list = active.sort((a, b) => ((b.owner?.urgent ? 1 : 0) - (a.owner?.urgent ? 1 : 0)) || b.priority - a.priority).slice(0, 80);
  $("#list", p).innerHTML = list.map((h) => `
    <div class="item" data-id="${h.id}">
      <div class="ic">${KIND_ICON[h.kind] || "•"}</div>
      <div><div class="t">H${h.id} ${esc(h.title)}</div>
        <div class="s"><span class="pill ${h.status}">${h.status}</span> ${h.reports} report(s) · ${ago(h.created_at)} ago · ${esc(h.owner?.primary || "")}</div></div>
      <div class="prio">${Math.round(h.priority)}</div>
    </div>`).join("") || `<div class="muted">Nothing open.</div>`;
  p.querySelectorAll(".item").forEach((el) => el.addEventListener("click", () => showHazard(+el.dataset.id)));
}

// ---------------------------------------------------------------- hazard
async function showHazard(id) {
  const h = await api(`/api/hazards/${id}`);
  map.setView([h.lat, h.lon], Math.max(map.getZoom(), 15));
  const p = $("#pane");
  const ev = h.evidence.map((e) => `
    <div class="card">
      <div class="row small"><b>${esc(e.source)}</b><span class="muted">${new Date(e.ts * 1000).toLocaleString()}</span>${e.demo ? '<span class="pill" style="color:var(--demo)">demo</span>' : ""}</div>
      ${e.media ? `<img class="evidence" src="${e.media}" alt="evidence">` : ""}
      ${e.checks ? `<div>${e.checks.map((c) => `<div class="check"><span class="s ${c.status}">${c.status.toUpperCase()}</span><span>${esc(c.name)}: ${esc(c.detail)}</span></div>`).join("")}</div>` : ""}
      ${e.measurement ? `<details><summary class="small muted">measurement</summary><pre class="small">${esc(JSON.stringify(e.measurement, null, 1)).slice(0, 2500)}</pre></details>` : ""}
    </div>`).join("");
  p.innerHTML = `
    <div class="row"><button class="ghost" id="back">← Queue</button><span class="pill ${h.status}">${h.status}</span>${h.owner?.urgent ? '<span class="pill FAIL">urgent</span>' : ""}</div>
    <h3>${KIND_ICON[h.kind] || ""} H${h.id} ${esc(h.title)}</h3>
    <div class="kv small">
      <div>Where</div><div>${h.lat.toFixed(5)}, ${h.lon.toFixed(5)}${h.chainage_m != null ? ` · km ${(h.chainage_m / 1000).toFixed(2)}` : ""}</div>
      <div>Priority</div><div>${h.priority}</div>
      <div>Owner</div><div>${esc(h.owner.primary)}${h.owner.also?.length ? `<br><span class="muted">also ${esc(h.owner.also.join(", "))}</span>` : ""}</div>
      ${Object.entries(h.attrs).map(([k, v]) => `<div>${esc(k)}</div><div>${esc(typeof v === "number" ? +v.toFixed(3) : v)}</div>`).join("")}
    </div>
    <div class="card tool"><h4>Actions</h4>
      <div class="row">
        <button data-s="assigned">Assign</button><button data-s="fix_reported">Fix reported</button><button data-s="rejected">Reject</button>
      </div>
      <div class="row" style="margin-top:8px">
        <select id="vm">
          <option value="patrol_pass">Verify: patrol pass</option><option value="flash_check">Verify: flash check photo</option>
          <option value="vibration">Verify: vibration drive</option><option value="marking_photo">Verify: hump marking photo</option>
        </select>
        <span id="vx"></span>
        <button class="primary" id="verify">Verify fix</button>
      </div>
      <div class="small muted">Only a new measurement can close an item. A failed check reopens it.</div>
      <div id="vres" class="small"></div>
    </div>
    <div class="card"><h4>Draft notice</h4><pre class="small" style="white-space:pre-wrap">${esc(h.draft)}</pre>
      <button id="copy">Copy</button></div>
    <h4>Evidence (${h.evidence.length})</h4>${ev}
    <h4>Timeline</h4><div class="timeline small">${h.events.map((e) => `<div><b>${esc(e.action)}</b> ${esc(e.actor || "")} <span class="muted">${new Date(e.ts * 1000).toLocaleString()}</span> ${esc(e.note || "")}</div>`).join("")}</div>`;
  $("#back").onclick = () => { S.tab = "queue"; render(); };
  $("#copy").onclick = () => navigator.clipboard.writeText(h.draft);
  p.querySelectorAll("[data-s]").forEach((b) => b.onclick = async () => {
    try { await api(`/api/hazards/${id}/status`, { method: "POST", body: form({ status: b.dataset.s, actor: "officer" }) }); await refresh(); showHazard(id); }
    catch (e) { alert(e.message); }
  });
  const vx = () => {
    const m = $("#vm").value;
    $("#vx").innerHTML = m === "patrol_pass" ? `<label class="small"><input type="checkbox" id="vdark"> vehicle still there</label>`
      : m === "flash_check" ? `<input type="file" id="vf1" accept="image/*" title="flash"><input type="file" id="vf2" accept="image/*" title="no flash">`
      : m === "vibration" ? `<input type="file" id="vf1" accept=".csv">`
      : `<input type="file" id="vf1" accept="image/*"><label class="small"><input type="checkbox" id="vmark"> marking present</label>`;
  };
  $("#vm").onchange = vx; vx();
  $("#verify").onclick = async () => {
    const m = $("#vm").value, f = { method: m };
    if (m === "patrol_pass") f.dark_found = $("#vdark").checked;
    if (m === "flash_check") { f.flash = $("#vf1").files[0]; f.noflash = $("#vf2").files[0]; }
    if (m === "vibration") f.motion = $("#vf1").files[0];
    if (m === "marking_photo") { f.photo = $("#vf1").files[0]; f.marked = $("#vmark").checked; }
    try {
      const r = await api(`/api/hazards/${id}/verify`, { method: "POST", body: form(f) });
      $("#vres").textContent = `Result: ${r.status}`; await refresh(); showHazard(id);
    } catch (e) { $("#vres").textContent = e.message; }
  };
}

// ---------------------------------------------------------------- stretch
function renderStretchList(p) {
  const worst = [...S.stretches].filter((s) => s.safe_kmh != null).sort((a, b) => a.safe_kmh - b.safe_kmh).slice(0, 30);
  p.innerHTML = `<div class="small muted">Lowest safe speeds on this road for a ${$("#vehicle").selectedOptions[0].text.toLowerCase()} (${$("#night").checked ? "night" : "day"}${$("#wet").checked ? ", rain" : ""}). Click one, or a stretch on the map.</div>` +
    worst.map((s) => `<div class="item" data-id="${s.id}"><div class="ic"><span class="pill ${s.status}">&nbsp;</span></div>
      <div><div class="t">${s.id} · km ${(s.start_m / 1000).toFixed(1)}</div><div class="s">${esc(s.binding?.text || "")}</div></div>
      <div class="prio">${Math.round(s.safe_kmh)}<span class="small muted">/${s.posted_kmh}</span></div></div>`).join("");
  p.querySelectorAll(".item").forEach((el) => el.onclick = () => showStretch(S.stretches.find((s) => s.id === el.dataset.id)));
}

function showStretch(s) {
  map.fitBounds(s.line, { maxZoom: 16, padding: [40, 40] });
  S.tab = "stretch";
  document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x.dataset.tab === "stretch"));
  $("#pane").innerHTML = `
    <div class="row"><button class="ghost" id="back">← All stretches</button><span class="pill ${s.status}">${s.status}</span></div>
    <h3>${s.id} · km ${(s.start_m / 1000).toFixed(1)} to ${(s.end_m / 1000).toFixed(1)}</h3>
    <div class="speeds card">
      <div><div class="v">${s.legal_kmh}</div><div class="l">legal for class</div></div>
      <div><div class="v">${s.posted_kmh ?? "-"}</div><div class="l">posted</div></div>
      <div><div class="v" style="color:${COLORS[s.status]}">${s.safe_kmh != null ? Math.round(s.safe_kmh) : "-"}</div><div class="l">safe tonight</div></div>
    </div>
    <div class="card"><b>Why:</b> ${esc(s.binding?.text || "No measured hazard limits this stretch.")}
      ${s.binding?.hazard_id ? `<br><a href="#" id="hz">Open H${s.binding.hazard_id}</a>` : ""}</div>
    <div class="card small">${s.constraints.map((c) => `<div>${Math.round(c.kmh)} km/h · ${esc(c.text)}</div>`).join("") || "No constraints."}</div>
    <div class="card small">Measured night speeds: ${s.v85_kmh != null ? `85th percentile <b>${Math.round(s.v85_kmh)} km/h</b>, ${s.gap_kmh > 0 ? `<b style="color:var(--fail)">${Math.round(s.gap_kmh)} km/h above safe</b>` : "within safe"}` : "no samples yet"}.</div>
    <div class="small muted">Safe speed = highest speed at which a driver can stop within the distance the hazard can be seen (IRC SSD, reaction 2.5 s). Assumptions in the README.</div>`;
  $("#back").onclick = () => renderStretchList($("#pane"));
  if (s.binding?.hazard_id) $("#hz").onclick = (e) => { e.preventDefault(); showHazard(s.binding.hazard_id); };
}

// ---------------------------------------------------------------- analyse
function renderAnalyse(p) {
  p.innerHTML = `
    <div class="card tool"><h4>Rear check (flash / no-flash)</h4>
      <div class="small muted">Two photos of a vehicle rear, a second apart: one with the phone torch, one without. The number plate is the brightness ruler.</div>
      <div class="row"><label class="small">Flash <input type="file" id="fl" accept="image/*"></label><label class="small">No flash <input type="file" id="nf" accept="image/*"></label></div>
      <div class="row"><select id="vc">${Object.keys(S.cfg.vehicle_classes).map((k) => `<option>${k}</option>`).join("")}</select>
        <button id="smp1">Use sample: fake tape</button><button id="smp2">sample: genuine</button><button class="primary" id="go1">Check</button></div>
      <div id="r1"></div></div>
    <div class="card tool"><h4>Patrol dashcam clip</h4>
      <div class="small muted">Night video from a patrol car, plus its GPS log (CSV t,lat,lon,speed). Finds stopped heavy vehicles that return little light.</div>
      <div class="row"><label class="small">Video <input type="file" id="pv" accept="video/*"></label><label class="small">GPS <input type="file" id="pg" accept=".csv"></label></div>
      <div class="row"><label class="small">Patrol speed <input type="number" id="pe" value="60" style="width:70px"> km/h</label>
        <button id="smp3">Use demo clip</button><button class="primary" id="go2">Analyse</button></div>
      <div id="r2"></div></div>
    <div class="card tool"><h4>Vibration log</h4>
      <div class="small muted">Accelerometer + GPS CSV from a phone in a bus or van (own format, Sensor Logger or phyphox). Finds humps, potholes and rough road.</div>
      <div class="row"><label class="small">Motion <input type="file" id="vf" accept=".csv"></label><label class="small">GPS file, if separate <input type="file" id="vg" accept=".csv"></label></div>
      <div class="row"><button id="smp4">Use sample drive</button><button class="primary" id="go3">Ingest</button></div>
      <div id="r3"></div></div>`;
  let s1 = null, s3 = null, s4 = null;
  $("#smp1").onclick = () => { s1 = "fake"; $("#r1").innerHTML = '<span class="small muted">sample: fake tape (synthetic)</span>'; };
  $("#smp2").onclick = () => { s1 = "genuine"; $("#r1").innerHTML = '<span class="small muted">sample: genuine tape (synthetic)</span>'; };
  $("#smp3").onclick = () => { s3 = true; $("#r2").innerHTML = '<span class="small muted">demo clip selected (synthetic, 33 s)</span>'; };
  $("#smp4").onclick = () => { s4 = true; $("#r3").innerHTML = '<span class="small muted">sample drive selected (synthetic)</span>'; };
  $("#go1").onclick = async () => {
    const box = $("#r1"); box.innerHTML = '<span class="spinner"></span> checking...';
    try {
      const fl = $("#fl").files[0] || (s1 && await fetchFile(`/samples/rear_${s1}_flash.jpg`));
      const nf = $("#nf").files[0] || (s1 && await fetchFile(`/samples/rear_${s1}_noflash.jpg`));
      if (!fl) throw new Error("choose a flash photo or a sample");
      const r = await api("/api/visibility/check", { method: "POST", body: form({ flash: fl, noflash: nf, vehicle_class: $("#vc").value, save: false }) });
      box.innerHTML = `<div class="row"><span class="pill ${r.verdict}">${r.verdict}</span><b>${r.score != null ? r.score + "/100" : "no score"}</b></div>
        <ul class="small">${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        ${r.warnings.length ? `<div class="small muted">${r.warnings.map(esc).join("<br>")}</div>` : ""}
        ${r.seeing ? `<div class="small">Seen at about <b>${Math.round(r.seeing.est_seeing_m)} m</b> on low beam → safe approach ${Math.round(r.seeing.safe_kmh)} km/h.</div>` : ""}
        ${r.annotated_url ? `<img class="evidence" src="${r.annotated_url}">` : ""}`;
    } catch (e) { box.textContent = e.message; }
  };
  $("#go2").onclick = async () => {
    const box = $("#r2"); box.innerHTML = '<span class="spinner"></span> analysing (about 30 s on a laptop, up to 90 s on the free online server)...';
    try {
      const v = $("#pv").files[0] || (s3 && await fetchFile("/demo-assets/patrol_demo.mp4"));
      const g = $("#pg").files[0] || (s3 && await fetchFile("/demo-assets/patrol_gps.csv"));
      if (!v) throw new Error("choose a video or the demo clip");
      const r = await api("/api/patrol/analyse", { method: "POST", body: form({ video: v, gps: g, ego_kmh: $("#pe").value }) });
      box.innerHTML = `<div class="small">${r.vehicles.length} vehicle(s) tracked, ${r.hazards.length} dark stopped → ledger.</div>` +
        r.vehicles.map((x) => `<div class="small">• track ${x.track}: ${x.stopped ? "stopped" : x.oncoming ? "oncoming" : "moving"}, returns ${Math.round(x.conspicuity * 100)}% of a compliant rear${x.dark ? " <b style='color:var(--fail)'>DARK</b>" : ""}${x.hazard_id ? ` → H${x.hazard_id}` : ""}</div>`).join("");
      await refresh();
    } catch (e) { box.textContent = e.message; }
  };
  $("#go3").onclick = async () => {
    const box = $("#r3"); box.innerHTML = '<span class="spinner"></span> ingesting...';
    try {
      const f = $("#vf").files[0] || (s4 && await fetchFile("/samples/drive_rural_demo.csv"));
      if (!f) throw new Error("choose a CSV or the sample");
      const r = await api("/api/vibration/ingest", { method: "POST", body: form({ motion: f, gps: $("#vg").files[0] }) });
      box.innerHTML = `<div class="small">${r.events.length} event(s), ${r.segments.filter((s) => s.class !== "smooth").length} rough segment(s) → ${r.hazards.length} ledger update(s).</div>` +
        r.events.map((e) => `<div class="small">• ${e.kind} ${e.peak_g} g at ${Math.round(e.speed_kmh)} km/h</div>`).join("");
      await refresh();
    } catch (e) { box.textContent = e.message; }
  };
}

// ---------------------------------------------------------------- copilot
function renderCopilot(p) {
  p.innerHTML = `
    <div class="small muted">Answers only from the ledger and the rules file, with citations. Engine: <b>${S.cfg.copilot_engine === "claude" ? "Claude" : "offline"}</b>${S.cfg.copilot_engine === "claude" ? "" : " (set ANTHROPIC_API_KEY for Claude, Hindi and Odia)"}.</div>
    <div class="row">${["Which dark trucks are stopped tonight?", "Which stretch has the lowest safe speed?", "Open humps on this road", "What does Rule 104 say about tape?"].map((q) => `<button class="small sug">${q}</button>`).join("")}</div>
    <div class="chat" id="chat">${S.chat.map((m) => `<div class="msg ${m.q ? "q" : "a"}">${esc(m.text)}${m.cites?.length ? `<div class="small muted">cites: ${m.cites.map(esc).join(", ")}</div>` : ""}${m.note ? `<div class="small muted">${esc(m.note)}</div>` : ""}</div>`).join("")}</div>
    <div class="row"><input id="q" style="flex:1" placeholder="Ask, or 'draft notice for H12'"><select id="lang"><option>English</option><option>Hindi</option><option>Odia</option></select><button class="primary" id="ask">Ask</button></div>`;
  const ask = async (q) => {
    if (!q) return;
    S.chat.push({ q: true, text: q }); renderCopilot(p);
    try {
      const r = await api("/api/copilot", { method: "POST", body: form({ question: q, lang: $("#lang").value }) });
      S.chat.push({ text: r.answer, cites: r.citations, note: r.note });
    } catch (e) { S.chat.push({ text: "Error: " + e.message }); }
    renderCopilot(p); $("#pane").scrollTop = 1e9;
  };
  p.querySelectorAll(".sug").forEach((b) => b.onclick = () => ask(b.textContent));
  $("#ask").onclick = () => ask($("#q").value.trim());
  $("#q").onkeydown = (e) => { if (e.key === "Enter") ask($("#q").value.trim()); };
}

// ---------------------------------------------------------------- proof
async function renderProof(p) {
  p.innerHTML = '<span class="spinner"></span>';
  const r = await api(`/api/proof?route=${S.route}`);
  const st = r.stretches || {};
  p.innerHTML = `
    <div class="small muted">A hazard counts as fixed only when a later measurement shows it fixed.</div>
    <div class="grid2">
      <div class="card"><div class="stat">${r.closed}<span class="muted small"> / ${r.total}</span></div><div class="muted small">items verified fixed</div></div>
      <div class="card"><div class="stat">${st.red_before ?? "-"} → ${st.red_now ?? "-"}</div><div class="muted small">red stretches (goods, night) before vs now</div></div>
    </div>
    <div class="card"><table class="small" style="width:100%"><tr class="muted"><td>Kind</td><td>found</td><td>fixed</td><td>open</td><td>median days</td></tr>
      ${Object.entries(r.by_kind).map(([k, v]) => `<tr><td>${KIND_ICON[k] || ""} ${esc(S.cfg.kinds[k] || k)}</td><td>${v.found}</td><td>${v.fixed}</td><td>${v.open}</td><td>${v.median_days_to_fix ?? "-"}</td></tr>`).join("")}</table></div>
    <div class="card small">Crashes: ${esc(r.crash_note)}</div>`;
}

// ---------------------------------------------------------------- motion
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
new MutationObserver(() => $("#pane").querySelectorAll(".stat, .speeds .v, .big").forEach(countUp))
  .observe($("#pane"), { childList: true, subtree: true });

init().catch((e) => { $("#pane").textContent = "Could not load: " + e.message; });
