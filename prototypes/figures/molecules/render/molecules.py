"""Molecules for the style study: real chemistry, sensible 3D geometries.

Organics come from RDKit (ETKDGv3 + MMFF94, lowest of several conformers).
The rhenium species are built by hand from crystallographic-style bond
lengths because RDKit cannot embed them sensibly.
"""

from __future__ import annotations

import math

import numpy as np

from molrender import Molecule, perceive_bonds, rot_x, rot_y, rot_z


def _unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


# ---------------------------------------------------------------------------
# fac-Re(bpy)(CO)3Cl
# ---------------------------------------------------------------------------

def re_bpy_co3cl() -> Molecule:
    """fac-[Re(2,2'-bipyridine)(CO)3Cl].

    Re at the origin, bpy chelate in the xy plane (bite angle ~75 deg,
    Re-N 2.17 A), two equatorial CO roughly trans to N, one axial CO (+z)
    trans to Cl (-z): the three CO are mutually cis (fac)."""
    syms, xyz = ["Re"], [np.zeros(3)]
    rN, rCC_bridge, phi = 2.17, 1.48, 5.0       # phi: ring tilt, N-C2-C2' = 115 deg
    ring_bond = 1.385
    # place C2 at (x, +/-0.74); N at angle 115 deg from the C2->C2' direction
    ang = math.radians(120.0 - phi)
    ny = rCC_bridge / 2 + ring_bond * (-math.cos(ang))
    nx = math.sqrt(rN ** 2 - ny ** 2)
    xc2 = nx + ring_bond * math.sin(ang)
    rings = []
    for sgn in (+1, -1):
        C2 = np.array([xc2, sgn * rCC_bridge / 2, 0.0])
        N = np.array([nx, sgn * ny, 0.0])
        # regular hexagon through N and C2, centre on the side away from Re
        mid = (N + C2) / 2
        e = _unit(C2 - N)
        perp = np.array([-e[1], e[0], 0.0])
        # centre lies on the far side from the Re (origin) and the other ring
        cand = [mid + perp * ring_bond * math.sqrt(3) / 2,
                mid - perp * ring_bond * math.sqrt(3) / 2]
        cen = max(cand, key=lambda p: p[0] + 0.5 * sgn * p[1])
        # walk the hexagon: N, C2, C3, C4, C5, C6
        v0 = N - cen
        pts = []
        # direction from N to C2 decides rotation sense
        a0 = math.atan2(v0[1], v0[0])
        a1 = math.atan2((C2 - cen)[1], (C2 - cen)[0])
        step = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        for k in range(6):
            a = a0 + k * step
            pts.append(cen + ring_bond * np.array([math.cos(a), math.sin(a), 0.0]))
        rings.append((pts, cen))
    for pts, cen in rings:
        for k, p in enumerate(pts):
            syms.append("N" if k == 0 else "C")
            xyz.append(p)
        for k in (2, 3, 4, 5):       # C3..C6 carry H
            syms.append("H")
            xyz.append(pts[k] + _unit(pts[k] - cen) * 1.08)
    # carbonyls and chloride
    rC, rO, rCl = 1.92, 1.15, 2.48
    for a in (180.0 + 44.5, 180.0 - 44.5):
        d = np.array([math.cos(math.radians(a)), math.sin(math.radians(a)), 0.0])
        syms += ["C", "O"]
        xyz += [d * rC, d * (rC + rO)]
    d = np.array([0.0, 0.0, 1.0])
    syms += ["C", "O"]
    xyz += [d * rC, d * (rC + rO)]
    syms.append("Cl")
    xyz.append(np.array([0.0, 0.0, -rCl]))
    xyz = np.array(xyz)
    mol = Molecule.from_arrays(syms, xyz, name="re-bpy")
    return mol


# ---------------------------------------------------------------------------
# Perrhenate
# ---------------------------------------------------------------------------

def perrhenate() -> Molecule:
    # S4 axis along z: two O up-front, two down-back when seen along z
    r = 1.72
    a, b = r * math.sqrt(2.0 / 3.0), r / math.sqrt(3.0)
    t = np.array([[a, 0, b], [-a, 0, b], [0, a, -b], [0, -a, -b]], float)
    xyz = np.vstack([[0, 0, 0], t])
    return Molecule.from_arrays(["Re", "O", "O", "O", "O"], xyz, name="perrhenate")


# ---------------------------------------------------------------------------
# Iron porphine (optional extra)
# ---------------------------------------------------------------------------

def fe_porphine() -> Molecule:
    from rdkit import Chem
    from rdkit.Chem import AllChem
    smi = "C1=CC2=NC1=CC3=CC=C(N3)C=C4C=CC(=N4)C=C5C=CC(=C2)N5"
    m = Chem.AddHs(Chem.MolFromSmiles(smi))
    p = AllChem.ETKDGv3(); p.randomSeed = 3
    AllChem.EmbedMolecule(m, p)
    AllChem.MMFFOptimizeMolecule(m, maxIters=5000)
    conf = m.GetConformer()
    xyz = np.array([list(conf.GetAtomPosition(i)) for i in range(m.GetNumAtoms())])
    syms = [a.GetSymbol() for a in m.GetAtoms()]
    # drop the two N-H hydrogens
    drop = set()
    for a in m.GetAtoms():
        if a.GetSymbol() == "H" and a.GetNeighbors()[0].GetSymbol() == "N":
            drop.add(a.GetIdx())
    keep = [i for i in range(len(syms)) if i not in drop]
    syms = [syms[i] for i in keep]
    xyz = xyz[keep]
    # flatten onto the best plane, then put Fe in the N4 centre
    c = xyz.mean(0)
    u, s, vt = np.linalg.svd(xyz - c)
    xyz = (xyz - c) @ vt.T
    xyz[:, 2] = 0.0
    nidx = [i for i, s_ in enumerate(syms) if s_ == "N"]
    xyz = xyz - xyz[nidx].mean(0)
    # average over the four C4 images: removes the free-base rectangularity
    acc = np.zeros_like(xyz)
    for k in range(4):
        R = rot_z(90.0 * k)
        Xk = xyz @ R.T
        for i in range(len(syms)):
            cand = [j for j in range(len(syms)) if syms[j] == syms[i]]
            j = min(cand, key=lambda j: np.linalg.norm(Xk[j] - xyz[i]))
            acc[i] += Xk[j]
    xyz = acc / 4.0
    syms.append("Fe")
    xyz = np.vstack([xyz, np.zeros(3)])
    mol = Molecule.from_arrays(syms, xyz, name="fe-porphine")
    return mol


# ---------------------------------------------------------------------------
# The set
# ---------------------------------------------------------------------------

MOLECULES = {
    # key: (builder, display name (HTML), formula (HTML), view overrides)
    "hfc134a": (lambda: Molecule.from_smiles("FCC(F)(F)F", name="hfc134a", seed=5),
                "HFC-134a", "CH<sub>2</sub>F&ndash;CF<sub>3</sub>",
                {"search": False, "tilt": (-20, -30)}),
    "tfa": (lambda: Molecule.from_smiles("OC(=O)C(F)(F)F", name="tfa", seed=5),
            "Trifluoroacetic acid", "CF<sub>3</sub>COOH", {}),
    "hfa-diol": (lambda: Molecule.from_smiles("OC(O)(C(F)(F)F)C(F)(F)F", name="hfa-diol", seed=5),
                 "Hexafluoroacetone gem-diol", "(CF<sub>3</sub>)<sub>2</sub>C(OH)<sub>2</sub>", {}),
    "quinoxaline": (lambda: Molecule.from_smiles("c1ccc(cc1)-c1cnc2ccccc2n1", name="quinoxaline", seed=5),
                    "2-Phenylquinoxaline", "C<sub>14</sub>H<sub>10</sub>N<sub>2</sub>", {}),
    "re-bpy": (re_bpy_co3cl, "<i>fac</i>-Re(bpy)(CO)<sub>3</sub>Cl",
               "C<sub>13</sub>H<sub>8</sub>ClN<sub>2</sub>O<sub>3</sub>Re",
               {"pca": False, "base": "chelate-left", "search": False, "tilt": (45, 8)}),
    "perrhenate": (perrhenate, "Perrhenate", "ReO<sub>4</sub><sup>&minus;</sup>",
                   {"pca": False, "search": False, "tilt": (-15, 12), "extra": (0, 0, 20)}),
    "fe-porphine": (fe_porphine, "Iron porphine", "Fe(C<sub>20</sub>H<sub>12</sub>N<sub>4</sub>)",
                    {"search": False, "tilt": (-30, 16)}),
}


# ---------------------------------------------------------------------------
# Extra species for the refrigerant-to-TFA reaction scheme (final picks only)
# ---------------------------------------------------------------------------

def alkoxy_radical() -> Molecule:
    """CF3-CHF-O* : embed CF3CHFOH closed-shell, then drop the O-H hydrogen."""
    m = Molecule.from_smiles("OC(F)C(F)(F)F", name="radical", seed=5)
    o = m.symbols.index("O")
    hs = [j for i, j, _ in m.bonds if i == o and m.symbols[j] == "H"] + \
         [i for i, j, _ in m.bonds if j == o and m.symbols[i] == "H"]
    keep = [k for k in range(len(m.symbols)) if k not in hs]
    return Molecule.from_arrays([m.symbols[k] for k in keep], m.coords[keep], name="radical")


def cf3_radical() -> Molecule:
    """Pyramidal CF3*: C-F 1.33 A, F-C-F 111 deg, C3 axis along +y."""
    r, theta = 1.33, math.radians(111.0)
    ca = math.sqrt((2 * math.cos(theta) + 1) / 3)     # cos of F-C-axis angle
    sa = math.sqrt(1 - ca ** 2)
    xyz = [[0, 0, 0]]
    for k in range(3):
        ph = math.radians(90 + 120 * k)
        xyz.append([r * sa * math.cos(ph), -r * ca, r * sa * math.sin(ph)])
    return Molecule.from_arrays(["C", "F", "F", "F"], np.array(xyz), name="cf3")


EXTRAS = {
    "radical": (alkoxy_radical, "CF<sub>3</sub>CHFO&bull;", "", {}),
    "cf3": (cf3_radical, "CF<sub>3</sub>&bull;", "",
            {"pca": False, "search": False, "tilt": (-35, 25)}),
    "hcof": (lambda: Molecule.from_smiles("O=CF", name="hcof", seed=5),
             "HC(O)F", "", {}),
    "cf3cof": (lambda: Molecule.from_smiles("O=C(F)C(F)(F)F", name="cf3cof", seed=5),
               "CF<sub>3</sub>C(O)F", "", {"flip": "y"}),
}


def build(key):
    fn, label, formula, view = MOLECULES[key] if key in MOLECULES else EXTRAS[key]
    return fn(), label, formula, view


if __name__ == "__main__":
    for k in MOLECULES:
        mol, label, formula, view = build(k)
        print(k, len(mol.symbols), "atoms", len(mol.bonds), "bonds")
        if k == "re-bpy":
            from collections import Counter
            print(Counter(mol.symbols))
            import itertools
            re = 0
            for i, j, _ in mol.bonds:
                if 0 in (i, j):
                    o = j if i == 0 else i
                    print("  Re-", mol.symbols[o], round(float(np.linalg.norm(mol.coords[o])), 3))
            n = [i for i, s in enumerate(mol.symbols) if s == "N"]
            a, b = mol.coords[n[0]], mol.coords[n[1]]
            print("  N-Re-N", round(math.degrees(math.acos(a @ b / np.linalg.norm(a) / np.linalg.norm(b))), 1),
                  "N..N", round(float(np.linalg.norm(a - b)), 3))
        if k == "fe-porphine":
            fe = mol.symbols.index("Fe")
            print("  Fe-N", [round(float(np.linalg.norm(mol.coords[i] - mol.coords[fe])), 3)
                             for i, s in enumerate(mol.symbols) if s == "N"])
