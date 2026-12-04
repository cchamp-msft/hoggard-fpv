"""Render the gravity-levelled sparse model top-down (points by height, camera path) for manual registration."""
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import read_images, read_points
import align_to_lidar as A

model = Path(sys.argv[1]); out = Path(sys.argv[2])
imgs = read_images(model / "images.txt")
xyz, rgb, err, tl = read_points(model / "points3D.txt")
good = (err < 1.5) & (tl >= 3); xyz, rgb = xyz[good], rgb[good]
names = sorted(imgs)
centres = np.array([imgs[n][2] for n in names])
ups = np.array([-(imgs[n][0].T @ np.array([0, 1, 0.0])) for n in names]); hint = ups.mean(0); hint /= np.linalg.norm(hint)
h = xyz @ hint; low = xyz[h < np.percentile(h, 50)]
extent = np.percentile(np.linalg.norm(xyz - np.median(xyz, 0), axis=1), 90)
n, d, _ = A.ransac_plane(low, hint, thresh=0.004 * extent, max_angle_deg=35)
R1 = A.rot_from_to(n, np.array([0, 0, 1.0]))
P = (R1 @ xyz.T).T; P[:, 2] += d
C = (R1 @ centres.T).T; C[:, 2] += d
np.savez(out.with_suffix(".npz"), P=P, C=C, R1=R1, d=d, rgb=rgb, names=np.array(names))
lo = np.percentile(np.vstack([P[:, :2], C[:, :2]]), 1, axis=0); hi = np.percentile(np.vstack([P[:, :2], C[:, :2]]), 99, axis=0)
S = 1400; sc = S / (hi - lo).max()
img = Image.new("RGB", (S, S), (20, 20, 20)); dr = ImageDraw.Draw(img)
order = np.argsort(P[:, 2])
for (x, y, z), c in zip(P[order], rgb[order]):
    u, v = (x - lo[0]) * sc, S - (y - lo[1]) * sc
    if 0 <= u < S and 0 <= v < S:
        col = tuple(int(a) for a in c) if z < 0.02 else (int(min(255, 80 + z * 2000)), 60, 60) if z < 0.12 else (220, 220, 80)
        dr.point((u, v), fill=col)
pts = [((x - lo[0]) * sc, S - (y - lo[1]) * sc) for x, y, _ in C]
dr.line(pts, fill=(80, 200, 255), width=2)
dr.ellipse([pts[0][0] - 8, pts[0][1] - 8, pts[0][0] + 8, pts[0][1] + 8], outline=(0, 255, 0), width=3)
# scale bar: 0.1 model units
dr.line([(20, S - 20), (20 + 0.1 * sc, S - 20)], fill=(255, 255, 255), width=4)
img.save(out)
print("bbox model units", lo, hi, "px per unit", sc)
