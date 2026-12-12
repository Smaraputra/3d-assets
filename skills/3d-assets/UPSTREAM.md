# Upstream code in this skill

## majidmanzarpour/blender-game-skills

- Repository: https://github.com/majidmanzarpour/blender-game-skills
- Commit: `f0ef29385a03de139957e6f700b801cdc00b7e29` (2026-09-24, the only commit when copied on 2026-12-03)
- Licence: MIT, copied to `licenses/blender-game-skills-MIT.txt`
- Copied: all of `skills/blender-image-to-3d/scripts/*.py` into `scripts/vendor/`, `assets/build_template.py` into `scripts/vendor/build_template.py`, and `references/*.md` into `references/upstream/`
- Read before copying: no network calls in any script (searched for urllib, requests, http, socket, subprocess). The telemetry note in its README refers to the `npx skills` installer, not to the skill.
- Tested by its author on Blender 4.2 to 5.2. Smoke-tested here on Blender 5.3.0 on 2026-12-03: `validate.py`, `review_render.py` and `roundtrip.py` run unchanged.

Local patches (search for `3d-assets patch`):

| File | Change | Why |
|:--|:--|:--|
| `scripts/vendor/validate.py` | `--collections ALL` checks every scene object | Procedural props and imported meshes have no LOW collection, and the script silently checked nothing |
| `scripts/vendor/world_gate.py` | `ALL` accepted in `--collections` | Same |
| `scripts/vendor/export_delivery.py` | `ALL` exports from the scene collection | Same |

To update: clone the new upstream commit into a scratch folder, diff it against the files here with the patches reverted, re-read any new code for network calls, re-apply the patches, rerun the smoke tests in `tests/`.

## czlonkowski/blender-web-3d-skill

- Repository: https://github.com/czlonkowski/blender-web-3d-skill
- Commit: `858762f1add7f1d9f5dcb1fb1d0b55f71906bf0d` (2026-09-23)
- Licence: MIT, copied to `licenses/blender-web-3d-skill-MIT.txt`
- Copied: `references/export-pipeline.md` into `references/upstream/web-export-pipeline.md`. No code copied.

## EL4CTEO/blender-skills

- Repository: https://github.com/EL4CTEO/blender-skills
- Tag `v1.4.3`, commit `6a3a46fe136f07a00f27ac961d6cb3762057e7a0` (2026-12-07)
- Licence: MIT, copied to `licenses/blender-skills-MIT.txt`
- Copied unchanged into `scripts/vendor/el4cteo/`: `qa_check.py` (from `blender-asset-qa`), `texel_density.py` and `uv_pack.py` (`blender-retopology-uv`), `rigify_build.py`, `bind_mesh.py`, `rig_check.py`, `stress_poses.py` (`blender-character-rigging`), `loop_check.py` and `bake_action.py` (`blender-animation`), and their shared helper `_bpyx.py` (identical in all four folders). `skills/blender-core/references/api-changes-5x.md` is copied to `references/upstream/blender-5x-api-changes.md` with three rows corrected (search for `3d-assets patch`).
- Not copied: the other 33 scripts, the SKILL.md files and the installer. `install/install.sh` deletes and symlinks into the agent's skills folder, and the pack's `retarget.py` and `bake_maps.py` are not used here (this skill's own retargeting method and `scripts/vendor/bake_maps.py` cover those jobs).
- Read before copying: every copied script in full. No network call, no subprocess, the only file write is `--save` through `_bpyx.py`. Rigify is enabled for the session only and the user preferences file is unchanged.
- Trialled on Blender 5.3.0 and Godot 4.7.2 on 2026-12-08 against copies of three textured props and a scripted four-legged creature, with a deliberately broken copy for every check. The script code here is byte-identical to what was trialled. The known faults are listed under "QA, rigging and animation scripts" in `references/characters.md` and are not patched in the code.

To update: clone the new tag into a scratch folder, diff the ten files, re-read any new code for network calls and file writes, and rerun the trial (creature build, rig, bind, check, stress, loop, bake, Godot import).
