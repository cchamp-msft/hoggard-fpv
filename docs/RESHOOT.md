# Weekend reshoot: shot list

The current level (v3, dressed) came from one FPV clip, one DJI clip and a few phone frames. A test flight in the
sim showed where the scan falls apart. Almost every bad spot is somewhere the cameras saw only from one side or
from far away. This list targets those spots. Anything already replaced by modelled props or clean surfaces
doesn't need more footage.

## Priorities

Fly in this order, so a short session still pays off.

| # | Area | Problem in the sim | What to fly |
|---|------|--------------------|-------------|
| 1 | **Covered walkway** along the east side of the main courtyard | columns melt into blobs; the ceiling is a dark smear | Fly through slowly at 1.5–2 m, both directions. Then fly two passes 2–3 m outside the columns, camera yawed 45° in toward the walkway: one pass heading north, one heading south. |
| 2 | **The bridge** (elevated walkway between the courtyards), its stairs and its railing | underside is tattered; the railing scans as wavy sheets; the stairs are mush | Fly passes along both sides at deck height (about 4 m) and at 1.5 m below it, camera 45° toward the bridge. Fly under it slowly. Do a slow orbit around each stair run. |
| 3 | **Roof edges and eaves** around both courtyards | jagged "curtains" hang off every roof edge; many crashes were into these | Fly a slow lap at about roof height (8–9 m), 5–8 m out from the walls, camera tilted down about 30°. Repeat at about 4 m with the camera level. |
| 4 | **Building walls**, mainly the north and west faces of the main courtyard and the walls around the bridge courtyard | blotchy; holes; stand-in walls show through | Fly eye-level passes (1.5–3 m) along every wall at two distances (about 3 m and 8 m). On each pass the camera is yawed 45° toward the wall: once heading one way along it, once heading back. |
| 5 | **Passage behind the take-off stage** (under the building) | all scan noise | Fly through slowly, both directions, at 1.5 m. |
| 6 | **Alleys** between the buildings, especially the gap off the west side of the main courtyard | smeared scan over a blurry aerial photo | Fly through at 2 m, both directions. Where it's safe, fly a second pass hugging each wall. |
| 7 | **Top-down reference** | used to place props and to georeference | Hover straight down (nadir) over each courtyard at about 30 m for 5 s. Take a still too. |

## How to fly it

- **Slow and smooth.** About 2 m/s, gentle turns. Depth comes from sideways motion, so spinning in place adds
  nothing.
- **Overlap.** Start and end every clip somewhere already covered: the take-off stage, or the middle of the main
  courtyard. Close loops back to where you started. This is what lets new clips register into the same model.
- **Camera:** 4K if you can, shutter 1/500 s or faster, exposure and white balance locked, EIS/RockSteady
  **off** on the drone. Frame rate doesn't matter much; we sample frames.
- **Light:** overcast is best. If it's sunny, shoot all clips within about an hour of each other so the shadows
  match.
- **People:** keep them out of frame where you can. Anyone standing still becomes a blob in the scan (there's
  one in the current plaza).
- **Osmo 360:** fine on the FPV craft. Record the full 360 (not reframed); we'll cut it into several flat views
  per frame. Keep the craft level. Banked turns tilt the horizon, and the stitch line sits on the horizontal
  plane anyway. Slow passes count more than speed here too.
- **Avata 2 / O4 Pro:** EIS off, widest FOV. The current calibration (f ≈ 548 px at 1440x1080) is for the O4 Pro.
  A different camera just gets its own calibration.

## Measurements and photos (ground crew)

These turn props from guesses into the real thing. A tape measure and a phone are enough:

- **Furniture:** for each of the 3 blue slab benches, the blue hi-top table by the take-off spot, the pergola
  (post spacing, height, beam length), the picnic table and the park bench in the bridge courtyard: length,
  width, height, plus a photo from the front and one from about 45°.
- **Take-off stage:** footprint and height, and where the handrail runs.
- **Dais:** the raised area with steps at the north end of the main courtyard: footprint, step height, number of
  steps.
- **Trees:** one photo of each courtyard tree from a distance, showing the whole tree, so the models can match its
  shape and size.
- **The real positions:** walk the bridge courtyard and check the sketch in `scripts/courtyard_layout.py`.
  Pacing distances from the bridge and the walls is plenty.

## Not needed

- The main-courtyard floor and the bridge-courtyard lawn: both are replaced with clean modelled surfaces.
- Roof tops: the lidar and aerial photo cover them.
- Anything beyond the school grounds: the lidar and elevation data cover it, out to 5 km.

## After the shoot

Drop the clips in `incoming/` (gitignored). Processing is in `docs/BUILD_NOTES.md` under "Adding more footage".
The courtyard layout is stored in map coordinates, not tied to the scan, so it survives the rebuild. The props
re-settle on the new floor automatically.
