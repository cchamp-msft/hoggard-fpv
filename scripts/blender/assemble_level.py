"""Assemble the Hoggard FPV level in Blender and export it for The Zone FPV.

Run:
  blender --background --factory-startup --python scripts/blender/assemble_level.py -- <repo_root> [--no-scan]

Inputs (from scripts/build_env_data.py, scripts/recon_dense.sh, scripts/align_to_lidar.py):
  work/env/terrain_detail.npz, terrain_backdrop.npz, buildings.npz, trees.json, ortho_*.jpg
  work/dense/textured.glb  + work/align.json   (photogrammetry courtyard, optional)
Outputs:
  build/hoggard.blend                          editable master scene
  build/the_zone/hoggard/hoggard.glb + manifest.json
Frame: Blender X = east, Y = north, Z = up (metres, local origin at the courtyard).
"""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ROOT = Path(argv[0]) if argv else Path.cwd()
USE_SCAN = "--no-scan" not in argv
OPTS = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
MAP_NAME = OPTS.get("name", "hoggard")
# The Zone ignores KHR_materials_unlit and lights every custom material with its own sun + sky, so photo
# textures (which already contain the real lighting) come out washed-out and blue. Scale them down and
# warm them slightly in the exported copy; 1.0 = untouched. Tuned against in-game footage.
GRADE = float(OPTS.get("grade", "0.70"))
WARM = (1.0, 0.97, 0.90)
ENV = ROOT / "work" / "env"
BUILD = ROOT / "build"

# The Zone maps 'z_<name>' materials onto its built-in PBR library.
WALL_MAT = "z_modern-brick1"
TRUNK_MAT = "z_pine-tree-bark"


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"


def collection(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c


def image_material(name, img_path, roughness=0.9):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = roughness
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(img_path), check_existing=True)
    tex.extension = "EXTEND"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def flat_material(name, rgb, roughness=0.8):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    m.diffuse_color = (*rgb, 1.0)
    return m


def mesh_object(name, verts, faces, uv=None, uv_per_loop=None, mat=None, col=None):
    me = bpy.data.meshes.new(name)
    verts = np.asarray(verts, np.float32)
    faces = np.asarray(faces, np.int32)
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", verts.ravel())
    me.loops.add(faces.size)
    me.loops.foreach_set("vertex_index", faces.ravel())
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", np.arange(0, faces.size, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(faces), 3, np.int32))
    me.update(calc_edges=True)
    me.validate(clean_customdata=False)
    if uv is not None or uv_per_loop is not None:
        layer = me.uv_layers.new(name="UVMap")
        loop_uv = np.asarray(uv, np.float32)[faces.ravel()] if uv is not None else np.asarray(uv_per_loop, np.float32)
        layer.data.foreach_set("uv", loop_uv.ravel())
    if mat:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    (col or bpy.context.scene.collection).objects.link(ob)
    return ob


def decimate(ob, ratio):
    mod = ob.modifiers.new("decimate", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_collapse_triangulate = True


def build_terrain(col):
    d = np.load(ENV / "terrain_detail.npz")
    m_d = image_material("ortho_detail", ENV / "ortho_detail.jpg")
    ob = mesh_object("terrain_detail", d["v"], d["f"], uv=d["uv"], mat=m_d, col=col)
    decimate(ob, 0.35)
    b = np.load(ENV / "terrain_backdrop.npz")
    m_b = image_material("ortho_backdrop", ENV / "ortho_backdrop.jpg")
    ob = mesh_object("terrain_backdrop", b["v"], b["f"], uv=b["uv"], mat=m_b, col=col)
    decimate(ob, 0.5)
    if (ENV / "terrain_horizon.npz").exists():
        h = np.load(ENV / "terrain_horizon.npz")
        m_h = image_material("ortho_horizon", ENV / "ortho_horizon.jpg")
        ob = mesh_object("terrain_horizon", h["v"], h["f"], uv=h["uv"], mat=m_h, col=col)
        decimate(ob, 0.35)
    return m_d, m_b


def build_buildings(col, m_d, m_b):
    b = np.load(ENV / "buildings.npz")
    wall = bpy.data.materials.get(WALL_MAT) or flat_material(WALL_MAT, (0.45, 0.33, 0.25))
    wuv = b["wuv"] / 2.5  # ~2.5 m texture repeat
    mesh_object("building_walls", b["wv"], b["wf"], uv=np.column_stack([wuv[:, 0], wuv[:, 1]]), mat=wall, col=col)
    rv, rf = b["rv"], b["rf"]
    half_d = 320.0
    half_b = 1000.0
    # Roofs: faces fully inside the detail zone use the detail ortho, the rest the backdrop ortho.
    inside_v = (np.abs(rv[:, 0]) < half_d) & (np.abs(rv[:, 1]) < half_d)
    inside_f = inside_v[rf].all(axis=1)
    for name, sel, mat, half in (("roofs_detail", inside_f, m_d, half_d), ("roofs_backdrop", ~inside_f, m_b, half_b)):
        if not sel.any():
            continue
        f = rf[sel]
        used, inv = np.unique(f.ravel(), return_inverse=True)
        v = rv[used]
        uv = np.column_stack([(v[:, 0] + half) / (2 * half), (v[:, 1] + half) / (2 * half)])
        mesh_object(name, v, inv.reshape(-1, 3), uv=uv, mat=mat, col=col)


def build_fences(col):
    """Chain-link fences from scripts/build_fences.py: alpha-textured fabric + galvanized posts/rails."""
    p = ENV / "fences.npz"
    if not p.exists():
        return
    d = np.load(p)
    m = image_material("fence_chainlink", ENV / "chainlink.png", roughness=0.5)
    nt = m.node_tree
    tex = next(n for n in nt.nodes if n.type == "TEX_IMAGE")
    tex.extension = "REPEAT"
    nt.links.new(tex.outputs["Alpha"], nt.nodes["Principled BSDF"].inputs["Alpha"])
    m.surface_render_method = "BLENDED"
    mesh_object("fence_fabric", d["v"], d["f"], uv=d["uv"], mat=m, col=col)
    steel = flat_material("fence_steel", (0.55, 0.56, 0.55), roughness=0.45)
    steel.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.8
    mesh_object("fence_posts", d["pv"], d["pf"], mat=steel, col=col)
    if "gv" in d.files:
        yellow = flat_material("fence_goalpost_yellow", (0.85, 0.65, 0.05), roughness=0.5)
        mesh_object("goalposts", d["gv"], d["gf"], mat=yellow, col=col)
    print(f"fences: {len(d['f'])} fabric tris, {len(d['pf'])} post tris")


def load_prop_mesh(kind, size=None, tex_px=None, trim_ground=False):
    """Import assets/props/<kind>.glb as one mesh datablock (no object), normalised: centred in XY, base at
    z=0, long axis along X, scaled to size=(L, W, H) or, if None, to 1 x 1 x 1 (per-instance scale sets it).

    tex_px: downscale its textures to this size and store them as JPEG (trees are seen small; keeps the glb lean).
    trim_ground: drop wide geometry near the base (Meshy likes to add leaf litter / ground discs to trees).
    """
    glb = ROOT / "assets" / "props" / f"{kind}.glb"
    if not glb.exists():
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    new = [o for o in bpy.data.objects if o not in before]
    src = next(o for o in new if o.type == "MESH")
    bpy.context.view_layer.update()
    src.data.transform(src.matrix_world)
    me = src.data
    for o in new:
        bpy.data.objects.remove(o)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    if trim_ground:
        lo, hi = co.min(0), co.max(0)
        H = hi[2] - lo[2]
        ax = np.median(co[co[:, 2] < lo[2] + 0.3 * H, :2], axis=0)     # trunk axis
        bm = bmesh.new()
        bm.from_mesh(me)
        W = (hi - lo)[:2].max()
        drop = [f for f in bm.faces if f.calc_center_median().z < lo[2] + 0.15 * H
                and (Vector(f.calc_center_median()[:2]) - Vector(ax)).length > 0.08 * W]
        bmesh.ops.delete(bm, geom=drop, context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bm.to_mesh(me)
        bm.free()
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
    lo, hi = co.min(0), co.max(0)
    dims = hi - lo
    co = co - np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
    if dims[1] > dims[0]:
        co = co[:, [1, 0, 2]] * np.array([1, -1, 1])
    target = np.array(size if size is not None else (1.0, 1.0, 1.0), np.float32)
    if size is None:   # unit footprint keeps the crown's aspect: scale both XY by the larger extent
        co *= target / np.array([dims[:2].max(), dims[:2].max(), dims[2]])
    else:
        co *= target / np.array([dims[:2].max(), dims[:2].min(), dims[2]])
    me.vertices.foreach_set("co", co.ravel())
    me.update()
    me.name = kind
    for m in me.materials:
        m.name = f"prop_{kind}"
        nt = m.node_tree
        # With the emission map gone the socket falls back to white at strength 1: the prop would glow.
        for n in nt.nodes:
            if n.type == "BSDF_PRINCIPLED":
                n.inputs["Emission Strength"].default_value = 0.0
        for n in list(nt.nodes):
            img = getattr(n, "image", None)
            if n.type != "TEX_IMAGE" or img is None:
                continue
            targets = {l.to_socket.name for o in n.outputs for l in o.links}
            targets |= {l2.to_socket.name for o in n.outputs for l in o.links if l.to_node.type in ("SEPRGB", "SEPARATE_COLOR")
                        for o2 in l.to_node.outputs for l2 in o2.links}
            if any(t.startswith("Emission") for t in targets) or targets == {"Metallic"}:
                nt.nodes.remove(n)      # Meshy's emission (black) and metallic (all 0) maps: dead weight
                continue
            cap = tex_px or 2048
            if "Normal" in targets or n.outputs[0].links and n.outputs[0].links[0].to_node.type == "NORMAL_MAP":
                cap = min(cap, 1024)
            elif targets <= {"Roughness", "Metallic"}:
                cap = min(cap, 512)
            if max(img.size) > cap:
                img.scale(cap, cap)
            # the glTF exporter (AUTO) keeps PNG unless the image comes from a JPEG file: write one (no alpha needed)
            out = BUILD / "prop_tex"
            out.mkdir(parents=True, exist_ok=True)
            path = out / f"{kind}_{bpy.path.clean_name(img.name)}.jpg"
            if img.packed_file:
                img.unpack(method="WRITE_LOCAL")
            img.filepath_raw = str(path)
            img.file_format = "JPEG"
            bpy.context.scene.render.image_settings.quality = 90
            img.save()
    return me


def place_props(col):
    """Meshy-made props (assets/props/<kind>.glb) at the placements in work/scrub/props.json, as linked
    duplicates so the glb stores each mesh and texture once. Furniture carries length/width/height (one size
    per kind); plants carry crown width w and height h per item. "_paths" are flat ribbons (brick/concrete)."""
    p = ROOT / "work" / "scrub" / "props.json"
    if not p.exists():
        return
    data = json.loads(p.read_text())
    for kind, items in data.items():
        if kind.startswith("_") or not items:
            continue
        it = items[0]
        plant = "w" in it
        me = load_prop_mesh(kind, size=(it["length"], it["width"], it["height"]) if "length" in it else None,
                            tex_px=(2048 if kind.startswith("tree") else 1024) if plant else 1024, trim_ground=plant)
        if me is None:
            print(f"props: no assets/props/{kind}.glb, {len(items)} placements skipped")
            continue
        for k, it in enumerate(items):
            o = bpy.data.objects.new(f"{kind}_{k}", me)
            o.location = (it["x"], it["y"], it["z"] - (0.05 if plant else 0.0))
            o.rotation_euler = (0, 0, it["yaw"])
            if plant:
                o.scale = (it["w"], it["w"], it["h"])
            col.objects.link(o)
        print(f"props: {len(items)} x {kind} ({len(me.polygons)} faces each)")
    build_ground(col, data.get("_ground", []))
    build_paths(col, data.get("_paths", []))


PATH_MATS = {"brick": (0.42, 0.20, 0.14), "concrete": (0.36, 0.35, 0.33), "blue_paint": (0.13, 0.30, 0.50),
             "mulch": (0.16, 0.11, 0.08)}
SURFACE_TEX = {"brick": ("brick_pavers.png", 1.6), "grass": ("lawn.png", 4.0), "plaza": ("plaza_concrete.jpg", 8.0)}   # assets/textures, metres per tile


def surface_material(kind):
    name = f"surface_{kind}"
    if bpy.data.materials.get(name):
        return bpy.data.materials[name]
    tex = SURFACE_TEX.get(kind)
    img = ROOT / "assets" / "textures" / tex[0] if tex else None
    if img is not None and img.exists():
        m = image_material(name, img, roughness=0.95)
        for n in m.node_tree.nodes:
            if n.type == "TEX_IMAGE":
                n.extension = "REPEAT"      # tiled (glTF sampler wrap = repeat)
        return m
    return flat_material(name, PATH_MATS.get(kind, (0.5, 0.5, 0.5)), 0.9)


# Modelled structures (courtyard_layout.SOLIDS): 'z_*' names take the game's own PBR material, the rest are flat.
SOLID_MATS = {"concrete": ("z_clean-concrete", (0.55, 0.55, 0.53)), "brick": (WALL_MAT, (0.45, 0.33, 0.25)),
              "aluminum": ("z_brushed-metal", (0.62, 0.64, 0.66)), "siding": ("z_clapboard-vinyl-siding", (0.74, 0.71, 0.64)),
              "shingle": ("z_grey-asphalt-shingles", (0.28, 0.28, 0.30)), "ceiling_dark": ("solid_ceiling_dark", (0.10, 0.10, 0.11)),
              "white_fascia": ("solid_white_fascia", (0.80, 0.80, 0.78)), "rail": ("solid_rail", (0.06, 0.06, 0.06))}


def build_solids(col, tile=2.0):
    """Prisms from the layout: plan polygon (convex, CCW), bottom and top height per corner. One mesh per material."""
    lay = ROOT / "assets" / "layout" / "courtyard.json"
    solids = json.loads(lay.read_text()).get("solids", []) if lay.exists() else []
    by_mat = {}
    for q in solids:
        P = np.array(q["poly"], np.float64)
        n = len(P)
        zb, zt = np.array(q["zb"], np.float64), np.array(q["zt"], np.float64)
        V, F, UV = by_mat.setdefault(q["material"], ([], [], []))
        def add(pts, uvs, tris):
            k = sum(len(v) for v in V)
            V.append(np.array(pts, np.float32))
            UV.append(np.array(uvs, np.float32) / tile)
            F.append(np.array(tris, np.int32) + k)
        add(np.column_stack([P, zt]), P, [[0, i, i + 1] for i in range(1, n - 1)])
        add(np.column_stack([P, zb]), P, [[0, i + 1, i] for i in range(1, n - 1)])
        d = 0.0
        for i in range(n):
            j = (i + 1) % n
            L = float(np.hypot(*(P[j] - P[i])))
            add([[*P[i], zb[i]], [*P[j], zb[j]], [*P[j], zt[j]], [*P[i], zt[i]]],
                [[d, zb[i]], [d + L, zb[j]], [d + L, zt[j]], [d, zt[i]]], [[0, 1, 2], [0, 2, 3]])
            d += L
    for mat, (V, F, UV) in by_mat.items():
        name, rgb = SOLID_MATS.get(mat, (f"solid_{mat}", (0.5, 0.5, 0.5)))
        m = bpy.data.materials.get(name) or flat_material(name, rgb, 0.85)
        mesh_object(f"solids_{mat}", np.vstack(V), np.vstack(F), uv=np.vstack(UV), mat=m, col=col)
    if solids:
        print(f"solids: {len(solids)} pieces in {len(by_mat)} meshes")


def build_ground(col, patches, lift=0.02):
    """Flat textured patches (e.g. the bridge courtyard lawn) replacing the scan floor, at their grounded z."""
    for g in patches:
        tile = SURFACE_TEX.get(g["material"], (None, g.get("tile", 4.0)))[1]
        if "verts" in g:            # draped (triangulated by scrub_scan.py, follows the lidar ground)
            verts = np.array(g["verts"], np.float32)
            verts[:, 2] += lift
            faces = np.array(g["tris"], np.int32)
        else:
            poly = np.array(g["poly"], np.float32)
            verts = np.column_stack([poly, np.full(len(poly), g["z"] + lift, np.float32)])
            faces = np.array([[0, i, i + 1] for i in range(1, len(poly) - 1)], np.int32)
        uv = verts[:, :2] / tile
        if g.get("raise"):          # raised slab (e.g. the take-off stage): lift the top, add a skirt down to the floor
            k = len(verts)
            verts[:, 2] += g["raise"]
            low = verts.copy()
            low[:, 2] -= g["raise"] + 0.1
            verts = np.vstack([verts, low])
            side = [[i, (i + 1) % k + k, i + k] for i in range(k)] + [[i, (i + 1) % k, (i + 1) % k + k] for i in range(k)]
            faces = np.vstack([faces, np.array(side, np.int32)])
            uv = np.vstack([uv, uv + [0.0, g["raise"] / tile]])
        mesh_object(g["name"], verts, faces, uv=uv, mat=surface_material(g["material"]), col=col)
    if patches:
        print(f"ground patches: {len(patches)}")


def build_paths(col, paths, lift=0.04):
    """Flat ribbons along grounded polylines (x, y, z), lifted a few cm over the scan floor."""
    for pth in paths:
        pts = np.array(pth["pts"], np.float64)
        if pth.get("closed"):
            pts = np.vstack([pts, pts[:1]])
        hw = pth["width"] / 2
        verts, faces, uvs = [], [], []
        dist = 0.0
        for i, q in enumerate(pts):
            a = pts[max(i - 1, 0)]
            b = pts[min(i + 1, len(pts) - 1)]
            t = (b - a)[:2]
            t /= np.linalg.norm(t) + 1e-9
            nrm = np.array([-t[1], t[0]])
            if i:
                dist += float(np.linalg.norm((q - pts[i - 1])[:2]))
            for side in (-1, 1):
                verts.append((q[0] + side * hw * nrm[0], q[1] + side * hw * nrm[1], q[2] + lift))
                tile = SURFACE_TEX.get(pth["material"], (None, 2.0))[1]
                uvs.append((dist / tile, (side + 1) / 2 * pth["width"] / tile))
            if i:
                k = 2 * i
                faces += [(k - 2, k + 1, k - 1), (k - 2, k, k + 1)]   # CCW from above
        mat = surface_material(pth["material"])
        mesh_object(pth["name"], np.array(verts, np.float32), np.array(faces, np.int32), uv=np.array(uvs, np.float32),
                    mat=mat, col=col)
    if paths:
        print(f"paths: {len(paths)}")


def proto_parts(kind):
    """Return {part: (verts, faces, uvs-per-vertex)} for a unit-height low-poly tree."""
    parts = {}
    for part in ("trunk", "crown"):
        bm = bmesh.new()
        if part == "trunk":
            bmesh.ops.create_cone(bm, cap_ends=False, segments=5, radius1=0.035, radius2=0.025, depth=0.45,
                                  matrix=Matrix.Translation((0, 0, 0.225)))
        elif kind == "broadleaf":
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.5,
                                       matrix=Matrix.Translation((0, 0, 0.62)) @ Matrix.Diagonal((1, 1, 0.78, 1)))
        else:
            bmesh.ops.create_cone(bm, cap_ends=True, segments=7, radius1=0.42, radius2=0.0, depth=0.8,
                                  matrix=Matrix.Translation((0, 0, 0.6)))
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        v = np.array([tuple(x.co) for x in bm.verts], np.float32)
        f = np.array([[x.index for x in face.verts] for face in bm.faces], np.int32)
        bm.free()
        uv = np.column_stack([np.arctan2(v[:, 1], v[:, 0]) / (2 * np.pi) * 3, v[:, 2] * 3]).astype(np.float32)
        parts[part] = (v, f, uv)
    return parts


def build_trees(col, tile=100.0, exclude=None, cell=1.0, near=150.0):
    """Lidar trees. Within `near` m of the courtyard: Meshy models (assets/props/tree_*.glb) as linked
    duplicates scaled to each tree's lidar height/crown. Further out: low-poly protos merged into one trunk
    mesh + one crown mesh per 100 m tile (cheap draw calls for the ~2,000 distant trees).

    exclude: set of (i, j) 1 m cells covered by the photogrammetry scan (it has the real trees there).
    """
    meshy = {k: load_prop_mesh(f"tree_{k}", tex_px=1024, trim_ground=True) for k in ("pine", "oak", "autumn")}
    meshy = {k: m for k, m in meshy.items() if m is not None}
    n_meshy = 0
    data = json.loads((ENV / "trees.json").read_text())
    leaf_img = ENV / "foliage.png"
    leaf = image_material("foliage", leaf_img, roughness=0.95) if leaf_img.exists() else flat_material("foliage", (0.13, 0.22, 0.09))
    trunk = bpy.data.materials.get(TRUNK_MAT) or flat_material(TRUNK_MAT, (0.25, 0.18, 0.12))
    protos = {k: proto_parts(k) for k in ("broadleaf", "pine")}
    rng = np.random.default_rng(7)
    tiles = {}
    trees = data["detail"] + data.get("backdrop", [])
    if exclude:
        trees = [t for t in trees if (int(np.floor(t["x"] / cell)), int(np.floor(t["y"] / cell))) not in exclude]
    for t in trees:
        kind = "pine" if rng.random() < 0.55 else "broadleaf"  # coastal NC: loblolly pines + live oaks
        h = t["h"]
        w = max(t["r"] * 2.0, h * 0.35)
        a = rng.uniform(0, 2 * np.pi)
        if meshy and math.hypot(t["x"], t["y"]) < near:
            mk = "pine" if kind == "pine" else ("autumn" if rng.random() < 0.15 else "oak")
            if mk in meshy:
                o = bpy.data.objects.new(f"tree_{mk}_{n_meshy}", meshy[mk])
                o.location = (t["x"], t["y"], t["z"] - 0.1)
                o.rotation_euler = (0, 0, a)
                o.scale = (w, w, h)
                col.objects.link(o)
                n_meshy += 1
                continue
        jit = rng.normal(0, 0.04, (1, 3)).astype(np.float32)
        R = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]], np.float32)
        key = (int(np.floor(t["x"] / tile)), int(np.floor(t["y"] / tile)))
        for part, (v, f, uv) in protos[kind].items():
            vv = v + (jit * (v[:, 2:3] > 0.3)) if part == "crown" else v
            vv = (vv * np.array([w, w, h], np.float32)) @ R.T + np.array([t["x"], t["y"], t["z"] - 0.1], np.float32)
            lst = tiles.setdefault((key, part), [[], [], [], 0])
            lst[0].append(vv); lst[1].append(f + lst[3]); lst[2].append(uv); lst[3] += len(v)
    for ((i, j), part), (vs, fs, uvs, _) in tiles.items():
        mesh_object(f"trees_{part}_{i}_{j}", np.vstack(vs), np.vstack(fs), uv=np.vstack(uvs),
                    mat=trunk if part == "trunk" else leaf, col=col)
    print(f"trees: {n_meshy} Meshy instances within {near:.0f} m, {len(trees) - n_meshy} low-poly")
    return len(trees)


def import_scan(col):
    glb = ROOT / "work" / "dense" / "textured.glb"
    align = json.loads((ROOT / "work" / "align.json").read_text())
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    new = [o for o in bpy.data.objects if o not in before]
    s = align["scale"]
    R = Matrix(align["R"])
    t = Vector(align["t"])
    M = Matrix.Translation(t) @ (R.to_4x4() @ Matrix.Diagonal((s, s, s, 1)))
    # glTF import converts Y-up -> Z-up (x, -z, y); undo that so we're back in COLMAP coordinates first.
    gl2colmap = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0), (0, 0, 0, 1)))
    for o in new:
        for c in o.users_collection:
            c.objects.unlink(o)
        col.objects.link(o)
        if o.parent is None:
            o.matrix_world = M @ gl2colmap @ o.matrix_world
        if o.type == "MESH":
            o.name = "courtyard_scan"
            # The import leaves per-face vertices; weld them (UV seams survive as loop data), which
            # shrinks the exported glb several-fold without changing the surface.
            bm = bmesh.new()
            bm.from_mesh(o.data)
            n0 = len(bm.verts)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
            bm.to_mesh(o.data)
            bm.free()
            o.data.shade_smooth()  # flat shading makes the exporter split every vertex per face
            print(f"scan weld: {n0} -> {len(o.data.vertices)} vertices")
    return new


def scan_arrays(o):
    """World-space vertices, triangles, and the texture colour at each face centroid (0-255)."""
    me = o.data
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    M = np.array(o.matrix_world)
    v = v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    me.calc_loop_triangles()
    f = np.empty(len(me.polygons) * 3, np.int32)
    me.polygons.foreach_get("vertices", f)
    f = f.reshape(-1, 3)
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uvc = uv.reshape(-1, 3, 2).mean(axis=1)
    # TextureMesh may split the atlas into several pages (one material each): sample each face's own page.
    mi = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    col = np.zeros((len(f), 3), np.uint8)
    for k, m in enumerate(me.materials):
        sel = mi == k
        img = next((n.image for n in m.node_tree.nodes if n.type == "TEX_IMAGE"), None) if m and m.node_tree else None
        if img is None or not sel.any():
            continue
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(h, w, 4)
        x = np.clip((uvc[sel, 0] % 1.0) * w, 0, w - 1).astype(int)
        y = np.clip((uvc[sel, 1] % 1.0) * h, 0, h - 1).astype(int)
        col[sel] = (px[y, x, :3] * 255).astype(np.uint8)
        del px
    return v, f, col


def apply_scrub(o):
    """Apply work/scrub/scrub.npz (from scripts/scrub_scan.py): moved vertices + deleted faces.

    Only vertex positions change, so UVs and the texture atlas (the scan's "paint") are untouched.
    """
    p = ROOT / "work" / "scrub" / "scrub.npz"
    if not p.exists() or "--no-scrub" in argv:
        return
    s = np.load(p)
    me = o.data
    if len(me.vertices) != len(s["v"]) or len(me.polygons) != len(s["keep"]):
        print(f"scrub.npz does not match this scan ({len(s['v'])} v / {len(me.vertices)}); skipped")
        return
    Mi = np.array(o.matrix_world.inverted())
    v = s["v"] @ Mi[:3, :3].T + Mi[:3, 3]
    me.vertices.foreach_set("co", v.astype(np.float32).ravel())
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    drop = [bm.faces[i] for i in np.flatnonzero(~s["keep"])]
    bmesh.ops.delete(bm, geom=drop, context="FACES")
    loose = [x for x in bm.verts if not x.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f"scrub applied: {len(drop)} faces dropped, {len(me.polygons)} left")


def spawn_from_flight():
    """Spawn at the first camera position of the flight, facing its initial heading."""
    sp = ROOT / "work" / "spawn.json"
    if sp.exists():
        return json.loads(sp.read_text())
    return {"x": 0.0, "y": 0.0, "z": 1.0, "yaw": 0.0}


def scan_footprint(scan_objs, cell=1.0, dilate=1):
    """Set of (i, j) plan-view cells (cell metres) covered by the scan's vertices."""
    pts = []
    for o in scan_objs:
        if o.type != "MESH":
            continue
        co = np.empty(len(o.data.vertices) * 3, np.float32)
        o.data.vertices.foreach_get("co", co)
        M = np.array(o.matrix_world)
        pts.append(co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3])
    if not pts:
        return set()
    ij = np.unique(np.floor(np.vstack(pts)[:, :2] / cell).astype(int), axis=0)
    key = set(map(tuple, ij))
    for _ in range(dilate):
        key |= {(i + di, j + dj) for i, j in key for di in (-1, 0, 1) for dj in (-1, 0, 1)}
    return key


def ground_patch_cells(cell=1.0, pad=1):
    """(i, j) cells under the layout's ground patches (their scan floor was removed, so the terrain must sink there too)."""
    p = ROOT / "work" / "scrub" / "props.json"
    if not p.exists():
        return set()
    key = set()
    for g in json.loads(p.read_text()).get("_ground", []):
        poly = np.array(g["poly"])
        lo, hi = np.floor(poly.min(0) / cell).astype(int) - pad, np.floor(poly.max(0) / cell).astype(int) + pad
        for i in range(lo[0], hi[0] + 1):
            for j in range(lo[1], hi[1] + 1):
                c = (np.array([i, j]) + 0.5) * cell
                inside, k = False, len(poly) - 1
                for m in range(len(poly)):
                    (xi, yi), (xj, yj) = poly[m], poly[k]
                    if (yi > c[1]) != (yj > c[1]) and c[0] < (xj - xi) * (c[1] - yi) / (yj - yi) + xi:
                        inside = not inside
                    k = m
                if inside:
                    key |= {(i + a, j + b) for a in range(-pad, pad + 1) for b in range(-pad, pad + 1)}
    return key


def sink_terrain_under_scan(key, depth=0.5, cell=1.0):
    """Lower filler terrain under the photogrammetry footprint so the scan ground wins (no z-fighting)."""
    if not key:
        return
    ter = bpy.data.objects["terrain_detail"]
    co = np.empty(len(ter.data.vertices) * 3, np.float32)
    ter.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    ij = np.floor(co[:, :2] / cell).astype(int)
    mask = np.array([(a, b) in key for a, b in ij])
    co[mask, 2] -= depth
    ter.data.vertices.foreach_set("co", co.ravel())
    ter.data.update()
    print(f"sank {mask.sum()} terrain vertices under the scan")


def recentre_on_spawn(spawn):
    """Put the take-off point at the world origin (ground level) facing north.

    The Zone spawns at the origin facing north (-Z in Godot) when it does not use a manifest
    spawn_point, so this makes the level start in the right place either way.
    """
    piv = bpy.data.objects.new("LevelOrigin", None)
    bpy.context.scene.collection.objects.link(piv)
    yaw = spawn["yaw"]
    piv.matrix_world = Matrix.Rotation(-yaw, 4, "Z") @ Matrix.Translation((-spawn["x"], -spawn["y"], -spawn["ground_z"]))
    for o in bpy.data.objects:
        if o is not piv and o.parent is None:
            o.parent = piv
    return yaw


def grade_textures(gain, warm=WARM):
    """Darken/warm photo textures (scan atlas, orthos) for The Zone's lit custom shader."""
    if gain == 1.0:
        return
    out = BUILD / "graded"
    out.mkdir(parents=True, exist_ok=True)
    done = set()
    for m in bpy.data.materials:
        if m.name.startswith(("z_", "fence", "prop_")) or m.name == "foliage" or not m.use_nodes:
            continue
        for n in m.node_tree.nodes:
            img = getattr(n, "image", None)
            if n.type != "TEX_IMAGE" or img is None or img.name in done:
                continue
            w, h = img.size
            px = np.empty(w * h * 4, np.float32)
            img.pixels.foreach_get(px)
            px = px.reshape(-1, 4)
            px[:, :3] = np.clip(px[:, :3] * (gain * np.array(warm, np.float32)), 0.0, 1.0)
            img.pixels.foreach_set(px.ravel())
            path = out / f"{bpy.path.clean_name(img.name)}_{gain:.2f}.jpg"
            if img.packed_file:
                img.unpack(method="WRITE_LOCAL")
            img.filepath_raw = str(path)
            img.file_format = "JPEG"
            bpy.context.scene.render.image_settings.quality = 92
            img.save()
            done.add(img.name)
            print(f"graded {img.name} ({w}x{h}) x{gain} -> {path.name}")


def export(spawn):
    grade_textures(GRADE)
    out = BUILD / "the_zone" / MAP_NAME
    out.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    yaw = recentre_on_spawn(spawn)
    bpy.ops.wm.save_as_mainfile(filepath=str(BUILD / "hoggard.blend"))
    bpy.ops.export_scene.gltf(filepath=str(out / f"{MAP_NAME}.glb"), export_format="GLB", export_apply=True,
                              # AUTO keeps each image's own format: JPEG photos stay JPEG, the chain-link
                              # PNG keeps its alpha (JPEG would make the fences solid).
                              export_image_format="AUTO", export_jpeg_quality=90, export_yup=True,
                              export_extras=False, export_cameras=False, export_lights=False)
    # After recentring, spawn is at the origin facing north. Lift the quad 0.3 m off the ground.
    # The sky is rotated by the same yaw so the sun stays in its real direction relative to the campus.
    manifest = {"assets": [], "skybox": {"sky_rotation": math.degrees(-yaw)},
                "spawn_point": [0.0, spawn["z"] - spawn["ground_z"] + 0.3, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))


def main():
    reset()
    root = collection("Hoggard")
    env = collection("Environment", root)
    m_d, m_b = build_terrain(collection("Terrain", env))
    build_buildings(collection("Buildings", env), m_d, m_b)
    build_fences(collection("Fences", env))
    footprint = set()
    if USE_SCAN and (ROOT / "work" / "dense" / "textured.glb").exists() and (ROOT / "work" / "align.json").exists():
        scan = import_scan(collection("Scan", root))
        mesh = next(o for o in scan if o.type == "MESH")
        if "--dump-scan" in argv:
            out = ROOT / "work" / "scrub"
            out.mkdir(parents=True, exist_ok=True)
            v, f, col = scan_arrays(mesh)
            np.savez_compressed(out / "scan_world.npz", v=v, f=f, col=col)
            print(f"dumped scan: {len(v)} v, {len(f)} f")
            return
        apply_scrub(mesh)
        place_props(collection("Props", root))
        build_solids(collection("Structures", root))
        footprint = scan_footprint(scan) | ground_patch_cells()
        sink_terrain_under_scan(footprint)
    tcol = collection("Trees", env)
    n = build_trees(tcol, exclude=footprint)
    print(f"trees: {n}")
    spawn = spawn_from_flight()
    spawn.setdefault("ground_z", spawn["z"] - 0.3)
    export(spawn)
    print("export done")


main()
