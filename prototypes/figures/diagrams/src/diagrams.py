"""Diagram geometry.  One function per diagram; style-free.

Each function takes a Pen (see styles.py) and draws into it.  Pens carry
the canvas size; `pen.narrow` selects the phone layout.  All coordinates are
in viewBox units (1 unit = 1 CSS px at 480 px display width for the wide
layout, 360 px for the narrow one).
"""
from __future__ import annotations

import math
import random

from core import Path, HeadShape, add, sub, mul, norm, perp, dist, lerp

WIDE = (480, 300)
NARROW = (360, 340)


class Plot:
    """Maps data coordinates (x in [x0, x1], y in [y0, y1]) to the canvas."""

    def __init__(self, left, top, right, bottom, x0=0.0, x1=1.0, y0=0.0, y1=1.0):
        self.l, self.t, self.r, self.b = left, top, right, bottom
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1

    def X(self, x):
        return self.l + (x - self.x0) / (self.x1 - self.x0) * (self.r - self.l)

    def Y(self, y):
        return self.b - (y - self.y0) / (self.y1 - self.y0) * (self.b - self.t)

    def P(self, x, y):
        return (self.X(x), self.Y(y))

    def curve(self, fn, xa, xb, n=120, ymax=None, ymin=None):
        pts = []
        for i in range(n + 1):
            x = xa + (xb - xa) * i / n
            y = fn(x)
            if ymax is not None and y > ymax:
                continue
            pts.append(self.P(x, y))
        return Path(pts, smooth=True)


def axes(pen, plot: Plot, ylabel, xlabel, ylabel_dx=0, xarrow=True):
    """Minimal L-shaped axes with arrowheads and two labels."""
    small = HeadShape(length=7, half_width=3.4, notch=1.6, inset=0.6)
    pen.arrow(Path.line((plot.l, plot.b), (plot.l, plot.t - 8)), "axis", head=small, layer="grid")
    if xarrow:
        pen.arrow(Path.line((plot.l, plot.b), (plot.r + 8, plot.b)), "axis", head=small, layer="grid")
    pen.label(plot.l + 10 + ylabel_dx, plot.t + 3, ylabel, "var", anchor="start")
    pen.label((plot.l + plot.r) / 2, plot.b + 19, xlabel, "axis")


def profile_fn(points):
    """Smooth reaction profile through stationary points (zero slope at each)."""
    pts = sorted(points)

    def fn(x):
        if x <= pts[0][0]:
            return pts[0][1]
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            if xa <= x <= xb:
                t = (x - xa) / (xb - xa)
                s = (1 - math.cos(math.pi * t)) / 2
                return ya + (yb - ya) * s
        return pts[-1][1]
    return fn


# ==========================================================================
# 1  Catalytic cycle
# ==========================================================================

def cycle(pen):
    W, H = pen.W, pen.H
    nar = pen.narrow
    cx, cy = (W * 0.5, H * 0.54) if nar else (230, 158)
    R = 92 if nar else 100
    r = 20
    n = 5
    angs = [-90 + 72 * i for i in range(n)]            # clockwise from the top
    gap = math.degrees((r + 7) / R)

    def P(a, rad=R):
        return (cx + rad * math.cos(math.radians(a)), cy + rad * math.sin(math.radians(a)))

    tls = 1                                             # arc 2 -> 3 is turnover-limiting
    pen.area(_annulus(cx, cy, R + 15, R - 15), "ring", layer="bg")
    for i in range(n):
        a0, a1 = angs[i] + gap, angs[(i + 1) % n] - gap + (360 if i == n - 1 else 0)
        arc = Path.arc(cx, cy, R, a0, a1, step_deg=2)
        pen.arrow(arc, "warm" if i == tls else "cycle")

    for i, a in enumerate(angs):
        x, y = P(a)
        role = "accent" if i == 0 else "plain"
        pen.node(x, y, r, role, text=str(i + 1))

    # resting state label above node 1
    x1, y1 = P(angs[0])
    pen.label(x1, y1 - r - 11, "resting state", "accent")

    # turnover-limiting step label beside the highlighted arc
    am = (angs[tls] + angs[tls + 1]) / 2
    lx, ly = P(am, R + 24)
    if nar:
        pen.label(lx - 2, ly - 6, "turnover-\nlimiting", "warm", anchor="start")
    else:
        pen.label(lx, ly - 6, "turnover-limiting\nstep", "warm", anchor="start")

    # substrate in (arc 1 -> 2), product out (arc 4 -> 5)
    a_in = (angs[0] + angs[1]) / 2 + 10
    a_out = (angs[3] + angs[4]) / 2
    _flow_arrow(pen, cx, cy, R, a_in, inward=True, label="substrate", nar=nar)
    _flow_arrow(pen, cx, cy, R, a_out, inward=False, label="product", nar=nar)


def _annulus(cx, cy, ro, ri):
    def circ(rad, sweep):
        return (f"M{cx + rad:.2f} {cy:.2f}A{rad:.2f} {rad:.2f} 0 1 {sweep} {cx - rad:.2f} {cy:.2f}"
                f"A{rad:.2f} {rad:.2f} 0 1 {sweep} {cx + rad:.2f} {cy:.2f}Z")
    return circ(ro, 1) + circ(ri, 0)


def _flow_arrow(pen, cx, cy, R, a, inward, label, nar):
    """Curved in/out arrow meeting the cycle at angle a (degrees)."""
    def P(ang, rad):
        return (cx + rad * math.cos(math.radians(ang)), cy + rad * math.sin(math.radians(ang)))
    lag = -10 if inward else 10
    out_r = R + (46 if nar else 52)
    far = P(a + lag, out_r)
    near = P(a, R + 21)
    ctrl = P(a + lag * 0.2, R + 38)
    path = Path.quad(far, ctrl, near) if inward else Path.quad(near, ctrl, far)
    pen.arrow(path, "ink")
    c, s_ = math.cos(math.radians(a + lag)), math.sin(math.radians(a + lag))
    fx, fy = far
    if nar and c < -0.55:
        pen.label(fx + 4, fy - 10, label, "body")
    elif abs(c) > 0.55:
        anchor = "start" if c > 0 else "end"
        pen.label(fx + (7 if c > 0 else -7), fy + 4.5, label, "body", anchor=anchor)
    else:
        pen.label(fx, fy + (-9 if s_ < 0 else 19), label, "body")


# ==========================================================================
# 2  Reaction network
# ==========================================================================

def _poisson(rng, w, h, rmin, k=30, mask=None):
    pts = []
    tries = 0
    while tries < 4000:
        tries += 1
        p = (rng.uniform(0, w), rng.uniform(0, h))
        if mask and not mask(p):
            continue
        if all(dist(p, q) >= rmin for q in pts):
            pts.append(p)
    return pts


def network(pen):
    import heapq
    W, H = pen.W, pen.H
    nar = pen.narrow
    rng = random.Random(11 if not nar else 5)
    mx, my = (26, 34) if not nar else (22, 40)
    seed = (mx + 14, H / 2 + (4 if not nar else 0))
    prod = (W - mx - 14, H / 2 - (6 if not nar else 0))
    cxm, cym = W / 2, H / 2
    ax, ay = (W - 2 * mx) / 2, (H - 2 * my) / 2

    def mask(p):
        x, y = p[0] + mx, p[1] + my
        e = ((x - cxm) / ax) ** 2 + ((y - cym) / ay) ** 2
        return e < 1.0 and dist((x, y), seed) > 38 and dist((x, y), prod) > 38
    raw = _poisson(rng, W - 2 * mx, H - 2 * my, 31 if not nar else 30, mask=mask)
    nodes = [seed, prod] + [(x + mx, y + my) for x, y in raw]

    # Delaunay-like edges: connect near neighbours (k nearest within a radius)
    edges = set()
    for i, p in enumerate(nodes):
        ds = sorted((dist(p, q), j) for j, q in enumerate(nodes) if j != i)
        kk = 4 if i > 1 else 4
        for d, j in ds[:kk]:
            if d < (62 if i > 1 else 70):
                edges.add(tuple(sorted((i, j))))
    # thin out crossing-heavy clutter: drop a random fifth of edges
    edges = [e for e in edges if rng.random() > 0.18 or 0 in e or 1 in e]

    # route: Dijkstra with random energetic weights for a natural meander
    wts = {e: dist(nodes[e[0]], nodes[e[1]]) * rng.uniform(0.7, 1.6) for e in edges}
    adj = {i: [] for i in range(len(nodes))}
    for (a, b), w in wts.items():
        adj[a].append((b, w)); adj[b].append((a, w))
    best = {0: 0.0}; prev = {}
    q = [(0.0, 0)]
    while q:
        d, u = heapq.heappop(q)
        if u == 1:
            break
        if d > best.get(u, 1e9):
            continue
        for v, w in adj[u]:
            nd = d + w
            if nd < best.get(v, 1e9):
                best[v] = nd; prev[v] = u
                heapq.heappush(q, (nd, v))
    route = [1]
    while route[-1] != 0:
        route.append(prev[route[-1]])
    route.reverse()
    route_edges = {tuple(sorted(e)) for e in zip(route, route[1:])}

    for a, b in edges:
        if (a, b) in route_edges:
            continue
        pen.curve(Path.line(nodes[a], nodes[b]), "edge", layer="grid")
    rp = Path([nodes[i] for i in route], smooth=False)
    pen.curve(rp, "route-halo", layer="area")
    pen.curve(rp, "route", layer="line")

    rset = set(route)
    for i, p in enumerate(nodes):
        if i < 2:
            continue
        if i in rset:
            pen.node(p[0], p[1], 6.2, "route")
        else:
            pen.node(p[0], p[1], rng.uniform(3.4, 5.4), "small")
    pen.node(seed[0], seed[1], 12, "ink")
    pen.node(prod[0], prod[1], 12, "accent")
    pen.label(seed[0], seed[1] - 21, "seed", "body")
    pen.label(prod[0], prod[1] - 21, "product", "accent")


# ==========================================================================
# 3  Agent loop
# ==========================================================================

AGENT_STEPS = [
    ("bubble", "Agent", "proposes the\nnext move"),
    ("hex", "Tools", "DFT, TS search,\nkinetics"),
    ("check", "Verification", "normal modes,\nIRC"),
]


def agent_loop(pen):
    W, H = pen.W, pen.H
    if pen.narrow:
        return _agent_loop_narrow(pen)
    cw, ch, gapx = 136, 148, 22
    x0 = (W - (3 * cw + 2 * gapx)) / 2
    y0 = 38
    boxes = []
    for i, (icon, title, desc) in enumerate(AGENT_STEPS):
        x = x0 + i * (cw + gapx)
        role = "accent" if i == 2 else "plain"
        pen.card(x, y0, cw, ch, role)
        boxes.append((x, y0, cw, ch))
        pad = 17
        pen.badge(x + pad + 15, y0 + pad + 15, 16, icon, "accent" if i == 2 else "ink")
        pen.label(x + pad, y0 + 88, title, "big", anchor="start")
        pen.label(x + pad, y0 + 110, desc, "desc", anchor="start", lh=16.5)
    for i in range(2):
        x, y, w, h = boxes[i]
        pen.arrow(Path.line((x + w + 3, y + h / 2), (x + w + gapx - 3, y + h / 2)), "ink",
                  head=HeadShape(length=8, half_width=4.0, notch=1.8, inset=0.6))
    xb = boxes[2][0] + cw / 2
    xa = boxes[0][0] + cw / 2
    yl = y0 + ch + 54
    txt = "fails a check: revise"
    hw = pen.text_width(txt, "accent") / 2 + 9
    pen.curve(Path.rounded([(xb, y0 + ch + 5), (xb, yl), (W / 2 + hw, yl)], r=18), "loop", layer="arrow")
    pen.arrow(Path.rounded([(W / 2 - hw, yl), (xa, yl), (xa, y0 + ch + 5)], r=18), "accent")
    pen.label(W / 2, yl + 4.5, txt, "accent")


def _agent_loop_narrow(pen):
    W, H = pen.W, pen.H
    cw, ch, gapy = 238, 76, 26
    x0, y0 = 22, 22
    boxes = []
    for i, (icon, title, desc) in enumerate(AGENT_STEPS):
        y = y0 + i * (ch + gapy)
        role = "accent" if i == 2 else "plain"
        pen.card(x0, y, cw, ch, role)
        boxes.append((x0, y, cw, ch))
        pen.badge(x0 + 32, y + ch / 2, 15, icon, "accent" if i == 2 else "ink")
        pen.label(x0 + 60, y + 33, title, "big", anchor="start")
        pen.label(x0 + 60, y + 53, desc.replace("\n", " "), "desc", anchor="start")
    for i in range(2):
        x, y, w, h = boxes[i]
        pen.arrow(Path.line((x + w / 2, y + h + 4), (x + w / 2, y + h + gapy - 4)), "ink")
    xr = x0 + cw + 38
    yb = boxes[2][1] + ch / 2
    ya = boxes[0][1] + ch / 2
    loop = Path.rounded([(x0 + cw + 5, yb), (xr, yb), (xr, ya), (x0 + cw + 5, ya)], r=16)
    pen.arrow(loop, "accent")
    pen.label(xr + 10, (ya + yb) / 2 - 8, "fails a\ncheck:\nrevise", "accent", anchor="start")


# ==========================================================================
# 4  Free-energy profile, energetic span
# ==========================================================================

PROFILE = [(0.00, 0.0), (0.13, 7.0), (0.265, -11.0), (0.40, -1.0), (0.525, -5.0),
           (0.675, 12.0), (0.83, -7.5)]
TDI, TDTS = 2, 5


def energy_profile(pen):
    W, H = pen.W, pen.H
    nar = pen.narrow
    if nar:
        plot = Plot(30, 42, W - 18, H - 46, -0.02, 1.0, -17, 17)
    else:
        plot = Plot(42, 38, W - 22, H - 44, -0.02, 1.0, -17, 17)
    fn = profile_fn(PROFILE)
    x_end = PROFILE[-1][0] + 0.035
    path = plot.curve(fn, 0.0, x_end, n=240)
    pen.area_under(path, plot.b, "under")
    axes(pen, plot, "*G*", "reaction coordinate")
    pen.curve(path, "main")

    xi, gi = PROFILE[TDI]
    xt, gt = PROFILE[TDTS]
    pi_, pt = plot.P(xi, gi), plot.P(xt, gt)
    xs = plot.X(x_end) + (20 if not nar else 15)          # span arrow in the right margin
    pen.rule(pi_[0] + 9, pi_[1], xs + 7, pi_[1], "guide")
    pen.rule(pt[0] + 9, pt[1], xs + 7, pt[1], "guide")
    pen.arrow(Path.line((xs, pi_[1] - 2), (xs, pt[1] + 2)), "accent", start=True, end=True,
              head=HeadShape(length=8, half_width=4.0, notch=2.0, inset=0.6))
    ym = (pi_[1] + pt[1]) / 2
    pen.label(xs - 8, ym + 5, "δ*E*", "big", anchor="end")
    pen.label(xs - 8, ym + 22, "span", "note", anchor="end")

    pen.dot(*pi_, "accent-ring", r=5.5)
    pen.dot(*pt, "warm-ring", r=5.5)
    pen.label(pi_[0], pi_[1] + 23, "TDI", "accent")
    pen.label(pt[0], pt[1] - 14, "TDTS", "warm")


# ==========================================================================
# 5  Spin crossing (MECP)
# ==========================================================================

def _spin_curves():
    def s(x):   # low spin (singlet)
        return 0.30 + 3.1 * (x - 0.25) ** 2 + 1.4 * (x - 0.25) ** 3
    def t(x):   # high spin (triplet)
        return 0.12 + 3.3 * (x - 0.76) ** 2 - 1.6 * (x - 0.76) ** 3
    a, b = 0.3, 0.72
    for _ in range(60):
        m = (a + b) / 2
        if (s(m) - t(m)) * (s(a) - t(a)) <= 0:
            b = m
        else:
            a = m
    xc = (a + b) / 2
    return s, t, xc, s(xc)


def spin_crossing(pen):
    W, H = pen.W, pen.H
    nar = pen.narrow
    plot = Plot(30 if nar else 42, 36, W - 20, H - 44, 0.0, 1.0, -0.04, 1.0)
    s, t, xc, ec = _spin_curves()
    ymax = 0.98
    ps = plot.curve(s, 0.0, 0.80, ymax=ymax)
    pt = plot.curve(t, 0.22, 1.0, ymax=ymax)
    env = plot.curve(lambda x: min(s(x), t(x)), 0.25, 0.76, n=160)
    pen.curve(env, "route-halo", layer="area")
    axes(pen, plot, "*E*", "reaction coordinate")
    pen.curve(ps, "main")
    pen.curve(pt, "alt")
    cxp, cyp = plot.P(xc, ec)
    pen.dot(cxp, cyp, "warm-ring", r=6)
    # MECP label up and to the left, in the open area above the singlet well
    lx, ly = cxp - (58 if not nar else 46), cyp - (52 if not nar else 50)
    pen.curve(Path.line((cxp - 6, cyp - 6), (lx + 6, ly + 8)), "lead", layer="grid")
    pen.label(lx + 2, ly + 2, "MECP", "warm", anchor="end")
    pen.label(plot.X(0.035), plot.Y(s(0.035)) - 14, "singlet", "state", anchor="start")
    pen.label(plot.X(0.975), plot.Y(t(0.975)) - 14, "triplet", "state", anchor="end")


# ==========================================================================
# 6  Photochemistry: S0, S1, conical intersection
# ==========================================================================

def _photo_curves():
    def d1(x):
        return 0.08 + 3.0 * (x - 0.20) ** 2
    def d2(x):
        return 0.20 + 1.25 * (x - 0.82) ** 2
    a, b = 0.3, 0.7
    for _ in range(60):
        m = (a + b) / 2
        if (d1(m) - d2(m)) * (d1(a) - d2(a)) <= 0:
            b = m
        else:
            a = m
    xc = (a + b) / 2
    c = 0.22

    def s0(x):
        avg = (d1(x) + d2(x)) / 2
        return avg - math.sqrt(((d1(x) - d2(x)) / 2) ** 2 + (c * (x - xc)) ** 2)

    def s1(x):
        avg = (d1(x) + d2(x)) / 2
        return avg + math.sqrt(((d1(x) - d2(x)) / 2) ** 2 + (c * (x - xc)) ** 2)
    return s0, s1, xc, s0(xc)


def photochem(pen):
    W, H = pen.W, pen.H
    nar = pen.narrow
    plot = Plot(30 if nar else 42, 30, W - 22, H - 42, 0.0, 1.0, -0.04, 1.02)
    s0, s1, xc, ec = _photo_curves()
    axes(pen, plot, "*E*", "reaction coordinate")
    p0 = plot.curve(s0, 0.0, 1.0, n=300)
    # S1: split at the CI so the cusp stays sharp
    p1a = plot.curve(s1, 0.045, xc, n=150, ymax=1.02)
    p1b = plot.curve(s1, xc, 1.0, n=150, ymax=1.02)
    pen.curve(p0, "main")
    pen.curve(p1a, "alt")
    pen.curve(p1b, "alt")

    # vertical excitation from the S0 minimum (Franck-Condon)
    xf = 0.20
    a0 = plot.P(xf, s0(xf)); a1 = plot.P(xf, s1(xf))
    pen.arrow(Path.line((a0[0], a0[1] - 6), (a1[0], a1[1] + 4)), "accent")
    pen.label(a0[0] - 9, (a0[1] + a1[1]) / 2 + 4, "h*ν*", "big", anchor="end")
    # relaxation on S1 towards the CI (dotted, offset above the curve)
    rel = []
    for i in range(41):
        x = xf + 0.03 + (xc - 0.06 - xf - 0.03) * i / 40
        X, Y = plot.P(x, s1(x))
        # offset normal to the curve, upwards
        x2 = x + 0.002
        dx, dy = plot.X(x2) - X, plot.Y(s1(x2)) - Y
        n = norm((dy, -dx))
        if n[1] > 0:
            n = (-n[0], -n[1])
        rel.append((X + n[0] * 12, Y + n[1] * 12))
    pen.arrow(Path(rel, smooth=True), "muted", dash=True,
              head=HeadShape(length=7, half_width=3.4, notch=1.6, inset=0.6))
    # funnel back to S0: two short arrows from the CI down both sides
    for side in (-1, 1):
        pts = []
        for i in range(31):
            x = xc + side * (0.035 + 0.16 * i / 30)
            X, Y = plot.P(x, s0(x))
            pts.append((X, Y + 11))
        pen.arrow(Path(pts, smooth=True), "warm", head=HeadShape(length=7.5, half_width=3.6, notch=1.8, inset=0.6))
    cx_, cy_ = plot.P(xc, ec)
    pen.dot(cx_, cy_, "warm-ring", r=5.5)
    # label sits inside the funnel above the intersection
    lab_y = plot.Y(0.66) if not nar else plot.Y(0.70)
    pen.label(cx_ + 2, lab_y, "conical\nintersection", "warm", lh=15)

    pen.label(plot.X(0.07), plot.Y(s1(0.07)) - 12, "S_{1}", "state", anchor="start")
    pen.label(plot.X(0.03), plot.Y(s0(0.03)) - 11, "S_{0}", "state", anchor="start")
    pen.label(plot.X(0.20), plot.Y(s0(0.20)) + 20, "reactant", "note")
    pen.label(plot.X(0.83), plot.Y(s0(0.83)) + 20, "photoproduct", "note")


# ==========================================================================
# 7  Atmospheric chemistry: chemical activation and fall-off
# ==========================================================================

ATM = [(0.00, 0.80), (0.31, 0.10), (0.69, 0.60), (0.97, 0.40)]


def atmospheric(pen):
    W, H = pen.W, pen.H
    nar = pen.narrow
    plot = Plot(30 if nar else 40, 36, W - 20, H - 42, -0.03, 1.0, -0.06, 0.98)
    fn = profile_fn(ATM)
    path = plot.curve(fn, 0.0, 0.97, n=240)
    axes(pen, plot, "*E*", "reaction coordinate")

    e_hot = 0.72
    # left wall at e_hot
    xl = _solve(lambda x: fn(x) - e_hot, 0.0, 0.31)
    x_end = 0.69
    hl, hr = plot.P(xl, e_hot), plot.P(x_end, e_hot)
    # warm band clipped to the well: from e_hot down a little, only where above the curve
    band = []
    e_band = e_hot - 0.075
    xs = [xl + (x_end - xl) * i / 80 for i in range(81)]
    top = [plot.P(x, e_hot) for x in xs]
    bot = [plot.P(x, max(e_band, fn(x))) for x in reversed(xs)]
    pen.area(Path(top + bot, smooth=False, closed=True), "hot")
    pen.curve(path, "main")
    pen.curve(Path.line(hl, hr), "warm")
    pen.label(hl[0] + 4, hl[1] - 10, "chemically activated", "warm", anchor="start")

    # C-C scission: over the barrier to fragments
    frag = plot.P(0.95, fn(0.95))
    sc = Path.quad((hr[0] + 2, hr[1]), (frag[0] - 6, hr[1] - 2), (frag[0] - 2, frag[1] - 14))
    pen.arrow(sc, "warm")
    pen.label(frag[0] + 2, hr[1] - 12 if not nar else hr[1] - 12, "C–C scission", "warm", anchor="end")
    pen.label(frag[0] - 2, frag[1] + 22, "fragments", "note", anchor="middle" if not nar else "end")

    # collisional cooling ladder inside the well
    xw = 0.31
    lad_x = plot.X(xw - 0.005)
    levels = [0.72, 0.555, 0.405, 0.27]
    half = 15
    for e in levels[1:]:
        p = plot.P(xw, e)
        pen.curve(Path.line((lad_x - half, p[1]), (lad_x + half, p[1])), "accent")
    hs = HeadShape(length=7, half_width=3.6, notch=1.6, inset=0.6)
    for ea, eb in zip(levels, levels[1:]):
        ya, yb = plot.Y(ea), plot.Y(eb)
        pen.arrow(Path.line((lad_x, ya + 4), (lad_x, yb - 3)), "accent", head=hs)
    pen.arrow(Path.line((lad_x, plot.Y(levels[-1]) + 4), (lad_x, plot.Y(fn(xw)) - 4)), "accent", head=hs)
    lab_x = lad_x + half + 8
    pen.label(lab_x, plot.Y(0.60), "collisional\ncooling", "accent", anchor="start", lh=15)
    if not nar:
        pen.label(lab_x, plot.Y(0.60) + 32, "rate set by\npressure", "note", anchor="start", lh=14)

    # thermalised radical + O2 -> TFA (bimolecular exit, below the profile)
    bot = plot.P(xw, fn(xw))
    ex = Path.line((bot[0] + 10, bot[1] + 12), (bot[0] + (88 if not nar else 64), bot[1] + 12))
    pen.dot(bot[0], bot[1], "accent-ring", r=5)
    pen.arrow(ex, "accent", head=hs)
    pen.label(bot[0] + (96 if not nar else 72), bot[1] + 16, "+ O_{2} → TFA", "accent", anchor="start")


def _solve(g, a, b):
    for _ in range(60):
        m = (a + b) / 2
        if g(a) * g(m) <= 0:
            b = m
        else:
            a = m
    return (a + b) / 2


# ==========================================================================
# 8  CISS: unpolarised electrons through a chiral helix
# ==========================================================================

def _electron(pen, x, y, up, polarised, r=10.0):
    pen.node(x, y, r, "e-pol" if polarised else "e", layer="node")
    hs = HeadShape(length=8, half_width=4.3, notch=1.8, inset=0.6)
    L = r + 9
    pth = Path.line((x, y + L), (x, y - L - 2)) if up else Path.line((x, y - L), (x, y + L + 2))
    pen.arrow(pth, "accent" if polarised else "ink", head=hs, layer="top")


def ribbon_helix(x0, x1, yc, R, turns, width, n=520, phase=0.0, light=(-0.35, 0.55, 0.76)):
    """Polygons of a ribbon wound on a cylinder (axis along x), painter-ordered.

    Right-handed: centreline (p t, R cos t, R sin t); the ribbon's width lies
    in the cylinder surface, perpendicular to the path.  Returns
    [(points, front, tone)] with back-facing runs first.
    """
    T = 2 * math.pi * turns
    p = (x1 - x0) / T
    L = norm3(light)
    samples = []
    for i in range(n + 1):
        t = T * i / n + phase
        cx_, cy_, cz_ = x0 + p * (t - phase), R * math.cos(t), R * math.sin(t)
        tan = norm3((p, -R * math.sin(t), R * math.cos(t)))
        rad = (0.0, math.cos(t), math.sin(t))
        u = norm3(cross(rad, tan))
        e1 = (cx_ + u[0] * width / 2, yc - (cy_ + u[1] * width / 2))
        e2 = (cx_ - u[0] * width / 2, yc - (cy_ - u[1] * width / 2))
        front = cz_ >= 0
        lam = max(0.0, dot3(rad, L))
        tone = min(4, int(lam * 5.0)) if front else 0
        samples.append((e1, e2, front, tone, cz_))
    runs = []
    cur = [samples[0]]
    for smp in samples[1:]:
        if smp[2] == cur[-1][2] and smp[3] == cur[-1][3]:
            cur.append(smp)
        else:
            cur.append(smp)
            runs.append(cur)
            cur = [smp]
    runs.append(cur)
    polys = []
    for run in runs:
        if len(run) < 2:
            continue
        pts = [s_[0] for s_ in run] + [s_[1] for s_ in reversed(run)]
        polys.append((pts, run[0][2], run[0][3], sum(s_[4] for s_ in run) / len(run)))
    polys.sort(key=lambda q: (q[1], q[3]))
    return [(pts, fr, tn) for pts, fr, tn, _ in polys]


def double_helix(x0, x1, yc, R, turns, offset=0.78 * math.pi, n=720, rungs_per_turn=4):
    """Two right-handed strands (phase offset -> major/minor groove), side view.

    Returns (strands, rungs): strands = [(points, front, zavg)] back first;
    rungs = [((xa, ya), (xb, yb))] connecting the strands at equal t.
    """
    T = 2 * math.pi * turns
    p = (x1 - x0) / T
    strands = []
    for ph in (0.0, offset):
        pts = []
        for i in range(n + 1):
            t = T * i / n
            pts.append((x0 + p * t, yc - R * math.cos(t + ph), math.sin(t + ph)))
        cur = [pts[0]]
        for q in pts[1:]:
            if (q[2] >= 0) != (cur[-1][2] >= 0):
                cur.append(q)
                strands.append(cur)
                cur = [q]
            else:
                cur.append(q)
        strands.append(cur)
    out = [([(x, y) for x, y, _ in s], s[len(s) // 2][2] >= 0, sum(z for *_, z in s) / len(s)) for s in strands]
    out.sort(key=lambda s: (s[1], s[2]))
    rungs = []
    m = int(turns * rungs_per_turn)
    for k in range(m):
        t = T * (k + 0.5) / m
        xa = x0 + p * t
        rungs.append(((xa, yc - R * math.cos(t)), (xa, yc - R * math.cos(t + offset))))
    return out, rungs


def norm3(v):
    l = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
    return (v[0] / l, v[1] / l, v[2] / l)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot3(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def ciss(pen):
    W, H = pen.W, pen.H
    nar = pen.narrow
    if nar:
        yc = 150
        mx0, cols, rows, sp = 14, 2, 7, 15
        hx0, hx1, R, turns, wd = 106, 240, 50, 2.25, 15
        e_in = [(70, yc - 26, True), (86, yc + 22, False)]
        e_out = [(276, yc - 26), (300, yc + 6), (324, yc - 22)]
        lab_y = yc + 92
    else:
        yc = 132
        mx0, cols, rows, sp = 20, 3, 7, 15
        hx0, hx1, R, turns, wd = 168, 330, 56, 2.5, 16
        e_in = [(104, yc - 30, True), (124, yc + 26, False), (142, yc - 8, True)]
        e_out = [(372, yc - 28), (400, yc + 10), (428, yc - 24), (452, yc + 20)][:3]
        lab_y = yc + 106
    # metal contact: a small close-packed block of atoms
    ar = sp * 0.5
    top = yc - (rows - 1) * sp * 0.866 / 2
    mx1 = mx0
    for rr in range(rows):
        off = (sp / 2) if rr % 2 else 0.0
        for cc in range(cols):
            x = mx0 + ar + off + cc * sp
            y = top + rr * sp * 0.866
            pen.node(x, y, ar - 0.6, "atom", layer="node")
            mx1 = max(mx1, x + ar)
    pen.label((mx0 + mx1) / 2, lab_y, "metal", "body")

    strands, rungs = double_helix(hx0, hx1, yc, R * 0.84, turns * 0.8)
    pen.helix(strands, rungs)
    pen.label((hx0 + hx1) / 2, lab_y, "chiral molecule", "body")

    for x, y, up in e_in:
        _electron(pen, x, y, up, False)
    for x, y in e_out:
        _electron(pen, x, y, True, True)
    xin = sum(e[0] for e in e_in) / len(e_in)
    xout = sum(e[0] for e in e_out) / len(e_out)
    if nar:
        pen.label(xin + 4, yc - 62, "unpolarised", "note")
        pen.label(xout, yc - 62, "spin-polarised", "accent")
    else:
        pen.label(xin, lab_y, "unpolarised", "note")
        pen.label(xout, lab_y, "spin-polarised", "accent")
    # direction of travel along the helix axis
    hs = HeadShape(length=8, half_width=4.0, notch=1.8, inset=0.6)
    ya = lab_y - 30 if not nar else lab_y - 30
    pen.arrow(Path.line((mx1 + 10, ya), (W - (24 if not nar else 14), ya)), "muted", head=hs, layer="grid")


def _rect_d(x, y, w, h, r):
    from core import rrect_d
    return rrect_d(x, y, w, h, r)


# ==========================================================================
# 9  Stability diagram: ab initio thermodynamics
# ==========================================================================

STAB = {"bare": (1.0, 0.0), "hydroxylated": (0.5, 0.5), "wetted": (0.095, 1.4)}
MU = (-1.6, 0.2)


def stability(pen):
    W, H = pen.W, pen.H
    nar = pen.narrow
    plot = Plot(30 if nar else 42, 40, W - 22, H - 44, MU[0], MU[1], -0.42, 1.42)
    lines = {k: (lambda mu, a=a, n=n: a - n * mu) for k, (a, n) in STAB.items()}
    mu1 = -1.0
    mu2 = (STAB["wetted"][0] - STAB["hydroxylated"][0]) / (STAB["wetted"][1] - STAB["hydroxylated"][1])
    bounds = [MU[0], mu1, mu2, MU[1]]
    names = ["bare", "hydroxylated", "wetted"]
    for i in range(3):
        x0, x1 = plot.X(bounds[i]), plot.X(bounds[i + 1])
        pen.area(_rect_d(x0, plot.t, x1 - x0, plot.b - plot.t, 0), f"r{i}", layer="bg")
    # metastable continuations
    for k, (a0, n0) in STAB.items():
        ytop = plot.y1 - 0.02
        m0 = MU[0] if n0 == 0 else max(MU[0], (a0 - ytop) / n0)
        p = Path.line(plot.P(m0, a0 - n0 * m0), plot.P(MU[1], a0 - n0 * MU[1]))
        pen.curve(p, "diab", layer="grid")
    env = plot.curve(lambda m: min(fn(m) for fn in lines.values()), MU[0], MU[1], n=400)
    env.smooth = False
    pen.curve(env, "accent", layer="line")
    for m in (mu1, mu2):
        pen.dot(*plot.P(m, min(fn(m) for fn in lines.values())), "accent-ring", r=4.5)
    axes(pen, plot, "*γ*", "Δ*μ*(H_{2}O)" if nar else "water chemical potential, Δ*μ*(H_{2}O)")
    for i, nm in enumerate(names):
        xm = (plot.X(bounds[i]) + plot.X(bounds[i + 1])) / 2
        lab = nm if not (nar and nm == "hydroxylated") else "hydroxyl-\nated"
        pen.label(xm, plot.t + 20, lab, "body" if i < 2 else "accent", lh=15)
    pen.label(plot.l + 4, plot.b + 19, "dry", "note", anchor="start")
    pen.label(plot.r, plot.b + 19, "humid", "note", anchor="end")



# ==========================================================================
# 11  chem-skills: an agent at the centre of a ring of reusable skills
# ==========================================================================

def _glyph(pen, kind, x, y, k=1.0):
    """Small stroked glyphs for the skill nodes, drawn on a ~20 px grid."""
    def P(px, py):
        return (x + px * k, y + py * k)
    def stroke(path, role="main", w=1.9):
        pen.curve(path, role, layer="top", extra=f' style="stroke-width:{w * k:.2f}"')
    def dot(px, py, role="ink", r=2.9):
        pen.dot(*P(px, py), role, r * k, layer="top")
    if kind == "structures":        # ball-and-stick fragment
        a, b, c, d = (-8, 5), (-1, -3), (7, 1), (-2, -10)
        for u, v in ((a, b), (b, c), (b, d)):
            stroke(Path.line(P(*u), P(*v)))
        for q, r in ((a, 3.2), (b, 3.6), (c, 3.2), (d, 2.4)):
            dot(*q, r=r)
    elif kind == "ts":              # a barrier with its saddle point
        stroke(Path([P(-10, 7), P(-5, 5), P(0, -5), P(5, 5), P(10, 7)], smooth=True))
        dot(0, -5.4, "warm", 3.0)
    elif kind == "network":         # nodes and edges
        pts = [(-8, 6), (-6, -6), (3, -8), (9, 2), (1, 7)]
        for u, v in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (1, 4), (2, 4)):
            stroke(Path.line(P(*pts[u]), P(*pts[v])), "main", 1.1)
        for q in pts:
            dot(*q, r=2.5)
    elif kind == "kinetics":        # one species decays, another grows
        stroke(Path.line(P(-9, -9), P(-9, 8), P(10, 8)), "main", 1.2)
        stroke(Path([P(-8, -7), P(-4, 0), P(1, 4), P(9, 6)], smooth=True))
        stroke(Path([P(-8, 6), P(-4, -1), P(1, -5), P(9, -6.5)], smooth=True), "alt")
    elif kind == "schemes":         # A -> B
        pen.card(*P(-10, -3.5), 6.5 * k, 7 * k, "pill", r=1.6 * k, layer="top")
        pen.card(*P(3.5, -3.5), 6.5 * k, 7 * k, "pill", r=1.6 * k, layer="top")
        pen.arrow(Path.line(P(-2.6, 0), P(2.4, 0)), "ink", layer="top",
                  head=HeadShape(length=3.6 * k, half_width=2.4 * k, notch=0.8 * k, inset=0.3))
    elif kind == "checks":
        pen.icon("check", x, y, 8.5 * k, "icon-ink")


SKILLS = [   # clockwise from the top
    ("structures", "structures"),
    ("ts", "TS search"),
    ("network", "networks"),
    ("kinetics", "kinetics"),
    ("schemes", "schemes"),
    ("checks", "checks"),
]


def chem_skills(pen):
    W, H = pen.W, pen.H
    # pointed-top ring on the narrow canvas, flat-top (wider) on the wide one
    if pen.narrow:
        cx, cy, R, rn, rc, a0 = W / 2, 170, 95, 23, 32, -90
    else:
        cx, cy, R, rn, rc, a0 = W / 2, 150, 116, 24, 34, -120
    angs = [a0 + 60 * i for i in range(6)]
    V = [(cx + R * math.cos(math.radians(a)), cy + R * math.sin(math.radians(a))) for a in angs]
    # ring: hexagon edges between the nodes, alternate edges doubled like benzene
    for i in range(6):
        a, b = V[i], V[(i + 1) % 6]
        u = norm(sub(b, a))
        p0, p1 = add(a, mul(u, rn + 5)), sub(b, mul(u, rn + 5))
        pen.curve(Path.line(p0, p1), "main", extra=' style="stroke-width:2.2"')
        if i % 2 == 0:
            mid = mul(add(a, b), 0.5)
            inward = norm(sub((cx, cy), mid))
            q0, q1 = add(add(a, mul(u, rn + 13)), mul(inward, 8.5)), add(sub(b, mul(u, rn + 13)), mul(inward, 8.5))
            pen.curve(Path.line(q0, q1), "main", extra=' style="stroke-width:2.2"')
    # spokes: the agent reaches every skill
    for v in V:
        u = norm(sub(v, (cx, cy)))
        pen.curve(Path.line(add((cx, cy), mul(u, rc + 7)), sub(v, mul(u, rn + 6))), "guide",
                  extra=' style="stroke:var(--dg-accent);opacity:.55"')
    # skill nodes and labels
    for (kind, name), v, ang in zip(SKILLS, V, angs):
        pen.node(v[0], v[1], rn, "badge-ink")
        _glyph(pen, kind, v[0], v[1], 1.08 if not pen.narrow else 1.02)
        if ang == -90:
            pen.label(v[0], v[1] - rn - 10, name, "body")
        elif ang == 90:
            pen.label(v[0], v[1] + rn + 18, name, "body")
        elif math.cos(math.radians(ang)) > 0:
            pen.label(v[0] + rn + 9, v[1] + 4.5, name, "body", anchor="start")
        else:
            pen.label(v[0] - rn - 9, v[1] + 4.5, name, "body", anchor="end")
    # the agent
    pen.node(cx, cy, rc + 6, "ring")
    pen.badge(cx, cy, rc, "bubble", "accent")

DIAGRAMS = [
    ("cycle", "Catalytic cycle", cycle,
     "A five-step catalytic cycle: substrate enters after the resting state, product leaves before "
     "it is regenerated, and the turnover-limiting step is highlighted."),
    ("network", "Reaction network", network,
     "A reaction network explored automatically from a seed structure, with many candidate elementary "
     "steps and one highlighted route through the network to the product."),
    ("agent-loop", "Agent loop", agent_loop,
     "An agent proposes the next move, tools run the calculations (DFT, transition-state search, kinetics) "
     "and a verification stage checks normal modes and IRC; failed checks loop back to revise."),
    ("energy-profile", "Free-energy profile", energy_profile,
     "A free-energy profile with intermediates and transition states; the energetic span between the "
     "TOF-determining intermediate and transition state is marked."),
    ("spin-crossing", "Spin crossing", spin_crossing,
     "Two potential-energy curves of different spin multiplicity cross at a minimum-energy crossing point; "
     "the reaction path follows the lower surface and changes spin there."),
    ("photochem", "Photochemistry", photochem,
     "Ground- and excited-state curves: vertical absorption from the ground-state minimum, relaxation on S1 "
     "to a conical intersection, and decay back to S0 towards reactant or photoproduct."),
    ("atmospheric", "Atmospheric chemistry", atmospheric,
     "A radical formed hot in a deep well, above the barrier to C–C scission: it either breaks apart or is "
     "cooled by collisions and then reacts with O2 on the way to trifluoroacetic acid."),
    ("ciss", "CISS", ciss,
     "Electrons of both spins leave a metal contact, pass through a helical chiral molecule and emerge with a "
     "single spin orientation."),
    ("stability", "Operating conditions", stability,
     "Ab initio thermodynamics: surface free energy against water chemical potential; the lowest line defines "
     "bare, hydroxylated and wetted regions."),
    ("chem-skills", "chem-skills", chem_skills,
     "A language-model agent at the centre of a benzene-like ring of six reusable skills: structures, "
     "transition-state search, reaction networks, kinetics, reaction schemes and checks."),
]
