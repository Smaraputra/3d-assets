// Inspect a .glb and check it against budgets and expectations.
//
// Usage:
//   node check_glb.mjs FILE.glb [--max-tris N] [--max-bytes N] [--max-texture PX]
//     [--expect-morphs N] [--expect-joints N] [--expect-animations a,b]
//     [--expect-materials a,b] [--expect-nodes a,b] [--height-range MIN,MAX] [--json OUT]
//   --expect-nodes checks node names exist (pivots, joints, sockets of hinged props).
//
// Run it from the project root: @gltf-transform/core, @gltf-transform/extensions and
// meshoptimizer (optional, needed for EXT_meshopt_compression files) are resolved from the
// current working directory's node_modules, including pnpm's node_modules/.pnpm store.
//
// The bounding box is computed from vertex positions after applying every node's world matrix,
// so KHR_mesh_quantization files (integer positions plus a scaling node or joint matrix) report
// real metres. Skinned meshes are measured in bind pose (joint world matrix times inverse bind
// matrix, weighted per vertex). Morph targets are not applied.
//
// Exit codes: 0 all checks passed, 1 a check failed, 2 usage or read error.
import { existsSync, readdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

function findPackageDir(name) {
  let dir = process.cwd();
  for (;;) {
    const direct = join(dir, "node_modules", name);
    if (existsSync(join(direct, "package.json"))) return realpathSync(direct);
    const store = join(dir, "node_modules", ".pnpm");
    if (existsSync(store)) {
      const prefix = `${name.replace("/", "+")}@`;
      for (const entry of readdirSync(store).sort()) {
        const candidate = join(store, entry, "node_modules", name);
        if (entry.startsWith(prefix) && existsSync(join(candidate, "package.json"))) {
          return realpathSync(candidate);
        }
      }
    }
    const parent = dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

function entryFile(pkgDir, subpath = ".") {
  const pkg = JSON.parse(readFileSync(join(pkgDir, "package.json"), "utf8"));
  let target = pkg.exports?.[subpath] ?? (subpath === "." ? pkg.exports : undefined);
  while (target && typeof target === "object") target = target.import ?? target.default;
  if (typeof target !== "string") target = subpath === "." ? (pkg.module ?? pkg.main) : undefined;
  if (!target) throw new Error(`Cannot find entry ${subpath} in ${pkgDir}`);
  return join(pkgDir, target);
}

async function loadFromCwd(name, subpath = ".", optional = false) {
  const dir = findPackageDir(name);
  if (!dir) {
    if (optional) return null;
    throw new Error(`${name} not found in node_modules from ${process.cwd()}. Run from the project root.`);
  }
  return import(pathToFileURL(entryFile(dir, subpath)).href);
}

function parseArgs(argv) {
  const args = { file: null, json: null };
  const numeric = {
    "--max-tris": "maxTris",
    "--max-bytes": "maxBytes",
    "--max-texture": "maxTexture",
    "--expect-morphs": "expectMorphs",
    "--expect-joints": "expectJoints",
  };
  const lists = { "--expect-animations": "expectAnimations", "--expect-materials": "expectMaterials", "--expect-nodes": "expectNodes" };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a in numeric) {
      const v = Number(argv[++i]);
      if (!Number.isFinite(v) || v < 0) throw new Error(`${a} needs a non-negative number`);
      args[numeric[a]] = v;
    } else if (a in lists) {
      const v = argv[++i];
      if (!v) throw new Error(`${a} needs a comma separated list`);
      args[lists[a]] = v.split(",").map((s) => s.trim()).filter(Boolean);
    } else if (a === "--height-range") {
      const parts = (argv[++i] ?? "").split(",").map(Number);
      if (parts.length !== 2 || parts.some((n) => !Number.isFinite(n)) || parts[0] > parts[1]) {
        throw new Error("--height-range needs MIN,MAX in metres");
      }
      args.heightRange = parts;
    } else if (a === "--json") {
      args.json = argv[++i];
      if (!args.json) throw new Error("--json needs an output path");
    } else if (a.startsWith("--")) {
      throw new Error(`Unknown option ${a}`);
    } else if (args.file === null) {
      args.file = a;
    } else {
      throw new Error(`Unexpected argument ${a}`);
    }
  }
  if (args.file === null) {
    throw new Error("Usage: node check_glb.mjs FILE.glb [--max-tris N] [--max-bytes N] [--max-texture PX] [--expect-morphs N] [--expect-joints N] [--expect-animations a,b] [--expect-materials a,b] [--expect-nodes a,b] [--height-range MIN,MAX] [--json OUT]");
  }
  return args;
}

const fmt = (n, d = 4) => Number(n.toFixed(d));

function triangleCount(prim, TRIANGLES = 4) {
  const mode = prim.getMode();
  const indices = prim.getIndices();
  const position = prim.getAttribute("POSITION");
  const count = indices ? indices.getCount() : (position?.getCount() ?? 0);
  let tris = 0;
  if (mode === TRIANGLES) tris = Math.floor(count / 3);
  else if (mode === 5 || mode === 6) tris = Math.max(0, count - 2);
  return { tris, indexed: Boolean(indices) };
}

// Column-major 4x4 product a * b.
function mulMat4(a, b) {
  const o = new Array(16);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    }
  }
  return o;
}

function expandBounds(min, max, x, y, z) {
  if (x < min[0]) min[0] = x;
  if (y < min[1]) min[1] = y;
  if (z < min[2]) min[2] = z;
  if (x > max[0]) max[0] = x;
  if (y > max[1]) max[1] = y;
  if (z > max[2]) max[2] = z;
}

function gpuInstanceCount(inst) {
  if (!inst) return 1;
  const acc =
    inst.getAttribute("TRANSLATION") ??
    inst.getAttribute("ROTATION") ??
    inst.getAttribute("SCALE");
  return acc ? acc.getCount() : 1;
}

// Column-major 4x4 TRS matrix from translation [x,y,z], quaternion [x,y,z,w], scale [x,y,z].
function trsMat4(t, r, s) {
  let [qx, qy, qz, qw] = r;
  const len = Math.hypot(qx, qy, qz, qw);
  if (len > 0) {
    qx /= len;
    qy /= len;
    qz /= len;
    qw /= len;
  } else {
    qw = 1;
  }
  const x2 = qx + qx;
  const y2 = qy + qy;
  const z2 = qz + qz;
  const xx = qx * x2;
  const xy = qx * y2;
  const xz = qx * z2;
  const yy = qy * y2;
  const yz = qy * z2;
  const zz = qz * z2;
  const wx = qw * x2;
  const wy = qw * y2;
  const wz = qw * z2;
  const [sx, sy, sz] = s;
  return [
    (1 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0,
    (xy - wz) * sy, (1 - (xx + zz)) * sy, (yz + wx) * sy, 0,
    (xz + wy) * sz, (yz - wx) * sz, (1 - (xx + yy)) * sz, 0,
    t[0], t[1], t[2], 1,
  ];
}

function* iterSceneNodes(root) {
  const stack = [];
  for (const scene of root.listScenes()) stack.push(...scene.listChildren());
  while (stack.length) {
    const node = stack.pop();
    stack.push(...node.listChildren());
    yield node;
  }
}

function sceneBounds(root) {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  const v = [0, 0, 0];
  for (const node of iterSceneNodes(root)) {
    const mesh = node.getMesh();
    if (!mesh) continue;
    const m = node.getWorldMatrix();
    const inst = node.getExtension("EXT_mesh_gpu_instancing");
    let instanceMats = [m];
    if (inst) {
      const count = gpuInstanceCount(inst);
      const tAcc = inst.getAttribute("TRANSLATION");
      const rAcc = inst.getAttribute("ROTATION");
      const sAcc = inst.getAttribute("SCALE");
      const t = [0, 0, 0];
      const r = [0, 0, 0, 1];
      const s = [1, 1, 1];
      instanceMats = [];
      for (let i = 0; i < count; i++) {
        if (tAcc) tAcc.getElement(i, t);
        if (rAcc) rAcc.getElement(i, r);
        if (sAcc) sAcc.getElement(i, s);
        instanceMats.push(mulMat4(m, trsMat4(t, r, s)));
      }
    }
    const skin = node.getSkin();
    let jointMats = null;
    if (skin && skin.getInverseBindMatrices()) {
      // Skinned: the node's own transform is ignored by the glTF spec. Each vertex is moved by
      // sum(weight * jointWorld * inverseBind). In bind pose this also undoes any quantization
      // scale that tools such as gltf-transform bake into the joints and inverse bind matrices.
      const ibm = skin.getInverseBindMatrices();
      jointMats = skin.listJoints().map((joint, j) => {
        const inv = ibm.getElement(j, new Array(16));
        return mulMat4(joint.getWorldMatrix(), inv);
      });
    }
    for (const prim of mesh.listPrimitives()) {
      const pos = prim.getAttribute("POSITION");
      if (!pos) continue;
      const sets = [];
      if (jointMats) {
        for (let s = 0; prim.getAttribute(`JOINTS_${s}`) && prim.getAttribute(`WEIGHTS_${s}`); s++) {
          sets.push([prim.getAttribute(`JOINTS_${s}`), prim.getAttribute(`WEIGHTS_${s}`)]);
        }
      }
      const j4 = [0, 0, 0, 0];
      const w4 = [0, 0, 0, 0];
      for (let i = 0, n = pos.getCount(); i < n; i++) {
        pos.getElement(i, v);
        if (sets.length) {
          let x = 0;
          let y = 0;
          let z = 0;
          for (const [joints, weights] of sets) {
            joints.getElement(i, j4);
            weights.getElement(i, w4);
            for (let k = 0; k < 4; k++) {
              const w = w4[k];
              const jm = jointMats[j4[k]];
              if (!w || !jm) continue;
              x += w * (jm[0] * v[0] + jm[4] * v[1] + jm[8] * v[2] + jm[12]);
              y += w * (jm[1] * v[0] + jm[5] * v[1] + jm[9] * v[2] + jm[13]);
              z += w * (jm[2] * v[0] + jm[6] * v[1] + jm[10] * v[2] + jm[14]);
            }
          }
          expandBounds(min, max, x, y, z);
        } else {
          for (const mat of instanceMats) {
            const x = mat[0] * v[0] + mat[4] * v[1] + mat[8] * v[2] + mat[12];
            const y = mat[1] * v[0] + mat[5] * v[1] + mat[9] * v[2] + mat[13];
            const z = mat[2] * v[0] + mat[6] * v[1] + mat[10] * v[2] + mat[14];
            expandBounds(min, max, x, y, z);
          }
        }
      }
    }
  }
  if (!Number.isFinite(min[0])) return null;
  return { min, max, size: max.map((c, i) => c - min[i]) };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const filePath = resolve(args.file);
  if (!existsSync(filePath)) throw new Error(`File not found: ${args.file}`);

  const core = await loadFromCwd("@gltf-transform/core");
  const { NodeIO, ImageUtils, PropertyType } = core;
  const ext = await loadFromCwd("@gltf-transform/extensions");
  const meshopt = await loadFromCwd("meshoptimizer", "./decoder", true);

  const io = new NodeIO().registerExtensions(ext.ALL_EXTENSIONS);
  const dependencies = {};
  if (meshopt?.MeshoptDecoder) {
    await meshopt.MeshoptDecoder.ready;
    dependencies["meshopt.decoder"] = meshopt.MeshoptDecoder;
  }
  io.registerDependencies(dependencies);

  const bytes = readFileSync(filePath).length;
  const doc = await io.read(filePath);
  const root = doc.getRoot();

  // Geometry
  const meshTrisMap = new Map();
  const meshes = root.listMeshes().map((mesh, index) => {
    let indexedTris = 0;
    let nonIndexedTris = 0;
    const prims = mesh.listPrimitives();
    for (const prim of prims) {
      const { tris, indexed } = triangleCount(prim);
      if (indexed) indexedTris += tris;
      else nonIndexedTris += tris;
    }
    meshTrisMap.set(mesh, { total: indexedTris + nonIndexedTris, indexed: indexedTris, nonIndexed: nonIndexedTris });
    const morphCounts = [...new Set(prims.map((p) => p.listTargets().length))];
    const names = mesh.getExtras()?.targetNames ?? [];
    return {
      name: mesh.getName() || `mesh ${index}`,
      primitives: prims.length,
      indexedTris,
      nonIndexedTris,
      morphTargets: Math.max(0, ...morphCounts),
      morphNames: Array.isArray(names) ? names : [],
      materials: [...new Set(prims.map((p) => p.getMaterial()?.getName() || "(none)"))],
    };
  });
  const indexedTris = meshes.reduce((s, m) => s + m.indexedTris, 0);
  const nonIndexedTris = meshes.reduce((s, m) => s + m.nonIndexedTris, 0);
  const uniqueMeshTris = indexedTris + nonIndexedTris;

  let renderedTris = 0;
  let renderedIndexedTris = 0;
  let renderedNonIndexedTris = 0;
  for (const node of iterSceneNodes(root)) {
    const mesh = node.getMesh();
    if (!mesh) continue;
    const counts = meshTrisMap.get(mesh);
    if (!counts) continue;
    const instances = gpuInstanceCount(node.getExtension("EXT_mesh_gpu_instancing"));
    renderedTris += counts.total * instances;
    renderedIndexedTris += counts.indexed * instances;
    renderedNonIndexedTris += counts.nonIndexed * instances;
  }

  const materials = root.listMaterials().map((m) => m.getName() || "(unnamed)");
  const textures = root.listTextures().map((t, i) => {
    const image = t.getImage();
    const mime = t.getMimeType() || "(unknown)";
    let size = null;
    try {
      size = image ? ImageUtils.getSize(image, mime) : null;
    } catch {
      size = null;
    }
    return { name: t.getName() || t.getURI() || `texture ${i}`, mime, width: size?.[0] ?? null, height: size?.[1] ?? null };
  });
  const skins = root.listSkins().map((s, i) => ({ name: s.getName() || `skin ${i}`, joints: s.listJoints().length }));
  const animations = root.listAnimations().map((a, i) => {
    let duration = 0;
    for (const ch of a.listChannels()) {
      const input = ch.getSampler()?.getInput();
      if (!input) continue;
      const n = input.getCount();
      if (n > 0) {
        const t = [0];
        input.getElement(n - 1, t);
        duration = Math.max(duration, t[0]);
      }
    }
    return { name: a.getName() || `animation ${i}`, duration: fmt(duration, 3) };
  });
  const extensionsUsed = root.listExtensionsUsed().map((e) => e.extensionName);
  const extensionsRequired = root.listExtensionsRequired().map((e) => e.extensionName);
  const bounds = sceneBounds(root);

  const report = {
    file: args.file,
    bytes,
    meshes,
    primitives: meshes.reduce((s, m) => s + m.primitives, 0),
    triangles: {
      renderedTris,
      uniqueMeshTris,
      indexed: renderedIndexedTris,
      nonIndexed: renderedNonIndexedTris,
      uniqueIndexed: indexedTris,
      uniqueNonIndexed: nonIndexedTris,
    },
    materials,
    textures,
    skins,
    animations,
    extensionsUsed,
    extensionsRequired,
    bounds: bounds && {
      min: bounds.min.map((n) => fmt(n)),
      max: bounds.max.map((n) => fmt(n)),
      size: bounds.size.map((n) => fmt(n)),
    },
  };

  // Print
  console.log(`file: ${args.file}`);
  console.log(`bytes: ${bytes}`);
  console.log(`meshes: ${meshes.length}, primitives: ${report.primitives}`);
  console.log(`triangles: ${renderedTris} rendered (${uniqueMeshTris} uniqueMeshTris; indexed ${renderedIndexedTris}, non-indexed ${renderedNonIndexedTris})`);
  console.log(`materials (${materials.length}): ${materials.join(", ") || "none"}`);
  console.log(`textures (${textures.length}):`);
  for (const t of textures) console.log(`  ${t.name}: ${t.width ?? "?"}x${t.height ?? "?"} ${t.mime}`);
  console.log(`skins (${skins.length}):`);
  for (const s of skins) console.log(`  ${s.name}: ${s.joints} joints`);
  console.log("morph targets per mesh:");
  for (const m of meshes) {
    if (m.morphTargets === 0) continue;
    const shown = m.morphNames.slice(0, 5).join(", ");
    const more = m.morphNames.length > 5 ? `, ... (+${m.morphNames.length - 5})` : "";
    console.log(`  ${m.name}: ${m.morphTargets}${shown ? ` [${shown}${more}]` : ""}`);
  }
  if (meshes.every((m) => m.morphTargets === 0)) console.log("  none");
  console.log(`animations (${animations.length}): ${animations.map((a) => `${a.name} ${a.duration}s`).join(", ") || "none"}`);
  console.log(`extensions used: ${extensionsUsed.join(", ") || "none"}`);
  console.log(`extensions required: ${extensionsRequired.join(", ") || "none"}`);
  if (bounds) {
    const [sx, sy, sz] = report.bounds.size;
    console.log(`bounding box (m): size ${sx} x ${sy} x ${sz} (X x Y x Z), min [${report.bounds.min.join(", ")}], max [${report.bounds.max.join(", ")}]`);
  } else {
    console.log("bounding box: no geometry in scene");
  }

  // Checks
  const results = [];
  const check = (label, ok, detail) => results.push({ label, ok, detail });
  if (args.maxTris !== undefined) check("max-tris", renderedTris <= args.maxTris, `${renderedTris} rendered triangles (${uniqueMeshTris} uniqueMeshTris), limit ${args.maxTris}`);
  if (args.maxBytes !== undefined) check("max-bytes", bytes <= args.maxBytes, `${bytes} bytes, limit ${args.maxBytes}`);
  if (args.maxTexture !== undefined) {
    const largest = Math.max(0, ...textures.map((t) => Math.max(t.width ?? 0, t.height ?? 0)));
    check("max-texture", largest <= args.maxTexture, `largest texture ${largest}px, limit ${args.maxTexture}px`);
  }
  if (args.expectMorphs !== undefined) {
    const most = Math.max(0, ...meshes.map((m) => m.morphTargets));
    check("expect-morphs", most === args.expectMorphs, `most morph targets on one mesh ${most}, expected ${args.expectMorphs}`);
  }
  if (args.expectJoints !== undefined) {
    const most = Math.max(0, ...skins.map((s) => s.joints));
    check("expect-joints", most === args.expectJoints, `largest skin has ${most} joints, expected ${args.expectJoints}`);
  }
  if (args.expectAnimations) {
    const have = new Set(animations.map((a) => a.name));
    const missing = args.expectAnimations.filter((n) => !have.has(n));
    check("expect-animations", missing.length === 0, missing.length ? `missing ${missing.join(", ")}; have ${[...have].join(", ") || "none"}` : `all present: ${args.expectAnimations.join(", ")}`);
  }
  if (args.expectMaterials) {
    const have = new Set(materials);
    const missing = args.expectMaterials.filter((n) => !have.has(n));
    check("expect-materials", missing.length === 0, missing.length ? `missing ${missing.join(", ")}; have ${[...have].join(", ") || "none"}` : `all present: ${args.expectMaterials.join(", ")}`);
  }
  if (args.expectNodes) {
    const have = new Set(root.listNodes().map((n) => n.getName()));
    const missing = args.expectNodes.filter((n) => !have.has(n));
    check("expect-nodes", missing.length === 0, missing.length ? `missing ${missing.join(", ")}` : `all present: ${args.expectNodes.join(", ")}`);
  }
  if (args.heightRange) {
    const h = bounds ? bounds.size[1] : 0;
    const [lo, hi] = args.heightRange;
    check("height-range", h >= lo && h <= hi, `height (Y extent) ${fmt(h)} m, range ${lo} to ${hi} m`);
  }

  for (const r of results) console.log(`${r.ok ? "PASS" : "FAIL"} ${r.label}: ${r.detail}`);
  report.checks = results;
  if (args.json) writeFileSync(args.json, `${JSON.stringify(report, null, 2)}\n`);
  if (results.some((r) => !r.ok)) process.exit(1);
  if (results.length) console.log("OK");
}

main().catch((error) => {
  console.error(error.message);
  process.exit(2);
});
