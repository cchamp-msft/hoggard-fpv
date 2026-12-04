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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "layout" / "courtyard.json"
PLAN_FRAME = {"x": -40.8735056629227, "y": 1.1817448327285263, "yaw": 0.2701715121417022}   # work/spawn.json, v1

FURNITURE = {   # L, W, H (m)
    "bench_blue": (2.0, 0.7, 0.5),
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
    p = []
    for r, cols in ((1, (2, 5, 7, 9, 19, 24)), (2, (2, 24)), (6, (2,)), (7, (2,))):
        p += [("shrub", row(r), col(c), 0.0, (1.3, 1.0)) for c in cols]
    for r, cols in ((1, (12.5, 15.5, 21.5)), (4, (2, 24)), (6, (24,))):
        p += [("bush", row(r), col(c), 0.0, (2.4, 1.9)) for c in cols]
    p.append(("picnic_table_navy", row(5), col(7.5), 0.0, None))
    p.append(("park_bench", row(4), col(18.5), 0.0, None))              # faces north, toward the path end
    p.append(("tree_courtyard", row(7), col(5.5), 0.0, (5.0, 6.5)))
    p.append(("tree_courtyard", row(7), col(18.5), 1.3, (4.6, 6.0)))
    return p


def court1():
    """Main courtyard (take-off at the south end, looking north)."""
    return [
        ("bench_blue", 7.8, 6.4, 1.10, None),      # 3 low painted benches (the v1 'picnic tables' were these)
        ("bench_blue", 11.2, 7.3, 1.15, None),
        ("bench_blue", 10.2, 10.9, 1.17, None),
        ("hitop_table", -3.5, 5.0, 0.3, None),
        ("tree_courtyard", -7.5, 3.5, 0.6, (5.0, 5.5)),     # scraggly tree left of the take-off (lidar canopy 2-5 m)
        # planting strip along the west building (lidar canopy x -14..-6, y 3..18; the scan made a dark mass of it)
        ("bush", -12.0, 6.0, 0.0, (2.4, 1.9)),
        ("tree_courtyard", -12.0, 11.5, 2.2, (4.5, 5.5)),
        ("bush", -12.0, 17.0, 0.0, (2.2, 1.8)),      # by the take-off spot; never in the footage, placed by description
        ("pergola", -6.5, 12.5, 0.47, None),        # 2-post arbor over the deck, ~27 deg left of the take-off heading
        ("bush", -8.8, 10.0, 0.0, (2.4, 1.9)),
        ("tree_live_oak", -3.6, 31.2, 0.0, (8.0, 7.5)),   # the back cubby (scan blob centre), path loops around it
        ("bush", -7.0, 38.8, 0.0, (2.4, 1.9)),            # bushes on its back side (tall scan cells there)
        ("bush", -4.3, 37.6, 0.0, (2.4, 1.9)),
        ("bush", -1.6, 36.2, 0.0, (2.2, 1.8)),
    ]


def ring(cx, cy, r, n=28):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


PATHS = [   # plan polylines; material: brick | concrete
    {"name": "court2_brick_path", "pts": [(19.0, col(13)), (row(4) + 0.6, col(13))], "width": 1.8, "material": "brick"},
    {"name": "cubby_loop", "pts": ring(-3.6, 31.2, 3.4), "closed": True, "width": 1.2, "material": "concrete"},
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
    # take-off stage: a ~0.3 m concrete platform (raw scan x 0..3, y -3..-0.5) buried in reconstruction noise
    {"name": "stage", "rect": (-3.0, -3.2, 4.5, 0.5), "zmin": -3.0, "zmax": 2.5},
]

GROUND = [  # flat textured patches (plan rectangles) laid at the local floor height
    {"name": "court2_lawn", "rect": (X0 - 0.2, Y0 - 0.2, X1 + 0.2, Y1 + 0.2), "material": "grass", "tile": 4.0},
    # draped: follows the lidar ground (the plaza falls ~0.3 m over 40 m) instead of one flat plane
    {"name": "court1_floor", "poly": COURT1_FLOOR, "material": "plaza", "tile": 8.0, "drape": True},
    {"name": "spawn_stage", "rect": (-0.8, -3.2, 3.6, -0.2), "material": "plaza", "tile": 8.0, "raise": 0.3},
    {"name": "stage_apron", "rect": (-3.0, -3.2, 4.5, 0.5), "material": "plaza", "tile": 8.0},
]


def to_world(x, y):
    c, s = math.cos(PLAN_FRAME["yaw"]), math.sin(PLAN_FRAME["yaw"])
    return c * x - s * y + PLAN_FRAME["x"], s * x + c * y + PLAN_FRAME["y"]


def main():
    props = {}
    for kind, x, y, yaw, wh in court1() + court2():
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
    OUT.write_text(json.dumps({"props": props, "paths": paths, "clear": clear, "ground": ground}, indent=1))
    print(f"{OUT}: " + ", ".join(f"{len(v)} {k}" for k, v in props.items()) + f"; {len(paths)} paths, {len(clear)} clear zones")


if __name__ == "__main__":
    main()
