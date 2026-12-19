"""Geometry, paths, arrowheads and label markup shared by all diagrams.

Nothing in here knows about colour or style: a diagram describes *what* is
drawn (a curve, an arrow, a node, a label with a role) and a style object
(see styles.py) decides *how* it is drawn.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Small vector helpers
# --------------------------------------------------------------------------

def add(a, b): return (a[0] + b[0], a[1] + b[1])
def sub(a, b): return (a[0] - b[0], a[1] - b[1])
def mul(a, k): return (a[0] * k, a[1] * k)
def dist(a, b): return math.hypot(a[0] - b[0], a[1] - b[1])
def norm(a):
    l = math.hypot(*a) or 1.0
    return (a[0] / l, a[1] / l)
def perp(a): return (-a[1], a[0])
def lerp(a, b, t): return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def f(x: float) -> str:
    """Compact number formatting for SVG output."""
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------

@dataclass
class Path:
    """A polyline, optionally rendered as a smooth Catmull-Rom spline.

    Keeping everything as points makes trimming (for arrowheads), measuring
    and sampling trivial; smoothing happens only at output time.
    """
    pts: list
    smooth: bool = False
    closed: bool = False

    # -- construction ------------------------------------------------------
    @staticmethod
    def line(*pts):
        return Path(list(pts), smooth=False)

    @staticmethod
    def arc(cx, cy, r, a0, a1, step_deg=4.0):
        """Circular arc, angles in degrees (0 = +x, 90 = +y i.e. down)."""
        n = max(2, int(abs(a1 - a0) / step_deg) + 1)
        pts = [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
                cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1))))
               for i in range(n)]
        return Path(pts, smooth=True)

    @staticmethod
    def quad(p0, c, p1, n=24):
        pts = []
        for i in range(n + 1):
            t = i / n
            pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]))
        return Path(pts, smooth=True)

    @staticmethod
    def cubic(p0, c0, c1, p1, n=28):
        pts = []
        for i in range(n + 1):
            t = i / n
            u = 1 - t
            pts.append((u**3 * p0[0] + 3 * u * u * t * c0[0] + 3 * u * t * t * c1[0] + t**3 * p1[0],
                        u**3 * p0[1] + 3 * u * u * t * c0[1] + 3 * u * t * t * c1[1] + t**3 * p1[1]))
        return Path(pts, smooth=True)

    @staticmethod
    def func(fn, x0, x1, n=80):
        return Path([(x0 + (x1 - x0) * i / n, fn(x0 + (x1 - x0) * i / n)) for i in range(n + 1)],
                    smooth=True)

    @staticmethod
    def rounded(pts, r=10.0):
        """Orthogonal/poly line with rounded corners (for flow arrows)."""
        out = [pts[0]]
        for i in range(1, len(pts) - 1):
            p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
            d0, d1 = norm(sub(p0, p1)), norm(sub(p2, p1))
            rr = min(r, dist(p0, p1) / 2, dist(p1, p2) / 2)
            a, b = add(p1, mul(d0, rr)), add(p1, mul(d1, rr))
            seg = Path.quad(a, p1, b, n=10).pts
            out.extend(seg)
        out.append(pts[-1])
        return Path(out, smooth=False)

    # -- measuring ---------------------------------------------------------
    def lengths(self):
        acc = [0.0]
        for a, b in zip(self.pts, self.pts[1:]):
            acc.append(acc[-1] + dist(a, b))
        return acc

    def length(self):
        return self.lengths()[-1]

    def at(self, s):
        """Point at arc length s (negative counts from the end)."""
        L = self.lengths()
        if s < 0:
            s = L[-1] + s
        s = max(0.0, min(L[-1], s))
        for i in range(1, len(L)):
            if L[i] >= s:
                seg = L[i] - L[i - 1] or 1.0
                return lerp(self.pts[i - 1], self.pts[i], (s - L[i - 1]) / seg)
        return self.pts[-1]

    def tangent(self, s, h=2.0):
        return norm(sub(self.at(s + h), self.at(s - h)))

    def trim(self, start=0.0, end=0.0):
        """Remove `start` px from the beginning and `end` px from the end."""
        L = self.lengths()
        total = L[-1]
        s0, s1 = start, total - end
        if s1 <= s0:
            return Path([self.at(s0), self.at(s0)], self.smooth)
        pts = [self.at(s0)]
        for p, l in zip(self.pts, L):
            if s0 < l < s1:
                pts.append(p)
        pts.append(self.at(s1))
        return Path(pts, self.smooth, False)

    def reversed(self):
        return Path(list(reversed(self.pts)), self.smooth, self.closed)

    def bbox(self):
        xs = [p[0] for p in self.pts]; ys = [p[1] for p in self.pts]
        return min(xs), min(ys), max(xs), max(ys)

    # -- output ------------------------------------------------------------
    def d(self):
        pts = self.pts
        if len(pts) < 2:
            return ""
        if not self.smooth or len(pts) < 3:
            s = f"M{f(pts[0][0])} {f(pts[0][1])}" + "".join(
                f"L{f(x)} {f(y)}" for x, y in pts[1:])
            return s + ("Z" if self.closed else "")
        # Thin the sample (keeps files small) then centripetal Catmull-Rom.
        thin = [pts[0]]
        for p in pts[1:-1]:
            if dist(p, thin[-1]) >= 5.0:
                thin.append(p)
        if dist(pts[-1], thin[-1]) < 2.0 and len(thin) > 1:
            thin[-1] = pts[-1]
        else:
            thin.append(pts[-1])
        P = thin
        if self.closed:
            ext = [P[-2]] + P + [P[1]]
        else:
            ext = [sub(mul(P[0], 2), P[1])] + P + [sub(mul(P[-1], 2), P[-2])]
        out = [f"M{f(P[0][0])} {f(P[0][1])}"]
        for i in range(1, len(ext) - 2):
            p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
            c1 = add(p1, mul(sub(p2, p0), 1 / 6))
            c2 = sub(p2, mul(sub(p3, p1), 1 / 6))
            out.append(f"C{f(c1[0])} {f(c1[1])} {f(c2[0])} {f(c2[1])} {f(p2[0])} {f(p2[1])}")
        return "".join(out) + ("Z" if self.closed else "")


def poly_d(pts, closed=True):
    return Path(list(pts), smooth=False, closed=closed).d()


def rrect_d(x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    return (f"M{f(x + r)} {f(y)}H{f(x + w - r)}A{f(r)} {f(r)} 0 0 1 {f(x + w)} {f(y + r)}"
            f"V{f(y + h - r)}A{f(r)} {f(r)} 0 0 1 {f(x + w - r)} {f(y + h)}"
            f"H{f(x + r)}A{f(r)} {f(r)} 0 0 1 {f(x)} {f(y + h - r)}"
            f"V{f(y + r)}A{f(r)} {f(r)} 0 0 1 {f(x + r)} {f(y)}Z")


# --------------------------------------------------------------------------
# Arrowheads
# --------------------------------------------------------------------------

@dataclass
class HeadShape:
    length: float = 9.0     # tip to back corners
    half_width: float = 4.2 # half the width at the back
    notch: float = 2.4      # how far the back centre is pulled in (0 = triangle)
    inset: float = 0.65     # how far (in units of length) the shaft is trimmed


def head_polygon(tip, direction, hs: HeadShape):
    d = norm(direction); n = perp(d)
    back = sub(tip, mul(d, hs.length))
    p1 = add(back, mul(n, hs.half_width))
    p2 = add(tip, mul(d, -(hs.length - hs.notch)))
    p3 = sub(back, mul(n, hs.half_width))
    return [tip, p1, p2, p3]


def arrow_parts(path: Path, hs: HeadShape, start=False, end=True, gap0=0.0, gap1=0.0):
    """Return (shaft path, [head polygons]) for an arrow along `path`.

    gap0/gap1 shorten the arrow away from its anchors (e.g. node rims).
    The head direction follows the chord over the head length, which reads
    better than the instantaneous tangent on curved arrows.
    """
    p = path.trim(gap0, gap1)
    heads = []
    t0 = t1 = 0.0
    if end:
        tip = p.pts[-1]
        back = p.at(-hs.length)
        heads.append(head_polygon(tip, sub(tip, back), hs))
        t1 = hs.length * hs.inset
    if start:
        tip = p.pts[0]
        back = p.at(hs.length)
        heads.append(head_polygon(tip, sub(tip, back), hs))
        t0 = hs.length * hs.inset
    return p.trim(t0, t1), heads


# --------------------------------------------------------------------------
# Label markup
#   _{..} subscript   ^{..} superscript   *..* italic (a variable)
# --------------------------------------------------------------------------

@dataclass
class Run:
    text: str
    italic: bool = False
    shift: str = ""   # "", "sub", "sup"


_TOKEN = re.compile(r"(_\{[^}]*\}|\^\{[^}]*\}|\*[^*]+\*)")


def parse_markup(s: str) -> list[Run]:
    runs: list[Run] = []
    for tok in _TOKEN.split(s):
        if not tok:
            continue
        if tok.startswith("_{"):
            inner = tok[2:-1]
            for r in parse_markup(inner):
                runs.append(Run(r.text, r.italic, "sub"))
        elif tok.startswith("^{"):
            inner = tok[2:-1]
            for r in parse_markup(inner):
                runs.append(Run(r.text, r.italic, "sup"))
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            runs.append(Run(tok[1:-1], True))
        else:
            runs.append(Run(tok))
    return runs


def plain(s: str) -> str:
    return "".join(r.text for r in parse_markup(s))


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass
class LabelSpec:
    x: float
    y: float
    text: str
    role: str = "body"
    anchor: str = "middle"   # start | middle | end
    halo: bool = False
    lines: list = field(default_factory=list)
