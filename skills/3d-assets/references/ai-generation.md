# AI image-to-3D

Read before generating a mesh from an image. The privacy and money rules in SKILL.md apply to every step here.

## When it is the right rung

Organic shapes with sculpted surface detail (figurines, food, rocks, plush, creatures) where no CC0 asset fits. Not for hinged or dimensioned hard-surface props, whole scenes, or anything whose back side must be faithful: one image means the back is invented, and the report lists it as inferred.

## Input image

Run `python3 SKILL/scripts/prep_image.py --in PHOTO --out PREPPED.png`. It strips metadata, crops to the subject, squares it on a plain background and warns when the subject is cut off or small. Generators work best with one object, a three-quarter view from slightly above, even light, no cast shadow, and the whole object in frame with margin. A concept image from an image generator is fine for objects, never for people.

## Local first: SPAR3D

- Weights: `stabilityai/stable-point-aware-3d`, 7.33 GB, gated. The user accepts the licence on Hugging Face and runs `HF_HUB_DISABLE_TELEMETRY=1 hf auth login` in their own terminal.
- Licence: Stability AI Community License, free below 1M USD yearly revenue.
- Mac: official but experimental MPS (`--device mps`, macOS 15.2 or newer), `--low-vram-mode` near 7 GB. Built-in `--remesh_option triangle|quad`.
- Disk: check free disk before the download and keep a comfortable margin free afterwards (for example 20 GB). If that cannot be met, stop and tell the user rather than filling the disk.
- Status in this repo: not installed yet. Record the install path, commit and the measured peak memory and time per asset here after the first run.

## Paid: Tripo

`python3 SKILL/scripts/tripo_generate.py` wraps the Tripo v3 API (`https://openapi.tripo3d.ai/v3`, docs read 2026-12-03).

```bash
python3 SKILL/scripts/tripo_generate.py balance
python3 SKILL/scripts/tripo_generate.py image-to-model --image PREPPED.png \
  --out assets/props/NAME/gen --name NAME --subject object --max-usd 1.00 --dry-run
# drop --dry-run once the plan printed is right and rule 2 in SKILL.md allows the spend
```

- The key is read only from the keychain item `tripo-api-key`. The user stores it with `security add-generic-password -a "$USER" -s tripo-api-key -w`. Never ask for it in chat.
- `--subject` has no default. `person-face` requires `--face-consent` with the user's exact words.
- The script estimates cost from its dated price table and refuses above `--max-usd`, reads the balance before and after, and exits 4 if the real spend exceeded the cap.
- It writes `NAME.provenance.json` with the upload hash, task id, cost and terms note.
- Exit codes: 1 API or task error, 2 key missing, 3 face without consent, 4 overspend, 5 refused before any request, 6 poll timeout, 64 usage.
- Output URLs expire in about 5 minutes and Tripo keeps files 7 days. The script downloads at once.
- Prices (2026-12-03): image to 3D 0.20 USD untextured, 0.30 with standard texture. Add-ons: HD texture 0.10, 8K texture 0.20, quad 0.05, smart low-poly 0.10, parts 0.20. PBR has no listed price, the script adds a 0.10 allowance.
- Tripo's own `tripo-cli` sends analytics unless `TRIPO_ANALYTICS_ENABLED=0`. The skill does not use it.

## After generation

1. `SKILL/scripts/import_generated.py --in OUT.glb --out MASTER.blend --name NAME --height METRES [--target-tris N]` normalises axis, scale, origin and fragments into HIGH and LOW.
2. Compare against the reference with `review_render.py` (reference-matched camera) and `compose_review.py --measure`.
3. Reduce to the tier budget: decimate for static props, `--remesh quadriflow` plus `bake_maps.py` when quads or deformation matter.
4. Run the export gates in SKILL.md.

## Comparing two generators

Feed both the same prepped image, import both with the same `--height` and `--target-tris`, render the same views, and compare silhouette IoU against the reference, triangle count after cleanup, texture sharpness at the target size, time and money. Record the result in the project's decision log.
