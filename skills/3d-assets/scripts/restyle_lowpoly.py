"""
RESTYLE LOWPOLY
Snap the colours of library meshes (Kenney, KayKit, Quaternius, Poly Haven) to one shared palette:
one flat Principled material per palette colour, assigned per face, flat shading. Armatures, skin
weights, shape keys, object names and animation data are never touched.

blender --background --factory-startup --python-exit-code 1 IN.blend --python scripts/restyle_lowpoly.py -- \
  --palette assets/palettes/lowpoly_v1.json --objects A B ... | --collections LOW \
  --save OUT.blend [--keep-textures] [--max-delta 0.08] [--report out.json] [--texture-kind NAME=atlas|mean] [--exclude NAME ...] [--only NAME ...]

Four kinds of source material are handled, decided per material slot and printed:
  emission  Emission, Background or unlit-style mixes (Blender's import of KHR_materials_unlit): the colour.
  atlas     Base colour from an image that is really a palette atlas (Kenney colormap, KayKit): the image
            is sampled at each face's UV centroid, so every face gets its own colour.
  plain     Principled base colour with no image (Quaternius): the colour.
  mean      Real PBR texture (Medieval Village brick, plaster, wood): the texture's mean colour, one per material.
A base colour image is called a real PBR texture (mean colour) when its material also drives Normal, Roughness or
Metallic from images, or when the median UV span of the faces using it exceeds --tiling-span (default 0.25 of the
image, the texture tiles across the faces). Otherwise it is an atlas (colour sampled per face). Measured on 2026-12-11:
a block-noise or unique-colour test cannot tell the painted Medieval Village textures from the Kenney and KayKit atlases,
and the faces of a trim sheet such as Corner_Exterior_Brick have atlas-sized UVs, so the extra maps are the signal.
Override one image with --texture-kind NAME=atlas or NAME=mean (NAME is the image name as printed). Images that
cannot be read fall back to the colour factor found in the node tree and are reported as such.

Colour distance is Euclidean in OKLab (Ottosson). Exit codes: 0 done, 1 error or invariant broken,
2 the largest face distance exceeds --max-delta (the file is still saved and the report written).
"""
import sys
sys.dont_write_bytecode = True
import os, json, argparse, collections, zlib
import numpy as np
import bpy

SHADER_COLOR_INPUT = {"BSDF_PRINCIPLED": "Base Color", "EMISSION": "Color", "BACKGROUND": "Color",
                      "BSDF_DIFFUSE": "Color", "BSDF_TOON": "Color", "BSDF_TRANSLUCENT": "Color"}
SKIP_SHADERS = {"BSDF_TRANSPARENT", "HOLDOUT"}


# COLOUR MATHS (sRGB as 0..1 floats, OKLab by Bjorn Ottosson)

def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])


def linear_to_oklab(rgb):
    rgb = np.asarray(rgb, dtype=np.float64)
    lms = np.cbrt(rgb @ _M1.T)
    return lms @ _M2.T


def srgb_to_oklab(rgb):
    return linear_to_oklab(srgb_to_linear(rgb))


def hex_to_srgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])


def srgb_to_hex(c):
    v = np.clip(np.round(np.asarray(c) * 255.0), 0, 255).astype(int)
    return "#%02x%02x%02x" % tuple(v)


# PALETTE

def load_palette(path):
    with open(path) as f:
        data = json.load(f)
    cols = data["colors"]
    srgb = np.array([hex_to_srgb(c["hex"]) for c in cols])
    return {"name": data.get("name", "palette"), "colors": cols, "srgb": srgb, "lab": srgb_to_oklab(srgb)}


def nearest(pal_lab, lab):
    """Index and OKLab distance of the nearest palette colour for each row of lab."""
    d = np.linalg.norm(lab[:, None, :] - pal_lab[None, :, :], axis=2)
    idx = np.argmin(d, axis=1)
    return idx, d[np.arange(len(lab)), idx]


# NODE TREE READING

def _bfs_upstream(socket_or_node, want):
    """First node whose type is in want, walking links upstream from a socket (or node) breadth first."""
    queue = collections.deque()
    seen = set()

    def push_links(node):
        for inp in node.inputs:
            for lk in inp.links:
                queue.append(lk.from_node)

    if hasattr(socket_or_node, "links"):
        for lk in socket_or_node.links:
            queue.append(lk.from_node)
    else:
        push_links(socket_or_node)
    while queue:
        n = queue.popleft()
        if n.as_pointer() in seen:
            continue
        seen.add(n.as_pointer())
        if n.type in want:
            return n
        push_links(n)
    return None


def _surface_root(mat):
    out = None
    for n in mat.node_tree.nodes:
        if n.type == "OUTPUT_MATERIAL" and n.is_active_output:
            out = n
            break
    if out is None:
        outs = [n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL"]
        out = outs[0] if outs else None
    return out


def _find_shader(mat):
    out = _surface_root(mat)
    if out is None:
        return None
    queue = collections.deque([lk.from_node for lk in out.inputs["Surface"].links])
    seen = set()
    while queue:
        n = queue.popleft()
        if n.as_pointer() in seen:
            continue
        seen.add(n.as_pointer())
        if n.type in SHADER_COLOR_INPUT:
            return n
        for inp in n.inputs:
            if inp.type == "SHADER":
                for lk in inp.links:
                    if lk.from_node.type not in SKIP_SHADERS:
                        queue.append(lk.from_node)
    return None


def _constant_color(sock):
    return np.array(sock.default_value[:3], dtype=np.float64)    # linear


def read_material(mat):
    """Describe how a material gets its colour: {'kind','linear'|'image', 'uv', 'mapping', 'notes'}."""
    info = {"material": mat.name if mat else None, "notes": []}
    if mat is None:
        info.update(kind="plain", linear=np.array([0.8, 0.8, 0.8]))
        info["notes"].append("empty slot, treated as grey 0.8")
        return info
    if not mat.use_nodes or mat.node_tree is None:
        info.update(kind="plain", linear=np.array(mat.diffuse_color[:3], dtype=np.float64))
        info["notes"].append("no node tree, used the viewport colour")
        return info
    sh = _find_shader(mat)
    if sh is None:
        info.update(kind="plain", linear=np.array(mat.diffuse_color[:3], dtype=np.float64))
        info["notes"].append("no colour shader found, used the viewport colour")
        return info
    sock = sh.inputs[SHADER_COLOR_INPUT[sh.type]]
    info["shader"] = sh.type
    if sock.links:
        tex = _bfs_upstream(sock, {"TEX_IMAGE"})
        if tex is not None:
            info["image_node"] = tex
            info["image"] = tex.image
            mapping = _bfs_upstream(tex.inputs["Vector"], {"MAPPING"}) if tex.inputs["Vector"].links else None
            info["mapping"] = mapping
            uvn = _bfs_upstream(tex.inputs["Vector"], {"UVMAP"}) if tex.inputs["Vector"].links else None
            info["uv_name"] = uvn.uv_map if uvn is not None and uvn.uv_map else None
            info["kind"] = "image"
            info["image_name"] = tex.image.name if tex.image else None
            info["pbr_maps"] = [nm for nm in ("Normal", "Roughness", "Metallic")
                                if nm in sh.inputs and sh.inputs[nm].links and _bfs_upstream(sh.inputs[nm], {"TEX_IMAGE"}) is not None]
            tint = _bfs_upstream(sock, {"MIX", "MIX_RGB"})
            if tint is not None:
                info["notes"].append("a mix/multiply node sits after the image, its factor is ignored")
            return info
        # linked to something that is not an image: look for a constant colour upstream, else the socket default
        info["notes"].append("colour input is linked to a non-image node, used the socket default")
    info.update(kind="emission" if sh.type in {"EMISSION", "BACKGROUND"} else "plain", linear=_constant_color(sock))
    return info


# IMAGES

class ImageData:
    def __init__(self, img):
        self.img = img
        self.w, self.h = int(img.size[0]), int(img.size[1])
        self.ok = self.w > 0 and self.h > 0 and bool(getattr(img, "has_data", True))
        self.px = None
        self.mean_linear = None
        if not self.ok:
            return
        a = np.empty(self.w * self.h * img.channels, dtype=np.float32)
        img.pixels.foreach_get(a)
        a = a.reshape(self.h, self.w, img.channels)
        if img.channels < 3:
            a = np.repeat(a[..., :1], 3, axis=2)
        a = a[..., :3].astype(np.float64)
        # 8-bit images give the stored sRGB values; float images give scene-linear values
        self.srgb = linear_to_srgb(a) if img.is_float else a
        self.px = self.srgb

    def mean_srgb(self):
        if self.mean_linear is None:
            self.mean_linear = srgb_to_linear(self.px).reshape(-1, 3).mean(axis=0)
        return linear_to_srgb(self.mean_linear)

    def sample(self, uv, mapping=None):
        """sRGB colour at each uv row (repeat wrapping, nearest texel, V up as in Blender)."""
        u = uv[:, 0].copy()
        v = uv[:, 1].copy()
        if mapping is not None:
            loc = np.array(mapping.inputs["Location"].default_value, dtype=np.float64)
            sc = np.array(mapping.inputs["Scale"].default_value, dtype=np.float64)
            u = u * sc[0] + loc[0]
            v = v * sc[1] + loc[1]
        x = np.floor((u % 1.0) * self.w).astype(int) % self.w
        y = np.floor((v % 1.0) * self.h).astype(int) % self.h
        return self.px[y, x]


# FACE COLOURS

def face_uv_centroids(me, uv_name):
    layer = me.uv_layers.get(uv_name) if uv_name else None
    if layer is None:
        layer = me.uv_layers.active
    if layer is None:
        return None
    n_loops = len(me.loops)
    uv = np.empty(n_loops * 2, dtype=np.float64)
    layer.uv.foreach_get("vector", uv)
    uv = uv.reshape(-1, 2)
    start = np.empty(len(me.polygons), dtype=np.int64)
    total = np.empty(len(me.polygons), dtype=np.int64)
    me.polygons.foreach_get("loop_start", start)
    me.polygons.foreach_get("loop_total", total)
    sums = np.add.reduceat(uv, start, axis=0) if len(start) else np.zeros((0, 2))
    return sums / total[:, None]


def face_uv_spans(me, uv_name):
    """Largest UV extent of each face, in image fractions."""
    layer = me.uv_layers.get(uv_name) if uv_name else None
    if layer is None:
        layer = me.uv_layers.active
    uv = np.empty(len(me.loops) * 2, dtype=np.float64)
    layer.uv.foreach_get("vector", uv)
    uv = uv.reshape(-1, 2)
    start = np.empty(len(me.polygons), dtype=np.int64)
    me.polygons.foreach_get("loop_start", start)
    lo = np.minimum.reduceat(uv, start, axis=0)
    hi = np.maximum.reduceat(uv, start, axis=0)
    return (hi - lo).max(axis=1)


def face_colours(me, mat_infos, images, kind_override, tiling_span, log):
    """sRGB colour per face and a source label per face (the material name)."""
    nf = len(me.polygons)
    mi = np.empty(nf, dtype=np.int64)
    me.polygons.foreach_get("material_index", mi)
    out = np.zeros((nf, 3))
    label = np.empty(nf, dtype=object)
    for slot, info in enumerate(mat_infos):
        sel = np.nonzero(mi == slot)[0] if slot < len(mat_infos) else np.array([], int)
        if len(sel) == 0:
            continue
        if info["kind"] != "image":
            out[sel] = linear_to_srgb(info["linear"])
            label[sel] = "%s [%s]" % (info["material"], info["kind"])
            continue
        img = info["image"]
        data = images.get(img.name) if img is not None else None
        if data is None and img is not None:
            data = images[img.name] = ImageData(img)
        if data is None or not data.ok:
            out[sel] = [0.5, 0.5, 0.5]
            label[sel] = "%s [unreadable image, grey]" % info["material"]
            log("WARN material %s: image %s has no pixel data, used grey" % (info["material"], img.name if img else None))
            continue
        kind = kind_override.get(img.name)
        cent = face_uv_centroids(me, info.get("uv_name"))
        span = float(np.median(face_uv_spans(me, info.get("uv_name"))[sel])) if cent is not None else 0.0
        reason = "override"
        if kind is None:
            if info.get("pbr_maps"):
                kind, reason = "mean", "also drives " + "+".join(info["pbr_maps"])
            elif span > tiling_span:
                kind, reason = "mean", "median UV span %.3f > %.2f, tiling" % (span, tiling_span)
            else:
                kind, reason = "atlas", "base colour only, median UV span %.3f" % span
        log("image %s %dx%d -> %s (%s)" % (img.name, data.w, data.h, kind, reason))
        info["image_kind"] = kind
        info["image_kind_reason"] = reason
        if kind == "mean":
            out[sel] = data.mean_srgb()
            label[sel] = "%s [mean of %s]" % (info["material"], img.name)
        else:
            if cent is None:
                out[sel] = data.mean_srgb()
                label[sel] = "%s [atlas without UVs, mean]" % info["material"]
                log("WARN mesh %s has no UV layer for atlas %s, used its mean colour" % (me.name, img.name))
                continue
            mp = info.get("mapping")
            if mp is not None:
                rot = np.array(mp.inputs["Rotation"].default_value)
                if np.abs(rot).max() > 1e-6:
                    log("WARN mapping node on %s has a rotation, ignored" % img.name)
            out[sel] = data.sample(cent[sel], mp)
            label[sel] = "%s [atlas %s]" % (info["material"], img.name)
    return out, label


# INVARIANTS

def fingerprint(objs_all):
    arms = [o for o in objs_all if o.type == "ARMATURE"]
    meshes = [o for o in objs_all if o.type == "MESH"]
    h = 0
    for o in meshes:
        me = o.data
        for v in me.vertices:
            for g in v.groups:
                h = (h * 1000003 + int(g.group) * 7919 + int(round(g.weight * 1e6))) & 0xFFFFFFFFFFFF
    fp = {
        "objects": len(objs_all),
        "object_names_crc": zlib.crc32("|".join(sorted(o.name for o in objs_all)).encode()),
        "armatures": len(arms),
        "bones": sum(len(a.data.bones) for a in arms),
        "vertex_groups": sum(len(o.vertex_groups) for o in meshes),
        "weight_hash": h,
        "shape_keys": sum(len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0 for o in meshes),
        "vertices": sum(len(o.data.vertices) for o in meshes),
        "triangles": sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes),
        "actions": len(bpy.data.actions),
        "fcurves": sum(len(list(_fcurves(a))) for a in bpy.data.actions),
        "armature_modifiers": sum(1 for o in meshes for m in o.modifiers if m.type == "ARMATURE"),
    }
    return fp


def _fcurves(action):
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    out = []
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for cb in strip.channelbags:
                out += list(cb.fcurves)
    return out


# MAIN

def parse(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--palette", required=True)
    p.add_argument("--objects", nargs="*", default=[])
    p.add_argument("--collections", default="", help="comma list of collection names (recursive)")
    p.add_argument("--save", required=True)
    p.add_argument("--keep-textures", action="store_true", help="keep the old materials and images (fake user)")
    p.add_argument("--max-delta", type=float, default=0.08, help="largest allowed OKLab distance, exit 2 above it")
    p.add_argument("--report", default=None)
    p.add_argument("--tiling-span", type=float, default=0.25, help="median face UV span above which an image counts as a tiling texture")
    p.add_argument("--texture-kind", nargs="*", default=[], metavar="NAME=atlas|mean")
    p.add_argument("--only", nargs="*", default=[], metavar="COLOUR", help="restrict the nearest-colour search to these palette colour names (for example the greys for a rock)")
    p.add_argument("--exclude", nargs="*", default=[], metavar="COLOUR", help="palette colour names never chosen as a nearest colour (for example steel on a rock: the palette steel is metallic 0.4)")
    return p.parse_args(argv)


def main(a):
    def log(s):
        print("RESTYLE", s)

    pal = load_palette(a.palette)
    if a.only:
        missing = [nm for nm in a.only if nm not in [c["name"] for c in pal["colors"]]]
        if missing:
            raise SystemExit("FAIL --only: no palette colour named %s" % ", ".join(missing))
        pal["lab"] = pal["lab"].copy()
        for i, c in enumerate(pal["colors"]):
            if c["name"] not in a.only:
                pal["lab"][i] = 1.0e3
    for nm in a.exclude:
        hit = [i for i, c in enumerate(pal["colors"]) if c["name"] == nm]
        if not hit:
            raise SystemExit("FAIL --exclude: no palette colour named %s" % nm)
        pal["lab"] = pal["lab"].copy()
        pal["lab"][hit[0]] = 1.0e3
    names = [c["name"] for c in pal["colors"]]
    if len(set(names)) != len(names):
        raise SystemExit("FAIL palette has duplicate colour names")
    kind_override = {}
    for kv in a.texture_kind:
        k, v = kv.rsplit("=", 1)
        if v not in ("atlas", "mean"):
            raise SystemExit("FAIL --texture-kind value must be atlas or mean: " + kv)
        kind_override[k] = v

    targets = []
    for n in a.objects:
        ob = bpy.data.objects.get(n)
        if ob is None:
            raise SystemExit("FAIL object not found: " + n)
        targets.append(ob)
    for cn in [c for c in a.collections.split(",") if c]:
        col = bpy.data.collections.get(cn)
        if col is None:
            raise SystemExit("FAIL collection not found: " + cn)
        targets += list(col.all_objects)
    seen, uniq = set(), []
    for ob in targets:
        if ob.type == "MESH" and ob.name not in seen:
            seen.add(ob.name)
            uniq.append(ob)
    if not uniq:
        raise SystemExit("FAIL no mesh objects selected (give --objects or --collections)")

    before = fingerprint(list(bpy.data.objects))

    # palette materials
    lp = {}
    for i, c in enumerate(pal["colors"]):
        m = bpy.data.materials.get("lp_" + c["name"])
        if m is None:
            m = bpy.data.materials.new("lp_" + c["name"])
        m.use_nodes = True
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            bsdf = m.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
        lin = srgb_to_linear(pal["srgb"][i])
        bsdf.inputs["Base Color"].default_value = (lin[0], lin[1], lin[2], 1.0)
        bsdf.inputs["Metallic"].default_value = float(c.get("metallic", 0))
        bsdf.inputs["Roughness"].default_value = float(c.get("roughness", 0.8))
        m.diffuse_color = (lin[0], lin[1], lin[2], 1.0)
        lp[i] = m

    images = {}
    groups = collections.OrderedDict()          # (source label, palette idx) -> stats
    worst = (0.0, None)
    mats_seen = {}
    done_meshes = {}
    old_mats, old_imgs = set(), set()
    per_object = []

    for ob in uniq:
        me = ob.data
        if me.name in done_meshes:
            per_object.append({"object": ob.name, "mesh": me.name, "shared_with": done_meshes[me.name]})
            continue
        done_meshes[me.name] = ob.name
        slots = [s.material for s in ob.material_slots]
        if not slots:
            slots = [None]
            log("WARN %s has no material slots, every face gets the default colour" % ob.name)
        infos = []
        for m in slots:
            key = m.name if m else None
            if key not in mats_seen:
                mats_seen[key] = read_material(m)
            infos.append(mats_seen[key])
            if m:
                old_mats.add(m)
            if mats_seen[key].get("image") is not None:
                old_imgs.add(mats_seen[key]["image"].name)
        nf = len(me.polygons)
        if nf == 0:
            continue
        fc, label = face_colours(me, infos, images, kind_override, a.tiling_span, log)
        lab = srgb_to_oklab(fc)
        idx, dist = nearest(pal["lab"], lab)

        for pi in np.unique(idx):
            sel = np.nonzero(idx == pi)[0]
            for lbl in np.unique(label[sel]):
                s2 = sel[label[sel] == lbl]
                k = (lbl, int(pi))
                g = groups.setdefault(k, {"faces": 0, "src_sum": np.zeros(3), "dist_sum": 0.0, "dist_max": 0.0, "src_worst": None})
                g["faces"] += len(s2)
                g["src_sum"] += fc[s2].sum(axis=0)
                g["dist_sum"] += float(dist[s2].sum())
                j = int(np.argmax(dist[s2]))
                if float(dist[s2][j]) >= g["dist_max"]:
                    g["dist_max"] = float(dist[s2][j])
                    g["src_worst"] = fc[s2][j].copy()
        j = int(np.argmax(dist))
        if float(dist[j]) > worst[0]:
            worst = (float(dist[j]), (ob.name, srgb_to_hex(fc[j]), pal["colors"][int(idx[j])]["name"]))

        used = sorted(int(i) for i in np.unique(idx))
        slot_of = {pi: s for s, pi in enumerate(used)}
        new_mi = np.array([slot_of[int(i)] for i in idx], dtype=np.int32)
        me.materials.clear()
        for pi in used:
            me.materials.append(lp[pi])
        me.polygons.foreach_set("material_index", new_mi)
        for s in ob.material_slots:
            if s.link != "DATA":
                s.link = "DATA"
        me.shade_flat()
        if me.has_custom_normals:
            with bpy.context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
                bpy.ops.mesh.customdata_custom_splitnormals_clear()
        me.update()
        per_object.append({"object": ob.name, "mesh": me.name, "faces": nf, "palette_used": [names[i] for i in used],
                           "largest_distance": round(float(dist.max()), 5)})

    # remove old materials and images
    removed_mats, removed_imgs = [], []
    for m in old_mats:
        if m.name.startswith("lp_"):
            continue
        if a.keep_textures:
            m.use_fake_user = True
        elif m.users == 0:
            removed_mats.append(m.name)
            bpy.data.materials.remove(m)
    for iname in old_imgs:
        if a.keep_textures and iname in bpy.data.images:
            bpy.data.images[iname].use_fake_user = True
    if not a.keep_textures:
        for img in list(bpy.data.images):
            if img.users == 0 and not img.use_fake_user and img.name not in {"Render Result", "Viewer Node"}:
                removed_imgs.append(img.name)
                bpy.data.images.remove(img)

    after = fingerprint(list(bpy.data.objects))
    inv_ok = all(before[k] == after[k] for k in before)

    # mapping table
    rows = []
    for (lbl, pi), g in groups.items():
        rows.append({"source": lbl, "source_mean": srgb_to_hex(g["src_sum"] / g["faces"]),
                     "source_worst": srgb_to_hex(g["src_worst"]), "palette": names[pi],
                     "palette_hex": pal["colors"][pi]["hex"], "dist_mean": round(g["dist_sum"] / g["faces"], 5),
                     "dist_max": round(g["dist_max"], 5), "faces": g["faces"]})
    rows.sort(key=lambda r: -r["faces"])
    print("RESTYLE mapping (source label | mean source colour | palette colour | mean / max OKLab distance | faces)")
    for r in rows:
        print("  %-44s %s -> %-18s %s  mean %.4f  max %.4f  %5d" % (r["source"][:44], r["source_mean"], r["palette"],
                                                                 r["palette_hex"], r["dist_mean"], r["dist_max"], r["faces"]))
    largest = worst[0]
    print("RESTYLE largest OKLab distance %.5f (object %s, source %s -> %s), max-delta %.3f"
          % (largest, worst[1][0] if worst[1] else None, worst[1][1] if worst[1] else None,
             worst[1][2] if worst[1] else None, a.max_delta))
    print("RESTYLE invariants before %s" % json.dumps(before))
    print("RESTYLE invariants after  %s" % json.dumps(after))
    print("RESTYLE invariants %s" % ("UNCHANGED" if inv_ok else "CHANGED"))

    report = {
        "palette": pal["name"], "palette_file": os.path.abspath(a.palette), "objects": per_object,
        "materials": [{"name": k, "kind": v["kind"], "shader": v.get("shader"), "notes": v["notes"],
                       "image": v.get("image_name"),
                       "image_kind": v.get("image_kind"), "image_kind_reason": v.get("image_kind_reason")} for k, v in mats_seen.items()],
        "mapping": rows, "largest_distance": round(largest, 5),
        "largest_at": {"object": worst[1][0], "source": worst[1][1], "palette": worst[1][2]} if worst[1] else None,
        "max_delta": a.max_delta, "removed_materials": removed_mats, "removed_images": removed_imgs,
        "keep_textures": a.keep_textures, "invariants_before": before, "invariants_after": after,
        "invariants_unchanged": inv_ok,
    }
    if a.report:
        os.makedirs(os.path.dirname(os.path.abspath(a.report)), exist_ok=True)
        with open(a.report, "w") as f:
            json.dump(report, f, indent=2)
    out = os.path.abspath(a.save)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print("RESTYLE saved", out)
    if not inv_ok:
        print("FAIL invariants changed")
        sys.exit(1)
    if largest > a.max_delta:
        print("FAIL largest distance %.5f exceeds --max-delta %.3f" % (largest, a.max_delta))
        sys.exit(2)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(parse(argv))
