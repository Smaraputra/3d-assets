# Animation: clips, retargeting, export

Read before putting animation on a character or prop. Blender facts were checked on 5.3.0. A worked example of this shape: four Quaternius UAL clips retargeted onto the MPFB stock body by scripted world-space transfer, every clip within 0.5 cm of the ground, 1.01 MB optimised GLB with 52 morphs intact.

## Sources

| Source | Facts (checked from the download, 2026-12-04) |
|:--|:--|
| Quaternius Universal Animation Library, Standard (free) | CC0 1.0 (`License.txt`). 15.9 MB zip, no account or email needed through the itch.io "No thanks, just take me to the downloads" flow. GLB and FBX only, plain and `_RM` root-motion versions, no .blend. 43 clips in the Standard GLB (the 120+ figure is the paid Source tier). No wave or point clip: `Idle_Talking_Loop` is the arm-gesture clip |
| UAL skeleton | 65 bones, UE5-mannequin names: `root`, `pelvis`, `spine_01..03`, `neck_01`, `Head` (capital H), `clavicle_l`, `upperarm_l`, `lowerarm_l`, `hand_l`, `thigh_l`, `calf_l`, `foot_l`, `ball_l`, five fingers with three bones plus a `_04_leaf`. No twist bones. T-pose, 1 unit = 1 m, 30 fps |
| Hand-keyed actions | For props and small loops, keyed in bpy |
| Mixamo | Excluded: its terms forbid automation and ML use |
| Video-to-mocap (FreeMoCap, AGPL-3.0, and MediaPipe-based tools) | Research leads only, not tested. Single-camera depth is weak |

## Retargeting

Blender 5.3 has no retarget operator. The add-ons found by research (Rokoko Studio Live LGPL-3.0, Mwni Animation Retargeting GPL-3.0, an Expy Kit fork) need an install and their headless use is unconfirmed. The scripted route works without them:

1. Set `scene.render.fps = 30` before importing UAL, or clip lengths become fractional frames.
2. Delete the `Icosphere` the glTF importer adds as a bone shape before exporting anything.
3. Map bones explicitly (UAL name to target name) and print every unmapped source bone. Unmapped bones on the target must not exist silently.
4. Transfer world-space rotations top-down. Bones whose rest orientation matches (hips, spine, neck, head, legs, feet) take the source delta from rest. Arms, hands and fingers between a T-pose source and an A-pose target are first swung to the source rest direction (shortest arc, keeping roll), then take the delta.
5. Hips translation follows the source as a delta from rest, scaled by the leg-length ratio (hip height above the lowest sole vertex, target over source).
6. Rotation transfer alone fails the ground gate when foot proportions differ: the walk went 2.5 cm through the floor and an idle foot floated 3.2 cm (ankle 10.4 cm above the sole on UAL, 8.7 cm on MPFB). Add a per-leg two-bone IK pass that removes sole penetration and, while the source sole is within 1 cm of the ground, pulls the target sole to z = 0. Measure on skinned sole vertices, not bones.
7. Bake one action per clip with quaternion keys and put each on its own NLA track named after the clip.

three.js `SkeletonUtils.retargetClip` is the runtime alternative, but it assumes matching rest poses and twists limbs between T and A poses. Retarget in Blender.

## Gates for animated characters

| Gate | Measure | Threshold used |
|:--|:--|:--|
| Ground contact | Lowest skinned vertex over the clip | Within 0.5 cm of z = 0 (no penetration, no float) for standing clips |
| Foot slide | Sole travel during contact frames | Under 0.5 cm against the clip's own line |
| Pose | Contact, passing and extreme frames, front and side | No twisted limbs, no candy-wrapper wrists |
| Export | `check_glb.mjs --expect-morphs N --expect-nodes ...`, clip names and durations in the GLB | All present |
| Browser | Each clip plays in the viewer (`?clip=NAME`, `__viewerStatus.time` advances), zero console errors and warnings | |

These thresholds are the 2026-12-04 test's own choices, not a standard. State the ones used in the report.

## Export

- `export_animation_mode='NLA_TRACKS'` gives one glTF animation per NLA track (`export_delivery.py --animation-mode NLA_TRACKS --optimize-animation`). Other modes in 5.3: `ACTIONS`, `ACTIVE_ACTIONS`, `BROADCAST`, `SCENE`.
- `export_optimize_animation_size=True` cut the raw GLB from 5.85 to 5.47 MB. Then run `gltf-transform optimize` (it already resamples).
- Do not run `gltf-transform resample` after `optimize`: it decodes meshopt and wrote 7.43 MB from a 1.01 MB file.
- Reset pose bones to rest before export. The current pose is written as node transforms.
- The importer leaves the first clip's pose active (1.708 m measured against 1.775 m). `roundtrip.py` now gates height in rest pose and reports the posed height as information.
- MPFB's shoes sit 1.64 cm below z = 0 in the stock build: lift the hips by that depth or the gate reads the soles as penetration.

## Blender 5.x animation API

- `Action.fcurves` and `Action.groups` are gone. Actions have `slots` and `layers`. Read or write curves through `bpy_extras.anim_utils.action_ensure_channelbag_for_slot(action, slot)` and then `channelbag.fcurves`.
- Only `pose_position = 'REST'` gives true rest: bones otherwise keep the last imported pose.

## In three.js

- `GLTFLoader` strips `[ ] . : /` from node names, so `mixamorig:Hips` is `mixamorigHips` at runtime (`PropertyBinding.sanitizeNodeName`).
- Playback: `AnimationMixer` on the loaded scene, one `clipAction` per clip, `mixer.update(delta)` per frame.
