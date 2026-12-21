#!/usr/bin/env python3
"""Draw the figures on the plain-language pages in explained/.

Every figure is inline SVG written straight into its page, so the site keeps
working with no build step. This script is only the authoring tool: edit a
drawing here, run

    python3 build/explainer_figures.py

and it rewrites the <figure class="ex-fig"> blocks in place, keeping each
page's figcaption. Colours come from the --el-* and figure tokens in
assets/css/site.css, so the drawings follow light and dark mode.
"""

import math
import pathlib
import random
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPLAINED = ROOT / "explained"


def f2(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def esc_attr(s):
    return s.replace("&", "&amp;").replace('"', "&quot;")


# --------------------------------------------------------------------------
# Drawing canvas
# --------------------------------------------------------------------------

class Fig:
    def __init__(self, pid, w, h, label):
        self.p, self.w, self.h, self.label = pid, w, h, label
        self.els, self.faces, self.body, self.defs = set(), set(), [], []
        self.uses_shadow = self.uses_glow = self.uses_warmglow = False
        self.mobile = False
        self.cls = "fig-d"

    def add(self, *parts):
        self.body.extend(parts)

    # --- atoms and bonds --------------------------------------------------
    def ball(self, x, y, r, el, cls=""):
        self.els.add(el)
        c = f"b b-{el}" + (f" {cls}" if cls else "")
        self.add(f'<circle cx="{f2(x)}" cy="{f2(y)}" r="{f2(r)}" fill="url(#{self.p}-{el})" class="{c}"/>')

    def stick(self, x1, y1, x2, y2, w=4.2, order=1, cls=""):
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L
        offs = [0] if order == 1 else ([-1, 1] if order == 2 else [-1.6, 0, 1.6])
        gap = w * 0.95
        for o in offs:
            ox, oy = nx * o * gap, ny * o * gap
            a = f'x1="{f2(x1+ox)}" y1="{f2(y1+oy)}" x2="{f2(x2+ox)}" y2="{f2(y2+oy)}"'
            ww = w if order == 1 else w * 0.75
            self.add(f'<line {a} class="stk-o {cls}" stroke-width="{f2(ww+2)}"/>',
                     f'<line {a} class="stk {cls}" stroke-width="{f2(ww)}"/>')

    def molecule(self, atoms, bonds, w=4.2):
        """atoms: list of (el, x, y, r[, z]); bonds: (i, j[, order]).
        Bonds go behind atoms; atoms are painted back to front by z."""
        for b in bonds:
            i, j = b[0], b[1]
            order = b[2] if len(b) > 2 else 1
            self.stick(atoms[i][1], atoms[i][2], atoms[j][1], atoms[j][2], w=w, order=order)
        for a in sorted(atoms, key=lambda a: a[4] if len(a) > 4 else 0):
            self.ball(a[1], a[2], a[3], a[0])

    def water(self, x, y, s=1.0, ang=-90, z=0):
        """A water molecule, oxygen at (x, y), the H's opening towards ang."""
        out = [("o", x, y, 7.2 * s, z)]
        for d in (-52, 52):
            a = math.radians(ang + d)
            out.append(("h", x + 11 * s * math.cos(a), y + 11 * s * math.sin(a), 4.6 * s, z - 1))
        self.molecule(out, [(0, 1), (0, 2)], w=2.8 * s)

    # --- text ------------------------------------------------------------
    def text(self, x, y, s, cls="ft", anchor="middle", extra=""):
        a = {"middle": "", "start": " ts", "end": " te"}[anchor]
        self.add(f'<text x="{f2(x)}" y="{f2(y)}" class="{cls}{a}"{extra}>{s}</text>')

    def lines(self, x, y, rows, cls="ft", anchor="middle", lh=16):
        for i, s in enumerate(rows):
            self.text(x, y + i * lh, s, cls, anchor)

    def tag(self, x, y, s, cls="ftag", anchor="middle"):
        """A small rounded label chip, centred on (x, y)."""
        w = 7.2 * len(re.sub(r"<[^>]+>", "", s)) + 18
        x0 = {"middle": x - w / 2, "start": x, "end": x - w}[anchor]
        self.add(f'<rect x="{f2(x0)}" y="{f2(y-10)}" width="{f2(w)}" height="20" rx="10" class="{cls}-bg"/>')
        self.text(x0 + w / 2, y + 4, s, cls)

    # --- arrows ----------------------------------------------------------
    def arrow(self, x1, y1, x2, y2, cls="far", head=9, ctrl=None, w=None):
        if ctrl:
            tx, ty = x2 - ctrl[0], y2 - ctrl[1]
        else:
            tx, ty = x2 - x1, y2 - y1
        L = math.hypot(tx, ty) or 1
        ux, uy = tx / L, ty / L
        bx, by = x2 - ux * head * 0.85, y2 - uy * head * 0.85
        sw = f' stroke-width="{f2(w)}"' if w else ""
        if ctrl:
            self.add(f'<path d="M{f2(x1)} {f2(y1)}Q{f2(ctrl[0])} {f2(ctrl[1])} {f2(bx)} {f2(by)}" class="{cls}"{sw}/>')
        else:
            self.add(f'<line x1="{f2(x1)}" y1="{f2(y1)}" x2="{f2(bx)}" y2="{f2(by)}" class="{cls}"{sw}/>')
        px, py = -uy, ux
        hw = head * 0.52
        pts = [(x2, y2), (x2 - ux * head + px * hw, y2 - uy * head + py * hw),
               (x2 - ux * head * 0.72, y2 - uy * head * 0.72),
               (x2 - ux * head - px * hw, y2 - uy * head - py * hw)]
        self.add(f'<path d="M{" L".join(f"{f2(a)} {f2(b)}" for a, b in pts)}Z" class="{cls}-h"/>')

    # --- effects ---------------------------------------------------------
    def shadow(self, x, y, rx, ry=None, op=None):
        self.uses_shadow = True
        o = f' opacity="{op}"' if op else ""
        self.add(f'<ellipse cx="{f2(x)}" cy="{f2(y)}" rx="{f2(rx)}" ry="{f2(ry or rx*0.18)}" class="fshadow" filter="url(#{self.p}-blur)"{o}/>')

    def glow(self, x, y, r, warm=False):
        if warm:
            self.uses_warmglow = True
            self.add(f'<circle cx="{f2(x)}" cy="{f2(y)}" r="{f2(r)}" fill="url(#{self.p}-wglow)"/>')
        else:
            self.uses_glow = True
            self.add(f'<circle cx="{f2(x)}" cy="{f2(y)}" r="{f2(r)}" fill="url(#{self.p}-glow)"/>')

    # --- surfaces --------------------------------------------------------
    def slab(self, x, y, cols, rows, dx, dyr, sh, r, elf, depth=20, face="au", rsc=None):
        """A crystal seen slightly from above. Row 0 is the back row at y;
        each row is dyr lower and shifted sh to the side; alternate rows are
        staggered by half a spacing. elf(row, col) names each atom's element
        (None leaves a hole); rsc(el) scales an element's radius."""
        self.faces.add(face)
        yf = y + (rows - 1) * dyr
        xl_b, xr_b = x - r * 1.2, x + (cols - 1) * dx + dx / 2 + r * 1.2
        xl_f, xr_f = xl_b + (rows - 1) * sh, xr_b + (rows - 1) * sh
        self.add(f'<path d="M{f2(xl_b)} {f2(y-r*0.4)}L{f2(xr_b)} {f2(y-r*0.4)}L{f2(xr_f)} {f2(yf+r*0.5)}L{f2(xl_f)} {f2(yf+r*0.5)}Z" class="slt slt-{face}"/>')
        self.add(f'<rect x="{f2(xl_f)}" y="{f2(yf+r*0.5)}" width="{f2(xr_f-xl_f)}" height="{depth}" fill="url(#{self.p}-face-{face})"/>')
        for row in range(rows):
            for c in range(cols):
                el = elf(row, c)
                if not el:
                    continue
                rr = r * (rsc(el) if rsc else 1)
                self.ball(x + c * dx + (dx / 2 if row % 2 else 0) + row * sh, y + row * dyr, rr, el)
        return yf + r * 0.5

    # --- output ----------------------------------------------------------
    def svg(self):
        d = []
        for el in sorted(self.els):
            d.append(
                f'<radialGradient id="{self.p}-{el}" cx=".36" cy=".3" r=".72">'
                f'<stop offset="0" class="g0-{el}"/><stop offset=".5" class="g1-{el}"/>'
                f'<stop offset="1" class="g2-{el}"/></radialGradient>')
        for face in sorted(self.faces):
            d.append(
                f'<linearGradient id="{self.p}-face-{face}" x1="0" y1="0" x2="0" y2="1">'
                f'<stop offset="0" class="f0-{face}"/><stop offset="1" class="f1-{face}"/></linearGradient>')
        if self.uses_shadow:
            d.append(f'<filter id="{self.p}-blur" x="-50%" y="-200%" width="200%" height="500%"><feGaussianBlur stdDeviation="4"/></filter>')
        if self.uses_glow:
            d.append(f'<radialGradient id="{self.p}-glow"><stop offset="0" class="gl0"/><stop offset="1" class="gl1"/></radialGradient>')
        if self.uses_warmglow:
            d.append(f'<radialGradient id="{self.p}-wglow"><stop offset="0" class="wg0"/><stop offset="1" class="wg1"/></radialGradient>')
        d.extend(self.defs)
        defs = f"<defs>{''.join(d)}</defs>" if d else ""
        return (f'<svg class="{self.cls}" viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{esc_attr(self.label)}">'
                + defs + "".join(self.body) + "</svg>")


def sub(base, s, after=""):
    """Text with a subscript, e.g. sub('H', '2', 'O')."""
    tail = f'<tspan dy="-3.5">{after}</tspan>' if after else ""
    return f'{base}<tspan dy="3.5" font-size="0.74em">{s}</tspan>{tail}'


def panel(F, x, y, w, h, title=None, tagtxt=None):
    F.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" class="fpanel"/>')
    if title:
        F.text(x + 16, y + 24, title, "fhead", "start")


def gear_text(F, x, y, rows, cls="ft", lh=16):
    F.lines(x, y, rows, cls, "middle", lh)


# --------------------------------------------------------------------------
# Reusable chemical pieces
# --------------------------------------------------------------------------

def ru10(F, cx, base, r=11.5, hi=(), shape="pyramid", hl_cls="hl"):
    """A ten-atom ruthenium cluster in side view, resting on y = base."""
    d = 2 * r * 0.98
    if shape == "pyramid":
        layers = [4, 3, 2, 1]
    elif shape == "flat":
        layers = [5, 3, 2]
    else:  # rounded
        layers = [3, 4, 3]
    pos = []
    for li, n in enumerate(layers):
        for k in range(n):
            x = cx + (k - (n - 1) / 2) * d
            y = base - r - li * d * 0.84
            pos.append((x, y))
    F.shadow(cx, base + 2, len(layers) and max(layers) * r * 1.05, 5)
    for i, (x, y) in enumerate(pos):
        F.ball(x, y, r, "ru", hl_cls if i in hi else "")
    return pos


def tio2(F, x, y, cols, rows=3, dx=21, depth=22, holes=()):
    def elf(row, c):
        if (row, c) in holes:
            return None
        return "o" if (row + c) % 2 == 0 else "ti"
    return F.slab(x, y, cols, rows, dx, 7, -4, 9, elf, depth=depth, face="ti",
                  rsc=lambda e: 0.82 if e == "o" else 1.0)


def gold(F, x, y, cols, rows=3, dx=22, depth=20, r=10.5):
    return F.slab(x, y, cols, rows, dx, 7.5, -5, r, lambda a, b: "au", depth=depth, face="au")


def flame(F, x, y, s=1.0):
    F.add(f'<path d="M{f2(x)} {f2(y+12*s)}c{f2(-9*s)} 0 {f2(-12*s)} {f2(-8*s)} {f2(-7*s)} {f2(-15*s)}c{f2(2*s)} {f2(4*s)} {f2(4*s)} {f2(5*s)} {f2(5*s)} {f2(3*s)}c{f2(-2*s)} {f2(-6*s)} {f2(1*s)} {f2(-11*s)} {f2(6*s)} {f2(-14*s)}c{f2(-1*s)} {f2(6*s)} {f2(8*s)} {f2(9*s)} {f2(8*s)} {f2(16*s)}c0 {f2(6*s)} {f2(-5*s)} {f2(10*s)} {f2(-12*s)} {f2(10*s)}z" class="fflame"/>')


# --------------------------------------------------------------------------
# The figures, page by page
# --------------------------------------------------------------------------

FIGS = {}


def fig(page, n):
    def deco(fn):
        FIGS[(page, n)] = fn
        return fn
    return deco


# ---- Can parking spots help catalysts? ------------------------------------

def catalyst(F, x, y, s=1.0, cls="", dim=False):
    """A catalyst molecule: a metal centre with three ligands."""
    g = ' opacity=".45"' if dim else ""
    if g:
        F.add(f"<g{g}>")
    for k in range(3):
        a = math.radians(-90 + k * 120)
        F.stick(x, y, x + 11 * s * math.cos(a), y + 11 * s * math.sin(a), w=2.6 * s)
        F.ball(x + 11 * s * math.cos(a), y + 11 * s * math.sin(a), 4.2 * s, "c")
    F.ball(x, y, 6.8 * s, "ru", cls)
    if g:
        F.add("</g>")


@fig("can-parking-spots-help-catalysts", 1)
def _(F):
    F.label = ("Two flasks of catalyst molecules. Without a parking spot, the molecules meet, collide and clump "
               "into dead lumps. With a parking spot, some molecules rest in a parked area, so fewer collide.")
    for px, title in ((16, "NO PARKING SPOT"), (328, "WITH A PARKING SPOT")):
        panel(F, px, 16, 296, 270, title)
        F.add(f'<rect x="{px+14}" y="52" width="268" height="190" rx="10" class="fsol"/>')
    # left: collisions
    for x, y in ((80, 110), (178, 86), (250, 130), (110, 200), (230, 214)):
        catalyst(F, x, y)
    for (x1, y1, x2, y2) in ((132, 140, 154, 140), (176, 180, 198, 172)):
        pass
    # a collision in progress
    catalyst(F, 150, 150)
    catalyst(F, 178, 158)
    F.add('<path d="M164 128l3 9 8-5-4 9 9 2-9 3 4 9-8-4-3 9-3-9-8 4 4-9-9-3 9-2-4-9 8 5z" class="fburst"/>')
    # a dead clump
    F.add('<g opacity=".55">')
    for x, y in ((48 + 18, 232), (60 + 18, 222), (72 + 18, 234)):
        F.ball(x, y, 7, "c")
    F.add("</g>")
    F.text(86, 258, "dead clump", "fm")
    F.text(164, 276, "catalysts meet and clump together", "ft")
    # right: parking spot
    F.add('<rect x="508" y="66" width="88" height="162" rx="8" class="fpark"/>')
    F.add('<rect x="540" y="74" width="24" height="24" rx="5" class="fpark-sign"/>')
    F.text(552, 91, "P", "fpark-p")
    for y in (124, 162, 200):
        catalyst(F, 552, y, dim=True)
        F.text(578, y - 6, "z", "fz", "start")
    for x, y in ((392, 100), (460, 132), (404, 186), (470, 214)):
        catalyst(F, x, y)
    F.text(476, 276, "fewer free catalysts, fewer meetings", "ft")


@fig("can-parking-spots-help-catalysts", 2)
def _(F):
    F.label = ("A curve of total product made against the depth of the parking spot. It rises, peaks at a best depth, "
               "then falls when the spot is so deep that the reaction cannot finish in time. Schematic, not data.")
    x0, x1, y0, y1 = 84, 600, 262, 40
    F.defs.append(f'<linearGradient id="{F.p}-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ga0"/><stop offset="1" class="ga1"/></linearGradient>')
    pts = []
    for i in range(121):
        t = i / 120
        v = (t / 0.42) ** 1.6 * math.exp(1.6 * (1 - t / 0.42)) if t > 0 else 0
        pts.append((x0 + t * (x1 - x0), y0 - 12 - v * 176))
    # sweet-spot band
    F.add(f'<rect x="{f2(x0+0.33*(x1-x0))}" y="{y1}" width="{f2(0.18*(x1-x0))}" height="{y0-y1}" class="fband"/>')
    path = "M" + " L".join(f"{f2(a)} {f2(b)}" for a, b in pts)
    F.add(f'<path d="{path} L{x1} {y0} L{x0} {y0}Z" fill="url(#{F.p}-area)"/>')
    F.add(f'<path d="{path}" class="fcurve"/>')
    F.add(f'<line x1="{x0}" y1="{y0}" x2="{x1+8}" y2="{y0}" class="faxis"/><line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1-8}" class="faxis"/>')
    F.arrow(x1, y0, x1 + 14, y0, "fax", 8)
    F.arrow(x0, y1, x0, y1 - 14, "fax", 8)
    px = x0 + 0.42 * (x1 - x0)
    py = min(p[1] for p in pts)
    F.glow(px, py, 22)
    F.add(f'<circle cx="{f2(px)}" cy="{f2(py)}" r="6.5" class="fdot"/>')
    F.text(px, py - 16, "best depth", "ftk")
    F.lines(250, 214, ["too shallow:", "catalysts still clump"], "ft", "middle")
    F.lines(536, 182, ["too deep:", "too slow to finish"], "ft", "middle")
    F.text((x0 + x1) / 2, y0 + 28, "deeper parking spot →", "fm")
    F.add(f'<text transform="translate({x0-18} {(y0+y1)/2}) rotate(-90)" class="fm">total product made →</text>')
    F.text(x1, y0 + 48, "SCHEMATIC, NOT DATA", "fm", "end")


# ---- Carbodicarbene coatings on gold ---------------------------------------

def nhc_ring(F, cx, cy, ang, s=1.0, flat=False):
    """A benzimidazole-like NHC unit drawn as a skeletal ring pair."""
    pass


def hexagon(cx, cy, r, rot=0, sy=1.0):
    return [(cx + r * math.cos(math.radians(rot + 60 * k)), cy + r * math.sin(math.radians(rot + 60 * k)) * sy) for k in range(6)]


def ring_atoms(F, pts, els=None, r=6.0, z=0):
    els = els or ["c"] * len(pts)
    atoms = [(e, x, y, r, z) for e, (x, y) in zip(els, pts)]
    bonds = [(i, (i + 1) % len(pts)) for i in range(len(pts))]
    return atoms, bonds


def cdc(F, cx, cy, tilt):
    """Carbodicarbene: a central carbon bound to two NHC wings, each a
    five-membered N-C-N ring fused to a benzene ring. Built flat in local
    coordinates, then either stood up and leaned (tilt) or laid down."""
    local, bonds = [("c", 0, 0, 1)], []

    def wing(sgn):
        # five-membered ring: carbene carbon, N, C, C, N
        c2 = (sgn * 26, -14)
        five = [c2]
        cen = (sgn * 44, -26)
        a0 = math.atan2(c2[1] - cen[1], c2[0] - cen[0])
        R5 = math.hypot(c2[0] - cen[0], c2[1] - cen[1])
        for k in range(1, 5):
            a = a0 + sgn * math.radians(72 * k)
            five.append((cen[0] + R5 * math.cos(a), cen[1] + R5 * math.sin(a)))
        b = len(local)
        for e, (x, y) in zip("cnccn", five):
            local.append((e, x, y, 0))
        for k in range(5):
            bonds.append((b + k, b + (k + 1) % 5))
        bonds.append((0, b))
        # benzene fused on the far C-C edge
        p, q = five[2], five[3]
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        ox, oy = mx - cen[0], my - cen[1]
        L = math.hypot(ox, oy)
        side = math.hypot(p[0] - q[0], p[1] - q[1])
        hc = (mx + ox / L * side * 0.866, my + oy / L * side * 0.866)
        ang = math.atan2(p[1] - hc[1], p[0] - hc[0])
        prev = b + 2
        d = 1
        a5 = ang + math.radians(300)
        if math.hypot(hc[0] + side * math.cos(a5) - q[0], hc[1] + side * math.sin(a5) - q[1]) > 1:
            d = -1
        for k in range(1, 5):
            a = ang + d * math.radians(60 * k)
            local.append(("c", hc[0] + side * math.cos(a), hc[1] + side * math.sin(a), 0))
            bonds.append((prev, len(local) - 1))
            prev = len(local) - 1
        bonds.append((prev, b + 3))

    wing(-1)
    wing(1)
    atoms = []
    for e, x, y, _ in local:
        if tilt:
            # stand the molecule up (wings rise from the surface) and lean it
            X, Y = x * 0.6, -abs(x) * 0.85 + y * 0.75
            a = math.radians(-24)
            X, Y = X * math.cos(a) - Y * math.sin(a), X * math.sin(a) + Y * math.cos(a)
            z = -y
        else:
            X, Y = x * 0.95, y * 0.32 - 4
            z = y
        r = 8.5 if (x, y) == (0, 0) else (6.6 if e == "n" else 6.2)
        atoms.append((e, cx + X, cy + Y, r, z))
    F.molecule(atoms, bonds, w=3.2)
    F.glow(cx, cy, 18)
    F.ball(cx, cy, 8.5, "c", "hl")


@fig("carbodicarbene-coatings-on-gold", 1)
def _(F):
    F.label = ("A carbodicarbene molecule on a gold crystal, bound through its central carbon. "
               "At first it stands tilted; after heating it lies flat in the same spot.")
    panel(F, 16, 16, 272, 268, "AS DEPOSITED")
    panel(F, 352, 16, 272, 268, "AFTER HEATING")
    gold(F, 46, 196, 10)
    gold(F, 382, 196, 10)
    cdc(F, 150, 186, True)
    cdc(F, 488, 188, False)
    F.text(152, 268, "stands tilted", "ft")
    F.text(488, 268, "lies flat, without moving away", "ft")
    F.arrow(298, 150, 340, 150, "fark", 10, w=2.4)
    flame(F, 319, 118, 0.9)
    F.text(319, 176, "heat", "ftk")
    F.glow(196, 302, 10)
    F.ball(196, 302, 6.5, "c", "hl")
    F.text(210, 306, "central carbon, bound to gold", "fm", "start")
    for k, (el, name) in enumerate((("n", "nitrogen"), ("au", "gold"))):
        x = 420 + k * 84
        F.ball(x, 302, 6, el)
        F.text(x + 11, 306, name, "fm", "start")


@fig("carbodicarbene-coatings-on-gold", 2)
def _(F):
    F.label = ("Energy needed to pull an electron out of gold, drawn as a climb from the electrons in the metal to "
               "the vacuum level: 4.98 eV for bare gold, up to 1 eV less for coated gold.")
    yv, scale = 56, 40          # vacuum level, px per eV
    yf_bare = yv + 4.98 * scale
    yf_coat = yv + 3.98 * scale
    F.add(f'<line x1="40" y1="{yv}" x2="600" y2="{yv}" class="fvac"/>')
    F.text(600, yv - 10, "VACUUM: ELECTRON IS FREE", "fm", "end")
    for (x, yfl, title, coated) in ((86, yf_bare, "bare gold", False), (356, yf_coat, "coated gold", True)):
        w = 200
        # the metal: electrons fill it up to the Fermi level
        F.add(f'<rect x="{x}" y="{f2(yfl)}" width="{w}" height="{f2(300-yfl)}" class="fsea"/>')
        F.add(f'<line x1="{x}" y1="{f2(yfl)}" x2="{x+w}" y2="{f2(yfl)}" class="ffermi"/>')
        for k in range(9):
            F.add(f'<circle cx="{x+16+k*21}" cy="{f2(yfl+12)}" r="4.2" class="fel"/>')
        if coated:
            for k in range(9):
                xx = x + 16 + k * 21
                F.add(f'<line x1="{xx}" y1="{f2(yfl-4)}" x2="{xx}" y2="{f2(yfl-17)}" class="fcoat"/>')
                F.add(f'<circle cx="{xx}" cy="{f2(yfl-20)}" r="3.6" class="fcoat-h"/>')
        # the climb
        ax = x + w / 2
        top = yv + 4
        bot = yfl - (24 if coated else 6)
        F.arrow(ax, bot, ax, top, "fark" if coated else "far", 10, w=2.4)
        lbl = "3.98 eV" if coated else "4.98 eV"
        F.tag(ax + 48, (top + bot) / 2, lbl, "ftag" if coated else "ftagn")
        F.text(ax, 300 + 22, title, "ftb")
    # the difference
    F.add(f'<line x1="300" y1="{f2(yf_bare)}" x2="356" y2="{f2(yf_bare)}" class="fguide"/>')
    F.add(f'<path d="M330 {f2(yf_coat)}v{f2(yf_bare-yf_coat)}" class="fbrace"/>')
    F.text(324, (yf_coat + yf_bare) / 2 + 4, "up to 1 eV", "ftk", "end")
    F.text(324, (yf_coat + yf_bare) / 2 + 20, "easier", "ft", "end")


# ---- Fluorine count on gold coatings ----------------------------------------

@fig("fluorine-count-on-gold-coatings", 1)
def _(F):
    F.label = ("Five coatings seen from above, each a flat-lying ring molecule on gold carrying one to five fluorine "
               "atoms, all anchored through a carbon atom to a gold atom raised out of the surface.")
    # gold seen from above: a close-packed sheet
    F.add('<rect x="16" y="16" width="608" height="252" rx="12" class="fpanel"/>')
    F.add('<clipPath id="%s-clip"><rect x="16" y="16" width="608" height="252" rx="12"/></clipPath>' % F.p)
    F.add(f'<g clip-path="url(#{F.p}-clip)" class="fgold-top">')
    for row in range(14):
        for c in range(30):
            x = 10 + c * 22 + (11 if row % 2 else 0)
            y = 22 + row * 19
            F.ball(x, y, 10.6, "au")
    F.add("</g>")
    F.add('<rect x="16" y="16" width="608" height="252" rx="12" class="fveil"/>')
    for k in range(5):
        cx, cy = 76 + k * 122, 140
        n = k + 1
        # anchor: gold adatom under the carbene carbon
        F.glow(cx, cy + 34, 18)
        F.ball(cx, cy + 34, 9.5, "au", "hl")
        # NHC ring (five-membered) and a fluorinated benzene wing
        five = [(cx + 13 * math.cos(math.radians(90 + 72 * i)), cy + 16 + 13 * math.sin(math.radians(90 + 72 * i))) for i in range(5)]
        six = hexagon(cx, cy - 34, 16, 30)
        atoms = [("c", *five[0], 6.2, 3)]
        atoms += [("n", *five[1], 6.4, 2), ("c", *five[2], 5.8, 2), ("c", *five[3], 5.8, 2), ("n", *five[4], 6.4, 2)]
        bonds = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 0)]
        # benzyl-type link from one N up to the ring
        base = len(atoms)
        atoms.append(("c", cx + 2, cy - 8, 5.4, 2))
        bonds.append((4, base))
        b6 = len(atoms)
        for (x, y) in six:
            atoms.append(("c", x, y, 5.8, 2))
        for i in range(6):
            bonds.append((b6 + i, b6 + (i + 1) % 6))
        bonds.append((base, b6 + 1))
        # fluorines on the ring, outward
        spots = [2, 3, 4, 5, 0]
        for i in spots[:n]:
            x, y = six[i]
            vx, vy = x - cx, y - (cy - 34)
            L = math.hypot(vx, vy)
            fx, fy = x + vx / L * 13, y + vy / L * 13
            fi = len(atoms)
            atoms.append(("f", fx, fy, 6.4, 4))
            bonds.append((b6 + i, fi))
        F.stick(cx, cy + 34, *five[0], w=3)
        F.molecule(atoms, bonds, w=3)
        F.tag(cx, 246, f"{n} F", "ftag")
    F.text(620, 290, "Au atom pulled out of the surface: the anchor", "fm", "end")
    F.add('<circle cx="296" cy="286" r="5" class="fkey-au"/>')


def droplet(F, cx, base, R, theta_deg, cls_id):
    """A water droplet as a circular cap meeting the surface at theta."""
    th = math.radians(theta_deg)
    half = R * math.sin(th)
    h = R * (1 - math.cos(th))
    yc = base - h + R
    large = 1 if theta_deg > 90 else 0
    d = f"M{f2(cx-half)} {base}A{f2(R)} {f2(R)} 0 {large} 1 {f2(cx+half)} {base}Z"
    F.add(f'<path d="{d}" fill="url(#{F.p}-drop)" class="fdrop"/>')
    # highlight
    F.add(f'<ellipse cx="{f2(cx-half*0.35)}" cy="{f2(base-h*0.62)}" rx="{f2(half*0.16)}" ry="{f2(h*0.14)}" class="fdrop-hi" transform="rotate(-30 {f2(cx-half*0.35)} {f2(base-h*0.62)})"/>')
    # contact angle at the right foot
    x0 = cx + half
    tx, ty = -math.cos(th), -math.sin(th)    # tangent pointing into the drop, up
    F.add(f'<line x1="{f2(x0)}" y1="{base}" x2="{f2(x0+tx*52)}" y2="{f2(base+ty*52)}" class="ftan"/>')
    rr = 30
    F.add(f'<path d="M{f2(x0-rr)} {base}A{rr} {rr} 0 0 1 {f2(x0+tx*rr)} {f2(base+ty*rr)}" class="fang"/>')
    return x0, half, h


@fig("fluorine-count-on-gold-coatings", 2)
def _(F):
    F.label = ("Two water droplets. On bare gold the droplet spreads more; on coated gold it beads up, "
               "with a contact angle 15 to 20 degrees larger.")
    F.defs.append(f'<linearGradient id="{F.p}-drop" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gd0"/><stop offset="1" class="gd1"/></linearGradient>')
    for (x0, title, theta, coated) in ((26, "BARE GOLD", 72, False), (334, "COATED GOLD", 90, True)):
        panel(F, x0 - 10, 16, 290, 268, title)
        base = 214
        gold(F, x0 + 18, base + 4, 11, rows=2, dx=21.5, r=10)
        if coated:
            for k in range(22):
                xx = x0 + 16 + k * 11
                F.add(f'<line x1="{xx}" y1="{base+1}" x2="{xx+4}" y2="{base-5}" class="fcoat2"/>')
                F.add(f'<circle cx="{xx+5}" cy="{base-6}" r="2.6" class="fcoat2-f"/>')
        R = 74 if not coated else 64
        x_foot, half, h = droplet(F, x0 + 128, base - (6 if coated else 0), R, theta, "")
        lab = "about 70°" if not coated else "about 85–90°"
        F.text(x_foot + 18, base - 36 - (6 if coated else 0), "θ", "ftb", "start")
        F.text(x0 + 135, 270, "water spreads more" if not coated else "water beads up more", "ft")
    F.tag(479, 58, "+15–20° contact angle", "ftag")
    F.text(620, 300, "ANGLES DRAWN SCHEMATICALLY", "fm", "end")


# ---- Forever-chemical fragment on ice ---------------------------------------

def cf3(F, atoms, bonds, ci, x, y, dirs, z=1):
    i = len(atoms)
    atoms.append(("c", x, y, 8, z))
    bonds.append((ci, i))
    for k, (dx, dy, dz) in enumerate(dirs):
        atoms.append(("f", x + dx, y + dy, 7.4 if dz >= 0 else 6.4, z + dz))
        bonds.append((i, len(atoms) - 1))


def hfa(F, cx, cy, s=1.0, diol=False):
    atoms, bonds = [("c", cx, cy, 9 * s, 2)], []
    if diol:
        for sgn in (-1, 1):
            ox, oy = cx + sgn * 20 * s, cy - 26 * s
            atoms.append(("o", ox, oy, 9 * s, 3))
            bonds.append((0, len(atoms) - 1))
            atoms.append(("h", ox + sgn * 12 * s, oy - 10 * s, 5.5 * s, 3))
            bonds.append((len(atoms) - 2, len(atoms) - 1))
    else:
        atoms.append(("o", cx, cy - 30 * s, 9.5 * s, 3))
        bonds.append((0, 1, 2))
    cf3(F, atoms, bonds, 0, cx - 27 * s, cy + 18 * s,
        [(-18 * s, -6 * s, 1), (-6 * s, 18 * s, 1), (-14 * s, 12 * s, -1)])
    cf3(F, atoms, bonds, 0, cx + 27 * s, cy + 18 * s,
        [(18 * s, -6 * s, 1), (6 * s, 18 * s, 1), (14 * s, 12 * s, -1)])
    F.molecule(atoms, bonds, w=3.6 * s)


@fig("forever-chemical-fragment-on-ice", 1)
def _(F):
    F.label = ("Hexafluoroacetone (HFA) plus water gives the diol, in which water has added across the carbon–oxygen "
               "double bond. On ice this is favoured by at least 29 kJ/mol.")
    hfa(F, 100, 134)
    F.text(100, 236, "HFA", "ftb")
    F.text(100, 254, "C=O double bond", "fm")
    F.text(182, 140, "+", "fplus")
    F.water(232, 136, 1.4, -90)
    F.text(232, 236, sub("H", "2", "O"), "ftb")
    F.text(232, 254, "water", "fm")
    F.arrow(284, 132, 400, 132, "fark", 12, w=2.6)
    # snowflake
    sx, sy = 342, 96
    for k in range(3):
        a = math.radians(k * 60)
        F.add(f'<line x1="{f2(sx-12*math.cos(a))}" y1="{f2(sy-12*math.sin(a))}" x2="{f2(sx+12*math.cos(a))}" y2="{f2(sy+12*math.sin(a))}" class="fsnow"/>')
    F.text(342, 160, "on ice", "ftk")
    F.text(342, 177, "≥ 29 kJ/mol downhill", "fm")
    hfa(F, 512, 140, diol=True)
    F.glow(512, 140, 34)
    hfa(F, 512, 140, diol=True)
    F.text(512, 236, "the diol", "ftb")
    F.text(512, 254, "two OH groups on one carbon", "fm")
    # legend
    for k, (el, name) in enumerate((("c", "carbon"), ("o", "oxygen"), ("f", "fluorine"), ("h", "hydrogen"))):
        x = 182 + k * 84
        F.ball(x, 294, 6, el)
        F.text(x + 11, 298, name, "fm", "start")


@fig("forever-chemical-fragment-on-ice", 2)
def _(F):
    F.label = ("Cross-section of the experiment: a thin film of ice on a platinum crystal in a vacuum chamber. "
               "HFA molecules arrive from above, sink into the ice and react to become the diol.")
    panel(F, 16, 16, 608, 288)
    if not F.mobile:
        F.text(608, 294, "INSIDE A VACUUM CHAMBER", "fhead", "end")
    # platinum crystal
    base = F.slab(84, 228, 18, 3, 23, 8, -6, 10.5, lambda a, b: "pt", depth=30, face="pt")
    F.text(300, base + 21, "platinum crystal", "fonslab")
    # ice film: a block of water molecules
    F.add('<path d="M70 104L520 104L506 214L56 214Z" class="fice"/>')
    import random
    rnd = random.Random(4)
    for row in range(4):
        for c in range(15):
            x = 92 + c * 28 + (14 if row % 2 else 0) - row * 3
            y = 124 + row * 26
            if (row, c) in ((1, 9), (2, 9), (2, 10)):
                continue
            F.water(x, y, 0.75, -90 + rnd.uniform(-50, 50))
    F.text(560, 152, "ice film", "ftb", "start")
    F.text(560, 170, "a few nm", "fm", "start")
    # arriving HFA
    hfa(F, 190, 66, 0.42)
    F.arrow(190, 84, 190, 100, "far", 7)
    F.add('<line x1="190" y1="40" x2="190" y2="52" class="ftrail"/>')
    hfa(F, 330, 62, 0.42)
    F.add('<line x1="330" y1="36" x2="330" y2="48" class="ftrail"/>')
    F.text(260, 62, "HFA arrives", "ft")
    # sunk-in and converted
    F.glow(372, 164, 30)
    hfa(F, 372, 166, 0.5, diol=True)
    if F.mobile:
        return
    F.arrow(456, 72, 392, 140, "fark", 9, ctrl=(452, 128))
    F.lines(462, 64, ["sinks in and", "becomes the diol"], "ftk", "start")


# ---- Graphite support for a CO2 catalyst ------------------------------------

def graphene(F, x0, y0, cols, rows, a=13, sy=0.5):
    """A graphene sheet in perspective: a honeycomb squashed vertically."""
    segs = []
    pts = []
    for r in range(rows):
        for c in range(cols):
            cx = x0 + c * a * 1.732 + (a * 0.866 if r % 2 else 0) - r * 4
            cy = y0 + r * a * 1.5 * sy
            hx = hexagon(cx, cy, a, 30, sy)
            d = "M" + " L".join(f"{f2(x)} {f2(y)}" for x, y in hx) + "Z"
            segs.append(d)
    F.add(f'<path d="{"".join(segs)}" class="fgraph"/>')


@fig("graphite-support-co2-catalyst", 1)
def _(F):
    F.label = ("A nickel–iron complex sitting on a sheet of graphene. Electrons flow back and forth between the sheet "
               "and the complex, and a CO2 molecule binds to the complex.")
    F.defs.append(f'<linearGradient id="{F.p}-sheet" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gs0"/><stop offset="1" class="gs1"/></linearGradient>')
    F.add(f'<path d="M64 190L584 190L548 274L28 274Z" fill="url(#{F.p}-sheet)"/>')
    graphene(F, 76, 196, 21, 9, a=12.5, sy=0.48)
    F.text(306, 300, "graphene: a one-atom-thick sheet of carbon", "ft")
    # the complex
    F.shadow(250, 218, 70, 9)
    cx = 250
    lig = [("c", 200, 150), ("n", 214, 112), ("c", 236, 86), ("n", 264, 86), ("c", 290, 106), ("c", 300, 148),
           ("c", 196, 182), ("c", 300, 182), ("c", 248, 192)]
    atoms = [("ni", 228, 140, 15, 4), ("fe", 272, 140, 15, 4)]
    for e, x, y in lig:
        atoms.append((e, x, y, 6.5, 2))
    bonds = [(0, 1), (0, 2), (0, 3), (1, 6), (1, 7), (2, 3), (3, 4), (4, 5), (5, 6), (7, 6), (0, 8), (1, 9), (8, 10), (9, 10), (2, 8), (7, 9)]
    F.molecule(atoms, bonds, w=3.2)
    F.text(228, 144, "Ni", "fel-lbl")
    F.text(272, 144, "Fe", "fel-lbl")
    # electrons hopping
    for (x, up) in ((176, True), (330, False)):
        if up:
            F.arrow(x, 214, x, 156, "fark", 10, w=2.2)
        else:
            F.arrow(x, 156, x, 214, "fark", 10, w=2.2)
        F.glow(x + (10 if up else -10), 186, 11)
        F.add(f'<circle cx="{x + (10 if up else -10)}" cy="186" r="5.5" class="fe-"/>')
    F.text(176 - 14, 186, "e⁻", "ftk", "end")
    if not F.mobile:
        F.text(344, 186, "electrons flow both ways", "ftk", "start")
    # CO2
    F.molecule([("o", 412, 104, 10, 2), ("c", 438, 104, 9, 3), ("o", 464, 104, 10, 2)], [(0, 1, 2), (1, 2, 2)], w=3.2)
    F.text(438, 76, sub("CO", "2"), "ftb")
    if not F.mobile:
        F.arrow(396, 110, 318, 128, "far", 10, ctrl=(352, 108))
        F.text(520, 108, "binds more easily", "ft", "start")


@fig("graphite-support-co2-catalyst", 2)
def _(F):
    F.label = ("Energy diagrams for putting CO2 into the complex, with and without the graphite support. "
               "The climb is smaller on graphite. Schematic, not to scale.")
    yb = 236
    F.add(f'<line x1="56" y1="{yb+30}" x2="600" y2="{yb+30}" class="fgrid"/>')
    for (x, top, title, key) in ((60, 70, "complex alone", False), (330, 136, "on graphite", True)):
        F.add(f'<line x1="{x}" y1="{yb}" x2="{x+60}" y2="{yb}" class="flevel"/>')
        F.add(f'<line x1="{x+100}" y1="{top}" x2="{x+160}" y2="{top}" class="flevel{" flevel--k" if key else ""}"/>')
        F.add(f'<line x1="{x+60}" y1="{yb}" x2="{x+100}" y2="{top}" class="fconn"/>')
        F.arrow(x + 180, yb, x + 180, top + 4, "fark" if key else "far", 10, w=2.2)
        F.add(f'<line x1="{x+164}" y1="{yb}" x2="{x+196}" y2="{yb}" class="fguide"/>')
        F.text(x + 30, yb + 20, "start", "fm")
        F.text(x + 130, top - 12, sub("CO", "2", " inserted"), "fm")
        F.text(x + 90, yb + 54, title, "ftb")
        F.tag(x + 214, (top + yb) / 2, "cost", "ftag" if key else "ftagn")
    F.add('<line x1="220" y1="70" x2="500" y2="70" class="fguide"/>')
    F.add('<path d="M418 76V130" class="fbrace"/>')
    F.text(408, 98, "saved", "ftk", "end")
    F.text(408, 114, "on graphite", "ft", "end")
    F.text(620, 304, "SCHEMATIC, NOT TO SCALE", "fm", "end")


# ---- How tightly molecules stick --------------------------------------------

@fig("how-tightly-molecules-stick", 1)
def _(F):
    F.label = ("Binding strength in kJ/mol, drawn to scale from zero. The shortcut gives 26. The full simulation gives 64: "
               "the same 26, plus 2 from irregular jiggling, plus 36 from sliding, spinning and rocking.")
    x0, s = 150, 6.6
    rows = (("Shortcut", 66, [(26, "fbar")]),
            ("Full simulation", 168, [(26, "fbar"), (2, "fbar2"), (36, "fbark")]))
    for name, y, segs in rows:
        F.text(x0 - 14, y + 5, name, "ftb", "end")
        x = x0
        for k, (v, cls) in enumerate(segs):
            w = v * s - (2 if k < len(segs) - 1 else 0)
            rx = 4
            F.add(f'<rect x="{f2(x)}" y="{y-20}" width="{f2(w)}" height="40" rx="{rx}" class="{cls}"/>')
            x += v * s
        tot = sum(v for v, _ in segs)
        F.text(x + 10, y + 5, f"−{tot}", "fvalue", "start")
    # annotations
    F.add(f'<line x1="{f2(x0+27*s)}" y1="146" x2="{f2(x0+27*s)}" y2="124" class="flead"/>')
    F.text(x0 + 27 * s - 6, 120, "irregular jiggling: 2", "ft", "end")
    F.text(x0 + (28 + 18) * s, 173, "sliding, spinning, rocking: 36", "fonbar")
    F.add(f'<path d="M{f2(x0+26*s)} 202v8h{f2(38*s)}v-8" class="fbrace2"/>')
    F.text(x0 + 45 * s, 230, "what the shortcut misses: 38", "ftk")
    # axis
    for v in range(0, 71, 10):
        xx = x0 + v * s
        F.add(f'<line x1="{f2(xx)}" y1="256" x2="{f2(xx)}" y2="262" class="ftick"/>')
        F.text(xx, 278, f"{'−' if v else ''}{v}", "fm")
    F.add(f'<line x1="{x0}" y1="256" x2="{f2(x0+70*s)}" y2="256" class="faxis"/>')
    F.text(x0 + 35 * s, 300, "BINDING STRENGTH, kJ/mol (LONGER = STICKIER)", "fm")


@fig("how-tightly-molecules-stick", 2)
def _(F):
    F.label = ("Left: the shortcut pictures the stuck molecule as a ball held at the bottom of a bowl. "
               "Right: in reality it is like a puck on an air-hockey table, free to slide, spin and rock.")
    F.defs.append(f'<linearGradient id="{F.p}-bowl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gb0"/><stop offset="1" class="gb1"/></linearGradient>')
    panel(F, 16, 16, 290, 278, "WHAT THE SHORTCUT ASSUMES")
    panel(F, 334, 16, 290, 278, "WHAT REALLY HAPPENS")
    # bowl
    F.add(f'<path d="M56 96C66 250 256 250 266 96Z" fill="url(#{F.p}-bowl)" class="fbowl"/>')
    F.add('<ellipse cx="161" cy="96" rx="105" ry="16" class="fbowl-rim"/>')
    F.shadow(161, 208, 30, 5)
    rhenium_puck(F, 161, 186, 1.0)
    F.add('<path d="M140 222q21 8 42 0" class="fjig"/>')
    F.text(161, 262, "a ball held in a bowl:", "ft")
    F.text(161, 279, "it can only jiggle", "ft")
    # air-hockey table
    F.add('<path d="M372 210L600 210L572 146L400 146Z" class="ftable"/>')
    for k in range(1, 8):
        x = 400 + k * 21.5
        F.add(f'<line x1="{f2(x)}" y1="146" x2="{f2(x-28+k*4)}" y2="210" class="ftable-g"/>')
    for k in range(1, 4):
        y = 146 + k * 16
        F.add(f'<line x1="{f2(400-k*7)}" y1="{y}" x2="{f2(572+k*7)}" y2="{y}" class="ftable-g"/>')
    F.shadow(486, 184, 30, 5)
    rhenium_puck(F, 486, 160, 1.0)
    F.arrow(440, 190, 404, 190, "fark", 9, w=2.2)
    F.arrow(532, 190, 568, 190, "fark", 9, w=2.2)
    F.text(486, 232, "slide", "ftk")
    F.arrow(458, 118, 512, 118, "fark", 9, ctrl=(486, 98), w=2.2)
    F.text(486, 92, "spin", "ftk")
    F.arrow(546, 150, 552, 112, "fark", 8, ctrl=(560, 130), w=2.2)
    F.text(560, 104, "rock", "ftk", "start")
    F.text(479, 262, "a puck on an air-hockey table:", "ft")
    F.text(479, 279, "free to move around", "ft")


def rhenium_puck(F, x, y, s):
    """A small complex: a rhenium centre with a ring of ligands."""
    atoms = [("re", x, y, 11 * s, 3)]
    bonds = []
    for k in range(5):
        a = math.radians(-90 + k * 72)
        atoms.append(("c" if k % 2 else "n", x + 20 * s * math.cos(a), y + 13 * s * math.sin(a), 5.8 * s, 2 + math.sin(a)))
        bonds.append((0, k + 1))
    for k in range(5):
        bonds.append((k + 1, (k + 1) % 5 + 1))
    F.molecule(atoms, bonds, w=2.8 * s)


# ---- Light-driven crowded ethers -------------------------------------------

def bulky(F, x, y, s=1.0, radical=True):
    """A bulky group: a carbon carrying three methyl-like branches."""
    atoms = [("c", x, y, 9 * s, 3)]
    bonds = []
    for k, (dx, dy, z) in enumerate(((-20, -14, 2), (20, -14, 2), (0, 22, 4))):
        atoms.append(("c", x + dx * s, y + dy * s, 8.5 * s, z))
        bonds.append((0, k + 1))
        for j in range(3):
            a = math.atan2(dy, dx) + math.radians((j - 1) * 55)
            atoms.append(("h", x + dx * s + 12 * s * math.cos(a), y + dy * s + 12 * s * math.sin(a), 4.8 * s, z + (1 if j == 1 else -1)))
            bonds.append((k * 4 + 1, len(atoms) - 1))
    F.molecule(atoms, bonds, w=2.8 * s)
    if radical:
        F.add(f'<circle cx="{f2(x+18*s)}" cy="{f2(y+8*s)}" r="3.4" class="frad"/>')


def diketone(F, x, y, s=1.0, bonded_o=False):
    atoms = [("c", x - 14 * s, y, 8.5 * s, 2), ("c", x + 14 * s, y, 8.5 * s, 2),
             ("o", x - 22 * s, y - 26 * s, 9 * s, 3), ("o", x + 22 * s, y - 26 * s, 9 * s, 3),
             ("c", x - 40 * s, y + 12 * s, 8 * s, 1), ("c", x + 40 * s, y + 12 * s, 8 * s, 1)]
    bonds = [(0, 1), (0, 2, 2), (1, 3, 1 if bonded_o else 2), (0, 4), (1, 5)]
    F.molecule(atoms, bonds, w=3.2 * s)
    return atoms


@fig("light-driven-crowded-ethers", 1)
def _(F):
    F.label = ("A bulky radical and a two-carbonyl molecule combine under blue light. The bulky group ends up on one "
               "of the oxygen atoms, forming a crowded ether with a new carbon–oxygen bond.")
    F.defs.append(f'<linearGradient id="{F.p}-beam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gbeam0"/><stop offset="1" class="gbeam1"/></linearGradient>')
    # light from above
    if not F.mobile:
        F.add(f'<path d="M284 36L360 36L392 132L252 132Z" fill="url(#{F.p}-beam)"/>')
        F.add('<rect x="276" y="22" width="92" height="14" rx="4" class="fled"/>')
        F.text(322, 56, "blue light", "ftk")
    bulky(F, 70, 132)
    F.text(70, 214, "bulky group", "ftb")
    F.text(70, 231, "(a radical)", "fm")
    F.text(128, 136, "+", "fplus")
    diketone(F, 200, 146)
    F.text(200, 214, "two-carbonyl molecule", "ftb")
    if not F.mobile:
        F.arrow(266, 148, 372, 148, "fark", 12, w=2.6)
    a = diketone(F, 450, 166)
    ox, oy = a[3][1], a[3][2]
    bx, by = ox + 32, oy - 34
    F.glow((ox + bx) / 2, (oy + by) / 2, 20)
    F.stick(ox, oy, bx, by, w=3.6, cls="stk-new")
    bulky(F, bx + 8, by - 8, 0.85, radical=False)
    F.ball(ox, oy, 9, "o")
    F.text(450, 214, "crowded ether", "ftb")
    F.text(540, 156, "new C–O bond", "ftk", "start")
    F.add(f'<line x1="536" y1="152" x2="{f2((ox+bx)/2+6)}" y2="{f2((oy+by)/2+2)}" class="flead"/>')
    for k, (el, name) in enumerate((("c", "carbon"), ("o", "oxygen"), ("h", "hydrogen"))):
        x = 216 + k * 84
        F.ball(x, 286, 6, el)
        F.text(x + 11, 290, name, "fm", "start")


@fig("light-driven-crowded-ethers", 2)
def _(F):
    F.label = ("Batch versus flow. In a flask, light reaches only the outer layer of the mixture. In a flow reactor "
               "the mixture runs through a thin, transparent coil, so light reaches all of it.")
    F.defs.append(f'<radialGradient id="{F.p}-liq" cx=".05" cy=".5" r="1"><stop offset="0" class="gq0"/><stop offset=".35" class="gq1"/><stop offset="1" class="gq2"/></radialGradient>')
    F.defs.append(f'<linearGradient id="{F.p}-beam" x1="0" y1="0" x2="1" y2="0"><stop offset="0" class="gbeam0"/><stop offset="1" class="gbeam1"/></linearGradient>')
    F.defs.append(f'<linearGradient id="{F.p}-beamv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gbeam0"/><stop offset="1" class="gbeam1"/></linearGradient>')
    panel(F, 16, 16, 290, 278, "BATCH: A FLASK")
    panel(F, 334, 16, 290, 278, "FLOW: A THIN COIL")
    # flask lit from the left
    F.add('<rect x="34" y="120" width="12" height="80" rx="3" class="fled"/>')
    F.add(f'<path d="M46 124L110 136L110 200L46 196Z" fill="url(#{F.p}-beam)"/>')
    F.add(f'<path d="M140 64h26v56l46 82c5 10-2 20-13 20H108c-11 0-18-10-13-20l45-82z" class="fglass"/>')
    F.add(f'<path d="M124 150h60l29 52c5 10-2 20-13 20H108c-11 0-18-10-13-20z" fill="url(#{F.p}-liq)"/>')
    F.add(f'<path d="M140 64h26v56l46 82c5 10-2 20-13 20H108c-11 0-18-10-13-20l45-82z" class="fglass-o"/>')
    F.add('<rect x="134" y="58" width="38" height="8" rx="2" class="fglass-o"/>')
    F.text(178, 204, "dark core", "fm-on")
    F.text(161, 262, "light only reaches the edge", "ft")
    # coil lit from above
    F.add('<rect x="410" y="48" width="140" height="12" rx="4" class="fled"/>')
    F.add(f'<path d="M410 60L550 60L566 176L394 176Z" fill="url(#{F.p}-beamv)"/>')
    coil = "M362 196H392" + "".join(f"C{392+k*34} 120 {392+k*34+34} 120 {392+k*34+34} 196" for k in range(5)) + "H604"
    F.add(f'<path d="{coil}" class="ftube-o"/><path d="{coil}" class="ftube"/><path d="{coil}" class="ftube-flow"/>')
    F.text(370, 216, "in", "fm")
    F.text(596, 216, "out", "fm")
    F.text(479, 262, "light reaches all of it", "ft")


# ---- Missing oxygen atoms reshape clusters -----------------------------------

@fig("missing-oxygen-atoms-reshape-clusters", 1)
def _(F):
    F.label = ("Two ten-atom ruthenium clusters on titanium dioxide. On a perfect surface the cluster sits flat and wide. "
               "Where an oxygen atom is missing beneath it, the cluster sits up in a more rounded shape.")
    panel(F, 16, 16, 296, 268, "PERFECT OXIDE")
    panel(F, 328, 16, 296, 268, "ONE OXYGEN MISSING")
    tio2(F, 40, 196, 12)
    ru10(F, 162, 200, r=11.5, shape="flat")
    F.text(164, 276, "sits flat and wide", "ft")
    tio2(F, 352, 196, 12, holes={(2, 5)})
    # mark the vacancy
    vx, vy = 352 + 5 * 21 + 2 * -4, 196 + 14
    F.add(f'<circle cx="{f2(vx)}" cy="{f2(vy)}" r="8" class="fvac-site"/>')
    ru10(F, 466, 200, r=11.5, shape="round")
    F.add(f'<line x1="{f2(vx+6)}" y1="{f2(vy+8)}" x2="{f2(vx+40)}" y2="246" class="flead"/>')
    F.text(vx + 44, 250, "missing oxygen", "ftk", "start")
    F.text(476, 276, "sits up, more rounded", "ft")
    for k, (el, name) in enumerate((("ru", "ruthenium"), ("ti", "titanium"), ("o", "oxygen"))):
        x = 196 + k * 96
        F.ball(x, 304, 6, el)
        F.text(x + 11, 308, name, "fm", "start")


@fig("missing-oxygen-atoms-reshape-clusters", 2)
def _(F):
    F.label = ("Two cluster shapes. The most stable one is compact and tightly packed. A slightly less stable one has "
               "atoms sticking out with few neighbours, which may make it more reactive.")
    panel(F, 16, 16, 296, 288, "MOST STABLE")
    panel(F, 328, 16, 296, 288, "LESS STABLE, MORE EXPOSED")
    tio2(F, 50, 176, 11, rows=2)
    ru10(F, 164, 180, shape="round")
    tio2(F, 362, 176, 11, rows=2)
    ru10(F, 470, 180, shape="pyramid")
    # two atoms poking out with few neighbours
    for (x, y) in ((470, 84), (526, 132)):
        F.glow(x, y, 24, warm=True)
        F.ball(x, y, 11.5, "ru", "hlw")
    F.text(164, 234, "tightly packed", "ft")
    F.text(476, 234, "atoms with few neighbours", "ftw")
    for (x, stab, react) in ((52, 4, 1), (364, 3, 3)):
        for j, (name, val, on) in enumerate((("stability", stab, "fpip-on"), ("exposed atoms", react, "fpip-w"))):
            y = 262 + j * 20
            F.text(x, y + 4, name, "fm", "start")
            for k in range(4):
                F.add(f'<rect x="{x+120+k*16}" y="{y-5}" width="12" height="10" rx="2" class="{on if k < val else "fpip"}"/>')


# ---- Perrhenate, acid and deoxydehydration ------------------------------------

@fig("perrhenate-acid-deoxydehydration", 1)
def _(F):
    F.label = ("Deoxydehydration: a diol, a carbon chain with OH groups on two neighbouring carbons, loses both as water "
               "and becomes an olefin with a carbon–carbon double bond. The catalyst is perrhenate, a rhenium–oxygen ion.")
    # diol
    cs = [(46, 172), (88, 148), (130, 172), (172, 148)]
    atoms = [("c", x, y, 9, 2) for x, y in cs]
    atoms += [("o", 88, 106, 9.5, 3), ("h", 104, 90, 5.5, 3), ("o", 130, 214, 9.5, 3), ("h", 146, 230, 5.5, 3)]
    bonds = [(0, 1), (1, 2), (2, 3), (1, 4), (4, 5), (2, 6), (6, 7)]
    F.glow(88, 106, 20, warm=True)
    F.glow(130, 214, 20, warm=True)
    F.molecule(atoms, bonds, w=3.6)
    F.text(108, 262, "a diol", "ftb")
    F.text(108, 279, "OH on neighbouring carbons", "fm")
    # catalyst
    if not F.mobile:
        F.arrow(208, 160, 362, 160, "fark", 12, w=2.6)
    rx, ry = 285, 104
    re_atoms = [("re", rx, ry, 13, 3), ("o", rx, ry - 30, 9, 1), ("o", rx - 28, ry + 12, 9, 4),
                ("o", rx + 28, ry + 12, 9, 4), ("o", rx + 6, ry + 18, 8, 0)]
    F.molecule(re_atoms, [(0, 1, 2), (0, 2, 2), (0, 3, 2), (0, 4)], w=3.4)
    F.text(285, 190, "perrhenate", "ftk")
    F.text(285, 207, "+ a little acid", "fm")
    # olefin
    cs2 = [(394, 172), (436, 148), (478, 172), (520, 148)]
    atoms2 = [("c", x, y, 9, 2) for x, y in cs2]
    F.molecule(atoms2, [(0, 1), (1, 2, 2), (2, 3)], w=3.6)
    F.glow(457, 160, 22)
    F.molecule(atoms2, [(0, 1), (1, 2, 2), (2, 3)], w=3.6)
    F.text(456, 262, "an olefin", "ftb")
    F.text(456, 279, "C=C double bond", "fm")
    F.text(566, 112, "+", "fplus")
    F.water(596, 114, 1.2)
    F.text(596, 150, sub("H", "2", "O"), "ftb")


@fig("perrhenate-acid-deoxydehydration", 2)
def _(F):
    F.label = ("Energy along the reaction for two routes. Without acid the hill is tall. With a proton from the acid, "
               "the hill is much lower, which makes the reaction about a hundred million times faster in the model.")
    x0, x1, yb = 70, 600, 236
    F.defs.append(f'<linearGradient id="{F.p}-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ga0"/><stop offset="1" class="ga1"/></linearGradient>')

    def curve(h, end=14):
        pts = []
        for i in range(101):
            t = i / 100
            y = yb - h * math.exp(-((t - 0.5) / 0.17) ** 2) + end * t
            pts.append((x0 + 30 + t * (x1 - x0 - 60), y))
        return "M" + " L".join(f"{f2(a)} {f2(b)}" for a, b in pts)
    hi, lo = curve(150), curve(84)
    F.add(f'<path d="{lo} L{x1-30} {yb+40} L{x0+30} {yb+40}Z" fill="url(#{F.p}-area)"/>')
    F.add(f'<path d="{hi}" class="fcurve-alt"/>')
    F.add(f'<path d="{lo}" class="fcurve"/>')
    mx = (x0 + x1) / 2
    F.add(f'<line x1="{mx}" y1="{yb-142}" x2="{mx}" y2="{yb-90}" class="fdrop-line"/>')
    F.arrow(mx, yb - 142, mx, yb - 88, "fark", 10, w=2.2)
    F.tag(mx + 146, yb - 128, "≈ 100,000,000× faster", "ftag")
    # legend in the empty top-left corner
    F.add(f'<line x1="{x0+20}" y1="34" x2="{x0+56}" y2="34" class="fcurve-alt"/>')
    F.text(x0 + 66, 38, "without acid: a tall hill", "ft", "start")
    F.add(f'<line x1="{x0+20}" y1="58" x2="{x0+56}" y2="58" class="fcurve"/>')
    F.text(x0 + 66, 62, "with acid (H⁺): a much lower hill", "ftk", "start")
    F.add(f'<line x1="{x0}" y1="{yb+40}" x2="{x1}" y2="{yb+40}" class="faxis"/>')
    F.text(x0 + 36, yb + 22, "start", "fm")
    F.text(x1 - 36, yb + 34, "products", "fm")
    F.text((x0 + x1) / 2, yb + 62, "REACTION PROGRESS →", "fm")
    F.add(f'<text transform="translate({x0-14} {yb-60}) rotate(-90)" class="fm">ENERGY →</text>')


# ---- Quinoxaline drug scaffolds ---------------------------------------------

def quinoxaline(F, cx, cy, a=30, show_labels=True, iodo=True, glow=True):
    """6-amino-5-iodoquinoxaline as a skeletal structure; returns key points."""
    L = hexagon(cx - a * 0.866, cy, a, 30)   # benzo ring (left)
    R = hexagon(cx + a * 0.866, cy, a, 30)   # pyrazine ring (right)
    # vertex order for rot=30: 0 lower-right, 1 bottom, 2 lower-left, 3 upper-left, 4 top, 5 upper-right
    def poly(p):
        return "M" + " L".join(f"{f2(x)} {f2(y)}" for x, y in p) + "Z"
    F.add(f'<path d="{poly(L)}" class="fring"/><path d="{poly(R)}" class="fring"/>')
    # aromatic inner bonds
    def inner(p, i, j, c):
        (x1, y1), (x2, y2) = p[i], p[j]
        k = 0.2
        F.add(f'<line x1="{f2(x1+(c[0]-x1)*k)}" y1="{f2(y1+(c[1]-y1)*k)}" x2="{f2(x2+(c[0]-x2)*k)}" y2="{f2(y2+(c[1]-y2)*k)}" class="fring-in"/>')
    cl, cr = (cx - a * 0.866, cy), (cx + a * 0.866, cy)
    inner(L, 1, 2, cl); inner(L, 3, 4, cl); inner(R, 4, 5, cr); inner(R, 0, 1, cr)
    # nitrogens at the top and bottom of the right ring (positions 1 and 4)
    for i in (4, 1):
        x, y = R[i]
        F.add(f'<circle cx="{f2(x)}" cy="{f2(y)}" r="9" class="fring-bg"/>')
        F.text(x, y + 5, "N", "fatom-n")
    # NH2 on C6 (upper-left vertex of the benzo ring), iodine on C5 (top vertex)
    x6, y6 = L[3]
    x5, y5 = L[4]
    nx, ny = x6 - a * 0.866, y6 - a * 0.5
    F.add(f'<line x1="{f2(x6)}" y1="{f2(y6)}" x2="{f2(nx+6)}" y2="{f2(ny+4)}" class="fring"/>')
    F.text(nx - 2, ny + 3, "NH" + '<tspan dy="4" font-size="0.74em">2</tspan>', "fatom-n", "end")
    ix, iy = x5, y5 - a
    if iodo:
        F.add(f'<line x1="{f2(x5)}" y1="{f2(y5)}" x2="{f2(ix)}" y2="{f2(iy+8)}" class="fring-k"/>')
        if glow:
            F.glow(ix, iy - 6, 26)
        F.ball(ix, iy - 6, 14, "i")
        F.text(ix, iy - 2, "I", "fel-lbl")
    return (x5, y5), (ix, iy - 6), L, R


@fig("quinoxaline-drug-scaffolds", 1)
def _(F):
    F.label = ("The 6-aminoquinoxaline ring system. Iodine attaches at position 5, the ring position right next to "
               "the amine group, giving chemists a handle for building further.")
    (x5, y5), (ix, iy), L, R = quinoxaline(F, 250, 178, a=38)
    if F.mobile:
        F.text(x5 + 14, y5 + 18, "5", "fpos")
        F.text(L[3][0] + 16, L[3][1] + 8, "6", "fpos")
        return
    F.add(f'<line x1="{f2(ix+22)}" y1="{f2(iy-6)}" x2="404" y2="80" class="flead"/>')
    F.lines(410, 76, ["iodine attaches here,", "right next to the amine"], "ftk", "start")
    F.lines(410, 116, ["predicted by a simple", "Hückel calculation"], "fm", "start", lh=15)
    F.text(250, 290, "quinoxaline: a benzene ring fused to a ring with two nitrogens", "ft")
    # position numbers
    F.text(x5 + 14, y5 + 18, "5", "fpos")
    F.text(L[3][0] + 16, L[3][1] + 8, "6", "fpos")


def mini_scaffold(F, cx, cy, kind):
    """A small fused-ring icon: the quinoxaline core with a new
    five-membered ring fused on the edge where the amine and iodine sat."""
    a = 13
    L = hexagon(cx - a * 0.866, cy, a, 30)
    R = hexagon(cx + a * 0.866, cy, a, 30)
    path = lambda p: "M" + " L".join(f"{f2(x)} {f2(y)}" for x, y in p) + "Z"
    # pentagon sharing the edge L[3]-L[4], built outward from the benzo ring
    (x1, y1), (x2, y2) = L[3], L[4]
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    ox, oy = mx - (cx - a * 0.866), my - cy
    n = math.hypot(ox, oy)
    ox, oy = ox / n, oy / n
    c5 = (mx + ox * a * 0.688, my + oy * a * 0.688)
    a0 = math.atan2(y1 - c5[1], x1 - c5[0])
    R5 = a * 0.851
    cand = []
    for d in (1, -1):
        pts = [(c5[0] + R5 * math.cos(a0 + d * math.radians(72 * k)), c5[1] + R5 * math.sin(a0 + d * math.radians(72 * k))) for k in range(5)]
        cand.append((math.hypot(pts[1][0] - x2, pts[1][1] - y2), pts))
    pent = min(cand)[1]
    F.add(f'<path d="{path(pent)}" class="fring-sk"/>')
    F.add(f'<path d="{path(L)}" class="fring-s"/><path d="{path(R)}" class="fring-s"/>')
    for i in (4, 1):
        F.add(f'<circle cx="{f2(R[i][0])}" cy="{f2(R[i][1])}" r="4.6" class="fring-bg2"/>')
        F.text(R[i][0], R[i][1] + 3.2, "N", "fatom-s")
    # pent[0], pent[1] are the shared carbons (old amine and iodine sites);
    # the amine nitrogen stays in the new ring next to pent[0]
    labels = {4: "N"}
    if kind != "six":
        labels[2] = "O" if kind == "ox" else "S"
    for i, lbl in labels.items():
        hx, hy = pent[i]
        F.add(f'<circle cx="{f2(hx)}" cy="{f2(hy)}" r="5" class="fring-bg2"/>')
        F.text(hx, hy + 3.2, lbl, "fatom-s")
    if kind == "six":
        # isatin: two C=O groups on the five-membered ring
        for v in (pent[2], pent[3]):
            dx, dy = v[0] - c5[0], v[1] - c5[1]
            m = math.hypot(dx, dy)
            ex, ey = v[0] + dx / m * 10, v[1] + dy / m * 10
            F.stick(v[0], v[1], ex, ey, w=1.4, order=2, cls="stk-thin")
            F.text(ex + dx / m * 5, ey + dy / m * 5 + 3, "O", "fatom-o")


@fig("quinoxaline-drug-scaffolds", 2)
def _(F):
    F.label = ("From one iodinated starting molecule, three families of fused-ring molecules were made: "
               "oxazolo- and thiazolo-quinoxalines and the new pyrazino-isatins. All were tested for fluorescence, "
               "kinase inhibition and effects on cancer cells.")
    F.add('<rect x="216" y="18" width="208" height="92" rx="12" class="fcard-k"/>')
    quinoxaline_small(F, 320, 70)
    F.text(320, 102, "iodinated starting molecule", "fm")
    fams = (("oxazolo-fused", "quinoxalines", "ox"), ("thiazolo-fused", "quinoxalines", "th"), ("pyrazino-isatins", "new in this work", "six"))
    for k, (a, b, kind) in enumerate(fams):
        cx = 110 + k * 210
        F.arrow(320, 112, cx, 150, "fark", 10, ctrl=(cx if k != 1 else 320, 120), w=2)
        F.add(f'<rect x="{cx-92}" y="154" width="184" height="96" rx="12" class="fcard"/>')
        mini_scaffold(F, cx - 2, 186, kind)
        F.text(cx, 228, a, "ftb")
        F.text(cx, 244, b, "ftk" if kind == "six" else "fm")
    chips = ("fluorescence", "kinase inhibition", "cancer cells")
    F.text(70, 290, "TESTED FOR", "fm", "start")
    x = 160
    for c in chips:
        w = 7.2 * len(c) + 18
        F.tag(x + w / 2, 286, c, "ftagn")
        x += w + 10


def quinoxaline_small(F, cx, cy):
    a = 15
    L = hexagon(cx - a * 0.866, cy, a, 30)
    R = hexagon(cx + a * 0.866, cy, a, 30)
    path = lambda p: "M" + " L".join(f"{f2(x)} {f2(y)}" for x, y in p) + "Z"
    F.add(f'<path d="{path(L)}" class="fring-s"/><path d="{path(R)}" class="fring-s"/>')
    for i in (4, 1):
        F.add(f'<circle cx="{f2(R[i][0])}" cy="{f2(R[i][1])}" r="5" class="fring-bg2"/>')
        F.text(R[i][0], R[i][1] + 3.5, "N", "fatom-s")
    x6, y6 = L[3]
    F.add(f'<line x1="{f2(x6)}" y1="{f2(y6)}" x2="{f2(x6-11)}" y2="{f2(y6-6)}" class="fring-s"/>')
    F.text(x6 - 13, y6 - 3, "NH<tspan dy='3' font-size='.74em'>2</tspan>", "fatom-s", "end")
    x5, y5 = L[4]
    F.add(f'<line x1="{f2(x5)}" y1="{f2(y5)}" x2="{f2(x5)}" y2="{f2(y5-10)}" class="fring-s"/>')
    F.ball(x5, y5 - 16, 7, "i")


# ---- Spin-aware reaction discovery ------------------------------------------

@fig("spin-aware-reaction-discovery", 1)
def _(F):
    F.label = ("Energy along a reaction for two spin states, drawn as two curves. Where the curves cross, at the "
               "minimum-energy crossing point, a reacting molecule can switch from one spin state to the other.")
    x0, x1, yb = 70, 600, 262

    def A(t):
        return 40 + 330 * (t - 0.28) ** 2

    def B(t):
        return 58 + 330 * (t - 0.72) ** 2

    def X(t):
        return x0 + 20 + t * (x1 - x0 - 40)

    def path(fn):
        return "M" + " L".join(f"{f2(X(t/100))} {f2(yb - fn(t/100))}" for t in range(101))
    F.defs.append(f'<linearGradient id="{F.p}-a" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ga0"/><stop offset="1" class="ga1"/></linearGradient>')
    F.defs.append(f'<linearGradient id="{F.p}-b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gw0"/><stop offset="1" class="gw1"/></linearGradient>')
    # soft wells under each curve's valley
    F.add(f'<path d="{path(A)} L{x1-20} {yb} L{x0+20} {yb}Z" fill="url(#{F.p}-a)" opacity=".7"/>')
    F.add(f'<path d="{path(B)} L{x1-20} {yb} L{x0+20} {yb}Z" fill="url(#{F.p}-b)" opacity=".7"/>')
    F.add(f'<path d="{path(A)}" class="fcurve"/><path d="{path(B)}" class="fcurve-w"/>')
    t = 0.5 + 18 / 330 / 0.88
    cx, cy = X(t), yb - A(t)
    F.glow(cx, cy, 30)
    F.add(f'<circle cx="{f2(cx)}" cy="{f2(cy)}" r="7" class="fdot"/>')
    F.add(f'<line x1="{f2(cx)}" y1="{f2(cy-12)}" x2="{f2(cx)}" y2="96" class="flead"/>')
    F.text(cx, 76, "crossing point:", "ftb")
    F.text(cx, 92, "the molecule can switch here", "ft")

    def spins(x, y, pattern, cls):
        for k, up in enumerate(pattern):
            xx = x + k * 10
            if up:
                F.arrow(xx, y + 8, xx, y - 8, cls, 6, w=1.8)
            else:
                F.arrow(xx, y - 8, xx, y + 8, cls, 6, w=1.8)
    ax = X(0.28)
    F.text(ax, yb - 48 + 24, "spin state A", "ftk")
    spins(ax - 15, yb - 48 + 44 - 74, [1, 0, 1, 0], "fark")
    bx = X(0.72)
    F.text(bx, yb - 58 + 24, "spin state B", "ftw")
    spins(bx - 15, yb - 58 - 30, [1, 1, 1, 1], "farw")
    F.add(f'<line x1="{x0}" y1="{yb}" x2="{x1}" y2="{yb}" class="faxis"/>')
    F.text((x0 + x1) / 2, yb + 26, "REACTION PROGRESS →", "fm")
    F.add(f'<text transform="translate({x0-14} {yb-100}) rotate(-90)" class="fm">ENERGY →</text>')


@fig("spin-aware-reaction-discovery", 2)
def _(F):
    F.label = ("The three iron systems and their outcomes: the iron–ethyl complex gave a reliable result; the "
               "double-bond-shifting iron catalyst gave a crossing whose energy is uncertain; the iron–nitrene system "
               "was flagged by the program as too complex for its simple method.")
    rows = (("good", "Reliable", "Iron–ethyl complex", "crossing found, and it is not the bottleneck"),
            ("warn", "Uncertain", "Iron catalyst that shifts double bonds", "crossing found, but its energy is uncertain"),
            ("bad", "Don’t trust", "Iron–nitrene system", "flagged by the program: too complex to trust"))
    for k, (st, verdict, name, note) in enumerate(rows):
        y = 18 + k * 96
        F.add(f'<rect x="16" y="{y}" width="608" height="84" rx="12" class="fpanel"/>')
        F.add(f'<rect x="16" y="{y}" width="6" height="84" rx="3" class="fst-{st}"/>')
        cx, cy = 66, y + 42
        F.add(f'<circle cx="{cx}" cy="{cy}" r="22" class="fst-{st}-bg"/>')
        if st == "good":
            F.add(f'<path d="M{cx-9} {cy}l6 7 13-14" class="fic fic-{st}"/>')
        elif st == "warn":
            F.add(f'<path d="M{cx} {cy-10}v11" class="fic fic-{st}"/><circle cx="{cx}" cy="{cy+9}" r="2.2" class="fst-{st}"/>')
        else:
            F.add(f'<path d="M{cx-8} {cy-8}l16 16M{cx+8} {cy-8}l-16 16" class="fic fic-{st}"/>')
        F.text(108, y + 36, name, "ftb", "start")
        F.text(108, y + 58, note, "fm2", "start")
        F.tag(600, y + 42, verdict, f"fst-tag-{st}", "end")
        # a tiny iron atom
    F.text(624, 312, "", "fm", "end")


# ---- Water and metathesis catalysts -----------------------------------------

@fig("water-and-metathesis-catalysts", 1)
def _(F):
    F.label = ("Performance kept with 1% water, as a share of performance when dry, drawn to scale. "
               "Fast-starting catalyst 1: 3%. Fast-starting catalyst 2: 10%. Slow-starting iodide catalyst: 56%.")
    x0, W = 230, 360
    rows = (("Fast-starting catalyst 1", 3, False), ("Fast-starting catalyst 2", 10, False), ("Slow-starting iodide catalyst", 56, True))
    for k, (name, v, key) in enumerate(rows):
        y = 70 + k * 66
        F.text(x0 - 16, y + 5, name, "ftb" if key else "ft", "end")
        F.add(f'<rect x="{x0}" y="{y-16}" width="{W}" height="32" rx="4" class="ftrack"/>')
        F.add(f'<rect x="{x0}" y="{y-16}" width="{f2(max(v/100*W, 6))}" height="32" rx="4" class="{"fbark" if key else "fbar"}"/>')
        F.text(x0 + v / 100 * W + 10, y + 5, f"{v}%", "fvalue-k" if key else "fvalue", "start")
    F.add(f'<line x1="{x0+W}" y1="38" x2="{x0+W}" y2="226" class="fref"/>')
    F.text(x0 + W, 30, "100% = AS GOOD AS DRY", "fm", "end")
    for v in (0, 25, 50, 75, 100):
        xx = x0 + v / 100 * W
        F.text(xx, 250, f"{v}%", "fm")
    F.text(x0 + W / 2, 282, "PERFORMANCE KEPT WITH 1% WATER IN THE SOLVENT", "fm")


@fig("water-and-metathesis-catalysts", 2)
def _(F):
    F.label = ("A race. The catalyst starts at the left. One track leads to the finish, making product; the other "
               "leads to the catalyst being decomposed by water. The catalyst must make product before water destroys it.")
    F.add('<path d="M96 160C200 160 250 84 380 76L560 72" class="ftrack-l"/>')
    F.add('<path d="M96 160C200 160 250 236 380 244L520 248" class="ftrack-l"/>')
    F.add('<path d="M96 160C200 160 250 84 380 76L560 72" class="frace"/>')
    F.add('<path d="M96 160C200 160 250 236 380 244L520 248" class="frace-bad"/>')
    F.arrow(540, 72, 566, 72, "fark", 12, w=3)
    F.arrow(500, 248, 526, 248, "farw", 12, w=3)
    # catalyst at the start
    F.glow(78, 160, 30)
    F.shadow(78, 186, 26, 4)
    catalyst(F, 78, 160, 1.6)
    F.text(78, 210, "catalyst", "ftb")
    # finish flag
    fx, fy = 580, 72
    F.add(f'<line x1="{fx}" y1="{fy+20}" x2="{fx}" y2="{fy-34}" class="fpole"/>')
    for r in range(3):
        for c in range(4):
            if (r + c) % 2 == 0:
                F.add(f'<rect x="{fx+c*7}" y="{fy-34+r*7}" width="7" height="7" class="fflag"/>')
    F.add(f'<rect x="{fx}" y="{fy-34}" width="28" height="21" class="fflag-o"/>')
    F.text(570, 112, "makes product", "ftk", "end")
    # water drops and broken catalyst
    for (x, y, s) in ((330, 206, 1), (392, 214, 0.8), (444, 222, 0.9)):
        F.add(f'<path d="M{x} {y-12*s}c{f2(5*s)} {f2(7*s)} {f2(8*s)} {f2(11*s)} {f2(8*s)} {f2(15*s)}a{f2(8*s)} {f2(8*s)} 0 0 1 {f2(-16*s)} 0c0 {f2(-4*s)} {f2(3*s)} {f2(-8*s)} {f2(8*s)} {f2(-15*s)}z" class="fwdrop"/>')
    F.add('<g opacity=".55">')
    F.ball(552, 244, 6.5, "ru")
    F.ball(570, 256, 4.2, "c")
    F.ball(560, 228, 4.2, "c")
    F.ball(578, 236, 4.2, "c")
    F.add("</g>")
    F.text(586, 286, "decomposed by water", "ftw", "end")
    F.water(258, 190, 0.9, -60)
    F.water(292, 214, 0.8, -120)
    F.text(32, 40, "A RACE AGAINST WATER", "fhead", "start")


# ---- Water on ten-atom ruthenium ---------------------------------------------

@fig("water-on-ten-atom-ruthenium", 1)
def _(F):
    F.label = ("Left: on a flat ruthenium surface, the standard calculation tears water into separate oxygen and hydrogen "
               "atoms. Right: on a ten-atom ruthenium cluster on titanium dioxide, water stays as OH groups on the edge atoms.")
    panel(F, 16, 16, 296, 284, "FLAT METAL (THE USUAL MODEL)")
    panel(F, 328, 16, 296, 284, "TEN-ATOM CLUSTER")
    top = F.slab(40, 206, 11, 3, 23, 8, -5, 10.5, lambda a, b: "ru", depth=22, face="ru")
    F.water(164, 82, 1.2)
    F.arrow(164, 102, 164, 160, "far", 10)
    # pieces scattered on the surface
    F.ball(110, 194, 8.5, "o")
    F.ball(170, 192, 5.5, "h")
    F.ball(218, 196, 5.5, "h")
    for x, lbl in ((110, "O"), (170, "H"), (218, "H")):
        F.text(x, 176, lbl, "fpiece")
    F.add('<path d="M126 192h28M184 194h18" class="fsplit"/>')
    F.text(164, 280, "water torn apart: no OH left", "ft")
    tio2(F, 352, 220, 12)
    pos = ru10(F, 470, 222, r=12)
    # OH groups on edge atoms
    for (ax, ay), sgn in ((pos[0], -1), (pos[3], 1), (pos[9], 0)):
        if sgn == 0:
            ox, oy = ax, ay - 26
            hx, hy = ax + 10, ay - 40
        else:
            ox, oy = ax + sgn * 22, ay - 16
            hx, hy = ox + sgn * 12, oy - 10
        F.glow(ox, oy, 16)
        F.molecule([("o", ox, oy, 8.5, 5), ("h", hx, hy, 5.2, 5)], [(0, 1)], w=3)
        F.stick(ax, ay, ox, oy, w=3)
        F.ball(ox, oy, 8.5, "o")
        F.ball(hx, hy, 5.2, "h")
    F.text(398, 160, "OH", "ftk")
    F.text(546, 160, "OH", "ftk")
    F.text(476, 280, "water stays as OH at the edge", "ft")


@fig("water-on-ten-atom-ruthenium", 2)
def _(F):
    F.label = ("A ten-atom ruthenium cluster on titanium dioxide surrounded by about six water molecules, the state "
               "predicted between about 400 and 530 kelvin. The cluster's edge atoms, where the chemistry happens, are highlighted.")
    tio2(F, 120, 246, 18, rows=3)
    pos = ru10(F, 316, 250, r=13)
    edge = [0, 3, 4, 6, 7, 9]
    for i in edge:
        F.glow(pos[i][0], pos[i][1], 20)
    for i, (x, y) in enumerate(pos):
        F.ball(x, y, 13, "ru", "hl" if i in edge else "")
    for (x, y, a) in ((228, 214, -40), (240, 148, -120), (290, 92, -60), (352, 94, -110), (402, 152, -70), (414, 216, -150)):
        F.water(x, y, 1.15, a)
    if F.mobile:
        F.text(316, 312, "about six water molecules at working temperature", "ft")
        return
    F.add('<line x1="368" y1="226" x2="488" y2="176" class="flead"/>')
    F.lines(494, 168, ["edge atoms:", "where the chemistry", "happens"], "ftk", "start")
    # thermometer badge
    tx, ty = 70, 76
    F.add(f'<rect x="{tx-6}" y="{ty-50}" width="12" height="70" rx="6" class="ftherm"/>')
    F.add(f'<circle cx="{tx}" cy="{ty+26}" r="11" class="ftherm-b"/>')
    F.add(f'<rect x="{tx-2.5}" y="{ty-30}" width="5" height="54" rx="2.5" class="ftherm-f"/>')
    F.lines(92, 52, ["400–530 K", "working temperature"], "fm", "start", lh=15)
    F.add('<path d="M92 72h0" />')
    F.text(316, 312, "about six water molecules at working temperature", "ft")


# --------------------------------------------------------------------------
# Phone layouts
#
# Below 560px the page swaps each figure for a narrow version, 360 units
# wide, so labels stay readable. Most are recomposed from the desktop
# drawing: crop() cuts out a region (a panel, a molecule, a label) and
# places it in a vertical stack, so the chemistry is drawn only once. Charts
# and energy curves, which cannot be cut up, get their own narrow drawing.
# --------------------------------------------------------------------------

M = 360
MOBILE = {}


def mob(page, n):
    def deco(fn):
        MOBILE[(page, n)] = fn
        return fn
    return deco


def crop(x, y, w, h, s=None, tx=None):
    return ("crop", x, y, w, h, s, tx)


def draw(h, fn):
    return ("draw", h, fn)


def text(rows, cls="ft", lh=17):
    return ("text", rows, cls, lh)


def gap(h):
    return ("gap", h)


def legend(entries):
    """Element key, wrapped two to a row."""
    rows = (len(entries) + 1) // 2

    def fn(F):
        for k, e in enumerate(entries):
            el, name = e[0], e[1]
            x, y = 70 + (k % 2) * 140, 12 + (k // 2) * 22
            if len(e) > 2:
                F.glow(x, y, 10)
            F.ball(x, y, 6.5, el, e[2] if len(e) > 2 else "")
            F.text(x + 12, y + 4, name, "fm", "start")
    return draw(rows * 22 + 4, fn)


def down_arrow(label=None, sub_label=None, h=70, deco=None):
    def fn(F):
        F.arrow(M / 2, 6, M / 2, h - 8, "fark", 11, w=2.4)
        if label:
            F.text(M / 2 + 16, h / 2 + 1, label, "ftk", "start")
        if sub_label:
            F.text(M / 2 + 16, h / 2 + 17, sub_label, "fm", "start")
        if deco:
            deco(F)
    return draw(h, fn)


def stack(F, desktop_body, items):
    y = 10
    for k, it in enumerate(items):
        kind = it[0]
        if kind == "crop":
            _, x, y0, w, h, s, tx = it
            s = s or min(M / w, 1.15)
            tx = (M - w * s) / 2 if tx is None else tx
            cid = f"{F.p}-c{k}"
            F.defs.append(f'<clipPath id="{cid}"><rect x="{f2(x)}" y="{f2(y0)}" width="{f2(w)}" height="{f2(h)}"/></clipPath>')
            F.add(f'<g transform="translate({f2(tx)} {f2(y)}) scale({s:.4f}) translate({f2(-x)} {f2(-y0)})">'
                  f'<g clip-path="url(#{cid})">{desktop_body}</g></g>')
            y += h * s + 8
        elif kind == "draw":
            F.add(f'<g transform="translate(0 {f2(y)})">')
            it[2](F)
            F.add("</g>")
            y += it[1] + 6
        elif kind == "text":
            _, rows, cls, lh = it
            F.lines(M / 2, y + 13, rows, cls, "middle", lh)
            y += len(rows) * lh + 6
        else:
            y += it[1]
    F.w, F.h = M, int(y + 6)


# ---- stacked versions of the desktop drawings ------------------------------

PANELS = {
    ("can-parking-spots-help-catalysts", 1): [crop(16, 16, 296, 270), crop(328, 16, 296, 270)],
    ("fluorine-count-on-gold-coatings", 2): [crop(16, 16, 290, 268), crop(324, 16, 290, 268), crop(420, 288, 210, 20, 1.0)],
    ("how-tightly-molecules-stick", 2): [crop(16, 16, 290, 278), crop(334, 16, 290, 278)],
    ("light-driven-crowded-ethers", 2): [crop(16, 16, 290, 278), crop(334, 16, 290, 278)],
    ("missing-oxygen-atoms-reshape-clusters", 2): [crop(16, 16, 296, 288), crop(328, 16, 296, 288)],
    ("water-on-ten-atom-ruthenium", 1): [crop(16, 16, 296, 284), crop(328, 16, 296, 284)],
}
for _k, _items in PANELS.items():
    MOBILE[_k] = (lambda items: lambda F: items)(_items)


@mob("carbodicarbene-coatings-on-gold", 1)
def _(F):
    def heat(F):
        flame(F, M / 2 - 34, 30, 0.8)
    return [crop(16, 16, 272, 268), down_arrow("heat", h=64, deco=heat), crop(352, 16, 272, 268),
            legend([("c", "central carbon", "hl"), ("n", "nitrogen"), ("au", "gold")])]


@mob("fluorine-count-on-gold-coatings", 1)
def _(F):
    return [crop(16, 16, 366, 252, 0.98), crop(381, 16, 243, 252, 0.98),
            draw(30, lambda F: (F.add('<circle cx="58" cy="14" r="5" class="fkey-au"/>'),
                                F.text(70, 18, "Au atom pulled out of the surface: the anchor", "fm", "start")))]


@mob("forever-chemical-fragment-on-ice", 1)
def _(F):
    def snow(F):
        sx, sy = M / 2 - 40, 34
        for k in range(3):
            a = math.radians(k * 60)
            F.add(f'<line x1="{f2(sx-11*math.cos(a))}" y1="{f2(sy-11*math.sin(a))}" x2="{f2(sx+11*math.cos(a))}" y2="{f2(sy+11*math.sin(a))}" class="fsnow"/>')
    return [crop(36, 44, 234, 222), down_arrow("on ice", "≥ 29 kJ/mol downhill", h=74, deco=snow),
            crop(420, 84, 190, 182),
            legend([("c", "carbon"), ("o", "oxygen"), ("f", "fluorine"), ("h", "hydrogen")])]


@mob("forever-chemical-fragment-on-ice", 2)
def _(F):
    return [crop(176, 34, 310, 262),
            text(["HFA sinks into the ice", "and becomes the diol (glowing)"], "ftk"),
            text(["ICE FILM A FEW NM THICK, ON PLATINUM,", "INSIDE A VACUUM CHAMBER"], "fm", 15)]


@mob("graphite-support-co2-catalyst", 1)
def _(F):
    return [crop(396, 62, 84, 58, 1.15),
            down_arrow("binds more easily", h=60),
            crop(140, 74, 240, 214),
            text(["electrons flow both ways"], "ftk"),
            text(["graphene: a one-atom-thick", "sheet of carbon"], "ft")]


@mob("light-driven-crowded-ethers", 1)
def _(F):
    def lamp(F):
        F.defs.append(f'<linearGradient id="{F.p}-mbeam" x1="1" y1="0" x2="0" y2="0"><stop offset="0" class="gbeam0"/><stop offset="1" class="gbeam1"/></linearGradient>')
        F.add(f'<rect x="{M/2-78}" y="8" width="10" height="56" rx="3" class="fled"/>')
        F.add(f'<path d="M{M/2-68} 12L{M/2-8} 2L{M/2-8} 70L{M/2-68} 60Z" fill="url(#{F.p}-mbeam)"/>')
    return [crop(20, 96, 268, 144), down_arrow("blue light", h=74, deco=lamp), crop(398, 64, 242, 160),
            legend([("c", "carbon"), ("o", "oxygen"), ("h", "hydrogen")])]


@mob("missing-oxygen-atoms-reshape-clusters", 1)
def _(F):
    return [crop(16, 16, 296, 268), crop(328, 16, 296, 268),
            legend([("ru", "ruthenium"), ("ti", "titanium"), ("o", "oxygen")])]


@mob("perrhenate-acid-deoxydehydration", 1)
def _(F):
    def cat(F):
        F.arrow(110, 6, 110, 120, "fark", 11, w=2.4)
    return [crop(20, 78, 182, 210), ("draw", 0, cat), crop(236, 60, 98, 154, 1.0, 140),
            crop(380, 92, 252, 198)]


@mob("quinoxaline-drug-scaffolds", 1)
def _(F):
    return [crop(108, 70, 236, 166, 1.3),
            text(["iodine attaches here,", "right next to the amine"], "ftk"),
            text(["PREDICTED BY A SIMPLE HÜCKEL CALCULATION"], "fm"),
            gap(6),
            text(["quinoxaline: a benzene ring fused", "to a ring with two nitrogens"], "ft")]


@mob("water-on-ten-atom-ruthenium", 2)
def _(F):
    def therm(F):
        tx, ty = 104, 30
        F.add(f'<rect x="{tx-5}" y="{ty-22}" width="10" height="40" rx="5" class="ftherm"/>')
        F.add(f'<circle cx="{tx}" cy="{ty+20}" r="9" class="ftherm-b"/>')
        F.add(f'<rect x="{tx-2}" y="{ty-12}" width="4" height="30" rx="2" class="ftherm-f"/>')
        F.lines(124, 28, ["400–530 K", "WORKING TEMPERATURE"], "fm", "start", lh=15)
    return [crop(150, 66, 330, 256), gap(4),
            text(["edge atoms (ringed): where", "the chemistry happens"], "ftk"),
            draw(58, therm)]


# ---- narrow drawings for charts and curves ---------------------------------

CUSTOM = {}


def mcustom(page, n, h):
    def deco(fn):
        CUSTOM[(page, n)] = (fn, h)
        return fn
    return deco


@mcustom("can-parking-spots-help-catalysts", 2, 318)
def _(F):
    x0, x1, y0, y1 = 44, 340, 254, 40
    F.defs.append(f'<linearGradient id="{F.p}-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ga0"/><stop offset="1" class="ga1"/></linearGradient>')
    pts = []
    for i in range(121):
        t = i / 120
        v = (t / 0.42) ** 1.6 * math.exp(1.6 * (1 - t / 0.42)) if t > 0 else 0
        pts.append((x0 + t * (x1 - x0), y0 - 12 - v * 170))
    F.add(f'<rect x="{f2(x0+0.33*(x1-x0))}" y="{y1}" width="{f2(0.18*(x1-x0))}" height="{y0-y1}" class="fband"/>')
    path = "M" + " L".join(f"{f2(a)} {f2(b)}" for a, b in pts)
    F.add(f'<path d="{path} L{x1} {y0} L{x0} {y0}Z" fill="url(#{F.p}-area)"/>')
    F.add(f'<path d="{path}" class="fcurve"/>')
    F.add(f'<line x1="{x0}" y1="{y0}" x2="{x1+6}" y2="{y0}" class="faxis"/><line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1-6}" class="faxis"/>')
    F.arrow(x1, y0, x1 + 12, y0, "fax", 8)
    F.arrow(x0, y1, x0, y1 - 12, "fax", 8)
    px = x0 + 0.42 * (x1 - x0)
    py = min(p[1] for p in pts)
    F.glow(px, py, 20)
    F.add(f'<circle cx="{f2(px)}" cy="{f2(py)}" r="6" class="fdot"/>')
    F.text(px, py - 14, "best depth", "ftk")
    F.lines(150, 206, ["too shallow:", "catalysts still clump"], "ft")
    F.lines(346, 204, ["too deep:", "too slow to finish"], "ft", "end")
    F.text((x0 + x1) / 2, y0 + 26, "DEEPER PARKING SPOT →", "fm")
    F.add(f'<text transform="translate({x0-16} {(y0+y1)/2+40}) rotate(-90)" class="fm">TOTAL PRODUCT MADE →</text>')
    F.text(x1 + 6, y0 + 48, "SCHEMATIC, NOT DATA", "fm", "end")


@mcustom("carbodicarbene-coatings-on-gold", 2, 344)
def _(F):
    yv, scale = 56, 40
    yf_bare, yf_coat = yv + 4.98 * scale, yv + 3.98 * scale
    F.add(f'<line x1="12" y1="{yv}" x2="348" y2="{yv}" class="fvac"/>')
    F.text(348, yv - 10, "VACUUM: ELECTRON IS FREE", "fm", "end")
    for (x, yfl, title, coated) in ((22, yf_bare, "bare gold", False), (198, yf_coat, "coated gold", True)):
        w = 140
        F.add(f'<rect x="{x}" y="{f2(yfl)}" width="{w}" height="{f2(300-yfl)}" class="fsea"/>')
        F.add(f'<line x1="{x}" y1="{f2(yfl)}" x2="{x+w}" y2="{f2(yfl)}" class="ffermi"/>')
        for k in range(7):
            F.add(f'<circle cx="{x+13+k*19}" cy="{f2(yfl+12)}" r="4" class="fel"/>')
            if coated:
                xx = x + 13 + k * 19
                F.add(f'<line x1="{xx}" y1="{f2(yfl-4)}" x2="{xx}" y2="{f2(yfl-17)}" class="fcoat"/>')
                F.add(f'<circle cx="{xx}" cy="{f2(yfl-20)}" r="3.6" class="fcoat-h"/>')
        ax = x + 40
        bot = yfl - (24 if coated else 6)
        F.arrow(ax, bot, ax, yv + 4, "fark" if coated else "far", 10, w=2.4)
        F.tag(ax + 50, (yv + bot) / 2, "3.98 eV" if coated else "4.98 eV", "ftag" if coated else "ftagn")
        F.text(x + w / 2, 322, title, "ftb")
    F.add(f'<path d="M180 {f2(yf_coat)}v{f2(yf_bare-yf_coat)}" class="fbrace"/>')
    F.text(174, yf_bare - 54, "up to 1 eV", "ftk", "end")
    F.text(174, yf_bare - 38, "easier", "ft", "end")


@mcustom("graphite-support-co2-catalyst", 2, 316)
def _(F):
    yb = 236
    F.add(f'<line x1="8" y1="{yb+30}" x2="352" y2="{yb+30}" class="fgrid"/>')
    for (x, top, title, key) in ((10, 70, "complex alone", False), (188, 136, "on graphite", True)):
        F.add(f'<line x1="{x}" y1="{yb}" x2="{x+36}" y2="{yb}" class="flevel"/>')
        F.add(f'<line x1="{x+60}" y1="{top}" x2="{x+100}" y2="{top}" class="flevel{" flevel--k" if key else ""}"/>')
        F.add(f'<line x1="{x+36}" y1="{yb}" x2="{x+60}" y2="{top}" class="fconn"/>')
        F.arrow(x + 116, yb, x + 116, top + 4, "fark" if key else "far", 10, w=2.2)
        F.add(f'<line x1="{x+104}" y1="{yb}" x2="{x+128}" y2="{yb}" class="fguide"/>')
        F.text(x + 18, yb + 20, "start", "fm")
        F.text(x + 80, top - 12, sub("CO", "2", " in"), "fm")
        F.text(x + 70, yb + 54, title, "ftb")
        F.tag(x + 142, (top + yb) / 2, "cost", "ftag" if key else "ftagn")
    F.add('<line x1="110" y1="70" x2="300" y2="70" class="fguide"/>')
    F.add('<path d="M240 76V128" class="fbrace"/>')
    F.text(232, 98, "saved", "ftk", "end")
    F.text(232, 114, "on graphite", "ft", "end")
    F.text(352, 306, "SCHEMATIC, NOT TO SCALE", "fm", "end")


@mcustom("how-tightly-molecules-stick", 1, 300)
def _(F):
    x0, s = 20, 4.6
    rows = (("Shortcut", 46, [(26, "fbar")]),
            ("Full simulation", 132, [(26, "fbar"), (2, "fbar2"), (36, "fbark")]))
    for name, y, segs in rows:
        F.text(x0, y - 26, name, "ftb", "start")
        x = x0
        for k, (v, cls) in enumerate(segs):
            w = v * s - (2 if k < len(segs) - 1 else 0)
            F.add(f'<rect x="{f2(x)}" y="{y-18}" width="{f2(w)}" height="36" rx="4" class="{cls}"/>')
            x += v * s
        F.text(x + 6, y + 5, f"−{sum(v for v, _ in segs)}", "fvalue", "start")
    F.text(x0 + 46 * s, 137, "slide, spin, rock: 36", "fonbar")
    F.add(f'<line x1="{f2(x0+27*s)}" y1="112" x2="{f2(x0+27*s)}" y2="100" class="flead"/>')
    F.text(x0 + 27 * s + 6, 100, "irregular jiggling: 2", "ft", "start")
    F.add(f'<path d="M{f2(x0+26*s)} 158v8h{f2(38*s)}v-8" class="fbrace2"/>')
    F.text(x0 + 45 * s, 186, "what the shortcut misses: 38", "ftk")
    for v in range(0, 71, 10):
        xx = x0 + v * s
        F.add(f'<line x1="{f2(xx)}" y1="214" x2="{f2(xx)}" y2="220" class="ftick"/>')
        F.text(xx, 236, f"−{v}" if v else "0", "fm")
    F.add(f'<line x1="{x0}" y1="214" x2="{f2(x0+70*s)}" y2="214" class="faxis"/>')
    F.lines(M / 2, 264, ["BINDING STRENGTH, kJ/mol", "LONGER BAR = STICKIER"], "fm", "middle", 15)


@mcustom("perrhenate-acid-deoxydehydration", 2, 316)
def _(F):
    x0, x1, yb = 36, 344, 236
    F.defs.append(f'<linearGradient id="{F.p}-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ga0"/><stop offset="1" class="ga1"/></linearGradient>')

    def curve(h, end=14):
        pts = []
        for i in range(101):
            t = i / 100
            pts.append((x0 + 14 + t * (x1 - x0 - 28), yb - h * math.exp(-((t - 0.5) / 0.17) ** 2) + end * t))
        return "M" + " L".join(f"{f2(a)} {f2(b)}" for a, b in pts)
    hi, lo = curve(140), curve(80)
    F.add(f'<path d="{lo} L{x1-14} {yb+40} L{x0+14} {yb+40}Z" fill="url(#{F.p}-area)"/>')
    F.add(f'<path d="{hi}" class="fcurve-alt"/><path d="{lo}" class="fcurve"/>')
    mx = (x0 + x1) / 2
    F.arrow(mx, yb - 132, mx, yb - 84, "fark", 10, w=2.2)
    F.tag(292, yb - 112, "100 million\u00d7", "ftag")
    F.text(292, yb - 86, "faster", "ftk")
    F.add(f'<line x1="{x0}" y1="28" x2="{x0+30}" y2="28" class="fcurve-alt"/>')
    F.text(x0 + 40, 32, "without acid: a tall hill", "ft", "start")
    F.add(f'<line x1="{x0}" y1="52" x2="{x0+30}" y2="52" class="fcurve"/>')
    F.text(x0 + 40, 56, "with acid (H⁺): a much lower hill", "ftk", "start")
    F.add(f'<line x1="{x0}" y1="{yb+40}" x2="{x1}" y2="{yb+40}" class="faxis"/>')
    F.text(x0 + 22, yb + 22, "start", "fm")
    F.text(x1 - 28, yb + 34, "products", "fm")
    F.text(mx, yb + 62, "REACTION PROGRESS →", "fm")


@mcustom("spin-aware-reaction-discovery", 1, 306)
def _(F):
    x0, x1, yb = 36, 344, 262

    def A(t):
        return 40 + 330 * (t - 0.28) ** 2

    def B(t):
        return 58 + 330 * (t - 0.72) ** 2

    def X(t):
        return x0 + 14 + t * (x1 - x0 - 28)

    def path(fn):
        return "M" + " L".join(f"{f2(X(t/100))} {f2(yb - fn(t/100))}" for t in range(101))
    F.defs.append(f'<linearGradient id="{F.p}-a" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ga0"/><stop offset="1" class="ga1"/></linearGradient>')
    F.defs.append(f'<linearGradient id="{F.p}-b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gw0"/><stop offset="1" class="gw1"/></linearGradient>')
    F.add(f'<path d="{path(A)} L{x1-14} {yb} L{x0+14} {yb}Z" fill="url(#{F.p}-a)" opacity=".7"/>')
    F.add(f'<path d="{path(B)} L{x1-14} {yb} L{x0+14} {yb}Z" fill="url(#{F.p}-b)" opacity=".7"/>')
    F.add(f'<path d="{path(A)}" class="fcurve"/><path d="{path(B)}" class="fcurve-w"/>')
    t = 0.5 + 18 / 330 / 0.88
    cx, cy = X(t), yb - A(t)
    F.glow(cx, cy, 26)
    F.add(f'<circle cx="{f2(cx)}" cy="{f2(cy)}" r="6.5" class="fdot"/>')
    F.add(f'<line x1="{f2(cx)}" y1="{f2(cy-12)}" x2="{f2(cx)}" y2="80" class="flead"/>')
    F.text(cx, 52, "crossing point:", "ftb")
    F.text(cx, 68, "the molecule can switch here", "ft")

    def spins(x, y, pattern, cls):
        for k, up in enumerate(pattern):
            xx = x + k * 10
            F.arrow(xx, y + 8 if up else y - 8, xx, y - 8 if up else y + 8, cls, 6, w=1.8)
    F.text(X(0.28), yb - 24, "spin state A", "ftk")
    spins(X(0.28) - 15, yb - 78, [1, 0, 1, 0], "fark")
    F.text(X(0.72), yb - 34, "spin state B", "ftw")
    spins(X(0.72) - 15, yb - 88, [1, 1, 1, 1], "farw")
    F.add(f'<line x1="{x0}" y1="{yb}" x2="{x1}" y2="{yb}" class="faxis"/>')
    F.text((x0 + x1) / 2, yb + 26, "REACTION PROGRESS →", "fm")
    F.add(f'<text transform="translate({x0-14} {yb-90}) rotate(-90)" class="fm">ENERGY →</text>')


@mcustom("spin-aware-reaction-discovery", 2, 340)
def _(F):
    rows = (("good", "Reliable", ["Iron\u2013ethyl complex"], ["crossing found, and it is", "not the bottleneck"]),
            ("warn", "Uncertain", ["Iron catalyst that", "shifts double bonds"], ["crossing found, but its", "energy is uncertain"]),
            ("bad", "Don\u2019t trust", ["Iron\u2013nitrene system"], ["flagged by the program:", "too complex to trust"]))
    y = 8
    for st, verdict, name, note in rows:
        h = 82 + 17 * (len(name) - 1)
        F.add(f'<rect x="8" y="{y}" width="344" height="{h}" rx="12" class="fpanel"/>')
        F.add(f'<rect x="8" y="{y}" width="6" height="{h}" rx="3" class="fst-{st}"/>')
        cx, cy = 42, y + 32
        F.add(f'<circle cx="{cx}" cy="{cy}" r="16" class="fst-{st}-bg"/>')
        if st == "good":
            F.add(f'<path d="M{cx-7} {cy}l5 6 10-11" class="fic fic-{st}"/>')
        elif st == "warn":
            F.add(f'<path d="M{cx} {cy-8}v9" class="fic fic-{st}"/><circle cx="{cx}" cy="{cy+7}" r="2" class="fst-{st}"/>')
        else:
            F.add(f'<path d="M{cx-6} {cy-6}l12 12M{cx+6} {cy-6}l-12 12" class="fic fic-{st}"/>')
        F.lines(70, y + 30, name, "ftb", "start", 17)
        F.tag(342, y + 25, verdict, f"fst-tag-{st}", "end")
        F.lines(70, y + 50 + 17 * (len(name) - 1), note, "fm2", "start", 15)
        y += h + 10
    F.h = y


@mcustom("quinoxaline-drug-scaffolds", 2, 452)
def _(F):
    F.add('<rect x="80" y="8" width="200" height="92" rx="12" class="fcard-k"/>')
    quinoxaline_small(F, 180, 60)
    F.text(180, 92, "iodinated starting molecule", "fm")
    F.add('<path d="M50 54V318" class="ftrunk"/><path d="M80 54H50" class="ftrunk"/>')
    fams = (("oxazolo-fused", "quinoxalines", "ox"), ("thiazolo-fused", "quinoxalines", "th"), ("pyrazino-isatins", "new in this work", "six"))
    for k, (a, b, kind) in enumerate(fams):
        y = 116 + k * 92
        F.arrow(50, y + 40, 84, y + 40, "fark", 9, w=2)
        F.add(f'<rect x="90" y="{y}" width="262" height="80" rx="12" class="fcard"/>')
        mini_scaffold(F, 140, y + 44, kind)
        F.text(196, y + 36, a, "ftb", "start")
        F.text(196, y + 54, b, "ftk" if kind == "six" else "fm", "start")
    F.text(M / 2, 406, "TESTED FOR", "fm")
    F.tag(102, 430, "fluorescence", "ftagn")
    F.tag(244, 430, "kinase inhibition", "ftagn")
    F.tag(M / 2, 458, "cancer cells", "ftagn")
    F.h = 474


@mcustom("water-and-metathesis-catalysts", 1, 290)
def _(F):
    x0, W = 20, 280
    rows = (("Fast-starting catalyst 1", 3, False), ("Fast-starting catalyst 2", 10, False), ("Slow-starting iodide catalyst", 56, True))
    for k, (name, v, key) in enumerate(rows):
        y = 66 + k * 70
        F.text(x0, y - 22, name, "ftb" if key else "ft", "start")
        F.add(f'<rect x="{x0}" y="{y-14}" width="{W}" height="28" rx="4" class="ftrack"/>')
        F.add(f'<rect x="{x0}" y="{y-14}" width="{f2(max(v/100*W, 6))}" height="28" rx="4" class="{"fbark" if key else "fbar"}"/>')
        F.text(x0 + max(v / 100 * W, 6) + 8, y + 5, f"{v}%", "fvalue-k" if key else "fvalue", "start")
    F.add(f'<line x1="{x0+W}" y1="30" x2="{x0+W}" y2="222" class="fref"/>')
    F.text(x0 + W + 4, 22, "100% = AS GOOD AS DRY", "fm", "end")
    for v in (0, 50, 100):
        F.text(x0 + v / 100 * W, 244, f"{v}%", "fm")
    F.lines(M / 2, 270, ["PERFORMANCE KEPT WITH 1% WATER"], "fm")


@mcustom("water-and-metathesis-catalysts", 2, 300)
def _(F):
    top = "M64 150C120 150 150 86 220 78L300 74"
    bot = "M64 150C120 150 150 214 220 222L284 226"
    F.add(f'<path d="{top}" class="ftrack-l"/><path d="{bot}" class="ftrack-l"/>')
    F.add(f'<path d="{top}" class="frace"/><path d="{bot}" class="frace-bad"/>')
    F.arrow(290, 74, 312, 74, "fark", 11, w=3)
    F.arrow(276, 226, 298, 226, "farw", 11, w=3)
    F.glow(48, 150, 26)
    F.shadow(48, 174, 22, 4)
    catalyst(F, 48, 150, 1.4)
    F.text(48, 196, "catalyst", "ftb")
    fx, fy = 324, 74
    F.add(f'<line x1="{fx}" y1="{fy+18}" x2="{fx}" y2="{fy-30}" class="fpole"/>')
    for r in range(3):
        for c in range(4):
            if (r + c) % 2 == 0:
                F.add(f'<rect x="{fx+c*6}" y="{fy-30+r*6}" width="6" height="6" class="fflag"/>')
    F.add(f'<rect x="{fx}" y="{fy-30}" width="24" height="18" class="fflag-o"/>')
    F.text(330, 112, "makes product", "ftk", "end")
    for (x, y, s) in ((176, 192, 0.9), (220, 200, 0.75), (256, 204, 0.8)):
        F.add(f'<path d="M{x} {y-12*s}c{f2(5*s)} {f2(7*s)} {f2(8*s)} {f2(11*s)} {f2(8*s)} {f2(15*s)}a{f2(8*s)} {f2(8*s)} 0 0 1 {f2(-16*s)} 0c0 {f2(-4*s)} {f2(3*s)} {f2(-8*s)} {f2(8*s)} {f2(-15*s)}z" class="fwdrop"/>')
    F.water(134, 196, 0.8, -60)
    F.add('<g opacity=".55">')
    F.ball(316, 222, 6, "ru")
    F.ball(332, 232, 4, "c")
    F.ball(322, 206, 4, "c")
    F.ball(338, 214, 4, "c")
    F.add("</g>")
    F.text(344, 266, "decomposed by water", "ftw", "end")
    F.text(16, 30, "A RACE AGAINST WATER", "fhead", "start")


# ---- Programmed switching gives uniform multiblocks ------------------------

MB = "programmed-switching-uniform-polymers"


def _mb_chains(seed=15, n=120, mu=20, k=6):
    """Simulated chains of n units with blocks of mean length mu: six from a
    catalyst that switches by itself (each block the sum of two geometric
    waits, the best a two-state catalyst can do) and six from a timer
    (Poisson blocks, every chain starting on A). Seed 15 gives spreads close
    to the expected ones, 0.14 and 0.05."""
    r = random.Random(seed)

    def geo(m):
        return int(math.log(1 - r.random()) / math.log(1 - 1 / m)) + 1

    def pois(m):
        L, kk, p = math.exp(-m), 0, 1.0
        while True:
            p *= r.random()
            if p < L:
                return kk
            kk += 1

    def build(first, draw):
        out, tot, s = [], 0, first
        while tot < n:
            L = min(draw(), n - tot)
            out.append((s, L))
            tot += L
            s = not s
        return out

    static = [build(r.random() < 0.5, lambda: geo(mu / 2) + geo(mu / 2)) for _ in range(k)]
    timed = [build(True, lambda: max(1, pois(mu))) for _ in range(k)]
    return static, timed


def _mb_chain(F, x, y, chain, W=196, H=13):
    n = sum(L for _, L in chain)
    u = W / n
    pos = 0
    for isA, L in chain:
        F.add(f'<rect x="{f2(x+pos*u)}" y="{f2(y)}" width="{f2(L*u+0.4)}" height="{H}" class="{"fmA" if isA else "fmB"}"/>')
        pos += L
    F.add(f'<rect x="{f2(x)}" y="{f2(y)}" width="{W}" height="{H}" rx="2" class="fmrim"/>')
    fa = sum(L for a, L in chain if a) / n
    return fa


def _mb_panel(F, px, chains, title, foot, timer):
    panel(F, px, 16, 296, 268, title)
    x0, W = px + 22, 196
    if timer:
        # the clock: a square wave, A then B, one dwell per block
        yl, yh = 80, 60
        d = W / 6
        pts = []
        for k in range(6):
            yy = yh if k % 2 == 0 else yl
            pts += [(x0 + k * d, yy), (x0 + (k + 1) * d, yy)]
        F.add(f'<path d="M{" L".join(f"{f2(a)} {f2(b)}" for a, b in pts)}" class="fclock"/>')
        for k in range(6):
            F.text(x0 + (k + 0.5) * d, (yh + 14) if k % 2 == 0 else (yl - 6), "A" if k % 2 == 0 else "B", "fm")
        F.text(x0 + W + 10, 74, "timer", "ftk", "start")
        for k in range(1, 6):
            F.add(f'<line x1="{f2(x0+k*d)}" y1="86" x2="{f2(x0+k*d)}" y2="236" class="fguide"/>')
    else:
        F.lines(x0 + W / 2, 60, ["no clock: each catalyst flips", "whenever it happens to"], "fm2", lh=15)
    F.text(x0 + W + 30, 96, "% A", "fm")
    fas = []
    for i, c in enumerate(chains):
        y = 106 + i * 22
        fa = _mb_chain(F, x0, y, c, W)
        fas.append(fa)
        F.text(x0 + W + 30, y + 11, f"{round(fa*100)}", "fvalue")
    lo, hi = round(min(fas) * 100), round(max(fas) * 100)
    F.text(px + 148, 252, foot, "ftk" if timer else "ftw")
    F.text(px + 148, 270, f"A ranges from {lo}% to {hi}%", "fm2")
    return lo, hi


def _mb_key(F, x, y, note=True):
    F.add(f'<rect x="{x}" y="{y-9}" width="16" height="10" class="fmA"/>')
    F.text(x + 22, y, "unit A", "fm", "start")
    F.add(f'<rect x="{x+86}" y="{y-9}" width="16" height="10" class="fmB"/>')
    F.text(x + 108, y, "unit B", "fm", "start")
    if note:
        F.text(x + 172, y, "SIX SIMULATED CHAINS EACH", "fm", "start")


@fig(MB, 1)
def _(F):
    static, timed = _mb_chains()
    a = _mb_panel(F, 16, static, "SWITCHES BY ITSELF", "chains come out different", False)
    b = _mb_panel(F, 328, timed, "SWITCHED ON A TIMER", "chains come out alike", True)
    F.label = ("Six simulated polymer chains from each method, drawn as bars striped in two colours for the two "
               f"building blocks. A catalyst that switches by itself gives blocks of random length, and the share "
               f"of A ranges from {a[0]}% to {a[1]}% between chains. Switched on a timer, the stripes line up with the "
               f"clock and the share of A only ranges from {b[0]}% to {b[1]}%.")
    _mb_key(F, 154, 304)


# predicted composition spread for the proposed iron experiment (copolymer
# only): standard deviation 0.163 for the static twin, 0.088 for the program

def _mb_gauss(x0, x1, y0, hmax, sd, ref_sd, n=160):
    pts = []
    for i in range(n + 1):
        t = i / n
        v = math.exp(-0.5 * ((t - 0.5) / sd) ** 2) * (ref_sd / sd)
        pts.append((x0 + t * (x1 - x0), y0 - v * hmax))
    return pts


def _mb_dist(F, x0, x1, y0, y1, labels):
    F.defs.append(f'<linearGradient id="{F.p}-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ga0"/><stop offset="1" class="ga1"/></linearGradient>')
    hmax = (y0 - y1) - 18
    wide = _mb_gauss(x0, x1, y0, hmax, 0.163, 0.088 * 1.0)
    narrow = _mb_gauss(x0, x1, y0, hmax, 0.088, 0.088)
    pw = "M" + " L".join(f"{f2(a)} {f2(b)}" for a, b in wide)
    pn = "M" + " L".join(f"{f2(a)} {f2(b)}" for a, b in narrow)
    F.add(f'<path d="{pn} L{x1} {y0} L{x0} {y0}Z" fill="url(#{F.p}-area)"/>')
    F.add(f'<path d="{pw}" class="fcurve-alt"/>')
    F.add(f'<path d="{pn}" class="fcurve"/>')
    F.add(f'<line x1="{x0}" y1="{y0}" x2="{x1+8}" y2="{y0}" class="faxis"/>')
    F.arrow(x1, y0, x1 + 14, y0, "fax", 8)
    for v in (0, 25, 50, 75, 100):
        x = x0 + v / 100 * (x1 - x0)
        F.add(f'<line x1="{f2(x)}" y1="{y0}" x2="{f2(x)}" y2="{y0+5}" class="ftick"/>')
        F.text(x, y0 + 18, f"{v}%", "fm")
    labels(F, x0, x1, y0, hmax)


@fig(MB, 2)
def _(F):
    F.label = ("Two bell-shaped curves showing how the share of lactide varies from chain to chain in a predicted "
               "experiment with an iron catalyst. The curve for switching on a timer is about half as wide as the "
               "curve for the best catalyst of the same kind that switches by itself and makes the same blocks.")
    x0, x1, y0, y1 = 70, 600, 252, 34

    def lab(F, x0, x1, y0, hmax):
        cx = (x0 + x1) / 2
        F.text(cx, y0 - hmax - 8, "on a timer", "ftk")
        xs = x0 + 0.745 * (x1 - x0)
        F.add(f'<line x1="{f2(xs)}" y1="{f2(y0-0.19*hmax)}" x2="{f2(xs+22)}" y2="{f2(y0-0.33*hmax)}" class="fguide"/>')
        F.lines(xs + 26, y0 - 0.43 * hmax, ["best catalyst that", "switches by itself,", "same blocks"], "ft", "start", 16)
        F.add(f'<line x1="{f2(cx-0.088*(x1-x0))}" y1="{f2(y0-0.607*hmax)}" x2="{f2(cx+0.088*(x1-x0))}" y2="{f2(y0-0.607*hmax)}" class="fbrace2"/>')
        F.text(cx + 0.088 * (x1 - x0) + 8, y0 - 0.607 * hmax + 4, "about half as wide", "ftk", "start")

    _mb_dist(F, x0, x1, y0, y1, lab)
    F.text((x0 + x1) / 2, y0 + 40, "share of lactide in a chain →", "fm")
    F.add(f'<text transform="translate({x0-24} {(y0+y1)/2+10}) rotate(-90)" class="fm">how many chains →</text>')
    F.text(x1 + 14, 22, "PREDICTED, IRON CATALYST, SIMPLIFIED", "fm", "end")


@mob(MB, 1)
def _(F):
    return [crop(16, 16, 296, 268), crop(328, 16, 296, 268),
            draw(20, lambda F: _mb_key(F, 110, 14, False))]


@mcustom(MB, 2, 300)
def _(F):
    x0, x1, y0, y1 = 40, 330, 232, 60

    def lab(F, x0, x1, y0, hmax):
        cx = (x0 + x1) / 2
        F.text(cx, y0 - hmax - 8, "on a timer", "ftk")
        F.add(f'<line x1="{f2(cx-0.088*(x1-x0))}" y1="{f2(y0-0.607*hmax)}" x2="{f2(cx+0.088*(x1-x0))}" y2="{f2(y0-0.607*hmax)}" class="fbrace2"/>')
        F.lines(cx + 0.088 * (x1 - x0) + 6, y0 - 0.607 * hmax - 4, ["about half", "as wide"], "ftk", "start", 15)

    _mb_dist(F, x0, x1, y0, y1, lab)
    F.add(f'<line x1="40" y1="22" x2="62" y2="22" class="fcurve-alt"/>')
    F.text(68, 26, "best self-switching catalyst, same blocks", "fm2", "start")
    F.text((x0 + x1) / 2, y0 + 38, "share of lactide in a chain →", "fm")
    F.text(M / 2, y0 + 58, "PREDICTED, IRON CATALYST, SIMPLIFIED", "fm")



# ---- Functional disagreement is mostly the functional, not the density -----

DF = "functional-or-density-error"


def _df_bar(F, x0, W, y, h=34):
    """One bar for the whole error: the part a better density cannot touch
    (at least 82.5 %) and the part it might (at most 17.5 %)."""
    wf = W * 0.825
    F.add(f'<rect x="{f2(x0)}" y="{y}" width="{f2(wf)}" height="{h}" class="fmB"/>')
    F.add(f'<rect x="{f2(x0+wf)}" y="{y}" width="{f2(W-wf)}" height="{h}" class="fmA"/>')
    F.add(f'<rect x="{f2(x0)}" y="{y}" width="{f2(W)}" height="{h}" rx="2" class="fmrim"/>')
    F.text(x0 + wf / 2, y + h / 2 + 4.5, "at least 82.5 %", "fonslab")
    F.text(x0 + W - (W - wf) / 2, y + h / 2 + 4.5, "17.5 %", "fonslab")
    return x0 + wf


@fig(DF, 1)
def _(F):
    F.label = ("One horizontal bar standing for the whole error of a standard calculation. At least 82.5 percent of it "
               "is the error of the functional, which stays however good the density is. At most 17.5 percent is "
               "the error of the density, the only part a better density can fix.")
    x0, W, y = 40, 560, 92
    panel(F, 16, 16, 608, 208, "ERROR OF A STANDARD CALCULATION = 100 %")
    xs = _df_bar(F, x0, W, y)
    F.text(x0 + (xs - x0) / 2, y - 12, "comes from the functional", "ftw")
    F.text(x0 + W, y - 12, "from the density", "ftk", "end")
    for a, b, c in ((x0, xs - 3, "fbrace2"), (xs + 3, x0 + W, "fbrace2")):
        F.add(f'<path d="M{f2(a)} {y+42}v6H{f2(b)}v-6" class="{c}"/>')
    F.text(x0 + (xs - x0) / 2, y + 74, "stays, whichever density you use", "ft")
    F.lines(x0 + W, y + 74, ["the most a better", "density can fix"], "ft", "end", 16)
    F.text(320, 206, "Proportions are the limit found in the tests, measured against coupled-cluster energies", "fm2")


@mcustom(DF, 1, 250)
def _(F):
    x0, W, y = 20, 320, 84
    panel(F, 6, 8, 348, 234, "ERROR OF A STANDARD CALCULATION = 100 %")
    xs = _df_bar(F, x0, W, y)
    F.text(x0 + (xs - x0) / 2, y - 12, "from the functional", "ftw")
    F.text(x0 + W, y - 12, "density", "ftk", "end")
    F.add(f'<path d="M{x0} {y+42}v6H{f2(xs-3)}v-6" class="fbrace2"/>')
    F.add(f'<path d="M{f2(xs+3)} {y+42}v6H{x0+W}v-6" class="fbrace2"/>')
    F.lines(x0 + (xs - x0) / 2 - 6, y + 74, ["stays, whichever", "density you use"], "ft", "middle", 16)
    F.lines(x0 + W, y + 74, ["most a better", "density can fix"], "ft", "end", 16)
    F.lines(M / 2, 204, ["Proportions are the limit found in the tests,", "against coupled-cluster energies"], "fm2", "middle", 14)


def _df_bars(F, px, title, items, ymax, y0=222, top=70, bw=46, gap=18, unit=True):
    """items: (value, label lines, cls). A column per item, labels below."""
    panel(F, px, 16, 296, 270, title)
    sc = (y0 - top) / ymax
    n = len(items)
    x = px + (296 - (n * bw + (n - 1) * gap)) / 2
    F.add(f'<line x1="{f2(x-10)}" y1="{y0}" x2="{f2(x+n*bw+(n-1)*gap+10)}" y2="{y0}" class="faxis"/>')
    for v, lab, cls in items:
        hh = v * sc
        F.add(f'<rect x="{f2(x)}" y="{f2(y0-hh)}" width="{bw}" height="{f2(hh)}" class="{cls}"/>')
        F.text(x + bw / 2, y0 - hh - 7, f"{v}", "ftb")
        F.lines(x + bw / 2, y0 + 17, lab, "ft", "middle", 15)
        x += bw + gap


@fig(DF, 2)
def _(F):
    F.label = ("Two bar charts for spin-state energies of seven transition-metal complexes. Left: the average error of "
               "ten methods is 8.4 kilocalories per mole as usually calculated, 7.8 with a hybrid density and 5.8 with a "
               "density holding 40 percent exact exchange. Right: that 40 percent density lowers the error by 5.7 for "
               "semilocal functionals but only 0.5 for hybrid functionals.")
    _df_bars(F, 16, "AVERAGE ERROR, SPIN STATES", [
        (8.4, ["usual", "calculation"], "fbar"),
        (7.8, ["hybrid", "density"], "fbar2"),
        (5.8, ["40 %", "density"], "fbark")], 10, bw=58, gap=26)
    _df_bars(F, 328, "ERROR REMOVED BY THE 40 % DENSITY", [
        (5.7, ["semilocal", "functionals"], "fbark"),
        (0.5, ["hybrid", "functionals"], "fbark")], 10, bw=60, gap=40)
    F.text(164, 276, "kcal/mol, seven complexes", "fm2")
    F.text(476, 276, "kcal/mol, same complexes", "fm2")


MOBILE[(DF, 2)] = lambda F: [crop(16, 16, 296, 270), crop(328, 16, 296, 270)]


# ---- Lightwave-driven STM: where does the voltage drop? --------------------

LW = "lightwave-stm-adsorbate"


def lw_case(F, x0, y0, kind):
    """One junction: tip, molecule, gold surface, and a small plot of how far
    the oscillating voltage has dropped at each height. Box is ~166 x 192."""
    ytip, ysurf, ymol = 44, 160, 151
    ystep = {"above": 100, "through": ymol}.get(kind)
    # gap band for the spread-out drop
    if kind == "ramp":
        F.add(f'<rect x="{x0}" y="{y0+ytip}" width="98" height="{ysurf-ytip}" class="fgapband"/>')
    # tip
    F.add(f'<path d="M{x0+14} {y0} H{x0+84} L{x0+55} {y0+ytip-4} Q{x0+49} {y0+ytip+2} {x0+43} {y0+ytip-4}Z" class="ftipb"/>')
    # gold surface
    F.add(f'<rect x="{x0}" y="{y0+ysurf+6}" width="98" height="20" rx="3" class="fslabm"/>')
    for k in range(6):
        F.ball(x0 + 9 + k * 16, y0 + ysurf + 6, 8, "au")
    # molecule: a two-atom dimer standing on the surface
    F.stick(x0 + 41, y0 + ymol, x0 + 57, y0 + ymol, w=3)
    F.ball(x0 + 41, y0 + ymol, 8, "c", "hl")
    F.ball(x0 + 57, y0 + ymol, 8, "c", "hl")
    if ystep is not None:
        F.add(f'<line x1="{x0-6}" y1="{y0+ystep}" x2="{x0+98+8}" y2="{y0+ystep}" class="fstep"/>')
    # voltage plot
    px, pw = x0 + 118, 46
    F.add(f'<line x1="{px}" y1="{y0+ysurf+6}" x2="{px+pw+6}" y2="{y0+ysurf+6}" class="faxis"/>')
    F.add(f'<line x1="{px}" y1="{y0+ysurf+6}" x2="{px}" y2="{y0+ytip-8}" class="faxis"/>')
    if kind == "ramp":
        d = f"M{px} {y0+ysurf} L{px+pw} {y0+ytip}"
    else:
        d = f"M{px} {y0+ysurf} V{y0+ystep} H{px+pw} V{y0+ytip}"
    F.add(f'<path d="{d}" class="fcurve" stroke-linejoin="round"/>')
    F.text(px, y0 + ysurf + 22, "0", "fm2")
    F.text(px + pw, y0 + ysurf + 22, "1", "fm2")
    F.text(px + pw / 2 + 2, y0 + ysurf + 38, "voltage", "fm2")


LW_CASES = [
    ("above", "ABOVE THE MOLECULE", ["the voltage drops between", "the molecule and the tip"], "formula holds", "ftk"),
    ("ramp", "SPREAD OVER THE GAP", ["the voltage falls steadily", "from surface to tip"], "formula far too high", "ftw"),
    ("through", "AT THE MOLECULE", ["the voltage drops right", "where the molecule sits"], "formula far too high", "ftw"),
]


@fig(LW, 1)
def _(F):
    F.label = ("Three sketches of a tip, a molecule and a gold surface, each with a small plot of where the oscillating "
               "voltage drops. When the drop is above the molecule, between it and the tip, the textbook formula works. "
               "When the drop is spread across the whole gap, or falls right at the molecule, the formula is far too high.")
    for k, (kind, title, desc, verdict, vcls) in enumerate(LW_CASES):
        px = 16 + k * 206
        panel(F, px, 16, 196, 308, title)
        lw_case(F, px + 14, 56, kind)
        F.lines(px + 98, 282, desc, "ft", "middle", 15)
        F.text(px + 98, 314, verdict, vcls)


@mcustom(LW, 1, 776)
def _(F):
    # three rows: junction on the left, words on the right
    y = 8
    for kind, title, desc, verdict, vcls in LW_CASES:
        F.add(f'<rect x="6" y="{y}" width="348" height="246" rx="12" class="fpanel"/>')
        F.text(22, y + 26, title, "fhead", "start")
        lw_case(F, 20, y + 44, kind)
        F.lines(208, y + 96, desc, "ft", "start", 15)
        w = verdict.split(" ")
        F.text(208, y + 150, " ".join(w[:2]), vcls, "start")
        if len(w) > 2:
            F.text(208, y + 168, " ".join(w[2:]), vcls, "start")
        y += 254


LW_BARS = [
    ("drop above the molecule", "agrees", 1.0, "fmA"),
    ("drop at its top edge", "1.5×", 1.5, "fmB"),
    ("drop below the molecule", "2.3×", 2.3, "fmB"),
    ("drop through the molecule", "10×", 10, "fmB"),
    ("drop spread over the gap", "17×", 17, "fmB"),
]


@fig(LW, 2)
def _(F):
    F.label = ("Bar chart of how many times too large the formula's light-phase-dependent charge is, for five voltage "
               "profiles. A drop above the molecule agrees with the exact result. A drop at the top edge of the "
               "molecule gives 1.5 times, below it 2.3 times, through it 10 times, and spread over the gap 17 times.")
    panel(F, 16, 16, 608, 270, "FORMULA ÷ EXACT RESULT")
    F.text(244, 40, "for the charge that depends on the light’s phase", "fm2", "start")
    y0, sc, bw = 214, 8.6, 66
    for v in (5, 10, 15):
        F.add(f'<line x1="70" y1="{f2(y0-v*sc)}" x2="604" y2="{f2(y0-v*sc)}" class="fgrid"/>')
        F.text(62, y0 - v * sc + 4, f"{v}×", "fm2", "end")
    F.add(f'<line x1="70" y1="{y0}" x2="604" y2="{y0}" class="faxis"/>')
    F.add(f'<line x1="70" y1="{f2(y0-sc)}" x2="604" y2="{f2(y0-sc)}" class="fref"/>')
    F.text(62, y0 - sc + 4, "exact", "fm2", "end")
    for k, (lab, val, v, cls) in enumerate(LW_BARS):
        cx = 128 + k * 106
        h = v * sc
        F.add(f'<rect x="{cx-bw/2}" y="{f2(y0-h)}" width="{bw}" height="{f2(h)}" rx="2" class="{cls}"/>')
        F.text(cx, y0 - h - 8, val, "ftb")
        words = lab.split(" ")
        mid = (len(words) + 1) // 2
        F.lines(cx, y0 + 20, [" ".join(words[:mid]) if len(words) < 4 else " ".join(words[:2]),
                              " ".join(words[mid:]) if len(words) < 4 else " ".join(words[2:])], "ft", "middle", 15)
    F.text(320, 274, "Tip over the lobe of the molecule, 1.55 eV photons, 1.09 V peak voltage", "fm2")


@mcustom(LW, 2, 300)
def _(F):
    panel(F, 6, 8, 348, 284, "FORMULA ÷ EXACT RESULT")
    F.text(22, 44, "charge that depends on the light’s phase", "fm2", "start")
    x0, sc = 150, 7.2
    for k, (lab, val, v, cls) in enumerate(LW_BARS):
        y = 64 + k * 40
        F.text(20, y + 22, lab, "ft", "start")
        w = v * sc
        F.add(f'<rect x="{x0+40}" y="{y}" width="{f2(w)}" height="26" rx="2" class="{cls}"/>')
        F.text(x0 + 40 + w + 6, y + 18, val, "ftb", "start")
    F.lines(M / 2, 268, ["Tip over the lobe of the molecule,", "1.55 eV photons, 1.09 V peak voltage"], "fm2", "middle", 14)


# ---- An AI agent runs a mechanistic study ----------------------------------

AG = "ai-agent-runs-a-catalysis-study"

# calculations written to the run's log per day (paper, Fig. 2a)
AG_CALCS = [356, 109, 352, 85, 135, 0, 72, 10, 0, 0, 0, 0]
# our six inputs: label, where it sits on the day axis (spread a little so
# the day-1 and day-7 markers do not overlap), short meaning
AG_MSGS = [
    ("1", 0.8, "start the study"),
    ("P", 1.25, "approve its plan"),
    ("2", 1.7, "accept its method choices"),
    ("3", 6.1, "approve a tool fix"),
    ("4", 6.55, "suggest one extra check"),
    ("5", 7.0, "a computer is back online"),
]


def _ag_msg(F, x, y, lab, r=9):
    F.add(f'<circle cx="{f2(x)}" cy="{f2(y)}" r="{r}" class="fmsg"/>')
    F.text(x, y + 4, lab, "fel-lbl")


@fig(AG, 1)
def _(F):
    F.label = ("Bar chart of the twelve-day run. Grey-blue bars show the calculations the agent launched each day: "
               "356 on day 1, 109 on day 2, 352 on day 3, 85 on day 4, 135 on day 5, none on day 6, 72 on day 7 "
               "and 10 on day 8. Above the bars, six small markers show every input from the two of us: starting the "
               "study and approving its plan on day 1, accepting its method choices on day 2, approving a tool fix on "
               "day 6, and on day 7 suggesting one extra check and reporting that a computer was back online. "
               "In total, 1,119 calculations and 162,500 processor-hours.")
    panel(F, 16, 16, 608, 372, "TWELVE DAYS, ONE RUN")
    x0, dw, y0, sc = 66, 45, 280, 140 / 356
    X = lambda d: x0 + (d - 0.5) * dw
    # our messages lane
    F.text(x0 - 6, 62, "OUR INPUT", "fm", "start")
    F.add(f'<line x1="{x0}" y1="84" x2="{x0+12*dw}" y2="84" class="fgrid"/>')
    for lab, d, _t in AG_MSGS:
        _ag_msg(F, X(d), 84, lab)
    # calculations per day
    F.text(x0 - 6, 116, "CALCULATIONS THE AGENT LAUNCHED", "fm", "start")
    for v in (100, 200, 300):
        F.add(f'<line x1="{x0}" y1="{f2(y0-v*sc)}" x2="{x0+12*dw}" y2="{f2(y0-v*sc)}" class="fgrid"/>')
        F.text(x0 - 6, y0 - v * sc + 4, str(v), "fm2", "end")
    for d, v in enumerate(AG_CALCS, 1):
        if v:
            h = v * sc
            F.add(f'<rect x="{f2(X(d)-14)}" y="{f2(y0-h)}" width="28" height="{f2(h)}" rx="2" class="fbark"/>')
            F.text(X(d), y0 - h - 6, str(v), "fm2")
        F.text(X(d), y0 + 17, str(d), "fm2")
    F.add(f'<line x1="{x0}" y1="{y0}" x2="{x0+12*dw}" y2="{y0}" class="faxis"/>')
    F.text(x0 + 6 * dw, y0 + 33, "day", "fm2")
    # totals, in the empty days
    F.text(x0 + 12 * dw - 4, 178, "1,119 calculations", "ftb", "end")
    F.text(x0 + 12 * dw - 4, 197, "162,500 processor-hours", "ft", "end")
    F.text(x0 + 12 * dw - 4, 216, "6 inputs from us", "ftw", "end")
    # key to the markers
    for k, (lab, _d, t) in enumerate(AG_MSGS):
        cx, cy = 48 + (k % 3) * 196, 342 + (k // 3) * 24
        _ag_msg(F, cx, cy, lab, 8)
        F.text(cx + 14, cy + 4, t, "ft", "start")


@mcustom(AG, 1, 624)
def _(F):
    panel(F, 6, 8, 348, 608, "TWELVE DAYS, ONE RUN")
    y0, rh, x0, sc = 66, 26, 70, 176 / 356
    F.text(x0, y0 - 10, "CALCULATIONS LAUNCHED", "fm", "start")
    F.text(318, y0 - 10, "US", "fm")
    F.add(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+12*rh}" class="faxis"/>')
    for d, v in enumerate(AG_CALCS, 1):
        y = y0 + (d - 1) * rh
        F.text(x0 - 10, y + 17, f"day {d}", "fm2", "end")
        if v:
            w = v * sc
            F.add(f'<rect x="{x0}" y="{y+5}" width="{f2(w)}" height="16" rx="2" class="fbark"/>')
            F.text(x0 + w + 5, y + 17, str(v), "fm2", "start")
    days = [round(d) for _l, d, _t in AG_MSGS]
    for k, (lab, d, _t) in enumerate(AG_MSGS):
        same = [j for j, dd in enumerate(days) if dd == days[k]]
        i = same.index(k)
        _ag_msg(F, 318 + (i - (len(same) - 1) / 2) * 20, y0 + (days[k] - 1) * rh + 13, lab, 8)
    yt = y0 + 12 * rh + 34
    F.text(22, yt, "1,119 calculations", "ftb", "start")
    F.text(22, yt + 19, "162,500 processor-hours", "ft", "start")
    F.text(22, yt + 38, "6 inputs from us", "ftw", "start")
    for k, (lab, _d, t) in enumerate(AG_MSGS):
        cy = yt + 68 + k * 22
        _ag_msg(F, 30, cy, lab, 8)
        F.text(46, cy + 4, t, "ft", "start")


# ---- How much of HFC-134a becomes TFA? ------------------------------------

TF = "refrigerant-to-tfa"

# fate of the radical per 10, rounded from the computed 10/90 (296 K, 1 atm)
# and 52/48 (220 K, 0.26 atm), paper Fig. 1
TF_ROWS = [
    ("Near the ground", "23 °C", 1, "1 in 10 becomes TFA"),
    ("10 km up", "−53 °C", 5, "about 5 in 10 become TFA"),
]


def tf_mol(F, kind, x, y, s=1.0):
    """Ball-and-stick pieces of the HFC-134a chain, centred near (x, y).
    kind: hfc (CF3CH2F), rad (CF3CFHO radical), cf3, hcof, acylf (CF3C(O)F), tfa."""
    R = {"c": 8 * s, "f": 7 * s, "o": 8.6 * s, "h": 5.2 * s}
    atoms, bonds = [], []

    def at(el, dx, dy, z=2):
        atoms.append((el, x + dx * s, y + dy * s, R[el], z))
        return len(atoms) - 1

    if kind == "cf3":
        c = at("c", 0, 0)
        for dx, dy, z in ((-13, -10, 3), (-13, 10, 3), (12, 9, 1), (1, -16, 1)):
            bonds.append((c, at("f", dx, dy, z)))
    elif kind == "hcof":
        c = at("c", 0, 0)
        bonds.append((c, at("o", 0, -18, 3), 2))
        bonds.append((c, at("f", 15, 9, 3)))
        bonds.append((c, at("h", -13, 8, 3)))
    else:
        c1 = at("c", -13, 0)
        c2 = at("c", 13, 0)
        bonds.append((c1, c2))
        for dx, dy, z in ((-28, -11, 3), (-28, 11, 3), (-16, -17, 1)):
            bonds.append((c1, at("f", dx, dy, z)))
        if kind == "hfc":
            bonds.append((c2, at("f", 26, -10, 3)))
            bonds.append((c2, at("h", 23, 12, 3)))
            bonds.append((c2, at("h", 13, -16, 1)))
        elif kind == "rad":
            o = at("o", 27, -11, 3)
            bonds.append((c2, o))
            bonds.append((c2, at("f", 25, 13, 3)))
            bonds.append((c2, at("h", 12, 16, 1)))
        elif kind == "acylf":
            bonds.append((c2, at("o", 20, -15, 3), 2))
            bonds.append((c2, at("f", 27, 9, 3)))
        elif kind == "tfa":
            bonds.append((c2, at("o", 20, -15, 3), 2))
            oh = at("o", 28, 9, 3)
            bonds.append((c2, oh))
            bonds.append((oh, at("h", 42, 4, 3)))
    F.molecule(atoms, bonds, w=3.2 * s)
    if kind == "rad":  # the unpaired electron
        F.add(f'<circle cx="{f2(x+38*s)}" cy="{f2(y-20*s)}" r="{f2(2.6*s)}" class="fmB"/>')


def _tf_drop(F, x, y, w=96, h=84):
    F.add(f'<path d="M{f2(x)} {f2(y-h/2-14)}C{f2(x+w*0.18)} {f2(y-h/2+6)} {f2(x+w/2)} {f2(y-4)} {f2(x+w/2)} {f2(y+h*0.16)}'
          f'A{f2(w/2)} {f2(w/2)} 0 0 1 {f2(x-w/2)} {f2(y+h*0.16)}C{f2(x-w/2)} {f2(y-4)} {f2(x-w*0.18)} {f2(y-h/2+6)} {f2(x)} {f2(y-h/2-14)}Z" class="fsol"/>')


def _tf_dots(F, x, y, n_tfa, r=8, dx=21):
    for k in range(10):
        cls = "fmB" if k >= 10 - n_tfa else "fbar"
        F.add(f'<circle cx="{f2(x+k*dx)}" cy="{f2(y)}" r="{r}" class="{cls}"/>')


def _tf_legend(F, x, y, step=82):
    for k, (el, name) in enumerate((("c", "carbon"), ("f", "fluorine"), ("o", "oxygen"), ("h", "hydrogen"))):
        F.ball(x + k * step, y, 5.5, el)
        F.text(x + k * step + 10, y + 4, name, "fm", "start")


@fig(TF, 1)
def _(F):
    F.label = ("Drawing of how HFC-134a turns into TFA. In the air, HFC-134a meets a hydroxyl radical, oxygen and "
               "nitric oxide, and becomes a hot radical with spare energy. The radical either falls apart into two "
               "pieces, which gives no TFA, or reacts with oxygen to give a molecule that dissolves in cloud water "
               "and becomes TFA. Below, rows of ten dots: near the ground, at 23 degrees, 1 radical in 10 becomes "
               "TFA; 10 km up, at minus 53 degrees, about 5 in 10 do. Over the whole troposphere 12 to 26 percent "
               "of HFC-134a ends up as TFA; models now use 7 to 20 percent.")
    panel(F, 16, 16, 608, 290, "FROM REFRIGERANT TO TFA")
    # HFC-134a
    tf_mol(F, "hfc", 74, 150)
    F.text(74, 196, "HFC-134a", "ftb")
    F.text(74, 212, "car refrigerant", "fm2")
    F.arrow(122, 150, 184, 150, "far", 9)
    F.text(153, 138, "OH, O" + sub("", "2") + "", "fm2")
    F.text(153, 168, "then NO", "fm2")
    # hot radical
    F.glow(232, 148, 44, warm=True)
    tf_mol(F, "rad", 228, 152)
    F.text(234, 204, "hot radical", "ftw")
    F.text(234, 220, "spare energy", "fm2")
    # fork
    F.arrow(282, 132, 350, 86, "far", 9, ctrl=(306, 92))
    F.arrow(282, 168, 350, 212, "fark", 9, ctrl=(306, 208))
    # falls apart
    tf_mol(F, "cf3", 392, 84)
    F.text(424, 89, "+", "fplus")
    tf_mol(F, "hcof", 458, 88)
    F.text(500, 76, "falls apart", "ftb", "start")
    F.text(500, 94, "no TFA", "fm2", "start")
    # with O2
    F.text(318, 222, "+ O" + sub("", "2"), "ftk", "end")
    tf_mol(F, "acylf", 398, 214)
    F.arrow(446, 214, 494, 214, "fark", 9)
    _tf_drop(F, 546, 214)
    tf_mol(F, "tfa", 536, 222, 0.82)
    F.text(546, 294, "TFA, in cloud water", "ftk")
    _tf_legend(F, 52, 290)
    # per ten radicals
    panel(F, 16, 320, 608, 140, "OUT OF 10 HOT RADICALS")
    for k, (where, temp, n, txt) in enumerate(TF_ROWS):
        y = 368 + k * 40
        F.text(150, y + 4, where, "ftb", "end")
        F.text(150, y + 19, temp, "fm2", "end")
        _tf_dots(F, 172, y + 4, n)
        F.text(390, y + 9, txt, "ftw" if n > 1 else "ft", "start")
    F.text(320, 450, "Over the whole troposphere: 12–26 % of HFC-134a becomes TFA. Models now use 7–20 %.", "fm2")


@mcustom(TF, 1, 684)
def _(F):
    panel(F, 6, 8, 348, 466, "FROM REFRIGERANT TO TFA")
    tf_mol(F, "hfc", 110, 80)
    F.text(170, 76, "HFC-134a", "ftb", "start")
    F.text(170, 92, "car refrigerant", "fm2", "start")
    F.arrow(110, 112, 110, 160, "far", 9)
    F.text(124, 140, "OH, O" + sub("", "2") + ", NO", "fm2", "start")
    F.glow(110, 190, 42, warm=True)
    tf_mol(F, "rad", 106, 194)
    F.text(170, 190, "hot radical", "ftw", "start")
    F.text(170, 206, "spare energy", "fm2", "start")
    # fork, left: falls apart; right: with O2
    F.arrow(96, 230, 76, 278, "far", 9)
    F.arrow(140, 230, 246, 280, "fark", 9, ctrl=(220, 236))
    F.text(188, 270, "+ O" + sub("", "2"), "ftk", "end")
    tf_mol(F, "cf3", 46, 310, 0.9)
    F.text(72, 315, "+", "fplus")
    tf_mol(F, "hcof", 100, 314, 0.9)
    F.text(76, 352, "falls apart", "ftb")
    F.text(76, 368, "no TFA", "fm2")
    tf_mol(F, "acylf", 258, 306, 0.9)
    F.arrow(262, 334, 262, 352, "fark", 7)
    _tf_drop(F, 262, 392, 80, 64)
    tf_mol(F, "tfa", 254, 400, 0.7)
    F.text(262, 460, "TFA, in cloud water", "ftk")
    for k, (el, name) in enumerate((("c", "carbon"), ("f", "fluorine"), ("o", "oxygen"), ("h", "hydrogen"))):
        F.ball(30, 396 + k * 18, 5.5, el)
        F.text(40, 400 + k * 18, name, "fm", "start")
    panel(F, 6, 486, 348, 190, "OUT OF 10 HOT RADICALS")
    for k, (where, temp, n, txt) in enumerate(TF_ROWS):
        y = 538 + k * 52
        F.text(22, y, where + ", " + temp, "ftb", "start")
        _tf_dots(F, 32, y + 20, n, 7.5, 19)
        F.text(232, y + 24, f"{n} TFA" if n == 1 else f"~{n} TFA", "ftw" if n > 1 else "ft", "start")
    F.lines(M / 2, 642, ["Whole troposphere: 12–26 % becomes TFA.", "Models now use 7–20 %."], "fm2", "middle", 14)


# ---- What decides whether marine sulfur ends as SO2 or MSA? ---------------

SU = "plankton-sulfur-to-particles"

# Tropical MSA relative to the current mechanism (Jacob et al. 2026) for a
# given prompt fraction f, box-model runs with central parameters (paper
# section 3.6): f = 0 gives 9.0, 0.5 gives 4.6, 0.75 gives 2.3, 1 gives 0.07.
SU_ROWS = [
    ("none", "", 9.0, "9×"),
    ("half", "best guess", 4.6, "4.6×"),
    ("3 in 4", "upper limit", 2.3, "2.3×"),
    ("all", "ruled out", 0.07, "0.07×"),
]


def su_mol(F, kind, x, y, s=1.0):
    """Ball-and-stick pieces of the DMS chain, centred near (x, y).
    kind: dms, rad (CH3SO2), ch3, so2, adduct (CH3S(O)2OO), msa."""
    R = {"c": 8 * s, "o": 8.4 * s, "h": 5 * s, "s": 10.5 * s}
    atoms, bonds = [], []

    def at(el, dx, dy, z=2):
        atoms.append((el, x + dx * s, y + dy * s, R[el], z))
        return len(atoms) - 1

    def methyl(cx, cy, side=-1):
        c = at("c", cx, cy)
        for dx, dy, z in ((12 * side, -9, 3), (12 * side, 9, 3), (2 * side, -15, 1)):
            bonds.append((c, at("h", cx + dx, cy + dy, z)))
        return c

    dot = None
    if kind == "dms":
        sx = at("s", 0, -5)
        bonds.append((methyl(-19, 7), sx))
        bonds.append((methyl(19, 7, 1), sx))
    elif kind == "ch3":
        c = at("c", 0, 0)
        for dx, dy in ((0, -14), (12, 7), (-12, 7)):
            bonds.append((c, at("h", dx, dy, 3)))
        dot = (13, -11)
    elif kind == "so2":
        sx = at("s", 0, -4)
        bonds.append((sx, at("o", -15, 9, 3), 2))
        bonds.append((sx, at("o", 15, 9, 3), 2))
    else:
        c = methyl(-17, 0)
        sx = at("s", 6, 0)
        bonds.append((c, sx))
        bonds.append((sx, at("o", 0, -19, 3), 2))
        bonds.append((sx, at("o", 0, 19, 3), 2))
        if kind == "rad":
            dot = (20, -9)
        else:
            o1 = at("o", 26, 0, 3)
            bonds.append((sx, o1))
            if kind == "adduct":
                bonds.append((o1, at("o", 40, -11, 3)))
                dot = (52, -19)
            else:  # msa
                bonds.append((o1, at("h", 37, -7, 3)))
    F.molecule(atoms, bonds, w=3.2 * s)
    if dot:  # the unpaired electron
        F.add(f'<circle cx="{f2(x+dot[0]*s)}" cy="{f2(y+dot[1]*s)}" r="{f2(2.8*s)}" class="fmB"/>')


def _su_sea(F, x0, x1, y, h=26):
    n = 4
    w = (x1 - x0) / n
    d = f"M{f2(x0)} {f2(y)}" + "".join(f"q{f2(w/4)} -7 {f2(w/2)} 0t{f2(w/2)} 0" for _ in range(n))
    F.add(f'<path d="{d}V{f2(y+h)}H{f2(x0)}Z" class="fice"/>')
    for k in range(9):
        F.add(f'<circle cx="{f2(x0+10+k*(x1-x0-20)/8)}" cy="{f2(y+12+(k%3)*4)}" r="2" style="fill: var(--el-f)"/>')


def _su_legend(F, x, y, step=74):
    for k, (el, name) in enumerate((("c", "carbon"), ("h", "hydrogen"), ("o", "oxygen"), ("s", "sulfur"))):
        F.ball(x + k * step, y, 5.5, el)
        F.text(x + k * step + 10, y + 4, name, "fm", "start")


def _su_eq(F, x, y, vertical=False, L=26):
    if vertical:
        F.arrow(x - 5, y, x - 5, y + L, "fark", 7)
        F.arrow(x + 5, y + L, x + 5, y, "fark", 7)
    else:
        F.arrow(x, y - 5, x + L, y - 5, "fark", 7)
        F.arrow(x + L, y + 5, x, y + 5, "fark", 7)


def _su_scale(F, x0, x1, lo=0.04, hi=15):
    a, b = math.log10(lo), math.log10(hi)
    return lambda v: x0 + (math.log10(v) - a) / (b - a) * (x1 - x0)


SU_LABEL = ("Drawing of what happens to the sulfur that plankton give off. Dimethyl sulfide rises from the sea and "
            "the air turns it, in several steps, into a hot CH3SO2 radical with three times the energy it needs to "
            "break. A hot radical can fall apart at once into a methyl radical and sulfur dioxide gas. Or it cools "
            "down, holds on to an oxygen molecule, and goes on to methanesulfonic acid, MSA, which forms particles; "
            "a cooled radical also falls apart slowly, in about a minute in warm air and hours in cold air. Below, "
            "tropical MSA in a model compared with today's models, depending on the share of hot radicals that "
            "fall apart at once: none, 9 times; half, the best guess, 4.6 times; three in four, the upper limit "
            "from experiments, 2.3 times; all, ruled out by experiments, 0.07 times.")


@fig(SU, 1)
def _(F):
    F.label = SU_LABEL
    panel(F, 16, 16, 608, 326, "FROM PLANKTON TO PARTICLES")
    # sea and DMS
    _su_sea(F, 30, 176, 294)
    F.text(103, 334, "sea, plankton", "fm2")
    F.arrow(103, 290, 103, 236, "far", 8)
    su_mol(F, "dms", 103, 150)
    F.text(103, 190, "DMS", "ftb")
    F.text(103, 206, "from plankton", "fm2")
    F.arrow(140, 150, 194, 150, "far", 9)
    F.text(167, 138, "OH, O" + sub("", "2"), "fm2")
    F.text(167, 168, "steps", "fm2")
    # hot radical
    F.glow(246, 150, 46, warm=True)
    su_mol(F, "rad", 244, 150)
    F.text(246, 214, "hot CH" + sub("", "3", "SO") + sub("", "2"), "ftw")
    F.lines(246, 230, ["3× the energy", "it needs to break"], "fm2", "middle", 14)
    # falls apart at once
    F.arrow(282, 120, 354, 82, "farw", 9, ctrl=(300, 84))
    F.text(296, 64, "falls apart at once", "ftw", "end")
    su_mol(F, "ch3", 390, 82)
    F.text(420, 88, "+", "fplus")
    su_mol(F, "so2", 454, 84)
    F.text(492, 80, "SO" + sub("", "2") + " gas", "ftb", "start")
    F.text(492, 96, "no MSA", "fm2", "start")
    # cools down
    F.arrow(282, 182, 330, 236, "fark", 9, ctrl=(294, 230))
    F.text(300, 200, "cools", "ftk", "start")
    F.text(300, 216, "down", "ftk", "start")
    su_mol(F, "rad", 362, 244)
    F.text(364, 288, "cooled", "ft")
    # slow leak back to SO2
    F.arrow(372, 214, 442, 114, "farwd", 8, ctrl=(392, 150))
    F.text(414, 162, "slowly: about 1 min", "fm2", "start")
    F.text(414, 176, "in warm air, hours in cold", "fm2", "start")
    # O2 adduct and MSA
    _su_eq(F, 394, 244)
    F.text(407, 228, "+ O" + sub("", "2"), "ftk")
    su_mol(F, "adduct", 448, 244, 0.86)
    F.text(462, 288, "held by O" + sub("", "2"), "ft")
    F.arrow(500, 244, 522, 244, "fark", 8)
    _tf_drop(F, 568, 246, 78, 64)
    su_mol(F, "msa", 558, 252, 0.6)
    F.text(568, 306, "MSA", "ftk")
    F.text(568, 322, "particles", "fm2")
    _su_legend(F, 214, 322)
    # what it does to MSA
    panel(F, 16, 356, 608, 196, "TROPICAL MSA, COMPARED WITH TODAY'S MODELS")
    X = _su_scale(F, 268, 556)
    F.text(36, 402, "SHARE OF HOT RADICALS THAT FALL APART AT ONCE", "fm", "start")
    for v in (0.1, 1, 10):
        F.add(f'<line x1="{f2(X(v))}" y1="414" x2="{f2(X(v))}" y2="506" class="{"fref" if v == 1 else "fgrid"}"/>')
    for k, (share, note, v, txt) in enumerate(SU_ROWS):
        y = 428 + k * 24
        cls = "farw" if v < 1 else "fark"
        F.text(36, y + 4, share, "ftb", "start")
        if note:
            F.text(96, y + 4, note, "fm2", "start")
        F.add(f'<line x1="{f2(X(1))}" y1="{y}" x2="{f2(X(v))}" y2="{y}" class="{cls}"/>')
        F.add(f'<circle cx="{f2(X(v))}" cy="{y}" r="6" class="{"fmB" if v < 1 else "fbark"}"/>')
        F.text(X(v) + (12 if v > 1 else -12), y + 4, txt, "ftw" if v < 1 else "ftk", "start" if v > 1 else "end")
    F.add(f'<line x1="{f2(X(0.04))}" y1="506" x2="{f2(X(15))}" y2="506" class="faxis"/>')
    for v, t in ((0.1, "0.1×"), (1, "1× = today"), (10, "10×")):
        F.text(X(v), 522, t, "fm2")
    F.text(320, 542, "From none to all, tropical MSA changes 120-fold.", "fm2")


@mcustom(SU, 1, 832)
def _(F):
    panel(F, 6, 8, 348, 582, "FROM PLANKTON TO PARTICLES")
    _su_sea(F, 20, 150, 110, 22)
    su_mol(F, "dms", 85, 74)
    F.text(172, 70, "DMS", "ftb", "start")
    F.text(172, 86, "from plankton", "fm2", "start")
    F.text(172, 124, "sea", "fm2", "start")
    F.arrow(85, 140, 85, 168, "far", 8)
    F.text(100, 158, "OH, O" + sub("", "2") + ", steps", "fm2", "start")
    F.glow(85, 210, 42, warm=True)
    su_mol(F, "rad", 83, 210)
    F.text(150, 204, "hot CH" + sub("", "3", "SO") + sub("", "2"), "ftw", "start")
    F.text(150, 220, "3× the energy it", "fm2", "start")
    F.text(150, 234, "needs to break", "fm2", "start")
    # falls apart at once (left)
    F.arrow(66, 244, 56, 292, "farw", 9)
    su_mol(F, "ch3", 40, 322, 0.9)
    F.text(66, 327, "+", "fplus")
    su_mol(F, "so2", 96, 324, 0.9)
    F.text(70, 362, "falls apart at once", "ftw")
    F.text(70, 378, "SO" + sub("", "2") + " gas, no MSA", "fm2")
    # cools down (right)
    F.arrow(110, 246, 250, 296, "fark", 9, ctrl=(230, 250))
    F.text(214, 262, "cools down", "ftk", "start")
    su_mol(F, "rad", 262, 324)
    F.arrow(230, 330, 130, 330, "farwd", 8)
    F.text(180, 320, "slowly", "fm2")
    F.text(180, 348, "1 min warm,", "fm2")
    F.text(180, 362, "hours cold", "fm2")
    _su_eq(F, 262, 356, vertical=True)
    F.text(276, 374, "+ O" + sub("", "2"), "ftk", "start")
    su_mol(F, "adduct", 250, 418, 0.86)
    F.text(262, 460, "held by O" + sub("", "2"), "ft")
    F.arrow(262, 468, 262, 492, "fark", 8)
    _tf_drop(F, 262, 532, 74, 60)
    su_mol(F, "msa", 252, 538, 0.56)
    F.text(214, 528, "MSA", "ftk", "end")
    F.text(214, 544, "particles", "fm2", "end")
    for k, (el, name) in enumerate((("c", "carbon"), ("h", "hydrogen"), ("o", "oxygen"), ("s", "sulfur"))):
        F.ball(30, 460 + k * 18, 5.5, el)
        F.text(40, 464 + k * 18, name, "fm", "start")
    # what it does to MSA
    panel(F, 6, 602, 348, 222, "TROPICAL MSA VS TODAY'S MODELS")
    X = _su_scale(F, 112, 296)
    F.text(22, 652, "SHARE FALLING APART AT ONCE", "fm", "start")
    for v in (0.1, 1, 10):
        F.add(f'<line x1="{f2(X(v))}" y1="664" x2="{f2(X(v))}" y2="770" class="{"fref" if v == 1 else "fgrid"}"/>')
    for k, (share, note, v, txt) in enumerate(SU_ROWS):
        y = 680 + k * 24
        F.text(22, y + 4, share, "ftb", "start")
        cls = "farw" if v < 1 else "fark"
        F.add(f'<line x1="{f2(X(1))}" y1="{y}" x2="{f2(X(v))}" y2="{y}" class="{cls}"/>')
        F.add(f'<circle cx="{f2(X(v))}" cy="{y}" r="5.5" class="{"fmB" if v < 1 else "fbark"}"/>')
        F.text(X(v) + (10 if v > 1 else -10), y + 4, txt, "ftw" if v < 1 else "ftk", "start" if v > 1 else "end")
    F.add(f'<line x1="{f2(X(0.04))}" y1="770" x2="{f2(X(15))}" y2="770" class="faxis"/>')
    for v, t in ((0.1, "0.1×"), (1, "1×"), (10, "10×")):
        F.text(X(v), 786, t, "fm2")
    F.text(M / 2, 810, "Best guess: half. At most 3 in 4.", "fm2")


# --------------------------------------------------------------------------
# Writing the figures into the pages
# --------------------------------------------------------------------------

SIZES = {
    ("plankton-sulfur-to-particles", 1): (640, 568),
    ("refrigerant-to-tfa", 1): (640, 476),
    ("ai-agent-runs-a-catalysis-study", 1): (640, 404),
    ("functional-or-density-error", 1): (640, 240),
    ("functional-or-density-error", 2): (640, 300),
    ("lightwave-stm-adsorbate", 1): (640, 340),
    ("lightwave-stm-adsorbate", 2): (640, 296),
    ("can-parking-spots-help-catalysts", 1): (640, 300),
    ("can-parking-spots-help-catalysts", 2): (640, 320),
    ("carbodicarbene-coatings-on-gold", 1): (640, 318),
    ("carbodicarbene-coatings-on-gold", 2): (640, 336),
    ("fluorine-count-on-gold-coatings", 1): (640, 300),
    ("fluorine-count-on-gold-coatings", 2): (640, 310),
    ("forever-chemical-fragment-on-ice", 1): (640, 310),
    ("forever-chemical-fragment-on-ice", 2): (640, 320),
    ("graphite-support-co2-catalyst", 1): (640, 310),
    ("graphite-support-co2-catalyst", 2): (640, 316),
    ("how-tightly-molecules-stick", 1): (640, 314),
    ("how-tightly-molecules-stick", 2): (640, 310),
    ("light-driven-crowded-ethers", 1): (640, 304),
    ("light-driven-crowded-ethers", 2): (640, 310),
    ("missing-oxygen-atoms-reshape-clusters", 1): (640, 318),
    ("missing-oxygen-atoms-reshape-clusters", 2): (640, 320),
    ("perrhenate-acid-deoxydehydration", 1): (640, 296),
    ("perrhenate-acid-deoxydehydration", 2): (640, 316),
    ("programmed-switching-uniform-polymers", 1): (640, 314),
    ("programmed-switching-uniform-polymers", 2): (640, 310),
    ("quinoxaline-drug-scaffolds", 1): (640, 306),
    ("quinoxaline-drug-scaffolds", 2): (640, 306),
    ("spin-aware-reaction-discovery", 1): (640, 306),
    ("spin-aware-reaction-discovery", 2): (640, 306),
    ("water-and-metathesis-catalysts", 1): (640, 298),
    ("water-and-metathesis-catalysts", 2): (640, 300),
    ("water-on-ten-atom-ruthenium", 1): (640, 316),
    ("water-on-ten-atom-ruthenium", 2): (640, 326),
}

FIG_RE = re.compile(r'<figure class="(?:dir-fig|ex-fig)">\s*<svg.*?</svg>\s*(?:<svg.*?</svg>\s*)?<figcaption>(?:<span class="ex-fig__n">.*?</span>)?(.*?)</figcaption>\s*</figure>', re.S)


def mobile_svg(key, pid, label):
    F = Fig(pid, M, 0, label)
    F.mobile, F.cls = True, "fig-m"
    if key in CUSTOM:
        fn, h = CUSTOM[key]
        F.h = h
        fn(F)
    else:
        w, h = SIZES[key]
        F.w, F.h = w, h
        FIGS[key](F)
        F.label = label
        body = "".join(F.body)
        F.body = []
        stack(F, body, MOBILE[key](F))
    F.label = label
    return F.svg()


# pages with other than two figures
NFIGS = {AG: 1, TF: 1, SU: 1}


def build():
    counter = 0
    for page in sorted({p for p, _ in FIGS}):
        path = EXPLAINED / f"{page}.html"
        if not path.exists():
            print(f"skipped {page}.html (page not written yet)")
            continue
        html = path.read_text()
        n = 0

        def repl(m):
            nonlocal n, counter
            n += 1
            counter += 1
            w, h = SIZES[(page, n)]
            F = Fig(f"x{counter}", w, h, "")
            FIGS[(page, n)](F)
            cap = m.group(1).strip()
            return (f'<figure class="ex-fig">\n{F.svg()}\n{mobile_svg((page, n), f"x{counter}m", F.label)}\n'
                    f'<figcaption><span class="ex-fig__n">Fig. {n}</span>{cap}</figcaption>\n</figure>')

        new = FIG_RE.sub(repl, html)
        if n != NFIGS.get(page, 2):
            raise SystemExit(f"{page}: expected {NFIGS.get(page, 2)} figures, found {n}")
        path.write_text(new)
        print(f"wrote {page}.html")


if __name__ == "__main__":
    build()
