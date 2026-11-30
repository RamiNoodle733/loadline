// Texas in 3D: the real state outline, built in Blender (visuals/texas.py), with a pillar for each city
// Loadline reads weather for, as tall as that city's forecast high. The pillars rise when the map comes
// into view. Drag to turn it; point at (or tap) a city to read its forecast.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const canvas = document.getElementById("texas");
const readout = document.getElementById("texas-readout");
const labelBox = document.getElementById("texas-labels");
const weather = JSON.parse(document.getElementById("site-data").textContent).weather;
const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const touch = window.matchMedia("(pointer: coarse)").matches;
const WEIGHTS = { Dallas: 40, Houston: 36, "San Antonio": 13, Austin: 11 };  // share of the Texas temperature

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
} catch (error) {
  canvas.hidden = true;
  document.querySelector(".texas-fallback").hidden = false;
  throw error;
}
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.15;

const scene = new THREE.Scene();
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(renderer), 0.04).texture;
const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 200);
camera.position.set(6.3, 18.2, 23);
const rim = new THREE.DirectionalLight(0x18a874, 2.2);
rim.position.set(-6, 5, -12);
scene.add(rim);

const map = new THREE.Group();
scene.add(map);

// Emerald for a mild day, amber for a hot one (both brand colors), mixed in display space.
const mild = new THREE.Color("#18A874");
const hot = new THREE.Color("#F0A53A");
function heat(highF) {
  const t = Math.min(1, Math.max(0, (highF - 62) / 36));
  return mild.clone().lerp(hot, t);
}

const pillars = [];
const TUNE = {  // the room light is bright; keep the obsidian dark and the glow colored, not white
  "Obsidian glass top": { envMapIntensity: 0.3, clearcoat: 0.5 },
  "Brushed silver edge": { envMapIntensity: 1.0 },
  "Emerald border": { emissiveIntensity: 1.3 },
  "ERCOT grid arc": { emissiveIntensity: 0.85 },
  "City ring": { emissiveIntensity: 0.5 },
};
new GLTFLoader().load("img/3d/texas.glb", (gltf) => {
  map.add(gltf.scene);
  gltf.scene.traverse((node) => {
    if (node.isMesh && TUNE[node.material.name]) Object.assign(node.material, TUNE[node.material.name]);
  });
  gltf.scene.traverse((node) => {
    const name = node.name.replace(/_/g, " ");
    if (!name.startsWith("City ")) return;
    const city = name.slice(5);
    const values = weather && weather.cities[city];
    if (!values) return;
    const color = heat(values.high_f);
    const height = Math.max(0.6, (values.high_f - 40) * 0.12);
    const geometry = new THREE.CylinderGeometry(0.21, 0.21, 1, 40);
    geometry.translate(0, 0.5, 0);  // grows upward from the map
    const pillar = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
      color, emissive: color, emissiveIntensity: 0.55, roughness: 0.35, metalness: 0.1,
    }));
    const spot = new THREE.Vector3();
    node.getWorldPosition(spot);
    pillar.position.copy(spot);
    pillar.scale.y = still ? height : 0.001;
    pillar.userData = { city, values, height };
    map.add(pillar);
    const label = document.createElement("span");
    label.className = "city-label";
    label.innerHTML = `<b>${city}</b>${values.high_f}°F`;
    labelBox.appendChild(label);
    pillars.push({ pillar, label });
  });
});

const controls = new OrbitControls(camera, canvas);
controls.enableZoom = false;
controls.enablePan = false;
controls.enableDamping = true;
controls.minPolarAngle = 0.35;
controls.maxPolarAngle = 1.2;
controls.autoRotate = !still;
controls.autoRotateSpeed = 0.35;
controls.enabled = !touch;

function resize() {
  const { clientWidth: w, clientHeight: h } = canvas;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas);
resize();

// ---------- reading a city ----------
const ray = new THREE.Raycaster();
const pointer = new THREE.Vector2();
if (touch) readout.textContent = "Tap a city to read its forecast.";
const fallbackText = readout.textContent;
let hovered = null;
function show(entry) {
  if (entry === hovered) return;
  if (hovered) { hovered.pillar.material.emissiveIntensity = 0.55; hovered.label.classList.remove("on"); }
  hovered = entry;
  if (!entry) { readout.textContent = fallbackText; return; }
  entry.pillar.material.emissiveIntensity = 1.2;
  entry.label.classList.add("on");
  const { city, values } = entry.pillar.userData;
  readout.textContent = `${city}: high ${values.high_f}°F, low ${values.low_f}°F, humid air up to a ${values.highest_dew_point_f}°F dew point. ` +
    `${WEIGHTS[city]}% of the Texas temperature the model uses.`;
}
function pick(event) {
  const rect = canvas.getBoundingClientRect();
  pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
  ray.setFromCamera(pointer, camera);
  const hit = ray.intersectObjects(pillars.map((p) => p.pillar), false)[0];
  show(hit ? pillars.find((p) => p.pillar === hit.object) : null);
}
canvas.addEventListener("pointermove", (event) => { if (event.pointerType === "mouse") pick(event); });
canvas.addEventListener("pointerdown", pick);
canvas.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") show(null); });

// ---------- the loop: pillars rise once the map is on screen ----------
let visible = false;
let rising = null;
new IntersectionObserver(([entry]) => {
  visible = entry.isIntersecting;
  if (visible && rising === null) rising = performance.now();
}, { threshold: 0.3 }).observe(canvas);
const top = new THREE.Vector3();
renderer.setAnimationLoop(() => {
  if (!visible || document.hidden) return;
  const grow = rising === null || still ? 1 : Math.min(1, (performance.now() - rising) / 1400);
  const eased = 1 - Math.pow(1 - grow, 3);
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  const placed = [];
  for (const { pillar, label } of pillars) {
    pillar.scale.y = Math.max(0.001, pillar.userData.height * eased);
    top.set(pillar.position.x, pillar.position.y + pillar.scale.y + 0.35, pillar.position.z).project(camera);
    placed.push({ label, x: ((top.x + 1) / 2) * w, y: ((1 - top.y) / 2) * h,
      w: label.offsetWidth, h: label.offsetHeight });
  }
  // Cities close together would stack their labels; push any overlapping label down below the other.
  placed.sort((a, b) => a.y - b.y);
  placed.forEach((p, i) => {
    for (let j = 0; j < i; j++) {
      const q = placed[j];
      if (Math.abs(p.x - q.x) < (p.w + q.w) / 2 + 6 && Math.abs(p.y - q.y) < p.h + 4) p.y = q.y + p.h + 4;
    }
    p.label.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -100%)`;
    p.label.style.opacity = grow > 0.6 ? 1 : 0;
  });
  controls.update();
  renderer.render(scene, camera);
});
