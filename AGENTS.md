# AGENTS.md

Guidance for coding agents (and humans) working in this repo. Read it before changing anything.

## 1. Get the large files first (Git LFS)

Every `.glb`, `.png`, `.jpg`, `.npz` and `.npy` file is stored with [Git LFS](https://git-lfs.com) (see
`.gitattributes`). Without LFS those paths are ~130-byte text pointers. Nothing builds or loads from pointers,
and the errors don't say why: Blender fails to import, numpy can't load the file, or the game shows an empty map.

One-time setup per machine:

1. Install Git LFS: <https://git-lfs.com>, or GitHub's guide
   <https://docs.github.com/en/repositories/working-with-files/managing-large-files/installing-git-large-file-storage>.
   Git for Windows already includes it.
2. Run `git lfs install` once per user account. This adds the LFS filters to your git config.

Then:

```bash
git clone https://github.com/cchamp-msft/hoggard-fpv.git   # LFS files download during checkout
# already cloned without LFS?
git lfs pull
# check: '*' = real file present, '-' = still a pointer
git lfs ls-files
```

The full clone is about 1 GB. To grab only part of it:

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/cchamp-msft/hoggard-fpv.git
git lfs pull --include="maps/hoggard_v3_dressed/*"
```

Quick pointer test: `head -c 40 <file>`. A file that starts with `version https://git-lfs` hasn't been pulled.

## 2. What this repo is

A custom map of John T. Hoggard High School's courtyards for The Zone FPV, built from drone photogrammetry,
public lidar and aerial imagery, and hand-placed props. Start with `README.md`. `docs/BUILD_NOTES.md` is the
detailed build log, including what failed and why.

| Path | Role |
|------|------|
| `maps/<name>/` | shipped, playable maps (`<name>.glb` + `manifest.json`; the folder name must match the `.glb`) |
| `scripts/courtyard_layout.py` | the authored layout: props, paths, ground patches, clear zones, modelled structures (`SOLIDS`) |
| `scripts/scrub_scan.py` | cleans the scan and grounds the props |
| `scripts/build_env_data.py`, `scripts/build_fences.py` | terrain, stand-in buildings, trees, fences, written to `work/env/` |
| `scripts/blender/assemble_level.py` | Blender assembly and glTF export |
| `assets/props/<kind>.glb` | prop models: `<kind>` in the layout means `assets/props/<kind>.glb` |
| `work/dense/`, `work/*.json`, `work/flight_path.npz`, `gis/` | the modding kit: inputs that would otherwise need the raw footage |

## 3. Build and verify

Requirements: Python 3.12 in `.venv` (install line in `README.md`), Blender 5.1, run headless.

```bash
BLENDER="C:/Program Files/Blender Foundation/Blender 5.1/blender.exe"   # adjust per OS
PY=.venv/Scripts/python.exe                                             # .venv/bin/python on macOS/Linux
# once per fresh clone
$PY scripts/build_env_data.py && $PY scripts/build_fences.py
"$BLENDER" --background --factory-startup --python scripts/blender/assemble_level.py -- "$(pwd)" --dump-scan
# after each layout change
$PY scripts/courtyard_layout.py && $PY scripts/scrub_scan.py && $PY scripts/build_env_data.py
"$BLENDER" --background --factory-startup --python scripts/blender/assemble_level.py -- "$(pwd)" --name=my_hoggard
```

- The output goes to `build/the_zone/my_hoggard/`, which is gitignored. Test in game by copying that folder to
  `<Steam>/steamapps/common/The Zone FPV/custom_maps/`.
- Don't claim a change works until this sequence has run to `export done`. Look at the result in game, or with
  a Blender render.
- There is no CI and no test suite. The build sequence above is the check.
- **Photo parity check:** `$PY scripts/parity.py all --n=12` renders `build/hoggard.blend` through the solved
  camera of real video frames and writes real | level | overlay panels to `work/parity/`. Look at the panels
  before calling a layout or scrub change done. `--near=x,y` (plan metres) picks the frames that look at one spot;
  `parity.py pick <frame> u,v` turns a pixel in a frame into plan x,y for placing a prop. A free-camera render
  with nothing next to it is not a check.
- On Windows, set `PYTHONUTF8=1` (or pass `encoding="utf-8"`) when a script rewrites text files. The default
  cp1252 codec mangles the non-ASCII characters in the docs.

## 4. Conventions

- **Coordinates:**
  - The layout is authored in *plan* metres: origin at the take-off point, +y along the take-off heading
    ("north" in the level).
  - `PLAN_FRAME` in `courtyard_layout.py` maps plan to the world frame. World is the lidar-referenced local frame
    the scan is aligned into.
  - Keep authored content in plan or world coordinates, never tied to scan vertex indices, so it survives a
    re-scan.
- **Scan cleanup:** prefer data-driven, generic rules (lidar surface model, lidar building outlines, layout zones)
  over hand-picked faces. New footage replaces the scan.
- **Props:** keep them reasonably light (the map loads every mesh with a triangle collider). Textures get cut to
  JPEG at 1–2K in assembly.
- **Shipping a map:** maintainers copy a verified build into `maps/<name>/`. Don't commit rebuilt `maps/` files
  in a PR unless asked; they are ~100 MB LFS objects.

## 5. Don't commit

- Raw footage or frames (`*.mp4`, `*.mov`, `work/frames*`, `work/images`). They can show people; new clips go in
  `incoming/` (gitignored).
- Personal details: names, emails, home or network addresses, machine-specific paths.
- `build/`, `.venv/`, `tools/`, logs, or `work/` intermediates beyond the modding kit (see `.gitignore`).
- Third-party assets whose licenses aren't compatible with CC BY-NC 4.0. Credit new data sources in `NOTICE.md`.

## 6. Licensing of what you add

Code under `scripts/` is MIT. Everything else (maps, scan, props, textures, layout) is CC BY-NC 4.0. Contributions
are accepted under the same license as the path they touch. See `LICENSE`, `LICENSE-CONTENT`, `NOTICE.md`.
