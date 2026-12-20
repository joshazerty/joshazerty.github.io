#!/usr/bin/env python3
"""Write the chosen-style renders to prototypes/assets/renders/.

    python3 make_finals.py            # style S2 matte, 100 px/A (2x)

* mol-<name>.png/.webp     the six study molecules (copied from ../out/<style>/
                           when present, else rendered), same scale as the study
* mol-radical/cf3/hcof/cf3cof  extra species for the refrigerant-to-TFA scheme,
                           same scale, so they sit next to mol-hfc134a / mol-tfa
* hero-re-bpy.png/.webp    the Re complex at ~1600 px longest side
"""

import argparse
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from molrender import orient_for, render, atom_radius, projected_bbox, STYLES  # noqa: E402
from molecules import build  # noqa: E402

OUT = os.path.join(HERE, "..", "out")
DEST = os.path.normpath(os.path.join(HERE, "..", "..", "..", "assets", "renders"))

STUDY = {"hfc134a": "mol-hfc134a", "tfa": "mol-tfa", "hfa-diol": "mol-hfa-diol",
         "quinoxaline": "mol-quinoxaline", "re-bpy": "mol-re-bpy",
         "perrhenate": "mol-perrhenate"}
EXTRA = {"radical": "mol-radical", "cf3": "mol-cf3", "hcof": "mol-hcof",
         "cf3cof": "mol-cf3cof"}


def webp(png):
    im = Image.open(png)
    out = os.path.splitext(png)[0] + ".webp"
    im.save(out, "WEBP", quality=90, alpha_quality=100, method=6)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--style", default="matte")
    ap.add_argument("--ppa", type=float, default=100.0)
    ap.add_argument("--hero-px", type=int, default=1600)
    a = ap.parse_args()
    os.makedirs(DEST, exist_ok=True)
    log = []

    def one(key, name, threads=1):
        dst = os.path.join(DEST, name + ".png")
        src = os.path.join(OUT, a.style, key + ".png")
        if key in STUDY and os.path.exists(src):
            shutil.copy(src, dst)
            info = dict(seconds=0.0, px=Image.open(dst).size)
        else:
            mol, *_, view = build(key)
            info = render(mol, a.style, dst, ppa=a.ppa, view=view, threads=threads)
        w = webp(dst)
        log.append((name, info["px"], os.path.getsize(dst), os.path.getsize(w), info["seconds"]))

    jobs = list(STUDY.items()) + list(EXTRA.items())
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda kv: one(*kv), jobs))

    # hero: same view and lighting, scale chosen so the longest side ~ hero_px
    mol, *_, view = build("re-bpy")
    P = orient_for(mol, view)
    st = STYLES[a.style]
    import numpy as np
    r = np.array([atom_radius(s, st) for s in mol.symbols])
    lo, hi = projected_bbox(P, r, 0.0)
    ext = float((hi - lo).max())
    pad_px = 10
    ppa_h = (a.hero_px - 2 * pad_px) / ext
    dst = os.path.join(DEST, "hero-re-bpy.png")
    t0 = time.time()
    info = render(mol, a.style, dst, ppa=ppa_h, P=P, threads=4)
    w = webp(dst)
    log.append(("hero-re-bpy", info["px"], os.path.getsize(dst), os.path.getsize(w), info["seconds"]))

    for name, px, b, wb, s in sorted(log):
        print(f"{name:18s} {px[0]:5d}x{px[1]:<5d} PNG {b/1024:7.1f} kB  WebP {wb/1024:6.1f} kB  {s:6.1f} s")
    print(f"hero scale: {ppa_h:.1f} px/A")


if __name__ == "__main__":
    main()
