"""Estimate the similarity transform (scale, rotation, translation) taking the COLMAP
model into the local metric frame of geo.py, using USGS lidar as the reference.

1. Gravity: RANSAC the dominant near-horizontal low plane (courtyard/ground) in the
   sparse cloud, seeded by the average camera 'down' vector.
2. Plan-view registration: points on vertical structure (walls, 0.7-5 m above the
   ground plane) are projected to 2D and matched against lidar building/structure
   edges with a brute-force search over scale and yaw; translation for each
   (scale, yaw) comes from FFT cross-correlation.
3. Z offset: SfM ground plane -> lidar DTM at the matched location.

Usage: python align_to_lidar.py <colmap_txt_model_dir> [out_json]
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage
import scipy.fft as sfft

sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import read_images, read_points  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def ransac_plane(pts, normal_hint, iters=4000, thresh=0.02, max_angle_deg=30, rng=np.random.default_rng(0)):
    best, best_inl = None, None
    cos_lim = np.cos(np.radians(max_angle_deg))
    for _ in range(iters):
        s = pts[rng.choice(len(pts), 3, replace=False)]
        n = np.cross(s[1] - s[0], s[2] - s[0])
        nn = np.linalg.norm(n)
        if nn < 1e-12:
            continue
        n /= nn
        if n @ normal_hint < 0:
            n = -n
        if n @ normal_hint < cos_lim:
            continue
        d = -(n @ s[0])
        inl = np.abs(pts @ n + d) < thresh
        if best_inl is None or inl.sum() > best_inl.sum():
            best, best_inl = (n, d), inl
    # Refine with SVD on inliers.
    p = pts[best_inl]
    c = p.mean(0)
    n = np.linalg.svd(p - c)[2][-1]
    if n @ normal_hint < 0:
        n = -n
    return n, -(n @ c), best_inl


def rot_from_to(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), a @ b
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def main():
    model = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "work" / "align.json"
    imgs = read_images(model / "images.txt")
    xyz, rgb, err, tl = read_points(model / "points3D.txt")
    good = (err < 1.5) & (tl >= 3)
    xyz = xyz[good]
    centres = np.array([v[2] for v in imgs.values()])
    # Camera 'up' in world = -(R^T @ [0,1,0]) (COLMAP camera y points down).
    ups = np.array([-(v[0].T @ np.array([0, 1, 0.0])) for v in imgs.values()])
    up_hint = ups.mean(0)
    up_hint /= np.linalg.norm(up_hint)

    # Scale-free threshold: fraction of scene extent.
    extent = np.percentile(np.linalg.norm(xyz - np.median(xyz, 0), axis=1), 90)
    # Ground = plane below most cameras; restrict to the lower half of points along up_hint.
    h = xyz @ up_hint
    low = xyz[h < np.percentile(h, 50)]
    n, d, inl = ransac_plane(low, up_hint, thresh=0.004 * extent, max_angle_deg=35)
    print(f"ground plane: normal·hint={n @ up_hint:.3f}, inliers={inl.sum()}/{len(low)}")

    # Level: rotate so n -> +Z, ground at z=0.
    R1 = rot_from_to(n, np.array([0, 0, 1.0]))
    P = (R1 @ xyz.T).T
    C = (R1 @ centres.T).T
    z0 = -d  # n·x + d = 0  ->  n·x = -d ; after rotation z = n·x
    P[:, 2] -= z0
    C[:, 2] -= z0
    print(f"camera heights (model units): median {np.median(C[:, 2]):.3f}, min {C[:, 2].min():.3f}, max {C[:, 2].max():.3f}")

    # ---- Lidar reference rasters (0.5 m) ----
    g = np.load(ROOT / "gis" / "lidar_grids.npz")
    res0, half = float(g["d_res"]), float(g["d_half"])
    ndsm = np.clip(g["d_dsm"] - g["d_dtm"], 0, None)
    bld = g["d_bld"] > 0.5
    edges = bld ^ ndimage.binary_erosion(bld, iterations=1)
    dist = ndimage.distance_transform_edt(~edges) * res0
    T = {
        "edge": np.exp(-(dist / 1.0) ** 2),                                   # walls near building outlines
        "inside": ndimage.binary_erosion(bld, iterations=3).astype(float),    # deep inside a roof footprint
    }
    HBINS = [(2.0, 4.0), (4.0, 7.0), (7.0, 11.0), (11.0, 30.0)]
    for lo, hi in HBINS:   # an elevated point must sit where the lidar surface is at least that high
        T[f"h{lo}"] = (ndsm >= lo - 0.75).astype(float)

    # Only use points reasonably near the flight path (distant background points are noisy).
    from scipy.spatial import cKDTree
    dcam, _ = cKDTree(C).query(P, k=1)
    near = dcam < 0.6
    Pn = P[near]
    print(f"points near flight path: {near.sum()} / {len(P)}")

    def pyramid(res):
        f = int(round(res / res0))
        out = {}
        for k, a in T.items():
            n = a.shape[0] // f
            out[k] = a[:n * f, :n * f].reshape(n, f, n, f).mean(axis=(1, 3))
        return out

    def fft_ctx(res, kmax_m):
        Tr = pyramid(res)
        n = next(iter(Tr.values())).shape[0]
        N = 1 << int(np.ceil(np.log2(n + kmax_m / res + 2)))
        F = {k: sfft.rfft2(a, s=(N, N), workers=-1) for k, a in Tr.items()}
        return {"res": res, "N": N, "n": n, "F": F}

    def corr(ctx, key, K):
        N = ctx["N"]
        FK = sfft.rfft2(K, s=(N, N), workers=-1)
        return sfft.irfft2(ctx["F"][key] * np.conj(FK), s=(N, N), workers=-1)

    W = {"edge": 1.0, "h": 1.5, "cam": 1.0, "gnd": 0.5}
    campus = 170.0

    def evaluate(ctx, s, yaw):
        res, N = ctx["res"], ctx["N"]
        c, si = np.cos(yaw), np.sin(yaw)
        Rm = np.array([[c, si], [-si, c]])
        h = Pn[:, 2] * s
        xy = s * (Pn[:, :2] @ Rm)
        cxy = s * (C[:, :2] @ Rm)
        mn = np.minimum(xy.min(0), cxy.min(0))
        ext = (np.maximum(xy.max(0), cxy.max(0)) - mn) / res
        if ext.max() + ctx["n"] + 2 > N:
            return None

        def K(sel_xy, cap=3.0):
            ij = np.floor((sel_xy - mn) / res).astype(int)
            k = np.zeros((int(ext[1]) + 1, int(ext[0]) + 1))
            np.add.at(k, (ij[:, 1], ij[:, 0]), 1.0)
            return np.minimum(k, cap), max(len(sel_xy), 1)

        score = np.zeros((N, N))
        wall = (h > 0.7) & (h < 5.0)
        if wall.sum() < 100:
            return None
        k, n = K(xy[wall]); score += W["edge"] * corr(ctx, "edge", k) / k.sum()
        nh = 0
        hs = np.zeros((N, N))
        for lo, hi in HBINS:
            sel = (h >= lo) & (h < hi)
            if sel.sum() < 20:
                continue
            k, n = K(xy[sel]); hs += corr(ctx, f"h{lo}", k)  # unnormalised: weighted by count
            nh += k.sum()
        if nh:
            score += W["h"] * hs / nh
        gsel = np.abs(h) < 0.25
        if gsel.sum():
            k, n = K(xy[gsel]); score -= W["gnd"] * corr(ctx, "inside", k) / k.sum()
        low = C[:, 2] * s < 2.5
        if low.sum():
            k, n = K(cxy[low], cap=1e9); score -= W["cam"] * corr(ctx, "inside", k) / k.sum()
        # Shift (r, c): kernel min corner at target cell (r, c). Keep flight centroid on campus,
        # and only shifts that keep the kernel inside the target (no wrap-around).
        cen = np.median(cxy, 0) - mn
        rr = np.arange(N)[:, None]; cc = np.arange(N)[None, :]
        cx = cc * res - half + cen[0]; cy = rr * res - half + cen[1]
        bad = (np.abs(cx) > campus) | (np.abs(cy) > campus) | (rr > ctx["n"]) | (cc > ctx["n"])
        score[bad] = -np.inf
        r, cidx = np.unravel_index(np.argmax(score), score.shape)
        return (float(score[r, cidx]), s, yaw, cidx * res - half - mn[0], r * res - half - mn[1])

    def search(ctx, scales, yaws, label):
        best = None
        for s_ in scales:
            for yaw in yaws:
                e = evaluate(ctx, s_, yaw)
                if e and (best is None or e[0] > best[0]):
                    best = e
        print(f"{label}: score={best[0]:.3f} scale={best[1]:.2f} yaw={np.degrees(best[2]):.1f} "
              f"t=({best[3]:.1f},{best[4]:.1f})", flush=True)
        return best

    # Scale prior: a freestyle FPV flight's median height above the ground plane is ~1-8 m.
    med_h = float(np.median(C[:, 2]))
    s_lo, s_hi = 1.5 / med_h, 8.0 / med_h
    print(f"scale search range {s_lo:.1f} .. {s_hi:.1f} (median camera height {med_h:.4f} units)")
    span_units = float(np.ptp(np.vstack([Pn[:, :2], C[:, :2]]), axis=0).max()) * 1.5
    ctx2 = fft_ctx(2.0, span_units * s_hi)
    cands = []
    for s_ in np.exp(np.linspace(np.log(s_lo), np.log(s_hi), 36)):
        for yaw in np.radians(np.arange(0, 360, 3.0)):
            e = evaluate(ctx2, s_, yaw)
            if e:
                cands.append(e)
    cands.sort(key=lambda e: -e[0])
    print("top coarse:", [(round(e[0], 3), round(e[1], 1), round(float(np.degrees(e[2])), 0)) for e in cands[:6]], flush=True)
    # Refine the best few distinct candidates at 0.5 m.
    ctx05 = fft_ctx(0.5, span_units * s_hi)
    best = None
    seen = []
    for e in cands:
        if any(abs(np.log(e[1] / q[1])) < 0.1 and abs(np.angle(np.exp(1j * (e[2] - q[2])))) < np.radians(10) for q in seen):
            continue
        seen.append(e)
        r = search(ctx05, e[1] * np.exp(np.linspace(-0.08, 0.08, 9)), e[2] + np.radians(np.arange(-3, 3.01, 1.0)), "refine")
        if best is None or r[0] > best[0]:
            best = r
        if len(seen) >= 4:
            break
    best = search(ctx05, best[1] * np.exp(np.linspace(-0.02, 0.02, 9)), best[2] + np.radians(np.arange(-1, 1.01, 0.25)), "final")
    score, s, yaw, tx, ty = best
    res = res0

    # Compose full similarity: X_local = s * Rz(yaw) * R1 * x + t, z shifted to lidar ground.
    c, si = np.cos(yaw), np.sin(yaw)
    Rz = np.array([[c, -si, 0], [si, c, 0], [0, 0, 1]])
    R = Rz @ R1
    t = np.array([tx, ty, -s * z0])
    # Ground height in lidar at the centroid of the aligned cameras.
    Cw = (s * (R @ centres.T)).T + t
    cx, cy = np.median(Cw[:, 0]), np.median(Cw[:, 1])
    ci, cj = int((cy + half) / res), int((cx + half) / res)
    ground_z = float(np.median(g["d_dtm"][ci - 20:ci + 20, cj - 20:cj + 20]) - float(g["origin_z"]))
    t[2] += ground_z
    result = {"scale": float(s), "R": R.tolist(), "t": t.tolist(), "score": float(score),
              "yaw_deg": float(np.degrees(yaw)), "ground_z_local": ground_z,
              "note": "X_local = scale * R @ X_colmap + t; local frame per scripts/geo.py, z relative to origin_z"}
    out.write_text(json.dumps(result, indent=2))
    print("wrote", out)

    # Spawn: first frame of the flight, heading = horizontal projection of the camera's optical axis.
    first = sorted(imgs)[0]
    Rc, _, cc = imgs[first]
    pos = s * (R @ cc) + t
    fwd = R @ (Rc.T @ np.array([0, 0, 1.0]))
    # Godot yaw: rotation about +Y; 0 looks toward -Z (north). Positive yaw turns toward -X (west).
    yaw = float(np.arctan2(-fwd[0], fwd[1]))
    si, sj = int((pos[1] + half) / res), int((pos[0] + half) / res)
    g_spawn = float(g["d_dtm"][si, sj] - float(g["origin_z"]))
    spawn = {"x": float(pos[0]), "y": float(pos[1]), "z": float(max(pos[2], g_spawn + 0.3)), "yaw": yaw,
             "ground_z": g_spawn, "frame": first}
    (out.parent / "spawn.json").write_text(json.dumps(spawn, indent=2))
    print("spawn", spawn)


if __name__ == "__main__":
    main()
