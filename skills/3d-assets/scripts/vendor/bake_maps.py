"""
BAKE MAPS
Bake the texture contract for every LOW mesh with Cycles:
  normal, ao   : HIGH to LOW (selected to active) with a cage extrusion and ray distance
  basecolor, roughness, metallic : from the LOW object's own procedural or painted material
Then optionally pack AO/roughness/metallic into an ORM map (--pack-orm) and rebuild each LOW
material as a plain Principled BSDF wired to the baked images (--rebuild-material), including
glTF Material Output Occlusion wiring for glTF/FBX export.

blender --background --python scripts/bake_maps.py -- \
  --blend CH_Knight/CH_Knight_master.blend --low LOW --high HIGH --res 2048 \
  --maps normal,ao,basecolor,roughness,metallic --out CH_Knight/textures \
  --margin 16 --samples 64 --pack-orm --rebuild-material \
  --save CH_Knight/CH_Knight_baked.blend

Rays and cage:
  --extrusion defaults to None (auto: 0.004 x each LOW object's world bounding-box diagonal,
    rounded to 4 decimals).
  --ray-dist defaults to None (auto: 2 x the extrusion in use; pass 0 for unlimited).
  Extrusion must stay below half the smallest gap or wall thickness; check the printed RAYS line.
  --cage NAME uses a custom cage mesh object for selected-to-active bakes (use_cage=True).

Device:
  --device defaults to CPU. --device GPU tries Cycles METAL, CUDA, OPTIX, HIP, ONEAPI and enables
    all non-CPU devices, falling back to CPU. Measured on an M4 Pro (2026-12-04): a 1K normal bake
    took 11.4 s on CPU and 13.6 s on Metal, and the first Metal bake spent about 4 minutes compiling
    kernels. Use GPU only for large or many-sample bakes.

ORM packing and AO wiring:
  --pack-orm writes <out>/<name>_orm.png (R=AO, G=roughness, B=metallic or 0 if not baked,
    Non-Color) when ao and roughness exist. With --rebuild-material, the ORM image feeds
    glTF Material Output Occlusion (R), Principled Roughness (G) and Principled Metallic (B).
  Without --pack-orm, a baked ao image is still wired through Separate Color (R) into
    glTF Material Output Occlusion.

Matching: with --match-by-name, a LOW object bakes only from HIGH objects whose names start with
its base name (CH_Knight_Body_LOD0 <- CH_Knight_Body*). Otherwise every HIGH object projects
onto every LOW object, which crosses onto neighbours (teeth, garments): use groups for those.
--exclude-sources REGEX leaves matching HIGH objects out of every bake: transparent shells (corneas,
visors, glass) otherwise catch the rays in front of what they cover.
Base colour is baked the same way: Cycles' DIFFUSE colour pass is base colour times (1 - metallic), which
turns every metal black, so the Base Color input is routed through Emission instead.
Metallic has no bake type in Cycles, so it is routed through an Emission shader temporarily, on the
output node Cycles renders (materials with separate EEVEE and Cycles outputs keep the EEVEE one active).
Every bake except AO hides the renderables that take no part in it: Cycles syncs the whole scene for
each bake call, and strand hair or dense props elsewhere can dominate the time. AO keeps the scene so
neighbouring parts still occlude.
Colour spaces: basecolor sRGB, everything else Non-Color. Normal maps are tangent space, OpenGL +Y.
"""
import re
import bpy, sys, os, argparse
import numpy as np
from mathutils import Vector

DATA_MAPS = {"normal", "ao", "roughness", "metallic"}
RENDERABLE = {"MESH", "CURVE", "CURVES", "FONT", "SURFACE", "META"}


# ARGS

def parse(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--blend", required=True)
    p.add_argument("--low", default="LOW")
    p.add_argument("--high", default="HIGH")
    p.add_argument("--only", default="", help="comma list of LOW object names")
    p.add_argument("--res", type=int, default=2048)
    p.add_argument("--maps", default="normal,ao,basecolor,roughness,metallic")
    p.add_argument("--out", required=True)
    p.add_argument("--extrusion", type=float, default=None,
                   help="cage extrusion (default: 0.004 x LOW world bbox diagonal)")
    p.add_argument("--ray-dist", type=float, default=None,
                   help="max ray distance, 0 = unlimited (default: 2 x extrusion)")
    p.add_argument("--cage", default="",
                   help="name of a cage object for selected-to-active bakes")
    p.add_argument("--margin", type=int, default=16)
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--device", default="CPU", choices=["CPU", "GPU"])
    p.add_argument("--match-by-name", action="store_true",
                   help="bake <Name>_<Part>_LOD0 only from HIGH objects named <Name>_<Part>*")
    p.add_argument("--exclude-sources", default="",
                   help="regex: HIGH objects whose names match are never bake sources (corneas, glass)")
    p.add_argument("--surface-from", default="auto", choices=["auto", "high", "low"],
                   help="where base colour, roughness and metallic are sampled (auto = HIGH when present)")
    p.add_argument("--pack-orm", action="store_true",
                   help="pack AO (R), roughness (G) and metallic (B) into <name>_orm.png")
    p.add_argument("--rebuild-material", action="store_true")
    p.add_argument("--all-lods", action="store_true",
                   help="bake every LOD separately with its own maps (default: LOD0 only; LOD1+ reuse the LOD0 material)")
    p.add_argument("--save", default=None, help="save the baked file here (default: do not save)")
    return p.parse_args(argv)


# HELPERS

def objects_in(col_name):
    c = bpy.data.collections.get(col_name)
    return [o for o in c.all_objects if o.type == "MESH"] if c else []


def base_name(name):
    for suf in ("_LOD0", "_LOD1", "_LOD2", "_LOD3"):
        if name.endswith(suf):
            return name[: -len(suf)]
    return name


def new_image(name, res, data):
    img = bpy.data.images.get(name)
    if img:
        bpy.data.images.remove(img)
    img = bpy.data.images.new(name, res, res, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    return img


def ensure_material(ob):
    if not ob.data.materials or all(m is None for m in ob.data.materials):
        m = bpy.data.materials.new(ob.name + "_mat")
        if bpy.app.version < (5, 0, 0) and not m.use_nodes:   # 5.0+ materials always use nodes
            m.use_nodes = True
        if ob.data.materials:
            ob.data.materials[0] = m
        else:
            ob.data.materials.append(m)
    for m in ob.data.materials:
        if m and bpy.app.version < (5, 0, 0) and not m.use_nodes:   # 5.0+ materials always use nodes
            m.use_nodes = True


def set_bake_target(ob, img):
    """Every material on the object gets a selected, active Image Texture node pointing at img."""
    nodes_added = []
    for m in ob.data.materials:
        if not m:
            continue
        nt = m.node_tree
        for n in nt.nodes:
            n.select = False
        node = nt.nodes.new("ShaderNodeTexImage")
        node.name = "_bake_target"
        node.image = img
        node.select = True
        nt.nodes.active = node
        nodes_added.append((nt, node))
    return nodes_added


def clear_bake_targets(nodes_added):
    for nt, node in nodes_added:
        nt.nodes.remove(node)


def select(low, highs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for h in highs:
        h.hide_set(False)
        h.hide_render = False
        h.select_set(True)
    low.hide_set(False)
    low.select_set(True)
    bpy.context.view_layer.objects.active = low


def cycles_output(nt):
    """The output node Cycles renders: a CYCLES-target output wins over an ALL-target one, the active
    one over the others (same rule as Blender; a material with separate EEVEE and Cycles outputs
    usually has the EEVEE one active)."""
    outs = [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"]
    for target in ("CYCLES", "ALL"):
        cand = [n for n in outs if n.target == target]
        if cand:
            return next((n for n in cand if n.is_active_output), cand[0])
    return None


def principled_feeding(out):
    """The Principled BSDF upstream of an output's Surface input (depth-first through mixes and groups
    of nodes), so the metallic comes from the shader that output actually renders."""
    seen, stack = set(), [l.from_node for l in out.inputs["Surface"].links]
    while stack:
        n = stack.pop()
        if n.name in seen:
            continue
        seen.add(n.name)
        if n.type == "BSDF_PRINCIPLED":
            return n
        stack += [l.from_node for i in n.inputs for l in i.links]
    return None


def isolate(scene, keep):
    """Hide every renderable outside `keep` for render. Returns what to unhide afterwards."""
    hidden = []
    for o in scene.objects:
        if o.type in RENDERABLE and o not in keep and not o.hide_render:
            o.hide_render = True
            hidden.append(o)
    return hidden


def metallic_to_emission(ob):
    """Temporarily drive the material output with Emission = metallic. Returns restore data."""
    return input_to_emission(ob, "Metallic")


def input_to_emission(ob, input_name):
    """Temporarily drive the material output with Emission = the Principled input `input_name`
    (its link, or its default value). Returns restore data."""
    restore = []
    for m in ob.data.materials:
        if not m:
            continue
        nt = m.node_tree
        out = cycles_output(nt)
        bsdf = principled_feeding(out) if out else None
        if not out or not bsdf:
            continue
        prev = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].links else None
        em = nt.nodes.new("ShaderNodeEmission")
        em.name = "_bake_metal_emit"
        mi = bsdf.inputs[input_name]
        if mi.links:
            nt.links.new(mi.links[0].from_socket, em.inputs["Color"])
        else:
            v = mi.default_value
            em.inputs["Color"].default_value = tuple(v) if hasattr(v, "__len__") else (v, v, v, 1)
        nt.links.new(em.outputs[0], out.inputs["Surface"])
        restore.append((nt, out, prev, em))
    return restore


def restore_emission(restore):
    for nt, out, prev, em in restore:
        nt.nodes.remove(em)
        if prev is not None:
            nt.links.new(prev, out.inputs["Surface"])


def unlink_normal_inputs(ob):
    """Base colour/roughness bakes should not be affected by the material's own normal map."""
    restore = []
    for m in ob.data.materials:
        if not m:
            continue
        for n in m.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED" and n.inputs["Normal"].links:
                link = n.inputs["Normal"].links[0]
                restore.append((m.node_tree, link.from_socket, n.inputs["Normal"]))
                m.node_tree.links.remove(link)
    return restore


def relink(restore):
    for nt, src, dst in restore:
        nt.links.new(src, dst)


def world_bbox_diagonal(ob):
    """World-space axis-aligned bounding-box diagonal length of an object."""
    dg = bpy.context.evaluated_depsgraph_get()
    eo = ob.evaluated_get(dg)
    pts = [eo.matrix_world @ Vector(c) for c in eo.bound_box]
    if not pts:
        return 0.0
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    return (Vector(hi) - Vector(lo)).length


def configure_device(scene, requested):
    """Configure Cycles compute device, trying GPU backends before falling back to CPU."""
    if requested != "GPU":
        scene.cycles.device = "CPU"
        print("DEVICE CPU")
        return
    addon = bpy.context.preferences.addons.get("cycles")
    prefs = addon.preferences if addon else None
    if prefs is not None:
        for backend in ("METAL", "CUDA", "OPTIX", "HIP", "ONEAPI"):
            try:
                prefs.compute_device_type = backend
            except (TypeError, ValueError, RuntimeError):
                continue
            prefs.get_devices()
            gpus = [d for d in prefs.devices if d.type != "CPU"]
            if gpus:
                for d in prefs.devices:
                    d.use = (d.type != "CPU")
                scene.cycles.device = "GPU"
                print("DEVICE GPU %s (%s)" % (backend, ", ".join(d.name for d in gpus)))
                return
    print("DEVICE fallback CPU (no GPU device)")
    scene.cycles.device = "CPU"
    print("DEVICE CPU")


def read_red_channel(img):
    """Return a 1D float32 view of the red channel from an image's RGBA pixel buffer."""
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    return buf[0::4]


def pack_orm(ao_img, rough_img, metal_img, name, out_dir):
    """Pack AO (R), roughness (G) and metallic (B, 0 if None) into a Non-Color PNG."""
    w, h = ao_img.size
    if rough_img.size[:] != (w, h) or (metal_img is not None and metal_img.size[:] != (w, h)):
        raise RuntimeError("ORM input images must share the same resolution")
    out = np.empty(w * h * 4, dtype=np.float32)
    out[0::4] = read_red_channel(ao_img)
    out[1::4] = read_red_channel(rough_img)
    out[2::4] = read_red_channel(metal_img) if metal_img is not None else 0.0
    out[3::4] = 1.0
    orm = new_image(name, w, True)
    # new_image(..., True) already made it Non-Color. Setting colorspace after foreach_set drops
    # the generated buffer and saves a black image.
    orm.pixels.foreach_set(out)
    path = os.path.abspath(os.path.join(out_dir, orm.name + ".png"))
    orm.filepath_raw = path
    orm.file_format = "PNG"
    orm.save()
    return orm, path


def gltf_material_output_group():
    """Return or create the 'glTF Material Output' shader node group with an Occlusion input."""
    g = bpy.data.node_groups.get("glTF Material Output")
    if g is None:
        g = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    if not any(i.name == "Occlusion" and getattr(i, "in_out", "INPUT") == "INPUT"
               for i in g.interface.items_tree):
        g.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    return g


def add_occlusion_node(nt, sep, location):
    """Add a glTF Material Output group node and wire Separate Color Red into Occlusion."""
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = gltf_material_output_group()
    gn.label = "glTF Material Output"
    gn.location = location
    nt.links.new(sep.outputs["Red"], gn.inputs["Occlusion"])
    return gn


def bake(scene, kind, low, highs, img, a, extrusion, ray_dist, cage=None):
    select(low, highs if highs is not None else [])
    added = set_bake_target(low, img)
    b = scene.render.bake
    use_s2a = highs is not None
    use_cage = use_s2a and (cage is not None)
    b.use_selected_to_active = use_s2a
    b.use_cage = use_cage
    b.cage_object = cage if use_cage else None
    b.cage_extrusion = extrusion
    b.max_ray_distance = ray_dist
    b.margin = a.margin
    b.use_clear = True
    kwargs = dict(type=kind, margin=a.margin, use_clear=True,
                  use_selected_to_active=use_s2a, use_cage=use_cage,
                  cage_object=cage.name if use_cage else "",
                  cage_extrusion=extrusion, max_ray_distance=ray_dist)
    if kind == "NORMAL":
        b.normal_space = "TANGENT"
        kwargs["normal_space"] = "TANGENT"
    if kind == "DIFFUSE":
        b.use_pass_direct = b.use_pass_indirect = False
        b.use_pass_color = True
        kwargs["pass_filter"] = {"COLOR"}
    props = bpy.ops.object.bake.get_rna_type().properties.keys()
    kwargs = {k: v for k, v in kwargs.items() if k in props}
    keep = {low, *(highs or [])} | ({cage} if use_cage else set())
    hidden = [] if kind == "AO" else isolate(scene, keep)
    try:
        bpy.ops.object.bake(**kwargs)
    finally:
        for o in hidden:
            o.hide_render = False
    clear_bake_targets(added)


def rebuild_material(low, images):
    m = bpy.data.materials.new(base_name(low.name) + "_baked")
    if bpy.app.version < (5, 0, 0) and not m.use_nodes:   # 5.0+ materials always use nodes
        m.use_nodes = True
    nt = m.node_tree
    # by type, not UI name (display names are translated in non-English Blender UIs)
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    y = 300
    if "basecolor" in images:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images["basecolor"]
        t.location = (-500, y)
        y -= 300
        nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    if "orm" in images:
        images["orm"].colorspace_settings.name = "Non-Color"
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images["orm"]
        t.location = (-700, y)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.location = (-400, y)
        nt.links.new(t.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
        add_occlusion_node(nt, sep, (-100, y - 150))
        y -= 350
    else:
        for key, sock in (("roughness", "Roughness"), ("metallic", "Metallic")):
            if key in images:
                t = nt.nodes.new("ShaderNodeTexImage")
                t.image = images[key]
                t.location = (-500, y)
                y -= 300
                nt.links.new(t.outputs["Color"], bsdf.inputs[sock])
        if "ao" in images:
            images["ao"].colorspace_settings.name = "Non-Color"
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = images["ao"]
            t.location = (-700, y)
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            sep.location = (-400, y)
            nt.links.new(t.outputs["Color"], sep.inputs["Color"])
            add_occlusion_node(nt, sep, (-100, y))
            y -= 300
    if "normal" in images:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images["normal"]
        t.location = (-700, y)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (-400, y)
        nt.links.new(t.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    low.data.materials.clear()
    low.data.materials.append(m)
    return m


# MAIN

def main(a):
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.blend))
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    configure_device(scene, a.device)
    scene.cycles.samples = a.samples
    scene.render.bake.target = "IMAGE_TEXTURES"
    os.makedirs(a.out, exist_ok=True)

    cage = None
    if a.cage:
        cage = bpy.data.objects.get(a.cage)
        if cage is None:
            raise RuntimeError("cage object not found: " + a.cage)

    lows = objects_in(a.low)
    higher = []
    if not a.all_lods:
        higher = [o for o in lows if re.search(r"_LOD[1-9]$", o.name)]
        lows = [o for o in lows if o not in higher]
    if a.only:
        lows = [o for o in lows if o.name in a.only.split(",")]
    highs_all = objects_in(a.high)
    maps = [m for m in a.maps.split(",") if m]
    if not lows:
        raise RuntimeError("no LOW meshes found in collection " + a.low)

    def walk(lc):
        lc.exclude = False
        for ch in lc.children:
            walk(ch)
    walk(bpy.context.view_layer.layer_collection)

    for low in lows:
        if not low.data.uv_layers:
            print("SKIP no UVs:", low.name)
            continue
        ensure_material(low)
        extrusion = round(0.004 * world_bbox_diagonal(low), 4) if a.extrusion is None else a.extrusion
        ray_dist = round(2.0 * extrusion, 6) if a.ray_dist is None else a.ray_dist
        ray_mode = "auto" if (a.extrusion is None and a.ray_dist is None) else "given"
        print("RAYS %s extrusion=%s ray_dist=%s (%s)" % (low.name, extrusion, ray_dist, ray_mode))

        highs = highs_all
        if a.match_by_name:
            bn = base_name(low.name)
            highs = [h for h in highs_all if h.name.startswith(bn)]
        if a.exclude_sources:
            highs = [h for h in highs if not re.search(a.exclude_sources, h.name)]
        images = {}
        # SURFACE SOURCE: colour, roughness and metallic come from the HIGH materials when they
        # exist (auto), so material breakup authored on HIGH lands in the LOW's single UV set.
        use_high_surface = (a.surface_from == "high") or (a.surface_from == "auto" and bool(highs))
        if a.surface_from == "high" and not highs:
            raise RuntimeError("--surface-from high but no HIGH objects matched " + low.name)
        surface_highs = highs if use_high_surface else None
        surface_objs = highs if use_high_surface else [low]
        for o in surface_objs:
            ensure_material(o)
        print("BAKE", low.name, "geometry from", [h.name for h in highs] if highs else "self",
              "| surface from", "HIGH" if use_high_surface else "LOW")
        prefix = low.name if a.all_lods else base_name(low.name)
        for kind in maps:
            img = new_image("%s_%s" % (prefix, kind), a.res, kind in DATA_MAPS)
            if kind == "normal":
                if highs:
                    bake(scene, "NORMAL", low, highs, img, a, extrusion, ray_dist, cage)
                else:
                    print("  normal skipped: no HIGH objects")
                    continue
            elif kind == "ao":
                bake(scene, "AO", low, highs if highs else None, img, a, extrusion, ray_dist, cage)
            elif kind == "basecolor":
                # Not the DIFFUSE colour pass: Cycles reports diffuse colour as base colour times
                # (1 - metallic), so every metal baked black (treasure_chest iron straps, 2026-12-12).
                # Emission carries the Base Color input unchanged; normal inputs do not affect it.
                r = [input_to_emission(o, "Base Color") for o in surface_objs]
                bake(scene, "EMIT", low, surface_highs, img, a, extrusion, ray_dist, cage)
                for rr in r:
                    restore_emission(rr)
            elif kind == "roughness":
                bake(scene, "ROUGHNESS", low, surface_highs, img, a, extrusion, ray_dist, cage)
            elif kind == "metallic":
                r = [metallic_to_emission(o) for o in surface_objs]
                bake(scene, "EMIT", low, surface_highs, img, a, extrusion, ray_dist, cage)
                for rr in r:
                    restore_emission(rr)
            else:
                print("  unknown map", kind)
                continue
            path = os.path.abspath(os.path.join(a.out, img.name + ".png"))
            img.filepath_raw = path
            img.file_format = "PNG"
            img.save()
            images[kind] = img
            print("  saved", path)
        if a.pack_orm:
            if "ao" in images and "roughness" in images:
                orm_img, orm_path = pack_orm(images["ao"], images["roughness"],
                                             images.get("metallic"), prefix + "_orm", a.out)
                images["orm"] = orm_img
                print("  saved", orm_path)
            else:
                print("  pack-orm skipped: requires ao and roughness")
        if a.rebuild_material and images:
            rebuild_material(low, images)
            print("  material rebuilt from baked maps")

    # HIGHER LODS SHARE THE LOD0 MATERIAL (same UV layout expected from lod_copy)
    if a.rebuild_material:
        for h in higher:
            lod0 = bpy.data.objects.get(base_name(h.name) + "_LOD0")
            if lod0 and lod0.data.materials and lod0.data.materials[0]:
                h.data.materials.clear()
                h.data.materials.append(lod0.data.materials[0])
                print("  %s reuses %s" % (h.name, lod0.data.materials[0].name))

    if a.save:
        out = os.path.abspath(a.save)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        # Baked images were saved with absolute paths. Store them relative, so a job started from any
        # directory (or on another machine) finds the pixels: a path relative to the working directory
        # shipped a GLB without textures on 2026-12-12. Make them relative to the file open now, because
        # save_as_mainfile (relative_remap) re-bases relative paths onto the new file's folder.
        base = os.path.dirname(bpy.data.filepath) or os.path.dirname(out)
        for img in bpy.data.images:
            if img.source == "FILE" and img.filepath and os.path.isabs(img.filepath):
                img.filepath = bpy.path.relpath(img.filepath, start=base)
        bpy.ops.wm.save_as_mainfile(filepath=out)
        print("saved", out)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(parse(argv))
