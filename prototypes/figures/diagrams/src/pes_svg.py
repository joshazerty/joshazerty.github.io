"""PES figure: raster surface (styles A, C) or hidden-line ruled surface (B),
with vector labels placed by the same camera projection as the POV-Ray render.
"""
from __future__ import annotations

import base64
import io
import math
import os

import numpy as np

import pes
from core import Path, f

HERE = os.path.dirname(os.path.abspath(__file__))
PES_DIR = os.path.normpath(os.path.join(HERE, "..", "pes"))

ARIA = ("A potential energy surface with two minima joined over a saddle point; the minimum-energy path "
        "runs along the valley floor from reactant to product through the transition state.")
ENTRY = ("pes", "Potential energy surface", None, ARIA)

# Labels sit on the (light) surface in both colour schemes, so they use a
# fixed dark ink with a soft light halo rather than the theme variables.
ON_SURFACE_CSS = (".t-onimg{fill:#0b2a45;paint-order:stroke fill;stroke:rgba(255,255,255,.6);"
                  "stroke-width:2.6px;stroke-linejoin:round}"
                  ".t-onimg-warm{fill:#a4470b;paint-order:stroke fill;stroke:rgba(255,255,255,.6);"
                  "stroke-width:2.6px;stroke-linejoin:round}")


def _anchors():
    a = pes.anchors()
    return {k: (v[0] / 2, v[1] / 2) for k, v in a.items()}   # 2x render -> 480 x 300


def _labels(pen, onimg=True):
    A = _anchors()
    cls = "onimg" if onimg else "body"
    warm = "onimg-warm" if onimg else "warm"
    m1, ts, m2 = A["m1"], A["ts"], A["m2"]
    pen.label(m1[0], m1[1] + 24, "reactant", f"body {cls}")
    pen.label(m2[0] + 4, m2[1] + 24, "product", f"body {cls}")
    pen.label(ts[0], ts[1] - 15, "transition state", f"warm {warm}")
    pen.label(ts[0], ts[1] + 30, "minimum-energy path", f"note {cls}")


def _data_uri(path, fmt="WEBP"):
    from PIL import Image
    im = Image.open(path)
    buf = io.BytesIO()
    im.save(buf, fmt, quality=88, method=6)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()


def ruled(pen, n_lines=30):
    """Hidden-line ruled surface (lines of constant z), painted far to near."""
    pes.fit_camera()
    rows = []
    for j in range(n_lines + 1):
        z = pes.RZ * (1 - 2 * j / n_lines) * 0.995      # far (+z) first
        lim = pes.RX * math.sqrt(max(0.0, 1 - (z / pes.RZ) ** 2))
        if lim < 0.05:
            continue
        xs = np.linspace(-lim, lim, 90)
        pts = [pes.project((x, float(pes.height(x, z)), z)) for x in xs]
        pts = [(px / 2, py / 2) for px, py in pts]
        rows.append(pts)
    for pts in rows:
        poly = pts + [(pts[-1][0], 300.0), (pts[0][0], 300.0)]
        pen.add("line", f'<path class="pes-fill" d="{Path(poly, smooth=False, closed=True).d()}"/>')
        pen.add("line", f'<path class="pes-row" d="{Path(pts, smooth=True).d()}"/>')
    path, m1, ts, m2 = pes.mep()
    mp = [pes.project((x, float(pes.height(x, z)) + 0.01, z)) for x, z in path]
    pen.add("top", f'<path class="pes-mep" d="{Path([(a / 2, b / 2) for a, b in mp], smooth=True).d()}"/>')
    for (x, z), role in ((m1, "ink"), (m2, "ink"), (ts, "warm")):
        px, py = pes.project((x, float(pes.height(x, z)) + 0.02, z))
        pen.add("top", f'<circle class="dt dt-{role}-ring" cx="{f(px / 2)}" cy="{f(py / 2)}" r="4.5"/>')


RULED_CSS = (".pes-fill{fill:var(--dg-paper)}"
             ".pes-row{fill:none;stroke:var(--dg-ink);stroke-width:.85;opacity:.75}"
             ".pes-mep{fill:none;stroke:var(--dg-accent);stroke-width:2.4;stroke-linecap:round}"
             ".dt-ink-ring{fill:var(--dg-ink);stroke:var(--dg-paper);stroke-width:2}")


def figure(Style, narrow, uid, ground, embed=False, text_mode="live"):
    W, H = 480, 300
    pen = Style(W, H, uid=uid, narrow=narrow, text_mode=text_mode)
    extra_css = ON_SURFACE_CSS
    if Style.key == "b":
        ruled(pen)
        extra_css += RULED_CSS
        _labels(pen, onimg=False)
    else:
        png = os.path.join(PES_DIR, f"pes-{Style.key}.png")
        href = _data_uri(png) if embed else f"pes/pes-{Style.key}.png"
        pen.add("bg", f'<image href="{href}" x="0" y="0" width="{W}" height="{H}"/>')
        _labels(pen)
    svg = pen.svg(ARIA, extra_class="v-narrow" if narrow else "v-wide")
    scoped = "".join(f"#{uid} {rule}}}" for rule in extra_css.split("}") if rule.strip())
    svg = svg.replace("<svg ", f'<svg id="{uid}" ', 1)
    i = svg.index(">") + 1
    return svg[:i] + f"<style>{scoped}</style>" + svg[i:]
