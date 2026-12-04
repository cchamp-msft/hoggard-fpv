# Custom geometry in the installed FPV sims

Research date: 2026-12-01. Sources: official docs and patch notes, community repos, YouTube transcripts, and read-only inspection of the local Steam installs.
Labels: **[verified-local]** = checked in the files on this machine. **[doc]** = official documentation or patch notes. **[community]** = third-party repo or post. **[unverified]** = inferred or not confirmed.

## Summary

| Sim | Engine (local build) | Custom geometry import | Route |
|---|---|---|---|
| The Zone FPV | Godot (the exe reports `v4.7.2.stable`) | **Yes (official)** | Blender, exported to `.glb`, dropped in `custom_maps/`, in-game upload |
| Uncrashed | UE 4.27, cooked | **No.** Partial at best | In-game editor places built-in assets only. Custom images only as stickers. An unofficial UE mod exists but is unreleased |
| Liftoff | Unity 2022.3.62 (Mono) | **No officially. Partial with an unofficial mod** | Track Builder uses built-in props only. A BepInEx mod (`liftoff_maps`) loads a textured OBJ scan into The Drawing Board |
| Liftoff: Micro Drones | Unity 2022.3.62 | **No** | Track editor with built-in props only. No Workshop maps |
| TRYP FPV | UE5 (custom build, IoStore paks) | **No** (map editor announced, not shipped) | None today |
| FPV Labs | UE 5.7 (single IoStore pak) | **No** | Handcrafted maps only. Nothing on the roadmap |

---

## 1. The Zone FPV (Godot), Steam app 3491280

**Verdict: Custom geometry import: Yes.** Any glTF you can export from Blender loads as a map, and maps can be uploaded and shared in-game.

### Official workflow ([wiki.thezonefpv.com/custom_maps.html](https://wiki.thezonefpv.com/custom_maps.html)) [doc]
1. Install Blender. Copy `<install>/custom_map_blender_template/` **out of** the Steam folder, because updates overwrite it. Open `template.blend`.
2. Build the map. Template materials look bad in Blender, but the game swaps in its own textures at load.
3. Export with **File > Export > glTF**, keeping the default settings, as a **`.glb`**.
4. Save it as `<install>/custom_maps/<name>/<name>.glb`. **The file name must equal the folder name.** The wiki and every community tool agree on this pattern. Our earlier note said `map.glb`, but that name is only used by the official maps in `maps2/maps/<id>/map.glb`. [doc] [community]
5. Start the game and open **Play Offline**. The map appears as a custom map.
6. To upload, click **Upload** and pick a name. Names are unique, and the first uploader owns a name. Others join by typing the same name (without the `-123` version suffix) on the **Custom lobby** screen. Uploaded maps work in online multiplayer.
7. The developer can promote high-quality maps to "official" maps in the main Play list.
8. The "Blender Basics" page just says "Coming soon": ask in Discord `#custom-map-help` ([discord.gg/zEukmHJD2U](https://discord.gg/zEukmHJD2U)).

Developer video: ["Totally unbiased review of my own FPV Sim (The Zone)"](https://www.youtube.com/watch?v=QMZ96uEdTek). Community custom maps are flown at [10:43](https://www.youtube.com/watch?v=QMZ96uEdTek&t=643s) and [12:25](https://www.youtube.com/watch?v=QMZ96uEdTek&t=745s). At [22:17](https://www.youtube.com/watch?v=QMZ96uEdTek&t=1337s) the developer says: "Anything you can build in Blender and export as glTF can be imported into the game. There's a little tutorial on my website."

Patch-note history [doc]: 2025-07-29 "experimental custom map support". 2025-10-17 "Custom maps v0.2": upload, sharing, multiplayer, and the Blender template. 2025-11-01 "Fixed shadows toggle for custom maps". 2026-10-18 "Custom maps can get lighting v3 now", plus favorites and a new upload UI.

### Conventions found in files (not in the official docs)
- **`z_` material prefix** [verified-local]: `template.blend` holds 13 mesh objects and **382 materials, all named `z_*`** (for example `z_rough-brick1`, `z_white-brick-wall`, `z_rusted-steel`). The game replaces a material **by name** with its own texture. The community repo [lightheaded/the-zone-fpv-maps](https://github.com/lightheaded/the-zone-fpv-maps/blob/main/docs/the-zone-format.md) confirmed this in game (probe 4).
- **Materials without a `z_` name keep their glTF texture** [community, flown in game]. An embedded 8192 px JPEG orthophoto and small embedded PNGs both showed up in game. One catch: a base color written into the wrong color space showed up pink, so export sRGB textures correctly. **This is the path for our photogrammetry textures.**
- **Collision** [community]: the author of [The-Zone-FPV-mods](https://github.com/CHXZAVARKA/The-Zone-FPV-mods/blob/main/examples/glb_anim/README.md) read the game's `custommaps/handler/custom_map_root.gd` and states that "the game gives every mesh a collider". There is no separate collision mesh step: **every visible mesh is solid**.
- **`-col` suffix** [verified-local, behavior unverified]: official map 1's `map.glb` has Godot-style `-col` nodes, such as `*-col_col` (75 nodes) and `*-col_001_col`. Official maps go through Godot's editor import, which honors these suffixes. **Whether the runtime custom-map loader honors `-col` / `-colonly` is unconfirmed** (lightheaded probe 6 is still open). I found **no evidence of a `-collider` suffix**. Assume every mesh collides, and test any invisible-collider trick yourself.
- **`manifest.json`** [verified-local for official maps only]: the official maps carry these keys:
  - `spawn_point`: 9 floats, `[x, y, z, rot_x, rot_y, rot_z, scale_x, scale_y, scale_z]`, Godot Y-up, rotation in radians. Example: map 3 is `[0.41, 1.68, 12.23, 0, -1.533, 0, 1, 1, 1]`.
  - `skybox`: `{sky_rotation}`.
  - `lighting_variations`: `{<name>: {skybox: {skybox_name, sky_rotation, energy}, camera_ev_offset}}`. Skybox names seen: `cloudy_sunny`, `industrial_sunset`.
  - `baked`: `true`.
  - `assets`: placed props, for example `{type:"custom", custom_type:"spray_can", transform:[9 floats]}`.

  **No public doc says the game reads a manifest from `custom_maps/<name>/`.** lightheaded marks this "open, do not build on it". Without a manifest, the drone **spawns at the origin, on the ground, camera facing north (-Z)** [community, flown]. **Practical rule: put the world origin where you want to take off, with Y=0 on the ground there.**
- **Lighting/bake** [verified-local]: official maps ship `baked_<lighting>_<quality>/` lightmap folders, `materials_{potato,low,medium,high}.json` (lightmap means keyed by `zlms-<size>`), and `occluder.bin`. Node names end in `-128` / `-256` / ... `-4096`, which looks like the per-object lightmap resolution. Custom maps cannot supply these themselves, so **expect flat, unbaked lighting**. The "lighting v3 for custom maps" note (2026-10) suggests the developer can bake featured maps [unverified]. A practical answer is to bake light into the photogrammetry albedo, which already contains real lighting.
- **Scale/axes** [community]: 1 Blender unit = 1 m. glTF Y-up. lightheaded used X east, Y up, Z south.

### Size references
- Official maps [verified-local]: 1 = 148 MB, 2 = 110 MB, 3 = 87 MB, 4 = 61 MB, plaza = 166 MB, at about 1-1.8 M triangles and up to 3,300 nodes.
- Community maps [community, flown]: a 126 MB, 2.87 M-triangle, 9x9 km city map loads. 1 km² tiles of 23-27 MB with an 8192 px ground texture load in a few seconds.
- They chunk large terrain into 1500 m cells, so frustum culling works.
- **Our 50-300 MB target**: up to about 170 MB is inside what the game ships. 300 MB is untested.
- **Upload size limit: not documented anywhere I found** [unverified]. Ask in `#custom-map-help`.

### Directly relevant prior art
[lightheaded/the-zone-fpv-maps](https://github.com/lightheaded/the-zone-fpv-maps) is a Python/trimesh pipeline that turns open geodata **plus a DJI Terra photogrammetry mesh** into a Zone `.glb`. Things worth copying from its [decision log](https://github.com/lightheaded/the-zone-fpv-maps/blob/main/docs/decisions.md):
- Choose the survey mesh by geometric error.
- Register the survey height against a DEM, using the peak of the height difference, not the mean.
- Sink the filler terrain 0.5 m under the scan.
- Chunk the terrain.
- Use `z_` materials for extruded building walls and roofs.

Other community evidence: a [Reddit thread](https://www.reddit.com/r/fpv/comments/1rig31h/found_a_way_to_import_minecraft_saves_to_the_zone/) shows a raw OBJ-to-glb Minecraft import and Unity VRChat world exports loading fine. The `zonemods` loader in [The-Zone-FPV-mods](https://github.com/CHXZAVARKA/The-Zone-FPV-mods) adds glTF animation playback, and its moving meshes keep their colliders.

---

## 2. Uncrashed (UE 4.27 cooked), Steam app 1682970

**Verdict: Custom geometry import: No (Partial).** The Environment & Track Editor only places **built-in assets** on a **built-in base landscape**. The only user-supplied content is images, as stickers/decals.

### How the editor works
- The editor launched on 2024-06-05 ("Environment & Track Editor"; trailer [FUo5vAgkB3g](https://www.youtube.com/watch?v=FUo5vAgkB3g)). Later additions [doc]:
  - 2024-12: wall blocks.
  - 2025-04 (2.4): grouping (Ctrl-G), groups shareable on the Workshop as "blocks", and a texture bar to restyle objects.
  - 2025-07: object dimension display and copy/paste.
  - 2025-11 (2.5): **Stickers "including support for custom images"**, customizable lighting, and new objects.
  - 2026-03: grid net asset.
- Official tutorial ["UNCRASHED: Map editor basics"](https://www.youtube.com/watch?v=MMTZjFDlAyg) [doc]:
  - Move with WASD, Shift/Space and right-drag. There are orbit and free camera modes.
  - Pick an asset from the library and place it. R rotates, and R + wheel rotates in finer steps.
  - Key 1 is select/translate. Ctrl+click multi-selects. Alt+drag duplicates.
  - Grid snapping is toggled with G. Turn off "surface alignment" to place freely ([1:28](https://www.youtube.com/watch?v=MMTZjFDlAyg&t=88s)).
  - The start flag sets the spawn. Play tests the map.
  - **Save** ([3:11](https://www.youtube.com/watch?v=MMTZjFDlAyg&t=191s)); the thumbnail is your current view.
  - **Cloud icon, then Upload** to the Steam Workshop ([3:34](https://www.youtube.com/watch?v=MMTZjFDlAyg&t=214s)). Others subscribe and can fly the map in multiplayer.
- Community walkthrough ["Building a basic track"](https://www.youtube.com/watch?v=XUSpX1cec4k):
  - Keys 1/2/3 are move/rotate/scale, with an eraser tool. T + wheel scales.
  - Object categories: trees, tiles, buildings, skyscrapers, drivable cars, pop-able balloons.
  - Weather and time presets.
  - Workshop "blocks" can be reused as asset groups.
  - Stickers.

### What a map actually is (reverse engineered by [noodlemctwoodle/Uncrashed-Maps](https://github.com/noodlemctwoodle/Uncrashed-Maps)) [community]
- A map is a folder `MapEditor/User/<Name>/` containing:
  - `<Name>.json`: the map.
  - `<Name>.info`: `Name`, `BaseMapRow`, `CreatorSteamID`, `CreationTimeUnix`, `Track`.
  - `Thumbnail.jpg`.
  - an optional `Decals/` folder.

  The folder sits under the per-user Uncrashed data folder `.../Uncrashed/<SteamID64>/`. On this PC that is `%APPDATA%\Uncrashed\<SteamID64>\` [verified-local], which already has `Drone/`, `OSD/` and `Race/`. `MapEditor\` should appear after the first save [unverified]. The folder syncs through Steam Cloud.
- The JSON top-level keys:
  - `S_AssetsTransform`: a list of `{Rname, Transform[], UniqueGroupTag[]}`. `Rname` is a row in the game's `DT_MapEditorAssets` DataTable (about 804 rows: cubes, cylinders, floors, walls, ground tiles, water, buildings, and so on).
  - `BaseMapRow`: `BaseBoard`, `BaseLandscape`, `BaseLandscape02..04`, `MountainOpen`, ...
  - `WeatherIndex`.
  - `Race`: `CheckPoints`, `StartTransform`, `Laps`, `Spoints`.
  - `CamLoc`.
  - `CustomWeather`: `timeOfDay`, `northyaw`.
- Transforms are `{Rotation: quaternion XYZW, Translation: cm, Scale3D}`.
- Decals are PNGs in `MapEditor/UserDecals/`.
- The terrain **cannot be dug**. You pick one of a few fixed base landscapes.
- Scale is not a problem: generated maps with 26,000-92,000 instances load.

### Can we replicate it / get our courtyard in?
- **Inside Uncrashed**, we can only *approximate* the school, the same way the NYC/Central Park generators do:
  1. Get the footprints and heights from our GIS data.
  2. Turn them into scaled built-in cubes, walls and floors in the map JSON.
  3. Pick a flat base landscape.
  4. Add photo stickers/decals for facades (custom PNGs).
  5. Publish to the Workshop.

  The photogrammetry mesh **cannot** be used. An in-game tool, [mkuehn94/uncrashed-editor-mcp](https://github.com/mkuehn94/uncrashed-editor-mcp), drives the editor through an injected DLL; it is Linux/Proton-first and unofficial.
- An **unofficial UE4 mod** that loads converted custom 3D maps (Dust2) was shown in this [Reddit post](https://www.reddit.com/r/fpv/comments/1xl5vkz/uncrashed_custom_3d_models_and_textures/) (2026-11). The author says it is "a map conversion tool and a mod to load the converted maps", and that the Workshop is not possible. **It is not public** [unverified].
- **Replicating the *design* in our own tooling** is straightforward: a JSON scene of (asset id, transform) over a fixed base, with race checkpoints and weather. The Zone's approach (one glb plus an optional manifest) is the simpler target for us.

---

## 3. Liftoff (Unity 2022.3.62, Mono), Steam app 410340

**Verdict: Custom geometry import: No officially. Partial with an unofficial mod.**
- **Official route** [doc]: the Track Builder places built-in props and gates in the fixed environments, and the Workshop shares tracks, races and drones. A developer said in 2022 that "it's currently not possible to allow players to create entire custom levels because of technical restrictions" and "it isn't as simple as drag and dropping levels into the game" ([Steam thread](https://steamcommunity.com/app/410340/discussions/0/3279193518786981384)). Nothing in the patch notes since then adds environment import.
- **Unofficial route** [community]: [hronecviktor/liftoff_maps](https://github.com/hronecviktor/liftoff_maps) is a BepInEx 5 plugin. Tested on Liftoff 1.7.6 (Unity 2022.3.62f3), Linux. Windows is described but untested. It works like this:
  - **Input:** a single-texture, triangulated **OBJ** in metres with local coordinates. Z-up by default; use `--up y` for Blender exports. Tested with a 1.1 GB, 10 M-triangle OBJ and an 8192 px texture.
  - **Conversion:** `tools/convert_scan.py` writes a chunked `.lmap` with decimated render and collision meshes (`--render-ratio 0.12`, `--collision-ratio 0.02`, 25 m chunks).
  - **Build:** the plugin is built with .NET 8 against your own game DLLs.
  - **Install:** copy BepInEx and the plugin into the game folder. On Windows no launch option is needed.
  - **In game:** the plugin replaces **The Drawing Board** free-flight level with the scan. Colliders are tagged as the game's ground, and the drone spawns at the scan center.
  - **Limits:** the game shows an "External game modifications" notice and pauses leaderboards. **Single-player free flight only. Do not join multiplayer.** It cannot be shared through the Workshop: your friend would have to install the mod and the map file.
  - **Fit for us:** it needs a **single-texture** export of our mesh. Multi-UDIM/atlas exports are not supported.
- **Liftoff: Micro Drones** (app 1432320) has a track editor and built-in props, and no Workshop maps ([Reddit](https://www.reddit.com/r/fpv/comments/1ko6rys/maps_for_liftoff_microdrones/)). No known mod. Same Unity version, so the liftoff_maps approach could probably be ported [unverified].

---

## 4. TRYP FPV (UE5), Steam app 1881200, and FPV Labs (UE 5.7), Steam app 4038160

**TRYP FPV verdict: Custom geometry import: No.**
- Its own spots are photogrammetry scans of real places ("Real life spots scanned and then imported in 3d", 2024-12 notes).
- A **Map Editor "to create and share your own spots"** has been on the roadmap since 2024. It was listed again in 2026-06 as an upcoming feature. The 2026-11-27 open beta (physics, multiplayer, drone editor) does **not** mention it [doc].
- There is no Workshop and no mod kit. The build uses UE5 IoStore paks, and the exe reports a custom engine changelist (`UE5-CL-0`) [verified-local]. Pak modding would need the exact engine version and is unsupported.
- Discord: [discord.com/invite/tryp-fpv-927622028108890242](https://discord.com/invite/tryp-fpv-927622028108890242).

**FPV Labs verdict: Custom geometry import: No.**
- Early access since 2026-05, made by a two-person team. "Handcrafted maps" (Chemical Plant Bando, Costa Roja). "Community Presets" share drone setups only.
- No editor, Workshop or mod support is announced [doc].
- The local build is UE 5.7 (`++UE5+Release-5.7`) with one 7 GB IoStore container [verified-local].

---

## Most important constraints
- **The Zone:** the map is *one* `.glb` at `custom_maps/<name>/<name>.glb`, and **every mesh becomes a collider**. So:
  - Decimate and chunk the photogrammetry mesh for both rendering and physics (there is no separate low-poly collider path we can rely on).
  - Put the takeoff point at the origin, on the ground, with -Z north. A custom `manifest.json` spawn is unverified.
  - Expect unbaked lighting; real light baked into the photo textures helps.
- **Uncrashed:** it **cannot load our mesh at all**. A map is only a JSON list of the game's ~804 built-in assets placed on a fixed base landscape. The courtyard can only be approximated with scaled primitives plus photo stickers/decals.
