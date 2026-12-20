#!/usr/bin/env python3
"""Post-process the raw POV-Ray renders.

  T1, T2  : copied as is
  T3      : T2 render, slab (mask pass) faded to transparent towards the frame
            edges with an elliptical vignette; adsorbates, clusters and the tip
            stay opaque.
Every image is written as an optimised PNG (libimagequant palette + oxipng)
and a WebP to out/, plus a 800 px WebP for the gallery thumbnails.
Final picks are copied to ../../assets/renders/scene-<name>.{png,webp}.

    python3 post.py            # all scenes
    python3 post.py --picks    # also copy the chosen treatment per scene
    python3 post.py --gas      # gas-phase scenes (T4 and its dark twin T4d)
"""
import argparse
import json
import os

import imagequant
import numpy as np
import oxipng
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")
OUT = os.path.join(HERE, "out")
FINAL = os.path.abspath(os.path.join(HERE, "..", "..", "assets", "renders"))
os.makedirs(OUT, exist_ok=True)

SCENES = ["ru10-tio2", "stm-au111", "re-graphene", "hfa-ice"]
# vignette centre (fraction of width, height) and inner/outer radius
FADE = {
    "ru10-tio2": dict(c=(0.50, 0.55), r=(0.42, 0.98)),
    "stm-au111": dict(c=(0.52, 0.58), r=(0.36, 0.95), keep_edges=True, halo=(60, 210), edge=110),
    "re-graphene": dict(c=(0.50, 0.54), r=(0.38, 0.97)),
    "hfa-ice": dict(c=(0.52, 0.56), r=(0.42, 0.98), halo=(40, 150), edge=120),
}
# slab brightness for the dark-ground variants (scene-<name>-dark.*)
DARK = {"re-graphene": 0.40, "hfa-ice": 0.42}
PICKS = {"ru10-tio2": "T3", "stm-au111": "T3", "re-graphene": "T3", "hfa-ice": "T3"}


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def fade(scene, dim=1.0):
    rgba = np.asarray(Image.open(os.path.join(RAW, f"{scene}-T2.png")).convert("RGBA")).astype(np.float32) / 255
    mrgb = np.asarray(Image.open(os.path.join(RAW, f"{scene}-mask.png")).convert("RGB")).astype(np.float32) / 255
    mask, subject = mrgb[..., 0], mrgb[..., 2]   # R = substrate, G = tip, B = adsorbate/cluster
    H, W = mask.shape
    p = FADE[scene]
    y, x = np.mgrid[0:H, 0:W]
    dx = (x / W - p["c"][0]) / 0.5
    dy = (y / H - p["c"][1]) / 0.5
    d = np.sqrt(dx ** 2 + dy ** 2)
    v = 1 - smoothstep(p["r"][0], p["r"][1], d)
    if p.get("halo"):
        # keep a soft disc of substrate around every adsorbate, wherever it sits in the frame
        dist = distance_transform_edt(subject < 0.5)
        v = np.maximum(v, 1 - smoothstep(p["halo"][0], p["halo"][1], dist))
        v = gaussian_filter(v, 40)          # round the outline into one soft island
        # ... but never a hard frame edge
        e = np.minimum.reduce([x, W - 1 - x, y, H - 1 - y]).astype(np.float32)
        v *= smoothstep(0, p.get("edge", 90), e)
    m = np.clip(mask * 1.6, 0, 1)          # partial (anti-aliased) slab pixels count as slab
    a = rgba[..., 3] * (1 - m * (1 - v))
    if not p.get("keep_edges"):
        a *= 1 - smoothstep(1.12, 1.30, d)  # nothing survives right at the frame edge
    out = rgba.copy()
    if dim != 1.0:
        # dark-ground variant: dim the slab only, so a pale surface does not glow
        out[..., :3] *= (1 - m * (1 - dim))[..., None]
    out[..., 3] = a
    return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")


def save_png(im, path, quantize=True):
    if quantize:
        try:
            q = imagequant.quantize_pil_image(im, dithering_level=1.0, max_colors=256,
                                              min_quality=80, max_quality=98)
        except RuntimeError:
            # soft focal blur has more colours than a palette holds at that quality;
            # take the best palette it can make (the WebP is the main format anyway)
            q = imagequant.quantize_pil_image(im, dithering_level=1.0, max_colors=256,
                                              min_quality=0, max_quality=98)
        q.save(path, optimize=True)
    else:
        im.save(path, optimize=True)
    oxipng.optimize(path, level=3, strip=oxipng.StripChunks.safe())
    return os.path.getsize(path)


def save_webp(im, path, q=86):
    im.save(path, "WEBP", quality=q, method=6, alpha_quality=90)
    return os.path.getsize(path)


# gas-phase scenes: no substrate to fade; the depth-of-field render (T4) is the
# pick, with its rim-lit twin (T4d) for dark pages
GAS = ["atmos-oh"]


def gas_scenes():
    os.makedirs(FINAL, exist_ok=True)
    for s in GAS:
        for t, suffix in (("T4", ""), ("T4d", "-dark")):
            im = Image.open(os.path.join(RAW, f"{s}-{t}.png")).convert("RGBA")
            base = os.path.join(OUT, f"{s}-{t}")
            save_png(im, base + ".png")
            save_webp(im, base + ".webp")
            save_webp(im.resize((800, 500), Image.LANCZOS), base + "-800.webp", q=84)
            for ext, fn in (("png", save_png), ("webp", save_webp)):
                dst = os.path.join(FINAL, f"scene-{s}{suffix}.{ext}")
                print("pick", os.path.relpath(dst, HERE), fn(im, dst) // 1000, "kB", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--picks", action="store_true")
    ap.add_argument("-s", "--scenes", default=",".join(SCENES))
    ap.add_argument("--dark", action="store_true", help="only write the dark-ground variants")
    ap.add_argument("--gas", action="store_true", help="only the gas-phase scenes")
    a = ap.parse_args()
    if a.gas:
        gas_scenes()
        return
    if a.dark:
        for s, dim in DARK.items():
            im = fade(s, dim)
            for ext, fn in (("png", save_png), ("webp", save_webp)):
                dst = os.path.join(FINAL, f"scene-{s}-dark.{ext}")
                print("dark", os.path.relpath(dst, HERE), fn(im, dst) // 1000, "kB", flush=True)
        return
    sizes = {}
    sp = os.path.join(OUT, "sizes.json")
    if os.path.exists(sp):
        sizes = json.load(open(sp))
    for s in a.scenes.split(","):
        for t in ("T1", "T2", "T3"):
            if t == "T3":
                im = fade(s)
            else:
                im = Image.open(os.path.join(RAW, f"{s}-{t}.png")).convert("RGBA")
            base = os.path.join(OUT, f"{s}-{t}")
            raw_png = base + "-lossless.png"
            n0 = save_png(im, raw_png, quantize=False)
            n1 = save_png(im, base + ".png")
            n2 = save_webp(im, base + ".webp")
            th = im.resize((800, 500), Image.LANCZOS)
            n3 = save_webp(th, base + "-800.webp", q=84)
            os.remove(raw_png)
            sizes[f"{s}-{t}"] = dict(png_lossless=n0, png=n1, webp=n2, webp800=n3)
            print(f"{s}-{t}: lossless {n0/1e3:.0f} kB, png8 {n1/1e3:.0f} kB, "
                  f"webp {n2/1e3:.0f} kB, webp800 {n3/1e3:.0f} kB", flush=True)
    json.dump(sizes, open(sp, "w"), indent=1)
    if a.picks:
        os.makedirs(FINAL, exist_ok=True)
        names = {"ru10-tio2": "scene-ru10-tio2", "stm-au111": "scene-stm-au111",
                 "re-graphene": "scene-re-graphene", "hfa-ice": "scene-hfa-ice"}
        for s, t in PICKS.items():
            for ext in ("png", "webp"):
                src = os.path.join(OUT, f"{s}-{t}.{ext}")
                dst = os.path.join(FINAL, f"{names[s]}.{ext}")
                with open(src, "rb") as f, open(dst, "wb") as g:
                    g.write(f.read())
                print("pick", os.path.relpath(dst, HERE), os.path.getsize(dst) // 1000, "kB")


if __name__ == "__main__":
    main()
