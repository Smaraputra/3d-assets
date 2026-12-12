// Viewer template for the 3d-assets skill. Written for three.js 0.187.0 (r187), the version in
// the host project's package.json. Note: r187 removed PCFSoftShadowMap (deprecated in r186, it now logs a
// warning and falls back to PCFShadowMap), so this file sets PCFShadowMap directly.
//
// Usage: serve the project root and open index.html?model=/path/to/model.glb (see README.md).
// The host project must provide three in node_modules (see the import map in index.html).
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { KTX2Loader } from 'three/addons/loaders/KTX2Loader.js';
import { HDRLoader } from 'three/addons/loaders/HDRLoader.js';


window.__viewerStatus = { loaded: false, triangles: 0, meshes: 0, clips: [], clip: null, time: 0, error: null };

const params = new URLSearchParams(window.location.search);
const modelUrl = params.get('model') || '';
const parsedExposure = parseFloat(params.get('exposure'));
// 1.6 matches the AgX render sheets (scripts/render_sheet.py): sampled shirt and skin
// pixels in the front body view agree within a few units at this value.
const exposure = Number.isFinite(parsedExposure) ? parsedExposure : 1.6;
const requestedClip = params.get('clip');
const rawTime = params.get('t');
const parsedTime = rawTime !== null && rawTime !== '' ? parseFloat(rawTime) : NaN;
// hdri: URL of an equirectangular .hdr used as image-based light instead of the studio rig.
// bg=hdri also shows it as the background. sun: key light intensity while an HDRI is on (default 0,
// so the HDRI alone lights the model; pass the value that matches the HDRI's sun for a scene check).
const hdriUrl = params.get('hdri') || '';
const showHdriBackground = params.get('bg') === 'hdri';
const parsedSun = parseFloat(params.get('sun'));
// lod: force one LOD level (0, 1, 2...) for screenshots. lodScale multiplies the switch distances.
const rawLod = params.get('lod');
const forcedLod = rawLod !== null && rawLod !== '' ? parseInt(rawLod, 10) : null;
const parsedLodScale = parseFloat(params.get('lodScale'));
const lodScale = Number.isFinite(parsedLodScale) ? parsedLodScale : 1;
const scrubTime = Number.isFinite(parsedTime) ? parsedTime : null;

const canvas = document.getElementById('view');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.AgXToneMapping;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMappingExposure = exposure;
renderer.shadowMap.enabled = true;
// three r187 removed PCFSoftShadowMap; PCFShadowMap honours shadow.radius.
renderer.shadowMap.type = THREE.PCFShadowMap;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0xd0d0d0);

const pmremGenerator = new THREE.PMREMGenerator(renderer);
scene.environment = pmremGenerator.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.35;

const camera = new THREE.PerspectiveCamera(35, 1, 0.001, 100);
const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;

const key = new THREE.DirectionalLight(0xffffff, 2.4);
key.name = 'key';
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
key.shadow.radius = 4;
key.shadow.bias = -0.0005;
key.shadow.normalBias = 0.02;

const fill = new THREE.DirectionalLight(0xffffff, 0.6);
fill.name = 'fill';

const rim = new THREE.DirectionalLight(0xfff4e8, 1.6);
rim.name = 'rim';

const lights = { key, fill, rim };
const lightDirections = [
  [key, new THREE.Vector3(0.8, 0.9, 1.0).normalize()],
  [fill, new THREE.Vector3(-1.0, 0.3, 0.9).normalize()],
  [rim, new THREE.Vector3(-0.3, 0.8, -1.0).normalize()],
];

for (const [light] of lightDirections) {
  scene.add(light);
  scene.add(light.target);
}

const ground = new THREE.Mesh(
  new THREE.PlaneGeometry(1, 1),
  new THREE.ShadowMaterial({ opacity: 0.22 })
);
ground.name = 'ground';
ground.rotation.x = -Math.PI / 2;
ground.receiveShadow = true;
scene.add(ground);

// Handle for automated checks: lets a test script move the camera and re-render.
window.__viewer = { scene, camera, controls, renderer, lights, ground };

function resize() {
  const w = window.innerWidth;
  const h = window.innerHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);
resize();

function frameObject(object) {
  const box = new THREE.Box3().setFromObject(object);
  const size = box.getSize(new THREE.Vector3());
  const centre = box.getCenter(new THREE.Vector3());
  const radius = Math.max(size.length() / 2, 1e-6);
  const dist = (radius / Math.sin(THREE.MathUtils.degToRad(camera.fov) / 2)) * 1.1;
  const dir = new THREE.Vector3(0.5, 0.35, 1).normalize();
  camera.position.copy(centre).addScaledVector(dir, dist);
  camera.near = dist / 100;
  camera.far = dist * 100;
  camera.updateProjectionMatrix();
  controls.target.copy(centre);
  controls.update();

  for (const [light, lightDir] of lightDirections) {
    light.position.copy(centre).addScaledVector(lightDir, dist);
    light.target.position.copy(centre);
  }

  const shadowExtent = radius * 1.2;
  key.shadow.camera.left = -shadowExtent;
  key.shadow.camera.right = shadowExtent;
  key.shadow.camera.top = shadowExtent;
  key.shadow.camera.bottom = -shadowExtent;
  key.shadow.camera.near = dist * 0.01;
  key.shadow.camera.far = dist * 3;
  key.shadow.camera.updateProjectionMatrix();

  ground.position.set(centre.x, box.min.y, centre.z);
  ground.scale.set(radius * 6, radius * 6, 1);
}

function countGeometry(object) {
  let meshes = 0;
  let triangles = 0;
  object.traverse((node) => {
    if (!node.isMesh) return;
    // Only LOD0 counts toward the asset's triangles: higher levels replace it, they never add to it.
    for (let p = node; p; p = p.parent) {
      const m = /_LOD(\d+)$/.exec(p.name);
      if (m) {
        if (m[1] !== '0') return;
        break;
      }
    }
    meshes += 1;
    const geo = node.geometry;
    const count = geo.index ? geo.index.count : geo.attributes.position.count;
    const instances = node.isInstancedMesh ? node.count : 1;
    triangles += (count / 3) * instances;
  });
  return { meshes, triangles };
}

function showMessage(text) {
  const el = document.getElementById('message');
  el.textContent = text;
  el.hidden = false;
}

const clock = new THREE.Timer(); // r187 deprecates THREE.Clock (logs a warning)
let mixer = null;
let action = null;

const loader = new GLTFLoader();
loader.setMeshoptDecoder(MeshoptDecoder);
// KHR_texture_basisu (KTX2): the transcoder ships with three in examples/jsm/libs/basis.
const ktx2Loader = new KTX2Loader().setTranscoderPath('/node_modules/three/examples/jsm/libs/basis/').detectSupport(renderer);
loader.setKTX2Loader(ktx2Loader);

// HDRI lighting: resolved before the status reports loaded, so screenshots never catch the studio rig.
const envReady = hdriUrl
  ? new HDRLoader().loadAsync(hdriUrl).then((tex) => {
      tex.mapping = THREE.EquirectangularReflectionMapping;
      scene.environment = pmremGenerator.fromEquirectangular(tex).texture;
      scene.environmentIntensity = 1;
      if (showHdriBackground) scene.background = tex;
      key.intensity = Number.isFinite(parsedSun) ? parsedSun : 0;
      fill.intensity = 0;
      rim.intensity = 0;
      return hdriUrl;
    })
  : Promise.resolve(null);

// LOD: sibling nodes named <base>_LOD0, <base>_LOD1... become one THREE.LOD. Level n switches in at
// n * 6 * radius of LOD0 (times lodScale), so LOD1 starts at about the distance where the object fills
// a sixth of a 35 degree view. Returns [{ base, levels }].
function buildLods(root) {
  const groups = new Map();
  root.traverse((node) => {
    const m = /^(.*)_LOD(\d+)$/.exec(node.name);
    if (!m || !node.parent) return;
    const key = node.parent.uuid + '|' + m[1];
    if (!groups.has(key)) groups.set(key, { base: m[1], parent: node.parent, nodes: [] });
    groups.get(key).nodes.push({ level: parseInt(m[2], 10), node });
  });
  const built = [];
  for (const g of groups.values()) {
    if (g.nodes.length < 2) continue;
    g.nodes.sort((a, b) => a.level - b.level);
    const sphere = new THREE.Box3().setFromObject(g.nodes[0].node).getBoundingSphere(new THREE.Sphere());
    const lod = new THREE.LOD();
    lod.name = g.base + '_LODGROUP';
    g.parent.add(lod);
    for (const { level, node } of g.nodes) {
      g.parent.remove(node);
      if (forcedLod === null) lod.addLevel(node, level * 6 * sphere.radius * lodScale);
      else if (level === forcedLod) lod.addLevel(node, 0);
    }
    built.push({ base: g.base, levels: g.nodes.map((n) => n.level) });
  }
  return built;
}
if (!modelUrl) {
  showMessage('No model. Add ?model=/path/to/model.glb to the URL (path relative to the served root).');
  window.__viewerStatus = { loaded: false, triangles: 0, meshes: 0, clips: [], clip: null, time: 0, error: 'no model parameter' };
} else loader.load(
  modelUrl,
  (gltf) => {
    gltf.scene.traverse((node) => {
      if (!node.isMesh) return;
      node.castShadow = true;
      node.receiveShadow = true;
    });
    // Counted before the LOD groups are built, so a forced ?lod= level still reports the asset's LOD0.
    const { meshes, triangles } = countGeometry(gltf.scene);
    const lods = buildLods(gltf.scene);
    scene.add(gltf.scene);

    const clips = gltf.animations.map((c) => c.name);
    let activeClipName = null;
    if (gltf.animations.length > 0) {
      // Playback is opt-in: without ?clip the model stays in its rest pose for render comparisons.
      const selected = requestedClip
        ? gltf.animations.find((c) => c.name === requestedClip)
        : null;
      if (selected) {
        mixer = new THREE.AnimationMixer(gltf.scene);
        action = mixer.clipAction(selected);
        action.play();
        activeClipName = selected.name;
        if (scrubTime !== null) {
          action.paused = true;
          action.time = scrubTime;
        }
        mixer.update(0);
        gltf.scene.updateMatrixWorld(true);
      }
    }

    frameObject(gltf.scene);
    clock.update();
    envReady.then((hdri) => {
      window.__viewerStatus = {
        loaded: true,
        triangles,
        meshes,
        clips,
        clip: activeClipName,
        time: action ? action.time : 0,
        error: null,
        hdri,
        lods,
        frame: { calls: 0, triangles: 0 },
      };
    }, (err) => {
      const message = 'HDRI failed: ' + (err && err.message ? err.message : String(err));
      window.__viewerStatus = { loaded: false, triangles: 0, meshes: 0, clips: [], clip: null, time: 0, error: message };
      showMessage(message);
    });
  },
  undefined,
  (err) => {
    const message = err && err.message ? err.message : String(err);
    window.__viewerStatus = { loaded: false, triangles: 0, meshes: 0, clips: [], clip: null, time: 0, error: message };
    showMessage(`Failed to load ${modelUrl}: ${message}`);
  }
);

renderer.setAnimationLoop((timestamp) => {
  clock.update(timestamp);
  const delta = clock.getDelta();
  if (mixer && action && !action.paused) {
    mixer.update(delta);
  }
  if (action) {
    window.__viewerStatus.time = action.time;
  }
  controls.update();
  renderer.render(scene, camera);
  // Last frame's draw calls and triangles, shadow passes included (renderer.info resets every frame).
  if (window.__viewerStatus.loaded) {
    window.__viewerStatus.frame = { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles };
  }
});
