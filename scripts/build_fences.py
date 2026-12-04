"""Tall chain-link fences: around the stadium/track (plus the field house next to it) and the tennis courts.

Output: work/env/fences.npz   fabric (v, f, uv) + posts/rails (pv, pf), heights draped on the lidar DTM
        work/env/chainlink.png RGBA diamond-mesh tile (The Zone uses its alpha shader for it)

The Zone converts every material to its own shader with back-face culling, so the fabric is emitted as two
quads back to back. Fabric is also a collider, like the real thing.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from shapely.geometry import Polygon
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).parent))
import geo  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GIS, ENV = ROOT / "gis", ROOT / "work" / "env"

HEIGHT = 3.7          # m (12 ft), all fences
POST_SPACING = 3.0    # m
TILE = 0.20           # m of fence per texture tile (2" diamonds, 4 per tile)
STADIUM, FIELD_HOUSE, FOOTBALL = 478380639, 828944563, 923026502


def osm_polys():
    d = json.loads((GIS / "osm_area.json").read_text())
    out = {}
    for e in d["elements"]:
        if "geometry" in e and len(e["geometry"]) >= 4:
            out[e["id"]] = (e.get("tags", {}), Polygon([geo.ll_to_local(p["lon"], p["lat"]) for p in e["geometry"]]))
    return out


def fence_lines():
    P = osm_polys()
    stadium = unary_union([P[STADIUM][1].buffer(0), P[FIELD_HOUSE][1].buffer(4.0, join_style=2)])
    lines = [stadium.buffer(1.5, join_style=2).simplify(0.8).exterior]
    courts = [p for t, p in P.values() if t.get("sport") == "tennis"]
    blocks = unary_union([c.buffer(2.0) for c in courts])   # courts within 4 m of each other = one block
    groups = list(blocks.geoms) if blocks.geom_type == "MultiPolygon" else [blocks]
    for g in groups:
        lines.append(g.buffer(-1.5).minimum_rotated_rectangle.buffer(3.5, join_style=2).exterior)
    return lines, len(groups)


def dtm_sampler():
    g = np.load(GIS / "lidar_grids.npz")
    dtm, half, res, oz = g["d_dtm"], float(g["d_half"]), float(g["d_res"]), float(g["origin_z"])

    def z(x, y):
        c = (np.asarray(x) + half) / res - 0.5
        r = (np.asarray(y) + half) / res - 0.5
        return ndimage.map_coordinates(dtm, [r, c], order=1, mode="nearest") - oz
    return z


def chainlink_png(path, px=256):
    """Galvanized diamond mesh on transparent background, 4x4 diamonds per tile."""
    u, v = np.meshgrid((np.arange(px) + 0.5) / px, (np.arange(px) + 0.5) / px)
    k = 4
    a = np.abs(((u + v) * k) % 1.0 - 0.5)       # distance to the "/" wires (in cell units)
    b = np.abs(((u - v) * k) % 1.0 - 0.5)
    wire = 0.5 - np.minimum(a, b)                  # 0 at wire centre
    w = 0.045
    alpha = np.clip((w - wire) / 0.02 + 0.5, 0, 1)
    shade = 0.82 + 0.18 * np.cos(np.pi * wire / w).clip(0, 1)
    rgb = np.stack([168 * shade, 172 * shade, 170 * shade], -1)
    img = np.dstack([rgb, alpha * 255]).astype(np.uint8)
    Image.fromarray(img, "RGBA").save(path)


def tube(p0, p1, r, sides=6):
    """Open cylinder between p0 and p1 (vertices, triangles)."""
    d = p1 - p0
    d = d / np.linalg.norm(d)
    a = np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 1.0, 0])
    e1 = np.cross(d, a)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(d, e1)
    t = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    ring = r * (np.cos(t)[:, None] * e1 + np.sin(t)[:, None] * e2)
    v = np.vstack([p0 + ring, p1 + ring])
    f = []
    for i in range(sides):
        j = (i + 1) % sides
        f += [[i, j, sides + j], [i, sides + j, sides + i]]
    return v, np.array(f)


def goalposts(zf):
    """High-school gooseneck goalposts on both end lines of the OSM football field (incl. end zones)."""
    P = osm_polys()
    field = P[FOOTBALL][1]
    xy = np.array(field.exterior.coords)[:4]
    sides = [(xy[i], xy[(i + 1) % 4]) for i in range(4)]
    sides.sort(key=lambda ab: np.linalg.norm(ab[1] - ab[0]))
    c = xy.mean(0)
    V, F, n = [], [], 0

    def add(v, f):
        nonlocal n
        V.append(v)
        F.append(f + n)
        n += len(v)
    for a, b in sides[:2]:                     # the two end lines
        mid = (a + b) / 2
        u = (b - a) / np.linalg.norm(b - a)    # along the end line
        out = (mid - c) / np.linalg.norm(mid - c)
        z0 = float(zf([mid[0]], [mid[1]])[0])
        base = np.r_[mid + out * 1.8, z0]      # post stands 1.8 m behind the end line
        bar = 3.05
        top = base + [0, 0, bar - 0.25]
        cbar = np.r_[mid, z0 + bar]
        add(*tube(base, top, 0.11, 8))
        add(*tube(top, cbar, 0.08, 8))         # gooseneck arm
        half = 7.11 / 2
        l, r = cbar - np.r_[u * half, 0], cbar + np.r_[u * half, 0]
        add(*tube(l, r, 0.07, 8))              # crossbar
        for e in (l, r):
            add(*tube(e, e + [0, 0, 6.10 - bar], 0.05, 8))   # uprights to 20 ft
    return np.vstack(V), np.vstack(F)


def main():
    lines, ngroups = fence_lines()
    zf = dtm_sampler()
    V, F, UV, PV, PF = [], [], [], [], []
    nv = npv = 0
    total = 0.0
    for ln in lines:
        xy = np.array(ln.coords)          # closed ring
        # resample every POST_SPACING (keeping corners)
        pts = [xy[0]]
        for a, b in zip(xy[:-1], xy[1:]):
            L = np.linalg.norm(b - a)
            n = max(1, int(np.ceil(L / POST_SPACING)))
            pts += [a + (b - a) * (i / n) for i in range(1, n + 1)]
        pts = np.array(pts)
        z = zf(pts[:, 0], pts[:, 1])
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
        total += s[-1]
        bot = np.c_[pts, z]
        top = np.c_[pts, z + HEIGHT]
        m = len(pts)
        for side in (0, 1):               # two faces, back to back
            V += [bot, top]
            UV += [np.c_[s / TILE, np.zeros(m)], np.c_[s / TILE, np.full(m, HEIGHT / TILE)]]
            i = np.arange(m - 1) + nv
            q = np.c_[i, i + 1, i + 1 + m, i, i + 1 + m, i + m] if side == 0 else np.c_[i, i + 1 + m, i + 1, i, i + m, i + 1 + m]
            F.append(q.reshape(-1, 3))
            nv += 2 * m
        for k in range(m - 1):            # posts (skip the duplicate closing point) + top rail
            for v_, f_ in (tube(bot[k], top[k] + [0, 0, 0.05], 0.045), tube(top[k], top[k + 1], 0.021)):
                PV.append(v_)
                PF.append(f_ + npv)
                npv += len(v_)
    gv, gf = goalposts(zf)
    np.savez_compressed(ENV / "fences.npz", v=np.vstack(V), f=np.vstack(F), uv=np.vstack(UV),
                        pv=np.vstack(PV), pf=np.vstack(PF), gv=gv, gf=gf)
    chainlink_png(ENV / "chainlink.png")
    print(f"fences: {len(lines)} runs ({ngroups} tennis blocks), {total:.0f} m, {HEIGHT} m tall, "
          f"{len(np.vstack(F))} fabric + {len(np.vstack(PF))} post tris")


if __name__ == "__main__":
    main()
