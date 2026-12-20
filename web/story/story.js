// NightProof story page: animated night road, stopping simulator, the plate-as-ruler demo,
// live counters. The physics matches nightproof/speed/physics.py and vision/score.py.

import "/shared/icons.js?v=1";

const $ = (s, r = document) => r.querySelector(s);
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const DPR = Math.min(window.devicePixelRatio || 1, 2);
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ------------------------------------------------------------------ physics
const FRICTION = [[20, .40], [30, .40], [40, .38], [50, .37], [60, .36], [65, .36], [80, .35], [100, .35], [120, .35]];
const REACTION_S = 2.5;
function friction(v, wet) {
  let f = FRICTION[FRICTION.length - 1][1];
  if (v <= FRICTION[0][0]) f = FRICTION[0][1];
  else for (let i = 1; i < FRICTION.length; i++) {
    const [v0, f0] = FRICTION[i - 1], [v1, f1] = FRICTION[i];
    if (v <= v1) { f = f0 + (f1 - f0) * (v - v0) / (v1 - v0); break; }
  }
  return f * (wet ? 0.75 : 1);
}
const reactDist = (v) => 0.278 * v * REACTION_S;
const brakeDist = (v, wet) => v * v / (254 * friction(v, wet));
const stopDist = (v, wet) => reactDist(v) + brakeDist(v, wet);
const seeDist = (q) => Math.max(55, 250 * Math.pow(q, 0.25));
function safeSpeed(d, wet) {
  let lo = 0, hi = 150;
  for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (stopDist(m, wet) <= d) lo = m; else hi = m; }
  return Math.floor(lo / 5) * 5;
}

// ------------------------------------------------------------------ canvas helpers
function fit(canvas) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w * DPR) || canvas.height !== Math.round(h * DPR)) {
    canvas.width = Math.round(w * DPR); canvas.height = Math.round(h * DPR);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  return [ctx, w, h];
}

const STARS = Array.from({ length: 160 }, () => [Math.random(), Math.random() * 0.45, Math.random() * 1.2 + 0.2, Math.random() * 6]);

// One renderer for the hero and the simulator: driver's view on low beam.
// z = distance to the truck's rear (m), q = tape quality (1 = genuine), travel = metres driven (for markings).
function drawRoad(ctx, W, H, s) {
  const f = W * 0.9, cx = W * (s.cxf || 0.5) + (s.sway || 0), hy = H * 0.47, camH = 1.25;
  const P = (x, y, z) => [cx + f * x / z, hy + f * (camH - y) / z];

  // sky
  const sky = ctx.createLinearGradient(0, 0, 0, hy);
  sky.addColorStop(0, "#02040a"); sky.addColorStop(1, "#0c1422");
  ctx.fillStyle = sky; ctx.fillRect(0, 0, W, hy + 1);
  for (const [x, y, r, ph] of STARS) {
    ctx.globalAlpha = 0.35 + 0.35 * Math.sin((s.t || 0) * 1.3 + ph);
    ctx.fillStyle = "#cfe0ff"; ctx.fillRect(x * W, y * H, r, r);
  }
  ctx.globalAlpha = 1;
  // far town glow and tree line
  const glow = ctx.createRadialGradient(W * 0.78, hy, 2, W * 0.78, hy, W * 0.35);
  glow.addColorStop(0, "rgba(255,150,60,.22)"); glow.addColorStop(1, "rgba(255,150,60,0)");
  ctx.fillStyle = glow; ctx.fillRect(0, 0, W, hy + 2);
  ctx.fillStyle = "#03060a";
  ctx.beginPath(); ctx.moveTo(0, hy);
  for (let x = 0; x <= W; x += 14) ctx.lineTo(x, hy - 6 - 10 * Math.abs(Math.sin(x * 0.037 + 1.7)) - 6 * Math.abs(Math.sin(x * 0.11)));
  ctx.lineTo(W, hy); ctx.fill();

  // ground and asphalt
  ctx.fillStyle = "#06080a"; ctx.fillRect(0, hy, W, H - hy);
  const L = -2.3, R = 5.2;
  const road = new Path2D();
  const a = P(L, 0, 1.6), b = P(R, 0, 1.6), c = P(R, 0, 3000), d = P(L, 0, 3000);
  road.moveTo(...a); road.lineTo(...b); road.lineTo(...c); road.lineTo(...d); road.closePath();
  const asph = ctx.createLinearGradient(0, hy, 0, H);
  asph.addColorStop(0, "#090b0e"); asph.addColorStop(1, "#16181c");
  ctx.fillStyle = asph; ctx.fill(road);
  // low-beam pool
  ctx.save(); ctx.clip(road);
  const [px, py] = P(0.2, 0, 16);
  ctx.translate(px, py); ctx.scale(1, 0.32);
  const pool = ctx.createRadialGradient(0, 0, 4, 0, 0, W * 0.55);
  pool.addColorStop(0, "rgba(255,238,200,.30)"); pool.addColorStop(0.5, "rgba(255,230,190,.10)"); pool.addColorStop(1, "rgba(255,230,190,0)");
  ctx.fillStyle = pool; ctx.fillRect(-W, -W, 2 * W, 2 * W);
  ctx.restore();

  const lit = (z) => clamp(Math.pow(38 / z, 2), 0.02, 0.9);
  const quad = (x0, x1, z0, z1, col, alpha) => {
    if (z1 < 1.6) return; z0 = Math.max(z0, 1.6);
    const p = [P(x0, 0, z0), P(x1, 0, z0), P(x1, 0, z1), P(x0, 0, z1)];
    ctx.globalAlpha = alpha; ctx.fillStyle = col;
    ctx.beginPath(); ctx.moveTo(...p[0]); p.slice(1).forEach((q) => ctx.lineTo(...q)); ctx.fill();
  };
  const tr = s.travel || 0;
  // edge lines
  for (let z = 1.6; z < 260; z *= 1.08) quad(L + 0.15, L + 0.3, z, z * 1.08, "#e8e8e8", lit(z));
  for (let z = 1.6; z < 260; z *= 1.08) quad(R - 0.3, R - 0.15, z, z * 1.08, "#e8e8e8", lit(z) * 0.8);
  // centre dashes and amber studs (studs are retro-reflective: glow falls with z^4)
  const ph = tr % 9;
  for (let k = 0; k < 40; k++) {
    const z0 = k * 9 - ph + 2;
    quad(1.62, 1.78, z0, z0 + 3, "#f0f0f0", lit(z0 + 1.5));
  }
  const ph2 = tr % 18;
  for (let k = 1; k < 30; k++) {
    const z = k * 18 - ph2;
    if (z < 3) continue;
    const I = Math.pow(110 / z, 4);
    if (I < 0.02) continue;
    const [sx, sy] = P(1.7, 0.02, z);
    ctx.globalAlpha = clamp(I, 0, 1); ctx.fillStyle = "#ffb020";
    const r = Math.max(0.6, f * 0.08 / z);
    ctx.fillRect(sx - r, sy - r * 0.5, 2 * r, r);
  }
  // roadside delineator posts
  const ph3 = tr % 50;
  for (let k = 1; k < 12; k++) {
    const z = k * 50 - ph3;
    if (z < 3) continue;
    const I = Math.pow(170 / z, 4);
    const [x0, y0] = P(-3.0, 1.0, z), [x1, y1] = P(-2.9, 0, z);
    ctx.globalAlpha = clamp(lit(z) * 1.5, 0.05, 0.6); ctx.fillStyle = "#2b2f36"; ctx.fillRect(x0, y0, Math.max(1, x1 - x0), y1 - y0);
    ctx.globalAlpha = clamp(I, 0, 1); ctx.fillStyle = "#fff";
    const [a0, b0] = P(-3.0, 1.0, z), [a1, b1] = P(-2.9, 0.85, z);
    ctx.fillRect(a0, b0, Math.max(1, a1 - a0), Math.max(1, b1 - b0));
  }
  ctx.globalAlpha = 1;

  if (s.z != null && s.z > 1) drawTruck(ctx, P, f, s.z, s.q);

  // vignette and bonnet
  const vg = ctx.createRadialGradient(W / 2, H * 0.55, H * 0.2, W / 2, H * 0.55, W * 0.75);
  vg.addColorStop(0, "rgba(0,0,0,0)"); vg.addColorStop(1, "rgba(0,0,0,.75)");
  ctx.fillStyle = vg; ctx.fillRect(0, 0, W, H);
  ctx.fillStyle = "#020304";
  ctx.beginPath(); ctx.moveTo(0, H); ctx.lineTo(0, H * 0.93);
  ctx.quadraticCurveTo(W / 2, H * 0.86, W, H * 0.93); ctx.lineTo(W, H); ctx.fill();
  ctx.strokeStyle = "rgba(120,140,160,.25)"; ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(0, H * 0.93); ctx.quadraticCurveTo(W / 2, H * 0.86, W, H * 0.93); ctx.stroke();
}

function drawTruck(ctx, P, f, z, q) {
  const box = (x0, x1, y0, y1, zz = z) => { const [a, b] = P(x0, y1, zz), [c, d] = P(x1, y0, zz); return [a, b, c - a, d - b]; };
  const body = clamp(Math.pow(55 / z, 2) * 0.32, 0, 0.55);   // diffuse paint lit by low beam
  const sh = (r, g, b) => `rgb(${Math.round(r * body + 8)},${Math.round(g * body + 9)},${Math.round(b * body + 11)})`;
  // wheels and shadow
  ctx.fillStyle = "#000";
  for (const sx of [-1.12, 0.72]) ctx.fillRect(...box(sx, sx + 0.4, 0, 0.95, z + 0.6));
  // cargo body
  ctx.fillStyle = sh(150, 120, 70); ctx.fillRect(...box(-1.25, 1.25, 1.05, 3.7));
  if (body > 0.05) {
    ctx.strokeStyle = sh(60, 50, 30); ctx.lineWidth = Math.max(0.5, f * 0.02 / z);
    for (const x of [-0.42, 0.42]) { const [a, b] = P(x, 3.6, z), [c, d] = P(x, 1.15, z); ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(c, d); ctx.stroke(); }
  }
  // chassis and underride bar
  ctx.fillStyle = sh(60, 60, 60); ctx.fillRect(...box(-1.0, 1.0, 0.7, 1.05));
  ctx.fillStyle = sh(40, 40, 40); ctx.fillRect(...box(-1.18, 1.18, 0.45, 0.66));

  // retro-reflective returns: glow ~ (Z0 / z)^4
  const tapeI = q * Math.pow(250 / z, 4);
  const plateI = Math.pow(250 / z, 4);
  const glowPx = (I) => (I > 1 ? clamp(4 * Math.log(I), 0, 26) : 0);
  const seg = (x0, x1, y0, y1, red, I) => {
    const al = clamp(I, 0, 1);
    if (al < 0.01) return;
    ctx.globalAlpha = al;
    ctx.shadowBlur = glowPx(I) * (f / 900);
    ctx.shadowColor = red ? "#ff2a2a" : "#ffffff";
    ctx.fillStyle = red ? "#ff3030" : "#fffdf5";
    ctx.fillRect(...box(x0, x1, y0, y1));
  };
  for (let i = 0; i < 10; i++) { const x = -1.15 + i * 0.23; seg(x, x + 0.23, 0.48, 0.63, i % 2 === 0, tapeI); }
  for (let i = 0; i < 8; i++) {
    const y = 1.15 + i * 0.3;
    seg(-1.25, -1.12, y, y + 0.3, i % 2 === 0, tapeI); seg(1.12, 1.25, y, y + 0.3, i % 2 === 1, tapeI);
  }
  for (let i = 0; i < 10; i++) { const x = -1.25 + i * 0.25; seg(x, x + 0.25, 3.56, 3.66, i % 2 === 1, tapeI); }
  // the ruler: yellow commercial plate, always genuine film
  ctx.globalAlpha = clamp(plateI * 0.9, 0, 1);
  ctx.shadowBlur = glowPx(plateI) * 0.5 * (f / 900); ctx.shadowColor = "#ffd23a";
  ctx.fillStyle = "#ffcf2e";
  const pb = box(-0.26, 0.26, 0.73, 0.98);
  ctx.fillRect(...pb);
  ctx.shadowBlur = 0; ctx.globalAlpha = 1;
  if (pb[2] > 46) {
    ctx.fillStyle = "#111"; ctx.font = `700 ${Math.round(pb[3] * 0.62)}px ui-monospace, Consolas, monospace`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("TN 09 BX 4417", pb[0] + pb[2] / 2, pb[1] + pb[3] / 2 + 1, pb[2] * 0.92);
  }
}

// ------------------------------------------------------------------ 1. hero loop
const hero = { q: 1, z: 420, travel: 0, t: 0, fade: 0, visible: true };
{
  const cv = $("#heroCanvas");
  let last = performance.now();
  new IntersectionObserver(([e]) => (hero.visible = e.isIntersecting)).observe(cv);
  $("#heroTape").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    document.querySelectorAll("#heroTape button").forEach((x) => x.classList.toggle("on", x === b));
    hero.q = +b.dataset.q; hero.z = 420; hero.fade = 1;
  });
  const frame = (now) => {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    if (hero.visible) {
      hero.t += dt;
      const speed = REDUCED ? 0 : 26;
      hero.z -= speed * dt; hero.travel += speed * dt;
      if (hero.z < 26) { hero.fade += dt * 1.6; if (hero.fade > 1) { hero.z = 420; } }
      else hero.fade = Math.max(0, hero.fade - dt * 1.5);
      const [ctx, W, H] = fit(cv);
      drawRoad(ctx, W, H, { z: hero.z, q: hero.q, travel: hero.travel, t: hero.t, cxf: W > 900 ? 0.66 : 0.5, sway: Math.sin(hero.t * 0.6) * 3 });
      if (hero.fade > 0) { ctx.fillStyle = `rgba(0,0,0,${clamp(hero.fade, 0, 1)})`; ctx.fillRect(0, 0, W, H); }
      const see = seeDist(hero.q), vis = hero.z <= see;
      $("#heroRead").innerHTML = `Truck <b>${Math.round(hero.z)} m</b> ahead · ` +
        (vis ? `<span style="color:var(${see < stopDist(80) ? "--fail" : "--pass"})">${see < stopDist(80) ? "seen too late" : "seen in time"}</span>` : `<span style="color:var(--fail)">not visible yet</span>`) +
        ` · a driver sees it from <b>${Math.round(see)} m</b>; stopping from 80 km/h takes <b>${Math.round(stopDist(80))} m</b>`;
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

// ------------------------------------------------------------------ 2. simulator
const sim = { running: false, z: 260, v: 80, v0: 80, travel: 0, t: 0, phase: "idle", tSeen: 0, shake: 0, red: 0, done: null };
{
  const cv = $("#simCanvas"), q = $("#q"), v = $("#v"), wet = $("#wet"), banner = $("#simBanner");
  const qf = () => +q.value / 100;
  const say = (text, cls) => { banner.textContent = text; banner.className = "banner show " + cls; };
  const fmt = (m) => `${Math.round(m)} m`;

  function plan() {
    const see = seeDist(qf()), vv = +v.value, w = wet.checked;
    const need = stopDist(vv, w), safe = safeSpeed(see, w);
    $("#qv").textContent = `${q.value}% of genuine`;
    $("#vv").textContent = `${vv} km/h`;
    $("#mSee").textContent = fmt(see);
    $("#mStop").textContent = fmt(need);
    $("#mStop").style.color = need <= see ? "var(--pass)" : "var(--fail)";
    $("#mSafe").textContent = `${safe} km/h`;
    $("#mSafe").style.color = safe >= vv ? "var(--pass)" : "var(--warn)";
    // distance strip: start → seen → reaction → braking → truck
    const start = Math.max(see + 60, 200), W = 100 / start;
    const r = reactDist(vv), b = brakeDist(vv, w), end = start - see + r + b;
    const tk = $("#simTrack");
    tk.innerHTML =
      `<div class="seg-bar" style="left:0;width:${(start - see) * W}%;background:#3a4656"></div>` +
      `<div class="seg-bar" style="left:${(start - see) * W}%;width:${Math.min(r, see) * W}%;background:var(--warn)"></div>` +
      `<div class="seg-bar" style="left:${(start - see + r) * W}%;width:${Math.max(0, Math.min(b, see - r)) * W}%;background:var(--fail)"></div>` +
      `<div class="mk" style="left:${(start - see) * W}%">seen</div>` +
      `<div class="mk" style="left:${Math.min(end, start) * W}%;top:14px">${end <= start ? "■ stop" : ""}</div>` +
      `<div class="mk" style="left:99%">truck</div>`;
    if (!sim.running) { sim.z = start; sim.travel = 0; draw(); }
  }

  function draw() {
    const [ctx, W, H] = fit(cv);
    ctx.save();
    if (sim.shake > 0) ctx.translate((Math.random() - 0.5) * 18 * sim.shake, (Math.random() - 0.5) * 12 * sim.shake);
    drawRoad(ctx, W, H, { z: sim.z, q: qf(), travel: sim.travel, t: sim.t });
    ctx.restore();
    if (sim.red > 0) { ctx.fillStyle = `rgba(200,0,10,${sim.red * 0.55})`; ctx.fillRect(0, 0, W, H); }
    if (sim.phase === "brake" || (sim.phase === "done" && sim.done === "ok")) {
      ctx.fillStyle = "rgba(255,30,30,.10)"; ctx.fillRect(0, H * 0.86, W, H * 0.14);
    }
    // speedo
    ctx.fillStyle = "rgba(0,0,0,.55)"; ctx.fillRect(14, H - 78, 128, 40);
    ctx.fillStyle = sim.phase === "brake" ? "#ff5a5a" : "#e6edf3";
    ctx.font = "800 26px system-ui, sans-serif"; ctx.textAlign = "left"; ctx.textBaseline = "middle";
    ctx.fillText(`${Math.round(sim.v)}`, 24, H - 58);
    ctx.font = "12px system-ui, sans-serif"; ctx.fillStyle = "#8b98a8"; ctx.fillText("km/h", 76, H - 56);
    ctx.textAlign = "right"; ctx.fillStyle = "#e6edf3"; ctx.font = "700 15px system-ui, sans-serif";
    ctx.fillText(`${Math.max(0, Math.round(sim.z))} m to truck`, W - 16, H - 58);
  }

  let last = 0;
  function step(now) {
    const dt = Math.min(0.05, (now - last) / 1000) * 1.35; last = now;
    sim.t += dt;
    const ms = sim.v / 3.6, see = seeDist(qf()), w = wet.checked;
    if (sim.phase !== "done") {
      if (sim.phase === "cruise" && sim.z <= see) { sim.phase = "react"; sim.tSeen = sim.t; say(`YOU SEE IT · ${Math.round(sim.z)} m`, "note"); }
      if (sim.phase === "react" && sim.t - sim.tSeen >= REACTION_S) { sim.phase = "brake"; say("BRAKING", "note"); }
      if (sim.phase === "react" && sim.t - sim.tSeen > 0.9) banner.textContent = `REACTING… ${(REACTION_S - (sim.t - sim.tSeen)).toFixed(1)} s`;
      if (sim.phase === "brake") sim.v = Math.max(0, sim.v - friction(sim.v0, w) * 9.81 * 3.6 * dt);
      const move = (sim.v / 3.6) * dt;
      sim.z -= move; sim.travel += move;
      if (sim.z <= 3) {
        sim.phase = "done"; sim.done = "crash"; sim.shake = 1; sim.red = 1;
        say(`IMPACT AT ${Math.round(sim.v)} km/h`, "bad");
        $(".sim-stage").classList.remove("shake"); void cv.offsetWidth; $(".sim-stage").classList.add("shake");
        sim.v = 0;
      } else if (sim.v <= 0 && sim.phase === "brake") {
        sim.phase = "done"; sim.done = "ok"; say(`STOPPED WITH ${Math.round(sim.z - 3)} m TO SPARE`, "ok");
      }
    }
    sim.shake = Math.max(0, sim.shake - dt * 1.4); sim.red = Math.max(0, sim.red - dt * 0.6);
    draw();
    if (sim.phase !== "done" || sim.shake > 0 || sim.red > 0) requestAnimationFrame(step);
    else { sim.running = false; $("#drive").textContent = "↻ Drive again"; }
    void ms;
  }

  $("#drive").onclick = () => {
    if (sim.running) return;
    plan();
    Object.assign(sim, { running: true, v: +v.value, v0: +v.value, t: 0, phase: "cruise", done: null, shake: 0, red: 0 });
    banner.className = "banner"; $("#drive").textContent = "Driving…";
    last = performance.now(); requestAnimationFrame(step);
  };
  document.querySelectorAll(".presets button").forEach((b) => (b.onclick = () => { q.value = b.dataset.q; plan(); }));
  [q, v, wet].forEach((el) => el.addEventListener("input", () => { if (!sim.running) { banner.className = "banner"; sim.v = +v.value; } plan(); }));
  addEventListener("resize", () => !sim.running && draw());
  sim.v = +v.value; plan();
}

// ------------------------------------------------------------------ 3. the ruler
{
  const cv = $("#rulerCanvas"), ex = $("#exp");
  const EXPECTED_RED = 0.27;                         // tape/plate prior for red film, as in config
  const KIND = { genuine: 1.0, faded: 0.42, fake: 0.12 };
  const st = { kind: "genuine", shown: false, flash: 0, scan: -1, score: 0, shownScore: 0 };

  function measure() {
    const e = +ex.value / 100;
    const plateRaw = 300 * e;                        // linear return, before the sensor clips at 255
    const tapeRaw = plateRaw * EXPECTED_RED * KIND[st.kind];
    const plate = Math.min(255, plateRaw), tape = Math.min(255, tapeRaw);
    const quality = clamp((tape / plate) / EXPECTED_RED, 0, 1);
    return { e, plate, tape, quality, clipped: plateRaw > 250, score: Math.round(100 * quality) };
  }

  function draw() {
    const m = measure();
    const [ctx, W, H] = fit(cv);
    // dark scene with a phone-flash falloff
    ctx.fillStyle = "#030405"; ctx.fillRect(0, 0, W, H);
    const fl = ctx.createRadialGradient(W / 2, H * 0.55, 10, W / 2, H * 0.55, W * 0.7);
    fl.addColorStop(0, `rgba(255,250,235,${0.10 * m.e})`); fl.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = fl; ctx.fillRect(0, 0, W, H);
    const u = Math.min(W / 3.0, H / 3.75), ox = W / 2, oy = H * 0.95;     // 1 m = u px, truck rear in metres
    const R = (x0, x1, y0, y1) => [ox + x0 * u, oy - y1 * u, (x1 - x0) * u, (y1 - y0) * u];
    const g = (v) => Math.round(v);
    const body = 26 + 40 * m.e;
    ctx.fillStyle = `rgb(${g(body * 1.2)},${g(body)},${g(body * 0.7)})`; ctx.fillRect(...R(-1.25, 1.25, 1.05, 3.3));
    ctx.fillStyle = `rgb(${g(body * 0.5)},${g(body * 0.5)},${g(body * 0.5)})`; ctx.fillRect(...R(-1.0, 1.0, 0.7, 1.05));
    ctx.fillStyle = "#050505"; ctx.fillRect(...R(-1.1, -0.7, 0.05, 0.95)); ctx.fillRect(...R(0.7, 1.1, 0.05, 0.95));
    ctx.fillStyle = `rgb(${g(body * 0.4)},${g(body * 0.4)},${g(body * 0.4)})`; ctx.fillRect(...R(-1.18, 1.18, 0.45, 0.66));
    // tape: red film reads at tape lum, white at ~1/EXPECTED of it (clipped)
    const redA = m.tape / 255, whiteA = Math.min(255, m.tape / EXPECTED_RED * 0.95) / 255;
    const tapeBoxes = [];
    const seg = (x0, x1, y0, y1, red) => {
      ctx.fillStyle = red ? `rgba(255,${g(40 + 50 * redA)},${g(40 + 40 * redA)},${0.15 + 0.85 * redA})`
                          : `rgba(255,255,250,${0.1 + 0.9 * whiteA * (st.kind === "genuine" ? 1 : KIND[st.kind])})`;
      ctx.shadowBlur = 14 * (red ? redA : whiteA) * KIND[st.kind]; ctx.shadowColor = red ? "#ff3030" : "#fff";
      ctx.fillRect(...R(x0, x1, y0, y1));
    };
    for (let i = 0; i < 10; i++) { const x = -1.15 + i * 0.23; seg(x, x + 0.23, 0.48, 0.63, i % 2 === 0); }
    for (let i = 0; i < 7; i++) { const y = 1.15 + i * 0.3; seg(-1.25, -1.12, y, y + 0.3, i % 2 === 0); seg(1.12, 1.25, y, y + 0.3, i % 2 === 1); }
    ctx.shadowBlur = 0;
    tapeBoxes.push(R(-1.15, 1.15, 0.48, 0.63), R(-1.25, -1.12, 1.15, 3.25), R(1.12, 1.25, 1.15, 3.25));
    // plate
    const pa = m.plate / 255;
    ctx.fillStyle = `rgb(${g(80 + 175 * pa)},${g(60 + 150 * pa)},${g(10 + 30 * pa)})`;
    ctx.shadowBlur = 18 * pa; ctx.shadowColor = "#ffd23a";
    const pb = R(-0.3, 0.3, 0.72, 0.98); ctx.fillRect(...pb); ctx.shadowBlur = 0;
    ctx.fillStyle = "#111"; ctx.font = `700 ${Math.round(pb[3] * 0.55)}px ui-monospace, Consolas, monospace`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("TN 09 BX 4417", pb[0] + pb[2] / 2, pb[1] + pb[3] / 2 + 1, pb[2] * 0.9);
    if (m.clipped) { ctx.strokeStyle = "#ff00ff"; ctx.setLineDash([4, 3]); ctx.lineWidth = 2; ctx.strokeRect(pb[0] - 3, pb[1] - 3, pb[2] + 6, pb[3] + 6); ctx.setLineDash([]); }

    // detection overlay after a flash check
    if (st.shown) {
      ctx.lineWidth = 2; ctx.font = "700 12px system-ui, sans-serif"; ctx.textAlign = "left"; ctx.textBaseline = "bottom";
      ctx.strokeStyle = "#35e0ff"; ctx.strokeRect(pb[0] - 6, pb[1] - 6, pb[2] + 12, pb[3] + 12);
      ctx.fillStyle = "#35e0ff"; ctx.fillText("PLATE = RULER", pb[0] - 6, pb[1] - 9);
      const col = m.score >= 70 ? "#3ccf6e" : m.score >= 40 ? "#f5a524" : "#f0484a";
      ctx.strokeStyle = col; ctx.fillStyle = col;
      tapeBoxes.forEach((b) => ctx.strokeRect(b[0] - 4, b[1] - 4, b[2] + 8, b[3] + 8));
      ctx.fillText(`TAPE ${Math.round(m.quality * 100)}% of expected`, tapeBoxes[1][0] - 4, tapeBoxes[1][1] - 8);
    }
    if (st.scan >= 0) {
      const y = st.scan * H;
      const gr = ctx.createLinearGradient(0, y - 40, 0, y);
      gr.addColorStop(0, "rgba(53,224,255,0)"); gr.addColorStop(1, "rgba(53,224,255,.35)");
      ctx.fillStyle = gr; ctx.fillRect(0, y - 40, W, 40);
      ctx.fillStyle = "#35e0ff"; ctx.fillRect(0, y, W, 2);
    }
    if (st.flash > 0) { ctx.fillStyle = `rgba(255,255,255,${st.flash})`; ctx.fillRect(0, 0, W, H); }
    return m;
  }

  function panel(m) {
    $("#ev").textContent = `${Math.round(m.e * 100)}%`;
    $("#bP").style.width = `${m.plate / 2.55}%`; $("#tP").textContent = Math.round(m.plate);
    $("#bT").style.width = `${m.tape / 2.55}%`; $("#tT").textContent = Math.round(m.tape);
    const verdict = m.score >= 70 ? "PASS" : m.score >= 40 ? "WARN" : "FAIL";
    const col = { PASS: "var(--pass)", WARN: "var(--warn)", FAIL: "var(--fail)" }[verdict];
    const arc = $("#gArc");
    arc.style.strokeDashoffset = 314.16 * (1 - m.score / 100); arc.style.stroke = col; arc.style.color = col;
    $("#gVerdict").textContent = verdict; $("#gVerdict").className = "pill " + verdict;
    st.score = m.score;
    $("#rulerNote").innerHTML = m.clipped
      ? `<b style="color:#ff6bff">Plate is clipped</b> at 255, so the ratio would read high. The app warns and asks you to step back or turn the flash down.`
      : `Tape ÷ plate = <b>${(m.tape / m.plate).toFixed(3)}</b>. Genuine red film is about 0.27 of the plate, so quality = ${(m.tape / m.plate / EXPECTED_RED).toFixed(2)}. Engine off, lamps not checked: score = 100 × coverage × quality.`;
  }

  function tickScore() {
    st.shownScore += (st.score - st.shownScore) * 0.15;
    if (Math.abs(st.score - st.shownScore) < 0.5) st.shownScore = st.score;
    $("#gScore").textContent = Math.round(st.shownScore);
    requestAnimationFrame(tickScore);
  }

  const update = () => panel(draw());
  ex.addEventListener("input", update);
  $("#rulerTape").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    document.querySelectorAll("#rulerTape button").forEach((x) => x.classList.toggle("on", x === b));
    st.kind = b.dataset.k; update();
  });
  $("#snap").onclick = () => {
    st.flash = 1; st.scan = 0; st.shown = false;
    const anim = () => {
      st.flash = Math.max(0, st.flash - 0.06);
      if (st.flash <= 0.3) st.scan = Math.min(1.05, st.scan + 0.025);
      if (st.scan >= 1.05) { st.scan = -1; st.shown = true; }
      update();
      if (st.scan >= 0 || st.flash > 0) requestAnimationFrame(anim);
    };
    requestAnimationFrame(anim);
  };
  addEventListener("resize", update);
  update(); tickScore();
  new IntersectionObserver(([e], o) => { if (e.isIntersecting) { $("#snap").click(); o.disconnect(); } }, { threshold: 0.6 }).observe(cv);
}

// ------------------------------------------------------------------ reveal + live counters
{
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), { threshold: 0.15 });
  document.querySelectorAll(".reveal").forEach((el) => io.observe(el));

  const countTo = (el, text, n) => {
    const t0 = performance.now();
    const run = (now) => {
      const k = clamp((now - t0) / 1400, 0, 1), e = 1 - Math.pow(1 - k, 3);
      el.textContent = text(e);
      if (k < 1) requestAnimationFrame(run);
    };
    requestAnimationFrame(run); void n;
  };
  async function live() {
    try {
      const j = (u) => fetch(u).then((r) => r.json());
      const [stats, routes] = await Promise.all([j("/api/stats"), j("/api/routes")]);
      const total = Object.values(stats.by_status || {}).reduce((a, b) => a + b, 0);
      const route = (routes.find?.((r) => r.id === "tn-chennai-krishnagiri") || routes[0] || {}).id;
      const proof = route ? await j(`/api/proof?route=${encodeURIComponent(route)}`) : {};
      const red = proof.stretches || {};
      const box = $("#live");
      const go = () => {
        countTo(box.querySelector('[data-k="hazards"]'), (e) => Math.round(total * e));
        countTo(box.querySelector('[data-k="evidence"]'), (e) => Math.round((stats.evidence || 0) * e));
        countTo(box.querySelector('[data-k="closed"]'), (e) => Math.round((proof.closed || 0) * e));
        countTo(box.querySelector('[data-k="red"]'), (e) => red.red_before == null ? "–" :
          `${Math.round(red.red_before * e)} → ${Math.round(red.red_before + (red.red_now - red.red_before) * e)}`);
      };
      new IntersectionObserver(([e], o) => { if (e.isIntersecting) { go(); o.disconnect(); } }, { threshold: 0.4 }).observe(box);
    } catch { /* page still works without the API */ }
  }
  live();
}
// ------------------------------------------------------------------ the state, live (lazy: MapLibre loads only near this section)
{
  const box = $("#state");
  const ML_JS = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js";
  const ML_CSS = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css";
  const loadCss = () => new Promise((ok) => { const l = document.createElement("link"); l.rel = "stylesheet"; l.href = ML_CSS;
    l.integrity = "sha384-MinO0mNliZ3vwppuPOUnGa+iq619pfMhLVUXfC4LHwSCvF9H+6P/KO4Q7qBOYV5V"; l.crossOrigin = "anonymous"; l.onload = l.onerror = ok; document.head.append(l); });
  const loadJs = () => new Promise((ok, no) => { if (window.maplibregl) return ok(); const t = document.createElement("script"); t.src = ML_JS;
    t.integrity = "sha384-SYKAG6cglRMN0RVvhNeBY0r3FYKNOJtznwA0v7B5Vp9tr31xAHsZC0DqkQ/pZDmj"; t.crossOrigin = "anonymous"; t.onload = ok; t.onerror = no; document.head.append(t); });
  const count = (el, to, fmt = (v) => Math.round(v).toLocaleString("en-IN")) => {
    const t0 = performance.now();
    const run = (now) => { const k = clamp((now - t0) / 1500, 0, 1); el.textContent = fmt(to * (1 - Math.pow(1 - k, 3))); if (k < 1) requestAnimationFrame(run); };
    requestAnimationFrame(run);
  };

  async function start() {
    const j = (u) => fetch(u).then((r) => { if (!r.ok) throw new Error(u); return r.json(); });
    const dataP = Promise.all([j("/api/network?vehicle=goods"), j("/api/hazards")]);
    try { await Promise.all([loadCss(), loadJs()]); } catch { $("#stateLoad").textContent = "The map library could not load (offline?)."; }
    const [net, hz] = await dataP;
    const open = hz.filter((h) => !["closed", "rejected"].includes(h.status) && h.lat != null);

    // tiles + road list
    const roads = [...net.roads].sort((a, b) => b.red - a.red);
    const tiles = { roads: roads.length, km: roads.reduce((a, r) => a + r.km, 0), red: roads.reduce((a, r) => a + r.red, 0), open: open.length };
    const go = () => Object.entries(tiles).forEach(([k, v]) => count(box.querySelector(`[data-s="${k}"]`), v));
    new IntersectionObserver(([e], o) => { if (e.isIntersecting) { go(); o.disconnect(); } }, { threshold: 0.3 }).observe($(".tiles"));
    $("#roadList").innerHTML = roads.map((r) => {
      const red = (r.red / r.stretches) * 100, amb = (r.amber / r.stretches) * 100;
      return `<button class="road" data-id="${r.id}"><b title="${r.name}">${r.name}</b><span class="n">${Math.round(r.km)} km · <em>${r.red}</em> unsafe</span>
        <span class="mix"><i style="width:${(100 - red - amb).toFixed(1)}%;background:#34a853"></i><i style="width:${amb.toFixed(1)}%;background:#f57c00"></i><i style="width:${red.toFixed(1)}%;background:#ea4335"></i></span></button>`;
    }).join("");

    if (!window.maplibregl) return;
    const M = await import("/shared/map.js?v=8");
    const map = new M.ML.Map({ container: "stateMap", style: M.BASEMAPS.night.style, bounds: [[76.1, 7.9], [80.5, 13.7]],
      fitBoundsOptions: { padding: 30 }, attributionControl: { compact: true }, cooperativeGestures: true, dragRotate: false, pitchWithRotate: false });
    map.addControl(new M.ML.NavigationControl({ showCompass: false }), "top-right");
    window.npStateMap = map;
    const segs = M.fc(net.segments.map((g) => ({ type: "Feature", properties: { route: g.route_id, status: g.status },
      geometry: { type: "LineString", coordinates: g.line.map(M.ll) } })));
    const dots = M.fc(open.map((h) => ({ type: "Feature", properties: { id: h.id, t: h.title, urgent: h.owner?.urgent ? 1 : 0 },
      geometry: { type: "Point", coordinates: [h.lon, h.lat] } })));
    const col = ["match", ["get", "status"], "red", M.COLORS.red, "amber", M.COLORS.amber, "green", M.COLORS.green, M.COLORS.grey];
    const byRoute = Object.fromEntries(net.roads.map((r) => [r.id, r]));
    const lineBounds = (id) => { const c = net.segments.filter((g) => g.route_id === id).flatMap((g) => g.line.map(M.ll)); return M.boundsOf(c); };

    map.on("load", () => {
      const before = M.labelAnchor ? M.labelAnchor(map) : undefined;
      map.addSource("net", { type: "geojson", data: segs, tolerance: 0 });
      map.addSource("hz", { type: "geojson", data: dots });
      map.addLayer({ id: "net-glow", type: "line", source: "net", layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": col, "line-width": ["interpolate", ["linear"], ["zoom"], 6, 7, 11, 16], "line-blur": 6,
          "line-opacity": ["match", ["get", "status"], "red", 0.75, "amber", 0.45, 0.22] } }, before);
      map.addLayer({ id: "net-hi", type: "line", source: "net", filter: ["==", ["get", "route"], ""], layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 6, 11, 12], "line-opacity": 0.9 } }, before);
      map.addLayer({ id: "net-line", type: "line", source: "net", layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": col, "line-width": ["interpolate", ["linear"], ["zoom"], 6, ["match", ["get", "status"], "red", 5.5, 2.4], 11, 6] } }, before);
      map.addLayer({ id: "hz-ring", type: "circle", source: "hz", filter: ["==", ["get", "urgent"], 1],
        paint: { "circle-color": "transparent", "circle-stroke-color": M.COLORS.red, "circle-stroke-width": 1.2, "circle-radius": 4, "circle-stroke-opacity": 0.8 } });
      map.addLayer({ id: "hz-dot", type: "circle", source: "hz",
        paint: { "circle-color": ["case", ["==", ["get", "urgent"], 1], "#ff3b30", "#ff8a65"], "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 2.6, 11, 5],
          "circle-stroke-color": "#0b0d10", "circle-stroke-width": 1 } });
      $("#stateLoad").classList.add("done");

      // pulse the hazard rings while the section is on screen
      let visible = false, raf = 0;
      const pulse = (now) => {
        const k = (now % 1800) / 1800;
        map.setPaintProperty("hz-ring", "circle-radius", 3 + k * 8);
        map.setPaintProperty("hz-ring", "circle-stroke-opacity", 0.85 * (1 - k));
        raf = visible && !REDUCED ? requestAnimationFrame(pulse) : 0;
      };
      new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible && !raf && !REDUCED) raf = requestAnimationFrame(pulse); }).observe(box);

      // hover a road on the map or in the list: highlight it and say what it is
      const pop = new M.ML.Popup({ closeButton: false, closeOnClick: false, className: "story-pop", offset: 10 });
      const hi = (id) => {
        map.setFilter("net-hi", ["==", ["get", "route"], id || ""]);
        document.querySelectorAll(".road").forEach((b) => b.classList.toggle("on", b.dataset.id === id));
      };
      map.on("mousemove", "net-line", (e) => {
        const id = e.features[0].properties.route, r = byRoute[id]; map.getCanvas().style.cursor = "pointer"; hi(id);
        pop.setLngLat(e.lngLat).setHTML(`<b>${r.name}</b><br>${Math.round(r.km)} km · <span style="color:#ff6b5e">${r.red} unsafe</span> 200 m pieces`).addTo(map);
      });
      map.on("mouseleave", "net-line", () => { map.getCanvas().style.cursor = ""; hi(null); pop.remove(); });
      map.on("click", "net-line", (e) => { location.href = `/command/?route=${encodeURIComponent(e.features[0].properties.route)}`; });
      map.on("mousemove", "hz-dot", (e) => { const p = e.features[0].properties; pop.setLngLat(e.lngLat).setHTML(`<b>H${p.id}</b> ${p.t}`).addTo(map); });
      map.on("mouseleave", "hz-dot", () => pop.remove());
      $("#roadList").addEventListener("mouseover", (e) => { const b = e.target.closest(".road"); if (b) hi(b.dataset.id); });
      $("#roadList").addEventListener("mouseleave", () => hi(null));
      $("#roadList").addEventListener("click", (e) => {
        const b = e.target.closest(".road"); if (!b) return;
        map.fitBounds(lineBounds(b.dataset.id), { padding: 60, duration: 1400, essential: true });
      });
      map.once("idle", () => {});
    });
  }
  new IntersectionObserver(([e], o) => { if (e.isIntersecting) { o.disconnect(); start().catch(() => ($("#stateLoad").textContent = "Live map unavailable right now.")); } },
    { rootMargin: "900px 0px" }).observe(box);
}

window.__np = { hero, sim };  // handy for demos and debugging
