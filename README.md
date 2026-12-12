# 3D Assets

<p align="center"><img src="docs/images/banner.png" alt="Hand-drawn banner reading 3D Assets, beside an isometric cube with a dimension line." width="800"></p>

<p align="center">
<a href="https://github.com/Smaraputra/3d-assets/actions/workflows/validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/Smaraputra/3d-assets/validate.yml?branch=main&style=flat-square&label=CI&labelColor=111111" alt="CI"></a>
<a href="https://github.com/Smaraputra/3d-assets/blob/main/LICENSE"><img src="https://img.shields.io/github/license/Smaraputra/3d-assets?style=flat-square&labelColor=111111&color=555555" alt="License: MIT"></a>
<a href="https://github.com/Smaraputra/3d-assets/commits/main"><img src="https://img.shields.io/github/last-commit/Smaraputra/3d-assets?style=flat-square&labelColor=111111&color=555555" alt="Last commit"></a>
<a href="https://agentskills.io/specification"><img src="https://img.shields.io/badge/Agent_Skills-spec-555555?style=flat-square&labelColor=111111" alt="Agent Skills spec"></a>
<a href="https://github.com/Smaraputra/agent-skills#install"><img src="https://img.shields.io/badge/Claude_Code-plugin-555555?style=flat-square&labelColor=111111" alt="Claude Code plugin"></a>
<a href="https://developers.openai.com/codex/skills"><img src="https://img.shields.io/badge/Codex-skills-555555?style=flat-square&labelColor=111111" alt="Codex skills"></a>
</p>

Make, source, generate and gate 3D assets for the web, Blender and game engines, on measured evidence.

## Why

<p align="center"><img src="docs/images/how-it-works.png" alt="Flow diagram: route source, tier and brief, build phase, measured gates, then export and browser check." width="800"></p>

Agents ship 3D that "looks fine" in one render: wrong scale, heavy topology, broken export, no provenance, and occasionally a face photo sent to a cloud service nobody approved. This skill routes each asset to the cheapest source that passes its tier's gates, and every gate is a number or a render, never an impression.

## What it does

<p align="center"><img src="docs/images/before-after.png" alt="Before-and-after panels: what goes wrong without the skill and what it does instead." width="800"></p>

- Routes sourcing by asset class: CC0 libraries, scripted bpy builds, image-to-3D (local model first, then paid services), MPFB characters, and environment kits.
- Enforces privacy and money rules that hold under deadline: a face photo never leaves the machine without an explicit yes naming that photo and that service, paid steps need a named service plus a spend cap, telemetry gets disabled, and every asset records provenance.
- Gates quality by tier (quick, standard, hero): silhouette IoU against the reference, topology and triangle budgets, material renders under moving light, rig checks, export validation and a real browser load.
- Ships a headless toolchain: master .blend scaffolding, numbered rerunnable build scripts, review renders, world-space silhouette gates, HIGH-to-LOW bakes, GLB export with manifests, roundtrip re-imports and a three.js viewer template.
- Delivers realistic game props to three.js and Godot: per-slot KTX2 compression, a normal-map angle gate, LODs, Poly Haven downloads with checksums, and a measured recipe for matching a sunny HDRI across three.js, Godot and Cycles.
- Restyles library meshes onto one shared flat low-poly palette, with measured budgets and traps for props, vehicles and rigged animals.
- Includes a Tripo image-to-3D client that reads its key only from the macOS keychain, requires a spend cap, and gates person-face subjects behind an explicit consent flag.

## By the numbers

<p align="center"><img src="docs/images/chart.png" alt="Bar chart: gltf-transform resample after optimize, 1.01 MB after optimize and 7.43 MB after resample." width="800"></p>

Running `resample` after `optimize` decodes meshopt and grew the file sevenfold. Source: [references/web-delivery.md](skills/3d-assets/references/web-delivery.md).

13 tests in the skill's own suite, run in CI on every push.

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

macOS for the Tripo key (read from the login keychain only), Blender 5.x for the bpy scripts, Python 3, and Node for `scripts/check_glb.mjs` and the glTF fix-up scripts. `scripts/ktx2_delivery.sh` needs KTX-Software 4.4 or later and gltf-transform. Godot 4.x is optional, for the engine checks. Tripo, SPAR3D, cloud scanning and other paid or account-gated services are optional and never required.

## What's inside

```text
skills/3d-assets/
  SKILL.md               routing, tiers and gates, script table, report format
  UPSTREAM.md            attribution for the vendored MIT code
  licenses/              the vendored MIT license files
  references/            per-task guides: sourcing, characters, texturing,
                         animation, environments, baked lighting, video, web,
                         low-poly style, realistic game props
  references/upstream/   method notes adapted from the vendored skills
  scripts/               prep_image, import_generated, tripo_generate,
                         check_glb, serve_nostore, polyhaven_fetch,
                         make_lods, ktx2_delivery, normal_error, hdri_sun,
                         restyle_lowpoly, arm_occlusion, fix_tangents
  scripts/vendor/        the Blender-side toolchain (init, build template,
                         review renders, gates, bake, export, roundtrip)
  scripts/vendor/el4cteo/ mesh QA, texel density, Rigify rig and animation checks
  assets/viewer/         three.js viewer template with AgX, a light rig,
                         KTX2, LODs and HDRI lighting
  tests/                 tripo_generate tests (mock server) and a Blender fixture
```


## Third-party code

Vendored MIT-licensed code from other authors lives under `scripts/vendor/` and `references/upstream/`. See `skills/3d-assets/UPSTREAM.md` and `skills/3d-assets/licenses/` for attribution.

## License

MIT
