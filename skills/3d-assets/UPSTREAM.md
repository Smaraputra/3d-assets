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
