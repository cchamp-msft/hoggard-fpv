"""Blender side of scripts/parity.py (run through it, not directly).

blender --background build/hoggard.blend --python scripts/blender/render_parity.py -- render <views.json> <out_dir> <width>
blender --background build/hoggard.blend --python scripts/blender/render_parity.py -- pick <pick.json> <out.json>

Views are in the world (lidar) frame; build/hoggard.blend is saved after the level was recentred on the spawn, so
every camera goes through the LevelOrigin pivot.
"""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
mode = argv[0]
sc = bpy.context.scene
PIVOT = bpy.data.objects["LevelOrigin"].matrix_world.copy()


def make_camera(v, width=None):
    cam = bpy.data.objects.get("parity_cam")
    if cam is None:
        cam = bpy.data.objects.new("parity_cam", bpy.data.cameras.new("parity_cam"))
        sc.collection.objects.link(cam)
    w, h = v["w"], v["h"]
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36.0
    cam.data.lens = v["fx"] * 36.0 / w
    cam.data.shift_x = -(v["cx"] - w / 2) / w
    cam.data.shift_y = (v["cy"] - h / 2) / w
    cam.data.clip_start, cam.data.clip_end = 0.05, 15000
    cam.matrix_world = PIVOT @ Matrix(v["cam_to_world"])
    sc.camera = cam
    if width:
        sc.render.resolution_x = int(width)
        sc.render.resolution_y = round(int(width) * h / w)
        sc.render.resolution_percentage = 100
        sc.render.pixel_aspect_x, sc.render.pixel_aspect_y = 1.0, v["fx"] / v["fy"]
    return cam


def setup_light():
    """Flat-ish daylight: the game does not bake light for custom maps, and the photo textures carry their own."""
    sc.render.engine = "BLENDER_EEVEE"
    sc.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("parity_sky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.75, 0.85, 1.0, 1.0)
    bg.inputs[1].default_value = 0.5
    sc.world = world
    sun = bpy.data.objects.new("parity_sun", bpy.data.lights.new("parity_sun", "SUN"))
    sun.data.energy = 1.2
    sun.rotation_euler = (0.9, 0.2, 2.4)
    sc.collection.objects.link(sun)


if mode == "render":
    views, out, width = json.loads(Path(argv[1]).read_text()), Path(argv[2]), argv[3]
    out.mkdir(parents=True, exist_ok=True)
    setup_light()
    for v in views:
        make_camera(v, width)
        sc.render.filepath = str(out / (v["name"].replace("/", "_").rsplit(".", 1)[0] + ".png"))
        bpy.ops.render.render(write_still=True)
        print("rendered", v["name"])

elif mode == "pick":
    job = json.loads(Path(argv[1]).read_text())
    v = job["view"]
    M = PIVOT @ Matrix(v["cam_to_world"])
    inv = PIVOT.inverted()
    dg = bpy.context.evaluated_depsgraph_get()
    hits = []
    for u, pv in job["pixels"]:
        d = Vector(((u - v["cx"]) / v["fx"], -(pv - v["cy"]) / v["fy"], -1.0)).normalized()
        ok, loc, _n, _i, ob, _m = sc.ray_cast(dg, M.translation, (M.to_3x3() @ d).normalized())
        hits.append({"pixel": [u, pv], "world": list(inv @ loc) if ok else None, "object": ob.name if ok else None})
    Path(argv[2]).write_text(json.dumps(hits))
