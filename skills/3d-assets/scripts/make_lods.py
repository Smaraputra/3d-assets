"""
MAKE LODS
Add lower levels of detail next to every <NAME>_LOD0 mesh in the LOW collection: <NAME>_LOD1, <NAME>_LOD2...
built with a Collapse Decimate at the given ratios, same materials, UVs, parent and transform.
export_delivery.py already groups *_LODn (and --split-lods writes one file per level). The skill viewer
turns sibling *_LODn nodes into one THREE.LOD.

blender --background --factory-startup --python-exit-code 1 --python scripts/make_lods.py -- \
  --blend prop/PR_Barrel_master.blend --ratios 0.5,0.2 [--out prop/PR_Barrel_lods.blend] [--min-tris 64]

Godot does not need these: its glTF import builds its own LODs (meshes/generate_lods, on by default, and
checked on wood_crate in 4.7.2: 372 to 132 to 12 triangles). Ship LOD0 only in the engine file, and these
levels in the web file.

Rules:
- Source objects are meshes in LOW (and its child collections) whose names end in _LOD0. A mesh in LOW with
  no _LOD suffix is renamed to <name>_LOD0 first and reported, unless --no-rename.
- Existing _LOD1+ objects for that base are deleted and rebuilt, so the script is rerunnable.
- Other modifiers on the source (Armature, Weighted Normal...) are switched off while the decimated mesh is
  taken from the depsgraph, then copied onto the new object in the same order. Vertex groups survive, so
  skinned meshes keep their weights.
- A level is skipped when it would fall under --min-tris triangles (a 12-triangle crate LOD is noise).
- Collapse keeps UV seams as borders but still moves texels along them: look at the material render of
  the last level before shipping it.
- --transfer-normals copies LOD0's shading normals onto each level (Data Transfer, custom normals, nearest
  face interpolated). Use it whenever the normal map was baked against LOD0: without it, a level's large
  triangles blend corner normals across flat panels, and the baked map then shades them in light and dark
  wedges (treasure chest, 2026-12-13: LOD2 at 0.2 also tore the lid open, so heavy scans need gentler
  ratios such as 0.6,0.35).
Prints one LOD line per level with triangle counts. Exit 1 when no _LOD0 mesh is found.
"""
import bpy
import sys
import argparse
import re

LOD_RE = re.compile(r"^(.*)_LOD(\d+)$")


def parse(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--blend", required=True)
    p.add_argument("--out", default="", help="save here instead of over --blend")
    p.add_argument("--ratios", default="0.5,0.2", help="decimate ratio per extra level, relative to LOD0")
    p.add_argument("--collection", default="LOW")
    p.add_argument("--min-tris", type=int, default=64)
    p.add_argument("--no-rename", action="store_true")
    p.add_argument("--transfer-normals", action="store_true",
                   help="copy LOD0 shading normals onto every level (for normal maps baked against LOD0)")
    return p.parse_args(argv)


def tris(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def collection_objects(coll):
    out = list(coll.objects)
    for child in coll.children:
        out += collection_objects(child)
    return out


def main():
    a = parse(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    bpy.ops.wm.open_mainfile(filepath=a.blend)
    coll = bpy.data.collections.get(a.collection)
    if coll is None:
        print("make_lods: no collection " + a.collection)
        return 1
    ratios = [float(r) for r in a.ratios.split(",") if r.strip()]

    sources = []
    for obj in collection_objects(coll):
        if obj.type != "MESH" or obj.name.startswith("COL_"):
            continue
        m = LOD_RE.match(obj.name)
        if m and m.group(2) == "0":
            sources.append(obj)
        elif not m and not a.no_rename:
            old = obj.name
            obj.name = old + "_LOD0"
            print("RENAMED %s -> %s" % (old, obj.name))
            sources.append(obj)
    if not sources:
        print("make_lods: no *_LOD0 mesh in " + a.collection)
        return 1

    dg = bpy.context.evaluated_depsgraph_get()
    for src in sources:
        base = LOD_RE.match(src.name).group(1)
        for obj in list(bpy.data.objects):
            m = LOD_RE.match(obj.name)
            if m and m.group(1) == base and m.group(2) != "0":
                data = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if data and data.users == 0:
                    bpy.data.meshes.remove(data)
        t0 = tris(src.data)
        print("LOD %s level=0 tris=%d ratio=1.0" % (base, t0))
        saved = [(mod, mod.show_viewport) for mod in src.modifiers]
        for mod, _ in saved:
            mod.show_viewport = False
        for level, ratio in enumerate(ratios, start=1):
            dec = src.modifiers.new("_lod_decimate", "DECIMATE")
            dec.decimate_type = "COLLAPSE"
            dec.ratio = ratio
            dec.use_collapse_triangulate = True
            dg.update()
            mesh = bpy.data.meshes.new_from_object(src.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
            src.modifiers.remove(dec)
            n = tris(mesh)
            if n < a.min_tris:
                print("LOD %s level=%d skipped: %d tris under --min-tris %d" % (base, level, n, a.min_tris))
                bpy.data.meshes.remove(mesh)
                break
            mesh.name = "%s_LOD%d" % (base, level)
            obj = bpy.data.objects.new(mesh.name, mesh)
            for c in src.users_collection:
                c.objects.link(obj)
            obj.parent = src.parent
            obj.parent_type = src.parent_type
            obj.parent_bone = src.parent_bone
            obj.matrix_parent_inverse = src.matrix_parent_inverse.copy()
            obj.matrix_basis = src.matrix_basis.copy()
            if a.transfer_normals:
                dt = obj.modifiers.new("_lod_normals", "DATA_TRANSFER")
                dt.object = src
                dt.use_loop_data = True
                dt.data_types_loops = {"CUSTOM_NORMAL"}
                dt.loop_mapping = "POLYINTERP_NEAREST"
                dg.update()
                moved = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
                obj.modifiers.remove(dt)
                old = obj.data
                obj.data = moved
                bpy.data.meshes.remove(old)
                moved.name = "%s_LOD%d" % (base, level)
                print("LOD %s level=%d normals transferred from LOD0 (custom normals: %s)" % (base, level, moved.has_custom_normals))
            for vg in src.vertex_groups:
                if vg.name not in obj.vertex_groups:
                    obj.vertex_groups.new(name=vg.name)
            for mod, shown in saved:
                new = obj.modifiers.new(mod.name, mod.type)
                new.show_viewport = shown
                for prop in mod.bl_rna.properties:
                    if prop.is_readonly or prop.identifier in ("name", "type", "show_viewport"):
                        continue
                    try:
                        setattr(new, prop.identifier, getattr(mod, prop.identifier))
                    except (AttributeError, TypeError):
                        pass
            for key in src.keys():
                if key not in ("_RNA_UI",):
                    obj[key] = src[key]
            print("LOD %s level=%d tris=%d ratio=%.3f (asked %.3f)" % (base, level, n, n / max(t0, 1), ratio))
        for mod, shown in saved:
            mod.show_viewport = shown

    bpy.ops.wm.save_as_mainfile(filepath=a.out or a.blend)
    print("SAVED " + (a.out or a.blend))
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.exit(code)
