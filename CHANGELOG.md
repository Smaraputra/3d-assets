# Changelog

## 1.1.0 (2026-12-13)

- Realistic game props: `realistic-game.md`, with KTX2 slot choice, the normal-map gate, LODs, Godot BC7 import and HDRI matching across three.js, Godot and Cycles.
- Flat low-poly style: `lowpoly-style.md` and `restyle_lowpoly.py`.
- New scripts: `polyhaven_fetch.py`, `make_lods.py`, `ktx2_delivery.sh`, `normal_error.py`, `hdri_sun.py` (with `--clip`), `arm_occlusion.mjs`, `fix_tangents.mjs`.
- Vendored EL4CTEO/blender-skills v1.4.3 QA, rigging and animation scripts (MIT), with their known faults in `characters.md`.
- Viewer: KTX2, LOD groups, HDRI environment and sun, per-frame render counts.
- `bake_maps.py`: base colour bakes through Emission, so metals bake correctly, and baked image paths are saved relative to the .blend.
- `serve_nostore.py`: a larger listen backlog, so pages that load many GLBs at once no longer get connection resets.

## 1.0.1 (2026-12-05)

README visuals: banner, diagrams and measured charts. No change to the skill.

## 1.0.0 (2026-12-05)

Initial public release: the 3D Assets skill with its scripts and references.
