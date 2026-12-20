#!/usr/bin/env python3
"""molrender: consistent, publication-style molecule renders for the website.

One camera and lighting rig, a handful of style presets, a fixed angstrom-to-
pixel scale so that every molecule on the site is drawn at the same size.

Raster styles go through POV-Ray 3.7 (transparent PNG, 2x display size);
the vector styles write self-contained SVG that can be inlined in HTML and
follows light/dark mode through CSS custom properties.

Library use
-----------
    from molrender import Molecule, render
    mol = Molecule.from_smiles("OC(=O)C(F)(F)F", name="tfa")
    render(mol, "glossy", "tfa.png")            # PNG, 80 px per angstrom
    render(mol, "svg", "tfa.svg")               # inline-able SVG

Command line
------------
    python3 molrender.py --smiles "FCC(F)(F)F" --style glossy -o hfc.png
    python3 molrender.py --xyz re.xyz --style matte --ppa 100 -o re.png
    python3 molrender.py --list-styles

Styles: glossy, matte, licorice, vdw (POV-Ray); svg, illustrative (vector).
"""

from __future__ import annotations

import argparse
import io
import math
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

# ---------------------------------------------------------------------------
# Element data
# ---------------------------------------------------------------------------

# Shared refined CPK table (same as the surface-scene renders).
ELEMENT_COLORS = {
    "H": "#F2F2F2", "C": "#3A3F47", "N": "#3466C9", "O": "#D8382E",
    "F": "#8BCB5E", "Cl": "#3FB34F", "S": "#E8C547", "P": "#F08A24",
    "Au": "#E2B23A", "Ru": "#2C8C88", "Re": "#4E7BA6", "Ti": "#A3A9B4",
    "Fe": "#D7772E", "Co": "#E28CA0", "Pt": "#C9CDD6", "W": "#8A93A3",
    "Ni": "#50A070", "B": "#F0A0A0", "Br": "#A6412E", "I": "#7A3F9E",
    "Si": "#C8B48C", "Cu": "#C8783C", "Pd": "#4A7FA0", "Ir": "#3A6E9A",
}
DEFAULT_COLOR = "#C060C0"

# Ball-and-stick radii (angstrom). Roughly 0.2-0.25 x vdW for light atoms,
# metals a little larger so the coordination centre reads first.
BALL_RADII = {
    "H": 0.20, "C": 0.33, "N": 0.32, "O": 0.31, "F": 0.29, "Cl": 0.40,
    "S": 0.41, "P": 0.41, "B": 0.32, "Si": 0.42, "Br": 0.43, "I": 0.47,
    "Re": 0.50, "Fe": 0.44, "Ru": 0.47, "Au": 0.49, "Pt": 0.47, "Ti": 0.45,
    "Co": 0.43, "W": 0.49, "Ni": 0.42, "Cu": 0.43, "Pd": 0.46, "Ir": 0.48,
}

# Van der Waals radii (Bondi; H 1.20; metals: compromise values that keep the
# metal visible without swallowing the ligands).
VDW_RADII = {
    "H": 1.20, "C": 1.70, "N": 1.55, "O": 1.52, "F": 1.47, "Cl": 1.75,
    "S": 1.80, "P": 1.80, "B": 1.92, "Si": 2.10, "Br": 1.85, "I": 1.98,
    "Re": 2.05, "Fe": 1.95, "Ru": 2.00, "Au": 1.66, "Pt": 1.75, "Ti": 2.00,
    "Co": 1.92, "W": 2.10, "Ni": 1.63, "Cu": 1.40, "Pd": 1.63, "Ir": 2.00,
}

# Covalent radii (Cordero 2008) for bond perception from bare coordinates.
COVALENT_RADII = {
    "H": 0.31, "C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57, "Cl": 1.02,
    "S": 1.05, "P": 1.07, "B": 0.84, "Si": 1.11, "Br": 1.20, "I": 1.39,
    "Re": 1.51, "Fe": 1.32, "Ru": 1.46, "Au": 1.36, "Pt": 1.36, "Ti": 1.60,
    "Co": 1.26, "W": 1.62, "Ni": 1.24, "Cu": 1.32, "Pd": 1.39, "Ir": 1.41,
}

METALS = {"Re", "Fe", "Ru", "Au", "Pt", "Ti", "Co", "W", "Ni", "Cu", "Pd", "Ir"}

ATOMIC_MASS = {"H": 1.0, "C": 12.0, "N": 14.0, "O": 16.0, "F": 19.0, "Cl": 35.5,
               "S": 32.1, "P": 31.0, "Re": 186.2, "Fe": 55.8}


def hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb_hex(c) -> str:
    return "#" + "".join(f"{int(round(max(0, min(1, v)) * 255)):02x}" for v in c)


def mix(c1, c2, t):
    return tuple(a + (b - a) * t for a, b in zip(c1, c2))


def tint(c, t):   # towards white
    return mix(c, (1, 1, 1), t)


def shade(c, t):  # towards black
    return mix(c, (0, 0, 0), t)


def _hls_adjust(c, dl=0.0, ds=1.0):
    import colorsys
    h, l, s = colorsys.rgb_to_hls(*c)
    return colorsys.hls_to_rgb(h, max(0, min(1, l + dl)), max(0, min(1, s * ds)))


# ---------------------------------------------------------------------------
# Molecule container
# ---------------------------------------------------------------------------

@dataclass
class Molecule:
    name: str
    symbols: list
    coords: np.ndarray                    # (N, 3), angstrom
    bonds: list = field(default_factory=list)   # (i, j, order)

    # -- constructors ------------------------------------------------------
    @classmethod
    def from_smiles(cls, smiles: str, name: str = "mol", seed: int = 11,
                    n_conf: int = 12, ff: str = "MMFF") -> "Molecule":
        from rdkit import Chem
        from rdkit.Chem import AllChem
        m = Chem.AddHs(Chem.MolFromSmiles(smiles))
        p = AllChem.ETKDGv3()
        p.randomSeed = seed
        cids = list(AllChem.EmbedMultipleConfs(m, numConfs=n_conf, params=p))
        if not cids:
            raise RuntimeError(f"RDKit could not embed {smiles}")
        if ff.upper() == "MMFF" and AllChem.MMFFHasAllMoleculeParams(m):
            res = AllChem.MMFFOptimizeMoleculeConfs(m, maxIters=5000)
        else:
            res = AllChem.UFFOptimizeMoleculeConfs(m, maxIters=5000)
        energies = [e for (_, e) in res]
        best = cids[int(np.argmin(energies))]
        conf = m.GetConformer(best)
        xyz = np.array([list(conf.GetAtomPosition(i)) for i in range(m.GetNumAtoms())])
        syms = [a.GetSymbol() for a in m.GetAtoms()]
        bonds = [(b.GetBeginAtomIdx(), b.GetEndAtomIdx(), b.GetBondTypeAsDouble())
                 for b in m.GetBonds()]
        return cls(name, syms, xyz, bonds)

    @classmethod
    def from_xyz(cls, path_or_text: str, name: str | None = None,
                 bonds=None) -> "Molecule":
        text = path_or_text
        if os.path.exists(path_or_text):
            with open(path_or_text) as fh:
                text = fh.read()
            name = name or os.path.splitext(os.path.basename(path_or_text))[0]
        lines = [l for l in text.strip().splitlines()]
        try:
            n = int(lines[0].split()[0])
            body = lines[2:2 + n]
        except ValueError:
            body = lines
        syms, xyz = [], []
        for l in body:
            parts = l.split()
            if len(parts) < 4:
                continue
            syms.append(parts[0].capitalize() if len(parts[0]) < 3 else parts[0])
            xyz.append([float(v) for v in parts[1:4]])
        mol = cls(name or "mol", syms, np.array(xyz), [])
        mol.bonds = bonds if bonds is not None else perceive_bonds(syms, mol.coords)
        return mol

    @classmethod
    def from_arrays(cls, symbols, coords, name="mol", bonds=None):
        coords = np.asarray(coords, float)
        return cls(name, list(symbols), coords,
                   bonds if bonds is not None else perceive_bonds(symbols, coords))

    def to_xyz(self) -> str:
        out = [str(len(self.symbols)), self.name]
        for s, (x, y, z) in zip(self.symbols, self.coords):
            out.append(f"{s:<2s} {x:12.6f} {y:12.6f} {z:12.6f}")
        return "\n".join(out) + "\n"


def perceive_bonds(symbols, coords, tol=0.40):
    bonds = []
    n = len(symbols)
    for i in range(n):
        for j in range(i + 1, n):
            ri = COVALENT_RADII.get(symbols[i], 1.5)
            rj = COVALENT_RADII.get(symbols[j], 1.5)
            d = np.linalg.norm(coords[i] - coords[j])
            if 0.4 < d < ri + rj + tol:
                if symbols[i] == "H" and symbols[j] == "H":
                    continue
                bonds.append((i, j, 1.0))
    return bonds


# ---------------------------------------------------------------------------
# Orientation
# ---------------------------------------------------------------------------

def rot_x(a):
    a = math.radians(a); c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(a):
    a = math.radians(a); c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(a):
    a = math.radians(a); c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def principal_frame(mol: Molecule):
    """Centre on the (H-down-weighted) centroid and rotate so the largest
    spread runs along x, the next along y, the smallest along the view axis z
    (x right, y up, z towards the viewer)."""
    w = np.array([0.35 if s == "H" else 1.0 for s in mol.symbols])
    c = (mol.coords * w[:, None]).sum(0) / w.sum()
    X = mol.coords - c
    cov = (X * w[:, None]).T @ X / w.sum()
    vals, vecs = np.linalg.eigh(cov)
    order = np.argsort(vals)[::-1]
    R = vecs[:, order].T
    if np.linalg.det(R) < 0:
        R[2] *= -1
    return c, R


def _view_score(P, radii, bonds, lengths):
    """Lower is better: projected atom overlap + foreshortened bonds."""
    xy = P[:, :2]
    d = np.sqrt(((xy[:, None, :] - xy[None, :, :]) ** 2).sum(-1))
    rr = (radii[:, None] + radii[None, :]) * 1.35
    ov = np.clip(rr - d, 0, None) / np.minimum(radii[:, None], radii[None, :])
    np.fill_diagonal(ov, 0)
    pen = 0.5 * (ov ** 2).sum()
    for (i, j, _), L in zip(bonds, lengths):
        f = np.linalg.norm(xy[i] - xy[j]) / L
        pen += 6.0 * max(0.0, 0.62 - f) ** 2
    return pen


PERMS = {
    "xyz": np.eye(3),
    "yzx": np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]], float),
    "zxy": np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]], float),
    # x -> left, z -> up, y -> towards viewer (complexes built with the
    # chelate along +x and the axial ligands along z)
    "chelate-left": np.array([[-1, 0, 0], [0, 0, 1], [0, 1, 0]], float),
}


def auto_orient(mol: Molecule, radii, tilt=(-18.0, 14.0), search=True,
                extra=None, flip=None, pca=True, base="xyz"):
    """Return (centre, R) with oriented = (coords - centre) @ R.T.

    tilt   preferred (about-x, about-y) tilt in degrees after the broadside
           principal-axis view; negative x-tilt = seen slightly from above.
    search grid-search tilts and 180-degree flips for minimal overlap.
    extra  optional (rx, ry, rz) degrees applied last (manual fine-tuning).
    flip   force one of 'none','x','y','z' instead of searching flips.
    pca    False: keep the molecule's own frame (permuted by `base`) instead
           of the principal axes, for hand-built complexes with a natural
           "chemist's view".
    """
    if pca:
        c, R0 = principal_frame(mol)
    else:
        w = np.array([0.35 if s == "H" else 1.0 for s in mol.symbols])
        c = (mol.coords * w[:, None]).sum(0) / w.sum()
        R0 = PERMS[base] if isinstance(base, str) else np.asarray(base, float)
    Y = (mol.coords - c) @ R0.T
    radii = np.asarray(radii)
    lengths = [np.linalg.norm(mol.coords[i] - mol.coords[j]) for i, j, _ in mol.bonds]
    flips = {"none": np.eye(3), "x": rot_x(180), "y": rot_y(180), "z": rot_z(180)}
    flip_keys = [flip] if flip else list(flips)
    best = None
    if search:
        tx, ty = tilt
        for fk in flip_keys:
            F = flips[fk]
            for rx in range(-45, 46, 5):
                for ry in range(-45, 46, 5):
                    R = rot_y(ry) @ rot_x(rx) @ F
                    P = Y @ R.T
                    s = _view_score(P, radii, mol.bonds, lengths)
                    s += 0.0016 * ((rx - tx) ** 2 + (ry - ty) ** 2)
                    s += 0.02 * (fk != "none")
                    if best is None or s < best[0]:
                        best = (s, R)
        R = best[1]
    else:
        F = flips[flip or "none"]
        R = rot_y(tilt[1]) @ rot_x(tilt[0]) @ F
    if extra is not None:
        rx, ry, rz = extra
        R = rot_z(rz) @ rot_y(ry) @ rot_x(rx) @ R
    R = R @ R0
    # re-centre on the projected bounding box so the crop is symmetric
    P = (mol.coords - c) @ R.T
    return c, R


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

STYLES = {
    "glossy": dict(
        label="S1 Glossy ball-and-stick", kind="pov", atoms="ball", bond_r=0.105,
        atom_scale=1.0, rig="glossy", palette="cpk"),
    "matte": dict(
        label="S2 Matte studio", kind="pov", atoms="ball", bond_r=0.105,
        atom_scale=1.0, rig="matte", palette="matte"),
    "licorice": dict(
        label="S3 Licorice", kind="pov", atoms="stick", bond_r=0.15,
        rig="satin", palette="cpk"),
    "vdw": dict(
        label="S4 Space-filling", kind="pov", atoms="vdw", bond_r=0.0,
        atom_scale=1.0, rig="matte", palette="matte"),
    "svg": dict(
        label="S5 Vector ball-and-stick", kind="svg", atoms="ball", bond_r=0.105,
        atom_scale=1.0, palette="cpk"),
    "illustrative": dict(
        label="S6 Illustrative", kind="svg-flat", atoms="vdw", bond_r=0.0,
        atom_scale=1.0, palette="pastel"),
}


def element_rgb(sym: str, palette: str):
    c = hex_rgb(ELEMENT_COLORS.get(sym, DEFAULT_COLOR))
    if palette == "matte":
        # Satin needs slightly lighter darks and calmer saturation.
        if sym == "C":
            return hex_rgb("#4B515B")
        if sym == "H":
            return hex_rgb("#F4F4F2")
        return _hls_adjust(c, dl=0.03, ds=0.88)
    if palette == "pastel":
        if sym == "C":
            return hex_rgb("#6C7480")
        if sym == "H":
            return hex_rgb("#F7F7F5")
        return _hls_adjust(c, dl=0.10, ds=0.85)
    return c


def atom_radius(sym: str, style: dict) -> float:
    a = style["atoms"]
    if a == "ball":
        return BALL_RADII.get(sym, 0.45) * style.get("atom_scale", 1.0)
    if a == "vdw":
        return VDW_RADII.get(sym, 2.0) * style.get("atom_scale", 1.0)
    if a == "stick":
        r = style["bond_r"]
        return r * (2.0 if sym in METALS else 1.0)
    raise ValueError(a)


# ---------------------------------------------------------------------------
# Geometry helpers shared by the POV and SVG writers
# ---------------------------------------------------------------------------

def bond_split(pa, pb, ra, rb):
    """Point splitting the visible part of a bond into two equal halves."""
    d = pb - pa
    L = np.linalg.norm(d)
    u = d / L
    vis = max(L - ra - rb, 0.0)
    return pa + u * (ra + vis / 2.0)


def projected_bbox(P, radii, pad):
    lo = (P[:, :2] - radii[:, None]).min(0) - pad
    hi = (P[:, :2] + radii[:, None]).max(0) + pad
    return lo, hi


# ---------------------------------------------------------------------------
# POV-Ray writer
# ---------------------------------------------------------------------------

POV_RIGS = {
    # Studio rig shared by all molecules. Directions are given in the view
    # frame (x right, y up, z towards the viewer) and converted to POV's
    # left-handed frame by z -> -z.
    "glossy": dict(
        dome=(0.18, 0.45, 1.0), dome_emission=0.40,
        key=dict(dir=(-1.0, 1.25, 1.45), dist=60, power=1.30, size=12, n=6),
        fill=dict(dir=(1.4, -0.3, 1.0), power=0.20),
        rim=dict(dir=(0.7, 0.9, -1.7), power=0.42),
        softbox=dict(dir=(-1.0, 1.25, 1.45), dist=40, r=10, emission=4.5),
        finish=("ambient 0 diffuse 0.64 brilliance 1.35 "
                "specular 0.7 roughness 0.0032 phong 0.2 phong_size 12 "
                "reflection { 0.045, 0.22 fresnel on } conserve_energy"),
        metal_finish=("ambient 0 diffuse 0.52 brilliance 1.2 "
                      "specular 0.8 roughness 0.003 phong 0.2 phong_size 18 metallic 0.6 "
                      "reflection { 0.09, 0.3 fresnel on metallic 0.5 } conserve_energy"),
        ior=1.5,
    ),
    "satin": dict(
        dome=(0.24, 0.52, 1.0), dome_emission=0.48,
        key=dict(dir=(-1.0, 1.25, 1.45), dist=60, power=1.2, size=18, n=6),
        fill=dict(dir=(1.4, -0.3, 1.0), power=0.2),
        rim=dict(dir=(0.7, 0.9, -1.7), power=0.42),
        softbox=dict(dir=(-1.0, 1.25, 1.45), dist=40, r=11, emission=2.0),
        finish=("ambient 0 diffuse 0.68 specular 0.32 roughness 0.01 phong 0.1 phong_size 10 "
                "reflection { 0.025, 0.14 fresnel on } conserve_energy"),
        metal_finish=("ambient 0 diffuse 0.56 specular 0.5 roughness 0.006 metallic 0.5 "
                      "reflection { 0.05, 0.22 fresnel on } conserve_energy"),
        ior=1.5,
    ),
    "matte": dict(
        dome=(0.34, 0.62, 1.0), dome_emission=0.60,
        key=dict(dir=(-1.0, 1.1, 1.2), dist=55, power=0.95, size=34, n=8),
        fill=dict(dir=(1.5, 0.1, 0.9), power=0.14),
        rim=dict(dir=(0.8, 0.9, -1.6), power=0.62),
        softbox=None,
        finish="ambient 0 diffuse 0.80 brilliance 0.9 specular 0.07 roughness 0.05",
        metal_finish="ambient 0 diffuse 0.72 specular 0.16 roughness 0.03 metallic 0.4",
        ior=None,
    ),
}

RADIOSITY = {
    "draft": "pretrace_start 0.08 pretrace_end 0.01 count 60 nearest_count 5 "
             "error_bound 1.0 recursion_limit 1 low_error_factor 0.6",
    "final": "pretrace_start 0.08 pretrace_end 0.004 count 160 nearest_count 8 "
             "error_bound 0.5 recursion_limit 1 low_error_factor 0.5 always_sample off",
}


def _v(p):
    """View frame -> POV frame."""
    return f"<{p[0]:.5f},{p[1]:.5f},{-p[2]:.5f}>"


def _unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def pov_scene(mol, P, style, lo, hi, quality="final"):
    rig = POV_RIGS[style["rig"]]
    radii = np.array([atom_radius(s, style) for s in mol.symbols])
    W, H = hi - lo
    cx, cy = (lo + hi) / 2.0
    out = ["#version 3.7;",
           "global_settings { assumed_gamma 1.0 max_trace_level 6",
           f"  radiosity {{ {RADIOSITY[quality]} gray_threshold 0 minimum_reuse 0.012 "
           "brightness 1 adc_bailout 0.004 normal off media off }",
           "}",
           "background { rgbt <0,0,0,1> }",
           f"camera {{ orthographic location <{cx:.4f},{cy:.4f},-80> direction z "
           f"right x*{W:.4f} up y*{H:.4f} look_at <{cx:.4f},{cy:.4f},0> }}"]
    d0, d1, d2 = rig["dome"]
    out.append(
        "sphere { 0, 2000 hollow texture { pigment { gradient y color_map { "
        f"[0 srgb {d0}] [0.5 srgb {d1}] [1 srgb {d2}] }} scale 4000 translate -2000*y }} "
        f"finish {{ emission {rig['dome_emission']} diffuse 0 ambient 0 }} }} no_image no_shadow }}")
    k = rig["key"]
    kp = _unit(k["dir"]) * k["dist"]
    out.append(
        f"light_source {{ {_v(kp)} color rgb {k['power']} "
        f"area_light <{k['size']},0,0>,<0,{k['size']},0>,{k['n']},{k['n']} "
        "adaptive 1 jitter circular orient }")
    f = rig["fill"]
    out.append(f"light_source {{ {_v(_unit(f['dir']) * 60)} color rgb {f['power']} "
               "shadowless }")
    r = rig["rim"]
    out.append(f"light_source {{ {_v(_unit(r['dir']) * 60)} color rgb {r['power']} "
               "shadowless }")
    sb = rig.get("softbox")
    if sb:
        # Emissive panel that only shows up in reflections: the soft window
        # highlight of studio product shots.
        sp = _unit(sb["dir"]) * sb["dist"]
        out.append(
            f"disc {{ 0, z, {sb['r']} texture {{ pigment {{ spherical color_map {{ "
            "[0 rgb 0] [0.45 rgb 0.55] [1 rgb 1] }" f" scale {sb['r']} }} "
            f"finish {{ emission {sb['emission']} diffuse 0 ambient 0 }} }} "
            f"no_image no_shadow no_radiosity "
            f"Reorient_Trans(z, {_v(-_unit(sb['dir']))}) translate {_v(sp)} }}")
        out.insert(1, '#include "transforms.inc"')
    interior = f"interior {{ ior {rig['ior']} }}" if rig.get("ior") else ""
    out.append(f"#declare F_main = finish {{ {rig['finish']} }}")
    out.append(f"#declare F_metal = finish {{ {rig['metal_finish']} }}")
    pal = style["palette"]
    for s in sorted(set(mol.symbols)):
        c = element_rgb(s, pal)
        fin = "F_metal" if s in METALS else "F_main"
        out.append(f"#declare T_{s} = texture {{ pigment {{ srgb <{c[0]:.4f},{c[1]:.4f},{c[2]:.4f}> }} "
                   f"finish {{ {fin} }} }}")
    out.append("union {")
    for i, s in enumerate(mol.symbols):
        out.append(f"  sphere {{ {_v(P[i])}, {radii[i]:.4f} texture {{ T_{s} }} }}")
    br = style["bond_r"]
    if br > 0:
        for i, j, _ in mol.bonds:
            m = bond_split(P[i], P[j], radii[i], radii[j])
            for a, b in ((i, m), (j, m)):
                pa = P[a]
                if np.linalg.norm(b - pa) < 1e-4:
                    continue
                out.append(f"  cylinder {{ {_v(pa)}, {_v(b)}, {br:.4f} texture {{ T_{mol.symbols[a]} }} }}")
    out.append(f"  {interior}")
    out.append("}")
    return "\n".join(out) + "\n"


def autocrop(im: Image.Image, pad_px: int) -> Image.Image:
    a = im.getchannel("A")
    # ignore the faintest AA dust
    bbox = a.point(lambda v: 255 if v > 2 else 0).getbbox()
    if not bbox:
        return im
    l, t, r, b = bbox
    l, t = max(0, l - pad_px), max(0, t - pad_px)
    r, b = min(im.width, r + pad_px), min(im.height, b + pad_px)
    return im.crop((l, t, r, b))


def save_png(im: Image.Image, path: str, quantize: bool = False):
    if quantize:
        q = im.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        q.save(path, optimize=True)
    else:
        im.save(path, optimize=True)


def render_pov(mol, P, style, out_png, ppa=80.0, quality="final", threads=4,
               keep_pov=False, pad_px=10):
    radii = np.array([atom_radius(s, style) for s in mol.symbols])
    lo, hi = projected_bbox(P, radii, pad=0.25)
    W = int(math.ceil((hi[0] - lo[0]) * ppa))
    H = int(math.ceil((hi[1] - lo[1]) * ppa))
    hi = lo + np.array([W, H]) / ppa  # snap the frame to whole pixels
    scene = pov_scene(mol, P, style, lo, hi, quality=quality)
    tmp = tempfile.mkdtemp(prefix="molr-")
    pov = os.path.join(tmp, "scene.pov")
    raw = os.path.join(tmp, "raw.png")
    with open(pov, "w") as fh:
        fh.write(scene)
    aa = "+A0.06 +AM2 +R3 +J0.5" if quality == "final" else "+A0.2 +AM1"
    cmd = ["povray", f"+I{pov}", f"+O{raw}", f"+W{W}", f"+H{H}", "+UA", "+FN",
           *aa.split(), f"+WT{threads}", "-D", "-V", "+GA"]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True,
                       env={**os.environ, "HOME": tmp})
    dt = time.time() - t0
    if r.returncode != 0 or not os.path.exists(raw):
        raise RuntimeError(f"povray failed:\n{r.stderr[-2000:]}")
    im = Image.open(raw).convert("RGBA")
    im = autocrop(im, pad_px)
    save_png(im, out_png)
    if keep_pov:
        shutil.copy(pov, os.path.splitext(out_png)[0] + ".pov")
    shutil.rmtree(tmp, ignore_errors=True)
    return dict(seconds=dt, size=os.path.getsize(out_png), px=im.size)


# ---------------------------------------------------------------------------
# SVG writer (S5: shaded ball-and-stick; S6: flat illustrative)
# ---------------------------------------------------------------------------

LIGHT_2D = _unit((-0.62, -0.78))  # towards the light, SVG (y-down) frame


def _f(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _svg_defs_ball(prefix, symbols, palette):
    """Gradients for spheres and bonds. Carbon reads its stops from CSS
    custom properties so a page can lighten it on a dark ground."""
    d = []
    for s in sorted(set(symbols)):
        c = element_rgb(s, palette)
        hi, mid, lo, rim = tint(c, 0.50), c, shade(c, 0.42), shade(c, 0.55)
        if s == "H":
            hi, mid, lo = (1, 1, 1), hex_rgb("#ECEDEF"), hex_rgb("#A9ADB5")
        if s == "C":
            hi, mid, lo = hex_rgb("#7C838E"), hex_rgb("#3A3F47"), hex_rgb("#16191E")

        def sc(name, col):
            if s == "C":
                return f'style="stop-color:var(--mol-c-{name},{rgb_hex(col)})"'
            if s == "H":
                return f'style="stop-color:var(--mol-h-{name},{rgb_hex(col)})"'
            return f'stop-color="{rgb_hex(col)}"'
        d.append(
            f'<radialGradient id="{prefix}a{s}" cx=".5" cy=".5" r=".5" fx=".34" fy=".3">'
            f'<stop offset="0" {sc("hi", hi)}/>'
            f'<stop offset=".5" {sc("mid", mid)}/>'
            f'<stop offset=".9" {sc("lo", lo)}/>'
            f'<stop offset="1" stop-color="{rgb_hex(mix(lo, mid, 0.45))}"/></radialGradient>')
        d.append(
            f'<linearGradient id="{prefix}b{s}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" {sc("mid", mid)}/>'
            f'<stop offset=".28" {sc("hi", hi)}/>'
            f'<stop offset=".6" {sc("mid", mid)}/>'
            f'<stop offset="1" {sc("lo", lo)}/></linearGradient>')
    d.append(f'<radialGradient id="{prefix}sp"><stop offset="0" stop-color="#fff" stop-opacity=".85"/>'
             f'<stop offset=".45" stop-color="#fff" stop-opacity=".32"/>'
             f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>')
    return d


def _bond_half_path(A2, dir2, x_lo, x_hi, rb, cap_lo, cap_hi):
    """Bond half as a path in a rotated local frame (x along the bond).

    Returns (transform, d). Local +y faces away from the light, so a shared
    vertical bounding-box gradient puts the highlight on the lit side."""
    u = dir2
    v = np.array([-u[1], u[0]])
    if v @ LIGHT_2D > 0:        # top edge (local y<0) must face the light
        u, v = -u, -v
        x_lo, x_hi, cap_lo, cap_hi = -x_hi, -x_lo, cap_hi, cap_lo
    tr = (f"matrix({u[0]:.4f} {u[1]:.4f} {v[0]:.4f} {v[1]:.4f} "
          f"{_f(A2[0])} {_f(A2[1])})")
    p = [f"M{_f(x_lo)} {_f(-rb)}H{_f(x_hi)}"]
    if cap_hi > 0.05:
        p.append(f"A{_f(cap_hi)} {_f(rb)} 0 0 1 {_f(x_hi)} {_f(rb)}")
    else:
        p.append(f"V{_f(rb)}")
    p.append(f"H{_f(x_lo)}")
    if cap_lo > 0.05:
        p.append(f"A{_f(cap_lo)} {_f(rb)} 0 0 1 {_f(x_lo)} {_f(-rb)}")
    p.append("Z")
    seam = None
    if cap_lo > 0.05:
        seam = f"M{_f(x_lo)} {_f(rb)}A{_f(cap_lo)} {_f(rb)} 0 0 1 {_f(x_lo)} {_f(-rb)}"
    elif cap_hi > 0.05:
        seam = f"M{_f(x_hi)} {_f(-rb)}A{_f(cap_hi)} {_f(rb)} 0 0 1 {_f(x_hi)} {_f(rb)}"
    return tr, "".join(p), seam


def svg_ballstick(mol, P, style, ppa_display=40.0, prefix="m", fog=True,
                  title=None):
    radii = np.array([atom_radius(s, style) for s in mol.symbols])
    lo, hi = projected_bbox(P, radii, pad=0.12)
    S = ppa_display
    W, H = (hi - lo) * S

    def to2(p):
        return np.array([(p[0] - lo[0]) * S, (hi[1] - p[1]) * S])

    rb = style["bond_r"] * S
    zfront = P[:, 2].max()
    zback = P[:, 2].min()

    def fogamt(z):
        if not fog:
            return 0.0
        return float(min(0.18, 0.03 * (zfront - z)))

    # bond halves attached to each atom
    halves = {i: [] for i in range(len(mol.symbols))}
    for i, j, _ in mol.bonds:
        m = bond_split(P[i], P[j], radii[i], radii[j])
        for a, b in ((i, j), (j, i)):
            pa = P[a]
            d3 = _unit(P[b] - pa)
            d2 = np.array([d3[0], -d3[1]])       # SVG y-down
            s2 = np.linalg.norm(d2)
            if s2 < 1e-3:
                continue                          # bond straight at the viewer
            d2u = d2 / s2
            A2 = to2(pa)
            M2 = to2(m)
            x_m = (M2 - A2) @ d2u
            capr = rb * abs(d3[2]) / 1.0
            if d3[2] > 0:   # towards the viewer: drawn over the sphere
                e = math.sqrt(max(radii[a] ** 2 - style["bond_r"] ** 2, 0))
                x_e = e * S * s2
                halves[a].append(("front", (A2, d2u, x_e, x_m + 0.6, rb, capr, 0.0),
                                  (pa[2] + m[2]) / 2))
            else:           # away from the viewer: drawn under the sphere
                halves[a].append(("back", (A2, d2u, 0.0, x_m, rb, 0.0, capr),
                                  (pa[2] + m[2]) / 2))
    order = np.argsort(P[:, 2])
    body = []
    for i in order:
        s = mol.symbols[i]
        c2 = to2(P[i])
        r = radii[i] * S
        rim = rgb_hex(shade(element_rgb(s, style["palette"]), 0.55))
        fa = fogamt(P[i, 2])
        g = []
        fogs = []
        for kind, args, zb in halves[i]:
            if kind != "back":
                continue
            tr, d, _ = _bond_half_path(*args)
            g.append(f'<path transform="{tr}" d="{d}" fill="url(#{prefix}b{s})"/>')
            fb = fogamt(zb)
            if fb > 0.01:
                fogs.append(f'<path transform="{tr}" d="{d}" fill-opacity="{fb:.2f}"/>')
        g.append(f'<circle cx="{_f(c2[0])}" cy="{_f(c2[1])}" r="{_f(r)}" fill="url(#{prefix}a{s})" '
                 f'stroke="{rim}" stroke-opacity=".45" stroke-width=".6"/>')
        sx, sy = c2[0] - 0.34 * r, c2[1] - 0.38 * r
        g.append(f'<ellipse cx="{_f(sx)}" cy="{_f(sy)}" rx="{_f(0.25*r)}" ry="{_f(0.19*r)}" '
                 f'transform="rotate(-38 {_f(sx)} {_f(sy)})" fill="url(#{prefix}sp)"/>')
        if fa > 0.01:
            fogs.append(f'<circle cx="{_f(c2[0])}" cy="{_f(c2[1])}" r="{_f(r + 0.35)}" fill-opacity="{fa:.2f}"/>')
        for kind, args, zb in halves[i]:
            if kind != "front":
                continue
            tr, d, seam = _bond_half_path(*args)
            g.append(f'<path transform="{tr}" d="{d}" fill="url(#{prefix}b{s})"/>')
            if seam:   # contact shadow where the bond leaves the sphere
                g.append(f'<path transform="{tr}" d="{seam}" fill="none" stroke="#000" '
                         f'stroke-opacity=".3" stroke-width="1.1"/>')
            fb = fogamt(zb)
            if fb > 0.01:
                fogs.append(f'<path transform="{tr}" d="{d}" fill-opacity="{fb:.2f}"/>')
        body.extend(g)
        if fogs:
            body.append('<g class="fog" fill="var(--mol-fog,#fcfcfd)">' + "".join(fogs) + "</g>")
    defs = _svg_defs_ball(prefix, mol.symbols, style["palette"])
    t = f"<title>{title}</title>" if title else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="mol" viewBox="0 0 {_f(W)} {_f(H)}" '
            f'width="{_f(W)}" height="{_f(H)}" role="img">{t}'
            f'<defs>{"".join(defs)}</defs>' + "".join(body) + "</svg>\n")


def svg_flat(mol, P, style, ppa_display=40.0, prefix="m", title=None):
    """Goodsell-like: flat space-filling colours, a bold silhouette line round
    the whole molecule, and interior contour lines only where an atom sits
    well in front of what it overlaps (a real depth step)."""
    radii = np.array([atom_radius(s, style) for s in mol.symbols])
    lo, hi = projected_bbox(P, radii, pad=0.12)
    S = ppa_display
    W, H = (hi - lo) * S
    n = len(mol.symbols)
    bonded = {(i, j) for i, j, _ in mol.bonds} | {(j, i) for i, j, _ in mol.bonds}
    xy = P[:, :2]
    order = np.argsort(P[:, 2])
    ink = "var(--mol-ink,#1b1e24)"
    sil = []
    body = []
    for i in order:
        cx, cy = (P[i, 0] - lo[0]) * S, (hi[1] - P[i, 1]) * S
        r = radii[i] * S
        sil.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r + 1.5)}"/>')
        # depth step to anything this atom overlaps in projection
        gap = 0.0
        for j in range(n):
            if j == i or P[j, 2] >= P[i, 2]:
                continue
            if np.linalg.norm(xy[i] - xy[j]) < radii[i] + radii[j] - 0.05:
                g = P[i, 2] - P[j, 2] - (0.0 if (i, j) not in bonded else 0.9)
                gap = max(gap, g)
        op = 0.18 + 0.72 * min(1.0, max(0.0, (gap - 0.6) / 1.2))
        c = element_rgb(mol.symbols[i], "pastel")
        body.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}" fill="{rgb_hex(c)}" '
                    f'stroke="{ink}" stroke-opacity="{op:.2f}" stroke-width="1.1"/>')
    t = f"<title>{title}</title>" if title else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="mol mol-flat" viewBox="0 0 {_f(W)} {_f(H)}" '
            f'width="{_f(W)}" height="{_f(H)}" role="img">{t}'
            f'<g fill="{ink}">' + "".join(sil) + "</g>" + "".join(body) + "</svg>\n")


# ---------------------------------------------------------------------------
# Front door
# ---------------------------------------------------------------------------

def orient_for(mol, view=None):
    """Orientation used for every style of one molecule (computed with the
    ball-and-stick radii so the same view is shared across styles)."""
    view = view or {}
    radii = [BALL_RADII.get(s, 0.45) for s in mol.symbols]
    c, R = auto_orient(mol, radii, tilt=view.get("tilt", (-18.0, 14.0)),
                       search=view.get("search", True), extra=view.get("extra"),
                       flip=view.get("flip"), pca=view.get("pca", True),
                       base=view.get("base", "xyz"))
    P = (mol.coords - c) @ R.T
    return P


def render(mol, style_name, out_path, ppa=80.0, view=None, quality="final",
           threads=4, P=None, prefix=None, keep_pov=False):
    """Render one molecule in one style.

    ppa      pixels per angstrom of the written raster (2x display); SVGs use
             ppa/2 as their CSS-pixel scale so raster and vector match.
    view     dict(tilt=(rx, ry), search=bool, extra=(rx, ry, rz), flip=...)
    """
    style = STYLES[style_name]
    if P is None:
        P = orient_for(mol, view)
    if style["kind"] == "pov":
        return render_pov(mol, P, style, out_path, ppa=ppa, quality=quality,
                          threads=threads, keep_pov=keep_pov)
    t0 = time.time()
    prefix = prefix or (mol.name.replace("-", "")[:6] + style_name[:2])
    if style["kind"] == "svg":
        svg = svg_ballstick(mol, P, style, ppa_display=ppa / 2, prefix=prefix, title=mol.name)
    else:
        svg = svg_flat(mol, P, style, ppa_display=ppa / 2, prefix=prefix, title=mol.name)
    with open(out_path, "w") as fh:
        fh.write(svg)
    return dict(seconds=time.time() - t0, size=os.path.getsize(out_path), px=None)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--smiles")
    src.add_argument("--xyz")
    ap.add_argument("--name", default=None)
    ap.add_argument("--style", default="glossy", choices=list(STYLES))
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--ppa", type=float, default=80.0,
                    help="pixels per angstrom in the output raster (2x display)")
    ap.add_argument("--tilt", type=float, nargs=2, default=(-18.0, 14.0))
    ap.add_argument("--extra", type=float, nargs=3, default=None,
                    help="extra rotation rx ry rz (deg) after auto-orientation")
    ap.add_argument("--no-search", action="store_true")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--keep-pov", action="store_true")
    ap.add_argument("--list-styles", action="store_true")
    a = ap.parse_args()
    if a.list_styles:
        for k, v in STYLES.items():
            print(f"{k:13s} {v['label']}")
        return
    if a.smiles:
        mol = Molecule.from_smiles(a.smiles, name=a.name or "mol")
    elif a.xyz:
        mol = Molecule.from_xyz(a.xyz, name=a.name)
    else:
        ap.error("give --smiles or --xyz")
    ext = ".svg" if STYLES[a.style]["kind"].startswith("svg") else ".png"
    out = a.out or f"{mol.name}-{a.style}{ext}"
    view = dict(tilt=tuple(a.tilt), search=not a.no_search,
                extra=tuple(a.extra) if a.extra else None)
    info = render(mol, a.style, out, ppa=a.ppa, view=view,
                  quality="draft" if a.draft else "final", keep_pov=a.keep_pov)
    print(f"{out}: {info['size']/1024:.1f} kB, {info['seconds']:.1f} s"
          + (f", {info['px'][0]}x{info['px'][1]} px" if info["px"] else ""))


if __name__ == "__main__":
    main()
