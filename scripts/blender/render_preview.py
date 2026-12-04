"""Render oblique preview(s) of build/hoggard.blend.

blender --background build/hoggard.blend --python scripts/blender/render_preview.py -- <out_dir> [name x y z look_x look_y look_z]...
Coordinates are in the exported (recentred) frame: origin = take-off point, +Y = initial heading.
"""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
out = Path(argv[0])
out.mkdir(parents=True, exist_ok=True)
views = []
rest = argv[1:]
while len(rest) >= 7:
    views.append((rest[0], *map(float, rest[1:7])))
    rest = rest[7:]
if not views:
    views = [("overview", 0, -260, 180, 0, 0, 0), ("low", 0, -40, 6, 0, 30, 3)]

sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"
sc.render.resolution_x, sc.render.resolution_y = 1600, 900
sc.view_settings.view_transform = "AgX"
world = bpy.data.worlds.new("sky")
world.use_nodes = True
sky = world.node_tree.nodes.new("ShaderNodeTexSky")
world.node_tree.links.new(sky.outputs[0], world.node_tree.nodes["Background"].inputs[0])
world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
sc.world = world
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 4.0
sun.rotation_euler = (0.9, 0.2, 2.4)
sc.collection.objects.link(sun)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens = 18
cam.data.clip_end = 15000
sc.collection.objects.link(cam)
sc.camera = cam
for name, x, y, z, lx, ly, lz in views:
    cam.location = (x, y, z)
    d = Vector((lx, ly, lz)) - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = str(out / f"{name}.png")
    bpy.ops.render.render(write_still=True)
    print("rendered", name)
