"""Grid USGS 3DEP lidar (NC Hurricane Florence 2020) into terrain/surface rasters.

Outputs gis/lidar_grids.npz with, for the DETAIL zone at 0.5 m and BACKDROP zone at 2 m:
  dtm  - bare-earth elevation (class 2 ground, hole-filled)
  dsm  - first-surface max elevation (all non-noise classes)
  bld  - building likelihood: above-ground cells whose returns are single/last (roof-like)
  veg  - canopy height above ground where returns are multi-echo (vegetation-like)
The 2020 NC tiles only carry classes 1 (unclassified) and 2 (ground), so buildings vs
trees are separated here by the multi-return fraction of the above-ground points.
plus gis/origin.json with the ground elevation at the local origin (ORIGIN_Z).
Elevations are NAVD88 metres; x/y grids are in the local frame from geo.py.
"""
import glob
import json
import sys
from pathlib import Path

import laspy
import numpy as np
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
import geo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GIS = ROOT / "gis"


class Grid:
    def __init__(self, half, res):
        self.half, self.res = half, res
        self.n = int(round(2 * half / res))
        shape = (self.n, self.n)  # row 0 = south (y = -half)
        self.gmin = np.full(shape, np.inf, np.float32)
        self.gsum = np.zeros(shape, np.float64)
        self.gcnt = np.zeros(shape, np.int32)
        self.smax = np.full(shape, -np.inf, np.float32)
        self.ncnt = np.zeros(shape, np.int32)   # non-ground points
        self.mcnt = np.zeros(shape, np.int32)   # non-ground points that are not the last return
        self.acnt = np.zeros(shape, np.int32)

    def idx(self, x, y):
        c = np.floor((x + self.half) / self.res).astype(np.int64)
        r = np.floor((y + self.half) / self.res).astype(np.int64)
        ok = (c >= 0) & (c < self.n) & (r >= 0) & (r < self.n)
        return r, c, ok

    def add(self, x, y, z, cls, multi):
        r, c, ok = self.idx(x, y)
        r, c, z, cls, multi = r[ok], c[ok], z[ok], cls[ok], multi[ok]
        g = cls == 2
        np.minimum.at(self.gmin, (r[g], c[g]), z[g])
        np.add.at(self.gsum, (r[g], c[g]), z[g])
        np.add.at(self.gcnt, (r[g], c[g]), 1)
        np.maximum.at(self.smax, (r, c), z)
        np.add.at(self.acnt, (r, c), 1)
        ng = ~g
        np.add.at(self.ncnt, (r[ng], c[ng]), 1)
        m = ng & multi
        np.add.at(self.mcnt, (r[m], c[m]), 1)

    def finish(self):
        dtm = np.where(self.gcnt > 0, self.gsum / np.maximum(self.gcnt, 1), np.nan).astype(np.float32)
        dtm = fill_nearest(dtm)
        dtm = ndimage.median_filter(dtm, size=3)
        dsm = np.where(np.isfinite(self.smax), self.smax, np.nan).astype(np.float32)
        dsm = fill_nearest(dsm)
        dsm = np.maximum(dsm, dtm)
        ndsm = dsm - dtm
        # Multi-return fraction over a ~2.5 m neighbourhood.
        k = max(3, int(round(2.5 / self.res)) | 1)
        mf = ndimage.uniform_filter(self.mcnt.astype(np.float32), k) / np.maximum(
            ndimage.uniform_filter(self.ncnt.astype(np.float32), k), 1e-3)
        above = ndsm > 2.0
        veg_mask = above & (mf > 0.18)
        bld_mask = above & (mf <= 0.18)
        bld_mask = ndimage.binary_opening(bld_mask, iterations=1)
        bld = bld_mask.astype(np.float32)
        veg = np.where(veg_mask, ndsm, 0).astype(np.float32)
        return dtm, dsm, bld, veg


def fill_nearest(a):
    mask = ~np.isfinite(a)
    if not mask.any():
        return a
    if mask.all():
        return np.zeros_like(a)
    idx = ndimage.distance_transform_edt(mask, return_distances=False, return_indices=True)
    return a[tuple(idx)]


def main():
    detail = Grid(geo.DETAIL_HALF, 0.5)
    back = Grid(geo.BACKDROP_HALF, 2.0)
    files = sorted(glob.glob(str(GIS / "lidar_raw" / "*.laz")))
    for f in files:
        try:
            read_tile(f, detail, back)
        except Exception as e:  # truncated/in-progress download
            print(f"SKIP {Path(f).name}: {e}", flush=True)
            continue
        print("read", Path(f).name, flush=True)
    finish(detail, back)


def read_tile(f, detail, back):
    with laspy.open(f) as rd:
        for chunk in rd.chunk_iterator(5_000_000):
            cls = np.asarray(chunk.classification)
            keep = (cls != 7) & (cls != 18)  # drop noise
            x = np.asarray(chunk.x)[keep] - geo.ORIGIN_E
            y = np.asarray(chunk.y)[keep] - geo.ORIGIN_N
            z = np.asarray(chunk.z)[keep]
            cls = cls[keep]
            multi = (np.asarray(chunk.return_number) < np.asarray(chunk.number_of_returns))[keep]
            inb = (np.abs(x) < geo.BACKDROP_HALF) & (np.abs(y) < geo.BACKDROP_HALF)
            if not inb.any():
                continue
            x, y, z, cls, multi = x[inb], y[inb], z[inb], cls[inb], multi[inb]
            back.add(x, y, z, cls, multi)
            ind = (np.abs(x) < geo.DETAIL_HALF) & (np.abs(y) < geo.DETAIL_HALF)
            detail.add(x[ind], y[ind], z[ind], cls[ind], multi[ind])


def finish(detail, back):
    d = detail.finish()
    b = back.finish()
    # Mark backdrop cells that had no lidar at all (outside tile coverage).
    b_cov = back.acnt > 0
    c = detail.n // 2
    origin_z = float(np.median(d[0][c - 10:c + 10, c - 10:c + 10]))
    np.savez_compressed(GIS / "lidar_grids.npz",
                        d_dtm=d[0], d_dsm=d[1], d_bld=d[2], d_veg=d[3], d_res=detail.res, d_half=detail.half,
                        b_dtm=b[0], b_dsm=b[1], b_bld=b[2], b_veg=b[3], b_res=back.res, b_half=back.half,
                        b_cov=b_cov, origin_z=origin_z)
    (GIS / "origin.json").write_text(json.dumps({
        "crs": geo.CRS_UTM, "lat": geo.ORIGIN_LAT, "lon": geo.ORIGIN_LON,
        "easting": geo.ORIGIN_E, "northing": geo.ORIGIN_N, "z_navd88": origin_z}, indent=2))
    print(f"origin ground z = {origin_z:.2f} m NAVD88; backdrop lidar coverage = {b_cov.mean():.1%}")


if __name__ == "__main__":
    main()
