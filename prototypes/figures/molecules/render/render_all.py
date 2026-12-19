#!/usr/bin/env python3
"""Render every molecule of the study in every style.

    python3 render_all.py                       # everything, final quality
    python3 render_all.py --styles matte svg    # a subset
    python3 render_all.py --molecules re-bpy --draft

Writes ../out/<style>/<molecule>.png|svg and merges timings and sizes into
../out/manifest.json (read by make_gallery.py).
"""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from molrender import STYLES, orient_for, render, atom_radius, projected_bbox  # noqa: E402
from molecules import MOLECULES, build  # noqa: E402

OUT = os.path.join(HERE, "..", "out")
PPA = 100.0   # px per angstrom in rasters (2x); SVG uses PPA/2 CSS px per angstrom


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--styles", nargs="*", default=list(STYLES))
    ap.add_argument("--molecules", nargs="*", default=list(MOLECULES))
    ap.add_argument("--ppa", type=float, default=PPA)
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    a = ap.parse_args()

    mpath = os.path.join(OUT, "manifest.json")
    manifest = json.load(open(mpath)) if os.path.exists(mpath) else {}
    jobs = []
    for key in a.molecules:
        mol, label, formula, view = build(key)
        P = orient_for(mol, view)
        for st in a.styles:
            ext = "png" if STYLES[st]["kind"] == "pov" else "svg"
            d = os.path.join(OUT, st)
            os.makedirs(d, exist_ok=True)
            # rough cost: projected area for POV jobs, so big ones start first
            import numpy as np
            r = np.array([atom_radius(s, STYLES[st]) for s in mol.symbols])
            lo, hi = projected_bbox(P, r, 0.25)
            cost = float(np.prod(hi - lo)) if ext == "png" else 0.0
            jobs.append((cost, key, st, mol, P, os.path.join(d, f"{key}.{ext}"),
                         dict(label=label, formula=formula, atoms=len(mol.symbols))))
    jobs.sort(key=lambda j: -j[0])

    def run(j):
        _, key, st, mol, P, path, meta = j
        info = render(mol, st, path, ppa=a.ppa, P=P, threads=1,
                      quality="draft" if a.draft else "final",
                      prefix=f"{key.replace('-', '')}{st[:2]}")
        rec = dict(file=os.path.relpath(path, OUT), bytes=info["size"],
                   seconds=round(info["seconds"], 1), px=info["px"], ppa=a.ppa, **meta)
        print(f"{st:13s} {key:12s} {info['size']/1024:7.1f} kB {info['seconds']:6.1f} s "
              f"{info['px'] or ''}", flush=True)
        return st, key, rec

    t0 = time.time()
    with ThreadPoolExecutor(a.jobs) as ex:
        for st, key, rec in ex.map(run, jobs):
            manifest.setdefault(st, {})[key] = rec
    with open(mpath, "w") as fh:
        json.dump(manifest, fh, indent=1)
    print(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
