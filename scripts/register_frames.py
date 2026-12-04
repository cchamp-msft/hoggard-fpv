"""Georeference the reconstruction from the video's high nadir frames matched to the NC ortho.

For each high, downward-looking (undistorted) frame:
  SIFT frame <-> ortho, homography RANSAC  ->  frame pixel p  <->  ortho pixel q
  p -> nearest COLMAP observation with a 3D point (within 3 px) -> model point X
  q -> local (x, y), z = lidar surface (DSM) there              -> world point Y
All (X, Y) pairs -> similarity (Umeyama) inside RANSAC -> work/align.json + work/spawn.json.

Usage: python register_frames.py <undistorted_txt_model> <undistorted_images_dir> [out_json]
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import qvec_to_rot  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ORTHO_RES = 0.30


def read_model(txt):
    pts = {}
    for l in (txt / "points3D.txt").read_text().splitlines():
        if l and not l.startswith("#"):
            p = l.split()
            pts[int(p[0])] = np.array(list(map(float, p[1:4])))
    imgs = {}
    lines = [l for l in (txt / "images.txt").read_text().splitlines() if l and not l.startswith("#")]
    for i in range(0, len(lines), 2):
        h = lines[i].split()
        R = qvec_to_rot(np.array(list(map(float, h[1:5]))))
        t = np.array(list(map(float, h[5:8])))
        obs = np.array(lines[i + 1].split(), float).reshape(-1, 3) if lines[i + 1].strip() else np.zeros((0, 3))
        obs = obs[obs[:, 2] >= 0]
        imgs[h[9]] = (R, t, -R.T @ t, obs)
    return imgs, pts


def umeyama(X, Y):
    mx, my = X.mean(0), Y.mean(0)
    Xc, Yc = X - mx, Y - my
    U, S, Vt = np.linalg.svd(Yc.T @ Xc / len(X))
    D = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        D[2, 2] = -1
    R = U @ D @ Vt
    s = np.trace(np.diag(S) @ D) / (Xc ** 2).sum(1).mean()
    return s, R, my - s * R @ mx


def ransac_sim(X, Y, thresh=1.5, iters=5000, rng=np.random.default_rng(0), s_range=(1, 500)):
    best = None
    for _ in range(iters):
        idx = rng.choice(len(X), 3, replace=False)
        try:
            s, R, t = umeyama(X[idx], Y[idx])
        except np.linalg.LinAlgError:
            continue
        if not (s_range[0] < s < s_range[1]):
            continue
        r = np.linalg.norm((s * (R @ X.T)).T + t - Y, axis=1)
        inl = r < thresh
        if best is None or inl.sum() > best.sum():
            best = inl
    s, R, t = umeyama(X[best], Y[best])
    for _ in range(3):  # refit on inliers
        r = np.linalg.norm((s * (R @ X.T)).T + t - Y, axis=1)
        best = r < thresh
        s, R, t = umeyama(X[best], Y[best])
    return s, R, t, best


def main():
    model, imdir = Path(sys.argv[1]), Path(sys.argv[2])
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "work" / "align.json"
    imgs, pts = read_model(model)
    ups = np.array([-(v[0].T @ np.array([0, 1, 0.0])) for v in imgs.values()])
    up = ups.mean(0)
    up /= np.linalg.norm(up)
    hs = {n: v[2] @ up for n, v in imgs.items()}
    h0 = np.percentile(list(hs.values()), 5)
    cand = [n for n, v in imgs.items() if (v[0].T @ np.array([0, 0, 1.0])) @ -up > 0.55]
    cand = sorted(cand, key=lambda n: -(hs[n] - h0))[:40]
    print(f"{len(cand)} candidate nadir frames")

    meta = json.loads((ROOT / "gis" / "ortho_detail.json").read_text())
    half = meta["x_max"]
    ortho = cv2.imread(str(ROOT / "gis" / "ortho_detail.png"), cv2.IMREAD_GRAYSCALE)
    f = meta["res"] / ORTHO_RES
    ortho = cv2.resize(ortho, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    clahe = cv2.createCLAHE(2.0, (8, 8))
    ortho = clahe.apply(ortho)
    sift = cv2.SIFT_create(nfeatures=80000, contrastThreshold=0.015)
    kp_o, de_o = sift.detectAndCompute(ortho, None)
    flann = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 5}, {"checks": 100})
    g = np.load(ROOT / "gis" / "lidar_grids.npz")
    res0, gh, oz = float(g["d_res"]), float(g["d_half"]), float(g["origin_z"])
    dsm = g["d_dsm"]

    X, Y, src = [], [], []
    sift_f = cv2.SIFT_create(nfeatures=8000, contrastThreshold=0.01)
    for n in cand:
        im = cv2.imread(str(imdir / n), cv2.IMREAD_GRAYSCALE)
        # Frame GSD is much finer than the ortho; shrink so features live at similar scales.
        im_s = clahe.apply(cv2.resize(im, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
        kp, de = sift_f.detectAndCompute(im_s, None)
        if de is None or len(kp) < 50:
            continue
        m = flann.knnMatch(de, de_o, k=2)
        good = [a for a, b in (x for x in m if len(x) == 2) if a.distance < 0.82 * b.distance]
        if len(good) < 15:
            continue
        p = np.float32([kp[a.queryIdx].pt for a in good]) * 2.0
        q = np.float32([kp_o[a.trainIdx].pt for a in good])
        H, inl = cv2.findHomography(p, q, cv2.RANSAC, 5.0, maxIters=10000, confidence=0.999)
        if H is None or inl.sum() < 12:
            print(f"{n}: matches={len(good)} homography inliers={0 if inl is None else int(inl.sum())}")
            continue
        inl = inl.ravel() > 0
        p, q = p[inl], q[inl]
        obs = imgs[n][3]
        if not len(obs):
            continue
        tree = cKDTree(obs[:, :2])
        d, idx = tree.query(p, k=1)
        ok = d < 3.0
        for (pi, qi, oi) in zip(p[ok], q[ok], idx[ok]):
            pid = int(obs[oi, 2])
            if pid not in pts:
                continue
            x, y = -half + qi[0] * ORTHO_RES, half - qi[1] * ORTHO_RES
            r_, c_ = int((y + gh) / res0), int((x + gh) / res0)
            if not (0 <= r_ < dsm.shape[0] and 0 <= c_ < dsm.shape[1]):
                continue
            X.append(pts[pid])
            Y.append([x, y, float(dsm[r_, c_]) - oz])
            src.append(n)
        print(f"{n}: matches={len(good)} homography inliers={int(inl.sum())} with3D={int(ok.sum())}", flush=True)
    X, Y = np.array(X), np.array(Y)
    print(f"total correspondences: {len(X)} from {len(set(src))} frames")
    if len(X) < 12:
        raise SystemExit("too few correspondences")
    s, R, t, inl = ransac_sim(X, Y, thresh=2.0)
    r = np.linalg.norm((s * (R @ X.T)).T + t - Y, axis=1)
    print(f"similarity: scale={s:.3f} inliers={inl.sum()}/{len(X)} residual median={np.median(r[inl]):.2f} m "
          f"rms={np.sqrt((r[inl] ** 2).mean()):.2f} m")
    yaw = float(np.degrees(np.arctan2(R[1, 0], R[0, 0])))
    up_w = R @ up
    print(f"model up -> world: {up_w.round(3)} (should be ~[0,0,1])")
    result = {"scale": float(s), "R": R.tolist(), "t": t.tolist(), "yaw_deg": yaw,
              "inliers": int(inl.sum()), "rms_m": float(np.sqrt((r[inl] ** 2).mean())),
              "ground_z_local": 0.0, "method": "nadir-frames-to-ortho SIFT + lidar DSM, Umeyama RANSAC",
              "note": "X_local = scale * R @ X_colmap + t; local frame per scripts/geo.py"}
    out.write_text(json.dumps(result, indent=2))

    C = np.array([v[2] for v in imgs.values()])
    Cw = (s * (R @ C.T)).T + t
    gz = np.array([dsm.min() for _ in range(0)])
    first = sorted(imgs)[0]
    Rc, _, cc, _ = imgs[first]
    pos = s * (R @ cc) + t
    fwd = R @ (Rc.T @ np.array([0, 0, 1.0]))
    si_, sj_ = int((pos[1] + gh) / res0), int((pos[0] + gh) / res0)
    g_spawn = float(g["d_dtm"][si_, sj_] - oz)
    spawn = {"x": float(pos[0]), "y": float(pos[1]), "z": float(max(pos[2], g_spawn + 0.3)),
             "yaw": float(np.arctan2(-fwd[0], fwd[1])), "ground_z": g_spawn, "frame": first}
    (out.parent / "spawn.json").write_text(json.dumps(spawn, indent=2))
    ii = np.clip(((Cw[:, 1] + gh) / res0).astype(int), 0, dsm.shape[0] - 1)
    jj = np.clip(((Cw[:, 0] + gh) / res0).astype(int), 0, dsm.shape[1] - 1)
    agl = Cw[:, 2] - (g["d_dtm"][ii, jj] - oz)
    print(f"camera height above lidar ground: median {np.median(agl):.2f} m, min {agl.min():.2f}, max {agl.max():.2f}")
    print("spawn", spawn)


if __name__ == "__main__":
    main()
