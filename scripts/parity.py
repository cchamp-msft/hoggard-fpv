"""Photo parity check: render the built level from the solved pose of real video frames, next to the frames.

Every registered frame already has a camera pose (COLMAP) and work/align.json puts it in the world frame, so the
level can be rendered through the *same* camera and compared pixel for pixel. A prop that is 2 m off, a missing
wall or a scan curtain shows up directly, before anyone flies the map in game.

  python scripts/parity.py views  [--n=12] [--frames=f_00100,v36/v36_00200] [--near=x,y[,radius]]
  python scripts/parity.py render                 # runs Blender on build/hoggard.blend
  python scripts/parity.py sheet                  # real | render | blend panels + a contact sheet
  python scripts/parity.py all [same options as views]
  python scripts/parity.py pick f_00100 812,640 [more u,v ...]   # frame pixel -> plan x,y (ray onto the level)
  python scripts/parity.py pick f_00100 812,640 --z=4.6          # ... onto the plane at world z instead (decks, roofs)

--near takes *plan* metres (the frame courtyard_layout.py is authored in) and keeps frames whose camera is within
`radius` (default 12 m) and looks toward the point. Output goes to work/parity/ (gitignored).
Needs: work/dense/sparse + work/dense/images (undistorted pinhole views), work/align.json, build/hoggard.blend.
Set BLENDER and COLMAP if they are not at the default paths.
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from colmap_io import read_cameras, read_images  # noqa: E402
from courtyard_layout import PLAN_FRAME  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work" / "parity"
BLENDER = os.environ.get("BLENDER", "C:/Program Files/Blender Foundation/Blender 5.1/blender.exe")
COLMAP = os.environ.get("COLMAP", str(ROOT / "tools" / "colmap" / "bin" / "colmap.exe"))
RENDER_W = 1280


def model_txt():
    """work/dense/sparse (BIN, undistorted) -> TXT, cached."""
    src, dst = ROOT / "work" / "dense" / "sparse", OUT / "sparse_txt"
    if not (dst / "images.txt").exists() or (dst / "images.txt").stat().st_mtime < (src / "images.bin").stat().st_mtime:
        dst.mkdir(parents=True, exist_ok=True)
        subprocess.run([COLMAP, "model_converter", "--input_path", str(src), "--output_path", str(dst),
                        "--output_type", "TXT"], check=True, capture_output=True)
    return dst


def read_image_cams(path):
    """name -> camera id (colmap_io.read_images drops it)."""
    lines = [l for l in path.read_text().splitlines() if l and not l.startswith("#")]
    return {lines[i].split()[9]: int(lines[i].split()[8]) for i in range(0, len(lines), 2)}


def plan_to_world(x, y):
    c, s = math.cos(PLAN_FRAME["yaw"]), math.sin(PLAN_FRAME["yaw"])
    return PLAN_FRAME["x"] + c * x - s * y, PLAN_FRAME["y"] + s * x + c * y


def world_to_plan(x, y):
    c, s = math.cos(PLAN_FRAME["yaw"]), math.sin(PLAN_FRAME["yaw"])
    dx, dy = x - PLAN_FRAME["x"], y - PLAN_FRAME["y"]
    return c * dx + s * dy, -s * dx + c * dy


def all_views():
    txt = model_txt()
    align = json.loads((ROOT / "work" / "align.json").read_text())
    s, Ra, t = align["scale"], np.array(align["R"]), np.array(align["t"])
    cams, imgs, cam_of = read_cameras(txt / "cameras.txt"), read_images(txt / "images.txt"), read_image_cams(txt / "images.txt")
    flip = np.diag([1.0, -1.0, -1.0])            # COLMAP camera (x right, y down, z fwd) -> Blender camera
    views = []
    for name in sorted(imgs):
        R, _, C = imgs[name]
        model, w, h, p = cams[cam_of[name]]
        if model != "PINHOLE":
            raise SystemExit(f"{name}: camera model {model}; parity needs the undistorted (PINHOLE) model")
        M = np.eye(4)
        M[:3, :3] = Ra @ R.T @ flip
        M[:3, 3] = s * (Ra @ C) + t
        px, py = world_to_plan(M[0, 3], M[1, 3])
        views.append({"name": name, "image": str(ROOT / "work" / "dense" / "images" / name), "w": w, "h": h,
                      "fx": p[0], "fy": p[1], "cx": p[2], "cy": p[3], "cam_to_world": M.tolist(),
                      "plan": [round(px, 2), round(py, 2), round(float(M[2, 3]), 2)]})
    return views


def cmd_views(opts):
    views = all_views()
    if "frames" in opts:
        want = set(opts["frames"].split(","))
        want |= {w + ".jpg" for w in want}
        views = [v for v in views if v["name"] in want]
    if "near" in opts:
        q = [float(v) for v in opts["near"].split(",")]
        wx, wy = plan_to_world(q[0], q[1])
        rad = q[2] if len(q) > 2 else 12.0
        keep = []
        for v in views:
            M = np.array(v["cam_to_world"])
            d = np.array([wx, wy]) - M[:2, 3]
            dist = np.linalg.norm(d)
            fwd = -M[:2, 2] / (np.linalg.norm(M[:2, 2]) + 1e-9)
            if 1.0 < dist < rad and fwd @ d / dist > 0.8:
                keep.append(v)
        views = keep
    n = int(opts.get("n", 12))
    if len(views) > n:
        views = [views[i] for i in np.linspace(0, len(views) - 1, n).round().astype(int)]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "views.json").write_text(json.dumps(views, indent=1))
    for v in views:
        print(f"{v['name']:24s} plan x={v['plan'][0]:7.2f} y={v['plan'][1]:7.2f} z={v['plan'][2]:6.2f}")
    print(f"{len(views)} views -> {OUT / 'views.json'}")


def blender(*args):
    subprocess.run([BLENDER, "--background", str(ROOT / "build" / "hoggard.blend"), "--python",
                    str(ROOT / "scripts" / "blender" / "render_parity.py"), "--", *map(str, args)], check=True)


def cmd_render(_opts):
    blender("render", OUT / "views.json", OUT / "render", RENDER_W)


def edges(im):
    g = np.asarray(im.convert("L").filter(ImageFilter.GaussianBlur(1.5)), np.float32)
    gx, gy = np.gradient(g)
    return np.hypot(gx, gy)


def cmd_sheet(_opts):
    views = json.loads((OUT / "views.json").read_text())
    (OUT / "panels").mkdir(exist_ok=True)
    thumbs = []
    for v in views:
        stem = v["name"].replace("/", "_").rsplit(".", 1)[0]
        rp = OUT / "render" / f"{stem}.png"
        if not rp.exists():
            print("no render for", v["name"])
            continue
        ren = Image.open(rp).convert("RGB")
        real = Image.open(v["image"]).convert("RGB").resize(ren.size, Image.LANCZOS)
        # third panel: the real frame in grey with the render's edges in red, so offsets read at a glance
        e = edges(ren)
        e = np.clip(e / max(np.percentile(e, 99), 1e-3), 0, 1)[..., None]
        grey = np.asarray(real.convert("L"), np.float32)[..., None].repeat(3, 2) * 0.8
        over = Image.fromarray((grey * (1 - e) + np.array([255, 40, 40]) * e).astype(np.uint8))
        w, h = ren.size
        panel = Image.new("RGB", (w * 3 + 16, h + 28), (20, 20, 20))
        for i, (im, label) in enumerate(((real, f"real  {v['name']}"), (ren, "level, same camera"),
                                         (over, "real (grey) + level edges (red)"))):
            panel.paste(im, (i * (w + 8), 28))
            ImageDraw.Draw(panel).text((i * (w + 8) + 6, 8), label, fill=(230, 230, 230))
        ImageDraw.Draw(panel).text((w - 250, 8), f"plan x={v['plan'][0]} y={v['plan'][1]} z={v['plan'][2]}", fill=(150, 200, 255))
        panel.save(OUT / "panels" / f"{stem}.jpg", quality=88)
        thumbs.append(panel.resize((panel.width // 3, panel.height // 3), Image.LANCZOS))
    if thumbs:
        sheet = Image.new("RGB", (thumbs[0].width, sum(t.height for t in thumbs)), (20, 20, 20))
        y = 0
        for t in thumbs:
            sheet.paste(t, (0, y))
            y += t.height
        sheet.save(OUT / "sheet.jpg", quality=85)
        print(f"{len(thumbs)} panels -> {OUT / 'panels'}; contact sheet -> {OUT / 'sheet.jpg'}")


def cmd_pick(args):
    zs = [float(a[4:]) for a in args if a.startswith("--z=")]
    args = [a for a in args if not a.startswith("--")]
    name = args[0] if args[0].endswith(".jpg") else args[0] + ".jpg"
    v = next((v for v in all_views() if v["name"] == name), None)
    if v is None:
        raise SystemExit(f"{name} is not in work/dense/sparse")
    if zs:      # no level needed: intersect the pixel ray with the horizontal plane at world z (roof edges, decks)
        M = np.array(v["cam_to_world"])
        for a in args[1:]:
            u, pv = (float(c) for c in a.split(","))
            d = M[:3, :3] @ np.array([(u - v["cx"]) / v["fx"], -(pv - v["cy"]) / v["fy"], -1.0])
            t = (zs[0] - M[2, 3]) / d[2]
            if t <= 0:
                print(f"pixel [{u}, {pv}]: ray does not reach z={zs[0]}")
                continue
            px, py = world_to_plan(*(M[:2, 3] + t * d[:2]))
            print(f"pixel [{u}, {pv}]: plan x={px:.2f} y={py:.2f}  (on the plane z={zs[0]})")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pick.json").write_text(json.dumps({"view": v, "pixels": [[float(c) for c in a.split(",")] for a in args[1:]]}))
    blender("pick", OUT / "pick.json", OUT / "pick_out.json")
    for hit in json.loads((OUT / "pick_out.json").read_text()):
        if hit["world"] is None:
            print(f"pixel {hit['pixel']}: no hit")
            continue
        px, py = world_to_plan(*hit["world"][:2])
        print(f"pixel {hit['pixel']}: plan x={px:.2f} y={py:.2f}  (world z={hit['world'][2]:.2f}, hit {hit['object']})")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    cmd, rest = sys.argv[1], sys.argv[2:]
    opts = dict(a[2:].split("=", 1) for a in rest if a.startswith("--") and "=" in a)
    if cmd == "pick":
        return cmd_pick(rest)
    for step in {"views": [cmd_views], "render": [cmd_render], "sheet": [cmd_sheet],
                 "all": [cmd_views, cmd_render, cmd_sheet]}.get(cmd) or sys.exit(__doc__):
        step(opts)


main()
