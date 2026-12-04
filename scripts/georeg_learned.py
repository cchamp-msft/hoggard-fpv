"""Georeference via learned matching (COLMAP ALIKED-n16rot + LightGlue) of nadir frames to ortho tiles.

Steps:
  prep   : write downscaled nadir frames + overlapping ortho tiles into work/georeg/images
  (COLMAP feature_extractor / exhaustive_matcher run by scripts/georeg_learned.sh)
  solve  : read verified frame<->tile matches from the DB, lift to 3D-3D pairs
           (COLMAP model point <-> ortho xy + lidar DSM z) and fit a similarity with RANSAC.

Usage: python georeg_learned.py prep  <undistorted_txt_model> <undistorted_images_dir>
       python georeg_learned.py solve <undistorted_txt_model> [out_json]
"""
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from register_frames import read_model, ransac_sim  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
G = ROOT / os.environ.get("GEOREG_DIR", "work/georeg")   # work dir (images, tiles.json, database.db)
FRAME_PX = 640           # nadir frames are downscaled to this width (per-frame scale stored in tiles.json)
N_FRAMES = int(os.environ.get("GEOREG_FRAMES", 24))
# Clips left out of the georef. Default i8989: stabilised phone clip, per-frame intrinsics vary.
# GEOREG_SKIP="v1,i8989" georeferences one clip on its own (v1 = the top-level f_NNNNN frames, no subfolder),
# e.g. when a joint model registered a clip at the wrong scale.
SKIP_CLIPS = tuple("" if c == "v1" else c for c in os.environ.get("GEOREG_SKIP", "i8989").split(","))
TILE_M, TILE_PX = 120.0, 800   # 120 m tiles at 0.15 m/px
CORE_HALF = 180.0        # tile the ortho within +-180 m of the origin
STRIDE_M = 60.0


def clip_index(n):
    """'f_00508.jpg' -> ('', 508); 'v36/v36_01996.jpg' -> ('v36', 1996)."""
    d, b = n.rpartition("/")[::2]
    return d, int(re.findall(r"\d+", b)[-1])


def nadir_frames(imgs, k=N_FRAMES):
    ups = np.array([-(v[0].T @ np.array([0, 1, 0.0])) for n, v in imgs.items() if clip_index(n)[0] not in SKIP_CLIPS])
    up = ups.mean(0)
    up /= np.linalg.norm(up)
    hs = {n: v[2] @ up for n, v in imgs.items()}
    cand = [n for n, v in imgs.items() if (v[0].T @ np.array([0, 0, 1.0])) @ -up > 0.6
            and clip_index(n)[0] not in SKIP_CLIPS]
    cand = sorted(cand, key=lambda n: -hs[n])
    # Spread picks over time (avoid near-duplicates).
    picked = []
    for n in cand:
        c, i = clip_index(n)
        if all(c != clip_index(p)[0] or abs(i - clip_index(p)[1]) >= 6 for p in picked):
            picked.append(n)
        if len(picked) >= k:
            break
    return picked


def prep(model, imdir):
    imgs, _ = read_model(model)
    out = G / "images"
    out.mkdir(parents=True, exist_ok=True)
    frames = nadir_frames(imgs)
    for f in out.glob("*.jpg"):
        f.unlink()
    scales = {}
    for n in frames:
        im = cv2.imread(str(imdir / n))
        sc = scales[n] = FRAME_PX / im.shape[1]
        cv2.imwrite(str(out / frame_file(n)), cv2.resize(im, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA))
    meta = json.loads((ROOT / "gis" / "ortho_detail.json").read_text())
    half, res = meta["x_max"], meta["res"]
    ortho = cv2.imread(str(ROOT / "gis" / "ortho_detail.png"))
    tiles = {}
    for cy in np.arange(-CORE_HALF + TILE_M / 2, CORE_HALF - TILE_M / 2 + 1, STRIDE_M):
        for cx in np.arange(-CORE_HALF + TILE_M / 2, CORE_HALF - TILE_M / 2 + 1, STRIDE_M):
            u0 = int((cx - TILE_M / 2 + half) / res)
            v0 = int((half - (cy + TILE_M / 2)) / res)
            n = int(TILE_M / res)
            crop = ortho[v0:v0 + n, u0:u0 + n]
            name = f"tile_{int(cx):+04d}_{int(cy):+04d}.jpg"
            cv2.imwrite(str(out / name), cv2.resize(crop, (TILE_PX, TILE_PX), interpolation=cv2.INTER_AREA))
            tiles[name] = {"x0": float(cx - TILE_M / 2), "y1": float(cy + TILE_M / 2), "m_per_px": TILE_M / TILE_PX}
    (G / "tiles.json").write_text(json.dumps({"tiles": tiles, "frames": frames, "frame_scales": scales}, indent=1))
    print(f"prepared {len(frames)} frames, {len(tiles)} tiles")


def frame_file(n):
    return "frame_" + n.replace("/", "__")


def blob_to_array(b, dtype, cols):
    return np.frombuffer(b, dtype).reshape(-1, cols)


def pair_id_to_ids(pid):
    i2 = pid % 2147483647
    return (pid - i2) // 2147483647, i2


def solve(model, out):
    imgs, pts = read_model(model)
    info = json.loads((G / "tiles.json").read_text())
    con = sqlite3.connect(G / "database.db")
    names = {i: n for i, n in con.execute("select image_id, name from images")}
    kps = {}
    for i, rows, cols, data in con.execute("select image_id, rows, cols, data from keypoints"):
        kps[i] = blob_to_array(data, np.float32, cols)[:, :2] if rows else np.zeros((0, 2), np.float32)
    g = np.load(ROOT / "gis" / "lidar_grids.npz")
    res0, gh, oz = float(g["d_res"]), float(g["d_half"]), float(g["origin_z"])
    dsm = g["d_dsm"]
    X, Y, tag = [], [], []
    for pid, rows, cols, data, config in con.execute("select pair_id, rows, cols, data, config from two_view_geometries"):
        if not rows or config < 2:
            continue
        a, b = pair_id_to_ids(pid)
        na, nb = names[a], names[b]
        if na.startswith("frame_") == nb.startswith("frame_"):
            continue  # only frame<->tile pairs
        m = blob_to_array(data, np.uint32, cols)
        if na.startswith("tile_"):
            a, b, na, nb = b, a, nb, na
            m = m[:, ::-1]
        frame = na[len("frame_"):].replace("__", "/")
        t = info["tiles"][nb]
        sc = info["frame_scales"][frame] if "frame_scales" in info else info["frame_scale"]
        p = kps[a][m[:, 0]] / sc   # undistorted full-res frame pixels
        q = kps[b][m[:, 1]]
        obs = imgs[frame][3]
        if not len(obs):
            continue
        d, idx = cKDTree(obs[:, :2]).query(p, k=1)
        n_ok = 0
        for (qi, di, oi) in zip(q, d, idx):
            if di > 3.0:
                continue
            pid3 = int(obs[oi, 2])
            if pid3 not in pts:
                continue
            x = t["x0"] + qi[0] * t["m_per_px"]
            y = t["y1"] - qi[1] * t["m_per_px"]
            r_, c_ = int((y + gh) / res0), int((x + gh) / res0)
            X.append(pts[pid3]); Y.append([x, y, float(dsm[r_, c_]) - oz]); tag.append((frame, nb))
            n_ok += 1
        print(f"{frame} <-> {nb}: verified={rows} lifted3D={n_ok}")
    X, Y = np.array(X), np.array(Y)
    print(f"total 3D-3D pairs: {len(X)}")
    if len(X) < 10:
        raise SystemExit("too few correspondences")
    s, R, tvec, inl = ransac_sim(X, Y, thresh=2.0, iters=20000, s_range=(0.05, 500))
    r = np.linalg.norm((s * (R @ X.T)).T + tvec - Y, axis=1)
    rms = float(np.sqrt((r[inl] ** 2).mean()))
    print(f"similarity: scale={s:.3f} inliers={inl.sum()}/{len(X)} rms={rms:.2f} m; "
          f"frames contributing inliers: {sorted(set(tag[i][0] for i in np.nonzero(inl)[0]))}")
    ups = np.array([-(v[0].T @ np.array([0, 1, 0.0])) for v in imgs.values()])
    up = ups.mean(0); up /= np.linalg.norm(up)
    print("model up -> world:", (R @ up).round(3))
    result = {"scale": float(s), "R": R.tolist(), "t": tvec.tolist(),
              "yaw_deg": float(np.degrees(np.arctan2(R[1, 0], R[0, 0]))),
              "inliers": int(inl.sum()), "pairs": int(len(X)), "rms_m": rms, "ground_z_local": 0.0,
              "method": "ALIKED-n16rot+LightGlue nadir frames <-> NC ortho tiles, lidar DSM z, Umeyama RANSAC",
              "note": "X_local = scale * R @ X_colmap + t; local frame per scripts/geo.py",
              "model": Path(model).resolve().relative_to(ROOT).as_posix()}
    out.write_text(json.dumps(result, indent=2))
    # Spawn + flight height sanity (georeferenced clips only).
    C = np.array([v[2] for n, v in imgs.items() if clip_index(n)[0] not in SKIP_CLIPS])
    Cw0 = (s * (R @ C.T)).T + tvec
    print("camera extent (m, 2-98%):", np.ptp(np.percentile(Cw0, [2, 98], axis=0), axis=0).round(1))
    Cw = (s * (R @ C.T)).T + tvec
    ii = np.clip(((Cw[:, 1] + gh) / res0).astype(int), 0, dsm.shape[0] - 1)
    jj = np.clip(((Cw[:, 0] + gh) / res0).astype(int), 0, dsm.shape[1] - 1)
    agl = Cw[:, 2] - (g["d_dtm"][ii, jj] - oz)
    print(f"camera height above lidar ground: median {np.median(agl):.2f} m, 5%={np.percentile(agl, 5):.2f}, max {agl.max():.2f}")
    first = sorted(imgs)[0]
    Rc, _, cc, _ = imgs[first]
    pos = s * (R @ cc) + tvec
    fwd = R @ (Rc.T @ np.array([0, 0, 1.0]))
    gs = float(g["d_dtm"][int((pos[1] + gh) / res0), int((pos[0] + gh) / res0)] - oz)
    spawn = {"x": float(pos[0]), "y": float(pos[1]), "z": float(max(pos[2], gs + 0.3)),
             "yaw": float(np.arctan2(-fwd[0], fwd[1])), "ground_z": gs, "frame": first}
    (out.parent / "spawn.json").write_text(json.dumps(spawn, indent=2))
    print("spawn", spawn)


if __name__ == "__main__":
    if sys.argv[1] == "prep":
        prep(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        solve(Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "work" / "align.json")
