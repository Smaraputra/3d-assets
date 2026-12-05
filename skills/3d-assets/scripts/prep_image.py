#!/usr/bin/env python3
"""
PREP IMAGE
Prepare ONE reference image for image-to-3D: strip metadata, isolate the subject, crop to its bounding
box plus padding, make it square on a plain background, resize. Local only: it never uploads anything
and writes only --out.

python3 scripts/prep_image.py --in ref/lamp.png --out ref/lamp_prepped.png --size 1024 --pad 0.1

Metadata: EXIF orientation is applied to the pixels first, then everything else (EXIF, GPS, XMP, text
chunks) is dropped because the output is built as a new image. An embedded ICC profile is converted to
sRGB and not written; an image with no profile is assumed to be sRGB already.
Subject: if the image has a meaningful alpha channel (any real transparency) that alpha is the subject.
Otherwise the background colour is taken from the four corners (median), pixels within --tol of it
(largest per-channel difference, 0-255) that connect to the image border count as background, and
everything else is the subject. Enclosed regions the same colour as the background (a white handle ring
on a white backdrop) stay subject.
Padding: --pad is a fraction of the subject's larger side, added on every side.
Fill: reported as the larger of subject width / image width and subject height / image height, measured
on the INPUT frame (the output frame is padded by design). Under 30 percent triggers a warning.
Exit 1 on unreadable input or when no subject is found.
"""
import sys
sys.dont_write_bytecode = True
import os
import argparse
from PIL import Image, ImageOps, ImageChops, ImageDraw

WORK_MAX = 512        # background analysis runs at this size, the result mask is scaled back up
MIN_FILL = 0.30


def parse(argv):
    p = argparse.ArgumentParser(description="Prepare one reference image for image-to-3D.")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True, help="PNG path")
    p.add_argument("--size", type=int, default=1024)
    p.add_argument("--pad", type=float, default=0.1)
    p.add_argument("--tol", type=int, default=30, help="background colour tolerance, 0-255")
    p.add_argument("--bg", default="white", help="white, transparent, or a hex colour such as #808080")
    a = p.parse_args(argv)
    if a.size < 16:
        p.error("--size is too small")
    if a.pad < 0:
        p.error("--pad must be >= 0")
    if os.path.abspath(a.inp) == os.path.abspath(a.out):
        p.error("--out must differ from --in")
    if not a.out.lower().endswith(".png"):
        p.error("--out must end in .png")
    bg = a.bg.strip().lower()
    if bg == "white":
        a.bg_rgb = (255, 255, 255)
    elif bg == "transparent":
        a.bg_rgb = None
    elif bg.startswith("#") and len(bg) == 7:
        a.bg_rgb = tuple(int(bg[i:i + 2], 16) for i in (1, 3, 5))
    else:
        p.error("--bg must be white, transparent or #rrggbb")
    return a


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def to_srgb_rgba(im):
    """Apply EXIF orientation, convert any ICC profile to sRGB, return RGBA with no metadata."""
    im = ImageOps.exif_transpose(im)
    profile = im.info.get("icc_profile")
    has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
    if im.mode in ("I;16", "I;16B", "I;16L", "I"):
        im = im.point(lambda v: v / 256.0).convert("L")
    if profile and im.mode in ("RGB", "RGBA", "L", "CMYK"):
        try:
            import io
            from PIL import ImageCms
            src = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            dst = ImageCms.createProfile("sRGB")
            rgb_in = im.convert("RGBA") if has_alpha else im
            alpha = rgb_in.getchannel("A") if has_alpha else None
            base = rgb_in.convert("RGB") if im.mode != "CMYK" else im
            conv = ImageCms.profileToProfile(base, src, dst, outputMode="RGB")
            im = conv
            if alpha is not None:
                im = Image.merge("RGBA", (*conv.split(), alpha))
            print("icc: converted embedded profile to sRGB")
        except Exception as e:
            print("WARN icc profile could not be applied (%s), pixels used as is" % e)
    return im.convert("RGBA"), has_alpha


def meaningful_alpha(rgba):
    a = rgba.getchannel("A")
    lo, _ = a.getextrema()
    if lo >= 250:
        return None
    hist = a.histogram()
    transparent_px = sum(hist[:250])
    if transparent_px < 0.001 * rgba.width * rgba.height:
        return None
    return a


def corner_colour(small, tol):
    w, h = small.size
    n = max(2, int(min(w, h) * 0.04))
    cols = []
    for box in ((0, 0, n, n), (w - n, 0, w, n), (0, h - n, n, h), (w - n, h - n, w, h)):
        cols.append(small.crop(box).resize((1, 1), Image.BOX).getpixel((0, 0))[:3])
    bg = tuple(sorted(c[i] for c in cols)[len(cols) // 2] for i in range(3))   # per-channel median
    spread = max(max(abs(c[i] - bg[i]) for i in range(3)) for c in cols)
    return bg, spread, cols


def background_mask_small(small, bg, tol):
    """Subject mask ('L', 255 = subject) at working size: not within tol of bg, or enclosed by subject."""
    diff = ImageChops.difference(small.convert("RGB"), Image.new("RGB", small.size, bg))
    r, g, b = diff.split()
    d = ImageChops.lighter(ImageChops.lighter(r, g), b)
    bg_like = d.point(lambda v: 255 if v <= tol else 0)
    w, h = bg_like.size
    flood = bg_like.copy()
    step = max(1, min(w, h) // 64)
    seeds = [(x, y) for x in range(0, w, step) for y in (0, h - 1)] + \
            [(x, y) for y in range(0, h, step) for x in (0, w - 1)]
    for s in seeds:
        if flood.getpixel(s) == 255:
            ImageDraw.floodfill(flood, s, 128)
    return flood.point(lambda v: 0 if v == 128 else 255)


def robust_bbox(mask):
    """Bounding box ignoring isolated specks: a row or column counts only if >= 2 px of it is subject."""
    w, h = mask.size
    cols = list(mask.resize((w, 1), Image.BOX).tobytes())
    rows = list(mask.resize((1, h), Image.BOX).tobytes())
    cmin = 255.0 * 2 / h
    rmin = 255.0 * 2 / w
    xs = [i for i, v in enumerate(cols) if v >= cmin]
    ys = [i for i, v in enumerate(rows) if v >= rmin]
    if not xs or not ys:
        return None
    return xs[0], ys[0], xs[-1] + 1, ys[-1] + 1


def main(a):
    try:
        src = Image.open(a.inp)
        src.load()
    except Exception as e:
        fail("cannot read %s: %s" % (a.inp, e))
    in_fmt = src.format
    rgba, _ = to_srgb_rgba(src)
    W, H = rgba.size
    print("input %s %dx%d mode %s" % (in_fmt, W, H, src.mode))

    alpha = meaningful_alpha(rgba)
    scale = min(1.0, WORK_MAX / max(W, H))
    if alpha is not None:
        print("subject from: existing alpha channel")
        mask_full = alpha
        small_mask = alpha.resize((max(1, round(W * scale)), max(1, round(H * scale))), Image.BILINEAR) \
            .point(lambda v: 255 if v > 10 else 0)
        sbox = robust_bbox(small_mask)
        bg_info = None
    else:
        small = rgba.convert("RGB").resize((max(1, round(W * scale)), max(1, round(H * scale))), Image.BOX)
        bg, spread, corners = corner_colour(small, a.tol)
        print("subject from: corner background colour %s (corners %s)" % (bg, corners))
        if spread > a.tol:
            print("WARN corner colours differ by %d (> tol %d): the background is not uniform, "
                  "the subject outline may be wrong" % (spread, a.tol))
        small_mask = background_mask_small(small, bg, a.tol)
        sbox = robust_bbox(small_mask)
        mask_full = small_mask.resize((W, H), Image.BILINEAR)
        bg_info = bg
    if sbox is None:
        fail("no subject found (the whole image matches the background; adjust --tol)")
    sx, sy = W / small_mask.width, H / small_mask.height
    x0, y0 = max(0, int(sbox[0] * sx)), max(0, int(sbox[1] * sy))
    x1, y1 = min(W, int(round(sbox[2] * sx))), min(H, int(round(sbox[3] * sy)))
    bw, bh = x1 - x0, y1 - y0

    fill_w, fill_h = bw / W, bh / H
    fill = max(fill_w, fill_h)
    print("subject bbox (input px): x %d-%d, y %d-%d, %dx%d" % (x0, x1, y0, y1, bw, bh))
    print("fill of input frame: width %.1f%%, height %.1f%%, area %.1f%% (warning basis: larger side %.1f%%)"
          % (fill_w * 100, fill_h * 100, fill_w * fill_h * 100, fill * 100))
    tol_px = max(1, int(0.003 * max(W, H)))
    touching = [n for n, hit in (("left", x0 <= tol_px), ("right", x1 >= W - tol_px),
                                 ("top", y0 <= tol_px), ("bottom", y1 >= H - tol_px)) if hit]
    if touching:
        print("WARN subject touches the %s edge: it is probably cropped, and image-to-3D will invent the "
              "missing part. Use a reference with the whole subject in frame." % ", ".join(touching))
    if fill < MIN_FILL:
        print("WARN subject fills only %.0f%% of the input frame (< %.0f%%): little detail for the generator, "
              "use a closer or larger source" % (fill * 100, MIN_FILL * 100))

    # square canvas around the subject
    side = max(1, int(round(max(bw, bh) * (1 + 2 * a.pad))))
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    ox, oy = int(round(cx - side / 2.0)), int(round(cy - side / 2.0))
    fg = rgba.copy()
    fg.putalpha(mask_full)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(fg, (-ox, -oy))
    if a.bg_rgb is not None:
        flat = Image.new("RGBA", (side, side), a.bg_rgb + (255,))
        flat.alpha_composite(canvas)
        canvas = flat.convert("RGB")
    out = canvas.resize((a.size, a.size), Image.LANCZOS)
    if a.size > side * 1.25:
        print("WARN subject crop is %d px, upscaled %.2fx to %d: output is soft" % (side, a.size / side, a.size))
    pad_px = (side - max(bw, bh)) / 2.0
    ob = (round((x0 - ox) * a.size / side), round((y0 - oy) * a.size / side),
          round((x1 - ox) * a.size / side), round((y1 - oy) * a.size / side))
    print("subject bbox (output px): x %d-%d, y %d-%d; fills %.1f%% of the output frame (padding %.0f px each side before resize)"
          % (ob[0], ob[2], ob[1], ob[3], 100.0 * max(ob[2] - ob[0], ob[3] - ob[1]) / a.size, pad_px))

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    out.save(a.out, format="PNG", optimize=True)     # no pnginfo, no exif, no icc: nothing carried over
    print("wrote %s (%dx%d, %s, background %s)" % (a.out, a.size, a.size, out.mode,
                                                  "transparent" if a.bg_rgb is None else "#%02x%02x%02x" % a.bg_rgb))


if __name__ == "__main__":
    main(parse(sys.argv[1:]))
