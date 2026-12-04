"""Move one clip of a joint COLMAP model to where its own georeference says it belongs.

A joint model can register a whole clip at the wrong scale (2026-12-03: the v36 DJI clip came out ~1:10 as a
miniature campus beside spawn, i8989 collapsed to a point). Given the joint model's world alignment and a
separate georeference of the bad clip (scripts/georeg_learned.sh with GEOREG_SKIP), this rewrites the model so
the clip sits correctly *in the joint frame*. Other clips are untouched, so their existing depth maps stay valid.

  T = inv(A_joint) o A_clip       (X_world = s R X + t for both alignments)
  clip camera:  R' = R RT^T,  t' = sT t - R' tT       (camera-frame depths scale by sT)
  3D points: tracks entirely in the clip are transformed, tracks entirely outside are kept, tracks mixing the
  clip with others (the bogus links) are dropped; observations from dropped clips are removed first.

Usage: python fix_clip_scale.py <model_txt> <out_txt> <joint_align.json> <clip_align.json> <clip> [--drop c1,c2]
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import qvec_to_rot  # noqa: E402


def rot_to_qvec(R):
    K = np.array([
        [R[0, 0] - R[1, 1] - R[2, 2], 0, 0, 0],
        [R[1, 0] + R[0, 1], R[1, 1] - R[0, 0] - R[2, 2], 0, 0],
        [R[2, 0] + R[0, 2], R[2, 1] + R[1, 2], R[2, 2] - R[0, 0] - R[1, 1], 0],
        [R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1], R[0, 0] + R[1, 1] + R[2, 2]]]) / 3.0
    w, V = np.linalg.eigh(K)
    q = V[[3, 0, 1, 2], np.argmax(w)]
    return -q if q[0] < 0 else q


def clip_of(name):
    return name.rpartition("/")[0] or "v1"


def sim(a):
    return float(a["scale"]), np.array(a["R"]), np.array(a["t"])


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    src, dst, ja, ca, clip = Path(args[0]), Path(args[1]), args[2], args[3], args[4]
    drop = set(sys.argv[sys.argv.index("--drop") + 1].split(",")) if "--drop" in sys.argv else set()
    s1, R1, t1 = sim(json.loads(Path(ja).read_text()))
    s2, R2, t2 = sim(json.loads(Path(ca).read_text()))
    sT, RT, tT = s2 / s1, R1.T @ R2, R1.T @ (t2 - t1) / s1
    print(f"clip {clip}: scale x{sT:.3f} in the joint frame ({sT * s1:.3f} m/unit vs joint {s1:.3f})")
    dst.mkdir(parents=True, exist_ok=True)

    # images.txt: header + 2 lines per image
    lines = (src / "images.txt").read_text().splitlines()
    head = [l for l in lines if l.startswith("#")]
    body = [l for l in lines if not l.startswith("#")]
    imgs = {}   # id -> [header fields, obs array]
    for i in range(0, len(body), 2):
        h = body[i].split()
        imgs[int(h[0])] = (h, body[i + 1])
    img_clip = {iid: clip_of(h[9]) for iid, (h, _) in imgs.items()}
    keep_img = {iid for iid, c in img_clip.items() if c not in drop}
    dropped_cams = {int(imgs[i][0][8]) for i in imgs if i not in keep_img} - {int(imgs[i][0][8]) for i in keep_img}

    # points3D
    out_pts, kept, n_mixed, n_moved = [], set(), 0, 0
    for l in (src / "points3D.txt").read_text().splitlines():
        if not l or l.startswith("#"):
            continue
        p = l.split()
        tr = np.array(p[8:], int).reshape(-1, 2)
        tr = tr[np.isin(tr[:, 0], list(keep_img))]
        if len(tr) < 2:
            continue
        cl = {img_clip[i] for i in tr[:, 0]}
        if clip in cl and len(cl) > 1:
            n_mixed += 1
            continue
        X = np.array(p[1:4], float)
        if cl == {clip}:
            X = sT * (RT @ X) + tT
            n_moved += 1
        kept.add(int(p[0]))
        out_pts.append(" ".join([p[0], *(f"{v:.9g}" for v in X), *p[4:8], *map(str, tr.ravel())]))
    (dst / "points3D.txt").write_text(
        "# 3D point list with one line of data per point:\n"
        "#   POINT3D_ID, X, Y, Z, R, G, B, ERROR, TRACK[] as (IMAGE_ID, POINT2D_IDX)\n"
        f"# Number of points: {len(out_pts)}\n" + "\n".join(out_pts) + "\n")
    print(f"points: kept {len(out_pts)} (moved {n_moved}), dropped {n_mixed} tracks mixing {clip} with other clips")

    out_img, poses = [], {}
    for iid in sorted(keep_img):
        h, obs = imgs[iid]
        R, t = qvec_to_rot(np.array(h[1:5], float)), np.array(h[5:8], float)
        if img_clip[iid] == clip:
            Rn = R @ RT.T
            t = sT * t - Rn @ tT
            R = Rn
        q = rot_to_qvec(R)
        poses[iid] = (q, t)
        o = np.array(obs.split(), float).reshape(-1, 3) if obs.strip() else np.zeros((0, 3))
        ids = o[:, 2].astype(np.int64)
        ids[~np.isin(ids, list(kept))] = -1
        out_img.append(" ".join([h[0], *(f"{v:.17g}" for v in q), *(f"{v:.17g}" for v in t), h[8], h[9]]))
        out_img.append(" ".join(f"{x:.6f} {y:.6f} {int(i)}" for (x, y, _), i in zip(o, ids)))
    head = [h for h in head if not h.startswith("# Number of images")] + [f"# Number of images: {len(keep_img)}"]
    (dst / "images.txt").write_text("\n".join(head + out_img) + "\n")

    # COLMAP 4 frames.txt (trivial one-camera rigs: rig_from_world == cam_from_world)
    fl = []
    for l in (src / "frames.txt").read_text().splitlines():
        if l.startswith("#"):
            if not l.startswith("# Number of frames"):
                fl.append(l)
            continue
        p = l.split()
        # FRAME_ID RIG_ID QW QX QY QZ TX TY TZ NUM_DATA_IDS (SENSOR_TYPE SENSOR_ID DATA_ID)...
        assert p[9] == "1" and p[10] == "CAMERA", "only single-camera rigs supported"
        iid = int(p[12])
        if iid not in keep_img:
            continue
        q, t = poses[iid]
        fl.append(" ".join([p[0], p[1], *(f"{v:.17g}" for v in q), *(f"{v:.17g}" for v in t), *p[9:]]))
    n_frames = sum(1 for l in fl if not l.startswith("#"))
    fl.insert(2, f"# Number of frames: {n_frames}")
    (dst / "frames.txt").write_text("\n".join(fl) + "\n")

    for name in ("cameras.txt", "rigs.txt"):
        out = []
        for l in (src / name).read_text().splitlines():
            p = l.split()
            if not l.startswith("#") and (int(p[0]) in dropped_cams if name == "cameras.txt" else int(p[3]) in dropped_cams):
                continue
            out.append(l)
        (dst / name).write_text("\n".join(out) + "\n")
    print(f"images: kept {len(keep_img)}, dropped {len(imgs) - len(keep_img)} ({','.join(sorted(drop)) or '-'}); "
          f"cameras dropped {sorted(dropped_cams)}")


if __name__ == "__main__":
    main()
