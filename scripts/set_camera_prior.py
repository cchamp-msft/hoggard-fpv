"""Seed the shared OPENCV_FISHEYE camera in a COLMAP database with a focal-length prior.

COLMAP 4 refuses to verify fisheye pairs without a focal prior. DJI O4 Pro at
1440x1080 'Normal' FOV is ~145-155 deg diagonal; an equidistant fisheye with a
900 px half-diagonal gives f ~= 900 / 1.3 rad ~= 700 px. Bundle adjustment refines it.

Usage: python set_camera_prior.py <database.db> [focal_px] [camera_id] [k=k1,k2,k3,k4]   (default: newest camera)
  k=... seeds the fisheye distortion too. Same lens at another resolution: scale f by the width ratio and reuse
  k (it is in normalised units). Without it, an extra 4K clip's first global BA went non-positive-definite and
  COLMAP discarded the whole extended model.
"""
import sqlite3
import sys

import numpy as np

kargs = [a for a in sys.argv[1:] if a.startswith("k=")]
sys.argv = [a for a in sys.argv if not a.startswith("k=")]
k = [float(x) for x in kargs[0][2:].split(",")] if kargs else [0.0, 0.0, 0.0, 0.0]
db, f = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 700.0
con = sqlite3.connect(db)
if len(sys.argv) > 3:
    row = con.execute("select camera_id, model, width, height from cameras where camera_id=?", (int(sys.argv[3]),)).fetchone()
else:
    row = con.execute("select camera_id, model, width, height from cameras order by camera_id desc").fetchone()
cam_id, model, w, h = row
assert model in (4, 5), f"expected OPENCV (4) or OPENCV_FISHEYE (5), got {model}"  # both: fx fy cx cy + 4 dist
params = np.array([f, f, w / 2, h / 2, *k], dtype=np.float64)
con.execute("update cameras set params=?, prior_focal_length=1 where camera_id=?", (params.tobytes(), cam_id))
con.commit()
print(f"camera {cam_id}: f={f} cx={w/2} cy={h/2} k={k} prior_focal_length=1")
