# Environments and scatter

Read before building a scene, diorama, terrain or anything scattered with Geometry Nodes. A worked example of this shape: a 6 x 6 m patch with a path, five Kenney Nature Kit models scattered by Geometry Nodes (33 instances, seed 7), a Poly Haven `forest_slope` HDRI, 11,370 triangles, 76.5 KB realized GLB.

For a scene whose lighting is baked into textures (an interior, a terrain vista, an impostor forest), read `baked-lighting.md` as well.

Facts marked "verified" were reproduced by the main session on Blender 5.3.0. The rest were observed in the 2026-12-04 field test.

## Sources

- Kenney kits are CC0 (`License.txt` in each zip). See `sourcing.md` for the download steps and the unlit-material fix every Kenney GLB needs.
- Quaternius nature kits: read the pack page licence, older packs use the Quaternius Asset License.
- Poly Haven HDRIs: CC0. 1K `.hdr` is about 2 MB and enough for lighting. Use 2K or more only when the sky is in frame.

## Scatter with Geometry Nodes

A scatter that worked: Distribute Points on Faces in Poisson Disk mode (density plus minimum distance), path exclusion with Geometry Proximity to the path polyline, understory removed near trees, Instance on Points with Pick Instance from a collection, random Z rotation and scale, fixed seed. The same seed gave the same 33 instances on three runs.

Traps observed:

- Collection Info with Pick Instance indexes the collection's children in name order, not link order.
- Sockets on Switch and Random Value nodes are typed duplicates: `node.inputs["False"]` or `inputs["Min"]` can hit the wrong type. Select by name, type and `enabled`.
- Assigning a modifier input as `mod[identifier] = value` raises "id properties not supported" in 5.3: set it through the node group interface default or the correct identifier.
- Ground that dips below its own base (a sunken path) z-fights with the viewer's shadow plane, which sits at the bounding-box minimum.

## Export (verified)

The glTF exporter drops Geometry Nodes instances unless `export_gn_mesh=True` (`export_delivery.py --gn-instances`, plus `--gpu-instances` for the extension). The default is off, and the export still exits 0: a 32-instance test exported only the ground plane. With `export_gn_mesh=True` every instance exports as a node sharing one mesh. Adding `export_gpu_instances=True` writes `EXT_mesh_gpu_instancing`. three r187's GLTFLoader renders that extension as `InstancedMesh`.

| Option (forest test) | Optimised GLB | Draw calls | Notes |
|:--|:--|:--|:--|
| Realize Instances, then export | 76.5 KB | 7 | Portable, no extension needed |
| GPU instancing | 58.3 KB | 10 | Saves draw calls on large scatters. Godot 4.7.2 does not list `EXT_mesh_gpu_instancing`, so engines need the realized file |
| Plain nodes, no instancing | 55 KB | 43 | Too many draw calls |

Count triangles with an instance-aware counter: the old per-mesh count reported 9,008 for a scene that renders 11,370. `validate.py` and `check_glb.mjs` now count instances, and the viewer multiplies `InstancedMesh.count`. `export_delivery.py --collections ALL` leaves view-excluded collections (the instance sources) out, so the kit models do not also export at the origin. Check the exported triangle count against the evaluated scene before calling a scatter done.

## Lighting and look

- Blender: the HDRI as world light, `world.use_sun_shadow` for a sun shadow from the HDRI in EEVEE 5.3.
- three.js: the template viewer lights with `RoomEnvironment`, which washed foliage out by about 90 levels per channel against the Blender still. For a scene, load the same HDRI with `HDRLoader`, build the environment with `PMREMGenerator.fromEquirectangular`, use it as `scene.environment` (and background if wanted), and add one directional light at the HDRI's brightest texel for shadows. That brought foliage close to the Blender still. Reference page: forest `review/hdri_test.html` (gitignored, in the main checkout).
- Read `renderer.info.render` after one frame with shadows off. The shadow pass doubles `calls` and `triangles` (22,742 against 11,372).

## Gates that need care

- `roundtrip.py` errors when anything sits below z = -0.02. A diorama with a skirt or sunken ground fails it by design: state the expected minimum in the brief.
- `validate.py` warns about doubled vertices on flat-shaded kit meshes (4,326 on the forest). That is expected on low-poly kits with hard normals.
