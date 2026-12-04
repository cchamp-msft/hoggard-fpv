"""Overlay the aligned sparse model (wall points + flight path) on the ortho for visual verification.

Usage: python debug_overlay.py <colmap_txt_model> <align.json> <out.jpg> [window_m]
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import read_images, read_points  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
ROOT = Path(__file__).resolve().parent.parent
model, align, out = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3])
win = float(sys.argv[4]) if len(sys.argv) > 4 else 180.0
s, R, t = align["scale"], np.array(align["R"]), np.array(align["t"])
imgs = read_images(model / "images.txt")
xyz, rgb, err, tl = read_points(model / "points3D.txt")
good = (err < 1.5) & (tl >= 3)
W = (s * (R @ xyz[good].T)).T + t
C = np.array([s * (R @ imgs[n][2]) + t for n in sorted(imgs)])

im = Image.open(ROOT / "gis" / "ortho_detail.png")
c = im.size[0] // 2
px = int(win / 2 / 0.15)
S = 1200
crop = im.crop((c - px, c - px, c + px, c + px)).resize((S, S)).convert("RGB")
d = ImageDraw.Draw(crop)


def uv(x, y):
    return (x + win / 2) / win * S, (win / 2 - y) / win * S


hz = W[:, 2] - align.get("ground_z_local", 0)
for (x, y, _), h in zip(W, hz):
    if 0.7 < h < 5:
        d.point(uv(x, y), fill=(255, 40, 40))
d.line([uv(x, y) for x, y, _ in C], fill=(60, 200, 255), width=2)
u, v = uv(*C[0, :2])
d.ellipse([u - 7, v - 7, u + 7, v + 7], outline=(0, 255, 0), width=3)
crop.save(out, quality=88)
print("camera z range (local m):", C[:, 2].min().round(2), np.median(C[:, 2]).round(2), C[:, 2].max().round(2))
