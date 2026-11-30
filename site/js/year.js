// The opening: a year of Texas power demand as 365 slices, one per real day, each topped with that day's
// 24-hour load curve, and in front of them the next day as Loadline forecast it. The page opens with the
// year playing through from its first day to its last, then the forecast drawing itself in front.
// Same design as the Blender render (visuals/landscape.py), drawn live so it can be turned and read.
// Drag to turn it; point at a slice to read that day; click (or tap) it to open a card with its 24 hours,
// the day-ahead forecasts for it, and its AI brief if there is one. The forecast's slice links to the
// forecast below.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { fillDayCard } from "./day.js";

const canvas = document.getElementById("year");
const readout = document.getElementById("readout");
const labelBox = document.getElementById("hero-labels");
const year = JSON.parse(document.getElementById("site-data").textContent).year;
const next = year.next || null;  // Loadline's newest forecast, when it's for a day after the year
const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const touch = window.matchMedia("(pointer: coarse)").matches;

const WIDTH = 24;          // hours, left to right
const SPACING = 0.13;      // between days, back to front
const HEIGHT = 0.3;        // per GW above the 30 GW floor
const FLOOR = 30;
const SAMPLES = 72;        // points along each day's smooth curve
const BG = 0x0b0f0e;

function fallback() {
  canvas.hidden = true;
  document.querySelector(".hero-fallback").hidden = false;
  labelBox.hidden = true;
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
// A near plane well clear of the camera keeps the depth test sharp, so the far slices hide each other's
// lines cleanly instead of in speckles.
// Seen from the front right, so the year runs back from the forecast toward the top right, away from the
// headline, and the months read down the near side. A phone looks at it more head-on, so the whole year
// fits across its narrow stage.
const phone = canvas.clientWidth <= 900;
const camera = new THREE.PerspectiveCamera(20, 1, 12, 480);
const rest = phone ? new THREE.Vector3(14, 44, 150) : new THREE.Vector3(42, 41, 152);
const from = phone ? new THREE.Vector3(60, 110, 250) : new THREE.Vector3(118, 96, 236);  // the flight in starts here
camera.position.copy(still ? rest : from);
const target = phone ? new THREE.Vector3(1, 8, 22) : new THREE.Vector3(0, 6, 22);

// ---------- geometry from the data ----------
const days = year.gw.length;
const curve = (values) => {
  const n = values.length;  // 24, or 23 or 25 on the days the clocks change
  const pts = values.map((gw, h) => new THREE.Vector3(-WIDTH / 2 + (h * WIDTH) / (n - 1), Math.max(gw - FLOOR, 0) * HEIGHT, 0));
  return new THREE.CatmullRomCurve3(pts, false, "centripetal").getPoints(SAMPLES - 1);
};
const z = (i) => i * SPACING;
const hourX = (h, n = 24) => -WIDTH / 2 + (h * WIDTH) / (n - 1);
const lift = (gw) => Math.max(gw - FLOOR, 0) * HEIGHT;

// A day's line runs from steel to amber as its peak climbs (amber is the page's color for heavy load). The
// forecast in front is emerald, Loadline's color everywhere on the page.
const STEEL = new THREE.Color("#4f5c58");
const SILVER = new THREE.Color("#b9c4bf");
const AMBER = new THREE.Color("#f0a53a");
const peaks = year.peak.map(([gw]) => gw);
const low = Math.min(...peaks);
const high = Math.max(...peaks);
function warmth(gw) {
  const t = (gw - low) / (high - low);
  return t < 0.5 ? STEEL.clone().lerp(SILVER, t / 0.5) : SILVER.clone().lerp(AMBER, (t - 0.5) / 0.5);
}

// Each line fades in over its first two hours and out over its last, into the obsidian of the slices:
// seen at an angle, the ends of the far days would otherwise show past the near ones as a ragged fringe.
const dark = new THREE.Color(BG);
const fade = (k) => Math.min(1, k / 7, (SAMPLES - 1 - k) / 7);

const slicePos = new Float32Array(days * SAMPLES * 2 * 3);
const sliceDay = new Float32Array(days * SAMPLES * 2);
const index = [];
const linePos = new Float32Array(days * (SAMPLES - 1) * 6);
const lineCol = new Float32Array(days * (SAMPLES - 1) * 6);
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
  const glow = warmth(peaks[d]).multiplyScalar(year.days[d].endsWith("-01") ? 1.35 : 1);
  for (let k = 0; k < SAMPLES - 1; k++) {
    const s = (d * (SAMPLES - 1) + k) * 6;
    linePos.set([pts[k].x, pts[k].y + 0.03, z(d), pts[k + 1].x, pts[k + 1].y + 0.03, z(d)], s);
    const a = dark.clone().lerp(glow, fade(k));
    const b = dark.clone().lerp(glow, fade(k + 1));
    lineCol.set([a.r, a.g, a.b, b.r, b.g, b.b], s);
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
  opacity: 0.12, blending: THREE.AdditiveBlending, depthWrite: false });
const halo = new LineSegments2(lineGeometry, haloMaterial);
halo.renderOrder = 1;
world.add(halo);
const lineMaterial = new LineMaterial({ linewidth: 1.4, vertexColors: true, fog: true });
const core = new LineSegments2(lineGeometry, lineMaterial);
core.renderOrder = 2;
world.add(core);

// The day you point at, drawn bright on top; the day you opened, brighter and thicker.
const pickGeometry = new LineSegmentsGeometry();
const pickMaterial = new LineMaterial({ color: 0xe3e9e6, linewidth: 2.2, fog: false });
const picked = new LineSegments2(pickGeometry, pickMaterial);
picked.visible = false;
picked.renderOrder = 3;
world.add(picked);
const openGeometry = new LineSegmentsGeometry();
const openMaterial = new LineMaterial({ color: 0xffffff, linewidth: 3.6, fog: false });
const openLine = new LineSegments2(openGeometry, openMaterial);
openLine.visible = false;
openLine.renderOrder = 4;
world.add(openLine);

function segments(pts, zz, rise) {
  const pos = [];
  for (let k = 0; k < SAMPLES - 1; k++) pos.push(pts[k].x, pts[k].y + rise, zz, pts[k + 1].x, pts[k + 1].y + rise, zz);
  return pos;
}
const linePositions = (d, rise) => segments(curves[d], z(d), rise);

// ---------- the forecast, in front of the year: an obsidian slice lit emerald from its top edge ----------
const forecast = {};
if (next) {
  const gap = Math.round((Date.parse(next.day) - Date.parse(year.days[days - 1])) / 864e5);
  forecast.z = z(days - 1 + Math.max(gap, 1));
  forecast.pts = curve(next.gw);
  const pos = new Float32Array(SAMPLES * 2 * 3);
  const rise = new Float32Array(SAMPLES * 2);
  const tris = [];
  forecast.pts.forEach((p, k) => {
    pos.set([p.x, 0, forecast.z, p.x, p.y, forecast.z], k * 6);
    rise[k * 2 + 1] = 1;
    if (k < SAMPLES - 1) tris.push(k * 2, k * 2 + 2, k * 2 + 1, k * 2 + 1, k * 2 + 2, k * 2 + 3);
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geometry.setAttribute("rise", new THREE.BufferAttribute(rise, 1));
  geometry.setIndex(tris);
  forecast.reveal = { value: still ? 99 : -99 };  // how far across the slice is drawn, as an x position
  forecast.glow = { value: 1 };
  forecast.slice = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
    uniforms: { reveal: forecast.reveal, glow: forecast.glow,
      base: { value: new THREE.Color(BG) }, light: { value: new THREE.Color("#18a874") } },
    vertexShader: `attribute float rise; varying float vRise; varying float vX;
      void main() { vRise = rise; vX = position.x; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `uniform float reveal; uniform float glow; uniform vec3 base; uniform vec3 light;
      varying float vRise; varying float vX;
      void main() {
        if (vX > reveal) discard;
        gl_FragColor = vec4(mix(base, light, glow * (0.02 + 0.24 * pow(vRise, 3.5))), 1.0);
        #include <colorspace_fragment>
      }`,
    side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  }));
  world.add(forecast.slice);
  const lineGeo = new LineSegmentsGeometry();
  lineGeo.setPositions(segments(forecast.pts, forecast.z, 0.05));
  forecast.lineGeometry = lineGeo;
  forecast.halo = new LineSegments2(lineGeo, new LineMaterial({ color: 0x18a874, linewidth: 16, transparent: true,
    opacity: 0.22, blending: THREE.AdditiveBlending, depthWrite: false, fog: false }));
  forecast.core = new LineSegments2(lineGeo, new LineMaterial({ color: 0x5fe3ad, linewidth: 3.2, fog: false }));
  forecast.halo.renderOrder = 5;
  forecast.core.renderOrder = 6;
  world.add(forecast.halo, forecast.core);
  if (!still) lineGeo.instanceCount = 0;
}

world.position.set(0, 0, 0);

// ---------- labels: the months down the side, the year's highest day, and the forecast's hours and peak ----------
const labels = [];
function label(html, kind, at, anchor) {
  const el = document.createElement("span");
  el.className = `hero-label ${kind}`;
  el.innerHTML = html;
  labelBox.appendChild(el);
  const entry = { el, at, anchor, shown: false };
  labels.push(entry);
  return entry;
}
const MONTH = new Intl.DateTimeFormat("en-US", { month: "short", timeZone: "UTC" });
const months = [];
year.days.forEach((day, d) => {
  if (!day.endsWith("-01")) return;
  const name = MONTH.format(new Date(day)) + (day.slice(5, 7) === "01" ? ` ${day.slice(0, 4)}` : "");
  const entry = label(name, "month", new THREE.Vector3(WIDTH / 2 + 0.6, 0, z(d)), "translate(0, -50%)");
  entry.day = d;
  entry.minor = !["01", "04", "07", "10"].includes(day.slice(5, 7));  // the ones dropped on a phone
  months.push(entry);
});
const recordHour = year.gw[year.record].indexOf(Math.max(...year.gw[year.record]));
const [recordPeak] = year.peak[year.record];
const recordDay = new Date(year.days[year.record]);
const record = label(`<b>${MONTH.format(recordDay)} ${recordDay.getUTCDate()}</b> ${recordPeak.toFixed(1)} GW, the year's highest`,
  "record", new THREE.Vector3(hourX(recordHour), lift(recordPeak) + 0.4, z(year.record)), "translate(-50%, -100%)");
record.day = year.record;

const ahead = [];  // the forecast's own labels, shown once it has drawn
if (next) {
  const n = next.gw.length;
  const peakHour = next.gw.indexOf(Math.max(...next.gw));
  forecast.when = whenLabel(next.day);
  const callout = label(`<b>${forecast.when}</b>, ${next.label}<span>Forecast peak ${next.peak[0].toFixed(1)} GW at ${next.peak[1]}</span>`,
    "next", new THREE.Vector3(hourX(peakHour, n), lift(next.gw[peakHour]) + 0.3, forecast.z), "translate(-50%, -100%)");
  callout.keepInside = true;
  ahead.push(callout);
  if (n === 24) {
    year.axis.forEach((text, h) => {
      if (text) ahead.push(label(text, "hour", new THREE.Vector3(hourX(h), 0, forecast.z), "translate(-50%, 0)"));
    });
  }
}

// "Tomorrow", worked out in Texas time when the page is read, so a page opened days later still says
// what the forecast is for.
function whenLabel(day) {
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Chicago" }).format(new Date());
  const ahead = Math.round((Date.parse(day) - Date.parse(today)) / 864e5);
  return ahead === 1 ? "Tomorrow" : ahead === 0 ? "Today" : ahead > 1 ? "Coming up" : "Latest forecast";
}

const projected = new THREE.Vector3();
function placeLabels() {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  const narrow = w < 700;
  const boxes = [];  // where the record's and the forecast's labels are, so a month never hides under them
  for (const entry of labels) {
    const visible = entry.shown && !(narrow && entry.minor);
    entry.el.classList.toggle("on", visible);
    if (!visible) continue;
    projected.copy(entry.at);
    world.localToWorld(projected);
    projected.project(camera);
    let x = ((projected.x + 1) / 2) * w;
    const y = ((1 - projected.y) / 2) * h;
    if (entry.keepInside) {  // a centered label slides along to stay on screen; its leader stays on the point
      const half = entry.el.offsetWidth / 2;
      const inside = Math.min(Math.max(x, half + 10), w - half - 10);
      entry.el.style.setProperty("--lead", `${(x - inside).toFixed(1)}px`);
      x = inside;
    }
    entry.el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) ${entry.anchor}`;
    entry.x = x;
    entry.y = y;
    if (entry.el.classList.contains("next") || entry === record) {
      const bw = entry.el.offsetWidth;
      const bh = entry.el.offsetHeight + 18;
      boxes.push([x - bw / 2, y - bh, x + bw / 2, y]);
    }
  }
  for (const entry of months) {
    if (!entry.el.classList.contains("on")) continue;
    const mh = entry.el.offsetHeight;
    const mw = entry.el.offsetWidth;
    const hidden = boxes.some(([l, t, r, b]) => entry.x < r && entry.x + mw > l && entry.y + mh / 2 > t && entry.y - mh / 2 < b);
    entry.el.classList.toggle("on", !hidden);
  }
}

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
controls.minAzimuthAngle = -1.0;
controls.maxAzimuthAngle = 1.1;
controls.enabled = false;  // switched on after the opening; on phones never, so the page still scrolls
if (still) { camera.lookAt(target); controls.update(); controls.enabled = !touch; }

const lineMaterials = [haloMaterial, lineMaterial, pickMaterial, openMaterial];
if (next) lineMaterials.push(forecast.halo.material, forecast.core.material);
function resize() {
  const { clientWidth: w, clientHeight: h } = canvas;
  renderer.setSize(w, h, false);
  for (const material of lineMaterials) material.resolution.set(w, h);
  camera.aspect = w / h;
  // On wide screens the year sits right of the headline; on a phone it has a stage of its own above it and
  // fills most of the width, so the lens is set from the width there.
  if (w > 900) {
    // The year's middle sits over the right of the page's column, and the year spans about two thirds of
    // the column, so on a big screen it keeps its place beside the headline instead of growing into it.
    const column = Math.min(1180, w - 48);
    const middle = (w - column) / 2 + 0.78 * column;
    camera.fov = Math.max(20, (2 * Math.atan((0.1473 * h) / (0.64 * column)) * 180) / Math.PI);
    camera.setViewOffset(w, h, w / 2 - middle, 0, w, h);
  } else {
    const across = (19 * Math.PI) / 180;  // the phone's horizontal field of view
    camera.fov = (2 * Math.atan(Math.tan(across / 2) / camera.aspect) * 180) / Math.PI;
    camera.setViewOffset(w, h, 0, h * 0.05, w, h);
  }
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas);
resize();

// ---------- reading a day ----------
const ray = new THREE.Raycaster();
const pointer = new THREE.Vector2();
let current = -1;  // the day pointed at; `days` stands for the forecast
const instructions = touch ? "Tap a day to open it." : "Drag to turn the year. Point at a day to read it, click to open it.";

function show(d) {
  if (d === current) return;
  current = d;
  if (!dragging) canvas.style.cursor = d >= 0 ? "pointer" : "";  // a day can be clicked open
  if (next) forecast.glow.value = d === days ? 1.45 : 1;
  if (d < 0 || d === days) {
    picked.visible = false;
    if (intro >= 1) {
      readout.textContent = d === days
        ? `${forecast.when}, ${next.label}: forecast peak ${next.peak[0].toFixed(1)} GW at ${next.peak[1]}` +
          `${next.peak[1].endsWith(".") ? "" : "."} ${touch ? "Tap" : "Click"} to read it.`
        : instructions;
    }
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
  const targets = next ? [slices, forecast.slice] : [slices];
  const hit = ray.intersectObjects(targets, false)[0];
  if (!hit) show(-1);
  else show(hit.object === slices ? sliceGeometry.attributes.day.getX(hit.face.a) : days);
}
canvas.addEventListener("pointermove", (event) => { if (event.pointerType === "mouse") pick(event); });
canvas.addEventListener("pointerdown", pick);
canvas.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") show(-1); });

// ---------- opening a day: a click (not a drag) shows its 24 hours, the forecasts and its brief ----------
const card = document.getElementById("day-card");
const hero = card.closest(".hero");

function openDay(d) {
  openGeometry.setPositions(linePositions(d, 0.09));
  openLine.visible = true;
  hero.classList.add("day-open");  // on wide screens the card takes the headline's place
  fillDayCard(card, d);
  if (touch) card.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "nearest" });
}

function closeDay() {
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
  if (current === days) {
    document.getElementById("forecast").scrollIntoView({ behavior: still ? "auto" : "smooth" });
  } else if (current >= 0) openDay(current);
  else closeDay();
});

// ---------- the opening: the year plays through, then the forecast draws itself in front ----------
// Timed by the clock, not by frames, so a slow tab still lands on time.
const PLAY = [0.2, 2.9];     // seconds: the days appear, first to last
const FLY = 3.4;             // the camera's flight in
const DRAW = [3.0, 3.9];     // the forecast draws, midnight to midnight
const ease = (x) => 1 - Math.pow(1 - x, 3);
const smooth = (x) => x * x * (3 - 2 * x);
const span = (t, [a, b]) => Math.min(1, Math.max(0, (t - a) / (b - a)));
const SEGMENTS = (SAMPLES - 1) * 6;
const STAMP = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
let intro = still ? 1 : 0;
let shownDays = still ? days : 0;

function reveal(t) {
  const n = Math.round(days * smooth(span(t, PLAY)));
  if (n !== shownDays) {
    shownDays = n;
    sliceGeometry.setDrawRange(0, n * SEGMENTS);
    lineGeometry.instanceCount = n * (SAMPLES - 1);
    if (n > 0 && n < days) readout.textContent = STAMP.format(new Date(year.days[n - 1]));
  }
  for (const entry of months) entry.shown = entry.day < n;
  record.shown = record.day < n;
  if (next) {
    const drawn = smooth(span(t, DRAW));
    forecast.lineGeometry.instanceCount = Math.round(drawn * (SAMPLES - 1));
    forecast.reveal.value = drawn >= 1 ? 99 : -WIDTH / 2 + drawn * WIDTH;
    for (const entry of ahead) entry.shown = drawn >= 1;
  }
}

if (still) {
  reveal(99);
} else {
  readout.setAttribute("aria-live", "off");  // the running date is for the eye; screen readers get the instructions
  reveal(0);
}

// ---------- the loop: runs only while the hero is on screen ----------
let visible = true;
new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(canvas);
let dragging = false;
controls.addEventListener("start", () => { dragging = true; });
controls.addEventListener("end", () => { dragging = false; });
const clock = new THREE.Clock();
const opened = performance.now();
renderer.setAnimationLoop(() => {
  if (!visible || document.hidden) return;
  if (intro < 1) {
    const t = (performance.now() - opened) / 1000;
    reveal(t);
    camera.position.lerpVectors(from, rest, ease(Math.min(1, t / FLY)));
    camera.lookAt(target);
    if (t >= Math.max(FLY, DRAW[1])) {
      intro = 1;
      reveal(99);
      controls.update();
      controls.enabled = !touch;
      readout.textContent = instructions;
      readout.setAttribute("aria-live", "polite");
    }
  } else {
    if (!still && !dragging) world.rotation.y = 0.14 * Math.sin(clock.elapsedTime * 0.09);
    controls.update();
  }
  // The fade into darkness travels with the camera, so the year stays visible during the flight in.
  const distance = camera.position.distanceTo(target);
  scene.fog.near = distance - 6;
  scene.fog.far = distance + 70;
  renderer.render(scene, camera);
  placeLabels();
});
readout.textContent = still ? instructions : readout.textContent;
canvas.classList.add("ready");
