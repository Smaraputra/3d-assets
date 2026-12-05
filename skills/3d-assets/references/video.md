# Video and renders

Read before rendering a clip, a turntable video or a short from Blender. API facts were checked on Blender 5.3.0 and Homebrew ffmpeg. Record render times per frame after the first full render.

## Pipeline

1. Animate the camera in bpy (below).
2. Render an image sequence, never straight to a video file: a crash mid-render keeps every finished frame, and a rerun with overwrite off skips them.
3. Encode with ffmpeg, tagging the colour space explicitly.

## Engine and command

- Engine identifiers in 5.3: `BLENDER_EEVEE` (the `_NEXT` suffix is gone) and `CYCLES`. EEVEE renders headless here from a logged-in session (the render sheets and review renders run that way). Whether it works with no window session at all (SSH, launchd) is unconfirmed.
- `blender --background FILE.blend --python-exit-code 1 --python setup.py -o //frames/f_#### -s 1 -e 300 -a`. Arguments run left to right, so put `-o`, `-s`, `-e` before `-a`.
- Cycles noise: `scene.cycles.use_adaptive_sampling`, `adaptive_threshold`, `use_denoising`, `denoiser`, `denoising_use_gpu` exist in 5.3. For frames use the Metal device only, without the CPU device (see `blender-notes.md`). Expect the first Metal render of a session to spend minutes compiling kernels.
- EEVEE motion blur: `scene.render.use_motion_blur`, `motion_blur_shutter`, `motion_blur_position`, plus `scene.eevee.motion_blur_steps`, `motion_blur_depth_scale`, `motion_blur_max`. Raytracing: `scene.eevee.use_raytracing`.

## Output settings

- Image sequence: `image_settings.media_type = 'IMAGE'`, `file_format = 'PNG'`, 8-bit RGB for direct encoding, or `OPEN_EXR` for grading.
- Built-in video, if ever needed: set `image_settings.media_type = 'VIDEO'` first. Setting `file_format = 'FFMPEG'` directly raises an error in 5.3. `media_type` options are `IMAGE`, `MULTI_LAYER_IMAGE`, `VIDEO`. Codecs include `H264`, `H265`, `AV1`, `PRORES`, `FFV1`, `WEBM`.
- Display-referred outputs (PNG, JPEG, video) bake in the view transform. Keep AgX and display sRGB. EXR stays scene-linear and ignores the view transform.

## Encode

Homebrew ffmpeg here has `libx264`, `libx265`, `h264_videotoolbox` and `hevc_videotoolbox`. Starting point for a 1080 x 1920 vertical short at 30 fps (YouTube spec page: `support.google.com/youtube/answer/1722171?hl=en`):

```bash
ffmpeg -framerate 30 -i frames/f_%04d.png \
  -c:v libx264 -profile:v high -preset slow -crf 18 \
  -g 15 -bf 2 -pix_fmt yuv420p \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
  -movflags +faststart out.mp4
```

- `-g 15` (half the frame rate) gives the closed GOP YouTube asks for. Use `-g 30` at 60 fps.
- Without explicit colour tags players guess, and shadows look washed out in browsers and QuickTime.
- Add `-tag:v hvc1` for HEVC so Apple players open it.
- Platform bitrate and size limits for Instagram and TikTok came from research without a primary source. Check the platform's upload page before relying on a number.

## Camera in bpy

- Turntable: parent the camera to an Empty at the subject and key the Empty's Z rotation, linear interpolation.
- Dolly or orbit on a path: a Follow Path constraint on a curve plus a Track To constraint (`track_axis='TRACK_NEGATIVE_Z'`, `up_axis='UP_Y'`) on the subject.
- Easing: set `keyframe_points[i].interpolation` through the channelbag API (`animation.md`), because `Action.fcurves` no longer exists.
