"""
MAKE MESSY MESH
Synthetic input for import_generated.py: a sphere on a cylinder neck with a nose cone (marks the front),
scaled by 37, offset from the origin, with 3 tiny detached triangles and split (duplicated) vertices.
Exported twice from the same scene:
  messy.obj  Y up (Blender exporter default), so the importer must correct it
  messy.glb  glTF (Y up in file, Blender importer converts to Z up)
Built Z up with the nose pointing -Y, so after a correct import the nose faces -Y.

blender --background --factory-startup --python-exit-code 1 --python tests/make_messy_mesh.py -- --outdir DIR
"""
import sys
sys.dont_write_bytecode = True
import os, math, argparse
import bpy, bmesh
from mathutils import Matrix, Vector


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    def add(geo_fn, xf):
        r = geo_fn()
        verts = [g for g in r["verts"]]
        bmesh.ops.transform(bm, matrix=xf, verts=verts)

    add(lambda: bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0, calc_uvs=True),
        Matrix.Translation((0, 0, 2.0)))
    add(lambda: bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=32, radius1=0.4, radius2=0.4,
                                      depth=1.2, calc_uvs=True), Matrix.Translation((0, 0, 0.6)))
    # nose: cone along -Y on the sphere
    add(lambda: bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=16, radius1=0.25, radius2=0.0,
                                      depth=0.6, calc_uvs=True),
        Matrix.Translation((0, -1.2, 2.0)) @ Matrix.Rotation(math.radians(90), 4, "X"))
    # split some edges to duplicate vertices (open seams the importer must merge)
    bm.edges.ensure_lookup_table()
    split = [e for e in bm.edges if abs(e.verts[0].co.x) < 0.05 and e.verts[0].co.z > 2.3][:12]
    bmesh.ops.split_edges(bm, edges=split)
    # 3 tiny floating triangles near the body
    for i, off in enumerate([(1.6, 0.2, 2.4), (-1.5, 0.5, 1.2), (0.3, 1.7, 3.0)]):
        vs = [bm.verts.new(Vector(off) + Vector(d)) for d in ((0, 0, 0), (0.03, 0, 0), (0, 0.03, 0))]
        bm.faces.new(vs)
    me = bpy.data.meshes.new("messy")
    bm.to_mesh(me)
    bm.free()
    mat = bpy.data.materials.new("messy_mat")
    mat.diffuse_color = (0.8, 0.3, 0.2, 1.0)
    me.materials.append(mat)
    ob = bpy.data.objects.new("messy", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.scale = (37, 37, 37)
    ob.location = (120.0, -45.0, 310.0)   # far from the origin on purpose
    me.update()
    return ob


def main(outdir):
    os.makedirs(outdir, exist_ok=True)
    ob = build()
    # apply the object transform so the files carry the scaled, offset geometry like a raw generator output
    bpy.context.view_layer.update()   # matrix_world is stale until the depsgraph runs
    me = ob.data
    me.transform(ob.matrix_world)
    ob.matrix_world = Matrix.Identity(4)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.wm.obj_export(filepath=os.path.join(outdir, "messy.obj"), export_selected_objects=True,
                          forward_axis="NEGATIVE_Z", up_axis="Y", export_materials=False)
    bpy.ops.export_scene.gltf(filepath=os.path.join(outdir, "messy.glb"), export_format="GLB",
                              use_selection=True, export_yup=True)
    print("tris", sum(len(p.vertices) - 2 for p in me.polygons), "verts", len(me.vertices))
    print("written", outdir)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--outdir", required=True)
    main(p.parse_args(argv).outdir)
