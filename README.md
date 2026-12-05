# 3D Assets

Make, source, generate and gate 3D assets for the web, Blender and game engines, on measured evidence.

![validate](https://github.com/Smaraputra/3d-assets/actions/workflows/validate.yml/badge.svg)

## Why

Agents ship 3D that "looks fine" in one render: wrong scale, heavy topology, broken export, no provenance, and occasionally a face photo sent to a cloud service nobody approved. This skill routes each asset to the cheapest source that passes its tier's gates, and every gate is a number or a render, never an impression.

## What it does

- Routes sourcing by asset class: CC0 libraries, scripted bpy builds, image-to-3D (local model first, then paid services), MPFB characters, and environment kits.
- Enforces privacy and money rules that hold under deadline: a face photo never leaves the machine without an explicit yes naming that photo and that service, paid steps need a named service plus a spend cap, telemetry gets disabled, and every asset records provenance.
- Gates quality by tier (quick, standard, hero): silhouette IoU against the reference, topology and triangle budgets, material renders under moving light, rig checks, export validation and a real browser load.
- Ships a headless toolchain: master .blend scaffolding, numbered rerunnable build scripts, review renders, world-space silhouette gates, HIGH-to-LOW bakes, GLB export with manifests, roundtrip re-imports and a three.js viewer template.
- Includes a Tripo image-to-3D client that reads its key only from the macOS keychain, requires a spend cap, and gates person-face subjects behind an explicit consent flag.

## When it kicks in

- "Make a crate prop for the three.js scene."
- "Turn this photo into a 3D model."
- "This GLB is 40 MB, fix it."
- "Rig this character and retarget these clips onto it."

## Install

With the skills CLI (sends anonymous telemetry unless `DISABLE_TELEMETRY=1` is set):

```bash
npx skills add Smaraputra/3d-assets        # this project
npx skills add Smaraputra/3d-assets -g     # all projects
```

With Claude Code, as a plugin:

```text
/plugin marketplace add Smaraputra/agent-skills
/plugin install 3d-assets@smaraputra-skills
```

Manually, copy `skills/3d-assets/` into `~/.claude/skills/`, `~/.agents/skills/`, or a project's `.agents/skills/` directory.

## Requirements

macOS for the Tripo key (read from the login keychain only), Blender 5.x for the bpy scripts, Python 3, and Node for `scripts/check_glb.mjs`. Tripo, SPAR3D, cloud scanning and other paid or account-gated services are optional and never required.

## What's inside

```text
skills/3d-assets/
  SKILL.md               routing, tiers and gates, script table, report format
  UPSTREAM.md            attribution for the vendored MIT code
  licenses/              the vendored MIT license files
  references/            per-task guides: sourcing, characters, texturing,
                         animation, environments, baked lighting, video, web
  references/upstream/   method notes adapted from the vendored skills
  scripts/               prep_image, import_generated, tripo_generate,
                         check_glb, serve_nostore
  scripts/vendor/        the Blender-side toolchain (init, build template,
                         review renders, gates, bake, export, roundtrip)
  assets/viewer/         three.js viewer template with AgX and a light rig
  tests/                 tripo_generate tests (mock server) and a Blender fixture
```


## Third-party code

Vendored MIT-licensed code from other authors lives under `scripts/vendor/` and `references/upstream/`; see `skills/3d-assets/UPSTREAM.md` and `skills/3d-assets/licenses/` for attribution.

## License

MIT
