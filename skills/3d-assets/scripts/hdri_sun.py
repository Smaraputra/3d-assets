#!/usr/bin/env python3
"""
HDRI SUN
Find the sun (the brightest region) in an equirectangular Radiance .hdr and print its direction, so a
directional light in three.js, Godot or Blender can match the HDRI's own shadows.

python3 scripts/hdri_sun.py courtyard_2k.hdr [--top 0.0005] [--clip OUT.hdr --clip-max 10]

Method: decode RGBE (flat or new-style RLE scanlines), luminance per pixel (Rec. 709), take the brightest
--top fraction of pixels, and average their unit directions weighted by luminance times solid angle
(cos latitude). Also reports how much of the total light that region carries (sun_share): under about
0.1 the HDRI is overcast and a strong directional light would be wrong.
Directions, all with the HDRI unrotated:
  azimuth_deg   measured in the image: u = 0.5 is the panorama centre, azimuth grows with u
  elevation_deg above the horizon
  three  (x, y, z) direction toward the sun in three.js world space for scene.environment with
         EquirectangularReflectionMapping (u = 0.5 looks down -Z... see the note printed with it)
  godot  NOT the same lookup: Godot 4.7.2's sky shader uses atan2(dir.x, -dir.z), so the sky needs
         sky_rotation y = +90 degrees to put the sun where three.js has it with no rotation (measured
         with a probe camera on a test courtyard, 2026-12-12)
  blender world (x, y, z), Z up, for an Environment Texture node with default mapping
The three/Godot/Blender conventions are stated from their equirect lookups and must be checked once
with a render (sun position against the shadow direction) before relying on them.
--clip OUT.hdr writes a copy with every pixel brighter than --clip-max (luminance) scaled down to it, for
the image-based light of a renderer that adds its own shadow-casting sun (three.js, Godot). Without it
the HDRI sun lights shadowed areas through the unoccluded environment: on a test courtyard the
three.js shadows were six times brighter than Cycles. Prints the solid-angle-weighted share removed.
Exit 2 on an unreadable file.
"""
import sys
sys.dont_write_bytecode = True
import argparse
import math
import numpy as np


def read_hdr(path):
    with open(path, "rb") as f:
        data = f.read()
    pos = 0
    header_end = data.find(b"\n\n")
    if not data.startswith(b"#?") or header_end < 0:
        raise SystemExit("hdri_sun: not a Radiance file: " + path)
    pos = header_end + 2
    line_end = data.find(b"\n", pos)
    res = data[pos:line_end].decode("ascii").split()
    pos = line_end + 1
    if len(res) != 4 or res[0] != "-Y" or res[2] != "+X":
        raise SystemExit("hdri_sun: unsupported orientation " + " ".join(res))
    h, w = int(res[1]), int(res[3])
    img = np.zeros((h, w, 4), dtype=np.uint8)
    buf = memoryview(data)
    for y in range(h):
        if w >= 8 and w < 32768 and buf[pos] == 2 and buf[pos + 1] == 2 and (buf[pos + 2] << 8 | buf[pos + 3]) == w:
            pos += 4
            for c in range(4):
                x = 0
                while x < w:
                    n = buf[pos]; pos += 1
                    if n > 128:
                        n -= 128
                        img[y, x:x + n, c] = buf[pos]; pos += 1
                    else:
                        img[y, x:x + n, c] = np.frombuffer(buf[pos:pos + n], dtype=np.uint8); pos += n
                    x += n
        else:
            img[y] = np.frombuffer(buf[pos:pos + 4 * w], dtype=np.uint8).reshape(w, 4); pos += 4 * w
    e = img[..., 3].astype(np.int32)
    scale = np.where(e > 0, np.ldexp(1.0, e - 136), 0.0)
    return img[..., :3].astype(np.float64) * scale[..., None]


def write_hdr(path, rgb):
    """Radiance RGBE with new-style scanlines made only of literal packets (readable by three.js and Godot)."""
    h, w, _ = rgb.shape
    m = rgb.max(axis=2)
    mant, ex = np.frexp(m)
    scale = np.where(m > 1e-32, mant * 256.0 / np.where(m > 1e-32, m, 1.0), 0.0)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.floor(rgb * scale[..., None]), 0, 255).astype(np.uint8)
    out[..., 3] = np.where(m > 1e-32, ex + 128, 0).astype(np.uint8)
    parts = [b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y %d +X %d\n" % (h, w)]
    for y in range(h):
        parts.append(bytes([2, 2, w >> 8, w & 255]))
        for c in range(4):
            row = out[y, :, c].tobytes()
            for x in range(0, w, 128):
                chunk = row[x:x + 128]
                parts.append(bytes([len(chunk)]) + chunk)
    with open(path, "wb") as f:
        f.write(b"".join(parts))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("hdr")
    p.add_argument("--top", type=float, default=0.0005, help="fraction of brightest pixels taken as the sun")
    p.add_argument("--clip", help="write a copy with the sun clamped to --clip-max to this .hdr path")
    p.add_argument("--clip-max", type=float, default=10.0, help="luminance ceiling for --clip")
    a = p.parse_args()
    try:
        rgb = read_hdr(a.hdr)
    except OSError as e:
        print("hdri_sun: %s" % e)
        return 2
    h, w, _ = rgb.shape
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    v = (np.arange(h) + 0.5) / h
    u = (np.arange(w) + 0.5) / w
    lat = (0.5 - v) * math.pi                      # +90 at the top row
    weight = lum * np.cos(lat)[:, None]
    k = max(1, int(a.top * h * w))
    idx = np.argpartition(weight.ravel(), -k)[-k:]
    ys, xs = np.unravel_index(idx, weight.shape)
    wsel = weight[ys, xs]
    phi = (u[xs] - 0.5) * 2 * math.pi            # azimuth, 0 at the panorama centre
    th = lat[ys]
    # three.js equirect lookup (equirectUv): u = atan(dir.z, dir.x) / (2 pi) + 0.5, v = asin(dir.y) / pi + 0.5
    # with v measured from the bottom, so a pixel at (u, lat) has dir = (cos(lat) cos(a), sin(lat), cos(lat) sin(a)),
    # a = (u - 0.5) * 2 pi.
    d3 = np.stack([np.cos(th) * np.cos(phi), np.sin(th), np.cos(th) * np.sin(phi)], axis=1)
    m = (d3 * wsel[:, None]).sum(0)
    m /= np.linalg.norm(m)
    az = math.degrees(math.atan2(m[2], m[0]))
    el = math.degrees(math.asin(max(-1.0, min(1.0, m[1]))))
    share = float(wsel.sum() / weight.sum())
    peak = float(lum[ys, xs].max())
    print("HDRI_SUN file=%s size=%dx%d" % (a.hdr, w, h))
    print("HDRI_SUN azimuth_deg=%.1f elevation_deg=%.1f sun_share=%.3f peak_luminance=%.1f mean_luminance=%.3f" % (az, el, share, peak, float(lum.mean())))
    print("HDRI_SUN three=(%.4f, %.4f, %.4f)  (direction toward the sun, unrotated environment)" % tuple(m))
    print("HDRI_SUN pixel_u=%.4f pixel_v=%.4f" % (float((u[xs] * wsel).sum() / wsel.sum()), float((v[ys] * wsel).sum() / wsel.sum())))
    if a.clip:
        over = lum > a.clip_max
        k = np.where(over, a.clip_max / np.where(over, lum, 1.0), 1.0)
        clipped = rgb * k[..., None]
        removed = float(((lum - lum * k) * np.cos(lat)[:, None]).sum() / weight.sum())
        write_hdr(a.clip, clipped)
        back = read_hdr(a.clip) @ np.array([0.2126, 0.7152, 0.0722])
        print("HDRI_SUN clip=%s clip_max=%.2f pixels_clamped=%d share_removed=%.3f max_after=%.2f" % (a.clip, a.clip_max, int(over.sum()), removed, float(back.max())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
