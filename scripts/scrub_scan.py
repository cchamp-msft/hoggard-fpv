"""Scrub the photogrammetry scan: flatten what should be flat, drop floaters, keep the texture.

Input : work/scrub/scan_world.npz  (blender assemble_level.py -- <root> --dump-scan; welded, world frame)
Output: work/scrub/scrub.npz       (v = new vertex positions, keep = face mask; assemble_level applies it)
        work/scrub/regions.npz     (planar regions, for backing planes / debugging)
        work/scrub/report.png      (top-down region map)

Only vertex positions move, so UVs and the 8K atlas are untouched: the "paint" stays exactly where it was.

  1. Clean: drop stretched bridge triangles and small disconnected islands (floaters).
  2. Segment faces into connected regions of similar (smoothed) normal: up / down / vertical.
  3. Up-facing regions (ground, stair treads, table tops, planters): replace each vertex height with a
     robust, region-local smooth surface (median grid + normalized Gaussian), so gentle real slopes stay
     but the 10-30 cm photogrammetry lumps go. Regions never mix, so step edges stay sharp.
  4. Vertical and down-facing regions (walls, columns, canopy soffits): if a plane explains the region
     to within a few cm RMS, project its vertices onto that plane.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage, sparse
from scipy.sparse.csgraph import connected_components

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
W = ROOT / "work" / "scrub"

MAX_EDGE = 1.2        # m: longer triangle edges are bridging artifacts
MIN_ISLAND = 400      # faces: smaller disconnected pieces are floaters
SMOOTH_ITERS = 6      # normal smoothing passes over the face graph
JOIN_DEG = 18.0       # max normal angle between neighbouring faces in a region
MIN_REGION = 1.5      # m^2: smaller regions are left alone
GROUND_CELL = 0.20    # m: grid for up-facing height smoothing
GROUND_SIGMA = 0.45   # m: smoothing radius for up-facing regions
PLANE_RMS = 0.07      # m: max RMS for a vertical/down region to be treated as a plane
MAX_MOVE = 0.35       # m: never move a vertex further than this


def face_geometry(v, f):
    e = v[f]
    n = np.cross(e[:, 1] - e[:, 0], e[:, 2] - e[:, 0])
    a2 = np.linalg.norm(n, axis=1)
    n = n / np.maximum(a2, 1e-12)[:, None]
    L = np.linalg.norm(e[:, [1, 2, 0]] - e, axis=2).max(axis=1)
    return e.mean(axis=1), n, a2 / 2, L


def face_adjacency(f):
    """Sparse face-face adjacency over shared edges."""
    nf = len(f)
    ed = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    fid = np.tile(np.arange(nf), 3)
    key = ed[:, 0].astype(np.int64) * (f.max() + 1) + ed[:, 1]
    order = np.argsort(key, kind="stable")
    k, fo = key[order], fid[order]
    same = np.flatnonzero(k[1:] == k[:-1])
    a, b = fo[same], fo[same + 1]
    A = sparse.coo_matrix((np.ones(len(a) * 2, np.float32), (np.r_[a, b], np.r_[b, a])), shape=(nf, nf)).tocsr()
    return A, a, b


def smooth_heights(pts, cell, sigma):
    """Region-local smooth height surface: median per cell, normalized Gaussian, bilinear lookup."""
    lo = pts[:, :2].min(axis=0) - 2 * sigma
    ij = np.floor((pts[:, :2] - lo) / cell).astype(int)
    shape = ij.max(axis=0) + 1 + int(np.ceil(2 * sigma / cell))
    lin = ij[:, 0] * shape[1] + ij[:, 1]
    order = np.argsort(lin, kind="stable")
    ls, zs = lin[order], pts[order, 2]
    starts = np.r_[0, np.flatnonzero(np.diff(ls)) + 1]
    med = np.array([np.median(zs[s:e]) for s, e in zip(starts, np.r_[starts[1:], len(ls)])])
    grid = np.zeros(shape)
    wgt = np.zeros(shape)
    grid.flat[ls[starts]] = med
    wgt.flat[ls[starts]] = 1.0
    s = sigma / cell
    num = ndimage.gaussian_filter(grid, s, mode="nearest")
    den = ndimage.gaussian_filter(wgt, s, mode="nearest")
    surf = num / np.maximum(den, 1e-6)
    q = (pts[:, :2] - lo) / cell - 0.5
    return ndimage.map_coordinates(surf, [q[:, 0], q[:, 1]], order=1, mode="nearest")


def fit_plane(p, w):
    c = (p * w[:, None]).sum(0) / w.sum()
    d = p - c
    _, _, vt = np.linalg.svd(d * np.sqrt(w)[:, None], full_matrices=False)
    n = vt[2]
    r = d @ n
    return c, n, r


def find_tables(cen, col, keep):
    """Light-blue painted picnic tables: low blue blobs 2-4.5 m long. Returns placements and faces to drop."""
    r, g, b = col.astype(int).T
    blue = (b > r + 35) & (b > g + 5) & (b > 90) & keep
    res = 0.25
    lo = cen[:, :2].min(0)
    ij = ((cen[blue, :2] - lo) / res).astype(int)
    m = np.zeros(ij.max(0) + 1, bool)
    m[ij[:, 0], ij[:, 1]] = True
    lab, n = ndimage.label(ndimage.binary_closing(m, iterations=1))
    fl = lab[ij[:, 0], ij[:, 1]]
    P = cen[blue]
    sys.path.insert(0, str(Path(__file__).parent))
    from build_fences import dtm_sampler
    z_dtm = dtm_sampler()
    tables, drop = [], np.zeros(len(cen), bool)
    for k in range(1, n + 1):
        p = P[fl == k]
        if len(p) < 150:
            continue
        c = p[:, :2].mean(0)
        d = p[:, :2] - c
        _, V = np.linalg.eigh(d.T @ d / len(d))
        ax, ax2 = V[:, 1], V[:, 0]
        L, Wd = np.ptp(d @ ax), np.ptp(d @ ax2)
        near = np.linalg.norm(cen[:, :2] - c, axis=1)
        ring = (near > 2.2) & (near < 4.0) & keep & ~blue
        if ring.sum() < 50:
            continue
        gz = np.percentile(cen[ring, 2], 30)
        top = np.percentile(p[:, 2], 95) - gz
        dz = gz - float(z_dtm(np.array([c[0]]), np.array([c[1]]))[0])
        if os.environ.get("SCRUB_DEBUG_TABLES"):
            print(f"  blue blob at ({c[0]:.1f}, {c[1]:.1f}): n={len(p)} L={L:.1f} W={Wd:.1f} top={top:.2f} ground-DTM={dz:.2f}")
        # on the ground only: aerial footage also sees blue roof kit (HVAC units) of table size
        if not (2.0 < L < 5.2 and 1.0 < Wd < 2.2 and 0.2 < top < 1.1 and abs(dz) < 0.8):
            continue
        # drop the scanned blob: everything in the oriented box (+0.3 m) higher than 6 cm above ground
        q = cen[:, :2] - c
        inbox = (np.abs(q @ ax) < min(L, 3.0) / 2 + 0.3) & (np.abs(q @ ax2) < Wd / 2 + 0.3) & (cen[:, 2] > gz + 0.06) \
            & (cen[:, 2] < gz + 1.5)
        drop |= inbox
        tables.append(dict(x=float(c[0]), y=float(c[1]), z=float(gz), yaw=float(np.arctan2(ax[1], ax[0])),
                           length=2.4, width=1.7, height=0.76))  # all identical 8 ft tables
    return tables, drop


def known_tables(cen, n, keep, path):
    """Reuse earlier placements (e.g. work/scrub_v1/props.json) when colour detection fails (2026-12-04: DJI
    views painted sky-blue patches next to the tables, merging the blobs). Re-grounds each table on this scan
    and drops the scanned blob in its footprint."""
    sys.path.insert(0, str(Path(__file__).parent))
    from build_fences import dtm_sampler
    z_dtm = dtm_sampler()
    tables, drop = [], np.zeros(len(cen), bool)
    for t in json.loads(Path(path).read_text())["picnic_table"]:
        c = np.array([t["x"], t["y"]])
        ax = np.array([np.cos(t["yaw"]), np.sin(t["yaw"])])
        ax2 = np.array([-ax[1], ax[0]])
        q = cen[:, :2] - c
        near = np.linalg.norm(q, axis=1)
        # floor = up-facing scan faces around the table within 0.5 m of the lidar ground (not benches/stairs/walls)
        ring = (near > 1.8) & (near < 4.0) & keep & (n[:, 2] > 0.9)
        ring[ring] = np.abs(cen[ring, 2] - z_dtm(cen[ring, 0], cen[ring, 1])) < 0.5
        gz = float(np.median(cen[ring, 2])) if ring.sum() >= 50 else t["z"]
        drop |= (np.abs(q @ ax) < t["length"] / 2 + 0.3) & (np.abs(q @ ax2) < t["width"] / 2 + 0.3) \
            & (cen[:, 2] > gz + 0.06) & (cen[:, 2] < gz + 1.5)
        tables.append({**t, "z": gz})
    return tables, drop


LAYOUT = ROOT / "assets" / "layout" / "courtyard.json"   # scripts/courtyard_layout.py


def in_poly(xy, poly):
    """Even-odd point-in-polygon for many points."""
    poly = np.asarray(poly)
    inside = np.zeros(len(xy), bool)
    j = len(poly) - 1
    for i in range(len(poly)):
        (xi, yi), (xj, yj) = poly[i], poly[j]
        cross = (yi > xy[:, 1]) != (yj > xy[:, 1])
        xint = (xj - xi) * (xy[:, 1] - yi) / (yj - yi + 1e-12) + xi
        inside ^= cross & (xy[:, 0] < xint)
        j = i
    return inside


def apply_layout(cen, n, keep, path=LAYOUT):
    """Authored props (assets/layout/courtyard.json): ground each on the scan floor, drop the scanned blob in its
    footprint, clear scanned vegetation/furniture in the `clear` zones, and ground the path polylines.
    Returns ({kind: [placement]}, paths, drop mask)."""
    sys.path.insert(0, str(Path(__file__).parent))
    from build_fences import dtm_sampler
    z_dtm = dtm_sampler()
    lay = json.loads(Path(path).read_text())
    up = keep & (n[:, 2] > 0.9)
    up[up] = np.abs(cen[up, 2] - z_dtm(cen[up, 0], cen[up, 1])) < 0.6    # floor, not benches/stairs/roofs

    def floor(x, y, r0=0.0, r1=3.0):
        d = np.hypot(cen[:, 0] - x, cen[:, 1] - y)
        m = up & (d >= r0) & (d < r1)
        if m.sum() < 30:
            m = up & (d < 6.0)
        return float(np.median(cen[m, 2])) if m.sum() >= 10 else float(z_dtm(np.array([x]), np.array([y]))[0])

    drop = np.zeros(len(cen), bool)
    # double floor: where the scan has a floor on the lidar ground, a second "floor" 0.45+ m below it is a
    # reconstruction ghost (2026-12-04: FPV vs DJI depth maps disagree by up to ~0.9 m on the courtyard floor)
    cell = 0.5
    ij = np.floor(cen[:, :2] / cell).astype(np.int64)
    key = ij[:, 0] * 1_000_003 + ij[:, 1]
    good = np.unique(key[up & (np.abs(cen[:, 2] - z_dtm(cen[:, 0], cen[:, 1])) < 0.3)])
    nb = np.zeros(len(cen), bool)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            nb |= np.isin((ij[:, 0] + di) * 1_000_003 + ij[:, 1] + dj, good)
    ghost = nb & keep & (cen[:, 2] < z_dtm(cen[:, 0], cen[:, 1]) - 0.45)
    drop |= ghost
    print(f"  ghost floor: {ghost.sum()} faces 0.45+ m under a floor that sits on the lidar ground")
    for z in lay["clear"]:
        inz = in_poly(cen[:, :2], z["poly"])
        fl = up & inz
        off = float(np.median(cen[fl, 2] - z_dtm(cen[fl, 0], cen[fl, 1]))) if fl.sum() >= 30 else 0.0
        h = cen[:, 2] - z_dtm(cen[:, 0], cen[:, 1]) - off
        d = inz & keep & (h > z["zmin"]) & (h < z["zmax"])
        drop |= d
        print(f"  clear {z['name']}: {d.sum()} faces ({z['zmin']}..{z['zmax']} m over the floor)")
    props = {}
    for kind, items in lay["props"].items():
        for it in items:
            if "length" in it:          # furniture: floor around it, then empty its footprint
                gz = floor(it["x"], it["y"], 1.2, 3.5)
                c = np.array([it["x"], it["y"]])
                ax = np.array([np.cos(it["yaw"]), np.sin(it["yaw"])])
                q = cen[:, :2] - c
                drop |= (np.abs(q @ ax) < it["length"] / 2 + 0.3) & (np.abs(q @ np.array([-ax[1], ax[0]])) < it["width"] / 2 + 0.3)                     & (cen[:, 2] > gz + 0.06) & (cen[:, 2] < gz + it["height"] + 0.6)
            else:                       # plants: floor under the crown
                gz = floor(it["x"], it["y"], 0.0, max(1.5, it["w"] / 2))
            props.setdefault(kind, []).append({**it, "z": gz})
    paths = []
    for p in lay["paths"]:         # densify to ~1 m so the ribbon follows the floor
        pts = np.array(p["pts"] + ([p["pts"][0]] if p.get("closed") else []), float)
        dense = [pts[0]]
        for a, b in zip(pts[:-1], pts[1:]):
            k = max(1, int(np.ceil(np.linalg.norm(b - a))))
            dense += [a + (b - a) * t for t in np.arange(1, k + 1) / k]
        paths.append({**p, "closed": False, "pts": [[float(x), float(y), floor(x, y, 0.0, 1.0)] for x, y in dense]})
    ground = []
    for g in lay.get("ground", []):
        if g.get("drape"):          # follows the lidar ground, offset to the scan floor's median height over it
            fl = up & in_poly(cen[:, :2], g["poly"])
            off = float(np.median(cen[fl, 2] - z_dtm(cen[fl, 0], cen[fl, 1]))) if fl.sum() >= 30 else 0.0
            verts, tris = drape_mesh(g["poly"], lambda x, y, off=off: z_dtm(x, y) + off)
            ground.append({**g, "off": off, "z": float(np.median(verts[:, 2])),
                           "verts": verts.round(3).tolist(), "tris": tris.tolist()})
        else:
            ground.append({**g, "z": float(np.median([floor(x, y, 0.0, 2.5) for x, y in g["poly"]] +
                                                     [floor(*np.mean(g["poly"], axis=0), 0.0, 4.0)]))})

    def patch_z(g, x, y):
        return float(z_dtm(np.array([x]), np.array([y]))[0] + g["off"]) if g.get("drape") else g["z"]
    for g in ground:                # paths and props on a ground patch sit on the patch, not the removed scan floor
        for pth in paths:
            for q in pth["pts"]:
                if in_poly(np.array([q[:2]]), g["poly"])[0]:
                    q[2] = patch_z(g, q[0], q[1]) + 0.01
        for items in props.values():
            for it in items:
                if in_poly(np.array([[it["x"], it["y"]]]), g["poly"])[0]:
                    it["z"] = patch_z(g, it["x"], it["y"])
    return props, paths, ground, drop


def drape_mesh(poly, zf, step=1.0):
    """Triangulated polygon: boundary densified to `step` plus an interior grid, z = zf(x, y). CCW from above."""
    from scipy.spatial import Delaunay
    P = np.array(poly, float)
    pts = []
    for a, b in zip(P, np.roll(P, -1, axis=0)):
        k = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        pts += [a + (b - a) * t for t in np.arange(k) / k]
    lo, hi = P.min(0), P.max(0)
    gx, gy = np.meshgrid(np.arange(lo[0] + step / 2, hi[0], step), np.arange(lo[1] + step / 2, hi[1], step))
    grid = np.column_stack([gx.ravel(), gy.ravel()])
    pts = np.vstack([pts, grid[in_poly(grid, poly)]])
    tri = Delaunay(pts).simplices
    tri = tri[in_poly(pts[tri].mean(1), poly)]
    e1, e2 = pts[tri[:, 1]] - pts[tri[:, 0]], pts[tri[:, 2]] - pts[tri[:, 0]]
    cw = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0] < 0
    tri[cw] = tri[cw][:, [0, 2, 1]]
    return np.column_stack([pts, zf(pts[:, 0], pts[:, 1])]), tri


def roof_interior(cen, keep, edge=0.5, depth=1.5):
    """Scan roof surface inside the lidar building outlines, more than `edge` m in from the edge: noisy shards
    there (2026-12-04 flight review); the stub building's roof (0.3 m under the lidar roof) shows instead.
    The edge band (parapets, eaves, gutters seen from the courtyards) stays scanned."""
    from scipy import ndimage
    g = np.load(ROOT / "gis" / "lidar_grids.npz")
    res, half, oz = float(g["d_res"]), float(g["d_half"]), float(g["origin_z"])
    dsm, dtm = g["d_dsm"] - oz, g["d_dtm"] - oz
    inner = ndimage.binary_erosion((g["d_bld"] > 0) & (dsm - dtm > 2.5), iterations=int(round(edge / res)))
    rc = [(cen[:, 1] + half) / res - 0.5, (cen[:, 0] + half) / res - 0.5]
    m = ndimage.map_coordinates(inner.astype(np.float32), rc, order=0, mode="constant") > 0.5
    return keep & m & (cen[:, 2] > ndimage.map_coordinates(dsm, rc, order=1, mode="nearest") - depth)


def above_lidar_top(cen, keep, margin=1.0, min_h=2.0):
    """Scan surface more than `margin` above the highest lidar return within 1 m (and > min_h over the ground):
    roof-edge tatters and sheets in the air above anything that exists (2026-12-04 flight review)."""
    from scipy import ndimage
    g = np.load(ROOT / "gis" / "lidar_grids.npz")
    res, half, oz = float(g["d_res"]), float(g["d_half"]), float(g["origin_z"])
    top = ndimage.maximum_filter(g["d_dsm"] - oz, size=2 * int(round(1.0 / res)) + 1)
    rc = [(cen[:, 1] + half) / res - 0.5, (cen[:, 0] + half) / res - 0.5]
    zt = ndimage.map_coordinates(top, rc, order=1, mode="nearest")
    zg = ndimage.map_coordinates(g["d_dtm"] - oz, rc, order=1, mode="nearest")
    return keep & (cen[:, 2] > zt + margin) & (cen[:, 2] - zg > min_h)


def main():
    s = np.load(W / "scan_world.npz")
    v, f, col = s["v"].astype(np.float64), s["f"], s["col"]
    nf = len(f)
    cen, n, area, L = face_geometry(v, f)
    A, ea, eb = face_adjacency(f)

    # 1. clean
    keep = L < MAX_EDGE
    Ak = A[keep][:, keep]
    nc, lab = connected_components(Ak, directed=False)
    sizes = np.bincount(lab, minlength=nc)
    small = sizes[lab] < MIN_ISLAND
    kidx = np.flatnonzero(keep)
    keep[kidx[small]] = False
    print(f"clean: {nf - keep.sum()} of {nf} faces dropped ({(L >= MAX_EDGE).sum()} stretched, "
          f"{small.sum()} in {np.sum(sizes < MIN_ISLAND)} islands)")

    if LAYOUT.exists() and not os.environ.get("SCRUB_NO_LAYOUT"):
        # authored dressing (scripts/courtyard_layout.py) replaces the table detection
        props, paths, ground, ldrop = apply_layout(cen, n, keep)
        keep &= ~ldrop
        (W / "props.json").write_text(json.dumps({**props, "_paths": paths, "_ground": ground}, indent=1))
        print(f"layout: {sum(map(len, props.values()))} props, {len(paths)} paths ({ldrop.sum()} scan faces dropped)")
    if not os.environ.get("SCRUB_NO_LIDAR_TOP"):
        hi = above_lidar_top(cen, keep)
        keep &= ~hi
        print(f"above the lidar top: {hi.sum()} faces dropped")
    if not os.environ.get("SCRUB_KEEP_ROOFS"):
        rf = roof_interior(cen, keep)
        keep &= ~rf
        print(f"roof interiors: {rf.sum()} faces dropped (stub roofs show)")
    else:
        known = os.environ.get("SCRUB_TABLES_FROM")   # props.json with placements to reuse instead of detecting
        tables, tdrop = known_tables(cen, n, keep, known) if known else find_tables(cen, col, keep)
        keep &= ~tdrop
        (W / "props.json").write_text(json.dumps({"picnic_table": tables}, indent=1))
        print(f"tables: {len(tables)} replaced ({tdrop.sum()} scan faces dropped)")

    # 2. segment
    ns = n * area[:, None]
    for _ in range(SMOOTH_ITERS):
        ns = A @ ns + ns
        ns /= np.maximum(np.linalg.norm(ns, axis=1), 1e-12)[:, None]
    cls = np.full(nf, 0, np.int8)            # 0 other, 1 up, 2 down, 3 vertical
    cls[ns[:, 2] > 0.85] = 1
    cls[ns[:, 2] < -0.85] = 2
    cls[np.abs(ns[:, 2]) < 0.25] = 3
    cos_j = np.cos(np.radians(JOIN_DEG))
    ok = keep[ea] & keep[eb] & (cls[ea] == cls[eb]) & (cls[ea] > 0) & ((ns[ea] * ns[eb]).sum(1) > cos_j)
    G = sparse.coo_matrix((np.ones(ok.sum()), (ea[ok], eb[ok])), shape=(nf, nf))
    nreg, reg = connected_components(G, directed=False)
    reg_area = np.bincount(reg, weights=area * keep, minlength=nreg)
    big = (reg_area[reg] >= MIN_REGION) & (cls > 0) & keep
    reg = np.where(big, reg, -1)

    # vertex -> region with the largest incident area
    vreg = np.full(len(v), -1)
    best = np.zeros(len(v))
    for k in range(3):
        vi = f[:, k]
        a = np.where(reg >= 0, area, 0)
        order = np.argsort(a)          # larger areas written last win
        better = a[order] > best[vi[order]]
        vreg[vi[order[better]]] = reg[order[better]]
        best[vi[order[better]]] = a[order[better]]

    v_new = v.copy()
    stats = {1: [0, 0.0], 2: [0, 0.0], 3: [0, 0.0]}
    planes = []
    ids = np.unique(reg[reg >= 0])
    face_order = np.argsort(reg, kind="stable")
    rs = reg[face_order]
    bounds = np.searchsorted(rs, ids), np.searchsorted(rs, ids, side="right")
    for rid, b0, b1 in zip(ids, *bounds):
        fi = face_order[b0:b1]
        c = cls[fi[0]]
        vi = np.flatnonzero(vreg == rid)
        if len(vi) < 10:
            continue
        p = v[vi]
        if c == 1:
            z = smooth_heights(p, GROUND_CELL, GROUND_SIGMA)
            dz = np.clip(z - p[:, 2], -MAX_MOVE, MAX_MOVE)
            v_new[vi, 2] = p[:, 2] + dz
            stats[1][0] += 1
            stats[1][1] += area[fi].sum()
        else:
            w = np.ones(len(vi))
            for _ in range(3):          # IRLS: down-weight outliers (e.g. a lamp on a soffit)
                cpl, npl, r = fit_plane(p, w)
                w = 1.0 / np.maximum(np.abs(r) / 0.05, 1.0)
            inl = np.abs(r) < 0.15
            rms = np.sqrt(np.mean(r[inl] ** 2)) if inl.any() else 1.0
            if rms > PLANE_RMS or inl.mean() < 0.85:
                continue
            mv = np.where(inl, r, 0.0)
            v_new[vi] = p - np.clip(mv, -MAX_MOVE, MAX_MOVE)[:, None] * npl
            planes.append((rid, c, *cpl, *npl, area[fi].sum(), *np.median(col[fi], axis=0)))
            stats[c][0] += 1
            stats[c][1] += area[fi].sum()
    d = np.linalg.norm(v_new - v, axis=1)
    print(f"up regions {stats[1][0]} ({stats[1][1]:.0f} m2), down planes {stats[2][0]} ({stats[2][1]:.0f} m2), "
          f"wall planes {stats[3][0]} ({stats[3][1]:.0f} m2); vertex moves p50/p90/p99 = "
          f"{np.percentile(d[d > 0], [50, 90, 99]).round(3) if (d > 0).any() else 0}")
    # sunken floor: kept floor more than 0.45 m below the lidar ground is a reconstruction error (2026-12-04:
    # ~8k vertices, median 0.76 m low, DJI-only floor patches in the main courtyard and the cubby, where the
    # lidar shows flat open ground). Lift them onto the lidar ground; pit side walls collapse with them.
    # (The drop just ahead of the spawn is real: the take-off is on the raised blue stage.)
    sys.path.insert(0, str(Path(__file__).parent))
    from build_fences import dtm_sampler
    z_dtm = dtm_sampler()
    upf = keep & (n[:, 2] > 0.85)
    on_floor = np.zeros(len(v_new), bool)
    on_floor[f[upf].ravel()] = True
    zd = z_dtm(v_new[:, 0], v_new[:, 1])
    low = on_floor & (v_new[:, 2] < zd - 0.45)
    walls = np.zeros(len(v_new), bool)                       # side-wall vertices of those pits
    adj = keep & np.isin(f, np.flatnonzero(low)).any(1)
    walls[f[adj].ravel()] = True
    low |= walls & (v_new[:, 2] < zd - 0.15)
    v_new[low, 2] = zd[low] - 0.02
    print(f"sunken floor: {low.sum()} vertices lifted onto the lidar ground")
    np.savez_compressed(W / "scrub.npz", v=v_new.astype(np.float32), keep=keep)
    save_open_ground(cen, cls, keep)
    np.savez_compressed(W / "regions.npz", reg=reg, cls=cls, planes=np.array(planes, np.float64))
    report(v, f, cen, cls, reg, keep)


def save_open_ground(cen, cls, keep, res=0.5, max_above=0.8):
    """Plan-view mask of ground the scan actually saw (up-facing, within max_above m of the lidar DTM).

    build_env_data.py cuts this out of the OSM stub buildings: where the camera saw open ground, there is no
    building, whatever the (often 1-3 m off) OSM outline says.
    """
    sys.path.insert(0, str(Path(__file__).parent))
    from build_fences import dtm_sampler
    z_dtm = dtm_sampler()
    g = keep & (cls == 1)
    g &= cen[:, 2] < z_dtm(cen[:, 0], cen[:, 1]) + max_above
    p = cen[g, :2]
    use_layout = LAYOUT.exists() and not os.environ.get("SCRUB_NO_LAYOUT")
    # the grid must also cover authored zones that lie beyond the ground the scan saw
    zone_pts = np.vstack([np.array(z["poly"]) for z in (lambda l: l["clear"] + l.get("ground", []))(
        json.loads(LAYOUT.read_text()))]) if use_layout else p
    lo = np.floor(np.minimum(p.min(0), zone_pts.min(0))) - 2
    ij = ((p - lo) / res).astype(int)
    m = np.zeros(((np.maximum(p.max(0), zone_pts.max(0)) - lo) / res).astype(int) + 5, bool)
    m[ij[:, 0], ij[:, 1]] = True
    m = ndimage.binary_closing(m, iterations=2)
    m = ndimage.binary_opening(m, iterations=2)   # drop specks: needs >= ~2.5 m of seen ground
    if use_layout:
        # authored courtyard zones are open air by definition (their scan floor may have been removed)
        lay = json.loads(LAYOUT.read_text())
        gx, gy = np.meshgrid(lo[0] + (np.arange(m.shape[0]) + 0.5) * res, lo[1] + (np.arange(m.shape[1]) + 0.5) * res,
                             indexing="ij")
        pts = np.column_stack([gx.ravel(), gy.ravel()])
        for z in lay["clear"] + lay.get("ground", []):
            m |= in_poly(pts, z["poly"]).reshape(m.shape)
    np.savez_compressed(W / "open_ground.npz", mask=m, x0=lo[0], y0=lo[1], res=res)
    print(f"open ground seen by the scan: {m.sum() * res * res:.0f} m2")


def report(v, f, cen, cls, reg, keep, res=0.1):
    import cv2
    lo, hi = cen[:, :2].min(0), cen[:, :2].max(0)
    W_, H_ = ((hi - lo) / res).astype(int) + 1
    img = np.full((H_, W_, 3), 30, np.uint8)
    rng = np.random.default_rng(0)
    pal = rng.integers(60, 255, (reg.max() + 2, 3)).astype(np.uint8)
    order = np.argsort(cen[:, 2])
    x = ((cen[order, 0] - lo[0]) / res).astype(int)
    y = (H_ - 1 - (cen[order, 1] - lo[1]) / res).astype(int)
    c = np.where(reg[order, None] >= 0, pal[reg[order] + 1], 90)
    c[~keep[order]] = (0, 0, 255)
    img[y, x] = c
    cv2.imwrite(str(W / "report.png"), img)


if __name__ == "__main__":
    main()
