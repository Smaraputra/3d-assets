// Wire ambient occlusion from a packed ARM / ORM texture into glTF's occlusionTexture.
//
// Usage (from the project root, like check_glb.mjs):
//   node arm_occlusion.mjs IN.glb OUT.glb [--force]
//
// Poly Haven's glTF sets ship an "_arm" map (R = ambient occlusion, G = roughness, B = metallic) but wire
// only its G and B as metallicRoughnessTexture, so AO is lost in every engine. glTF reads occlusion from
// the R channel of occlusionTexture, which is exactly the ARM layout, so the fix is to point
// occlusionTexture at the same texture (same UV set, strength 1). Nothing is re-encoded.
// A material is changed only when it has no occlusionTexture and its metallicRoughness texture's name or
// URI contains "arm" or "orm" (case-insensitive). --force changes every material that has a
// metallicRoughness texture: use it only when you know the red channel holds AO.
// Names are not proof: Poly Haven's kite_shield ships "_arm" maps whose red channel is empty (mean 0.007),
// and wiring it turned the shield black. So the red channel is decoded (sharp) and a map whose red mean
// is under --min-ao-mean (default 0.15) is skipped. Real AO channels measured 0.50 to 0.79 on eight assets.
// Run it on the raw export, before ktx2_delivery.sh or optimize (it does not decode meshopt).
// Prints one line per material. Exit 0 on success, 2 on usage or read error.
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

const args = process.argv.slice(2);
const force = args.includes("--force");
let minAoMean = 0.15;
const rest = [];
for (let i = 0; i < args.length; i++) {
  if (args[i] === "--force") continue;
  if (args[i] === "--min-ao-mean") { minAoMean = Number(args[++i]); continue; }
  rest.push(args[i]);
}
const [input, output] = rest;
if (!input || !output) {
  console.error("usage: node arm_occlusion.mjs IN.glb OUT.glb [--force]");
  process.exit(2);
}

try {
  const { NodeIO } = await load("@gltf-transform/core");
  const { ALL_EXTENSIONS } = await load("@gltf-transform/extensions");
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
  const sharp = (await load("sharp")).default;
  const doc = await io.read(input);
  let wired = 0;
  for (const mat of doc.getRoot().listMaterials()) {
    const mr = mat.getMetallicRoughnessTexture();
    const label = `${mat.getName() || "(unnamed)"}`;
    if (mat.getOcclusionTexture()) {
      console.log(`ARM_OCCLUSION ${label}: already has occlusion, unchanged`);
      continue;
    }
    if (!mr) {
      console.log(`ARM_OCCLUSION ${label}: no metallicRoughness texture, unchanged`);
      continue;
    }
    const id = `${mr.getName()} ${mr.getURI()}`.toLowerCase();
    if (!force && !/(^|[^a-z])(arm|orm)([^a-z]|$)/.test(id.replace(/_/g, " "))) {
      console.log(`ARM_OCCLUSION ${label}: texture "${mr.getName()}" is not named arm/orm, unchanged (use --force)`);
      continue;
    }
    const stats = await sharp(Buffer.from(mr.getImage())).stats();
    const redMean = stats.channels[0].mean / 255;
    if (redMean < minAoMean) {
      console.log(`ARM_OCCLUSION ${label}: "${mr.getName()}" red channel mean ${redMean.toFixed(3)} under ${minAoMean}, no AO in it, unchanged`);
      continue;
    }
    const mrInfo = mat.getMetallicRoughnessTextureInfo();
    mat.setOcclusionTexture(mr);
    mat.setOcclusionStrength(1);
    const occInfo = mat.getOcclusionTextureInfo();
    occInfo.setTexCoord(mrInfo.getTexCoord());
    wired += 1;
    console.log(`ARM_OCCLUSION ${label}: occlusion <- "${mr.getName()}" (R channel, mean ${redMean.toFixed(3)}), texCoord ${mrInfo.getTexCoord()}`);
  }
  await io.write(output, doc);
  console.log(`ARM_OCCLUSION wired=${wired} -> ${output}`);
} catch (err) {
  console.error(`arm_occlusion: ${err.message}`);
  process.exit(2);
}
