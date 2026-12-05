# Baked lighting scenes for the web

Read before baking Cycles lighting into textures for an unlit three.js scene (an interior, a terrain vista, a diorama seen from one place), and before building the reference renders, diff gates or impostor forest that go with it. A worked example of this shape: a fire lookout cab over five terrain tiles from real elevation data, 49,700 impostor trees, 23.7 MB, 534k triangles at the start view, built by numbered rerunnable build scripts, one per step below.

Facts were measured on Blender 5.3.0 and three r187 on 2026-12-04 and 2026-12-05 (M4 Pro, 24 GB).

## Method

1. **One master blend, lit once.** Sun lamp plus the HDRI as world, rotated so the HDRI's own sun sits under the lamp. Clamp the HDRI's luminance for rays that are not camera rays, or its sun disc adds a second sun on top of the lamp. Check the rotation with a render aimed along the lamp direction instead of by eye (`build/01c_verify_lighting.py`, solved to 0.004 degrees).
2. **Bake UVs.** Objects with tiling materials get a second, non-overlapping UV map (the atlas). Terrain tiles use their own planar UV. Rasterise the atlas and count shared texels before baking (`texturing.md`).
3. **Bake light and colour apart.** Cycles `DIFFUSE` twice per target: the light with `pass_filter={'DIRECT', 'INDIRECT'}` at 64 to 384 samples, the colour with `{'COLOR'}` at 16. Denoise only the light (OIDN), then multiply. The denoiser never touches albedo detail. Keep the result as float EXR until the next step.
4. **Encode to 8 bit with a scale.** Per texture, `k = 0.95 / p`, where `p` is the 99.9th percentile of the brightest channel over the texels the UV islands cover (linear). Write `sRGB(linear * k)` as PNG and record `k`. Report the clipped share (0.06 to 0.09 percent here), the covered share and black texels for every texture.
5. **Export.** Join the meshes of each atlas, set the atlas as base colour, export from Blender with WebP textures. Keep glass as a separate mesh with its Principled transmission material. Add `KHR_materials_unlit` to every material without transmission with a short gltf-transform script (`build/06f_unlit.mjs`), then `gltf-transform meshopt` directly. `k` travels in a side file (`scene.json`), not in the GLB. The lookout exports these meshes with `export_normals=False` to save bytes, so no shader on them may read `normal` (`web-delivery.md`).
6. **Display.** GLTFLoader gives unlit materials as `MeshBasicMaterial`: set `material.color.setScalar(1 / k)` (the loader already marks the base colour map as sRGB). Find the glass by `material.transmission > 0` and give it a simple blended shader (`web/lib/glass.js`: output = reflection + background * transmittance). Render into a half-float multisampled target and tone map once with `OutputPass`, so glass and haze blend in linear light. With identical linear radiance, three's AgX at exposure `0.88 * 2^EV` matched Blender's AgX at film exposure `EV` on a grey probe. Use `logarithmicDepthBuffer` when the scene runs from centimetres to kilometres.

## Glass and other bake traps

| Trap | Symptom | Fix |
|:--|:--|:--|
| Cycles stops shadow rays at a Principled transmission BSDF | A room behind window glass bakes with no direct sun, and sky light reaches it only by chance bounces | Mix the BSDF with a Transparent BSDF on Light Path "Is Shadow Ray" (code below). Apply it in memory at bake and render time and never save it, so the export keeps `KHR_materials_transmission` |
| Principled Thin Wall used for the same purpose | The lit interior came out about 35 percent darker in a test render | Use the shadow-ray mix instead |
| Window panes modelled as single faces | Refraction bends camera rays once and never back: everything outside is magnified in reference renders (tens of pixels at 1600 px wide) | Hide the glass from the camera in every reference render, and hide it in the web capture too |
| Material override for a mask render | Glass becomes an opaque wall, so the mask is constant | Hide the glass from the camera after any helper that resets visibility |
| Coplanar, same-facing, overlapping faces | Dark acne squares in the bake | Find and remove them before baking (`build/02v_coplanar.py`) |
| Open-backed scans (cliff rocks cut at the back) | Seen from above, the inside faces show as a gap | Cap the boundary loop and repack the atlas (`build/06c_rocks_fix.py`) |
| Trees in the bake | Real trees are too heavy and impostors cast nothing | Instance a low-poly proxy (176 triangles) at every tree position with Geometry Nodes as a shadow and bounce caster. It is never a bake target and never exported |
| Blender's Python has no Pillow | `import PIL` fails inside Blender | Read PNG rasters in system `python3` and hand Blender an `.npz` |

```python
GLASS_T = 0.917   # set per glass: body transmittance * (1 - Fresnel loss). Here 0.955 * 0.96, the same value the web glass uses

def cycles_glass(material):
    nt = material.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output)
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    col = bsdf.inputs["Base Color"].default_value
    lp = nt.nodes.new("ShaderNodeLightPath")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (GLASS_T * col[0], GLASS_T * col[1], GLASS_T * col[2], 1.0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mix.inputs["Fac"])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[1])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
```

After any bake behind glass, look at the surfaces the sun should reach through it (the wall opposite a low sun, the floor under a glass roof) for sunlit patches with the frame's shadow pattern. No patches means the glass blocked the sun. Letting the sun in also costs time: the lookout bake went from 632 s to 968 s.

## Device and time

Scene bakes run on Metal, the reverse of the small-bake rule in `texturing.md`. At 1024 px and 16 samples the same terrain bake took 64.5 s on the CPU and 12.6 s on Metal with identical results (means within 2e-6).

| Target (4096 px, Metal) | Objects | Light samples | Time |
|:--|:--|:--|:--|
| Terrain tile, 1 m grid | 1 | 64 | 190 s |
| Three terrain tiles further out | 1 each | 64 | 63 to 122 s |
| Horizon tile (2048 px) | 1 | 64 | 17 s |
| Lookout cab and tower | 42 | 384 | 968 s |
| Summit rocks | 86 | 256 | 1,142 s |

The scene held 194,581 tree proxies (34.2 million instanced triangles) during these bakes. All seven targets took 43 minutes of bake time in total. The float EXR intermediates took 2.1 GB: check free disk first and delete them once the PNGs pass.

## Gates

Split the comparison in two, because a `DIFFUSE` bake has no specular and can never equal the full render.

| Diff (mean absolute sRGB, 0 to 255, same camera) | Measures | Lookout result |
|:--|:--|:--|
| Bake preview against beauty, both in Blender | What the bake lost | 6.7, the bake 4 to 7 levels darker |
| Web capture against bake preview | The delivery: export, `k`, tone mapping, camera | 4.7, p95 9 to 12, bias -0.6 to +2.1 |
| Web capture against beauty | The sum of both. Report it, do not gate on it alone | 8.3 |

The bake preview shows each baked texture as emission at strength `1 / k` in the master blend (`build/06d_reference.py preview`). Rules that each cost time when missing:

- **Give the page reference cameras.** A URL parameter per reference view (same eye, field of view and pixel size as the Blender camera) and one that switches off anything Blender lacks, such as haze. The diff script refuses images of different sizes.
- **Mask what cannot match.** Trees (impostors against real meshes) and sky are masked out with two Blender mask renders, the tree mask dilated 3 px. The diff script prints the share of pixels kept per view. Read it against one mask image you open: the share should be what that image shows as neither class (0.92 to 0.98 for the lookout's four views). A share of exactly 1.0 or 0 means the mask is broken and the gate measured nothing.
- **When the two renderers disagree, test the reference first.** Hide the suspect object in both and diff again. That one run took the lookout from 12.4 to 4.68 and named the glass. A UV-flip theory was ruled out the same way (flipping V gave 14.55).
- **Drive the page.** No image diff showed that the visitor could not move (the start point sat in a blocked floor cell) or that the compass overlapped the pause panel. Exercise every control in a browser: enter, walk each direction, pause and resume, mute, and the error state (point the page at a missing data folder).
- **Measure budgets at the worst view.** Read `renderer.info.render` and the frame time on a sweep (every 30 degrees of bearing at pitch 0, -30 and -60) and take the maximum, at device pixel ratio 2 as well as 1. The lookout draws 534,470 triangles at the start view and 596,816 looking 60 degrees down, against a 600k budget.
- **Name what no script judged.** Audio and anything without a Blender counterpart (the haze) go into the report as checks the user still has to make.

## Impostor forests

- **Atlas.** Hemi-octahedral, 8 x 8 frames of 256 px, baked orthographically from the full source tree: unlit albedo with coverage in alpha, plus object-space normals with depth in alpha (`build/03b_impostor_bake.py`, `web/lib/impostors.js`).
- **Compression.** Albedo as lossy WebP at quality 90 (about 2 of 255 error). Normals lossless: lossy WebP at quality 92 moved them by 9.9 to 10.6 degrees on average, so the 2.4 MB lossless file ships instead of the 0.96 MB lossy one.
- **Rendering.** One `InstancedMesh` of camera-facing quads per species and compass sector. Trees are bucketed into 12 sectors by bearing from the origin, and sectors outside the camera's field of view are hidden, which is valid because the visitor stays within a few metres of the origin: 49,700 trees cost 99,400 triangles, and the whole scene draws 18 calls at the start view.
- **Light units.** A Blender Sun of strength S on a diffuse surface equals a `THREE.DirectionalLight` of intensity S, so the impostor shader can use the bake's sun and sky numbers directly.
- **Limit to report.** Impostors do not shade themselves. Foliage matched a shadowless Blender render within 2.4 to 3.8 of 255 and was 12 to 16 lighter than the render with sun shadows. A per-tree sun visibility (three rays toward the sun, stored per instance) dims shaded trees: at 6 degrees sun elevation 83 percent of trees are fully shaded.
- **Silhouette gates on foliage.** Alpha-card trees thinned from a 4.2 million triangle source did not reach the 0.85 IoU gate at full resolution (fir 0.75 to 0.78, sapling 0.55 to 0.60 at 1024 px) while coverage stayed within 4 percent. IoU rose as the render shrank (fir 0.89 at 64 px). Measure at the pixel size the tree has on screen, report IoU and coverage ratio together, and take the miss to the user. Do not swap the gate quietly.

## Terrain from real elevation data

- USGS 3DEP is public domain (`build/fetch_dem.py`). Nest tiles of growing extent and grid size (128 m at 1 m, 2 km at 2 m, 8 km at 8 m and so on), each outer tile with a hole slightly smaller than the next inner tile and its overlap ring lowered, and apply the earth curvature drop to far tiles.
- Look at the DEM as a hillshade and as second differences before building on it. The 2 m tile here was a mosaic of two source datasets joined along a straight line with a median 5.1 m step.
- Terrain dominates the download: five tiles (410k triangle budget, four 4096 px textures and one 2048 px) made an 8.98 MB GLB out of 23.7 MB.
