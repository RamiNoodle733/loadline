// The Loadline emblem, exported from Blender (brand/logo3d.py --glb): silver bevels, emerald faces,
// chrome edges. Lit by a studio environment so the metal has something to reflect. Drag to turn it.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const canvas = document.getElementById("emblem");
const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
} catch (error) {
  canvas.replaceWith(Object.assign(document.createElement("img"), {
    src: "img/emblem.jpg", alt: "The Loadline emblem", className: "emblem-still",
  }));
  throw error;
}
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(renderer), 0.04).texture;
const camera = new THREE.PerspectiveCamera(26, 1, 0.1, 100);
camera.position.set(0, 0, 9);

const rim = new THREE.DirectionalLight(0x18a874, 3.2);
rim.position.set(-4, 2, -3);
scene.add(rim);
const key = new THREE.DirectionalLight(0xe3e9e6, 1.4);
key.position.set(3, 4, 5);
scene.add(key);

const holder = new THREE.Group();
scene.add(holder);
new GLTFLoader().load("img/3d/emblem.glb", (gltf) => {
  const model = gltf.scene;
  const box = new THREE.Box3().setFromObject(model);
  const size = box.getSize(new THREE.Vector3());
  model.position.sub(box.getCenter(new THREE.Vector3()));
  holder.scale.setScalar(3.6 / Math.max(size.x, size.y));
  holder.add(model);
});

const controls = new OrbitControls(camera, canvas);
controls.enableZoom = false;
controls.enablePan = false;
controls.enableDamping = true;
controls.rotateSpeed = 0.6;

function resize() {
  const { clientWidth: w, clientHeight: h } = canvas;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas);
resize();

let visible = false;
new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(canvas);
let dragging = false;
controls.addEventListener("start", () => { dragging = true; });
controls.addEventListener("end", () => { dragging = false; });
const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  if (!visible || document.hidden) return;
  const t = clock.getElapsedTime();
  if (!still && !dragging) holder.rotation.y = 0.55 * Math.sin(t * 0.5);
  controls.update();
  renderer.render(scene, camera);
});
