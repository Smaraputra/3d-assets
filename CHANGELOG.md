# Changelog

## 1.1.2 (2026-12-13)

- `make_lods.py --transfer-normals`: copies LOD0's shading normals onto every generated level, so a normal map baked against LOD0 no longer shades decimated levels in light and dark wedges.
- `realistic-game.md`: Godot sun shadow settings (4 splits, low bias) that keep the shadows of props lying on the ground, and LOD advice for decimated scans (gentler ratios, normal transfer, check each level at its switch distance).

## 1.1.1 (2026-12-13)

Hardening of the two scripts that read downloaded data.

- `polyhaven_fetch.py`: redirects are followed only to the two Poly Haven HTTPS hosts. Every file name, URL, size and hash from the API is checked before anything is fetched, and API responses have a size cap. A download stops at its announced size or when it stalls, lands as `.part`, and is deleted on a size or MD5 mismatch, so a failed file never appears in `SHA256SUMS.txt`.
- `hdri_sun.py`: image size limits (`--max-pixels`) and full bounds checks in the RLE decoder, so a malformed or crafted `.hdr` exits 2 instead of exhausting memory or crashing. `--clip` refuses to overwrite its input, and refuses an existing file without `--force`.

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
