# Web delivery: export, optimise, check, view

Read before exporting a GLB for three.js or a game engine. The upstream notes in `upstream/web-export-pipeline.md` (from `czlonkowski/blender-web-3d-skill`, MIT) carry more detail on batching and shaders.

## Pipeline

1. Export a raw GLB from Blender with only the delivery objects selected. Use `scripts/vendor/export_delivery.py` (writes `asset-manifest.json`) or the project's own exporter. Set `export_apply=True` so modifiers are baked, and `export_morph_normal=True` whenever shape keys exist, or open-mouth and blink shapes shade wrongly.
2. Optimise with gltf-transform. `optimize` turns on `flatten`, `join` (including named meshes), `simplify`, `instance` and `palette` by default (checked on the installed CLI, 2026-12-03), which merges hinged parts, breaks JavaScript pivots and changes triangle counts. Start from:
   `pnpm exec gltf-transform optimize IN.glb OUT.glb --compress meshopt --flatten false --join false --simplify false --palette false --texture-compress false`
   Turn `join` and `simplify` back on only for static assets with no named parts. Compare triangle counts before and after with `check_glb.mjs`.
   Textured assets: `--texture-compress false` also switches off `--texture-size` (checked 2026-12-04: 2048 px textures stayed 2048 and the file stayed 1.29 MB). To meet a texture budget for the web, replace it with `--texture-compress webp --texture-size 1024` (or 2048). Measured: drill 1.29 MB to 212 KB, crate 3.73 MB to 294 KB. three's GLTFLoader decodes `EXT_texture_webp` natively. Lossy WebP moved the crate's normals about 5 degrees on average (p99 37), so textured realistic assets use KTX2 instead: `scripts/ktx2_delivery.sh` (UASTC for normal and ORM, ETC1S for colour, then meshopt) with KTX-Software 4.4.2 installed 2026-12-12. Measured: crate 3.76 MB to 1.91 MB, slot choices and the normal gate in `realistic-game.md`. Blender 5.3's own glTF exporter can write KTX2 without it (`export_image_add_compressed_images=True`, `export_compressed_images_type='KTX2'`, bundled encoder), but it always keeps the PNG as well: the crate went from 3.75 MB to 5.98 MB (5.33 MB with `export_use_ktx_compression`), `export_compressed_images_fallback` changed nothing, and `export_image_format` has no KTX2 value, so a KTX2-only GLB needs a post step that strips the PNGs. Godot 4.7.2 imports that GLB with no warnings (tested 2026-12-08). Engine files are different, see "Engine variant" below.
3. `pnpm exec gltf-transform validate OUT.glb`, then `node <skill>/scripts/check_glb.mjs OUT.glb` with the budget flags for the tier, plus `--expect-nodes` for every pivot, joint and socket the runtime needs.
4. Re-import with `scripts/vendor/roundtrip.py --file OUT.glb --expect-height H` and compare its clay render with the master's.
5. Load in the browser viewer (`assets/viewer/`) and run the Playwright recipe in its README.

## Traps

| Trap | Symptom | Fix |
|:--|:--|:--|
| `palette()` in `optimize` | All flat-colour materials merge into one palette texture, material names vanish | `--palette false` |
| `flatten()` | Meshes under pivots rotated from JavaScript stop moving | `--flatten false` |
| `prune` (on by default) | Deletes empty leaf nodes, so sockets such as `SOCKET_light` vanish. The CLI has no keepLeaves option | `--prune false` when the file has sockets or empty pivots, then check with `--expect-nodes` |
| Unused skin | An armature whose bones only parent rigid parts loses its skin in `optimize`, so `roundtrip.py` reports no armature. The joint nodes survive and still pose | Assert node names with `--expect-nodes`, not `--expect-joints` |
| `instance()` with any animation in the file | Instancing silently skipped | Use linked duplicates with `export_gpu_instances` |
| meshopt quantization | Geometry is Int16 with the scale in the node matrix, so object-space shader code and naive bounding boxes are wrong | Read sizes through node transforms (`check_glb.mjs` does) |
| `NODE_SKINNED_MESH_NON_ROOT` validator warnings | Shown after optimising with `--flatten false` | Blender's raw export already has them (8 on the MPFB body). three.js ignores the skinned mesh's node transform, so leave them |
| Skins split by `optimize` | One Blender skin becomes one skin per mesh (9 for the stock body). Works in three.js, untested in engines | Check joint count per skin with `check_glb.mjs` |
| Morph normals not exported | Lit seams and dark mouths on morphs in three.js | `export_morph_normal=True` |
| Clearcoat roughness | Blender 5.3 exporter omits clearcoat roughness, three.js reads 0 | Accept or set it in JavaScript |
| `diffuse_transmission` | Neither the Blender 5.3 exporter nor three.js r187 GLTFLoader supports it | Fake subsurface with sheen and a baked tint |
| Drivers | Not exported | Keyframe actions or drive a named pivot from JavaScript |
| Image textures with no UV layer | Broken UVs in the GLB | `validate.py --require-uv` before export |
| Normal map through a Bump node | GLTFLoader refuses the whole file in WebP mode | Wire the normal map directly for export |
| Geometry Nodes instances | Exported GLB holds only the base mesh, exit 0, no warning | `export_gn_mesh=True` (default off). Add `export_gpu_instances=True` for `EXT_mesh_gpu_instancing`. See `environments.md` |
| `gltf-transform resample` after `optimize` | File grows (1.01 MB to 7.43 MB): it decodes meshopt | `optimize` already resamples. Export with `export_optimize_animation_size=True`, then `optimize` once |
| Node names with `:` | `getObjectByName("mixamorig:Hips")` returns undefined | GLTFLoader strips `[ ] . : /`: use `mixamorigHips` |
| Ambient occlusion baked but missing | No `occlusionTexture` in the GLB | Wire AO into a `glTF Material Output` group's `Occlusion` input (`bake_maps.py --rebuild-material`). See `texturing.md` |
| No tangents with a normal map | Validator warns `MESH_PRIMITIVE_GENERATED_TANGENT_SPACE` | `export_delivery.py --tangents`, triangulate first |
| `THREE.Clock` in r187 | Console warning "This module has been deprecated", failing the zero-warnings check | Use `THREE.Timer` with `timer.update(timestamp)` per frame (the viewer template does) |
| Kenney kit GLBs | Models render flat or glowing | They use `KHR_materials_unlit`. Rebuild as Principled materials (`sourcing.md`) |
| An unlit material wanted straight from Blender | Plain Emission or Principled emission exports lit, with only `emissiveFactor` | The 5.3 exporter has no unlit option. It writes `KHR_materials_unlit` when the material output is a Background node, or a Mix Shader driven by Light Path "Is Camera Ray", with or without an image texture, and Godot 4.7.2 reads that as unshaded. Alpha is not carried (a Transparent mix stays `OPAQUE`), so materials that need alpha keep the gltf-transform step (`baked-lighting.md`). Tested 2026-12-08 |
| Baked meshes exported with `export_normals=False` | A custom shader that reads `normal` gets NaN: the mesh renders opaque and dark (seen on a glass shader, alpha NaN) | For flat faces derive it in the fragment shader: `normalize(cross(dFdx(vWorld), dFdy(vWorld)))`. Otherwise export normals for that mesh |
| Texture alpha on foliage | Blender writes `alphaMode` BLEND for a texture alpha link: sorting artefacts on twig cards | Patch the material to MASK with cutoff 0.5 after export |
| Lossy WebP on normal or direction atlases | Normals moved by about 10 degrees on average at quality 92 | Keep those lossless and compress only colour (`baked-lighting.md`) |

## Colour and lighting parity

- Use AgX on both sides: Blender view transform AgX, three.js `THREE.AgXToneMapping`. Exposure depends on which Blender rig you match: the viewer default 1.6 matched an area-light render sheet produced by this skill's vendor scripts, while 0.9 matched `review_render.py --mode material`. Pick the rig, sample the same surface in both, and set `?exposure=` until they agree within a few sRGB units.
- AgX desaturates painted colours. Tune albedo against the reference under the review lights by sampling pixels, not by eye.
- Exposure fixes brightness, not saturation. The viewer's `RoomEnvironment` fill made a textured drill more saturated than its Blender render at every exposure tried (blue channel 88 against 66). Report the remaining difference as a measurement. For scenes, light three.js with the same HDRI (`environments.md`).
- three r186 deprecated `PCFSoftShadowMap`: in r187 it still exists but logs "PCFSoftShadowMap has been removed. Using PCFShadowMap instead." Use `PCFShadowMap`, which honours `shadow.radius`.
- EEVEE in Blender 5.3 ignores `is_shadow_catcher`: composite a contact shadow from two renders if a render needs one.
- Baked, unlit content has the same linear radiance on both sides, so only the tone mapping differs: three's AgX at exposure 0.88 matched Blender's AgX at 0 EV on a grey probe. The baked-scene method and its diff gates are in `baked-lighting.md`.

## Browser check

Serve the project root, with the viewer template copied into the project (for example `viewer/`), because its import map points at `/node_modules/three/`. The skill folder lives outside the project and cannot be served from there. Playwright screenshots land in the session's working folder: move them into the asset's `review/` folder. `browser_console_messages` with `all: true` includes messages from earlier pages, so read only those since the last navigation. Playwright caches ES modules across navigations: add a query parameter to the page URL and confirm `window.__viewer.renderer.toneMapping` equals AgX before judging colour. The query parameter only refreshes the page itself: modules it imports stay in the disk cache, even across `browser_close`, when the server sends no cache header (`python3 -m http.server` sends none). Serve with `python3 <skill>/scripts/serve_nostore.py ROOT` and clear the old cache once through CDP `Network.clearBrowserCache` (from the Playwright MCP: `browser_run_code_unsafe` with `const s = await page.context().newCDPSession(page); await s.send('Network.clearBrowserCache');`). A pass needs: `__viewerStatus.loaded` true, `error` null, triangle count within the tier budget, zero console errors and warnings, and a screenshot that matches the Blender render from the same angle.

Screenshots: Playwright and chrome-devtools both refuse to write outside their own workspace roots (the asset's `review/` folder and `/tmp` were refused). Save into the session folder or take the inline image, then move the file. Read `renderer.info.render` after one frame with shadows off, because the shadow pass doubles `calls` and `triangles`. In a scene the visitor can look around, read it at several views including steeply down, not only the start view.

Viewport and pixel ratio: CDP `Emulation.setDeviceMetricsOverride` under Playwright is unreliable (ignored for a 390 px phone test, honoured for a pixel ratio 2 test on 2026-12-05). `page.setViewportSize` always works and gives pixel ratio 1. After either, read back `innerWidth` and `devicePixelRatio` before measuring. `page.tap` needs a context with `hasTouch`: use `click`.

Accessibility scans that launch their own headless Chrome may never get a WebGL context, so a page that waits for the scene never reaches its ready state there. Audit the loading and overlay states, and check the ready state's controls by hand.

## Engine variant (Godot, Unity)

The web GLB does not load in Godot. Export a second file for engines. Checked 2026-12-04 against Godot 4.7.2-stable source and the glTFast 6.21 feature table:

| Feature | three.js r187 | Godot 4.7.2 | Unity glTFast 6.21 |
|:--|:--|:--|:--|
| `EXT_meshopt_compression`, `KHR_mesh_quantization` | Yes (MeshoptDecoder) | No: the importer refuses any file whose `extensionsRequired` lists an unsupported extension (`modules/gltf/gltf_document.cpp`) | Yes, meshopt via its companion package |
| `KHR_draco_mesh_compression` | With DRACOLoader | No | Yes, via Draco for Unity |
| `EXT_texture_webp` | Yes | Yes | No |
| `KHR_texture_basisu` (KTX2) | With KTX2Loader | Yes | Yes, via KTX for Unity |
| `EXT_mesh_gpu_instancing` | Yes | Not in its supported list | Not checked |
| Clearcoat, sheen, transmission | Yes | Not parsed (file loads, effect dropped) | Clearcoat yes, sheen and transmission approximated |
| `KHR_materials_emissive_strength` | Yes | Yes | Not supported |

Engine file recipe: raw Blender export with no meshopt, Draco or quantization, PNG or JPEG textures (Godot 4.7.2 decodes embedded KTX2 back to PNG on import and stores it uncompressed, so KTX2 gains nothing there; set the BC7 importer defaults in `realistic-game.md` instead, or normal maps import as BC1), instances realized, core PBR materials plus emissive strength. Keep morph normals on. Run `gltf-transform validate` on it, and when it matters, import it into the engine itself: this table comes from source and docs, not an engine import test. Not yet checked: how Godot and glTFast treat the one-skin-per-mesh split that `optimize` produces (the engine file skips `optimize`, which avoids the question).

Engine-side notes from the 2026-12-04 research, not checked by hand: Godot sets looping for clip names containing `-loop` or `-cycle`. glTFast plays clips through the legacy `Animation` component at runtime, and Unity blend shape weights run 0 to 100, not 0 to 1.

## Budgets (starting points, adjust per project)

| Use | Triangles | Textures | GLB size |
|:--|:--|:--|:--|
| Small web prop | under 5k | none or one 1K set | under 300 KB |
| Hero web prop | under 30k | 2K base colour, 1K others | under 3 MB |
| Web character | under 60k with morphs | 2K | under 5 MB |
| Landing page scene total | under 100k | shared atlases | under 3 MB before decoders |
| Explorable baked scene (the lookout's agreed budget) | under 600k rendered, under 150 draw calls | 4096 px baked atlases | under 25 MB with audio, 60 fps |
