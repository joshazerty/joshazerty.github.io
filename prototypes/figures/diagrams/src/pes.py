"""3D potential energy surface: two minima, a saddle, the minimum-energy path.

Renders with POV-Ray (transparent background) in two looks:
  pes-a.png  matte, soft colour ramp with contour lines   (style A)
  pes-c.png  glossier, stronger relief and shadows          (style C)
and exports the style-A render as prototypes/assets/diagrams/pes.png/.webp.
pes_svg.py places vector labels on top using the same camera (project()).

    python3 pes.py          # ~1 min
"""
from __future__ import annotations

import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "pes"))
EXPORT = os.path.normpath(os.path.join(HERE, "..", "..", "..", "assets", "diagrams"))

W_PX, H_PX = 960, 600            # 2x of the 480 x 300 display size
CAM = dict(loc=(0.0, 3.5, -3.1), look=(0.0, 0.10, 0.10), angle=38.0)
HSCALE = 0.55                    # height scale (POV y)


# ---------------------------------------------------------------- surface --
def V(x, z):
    """Curved double well: minima near x = -1 and x = +1, saddle near x = 0."""
    valley = 0.42 * (x ** 2 - 1.0)
    v = 0.95 * (x ** 2 - 1.0) ** 2 + 1.7 * (z - valley) ** 2 + 0.16 * x
    return v


def height(x, z):
    v = V(x, z) - V_MIN
    vmax = 1.45
    return HSCALE * vmax * np.tanh(v / vmax)


xs = np.linspace(-1.2, 1.2, 4001)
V_MIN = min(V(x, 0.42 * (x ** 2 - 1)) for x in xs)


def mep(n=160):
    """Minimum-energy path along the valley floor, minimum -> saddle -> minimum."""
    def zmin(x):            # V is quadratic in z: the valley floor is exact
        return 0.42 * (x ** 2 - 1.0)
    # locate stationary points along the valley
    xv = np.linspace(-1.5, 1.5, 3001)
    vv = np.array([V(x, zmin(x)) for x in xv])
    i_ts = np.argmax(vv[1000:2000]) + 1000
    i_l = np.argmin(vv[:i_ts]); i_r = i_ts + np.argmin(vv[i_ts:])
    pts = [(x, zmin(x)) for x in np.linspace(xv[i_l], xv[i_r], n)]
    return pts, (xv[i_l], zmin(xv[i_l])), (xv[i_ts], zmin(xv[i_ts])), (xv[i_r], zmin(xv[i_r]))


RX, RZ = 1.78, 1.25


# ----------------------------------------------------------------- camera --
def project(P):
    """POV-Ray perspective camera (left-handed, y up) -> pixel coordinates."""
    L = np.array(CAM["loc"]); T = np.array(CAM["look"])
    f = T - L; f /= np.linalg.norm(f)
    sky = np.array([0.0, 1.0, 0.0])
    r = np.cross(sky, f); r /= np.linalg.norm(r)
    u = np.cross(f, r)
    v = np.array(P) - L
    xc, yc, zc = v @ r, v @ u, v @ f
    t = math.tan(math.radians(CAM["angle"]) / 2)
    aspect = W_PX / H_PX
    px = (xc / (zc * t) + 1) / 2 * W_PX
    py = (1 - yc / (zc * t / aspect)) / 2 * H_PX
    return px, py


# ------------------------------------------------------------------- mesh --
def _grad(x, z, h=1e-4):
    return ((height(x + h, z) - height(x - h, z)) / (2 * h), (height(x, z + h) - height(x, z - h)) / (2 * h))


def mesh2(nr=110, nt=300):
    """Elliptical patch (smooth rim) as a polar mesh with analytic normals."""
    verts, norms, faces = [], [], []
    def add(x, z):
        y = float(height(x, z)); gx, gz = _grad(x, z)
        n = np.array([-gx, 1.0, -gz]); n /= np.linalg.norm(n)
        verts.append((x, y, z)); norms.append(tuple(n))
        return len(verts) - 1
    centre = add(0.0, 0.0)
    rings = []
    for i in range(1, nr + 1):
        r = i / nr
        rings.append([add(RX * r * math.cos(2 * math.pi * k / nt), RZ * r * math.sin(2 * math.pi * k / nt))
                      for k in range(nt)])
    for k in range(nt):
        faces.append((centre, rings[0][k], rings[0][(k + 1) % nt]))
    for i in range(nr - 1):
        A, B = rings[i], rings[i + 1]
        for k in range(nt):
            k2 = (k + 1) % nt
            faces.append((A[k], B[k], B[k2])); faces.append((A[k], B[k2], A[k2]))
    v = ",".join(f"<{x:.4f},{y:.4f},{z:.4f}>" for x, y, z in verts)
    nrm = ",".join(f"<{x:.4f},{y:.4f},{z:.4f}>" for x, y, z in norms)
    fc = ",".join(f"<{a},{b},{c}>" for a, b, c in faces)
    return (f"mesh2{{vertex_vectors{{{len(verts)},{v}}}normal_vectors{{{len(norms)},{nrm}}}"
            f"face_indices{{{len(faces)},{fc}}}")


def fit_camera(margin=34):
    """Move the camera along its line of sight until the rim fits the frame."""
    look = np.array(CAM["look"]); d0 = np.array(CAM["loc"]) - look
    rim = [(RX * math.cos(t), float(height(RX * math.cos(t), RZ * math.sin(t))), RZ * math.sin(t))
           for t in np.linspace(0, 2 * math.pi, 240)]
    lo, hi = 0.5, 4.0
    for _ in range(40):
        k = (lo + hi) / 2
        CAM["loc"] = tuple(look + d0 * k)
        P = [project(p) for p in rim]
        xs = [p[0] for p in P]; ys = [p[1] for p in P]
        ok = min(xs) > margin and max(xs) < W_PX - margin and min(ys) > margin and max(ys) < H_PX - margin
        if ok:
            hi = k
        else:
            lo = k
    CAM["loc"] = tuple(look + d0 * hi)


def scene(look):
    path, m1, ts, m2 = mep()
    lift = 0.022
    sweep = ",".join(f"<{x:.4f},{float(height(x, z)) + lift:.4f},{z:.4f}>,0.022" for x, z in path[::4])
    npts = len(path[::4])
    hmax = HSCALE * 1.45
    if look == "a":
        ramp = """color_map{[0.00 rgb <0.035,0.20,0.36>][0.18 rgb <0.10,0.36,0.56>][0.45 rgb <0.40,0.64,0.80>]
                  [0.75 rgb <0.78,0.87,0.93>][1.00 rgb <0.95,0.97,0.985>]}"""
        finish = "finish{ambient 0.10 diffuse 0.82 specular 0.06 roughness 0.08 brilliance 1.1}"
        lights = """light_source{<-6,9,-5> rgb 0.85 area_light <2,0,0>,<0,0,2>,4,4 adaptive 1 jitter circular orient}
                    light_source{<5,6,-8> rgb 0.35 shadowless}"""
        contour_op = 0.30
    else:
        ramp = """color_map{[0.00 rgb <0.02,0.14,0.27>][0.20 rgb <0.06,0.30,0.50>][0.48 rgb <0.27,0.55,0.76>]
                  [0.78 rgb <0.70,0.83,0.92>][1.00 rgb <0.97,0.98,0.99>]}"""
        finish = "finish{ambient 0.06 diffuse 0.78 specular 0.32 roughness 0.02 brilliance 1.6 reflection 0.03}"
        lights = """light_source{<-6,8,-4> rgb 1.0 area_light <2.5,0,0>,<0,0,2.5>,5,5 adaptive 1 jitter circular orient}
                    light_source{<6,4,-7> rgb 0.25 shadowless}"""
        contour_op = 0.22
    return f"""#version 3.7;
global_settings{{assumed_gamma 1.0 ambient_light 1}}
camera{{perspective location <{CAM['loc'][0]},{CAM['loc'][1]},{CAM['loc'][2]}>
  look_at <{CAM['look'][0]},{CAM['look'][1]},{CAM['look'][2]}> right x*{W_PX / H_PX:.5f} angle {CAM['angle']}}}
{lights}
{mesh2()}
  texture{{pigment{{gradient y scale {hmax:.4f} {ramp}}} {finish}}}
  texture{{pigment{{gradient y scale {hmax / 11:.5f}
    color_map{{[0.0 rgbt <0.02,0.08,0.16,{1 - contour_op}>][0.06 rgbt <0,0,0,1>][0.94 rgbt <0,0,0,1>][1.0 rgbt <0.02,0.08,0.16,{1 - contour_op}>]}}}}
    finish{{ambient 0 diffuse 0.8}}}}
}}
sphere_sweep{{b_spline {npts}, {sweep}
  pigment{{rgb <1,1,1>}} finish{{ambient 0.55 diffuse 0.5 specular 0.3}}}}
sphere{{<{m1[0]:.4f},{float(height(*m1)) + 0.03:.4f},{m1[1]:.4f}>,0.055 pigment{{rgb <1,1,1>}} finish{{ambient 0.45 diffuse 0.6 specular 0.4 roughness 0.02}}}}
sphere{{<{m2[0]:.4f},{float(height(*m2)) + 0.03:.4f},{m2[1]:.4f}>,0.055 pigment{{rgb <1,1,1>}} finish{{ambient 0.45 diffuse 0.6 specular 0.4 roughness 0.02}}}}
sphere{{<{ts[0]:.4f},{float(height(*ts)) + 0.03:.4f},{ts[1]:.4f}>,0.062 pigment{{rgb <0.85,0.40,0.10>}} finish{{ambient 0.35 diffuse 0.7 specular 0.5 roughness 0.015}}}}
"""


def anchors():
    """Pixel positions (at 2x) of the stationary points and a point on the path."""
    fit_camera()
    path, m1, ts, m2 = mep()
    P = lambda x, z, dy=0.0: project((x, float(height(x, z)) + dy, z))
    mid = path[int(len(path) * 0.74)]
    return {"m1": P(*m1, 0.03), "ts": P(*ts, 0.03), "m2": P(*m2, 0.03), "path": P(*mid, 0.02)}


def render(look):
    fit_camera()
    os.makedirs(OUT, exist_ok=True)
    pov = os.path.join(OUT, f"pes-{look}.pov")
    png = os.path.join(OUT, f"pes-{look}.png")
    with open(pov, "w") as fh:
        fh.write(scene(look))
    subprocess.run(["povray", f"+I{pov}", f"+O{png}", f"+W{W_PX}", f"+H{H_PX}", "+UA", "+A0.05", "+AM2",
                    "+R3", "-D", "+Q11"], check=True, capture_output=True)
    os.remove(pov)
    return png


if __name__ == "__main__":
    looks = sys.argv[1:] or ["a", "c"]
    for lk in looks:
        p = render(lk)
        print("rendered", p)
    a = os.path.join(OUT, "pes-a.png")
    if os.path.exists(a):
        im = Image.open(a)
        im.save(os.path.join(EXPORT, "pes.png"), optimize=True)
        im.save(os.path.join(EXPORT, "pes.webp"), quality=90, method=6)
        print("exported pes.png / pes.webp")
    print(anchors())
