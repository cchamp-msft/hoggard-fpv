"""Keep only the listed images of a COLMAP 4 TXT model (single-camera rigs): drops the other images and frames,
their track elements, and points left with < 2 observations.

Used to thin a dense workspace (e.g. every 2nd frame of a 4K video clip): PatchMatch's __auto__ source selection
draws from every image in the model, and in the geometric pass sources without maps are skipped with "Missing
image or map dependency", which crashed COLMAP 4.3 with two GPU workers (double free, 2026-12-04).

Usage: python colmap_subset_txt.py <model_txt> <out_txt> <names.txt (one image name per line)>
"""
import sys
from pathlib import Path


def main(src, dst, names_file):
    keep_names = set(Path(names_file).read_text().split())
    dst.mkdir(parents=True, exist_ok=True)
    lines = (src / "images.txt").read_text().splitlines()
    head = [l for l in lines if l.startswith("#") and not l.startswith("# Number of images")]
    body = [l for l in lines if not l.startswith("#")]
    keep_ids, out = set(), []
    for i in range(0, len(body), 2):
        h = body[i].split()
        if h[9] in keep_names:
            keep_ids.add(int(h[0]))
            out.append((body[i], body[i + 1]))
    kept_pts, pts = set(), []
    for l in (src / "points3D.txt").read_text().splitlines():
        if not l or l.startswith("#"):
            continue
        p = l.split()
        tr = [(int(a), b) for a, b in zip(p[8::2], p[9::2]) if int(a) in keep_ids]
        if len(tr) < 2:
            continue
        kept_pts.add(p[0])
        pts.append(" ".join(p[:8] + [f"{a} {b}" for a, b in tr]))
    (dst / "points3D.txt").write_text(
        "# 3D point list with one line of data per point:\n"
        "#   POINT3D_ID, X, Y, Z, R, G, B, ERROR, TRACK[] as (IMAGE_ID, POINT2D_IDX)\n"
        f"# Number of points: {len(pts)}\n" + "\n".join(pts) + "\n")
    img = []
    for h, o in out:
        t = o.split()
        for j in range(2, len(t), 3):
            if t[j] != "-1" and t[j] not in kept_pts:
                t[j] = "-1"
        img += [h, " ".join(t)]
    (dst / "images.txt").write_text("\n".join(head + [f"# Number of images: {len(out)}"] + img) + "\n")
    fl = [l for l in (src / "frames.txt").read_text().splitlines()
          if not l.startswith("# Number of frames") and (l.startswith("#") or int(l.split()[12]) in keep_ids)]
    fl.insert(2, f"# Number of frames: {sum(1 for l in fl if not l.startswith('#'))}")
    (dst / "frames.txt").write_text("\n".join(fl) + "\n")
    for n in ("cameras.txt", "rigs.txt"):
        (dst / n).write_text((src / n).read_text())
    print(f"kept {len(out)} images, {len(pts)} points")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
