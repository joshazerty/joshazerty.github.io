#!/usr/bin/env python3
"""Write POV-Ray scene files for every (scene, treatment) pair and render them.

    python3 render.py                       # all scenes: T1, T2 and the flat mask pass, 1600x1000
    python3 render.py -s ru10-tio2 -t T1 --preview   # 800x500, cheap radiosity
    python3 render.py -j 2                  # parallel povray jobs (each multi-threaded)

T3 (fade-out) re-uses the T2 render plus a flat 'mask' pass; see post.py.
Outputs: pov/<scene>-<T>.pov, raw/<scene>-<T>.png
"""
import argparse
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from ase.data import atomic_numbers, covalent_radii
from ase.io import read
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
POV = os.path.join(HERE, "pov")
RAW = os.path.join(HERE, "raw")
os.makedirs(POV, exist_ok=True)
os.makedirs(RAW, exist_ok=True)

# ---------------------------------------------------------------- colours
CPK = {"H": "#F2F2F2", "C": "#3A3F47", "N": "#3466C9", "O": "#D8382E", "F": "#8BCB5E",
       "Cl": "#3FB34F", "S": "#E8C547", "Au": "#E2B23A", "Ru": "#2C8C88", "Re": "#4E7BA6",
       "Ti": "#A3A9B4", "W": "#8A93A3", "Fe": "#D7772E", "Pt": "#C9CDD6"}
ACCENT = "#52bdec"


def hex2srgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def srgb2lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def mix(h1, h2, t):
    return (1 - t) * hex2srgb(h1) + t * hex2srgb(h2)


def desat(c, t, lift=0.0):
    c = np.asarray(c, float)
    y = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    out = (1 - t) * c + t * y
    return out + lift * (1 - out)


def rgb(c):
    """sRGB triple -> POV linear rgb string"""
    l = srgb2lin(c)
    return "rgb <%.4f,%.4f,%.4f>" % tuple(l)


# ---------------------------------------------------------------- radii
BS_RADIUS = {"H": 0.27, "C": 0.41, "N": 0.41, "O": 0.44, "F": 0.39, "Cl": 0.58,
             "S": 0.52, "Re": 0.70, "Ru": 0.66, "Au": 0.76, "Ti": 0.66, "W": 0.66}
SF_RADIUS = {"Ti": 0.80, "O": 1.00, "Au": 1.44, "Ru": 1.32, "W": 1.37, "C": 0.95,
             "H": 0.62, "Pt": 1.38}
BOND_R = 0.15


# ---------------------------------------------------------------- scenes
# camera: azimuth (deg, 0 = looking along +y of the model), elevation (deg),
# width of the frame at the focus (A), focus offset in the image (fraction of
# frame, +x right, +y up), field of view (deg).
CAM = dict(el=30, fov=19)
SCENES = {
    "ru10-tio2": dict(
        CAM, az=28, width=28, shift=(0.0, -0.03), ads_scale=1.3,
        slab_style="spacefill",
        slab_colors={"O": ("#D8382E", "#EDB7AF", 0.55), "Ti": ("#A3A9B4", None, 0)},
        bond_pairs={("O", "Ti"), ("H", "O"), ("O", "Ru")},
        slab_radius={"Ti": 0.80, "O": 1.00},
    ),
    "stm-au111": dict(
        CAM, az=50, width=41, shift=(-0.03, -0.07), ads_scale=1.1,
        slab_style="spacefill",
        slab_colors={"Au": ("#E2B23A", None, 0)}, slab_desat_scale=0.2,
        bond_pairs={("Au", "C")},
        slab_radius={"Au": 1.44},
        tip=True,
    ),
    "re-graphene": dict(
        CAM, az=24, width=21, shift=(0.0, -0.02),
        slab_style="ballstick",
        slab_colors={"C": ("#3A3F47", "#C2C7CE", 0.74)},
        slab_bs_radius={"C": 0.25}, slab_bond_r=0.22,
        bond_pairs=set(), ads_scale=1.1,
        under_body=True, body_top=-0.05, body_color="#A9AEB6", body_depth=0.5,
    ),
    "hfa-ice": dict(
        CAM, az=22, width=27, shift=(0.0, -0.02),
        slab_style="ballstick",
        slab_colors={"O": ("#D8382E", "#E7EEF3", 0.40), "H": ("#F2F2F2", "#F6FAFC", 0.5)},
        slab_bs_radius={"O": 0.60, "H": 0.32}, slab_bond_r=0.18,
        bond_pairs=set(),
        under_body=True, body_top=-1.62, body_color="#DCE9F1", hbonds=True,
        depth_tint=("#DCE9F1", -0.4, -1.0, 0.30), ads_scale=1.15, slab_no_shadow=True,
    ),
    # gas phase, no surface: OH taking an H atom from HFC-134a, in air
    "atmos-oh": dict(
        el=0, fov=34, az=0, width=13, shift=(0.0, 0.0), ads_scale=1.0,
        slab_style="ballstick", slab_colors={}, bond_pairs=set(),
        aperture=1.0,
    ),
}

WARM = "#d9711f"

# ---------------------------------------------------------------- treatments
TREAT = {
    "T1": dict(  # glossy studio
        desat_slab=0.0, lift_slab=0.0,
        finish="ambient 0 diffuse 0.68 specular 0.60 roughness 0.004 brilliance 1.3",
        finish_metal=("ambient 0 diffuse 0.60 specular 0.75 roughness 0.008 metallic 0.85 "
                      "brilliance 2.0 reflection { 0.06, 0.22 metallic 0.9 }"),
        finish_tip=("ambient 0 diffuse 0.80 specular 0.9 roughness 0.003 metallic 0.7 "
                    "brilliance 1.2 reflection { 0.12, 0.25 metallic 0.7 }"),
        finish_slab="ambient 0 diffuse 0.72 specular 0.35 roughness 0.006 brilliance 1.2",
        key=1.10, key_size=45, fill=0.20, sky=(0.50, 0.46), rad_bright=1.0, back=0.30,
    ),
    "T2": dict(  # matte editorial
        desat_slab=0.45, lift_slab=0.32,
        finish="ambient 0 diffuse 0.86 specular 0.10 roughness 0.045 brilliance 1.0",
        finish_metal=("ambient 0 diffuse 0.80 specular 0.25 roughness 0.035 metallic 0.6 "
                      "brilliance 1.3"),
        finish_tip=("ambient 0 emission 0.10 diffuse 0.95 specular 0.35 roughness 0.03 metallic 0.5 "
                    "brilliance 1.0"),
        finish_slab="ambient 0 diffuse 0.86 specular 0.06 roughness 0.06 brilliance 1.0",
        key=0.70, key_size=90, fill=0.14, sky=(0.74, 0.68), rad_bright=1.0, back=0.0,
    ),
}
TREAT["T4"] = dict(TREAT["T2"], dof=True)  # matte + focal blur
# the same for a dark page: a cool rim light from behind lifts dark atoms off the ground
TREAT["T4d"] = dict(TREAT["T4"], back=0.85, key=0.78, cpk={"C": "#5B6370", "N": "#4C82E6"})

METALS = {"Au", "Ru", "W", "Re", "Pt"}


def color_for(sym, role, scene, tr):
    base = tr.get("cpk", {}).get(sym, CPK[sym])
    if role == "slab" and sym in scene["slab_colors"]:
        h, h2, t = scene["slab_colors"][sym]
        c = hex2srgb(h) if h2 is None else mix(h, h2, t)
        k = scene.get("slab_desat_scale", 1.0)
        return desat(c, tr["desat_slab"] * k, tr["lift_slab"] * k)
    return hex2srgb(base)


def textures(atoms, scene, tr, mask=False):
    """Return a texture name per atom and the #declare block.
    Optional scene['depth_tint'] = (hex, z0, z1, max): slab atoms below z0 are
    tinted progressively towards `hex` (reads as looking into the crystal)."""
    sym = atoms.get_chemical_symbols()
    role = atoms.arrays["role"]
    z = atoms.positions[:, 2]
    dt = scene.get("depth_tint")
    decl, names = {}, []
    for s, r, zz in zip(sym, role, z):
        lvl = 0
        if dt and r == "slab":
            lvl = int(np.clip(round((dt[1] - zz) / (dt[1] - dt[2]) * 6), 0, 6))
        key = f"{s}_{r}" + (f"_{lvl}" if lvl else "")
        if key not in decl:
            if mask:
                v = {"slab": "<1,0,0>", "gas": "<0,0,0>"}.get(r, "<0,0,1>")
                decl[key] = ("texture { pigment { rgb %s } finish { ambient 0 emission 1 diffuse 0 } }" % v)
            else:
                c = color_for(s, r, scene, tr)
                if lvl:
                    t = dt[3] * (lvl / 6) ** 0.8
                    c = (1 - t) * c + t * hex2srgb(dt[0])
                if r == "slab":
                    fin = tr["finish_metal"] if s in METALS else tr["finish_slab"]
                else:
                    fin = tr["finish_metal"] if s in METALS else tr["finish"]
                decl[key] = "texture { pigment { %s } finish { %s } }" % (rgb(c), fin)
        names.append("T_" + key)
    block = "\n".join(f"#declare T_{k} = {v}" for k, v in decl.items())
    return names, block


def radii(atoms, scene):
    out = []
    for s, r in zip(atoms.get_chemical_symbols(), atoms.arrays["role"]):
        if r == "slab":
            if scene["slab_style"] == "spacefill":
                out.append(scene.get("slab_radius", SF_RADIUS).get(s, SF_RADIUS.get(s, 1.0)))
            else:
                out.append(scene.get("slab_bs_radius", {}).get(s, BS_RADIUS[s]))
        elif r == "clus":
            out.append(SF_RADIUS[s])
        else:
            out.append(BS_RADIUS[s] * scene.get("ads_scale", 1.0))
    return np.array(out)


def bonds(atoms, scene):
    sym = atoms.get_chemical_symbols()
    role = atoms.arrays["role"]
    pos = atoms.positions
    rc = np.array([covalent_radii[atomic_numbers[s]] for s in sym])
    t = cKDTree(pos)
    out = []
    for i, j in t.query_pairs(3.0):
        d = np.linalg.norm(pos[i] - pos[j])
        if d > 1.17 * (rc[i] + rc[j]):
            continue
        ri, rj = role[i], role[j]
        bs = ("ads", "gas")
        if ri in bs and rj in bs:
            # within one molecule only (adsorbate pieces are never closer than bonds)
            out.append((i, j))
        elif ri == rj == "slab" and scene["slab_style"] == "ballstick":
            out.append((i, j))
        elif (ri in bs) != (rj in bs) and tuple(sorted((sym[i], sym[j]))) in {
                tuple(sorted(p)) for p in scene["bond_pairs"]}:
            if "gas" in (ri, rj):
                continue
            out.append((i, j))
    return out


def hbond_objects(atoms, scene, tr, mask):
    """Thin dashed hydrogen bonds O-H...O (slab-slab pale, adsorbate-slab grey)."""
    sym = np.array(atoms.get_chemical_symbols())
    role = atoms.arrays["role"]
    pos = atoms.positions
    t = cKDTree(pos)
    out = []
    col_lat = rgb(desat(hex2srgb(scene.get("hbond_color", "#B9D3E2")), tr["desat_slab"] * 0.5, tr["lift_slab"]))
    col_ads = rgb(hex2srgb("#8A9099"))
    for i, j in t.query_pairs(2.15):
        a, b = (i, j) if sym[i] == "H" else (j, i)
        if sym[a] != "H" or sym[b] not in ("O", "F", "N"):
            continue
        d = np.linalg.norm(pos[a] - pos[b])
        if d < 1.55:
            continue
        both_slab = role[a] == role[b] == "slab"
        if not both_slab and "gas" in (role[a], role[b]):
            continue
        if mask:
            tex = "texture { pigment { rgb %s } finish { ambient 0 emission 1 diffuse 0 } }" % ("<1,0,0>" if both_slab else "<0,0,1>")
        else:
            tex = "texture { pigment { %s } finish { %s } }" % (col_lat if both_slab else col_ads, tr["finish_slab"])
        u = (pos[b] - pos[a]) / d
        # dashes, leaving a gap at both atoms
        r = 0.055 if both_slab else 0.07
        start, end = 0.30, d - 0.45
        n = max(2, int(round((end - start) / 0.30)))
        seg = (end - start) / n
        dashes = []
        for k in range(n):
            p0 = pos[a] + u * (start + k * seg)
            p1 = pos[a] + u * (start + k * seg + seg * 0.55)
            dashes.append(f"cylinder {{ {P(p0)}, {P(p1)}, {r} }}")
        out.append("union { " + " ".join(dashes) + f" {tex} no_shadow }}")
    return "\n".join(out)


def partial_bonds(atoms, rad, pairs, tr):
    """Bonds being made or broken: short warm dashes between the two spheres."""
    col = rgb(hex2srgb(WARM))
    tex = "texture { pigment { %s } finish { %s } }" % (col, tr["finish"])
    out = []
    for i, j in pairs:
        a, b = atoms.positions[i], atoms.positions[j]
        d = np.linalg.norm(b - a)
        u = (b - a) / d
        start, end = rad[i] * 0.85, d - rad[j] * 0.85
        n = 3
        seg = (end - start) / n
        dashes = [f"cylinder {{ {P(a + u * (start + k * seg + seg * 0.18))}, "
                  f"{P(a + u * (start + k * seg + seg * 0.82))}, 0.105 }}" for k in range(n)]
        out.append("union { " + " ".join(dashes) + f" {tex} }}")
    return "\n".join(out)


def glow(p, r=1.05):
    """Soft warm glow around the atom in transit."""
    c = srgb2lin(hex2srgb(WARM))
    return f"""// glow on the transferring atom
sphere {{ <0,0,0>, 1 hollow no_shadow
  texture {{ pigment {{ rgbt 1 }} }}
  interior {{ media {{ emission rgb <{c[0]*0.9:.3f},{c[1]*0.9:.3f},{c[2]*0.9:.3f}>
      density {{ spherical poly_wave 2.0 color_map {{ [0 rgb 0] [1 rgb 1] }} }}
      samples 12 method 3 }} }}
  scale {r:.3f} translate {P(p)} }}
"""


def P(v):
    """model (x, y, z) -> POV <x, z, y>"""
    return "<%.4f,%.4f,%.4f>" % (v[0], v[2], v[1])


def camera_setup(scene, meta, W, H):
    focus = np.array(meta["focus"], float)
    az, el = np.radians(scene["az"]), np.radians(scene["el"])
    fov = np.radians(scene["fov"])
    dist = scene["width"] / 2 / np.tan(fov / 2)
    # view direction (model coords, z up): camera sits at -y rotated by az
    d = np.array([np.sin(az) * np.cos(el), -np.cos(az) * np.cos(el), np.sin(el)])
    # shift the look-at point so that the focus lands at the requested offset
    right = np.array([np.cos(az), np.sin(az), 0.0])
    upv = np.cross(right, -d)
    upv /= np.linalg.norm(upv)
    sx, sy = scene["shift"]
    look = focus - right * sx * scene["width"] - upv * sy * scene["width"] * H / W
    loc = look + dist * d
    return loc, look, fov, dist, d, right, upv


def tip_atoms(apex, layers=16, half=34.0, r0=0.2, d=2.74, half2=23.0, k2=3):
    """Atomistic STM tip: close-packed layers stacked ABC along the tip axis,
    each cut to a disc whose radius grows with the cone half-angle, so the tip
    narrows layer by layer to a single apex atom (1, 3, 6, 7 atoms); above the
    first few layers the shank widens more slowly."""
    dz = d * np.sqrt(2.0 / 3.0)
    a1 = np.array([d, 0.0])
    a2 = np.array([d / 2, d * np.sqrt(3) / 2])
    shift = [np.zeros(2), (a1 + a2) / 3, 2 * (a1 + a2) / 3]
    t = np.tan(np.radians(half))
    t2 = np.tan(np.radians(half2))
    out = []
    n = int(layers * 1.2 * t * dz / d) + 4
    for k in range(layers):
        # sharp atomic end (1, 3, 6, 7 atoms), then a more slender shank
        R = r0 + min(k, k2) * dz * t + max(k - k2, 0) * dz * t2
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                p = i * a1 + j * a2 + shift[k % 3]
                if np.hypot(*p) <= R + 1e-6:
                    out.append(apex + [p[0], p[1], k * dz])
    return np.array(out)


def tip_objects(meta, tr, mask):
    """Tungsten tip built from atoms, ending in one apex atom over the target."""
    apex = np.array(meta["tip_apex"])
    pts = tip_atoms(apex)
    if mask:
        tex = "texture { pigment { rgb <0,1,0> } finish { ambient 0 emission 1 diffuse 0 } }"
    else:
        tex = "texture { pigment { %s } finish { %s } }" % (rgb(hex2srgb(CPK["W"])), tr["finish_tip"])
    s = ["// STM tip (%d atoms)" % len(pts), "#declare TipTex = " + tex, "union {"]
    for p in pts:
        s.append("  sphere { %s, %.3f }" % (P(p), SF_RADIUS["W"] * 0.97))
    s.append("  texture { TipTex } no_shadow }")
    return "\n".join(s)


def tunnel_cue(meta):
    apex = np.array(meta["tip_apex"])
    tgt = np.array(meta["tip_target"])
    a = apex - [0, 0, 1.2]
    b = tgt + [0, 0, 0.2]
    c = srgb2lin(hex2srgb(ACCENT))
    L = np.linalg.norm(a - b)
    # glowing column: emission media with a radial falloff, slightly flared
    return f"""// tunnelling cue
cylinder {{ <0,0,0>, <0,1,0>, 1 hollow no_shadow
  texture {{ pigment {{ rgbt 1 }} }}
  interior {{ media {{ emission rgb <{c[0]*1.1:.3f},{c[1]*1.1:.3f},{c[2]*1.1:.3f}>
      density {{ cylindrical poly_wave 2.2 color_map {{ [0 rgb 0] [1 rgb 1] }} }}
      samples 12 method 3 }} }}
  scale <1.05, {L:.3f}, 1.05> translate {P(b)} }}
"""


def write_pov(name, tname, W, H, preview=False, mask=False):
    scene = SCENES[name]
    tr = TREAT[tname]
    atoms = read(os.path.join(HERE, "structures", f"{name}.xyz"))
    meta = json.load(open(os.path.join(HERE, "structures", f"{name}.json")))
    loc, look, fov, dist, d, right, upv = camera_setup(scene, meta, W, H)

    # cull atoms well outside the view (keeps parse/render fast)
    pos = atoms.positions
    rel = pos - loc
    depth = rel @ (-d)
    xs = rel @ right / (depth * np.tan(fov / 2))
    ys = rel @ upv / (depth * np.tan(fov / 2) * H / W)
    keep = (np.abs(xs) < 1.25) & (np.abs(ys) < 1.35) & (depth > 0)
    if scene.get("under_body"):
        keep &= pos[:, 2] > scene["body_top"] - 1.2
    atoms = atoms[keep]

    # indices in meta refer to the uncut model: remap them after culling
    old_idx = np.nonzero(keep)[0]
    remap = {int(o): n for n, o in enumerate(old_idx)}
    partial = [(remap[a], remap[b]) for a, b in meta.get("partial", []) if a in remap and b in remap]
    rad = radii(atoms, scene)
    names, tex_block = textures(atoms, scene, tr, mask)
    bl = [bp for bp in bonds(atoms, scene) if tuple(sorted(bp)) not in {tuple(sorted(q)) for q in partial}]
    L = []
    L.append('#version 3.7;\n#include "colors.inc"')
    if mask:
        L.append("global_settings { assumed_gamma 1.0 }")
    else:
        cnt, err, pre = (60, 1.0, 0.02) if preview else (180, 0.45, 0.006)
        L.append(f"""global_settings {{ assumed_gamma 1.0 max_trace_level 5 adc_bailout 0.005
  radiosity {{ pretrace_start 0.08 pretrace_end {pre} count {cnt} error_bound {err}
    recursion_limit 2 nearest_count 10 low_error_factor 0.5 gray_threshold 0
    minimum_reuse 0.012 brightness {tr['rad_bright']} normal on adc_bailout 0.01 }} }}""")
        z, h = tr["sky"]
        L.append(f"""sky_sphere {{ pigment {{ gradient y color_map {{
  [0.0 rgbt <{h*0.55:.3f},{h*0.55:.3f},{h*0.58:.3f},1>]
  [0.5 rgbt <{h:.3f},{h:.3f},{h*1.03:.3f},1>]
  [1.0 rgbt <{z:.3f},{z*1.01:.3f},{z*1.05:.3f},1>] }} }} }}""")
    # camera
    aspect = W / H
    cam = f"camera {{ perspective location {P(loc)} look_at {P(look)} right x*{aspect:.4f} up y angle {np.degrees(fov):.3f}"
    if tr.get("dof") and not mask:
        focal = np.array(meta["focus"])
        cam += f"\n  focal_point {P(focal)} aperture {scene.get('aperture', 1.4)} blur_samples {6 if preview else 28} confidence 0.92 variance 1/1500"
    L.append(cam + " }")
    if not mask:
        # key light: upper left, in front of the scene relative to the camera
        az = np.radians(scene["az"])
        def light_dir(daz, el):
            a = az + np.radians(daz)
            e = np.radians(el)
            return np.array([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)])
        kd = light_dir(-40, 62)
        kp = look + 400 * kd
        s = tr["key_size"]
        n = 5 if preview else 7
        L.append(f"light_source {{ {P(kp)} color rgb {tr['key']:.3f} area_light <{s},0,0>, <0,0,{s}>, {n}, {n} adaptive 1 jitter circular orient }}")
        fd = light_dir(60, 25)
        L.append(f"light_source {{ {P(look + 400 * fd)} color rgb {tr['fill']:.3f} shadowless }}")
        if tr["back"] > 0:
            bd = light_dir(170, 35)
            L.append(f"light_source {{ {P(look + 400 * bd)} color rgb {tr['back']:.3f} shadowless }}")
    L.append(tex_block)
    # atoms
    for p, r, t in zip(atoms.positions, rad, names):
        ns = " no_shadow" if (t.endswith("_gas") or (scene.get("slab_no_shadow") and "_slab" in t)) else ""
        L.append(f"sphere {{ {P(p)}, {r:.3f} texture {{ {t} }}{ns} }}")
    # bonds: split colour at the visible midpoint between the two spheres
    role = atoms.arrays["role"]
    for i, j in bl:
        a, b = atoms.positions[i], atoms.positions[j]
        br = (scene.get("slab_bond_r", BOND_R) if role[i] == role[j] == "slab"
              else BOND_R * scene.get("ads_scale", 1.0))
        if atoms[i].symbol == "H" or atoms[j].symbol == "H":
            br *= 0.85
        v = b - a
        dl = np.linalg.norm(v)
        u = v / dl
        # midpoint on the visible part of the stick
        ra, rb = rad[i], rad[j]
        m = a + u * (ra + (dl - ra - rb) / 2)
        ns = " no_shadow" if (names[i].endswith("_gas") or (scene.get("slab_no_shadow") and "_slab" in names[i])) else ""
        if names[i] == names[j]:
            L.append(f"cylinder {{ {P(a)}, {P(b)}, {br:.3f} texture {{ {names[i]} }}{ns} }}")
        else:
            L.append(f"cylinder {{ {P(a)}, {P(m)}, {br:.3f} texture {{ {names[i]} }}{ns} }}")
            L.append(f"cylinder {{ {P(m)}, {P(b)}, {br:.3f} texture {{ {names[j]} }}{ns} }}")
    if scene.get("hbonds"):
        L.append(hbond_objects(atoms, scene, tr, mask))
    if partial and not mask:
        L.append(partial_bonds(atoms, rad, partial, tr))
    if "glow" in meta and not mask and meta["glow"] in remap:
        L.append(glow(atoms.positions[remap[meta["glow"]]]))
    if scene.get("under_body"):
        # opaque body under the top bilayer so the background never shows through
        sl = atoms.positions[role == "slab"]
        zt = scene["body_top"]
        col = desat(hex2srgb(scene["body_color"]), tr["desat_slab"] * 0.3, tr["lift_slab"] * 0.3)
        tex = ("texture { pigment { rgb <1,0,0> } finish { ambient 0 emission 1 diffuse 0 } }" if mask else
               "texture { pigment { %s } finish { %s } }" % (rgb(col), tr["finish_slab"]))
        lo = sl.min(0) - [2, 2, 0]
        hi = sl.max(0) + [2, 2, 0]
        L.append(f"box {{ <{lo[0]:.3f},{zt - scene.get('body_depth', 8.0):.3f},{lo[1]:.3f}>, <{hi[0]:.3f},{zt:.3f},{hi[1]:.3f}> {tex} }}")
    if scene.get("tip"):
        L.append(tip_objects(meta, tr, mask))
        if not mask and scene.get("cue", True):
            L.append(tunnel_cue(meta))
    suffix = "mask" if mask else tname
    path = os.path.join(POV, f"{name}-{suffix}.pov")
    with open(path, "w") as f:
        f.write("\n".join(L) + "\n")
    return path, len(atoms), len(bl)


def run(pov, out, W, H, threads, preview=False, mask=False):
    aa = "+A0.08 +AM2 +R2" if not preview else "+A0.2 +AM1"
    if mask:
        aa = "+A0.05 +AM2 +R3"
    cmd = ["povray", f"+I{pov}", f"+O{out}", f"+W{W}", f"+H{H}", "+UA", "+FN",
           "-D", "+Q11" if not mask else "+Q3", f"+WT{threads}"] + aa.split()
    if mask:
        cmd.append("-UA")  # opaque mask, background black
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    dt = time.time() - t0
    if r.returncode != 0:
        print(r.stderr[-2000:])
    return dt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-s", "--scenes", default=",".join(SCENES))
    ap.add_argument("-t", "--treat", default="T1,T2,mask")
    ap.add_argument("--size", default="1600x1000")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("-j", "--jobs", type=int, default=2)
    ap.add_argument("--suffix", default="")
    a = ap.parse_args()
    W, H = map(int, a.size.split("x"))
    if a.preview and a.size == "1600x1000":
        W, H = 800, 500
    jobs = []
    for s in a.scenes.split(","):
        for t in a.treat.split(","):
            mask = t == "mask"
            pov, n, nb = write_pov(s, "T2" if mask else t, W, H, a.preview, mask)
            out = os.path.join(RAW, f"{s}-{t}{a.suffix}.png")
            jobs.append((s, t, pov, out, mask, n, nb))
    threads = max(1, 4 // a.jobs)
    log = {}

    def go(job):
        s, t, pov, out, mask, n, nb = job
        dt = run(pov, out, W, H, threads, a.preview, mask)
        print(f"{s:12s} {t:5s} {n:5d} atoms {nb:5d} bonds  {dt:6.1f} s  -> {os.path.relpath(out, HERE)}", flush=True)
        log[f"{s}-{t}"] = round(dt, 1)

    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(go, jobs))
    lp = os.path.join(RAW, "times.json")
    old = json.load(open(lp)) if os.path.exists(lp) else {}
    if not a.preview:
        old.update(log)
        json.dump(old, open(lp, "w"), indent=1)


if __name__ == "__main__":
    main()
