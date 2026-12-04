"""Dump structure of a .blend (collections, objects, custom props, text blocks) as JSON to stdout."""
import bpy, json, sys
def walk(col):
    out = {"name": col.name, "objects": [], "children": []}
    for o in col.objects:
        d = {"n": o.name, "t": o.type, "loc": [round(v,2) for v in o.location], "dim": [round(v,2) for v in o.dimensions]}
        if o.type == 'MESH':
            d["v"] = len(o.data.vertices); d["mats"] = [m.name for m in o.data.materials if m][:6]
        if o.keys(): d["props"] = {k: str(o[k])[:120] for k in o.keys()}
        if o.modifiers: d["mods"] = [m.type for m in o.modifiers]
        if o.instance_collection: d["inst"] = o.instance_collection.name
        out["objects"].append(d)
    out["children"] = [walk(c) for c in col.children]
    if col.keys(): out["props"] = {k: str(col[k])[:120] for k in col.keys()}
    return out
sc = bpy.context.scene
res = {"scenes": [s.name for s in bpy.data.scenes], "unit": sc.unit_settings.system, "scale": sc.unit_settings.scale_length,
       "tree": walk(sc.collection),
       "texts": {t.name: t.as_string()[:8000] for t in bpy.data.texts},
       "materials": [m.name for m in bpy.data.materials],
       "images": [(i.name, i.filepath) for i in bpy.data.images][:80],
       "scene_props": {k: str(sc[k])[:300] for k in sc.keys()},
       "node_groups": [g.name for g in bpy.data.node_groups],
       "addons_hint": [t.name for t in bpy.data.texts if t.name.endswith('.py')]}
print("@@JSON@@" + json.dumps(res))
