# Viewer template

Minimal three.js GLB viewer: AgX tone mapping, key/fill/rim light rig, shadow ground, orbit controls, meshopt support. Written for three 0.187.0 (r187).

## Host project requirements

- `three` installed in `node_modules` at the served root (the import map in `index.html` points at `/node_modules/three/...`).
- Copy this folder into the project (for example `viewer/`). The skill folder sits outside the project, so it cannot be served from the project root. Edit the import map if three lives elsewhere.
- Default exposure 1.6 matches an area-light render sheet produced by this skill's vendor scripts. Match another Blender rig by sampling pixels and passing `?exposure=` (0.9 matched `review_render.py --mode material`).

## Serve

```bash
cd <project root>
python3 -m http.server 8799 --bind 127.0.0.1
# http://127.0.0.1:8799/viewer/index.html?model=/assets/props/mug/mug.opt.glb
```

## URL parameters

- `model`: root-absolute or relative URL of a `.glb`. Empty shows a short message and loads nothing.
- `exposure`: tone mapping exposure, default 1.6 (matches the AgX Blender render sheets).
- `clip`: exact name of the animation clip to play when the GLB has animations. Omitted, nothing plays and the model stays in its rest pose, which is what render comparisons need. An unknown name also plays nothing: check `clips` in the status.
- `t`: animation time in seconds. When present, pauses the mixer at `t` (`action.time = t; mixer.update(0)`) for deterministic screenshots.
- Add a throwaway `&v=N` to defeat browser caching of the GLB and scripts.

## Status and handles

`window.__viewerStatus` is `{ loaded, triangles, meshes, clips, clip, time, error }`. `loaded` becomes true after the model is framed. `triangles` counts geometry triangles and multiplies `InstancedMesh` counts by `mesh.count`. `clips` is the array of clip names, `clip` is the playing clip name or `null`, and `time` is the current action time in seconds (updated each frame). `error` holds the loader message or `no model parameter`.
`window.__viewer` is `{ scene, camera, controls, renderer, lights, ground }`, for moving the camera in tests.

Note on node names: three's `GLTFLoader` strips `[ ] . : /` from node names on import (so `mixamorig:Hips` becomes `mixamorigHips`). Keep this in mind when inspecting nodes on `window.__viewer.scene`.

## Playwright check recipe

1. Navigate to `.../index.html?model=/path/model.glb&v=<timestamp>`.
2. Wait until `window.__viewerStatus.loaded` is true (or `error` is non-null, then fail).
3. Evaluate `window.__viewer.renderer.toneMapping === 6`. `THREE.AgXToneMapping` is 6 in r187, check `src/constants.js` if three is upgraded.
4. Read `window.__viewerStatus.triangles` and compare with the budget (and with `check_glb.mjs`).
5. Take a screenshot and look at it.
6. Read the console messages: there must be no errors. Warnings about deprecations are worth reading too.

Do not use `PCFSoftShadowMap` in edits: r187 removed it.
