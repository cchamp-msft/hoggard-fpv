"""Flight-plan geometry for the whole-school reshoot -> out/plan.json + out/*.jpg (+ debug overlays).

Run from the repo root:  .venv/Scripts/python.exe <this> <outdir>
World frame = the repo's lidar/ortho local frame (EPSG:6347 metres around the origin, +y = grid north).
"""
import sys, json, math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from shapely.geometry import Polygon, LineString, MultiPolygon, Point, box
from shapely.ops import unary_union
from shapely import affinity
import rasterio.features

sys.path.insert(0, "scripts")
import courtyard_layout as L

Image.MAX_IMAGE_PIXELS = None
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
FT = 3.28084
YAW = L.PLAN_FRAME["yaw"]

# ---------------- lidar ----------------
g = np.load("gis/lidar_grids.npz")
RES, HALF = float(g["d_res"]), float(g["d_half"])
H = g["d_dsm"] - g["d_dtm"]
BLD = (g["d_bld"] > 0) & (H > 2.5)


def footprint(x0, x1, y0, y1, min_area=150):
    c0, c1 = int((x0 + HALF) / RES), int((x1 + HALF) / RES)
    r0, r1 = int((y0 + HALF) / RES), int((y1 + HALF) / RES)
    m = ndimage.binary_opening(ndimage.binary_closing(BLD[r0:r1, c0:c1], iterations=2), iterations=1)
    polys = []
    for geom, v in rasterio.features.shapes(m.astype(np.uint8), mask=m):
        ring = np.array(geom["coordinates"][0])
        xy = np.c_[(ring[:, 0] + c0) * RES - HALF, (ring[:, 1] + r0) * RES - HALF]
        p = Polygon(xy).buffer(0)
        if p.area >= min_area:
            polys.append(p)
    return unary_union(polys)


def roof_max(poly):
    """max roof height (m) under a polygon."""
    x0, y0, x1, y1 = poly.bounds
    c0, c1 = int((x0 + HALF) / RES), int((x1 + HALF) / RES) + 1
    r0, r1 = int((y0 + HALF) / RES), int((y1 + HALF) / RES) + 1
    sub = np.where(BLD[r0:r1, c0:c1], H[r0:r1, c0:c1], 0)
    return float(np.percentile(sub[sub > 0], 99)) if (sub > 0).any() else 0.0


SCHOOL = footprint(-150, 115, -75, 105)
SCHOOL = MultiPolygon([p for p in getattr(SCHOOL, "geoms", [SCHOOL]) if p.area > 400])
HULL = SCHOOL.buffer(4).buffer(-4)          # bridges narrow alleys for the outside laps


def ring_at(d, simp=2.0):
    s = unary_union(HULL.buffer(d, join_style=2, mitre_limit=2.5))
    s = max(getattr(s, "geoms", [s]), key=lambda p: p.area)
    return LineString(s.exterior.simplify(simp).coords)


def clip_ring(ring, region, start_near=None):
    """part of a closed ring inside region, as one ordered polyline (longest piece)."""
    part = ring.intersection(region)
    parts = list(getattr(part, "geoms", [part]))
    # merge pieces split at the ring's start point
    from shapely.ops import linemerge
    m = linemerge(parts) if len(parts) > 1 else parts[0]
    m = max(getattr(m, "geoms", [m]), key=lambda l: l.length)
    pts = list(m.coords)
    if start_near is not None and Point(pts[-1]).distance(Point(start_near)) < Point(pts[0]).distance(Point(start_near)):
        pts = pts[::-1]
    return pts


def plan(*pts):
    return [L.to_world(x, y) for x, y in pts]


def inset_loop(poly_pts, d, cw=True, simp=0.5):
    p = Polygon(poly_pts).buffer(-d, join_style=2)
    p = max(getattr(p, "geoms", [p]), key=lambda q: q.area)
    c = list(p.exterior.simplify(simp).coords)
    ccw = LineString(c).is_ccw if hasattr(LineString(c), "is_ccw") else Polygon(c).exterior.is_ccw
    if Polygon(c).exterior.is_ccw == cw:
        c = c[::-1]
    return c


def circle(cx, cy, r, n=24, a0=0.0, cw=False):
    s = -1 if cw else 1
    return [(cx + r * math.cos(a0 + s * 2 * math.pi * k / n), cy + r * math.sin(a0 + s * 2 * math.pi * k / n)) for k in range(n + 1)]


def comb(region, spacing, yaw, margin=0.0, start="south"):
    """serpentine lines parallel to the building axis (yaw), clipped to region; returns one polyline."""
    cx, cy = region.centroid.x, region.centroid.y
    r = affinity.rotate(region, -yaw, origin=(cx, cy), use_radians=True)
    x0, y0, x1, y1 = r.bounds
    lines = []
    v = y0 + spacing / 2
    while v < y1:
        seg = LineString([(x0 - 1, v), (x1 + 1, v)]).intersection(r)
        if not seg.is_empty:
            segs = list(getattr(seg, "geoms", [seg]))
            xs = [c[0] for s in segs for c in s.coords]
            lines.append(((min(xs) - margin, v), (max(xs) + margin, v)))
        v += spacing
    pts = []
    for i, (a, b) in enumerate(lines):
        pts += [a, b] if i % 2 == 0 else [b, a]
    pl = LineString(pts)
    pl = affinity.rotate(pl, yaw, origin=(cx, cy), use_radians=True)
    return list(pl.coords), len(lines)


def ft(m, step=5):
    return int(round(m * FT / step) * step)


# ---------------- shared geometry ----------------
MAIN = plan(*L.COURT1_FLOOR)
BRIDGE_YARD = plan((19, 13), (43.5, 13), (43.5, 35), (19, 35))
INNER = [(-4.5, -9.5), (7.5, -9.5), (7.5, 5.5), (-4.5, 5.5)]            # light-well courtyard, aerial only
EAST_YARD = [(31, 1), (47, 1), (47, 21), (31, 21)]
import geo
OSM = {}
for e in json.load(open("gis/osm_area.json", encoding="utf-8"))["elements"]:
    if "geometry" in e:
        OSM[e["id"]] = [geo.ll_to_local(q["lon"], q["lat"]) for q in e["geometry"]]
ROAD_S = unary_union([LineString(OSM[i]).buffer(9) for i in (401523001, 892676177, 48893630, 1125638934)])
ROAD_W = unary_union([LineString(OSM[i]).buffer(6) for i in (16697886, 892676176, 16698898)])
ROADS = ROAD_S.union(ROAD_W)
HOUSES = Polygon([(-170, 268), (-40, 262), (20, 290), (20, 330), (-170, 330)])
TRACK = Polygon(OSM[758854344]).buffer(0)
HOME_STANDS, VISIT_STANDS = Polygon(OSM[923026504]), Polygon(OSM[923026503])


def side_line(poly, toward, off):
    """long side of a stand's footprint facing `toward`, pushed `off` metres out; returns 2 points."""
    r = poly.minimum_rotated_rectangle
    c = list(r.exterior.coords)[:4]
    edges = sorted([(c[i], c[(i + 1) % 4]) for i in range(4)], key=lambda e: -math.dist(*e))[:2]
    a, b = min(edges, key=lambda e: math.dist(((e[0][0] + e[1][0]) / 2, (e[0][1] + e[1][1]) / 2), toward))
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    nx, ny = toward[0] - mx, toward[1] - my
    n = math.hypot(nx, ny)
    return [(a[0] + nx / n * off, a[1] + ny / n * off), (b[0] + nx / n * off, b[1] + ny / n * off)]

print("school roof p99 m:", round(roof_max(SCHOOL), 1), "parts", len(SCHOOL.geoms))
WEST_BLOCK = box(-160, -80, -78, 30)
west_roof = roof_max(SCHOOL.intersection(WEST_BLOCK))
main_roof = roof_max(SCHOOL.difference(WEST_BLOCK))
print("roof p99 west block", round(west_roof, 1), "main block", round(main_roof, 1))

R6, R15, R25 = ring_at(6), ring_at(15), ring_at(25)

S = []          # sections


def sec(id, name, bounds, img, blurb, launch, paths, avoid=(), notes=(), obstacles=""):
    S.append(dict(id=id, name=name, bounds=bounds, img=img, blurb=blurb, launch=launch, paths=paths,
                  avoid=list(avoid), notes=list(notes), obstacles=obstacles))


def P(id, craft, ftv, title, how, pts, back=False, loop=False, hover=False, opt=False):
    return dict(id=id, craft=craft, ft=ftv, title=title, how=how, pts=[[round(x, 1), round(y, 1)] for x, y in pts],
                back=back, loop=loop, hover=hover, opt=opt)


def poly_json(p):
    return [[round(x, 1), round(y, 1)] for x, y in (p.exterior.coords if hasattr(p, "exterior") else p)]


# ---- 1. courtyards (interior) ----
spawn = L.to_world(1.4, -1.0)
sec("c", "Courtyards", [-72, 55, -18, 56], "c.jpg",
    "The two courtyards in the level now, plus the two interior yards it only has from the aerial photo. "
    "Close, slow work: this is what the sim crashes into.",
    spawn,
    [
        P("C1", "avata", "6", "Covered walkway: through it", "1.5–2 m under the roof, slow. North, then back.",
          plan((14, 2), (14, 29)), back=True),
        P("C2", "avata", "6", "Covered walkway: beside it", "2–3 m out from the columns, camera yawed 45° toward them. Out and back.",
          plan((9.6, 2), (9.6, 29)), back=True),
        P("C3", "avata", "13", "Bridge: loop at deck height", "Around the bridge, 3 m off it, camera 45° toward it.",
          plan((15, 10), (21, 10), (21, 38), (15, 38), (15, 11.5)), loop=True),
        P("C4", "avata", "7", "Bridge: underneath, then low beside", "Under the deck, end to end; come back 1.5 m below deck height along the east side.",
          plan((17.75, 9), (17.75, 38), (20.5, 38), (20.5, 10)), ),
        P("C5", "avata", "8", "Bridge stairs: orbit each run", "Slow circle around each stair run. Add one per stair you find.",
          [*plan(*circle(17.75, 7.5, 3.2, 16))]),
        P("C6", "avata", "28", "Main courtyard: roof-edge lap", "5–8 m in from the walls, camera tilted down 30°.",
          inset_loop(MAIN, 5.5, cw=True), loop=True),
        P("C7", "avata", "13", "Main courtyard: mid lap", "Same lap, camera level, other direction.",
          inset_loop(MAIN, 4.0, cw=False), loop=True),
        P("C8", "avata", "6", "Main courtyard: walls up close", "Eye level, 3 m off the walls, camera 45° toward them. Then a second lap 8 m off, if there's room.",
          inset_loop(MAIN, 3.0, cw=True), loop=True),
        P("C9", "avata", "28", "Bridge courtyard: roof-edge lap", "5–8 m in from the walls, camera down 30°.",
          inset_loop(BRIDGE_YARD, 5.5, cw=True), loop=True),
        P("C10", "avata", "6", "Bridge courtyard: walls up close", "Eye level, 3 m off, camera 45° to the walls, other direction.",
          inset_loop(BRIDGE_YARD, 3.0, cw=False), loop=True),
        P("C11", "avata", "5", "Passage behind the stage", "Through it at 1.5 m, out and back.",
          plan((1.4, -1.5), (1.4, -9.5)), back=True),
        P("C12", "avata", "6", "West alley", "Through the gap at 2 m, out and back; hug a wall if it's safe.",
          plan((-13.5, 22.5), (-23, 22.5)), back=True),
        P("C13", "avata", "10", "Inner courtyard (aerial only today)", "Drop in from roof height (~35 ft) to 10 ft, lap it, climb out. Only if it's clear.",
          inset_loop(INNER, 3.0, cw=False), loop=True),
        P("C14", "avata", "8", "East yard", "In from the south walkway, up the middle and back, then a lap if there's room.",
          [(39, -6), (39, 18)], back=True),
        P("C15", "rig", "100", "Top-down hovers", "Straight over each courtyard, ~100 ft, 5 s each. Main, bridge, inner, east.",
          [L.to_world(-2, 20), L.to_world(31, 24), (1.5, -2), (39, 11)], hover=True),
    ],
    notes=["Start and end every clip on the stage or mid-plaza, so new footage registers to the old.",
           "Avata here: this is the existing scan's weak spots, slowest and closest work of the day."],
    obstacles="Roofs ~26 ft. Pergola, trees in both yards, bridge railings.")

# ---- 2. over the roof ----
west_ft, main_ft = ft(west_roof) + 25, ft(main_roof) + 25
west_ft, main_ft = int(math.ceil(west_ft / 5) * 5), int(math.ceil(main_ft / 5) * 5)
reg_w = HULL.buffer(10).intersection(WEST_BLOCK)
reg_m = HULL.buffer(10).difference(WEST_BLOCK)
cw_pts, nw = comb(reg_w, 16, YAW)
cm_pts, nm = comb(reg_m, 16, YAW)
cx_pts, nx = comb(HULL.buffer(8), 30, YAW + math.pi / 2)
print("comb lines west", nw, "main", nm, "cross", nx, "heights", west_ft, main_ft)
sec("r", "Over the roof", [-155, 120, -80, 110], "r.jpg",
    "A comb over the whole building with the 360: straight lines about 50 ft apart, 20–30 ft above the roof. "
    "This gives the scan its shape. The courtyard and wall footage fills in the detail.",
    L.to_world(1.4, 18),
    [
        P("R1", "rig", str(main_ft), f"Comb: main block ({nm} lines)",
          f"Roof here is ~{ft(main_roof)} ft at its highest, so ~{main_ft} ft keeps 25 ft clear. Steady 10–12 mph, camera level.", cm_pts),
        P("R2", "rig", str(west_ft), f"Comb: gym block ({nw} lines)",
          f"Taller roof (~{ft(west_roof)} ft), so fly this part at ~{west_ft} ft.", cw_pts),
        P("R3", "rig", "80", f"Cross comb ({nx} lines)", "Optional second battery: lines the other way, wider apart. Fills gaps between the first lines.",
          cx_pts, opt=True),
        P("R4", "rig", "55", "Roofline lap", "All the way round, about 50 ft out from the roof edge, camera level. Ties the comb to the walls.",
          list(R15.coords), loop=True),
    ],
    notes=["Keep the 360 rig level through the turns at the end of each line; slow down for them.",
           "If the wind is up, swap the line direction so you fly across it, not with it."],
    obstacles=f"Roofs ~26 ft, gym ~{ft(west_roof)} ft. Rooftop units. Tall pines on the north and south edges (~70–100 ft).")

# ---- 3. north side ----
north_reg = Polygon([(-75, 38), (95, 38), (95, 125), (-75, 125)])
sec("n", "Back of school (north)", [-75, 95, 25, 118], "n.jpg",
    "The north faces, the tree-facing patio and the service drive along the woods.",
    (-20, 100),
    [
        P("N1", "avata", "10", "North faces up close", "6 m off the walls, camera 45° toward them, west to east. Back the same way 10 m out.",
          clip_ring(R6, north_reg, start_near=(-75, 60)), back=True),
        P("N2", "avata", "8", "Tree-facing patio", "Lap of the patio, slow, camera toward the building.",
          circle(18, 47, 6.5, 20), loop=True),
        P("N3", "rig", "35", "North side with the 360", "15 m out from the walls, eave height, west to east.",
          clip_ring(R15, north_reg, start_near=(-75, 60))),
        P("N4", "avata", "15", "Along the tree line", "5 m off the trees, east to west. Good link shot into the woods section.",
          [(70, 100), (40, 100), (10, 104), (-25, 106), (-55, 98)]),
    ],
    obstacles="Pines along the drive 50–100 ft. Parked cars and dumpsters; delivery trucks on weekdays.")

# ---- 4. south / road side ----
south_reg = Polygon([(-140, -30), (80, -30), (80, -110), (-140, -110)]).union(Polygon([(-140, -30), (-110, -30), (-110, 20), (-140, 20)]))
south_reg = Polygon([(-82, -20), (80, -20), (80, -110), (-82, -110)])
canopy = [(-77, -53.5), (-30, -40)]
sec("s", "Road side (south)", [-105, 75, -112, -15], "s.jpg",
    "The front of the school facing Shipyard Blvd: the covered walkway the level is missing (it's flat ground today), "
    "the entrance and the tree belt. Stay on the school side of the trees.",
    (-20, -55),
    [
        P("S1", "avata", "6", "Covered walkway: underneath", "Through it at 6 ft, west to east and back. Only if nobody's under it.",
          [(-67, -45.5), (-25, -32)], back=True),
        P("S2", "avata", "8", "Covered walkway: beside it", "4 m out from the posts, camera 45° in. Out and back.",
          [(-65.8, -49.3), (-23.8, -35.8)], back=True),
        P("S3", "avata", "18", "Walkway roof edge", "Just above the walkway roof, 5 m out, camera down 20°.", [(-23.2, -37.7), (-65.2, -51.2)]),
        P("S4", "avata", "10", "Entrance and front faces", "6 m off the walls, camera 45° in. The whole south side, out and back.",
          clip_ring(R6, south_reg, start_near=(-82, -40)), back=True),
        P("S5", "rig", "35", "Front with the 360", "15 m out, eave height, the full length of the front.",
          clip_ring(R15, south_reg, start_near=(70, -40))),
        P("S6", "avata", "15", "Along the trees", "Between the school and the tree belt, camera 45° toward the trees. Out and back.",
          [(-30, -58), (5, -60), (30, -50), (62, -34)], back=True),
        P("S7", "rig", "80", "Over the tree belt", "Above the pines, looking back at the building. Don't drift over the road.",
          [(60, -55), (25, -72), (-10, -82), (-50, -85)]),
    ],
    avoid=[dict(label="Shipyard Blvd: don't overfly", poly=poly_json(ROAD_S.intersection(box(-110, -130, 80, -10))))],
    obstacles="Pines 40–70 ft. Light poles at the drive. Traffic on Shipyard: stay north of the trees.")

# ---- 5. tennis courts & west ----
west_reg = Polygon([(-170, 105), (-82, 105), (-82, -30), (-170, -30)])
sec("w", "Tennis courts and west side", [-168, -50, -48, 118], "w.jpg",
    "Both sets of courts (the north set is the start of the woods walk), the west faces of the gym and the lot between.",
    (-100, 55),
    [
        P("W1", "avata", "12", "North courts: lap outside the fence", "Outside the fence, camera toward the courts. If people are playing, skip to W4.",
          [(-127, 62), (-68, 62), (-66, 110), (-126, 110), (-127, 64)], loop=True),
        P("W2", "avata", "12", "South courts: lap outside the fence", "Same idea. Skip if in use.",
          [(-118, 18), (-118, 52), (-152, 52), (-155, 16), (-120, 16)], loop=True),
        P("W3", "avata", "10", "West faces up close", "6 m off the gym walls, camera 45° in. Out and back.",
          clip_ring(R6, west_reg, start_near=(-82, 60)), back=True),
        P("W4", "rig", "40", "Over both court sets", "High enough to stay clear of anyone playing. North to south.",
          [(-95, 112), (-100, 75), (-118, 50), (-135, 28), (-140, 10)]),
        P("W5", "rig", "35", "West side with the 360", "15 m out from the walls, eave height.",
          clip_ring(R15, west_reg, start_near=(-82, 60))),
    ],
    avoid=[dict(label="Courts: skip if in use", poly=[[-124, 65], [-71, 65], [-69, 107], [-123, 107]], kind="busy"),
           dict(label="Courts: skip if in use", poly=[[-121, 20], [-121, 49], [-150, 49], [-152, 19]], kind="busy")],
    obstacles="Court fences ~10–12 ft, light poles. Gym roof ~43 ft.")

# ---- 6. north woods ----
sec("t", "North woods", [-135, 65, 95, 285], "t.jpg",
    "The trees past the north courts: the open lawn, the woods' edge and the pond. New ground for the level, so "
    "explore. Keep south of the houses.",
    (-50, 160),
    [
        P("T1", "rig", "130", "Over the canopy", "Lines over the woods, clear of the tallest pines (~100 ft).",
          [(-95, 125), (45, 125), (45, 165), (-95, 165), (-95, 205), (45, 205), (45, 245), (-60, 245)]),
        P("T2", "rig", "40", "Lawn lap with the 360", "Round the open lawn, camera level.",
          circle(-48, 158, 26, 28), loop=True),
        P("T3", "avata", "10", "Lawn lap low", "Same lawn, low and slow, other direction.",
          circle(-48, 158, 20, 28, cw=True), loop=True),
        P("T4", "avata", "15", "Woods' west edge", "Along the edge of the trees, camera 45° into them. Out and back.",
          [(-25, 112), (-22, 150), (-20, 190), (-30, 230), (-45, 250)], back=True),
        P("T5", "avata", "10", "Into the woods to the pond", "Explore: only through real gaps, slow. Turn back at the pond.",
          [(-22, 175), (-5, 200), (5, 225), (10, 245)], back=True),
        P("T6", "avata", "12", "Sheds and garden", "Slow pass past the sheds and the garden plot.",
          [(-130, 130), (-100, 160), (-70, 125), (-35, 125)]),
    ],
    avoid=[dict(label="Houses: don't overfly", poly=poly_json(HOUSES))],
    obstacles="Pines to ~100 ft. Branches you won't see on the goggles; no low flying under the canopy except T5.")

# ---- 7. track & parking ----
lot = Polygon([(113, 14), (221, 30), (221, 138), (150, 138), (113, 60)])
lot_pts, nl = comb(Polygon([(108, 108), (140, 138), (200, 148), (248, 138), (252, 62), (200, 22), (145, 20), (118, 42)]), 30, 0.91)
k_hi = list(TRACK.buffer(-5).exterior.simplify(1.5).coords)
k_lo = list(TRACK.buffer(4).exterior.simplify(1.5).coords)[::-1]
mid = (TRACK.centroid.x, TRACK.centroid.y)
sec("k", "Track and parking", [25, 245, -55, 345], "k.jpg",
    "The stadium, the track and the big lot in front of it. Big but easy: open sky, mostly flat.",
    (90, 60),
    [
        P("K1", "rig", "60", f"Comb over the lot ({nl} lines)", "Lines about 100 ft apart. Light poles ~35 ft.", lot_pts),
        P("K2", "rig", "50", "Track lap, high", "Over the outside lanes. Stadium lights stand ~80 ft at the corners: stay inside them.",
          k_hi, loop=True),
        P("K3", "avata", "10", "Track lap, low", "Outside lane 8. Only when the track is empty.",
          k_lo, loop=True),
        P("K4", "avata", "20", "Home stands and press box", "8 m out in front of the stands, camera toward them. Out and back. Track empty only.",
          side_line(HOME_STANDS, mid, 8), back=True),
        P("K7", "avata", "15", "Visitor side and field house", "Same along the far side.",
          side_line(VISIT_STANDS, mid, 8), back=True),
        P("K5", "rig", "120", "Hover over the field", "Straight down, 5 s.", [(115, 205)], hover=True),
        P("K6", "avata", "10", "East faces of the school", "6 m off the walls from the lot side, camera 45° in. Out and back.",
          clip_ring(R6, Polygon([(55, -40), (120, -40), (120, 100), (55, 100)]), start_near=(80, -40)), back=True),
    ],
    avoid=[dict(label="Track: only when empty", poly=poly_json(TRACK.buffer(2).simplify(1)), kind="busy")],
    obstacles="Stadium lights ~80 ft, lot light poles ~35 ft, scoreboard. People on the track most evenings.")

# ---- 8. far corner ----
sec("f", "Far corner (41st St and Shipyard)", [-190, -40, -165, -30], "f.jpg",
    "The south-west corner by the intersection. Rarely flown, so 360 only, high and wide.",
    (-100, -70),
    [
        P("F1", "rig", "80", "Orbit the corner", "Big slow circle over school ground, camera level.",
          circle(-100, -78, 24, 28), loop=True),
        P("F2", "rig", "50", "Corner to the front entrance", "Along the frontage lot toward the entrance, camera level.",
          [(-112, -100), (-90, -92), (-60, -80)]),
        P("F3", "rig", "150", "High hover", "One look over the whole corner and the intersection, 5 s.", [(-105, -85)], hover=True),
    ],
    avoid=[dict(label="Roads: don't overfly", poly=poly_json(ROADS.intersection(box(-195, -170, -35, -25))))],
    obstacles="Power lines along 41st St and Shipyard Blvd. Light poles in the lot.")

# ---------------- images ----------------
det = Image.open("gis/ortho_detail.png"); bak = Image.open("gis/ortho_backdrop.png")


def crop(b, maxpx):
    x0, x1, y0, y1 = b
    w, h = x1 - x0, y1 - y0
    scale = maxpx / max(w, h)                       # px per metre in output
    src, r, half = (det, 0.15, 320) if (min(x0, y0) > -320 and max(x1, y1) < 320 and scale > 1 / 0.5) else (bak, 0.5, 1000)
    c = src.crop((int((x0 + half) / r), int((half - y1) / r), int((x1 + half) / r), int((half - y0) / r))).convert("RGB")
    return c.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


ALL = [-200, 260, -165, 345]
crop(ALL, 1500).save(OUT / "all.jpg", quality=70, optimize=True, progressive=True)
for s in S:
    crop(s["bounds"], 1400).save(OUT / s["img"], quality=70, optimize=True, progressive=True)

doc = dict(all=dict(bounds=ALL, img="all.jpg"), sections=S,
           school=[poly_json(p) for p in SCHOOL.geoms])
json.dump(doc, open(OUT / "plan.json", "w"), separators=(",", ":"))

# ---------------- debug overlays ----------------
COL = {"rig": (40, 110, 255), "avata": (255, 90, 31)}
for s in [dict(id="all", bounds=ALL, img="all.jpg", paths=[p for q in S for p in q["paths"]], avoid=[a for q in S for a in q["avoid"]])] + S:
    im = Image.open(OUT / s["img"]).convert("RGB"); d = ImageDraw.Draw(im)
    x0, x1, y0, y1 = s["bounds"]; k = im.width / (x1 - x0)
    T = lambda p: ((p[0] - x0) * k, (y1 - p[1]) * k)
    for a in s["avoid"]:
        d.polygon([T(p) for p in a["poly"]], outline=(255, 0, 0))
    for p in s["paths"]:
        pts = [T(q) for q in p["pts"]]
        if p["hover"]:
            for q in pts: d.ellipse([q[0] - 6, q[1] - 6, q[0] + 6, q[1] + 6], outline=COL[p["craft"]], width=3)
        else:
            d.line(pts, fill=COL[p["craft"]], width=3)
            d.ellipse([pts[-1][0] - 4, pts[-1][1] - 4, pts[-1][0] + 4, pts[-1][1] + 4], fill=(255, 255, 255))
        d.text((pts[0][0] + 4, pts[0][1] - 12), p["id"], fill=(255, 255, 0))
    im.save(OUT / ("dbg_" + s["id"] + ".jpg"), quality=80)
print("ok", [(s["id"], len(s["paths"])) for s in S])
