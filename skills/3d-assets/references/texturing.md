# Texturing, UVs and baking

Read before unwrapping, baking or texturing a mesh for glTF. Blender facts were checked on Blender 5.3.0. A worked example of this shape: procedural wood baked from a HIGH mesh to a 372-triangle LOW, 1K maps, 294 KB GLB.

## Unwrap

| Operator (headless, edit mode, faces selected) | Use for | Notes |
|:--|:--|:--|
| `bpy.ops.uv.smart_project(angle_limit=..., island_margin=..., margin_method=...)` | Scripted hard-surface LOW meshes | Planar charts, predictable seams. Fragments organic or remeshed meshes |
| `bpy.ops.uv.unwrap(method='MINIMUM_STRETCH', iterations=10)` | Organic or remeshed meshes after seams are marked | SLIM. Methods in 5.3: `ANGLE_BASED`, `CONFORMAL`, `MINIMUM_STRETCH`. Default `iterations` is 10 |
| `bpy.ops.uv.lightmap_pack` | Lightmaps only | One island per face, worst seams for PBR |
| `bpy.ops.uv.pack_islands(margin_method='FRACTION', margin=..., shape_method='CONCAVE')` | Packing after any unwrap | `margin_method`: `SCALED`, `ADD`, `FRACTION`. `FRACTION` is a share of UV space: about 0.004 gives 4 px at 1K |
| Geometry Nodes UV Unwrap node | Procedural assets that must stay non-destructive | Exists in 5.3 (`GeometryNodeUVUnwrap`) |

xatlas (`xatlas-python`, MIT) is an option for automatic charts on generated meshes, but it is not installed here and has no confirmed arm64 wheel. Try Blender's operators first.

`validate.py` does not detect overlapping UV islands. For baked assets, rasterise the UV triangles and count shared texels (the crate's `build/uv_check.py` does this). Triangulate concave ngons first or the check over-reports.

## Bake (Cycles, selected to active)

| Setting | Value | Why |
|:--|:--|:--|
| `cage_extrusion` | Below half the smallest gap or wall thickness on the asset. `bake_maps.py` defaults to 0.004 x the LOW bounding-box diagonal and prints it | On the crate (12.5 mm gaps) the old 0.02 with unlimited rays left 18.0 percent of the normal map invalid. The auto value (0.0022) left 7.6 percent and a hand-tuned 0.004 left 7.45 percent |
| `max_ray_distance` | About 2 x the extrusion. 0 means unlimited | Unlimited rays hit far geometry on thin or gapped parts |
| `use_cage` and `cage_object` | An explicit cage for tight, overlapping geometry | Both exist in 5.3 |
| `margin`, `margin_type` | 16 px at 1K to 2K, `EXTEND` | `margin_type`: `ADJACENT_FACES` or `EXTEND`. Default margin is 16 |
| `target` | `IMAGE_TEXTURES` (or `VERTEX_COLORS`) | |
| Device | CPU (the `bake_maps.py` default) | 1K normal bake on the M4 Pro: CPU 11.4 s, Metal 13.6 s, and the first Metal bake spent about 4 minutes compiling kernels. Try GPU only for large or many-sample bakes, and never Metal plus CPU together. Whole-scene light bakes are the large case: Metal was 5 times faster there (`baked-lighting.md`) |
| LOW topology | Triangulated before baking | A boolean left concave ngons, then the exporter logged "Could not calculate tangents" |

Base colour bakes use `type='DIFFUSE'` with `pass_filter={'COLOR'}` so lighting is not baked in. Inspect every baked map as an image: seams, ray misses (flat olive or black texels) and skew show there before they show in 3D.

## Delivering the maps in glTF

- Occlusion only exports through a node group named `glTF Material Output` with an `Occlusion` input in the material. Without it the baked AO never reaches the GLB. `bake_maps.py --rebuild-material` now wires it, and `--pack-orm` packs and wires the ORM texture.
- Check packed maps by pixels, not only by wiring: a colour-space change after writing a generated image's pixels drops its buffer, and an all-black ORM still exports with valid wiring.
- Pack ORM as R = occlusion, G = roughness, B = metallic (glTF convention). Feed G and B to the Principled BSDF through a Separate Color node and R to the Occlusion input: the exporter then writes one texture shared by `occlusionTexture` and `metallicRoughnessTexture` (checked on the crate with `gltf-transform inspect`).
- Export tangents when a normal map is present (`export_delivery.py --tangents`), or `gltf-transform validate` warns `MESH_PRIMITIVE_GENERATED_TANGENT_SPACE`.
- Texture compression and size: see `web-delivery.md`. WebP needs `--texture-compress webp` for `--texture-size` to take effect. KTX2 (`uastc`, `etc1s`) through gltf-transform needs KTX-Software 4.4 or later (4.4.2 installed 2026-12-12): use `scripts/ktx2_delivery.sh`, which picks the encoder per slot, and gate normals with `scripts/normal_error.py` (`realistic-game.md`). Blender's own KTX2 export keeps the PNGs as well, see `web-delivery.md`.

## Sources

- Poly Haven textures and ambientCG materials are CC0 (see `sourcing.md` for the API recipes).
- Blender procedural shaders baked to images are the free fallback. Wave texture Scale and Distortion are not in metres: distortion 6 on a 40 cm crate looked like zebra stripes. Tune against a render.
- Local AI texture generators (DeepBump, MatFuse, Marigold appearance) were found by research but not tested here. Treat them as unvetted.
