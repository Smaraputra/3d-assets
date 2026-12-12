#!/usr/bin/env python3
"""
NORMAL ERROR
Measure how far a delivered (compressed) tangent-space normal map has moved from its source PNG, as the
angle between decoded normals per texel. Lossy WebP moved normals about 10 degrees on wood_crate, which no
earlier gate caught. This is that gate.

python3 scripts/normal_error.py --ref textures/Crate_normal.png --glb exports/Crate.opt.glb
python3 scripts/normal_error.py --ref textures/Crate_normal.png --img delivered/Crate_normal.ktx2
python3 scripts/normal_error.py --ref a.png --glb b.glb --material Body --max-mean 2 --max-p99 8 --json out.json

--glb reads every material's normalTexture (or only --material NAME) from the GLB, whatever the image type:
PNG, JPEG, WebP (EXT_texture_webp) or KTX2 (KHR_texture_basisu). KTX2 is decoded with
`ktx extract --transcode rgba8` (KTX-Software 4.4+ on PATH), which is the CPU transcode, close to but not
identical with the GPU block formats an engine picks. Meshopt-compressed GLBs are fine: images are never
meshopt-compressed.
The source is resized to the delivered size (Lanczos) when they differ, so a deliberate resize is not
counted as error. Two numbers per texel:
  xyz  angle between the full decoded RGB vectors, normalised (how three.js reads a normal map)
  xy   angle after rebuilding z from x and y (how Godot reads one: it uses only R and G)
--metric picks which measure gates: both (default), xyz (web), or xy (Godot, and any engine that keeps only
two channels: a BC5/RGTC import stores no blue at all, so its xyz number is meaningless).
Every texel counts, including UV padding, unless --uv-mask GLB is given: then only texels inside the UV
triangles of that GLB's meshes count (TEXCOORD_0 of primitives whose material uses this normal map, or all
primitives with --img), which is what renders. A baked atlas with thousands of islands has many padding and
border texels that never show (treasure_chest, 2026-12-12), and they dominate an unmasked p99. Pass an
un-optimised GLB (no meshopt, no quantization) as the mask source. The masked share is printed.
Exit 1 when the mean or p99 of a gated measure is over its limit, exit 2 on unreadable input.
"""
import sys
sys.dont_write_bytecode = True
import argparse
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile

import numpy as np
from PIL import Image


def parse(argv):
    p = argparse.ArgumentParser(description="Angle error of a delivered normal map against its source.")
    p.add_argument("--ref", required=True, help="source normal map (PNG)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--glb", help="delivered GLB; its normalTexture images are measured")
    src.add_argument("--img", help="delivered image file: png, jpg, webp or ktx2")
    p.add_argument("--material", default="", help="only this material's normalTexture (with --glb)")
    p.add_argument("--max-mean", type=float, default=2.0, help="degrees")
    p.add_argument("--max-p99", type=float, default=8.0, help="degrees")
    p.add_argument("--metric", default="both", choices=["both", "xyz", "xy"], help="which measure gates")
    p.add_argument("--uv-mask", default="", help="un-optimised GLB whose UV triangles limit the measured texels")
    p.add_argument("--json", default="", help="also write the results here")
    return p.parse_args(argv)


# DECODING

def decode_ktx2(data):
    exe = shutil.which("ktx")
    if not exe:
        raise SystemExit("normal_error: KTX2 texture found but `ktx` (KTX-Software 4.4+) is not on PATH")
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in.ktx2")
        out = os.path.join(d, "out.png")
        with open(src, "wb") as f:
            f.write(data)
        r = subprocess.run([exe, "extract", "--transcode", "rgba8", src, out], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(out):
            raise SystemExit("normal_error: ktx extract failed: " + (r.stderr or r.stdout).strip())
        return Image.open(out).convert("RGB").copy()


def decode(data, mime):
    if mime == "image/ktx2" or data[:12] == b"\xabKTX 20\xbb\r\n\x1a\n":
        return decode_ktx2(data)
    return Image.open(io.BytesIO(data)).convert("RGB")


def read_glb(path):
    with open(path, "rb") as f:
        blob = f.read()
    magic, _version, _length = struct.unpack_from("<III", blob, 0)
    if magic != 0x46546C67:
        raise SystemExit("normal_error: not a GLB: " + path)
    off, doc, binary = 12, None, b""
    while off < len(blob):
        clen, ctype = struct.unpack_from("<II", blob, off)
        chunk = blob[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:
            doc = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            binary = chunk
        off += 8 + clen
    if doc is None:
        raise SystemExit("normal_error: GLB has no JSON chunk: " + path)
    return doc, binary


def texture_source(tex):
    ext = tex.get("extensions", {})
    for key in ("KHR_texture_basisu", "EXT_texture_webp", "EXT_texture_avif"):
        if key in ext:
            return ext[key]["source"]
    return tex.get("source")


def glb_normal_images(path, material):
    doc, binary = read_glb(path)
    found = {}
    for mat in doc.get("materials", []):
        name = mat.get("name", "")
        if material and name != material:
            continue
        nt = mat.get("normalTexture")
        if not nt:
            continue
        img_index = texture_source(doc["textures"][nt["index"]])
        if img_index in found:
            found[img_index]["materials"].append(name)
            continue
        img = doc["images"][img_index]
        if "bufferView" not in img:
            raise SystemExit("normal_error: image %d is external (%s), pass it with --img" % (img_index, img.get("uri")))
        bv = doc["bufferViews"][img["bufferView"]]
        start = bv.get("byteOffset", 0)
        data = binary[start: start + bv["byteLength"]]
        found[img_index] = {"materials": [name], "index": img_index, "name": img.get("name", "image%d" % img_index),
                            "mime": img.get("mimeType", ""), "bytes": len(data), "image": decode(data, img.get("mimeType", ""))}
    if not found:
        raise SystemExit("normal_error: no normalTexture found in " + path + (" for material " + material if material else ""))
    return list(found.values())


# UV MASK

COMPONENTS = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def accessor(doc, binary, index):
    acc = doc["accessors"][index]
    if "bufferView" not in acc:
        raise SystemExit("normal_error: sparse or empty accessor in --uv-mask GLB")
    bv = doc["bufferViews"][acc["bufferView"]]
    dtype = np.dtype(COMPONENTS[acc["componentType"]])
    width = WIDTH[acc["type"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 0) or dtype.itemsize * width
    raw = np.frombuffer(binary, dtype=np.uint8, count=stride * (acc["count"] - 1) + dtype.itemsize * width, offset=start)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(acc["count"], dtype.itemsize * width), strides=(stride, 1))
    return np.ascontiguousarray(rows).view(dtype).reshape(acc["count"], width)


def uv_mask(path, size, image_index=None):
    doc, binary = read_glb(path)
    used = doc.get("extensionsUsed", [])
    if "EXT_meshopt_compression" in used or "KHR_mesh_quantization" in used:
        raise SystemExit("normal_error: --uv-mask needs an un-optimised GLB (found meshopt or quantization)")
    w, h = size
    mask = np.zeros((h, w), dtype=bool)
    for mesh in doc.get("meshes", []):
        for prim in mesh["primitives"]:
            if "TEXCOORD_0" not in prim["attributes"]:
                continue
            if image_index is not None:
                mat = doc["materials"][prim["material"]] if "material" in prim else {}
                nt = mat.get("normalTexture")
                if not nt or texture_source(doc["textures"][nt["index"]]) != image_index:
                    continue
            uv = accessor(doc, binary, prim["attributes"]["TEXCOORD_0"]).astype(np.float64)
            idx = accessor(doc, binary, prim["indices"]).ravel() if "indices" in prim else np.arange(len(uv))
            tris = uv[idx.reshape(-1, 3)] * [w, h]
            for a, b, c in tris:
                x0, y0 = np.floor(np.minimum(np.minimum(a, b), c)).astype(int)
                x1, y1 = np.ceil(np.maximum(np.maximum(a, b), c)).astype(int)
                x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
                if x1 <= x0 or y1 <= y0:
                    continue
                d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
                if abs(d) < 1e-12:
                    continue
                xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
                l1 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / d
                l2 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / d
                mask[y0:y1, x0:x1] |= (l1 >= 0) & (l2 >= 0) & (l1 + l2 <= 1)
    return mask   # row 0 is v = 0, the top of the image in glTF


# MEASURE

def to_vectors(img):
    a = np.asarray(img, dtype=np.float64) / 255.0 * 2.0 - 1.0
    return a


def angles_xyz(a, b):
    na = a / np.maximum(np.linalg.norm(a, axis=2, keepdims=True), 1e-9)
    nb = b / np.maximum(np.linalg.norm(b, axis=2, keepdims=True), 1e-9)
    dot = np.clip(np.sum(na * nb, axis=2), -1.0, 1.0)
    return np.degrees(np.arccos(dot))


def rebuild_z(a):
    xy = a[..., :2]
    z = np.sqrt(np.clip(1.0 - np.sum(xy * xy, axis=2), 0.0, 1.0))
    return np.concatenate([xy, z[..., None]], axis=2)


def stats(deg, mask=None):
    flat = deg[mask] if mask is not None else deg.ravel()
    return {"mean": round(float(flat.mean()), 3), "p99": round(float(np.percentile(flat, 99)), 3),
            "max": round(float(flat.max()), 3)}


def measure(ref_img, out_img, mask=None):
    if ref_img.size != out_img.size:
        ref_img = ref_img.resize(out_img.size, Image.LANCZOS)
    a, b = to_vectors(ref_img), to_vectors(out_img)
    r = {"size": list(out_img.size), "xyz": stats(angles_xyz(a, b), mask), "xy": stats(angles_xyz(rebuild_z(a), rebuild_z(b)), mask)}
    r["measured_share"] = round(float(mask.mean()), 4) if mask is not None else 1.0
    return r


def main():
    a = parse(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    try:
        ref = Image.open(a.ref).convert("RGB")
    except OSError as e:
        print("normal_error: cannot read --ref: %s" % e)
        return 2
    if a.glb:
        items = glb_normal_images(a.glb, a.material)
    else:
        try:
            with open(a.img, "rb") as f:
                data = f.read()
        except OSError as e:
            print("normal_error: cannot read --img: %s" % e)
            return 2
        mime = "image/ktx2" if a.img.lower().endswith(".ktx2") else ""
        items = [{"materials": [], "name": os.path.basename(a.img), "mime": mime or "file", "bytes": len(data),
                  "image": decode(data, mime)}]
    results, failed = [], False
    for it in items:
        mask = uv_mask(a.uv_mask, it["image"].size, it.get("index")) if a.uv_mask else None
        r = measure(ref, it["image"], mask)
        r.update({"image": it["name"], "materials": it["materials"], "mime": it["mime"], "bytes": it["bytes"]})
        gated = ("xyz", "xy") if a.metric == "both" else (a.metric,)
        over = [k for k in gated if r[k]["mean"] > a.max_mean or r[k]["p99"] > a.max_p99]
        r["pass"] = not over
        failed = failed or bool(over)
        results.append(r)
        print("NORMAL_ERROR measured_share=%.3f image=%s mime=%s bytes=%d size=%dx%d xyz mean=%.2f p99=%.2f max=%.1f | xy mean=%.2f p99=%.2f max=%.1f -> %s"
              % (r["measured_share"], r["image"], r["mime"], r["bytes"], r["size"][0], r["size"][1], r["xyz"]["mean"], r["xyz"]["p99"],
                 r["xyz"]["max"], r["xy"]["mean"], r["xy"]["p99"], r["xy"]["max"],
                 ("PASS" if r["pass"] else "FAIL (limits mean %.1f, p99 %.1f deg)" % (a.max_mean, a.max_p99)) + " gated=" + a.metric))
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"ref": a.ref, "metric": a.metric, "limits": {"mean": a.max_mean, "p99": a.max_p99}, "results": results}, f, indent=2)
    if len(items) > 1:
        print("NOTE: %d normal maps in the GLB were all compared with the one --ref. Use --material for a per-map check." % len(items))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
