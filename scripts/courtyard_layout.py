"""Hand-authored courtyard dressing -> assets/layout/courtyard.json (world frame, i.e. the lidar/ortho-referenced
local frame the scan is aligned into, so the layout survives a re-shoot/re-reconstruction).

Authored in "plan" coordinates: metres, origin at the v1 take-off point (f_00002), +y = the take-off heading
("north" in the level), +x = right. PLAN_FRAME pins that frame to the world frame, so later spawn changes don't
move anything. Read positions off a top-down render with a grid (see README "Courtyard dressing").

Each prop: kind (assets/props/<kind>.glb), plan x/y, yaw (rad, plan frame, 0 = model's long axis along +x),
size (L, W, H) for furniture (one size per kind) or crown width/height (w, h) for plants (per item).
scrub_scan.py grounds every item on the scan floor, drops the scanned blob in its footprint, and applies the
`clear` zones (scanned trees/shrubs/furniture removed above `zmin` m over the floor).

Secondary ("bridge") courtyard, as sketched by the pilot 2026-12-04 (bridge at the bottom = west, so the top of the
sketch is east and its left is north):

    +-------------------------+
    | s  s s s  BB BB  s BB s |      s = shrub, B = bush, PT = picnic table, pb = park bench
    | s                     s |
    |                         |
    | B          ^    PB    B |
    |      PT   | |
    | s         | |         B |
    | s TRee    | |  TRee     |
    ===========================      (the bridge)
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "layout" / "courtyard.json"
sys.path.insert(0, str(Path(__file__).parent))
PLAN_FRAME = {"x": -40.8735056629227, "y": 1.1817448327285263, "yaw": 0.2701715121417022}   # work/spawn.json, v1

FURNITURE = {   # L, W, H (m)
    "bench_blue": (2.7, 1.0, 0.5),
    "hitop_table": (0.9, 0.9, 1.05),
    "pergola": (2.8, 1.6, 2.7),
    "park_bench": (1.8, 0.7, 0.85),
    "picnic_table_navy": (2.4, 1.7, 0.76),
}

# --- secondary courtyard: interior x 19..43.5 (bridge on the west), y 13..35 -----------------------------
X0, X1, Y0, Y1 = 19.0, 43.5, 13.0, 35.0
row = lambda r: X1 - r * (X1 - X0) / 8      # sketch rows 0 (top/east wall) .. 8 (bridge)
col = lambda c: Y1 - c * (Y1 - Y0) / 26     # sketch columns 0 (north wall) .. 26 (south wall)


def court2():
    """Bridge courtyard. Positions were read off the footage with `parity.py pick` (2026-12-04), mostly from the two
    near-nadir DJI frames v36_01732 and v36_02883; the pilot's sketch above gave the inventory."""
    p = []
    # big clipped bushes along the east wall, with small ones between
    p += [("bush", 43.4, y, 0.0, (2.2, 1.8)) for y in (21.0, 23.1, 25.1, 30.1, 33.3)]
    p += [("shrub", 43.8, 27.0, 0.0, (1.3, 1.0)), ("shrub", 41.5, 28.2, 0.0, (1.3, 1.0))]
    # dark hedge mass in the south-east corner and along the south wall
    p += [("bush", 42.2, 14.0, 0.0, (2.6, 1.9)), ("bush", 43.2, 16.2, 0.0, (2.0, 1.6)), ("bush", 43.3, 17.9, 0.0, (1.8, 1.5))]
    p += [("shrub", 35.2, 13.9, 0.0, (1.4, 1.1)), ("shrub", 38.7, 13.9, 0.0, (1.6, 1.2))]
    # north wall
    p += [("bush", x, 34.6, 0.0, (2.0, 1.7)) for x in (21.1, 23.6, 26.0)]
    p.append(("bush", 34.7, 35.0, 0.0, (2.2, 1.8)))
    # low round groundcover bed south of the brick pad
    p.append(("shrub", 32.3, 18.7, 0.0, (2.8, 0.6)))
    # brick pad at the east end of the path, benches on three sides (two end to end along its east edge)
    p.append(("park_bench", 30.0, 21.0, 0.0, None))
    p.append(("park_bench", 30.0, 25.6, math.pi, None))
    p.append(("park_bench", 31.3, 22.5, -math.pi / 2, None))
    p.append(("park_bench", 31.3, 24.4, -math.pi / 2, None))
    p.append(("picnic_table_navy", 36.6, 16.8, 0.0, None))
    p.append(("picnic_table_navy", 23.0, 26.5, 0.0, None))
    # the two trees by the bridge; crowns reach over the deck
    p.append(("tree_courtyard", 23.0, 17.5, 0.0, (7.5, 7.5)))
    p.append(("tree_courtyard", 21.6, 28.4, 1.3, (7.0, 7.0)))
    return p


def court1():
    """Main courtyard (take-off at the south end, looking north)."""
    return [
        # 5 low painted benches in two diagonal rows (positions and 2.7 m length from DJI frame v36_00771)
        ("bench_blue", 10.6, 12.1, 0.85, None),
        ("bench_blue", 7.3, 11.0, 0.85, None),
        ("bench_blue", 8.6, 7.2, 0.85, None),
        ("bench_blue", 4.9, 6.1, 0.85, None),
        ("bench_blue", 6.1, 2.4, 0.85, None),
        ("hitop_table", -3.5, 5.0, 0.3, None),
        ("tree_courtyard", -6.9, 3.3, 0.6, (3.2, 3.8)),     # two young trees at the kerb of the mulch strip (v36_00381)
        ("tree_courtyard", -7.7, 6.9, 1.9, (3.0, 3.5)),
        # planting strip along the west building (lidar canopy x -14..-6, y 3..18; the scan made a dark mass of it)
        ("bush", -12.0, 6.0, 0.0, (2.4, 1.9)),
        ("tree_courtyard", -12.0, 11.5, 2.2, (4.5, 5.5)),
        ("bush", -12.0, 17.0, 0.0, (2.2, 1.8)),      # by the take-off spot; never in the footage, placed by description
        ("pergola", -8.0, 13.2, 0.47, None),        # arbor over a low timber deck; a second timber platform sits at
                                                    # (-7.1, 9.7) with no prop yet
        ("tree_live_oak", -3.2, 31.8, 0.0, (6.0, 6.0)),   # the back cubby; plain plaza around it in the footage
        ("bush", -7.0, 38.8, 0.0, (2.4, 1.9)),            # bushes on its back side (tall scan cells there)
        ("bush", -4.3, 37.6, 0.0, (2.4, 1.9)),
        ("bush", -1.6, 36.2, 0.0, (2.2, 1.8)),
    ]


def court3():
    """Small enclosed courtyard inside the south block (plan x 34.6..44.4, y -21.8..-6.4, from the lidar). OSM draws
    the block as one solid roof; the lawn patch in GROUND cuts it open. Dressing is by the pilot's description."""
    return [
        ("picnic_table_navy", 41.9, -14.0, math.pi / 2, None),
        ("shrub", 36.0, -8.2, 0.0, (1.4, 1.1)), ("shrub", 36.1, -12.5, 0.0, (1.3, 1.0)),
        ("shrub", 43.2, -19.6, 0.0, (1.5, 1.1)), ("bush", 43.0, -8.6, 0.0, (2.0, 1.6)),
    ]


def ring(cx, cy, r, n=28):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


PATHS = [   # plan polylines; material: brick | concrete
    {"name": "court2_brick_path", "pts": [(19.0, 23.7), (29.3, 23.7)], "width": 1.6, "material": "brick"},
    {"name": "court3_path", "pts": [(39.5, -21.6), (39.5, -6.6)], "width": 1.5, "material": "concrete"},
    {"name": "court2_brick_pad", "pts": [(30.25, 20.6), (30.25, 26.1)], "width": 2.2, "material": "brick"},
]

# Main courtyard plaza (2026-12-04 flight review: the scanned floor was dark, blotchy, holed and full of shards).
# Open concrete floor from the take-off stage edge (y 0.5) north to the cubby; leaves out the raised dais with
# steps (x > 1, y > 19), the covered walkway (x > 12) and the cubby's covered north end (y > 41).
COURT1_FLOOR = [(-13.2, 0.5), (12.0, 0.5), (12.0, 19.0), (1.0, 19.0), (1.0, 30.0), (-0.6, 30.0), (-0.6, 41.0),
                (-11.0, 41.0), (-11.0, 28.5), (-13.2, 28.5)]
PERGOLA_DECK = (-10.5, 8.0, -4.0, 15.5)      # raised timber deck under the pergola: keep the scanned deck


def shrink(poly, d, hole=None):
    from shapely.geometry import Polygon, box
    g = Polygon(poly).buffer(-d, join_style=2)
    if hole:
        g = g.difference(box(*hole))
    return [tuple(map(float, q)) for q in g.exterior.coords[:-1]]


CLEAR = [   # plan rectangles (x0, y0, x1, y1) or polygons: scan faces zmin..zmax m above the floor are removed
    {"name": "court1_benches", "rect": (5.5, 0.5, 14.8, 14.5), "zmin": 0.06, "zmax": 1.6},
    {"name": "pergola_bush", "rect": (-10.5, 8.0, -4.0, 15.5), "zmin": 0.8, "zmax": 4.0},
    {"name": "cubby", "rect": (-10.5, 26.8, -0.6, 41.0), "zmin": 0.25, "zmax": 14.0},
    # the whole lawn: scan floor and everything on it goes; a flat grass patch replaces it (GROUND)
    {"name": "court2", "rect": (X0 + 0.3, Y0 + 0.3, X1 - 0.3, Y1 - 0.3), "zmin": -3.0, "zmax": 14.0},
    # plaza: floor and everything up to 6 m (shards, the scanned pilot, smeared tree) away from the walls; eaves
    # (8 m+) stay. The concrete patch (GROUND) replaces the floor.
    {"name": "court1_floor", "poly": shrink(COURT1_FLOOR, 1.0, PERGOLA_DECK), "zmin": -3.0, "zmax": 6.0},
    {"name": "spawn_tree", "rect": (-12.0, -1.0, -3.5, 7.5), "zmin": 0.25, "zmax": 9.0},
    {"name": "west_strip", "rect": (-13.2, 0.5, -10.5, 28.5), "zmin": 0.25, "zmax": 9.0},
    # bridge between the courtyards and its stair: scan above the walkway slab goes, SOLIDS replace it
    # (floor included: the raised dais west of the bridge and the slab under it are modelled too)
    {"name": "dais", "poly": [(0.3, 18.0), (11.0, 18.0), (11.0, 14.9), (19.4, 14.9), (19.4, 34.6), (14.1, 34.6),
                              (14.1, 29.8), (0.3, 29.8)], "zmin": -3.0, "zmax": 14.0},
    # the walkway carries on south from the bridge into the building, over a planting bed (GROUND)
    {"name": "bridge_south", "rect": (11.0, 3.8, 19.3, 14.9), "zmin": -3.0, "zmax": 14.0},
    # breezeway: scan shards hanging between head height and the modelled ceiling, away from the side walls
    {"name": "breezeway_air", "rect": (-3.0, -32.0, 8.0, -3.2), "zmin": -3.0, "zmax": 9.0},
    {"name": "breezeway_top", "rect": (-8.2, -33.0, 10.2, -1.6), "zmin": 5.8, "zmax": 9.5},
    # north-east service yard (lidar: open ground x 58..74, y 21..35, lane out to the north at x 67.5..74)
    {"name": "yard_ne", "poly": [(59.0, 22.0), (73.2, 22.0), (73.2, 49.0), (68.0, 49.0), (68.0, 34.8), (59.0, 34.8)],
     "zmin": -3.0, "zmax": 14.0},
    # take-off stage: a ~0.3 m concrete platform (raw scan x 0..3, y -3..-0.5) buried in reconstruction noise
    {"name": "stage", "rect": (-3.0, -3.2, 4.5, 0.5), "zmin": -3.0, "zmax": 2.5},
]

GROUND = [  # flat textured patches (plan rectangles) laid at the local floor height
    {"name": "court2_lawn", "rect": (X0 - 0.2, Y0 - 0.2, X1 + 0.2, Y1 + 0.2), "material": "grass", "tile": 4.0},
    # draped: follows the lidar ground (the plaza falls ~0.3 m over 40 m) instead of one flat plane
    {"name": "court1_floor", "poly": COURT1_FLOOR, "material": "plaza", "tile": 8.0, "drape": True},
    {"name": "spawn_stage", "rect": (-0.8, -3.2, 3.6, -0.2), "material": "blue_paint", "tile": 8.0, "raise": 0.3},
    # mulch planting strip along the west building, kerb at x = -6.2
    {"name": "west_mulch", "rect": (-13.2, 2.0, -6.2, 16.5), "material": "mulch", "tile": 8.0, "raise": 0.05},
    {"name": "yard_ne", "poly": [(58.4, 21.4), (73.7, 21.4), (73.7, 50.0), (67.6, 50.0), (67.6, 35.3), (58.4, 35.3)],
     "material": "plaza", "tile": 8.0, "drape": True},
    {"name": "court3_lawn", "rect": (34.6, -21.8, 44.4, -6.4), "material": "grass", "tile": 4.0},
    {"name": "bridge_south_bed", "rect": (12.0, 3.6, 14.7, 15.1), "material": "grass", "tile": 4.0},
    # breezeway floor: the scan floor there was a patchwork of black blotches (in-game review 2026-12-04)
    {"name": "breezeway_floor", "rect": (-3.2, -32.4, 8.4, -3.0), "material": "plaza", "tile": 8.0, "drape": True},
    {"name": "stage_apron", "rect": (-3.0, -3.2, 4.5, 0.5), "material": "plaza", "tile": 8.0},
]


# --- modelled structures ------------------------------------------------------------------------------------
# Thin, shadowed or repetitive architecture scans badly however much footage there is, so it is built from
# measurements instead: every piece is a prism (plan polygon, bottom and top height per corner) with a material.
# Heights are metres above the lidar ground at the structure's anchor. Sources are noted per structure.
SOLIDS = []
_Z0 = 0.0


def _ground(x, y):
    import numpy as np
    from build_fences import dtm_sampler
    wx, wy = to_world(x, y)
    return float(dtm_sampler()(np.array([wx]), np.array([wy]))[0])


def prism(name, pts, zb, zt, mat):
    n = len(pts)
    zb = [zb] * n if isinstance(zb, (int, float)) else list(zb)
    zt = [zt] * n if isinstance(zt, (int, float)) else list(zt)
    SOLIDS.append({"name": name, "plan_poly": [list(q) for q in pts], "zb": [round(_Z0 + z, 3) for z in zb],
                   "zt": [round(_Z0 + z, 3) for z in zt], "material": mat})


def box(name, x0, y0, x1, y1, zb, zt, mat):
    prism(name, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], zb, zt, mat)


def strip(a, b, w):
    """Plan quad of width w centred on the segment a -> b (CCW)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    k = w / 2 / math.hypot(dx, dy)
    nx, ny = -dy * k, dx * k
    return [(a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny), (b[0] + nx, b[1] + ny), (a[0] + nx, a[1] + ny)]


def stairs(name, lo, hi, width, z_lo, z_hi, n, mat="concrete", thick=0.28):
    """n steps from plan point lo (floor z_lo) up to hi (floor z_hi). Open underneath, like a cast stair slab."""
    rise = (z_hi - z_lo) / n
    for i in range(n):
        a = (lo[0] + (hi[0] - lo[0]) * i / n, lo[1] + (hi[1] - lo[1]) * i / n)
        b = (lo[0] + (hi[0] - lo[0]) * (i + 1) / n, lo[1] + (hi[1] - lo[1]) * (i + 1) / n)
        top = z_lo + rise * (i + 1)
        prism(f"{name}_{i}", strip(a, b, width), max(top - rise - thick, z_lo - 0.05 if i == 0 else -9), top, mat)


def rail(name, pts, h=1.07, every=1.5, mat="rail"):
    """Post-and-rail guard along plan points (x, y, floor z): top, middle and bottom rails plus posts."""
    for i in range(len(pts) - 1):
        (x0, y0, z0), (x1, y1, z1) = pts[i], pts[i + 1]
        q = strip((x0, y0), (x1, y1), 0.05)
        for j, (lo, hi) in enumerate(((h - 0.05, h), (h * 0.52, h * 0.52 + 0.04), (0.10, 0.14))):
            prism(f"{name}_{i}_r{j}", q, [z0 + lo, z1 + lo, z1 + lo, z0 + lo], [z0 + hi, z1 + hi, z1 + hi, z0 + hi], mat)
        L = math.hypot(x1 - x0, y1 - y0)
        k = max(1, round(L / every))
        for j in range(k + (i == len(pts) - 2)):
            t = j / k
            x, y, z = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, z0 + (z1 - z0) * t
            box(f"{name}_{i}_p{j}", x - 0.03, y - 0.03, x + 0.03, y + 0.03, z, z + h, mat)


def build_solids():
    global _Z0
    SOLIDS.clear()

    # Breezeway behind the take-off stage: a flat dark ceiling between the two walls. Underside 7.1 m (median of
    # the scan's down-facing faces there), roof top from the lidar, north edge at the lidar roof edge.
    _Z0 = _ground(2.0, 2.0)
    box("breezeway_ceiling", -8.0, -33.0, 10.2, -1.6, 7.1, 8.3, "ceiling_dark")

    # Bridge between the courtyards. Deck top 4.6 m and length from the lidar; edges (x 14.5..18.95) from DJI
    # frames v36_02883/v36_00771 with `pick --z=4.6` (the scan sits ~1.1 m east of the lidar here; the level follows
    # the scan). Brick piers on both edges: spacing estimated from f_01079 / v36_01370.
    _Z0 = _ground(22.0, 24.0)
    FL = 0.55                                   # walkway slab under the deck, two steps above the lawn
    # South of y 14.6 the walkway runs on between the roofs to a door at y ~4 (v36_00757, lidar strip at 4.6 m).
    box("bridge_deck", 14.5, 4.0, 18.95, 35.2, 3.95, 4.6, "concrete")
    box("bridge_beam_w", 14.5, 4.0, 14.95, 35.2, 3.55, 3.95, "concrete")
    box("bridge_beam_e", 18.5, 4.0, 18.95, 35.2, 3.55, 3.95, "concrete")
    box("bridge_south_block", 14.5, 3.8, 19.3, 14.6, -0.3, 3.95, "brick")   # ground-floor rooms under it (v36_02250)
    for i, y in enumerate((16.6, 21.2, 25.6, 29.0, 33.2)):
        box(f"bridge_pier_w{i}", 14.42, y - 0.3, 15.02, y + 0.3, FL - 0.2, 3.55, "brick")
        box(f"bridge_pier_e{i}", 18.43, y - 0.3, 19.03, y + 0.3, FL - 0.2, 3.55, "brick")
    rail("bridge_rail_e", [(18.88, 10.8, 4.6), (18.88, 35.1, 4.6)])
    rail("bridge_rail_w0", [(14.57, 4.1, 4.6), (14.57, 25.9, 4.6)])
    rail("bridge_rail_w1", [(14.57, 28.1, 4.6), (14.57, 35.1, 4.6)])
    # Stair from the deck down west to the upper dais (1.1 m), with a landing at 2.9 m: heights and runs from the
    # lidar profile along plan y = 27, moved 1.1 m east with the deck.
    # Plan position from the overhead frames v36_00757 / v36_01000 (`pick --z`): rails at y 25.9 and 28.1, foot
    # at x 7.2 on the upper dais.
    SY, SW, TOP = 27.0, 2.2, 1.15
    stairs("bridge_stair_up", (11.3, SY), (14.5, SY), SW, 2.9, 4.6, 10)
    box("bridge_stair_landing", 10.1, SY - SW / 2, 11.3, SY + SW / 2, 2.62, 2.9, "concrete")
    box("bridge_stair_pier", 10.35, SY - SW / 2 + 0.2, 11.05, SY + SW / 2 - 0.2, 0.5, 2.62, "concrete")
    stairs("bridge_stair_low", (7.2, SY), (10.1, SY), SW, TOP, 2.9, 10)
    rail("bridge_stair_rail_s", [(7.2, 25.93, TOP), (10.1, 25.93, 2.9), (11.3, 25.93, 2.9), (14.5, 25.93, 4.6)], h=0.95)
    rail("bridge_stair_rail_n", [(0.5, 28.07, 0.0), (1.4, 28.07, FL), (2.9, 28.07, FL), (3.9, 28.07, TOP),
                                 (7.2, 28.07, TOP), (10.1, 28.07, 2.9), (11.3, 28.07, 2.9), (14.5, 28.07, 4.6)], h=0.95)

    # Raised dais in the plaza's north-east corner, from the same two overhead frames; levels from the lidar.
    # Lower level 0.55 m: edge along y 20.3, a diagonal to (12.2, 18.4), then south under the bridge side; it
    # carries on under the bridge as the walkway slab. Upper platform 1.15 m at the stair foot. Step counts are
    # estimates (two risers to the lower level, three more to the platform).
    box("dais_w", 1.4, 20.3, 8.0, 31.5, -0.3, FL, "concrete")
    prism("dais_mid", [(8.0, 20.3), (12.2, 18.4), (12.2, 31.5), (8.0, 31.5)], -0.3, FL, "concrete")
    box("dais_e", 12.2, 15.3, 19.2, 35.0, -0.3, FL, "concrete")
    edge = [(1.4, 20.3), (8.0, 20.3), (12.2, 18.4), (12.2, 15.3), (19.2, 15.3)]
    for i, (a, b) in enumerate(zip(edge[:-1], edge[1:])):     # lower step: 0.35 m outside the edge
        prism(f"dais_step_{i}", strip(a, b, 0.7), -0.3, FL / 2, "concrete")
    box("dais_step_w0", 0.5, 20.3, 1.4, 28.15, -0.3, FL / 2, "concrete")
    box("dais_step_w1", 0.95, 20.3, 1.4, 28.15, -0.3, FL, "concrete")
    box("dais_top", 3.9, 22.6, 7.2, 28.15, -0.3, TOP, "concrete")
    for i in range(2):                                        # west flight, landing to platform
        box(f"dais_top_w{i}", 2.9 + 0.33 * (i + 1), 22.6, 3.9, 28.15, -0.3, FL + (TOP - FL) * (i + 1) / 3, "concrete")
        box(f"dais_top_e{i}", 7.2, 23.1, 8.6 - 0.47 * (i + 1), 25.8, -0.3, FL + (TOP - FL) * (i + 1) / 3, "concrete")
    # plaza apron in front of the steps (the scan floor there went with the dais)
    box("dais_apron", 0.2, 17.9, 12.4, 20.5, -0.3, 0.02, "concrete")
    box("dais_apron_e", 10.9, 14.8, 12.4, 17.9, -0.3, 0.02, "concrete")

    # Covered walkway along the cafeteria's south side (bus loop). Canopy outline and 3.45 m top from the lidar;
    # it runs 4.5 deg off the plan x axis. Platform height, piers, steps and guard rails are read off a street
    # photo and are approximate: no flight footage covers this side yet.
    _Z0 = _ground(100.0, -28.0)
    ang = math.atan2(4.0, 51.0)
    ca, sa = math.cos(ang), math.sin(ang)
    W = lambda u, v: (77.0 + ca * u - sa * v, -26.4 + sa * u + ca * v)   # u along the walkway (east), v toward the building
    Q = lambda u0, v0, u1, v1: [W(u0, v0), W(u1, v0), W(u1, v1), W(u0, v1)]
    U0, U1, PH = -3.6, 53.6, 0.75
    prism("walk_canopy", Q(U0, -0.1, U1, 4.8), 2.6, 3.45, "white_fascia")
    prism("walk_platform", Q(2.0, 0.35, U1 - 0.2, 4.7), -0.3, PH - 0.08, "brick")
    prism("walk_platform_top", Q(2.0, 0.35, U1 - 0.2, 4.7), PH - 0.08, PH, "concrete")
    prism("walk_ramp", Q(U0 + 0.2, 0.35, 2.0, 4.7), -0.3, [0.02, PH, PH, 0.02], "concrete")      # ramp up from the west end
    piers = [U0 + 0.5 + i * 4.75 for i in range(13)]
    for i, u in enumerate(piers):
        prism(f"walk_pier_{i}", Q(u - 0.3, 0.4, u + 0.3, 1.0), -0.3, 2.6, "brick")
    steps = ((22.4, 26.6), (46.3, 50.3))           # two flights down to the bus loop, between piers
    for k, (a, b) in enumerate(steps):
        for i in range(5):
            prism(f"walk_steps{k}_{i}", Q(a, 0.35 - 0.3 * (5 - i), b, 0.35 - 0.3 * (4 - i)), -0.3, PH * (i + 1) / 5 - 0.001, "concrete")
        for u in (a, (a + b) / 2, b):
            x0, y0 = W(u, -1.15)
            x1, y1 = W(u, 0.35)
            rail(f"walk_handrail{k}_{u:.0f}", [(x0, y0, 0.0), (x1, y1, PH)], h=0.9, every=2.0)
    edges = [(2.0, steps[0][0]), (steps[0][1], steps[1][0]), (steps[1][1], U1 - 0.3)]
    for k, (a, b) in enumerate(edges):
        rail(f"walk_rail_{k}", [(*W(a, 0.45), PH), (*W(b, 0.45), PH)], every=2.4)

    # Aluminium walkway from the covered walkway's west end down to the mobile units (lidar: 1.8 m wide, 0.75 m
    # high, x 79.1..80.9), and the two units themselves (lidar footprints, eaves 3.4 m, ridge 4.4 m).
    _Z0 = _ground(81.5, -30.0)
    box("alu_deck", 79.1, -35.8, 80.9, -26.2, 0.0, 0.75, "aluminum")
    box("alu_landing", 78.6, -37.0, 84.6, -35.8, 0.0, 0.75, "aluminum")
    rail("alu_rail_w", [(79.15, -35.8, 0.75), (79.15, -26.6, 0.75)], mat="aluminum")
    rail("alu_rail_e", [(80.85, -35.8, 0.75), (80.85, -26.6, 0.75)], mat="aluminum")
    for i, (x0, x1) in enumerate(((72.0, 81.2), (82.3, 91.2))):
        xm = (x0 + x1) / 2
        box(f"unit{i}_skirt", x0 + 0.1, -47.3, x1 - 0.1, -37.0, 0.0, 0.75, "aluminum")
        box(f"unit{i}_walls", x0, -47.4, x1, -36.9, 0.75, 3.4, "siding")
        prism(f"unit{i}_roof_w", [(x0 - 0.25, -47.65), (xm, -47.65), (xm, -36.65), (x0 - 0.25, -36.65)], 3.3, [3.38, 4.4, 4.4, 3.38], "shingle")
        prism(f"unit{i}_roof_e", [(xm, -47.65), (x1 + 0.25, -47.65), (x1 + 0.25, -36.65), (xm, -36.65)], 3.3, [4.4, 3.38, 3.38, 4.4], "shingle")
    for q in SOLIDS:
        q["poly"] = [list(map(lambda v: round(v, 3), to_world(*pt))) for pt in q["plan_poly"]]
    return SOLIDS


def to_world(x, y):
    c, s = math.cos(PLAN_FRAME["yaw"]), math.sin(PLAN_FRAME["yaw"])
    return c * x - s * y + PLAN_FRAME["x"], s * x + c * y + PLAN_FRAME["y"]


def main():
    props = {}
    for kind, x, y, yaw, wh in court1() + court2() + court3():
        wx, wy = to_world(x, y)
        it = {"x": round(wx, 3), "y": round(wy, 3), "yaw": round(yaw + PLAN_FRAME["yaw"], 4), "plan": [x, y]}
        if kind in FURNITURE:
            it.update(zip(("length", "width", "height"), FURNITURE[kind]))
        else:
            it["w"], it["h"] = wh
        props.setdefault(kind, []).append(it)
    paths = [{**p, "pts": [list(map(lambda v: round(v, 3), to_world(*q))) for q in p["pts"]]} for p in PATHS]
    clear = []
    def world_poly(z):
        if "rect" in z:
            x0, y0, x1, y1 = z["rect"]
            pts = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        else:
            pts = z["poly"]
        return {**z, "plan_poly": [list(q) for q in pts],
                "poly": [list(map(lambda v: round(v, 3), to_world(*q))) for q in pts]}
    clear = [world_poly(z) for z in CLEAR]
    ground = [world_poly(g) for g in GROUND]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    solids = build_solids()
    OUT.write_text(json.dumps({"props": props, "paths": paths, "clear": clear, "ground": ground, "solids": solids},
                              indent=1))
    print(f"{OUT}: " + ", ".join(f"{len(v)} {k}" for k, v in props.items())
          + f"; {len(paths)} paths, {len(clear)} clear zones, {len(solids)} solid pieces")


if __name__ == "__main__":
    main()
