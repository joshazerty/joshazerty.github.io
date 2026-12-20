"""Three style families behind one drawing API.

A diagram talks to a Pen:  pen.curve(path, "main"), pen.arrow(path, "accent"),
pen.node(x, y, r, "plain", text="2"), pen.label(x, y, "resting state", "note")...
The Pen subclasses decide fills, stroke weights, arrowheads, fonts, depth.

All colours are CSS custom properties (--dg-*), so one drawing works on a
light and a dark ground; see VARS below for both sets.
"""
from __future__ import annotations

import math

from core import (Path, HeadShape, arrow_parts, poly_d, rrect_d, parse_markup,
                  esc, f, sub, add, mul, norm, perp)
import textengine as te

# --------------------------------------------------------------------------
# Colour tokens (light / dark).  Site palette: KU Leuven blue #004070 with
# tint #d4e7f3, light blue #52bdec for dark mode, warm #d9711f for one cue.
# --------------------------------------------------------------------------

VARS = {
    "light": {
        "paper": "#fcfcfd", "ink": "#16181d", "ink-2": "#3c424e", "muted": "#666d7b",
        "faint": "#9aa1ad", "line": "#c8cdd7", "line-soft": "#e0e3e9",
        "fill": "#f0f2f5", "fill-2": "#e3e7ec", "card": "#ffffff",
        "accent": "#004070", "accent-2": "#2c6a99", "accent-soft": "#d4e7f3",
        "accent-faint": "#ebf3f9", "on-accent": "#ffffff",
        "warm": "#d9711f", "warm-soft": "#fbe5d2", "on-warm": "#ffffff",
        "shadow": "rgba(20, 30, 50, 0.13)", "shadow-2": "rgba(20, 30, 50, 0.07)",
        # sphere shading (style C)
        "sph-hi": "#ffffff", "sph": "#dfe3e9", "sph-lo": "#aab2be",
        "sph-acc-hi": "#7fb0d6", "sph-acc": "#1b5a8c", "sph-acc-lo": "#00223c",
        "sph-warm-hi": "#ffd0a3", "sph-warm": "#df7424", "sph-warm-lo": "#9c430a",
        "grad-top": "0.30", "grad-bot": "0",
        "rb0": "#0a345a", "rb1": "#10497a", "rb2": "#1c5f94", "rb3": "#3479ab", "rb4": "#6fa3cc",
    },
    "dark": {
        "paper": "#0e1014", "ink": "#e9ebef", "ink-2": "#c2c7d1", "muted": "#939bab",
        "faint": "#5f6775", "line": "#3a414d", "line-soft": "#262b34",
        "fill": "#191d24", "fill-2": "#242a33", "card": "#151920",
        "accent": "#52bdec", "accent-2": "#3c95c0", "accent-soft": "#123247",
        "accent-faint": "#0d2130", "on-accent": "#06131c",
        "warm": "#f0913d", "warm-soft": "#3a2413", "on-warm": "#160b02",
        "shadow": "rgba(0, 0, 0, 0.55)", "shadow-2": "rgba(0, 0, 0, 0.35)",
        "sph-hi": "#8a93a3", "sph": "#3a414d", "sph-lo": "#161a20",
        "sph-acc-hi": "#c9eefc", "sph-acc": "#3fa9d9", "sph-acc-lo": "#0d4560",
        "sph-warm-hi": "#ffd9b5", "sph-warm": "#ec8a35", "sph-warm-lo": "#7a3507",
        "grad-top": "0.34", "grad-bot": "0",
        "rb0": "#17506f", "rb1": "#23729a", "rb2": "#3391bf", "rb3": "#4fb0de", "rb4": "#98d6f2",
    },
}


def var_block(mode, selector):
    body = ";".join(f"--dg-{k}:{v}" for k, v in VARS[mode].items())
    return f"{selector}{{{body}}}"


SANS_STACK = "'Diagram Symbols Sans', system-ui, sans-serif"
SERIF_STACK = "'Diagram Symbols Serif', Georgia, serif"


def stack(family):
    tail = SERIF_STACK if family in te.SERIF else SANS_STACK
    return f"'{family}', {tail}"


# --------------------------------------------------------------------------
# Base pen
# --------------------------------------------------------------------------

LAYERS = ["bg", "area", "grid", "under", "line", "arrow", "node", "label", "top"]


class Pen:
    key = "x"
    title = ""
    head = HeadShape()
    fonts: dict = {}
    css_rules = ""

    def __init__(self, W, H, uid="d", narrow=False, text_mode="live"):
        self.W, self.H, self.uid, self.narrow = W, H, uid, narrow
        self.text_mode = text_mode     # "live" <text> or "path" outlines
        self.layers = {k: [] for k in LAYERS}
        self.defs = []
        self._defs_keys = set()

    # ---- infrastructure --------------------------------------------------
    def id(self, name):
        return f"{self.uid}-{name}"

    def add(self, layer, s):
        self.layers[layer].append(s)

    def define(self, key, s):
        if key not in self._defs_keys:
            self._defs_keys.add(key)
            self.defs.append(s)

    def font(self, role):
        return self.fonts.get(role, self.fonts["body"])

    def text_width(self, text, role="body"):
        return te.measure(text, self.font(role))

    # ---- primitives --------------------------------------------------------
    def curve(self, path: Path, role="main", layer="line", extra=""):
        self.add(layer, f'<path class="c c-{role}" d="{path.d()}"{extra}/>')

    def raw(self, layer, s):
        self.add(layer, s)

    def area(self, d, role="under", layer="area"):
        if isinstance(d, Path):
            d = d.d()
        self.add(layer, f'<path class="a a-{role}" d="{d}"/>')

    def area_under(self, path: Path, base_y, role="under", layer="area"):
        """Fill between a curve and a horizontal baseline."""
        pts = path.pts
        p = Path(list(pts) + [(pts[-1][0], base_y), (pts[0][0], base_y)], smooth=False, closed=True)
        # keep the curve smooth: emit the smooth part then close with lines
        d = path.d() + f"L{f(pts[-1][0])} {f(base_y)}L{f(pts[0][0])} {f(base_y)}Z"
        self.area(d, role, layer)

    def arrow(self, path: Path, role="ink", start=False, end=True, gap0=0.0, gap1=0.0,
              layer="arrow", head: HeadShape | None = None, dash=False):
        hs = head or self.head
        shaft, heads = arrow_parts(path, hs, start, end, gap0, gap1)
        cls = f"ar ar-{role}" + (" ar-dash" if dash else "")
        g = [f'<path class="{cls}" d="{shaft.d()}"/>']
        for h in heads:
            g.append(f'<path class="ah ah-{role}" d="{poly_d(h)}"/>')
        self.add(layer, "".join(g))

    def dot(self, x, y, role="ink", r=None, layer="node"):
        r = r or 4.0
        self.add(layer, f'<circle class="dt dt-{role}" cx="{f(x)}" cy="{f(y)}" r="{f(r)}"/>')

    def node(self, x, y, r, role="plain", text=None, text_role="num", layer="node"):
        self.add(layer, f'<circle class="n n-{role}" cx="{f(x)}" cy="{f(y)}" r="{f(r)}"/>')
        if text:
            self.label(x, y + self.font(text_role)["size"] * 0.36, text, f"{text_role} on-{role}")

    def card(self, x, y, w, h, role="plain", r=10, layer="bg"):
        self.add(layer, f'<path class="cd cd-{role}" d="{rrect_d(x, y, w, h, r)}"/>')

    def rule(self, x0, y0, x1, y1, role="guide", layer="grid"):
        self.add(layer, f'<path class="c c-{role}" d="M{f(x0)} {f(y0)}L{f(x1)} {f(y1)}"/>')

    def label(self, x, y, text, role="body", anchor="middle", halo=False, lh=None, layer="label",
              clamp=True):
        base_role = role.split()[0]
        font = self.font(base_role)
        lh = lh or font["size"] * 1.28
        cls = f"t t-{role.replace(' ', ' t-')}" + (" h" if halo is True else "")
        for i, line in enumerate(text.split("\n")):
            yy = y + i * lh
            w = te.measure(line, font)
            x0 = x - {"start": 0, "middle": w / 2, "end": w}[anchor]
            if clamp:
                shift = max(0.0, 4 - x0) - max(0.0, x0 + w - (self.W - 4))
                x0 += shift
            else:
                shift = 0.0
            if halo == "box":
                pad, hgt = 5, font["size"] * 1.15
                self.add(layer, f'<path class="kb" d="{rrect_d(x0 - pad, yy - font["size"] * 0.82, w + 2 * pad, hgt + 2, 3)}"/>')
            self._last_label_box = (x0, yy - font["size"] * 0.75, x0 + w, yy + font["size"] * 0.25)
            xx = x + shift
            if self.text_mode == "path":
                d, _ = te.to_path_d(line, font, xx, yy, anchor)
                self.add(layer, f'<path class="{cls}" d="{d}"/>')
            else:
                self.add(layer, self._live_text(xx, yy, line, cls, anchor, font))

    def _live_text(self, x, y, line, cls, anchor, font):
        size = font["size"]
        parts = []
        cur = 0.0  # current baseline offset
        for run in parse_markup(line):
            text = run.text.upper() if font.get("upper") else run.text
            target = {"": 0.0, "sub": te.SUB_SHIFT * size, "sup": te.SUP_SHIFT * size}[run.shift]
            attrs = []
            if target != cur:
                attrs.append(f'dy="{f(target - cur)}"')
                cur = target
            if run.shift:
                attrs.append(f'font-size="{f(size * te.SUB_SCALE)}"')
            if run.italic:
                attrs.append('class="i"')
            a = (" " + " ".join(attrs)) if attrs else ""
            parts.append(f"<tspan{a}>{esc(text)}</tspan>" if a else esc(text))
        anchor_attr = "" if anchor == "start" else f' text-anchor="{anchor}"'
        return f'<text class="{cls}" x="{f(x)}" y="{f(y)}"{anchor_attr}>{"".join(parts)}</text>'

    # ---- style hooks used by some diagrams -------------------------------
    def tube(self, segments):
        """Helix/tube drawing: segments = [(Path, depth in [-1, 1])]."""
        for p, z in segments:
            role = "tube-front" if z >= 0 else "tube-back"
            self.curve(p, role, layer="line")

    def ribbon(self, polys):
        """polys: [(points, front: bool, tone 0..4)] already in painter order."""
        for pts, front, tone in polys:
            cls = self._rb_class(front, tone)
            self.add("line" if front else "under", f'<path class="rb {cls}" d="{poly_d(pts)}"/>')

    def _rb_class(self, front, tone):
        return "rb-front" if front else "rb-back"

    def helix(self, strands, rungs):
        """Double helix: rungs and back strands first, then front strands with a
        paper-coloured knockout so crossings read as over/under."""
        for a, b in rungs:
            self.add("under", f'<path class="hx-rung" d="M{f(a[0])} {f(a[1])}L{f(b[0])} {f(b[1])}"/>')
        for pts, front, z in strands:
            if not front:
                self.add("under", f'<path class="hx hx-back" d="{Path(pts, smooth=True).d()}"/>')
        for i, (pts, front, z) in enumerate(strands):
            if front:
                p = Path(pts, smooth=True)
                L = p.length()
                self.add("line", f'<path class="hx-ko" d="{p.trim(L * 0.2, L * 0.2).d()}"/>')
                self.add("line", self._front_strand(i, p))

    def _front_strand(self, i, p):
        return f'<path class="hx hx-front" d="{p.d()}"/>'

    def badge(self, x, y, r, icon, role="accent"):
        """Small icon disc used in the agent loop."""
        self.node(x, y, r, f"badge-{role}")
        self.icon(icon, x, y, r * 0.55, f"icon-{role}")

    def icon(self, name, x, y, s, role):
        d = ICONS[name](x, y, s)
        self.add("top", f'<path class="ic {role}" d="{d}"/>')

    # ---- output ------------------------------------------------------------
    def css(self):
        """Full CSS for this style, scoped to svg.s-<key>."""
        S = f"svg.s-{self.key}"
        out = []
        for role, fo in self.fonts.items():
            sel = f"{S} .t-{role}"
            rules = [f"font-family:{stack(fo['family'])}", f"font-size:{f(fo['size'])}px",
                     f"font-weight:{fo.get('weight', 400)}"]
            if fo.get("italic"):
                rules.append("font-style:italic")
            if fo.get("tracking"):
                rules.append(f"letter-spacing:{fo['tracking']}em")
            if "fill" in fo:
                rules.append(f"fill:{fo['fill']}")
            out.append(f"{sel}{{{';'.join(rules)}}}")
            ifam = fo.get("italic_family", fo["family"])
            out.append(f"{sel} .i{{font-family:{stack(ifam)};font-style:italic}}")
        out.append(f"{S} .t{{font-kerning:normal;font-optical-sizing:auto}}")
        out.append(f"{S} .t.h{{paint-order:stroke fill;stroke:var(--dg-paper);stroke-width:4px;stroke-linejoin:round}}")
        out.append(f"{S} .kb{{fill:var(--dg-paper)}}")
        out.append(self.css_rules.replace("S ", S + " "))
        return "\n".join(out)

    def svg(self, label="", extra_class="", style_block=""):
        cls = f"dg s-{self.key}" + (" narrow" if self.narrow else "") + (f" {extra_class}" if extra_class else "")
        body = []
        if style_block:
            body.append(f"<style>{style_block}</style>")
        if self.defs:
            body.append("<defs>" + "".join(self.defs) + "</defs>")
        for k in LAYERS:
            if self.layers[k]:
                body.append(f'<g class="L-{k}">' + "".join(self.layers[k]) + "</g>")
        aria = f' role="img" aria-label="{esc(label)}"' if label else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" class="{cls}" viewBox="0 0 {f(self.W)} {f(self.H)}"'
                f'{aria}>' + "".join(body) + "</svg>")


# --------------------------------------------------------------------------
# Icons (agent loop) - drawn on a unit grid, filled shapes
# --------------------------------------------------------------------------

def tube_outline(pts, rt):
    """Closed outline of a constant-width band around a polyline (butt ends)."""
    left, right = [], []
    n = len(pts)
    for i in range(n):
        a = pts[max(0, i - 1)]; b = pts[min(n - 1, i + 1)]
        d = norm(sub(b, a)); nn = perp(d)
        left.append(add(pts[i], mul(nn, rt)))
        right.append(sub(pts[i], mul(nn, rt)))
    dl = Path(left, smooth=True).d()
    dr = Path(list(reversed(right)), smooth=True).d()
    return dl + "L" + dr[1:] + "Z"


def _spark(x, y, s):
    # four-point star
    k = 0.28
    pts = []
    for i in range(8):
        a = math.pi / 2 * (i // 2) + (math.pi / 4 if i % 2 else 0) - math.pi / 2
        r = s if i % 2 == 0 else s * k
        pts.append((x + r * math.cos(a), y + r * math.sin(a)))
    d = ""
    # rounded-ish star: quadratic through inner points
    outer = pts[0::2]; inner = pts[1::2]
    d = f"M{f(outer[0][0])} {f(outer[0][1])}"
    for i in range(4):
        o2 = outer[(i + 1) % 4]
        c = inner[i]
        d += f"Q{f(c[0])} {f(c[1])} {f(o2[0])} {f(o2[1])}"
    return d + "Z"


def _hexagon(x, y, s):
    pts = [(x + s * math.cos(math.radians(30 + 60 * i)), y + s * math.sin(math.radians(30 + 60 * i)))
           for i in range(6)]
    inner = [(x + 0.42 * s * math.cos(math.radians(30 + 60 * i)), y + 0.42 * s * math.sin(math.radians(30 + 60 * i)))
             for i in range(6)]
    return poly_d(pts) + poly_d(list(reversed(inner)))


def _check(x, y, s):
    # a thick check mark as a filled polygon
    w = s * 0.34
    a = (x - s * 0.78, y + s * 0.02)
    b = (x - s * 0.22, y + s * 0.58)
    c = (x + s * 0.86, y - s * 0.56)
    def off(p, q, sgn):
        n = perp(norm(sub(q, p)))
        return mul(n, sgn * w / 2)
    # build outline
    n1 = off(a, b, 1); n2 = off(b, c, 1)
    p = [add(a, n1), add(b, mul(add(n1, n2), 0.9)), add(c, n2), sub(c, n2), sub(b, mul(add(n1, n2), 0.9)), sub(a, n1)]
    return poly_d(p)


def _bubble(x, y, s):
    # speech bubble with three dots cut out: a neutral "language model" mark
    w, h, r = 2.04 * s, 1.52 * s, 0.44 * s
    l, t = x - w / 2, y - h / 2 - 0.12 * s
    rr, b = l + w, t + h
    tx = l + 0.34 * s                     # tail sits under the left of the bubble
    d = (f"M{f(l + r)} {f(t)}H{f(rr - r)}A{f(r)} {f(r)} 0 0 1 {f(rr)} {f(t + r)}"
         f"V{f(b - r)}A{f(r)} {f(r)} 0 0 1 {f(rr - r)} {f(b)}"
         f"H{f(tx + 0.5 * s)}L{f(tx - 0.08 * s)} {f(b + 0.46 * s)}L{f(tx + 0.02 * s)} {f(b)}"
         f"H{f(l + r)}A{f(r)} {f(r)} 0 0 1 {f(l)} {f(b - r)}V{f(t + r)}A{f(r)} {f(r)} 0 0 1 {f(l + r)} {f(t)}Z")
    cy, dr = (t + b) / 2, 0.16 * s
    for cx in (x - 0.52 * s, x, x + 0.52 * s):   # counter-clockwise, so they punch holes
        d += f"M{f(cx + dr)} {f(cy)}A{f(dr)} {f(dr)} 0 1 0 {f(cx - dr)} {f(cy)}A{f(dr)} {f(dr)} 0 1 0 {f(cx + dr)} {f(cy)}Z"
    return d


ICONS = {"spark": _spark, "bubble": _bubble, "hex": _hexagon, "check": _check}


# --------------------------------------------------------------------------
# A  Journal clean
# --------------------------------------------------------------------------

SANS_A = "Instrument Sans"


class StyleA(Pen):
    key = "a"
    title = "A  Journal clean"
    head = HeadShape(length=9.5, half_width=4.6, notch=2.2, inset=0.6)
    fonts = {
        "title": dict(family=SANS_A, weight=600, size=14),
        "body": dict(family=SANS_A, weight=500, size=13),
        "note": dict(family=SANS_A, weight=400, size=12),
        "axis": dict(family=SANS_A, weight=500, size=12),
        "state": dict(family=SANS_A, weight=600, size=13.5),
        "accent": dict(family=SANS_A, weight=600, size=13),
        "warm": dict(family=SANS_A, weight=600, size=13),
        "num": dict(family=SANS_A, weight=600, size=13),
        "small": dict(family=SANS_A, weight=500, size=11),
        "big": dict(family=SANS_A, weight=600, size=15),
        "desc": dict(family=SANS_A, weight=400, size=12.5),
        "var": dict(family=SANS_A, weight=500, size=14.5),
    }
    css_rules = """
S .t-title{fill:var(--dg-ink)} S .t-body{fill:var(--dg-ink-2)} S .t-note{fill:var(--dg-muted)}
S .t-axis{fill:var(--dg-muted)} S .t-state{fill:var(--dg-ink)} S .t-accent{fill:var(--dg-accent)}
S .t-warm{fill:var(--dg-warm)} S .t-num{fill:var(--dg-ink-2)} S .t-small{fill:var(--dg-muted)} S .t-big{fill:var(--dg-ink)}
S .t-on-accent{fill:var(--dg-on-accent)} S .t-on-warm{fill:var(--dg-on-warm)} S .t-on-soft{fill:var(--dg-accent)}
S .t-on-ink{fill:var(--dg-paper)} S .t-desc{fill:var(--dg-muted)} S .t-var{fill:var(--dg-ink-2)}
S .c{fill:none;stroke-linecap:round;stroke-linejoin:round}
S .c-main{stroke:var(--dg-ink-2);stroke-width:2.4}
S .c-alt{stroke:var(--dg-accent);stroke-width:2.4}
S .c-accent{stroke:var(--dg-accent);stroke-width:3.2}
S .c-warm{stroke:var(--dg-warm);stroke-width:3.2}
S .c-muted{stroke:var(--dg-line);stroke-width:1.6}
S .c-faint{stroke:var(--dg-line-soft);stroke-width:1.4}
S .c-guide{stroke:var(--dg-faint);stroke-width:1.3;stroke-dasharray:0.1 4.2}
S .c-axis{stroke:var(--dg-line);stroke-width:1.5}
S .c-lead{stroke:var(--dg-faint);stroke-width:1.2}
S .c-route{stroke:var(--dg-accent);stroke-width:3.4}
S .c-route-halo{stroke:var(--dg-accent-soft);stroke-width:11}
S .c-edge{stroke:var(--dg-line);stroke-width:1.4}
S .c-diab{stroke:var(--dg-line);stroke-width:1.6;stroke-dasharray:5 5}
S .c-tube-back{stroke:var(--dg-accent-soft);stroke-width:7}
S .c-tube-front{stroke:var(--dg-accent);stroke-width:7}
S .c-tube-edge{stroke:var(--dg-paper);stroke-width:10}
S .a-under{fill:none}
S .a-band{fill:var(--dg-accent-soft);opacity:.7}
S .a-band-warm{fill:var(--dg-warm-soft)}
S .a-r0{fill:var(--dg-fill)} S .a-r1{fill:var(--dg-accent-faint)} S .a-r2{fill:var(--dg-accent-soft)}
S .a-ring{fill:var(--dg-fill)}
S .a-slab{fill:var(--dg-fill-2)} S .a-slab-top{fill:var(--dg-fill)}
S .a-hot{fill:var(--dg-warm);opacity:.17}
S .ar{fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-width:2}
S .ar-ink{stroke:var(--dg-ink-2)} S .ah-ink{fill:var(--dg-ink-2);stroke:var(--dg-ink-2)}
S .ar-muted{stroke:var(--dg-faint)} S .ah-muted{fill:var(--dg-faint);stroke:var(--dg-faint)}
S .ar-accent{stroke:var(--dg-accent);stroke-width:2.6} S .ah-accent{fill:var(--dg-accent);stroke:var(--dg-accent)}
S .ar-warm{stroke:var(--dg-warm);stroke-width:2.6} S .ah-warm{fill:var(--dg-warm);stroke:var(--dg-warm)}
S .ar-cycle{stroke:var(--dg-ink-2);stroke-width:2.4} S .ah-cycle{fill:var(--dg-ink-2);stroke:var(--dg-ink-2)}
S .ar-dash{stroke-dasharray:0.1 5}
S .c-loop{stroke:var(--dg-accent);stroke-width:2.6}
S .ar-axis{stroke:var(--dg-line);stroke-width:1.4} S .ah-axis{fill:var(--dg-line);stroke:var(--dg-line)}
S .ah{stroke-width:1;stroke-linejoin:round}
S .n-plain{fill:var(--dg-fill-2)}
S .n-soft{fill:var(--dg-accent-soft)}
S .n-accent{fill:var(--dg-accent)}
S .n-warm{fill:var(--dg-warm)}
S .n-ink{fill:var(--dg-ink-2)}
S .n-small{fill:var(--dg-fill-2)}
S .n-route{fill:var(--dg-accent)}
S .n-ring{fill:var(--dg-paper);stroke:var(--dg-accent);stroke-width:2.5}
S .n-badge-accent{fill:var(--dg-accent-soft)} S .n-badge-warm{fill:var(--dg-warm-soft)} S .n-badge-ink{fill:var(--dg-fill-2)}
S .ic{stroke:none} S .icon-accent{fill:var(--dg-accent)} S .icon-warm{fill:var(--dg-warm)} S .icon-ink{fill:var(--dg-ink-2)}
S .dt-ink{fill:var(--dg-ink-2)} S .dt-accent{fill:var(--dg-accent)} S .dt-warm{fill:var(--dg-warm)}
S .dt-ring{fill:var(--dg-paper);stroke:var(--dg-ink-2);stroke-width:2}
S .dt-warm-ring{fill:var(--dg-warm);stroke:var(--dg-paper);stroke-width:2.5}
S .dt-accent-ring{fill:var(--dg-accent);stroke:var(--dg-paper);stroke-width:2.5}
S .cd-plain{fill:var(--dg-fill)} S .cd-accent{fill:var(--dg-accent-faint)} S .cd-warm{fill:var(--dg-warm-soft)}
S .cd-pill{fill:var(--dg-accent)}
S .n-e{fill:var(--dg-fill-2)} S .n-e-pol{fill:var(--dg-accent-soft)} S .n-atom{fill:var(--dg-fill-2)}
S .rb-back{fill:var(--dg-accent-soft)} S .rb-front{fill:var(--dg-accent)}
S .rb-edge{fill:none}
S .hx{fill:none;stroke-linecap:round}
S .hx-back{stroke:var(--dg-accent-soft);stroke-width:6.5}
S .hx-front{stroke:var(--dg-accent);stroke-width:7}
S .hx-ko{fill:none;stroke:var(--dg-paper);stroke-width:12;stroke-linecap:butt}
S .hx-rung{stroke:var(--dg-line-soft);stroke-width:2.2;stroke-linecap:round}
"""

    def node(self, x, y, r, role="plain", text=None, text_role="num", layer="node"):
        super().node(x, y, r, role, text, text_role, layer)


# --------------------------------------------------------------------------
# B  Editorial ink
# --------------------------------------------------------------------------

SERIF_B = "Newsreader"
SANS_B = "Instrument Sans"


class StyleB(Pen):
    key = "b"
    title = "B  Editorial ink"
    head = HeadShape(length=10.5, half_width=3.7, notch=3.2, inset=0.55)
    fonts = {
        "title": dict(family=SERIF_B, weight=500, size=15.5),
        "body": dict(family=SERIF_B, weight=400, size=14.5),
        "note": dict(family=SANS_B, weight=400, size=11.5),
        "axis": dict(family=SANS_B, weight=500, size=11, tracking=0.02),
        "state": dict(family=SERIF_B, weight=400, size=16, italic=True),
        "accent": dict(family=SERIF_B, weight=500, size=14.5),
        "warm": dict(family=SERIF_B, weight=500, size=14.5),
        "num": dict(family=SERIF_B, weight=500, size=15),
        "small": dict(family=SANS_B, weight=500, size=10.5, tracking=0.02),
        "big": dict(family=SERIF_B, weight=500, size=17),
        "desc": dict(family=SANS_B, weight=400, size=12),
        "var": dict(family=SERIF_B, weight=400, size=16.5),
    }
    css_rules = """
S .t-title{fill:var(--dg-ink)} S .t-body{fill:var(--dg-ink)} S .t-note{fill:var(--dg-muted)}
S .t-axis{fill:var(--dg-muted)} S .t-state{fill:var(--dg-ink)} S .t-accent{fill:var(--dg-accent)}
S .t-warm{fill:var(--dg-warm)} S .t-num{fill:var(--dg-ink)} S .t-small{fill:var(--dg-muted)} S .t-big{fill:var(--dg-ink)}
S .t-on-accent{fill:var(--dg-on-accent)} S .t-on-warm{fill:var(--dg-on-warm)} S .t-on-ink{fill:var(--dg-paper)}
S .t-on-soft{fill:var(--dg-accent)} S .t-on-plain{fill:var(--dg-paper)} S .t-desc{fill:var(--dg-muted)} S .t-var{fill:var(--dg-ink-2)}
S .c{fill:none;stroke-linecap:round;stroke-linejoin:round}
S .c-main{stroke:var(--dg-ink);stroke-width:1.9}
S .c-alt{stroke:var(--dg-accent);stroke-width:1.9}
S .c-accent{stroke:var(--dg-accent);stroke-width:2.6}
S .c-warm{stroke:var(--dg-warm);stroke-width:2.6}
S .c-muted{stroke:var(--dg-ink);stroke-width:1;opacity:.35}
S .c-faint{stroke:var(--dg-ink);stroke-width:.8;opacity:.22}
S .c-guide{stroke:var(--dg-ink);stroke-width:.9;stroke-dasharray:2 3;opacity:.55}
S .c-axis{stroke:var(--dg-ink);stroke-width:1.1}
S .c-lead{stroke:var(--dg-ink);stroke-width:.8;opacity:.6}
S .c-route{stroke:var(--dg-accent);stroke-width:2.6}
S .c-route-halo{stroke:none}
S .c-edge{stroke:var(--dg-ink);stroke-width:.85;opacity:.38}
S .c-diab{stroke:var(--dg-ink);stroke-width:1;stroke-dasharray:3 3.5;opacity:.5}
S .c-tube-back{stroke:var(--dg-ink);stroke-width:1.6;opacity:.45}
S .c-tube-front{stroke:var(--dg-ink);stroke-width:2.1}
S .c-tube-edge{stroke:var(--dg-paper);stroke-width:7}
S .a-under{fill:none}
S .a-band-warm{fill:var(--dg-warm-soft);opacity:.8}
S .a-r0{fill:none}
S .a-ring{fill:none}
S .a-slab-top{fill:none}
S .a-hot{fill:var(--dg-warm-soft);opacity:.85}
S .hatch{stroke:var(--dg-ink);stroke-width:.7;opacity:.4}
S .ar{fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.5}
S .ar-ink{stroke:var(--dg-ink)} S .ah-ink{fill:var(--dg-ink);stroke:var(--dg-ink)}
S .ar-muted{stroke:var(--dg-muted)} S .ah-muted{fill:var(--dg-muted);stroke:var(--dg-muted)}
S .ar-accent{stroke:var(--dg-accent);stroke-width:1.9} S .ah-accent{fill:var(--dg-accent);stroke:var(--dg-accent)}
S .ar-warm{stroke:var(--dg-warm);stroke-width:1.9} S .ah-warm{fill:var(--dg-warm);stroke:var(--dg-warm)}
S .ar-cycle{stroke:var(--dg-ink);stroke-width:1.7} S .ah-cycle{fill:var(--dg-ink);stroke:var(--dg-ink)}
S .ar-dash{stroke-dasharray:2 3.5}
S .c-loop{stroke:var(--dg-accent);stroke-width:1.9}
S .ar-axis{stroke:var(--dg-ink);stroke-width:1;opacity:.8} S .ah-axis{fill:var(--dg-ink);stroke:var(--dg-ink);opacity:.8}
S .ah{stroke-width:.6;stroke-linejoin:miter}
S .n-plain{fill:var(--dg-ink)}
S .n-soft{fill:var(--dg-paper);stroke:var(--dg-accent);stroke-width:1.8}
S .n-accent{fill:var(--dg-accent)}
S .n-warm{fill:var(--dg-warm)}
S .n-ink{fill:var(--dg-ink)}
S .n-small{fill:var(--dg-ink);opacity:.42}
S .n-route{fill:var(--dg-accent)}
S .n-ring{fill:var(--dg-paper);stroke:var(--dg-accent);stroke-width:1.8}
S .n-badge-accent,S .n-badge-warm,S .n-badge-ink{fill:none}
S .ic{stroke:none} S .icon-accent{fill:var(--dg-accent)} S .icon-warm{fill:var(--dg-warm)} S .icon-ink{fill:var(--dg-ink)}
S .dt-ink{fill:var(--dg-ink)} S .dt-accent{fill:var(--dg-accent)} S .dt-warm{fill:var(--dg-warm)}
S .dt-ring{fill:var(--dg-paper);stroke:var(--dg-ink);stroke-width:1.5}
S .dt-warm-ring{fill:var(--dg-warm);stroke:var(--dg-paper);stroke-width:2}
S .dt-accent-ring{fill:var(--dg-accent);stroke:var(--dg-paper);stroke-width:2}
S .cd-plain,S .cd-accent,S .cd-warm{fill:none}
S .cd-rule{stroke:var(--dg-ink);stroke-width:1.6;fill:none}
S .cd-rule-accent{stroke:var(--dg-accent);stroke-width:2.2;fill:none}
S .cd-pill{fill:var(--dg-ink)}
S .n-e{fill:var(--dg-paper);stroke:var(--dg-ink);stroke-width:1.3} S .n-e-pol{fill:var(--dg-paper);stroke:var(--dg-accent);stroke-width:1.5}
S .n-atom{fill:var(--dg-ink);opacity:.2}
S .rb-back{fill:var(--dg-paper);stroke:var(--dg-ink);stroke-width:.8;stroke-linejoin:round;opacity:.55}
S .rb-front{fill:var(--dg-paper);stroke:var(--dg-ink);stroke-width:1.5;stroke-linejoin:round}
S .hx{fill:none;stroke-linecap:round}
S .hx-back{stroke:var(--dg-ink);stroke-width:1.4;opacity:.45}
S .hx-front{stroke:var(--dg-ink);stroke-width:2.6}
S .hx-ko{fill:none;stroke:var(--dg-paper);stroke-width:8;stroke-linecap:butt}
S .hx-rung{stroke:var(--dg-ink);stroke-width:.8;opacity:.3}
"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        hid = self.id("hatch"); hid2 = self.id("hatch2")
        self.define("hatch", f'<pattern id="{hid}" width="5" height="5" patternUnits="userSpaceOnUse" '
                    f'patternTransform="rotate(45)"><path class="hatch" d="M0 0V5"/></pattern>')
        self.define("hatch2", f'<pattern id="{hid2}" width="3.2" height="3.2" patternUnits="userSpaceOnUse" '
                    f'patternTransform="rotate(45)"><path class="hatch" d="M0 0V3.2"/></pattern>')

    def area(self, d, role="under", layer="area"):
        if isinstance(d, Path):
            d = d.d()
        fill = ""
        if role in ("r1", "band"):
            fill = f' style="fill:url(#{self.id("hatch")})"'
        elif role in ("r2", "slab"):
            fill = f' style="fill:url(#{self.id("hatch2")})"'
        self.add(layer, f'<path class="a a-{role}" d="{d}"{fill}/>')

    def card(self, x, y, w, h, role="plain", r=10, layer="bg"):
        # Editorial: no boxes, a rule above the block.
        cls = "cd-rule-accent" if role in ("accent", "warm") else "cd-rule"
        self.add(layer, f'<path class="cd {cls}" d="M{f(x)} {f(y)}H{f(x + w)}"/>')

    def badge(self, x, y, r, icon, role="accent"):
        self.icon(icon, x, y, r * 0.62, "icon-accent" if role == "accent" else f"icon-{role}")

    def tube(self, segments):
        # Knot-diagram convention: back strand thinner and broken where the
        # front strand passes over it.
        for p, z in segments:
            if z < 0:
                self.curve(p, "tube-back", layer="under")
        for p, z in segments:
            if z >= 0:
                self.curve(p, "tube-edge", layer="line")
                self.curve(p, "tube-front", layer="line")


# --------------------------------------------------------------------------
# C  Dimensional
# --------------------------------------------------------------------------

SANS_C = "Archivo"


class StyleC(Pen):
    key = "c"
    title = "C  Dimensional"
    head = HeadShape(length=9.5, half_width=4.6, notch=2.2, inset=0.6)
    fonts = {
        "title": dict(family=SANS_C, weight=600, size=14, italic_family="Instrument Sans"),
        "body": dict(family=SANS_C, weight=500, size=13, italic_family="Instrument Sans"),
        "note": dict(family=SANS_C, weight=400, size=12, italic_family="Instrument Sans"),
        "axis": dict(family=SANS_C, weight=500, size=12, italic_family="Instrument Sans"),
        "state": dict(family=SANS_C, weight=600, size=13.5, italic_family="Instrument Sans"),
        "accent": dict(family=SANS_C, weight=600, size=13, italic_family="Instrument Sans"),
        "warm": dict(family=SANS_C, weight=600, size=13, italic_family="Instrument Sans"),
        "num": dict(family=SANS_C, weight=600, size=13, italic_family="Instrument Sans"),
        "small": dict(family=SANS_C, weight=500, size=11, italic_family="Instrument Sans"),
        "big": dict(family=SANS_C, weight=600, size=15, italic_family="Instrument Sans"),
        "desc": dict(family=SANS_C, weight=400, size=12.5, italic_family="Instrument Sans"),
        "var": dict(family=SANS_C, weight=500, size=14.5, italic_family="Instrument Sans"),
    }
    css_rules = StyleA.css_rules + """
S .c-main{stroke:var(--dg-ink-2);stroke-width:2.6}
S .c-alt{stroke:var(--dg-accent);stroke-width:2.6}
S .c-shade{stroke:var(--dg-shadow-2);stroke-width:6;fill:none;stroke-linecap:round;stroke-linejoin:round}
S .st-top{stop-color:var(--dg-accent);stop-opacity:var(--dg-grad-top)}
S .st-bot{stop-color:var(--dg-accent);stop-opacity:var(--dg-grad-bot)}
S .st-wtop{stop-color:var(--dg-warm);stop-opacity:.42} S .st-wbot{stop-color:var(--dg-warm);stop-opacity:0}
S .st-ntop{stop-color:var(--dg-ink-2);stop-opacity:.10} S .st-nbot{stop-color:var(--dg-ink-2);stop-opacity:0}
S .st-hi{stop-color:var(--dg-sph-hi)} S .st-mid{stop-color:var(--dg-sph)} S .st-lo{stop-color:var(--dg-sph-lo)}
S .st-ahi{stop-color:var(--dg-sph-acc-hi)} S .st-amid{stop-color:var(--dg-sph-acc)} S .st-alo{stop-color:var(--dg-sph-acc-lo)}
S .st-whi{stop-color:var(--dg-sph-warm-hi)} S .st-wmid{stop-color:var(--dg-sph-warm)} S .st-wlo{stop-color:var(--dg-sph-warm-lo)}
S .st-card-top{stop-color:var(--dg-card)} S .st-card-bot{stop-color:var(--dg-fill)}
S .fl{flood-color:var(--dg-shadow)}
S .sh{fill:var(--dg-shadow)}
S .cd-plain{fill:var(--dg-card);stroke:var(--dg-line-soft);stroke-width:1}
S .cd-accent{fill:var(--dg-card);stroke:var(--dg-accent);stroke-width:1.5}
S .c-tube-back{stroke:var(--dg-accent-2);stroke-width:7;opacity:.55}
S .c-tube-front{stroke:var(--dg-accent);stroke-width:7}
S .c-tube-hi{stroke:var(--dg-sph-acc-hi);stroke-width:2;opacity:.8}
S .c-tube-edge{stroke:var(--dg-paper);stroke-width:10}
S .rb-back{fill:var(--dg-accent-2);opacity:.42}
S .st-rb0{stop-color:var(--dg-rb0)} S .st-rb1{stop-color:var(--dg-rb1)} S .st-rb3{stop-color:var(--dg-rb3)} S .st-rb4{stop-color:var(--dg-rb4)}
S .rb-t0{fill:var(--dg-rb0)} S .rb-t1{fill:var(--dg-rb1)} S .rb-t2{fill:var(--dg-rb2)}
S .rb-t3{fill:var(--dg-rb3)} S .rb-t4{fill:var(--dg-rb4)}
S .hx-back{stroke:var(--dg-accent-2);stroke-width:6.5;opacity:.4}
S .hx-front{stroke-width:7.5}
S .hx-ko{stroke-width:12.5}
S .hx-hi{fill:none;stroke:#fff;stroke-opacity:.5;stroke-width:1.6;stroke-linecap:round}
"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._grads = set()

    # gradients ------------------------------------------------------------
    def _sphere(self, kind):
        gid = self.id(f"sph-{kind}")
        pre = {"plain": "", "accent": "a", "warm": "w"}[kind]
        self.define(gid, f'<radialGradient id="{gid}" cx="0.5" cy="0.5" r="0.62" fx="0.34" fy="0.3">'
                    f'<stop offset="0" class="st-{pre}hi"/><stop offset="0.55" class="st-{pre}mid"/>'
                    f'<stop offset="1" class="st-{pre}lo"/></radialGradient>')
        return gid

    def _vgrad(self, kind="acc"):
        gid = self.id(f"vg-{kind}")
        a, b = {"acc": ("top", "bot"), "warm": ("wtop", "wbot"), "neutral": ("ntop", "nbot")}[kind]
        self.define(gid, f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
                    f'<stop offset="0" class="st-{a}"/><stop offset="1" class="st-{b}"/></linearGradient>')
        return gid

    def _shadow(self):
        fid = self.id("shadow")
        self.define(fid, f'<filter id="{fid}" x="-20%" y="-20%" width="140%" height="160%">'
                    f'<feDropShadow class="fl" dx="0" dy="2.5" stdDeviation="4"/></filter>')
        return fid

    def _soft(self):
        fid = self.id("soft")
        self.define(fid, f'<filter id="{fid}" x="-50%" y="-50%" width="200%" height="200%">'
                    f'<feGaussianBlur stdDeviation="1.6"/></filter>')
        return fid

    # primitives -----------------------------------------------------------
    def area(self, d, role="under", layer="area"):
        if isinstance(d, Path):
            d = d.d()
        style = ""
        if role == "under":
            style = f' style="fill:url(#{self._vgrad("acc")})"'
        elif role == "hot":
            style = f' style="fill:url(#{self._vgrad("warm")})"'
        elif role == "r0":
            style = f' style="fill:url(#{self._vgrad("neutral")})"'
        self.add(layer, f'<path class="a a-{role}" d="{d}"{style}/>')

    def node(self, x, y, r, role="plain", text=None, text_role="num", layer="node"):
        if role in ("plain", "accent", "warm", "small", "route", "soft", "e", "e-pol", "atom"):
            kind = {"plain": "plain", "small": "plain", "soft": "plain", "accent": "accent",
                    "route": "accent", "warm": "warm", "e": "plain", "e-pol": "plain", "atom": "plain"}[role]
            gid = self._sphere(kind)
            # soft contact shadow
            self.add(layer, f'<ellipse class="sh" cx="{f(x + r * 0.12)}" cy="{f(y + r * 0.92)}" '
                            f'rx="{f(r * 0.85)}" ry="{f(r * 0.26)}" filter="url(#{self._soft()})"/>')
            self.add(layer, f'<circle class="n n-{role}" cx="{f(x)}" cy="{f(y)}" r="{f(r)}" '
                            f'style="fill:url(#{gid})"/>')
            if text:
                tr = text_role + (" on-accent" if kind == "accent" else " on-warm" if kind == "warm" else "")
                self.label(x, y + self.font(text_role)["size"] * 0.36, text, tr)
        else:
            super().node(x, y, r, role, text, text_role, layer)

    def dot(self, x, y, role="ink", r=None, layer="node"):
        if role in ("accent-ring", "warm-ring"):
            kind = "accent" if role.startswith("accent") else "warm"
            r = r or 5.5
            gid = self._sphere(kind)
            self.add(layer, f'<circle class="dt dt-{role}" cx="{f(x)}" cy="{f(y)}" r="{f(r)}" '
                            f'style="fill:url(#{gid})"/>')
        else:
            super().dot(x, y, role, r, layer)

    def card(self, x, y, w, h, role="plain", r=12, layer="bg"):
        fid = self._shadow()
        self.add(layer, f'<path class="cd cd-{role}" d="{rrect_d(x, y, w, h, r)}" filter="url(#{fid})"/>')

    def curve(self, path, role="main", layer="line", extra=""):
        if role in ("main", "alt") and layer == "line":
            # faint offset stroke under main curves gives a printed, lifted feel
            shifted = Path([(px, py + 2.2) for px, py in path.pts], path.smooth)
            self.add("under", f'<path class="c-shade" d="{shifted.d()}" filter="url(#{self._soft()})"/>')
        super().curve(path, role, layer, extra)

    def _front_strand(self, i, p):
        gid = self.id(f"hx{i}")
        a, b = p.pts[0], p.pts[-1]
        self.define(gid, f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{f(a[0])}" '
                    f'y1="{f(a[1])}" x2="{f(b[0])}" y2="{f(b[1])}"><stop offset="0" class="st-rb0"/>'
                    f'<stop offset=".5" class="st-rb3"/><stop offset="1" class="st-rb0"/></linearGradient>')
        L = p.length()
        seg = p.trim(L * 0.24, L * 0.3)
        hi = Path([(x - 1.0, y - 1.6) for x, y in seg.pts], smooth=True)
        return (f'<path class="hx hx-front" d="{p.d()}" style="stroke:url(#{gid})"/>'
                f'<path class="hx-hi" d="{hi.d()}"/>')

    def _rb_class(self, front, tone):
        return f"rb-t{tone}" if front else "rb-back"

    def tube(self, segments):
        for p, z in segments:
            if z < 0:
                self.curve(p, "tube-back", layer="under")
        for p, z in segments:
            if z >= 0:
                self.curve(p, "tube-edge", layer="line")
                self.curve(p, "tube-front", layer="line")
                hi = Path([(px - 0.8, py - 1.6) for px, py in p.pts], p.smooth)
                self.curve(hi, "tube-hi", layer="line")


STYLES = [StyleA, StyleB, StyleC]
