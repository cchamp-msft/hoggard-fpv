"""Generate the surrounding-environment geometry from lidar grids + OSM + ortho.

Writes work/env/ (consumed by scripts/blender/assemble_level.py):
  terrain_detail.npz    grid mesh, 1 m spacing over the DETAIL zone, UVs into ortho_detail
  terrain_backdrop.npz  grid mesh, 4 m spacing over the BACKDROP zone minus the detail zone
  buildings.npz         extruded OSM footprints, heights from lidar (walls + roofs separately)
  trees.json            tree instances (x, y, z, height, crown radius) from the lidar canopy model
  terrain_horizon.npz   grid mesh, 25 m spacing out to the HORIZON zone minus the backdrop zone
                        (3DEP DEM + Meta canopy from scripts/fetch_horizon.py); `build_env_data.py horizon`
                        rebuilds only this
  ortho_detail.jpg / ortho_backdrop.jpg / ortho_horizon.jpg  textures (4096 px)
All coordinates in the local frame (geo.py), z relative to origin ground (origin.json).
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from shapely.geometry import Polygon
from shapely.ops import orient

sys.path.insert(0, str(Path(__file__).parent))
import geo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GIS, OUT = ROOT / "gis", ROOT / "work" / "env"
Image.MAX_IMAGE_PIXELS = None


class Raster:
    """Bilinear sampler over a lidar grid (row 0 = south edge)."""

    def __init__(self, a, res, half):
        self.a, self.res, self.half = a, res, half

    def __call__(self, x, y):
        fx = (np.asarray(x) + self.half) / self.res - 0.5
        fy = (np.asarray(y) + self.half) / self.res - 0.5
        return ndimage.map_coordinates(self.a, [fy, fx], order=1, mode="nearest")

    def contains(self, x, y):
        return (np.abs(x) < self.half) & (np.abs(y) < self.half)


def grid_mesh(half, step, dtm_fn, uv_half, hole_half=None):
    n = int(round(2 * half / step)) + 1
    xs = np.linspace(-half, half, n)
    X, Y = np.meshgrid(xs, xs)
    Z = dtm_fn(X.ravel(), Y.ravel())
    verts = np.column_stack([X.ravel(), Y.ravel(), Z]).astype(np.float32)
    uv = np.column_stack([(X.ravel() + uv_half) / (2 * uv_half), (Y.ravel() + uv_half) / (2 * uv_half)]).astype(np.float32)
    i = np.arange(n - 1)
    I, J = np.meshgrid(i, i)
    a = (J * n + I).ravel()
    b, c, d = a + 1, a + n, a + n + 1
    quads = np.column_stack([a, b, d, c])
    if hole_half is not None:
        cx = (X.ravel()[a] + X.ravel()[d]) / 2
        cy = (Y.ravel()[a] + Y.ravel()[d]) / 2
        keep = ~((np.abs(cx) < hole_half - step / 2) & (np.abs(cy) < hole_half - step / 2))
        quads = quads[keep]
    faces = np.vstack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]).astype(np.int32)
    return verts, faces, uv


def ortho_src(name):
    """Prefer the leaf-on NAIP mosaic (fetch_ortho.py naip) for a ring when it exists."""
    naip = GIS / f"ortho_{name}_naip.png"
    return naip if naip.exists() else GIS / f"ortho_{name}.png"


def detail_ortho(dst, size=4096, r0=200.0, r1=310.0):
    """6-inch leaf-off detail ortho, feathered into leaf-on NAIP between r0 and r1 (m, square distance) so it
    meets the NAIP backdrop without a winter/summer seam."""
    im = np.asarray(Image.open(GIS / "ortho_detail.png").convert("RGB").resize((size, size), Image.LANCZOS), np.float32)
    naip_p = GIS / "ortho_detail_naip.png"
    if naip_p.exists():
        nb = np.asarray(Image.open(naip_p).convert("RGB").resize((size, size), Image.BICUBIC), np.float32)
        t = (np.arange(size) + 0.5) / size * 2 * geo.DETAIL_HALF - geo.DETAIL_HALF
        r = np.maximum(np.abs(t)[:, None], np.abs(t)[None, :])
        w = np.clip((r - r0) / (r1 - r0), 0, 1)
        w = (w * w * (3 - 2 * w))[..., None]
        im = im * (1 - w) + nb * w
    Image.fromarray(im.clip(0, 255).astype(np.uint8)).save(dst, quality=90)


def save_tex(src, dst, size=4096):
    im = Image.open(src).convert("RGB")
    im = im.resize((size, size), Image.LANCZOS)
    im.save(dst, quality=90)


def osm_buildings():
    d = json.loads((GIS / "osm_area.json").read_text())
    out = []
    for e in d["elements"]:
        t = e.get("tags", {})
        if "building" not in t or e["type"] != "way" or "geometry" not in e:
            continue
        pts = [geo.ll_to_local(p["lon"], p["lat"]) for p in e["geometry"]]
        if len(pts) < 4:
            continue
        poly = Polygon(pts)
        if not poly.is_valid or poly.area < 6:
            poly = poly.buffer(0)
            if poly.geom_type != "Polygon" or poly.area < 6:
                continue
        # Inset 0.3 m so photogrammetry facades (which sit on the true wall line) win over the stub.
        inset = poly.buffer(-0.3, join_style=2)
        if inset.geom_type == "Polygon" and inset.area > 4:
            poly = inset
        out.append((e["id"], t, orient(poly, 1.0)))
    return out


def building_height(poly, dsm_d, dtm_d, bld_d, dsm_b, dtm_b, origin_z, tags):
    minx, miny, maxx, maxy = poly.bounds
    use_detail = max(abs(minx), abs(maxx), abs(miny), abs(maxy)) < dtm_d.half - 1
    dsm, dtm = (dsm_d, dtm_d) if use_detail else (dsm_b, dtm_b)
    step = dsm.res
    xs = np.arange(minx + step / 2, maxx, step)
    ys = np.arange(miny + step / 2, maxy, step)
    if len(xs) == 0 or len(ys) == 0:
        xs, ys = np.array([poly.centroid.x]), np.array([poly.centroid.y])
    X, Y = np.meshgrid(xs, ys)
    inner = poly.buffer(-min(1.0, np.sqrt(poly.area) * 0.15))
    if inner.is_empty:
        inner = poly
    from shapely import contains_xy
    m = contains_xy(inner, X.ravel(), Y.ravel())
    px, py = X.ravel()[m], Y.ravel()[m]
    if len(px) == 0:
        px, py = np.array([poly.centroid.x]), np.array([poly.centroid.y])
    ring = np.array(poly.exterior.coords)
    base = float(np.min(dtm(ring[:, 0], ring[:, 1]))) - origin_z
    roof = float(np.percentile(dsm(px, py), 75)) - origin_z
    h = roof - base
    if not np.isfinite(h) or h < 2.5:
        lv = tags.get("building:levels")
        h = float(lv) * 3.5 if lv and lv.replace(".", "").isdigit() else 4.0
        roof = base + h
    return base - 0.3, roof - 0.3  # sink base on slopes; roof 0.3 m under the scanned roof surface


def extrude(polys):
    """Return walls (verts, faces, uv in metres) and roofs (verts, faces) arrays."""
    import trimesh  # triangulation of roofs via trimesh's earcut-backed polygon triangulator
    wv, wf, wuv, rv, rf = [], [], [], [], []
    wn = rn = 0
    for poly, base, roof in polys:
      for ring_coords in [poly.exterior.coords] + [r.coords for r in poly.interiors]:
        ring = np.array(ring_coords)[:-1]
        k = len(ring)
        s = 0.0
        for i in range(k):
            p0, p1 = ring[i], ring[(i + 1) % k]
            L = float(np.hypot(*(p1 - p0)))
            quad = [[p0[0], p0[1], base], [p1[0], p1[1], base], [p1[0], p1[1], roof], [p0[0], p0[1], roof]]
            wv += quad
            wuv += [[s, base], [s + L, base], [s + L, roof], [s, roof]]
            wf += [[wn, wn + 1, wn + 2], [wn, wn + 2, wn + 3]]
            wn += 4
            s += L
        v2, f2 = trimesh.creation.triangulate_polygon(poly, engine="earcut")
        rv += [[x, y, roof] for x, y in v2]
        rf += (f2 + rn).tolist()
        rn += len(v2)
    return (np.array(wv, np.float32), np.array(wf, np.int32), np.array(wuv, np.float32),
            np.array(rv, np.float32), np.array(rf, np.int32))


def flight_corridor(dsm_d, origin_z, radius=2.5):
    """Plan-view polygon of where the drone flew *under* the lidar surface (breezeways, canopies).

    Stub buildings/trees are carved out of it so the real flight line stays open; the photogrammetry
    scan supplies the true geometry there. Returns (corridor polygon or None, camera xyz local).
    """
    from shapely.geometry import LineString, MultiPoint
    from shapely.ops import unary_union
    sys.path.insert(0, str(Path(__file__).parent))
    from colmap_io import read_images
    align_f = ROOT / "work" / "align.json"
    fp = ROOT / "work" / "flight_path.npz"     # camera centres (world) + clip per frame; part of the modding kit
    if align_f.exists():
        a = json.loads(align_f.read_text())
        # The camera model align.json was fitted to (multi-clip joint model since 2026-12-03).
        model = ROOT / a.get("model", "work/colmap/txt_final") / "images.txt"
    if align_f.exists() and model.exists():
        s, R, t = a["scale"], np.array(a["R"]), np.array(a["t"])
        imgs = read_images(model)
        names = sorted(imgs)
        C = np.array([s * (R @ imgs[n][2]) + t for n in names])
        clip = [n.rpartition("/")[0] for n in names]
        np.savez_compressed(fp, C=C.astype(np.float32), clip=np.array(clip))
    elif fp.exists():
        d = np.load(fp)
        C, clip = d["C"].astype(np.float64), [str(c) for c in d["clip"]]
    else:
        return None, None
    surf = dsm_d(C[:, 0], C[:, 1]) - origin_z
    under = C[:, 2] < surf - 0.5
    parts = []
    run = []
    for i in range(len(C)):
        # a run ends at a clip boundary or a jump > 5 m (misregistered frame), as well as when leaving cover
        brk = i + 1 < len(C) and (clip[i + 1] != clip[i] or np.linalg.norm(C[i + 1] - C[i]) > 5.0)
        if under[i]:
            run.append(C[i, :2])
        if (not under[i] or brk or i == len(C) - 1) and run:
            parts.append(LineString(run) if len(run) > 1 else MultiPoint(run))
            run = []
    if not parts:
        return None, C
    corr = unary_union([p.buffer(radius) for p in parts])
    print(f"flight corridor under cover: {under.sum()} of {len(C)} frames, area {corr.area:.0f} m^2")
    return corr, C


def scan_open_ground():
    """Polygon of ground the photogrammetry scan saw (work/scrub/open_ground.npz from scrub_scan.py), or None."""
    p = ROOT / "work" / "scrub" / "open_ground.npz"
    if not p.exists():
        return None
    from rasterio import features
    from rasterio.transform import Affine
    from shapely.geometry import shape
    from shapely.ops import unary_union
    d = np.load(p)
    m, res, x0, y0 = d["mask"], float(d["res"]), float(d["x0"]), float(d["y0"])
    arr = np.ascontiguousarray(m.T[::-1]).astype(np.uint8)          # row 0 = north
    tr = Affine(res, 0, x0, 0, -res, y0 + arr.shape[0] * res)
    polys = [shape(g) for g, v in features.shapes(arr, mask=arr > 0, transform=tr) if v]
    # stay 25 cm off real walls the scan hugs, and flatten the mask's 0.5 m staircase: it made zigzag walls
    u = unary_union(polys).buffer(-0.25, join_style=2).simplify(0.55)
    lay = ROOT / "assets" / "layout" / "courtyard.json"
    if lay.exists():        # authored zones cut with their exact outline
        import json
        from shapely.geometry import Polygon
        z = json.loads(lay.read_text())
        u = unary_union([u] + [Polygon(q["poly"]) for q in z["clear"] + z.get("ground", [])]).buffer(0)
    print(f"scan open ground: {u.area:.0f} m^2")
    return u


def carve_for_building(poly, roof, cams, corridor, radius=2.5):
    """Region to cut from a stub building: where the drone actually flew through its footprint
    below its roof (the flight proves that space is open), plus the under-cover corridor."""
    from shapely import contains_xy
    from shapely.geometry import LineString, MultiPoint
    from shapely.ops import unary_union
    parts = []
    if corridor is not None and poly.intersects(corridor):
        parts.append(corridor)
    if cams is not None:
        near = contains_xy(poly.buffer(radius), cams[:, 0], cams[:, 1]) & (cams[:, 2] < roof + 1.0)
        run = []
        for i in range(len(cams)):
            if near[i]:
                run.append(cams[i, :2])
            if (not near[i] or i == len(cams) - 1) and run:
                parts.append((LineString(run) if len(run) > 1 else MultiPoint(run)).buffer(radius))
                run = []
    return unary_union(parts) if parts else None


def detect_trees(veg, dtm, res, half, origin_z, min_h=4.0, exclude=None):
    chm = ndimage.gaussian_filter(veg, 1.0 / res * 0.5)
    win = max(3, int(round(4.0 / res)) | 1)
    peaks = (chm == ndimage.maximum_filter(chm, size=win)) & (chm > min_h)
    r, c = np.nonzero(peaks)
    x = (c + 0.5) * res - half
    y = (r + 0.5) * res - half
    h = chm[r, c]
    if exclude is not None:
        keep = ~exclude(x, y)
        x, y, h, r, c = x[keep], y[keep], h[keep], r[keep], c[keep]
    # Crown radius: distance to where canopy drops below 60% of peak height (approx 0.18*h, clamped).
    crown = np.clip(0.2 * h + 1.0, 1.5, 7.0)
    z = dtm[r, c] - origin_z
    return [dict(x=float(a), y=float(b), z=float(zz), h=float(hh), r=float(cr))
            for a, b, zz, hh, cr in zip(x, y, z, h, crown)]


def foliage_texture(dst, size=512, seed=3):
    """Tileable-ish clumpy green leaf texture for low-poly tree crowns."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), np.float32)
    for octave, w in ((8, 0.5), (32, 0.3), (128, 0.2)):
        n = rng.random((octave, octave)).astype(np.float32)
        acc += w * np.asarray(Image.fromarray((n * 255).astype(np.uint8)).resize((size, size), Image.BICUBIC), np.float32) / 255
    acc = (acc - acc.min()) / (acc.max() - acc.min())
    dark, light = np.array([22, 38, 14], np.float32), np.array([88, 112, 46], np.float32)
    rgb = dark + (light - dark) * acc[..., None] ** 1.4
    Image.fromarray(rgb.clip(0, 255).astype(np.uint8)).save(dst)


def fill_backdrop_gaps(g):
    """Where the backdrop has no lidar (outside the downloaded tiles), use 3DEP DEM + Meta canopy."""
    if not (GIS / "horizon_dem.npy").exists():
        return g
    meta = json.loads((GIS / "horizon.json").read_text())
    dem = Raster(np.load(GIS / "horizon_dem.npy"), meta["res"], meta["half"])
    chm = Raster(np.load(GIS / "horizon_chm.npy"), meta["res"], meta["half"])
    res, half = float(g["b_res"]), float(g["b_half"])
    gap = ~ndimage.binary_dilation(g["b_cov"], iterations=1)  # skip the 1-cell ragged edge
    # Only large gaps (>= ~50 m) count; small holes in the coverage are water/no-return and fine as filled.
    gap = ndimage.binary_opening(gap, iterations=12)
    yy, xx = np.nonzero(gap)
    x = (xx + 0.5) * res - half
    y = (yy + 0.5) * res - half
    ground, canopy = dem(x, y), chm(x, y)
    for k in ("b_dtm", "b_dsm", "b_veg", "b_bld"):
        g[k] = g[k].copy()
    g["b_dtm"][yy, xx] = ground
    g["b_veg"][yy, xx] = np.where(canopy > 3.0, canopy, 0.0)
    g["b_dsm"][yy, xx] = ground + canopy
    g["b_bld"][yy, xx] = 0
    print(f"backdrop: filled {gap.mean():.1%} of cells without lidar from 3DEP DEM + Meta canopy", flush=True)
    return g


def horizon_terrain(z_back, origin_z, step=25.0, blend=150.0):
    """Ring from the backdrop edge out to HORIZON_HALF: DEM + 0.7 x smoothed canopy, like the backdrop.

    Within `blend` m of the backdrop edge the height eases into z_back, so the seam matches exactly.
    """
    if not (GIS / "horizon_dem.npy").exists():
        print("no gis/horizon_dem.npy (run scripts/fetch_horizon.py); skipping horizon ring")
        return
    meta = json.loads((GIS / "horizon.json").read_text())
    dem = Raster(np.load(GIS / "horizon_dem.npy"), meta["res"], meta["half"])
    chm = np.load(GIS / "horizon_chm.npy")
    canopy = Raster(ndimage.gaussian_filter(np.where(chm > 3.0, chm, 0.0), 1.0).astype(np.float32),
                    meta["res"], meta["half"])

    def z_hor(x, y):
        z = dem(x, y) - origin_z + 0.7 * canopy(x, y)
        r = np.maximum(np.abs(x), np.abs(y))
        w = np.clip((r - geo.BACKDROP_HALF) / blend, 0.0, 1.0)
        near = w < 1.0
        z[near] = w[near] * z[near] + (1 - w[near]) * z_back(x[near], y[near])
        z[r < geo.BACKDROP_HALF] -= 1.0  # overlap strip tucked under the backdrop edge
        return z

    # The ring overlaps the backdrop by 2 cells (sunk 1 m) so decimation can't open cracks at the seam.
    v, f, uv = grid_mesh(geo.HORIZON_HALF, step, z_hor, geo.HORIZON_HALF, hole_half=geo.BACKDROP_HALF - 2 * step)
    np.savez_compressed(OUT / "terrain_horizon.npz", v=v, f=f, uv=uv)
    save_tex(ortho_src("horizon"), OUT / "ortho_horizon.jpg", 4096)
    print(f"horizon ring: {len(v)} verts, {len(f)} faces", flush=True)


def main(only_horizon=False):
    OUT.mkdir(parents=True, exist_ok=True)
    foliage_texture(OUT / "foliage.png")
    g = fill_backdrop_gaps(dict(np.load(GIS / "lidar_grids.npz")))
    origin_z = float(g["origin_z"])
    dtm_d = Raster(g["d_dtm"], float(g["d_res"]), float(g["d_half"]))
    dsm_d = Raster(g["d_dsm"], float(g["d_res"]), float(g["d_half"]))
    bld_d = Raster(g["d_bld"], float(g["d_res"]), float(g["d_half"]))
    dtm_b = Raster(g["b_dtm"], float(g["b_res"]), float(g["b_half"]))
    dsm_b = Raster(g["b_dsm"], float(g["b_res"]), float(g["b_half"]))

    def z_detail(x, y):
        return dtm_d(x, y) - origin_z

    # Backdrop woods: drape the (smoothed) lidar canopy over the terrain so distant forest has volume.
    canopy = ndimage.gaussian_filter(np.where(g["b_veg"] > 3.0, g["b_veg"], 0.0), 1.8)
    canopy_b = Raster(canopy.astype(np.float32), float(g["b_res"]), float(g["b_half"]))

    def z_back(x, y):
        z = dtm_b(x, y) - origin_z + 0.7 * canopy_b(x, y)
        inside = dtm_d.contains(x, y)
        z[inside] = dtm_d(x[inside], y[inside]) - origin_z
        return z

    horizon_terrain(z_back, origin_z)
    if only_horizon:
        return
    v, f, uv = grid_mesh(geo.DETAIL_HALF, 1.0, z_detail, geo.DETAIL_HALF)
    np.savez_compressed(OUT / "terrain_detail.npz", v=v, f=f, uv=uv)
    v, f, uv = grid_mesh(geo.BACKDROP_HALF, 4.0, z_back, geo.BACKDROP_HALF, hole_half=geo.DETAIL_HALF)
    np.savez_compressed(OUT / "terrain_backdrop.npz", v=v, f=f, uv=uv)
    print("terrain done", flush=True)

    detail_ortho(OUT / "ortho_detail.jpg", 4096)
    save_tex(ortho_src("backdrop"), OUT / "ortho_backdrop.jpg", 4096)
    # Full-res crops for the inner 160 m around the courtyard (0.15 m/px -> ~1067 px... use 0.08 effective via 4096 upsample is pointless);
    # keep native 0.15 m/px for a 300 m inner tile.
    im = Image.open(GIS / "ortho_detail.png")
    px = int(150 / 0.15)
    c = im.size[0] // 2
    im.crop((c - px, c - px, c + px, c + px)).convert("RGB").save(OUT / "ortho_inner.jpg", quality=92)
    print("textures done", flush=True)

    corridor, cams = flight_corridor(dsm_d, origin_z)
    open_ground = scan_open_ground()
    polys = []
    for oid, tags, poly in osm_buildings():
        cx, cy = poly.centroid.x, poly.centroid.y
        if max(abs(cx), abs(cy)) > geo.BACKDROP_HALF - 5:
            continue
        base, roof = building_height(poly, dsm_d, dtm_d, bld_d, dsm_b, dtm_b, origin_z, tags)
        pieces = [poly]
        carve = carve_for_building(poly, roof, cams, corridor)
        if open_ground is not None and poly.intersects(open_ground):
            carve = open_ground if carve is None else carve.union(open_ground)
        if carve is not None:
            cut = poly.difference(carve)
            pieces = [g_ for g_ in getattr(cut, "geoms", [cut]) if g_.geom_type == "Polygon" and g_.area > 4]
        for pc in pieces:
            polys.append((orient(pc, 1.0), base, roof))
    wv, wf, wuv, rv, rf = extrude(polys)
    np.savez_compressed(OUT / "buildings.npz", wv=wv, wf=wf, wuv=wuv, rv=rv, rf=rf)
    print(f"buildings: {len(polys)}", flush=True)

    # Trees: detail grid inside, backdrop grid outside; skip building footprints.
    from shapely import STRtree, points
    tree_idx = STRtree([p for p, _, _ in polys])

    def in_building(x, y):
        hits = tree_idx.query(points(np.column_stack([x, y])), predicate="within")
        m = np.zeros(len(x), bool)
        m[hits[0]] = True
        return m

    def excluded(x, y):
        m = in_building(x, y)
        if corridor is not None:
            from shapely import contains_xy
            m |= contains_xy(corridor.buffer(1.5), x, y)
        return m

    t_d = detect_trees(g["d_veg"], g["d_dtm"], float(g["d_res"]), float(g["d_half"]), origin_z, exclude=excluded)
    (OUT / "trees.json").write_text(json.dumps({"detail": t_d, "backdrop": []}))
    print(f"trees: detail {len(t_d)}")
    (OUT / "canopy_backdrop.npz").unlink(missing_ok=True)  # canopy is draped into terrain_backdrop now


if __name__ == "__main__":
    main(only_horizon=sys.argv[1:] == ["horizon"])
