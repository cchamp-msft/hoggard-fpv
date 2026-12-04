"""Crop the OpenMVS mesh to the neighbourhood of the flight path (drops far, noisy background).

Usage: python crop_mesh.py <mesh.ply in> <mesh.ply out> <colmap_txt_model> <align.json> [radius_m]
"""
import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import read_images  # noqa: E402

src, dst, model, align = map(Path, sys.argv[1:5])
radius_m = float(sys.argv[5]) if len(sys.argv) > 5 else 30.0
a = json.loads(align.read_text())
radius = radius_m / a["scale"]  # model units
m = trimesh.load(src, process=False)
C = np.array([v[2] for v in read_images(model / "images.txt").values()])
# Ignore isolated cameras (misregistered frames, e.g. f_00967 ~1 km out in the joint2 model): a real camera has
# neighbours along its flight path; keep those whose 3rd-nearest camera is within 5 m.
d3 = cKDTree(C).query(C, k=4)[0][:, 3]
iso = d3 > 5.0 / a["scale"]
if iso.any():
    print(f"ignoring {iso.sum()} isolated camera(s)")
C = C[~iso]
d, _ = cKDTree(C).query(m.vertices, k=1)
keep_v = d < radius
keep_f = keep_v[m.faces].all(axis=1)
m.update_faces(keep_f)
m.remove_unreferenced_vertices()
# Drop small disconnected islands (floaters).
labels = trimesh.graph.connected_component_labels(m.face_adjacency, node_count=len(m.faces))
counts = np.bincount(labels)
keep = counts[labels] > 2000
m.update_faces(keep)
m.remove_unreferenced_vertices()
m.export(dst)
print(f"kept {len(m.faces)} of {int(keep_f.size)} faces in {(counts > 2000).sum()} components (radius {radius_m} m)")
