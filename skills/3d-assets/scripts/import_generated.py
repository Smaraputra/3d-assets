"""
IMPORT GENERATED
Turn a raw mesh from an AI generator, scan or asset library (GLB, GLTF, OBJ, FBX, PLY, STL) into a master .blend
that the vendored gates (validate, review_render, bake_maps, export_delivery) can read.

blender --background --factory-startup --python-exit-code 1 --python scripts/import_generated.py -- \
  --in raw/lamp.glb --out lamp/lamp_master.blend --name PR_Lamp --height 0.5 --target-tris 2000

For curated library assets (Poly Haven, Kenney, Quaternius), pass --source library:
blender --background --factory-startup --python-exit-code 1 --python scripts/import_generated.py -- \
  --in raw/drill.gltf --out drill/drill_master.blend --name PR_Drill --height 0.185 --source library

Result: collection HIGH holds <NAME>_HIGH (cleaned full detail), collection LOW holds <NAME>_LOD0
(identical, or decimated / remeshed when asked). Metres, Z up, subject faces -Y, origin at the bottom
centre of the bounding box, lowest point at z = 0. Writes <out without .blend>_import.json.
Exit code 1 when the input has no mesh or the result has no triangles.

Up axis: glTF/GLB and FBX carry axis metadata, so Blender's importer is trusted and "auto" means Z
(already converted). OBJ, PLY and STL are imported RAW (file coordinates, no conversion), then
--up auto picks the vertical axis from the bounding box: Y when the Y extent is more than 1.2x the Z
extent, Z when the Z extent is more than 1.2x the Y extent. Inside that band the shape is ambiguous
(wide objects such as cars or beds can fool any extent test), so it falls back to the format's usual
convention (Y for OBJ and PLY, Z for STL), prints a warning and records up_reason in the JSON. Pass
--up Y or --up Z when the render shows the wrong answer. Y-up to Z-up is a +90 degree turn about X,
which sends a +Z facing (the glTF and generator convention) to -Y.

Cleanup order: join, apply transforms, up fix, yaw, scale to --height, origin to bottom centre, merge
by distance, delete small islands (and loose verts or edges), recalculate normals outward, smooth by
30 degrees. Island default: --source generated (default) uses --min-island-frac 0.005 to drop
floating generator/scan fragments; --source library uses --min-island-frac 0.0 so small real parts
(screws, knobs, detached trim) are kept unless --min-island-frac is passed explicitly. Modifiers,
shape keys and armatures from the source are dropped: this is a static-mesh path.
Remesh destroys UVs: re-bake textures with bake_maps.py (it needs UVs on LOW, so --unwrap adds a
Smart UV Project). The report carries rebake_needed.
"""
import sys
sys.dont_write_bytecode = True
import os, json, math, argparse
import bpy, bmesh
import numpy as np
from mathutils import Matrix, Vector

FORMATS = {".glb": "glb", ".gltf": "gltf", ".obj": "obj", ".fbx": "fbx", ".ply": "ply", ".stl": "stl"}
UP_TRUSTED = {"glb", "gltf", "fbx"}      # importers read the file's own axis convention
RAW_UP_DEFAULT = {"obj": "Y", "ply": "Y", "stl": "Z"}
AXIS_BAND = 1.2


def parse(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--height", type=float, required=True, help="bounding-box height in metres after the up fix")
    p.add_argument("--source", default="generated", choices=["generated", "library"],
                   help="asset source: generated (default, cleans small islands) or library (keeps all islands by default)")
    p.add_argument("--up", default="auto", choices=["auto", "Y", "Z"])
    p.add_argument("--forward-yaw", type=float, default=0.0, help="extra degrees about Z so the subject faces -Y")
    p.add_argument("--min-island-frac", type=float, default=None,
                   help="drop islands below this fraction of total tris (default: 0.005 for generated, 0.0 for library)")
    p.add_argument("--merge-dist", type=float, default=1e-5)
    p.add_argument("--target-tris", type=int, default=0, help="LOW decimated to at most this many triangles (0 = keep)")
    p.add_argument("--remesh", default="none", choices=["none", "voxel", "quadriflow"])
    p.add_argument("--voxel-size", type=float, default=0.0, help="metres, default height / 200")
    p.add_argument("--target-faces", type=int, default=0, help="QuadriFlow target, default target-tris / 2")
    p.add_argument("--unwrap", action="store_true", help="Smart UV Project on LOW when it has no UVs (after remesh)")
    a = p.parse_args(argv)
    if a.min_island_frac is None:
        a.min_island_frac = 0.0 if a.source == "library" else 0.005
    if a.height <= 0:
        p.error("--height must be positive")
    if not a.out.lower().endswith(".blend"):
        p.error("--out must end in .blend")
    return a


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


# MESH HELPERS

def tri_count(me):
    return int(sum(len(p.vertices) - 2 for p in me.polygons))


def coords(me):
    arr = np.empty(len(me.vertices) * 3, dtype=np.float64)
    me.vertices.foreach_get("co", arr)
    return arr.reshape(-1, 3)


def extents(me):
    c = coords(me)
    return c.min(axis=0), c.max(axis=0)


def edge_stats(me):
    bm = bmesh.new()
    bm.from_mesh(me)
    boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    over = sum(1 for e in bm.edges if len(e.link_faces) > 2)
    wire = sum(1 for e in bm.edges if len(e.link_faces) == 0)
    bm.free()
    return {"nonmanifold_edges": boundary + over + wire, "boundary_edges": boundary,
            "over_shared_edges": over, "wire_edges": wire}


def has_uv(me):
    return len(me.uv_layers) > 0


# IMPORT

def do_import(path, fmt):
    ap = os.path.abspath(path)
    if fmt in ("glb", "gltf"):
        bpy.ops.import_scene.gltf(filepath=ap)
    elif fmt == "obj":
        # identity axes: keep file coordinates, the up fix is ours
        bpy.ops.wm.obj_import(filepath=ap, forward_axis="Y", up_axis="Z")
    elif fmt == "ply":
        bpy.ops.wm.ply_import(filepath=ap, forward_axis="Y", up_axis="Z")
    elif fmt == "stl":
        bpy.ops.wm.stl_import(filepath=ap, forward_axis="Y", up_axis="Z")
    elif fmt == "fbx":
        bpy.ops.wm.fbx_import(filepath=ap)


def collect_and_join(before_names, report):
    new = [o for o in bpy.data.objects if o.name not in before_names]
    meshes = [o for o in new if o.type == "MESH" and len(o.data.polygons) > 0]
    if not meshes:
        fail("input contains no mesh with faces")
    dropped = {"modifiers": 0, "shape_keys": 0}
    for ob in meshes:
        mw = ob.matrix_world.copy()
        ob.data = ob.data.copy()                      # instances must not be transformed twice
        for m in list(ob.modifiers):
            ob.modifiers.remove(m)
            dropped["modifiers"] += 1
        if ob.data.shape_keys:
            ob.shape_key_clear()
            dropped["shape_keys"] += 1
        ob.parent = None
        ob.vertex_groups.clear()
        ob.data.transform(mw)
        ob.matrix_world = Matrix.Identity(4)
    report["dropped"] = dropped
    report["imported_mesh_objects"] = len(meshes)
    report["tris_imported"] = sum(tri_count(o.data) for o in meshes)
    for ob in new:
        if ob not in meshes:
            bpy.data.objects.remove(ob, do_unlink=True)
    keep = meshes[0]
    if len(meshes) > 1:
        with bpy.context.temp_override(active_object=keep, object=keep, selected_objects=meshes,
                                       selected_editable_objects=meshes):
            bpy.ops.object.join()
    return keep


# UP AXIS

def choose_up(me, fmt, requested, report):
    lo, hi = extents(me)
    ex = hi - lo
    report["raw_extent_xyz"] = [round(float(v), 6) for v in ex]
    if requested != "auto":
        report["up_reason"] = "forced by --up"
        return requested
    if fmt in UP_TRUSTED:
        report["up_reason"] = "%s importer already converted to Z up" % fmt
        return "Z"
    ey, ez = float(ex[1]), float(ex[2])
    if ey > ez * AXIS_BAND:
        report["up_reason"] = "Y extent %.4g exceeds %.2gx the Z extent %.4g" % (ey, AXIS_BAND, ez)
        return "Y"
    if ez > ey * AXIS_BAND:
        report["up_reason"] = "Z extent %.4g exceeds %.2gx the Y extent %.4g" % (ez, AXIS_BAND, ey)
        return "Z"
    up = RAW_UP_DEFAULT[fmt]
    report["up_reason"] = "ambiguous extents (Y %.4g, Z %.4g), used the %s convention" % (ey, ez, fmt.upper())
    print("WARN up axis is ambiguous; assumed %s up. Check the review renders or pass --up." % up)
    return up


# CLEANUP

def merge_and_islands(me, a, report):
    report["nonmanifold_before"] = edge_stats(me)
    bm = bmesh.new()
    bm.from_mesh(me)
    nv = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=a.merge_dist)
    report["verts_merged"] = nv - len(bm.verts)
    bm.to_mesh(me)
    report["tris_after_merge"] = tri_count(me)
    bm.free()

    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    island_of, tris = {}, []
    for v in bm.verts:
        if v.index in island_of:
            continue
        idx = len(tris)
        tris.append(0)
        stack = [v]
        while stack:
            cur = stack.pop()
            if cur.index in island_of:
                continue
            island_of[cur.index] = idx
            stack.extend(e.other_vert(cur) for e in cur.link_edges)
    for f in bm.faces:
        tris[island_of[f.verts[0].index]] += len(f.verts) - 2
    total = sum(tris)
    biggest = max(range(len(tris)), key=lambda i: tris[i])
    drop = {i for i, t in enumerate(tris) if i != biggest and t < a.min_island_frac * total}
    removed_islands = []
    if drop:
        drop_verts = {i: [] for i in drop}
        for v in bm.verts:
            idx = island_of[v.index]
            if idx in drop_verts:
                drop_verts[idx].append(v.co)
        for i in sorted(drop):
            cos = drop_verts[i]
            xs = [c.x for c in cos]
            ys = [c.y for c in cos]
            zs = [c.z for c in cos]
            dx, dy, dz = max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)
            print("ISLAND removed idx=%d tris=%d bbox_m=%.3fx%.3fx%.3f" % (i, tris[i], dx, dy, dz))
            removed_islands.append({
                "idx": int(i),
                "tris": int(tris[i]),
                "bbox_m": [round(float(dx), 3), round(float(dy), 3), round(float(dz), 3)],
            })
    tris_removed = int(sum(tris[i] for i in drop))
    print("ISLANDS total=%d removed=%d tris_removed=%d" % (len(tris), len(drop), tris_removed))
    del_verts = [v for v in bm.verts if island_of[v.index] in drop]
    report["islands_total"] = len(tris)
    report["islands_removed"] = len(drop)
    report["tris_in_removed_islands"] = tris_removed
    report["removed_islands"] = removed_islands
    if del_verts:
        bmesh.ops.delete(bm, geom=del_verts, context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()
    report["tris_after_islands"] = tri_count(me)
    report["nonmanifold_after"] = edge_stats(me)


def smooth_by_angle(me, degrees=30.0):
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(degrees))


def pack_images(report):
    images, packed_fail = [], []
    for img in bpy.data.images:
        if img.type not in {"IMAGE"} or img.name in {"Render Result", "Viewer Node"}:
            continue
        if img.source == "FILE" and not img.packed_file:
            try:
                img.pack()
            except Exception as e:                    # missing file on disk
                packed_fail.append("%s: %s" % (img.name, e))
        images.append({"name": img.name, "size": [int(img.size[0]), int(img.size[1])],
                       "packed": bool(img.packed_file), "colorspace": img.colorspace_settings.name})
    report["images"] = images
    if packed_fail:
        report["image_pack_errors"] = packed_fail
        print("WARN could not pack:", "; ".join(packed_fail))


# LOW

def evaluated_copy(ob, modifier_setup):
    """Apply a temporary modifier through the depsgraph and return the new mesh datablock."""
    m = ob.modifiers.new("_tmp", modifier_setup["type"])
    for k, v in modifier_setup["props"].items():
        setattr(m, k, v)
    dg = bpy.context.evaluated_depsgraph_get()
    new_me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    ob.modifiers.remove(m)
    return new_me


def replace_mesh(ob, new_me):
    old = ob.data
    for mat in old.materials:
        new_me.materials.append(mat)
    name = old.name
    old.name = name + "_old"      # free the name first, otherwise Blender appends .001
    new_me.name = name
    ob.data = new_me
    bpy.data.meshes.remove(old)


def decimate_to(ob, target, report):
    """Collapse decimate, tightening the ratio until the result is at most target triangles."""
    tris = tri_count(ob.data)
    if tris <= target:
        return
    ratio = target / tris
    for _ in range(6):
        new_me = evaluated_copy(ob, {"type": "DECIMATE", "props": {
            "decimate_type": "COLLAPSE", "ratio": ratio, "use_collapse_triangulate": True}})
        got = tri_count(new_me)
        if got <= target:
            replace_mesh(ob, new_me)
            report["decimate_ratio"] = round(ratio, 5)
            return
        bpy.data.meshes.remove(new_me)
        ratio *= 0.97 * target / got
    fail("decimate could not reach %d triangles" % target)


def voxel_remesh(ob, size):
    new_me = evaluated_copy(ob, {"type": "REMESH", "props": {
        "mode": "VOXEL", "voxel_size": size, "use_smooth_shade": True}})
    replace_mesh(ob, new_me)


def quadriflow(ob, faces):
    """Returns True when QuadriFlow finished. It reports CANCELLED on meshes it dislikes."""
    with bpy.context.temp_override(active_object=ob, object=ob, selected_objects=[ob],
                                   selected_editable_objects=[ob]):
        res = bpy.ops.object.quadriflow_remesh(target_faces=faces, use_mesh_symmetry=False,
                                               use_preserve_sharp=False, use_preserve_boundary=False,
                                               smooth_normals=True)
    return "FINISHED" in res


def quadriflow_from_voxel(ob, faces, report):
    """Voxel meshes have sliver quads that make QuadriFlow refuse them as non-manifold (observed on
    Blender 5.3 from about 12k triangles up). A collapse decimate to a moderate count cleans that, so the
    voxel mesh is reduced before QuadriFlow, and once more at half the count if QuadriFlow still refuses."""
    pre = min(40000, max(4000, 20 * faces))
    keep = ob.data.copy()
    for attempt in range(3):
        cap = int(min(pre, 0.6 * tri_count(keep)) / (2 ** attempt))
        ob.data = keep.copy()
        decimate_to(ob, max(cap, 2 * faces), report)
        report["quadriflow_pre_decimate_tris"] = tri_count(ob.data)
        if quadriflow(ob, faces):
            bpy.data.meshes.remove(keep)
            return
    fail("QuadriFlow did not finish after pre-decimating the voxel mesh")


def unwrap(ob):
    with bpy.context.temp_override(active_object=ob, object=ob, selected_objects=[ob],
                                   selected_editable_objects=[ob]):
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003)
        bpy.ops.object.mode_set(mode="OBJECT")


def make_low(low, a, report):
    stages = report["tris_by_stage"]
    report["remesh"] = a.remesh
    if a.remesh != "none":
        size = a.voxel_size if a.voxel_size > 0 else a.height / 200.0
        report["voxel_size_m"] = size
        voxel_remesh(low, size)
        stages["low_after_voxel"] = tri_count(low.data)
        if a.remesh == "quadriflow":
            faces = a.target_faces or (a.target_tris // 2)
            if faces <= 0:
                fail("--remesh quadriflow needs --target-faces or --target-tris")
            report["quadriflow_target_faces"] = faces
            quadriflow_from_voxel(low, faces, report)
            stages["low_after_quadriflow"] = tri_count(low.data)
        print("WARN remesh destroys UVs and baked textures. Re-bake with vendor/bake_maps.py "
              "(HIGH to LOW) after giving LOW a UV layout (use --unwrap or unwrap by hand).")
    if a.target_tris > 0:
        decimate_to(low, a.target_tris, report)
    stages["low_final"] = tri_count(low.data)
    if a.remesh != "none" and a.unwrap and not has_uv(low.data):
        unwrap(low)
        report["unwrapped_low"] = True
    smooth_by_angle(low.data)


# MAIN

def main(a):
    src = os.path.abspath(a.inp)
    if not os.path.isfile(src):
        fail("input not found: " + src)
    fmt = FORMATS.get(os.path.splitext(src)[1].lower())
    if fmt is None:
        fail("unsupported extension, expected one of " + ", ".join(sorted(FORMATS)))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.name = a.name
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "METERS"
    scene["asset_name"] = a.name
    scene["target_height_m"] = a.height
    scene["authoring_up"] = "Z"
    scene["authoring_forward"] = "-Y"

    report = {"input": src, "format": fmt, "name": a.name, "source": a.source,
              "min_island_frac": a.min_island_frac, "tris_by_stage": {}, "warnings": []}
    before = {o.name for o in bpy.data.objects}
    do_import(src, fmt)
    high = collect_and_join(before, report)
    me = high.data
    report["tris_by_stage"]["imported"] = report["tris_imported"]

    up = choose_up(me, fmt, a.up, report)
    report["up_axis_chosen"] = up
    print("up axis: %s (%s)" % (up, report["up_reason"]))
    if up == "Y":
        me.transform(Matrix.Rotation(math.radians(90), 4, "X"))
    if a.forward_yaw:
        me.transform(Matrix.Rotation(math.radians(a.forward_yaw), 4, "Z"))
    report["forward_yaw_deg"] = a.forward_yaw
    if a.forward_yaw == 0:
        print("FACING not normalised: check the front render; pass --forward-yaw 90, -90 or 180 until the subject faces the front camera (-Y)")
        report["facing_checked"] = False
    else:
        report["facing_checked"] = True

    lo, hi = extents(me)
    h = float(hi[2] - lo[2])
    if h <= 1e-12:
        fail("input has zero height after the up fix")
    scale = a.height / h
    me.transform(Matrix.Scale(scale, 4))
    report["scale_factor"] = scale
    lo, hi = extents(me)
    me.transform(Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])))

    merge_and_islands(me, a, report)
    report["tris_by_stage"]["after_merge"] = report["tris_after_merge"]
    report["tris_by_stage"]["after_islands"] = report["tris_after_islands"]
    if tri_count(me) == 0:
        fail("no triangles left after cleanup")
    smooth_by_angle(me)
    lo, hi = extents(me)
    me.transform(Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])))   # islands may have moved the bounds
    me.update()
    final_lo, final_hi = extents(me)
    report["bbox_size_m"] = [round(float(v), 6) for v in (final_hi - final_lo)]
    report["color_attributes"] = [c.name for c in me.color_attributes]
    report["materials"] = [m.name for m in me.materials if m]

    high.name = a.name + "_HIGH"
    me.name = a.name + "_HIGH"
    low = high.copy()
    low.data = me.copy()
    low.name = a.name + "_LOD0"
    low.data.name = a.name + "_LOD0"
    for c in list(high.users_collection):
        c.objects.unlink(high)
    col_high = bpy.data.collections.new("HIGH")
    col_low = bpy.data.collections.new("LOW")
    scene.collection.children.link(col_high)
    scene.collection.children.link(col_low)
    col_high.objects.link(high)
    col_low.objects.link(low)
    high.location = (0, 0, 0)
    low.location = (0, 0, 0)

    make_low(low, a, report)
    for m in [m for m in bpy.data.meshes if m.users == 0]:     # temporaries from remesh and decimate
        bpy.data.meshes.remove(m)
    low.data.name = a.name + "_LOD0"
    pack_images(report)

    llo, lhi = extents(low.data)
    report["low_bbox_size_m"] = [round(float(v), 6) for v in (lhi - llo)]
    report["low_min_z_m"] = round(float(llo[2]), 6)
    report["low_height_error_pct"] = round(100.0 * (float(lhi[2] - llo[2]) - a.height) / a.height, 3)
    report["has_uv_high"] = has_uv(high.data)
    report["has_uv"] = has_uv(low.data)
    report["rebake_needed"] = bool(a.remesh != "none")
    report["tris_high"] = tri_count(high.data)
    report["tris_low"] = tri_count(low.data)
    report["warnings"] = []
    if a.remesh != "none":
        report["warnings"].append("remesh destroyed UVs on LOW: textures must be re-baked with vendor/bake_maps.py")
        if not report["has_uv"]:
            report["warnings"].append("LOW has no UV layer: unwrap it (or rerun with --unwrap) before baking")
    if abs(report["low_height_error_pct"]) > 1.0 or abs(report["low_min_z_m"]) > 0.002 * a.height:
        report["warnings"].append("remesh moved the LOW bounds (height error %.2f%%, min z %.4f m): check the fit "
                                  "against HIGH before baking" % (report["low_height_error_pct"], report["low_min_z_m"]))
    if not report["has_uv_high"]:
        report["warnings"].append("source mesh has no UVs")
    if report["tris_low"] == 0:
        fail("LOW has zero triangles")

    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out)
    jpath = out[:-len(".blend")] + "_import.json"
    with open(jpath, "w") as f:
        json.dump(report, f, indent=2)
    print("MASTER SAVED", out)
    print("report", jpath)
    print("tris: imported %d, after islands %d, HIGH %d, LOW %d | islands removed %d | up %s | scale %.5g"
          % (report["tris_imported"], report["tris_after_islands"], report["tris_high"], report["tris_low"],
             report["islands_removed"], up, scale))
    for w in report["warnings"]:
        print("WARN", w)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(parse(argv))
