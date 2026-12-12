// Replace zero-length vertex tangents so a GLB passes the glTF validator.
//
// Usage (from the project root, like check_glb.mjs):
//   node fix_tangents.mjs IN.glb OUT.glb
//
// A triangle with no UV area has no tangent direction. Blender's exporter (MikkTSpace) and
// `gltf-transform tangents` (also MikkTSpace) both write (0, 0, 0) there, and the validator reports
// ACCESSOR_VECTOR3_NON_UNIT as an error. Seen on Poly Haven's wooden_lantern_01 (Blender export) and
// wine_barrel_01 (after gltf-transform tangents), 2026-12-12. Regenerating does not help, so this
// keeps every valid tangent and gives each zero one a unit vector perpendicular to the vertex normal
// with w = 1. Such vertices only touch zero-UV-area triangles, which show no normal-map texels.
// Non-zero tangents that are merely not unit length are normalised.
// Run it on raw exports, before ktx2_delivery.sh or optimize (it does not decode meshopt).
// Prints the count per primitive. Exit 0 on success, 2 on usage or read error.
import { existsSync, readdirSync, readFileSync, realpathSync } from "node:fs";
import { dirname, join } from "node:path";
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
        if (entry.startsWith(prefix) && existsSync(join(candidate, "package.json"))) return realpathSync(candidate);
      }
    }
    const parent = dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

async function load(name) {
  const dir = findPackageDir(name);
  if (!dir) throw new Error(`${name} not found in node_modules from ${process.cwd()}. Run from the project root.`);
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  let target = pkg.exports?.["."] ?? pkg.exports;
  while (target && typeof target === "object") target = target.import ?? target.default;
  if (typeof target !== "string") target = pkg.module ?? pkg.main;
  return import(pathToFileURL(join(dir, target)).href);
}

function perpendicular(n) {
  // Cross the normal with the world axis it is least aligned with.
  const ax = Math.abs(n[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  const t = [n[1] * ax[2] - n[2] * ax[1], n[2] * ax[0] - n[0] * ax[2], n[0] * ax[1] - n[1] * ax[0]];
  const l = Math.hypot(t[0], t[1], t[2]) || 1;
  return [t[0] / l, t[1] / l, t[2] / l];
}

const [input, output] = process.argv.slice(2);
if (!input || !output) {
  console.error("usage: node fix_tangents.mjs IN.glb OUT.glb");
  process.exit(2);
}

try {
  const { NodeIO } = await load("@gltf-transform/core");
  const { ALL_EXTENSIONS } = await load("@gltf-transform/extensions");
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
  const doc = await io.read(input);
  let total = 0;
  const seen = new Set();
  for (const mesh of doc.getRoot().listMeshes()) {
    mesh.listPrimitives().forEach((prim, pi) => {
      const tan = prim.getAttribute("TANGENT");
      const nor = prim.getAttribute("NORMAL");
      if (!tan || seen.has(tan)) return;
      seen.add(tan);
      let zero = 0;
      let renorm = 0;
      const t = [0, 0, 0, 0];
      const n = [0, 0, 1];
      for (let i = 0; i < tan.getCount(); i++) {
        tan.getElement(i, t);
        const len = Math.hypot(t[0], t[1], t[2]);
        if (len < 1e-6) {
          if (nor) nor.getElement(i, n);
          const p = perpendicular(n);
          tan.setElement(i, [p[0], p[1], p[2], 1]);
          zero += 1;
        } else if (Math.abs(len - 1) > 5e-4) {
          tan.setElement(i, [t[0] / len, t[1] / len, t[2] / len, t[3] < 0 ? -1 : 1]);
          renorm += 1;
        }
      }
      total += zero;
      console.log(`FIX_TANGENTS mesh=${mesh.getName() || "(unnamed)"} primitive=${pi} vertices=${tan.getCount()} zero_replaced=${zero} renormalised=${renorm}`);
    });
  }
  await io.write(output, doc);
  console.log(`FIX_TANGENTS zero_replaced_total=${total} -> ${output}`);
} catch (err) {
  console.error(`fix_tangents: ${err.message}`);
  process.exit(2);
}
