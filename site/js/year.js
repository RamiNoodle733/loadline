// The hero: one real year of Texas power demand as 365 slices, one per day, each topped with that
// day's 24-hour load curve. Same design as the Blender render (visuals/landscape.py), drawn live so it
// can be turned and read. Drag to turn it; point at (or tap) a slice to read that day.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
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
scene.fog = new THREE.Fog(BG, 55, 118);
const camera = new THREE.PerspectiveCamera(30, 1, 0.5, 400);
camera.position.set(-31, 19, 78);
const target = new THREE.Vector3(1, 5, 21);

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
  const glow = d === year.record ? silver.clone().multiplyScalar(2.6)
    : emerald.clone().multiplyScalar(first ? 2.0 : 0.85 + 0.55 * (d / days));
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
const lineMaterial = new LineMaterial({ linewidth: 1.4, vertexColors: true, fog: true });
world.add(new LineSegments2(lineGeometry, lineMaterial));

// The day you point at, drawn bright on top.
const pickGeometry = new LineSegmentsGeometry();
const pickMaterial = new LineMaterial({ color: 0xffffff, linewidth: 2.6, fog: false });
const picked = new LineSegments2(pickGeometry, pickMaterial);
picked.visible = false;
picked.renderOrder = 2;
world.add(picked);

world.position.set(0, 0, 0);

// ---------- rendering ----------
const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 1.05, 0.55, 0.04);
composer.addPass(bloom);
composer.addPass(new OutputPass());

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
controls.enabled = !touch;  // on phones the page must still scroll; a tap reads a day instead
controls.update();

function resize() {
  const { clientWidth: w, clientHeight: h } = canvas;
  renderer.setSize(w, h, false);
  composer.setSize(w, h);
  bloom.setSize(w, h);
  lineMaterial.resolution.set(w, h);
  pickMaterial.resolution.set(w, h);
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
if (touch) readout.textContent = "Tap a day to read it.";
const defaultText = readout.textContent;

function show(d) {
  if (d === current) return;
  current = d;
  if (d < 0) {
    picked.visible = false;
    readout.textContent = defaultText;
    return;
  }
  const pts = curves[d];
  const pos = [];
  for (let k = 0; k < SAMPLES - 1; k++) {
    pos.push(pts[k].x, pts[k].y + 0.06, z(d), pts[k + 1].x, pts[k + 1].y + 0.06, z(d));
  }
  pickGeometry.setPositions(pos);
  picked.visible = true;
  const [peak, hour] = year.peak[d];
  readout.textContent = `${year.labels[d]}: peak ${peak.toFixed(1)} GW, ${hour}` +
    (d === year.record ? ". The year's highest." : "");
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

// ---------- the loop: runs only while the hero is on screen ----------
let visible = true;
new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(canvas);
let dragging = false;
controls.addEventListener("start", () => { dragging = true; });
controls.addEventListener("end", () => { dragging = false; });
const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  if (!visible || document.hidden) return;
  const t = clock.getElapsedTime();
  if (!still && !dragging) world.rotation.y = 0.07 * Math.sin(t * 0.12);
  controls.update();
  composer.render();
});
canvas.classList.add("ready");
