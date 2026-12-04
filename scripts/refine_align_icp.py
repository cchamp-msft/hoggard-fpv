"""Refine a georeference (align.json) by trimmed similarity ICP of a dense cloud onto a reference cloud already in
the local frame (e.g. an earlier georeferenced fused.ply that matches the lidar ground).

The ortho georef (georeg_learned.py) is fitted on a handful of nadir frames, so a slightly bent/tilted model can
be ~1 m off far from them; ICP against the reference uses every overlapping surface instead.

Usage: python refine_align_icp.py <cloud.ply> <align.json> <ref_cloud.ply> <ref_align.json> <out_align.json> [--dtm]
  --dtm: also add the lidar bare-ground grid (gis/lidar_grids.npz) to the reference, within 4 m of the scan, so
         ground everywhere pulls on the fit, not just where the reference cloud has coverage.
"""
import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from register_frames import umeyama  # noqa: E402


def world(ply, align, stride):
    a = json.loads(Path(align).read_text())
    P = np.asarray(trimesh.load(ply).vertices)[::stride]
    return P, a


src, al, ref, ref_al, out = sys.argv[1:6]
USE_DTM = "--dtm" in sys.argv
P, a = world(src, al, 40)
Q, b = world(ref, ref_al, 4)
Qw = (b["scale"] * (np.array(b["R"]) @ Q.T)).T + np.array(b["t"])
s, R, t = a["scale"], np.array(a["R"]), np.array(a["t"])
if USE_DTM:
    g = np.load(Path(__file__).resolve().parent.parent / "gis" / "lidar_grids.npz")
    res, gh = float(g["d_res"]), float(g["d_half"])
    dtm = g["d_dtm"] - float(g["origin_z"])
    yy, xx = np.mgrid[0:dtm.shape[0], 0:dtm.shape[1]]
    G = np.c_[xx.ravel() * res - gh + res / 2, yy.ravel() * res - gh + res / 2, dtm.ravel()]
    W0 = (s * (R @ P.T)).T + t
    near = cKDTree(W0[:, :2]).query(G[:, :2], distance_upper_bound=4.0)[0] < 4.0
    Qw = np.vstack([Qw, G[near]])
    print(f"reference: + {near.sum()} lidar ground samples at {res} m")
tree = cKDTree(Qw)
for thr in (2.0, 1.0, 0.6, 0.4, 0.3, 0.3, 0.25, 0.25):
    W = (s * (R @ P.T)).T + t
    d, k = tree.query(W, distance_upper_bound=thr)
    m = np.isfinite(d)
    # fit the increment on matched pairs, compose with the current transform
    ds, dR, dt = umeyama(W[m], Qw[k[m]])
    s, R, t = ds * s, dR @ R, ds * dR @ t + dt
    print(f"thr {thr:.2f} m: pairs {m.sum():7d}  median {np.median(d[m]):.3f} m  step scale {ds:.4f} rot {np.degrees(np.arccos(np.clip((np.trace(dR) - 1) / 2, -1, 1))):.2f} deg  shift {np.linalg.norm(dt):.2f} m")
res = dict(a, scale=float(s), R=R.tolist(), t=t.tolist(), yaw_deg=float(np.degrees(np.arctan2(R[1, 0], R[0, 0]))),
           method=a["method"] + f" + trimmed similarity ICP onto {ref} ({ref_al})", icp_median_m=float(np.median(d[m])),
           icp_pairs=int(m.sum()))
Path(out).write_text(json.dumps(res, indent=2))
print("wrote", out, "scale", s)
