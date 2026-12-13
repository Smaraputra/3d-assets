# Realistic game assets: scans, bakes, KTX2, LODs

Read before making a realistic (PBR, scanned or baked) prop for a real-time game in three.js or Godot 4.7.2. Every number here was measured in one realism proof round on 2026-12-12 (six Poly Haven props, a decimated treasure chest scan, a scripted sword and a lit courtyard) unless marked otherwise. Flat low-poly work is in `lowpoly-style.md`.

## Routes

| Source | Route | Example |
|:--|:--|:--|
| Poly Haven scan under the triangle budget | B: `polyhaven_fetch.py`, `import_generated.py --source library`, then the delivery below | `wine_barrel_01` 10,820 tris, `wooden_axe` 3,348 |
| Poly Haven scan far over budget | Decimate to LOW, fresh unique UVs, bake HIGH to LOW, then delivery | `treasure_chest` 103,330 to 9,999 |
| Nothing suitable in a CC0 library | A: scripted HIGH from an orthographic reference, baked to LOW | the realistic sword (R3) |

`polyhaven_fetch.py` verifies every file's size and MD5 against the API and writes `polyhaven.json` for the provenance file. Fetch 1K or 2K, never 8K. Poly Haven assets are CC0.

## Budgets that held

| Item | Value | Notes |
|:--|:--|:--|
| LOD0 | under 12k triangles for a hand-sized to barrel-sized prop | the six library props were 3,348 to 10,820 |
| LODs | ratios 0.5 and 0.2 of LOD0 (`make_lods.py`), and `--transfer-normals` whenever the normal map was baked against LOD0. Decimated scans need gentler ratios such as 0.6 and 0.35. Look at every level in the lit scene at its switch distance | the drill's LOD2 (585 tris) still read as a drill, faceting only at the chuck. The treasure chest's LOD2 at 0.2 tore the lid open, and without the normal transfer its panels showed light and dark wedges (2026-12-13) |
| Web GLB | under 3 MB with KTX2 and meshopt | all seven props 2.41 to 2.95 MB after the fixes below |
| Base colour | 2K, or 1K when 2K breaks the size budget | 1K held on the shield, bucket and lantern |
| Normal, ORM | 1K. Small parts 256 to 512 | shield clamps at 512, lantern glass at 256, chest ORM at 512 |
| Texel density | report px/m and the spread inside one prop (`el4cteo/texel_density.py`) | spreads of 1.05 to 3.86 shipped. Over 2x is worth a look, not an automatic fail |

## Two files per asset

The web GLB (KTX2 plus meshopt) does not load in Godot, and Godot gains nothing from KTX2. Ship two files.

**Web** (`ktx2_delivery.sh IN OUT --size 2048 --data-size 1024`): KTX2 per slot, then meshopt with `flatten`, `join`, `simplify` and `palette` off, then validate. Slot choices, all measured on the wood crate's 1K normal against its PNG (`normal_error.py`, degrees):

| Codec for the normal map | Mean | p99 | Bytes | Verdict |
|:--|--:|--:|--:|:--|
| UASTC level 2 | 0.71 | 5.42 | 808 KB | pass |
| UASTC with RDO lambda 0.25 (`ktx create`) | | 5.74 | 675 KB | pass. Lambda 0.5 and above failed p99 |
| ETC1S | 8 | 67 | | fail |
| Lossy WebP | 4.94 | 37 | | fail |

So: UASTC level 3 for normals (level 2 left the shield body at 2.04 / 8.11 and the fire pit at 1.96 / 8.07, level 3 passed both for 0.3 percent more bytes), UASTC level 2 for occlusion and metallicRoughness, ETC1S for base colour and emissive. gltf-transform 4.5.1 never applies UASTC RDO to slots matching `*normal*`, and skips textures that are already KTX2, which is how `--small GLOB --small-size N` encodes chosen textures smaller first. A small-pass glob is matched against texture names: `*orm*` also matches `..._normal`, so name the texture fully (`*Chest_orm*`).
In the browser (three r187 on Apple silicon) ETC1S transcoded to ETC2 (format 37492) and UASTC to ASTC 4x4 (37808). gltf-transform needs KTX-Software 4.4.0 or later on PATH (`ktx`). On macOS there is no Homebrew formula: install the signed release package.

KTX2 is larger to download than WebP or JPEG and far smaller on the GPU: the drill's 2K JPEG maps decode to 22.4 MB of VRAM each (about 67 MB for three), against 3.5 MB for its 1K KTX2 set.

**Engine** (Godot): the raw Blender export with PNG or JPEG textures, no meshopt, plus the AO and tangent fixes below. Godot 4.7.2 unpacks embedded KTX2 to PNG on import and stores it lossless (RGBA8), so KTX2 saves no VRAM there. Its default VRAM import gives BC1 for normal maps, because a headless import never detects normal maps: mean 5.76, p99 45.9 degrees. Put this in `project.godot` and every texture imports as BC7 (format 22):

```ini
[importer_defaults]

texture={
"compress/high_quality": true,
"compress/mode": 2
}
```

Measured on the same normal (xy, which is all Godot reads): BC7 mean 0.64 to 0.70, p99 5.3 to 6.0. `normal_map=1` without high quality gives BC5 (mean 1.00, p99 8.85). Godot builds its own LODs on import (`meshes/generate_lods`, on by default: barrel 10,820 to 5,410 to 174), so the engine file ships LOD0 only.

## Gates beyond the standard ones

| Gate | Tool | Limit |
|:--|:--|:--|
| Normal map survives compression | `normal_error.py --ref SRC.png --glb OUT.web.glb --uv-mask LOD0.glb --metric xyz` | mean 2, p99 8 degrees, on texels inside the UV triangles |
| Normal per material for multi-material library assets | the same with `--material NAME` and that material's source map | |
| Tangents present and unit length | `export_delivery.py --tangents`, then `fix_tangents.mjs`, then `gltf-transform validate` with 0 errors and 0 warnings | |
| Godot import | copy the engine GLB into a project with the BC7 defaults above, `godot --headless --import`, 0 warnings, read each texture's format | format 22 |
| Look under an HDRI | the viewer with `?hdri=`, compared against the untouched source asset in the same viewer | |

`--uv-mask` matters on baked atlases: unmasked, every padding texel counts. Pass an un-optimised GLB (the LOD0 export) as the mask source.

## Traps that cost a round

| Trap | Symptom | Fix |
|:--|:--|:--|
| Poly Haven glTFs ship an `_arm` map (R = AO) but wire only metallicRoughness | AO is lost in every engine | `arm_occlusion.mjs`. It checks the red channel first: the kite shield's `_arm` red channel is empty (mean 0.007), and wiring it turned the shield black. Real AO channels measured 0.50 to 0.79 |
| No tangents in the export | Validator warning `MESH_PRIMITIVE_GENERATED_TANGENT_SPACE`; three.js falls back to screen-space derivatives | `--tangents` |
| Zero-length tangents on zero-UV-area triangles | Validator error `ACCESSOR_VECTOR3_NON_UNIT` (lantern from Blender, barrel after `gltf-transform tangents`) | `fix_tangents.mjs` |
| `bake_maps.py` base colour through the Diffuse Colour pass | Every metal bakes black (that pass is base colour times 1 minus metallic) | Fixed 2026-12-12: base colour bakes through Emission |
| Bake onto the source UVs of a decimated scan | Parts with stacked UVs bake wrong. The chest's lock plate came out glossy black although only 0.3 percent of the source UVs overlapped | Fresh unique UVs on LOW (Smart UV Project, then a concave pack) and a full re-bake |
| About a thousand tiny UV islands packed tightly | KTX2 normal fails only at island borders: chest 952 islands (UV-connected faces, `texel_density.py` reports 3,566) about 1 px apart at 1K, interiors p99 6.99, border ring p99 20.9 | Few large islands from deliberate seams, gaps of at least 8 px at the delivered size (UASTC encodes 4x4 blocks). On the chest, re-packing the same islands with `pack_islands(margin_method="FRACTION", margin=16/2048)` left 0.7 percent UV coverage (against 64 percent at the tight pack), so it shipped with the deviation recorded instead |
| A forward axis guessed from the file | Props face sideways in the yard | Render `00_facing` and set `--forward-yaw` (the axe needed 90) |

## Lighting the check

`hdri_sun.py HDR` finds the sun in an equirectangular HDRI and prints its azimuth, elevation, share of the total light and a three.js direction. Measured: Poly Haven `courtyard` is overcast (sun share 0.022), `teutonic_castle_moat` has a hard sun (share 0.604, elevation 42.7 degrees). The viewer takes `?hdri=URL` (PMREM environment), `&bg=hdri` to show it, and `&sun=N` for a directional key light. With an HDRI the fill and rim lights are off. Metals take their colour from the environment: the treasure chest's iron bands read as brass under `courtyard` in three.js, exactly as the untouched source does, while Blender's studio rig shows dark iron. Compare against the source in the same viewer before blaming the pipeline.

## Matching a sunny HDRI across three.js, Godot and Cycles

Measured on a courtyard scene (eight props, `teutonic_castle_moat`), scored against a Cycles render as the mean absolute log of the linear-luminance ratio over 8 hand-picked regions (0.05 is about 5 percent per region):

| Step | Why | Numbers |
|:--|:--|:--|
| Cycles reference with the HDRI only, no lamp | The HDRI sun casts the true shadows | 256 samples on Metal, about 5 minutes for 1280 x 800 |
| Orient the sky per renderer | Equirect lookups differ | three.js and Cycles none, Godot 4.7.2 `sky_rotation` (0, +90, 0). Prove it with a camera looking along the sun direction: the disc must sit at the image centre |
| `hdri_sun.py HDR --clip SKY_sunclip.hdr --clip-max 10` for the image-based light of three.js and Godot | Their environment light is not occluded, so the HDRI sun inside it lights shadows as strongly as sunlit ground (three.js shadows 0.30 against 0.04 to 0.05 in Cycles). The directional light carries the sun instead | 294 pixels clamped, 59.9 percent of the light removed |
| three.js: sun 6.5, `environmentIntensity` 0.7 from the clipped copy, background the full HDRI, exposure 0.75 | three r187's AgX shows the same HDRI backdrop 30 percent brighter than Blender and Godot | score 0.83 to 0.067 |
| Godot, SDFGI off: sun 1.8, clipped sky, `ambient_light_sky_contribution` 0.75 with a black ambient colour | `ambient_light_energy` does nothing while the sky contribution is 1.0 | score 0.51 to 0.054 |
| Godot, SDFGI on: sun 2.0, clipped sky, `sdfgi_energy` 0.5 | SDFGI bounce lifts the shadows. SDFGI-on captures did not change when the sky was clipped | score 0.24 to 0.076, plus about 363 MB video memory |
| Godot sun shadow: `SHADOW_PARALLEL_4_SPLITS`, max distance 24 m, `shadow_bias` 0.02, `shadow_normal_bias` 0.3 | One orthogonal map with the default bias (0.1, normal 1.0) drops the shadow of anything lying within a few centimetres of the ground (a sword, an axe) and the inside of a fire pit ring. The score barely moved, so look at a close view | SDFGI-off score 0.054 to 0.038, 25 to 30 draw calls, no acne at these values |

These are calibrated values for one HDRI, not constants: rerun the sweep for another sky. Blender names Euler orders by the sequence of application, so a three.js or Godot `YXZ` rotation (matrix Ry Rx Rz) is Blender `"ZXY"`. Godot's cobblestones kept more texture contrast than Cycles and three.js (whole-frame grey difference 9 to 12 against 4 to 5), which is filtering, not light.
