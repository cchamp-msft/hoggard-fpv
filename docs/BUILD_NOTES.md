# Build notes

The working log of how the level is built. Paths are relative to the repo root. `work/`, `build/` and
`tools/` stay local (see `.gitignore`), except for the modding kit.

## Where it stands

**Target sim: The Zone FPV.** It is the only installed sim that officially loads your own geometry
(`<install>/custom_maps/<name>/<name>.glb`). Uncrashed's editor only places its own built-in assets, and
Liftoff needs an unofficial single-player mod. The full comparison is in
[docs/sim-custom-map-research.md](docs/sim-custom-map-research.md).

The level is built in layers:

| Layer | Source | Detail |
|---|---|---|
| Courtyard scan | the pilot's DJI O4 Pro clip (1440x1080@100, EIS off) → COLMAP 4.2 + OpenMVS | textured photogrammetry mesh, georeferenced to the lidar |
| Terrain, inner 640 m | USGS 3DEP lidar (NC Hurricane Florence 2020) at 1 m, NC OneMap 6-inch ortho | real ground heights and imagery |
| Terrain, out to 2 km | same lidar at 4 m with smoothed tree canopy draped on (edge strips outside the 9 tiles: 3DEP DEM + Meta canopy), ortho at 0.5 m | continuity |
| Horizon, out to 10 km | USGS 3DEP 10 m DEM + Meta/WRI 1 m global canopy height (2024), USGS NAIP (leaf-on) at 2.5 m | horizon (25 m grid, blends into the lidar ring) |
| Buildings | OSM footprints (420), heights from lidar | extruded, `z_modern-brick1` walls, ortho roofs |
| Fences | OSM stadium outline + field house, tennis court blocks | 3.7 m chain-link (alpha texture, solid collider), galvanized posts every 3 m |
| Props | Meshy (meshy-6) models in `assets/props/` | the 5 blue picnic tables, replacing their blobby scan copies |
| Trees, inner zone | lidar canopy peaks (2,250) | low-poly pines/oaks sized from lidar, merged in 100 m tiles |

Local frame: NAD83(2011) / UTM 18N (EPSG:6347), origin at OSM "Hoggard Courtyard"
(34.19960 N, 77.89298 W), z relative to lidar ground there (13.53 m NAVD88). The exported map is then
recentred so the take-off point of the video is the world origin, facing the first frame's heading.

## Rebuild

```bash
# one-time: tools (COLMAP 4.2.1 CUDA, OpenMVS 2.4, Brush) unpack into tools/; Python env:
uv venv --python 3.12 .venv && uv pip install --python .venv/Scripts/python.exe \
  opencv-python-headless numpy requests pyproj shapely trimesh "laspy[lazrs]" rasterio pillow scipy \
  pygltflib mapbox-earcut zstandard

# 1. frames: every 4th frame (25 fps), then sharpest of each pair
ffmpeg -i incoming/DJI_20261115165000_0027_D.MP4 -map 0:v:0 -vf "select='not(mod(n\,4))'" -vsync vfr -q:v 2 work/frames_all/f_%05d.jpg
.venv/Scripts/python.exe scripts/select_frames.py work/frames_all work/images 2 0.35

# 2. sparse SfM (fisheye, focal prior), then merge the two sub-models + register + BA (see script header)
bash scripts/recon_sparse.sh

# 3. geodata
.venv/Scripts/python.exe scripts/fetch_ortho.py          # NC OneMap 6-inch ortho (leaf-off)
.venv/Scripts/python.exe scripts/fetch_ortho.py naip     # USGS NAIP leaf-on for the outer rings (detail feathers into it)
#    lidar tiles: gis/lidar_raw/*.laz from USGS TNM (NC_HurricaneFlorence_2020_D20, 9 tiles, rockyweb only;
#    it rate-limits with HTTP 429 — poll every few s, resume with -r)
.venv/Scripts/python.exe scripts/lidar_grid.py           # DTM/DSM/building/vegetation grids
.venv/Scripts/python.exe scripts/fetch_horizon.py        # 3DEP DEM + Meta canopy + ortho, +-5 km (no auth)
.venv/Scripts/python.exe scripts/build_env_data.py       # terrain, buildings, trees (`... horizon` = ring only)
.venv/Scripts/python.exe scripts/build_fences.py         # chain-link fences (track/stadium + tennis)

# 4. dense (COLMAP PatchMatch+fusion, OpenMVS mesh/texture). The undistort step it runs first also
#    produces work/dense/sparse, which step 4b needs; the crop inside it needs work/align.json, so on a
#    fresh run: run recon_dense.sh once (it stops at the crop), do 4b, then run recon_dense.sh again.
bash scripts/recon_dense.sh work/colmap/final
#    convert the undistorted model for georeg:
tools/colmap/bin/colmap.exe model_converter --input_path work/dense/sparse --output_path work/dense_sparse_txt --output_type TXT
# 4b. georeference: ALIKED+LightGlue match the high nadir frames (~18-22 s) to ortho tiles,
#     lift to 3D with the lidar DSM, Umeyama RANSAC -> work/align.json + work/spawn.json
bash scripts/georeg_learned.sh work/dense_sparse_txt
.venv/Scripts/python.exe scripts/debug_overlay.py work/colmap/txt_final work/align.json work/contact/overlay.jpg
#     A joint multi-clip model can be slightly bent, and the ortho fit only sees a few nadir frames, so refine it
#     by trimmed similarity ICP onto an earlier georeferenced cloud plus the lidar bare ground (2026-12-03: the
#     joint2 fit sat ~1 m high at the v36/take-off site; after ICP most 10 m cells are within +-0.15 m):
cp work/align.json work/align_georeg.json
.venv/Scripts/python.exe scripts/refine_align_icp.py work/dense/fused.ply work/align_georeg.json   work/dense_v1/fused.ply work/align_v1.json work/align.json --dtm

# 4c. scrub the scan (keeps its texture; moves vertices only) and find the picnic tables to replace
"C:/Program Files/Blender Foundation/Blender 5.1/blender.exe" --background --factory-startup \
  --python scripts/blender/assemble_level.py -- "$(pwd)" --dump-scan      # -> work/scrub/scan_world.npz
.venv/Scripts/python.exe scripts/scrub_scan.py                            # -> work/scrub/{scrub.npz,props.json}

# 5. assemble + export for The Zone (applies scrub.npz unless --no-scrub; places props.json)
"C:/Program Files/Blender Foundation/Blender 5.1/blender.exe" --background --factory-startup \
  --python scripts/blender/assemble_level.py -- "$(pwd)"
# -> build/hoggard.blend, build/the_zone/hoggard/{hoggard.glb, manifest.json}
```

Install: copy `build/the_zone/hoggard/` to
`<Steam>/steamapps/common/The Zone FPV/custom_maps/hoggard/`, then in the game use
Play Offline → custom maps.

## Courtyard dressing (2026-12-04, installed as `custom_maps/hoggard_v3_dressed/`, 108 MB; the undressed v3 stays)

`build/the_zone/hoggard_v3/` now holds the dressed build. Previews were rendered to `work/preview3_dressed/` (not in the repo).

Furniture and plants are hand-placed props, not scan. The scan keeps hard surfaces: floors, walls, roofs. Blobby
scanned trees, bushes and benches are removed under the props.
- `scripts/courtyard_layout.py` holds the layout in "plan" metres: origin at the v1 take-off, +y along its heading.
  It writes `assets/layout/courtyard.json` in the world (lidar) frame, so the layout survives a re-shoot.
  The pilot's ASCII sketch of the bridge courtyard is in its docstring.
  - Positions were read off a top-down ortho render of the level with a 5 m grid.
  - Real positions were checked against the scan: e.g. the cubby tree sits where the scanned tree blob is.
- `scrub_scan.py` reads the layout:
  - grounds each prop on the scan floor (up-facing faces within 0.6 m of the DTM);
  - drops the scanned blob in each furniture footprint;
  - applies the `clear` zones (faces between `zmin` and `zmax` over the floor);
  - densifies and grounds the paths.
  - It also drops the "ghost floor": scan faces 0.45+ m below a floor that sits on the lidar ground. That was
    the 0.9 m pit at the spawn, from FPV vs DJI depth disagreement.
  - Layout zones count as open ground, so `build_env_data.py` cuts the OSM stub buildings out of them.
  - Re-run `build_env_data.py` after scrub.
- `assemble_level.py` places `assets/props/<kind>.glb`:
  - furniture gets one size per kind; plants get per-item crown width and height;
  - flat ribbons for paths, and flat textured patches (the bridge-courtyard lawn) from `assets/textures/`.
  - Prop textures are cut to JPEG at 1–2K. The normal map is capped at 1K and roughness at 512. Meshy's black
    emission and all-zero metallic maps are dropped.
- Props are Meshy-6. The route is text-to-image (nano-banana-pro, a concept on white) then image-to-3d with
  `hd_texture` + PBR and remeshed to 6–40k tris; roughly 40 credits each. Concepts are kept in
  `assets/props/concepts/`.
  - "image_too_complex" (fluffy shrub concepts): ask for a clipped, simple silhouette.
  - Sparse twiggy trees and bushes read badly from above: ask for "a solid leafy mass".

## In-game review fixes (2026-12-04)

From a flight recording of the structures build: leftover scan around the modelled pieces, and stub walls that
zigzagged through the scan.
- **Zigzag stub walls:** the open-ground cut followed a 0.5 m mask rotated against the buildings. The mask outline
  is now simplified, and authored zones cut with their exact polygons (`build_env_data.scan_open_ground`).
- **Bridge:** the walkway carries on about 10 m south of the span, between the roofs, over ground-floor rooms
  (overhead frame v36_00757, lidar strip at 4.6 m). Deck and rails extended, brick block under it, scan cleared.
- **Stair:** moved 0.7 m south and narrowed to 2.2 m (rails at y 25.9 / 28.1 in v36_00757 and v36_01000).
- **Dais:** the scanned dais was lumpy and half cleared. Now modelled: lower level 0.55 m with its edge along
  y 20.3 and the diagonal to (12.2, 18.4), upper platform 1.15 m at the stair foot, steps on the west, east and
  plaza sides. Outline from the two overhead frames; step counts are estimates.
- **Breezeway:** floor replaced with a draped plaza patch (the scan floor was black blotches); everything from
  5.8 m up to the modelled ceiling is cleared wall to wall.
- **Not addressed:** holes in scanned walls (the stub shows through), tatters on roof edges, and smeared wall
  texture where the camera only saw a wall at a grazing angle. Those need footage, or a coverage rule in the scrub.

## Modelled structures (2026-12-04)

Thin, shadowed or repetitive architecture (railings, undersides, stairs, ceilings) scans badly however much
footage there is, so it is now built from measurements. `courtyard_layout.py` has a `SOLIDS` list of prisms (plan
polygon, bottom and top height per corner, material) with helpers for boxes, stairs and post-and-rail guards;
`assemble_level.py` turns them into one mesh per material (`z_*` names take the game's own materials).
- **Breezeway behind the take-off stage:** the level had open sky there. A ceiling slab now spans it, underside
  7.1 m (median of the scan's down-facing faces), and the shards under it are cleared.
- **Bridge:** deck, edge beams, brick piers, guard rails, and the stair to the dais with its landing. Deck height
  and stair profile are from the lidar; the plan position follows the DJI frames (`pick --z=4.6`), because the scan
  sits about 1.1 m east of the lidar here. Pier spacing is an estimate.
- **Covered walkway on the bus-loop side, aluminium walkway, two mobile units:** outlines and heights from the
  lidar. Platform height, piers, steps, ramp and rails follow one street photo and are approximate; no flight
  footage covers that side.
- **North-east service yard** (plan x 58..74, y 21..35 plus the lane north): scan cleared, flat concrete patch.
- **Small courtyard in the south block** (plan x 34.6..44.4, y -21.8..-6.4): OSM draws a solid roof; a lawn patch
  cuts it open, with a path, a picnic table and shrubs. Its walls are stepped because the cut follows a 0.5 m mask.
- `scrub_scan.save_open_ground` now sizes its grid to include authored zones outside the scanned ground; before,
  such a zone was silently clipped and the building stayed closed.
- `parity.py pick --z=H` intersects a pixel ray with a horizontal plane, for deck and roof edges.
- **Still scan:** the dais and its steps, the building walls, the roof-edge band.

## Layout re-placed from footage (2026-12-04)

The first layout came from a sketch and a top-down render. It was re-measured with `parity.py pick` on near-nadir
DJI frames (`v36_01732`, `v36_02883` for the bridge courtyard; `v36_00771`, `v36_00381` for the main one) and
checked with parity panels after each rebuild.
- **Bridge courtyard:** bushes now follow the east, north and south walls. The brick path ends in a brick pad with
  four benches on three sides. Two picnic tables, not one. The two trees by the bridge are 7 m crowns.
- **Main courtyard:** five 2.7 m blue benches in two diagonal rows (was three 2.0 m ones). The take-off stage is
  painted blue. The cubby tree is 6 m, not 8 m, and the ring path around it is gone: the footage shows plain plaza.
  The west side is a mulch strip (kerb at plan x = -6.2) with two young trees; the pergola moved to (-8.0, 13.2).
- **Not in the footage:** the hi-top table by the take-off spot. It stays where the pilot described it.
- **No prop yet:** the low timber platform at (-7.1, 9.7) and the deck under the pergola.
- **Use DJI frames for `pick`.** Picks from the FPV clip at shallow angles land 1-2 m off in the bridge courtyard:
  the FPV part of the joint model sits at a slightly different height than the DJI part there.
- `parity.py` had the plan rotation sign flipped in its first commit (labels and `--near` only; renders were right).

## Photo parity check (2026-12-04)

Earlier previews were free-camera Blender renders with nothing beside them, so wrong placements and scan junk
only showed up in game. `scripts/parity.py` renders `build/hoggard.blend` through the solved COLMAP camera of
real frames (`work/dense/sparse` + `work/align.json`, undistorted pinhole views) and writes real | level |
edge-overlay panels to `work/parity/`.
- `parity.py all --n=12` samples the flights; `--near=x,y[,radius]` (plan metres) picks the frames looking at one
  spot; `parity.py pick <frame> u,v` casts a frame pixel onto the level and prints plan x,y for prop placement.
- It checks geometry and placement only. The game's lighting and collisions still need a flight.
- First run found the Meshy props exporting `emissiveFactor [1,1,1]`: dropping the black emission map left the
  socket at white, strength 1. `assemble_level.py` now sets the strength to 0.

## Artifact cleanup (2026-12-04, after the first in-game flight of v3_dressed)

The pilot's flight clip showed scan junk everywhere. These changes are generic, so they carry to the reshoot:

- **Main-courtyard plaza:** the scan floor and everything up to 6 m (shards, a scanned person, the smeared
  tree) are cleared 1 m in from the walls. A concrete surface (`assets/textures/plaza_concrete.jpg`, from Meshy,
  8 m tile) is draped on the lidar ground in its place; `drape: True` ground patches are triangulated by
  `scrub_scan.drape_mesh`.
- **Plaza details:**
  - The planting strip along the west building is cleared and replaced with modelled bushes and a tree, placed
    on the lidar canopy.
  - The take-off stage is a 0.3 m slab (`raise` on a ground patch).
  - The raised dais with steps (plan x > 1, y 19..30), the covered walkway (x > 12) and the pergola deck keep
    their scan.
- **`above_lidar_top`:** scan more than 1 m above the highest lidar return within 1 m (and more than 2 m above
  the ground) is dropped, about 20k faces. Disable with `SCRUB_NO_LIDAR_TOP=1`.
- **`roof_interior`:** scan roof surface inside the lidar building outlines, more than 0.5 m in from the edge
  and within 1.5 m of the lidar roof, is dropped, about 280k faces. The stub building roofs, textured with the
  ortho photo, show instead. Disable with `SCRUB_KEEP_ROOFS=1`.
- **Size and install:** the build is 95 MB, installed as `custom_maps/hoggard_v3_dressed/`. Previews were rendered to
  `work/preview3_cleanup/` (not in the repo).
- **Still scanned:**
  - building walls and the eave edge band;
  - the covered walkway and the bridge underside;
  - the passage behind the stage;
  - the alleys.

  These need better coverage, so they are on the reshoot shot list.

## v3 build (2026-12-04, installed side by side as `custom_maps/hoggard_v3/`)

Fixes v2's miniature campus by putting the DJI clip where it belongs. Joint frame and `work/align.json` are unchanged.
- Georeference v36 on its own: `GEOREG_DIR=work/georeg_v36 GEOREG_SKIP=v1,i8989 scripts/georeg_learned.sh
  work/dense2_sparse_txt work/georeg_v36/align_v36.json`. This gives 19.49 m/unit (the joint model has 3.05).
  ICP onto the v1 cloud + DTM (`refine_align_icp.py`) settles at 19.35 m/unit, 0.14 m median.
- `scripts/fix_clip_scale.py work/dense2_sparse_txt_v2bad work/dense2_sparse_txt work/align.json
  work/georeg_v36/align_v36_icp.json v36 --drop i8989` re-poses the v36 cameras (and its own points) in the
  joint frame. v1 poses are bit-identical, so its depth maps on the GPU box stay valid; i8989 is dropped.
- Dense on a separate GPU box (a nightly COLMAP job; its cluster-specific wrapper is not in this repo). It
  redoes only the v36 maps; v36 was thinned to every 2nd frame (701 views) with `scripts/colmap_subset_txt.py` to fit the
  night. Fusion gave 13.5 M points.
  - Push BIN, not TXT (`scripts/colmap_txt_to_bin.py`). COLMAP 4.2/4.3 abort reading their own TXT models.
  - PatchMatch needs every `__auto__` source in the model to have maps, so thin the *model*, not just the cfgs.
    A missing dependency crashed the 2-worker geometric pass with a double free.
- Local: mesh 4.79 M faces (`MIN_PT_DIST=5`) -> two 8K texture pages; scrub; env; assemble `--name=hoggard_v3`.
  `hoggard_v3.glb` is 97 MB.
  - Picnic tables: `SCRUB_TABLES_FROM=work/scrub_v1/props.json` reuses the 5 v1 placements, re-grounded on the
    new floor. Colour detection now merges them with sky-blue DJI patches and found HVAC units on a roof.
    Detection also requires ground within 0.8 m of the DTM now.
- The DJI clip adds the north block's roofs, the inner grass courtyard and walls around the breezeway.
- Known issues:
  - A ~0.3 m floor step just ahead of spawn (FPV and DJI ground surfaces overlap).
  - Courtyard trees and roof edges mesh as draped sheets.
  - Stub building walls still cut some scan walls.
- Previews: `work/preview3/` (incl. `v2_miniature.png`). v2 artefacts: `work/dense_v2bad/`,
  `work/dense2_sparse_txt_v2bad/`, `work/scrub_v2bad/`.

## v2 build (2026-12-03, installed side by side as `custom_maps/hoggard_v2/`)

- Joint model v1 + v36 (DJI 4K) + i8989 (iPhone): 2017/2020 frames (0.90 px). Dense on a separate GPU box: 22.2 M
  fused points -> mesh at `MIN_PT_DIST=5` (7.45 M faces, 11.9 GB peak) -> 1.84 M textured faces, three 8K pages
  (TextureMesh peak 21 GB). `hoggard_v2.glb` 131 MB.
- Georef: ortho fit 3.06 m/unit, 0.90 m RMS, then ICP onto the v1 cloud + lidar ground (`work/align.json`,
  `"model": work/dense2_sparse_txt`). Most 10 m cells within +-0.15 m of the reference.
- **Broken: "level in a level".** The joint model registered the v36 DJI clip as a ~1:6.3 miniature (cameras
  in a 6x5 m patch beside spawn) and collapsed i8989 to one point, so v2 contains a whole miniature campus at
  the spawn. The "sky-blue ceiling patches" were its roofs. See the v3 notes for the fix (per-clip georef +
  `scripts/fix_clip_scale.py`). Check any joint model with a per-clip camera-extent printout before dense.
  The v1 install spawned inside the blue picnic table; v2 spawns on clear floor.
- v1 kept as `custom_maps/hoggard/` (also `work/hoggard_v1_build.glb`, `work/align_v1.json`, `work/dense_v1/`).

## v1 build (2026-12-01)

- Scan: 568/598 frames registered (0.70 px), 4.5 M fused points → 1.17 M-face textured mesh (one 8K atlas).
- Georeferencing: scale 28.78 m/unit, 605 inlier 3D pairs, 0.92 m RMS; model "up" lands within 1.5° of
  true vertical (not constrained by the fit, so an independent check). Median flight height 2.9 m.
- `hoggard.glb` 88 MB (78 MB before the horizon ring), 134 nodes. Take-off is in the west courtyard (blue picnic tables), local (-40.7, 1.0).
- Stub buildings are carved wherever the drone actually flew below their roof (breezeway/canopies),
  and lidar stand-in trees are dropped where the scan has real ones.

## Adding more footage (eye-level detail)

What makes good extra video for this pipeline:
- Fly or walk slowly (about 2 m/s), with smooth moves. Pure yaw spins in place add nothing, because
  depth needs sideways motion. Use a fast shutter (1/500 s or faster) and lock exposure and white
  balance if the camera allows it. Keep EIS/RockSteady off on the drone. A phone walked at eye level
  at 4K is also fine: COLMAP gives each video its own camera model.
- Do eye-level passes (1-3 m) along every wall at two distances, aimed about 45 degrees left and
  then right. Add orbits around the stairs, tables, columns and trees.
- Start or end each clip somewhere the first video already covers, so it registers into the same
  model. Close loops back to where you started. Overcast or similar light matches best.

To ingest a clip:
1. Extract its frames with a per-video prefix, so the names don't collide with `f_*`.
2. Add the frames to `work/images`. Extract features for them as a new camera.
3. Run `sequential_matcher` and `vocab_tree_matcher`, then `image_registrator` into
   `work/colmap/final` and `bundle_adjuster`.
4. Re-run `recon_dense.sh` (delete `work/dense` first).
5. Re-run `georeg_learned.sh`, then `assemble_level.py`.

## Notes / gotchas

- Earth Engine was not needed: the same layers come straight from USGS (3DEP ImageServer) and
  AWS (`dataforgood-fb-data` canopy height COGs, read by window). Earth Engine calls need `ee.Initialize(project=...)` with a Cloud project that has the Earth Engine API
  enabled.

- Georeferencing approaches that did NOT work here (kept for reference): `align_to_lidar.py` (brute-force
  lidar edge/height scoring: scale collapses to the search bound), `register_frames.py` (plain SIFT
  frame↔ortho: sunset FPV vs winter ortho has too few inliers), `register_ortho.py` (sparse-cloud render).
- OpenMVS 2.4 seam leveling turned most texture patches black on this scene; it is disabled.
- The Zone ignores `KHR_materials_unlit` and lights every custom material with its own sun and sky,
  so photo textures came out washed-out and blue. The export scales the scan and ortho textures to 70%
  and warms them slightly (`--grade=0.70`, chosen in-game from 0.55/0.70/0.85; source
  `materials2/custom_material/custom_material.gdshader` in thezone.pck).

- COLMAP 4 marks every fisheye pair degenerate without a focal prior (`scripts/set_camera_prior.py`);
  the O4 Pro calibrated to f ≈ 548 px, k1..k4 ≈ 0.15, 0.13, -0.06, -0.01 at 1440x1080.
- The 2020 NC lidar is classified only ground/unclassified; buildings vs trees are split by the
  multi-return fraction (`scripts/lidar_grid.py`).
- The Zone gives every mesh a trimesh collider; keep triangle counts sane (official maps are 61-166 MB).
- `scripts/pck_tool.py` + `scripts/gdc_strings.py` read the game's `.pck` to confirm loader behaviour
  (custom materials keep embedded textures; `z_<name>` maps to built-in PBR).
