#!/usr/bin/env python3
"""Build the atomistic models for the scene prototypes.

Writes extended-XYZ files to structures/ with a per-atom `role` array:
  slab  - substrate (space-filling, may be faded / desaturated)
  ads   - adsorbate on the surface (ball-and-stick)
  clus  - supported metal cluster (space-filling, full colour)
  gas   - molecule in the gas phase above the surface (ball-and-stick)
plus a small JSON with scene metadata (focus point, tip apex, ...).

Geometries are chemically plausible, not DFT minima.
Run:  python3 build.py
"""
import json
import os

import numpy as np
from ase import Atoms
from ase.build import fcc111, make_supercell, surface
from ase.io import write
from ase.neighborlist import neighbor_list
from ase.spacegroup import crystal
from rdkit import Chem
from rdkit.Chem import AllChem
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as R

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "structures")
os.makedirs(OUT, exist_ok=True)
RNG = np.random.default_rng(11)


# --------------------------------------------------------------------- helpers
def rdkit_mol(smiles, seed=3, remove_h_on=None):
    m = Chem.AddHs(Chem.MolFromSmiles(smiles))
    AllChem.EmbedMolecule(m, randomSeed=seed)
    AllChem.MMFFOptimizeMolecule(m, maxIters=2000)
    pos = m.GetConformer().GetPositions()
    sym = [a.GetSymbol() for a in m.GetAtoms()]
    keep = list(range(len(sym)))
    if remove_h_on is not None:  # strip the H atoms bonded to atom index
        hs = [n.GetIdx() for n in m.GetAtomWithIdx(remove_h_on).GetNeighbors()
              if n.GetSymbol() == "H"]
        keep = [k for k in keep if k not in hs]
    idx_map = {k: i for i, k in enumerate(keep)}
    return Atoms([sym[k] for k in keep], pos[keep]), idx_map, m


def water(o, h_dirs=None, rot=None):
    """H2O with O at `o`. Either explicit unit vectors for the two O-H, or a
    random/explicit rotation of a template."""
    if h_dirs is None:
        t = np.radians(104.5 / 2)
        h_dirs = np.array([[np.sin(t), 0, np.cos(t)], [-np.sin(t), 0, np.cos(t)]])
        rot = rot if rot is not None else R.random(random_state=RNG.integers(1e6))
        h_dirs = rot.apply(h_dirs)
    h_dirs = np.asarray(h_dirs, float)
    h_dirs /= np.linalg.norm(h_dirs, axis=1)[:, None]
    return Atoms("OH2", [o, o + 0.97 * h_dirs[0], o + 0.97 * h_dirs[1]])


def water_pointing(o, d1, d2):
    """Water with its two O-H bonds placed as close as possible to unit
    directions d1, d2 while keeping HOH = 104.5 deg."""
    d1 = d1 / np.linalg.norm(d1)
    d2 = d2 / np.linalg.norm(d2)
    bis = d1 + d2
    bis /= np.linalg.norm(bis)
    perp = d1 - d2
    perp /= np.linalg.norm(perp)
    t = np.radians(104.5 / 2)
    return water(o, [np.cos(t) * bis + np.sin(t) * perp, np.cos(t) * bis - np.sin(t) * perp])


def coordination(pos, cutoff):
    t = cKDTree(pos)
    return np.array([len(x) - 1 for x in t.query_ball_point(pos, cutoff)])


def bbox_centre(p):
    return (p.min(0) + p.max(0)) / 2


def set_roles(atoms, role):
    atoms.new_array("role", np.array([role] * len(atoms), dtype="<U6"))
    return atoms


def combine(*parts):
    out = parts[0].copy()
    for p in parts[1:]:
        out += p
    return out


def min_dist(a_pos, b_pos):
    return cKDTree(b_pos).query(a_pos)[0].min()


def save(name, atoms, meta):
    atoms.pbc = False
    atoms.cell = None
    write(os.path.join(OUT, f"{name}.xyz"), atoms, format="extxyz")
    with open(os.path.join(OUT, f"{name}.json"), "w") as f:
        json.dump(meta, f, indent=1)
    roles, counts = np.unique(atoms.arrays["role"], return_counts=True)
    print(f"{name}: {len(atoms)} atoms", dict(zip(roles, counts.tolist())), meta)


def check_clashes(atoms, label):
    """Report the closest non-bonded heavy-atom contacts between roles."""
    roles = atoms.arrays["role"]
    sym = atoms.get_chemical_symbols()
    t = cKDTree(atoms.positions)
    bad = [(sym[a], sym[b], round(float(np.linalg.norm(atoms.positions[a] - atoms.positions[b])), 2))
           for a, b in t.query_pairs(1.6)
           if roles[a] != roles[b] and "H" not in (sym[a], sym[b])]
    if bad:
        print(f"  [{label}] short inter-fragment contacts:", bad[:8])


# ------------------------------------------------------------------ scene 1
def anatase_101(nx, ny, trilayers=3):
    bulk = crystal(["Ti", "O"], basis=[(0, 0, 0), (0, 0, 0.208)], spacegroup=141,
                   cellpar=[3.785, 3.785, 9.514, 90, 90, 90])
    s = surface(bulk, (1, 0, 1), layers=trilayers + 2, vacuum=6, periodic=True)
    # drop the singly coordinated O on top -> stoichiometric O2c / Ti5c sawtooth
    i, j = neighbor_list("ij", s, 2.2)
    cn = np.bincount(i, minlength=len(s))
    top = s.positions[:, 2] > s.positions[:, 2].max() - 0.1
    del s[[k for k in range(len(s)) if top[k] and cn[k] == 1]]
    s = s.repeat((nx, ny, 1))
    z = s.positions[:, 2]
    zt = z.max()
    del s[[k for k in range(len(s)) if z[k] < zt - 3.6 * trilayers]]
    s.positions -= np.r_[s.positions[:, :2].mean(0), zt]
    s.pbc = False
    return s


def scene_ru10():
    slab = anatase_101(12, 30, trilayers=3)         # ~123 x 114 A
    set_roles(slab, "slab")
    pos = slab.positions
    cn = coordination(pos, 2.25)
    sym = np.array(slab.get_chemical_symbols())
    o2c = np.where((sym == "O") & (cn == 2) & (pos[:, 2] > -0.5))[0]
    ti5 = np.where((sym == "Ti") & (cn == 5) & (pos[:, 2] > -1.5))[0]

    # Ru10: fcc tetrahedron 6 + 3 + 1, Ru-Ru 2.68 A
    d = 2.68
    a1 = np.array([d, 0, 0])
    a2 = np.array([d / 2, d * np.sqrt(3) / 2, 0])
    up = np.array([d / 2, d / (2 * np.sqrt(3)), d * np.sqrt(2.0 / 3.0)])
    pts = []
    for layer, n in enumerate([3, 2, 1]):
        for u in range(n):
            for v in range(n - u):
                pts.append(u * a1 + v * a2 + layer * up)
    ru = np.array(pts)
    ru -= ru[:6].mean(0)
    ru = R.from_euler("z", 12, degrees=True).apply(ru)
    centre = np.array([0.0, 0.0])
    # anchor above an O2c row near the slab centre
    k = o2c[np.argmin(np.linalg.norm(pos[o2c, :2] - centre, axis=1))]
    ru[:, :2] += pos[k, :2] + [1.6, 0.4]
    # lower the cluster until Ru-O = 2.05 A
    z0 = 6.0
    while True:
        trial = ru + [0, 0, z0]
        if min_dist(trial, pos[sym == "O"]) < 2.05 or min_dist(trial, pos[sym == "Ti"]) < 2.75:
            break
        z0 -= 0.02
    ru += [0, 0, z0 + 0.02]
    clus = set_roles(Atoms("Ru10", ru), "clus")
    cxy = ru[:, :2].mean(0)

    ads = []
    # molecular water on Ti5c around the cluster edge, H towards O2c rows
    taken = []
    cand = sorted(ti5, key=lambda t: np.linalg.norm(pos[t, :2] - cxy))
    for t in cand:
        r = np.linalg.norm(pos[t, :2] - cxy)
        if r < 5.2 or r > 9.0:
            continue
        if any(np.linalg.norm(pos[t, :2] - pos[u, :2]) < 3.7 for u in taken):
            continue
        taken.append(t)
        if len(taken) == 5:
            break
    for n, t in enumerate(taken):
        o = pos[t] + [0, 0, 2.22]
        near = o2c[np.argsort(np.linalg.norm(pos[o2c] - o, axis=1))[:2]]
        dirs = [pos[q] - o for q in near]
        if n in (1, 4):  # dissociated: Ti5c-OH + H on the neighbouring O2c (bridging OH)
            oh_dir = np.array([0.35, 0.2, 1.0])
            ads.append(Atoms("OH", [o, o + 0.97 * oh_dir / np.linalg.norm(oh_dir)]))
            q = near[0]
            hdir = np.array([0.0, 0.0, 1.0]) + 0.25 * (pos[q] - o) / np.linalg.norm(pos[q] - o)
            ads.append(Atoms("H", [pos[q] + 0.97 * hdir / np.linalg.norm(hdir)]))
        else:
            w = water_pointing(o, dirs[0] + [0, 0, 1.2], dirs[1] + [0, 0, 1.2])
            ads.append(w)
    # OH on two Ru edge atoms (bottom-layer corners), pointing outward and up
    for c in (0, 5):
        out = ru[c] - np.r_[ru[:6].mean(0)[:2], ru[c, 2]]
        out = out / np.linalg.norm(out) + [0, 0, 0.9]
        out /= np.linalg.norm(out)
        o = ru[c] + 2.0 * out
        hd = out + [0, 0, 0.7]
        hd = R.from_rotvec([0, 0, 0.6]).apply(hd / np.linalg.norm(hd))
        ads.append(Atoms("OH", [o, o + 0.97 * hd]))
    ads = set_roles(combine(*ads), "ads")

    # two waters in the gas phase above
    gas = combine(
        water(np.r_[cxy + [-7.5, 3.0], 8.6], rot=R.from_euler("xyz", [40, 10, 60], degrees=True)),
        water(np.r_[cxy + [6.5, 5.5], 10.4], rot=R.from_euler("xyz", [-70, 30, 10], degrees=True)),
    )
    set_roles(gas, "gas")
    atoms = combine(slab, clus, ads, gas)
    check_clashes(atoms, "ru10")
    focus = bbox_centre(np.vstack([ru, ads.positions])).tolist()
    save("ru10-tio2", atoms, {"focus": focus})


# ------------------------------------------------------------------ scene 2
def nhc_molecule():
    """1,3-dimethylbenzimidazol-2-ylidene, carbene C at origin, ring plane = xz,
    benzo ring pointing up (+z)."""
    mol, idx, m = rdkit_mol("C[n+]1c[n](C)c2ccccc21", seed=7, remove_h_on=2)
    pos = mol.positions.copy()
    c2 = idx[2]
    heavy = [k for k in range(len(mol)) if mol[k].symbol != "H"]
    benzo = [idx[k] for k in (5, 6, 7, 8, 9, 10)]
    pos -= pos[c2]
    up = pos[benzo].mean(0)
    up /= np.linalg.norm(up)
    # in-plane axis N...N
    nn = pos[idx[1]] - pos[idx[3]]
    nn -= nn.dot(up) * up
    nn /= np.linalg.norm(nn)
    normal = np.cross(up, nn)
    rot = np.array([nn, normal, up])  # rows -> new x, y, z
    pos = pos @ rot.T
    mol.positions = pos
    return mol


def scene_stm():
    a = 4.078
    slab = fcc111("Au", size=(40, 44, 3), a=a, orthogonal=True)
    slab.positions -= [slab.cell[0, 0] / 2, slab.cell[1, 1] / 2, slab.positions[:, 2].max()]
    set_roles(slab, "slab")
    top = slab.positions[np.abs(slab.positions[:, 2]) < 0.1]
    nhc = nhc_molecule()
    dAuC = 2.07
    # rectangular molecular lattice on atop sites: 3 a_nn along x, 2*sqrt(3) a_nn along y
    ann = a / np.sqrt(2)
    mols = []
    sites = []
    origin = top[np.argmin(np.linalg.norm(top[:, :2], axis=1)), :2]
    for i in range(-5, 6):
        for j in range(-8, 9):
            p = np.array([i * 3 * ann + (j % 2) * 1.5 * ann, j * 1.5 * np.sqrt(3) * ann, 0])
            # elliptical ordered island, slightly irregular edge
            e = (p[0] / 12.0) ** 2 + (p[1] / 9.5) ** 2
            if e > 1.0 + 0.15 * np.sin(3 * i + 2 * j):
                continue
            k = np.argmin(np.linalg.norm(top[:, :2] - origin - p[:2], axis=1))
            assert np.linalg.norm(top[k, :2] - origin - p[:2]) < 0.05
            site = top[k]
            m = nhc.copy()
            # all molecules share the same in-plane orientation (ring planes along x)
            m.positions = R.from_euler("z", 0, degrees=True).apply(m.positions)
            m.positions += site + [0, 0, dAuC]
            mols.append(m)
            sites.append(site)
    ads = set_roles(combine(*mols), "ads")
    sites = np.array(sites)
    # check neighbouring molecules do not clash
    print("  NHC count:", len(mols), " min inter-molecular H...H:",
          round(min(min_dist(mols[p].positions, mols[q].positions)
                    for p in range(len(mols)) for q in range(p + 1, len(mols))
                    if np.linalg.norm(sites[p] - sites[q]) < 9), 2))
    # tip above a molecule in the front-centre of the island
    target = np.argmin(np.linalg.norm(sites[:, :2] - [-4.3, -7.5], axis=1))
    mol_top = mols[target].positions[:, 2].max()
    apex = np.r_[sites[target, :2], mol_top + 4.2]
    atoms = combine(slab, ads)
    check_clashes(atoms, "stm")
    save("stm-au111", atoms, {"focus": np.r_[(sites[target, :2] + sites[:, :2].mean(0)) / 2, 5.0].tolist(),
                              "tip_apex": apex.tolist(),
                              "tip_target": np.r_[sites[target, :2], mol_top].tolist()})


# ------------------------------------------------------------------ scene 3
def bpy_fragment():
    """cis-planar 2,2'-bipyridine in the xy plane; returns Atoms and N indices."""
    m = Chem.AddHs(Chem.MolFromSmiles("c1ccnc(c1)-c1ccccn1"))
    AllChem.EmbedMolecule(m, randomSeed=1)
    AllChem.MMFFOptimizeMolecule(m)
    conf = m.GetConformer()
    from rdkit.Chem import rdMolTransforms as T
    # find the inter-ring bond
    ib = [b for b in m.GetBonds() if not b.IsInRing() and
          b.GetBeginAtom().GetSymbol() == "C" and b.GetEndAtom().GetSymbol() == "C"][0]
    c1, c2 = ib.GetBeginAtomIdx(), ib.GetEndAtomIdx()
    n1 = [n.GetIdx() for n in m.GetAtomWithIdx(c1).GetNeighbors() if n.GetSymbol() == "N"][0]
    n2 = [n.GetIdx() for n in m.GetAtomWithIdx(c2).GetNeighbors() if n.GetSymbol() == "N"][0]
    T.SetDihedralDeg(conf, n1, c1, c2, n2, 0.0)
    pos = conf.GetPositions()
    sym = [a.GetSymbol() for a in m.GetAtoms()]
    # flatten onto best plane
    c = pos.mean(0)
    u, s, vt = np.linalg.svd(pos - c)
    pos = (pos - c) @ vt.T
    pos[:, 2] = 0.0
    return Atoms(sym, pos), n1, n2, c1, c2


def re_complex():
    bpy, n1, n2, c1, c2 = bpy_fragment()
    p = bpy.positions
    mid = (p[n1] + p[n2]) / 2
    nn = p[n1] - p[n2]
    # Re on the N-N bisector, away from the C-C bridge, Re-N = 2.17
    half = np.linalg.norm(nn) / 2
    h = np.sqrt(2.17 ** 2 - half ** 2)
    out = mid - (p[c1] + p[c2]) / 2
    out -= out.dot(nn) / nn.dot(nn) * nn
    out /= np.linalg.norm(out)
    re = mid + h * out
    bpy.positions -= re
    p = bpy.positions
    ex = -((p[n1] + p[n2]) / 2)
    ex /= np.linalg.norm(ex)  # from N-midpoint towards Re and beyond: equatorial CO side
    ey = np.cross([0, 0, 1], ex)
    parts = [bpy, Atoms("Re", [[0, 0, 0]])]
    dirs = [np.cos(np.radians(45)) * ex + np.sin(np.radians(45)) * ey,
            np.cos(np.radians(45)) * ex - np.sin(np.radians(45)) * ey,
            np.array([0, 0, 1.0])]
    for dv in dirs:
        parts.append(Atoms("CO", [1.92 * dv, (1.92 + 1.15) * dv]))
    parts.append(Atoms("Cl", [[0, 0, -2.48]]))
    cx = combine(*parts)
    print("  Re-N:", [round(np.linalg.norm(cx.positions[k]), 3) for k in (n1, n2)],
          " N-Re-N:", round(np.degrees(np.arccos(np.dot(cx.positions[n1], cx.positions[n2]) /
                                                  (2.17 ** 2))), 1))
    return cx


def dock_on_plane(mol, z_plane, h_min=2.55, heavy_min=3.15, trials=6000):
    """Orient a molecule above a flat sheet at z_plane: maximise a crude
    dispersion score sum(1/dz^4) subject to minimum heights."""
    best = None
    sym = np.array(mol.get_chemical_symbols())
    isH = sym == "H"
    for t in range(trials):
        rot = R.random(random_state=t)
        p = rot.apply(mol.positions - mol.positions.mean(0))
        # lift so the constraints are just met
        shift = max(h_min - p[isH, 2].min() if isH.any() else -1e9,
                    heavy_min - p[~isH, 2].min())
        p[:, 2] += shift + z_plane
        dz = p[:, 2] - z_plane
        score = (1 / dz ** 4).sum()
        if best is None or score > best[0]:
            best = (score, p)
    return best[1]


def scene_re_graphene():
    a = 2.46
    cc = a / np.sqrt(3)
    pts = []
    # orthogonal cell: lx = 3 cc, ly = sqrt(3) cc ; 4 atoms
    lx, ly = 3 * cc, np.sqrt(3) * cc
    basis = np.array([[0, 0], [cc, 0], [1.5 * cc, ly / 2], [2.5 * cc, ly / 2]])
    for i in range(-17, 17):
        for j in range(-22, 23):
            for b in basis:
                pts.append([i * lx + b[0], j * ly + b[1], 0.0])
    sheet = Atoms("C%d" % len(pts), np.array(pts))
    sheet.positions[:, :2] -= sheet.positions[:, :2].mean(0)
    set_roles(sheet, "slab")
    cx = re_complex()
    # N,N,Cl face towards the sheet: tilt the bpy plane by ~32 deg about the
    # in-plane axis perpendicular to Re->bpy, so bpy (C-H edge) and Cl rest on
    # graphene and the three CO point up, away from the surface.
    p = cx.positions.copy()
    sym = np.array(cx.get_chemical_symbols())
    p = R.from_euler("y", -32, degrees=True).apply(p)
    zmin_h = p[sym == "H", 2].min()
    zmin_x = p[sym != "H", 2].min()
    p[:, 2] += max(2.6 - zmin_h, 3.25 - zmin_x)
    p = R.from_euler("z", 40, degrees=True).apply(p)
    cx.positions = p
    cx.positions[:, :2] += -cx.positions[:, :2].mean(0) + [0.6, 0.4]
    set_roles(cx, "ads")
    atoms = combine(sheet, cx)
    check_clashes(atoms, "re")
    heights = cx.positions[:, 2]
    sym = np.array(cx.get_chemical_symbols())
    print("  Re height %.2f, min heavy %.2f, min H %.2f" % (
        heights[sym == "Re"][0], heights[sym != "H"].min(), heights[sym == "H"].min()))
    save("re-graphene", atoms, {"focus": bbox_centre(cx.positions).tolist()})


# ------------------------------------------------------------------ scene 4
def ice_ih_slab(nx, ny, bilayers=3):
    """Ice Ih basal slab, protons placed on an Euler-circuit orientation of the
    periodic O-O network (satisfies the Bernal-Fowler ice rules)."""
    a, c = 4.50, 7.33
    cell = np.array([[a, 0, 0], [-a / 2, a * np.sqrt(3) / 2, 0], [0, 0, c]])
    frac = np.array([[1 / 3, 2 / 3, 0.0625], [1 / 3, 2 / 3, 0.4375],
                     [2 / 3, 1 / 3, 0.5625], [2 / 3, 1 / 3, 0.9375]])
    nz = (bilayers + 1) // 2 + 1
    ox = Atoms("O%d" % len(frac), scaled_positions=frac, cell=cell, pbc=True)
    # orthogonal cell a x a*sqrt(3) x c (8 O), then repeat
    ox = make_supercell(ox, [[1, 0, 0], [1, 2, 0], [0, 0, 1]])
    ox = ox.repeat((nx, ny, nz))
    i, j, D = neighbor_list("ijD", ox, 3.0)
    edges = {}
    for a_, b_, d_ in zip(i, j, D):
        if a_ < b_:
            edges.setdefault((a_, b_), []).append(d_)
    elist = []
    for (a_, b_), ds in edges.items():
        for d_ in ds:
            elist.append((a_, b_, d_))
    n = len(ox)
    adj = [[] for _ in range(n)]
    for e, (a_, b_, d_) in enumerate(elist):
        adj[a_].append(e)
        adj[b_].append(e)
    assert all(len(x) == 4 for x in adj), "non 4-coordinated O"
    # Hierholzer: orient each edge along the traversal
    used = np.zeros(len(elist), bool)
    orient = {}
    ptr = [0] * n
    for start in range(n):
        if all(used[e] for e in adj[start]):
            continue
        stack = [(start, None)]
        while stack:
            v, _ = stack[-1]
            while ptr[v] < len(adj[v]) and used[adj[v][ptr[v]]]:
                ptr[v] += 1
            if ptr[v] == len(adj[v]):
                stack.pop()
                continue
            e = adj[v][ptr[v]]
            used[e] = True
            a_, b_, _ = elist[e]
            w = b_ if v == a_ else a_
            orient[e] = (v, w)  # v donates H to w
            stack.append((w, e))
    H = []
    for e, (v, w) in orient.items():
        a_, b_, d_ = elist[e]
        vec = d_ if v == a_ else -d_
        H.append((v, ox.positions[v] + 0.98 * vec / np.linalg.norm(vec)))
    don = np.bincount([h[0] for h in H], minlength=n)
    assert (don == 2).all(), "ice rules violated"
    # build molecules, then cut a slab of whole molecules (no PBC)
    mols = []
    hpos = {k: [] for k in range(n)}
    for v, p in H:
        hpos[v].append(p)
    zO = ox.positions[:, 2]
    zmax = zO.max()
    for k in range(n):
        mols.append(np.vstack([ox.positions[k], hpos[k]]))
    centre = (ox.cell[0] + ox.cell[1])[:2] / 2
    out_s, out_p = [], []
    # keep the top `bilayers` bilayers (skip the uppermost half bilayer cut by the cell)
    zs = np.unique(np.round(zO, 1))
    # bilayers: pairs of O planes 0.92 A apart
    top_layers = sorted(zs)[-(2 * bilayers + 1):-1]
    keep = np.isin(np.round(zO, 1), top_layers)
    for k in np.where(keep)[0]:
        m = mols[k]
        out_s += ["O", "H", "H"]
        out_p += list(m)
    slab = Atoms(out_s, np.array(out_p))
    slab.positions[:, :2] -= centre
    slab.positions[:, 2] -= max(top_layers)
    return slab


def scene_hfa_ice():
    slab = ice_ih_slab(21, 12, bilayers=3)
    # orthogonal crop to a rectangle (rhombic supercell -> rectangle)
    p = slab.positions
    # crop by molecule (O + its two H follow)
    keep = []
    for k in range(0, len(slab), 3):
        o = p[k]
        if abs(o[0]) < 46 and abs(o[1]) < 46:
            keep += [k, k + 1, k + 2]
    slab = slab[keep]
    set_roles(slab, "slab")
    p = slab.positions
    sym = np.array(slab.get_chemical_symbols())
    top_o = np.where((sym == "O") & (p[:, 2] > -0.2))[0]
    # dangling OH on top: an H of a top-layer O pointing up
    dangling = [k + 1 + q for k in top_o for q in (0, 1) if p[k + 1 + q, 2] - p[k, 2] > 0.8]
    print("  top O:", len(top_o), " dangling OH:", len(dangling))

    def dock(mol, anchor_idx_list, n_trials=4000, region=(0, 0), rmax=6.0, seed=0):
        """Random-search a pose: H-bond rewards (molecule O ... dangling H 1.75-2.05 A,
        molecule H ... surface O 1.75-2.05 A), clash penalties."""
        rng = np.random.default_rng(seed)
        msym = np.array(mol.get_chemical_symbols())
        m0 = mol.positions - mol.positions.mean(0)
        tree = cKDTree(p)
        best = None
        for t in range(n_trials):
            rot = R.random(random_state=rng.integers(1e9))
            q = rot.apply(m0)
            xy = np.array(region) + rng.uniform(-rmax, rmax, 2)
            q[:, :2] += xy
            # drop to contact
            q[:, 2] += 3.0 - q[:, 2].min() + 0.0
            for dz in np.arange(0, 3.0, 0.1):
                qq = q - [0, 0, dz]
                dd, jj = tree.query(qq)
                heavy_clash = any(dd[a] < (1.45 if (msym[a] == "H" or sym[jj[a]] == "H") else 2.75)
                                  for a in range(len(qq)))
                if heavy_clash:
                    qq = qq + [0, 0, 0.1]
                    break
            # score
            sc = 0.0
            pairs = tree.query_ball_point(qq, 3.2)
            for a, nb in enumerate(pairs):
                for b in nb:
                    d = np.linalg.norm(qq[a] - p[b])
                    if msym[a] == "O" and sym[b] == "H" and 1.65 < d < 2.15:
                        sc += 3
                    if msym[a] == "H" and sym[b] == "O" and 1.65 < d < 2.15:
                        sc += 3
                    if msym[a] == "F" and sym[b] == "H" and 1.9 < d < 2.6:
                        sc += 0.6
                    if d < 3.6:
                        sc += 0.1
            dd, jj = tree.query(qq)
            if any(dd[a] < (1.55 if (msym[a] == "H" or sym[jj[a]] == "H") else 2.7)
                   for a in range(len(qq))):
                continue
            if best is None or sc > best[0]:
                best = (sc, qq)
        print("   dock score", best[0])
        return best[1]

    diol, _, _ = rdkit_mol("FC(F)(F)C(O)(O)C(F)(F)F", seed=5)
    diol.positions = dock(diol, None, region=(-1.0, 1.0), rmax=3.0, seed=2)
    set_roles(diol, "ads")
    # one ketone in the gas phase, approaching
    gas, _, _ = rdkit_mol("FC(F)(F)C(=O)C(F)(F)F", seed=9)
    gas.positions = R.from_euler("xyz", [30, -20, 70], degrees=True).apply(
        gas.positions - gas.positions.mean(0)) + [-8.5, 1.5, 7.5]
    set_roles(gas, "gas")
    atoms = combine(slab, diol, gas)
    check_clashes(atoms, "ice")
    focus = bbox_centre(np.vstack([diol.positions, gas.positions]))
    save("hfa-ice", atoms, {"focus": focus.tolist()})


# ------------------------------------------------------------------ scene 5
def small_mol(kind, centre, rng):
    """A small gas-phase molecule at `centre`, randomly oriented."""
    t = np.radians
    geo = {
        "N2": ("NN", [[0, 0, 0], [1.10, 0, 0]]),
        "O2": ("OO", [[0, 0, 0], [1.21, 0, 0]]),
        "NO": ("NO", [[0, 0, 0], [1.15, 0, 0]]),
        "CO2": ("OCO", [[-1.16, 0, 0], [0, 0, 0], [1.16, 0, 0]]),
        "H2O": ("OHH", [[0, 0, 0], [0.96 * np.sin(t(52.25)), 0, 0.96 * np.cos(t(52.25))],
                        [-0.96 * np.sin(t(52.25)), 0, 0.96 * np.cos(t(52.25))]]),
        "O3": ("OOO", [[0, 0, 0], [1.28 * np.sin(t(58.9)), 0, -1.28 * np.cos(t(58.9))],
                       [-1.28 * np.sin(t(58.9)), 0, -1.28 * np.cos(t(58.9))]]),
    }[kind]
    m = Atoms(geo[0], np.array(geo[1], float))
    m.positions -= m.positions.mean(0)
    m.positions = R.random(random_state=rng.integers(1e6)).apply(m.positions) + centre
    return m


def scene_atmos():
    """OH abstracting an H atom from HFC-134a (CF3CH2F), caught near the
    transition state, in air: N2, O2, H2O, NO, O3 and CO2 around it at a range
    of depths. Model axes: x right, y away from the camera, z up."""
    rng = np.random.default_rng(7)
    mol, _, _ = rdkit_mol("FC(F)(F)CF", seed=5)
    sym = mol.get_chemical_symbols()
    pos = mol.positions
    # the CH2F carbon is the carbon carrying H atoms
    cs = [i for i, x in enumerate(sym) if x == "C"]
    c2 = next(i for i in cs if any(sym[j] == "H" and np.linalg.norm(pos[j] - pos[i]) < 1.2 for j in range(len(sym))))
    hs = [j for j in range(len(sym)) if sym[j] == "H" and np.linalg.norm(pos[j] - pos[c2]) < 1.2]
    ht = hs[0]                                   # the H being abstracted
    u = (pos[ht] - pos[c2]) / np.linalg.norm(pos[ht] - pos[c2])
    pos[ht] = pos[c2] + 1.24 * u                 # C...H stretched
    o = pos[ht] + 1.30 * u                       # H...O forming, near-linear C-H-O
    # the hydroxyl H points away, bent ~100 degrees from the forming H...O
    side = np.cross(u, [0.3, 0.2, 0.93]); side /= np.linalg.norm(side)
    h_oh = o + 0.97 * (np.cos(np.radians(80)) * u + np.sin(np.radians(80)) * side)
    oh = Atoms("OH", [o, h_oh])
    pair = combine(mol, oh)
    # orient the pair for the camera: the C...H...O axis lies across the frame
    rot, _ = R.align_vectors([[0.96, 0.0, 0.28]], [u])
    c = pair.positions[ht].copy()
    pair.positions = rot.apply(pair.positions - c)
    # spin about that axis so the CF3 group sits up and back, clear of the H
    axis = rot.apply(u)
    best = None
    for ang in np.radians(np.arange(0, 360, 10)):
        q = R.from_rotvec(axis * ang).apply(pair.positions)
        cf3 = q[[i for i in range(len(mol)) if sym[i] == "C" and i != c2][0]]
        score = cf3[2] + 0.5 * cf3[1]          # up, and a little away from the camera
        if best is None or score > best[0]:
            best = (score, q)
    pair.positions = best[1] + [0.8, 0, 0]     # centre the pair on its middle, not on the H
    pair = set_roles(pair, "ads")
    i_c, i_h, i_o = c2, ht, len(mol)
    # the surrounding air, placed in screen terms: (fx, fy) in [-1, 1] across the
    # frame at that depth, depth in A behind (+) or in front of (-) the focus plane.
    # Must match render.py SCENES["atmos-oh"]: width 13 A at focus, fov 34 deg, el 0.
    half_w = 13 / 2
    tan_h = np.tan(np.radians(17))
    dist = half_w / tan_h
    aspect = 1000 / 1600
    def at(fx, fy, depth):
        hw = (dist + depth) * tan_h
        return np.array([fx * hw, depth, fy * hw * aspect])
    air = [
        ("N2", (-0.70, 0.58, 12)), ("O2", (0.66, 0.66, 16)), ("H2O", (0.80, -0.38, 7)),
        ("N2", (-0.58, -0.64, 9)), ("NO", (0.30, -0.78, 20)), ("O3", (-0.86, 0.02, 18)),
        ("N2", (0.12, 0.86, 24)), ("CO2", (0.94, 0.16, 28)), ("O2", (-0.34, 0.90, 30)),
        ("N2", (-0.10, -0.94, 34)),
        ("O2", (-0.90, -0.78, -8)), ("N2", (0.92, 0.84, -10)),
    ]
    parts = [pair]
    for kind, (fx, fy, dep) in air:
        parts.append(set_roles(small_mol(kind, at(fx, fy, dep), rng), "gas"))
    atoms = combine(*parts)
    check_clashes(atoms, "atmos")
    meta = {"focus": [0.0, 0.0, 0.0], "partial": [[int(i_c), int(i_h)], [int(i_h), int(i_o)]],
            "glow": int(i_h)}
    save("atmos-oh", atoms, meta)


if __name__ == "__main__":
    import sys
    ALL = {"ru10-tio2": scene_ru10, "stm-au111": scene_stm, "re-graphene": scene_re_graphene,
           "hfa-ice": scene_hfa_ice, "atmos-oh": scene_atmos}
    for name in (sys.argv[1:] or ALL):    # python3 build.py atmos-oh  builds one scene
        ALL[name]()
