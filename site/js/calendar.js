// 2026, day by day: every day of the backtest as a bar on a year-at-a-glance calendar built in Blender
// (visuals/calendar_board.py): twelve month grids, Monday to Sunday across, weeks front to back. A bar is as tall
// as that day's average forecast miss per hour. Switch between Loadline's misses and ERCOT's, or light up
// the days Loadline was closer. The bars rise the first time the calendar comes into view. Drag to turn it;
// point at a bar to read the day; click (or tap) it to open the day's card.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { fillDayCard, dayIndex } from "./day.js";

const canvas = document.getElementById("calendar3d");
const readout = document.getElementById("calendar-readout");
const labelBox = document.getElementById("calendar-labels");
const card = document.getElementById("calendar-card");
const modes = [...document.querySelectorAll(".cal-modes button")];
const cal = JSON.parse(document.getElementById("site-data").textContent).calendar;
const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const touch = window.matchMedia("(pointer: coarse)").matches;

// The same layout as the Blender base: four months across on wide screens, three on narrow ones.
const CELL = 0.6;
const GAP_X = 0.9;
const GAP_Z = 1.2;
const LABEL = 0.6;
const BLOCK_W = 7 * CELL;
const BLOCK_D = 6 * CELL;
function grid(across) {
  const down = Math.ceil(12 / across);
  const width = across * BLOCK_W + (across - 1) * GAP_X;
  const depth = down * BLOCK_D + (down - 1) * GAP_Z + LABEL;
  const block = (month) => [(month % across) * (BLOCK_W + GAP_X) - width / 2,
    Math.floor(month / across) * (BLOCK_D + GAP_Z) - depth / 2 + LABEL];
  return { across, width, depth, block };
}
const PER_GW = 0.55;  // bar height per GW of average miss
const COLOR = { loadline: new THREE.Color("#18A874"), ercot: new THREE.Color("#9085E9"),
  dim: new THREE.Color("#2E3835"), pick: new THREE.Color("#FFFFFF"), open: new THREE.Color("#F0A53A") };
const white = new THREE.Color("#FFFFFF");

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
} catch (error) {
  document.querySelector(".calendar").hidden = true;  // the monthly chart below still tells the story
  throw error;
}
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;

const scene = new THREE.Scene();
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(renderer), 0.04).texture;
const camera = new THREE.PerspectiveCamera(26, 1, 0.5, 400);
const target = new THREE.Vector3(0, 0.8, 0.4);
const rim = new THREE.DirectionalLight(0x18a874, 1.4);
rim.position.set(-6, 5, -14);
scene.add(rim);

// ---------- the base, from Blender (one per layout, loaded when first needed) ----------
const TUNE = {
  "Obsidian base top": { envMapIntensity: 0.3, clearcoat: 0.5 },
  "Brushed silver": { envMapIntensity: 0.6 },
  "Month frame": { envMapIntensity: 0.9 },
  "Emerald inlay": { emissiveIntensity: 1.3 },
};
const bases = {};
const loader = new GLTFLoader();
let layout = grid(4);
function showBase(across) {
  for (const [key, base] of Object.entries(bases)) if (base) base.visible = Number(key) === across;
  if (across in bases) return;
  bases[across] = null;
  loader.load(`img/3d/calendar-${across}.glb`, (gltf) => {
    gltf.scene.traverse((node) => {
      if (node.isMesh && TUNE[node.material.name]) Object.assign(node.material, TUNE[node.material.name]);
    });
    gltf.scene.visible = layout.across === across;
    bases[across] = gltf.scene;
    scene.add(gltf.scene);
  });
}

// ---------- one bar per day: dark at its foot, the forecast's color at the top, with a bright cap ----------
const days = cal.days.map(([day, loadline, ercot, closer]) => {
  const date = new Date(`${day}T00:00:00Z`);
  const first = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1));
  const weekday = (date.getUTCDay() + 6) % 7;  // Monday 0
  const week = Math.floor((date.getUTCDate() - 1 + (first.getUTCDay() + 6) % 7) / 7);
  return { day, loadline, ercot, closer: closer === 1, month: date.getUTCMonth(), weekday, week,
    x: 0, z: 0, height: 0, from: 0, to: 0 };
});
const barShape = new THREE.BoxGeometry(0.42, 1, 0.42).translate(0, 0.5, 0);
const fade = [];
for (let i = 0; i < barShape.attributes.position.count; i++) {
  const k = barShape.attributes.position.getY(i) > 0.5 ? 1 : 0.22;
  fade.push(k, k, k);
}
barShape.setAttribute("color", new THREE.Float32BufferAttribute(fade, 3));
const body = new THREE.InstancedMesh(barShape, new THREE.MeshStandardMaterial({
  vertexColors: true, metalness: 0.15, roughness: 0.42, envMapIntensity: 0.55 }), days.length);
const cap = new THREE.InstancedMesh(new THREE.BoxGeometry(0.44, 0.07, 0.44),
  new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }), days.length);  // the exact brand colors
scene.add(body, cap);

let mode = "loadline";
let hovered = null;
let opened = null;
const place = new THREE.Matrix4();
const shade = new THREE.Color();
function barColor(d) {
  if (d === opened) return COLOR.open;
  if (d === hovered) return COLOR.pick;
  if (mode === "ercot") return COLOR.ercot;
  if (mode === "closer" && !d.closer) return COLOR.dim;
  return COLOR.loadline;
}
function draw() {
  days.forEach((d, i) => {
    const h = Math.max(0.02, d.height);
    const color = barColor(d);
    body.setMatrixAt(i, place.makeScale(1, h, 1).setPosition(d.x, 0, d.z));
    body.setColorAt(i, color);
    cap.setMatrixAt(i, place.makeTranslation(d.x, h + 0.035, d.z));
    cap.setColorAt(i, shade.copy(color).lerp(white, color === COLOR.dim ? 0.08 : 0.28));
  });
  body.instanceMatrix.needsUpdate = cap.instanceMatrix.needsUpdate = true;
  body.instanceColor.needsUpdate = cap.instanceColor.needsUpdate = true;
}

// Heights glide to the new values when the mode changes (and rise from zero the first time).
let glide = null;
function setMode(next) {
  mode = next;
  modes.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === next)));
  days.forEach((d) => { d.from = d.height; d.to = (next === "ercot" ? d.ercot : d.loadline) * PER_GW; });
  glide = still ? null : performance.now();
  if (still) days.forEach((d) => { d.height = d.to; });
  if (hovered) show(hovered, true);
  draw();
}
modes.forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));

// ---------- labels: each month's name, a note in December's empty grid, and a scale ----------
const labels = [];
function label(text, kind, anchor) {
  const el = document.createElement("span");
  el.className = `cal-label ${kind}`;
  el.textContent = text;
  labelBox.appendChild(el);
  const entry = { el, spot: new THREE.Vector3(), anchor };
  labels.push(entry);
  return entry;
}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthLabels = MONTHS.map((name) => label(name, "month", "translate(0, -100%)"));
const liveNote = label("Forecast live, scored as each day ends", "note", "translate(-50%, -50%)");
const scaleLabels = [2, 4, 6, 8].map((gw) => ({ gw, entry: label(`${gw} GW`, "scale", "translate(-100%, -50%)") }));
const rulerGeometry = new THREE.BufferGeometry();
const ruler = new THREE.LineSegments(rulerGeometry, new THREE.LineBasicMaterial({ color: 0x6f7b77 }));
scene.add(ruler);

// ---------- placing everything for a layout ----------
let corners = [];
function arrange(across) {
  layout = grid(across);
  showBase(across);
  for (const d of days) {
    const [left, back] = layout.block(d.month);
    d.x = left + (d.weekday + 0.5) * CELL;
    d.z = back + (d.week + 0.5) * CELL;
  }
  MONTHS.forEach((_, m) => {
    const [left, back] = layout.block(m);
    monthLabels[m].spot.set(left - 0.1, 0, back - 0.2);
  });
  const [decLeft, decBack] = layout.block(11);
  liveNote.spot.set(decLeft + BLOCK_W / 2, 0.05, decBack + BLOCK_D / 2);
  const rx = -layout.width / 2 - 0.45;
  const rz = -layout.depth / 2 + LABEL;
  rulerGeometry.setAttribute("position", new THREE.Float32BufferAttribute([rx, 0, rz, rx, 8 * PER_GW, rz,
    ...[2, 4, 6, 8].flatMap((gw) => [rx - 0.15, gw * PER_GW, rz, rx, gw * PER_GW, rz])], 3));
  for (const { gw, entry } of scaleLabels) entry.spot.set(rx - 0.25, gw * PER_GW, rz);
  // what must stay in the frame: the base, room above it for the bars, and the scale's labels
  const hx = layout.width / 2 + 0.8;
  corners = [];
  for (const x of [-hx, hx]) {
    for (const z of [-layout.depth / 2 - 0.8, layout.depth / 2 + 1.2]) {
      corners.push({ at: new THREE.Vector3(x, -0.5, z), left: 0 }, { at: new THREE.Vector3(x, 3.2, z), left: 0 });
    }
  }
  corners.push({ at: new THREE.Vector3(rx - 0.25, 8 * PER_GW, rz), left: 44 });
  draw();
}

// ---------- camera: as close as it can be while the whole calendar stays in the frame ----------
const controls = new OrbitControls(camera, canvas);
controls.target.copy(target);
controls.enableZoom = false;
controls.enablePan = false;
controls.enableDamping = true;
controls.rotateSpeed = 0.5;
controls.minAzimuthAngle = -0.75;
controls.maxAzimuthAngle = 0.75;
controls.minPolarAngle = 0.35;
controls.maxPolarAngle = 1.2;
controls.enabled = !touch;
const REST = { azimuth: -0.12, polar: 0.8 };

const projected = new THREE.Vector3();
function fits() {
  camera.updateMatrixWorld();
  const halfW = canvas.clientWidth / 2;
  return corners.every(({ at, left }) => {
    projected.copy(at).project(camera);
    return projected.x < 0.97 && projected.x - left / halfW > -0.97 && Math.abs(projected.y) < 0.95;
  });
}
function aimAt(radius, polar, azimuth) {
  camera.position.setFromSphericalCoords(radius, polar, azimuth).add(target);
  camera.lookAt(target);
}
const ANGLES = [-0.75, -0.375, 0, 0.375, 0.75];
const TILTS = [0.35, 0.78, 1.2];
let distances = ANGLES.map(() => TILTS.map(() => 60));
function closest(azimuth, polar) {
  let near = 8;
  let far = 260;
  for (let i = 0; i < 22; i++) {
    const mid = (near + far) / 2;
    aimAt(mid, polar, azimuth);
    if (fits()) far = mid; else near = mid;
  }
  return far;
}
function lerpIn(list, v) {
  const x = Math.min(list[list.length - 1], Math.max(list[0], v));
  let i = 0;
  while (i < list.length - 2 && list[i + 1] < x) i++;
  return [i, (x - list[i]) / (list[i + 1] - list[i])];
}
function distanceFor(azimuth, polar) {
  const [i, s] = lerpIn(ANGLES, azimuth);
  const [j, t] = lerpIn(TILTS, polar);
  const row = (k) => distances[k][j] + (distances[k][j + 1] - distances[k][j]) * t;
  return row(i) + (row(i + 1) - row(i)) * s;
}
const spherical = new THREE.Spherical();
function keepInFrame() {
  spherical.setFromVector3(camera.position.clone().sub(target));
  aimAt(distanceFor(spherical.theta, spherical.phi), spherical.phi, spherical.theta);
}
function resize() {
  const { clientWidth: w, clientHeight: h } = canvas;
  if (!w || !h) return;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  const across = camera.aspect < 1.25 ? 3 : 4;
  if (across !== layout.across || !(across in bases)) arrange(across);
  // On a small screen, fewer words: no note in December's grid, and the scale marked at 4 and 8 GW only.
  const small = w < 560;
  liveNote.el.hidden = small;
  for (const { gw, entry } of scaleLabels) entry.el.hidden = small && gw % 4 !== 0;
  distances = ANGLES.map((azimuth) => TILTS.map((polar) => closest(azimuth, polar)));
  aimAt(distanceFor(REST.azimuth, REST.polar), REST.polar, REST.azimuth);
  controls.update();
}
new ResizeObserver(resize).observe(canvas);

// ---------- reading a day ----------
const fmtDay = new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
if (touch) readout.textContent = "Tap a day to open it.";
const defaultText = readout.textContent;
const spot = new THREE.Vector3();
function show(d, force) {
  if (d === hovered && !force) return;
  hovered = d;
  canvas.style.cursor = d ? "pointer" : "";
  draw();
  if (!d) { readout.textContent = defaultText; return; }
  const date = fmtDay.format(new Date(`${d.day}T00:00:00Z`));
  readout.textContent = `${date}: Loadline missed by ${d.loadline.toFixed(2)} GW an hour on average, ` +
    `ERCOT by ${d.ercot.toFixed(2)} GW.` + (d.closer ? " Loadline was closer." : "");
}
// The bar nearest the pointer on screen, measured to the line from its foot to its cap, so a whole bar
// can be pointed at. Where bars overlap, the one nearer the camera wins.
const foot = new THREE.Vector3();
function pick(event) {
  const rect = canvas.getBoundingClientRect();
  const px = event.clientX - rect.left;
  const py = event.clientY - rect.top;
  const reach = event.pointerType === "mouse" ? 9 : 20;
  const screen = (v) => [((v.x + 1) / 2) * rect.width, ((1 - v.y) / 2) * rect.height];
  let best = null;
  let bestScore = reach * reach;
  for (const d of days) {
    const [ax, ay] = screen(foot.set(d.x, 0, d.z).project(camera));
    const [bx, by] = screen(spot.set(d.x, Math.max(d.height, 0.05) + 0.07, d.z).project(camera));
    const lx = bx - ax;
    const ly = by - ay;
    const t = Math.max(0, Math.min(1, ((px - ax) * lx + (py - ay) * ly) / (lx * lx + ly * ly || 1)));
    const dx = ax + lx * t - px;
    const dy = ay + ly * t - py;
    const score = dx * dx + dy * dy + spot.z * 6;
    if (score < bestScore) { best = d; bestScore = score; }
  }
  return best;
}
canvas.addEventListener("pointermove", (event) => { if (event.pointerType === "mouse") show(pick(event)); });
canvas.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") show(null); });

function openDay(d) {
  opened = d;
  draw();
  const index = dayIndex(d.day);
  if (index >= 0) fillDayCard(card, index);
  if (touch) card.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "nearest" });
}
function closeDay() {
  opened = null;
  card.hidden = true;
  draw();
}
card.querySelector(".day-close").addEventListener("click", closeDay);
let press = null;
canvas.addEventListener("pointerdown", (event) => { press = { x: event.clientX, y: event.clientY, t: performance.now() }; });
canvas.addEventListener("pointerup", (event) => {
  const click = press && Math.hypot(event.clientX - press.x, event.clientY - press.y) < 6 && performance.now() - press.t < 600;
  press = null;
  if (!click) return;  // a drag turns the calendar; only a click opens a day
  const d = pick(event);
  if (d) { show(d); openDay(d); } else closeDay();
});

// ---------- the loop: bars rise the first time the calendar is on screen ----------
let visible = false;
let started = false;
let userMoved = false;
controls.addEventListener("start", () => { userMoved = true; });
new IntersectionObserver(([entry]) => {
  visible = entry.isIntersecting;
  if (visible && !started) { started = true; setMode(mode); }
}, { threshold: 0.3 }).observe(canvas);
resize();
const ease = (x) => 1 - Math.pow(1 - x, 3);
const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  if (!visible || document.hidden) return;
  if (glide !== null) {
    const t = Math.min(1, (performance.now() - glide) / 1100);
    days.forEach((d, i) => {
      d.height = d.from + (d.to - d.from) * ease(Math.max(0, Math.min(1, t * 1.6 - (i / days.length) * 0.6)));
    });
    draw();
    if (t >= 1) { days.forEach((d) => { d.height = d.to; }); draw(); glide = null; }
  }
  if (!still && !userMoved) {
    const azimuth = REST.azimuth + 0.12 * Math.sin(clock.getElapsedTime() * 0.2);
    aimAt(distanceFor(azimuth, REST.polar), REST.polar, azimuth);
  }
  controls.update();
  keepInFrame();
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  for (const { el, spot: at, anchor } of labels) {
    projected.copy(at).project(camera);
    el.style.transform = `translate(${((projected.x + 1) / 2) * width}px, ${((1 - projected.y) / 2) * height}px) ${anchor}`;
  }
  labelBox.classList.add("placed");  // until now the labels sat stacked in a corner, hidden
  renderer.render(scene, camera);
});
