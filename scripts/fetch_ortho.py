"""Download orthoimagery around the school as georeferenced PNG mosaics.

  fetch_ortho.py         NC OneMap 6-inch (leaf-off winter): gis/ortho_detail.png (0.15 m/px, DETAIL zone)
                         and gis/ortho_backdrop.png (0.5 m/px, BACKDROP zone)
  fetch_ortho.py naip    USGS NAIP (leaf-on summer, ~0.6 m, no auth): gis/ortho_{detail,backdrop,horizon}_naip.png
                         build_env_data.py prefers these for the outer rings (green trees instead of bare winter
                         canopy) and feathers the detail ortho into NAIP towards its edge.
Each mosaic has a .json sidecar giving the local-frame bounds.
"""
import io
import json
import sys
from pathlib import Path

import numpy as np
import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import geo  # noqa: E402

SERVICE = "https://services.nconemap.gov/secure/rest/services/Imagery/Orthoimagery_Latest/ImageServer/exportImage"
NAIP = "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer/exportImage"
TILE = 2000
OUT = Path(__file__).resolve().parent.parent / "gis"


def fetch(name: str, half: float, res: float, service: str = SERVICE) -> None:
    size = int(round(2 * half / res))
    mosaic = np.zeros((size, size, 3), np.uint8)
    e0, n0 = geo.ORIGIN_E - half, geo.ORIGIN_N - half
    for ty in range(0, size, TILE):
        for tx in range(0, size, TILE):
            w, h = min(TILE, size - tx), min(TILE, size - ty)
            # Row 0 of the image is the north edge.
            xmin = e0 + tx * res
            xmax = xmin + w * res
            ymax = n0 + (size - ty) * res
            ymin = ymax - h * res
            params = {
                "bbox": f"{xmin},{ymin},{xmax},{ymax}",
                "bboxSR": 6347, "imageSR": 6347,
                "size": f"{w},{h}", "format": "png", "f": "image",
                "interpolation": "RSP_BilinearInterpolation",
            }
            r = requests.get(service, params=params, timeout=180)
            r.raise_for_status()
            tile = Image.open(io.BytesIO(r.content)).convert("RGB")
            if tile.size != (w, h):
                raise RuntimeError(f"unexpected tile size {tile.size} for {(w, h)}: {r.text[:200]}")
            mosaic[ty:ty + h, tx:tx + w] = np.asarray(tile)
            print(f"{name}: tile {tx},{ty} ok", flush=True)
    Image.fromarray(mosaic).save(OUT / f"ortho_{name}.png", optimize=False)
    meta = {"x_min": -half, "x_max": half, "y_min": -half, "y_max": half, "res": res,
            "crs": geo.CRS_UTM, "origin_e": geo.ORIGIN_E, "origin_n": geo.ORIGIN_N,
            "source": service}
    (OUT / f"ortho_{name}.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if sys.argv[1:] == ["naip"]:
        fetch("detail_naip", geo.DETAIL_HALF, 0.6, NAIP)
        fetch("backdrop_naip", geo.BACKDROP_HALF, 0.6, NAIP)
        fetch("horizon_naip", geo.HORIZON_HALF, 2.5, NAIP)
        sys.exit()
    fetch("detail", geo.DETAIL_HALF, 0.15)
    fetch("backdrop", geo.BACKDROP_HALF, 0.5)
