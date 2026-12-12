# Blender 5.3 notes

Facts verified on Blender 5.3.0 (Homebrew cask) on macOS arm64. Read `upstream/blender-5-notes.md` as well: it covers 5.x API breaks (layered actions, geometry node inputs, EEVEE identifiers, hair BSDF) found on 5.2.

## Running headless

- Default command: `blender --background --factory-startup --python-exit-code 1 --python SCRIPT -- ARGS`. `--factory-startup` keeps user add-ons and auto-run scripts out, so use it for everything except MPFB.
- MPFB2 scripts must run without `--factory-startup` (the add-on lives in the user profile) and use MPFB's `dynamic_import` helper.
- Blender does not put the script's folder on `sys.path`. Insert it explicitly before importing a sibling module, and set `sys.dont_write_bytecode = True` so no `__pycache__` lands in the repo.
- Pass negative numbers as `--arg=-0.2`, or argparse reads them as options.
- Command-line Blender exits 0 even when the script raised, unless `--python-exit-code 1` is given.

## Rendering for review

- EEVEE with raytracing and fast GI is quick enough for gate renders (seconds per view). Cycles beauty frames on Metal, with the Metal device enabled alone (never Metal plus CPU together). Bakes at 1K run faster on the CPU (11.4 s against 13.6 s), and the first Metal render of a session can spend minutes compiling kernels.
- Set `bpy.context.preferences.system.use_gpu_subdivision = False` before building the scene in any script that renders more than once. With the default, every render after the first in one process shows black flecks on meshes with a Subdivision Surface modifier, with no error or warning (EEVEE, measured on 5.3.0, 2026-12-07).
- `is_shadow_catcher` has no effect in EEVEE 5.3: render the subject and a shadow pass separately and composite.
- Cycles stops shadow rays at a Principled transmission BSDF, so nothing behind window glass gets direct sun in a render or a bake. Single-face panes also magnify what is behind them for the camera. Fixes for both are in `baked-lighting.md`.
- Scene-size bakes are faster on Metal (a 1024 px, 16 sample terrain bake with 194k instanced proxies: CPU 64.5 s, Metal 12.6 s, same result). Timings for 4096 px are in `baked-lighting.md`.
- `review_render.py --mode material` renders with Cycles on the CPU: 32 samples leaves metals noisy, use about 96.
- Workbench renders (used by the vendored `review_render.py` in clay and silhouette modes) need no GPU and are the fastest evidence for silhouette gates.
- Judge from several views and a moving light, never one render.

## Gate script quirks

- `validate.py` defaults to the `LOW,COLLISION,SOCKETS` collections. MPFB blends have none of them, so pass `--collections ALL` or the check passes on nothing.
- After `import_generated.py` (routes B and C) HIGH and LOW start as identical copies, so `--collections ALL` counts the triangles twice. Name `LOW` there.
- Setting `LayerCollection.exclude` resyncs the view layer: flags read while un-excluding in the same pass come back False. Read every flag first, then change them (`export_delivery.py` does).
- `compose_review.py --measure` normalises both images to height, so a render that includes more neck or shoulders than the reference shifts every ratio. Match the crop first.
- `roundtrip.py --expect-height` measures the whole import, hair included. Give it the height to the top of the hair.
- Blender's bundled Python has numpy but no Pillow (`import PIL` fails, checked on 5.3.0). Read image rasters in system `python3` and pass arrays to Blender as `.npy` or `.npz`.
- `python3 -I` (the isolated mode used for untrusted downloads) skips user site-packages, so numpy and Pillow fail to import there. Run measurement scripts on your own renders with plain `python3`.

## Modelling and data

- Vertex group names live on mesh data: creating a group that a copied mesh already has yields `Group.001`. Check `ob.vertex_groups.get(name)` first.
- Shape key weights above 1 need `slider_max` raised, and MPFB's export bake clamps them.
- Surface Deform binds followers (brows, hair caps) to a deforming body and can bake the body's shape keys onto them.
- Bone-parented rigid parts (`parent_type = 'BONE'`) export as children of joint nodes in glTF: good for props with hinges, no weight painting needed. Bones must have `use_deform = True` to survive `export_def_bones`, and the exporter puts the Z-up to Y-up rotation on the root bone. Point bones along +Y with roll 0 so each hinge's rest rotation is identity in JavaScript.

## Generated meshes

- Generator output (TRELLIS, SPAR3D, Tripo) is usually one dense triangulated mesh with a single texture atlas, sometimes Y-up, at arbitrary scale, with floating fragments. `scripts/import_generated.py` normalises it into the HIGH and LOW collections the vendored gates expect.
- QuadriFlow stalls or fails on non-manifold input. Voxel remesh first, accept that UVs are lost, then re-bake from HIGH with `scripts/vendor/bake_maps.py`.
