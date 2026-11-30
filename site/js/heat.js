// The +1°F study in 3D: every summer weekday from 2024 to 2026 as a point on its summer's glass pane
// (across: the day's high temperature; up: that day's peak demand), with the line the regression fitted
// for each summer. The stand is built in Blender (visuals/heat.py). It opens face-on, like an ordinary
// chart, then turns so the three summers separate. Drag to turn it; point at (or tap) a day to read it.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";

const canvas = document.getElementById("heat3d");
const readout = document.getElementById("heat-readout");
const labelBox = document.getElementById("heat-labels");
const study = JSON.parse(document.getElementById("site-data").textContent).heat;
const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const touch = window.matchMedia("(pointer: coarse)").matches;

// The same scale as the Blender stand (see visuals/heat.py).
const X = (highF) => (highF - 90) * 0.72;
const Y = (peakGW) => (peakGW - 50) * 0.27;
const PANE = { 2024: -4.2, 2025: 0, 2026: 4.2 };  // each summer's pane, back to front
const HALF = 10.6;
const TOP = 12.4;
const COLOR = { 2024: "#B8642A", 2025: "#E8963A", 2026: "#FFD27E" };  // copper to gold, brighter each year

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
} catch (error) {
  canvas.hidden = true;
  document.querySelector(".heat-fallback").hidden = false;
  throw error;
}
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.1;

const scene = new THREE.Scene();
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(renderer), 0.04).texture;
const camera = new THREE.PerspectiveCamera(30, 1, 0.5, 300);
const target = new THREE.Vector3(0, 5.4, 0);
const amberLight = new THREE.DirectionalLight(0xf0a53a, 1.6);
amberLight.position.set(8, 6, -14);
scene.add(amberLight);

// ---------- the stand, from Blender ----------
const stand = new THREE.Group();
scene.add(stand);
const glass = new THREE.MeshPhysicalMaterial({
  color: 0xdfe8e4, transparent: true, opacity: 0.07, roughness: 0.06, metalness: 0, clearcoat: 1,
  envMapIntensity: 1.4, depthWrite: false, side: THREE.DoubleSide,
});
const TUNE = {
  "Obsidian base top": { envMapIntensity: 0.35, clearcoat: 0.6 },
  "Brushed silver": { envMapIntensity: 0.55 },
  "Silver rail": { envMapIntensity: 0.7 },
  "Amber inlay": { emissiveIntensity: 1.4 },
};
new GLTFLoader().load("img/3d/heat.glb", (gltf) => {
  gltf.scene.traverse((node) => {
    if (!node.isMesh) return;
    if (node.material.name === "Pane glass") {
      node.material = glass;
      node.renderOrder = 5;
    } else if (TUNE[node.material.name]) {
      Object.assign(node.material, TUNE[node.material.name]);
    }
  });
  stand.add(gltf.scene);
});

// ---------- the days, the gridlines etched in each pane, the fitted lines ----------
const days = study.days.map(([day, year, high, peak]) => {
  const fitted = study.base[year] + study.slope * (high - study.mean);
  return { day, year, high, peak, above: peak - fitted, at: new THREE.Vector3(X(high), Y(peak), PANE[year]) };
});
const bead = new THREE.SphereGeometry(0.19, 20, 14);
for (const year of Object.keys(PANE)) {
  const mine = days.filter((d) => String(d.year) === year);
  const color = new THREE.Color(COLOR[year]);
  const mesh = new THREE.InstancedMesh(bead, new THREE.MeshStandardMaterial({
    color, emissive: color, emissiveIntensity: 0.3, roughness: 0.55, metalness: 0, envMapIntensity: 0.25,
  }), mine.length);
  const place = new THREE.Matrix4();
  mine.forEach((d, i) => mesh.setMatrixAt(i, place.makeTranslation(d.at.x, d.at.y, d.at.z)));
  scene.add(mesh);
}

const etched = [];
for (const z of Object.values(PANE)) {
  for (const gw of [60, 70, 80, 90]) etched.push(-HALF, Y(gw), z + 0.03, HALF, Y(gw), z + 0.03);
  for (const f of [80, 90, 100]) etched.push(X(f), 0.05, z + 0.03, X(f), TOP, z + 0.03);
}
const gridGeometry = new THREE.BufferGeometry();
gridGeometry.setAttribute("position", new THREE.Float32BufferAttribute(etched, 3));
scene.add(new THREE.LineSegments(gridGeometry, new THREE.LineBasicMaterial({
  color: 0xe3e9e6, transparent: true, opacity: 0.1, depthWrite: false })));

const linePos = [];
const lineCol = [];
for (const year of Object.keys(PANE)) {
  const highs = days.filter((d) => String(d.year) === year).map((d) => d.high);
  const [a, b] = [Math.min(...highs) - 0.8, Math.max(...highs) + 0.8];
  const at = (f) => Y(study.base[year] + study.slope * (f - study.mean));
  linePos.push(X(a), at(a), PANE[year] + 0.06, X(b), at(b), PANE[year] + 0.06);
  const c = new THREE.Color(COLOR[year]);
  lineCol.push(c.r, c.g, c.b, c.r, c.g, c.b);
}
const fitGeometry = new LineSegmentsGeometry();
fitGeometry.setPositions(linePos);
fitGeometry.setColors(lineCol);
const haloMaterial = new LineMaterial({ linewidth: 10, vertexColors: true, transparent: true, opacity: 0.2,
  blending: THREE.AdditiveBlending, depthWrite: false });
const coreMaterial = new LineMaterial({ vertexColors: true, linewidth: 2.6 });
const halo = new LineSegments2(fitGeometry, haloMaterial);
halo.renderOrder = 6;
scene.add(halo, new LineSegments2(fitGeometry, coreMaterial));

// The day you point at: a bright bead, with guides down to its temperature and across to its peak.
const marker = new THREE.Mesh(new THREE.SphereGeometry(0.27, 24, 16),
  new THREE.MeshBasicMaterial({ color: 0xffffff }));
const guideGeometry = new LineSegmentsGeometry();
const guideMaterial = new LineMaterial({ color: 0xffffff, linewidth: 1.3, transparent: true, opacity: 0.7,
  dashed: true, dashSize: 0.25, gapSize: 0.18 });
const guides = new LineSegments2(guideGeometry, guideMaterial);
const hover = new THREE.Group();
hover.add(marker, guides);
hover.visible = false;
scene.add(hover);

// ---------- labels: each summer above its pane, the scales along the edges ----------
document.getElementById("heat-legend").innerHTML = Object.keys(PANE)
  .map((year) => `<span><i style="background:${COLOR[year]}"></i>Summer ${year}</span>`).join("");

// Each summer's name sits on the base at the right end of its pane; face-on those spots coincide, so the
// names appear once the stand has turned.
const labels = [];
const ANCHOR = { year: "translate(0, -50%)", temp: "translate(-50%, 0)", gw: "translate(-100%, -50%)" };
function label(text, spot, kind, color) {
  const el = document.createElement("span");
  el.className = `heat-label ${kind}`;
  el.textContent = text;
  if (color) el.style.color = color;
  labelBox.appendChild(el);
  labels.push({ el, spot, kind, anchor: ANCHOR[kind] });
}
for (const [year, z] of Object.entries(PANE)) label(`Summer ${year}`, new THREE.Vector3(HALF + 0.7, 0.1, z), "year", COLOR[year]);
let compact = false;  // on a narrow screen the summers are named by year alone, leaving more room for the stand
function nameSummers() {
  labels.filter((l) => l.kind === "year").forEach((l, i) => {
    const year = Object.keys(PANE)[i];
    l.el.textContent = compact ? year : `Summer ${year}`;
  });
}
for (const f of [80, 90, 100]) label(`${f}°F`, new THREE.Vector3(X(f), -0.25, 6.9), "temp");
for (const gw of [60, 70, 80, 90]) label(`${gw} GW`, new THREE.Vector3(-HALF - 0.3, Y(gw), PANE[2026]), "gw");

// ---------- camera: face-on at first, then turned to separate the summers ----------
const controls = new OrbitControls(camera, canvas);
controls.target.copy(target);
controls.enableZoom = false;
controls.enablePan = false;
controls.enableDamping = true;
controls.rotateSpeed = 0.5;
controls.minAzimuthAngle = -1.05;
controls.maxAzimuthAngle = 1.05;
controls.minPolarAngle = 1.0;
controls.maxPolarAngle = 1.52;
controls.enabled = false;

const FACE = { azimuth: 0, polar: 1.5 };
const REST = { azimuth: 0.68, polar: 1.2 };
function place(radius, polar, azimuth) {
  camera.position.setFromSphericalCoords(radius, polar, azimuth).add(target);
  camera.lookAt(target);
}
function aim({ azimuth, polar }) { place(distanceFor(azimuth, polar), polar, azimuth); }

// The camera stands as close as it can while the whole stand, labels included, stays in the frame. That
// distance depends on the angle and on the shape of the screen, so it's worked out for a range of angles
// whenever the canvas changes size: the closest distance at which every corner of the stand projects inside.
// Points that must stay in the frame: the base, the tops of the panes, and each label's spot with the room
// its text takes on screen, in pixels (right, left, below).
const corners = [];
const keep = (x, y, z, room = [0, 0, 0]) => corners.push({ at: new THREE.Vector3(x, y, z), room });
for (const x of [-11.7, 11.7]) for (const y of [-0.75, 0]) for (const z of [-6.5, 6.5]) keep(x, y, z);
for (const x of [-10.8, 10.8]) for (const z of Object.values(PANE)) keep(x, TOP + 0.2, z);
for (const z of Object.values(PANE)) keep(HALF + 0.7, 0.1, z, "year");                          // "Summer 2026"
for (const gw of [60, 90]) keep(-HALF - 0.3, Y(gw), PANE[2026], [0, 58, 10]);                // "90 GW"
for (const f of [80, 100]) keep(X(f), -0.25, 6.9, [22, 22, 28]);                             // "100°F"
const ANGLES = Array.from({ length: 15 }, (_, i) => -1.05 + i * 0.15);  // around, left to right
const TILTS = [1.0, 1.17, 1.34, 1.52];                                    // from above to level
let distances = ANGLES.map(() => TILTS.map(() => 45));
function fits() {
  camera.updateMatrixWorld();
  const halfW = canvas.clientWidth / 2;
  const halfH = canvas.clientHeight / 2;
  return corners.every(({ at, room }) => {
    const [right, left, below] = room === "year" ? [compact ? 44 : 104, 0, 10] : room;
    projected.copy(at).project(camera);
    return projected.x + right / halfW < 0.97 && projected.x - left / halfW > -0.97 &&
      projected.y - below / halfH > -0.95 && projected.y < 0.93;
  });
}
function closest(azimuth, polar) {
  let near = 12;
  let far = 220;
  for (let i = 0; i < 22; i++) {
    const mid = (near + far) / 2;
    place(mid, polar, azimuth);
    if (fits()) far = mid; else near = mid;
  }
  return far;
}
function between(list, value) {  // the index below value in an evenly spaced or sorted list, and how far along
  const v = Math.min(list[list.length - 1], Math.max(list[0], value));
  let i = 0;
  while (i < list.length - 2 && list[i + 1] < v) i++;
  return [i, (v - list[i]) / (list[i + 1] - list[i])];
}
function distanceFor(azimuth, polar) {
  const [i, s] = between(ANGLES, azimuth);
  const [j, t] = between(TILTS, polar);
  const row = (k) => distances[k][j] + (distances[k][j + 1] - distances[k][j]) * t;
  return row(i) + (row(i + 1) - row(i)) * s;
}
const offset = new THREE.Spherical();
function keepInFrame() {  // after a drag, hold the distance that fits the new angle
  offset.setFromVector3(camera.position.clone().sub(target));
  place(distanceFor(offset.theta, offset.phi), offset.phi, offset.theta);
}
function resize() {
  const { clientWidth: w, clientHeight: h } = canvas;
  renderer.setSize(w, h, false);
  for (const material of [haloMaterial, coreMaterial, guideMaterial]) material.resolution.set(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  compact = w < 560;
  nameSummers();
  distances = ANGLES.map((azimuth) => TILTS.map((polar) => closest(azimuth, polar)));
  aim(turned ? REST : FACE);
  controls.update();
}

// ---------- reading a day ----------
const fmt = new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" });
if (touch) readout.textContent = "Tap a day to read it.";
const defaultText = readout.textContent;
const projected = new THREE.Vector3();
let current = null;

function show(d) {
  if (d === current) return;
  current = d;
  hover.visible = Boolean(d);
  if (!d) { readout.textContent = defaultText; return; }
  marker.position.copy(d.at);
  const z = d.at.z + 0.08;
  guideGeometry.setPositions([d.at.x, d.at.y, z, d.at.x, 0.05, z, d.at.x, d.at.y, z, -HALF, d.at.y, z]);
  guides.computeLineDistances();
  const date = fmt.format(new Date(`${d.day}T12:00:00`));
  const gap = Math.abs(d.above).toFixed(1);
  readout.textContent = `${date}: a ${d.high.toFixed(1)}°F high across Texas, peak ${d.peak.toFixed(1)} GW. ` +
    (gap === "0.0" ? `Right on the ${d.year} line.` :
      `${gap} GW ${d.above > 0 ? "above" : "below"} what the ${d.year} line predicts for that heat.`);
}

// The nearest day on screen within reach of the pointer, so the small beads are easy to hit.
function pick(event) {
  const rect = canvas.getBoundingClientRect();
  const px = event.clientX - rect.left;
  const py = event.clientY - rect.top;
  const reach = event.pointerType === "mouse" ? 16 : 26;
  let best = null;
  let bestScore = reach * reach;
  for (const d of days) {
    projected.copy(d.at).project(camera);
    const dx = ((projected.x + 1) / 2) * rect.width - px;
    const dy = ((1 - projected.y) / 2) * rect.height - py;
    const score = dx * dx + dy * dy + projected.z * 4;  // ties go to the nearer bead
    if (score < bestScore) { best = d; bestScore = score; }
  }
  show(best);
}
canvas.addEventListener("pointermove", (event) => { if (event.pointerType === "mouse") pick(event); });
canvas.addEventListener("pointerdown", pick);
canvas.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") show(null); });

// ---------- the loop: the turn plays once, the first time the stand comes into view ----------
let visible = false;
let turned = still;
let turnStart = null;
let userMoved = false;
controls.addEventListener("start", () => { userMoved = true; });
new IntersectionObserver(([entry]) => {
  visible = entry.isIntersecting;
  if (visible && turnStart === null) turnStart = performance.now();
}, { threshold: 0.4 }).observe(canvas);
new ResizeObserver(resize).observe(canvas);
resize();
if (still) { aim(REST); controls.update(); controls.enabled = !touch; }

const ease = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
const w = { azimuth: 0, polar: 0 };
const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  if (!visible || document.hidden) return;
  if (!turned) {
    const t = turnStart === null ? 0 : Math.min(1, (performance.now() - turnStart - 500) / 2800);
    const k = ease(Math.max(0, t));
    w.azimuth = FACE.azimuth + (REST.azimuth - FACE.azimuth) * k;
    w.polar = FACE.polar + (REST.polar - FACE.polar) * k;
    aim(w);
    if (t >= 1) { turned = true; controls.update(); controls.enabled = !touch; clock.start(); }
  } else {
    if (!still && !userMoved) {
      aim({ azimuth: REST.azimuth + 0.14 * Math.sin(clock.getElapsedTime() * 0.22), polar: REST.polar });
    }
    controls.update();
    keepInFrame();
  }
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  for (const { el, spot, kind, anchor } of labels) {
    projected.copy(spot).project(camera);
    el.style.transform = `translate(${((projected.x + 1) / 2) * width}px, ${((1 - projected.y) / 2) * height}px) ${anchor}`;
    if (kind === "year") el.style.opacity = turned ? 1 : 0;
  }
  labelBox.classList.add("placed");  // until now the labels sat stacked in a corner, hidden
  renderer.render(scene, camera);
});
