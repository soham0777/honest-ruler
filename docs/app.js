/* HonestRuler web app. Uses vision.js (no dependencies) for the pipeline.
   Maths matches the Python package: see docs/METHOD.md. */
"use strict";

const V = Vision;
const W = 1280, H = 720;
const REFS = {
  a4: { name: "A4 sheet", w: 210.0, h: 297.0 },
  letter: { name: "US Letter", w: 215.9, h: 279.4 },
  credit_card: { name: "Bank card", w: 85.6, h: 53.98 },
};
for (const r of Object.values(REFS)) r.aspect = Math.max(r.w, r.h) / Math.min(r.w, r.h);
const REF_KEYS = ["a4", "letter", "credit_card"];
const ASPECT_TOL = 0.08;
const EDGE_PX = 0.5, SYSTEMATIC_PX = 1.5, EXTRAP_PER_MM = 0.02;
const SHEET_THRESH = 200, OBJ_THRESH = 45, MIN_AREA_MM2 = 100, BORDER = 10, MAX_OBJECTS = 5;
const DEMO_SHEET_PX = [[450, 90], [850, 100], [880, 660], [420, 650]];
const DEMO_OBJECTS = [
  { cx: 310, cy: 60, w: 150, h: 80, a: 0 },
  { cx: 300, cy: 190, w: 85.6, h: 53.98, a: 20 },
];

const $ = (s) => document.querySelector(s);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const mean = (xs) => xs.reduce((s, x) => s + x, 0) / xs.length;
const median = (xs) => { const s = xs.slice().sort((a, b) => a - b), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

const ui = {
  stage: $("#stage"), stageEmpty: $("#stageEmpty"), scanline: $("#scanline"),
  status: $("#status"), log: $("#log"), results: $("#results"), primary: $("#primaryBtn"),
  recal: $("#recalBtn"), file: $("#file"), fileLabel: $("#fileLabel"), save: $("#saveBtn"),
  steps: [...document.querySelectorAll("#steps li")],
};
const ctx = ui.stage.getContext("2d", { willReadFrequently: true });

const app = { mode: "demo", cal: null, tracker: null, last: null, stream: null, video: null, running: false, lastTick: 0 };

/* ---------- logging, status, pipeline ---------- */
function log(msg, kind = "") {
  const d = document.createElement("div");
  d.className = kind; d.textContent = `› ${msg}`;
  ui.log.appendChild(d);
  ui.log.scrollTop = ui.log.scrollHeight;
}
function status(msg, kind = "") { ui.status.textContent = msg; ui.status.className = `status ${kind}`; }
function setStep(name, state) {
  const li = ui.steps.find((x) => x.dataset.step === name);
  if (!li) return;
  li.classList.remove("active", "done", "fail");
  if (state) li.classList.add(state);
}
function resetSteps() { ui.steps.forEach((li) => li.classList.remove("active", "done", "fail")); setStep("load", "done"); }

/* ---------- calibration: reference sheet to homography ---------- */
function calibrate(gray, w, h, refKeys) {
  const blur = V.blur5(gray, w, h);
  const bin = V.close(V.threshold(blur, SHEET_THRESH), w, h, 2);
  const comps = V.components(bin, w, h).sort((a, b) => b.count - a.count);
  const frameArea = w * h;

  let best = null;
  for (const c of comps) {
    if (c.count < 0.02 * frameArea || c.count > 0.9 * frameArea) continue;
    const hull = V.convexHull(c.boundary);
    if (hull.length < 4) continue;
    const quad = V.simplifyToN(hull, 4);
    if (!quad) continue;
    const hullArea = V.polyArea(hull), quadArea = V.polyArea(quad);
    if (!hullArea || (hullArea - quadArea) / hullArea > 0.03) continue; // blob is not close to a quadrilateral
    const q = V.refineQuad(c.boundary, orderCorners(quad)) || orderCorners(quad);
    const top = dist(q[0], q[1]), left = dist(q[0], q[3]);
    if (!top || !left) continue;
    const aspect = Math.max(top, left) / Math.min(top, left);
    for (const key of refKeys) {
      const miss = Math.abs(aspect - REFS[key].aspect) / REFS[key].aspect;
      if (miss <= ASPECT_TOL && (!best || miss < best.miss)) best = { miss, key, q, boundary: c.boundary };
    }
  }
  if (!best) return null;

  const ref = REFS[best.key], q = best.q;
  const top = dist(q[0], q[1]), left = dist(q[0], q[3]);
  const longMM = Math.max(ref.w, ref.h), shortMM = Math.min(ref.w, ref.h);
  const [wMM, hMM] = top >= left ? [longMM, shortMM] : [shortMM, longMM];
  const sheetMM = [[0, 0], [wMM, 0], [wMM, hMM], [0, hMM]];
  const Hm = V.homography(q, sheetMM);
  const outline = best.boundary.map(([x, y]) => V.mapPt(Hm, x, y));
  const fitRms = Math.sqrt(mean(outline.map((p) => V.distToRectOutline(p, wMM, hMM) ** 2)));
  return { key: best.key, name: ref.name, H: Hm, Hi: V.inv3(Hm), fitRms, corners: q, wMM, hMM };
}

function orderCorners(p) {
  const s = p.map((q) => q[0] + q[1]), d = p.map((q) => q[1] - q[0]);
  const argmin = (a) => a.indexOf(Math.min(...a)), argmax = (a) => a.indexOf(Math.max(...a));
  return [p[argmin(s)], p[argmin(d)], p[argmax(s)], p[argmax(d)]];
}

/* ---------- measurement: objects to mm with uncertainty ---------- */
function measure(gray, w, h, cal) {
  const blur = V.blur5(gray, w, h);
  const bin = V.close(V.open(V.threshold(blur, OBJ_THRESH), w, h, 1), w, h, 1);
  const out = [];
  for (const c of V.components(bin, w, h)) {
    if (c.count < 4 || c.count > 0.9 * w * h) continue;
    if (c.minx <= BORDER || c.miny <= BORDER || c.maxx >= w - BORDER || c.maxy >= h - BORDER) continue;
    if (V.pointInPoly([c.cx, c.cy], cal.corners)) continue; // the reference sheet itself
    const hull = V.convexHull(c.boundary);
    const world = hull.map(([x, y]) => V.mapPt(cal.H, x, y));
    const areaMM = V.polyArea(world);
    if (areaMM < MIN_AREA_MM2) continue;

    const box = V.minAreaRect(world);
    const e1 = [box[1][0] - box[0][0], box[1][1] - box[0][1]];
    const e2 = [box[2][0] - box[1][0], box[2][1] - box[1][1]];
    const l1 = Math.hypot(...e1), l2 = Math.hypot(...e2);
    const length = Math.max(l1, l2), width = Math.min(l1, l2);
    const major = l1 >= l2 ? e1 : e2;
    const angle = (((Math.atan2(major[1], major[0]) * 180) / Math.PI) % 180 + 180) % 180;
    const center = [mean(box.map((p) => p[0])), mean(box.map((p) => p[1]))];

    const s = Math.sqrt(areaMM / c.count);                 // mm per pixel of this object
    const d = V.distToRect(center[0], center[1], cal.wMM, cal.hMM); // mm from the reference
    const uRand = Math.sqrt(cal.fitRms ** 2 + (EDGE_PX * s) ** 2);
    const u = Math.sqrt(uRand ** 2 + (SYSTEMATIC_PX * s) ** 2 + (EXTRAP_PER_MM * d) ** 2);
    const rel = Math.max(u / length, u / width);
    out.push({
      length, width, area: areaMM, angle, center, distance: d, mmPerPx: s,
      uLength: u, uArea: 2 * (length + width) * u,
      grade: rel <= 0.01 ? "A" : rel <= 0.03 ? "B" : "C",
      boxPx: box.map(([x, y]) => V.mapPt(cal.Hi, x, y)),
      centerPx: [c.cx, c.cy],
    });
  }
  out.sort((a, b) => b.area - a.area);
  return out.slice(0, MAX_OBJECTS);
}

/* ---------- tracking: nearest centre, median smoothing ---------- */
class Tracker {
  constructor() { this.tracks = []; this.nextId = 1; }
  reset() { this.tracks = []; this.nextId = 1; }
  update(ms) {
    const claimed = new Set(), out = [];
    for (const m of ms) {
      let best = null, bestD = 60;
      for (const t of this.tracks) {
        if (claimed.has(t.id)) continue;
        const d = Math.hypot(t.c[0] - m.centerPx[0], t.c[1] - m.centerPx[1]);
        if (d < bestD) { best = t; bestD = d; }
      }
      if (!best) { best = { id: this.nextId++, c: m.centerPx, lens: [], wids: [], missed: 0 }; this.tracks.push(best); }
      claimed.add(best.id);
      best.c = m.centerPx; best.missed = 0;
      best.lens.push(m.length); best.wids.push(m.width);
      if (best.lens.length > 15) { best.lens.shift(); best.wids.shift(); }
      out.push({ id: best.id, m, stable: stableOf(best) });
    }
    for (const t of this.tracks) if (!claimed.has(t.id)) t.missed++;
    this.tracks = this.tracks.filter((t) => t.missed <= 10);
    return out;
  }
}
function stableOf(t) {
  const L = median(t.lens), Wd = median(t.wids);
  const spread = Math.max((Math.max(...t.lens) - Math.min(...t.lens)) / L, (Math.max(...t.wids) - Math.min(...t.wids)) / Wd) * 100;
  const n = t.lens.length;
  return { L, W: Wd, n, spread, state: n >= 5 && spread <= 2 ? "STABLE" : n < 5 ? "DETECTING" : "SETTLING" };
}

/* ---------- drawing ---------- */
const GRADE = { A: "#5eead4", B: "#fbbf24", C: "#fb7185" };
function drawFrame(rgbaSource) { ctx.putImageData(rgbaSource, 0, 0); }
function drawOverlay(cal, items) {
  if (cal) {
    ctx.strokeStyle = "#ffc84a"; ctx.lineWidth = 3; ctx.beginPath();
    cal.corners.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath(); ctx.stroke();
  }
  for (const m of items) {
    ctx.strokeStyle = GRADE[m.grade]; ctx.lineWidth = 3; ctx.beginPath();
    m.boxPx.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath(); ctx.stroke();
    const label = `${m.id ? "#" + m.id + "  " : ""}L ${m.length.toFixed(1)} ± ${m.uLength.toFixed(1)}  W ${m.width.toFixed(1)} mm  [${m.grade}]`;
    ctx.font = "600 17px system-ui, sans-serif";
    const tw = ctx.measureText(label).width;
    const x = Math.max(8, Math.min(ui.stage.width - tw - 20, m.centerPx[0] - tw / 2));
    const y = Math.max(28, m.centerPx[1] - 40);
    ctx.fillStyle = "rgba(4,16,14,.82)"; ctx.fillRect(x - 6, y - 20, tw + 12, 28);
    ctx.fillStyle = GRADE[m.grade]; ctx.fillText(label, x, y);
  }
}

/* ---------- results ---------- */
function renderResults(items, calName) {
  ui.results.innerHTML = "";
  if (!items.length) {
    ui.results.innerHTML = '<p class="empty-results">No objects found. Use something matte or dark-edged on the mat, away from the sheet.</p>';
    return;
  }
  const maxL = Math.max(...items.map((x) => x.length + x.uLength)) * 1.05;
  items.forEach((it, i) => {
    const card = document.createElement("article");
    card.className = "card";
    card.style.setProperty("--i", i);
    const lo = ((it.length - it.uLength) / maxL) * 100, hi = ((it.length + it.uLength) / maxL) * 100;
    card.innerHTML = `
      <header><h4>OBJECT #${it.id ?? i + 1}</h4><span class="chip ${it.grade}">${it.grade}</span></header>
      <div class="num"><span data-count="${it.length}">${reduceMotion ? it.length.toFixed(1) : "0.0"}</span><span class="pm">±</span><span>${it.uLength.toFixed(1)}</span><small>mm long</small></div>
      <div class="meta">Width ${it.width.toFixed(1)} mm · Area ${(it.area / 100).toFixed(1)} cm² · Angle ${it.angle.toFixed(0)}°</div>
      <div class="bar"><div class="range" style="left:${lo}%;width:${Math.max(hi - lo, 1)}%"></div><div class="tick" style="left:${(it.length / maxL) * 100}%"></div></div>
      <div class="meta">${it.distance.toFixed(0)} mm from ${calName || "the reference"}</div>`;
    ui.results.appendChild(card);
    if (!reduceMotion) countUp(card.querySelector("[data-count]"), it.length, 900);
  });
}
function countUp(el, to, ms) {
  const t0 = performance.now();
  const step = (t) => {
    const p = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - p, 3);
    el.textContent = (to * e).toFixed(1);
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* ---------- demo scene (exact ground truth) ---------- */
function rectCorners(cx, cy, w, h, deg) {
  const a = (deg * Math.PI) / 180, c = Math.cos(a), s = Math.sin(a);
  return [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]].map(([x, y]) => [cx + x * c - y * s, cy + x * s + y * c]);
}
function renderDemoScene() {
  const off = document.createElement("canvas");
  off.width = W; off.height = H;
  const g = off.getContext("2d");
  g.fillStyle = "rgb(25,25,25)"; g.fillRect(0, 0, W, H);
  const sheetMM = [[0, 0], [210, 0], [210, 297], [0, 297]];
  const M = V.homography(sheetMM, DEMO_SHEET_PX);
  const poly = (pts, fill) => {
    g.fillStyle = fill; g.beginPath();
    pts.forEach(([x, y], i) => { const [px, py] = V.mapPt(M, x, y); i ? g.lineTo(px, py) : g.moveTo(px, py); });
    g.closePath(); g.fill();
  };
  poly(sheetMM, "rgb(245,245,245)");
  for (const o of DEMO_OBJECTS) poly(rectCorners(o.cx, o.cy, o.w, o.h, o.a), "rgb(150,150,150)");
  const img = g.getImageData(0, 0, W, H), d = img.data;
  for (let i = 0; i < d.length; i += 4) { const n = (Math.random() - 0.5) * 6; d[i] += n; d[i + 1] += n; d[i + 2] += n; }
  return img;
}

/* ---------- stage helpers ---------- */
function showEmpty(on) { ui.stageEmpty.hidden = on; }
async function scanAnimation(img) {
  ui.scanline.hidden = false;
  const dur = reduceMotion ? 1 : 1400, t0 = performance.now();
  await new Promise((resolve) => {
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(); } };
    const step = (t) => {
      const p = Math.min(1, (t - t0) / dur);
      drawFrame(img);
      ui.scanline.style.transform = `translateY(${p * (100 + 13) - 13}%)`;
      if (p < 1) requestAnimationFrame(step); else finish();
    };
    requestAnimationFrame(step);
    setTimeout(finish, dur + 150); // fallback: browsers pause animation frames in background tabs
  });
  ui.scanline.hidden = true;
}
function setButtons({ text, recal = false, save = false, file = false, disabled = false }) {
  ui.primary.textContent = text;
  ui.primary.disabled = disabled;
  ui.recal.hidden = !recal;
  ui.fileLabel.hidden = !file;
  ui.save.disabled = !save;
}
const toGrayFromImage = (imgData) => V.toGray(imgData.data, imgData.width, imgData.height);

/* ---------- demo ---------- */
async function runDemo() {
  setButtons({ text: "Running …", disabled: true });
  resetSteps();
  showEmpty(true);
  ui.stage.width = W; ui.stage.height = H;
  status("");
  const scene = renderDemoScene();
  setStep("find", "active"); log("Rendered the demo scene: an A4 sheet and two objects");
  await scanAnimation(scene);

  const gray = toGrayFromImage(scene);
  const cal = calibrate(gray, W, H, REF_KEYS);
  if (!cal) { setStep("find", "fail"); status("No reference sheet found.", "err"); setButtons({ text: "Run demo" }); return; }
  setStep("find", "done"); log(`Found ${cal.name} (aspect within ${ASPECT_TOL * 100}%)`, "ok");

  setStep("fit", "active"); await sleep(reduceMotion ? 0 : 450);
  setStep("fit", "done"); log(`Homography fitted. Outline RMS ${cal.fitRms.toFixed(3)} mm`, "ok");

  setStep("segment", "active"); await sleep(reduceMotion ? 0 : 350);
  const items = measure(gray, W, H, cal);
  setStep("segment", "done"); log(`${items.length} object(s) segmented`, "ok");

  setStep("measure", "active"); await sleep(reduceMotion ? 0 : 250);
  drawFrame(scene);
  const tracker = new Tracker();
  const tracked = tracker.update(items);
  drawOverlay(cal, tracked.map((t) => ({ ...t.m, id: t.id })));
  renderResults(tracked.map((t) => ({ ...t.m, id: t.id })), cal.name);
  app.cal = cal; app.last = { cal, tracked };
  setStep("measure", "done");
  items.forEach((m) => log(`L ${m.length.toFixed(2)} ± ${m.uLength.toFixed(2)} mm · grade ${m.grade}`, m.grade === "C" ? "warn" : "ok"));
  status("Done. Ground truth: 150 × 80 mm and 85.6 × 54 mm.", "ok");
  setButtons({ text: "Run demo again", save: true });
}

/* ---------- camera ---------- */
async function startCamera() {
  setButtons({ text: "Starting …", disabled: true });
  resetSteps();
  showEmpty(true);
  ui.stage.width = W; ui.stage.height = H;
  try {
    app.stream = await navigator.mediaDevices.getUserMedia({ video: { width: W, height: H }, audio: false });
  } catch (e) {
    status("Camera permission was refused or no camera is available.", "err");
    setButtons({ text: "Start camera" });
    return;
  }
  app.video = document.createElement("video");
  app.video.srcObject = app.stream; app.video.playsInline = true; app.video.muted = true;
  await app.video.play();
  app.cal = null; app.tracker = new Tracker(); app.running = true;
  showEmpty(false);
  setButtons({ text: "Stop camera", recal: true });
  status("Place an A4 sheet, Letter sheet or bank card in view …");
  log("Camera started. Looking for a reference sheet.", "ok");
  requestAnimationFrame(cameraLoop);
}
function stopCamera() {
  app.running = false;
  if (app.stream) app.stream.getTracks().forEach((t) => t.stop());
  app.stream = null;
  resetSteps();
  setButtons({ text: "Start camera", save: !!app.last });
  status("Camera stopped.");
}
function cameraLoop(ts) {
  if (!app.running) return;
  if (ts - app.lastTick >= 150 && app.video.readyState >= 2) { app.lastTick = ts; processCameraFrame(); }
  requestAnimationFrame(cameraLoop);
}
function processCameraFrame() {
  const off = document.createElement("canvas");
  off.width = W; off.height = H;
  const g = off.getContext("2d", { willReadFrequently: true });
  g.drawImage(app.video, 0, 0, W, H);
  const img = g.getImageData(0, 0, W, H);
  const gray = toGrayFromImage(img);
  drawFrame(img);
  if (!app.cal) {
    setStep("find", "active");
    const cal = calibrate(gray, W, H, REF_KEYS);
    if (cal) {
      app.cal = cal; app.tracker.reset();
      setStep("find", "done"); setStep("fit", "done");
      log(`Calibrated against ${cal.name}. Outline RMS ${cal.fitRms.toFixed(3)} mm`, "ok");
      status(`Calibrated: ${cal.name}. Measuring objects …`, "ok");
    }
    return;
  }
  const items = measure(gray, W, H, app.cal);
  setStep("segment", "done"); setStep("measure", "active");
  const tracked = app.tracker.update(items);
  app.last = { cal: app.cal, tracked };
  drawOverlay(app.cal, tracked.map((t) => ({ ...t.m, id: t.id })));
  renderResults(tracked.map((t) => ({ ...t.m, id: t.id, length: t.stable.L, width: t.stable.W })), app.cal.name);
  ui.save.disabled = tracked.length === 0;
}
function recalibrate() {
  app.cal = null; app.tracker && app.tracker.reset();
  resetSteps(); log("Recalibrating …");
}

/* ---------- photo ---------- */
async function processPhoto(file) {
  setButtons({ text: "Run demo", disabled: true, file: true });
  resetSteps();
  const url = URL.createObjectURL(file);
  const img = new Image();
  img.src = url;
  try { await img.decode(); } catch (e) { status("Could not read that image.", "err"); setButtons({ text: "Run demo", file: true }); return; }
  const scale = Math.min(1, W / img.width, H / img.height);
  const w = Math.round(img.width * scale), h = Math.round(img.height * scale);
  const off = document.createElement("canvas");
  off.width = w; off.height = h;
  const g = off.getContext("2d", { willReadFrequently: true });
  g.drawImage(img, 0, 0, w, h);
  URL.revokeObjectURL(url);
  ui.stage.width = w; ui.stage.height = h;
  showEmpty(true);
  const data = g.getImageData(0, 0, w, h);
  const gray = toGrayFromImage(data);
  drawFrame(data);
  setStep("find", "active");
  const cal = calibrate(gray, w, h, REF_KEYS);
  if (!cal) { setStep("find", "fail"); status("No reference sheet found in this photo.", "err"); setButtons({ text: "Run demo", file: true }); return; }
  setStep("find", "done"); setStep("fit", "done");
  const items = measure(gray, w, h, cal);
  setStep("segment", "done"); setStep("measure", "done");
  drawFrame(data); drawOverlay(cal, items.map((m, i) => ({ ...m, id: i + 1 })));
  const tracked = new Tracker().update(items);
  app.cal = cal; app.last = { cal, tracked };
  renderResults(tracked.map((t) => ({ ...t.m, id: t.id })), cal.name);
  status(`Measured ${items.length} object(s) against ${cal.name}.`, "ok");
  setButtons({ text: "Run demo", save: true, file: true });
  log(`Photo: ${items.length} object(s) against ${cal.name}`, "ok");
}

/* ---------- JSON export ---------- */
function saveJSON() {
  if (!app.last) return;
  const { cal, tracked } = app.last;
  const report = {
    tool: "HonestRuler (web)",
    version: "2.0.0",
    generated_at: new Date().toISOString(),
    calibration: cal ? { reference: cal.key, fit_rms_mm: +cal.fitRms.toFixed(3) } : null,
    count: tracked.length,
    measurements: tracked.map((t) => ({
      id: t.id,
      length_mm: +t.m.length.toFixed(2), width_mm: +t.m.width.toFixed(2),
      area_mm2: +t.m.area.toFixed(1), angle_deg: +t.m.angle.toFixed(1),
      uncertainty_mm: +t.m.uLength.toFixed(2), grade: t.m.grade,
      distance_to_reference_mm: +t.m.distance.toFixed(1),
    })),
  };
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url; a.download = `honest-ruler-${Date.now()}.json`; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  log("Report downloaded", "ok");
}

/* ---------- modes and events ---------- */
function setMode(mode) {
  if (app.running) stopCamera();
  app.mode = mode; app.last = null; app.cal = null;
  document.querySelectorAll(".tab").forEach((t) => {
    const on = t.dataset.mode === mode;
    t.classList.toggle("active", on); t.setAttribute("aria-selected", on);
  });
  ui.results.innerHTML = ""; ui.log.innerHTML = "";
  resetSteps(); status(""); showEmpty(false); ui.stageEmpty.hidden = false;
  ui.scanline.hidden = true;
  ui.stage.width = W; ui.stage.height = H; ctx.clearRect(0, 0, W, H);
  const copy = {
    demo: ["Run demo", "Press <strong>Run demo</strong> to watch HonestRuler find a sheet and measure two objects.", {}],
    camera: ["Start camera", "Press <strong>Start camera</strong>. Frames are processed in your browser and never uploaded.", {}],
    photo: ["Run demo", "Choose a photo of a sheet with objects on a dark surface.", { file: true }],
  }[mode];
  ui.stageEmpty.querySelector("p").innerHTML = copy[1];
  setButtons({ text: copy[0], ...copy[2] });
  ui.primary.disabled = mode === "photo";
}

ui.primary.addEventListener("click", () => {
  if (app.mode === "demo") runDemo();
  else if (app.mode === "camera") (app.running ? stopCamera() : startCamera());
});
ui.recal.addEventListener("click", recalibrate);
ui.save.addEventListener("click", saveJSON);
ui.file.addEventListener("change", (e) => { const f = e.target.files[0]; if (f) processPhoto(f); });
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => setMode(t.dataset.mode)));
document.querySelectorAll("[data-action]").forEach((a) => a.addEventListener("click", () => {
  setMode(a.dataset.action === "camera-jump" ? "camera" : "demo");
}));
setMode("demo");

/* ---------- explainer ---------- */
function updateExplainer() {
  const d = +$("#sDist").value, s = +$("#sPx").value, fit = +$("#sFit").value, val = +$("#sVal").value;
  $("#vDist").textContent = d; $("#vPx").textContent = s.toFixed(2); $("#vFit").textContent = fit.toFixed(2); $("#vVal").textContent = val;
  const terms = [
    ["calibration fit", fit * fit],
    ["half a pixel", (EDGE_PX * s) ** 2],
    ["edge bias", (SYSTEMATIC_PX * s) ** 2],
    ["distance", (EXTRAP_PER_MM * d) ** 2],
  ];
  const total = terms.reduce((a, [, v]) => a + v, 0);
  const u = Math.sqrt(total);
  const rel = u / val;
  const grade = rel <= 0.01 ? "A" : rel <= 0.03 ? "B" : "C";
  const GR = { A: "var(--mint)", B: "var(--amber)", C: "var(--coral)" };
  $("#outVal").textContent = val.toFixed(1);
  $("#outU").textContent = u.toFixed(2);
  $("#outGrade").textContent = `grade ${grade}`;
  $("#outGrade").style.background = GR[grade];
  const max = Math.max(val + 3 * u, 10), pct = (x) => (x / max) * 100;
  $("#ruleBand").style.left = `${pct(val - u)}%`;
  $("#ruleBand").style.width = `${Math.max(pct(2 * u), 0.6)}%`;
  $("#ruleMark").style.left = `${pct(val)}%`;
  $("#terms").innerHTML = terms.map(([name, v]) => {
    const share = total ? (v / total) * 100 : 0;
    return `<div class="term"><span>${name}</span><div><i style="width:${share.toFixed(1)}%"></i></div><span>${share.toFixed(0)}%</span></div>`;
  }).join("");
}
["#sDist", "#sPx", "#sFit", "#sVal"].forEach((id) => $(id).addEventListener("input", updateExplainer));
updateExplainer();

/* ---------- hero background: a wave of dots, about 15 fps ---------- */
(function heroBackground() {
  const c = document.getElementById("bg");
  if (!c || reduceMotion) return;
  const g = c.getContext("2d");
  let dots = [];
  const size = () => {
    c.width = innerWidth; c.height = innerHeight;
    dots = [];
    for (let y = 48; y < innerHeight; y += 48) for (let x = 48; x < innerWidth; x += 48) dots.push([x, y]);
  };
  size(); addEventListener("resize", size);
  let t = 0, last = 0;
  const draw = (now) => {
    requestAnimationFrame(draw);
    if (now - last < 66) return;
    last = now; t += 0.012;
    g.clearRect(0, 0, c.width, c.height);
    for (const [x, y] of dots) {
      const wave = Math.max(0, Math.sin(x * 0.012 + t) * Math.cos(y * 0.014 - t * 0.7));
      g.fillStyle = `rgba(94,234,212,${0.10 + wave * 0.35})`;
      g.beginPath(); g.arc(x, y, 0.8 + wave * 1.8, 0, Math.PI * 2); g.fill();
    }
  };
  requestAnimationFrame(draw);
})();
