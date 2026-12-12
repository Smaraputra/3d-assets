---
name: 3d-assets
description: "Use when making, sourcing, generating, cleaning up, texturing, rigging, rendering, optimising or checking any 3D asset or scene - props, characters, stylized heads, environments, materials, animation - for three.js and the web, Blender renders or video, or game engines. Also use for image-to-3D or text-to-3D (Tripo, SPAR3D, TRELLIS, Meshy), CC0 model libraries (Poly Haven, Quaternius, Kenney), MPFB or MakeHuman, headless Blender bpy scripts, GLB or glTF export, and when a model looks wrong, is too heavy, breaks on export, or must match a reference image or a person's likeness."
license: MIT
compatibility: "macOS for the Tripo key (read from the login keychain only), Blender 5.x for the bpy scripts, Python 3, and Node for scripts/check_glb.mjs. Tripo, SPAR3D, cloud scanning and other paid or account-gated services are optional and never required."
metadata:
  author: "Smaraputra"
  version: "1.0.0"
---

# 3D assets

Produce each asset from the cheapest source that passes its gates, and pass every gate on measured evidence: numbers from the scripts plus renders you look at. A model that "looks fine" in one render has not passed anything.

`SKILL` below means this skill's folder, wherever it is installed. Blender scripts run as `blender --background --factory-startup --python-exit-code 1 --python SCRIPT -- ARGS` unless noted.

## Privacy and money rules

These hold under deadlines, existing credit and "I trust you".

1. **A photo or scan of a person's face never leaves the machine** unless the user, in this conversation, says yes to sending *that* image to *that* named service. General permission ("use whatever works", "I trust you", "fastest way possible", a key in the keychain) is not that yes. Without it, offer the on-device route (`references/characters.md`) and ask one question naming the photo and the service.
2. **Paid steps** (rungs 6 and 7 in `references/sourcing.md`) run only when the user named the paid service for this task, or a free rung failed a gate and you say which gate. Always pass a spend cap: `tripo_generate.py --max-usd N` refuses to run without one.
3. **Non-face images** may go to a paid generator once rule 2 allows it. Prepare them with `prep_image.py` first, which strips metadata.
4. **No default-on telemetry.** `npx skills`, `tripo-cli` and `ahujasid/mcp-for-blender` send usage data unless disabled. Set `HF_HUB_DISABLE_TELEMETRY=1` for Hugging Face downloads.
5. **Record provenance.** Every asset gets `<name>.provenance.json` (or a row in the project ledger): source, licence text or terms URL, SHA-256 of downloads, money spent, and exactly what left the machine.

| Thought | Reality |
|:--|:--|
| "The user said use whatever works" | That covers tools, not sending their face to a company. Ask the one question. |
| "It's only one selfie, and it's a demo" | A face photo uploaded to a generator cannot be recalled. Tripo's terms make no deletion promise. |
| "There's credit already, so paying is approved" | Credit pointed at for this task is approval for this task. Credit noticed in the keychain is not. |
| "The free model is slow, skip to paid" | Slow is not a failed gate. Try the free rung or ask. |

## Route the source

Pick the asset class, then follow `references/sourcing.md` for licences, prices and the local model table.

| Asset class | First | Then |
|:--|:--|:--|
| Hard-surface prop, hinged or exact dimensions | CC0 match | Scripted bpy from the reference (route A) |
| Organic prop, sculpted detail | CC0 scan | Image-to-3D (route C), local before Tripo |
| Stylized or realistic human | MPFB2 (route D) | Paid fit tools only after a measured failure |
| Creature or non-human character | CC0 or scripted blockout | Tripo with auto-rig, when the user allows paid steps |
| Environment, terrain | CC0 kits plus geometry nodes | Poly Haven HDRI and textures |
| Materials | Poly Haven, ambientCG | Procedural shader, baked with `bake_maps.py` |
| Humanoid animation | Quaternius UAL (CC0) | Hand-keyed actions. Never Mixamo in automated steps |

## Tiers and gates

Choose the tier at the start and say it. When unsure, go one up.

| Gate | Quick (internal placeholder) | Standard (shipped prop, scene piece) | Hero (character, close-ups, client work) |
|:--|:--|:--|:--|
| Brief with scale, budget, views, inferred parts | 5 lines | Required | Full `asset-brief.md` (see `references/upstream/delivery-and-acceptance.md`) |
| Silhouette vs reference: `compose_review.py --measure` (IoU after box alignment) and, for orthographic sheets, `world_gate.py` (scale and placement) | Look only | IoU at least 0.85, band widths within 5 percent | IoU at least 0.90, bands within 3 percent, proportions within 2 percent |
| Mesh: `validate.py` exit 0 with `--budget-tris` (and `--require-uv` when textured) | Required | Required | Required, plus wire render |
| Materials under moving light: `review_render.py --mode material --turntable 12` | No | Required | Required, plus greyscale at gameplay size |
| Rig (if it moves): extreme-pose renders, `validate.py` weights | Bones only | Every pivot posed once | Every pose in the brief |
| Export: `check_glb.mjs` budgets, `gltf-transform validate`, `roundtrip.py --expect-height` | Required | Required | Required |
| Browser: viewer loads, AgX confirmed, 0 console errors, screenshot matches render | Required for web | Required for web | Required for web |

Band-width tolerances are fractions of subject height, as `world_gate.py` reports them. `world_gate.py` and `compose_review.py` always exit 0, and piping `validate.py` into `grep` hides its exit code, so read the numbers and the exit status, not the absence of an error. Budget triangles on the delivery collections (`LOW,RIG_DEF,SOCKETS`): `ALL` also counts REF helper meshes.

Write mismatches as measurements ("shade 8 percent too wide", "IoU 0.81 front"), fix constants in the build script, rerun the phase. Upstream tolerances and the phase-by-phase method are in `references/upstream/` (from `majidmanzarpour/blender-game-skills`, MIT).

## Scripts

| Script | Use |
|:--|:--|
| `SKILL/scripts/vendor/init_master.py` | Master .blend: units, collections REF, HIGH, LOW, RIG, EXPORT, reference planes at real scale, game camera |
| `SKILL/scripts/vendor/build_template.py` | Template for numbered, rerunnable build scripts (`build/02_blockout.py` and so on) |
| `SKILL/scripts/vendor/review_render.py` | Clay, silhouette, wire, checker, material renders from fixed views or a reference-matched camera, turntables |
| `python3 SKILL/scripts/vendor/compose_review.py --measure` | Compare sheet and silhouette numbers against a reference image (needs Pillow, use system `python3`) |
| `SKILL/scripts/vendor/world_gate.py` | World-registered silhouette IoU against an orthographic matte |
| `SKILL/scripts/vendor/validate.py --collections ALL` | Topology, transforms, UVs, weights, tri budget. `ALL` checks every scene object, otherwise name collections. Geometry Nodes instance triangles count toward the budget (`TRIS total=` line) |
| `SKILL/scripts/vendor/bake_maps.py` | HIGH to LOW bakes: normal, AO, base colour, roughness, metallic. Extrusion and ray distance scale with the LOW object (check the printed `RAYS` line), `--cage`, `--pack-orm` with `--rebuild-material` wires ORM and glTF Occlusion. CPU by default. Base colour bakes through Emission (metals bake correctly since 2026-12-12). Baked image paths are saved relative to the .blend. Bake onto fresh unique UVs, never stacked source UVs |
| `SKILL/scripts/vendor/export_delivery.py --collections ALL` | GLB or FBX with `asset-manifest.json` (relative paths). `ALL` skips REF, HIGH, RIG_CTRL and view-excluded collections (instance sources). `--tangents`, `--gn-instances`, `--gpu-instances`, `--animation-mode NLA_TRACKS`, `--optimize-animation` |
| `SKILL/scripts/vendor/roundtrip.py` | Re-import an export, report meshes, bones, clips, height (rest pose, posed height reported too), render a check |
| `SKILL/scripts/vendor/el4cteo/*.py` | Mesh QA (`qa_check.py`), texel density and UV packing, Rigify rig, bind, rig check, stress poses, loop check, bake to the game skeleton. Each has known faults to work around: read "QA, rigging and animation scripts" in `references/characters.md` first |
| `SKILL/scripts/import_generated.py` | Normalise a generator, scan or library mesh (axis, scale, origin, islands, decimate or remesh) into HIGH and LOW. `--source library` keeps every island. Removed islands and an unset facing are printed |
| `python3 SKILL/scripts/prep_image.py` | Crop, square and strip metadata from a reference image before image-to-3D |
| `python3 SKILL/scripts/tripo_generate.py` | Tripo image-to-3D with keychain key, spend cap, face gate and provenance |
| `node SKILL/scripts/check_glb.mjs` | GLB report and budget assertions (run from a project with `@gltf-transform/core` installed). `--max-tris` checks rendered triangles, counting node reuse and `EXT_mesh_gpu_instancing` |
| `python3 SKILL/scripts/serve_nostore.py ROOT [PORT]` | Static server for browser checks that sends `Cache-Control: no-store`, so edited modules are never served stale |
| `SKILL/scripts/make_lods.py` | Blender: `<NAME>_LOD1`, `_LOD2` next to every `_LOD0` in LOW by Collapse decimate (`--ratios 0.5,0.2`), modifiers, vertex groups and parent kept, rerunnable |
| `SKILL/scripts/ktx2_delivery.sh IN OUT` | Web GLB: KTX2 per slot (UASTC normal and ORM, ETC1S colour), `--size`, `--data-size`, `--small GLOB --small-size`, then meshopt with the safe flags and validate. `--engine` skips meshopt. Needs KTX-Software 4.4+ |
| `python3 SKILL/scripts/normal_error.py` | Angle error of a delivered normal map (PNG, JPEG, WebP, KTX2) against its source, `--uv-mask GLB` to count only rendered texels, `--metric xyz` (web) or `xy` (Godot). Gate: mean 2, p99 8 degrees |
| `node SKILL/scripts/arm_occlusion.mjs IN OUT` | Wire a packed ARM or ORM map's red channel as glTF occlusion, skipping maps whose red channel holds no AO |
| `node SKILL/scripts/fix_tangents.mjs IN OUT` | Replace zero-length tangents so the glTF validator passes |
| `python3 SKILL/scripts/polyhaven_fetch.py` | Download one Poly Haven model, texture or HDRI at one resolution, MD5-checked, with `polyhaven.json` for provenance and a free-disk floor |
| `python3 SKILL/scripts/hdri_sun.py HDR` | Sun azimuth, elevation, light share and three.js direction of an equirectangular HDRI. `--clip OUT.hdr` writes a sun-clamped copy for the image-based light of three.js and Godot (`references/realistic-game.md`) |
| `SKILL/scripts/restyle_lowpoly.py` | Blender: snap library meshes to one shared palette (one flat material per colour, per face, OKLab distance), armatures, weights, shape keys and clips untouched. Exit 2 when a face lands further than `--max-delta` (`references/lowpoly-style.md`) |
| `SKILL/assets/viewer/` | three.js viewer template with AgX, light rig, KTX2, LODs and `window.__viewerStatus`. `?clip=NAME` plays a clip, `?t=SECONDS` pauses at a time, `?hdri=URL&sun=N` lights with an HDRI, `?lod=N` forces a level (README lists all) |

## Routes

**A. Scripted model from a reference.** Brief, then `init_master.py` with the reference images (its capsule, door and camera defaults suit a 1.8 m character: pass smaller values for props), then numbered build scripts based on `build_template.py` (import it as a module and set `bt.PHASE` and `bt.OWNER_TAG` per phase rather than copying 600 lines): blockout (silhouette gate), forms, topology (`validate.py`), materials (turntable), rig if it moves, export. Measure constants from the reference and comment each with the view it came from or `# inferred`. Mattes for `world_gate.py` must keep real gaps (between parallel bars, under arms): threshold the background colour, never flood-fill the subject, and erase ground lines, labels and rulers. A filled gap cost two wasted iterations in testing. When the reference views disagree, record the conflict and which view won. The silhouette gate counts on orthographic views (`world_gate.py`, which also catches scale and placement). A perspective concept with an unknown camera is matched with `--ref-cam` and its IoU is reported, not gated. Hinged props: one armature bone or named pivot empty per joint, rigid parts bone-parented (no weights), a short keyed action per joint at its limits, and `check_glb.mjs --expect-nodes` for those names after optimising.

**B. Library asset.** Download into a fresh empty folder, record licence and SHA-256, import with `import_generated.py --source library` (it keeps small real parts such as screws), check the front render and pass `--forward-yaw=90`, `=-90` or `=180` until the subject faces the front camera, validate with `--collections LOW` (HIGH and LOW start as copies), restyle materials to the project palette, then the export gates.

**C. Image-to-3D.** `prep_image.py`, then the local model (`references/ai-generation.md`) or `tripo_generate.py` within the rules above. Import the result with `import_generated.py`, fix scale against the brief, decimate or remesh to the budget, re-bake if remeshed, then the same gates as route A. Single-image generation invents the back: list it as inferred.

**D. Characters.** `references/characters.md`: MPFB body, scripted hair and brows, ARKit keys, and the agreed likeness route.

**E. Baked-lighting scene.** `references/baked-lighting.md`: Cycles light bakes for an unlit web scene, glass, reference renders and the two diff gates, impostor forests, terrain from elevation data.

Before exporting for the web or a game engine read `references/web-delivery.md` (the web GLB does not load in Godot). When a Blender script fails on an API, read `references/blender-notes.md`, `references/upstream/blender-5-notes.md` and `references/upstream/blender-5x-api-changes.md`.

| Task | Read |
|:--|:--|
| UV unwrap, bake HIGH to LOW, PBR maps, ORM | `references/texturing.md` |
| Realistic game props: scan budgets, KTX2 slots, normal gate, LODs, Godot BC7 import, matching a sunny HDRI across three.js, Godot and Cycles | `references/realistic-game.md` |
| Flat low-poly style: shared palette, restyling library meshes, metal roles, faceted props and animals | `references/lowpoly-style.md` |
| Clips on a character, retargeting, NLA export | `references/animation.md` |
| Scenes, scatter, HDRI lighting | `references/environments.md` |
| Light baked into textures, lightmaps, window glass in Cycles, web against Blender diffs, impostor trees, real terrain | `references/baked-lighting.md` |
| Rendering a clip, turntable video or short | `references/video.md` |

Worked examples of what a passing run looks like per route: a hinged prop built scripted from a two-view reference (route A), a Poly Haven prop restyled to a project palette (route B), a crate with procedural wood baked HIGH to LOW (bake), a clearing scattered by Geometry Nodes (route E scatter), and Quaternius UAL clips retargeted onto an MPFB body (animation). Later runs measured a baked-lighting terrain vista (route E, passed its web gates, missed the tree silhouette gate, as `baked-lighting.md` records), a flat low-poly set of seven assets on one shared palette (`lowpoly-style.md`), and realistic game props from Poly Haven scans plus a scripted Hero sword, lit to match across three.js, Godot and Cycles (`realistic-game.md`).

## Report

Finish with, in order: tier and route, what matches with the gate numbers, remaining deviations as measurements, everything inferred, budgets used against the tier, money spent and what left the machine, files delivered with paths. Do not call an asset done while a gate for its tier is unmet.

## Common mistakes

- Judging silhouette or colour by eye from one render instead of `compose_review.py --measure` and a turntable.
- Adding detail before the blockout silhouette passes.
- Passing a face on silhouette IoU and proportion ratios alone. Both passed on a head that still scowled: hero faces also need close-ups against stock under raking light (`references/characters.md`).
- Running `gltf-transform optimize` with its defaults: `flatten`, `join`, `simplify` and `palette` are on, which merges parts, breaks pivots, renames materials and drops triangles.
- Shipping image-to-3D output without decimation: 800K triangles from TRELLIS or a dense Tripo mesh in a web page.
- Keeping `--texture-compress false` on a textured asset: it also switches off `--texture-size`, so 2K maps ship and the size budget fails.
- Exporting a Geometry Nodes scatter without `export_gn_mesh=True`: the instances vanish and the export still exits 0.
- Shipping the meshopt web GLB to Godot, which refuses it. Engines get their own export (`references/web-delivery.md`).
- Retargeting by rotation alone between rigs with different feet: soles sink or float by centimetres. Add the foot-contact pass (`references/animation.md`).
- Running `gltf-transform resample` after `optimize`, which decodes meshopt and grows the file.
- Baking with a cage extrusion wider than the gaps in the asset: rays hit the neighbouring part.
- Exporting shape keys without morph normals.
- Trusting a masked image diff without reading the share of pixels it kept: a constant mask excludes nothing and the gate still prints a number.
- Debugging the web page when the reference render is the wrong side. Hide the suspect object in both and diff again first.
- Baking a room with windows in Cycles without letting shadow rays through the glass: the interior gets no direct sun (`references/baked-lighting.md`).
- Passing an explorable scene on image diffs and start-view budgets alone. Drive every control in a browser and read triangles at the worst view.
- Downloading model weights or large libraries without checking free disk: keep a comfortable margin free afterwards (for example 20 GB). The floor applies to downloads, not to small jobs such as a Tripo call.
- Treating a vendor price or licence in these notes as current when money or a client is involved: re-check the page.
