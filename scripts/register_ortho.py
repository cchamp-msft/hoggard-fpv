"""Georeference the reconstruction by registering a top-down render of it to the NC ortho.

1. Level the cloud with the ground plane (same as align_to_lidar.py).
2. Render a nadir colour image of the levelled cloud (highest point per pixel wins: roofs over ground).
3. SIFT-match that render against the ortho (several render resolutions, since scale is unknown) and
   fit a 2D similarity with RANSAC -> scale, yaw, translation.
4. Write work/align.json (+ spawn.json) in the same format align_to_lidar.py produces.

Usage: python register_ortho.py <colmap_txt_model> [cloud.ply] [out_json]
  cloud.ply: optional dense fused cloud (COLMAP fused.ply) in the same model coordinates.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import read_images, read_points  # noqa: E402
import align_to_lidar as A  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ORTHO_RES = 0.30  # m/px of the ortho used for matching (downsampled from 0.15)


def read_ply_xyzrgb(path):
    with open(path, "rb") as f:
        header = b""
        while not header.endswith(b"end_header\n"):
            header += f.readline()
        h = header.decode()
        n = int([l for l in h.splitlines() if l.startswith("element vertex")][0].split()[-1])
        props = [l.split() for l in h.splitlines() if l.startswith("property")]
        tmap = {"float": "f4", "float32": "f4", "double": "f8", "uchar": "u1", "uint8": "u1", "int": "i4"}
        dt = np.dtype([(p[2], "<" + tmap[p[1]]) for p in props])
        a = np.frombuffer(f.read(n * dt.itemsize), dt, count=n)
    return np.column_stack([a["x"], a["y"], a["z"]]).astype(np.float64), \
        np.column_stack([a["red"], a["green"], a["blue"]]).astype(np.uint8)


def level(imgs, xyz):
    centres = np.array([v[2] for v in imgs.values()])
    ups = np.array([-(v[0].T @ np.array([0, 1, 0.0])) for v in imgs.values()])
    hint = ups.mean(0)
    hint /= np.linalg.norm(hint)
    h = xyz @ hint
    low = xyz[h < np.percentile(h, 50)]
    extent = np.percentile(np.linalg.norm(xyz - np.median(xyz, 0), axis=1), 90)
    n, d, _ = A.ransac_plane(low[np.random.default_rng(0).choice(len(low), min(len(low), 200000), replace=False)],
                             hint, thresh=0.004 * extent, max_angle_deg=35)
    R1 = A.rot_from_to(n, np.array([0, 0, 1.0]))
    return R1, -d, centres


def render_topdown(P, rgb, px, lo, hi, splat=1):
    w = int(np.ceil((hi[0] - lo[0]) / px)) + 1
    h = int(np.ceil((hi[1] - lo[1]) / px)) + 1
    img = np.zeros((h, w, 3), np.uint8)
    zbuf = np.full((h, w), -np.inf)
    c = ((P[:, 0] - lo[0]) / px).astype(int)
    r = (h - 1 - (P[:, 1] - lo[1]) / px).astype(int)
    ok = (c >= 0) & (c < w) & (r >= 0) & (r < h)
    order = np.argsort(P[ok, 2])  # ascending: later (higher) points overwrite
    rr, cc, col = r[ok][order], c[ok][order], rgb[ok][order]
    img[rr, cc] = col[:, ::-1]  # BGR
    zbuf[rr, cc] = P[ok, 2][order]
    if splat > 1:
        mask = (img.sum(2) > 0).astype(np.uint8)
        dil = cv2.dilate(img, np.ones((splat, splat), np.uint8))
        img = np.where(mask[..., None] > 0, img, dil)
    return img


def main():
    model = Path(sys.argv[1])
    cloud = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].endswith(".ply") else None
    out = Path(sys.argv[-1]) if sys.argv[-1].endswith(".json") else ROOT / "work" / "align.json"
    imgs = read_images(model / "images.txt")
    if cloud:
        xyz, rgb = read_ply_xyzrgb(cloud)
    else:
        xyz, rgb, err, tl = read_points(model / "points3D.txt")
        keep = (err < 1.5) & (tl >= 3)
        xyz, rgb = xyz[keep], rgb[keep]
    R1, z0, centres = level(imgs, xyz)
    P = (R1 @ xyz.T).T
    P[:, 2] -= z0
    C = (R1 @ centres.T).T
    C[:, 2] -= z0
    # Only the area around the flight (drop far background).
    from scipy.spatial import cKDTree
    dcam, _ = cKDTree(C).query(P, k=1)
    sel = dcam < 0.8
    P, rgb = P[sel], rgb[sel]
    lo = np.percentile(P[:, :2], 0.5, axis=0)
    hi = np.percentile(P[:, :2], 99.5, axis=0)
    print(f"cloud points used: {len(P)}; extent (model units) {hi - lo}")

    ortho = cv2.imread(str(ROOT / "gis" / "ortho_detail.png"))
    meta = json.loads((ROOT / "gis" / "ortho_detail.json").read_text())
    f = meta["res"] / ORTHO_RES
    ortho = cv2.resize(ortho, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    half = meta["x_max"]
    sift = cv2.SIFT_create(nfeatures=60000, contrastThreshold=0.02)
    g_o = cv2.cvtColor(ortho, cv2.COLOR_BGR2GRAY)
    kp_o, de_o = sift.detectAndCompute(g_o, None)
    print("ortho keypoints", len(kp_o))
    flann = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 5}, {"checks": 64})

    med_h = float(np.median(C[:, 2]))
    best = None
    # Try render pixel sizes so that 1 px ~ 0.1-0.6 m for plausible scales (1.5-8 m median flight height).
    for metres_per_px in (0.15, 0.3, 0.6):
        for s_guess in (2.0 / med_h, 4.0 / med_h, 7.0 / med_h):
            px = metres_per_px / s_guess
            splat = 3 if cloud is None else 1
            img = render_topdown(P, rgb, px, lo, hi, splat=splat)
            if max(img.shape[:2]) > 6000 or max(img.shape[:2]) < 150:
                continue
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            kp, de = sift.detectAndCompute(g, (g > 0).astype(np.uint8) * 255)
            if de is None or len(kp) < 30:
                continue
            m = flann.knnMatch(de, de_o, k=2)
            good = [a for a, b in (x for x in m if len(x) == 2) if a.distance < 0.8 * b.distance]
            if len(good) < 12:
                continue
            src = np.float32([kp[a.queryIdx].pt for a in good])
            dst = np.float32([kp_o[a.trainIdx].pt for a in good])
            M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=4.0,
                                                 maxIters=20000, confidence=0.999)
            if M is None:
                continue
            ninl = int(inl.sum())
            sc = float(np.hypot(M[0, 0], M[1, 0]))
            print(f"render {metres_per_px} m/px guess s={s_guess:.1f}: kp={len(kp)} matches={len(good)} inliers={ninl} "
                  f"pixel-scale={sc:.3f}", flush=True)
            if best is None or ninl > best[0]:
                best = (ninl, M, px, img, src[inl.ravel() > 0], dst[inl.ravel() > 0])
    if best is None or best[0] < 10:
        raise SystemExit("no reliable registration found")
    ninl, M, px, img, si, di = best
    # Pixel maps: render (u,v) -> model (x,y) = (lo_x + u*px, lo_y + (H-1-v)*px)
    #             ortho (u,v) -> local (x,y) = (-half + u*r, half - v*r)
    H = img.shape[0]
    r = ORTHO_RES
    a, b = M[0, 0], M[1, 0]
    rot_px = np.arctan2(b, a)            # rotation in image (y-down) coordinates
    s_px = np.hypot(a, b)                # ortho px per render px
    scale = s_px * r / px                # metres per model unit
    yaw = -rot_px                        # y-down image rotation -> y-up world rotation
    # Translation: map model origin through the chain.
    def model_to_local(x, y):
        u, v = (x - lo[0]) / px, (H - 1) - (y - lo[1]) / px
        uo, vo = M @ np.array([u, v, 1.0])
        return -half + uo * r, half - vo * r
    tx, ty = model_to_local(0.0, 0.0)
    c_, s_ = np.cos(yaw), np.sin(yaw)
    Rz = np.array([[c_, -s_, 0], [s_, c_, 0], [0, 0, 1]])
    R = Rz @ R1
    # Ground height under the flight from lidar; level ground plane (z=0) maps to it.
    g = np.load(ROOT / "gis" / "lidar_grids.npz")
    res0, gh = float(g["d_res"]), float(g["d_half"])
    Cw_xy = np.array([model_to_local(*c[:2]) for c in C])
    i = np.clip(((Cw_xy[:, 1] + gh) / res0).astype(int), 0, g["d_dtm"].shape[0] - 1)
    j = np.clip(((Cw_xy[:, 0] + gh) / res0).astype(int), 0, g["d_dtm"].shape[1] - 1)
    ground_z = float(np.median(g["d_dtm"][i, j]) - float(g["origin_z"]))
    t = np.array([tx, ty, -scale * z0 + ground_z])
    # Residual check in metres.
    res_m = np.linalg.norm((cv2.transform(si[None], M)[0] - di), axis=1).mean() * r
    result = {"scale": float(scale), "R": R.tolist(), "t": t.tolist(), "yaw_deg": float(np.degrees(yaw)),
              "inliers": ninl, "mean_residual_m": float(res_m), "ground_z_local": ground_z, "method": "ortho-SIFT",
              "note": "X_local = scale * R @ X_colmap + t; local frame per scripts/geo.py"}
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: result[k] for k in ("scale", "yaw_deg", "inliers", "mean_residual_m", "ground_z_local")}))
    print("camera height above ground (m): median", round(float(np.median(C[:, 2]) * scale), 2),
          "max", round(float(C[:, 2].max() * scale), 2))
    # Debug image of the match.
    dbg = cv2.drawMatches(img, [cv2.KeyPoint(float(x), float(y), 3) for x, y in si], ortho,
                          [cv2.KeyPoint(float(x), float(y), 3) for x, y in di],
                          [cv2.DMatch(k, k, 0) for k in range(len(si))], None, flags=2)
    cv2.imwrite(str(ROOT / "work" / "contact" / "ortho_match.jpg"), cv2.resize(dbg, None, fx=0.35, fy=0.35))

    first = sorted(imgs)[0]
    Rc, _, cc = imgs[first]
    pos = scale * (R @ cc) + t
    fwd = R @ (Rc.T @ np.array([0, 0, 1.0]))
    si_, sj_ = int((pos[1] + gh) / res0), int((pos[0] + gh) / res0)
    g_spawn = float(g["d_dtm"][si_, sj_] - float(g["origin_z"]))
    spawn = {"x": float(pos[0]), "y": float(pos[1]), "z": float(max(pos[2], g_spawn + 0.3)),
             "yaw": float(np.arctan2(-fwd[0], fwd[1])), "ground_z": g_spawn, "frame": first}
    (out.parent / "spawn.json").write_text(json.dumps(spawn, indent=2))
    print("spawn", spawn)


if __name__ == "__main__":
    main()
