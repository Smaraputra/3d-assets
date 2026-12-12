# Sourcing: where each asset comes from

Read this before choosing a source. Prices, licences and repository facts were checked on 2026-12-03 unless marked otherwise. Re-check any price or licence before money is spent or an asset ships to a client.

## Cost ladder

Try the rungs in order and record in the provenance file which rung produced the asset and why the earlier rungs were skipped.

| Rung | Source | Money | What leaves the machine |
|:--|:--|:--|:--|
| 1 | The project's own assets and scripts | 0 | Nothing |
| 2 | CC0 libraries (below) | 0 | Download requests only |
| 3 | Scripted modelling in Blender (bpy, geometry nodes) | 0 | Nothing |
| 4 | Parametric generators: MPFB2 for humans | 0 | Nothing |
| 5 | Local open-weight image-to-3D (SPAR3D, SF3D) | 0 | Nothing (one-time weight download) |
| 6 | Paid API: Tripo | About 0.20 to 0.75 USD per asset | The prepared input image |
| 7 | Paid tools for a specific failure: Faceform Wrap, KeenTools FaceBuilder, FaceIt | Licence fee | Depends on tool |

Rung 6 and 7 need the user's go-ahead for the task (see SKILL.md). A free rung that was tried and failed a gate is the other valid reason, and the report names the gate it failed.

## First source per asset class

| Asset class | Try first | Then | Avoid |
|:--|:--|:--|:--|
| Hard-surface prop (furniture, tools, lamps, vehicles) | CC0 match if one fits the style | Scripted bpy from a reference (exact dimensions, clean topology, named pivots) | Image-to-3D for anything with hinges or exact dimensions: it fuses parts and invents joints |
| Organic prop (food, figurines, rocks, plush) | CC0 scan (Poly Haven) | Local image-to-3D, then Tripo | Hand-modelling scales, folds or sculpted detail in bpy |
| Stylized character | MPFB2 body plus scripted style pieces (this repo) | Tripo for non-human creatures, with rig check | Uploading anyone's face photo |
| Realistic human | MPFB2 plus a local scan for likeness | Paid fit tools only after a measured failure | Cloud scanning without the user's yes |
| Environment and terrain | CC0 kits (Kenney, Quaternius) plus geometry nodes | Poly Haven HDRI and textures | Image-to-3D for whole scenes |
| Materials and textures | Poly Haven, ambientCG | Procedural Blender shaders, baked | AI texturing before a concrete gap exists |
| Humanoid animation | Quaternius UAL (CC0) on a matching rig | Hand-keyed Blender actions | Mixamo in any automated step |

## CC0 and permissive libraries

| Library | Licence | API | Notes |
|:--|:--|:--|:--|
| Poly Haven (models, textures, HDRIs) | CC0, assets never need attribution | Yes, `https://api.polyhaven.com`. Free for any use. Building on the live API (for end users) needs a "Powered by Poly Haven" credit | Filter to 1K or 2K files: 8K EXRs fill the disk. Recipe below |
| ambientCG (PBR materials) | CC0 | Yes: `https://ambientcg.com/api/v2/full_json` and `/api/v3/assets` both answered on 2026-12-04 | Cache metadata, throttle downloads |
| Kenney (low-poly kits) | CC0, `License.txt` in each zip | No. The zip needs the asset page first (for its cookie), then `/download-link/<id>` with that page as Referer, then the signed URL. `<id>` is the hex of `assets/<slug>` (the page's `data-download-id`). A plain request returns 403 | Kits differ, so check `extensionsUsed` per kit. Nature Kit 2.1 (all 329 GLBs) uses `KHR_materials_unlit` with metallic and roughness 1 and no textures, so Blender imports it flat or emissive: rebuild as Principled. Car Kit and Watercraft Kit (all 96 GLBs, checked 2026-12-11) use no unlit, only `KHR_texture_transform`, and colour every part through one `Textures/colormap.png` atlas per kit, which `restyle_lowpoly.py` samples per face. Colour values are sRGB-like. `tree_detailed` carries a white `_defaultMat`. Do not use the Kenney name or logo to imply endorsement |
| Quaternius (models, Universal Animation Library) | CC0 1.0, quoted from the UAL Standard `License.txt` (2026-12-04) | No. itch.io flow, "No thanks, just take me to the downloads", no account or email | Standard (free): 15.9 MB, GLB and FBX only, 43 clips, no .blend. The paid Source version has the full set and .blend. Skeleton and retarget facts in `animation.md`. Some older packs use the Quaternius Asset License: read the pack page |
| Quaternius Ultimate Animated Animal Pack | CC0 per the quaternius.com pack page and each Poly Pizza model page (2026-12-11). The pack's own `License.txt` sits on Google Drive, which answered "Quota exceeded" on every try | Drive folder from the pack page, or one GLB per animal from Poly Pizza: the model page `https://poly.pizza/m/<id>` names its `static.poly.pizza/<uuid>.glb`, no token needed | 12 animals (two dogs, no cat). Each GLB about 1,900 tris, one skin of 46 to 51 joints, flat material colours, about 3 m tall as shipped (armature carries -90 degrees about X and scale 100). 12 clips plus 12 `AnimalArmature|` near-duplicates. Clips loop without a duplicate last frame, so `loop_check.py` reports false pops: do not run its `--fix` on them. Walk slides about 5 cm and dips 1.5 cm in the source |
| KayKit (Kay Lousberg) | CC0, `LICENSE.txt` in each pack (Adventurers 1.0 checked 2026-12-11; GitHub's licence API shows NOASSERTION because it cannot parse the file) | No. GitHub mirrors `KayKit-Game-Assets/*-1.0` serve single files via raw URLs pinned to a commit | Adventurers Knight: 6,952 tris with all attached gear, 41 joints, 76 clips, one 1024 px palette atlas texture |
| Quaternius Medieval Village MegaKit, Standard | CC0 1.0, `License_Standard.txt` in the zip (2026-12-11) | No. itch.io: the upload POST rejects hand-built keys, so click the real Download button in a Playwright browser (it saves to `.playwright-mcp/` in the session's folder) | 161 MB zip, 176 models in FBX, glTF and OBJ. Textured PBR (brick, plaster, wood trims with normal maps), not flat colour: restyling strips that detail |
| Poly Pizza | Mixed CC0 and CC-BY 4.0 per asset | The API needs a token; single model pages and their static GLB URLs do not | Filter to CC0 when no attribution is wanted. The licence is on each model page (`"Licence":"CC0 1.0"`) |
| Blender Human Base Meshes (Stylized Head, Stylized Male by Julien Kaspar) | CC0 | No | Reference or partial wraps only, whole-head wraps collapse lid and lip loops |

Poly Haven download recipe: send a generic User-Agent such as `asset-fetch/1.0`, never a person's name or email. `/assets?t=models` lists models. `/info/<id>` gives `dimensions` in millimetres (Blender X, Y, Z). `/files/<id>` lists every resolution and format: a glTF is several files (`.gltf`, `.bin`, textures), all named under `gltf.<res>.gltf.include` with a URL and MD5 each, and the `.bin` URL can sit under another resolution's folder. Fetch all of them, check each MD5, then record SHA-256 in the provenance file.

Every downloaded asset goes into a fresh empty folder, gets its licence text and SHA-256 recorded in the provenance file, and is opened only by scripts that treat it as data (`blender --background --factory-startup`, never with auto-run scripts enabled).

## Local image-to-3D on Apple Silicon

Facts for an M4 Pro with 24 GB unified memory and no NVIDIA GPU.

| Model | Weights (Hugging Face API, 2026-12-03) | Licence | Mac support | Output | Verdict |
|:--|:--|:--|:--|:--|:--|
| SPAR3D (Stability) | 7.33 GB, gated: accept terms while signed in | Stability Community: free under 1M USD yearly revenue | Official, experimental MPS | UV-unwrapped GLB with base colour, roughness, metallic. Built-in triangle or quad remesh | First local choice |
| SF3D (Stability) | 4.03 GB, gated | Stability Community | Official, experimental MPS. Its README recommends CPU below 32 GB of memory | UV GLB, low poly | Second choice, slower here |
| TRELLIS.2-4B (Microsoft) | 16.24 GB | MIT (also needs gated DINOv3 and RMBG-2.0 with their own terms) | Community ports only (`shivampkumar/trellis-mac`, 519 stars, MIT). 512 mode reported at 24 to 30 GB peak | PBR GLB, dense (about 800K triangles) | Best quality, does not fit the free disk today |
| TripoSG (VAST) | 7.95 GB | MIT | Community MPS pull request | Shape only, no texture | Only for untextured shapes |
| Hunyuan3D 2.1 | 15 GB (MLX port) | Tencent Community: excludes EU, UK, South Korea | Community MLX | PBR in a second stage needing about 35 GB | Skip |
| Step1X-3D, official TRELLIS v1 | | | CUDA only (`nvdiffrast`) | | Not runnable here |

A third-party 8-bit TRELLIS.2 conversion (`appautomaton/trellis2-mlx-8bit`, 11.25 GB) had 0 downloads and an "other" licence on 2026-12-03. Do not use it without vetting.

Hugging Face downloads: set `HF_HUB_DISABLE_TELEMETRY=1`. The user runs `hf auth login` in their own terminal. Check free disk before any download and keep a comfortable margin free afterwards (for example 20 GB). If that cannot be met, stop and tell the user.

## Paid and hosted generation

| Service | Price checked | Ownership and training | Notes |
|:--|:--|:--|:--|
| Tripo API (`developers.tripo3d.ai`) | Image to 3D 0.20 to 0.30 USD, text to 3D 0.10 to 0.20, texture 0.10 to 0.30, retopology 0.10 to 0.40, auto-rig 0.25, retarget 0.10 per animation. Pay as you go from 1 USD | Terms (last updated July 11, 2025) section 5.2.2: paid users hold the rights to inputs and outputs, and Tripo "will not use Inputs and Outputs as training data". Section 5.2.1: Tripo keeps all rights to free-tier inputs and outputs | Use a paid balance only. No retention promise in the terms: assume uploads stay on their servers |
| fal.ai `fal-ai/trellis-2` | 0.25, 0.30, 0.35 USD at 512, 1024, 1536 | Training terms not checked | Raw dense mesh only, no retopology or rig |
| Meshy, Hyper3D Rodin, Tencent HY3D cloud | second-hand report only, not checked by hand | Meshy and Rodin require subscriptions for API access (Meshy Pro 20 USD per month, Rodin Business 120 USD per month per the report) | Not on the ladder |

Tripo is the paid rung because it is pay as you go, has a no-training clause for paid users, and offers the retopology and auto-rig steps that local tools on this Mac cannot do (the neural auto-riggers UniRig, MagicArticulate and RigAnything need CUDA).

## Free processing tools

| Step | Tool | Note |
|:--|:--|:--|
| Cleanup, decimation | Blender (merge by distance, delete loose, Decimate Collapse) via `scripts/import_generated.py` | Decimate keeps UVs. Voxel remesh discards them |
| Quad retopology | Blender QuadriFlow after a voxel remesh | Not deformation topology: faces and joints of hero characters need authored loops |
| UV unwrap | Blender `smart_project` or `unwrap` in edit mode | Operators need edit mode and selected faces, or `poll()` fails. Method choice and packing in `texturing.md` |
| Baking | Cycles selected-to-active via `scripts/vendor/bake_maps.py` | CPU by default: faster than Metal for 1K bakes here. If GPU is used, Metal only, since adding the CPU device doubles bake time |
| Rigging | MPFB2 for humans, Rigify metarigs or bone-parented parts for props and creatures | Mixamo terms forbid automation and ML use |
| glTF | gltf-transform (in the project), Khronos glTF-Validator | See `web-delivery.md` |

## Agent skill and MCP references

Read for ideas, not installed: `majidmanzarpour/blender-game-skills` (MIT, source of `scripts/vendor/`), `czlonkowski/blender-web-3d-skill` (MIT, web export traps), `arjun988/blender-skills` (MIT, 94 skills, too large to load), `CloudAI-X/threejs-skills` (MIT). The `npx skills` installer sends telemetry by default, so copy skill folders by hand. `ahujasid/mcp-for-blender` is GPL-3.0 with telemetry on by default: if ever used, set `DISABLE_TELEMETRY=true`. The official Blender Lab MCP has no telemetry and opens its socket only with `blender --online-mode`.
