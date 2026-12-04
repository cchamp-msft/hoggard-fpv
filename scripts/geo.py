"""Shared georeferencing for the Hoggard level.

All level geometry uses a local metric frame:
  x = easting  - ORIGIN_E   (meters, +east)
  y = northing - ORIGIN_N   (meters, +north)
  z = NAVD88 elevation - ORIGIN_Z (meters, +up)
in NAD83(2011) / UTM zone 18N (EPSG:6347), the CRS of the USGS lidar.
"""
from pyproj import Transformer

CRS_UTM = "EPSG:6347"
# Centre of OSM way 825451008 "Hoggard Courtyard".
ORIGIN_LAT, ORIGIN_LON = 34.19960, -77.89298

_to_utm = Transformer.from_crs("EPSG:4326", CRS_UTM, always_xy=True)
_to_ll = Transformer.from_crs(CRS_UTM, "EPSG:4326", always_xy=True)
ORIGIN_E, ORIGIN_N = _to_utm.transform(ORIGIN_LON, ORIGIN_LAT)
ORIGIN_Z = 0.0  # set from lidar ground at origin by lidar.py (stored in gis/origin.json)

# Detail zone (full-res ortho + lidar mesh) and backdrop zone, half-widths in meters.
DETAIL_HALF = 320.0
BACKDROP_HALF = 1000.0
# Horizon ring (3DEP 10 m DEM + Meta canopy height + low-res ortho), out to +-5 km.
HORIZON_HALF = 5000.0


def ll_to_local(lon, lat):
    e, n = _to_utm.transform(lon, lat)
    return e - ORIGIN_E, n - ORIGIN_N


def local_to_ll(x, y):
    return _to_ll.transform(x + ORIGIN_E, y + ORIGIN_N)
