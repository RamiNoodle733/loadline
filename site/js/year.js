// The hero: one real year of Texas power demand as 365 slices, one per day, each topped with that
// day's 24-hour load curve. Same design as the Blender render (visuals/landscape.py), drawn live so it
// can be turned and read. Drag to turn it; point at a slice to read that day; click (or tap) it to open
// a card with its 24 hours, the day-ahead forecasts for it, and its AI brief if there is one.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";

const canvas = document.getElementById("year");
const readout = document.getElementById("readout");
const year = JSON.parse(document.getElementById("site-data").textContent).year;
const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const touch = window.matchMedia("(pointer: coarse)").matches;

const WIDTH = 24;          // hours, left to right
const SPACING = 0.13;      // between days, front to back
const HEIGHT = 0.3;        // per GW above the 30 GW floor
const FLOOR = 30;
const SAMPLES = 72;        // points along each day's smooth curve
const BG = 0x0b0f0e;

function fallback() {
  canvas.hidden = true;
  document.querySelector(".hero-fallback").hidden = false;
}

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
} catch (error) {
  fallback();
  throw error;
}
renderer.setPixelRatio(Math.min(window.devicePixelRatio, touch ? 1.5 : 1.75));
renderer.setClearColor(BG, 1);

const scene = new THREE.Scene();
scene.fog = new THREE.Fog(BG, 60, 135);
const camera = new THREE.PerspectiveCamera(30, 1, 0.5, 400);
const rest = new THREE.Vector3(-33, 21, 84);
const from = new THREE.Vector3(-96, 64, 150);  // the page opens with the camera flying in to `rest`
camera.position.copy(still ? rest : from);
const target = new THREE.Vector3(1, 7.5, 21);

// ---------- geometry from the data ----------
const days = year.gw.length;
const curve = (values) => {
  const pts = values.map((gw, h) => new THREE.Vector3(-WIDTH / 2 + (h * WIDTH) / 23, Math.max(gw - FLOOR, 0) * HEIGHT, 0));
  return new THREE.CatmullRomCurve3(pts, false, "centripetal").getPoints(SAMPLES - 1);
};
const z = (i) => i * SPACING;

const slicePos = new Float32Array(days * SAMPLES * 2 * 3);
const sliceDay = new Float32Array(days * SAMPLES * 2);
const index = [];
const linePos = new Float32Array(days * (SAMPLES - 1) * 6);
const lineCol = new Float32Array(days * (SAMPLES - 1) * 6);
const emerald = new THREE.Color("#18A874");
const silver = new THREE.Color("#E3E9E6");
const curves = [];

for (let d = 0; d < days; d++) {
  const pts = curve(year.gw[d]);
  curves.push(pts);
  for (let k = 0; k < SAMPLES; k++) {
    const v = (d * SAMPLES + k) * 2;
    slicePos.set([pts[k].x, 0, z(d), pts[k].x, pts[k].y, z(d)], v * 3);
    sliceDay[v] = d;
    sliceDay[v + 1] = d;
    if (k < SAMPLES - 1) index.push(v, v + 2, v + 1, v + 1, v + 2, v + 3);
  }
  const first = year.days[d].endsWith("-01");
  const glow = d === year.record ? silver.clone().multiplyScalar(1.15)
    : emerald.clone().multiplyScalar(first ? 1.7 : 0.9 + 0.55 * (d / days));
  for (let k = 0; k < SAMPLES - 1; k++) {
    const s = (d * (SAMPLES - 1) + k) * 6;
    linePos.set([pts[k].x, pts[k].y + 0.03, z(d), pts[k + 1].x, pts[k + 1].y + 0.03, z(d)], s);
    lineCol.set([glow.r, glow.g, glow.b, glow.r, glow.g, glow.b], s);
  }
}

const world = new THREE.Group();
scene.add(world);

const sliceGeometry = new THREE.BufferGeometry();
sliceGeometry.setAttribute("position", new THREE.BufferAttribute(slicePos, 3));
sliceGeometry.setAttribute("day", new THREE.BufferAttribute(sliceDay, 1));
sliceGeometry.setIndex(index);
const slices = new THREE.Mesh(sliceGeometry, new THREE.MeshBasicMaterial({
  color: BG, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
}));
world.add(slices);

const lineGeometry = new LineSegmentsGeometry();
lineGeometry.setPositions(linePos);
lineGeometry.setColors(lineCol);
// Each line is drawn twice: a soft wide halo, then a thin bright core. The glow stays on the lines and
// the background stays black (a full-screen bloom pass turned it grey).
const haloMaterial = new LineMaterial({ linewidth: 7, vertexColors: true, fog: true, transparent: true,
  opacity: 0.13, blending: THREE.AdditiveBlending, depthWrite: false });
const halo = new LineSegments2(lineGeometry, haloMaterial);
halo.renderOrder = 1;
world.add(halo);
const lineMaterial = new LineMaterial({ linewidth: 1.4, vertexColors: true, fog: true });
const core = new LineSegments2(lineGeometry, lineMaterial);
core.renderOrder = 2;
world.add(core);

// The day you point at, drawn bright on top; the day you opened, in amber.
const pickGeometry = new LineSegmentsGeometry();
const pickMaterial = new LineMaterial({ color: 0xffffff, linewidth: 2.6, fog: false });
const picked = new LineSegments2(pickGeometry, pickMaterial);
picked.visible = false;
picked.renderOrder = 3;
world.add(picked);
const openGeometry = new LineSegmentsGeometry();
const openMaterial = new LineMaterial({ color: 0xf0a53a, linewidth: 3.2, fog: false });
const openLine = new LineSegments2(openGeometry, openMaterial);
openLine.visible = false;
openLine.renderOrder = 4;
world.add(openLine);

function linePositions(d, lift) {
  const pts = curves[d];
  const pos = [];
  for (let k = 0; k < SAMPLES - 1; k++) {
    pos.push(pts[k].x, pts[k].y + lift, z(d), pts[k + 1].x, pts[k + 1].y + lift, z(d));
  }
  return pos;
}

world.position.set(0, 0, 0);

// ---------- interaction ----------
const controls = new OrbitControls(camera, canvas);
controls.target.copy(target);
controls.enableZoom = false;
controls.enablePan = false;
controls.enableDamping = true;
controls.dampingFactor = 0.06;
controls.rotateSpeed = 0.45;
controls.minPolarAngle = 0.6;
controls.maxPolarAngle = 1.42;
controls.minAzimuthAngle = -1.35;
controls.maxAzimuthAngle = 0.35;
controls.enabled = false;  // switched on after the fly-in; on phones never, so the page still scrolls
if (still) { camera.lookAt(target); controls.update(); controls.enabled = !touch; }

function resize() {
  const { clientWidth: w, clientHeight: h } = canvas;
  renderer.setSize(w, h, false);
  for (const material of [haloMaterial, lineMaterial, pickMaterial, openMaterial]) material.resolution.set(w, h);
  camera.aspect = w / h;
  // On wide screens the landscape sits right of the headline; on narrow ones it centers behind it.
  camera.setViewOffset(w, h, w > 900 ? -w * 0.16 : 0, w > 900 ? 0 : h * 0.06, w, h);
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas);
resize();

// ---------- reading a day ----------
const ray = new THREE.Raycaster();
const pointer = new THREE.Vector2();
let current = -1;
if (touch) readout.textContent = "Tap a day to open it.";
const defaultText = readout.textContent;

function show(d) {
  if (d === current) return;
  current = d;
  if (!dragging) canvas.style.cursor = d >= 0 ? "pointer" : "";  // a day can be clicked open
  if (d < 0) {
    picked.visible = false;
    readout.textContent = defaultText;
    return;
  }
  pickGeometry.setPositions(linePositions(d, 0.06));
  picked.visible = true;
  const [peak, hour] = year.peak[d];
  readout.textContent = `${year.labels[d]}: peak ${peak.toFixed(1)} GW, ${hour}` +
    (d === year.record ? (hour.endsWith(".") ? " The year's highest." : ". The year's highest.") : "");
}

function pick(event) {
  const rect = canvas.getBoundingClientRect();
  pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
  ray.setFromCamera(pointer, camera);
  const hit = ray.intersectObject(slices, false)[0];
  show(hit ? sliceGeometry.attributes.day.getX(hit.face.a) : -1);
}
canvas.addEventListener("pointermove", (event) => { if (event.pointerType === "mouse") pick(event); });
canvas.addEventListener("pointerdown", pick);
canvas.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") show(-1); });

// ---------- opening a day: a click (not a drag) shows its 24 hours, the forecasts and its brief ----------
const card = document.getElementById("day-card");
const hero = card.closest(".hero");
const part = (name) => card.querySelector(`.day-${name}`);
let backtest = null;  // every 2026 day's forecasts, fetched the first time a day is opened
let open = -1;

async function openDay(d) {
  open = d;
  openGeometry.setPositions(linePositions(d, 0.09));
  openLine.visible = true;
  const day = year.days[d];
  const [peak, hour] = year.peak[d];
  part("title").textContent = year.labels[d];
  part("line").textContent = `Peak ${peak.toFixed(1)} GW, ${hour}` + (hour.endsWith(".") ? "" : ".") +
    (d === year.record ? " The highest of the year." : "");
  part("score").textContent = "";
  part("brief").hidden = true;
  card.hidden = false;
  hero.classList.add("day-open");  // on wide screens the card takes the headline's place
  if (touch) card.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "nearest" });

  backtest = backtest || fetch("data/days.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  const scored = (await backtest)[day];
  if (open !== d) return;  // another day was opened while this one loaded
  const colors = year.colors;
  const series = [{ name: "What happened", short: "Actual", color: colors.actual, width: 2, dash: true,
    values: scored ? scored[0] : year.gw[d] }];
  if (scored) {
    series.push({ name: "ERCOT's forecast", short: "ERCOT", color: colors.ercot, values: scored[1] });
    series.push({ name: "Loadline's forecast", short: "Loadline", color: colors.loadline, width: 2.5, values: scored[2] });
  }
  const n = series[0].values.length;  // 23 or 25 on the days the clocks change
  const chart = part("chart");
  chart.replaceChildren();
  window.loadlineChart(chart, { unit: "GW", digits: 1, height: 190, series,
    labels: n === 24 ? year.axis : Array(n).fill(""),
    tips: n === 24 ? year.tips : series[0].values.map((_, i) => `Hour ${i + 1}`) });
  if (scored) {
    const miss = (k) => (scored[k].reduce((sum, v, i) => sum + Math.abs(v - scored[0][i]), 0) / n).toFixed(2);
    part("score").textContent = `Forecast as if at 10 a.m. the day before, Loadline missed by ${miss(2)} GW an hour ` +
      `on average; ERCOT's own forecast missed by ${miss(1)} GW.`;
  } else {
    part("score").textContent = "The 2026 backtest starts on January 1, so there is no forecast for this day to compare.";
  }
  const brief = year.briefs[day];
  if (brief) {
    const link = document.createElement("a");
    link.href = `#${brief}`;
    link.textContent = "Read the AI analyst's brief for this day";
    link.addEventListener("click", () => { document.getElementById(brief).open = true; });
    part("brief").replaceChildren(link);
    part("brief").hidden = false;
  }
}

function closeDay() {
  open = -1;
  openLine.visible = false;
  card.hidden = true;
  hero.classList.remove("day-open");
}
card.querySelector(".day-close").addEventListener("click", closeDay);
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !card.hidden) closeDay(); });

let press = null;
canvas.addEventListener("pointerdown", (event) => { press = { x: event.clientX, y: event.clientY, t: performance.now() }; });
canvas.addEventListener("pointerup", (event) => {
  const click = press && Math.hypot(event.clientX - press.x, event.clientY - press.y) < 6 && performance.now() - press.t < 600;
  press = null;
  if (!click) return;  // a drag turns the year; only a click opens a day
  pick(event);
  if (current >= 0) openDay(current); else closeDay();
});

// ---------- the loop: runs only while the hero is on screen ----------
let visible = true;
new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(canvas);
let dragging = false;
controls.addEventListener("start", () => { dragging = true; });
controls.addEventListener("end", () => { dragging = false; });
const clock = new THREE.Clock();
const opened = performance.now();
let intro = still ? 1 : 0;
const ease = (x) => 1 - Math.pow(1 - x, 3);
renderer.setAnimationLoop(() => {
  if (!visible || document.hidden) return;
  if (intro < 1) {  // timed by the clock, not by frames, so a slow tab still lands on time
    intro = Math.min(1, (performance.now() - opened) / 3400);
    camera.position.lerpVectors(from, rest, ease(intro));
    camera.lookAt(target);
    if (intro === 1) { controls.update(); controls.enabled = !touch; }
  } else {
    if (!still && !dragging) world.rotation.y = 0.16 * Math.sin(clock.elapsedTime * 0.09);
    controls.update();
  }
  // The fade into darkness travels with the camera, so the year stays visible during the fly-in.
  const distance = camera.position.distanceTo(target);
  scene.fog.near = distance - 8;
  scene.fog.far = distance + 68;
  renderer.render(scene, camera);
});
canvas.classList.add("ready");
