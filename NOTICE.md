# Notices and attribution

## Licenses in this repo

| What | License |
|------|---------|
| Code: `scripts/` | MIT ([LICENSE](LICENSE)) |
| Level content: `maps/`, `assets/` (props, textures, layout), `work/dense/` (scan), `work/*.json` | CC BY-NC 4.0 ([LICENSE-CONTENT](LICENSE-CONTENT)) |
| Third-party data: `gis/` | each source's own terms (below) |

The props in `assets/props/` and the concepts and textures they came from were generated with Meshy (meshy.ai) on
a paid plan. The output belongs to the repo owner and is shared under CC BY-NC 4.0 like the rest of the content.

Credit for reuse: "Hoggard FPV level by the hoggard-fpv authors, CC BY-NC 4.0", plus a link to this repo.

## Third-party data

The maps contain geometry and imagery derived from these sources:

- **OpenStreetMap:** building footprints, the stadium and tennis court outlines (`gis/osm_*.json`).
  © OpenStreetMap contributors. The data is available under the
  [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/); see
  <https://www.openstreetmap.org/copyright>. The extruded stand-in buildings in the maps are a Produced Work from
  this data.
- **USGS 3D Elevation Program (3DEP):** lidar point cloud *NC Hurricane Florence 2020* (ground, surface,
  building and canopy grids in `gis/lidar_grids.npz`) and the 1/3 arc-second DEM (`gis/horizon_dem.npy`).
  Courtesy of the U.S. Geological Survey; public domain.
- **USDA NAIP imagery** via the USGS National Map (`gis/ortho_*_naip.png`). Courtesy of the USDA Farm
  Production and Conservation Business Center; public domain.
- **NC OneMap orthoimagery** (`gis/ortho_detail.png`, `gis/ortho_backdrop.png`, `gis/ortho_horizon.png`).
  Imagery courtesy of NC OneMap and the North Carolina Statewide Orthoimagery Program.
- **High Resolution Canopy Height Maps** by Meta and the World Resources Institute (`gis/horizon_chm.npy`).
  Tolan et al., 2024, *Remote Sensing of Environment*. Licensed
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Not affiliated

This is an unofficial fan project. It is not affiliated with or endorsed by John T. Hoggard High School,
New Hanover County Schools, or the developer of The Zone FPV. It contains no files from the game; the maps only
reference the game's built-in material names.
