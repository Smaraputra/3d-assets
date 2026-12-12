# Characters and faces

Read before building any human or humanoid character, a stylized head, or anything made from a person's photo or scan.

## Body

- MPFB2 2.0.18 (code GPL-3.0, assets and output CC0) builds a rigged human in Blender. A working example of this shape: 1.74 m stylized male, Mixamo-named rig with 52 bones, 52 ARKit face shape keys from the `faceunits01` pack, flat AgX-tuned palette, scripted clump hair and solid brows from `scripts/build_hair.py`, morph normals exported, GLB about 0.84 MB after meshopt with simplify off (59,106 triangles).
- The Mixamo-named rig has no eye or jaw bones. Add eye bones when gaze matters.
- MPFB head and eye scale targets only become visible at weights near 2.0 and 2.5, and the 2026-12-03 research refuted using them as the style step (they scale whole regions, they do not author cartoon forms such as lid shape or a simplified nose). Style comes from the authored style head S below, plus hair, brows and palette. Do not use the scale targets as the style step.

## Stylising an MPFB head by scripted warp

A scripted approach warps the MPFB head towards a style board with a smooth field: a global head scale and vertical warp, then local handles (eyes, bridge, nose, mouth, ears). Eyeballs move rigidly, and brows and hair follow by Surface Deform. Lessons from three rounds of iteration:

- MPFB macro modifiers (gender, age, proportions) are shape keys, not mesh data. Bake them into the basis first, then apply the warp to the basis and to every shape key's absolute coordinates, so the 52 ARKit deltas stay consistent.
- Hair and brow parameters in metres and the MPFB scale targets assume the stock head size. Rebuild or re-bind followers after the warp.
- Creases come from the warp's gradient, not from the target shape:
  - Make mask ramps at least 0.3 head units long, with the scale pivot below the foot of the ramp. A 0.1 ramp folded the jaw-neck line (det 0.17).
  - Mirrored eye handles must not overlap at the midline: give them a smooth left-right partition, or the bridge gets double height and depth scaling and cancelled width scaling, which pinches the nose.
  - Judge the handles by det f / det g1 (what the handles add on top of the global scale), not det f, because a 1.47 x 1.27 x 1.48 head scale alone gives about 2.75.
- Widen the lid opening with el -> atan(a tan el) about the eyeball centre. It is monotonic for any a. A bump-shaped lid shift stretched the lids 4.7 times.
- The face gates can all pass while the face looks wrong. Round 2 had 23 proportion ratios within 10 percent and IoU 0.888 front, yet the brows hooked into a scowl, the under-eyes were puffy and the mouth was flat. For a hero face, also require all of these:
  - close-ups (front, three-quarter, side) under two raking crease lights, beside the same renders of stock MPFB;
  - a brows-only render measuring tilt, arch and the inner-end hook. Brow and hair colours are too close to segment by pixel;
  - curvature statistics (dihedral and Laplacian p95) per region, read only relative to stock, because stock MPFB already scores 50 to 60 degrees at the eyelids and nostrils;
  - a reviewer looking at the close-ups at full size against the board.
- Do not carry the brows through the warp. Its squeeze above the eyes thins them and leaves a knob at the inner end. Rebuild them on the final skin instead (`brows_final` in `build_style_head.py`).
- Measure every brow target from the board, never by eye. An arch of 0.18 estimated by eye in round 2 was 0.10 when measured. Also gate the gap between brow and eye (over eye height): low brows read stern even when tilt, arch and hook all pass.
- A small relative tolerance on a ratio near zero (chin ahead of lower lip, for example) is under a millimetre. Gate it on the absolute difference.
- Three scripted rounds took the head from worse than stock to a clear improvement, but not to board quality: each round gained less than the one before. Plan a sculpt pass, or a generated target shape with a wrap, for hero faces, rather than a fourth round of constants.
- MPFB lists `Delete.*` helper vertex groups on the body: exclude them when sampling visible skin.
- MPFB bodies have about 23 vertices with more than 4 bone influences, so `validate.py` fails at its default. Limit total weights to 4 and normalise before export (glTF carries 4 per set), or state `--max-influences` in the report.
- `ground_human` leaves the shoe soles 1.67 cm off the ground. Only the style build compensates (`SHOE_SOLE_DEPTH_M`).
- Each full build and gate cycle takes about 10 minutes. Explore constants offline on dumped field inputs, and cap the full builds per round.

## Likeness from a scan (evidence so far)

- Fitting MPFB's 140 face parameters to a scan does not give a likeness: on the public Lee Perry-Smith scan it did not converge and was not recognisable (mean absolute parameter error 0.278 against 0.214 for all zeros). Nonrigid registration on the same scan was recognisable.
- Agreed route: keep MPFB topology (rig, 52 ARKit keys, vertex order). Put the style in one authored style head S on MPFB topology. Add likeness as landmark-anchored registration offsets on top of S, using an anchored global solve (Sumner and Popovic style) rather than per-vertex formulas. Eyes, lids, mouth seal and ears need explicit geometry.
- Before trusting a dense residual over a few landmark offsets, prove it in a blind lineup judged by a fresh agent: S alone, S plus landmark offsets, S plus dense residual.
- In a smooth cartoon style, hair shape, hairline, brows, skin tone, glasses and facial hair carry much of the likeness, and none of them come from the face geometry.

## Capture

- On-device first: Apple Object Capture, Scaniverse or Heges, rear camera with a helper, neutral face, eyes open, hair flattened or under a cap, metric scale. Raw scans go in an ignored folder such as `scans/raw/`.
- Cloud scanning (KIRI Engine), Gemini, Tripo or any AI 3D generator may receive a face photo only after the user's explicit yes naming that photo and that service. See the privacy rules in SKILL.md.

## Rigging creatures and props

- Bipeds that are not MPFB: Rigify human metarig fitted by script, or Tripo auto-rig (0.25 USD) when the user allows paid steps. Neural auto-riggers need CUDA.
- Props with hinges: one bone per pivot, rigid parts bone-parented, rotation limits on pose bones.
- Non-MPFB rigs by script: `rigify_build.py`, `bind_mesh.py`, `rig_check.py`, `stress_poses.py` (see "QA, rigging and animation scripts" below).
- Animation: Quaternius UAL (CC0) retargeted by a scripted world-space transfer with a foot-contact IK pass, baked to the deform skeleton (`animation.md`). Mixamo is excluded from automated work by its terms.

## QA, rigging and animation scripts

From `EL4CTEO/blender-skills` v1.4.3, in `SKILL/scripts/vendor/el4cteo/`, unchanged (`UPSTREAM.md`). Run each as `blender --background --factory-startup --python-exit-code 1 FILE.blend --python SCRIPT -- ARGS` and read its usage text first. They print JSON. Trialled on Blender 5.3.0 and Godot 4.7.2 on 2026-12-08, every check also on a deliberately broken copy.

| Script | Use | Known faults, work around them |
|:--|:--|:--|
| `qa_check.py --objects A B --profile game` | z-fighting, back-to-back faces, degenerate faces, floating parts, flipped normals, UV overlap and coverage | Always exits 0: read `"pass"` from the JSON. Has no collection filter, so name the LOW objects (on the crate, all objects gave 11,554 false z-fight pairs from HIGH against LOW). Flat-colour props without UVs need `--no-uv`. UV overlap only warns above 5 percent. `--eps` is in metres, not relative to size. Counts are sampled lower bounds. Keep `validate.py` for budgets and weights |
| `texel_density.py` | Texel density per object, `fits_0_1` | Assumes a square texture |
| `uv_pack.py --save` | Repack UVs | Replaces existing UVs: never on a baked mesh. Packed the crate at 47 percent coverage against a hand-tuned 55 |
| `rigify_build.py --add basic_human` or `basic_quadruped`, `--fit`, `--generate`, `--game-skeleton` | Metarig, generated rig, and a flat deform-only game skeleton with the mesh moved onto it | `--fit` only scales to height and centres: joints are placed by hand unless the mesh already matches the metarig. The quadruped game skeleton has 47 bones with generic names (pelvis `spine.004`, tail `spine` to `spine.003`, twist bones `.001`). Godot 4.7.2 imports it with no warnings |
| `bind_mesh.py --method auto` | Heat weights, falls back to proxy or envelope | None found: 0 unweighted vertices and at most 4 influences with all three methods |
| `rig_check.py --profile unity` or `unreal` | Transforms, zero-length bones, unweighted and unnormalised vertices, influence count, orphan groups, unpaired L/R | `--fix` leaves the over-4-influence error unless the mesh object is selected first |
| `stress_poses.py --save` | Keys an action of extreme poses to render and inspect | Human role names only: on a quadruped the front legs are never posed, and on a game skeleton the spine role can land on a tail bone. Check which bones it found before trusting the renders |
| `loop_check.py --action NAME [--fix]` | Pops and speed dips at the loop seam | None found. `--fix` repaired a deliberate pop |
| `bake_action.py --source RIG --target GAME_RIG --actions A B --save` | Bakes control-rig actions onto the game skeleton, one NLA track each | Always pass `--actions`, or it bakes every action it finds. Export with `NLA_TRACKS` (`ACTIONS` exported 8 clips including control-rig junk). The baked actions are not cyclic, Godot imports them with `loop_mode` 0 and the duplicate last frame, so loops need the `-loop` name hint and a clip without the duplicate frame (`web-delivery.md`) |
