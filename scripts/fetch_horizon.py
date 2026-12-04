"""Far-horizon data for the ring between the lidar backdrop (+-1 km) and +-5 km. No auth needed.

  gis/horizon_dem.npy      USGS 3DEP 1/3 arc-second DEM (NAVD88 m), 10 m grid, row 0 = south edge
  gis/horizon_chm.npy      Meta/WRI global 1 m canopy height (2024, dataforgood-fb-data on AWS),
                           max-pooled to the same 10 m grid
  gis/ortho_horizon.png    NC OneMap ortho at 2.5 m/px (row 0 = north edge, like the other orthos)
  gis/horizon.json         grid metadata

(Earth Engine would serve the same layers, but needs a Cloud project; these sources are direct.)
"""
import io
import json
import math
import sys
from pathlib import Path

import numpy as np
import rasterio
import requests
from PIL import Image
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject

sys.path.insert(0, str(Path(__file__).parent))
import geo  # noqa: E402
from fetch_ortho import fetch as fetch_ortho  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "gis"
DEM_URL = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"
CHM_URL = "https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{}.tif"
HALF, RES = geo.HORIZON_HALF, 10.0
N = int(2 * HALF / RES)
XMIN, YMIN = geo.ORIGIN_E - HALF, geo.ORIGIN_N - HALF


def quadkey(lat, lon, z):
    x = (lon + 180) / 360
    s = math.sin(math.radians(lat))
    y = 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)
    tx, ty = int(x * 2 ** z), int(y * 2 ** z)
    return "".join(str((1 if tx & (1 << (i - 1)) else 0) + (2 if ty & (1 << (i - 1)) else 0)) for i in range(z, 0, -1))


def fetch_dem():
    p = {"bbox": f"{XMIN},{YMIN},{XMIN + 2 * HALF},{YMIN + 2 * HALF}", "bboxSR": 6347, "imageSR": 6347,
         "size": f"{N},{N}", "format": "tiff", "pixelType": "F32", "f": "image",
         "interpolation": "RSP_BilinearInterpolation"}
    r = requests.get(DEM_URL, params=p, timeout=300)
    r.raise_for_status()
    with rasterio.MemoryFile(r.content) as m, m.open() as d:
        a = d.read(1).astype(np.float32)
    assert a.shape == (N, N), a.shape
    return np.flipud(a)  # north-up -> row 0 = south


def fetch_chm():
    # The site's zoom-9 tile covers the whole ring (checked below); reproject reads only the window it needs.
    dst = np.zeros((N, N), np.float32)
    dst_tf = from_origin(XMIN, YMIN + 2 * HALF, RES, RES)
    url = "/vsicurl/" + CHM_URL.format(quadkey(geo.ORIGIN_LAT, geo.ORIGIN_LON, 9))
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MULTIRANGE="YES"), rasterio.open(url) as src:
        for lon, lat in (geo.local_to_ll(-HALF, -HALF), geo.local_to_ll(HALF, HALF)):
            xs, ys = rasterio.warp.transform("EPSG:4326", src.crs, [lon], [lat])
            r, c = src.index(xs[0], ys[0])
            assert 0 <= r < src.height and 0 <= c < src.width, "horizon ring crosses a CHM tile edge"
        reproject(rasterio.band(src, 1), dst, dst_transform=dst_tf, dst_crs=geo.CRS_UTM,
                  resampling=Resampling.max, src_nodata=255, dst_nodata=0)
    return np.flipud(dst)


if __name__ == "__main__":
    dem = fetch_dem()
    print("dem", np.percentile(dem, [0, 50, 100]).round(2), flush=True)
    np.save(OUT / "horizon_dem.npy", dem)
    chm = fetch_chm()
    print("chm", np.percentile(chm, [50, 90, 99]).round(1), flush=True)
    np.save(OUT / "horizon_chm.npy", chm)
    (OUT / "horizon.json").write_text(json.dumps({"half": HALF, "res": RES, "dem": DEM_URL, "chm": CHM_URL}, indent=2))
    fetch_ortho("horizon", HALF, 2.5)
