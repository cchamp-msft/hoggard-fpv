# Hoggard FPV

A fan-made FPV map of the courtyards at John T. Hoggard High School (Wilmington, NC) for
The Zone FPV (on Steam). It's built from our own drone footage
(photogrammetry), public lidar and aerial imagery, and hand-placed props.

> Unofficial. Not affiliated with or endorsed by the school, New Hanover County Schools, or the game's developer.

## Fly it

You need The Zone FPV on Steam.

1. Get a map folder from [`maps/`](maps):
   - **`hoggard_v3_dressed`** (recommended): the latest. Both courtyards, modelled furniture and trees, a clean
     main-courtyard floor, and the bridge courtyard's lawn.
   - **`hoggard`** (v1): the first build. It has better bridge dimensions, but rougher courtyards.
2. Copy the whole folder (the `.glb` and `manifest.json` together) into
   `<Steam>/steamapps/common/The Zone FPV/custom_maps/`. The folder name must match the `.glb` name.
3. In the game, go to **Play Offline → custom maps**.

The easiest way is **Code → Download ZIP** on GitHub: it includes the real map files (about 1 GB for
everything). To get a single map, open its `.glb` on GitHub and use **Download raw file**. To clone instead, set
up Git LFS first (see [AGENTS.md](AGENTS.md#1-get-the-large-files-first-git-lfs)).

You spawn on the small stage at the south end of the main courtyard, facing north. The bridge courtyard is to the
east, across the elevated walkway.

## What's here

| Path | What |
|------|------|
| `maps/` | ready-to-fly map folders |
| `scripts/` | the build pipeline: COLMAP/OpenMVS photogrammetry, georeferencing to lidar, scan cleanup, assembly in Blender |
| `scripts/courtyard_layout.py` | **the layout**: every prop, path, lawn and cleared zone, in metres from the take-off point |
| `assets/props/` | modelled props (`.glb`) and the concept images they were generated from |
| `assets/textures/` | tiling ground textures (lawn, brick, plaza concrete) |
| `work/dense/`, `work/*.json`, `work/flight_path.npz` | **modding kit**: the textured scan, its alignment to the real world, and the flight path |
| `gis/` | lidar grids, aerial imagery, elevation, OpenStreetMap extracts used for terrain, buildings and trees |
| `docs/RESHOOT.md` | shot list for the next footage session |
| `docs/BUILD_NOTES.md` | the full build log: how each version was made, what failed, gotchas |
| `docs/sim-custom-map-research.md` | why The Zone FPV, compared with other sims |

## Modify it

Moving props, adding benches or trees, or changing the cleared zones doesn't need any photogrammetry. The kit
includes the finished scan.

You need [Blender 5.1](https://www.blender.org/), Python 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe numpy scipy shapely pillow pyproj trimesh mapbox-earcut \
  rasterio opencv-python-headless
BLENDER="C:/Program Files/Blender Foundation/Blender 5.1/blender.exe"

# once, on a fresh clone: terrain/buildings/trees/fences, then bring the scan into world space
.venv/Scripts/python.exe scripts/build_env_data.py
.venv/Scripts/python.exe scripts/build_fences.py
"$BLENDER" --background --factory-startup --python scripts/blender/assemble_level.py -- "$(pwd)" --dump-scan

# every change: edit scripts/courtyard_layout.py, then
.venv/Scripts/python.exe scripts/courtyard_layout.py     # write the layout
.venv/Scripts/python.exe scripts/scrub_scan.py           # clean the scan, ground the props
.venv/Scripts/python.exe scripts/build_env_data.py       # re-cut stand-in buildings around the new layout
# assemble and export -> build/the_zone/my_hoggard/{my_hoggard.glb, manifest.json}
"$BLENDER" --background --factory-startup --python scripts/blender/assemble_level.py -- "$(pwd)" --name=my_hoggard
```

On macOS/Linux, use `.venv/bin/python` and your Blender path. The layout file explains its coordinates, and it
includes the hand-drawn sketch of the bridge courtyard. New props can come from any `.glb` dropped into
`assets/props/<kind>.glb`.

Rebuilding the scan itself from footage needs COLMAP 4.2 (CUDA), OpenMVS 2.4 and the raw video. See
`docs/BUILD_NOTES.md`.

## Status

- **Good:** courtyard layout and props, the bridge-courtyard lawn, the main-courtyard plaza, roofs, the
  surrounding campus and terrain out to 10 km.
- **Rough:** scanned building walls, eave edges, the covered walkway and the underside of the bridge.
  [`docs/RESHOOT.md`](docs/RESHOOT.md) targets exactly these.
- **Ideas:** water on the horizon (the Intracoastal Waterway and the ocean lie east of the school), and
  measured furniture.

## Contributing

Pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Coding agents (and humans) should read
[AGENTS.md](AGENTS.md) first, especially the Git LFS setup. Without it, nothing builds.

## License

- Code (`scripts/`): [MIT](LICENSE).
- Level content (maps, scan, props, textures, layout): [CC BY-NC 4.0](LICENSE-CONTENT). Share and remix with
  credit, but not commercially.
- Third-party data in `gis/` and inside the maps (OpenStreetMap, USGS, NAIP, NC OneMap, Meta/WRI canopy) keeps
  its own terms. See [NOTICE.md](NOTICE.md).
