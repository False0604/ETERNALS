"""Exports the street kit for the three.js game (tempo/game3d).

Run from tempo/env/blender after build_kit.py:
    blender -b Scenes/ETERNALS_StreetKit.blend -P Scripts/export_web.py

Writes tempo/game3d/public/kit/:
    models/SM_*.glb      geometry only (two UV sets, normals, named material slots, no images)
    textures/T_*.jpg|png web copies of the PBR maps (JPEG where there is no alpha)
    kit.json             materials (maps + parameters, same as the Unreal instances), placements,
                         lights and colliders, all in three.js space

Space: glTF is Y up. Blender (x, y, z) becomes three.js (x, z, -y); Blender yaw becomes rotation.y.
The game rebuilds every material from kit.json, the same way Unreal does, so the Blender preview
shaders are never relied on.
"""
import json
import math
import os
import shutil
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kit_common  # noqa: E402

TEMPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
OUT = os.path.join(TEMPO, "game3d", "public", "kit")
MODELS = os.path.join(OUT, "models")
TEXOUT = os.path.join(OUT, "textures")

# assets the player cannot walk through: collider = world-space footprint of the placed mesh
SOLID_CATEGORIES = {"Architecture"}
SOLID_ASSETS = {"SM_Street_Light_8m", "SM_Street_Bollard", "SM_Street_UtilityCabinet"}

LIGHT_WEB = {   # three.js intensities (candela-like, physically based lights in r155+)
    "L_Street": dict(type="spot", intensity=260, distance=24, angle=65, penumbra=0.6, color=(1.0, 0.78, 0.56)),
    "L_Shop": dict(type="point", intensity=14, distance=7, color=(1.0, 0.86, 0.7)),
    "L_SignNoodle": dict(type="point", intensity=6, distance=6, color=(1.0, 0.82, 0.62)),
    "L_SignPharmacy": dict(type="point", intensity=4, distance=5, color=(0.1, 1.0, 0.35)),
    "L_Display": dict(type="point", intensity=1.5, distance=3, color=(0.4, 0.8, 1.0)),
}


def to_three(v):
    return [round(v[0], 4), round(v[2], 4), round(-v[1], 4)]


def export_models():
    if os.path.isdir(MODELS):
        shutil.rmtree(MODELS)
    os.makedirs(MODELS)
    bpy.context.view_layer.layer_collection.children["KIT"].exclude = False
    names = []
    for c in bpy.data.collections["KIT"].children:
        for o in c.objects:
            if o.type != "MESH" or o.name.startswith("UCX_"):
                continue
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            bpy.ops.export_scene.gltf(filepath=os.path.join(MODELS, o.name + ".glb"), export_format="GLB",
                                      use_selection=True, export_yup=True, export_materials="EXPORT",
                                      export_image_format="NONE", export_texcoords=True, export_normals=True,
                                      export_tangents=False, export_cameras=False, export_lights=False,
                                      export_extras=False)
            names.append(o.name)
    return names


def _half(src):
    """Load a PNG and return a 512 px image (2 x 2 box filter) as a new Blender image, values untouched."""
    import numpy as np
    img = bpy.data.images.load(src)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    px = px.reshape(h, w, 4)
    if w > 512:
        px = px.reshape(h // 2, 2, w // 2, 2, 4).mean(axis=(1, 3))
    nh, nw = px.shape[:2]
    out = bpy.data.images.new("web", nw, nh, alpha=True, float_buffer=False, is_data=True)
    out.pixels.foreach_set(px.ravel())
    return out


def export_textures():
    if os.path.isdir(TEXOUT):
        shutil.rmtree(TEXOUT)
    os.makedirs(TEXOUT)
    used = {s["set"] for s in kit_common.MATS.values() if s.get("set")} | {"MacroWetness"}
    scene = bpy.context.scene
    files = {}
    for ts in sorted(used):
        folder = os.path.join(kit_common.TEX_DIR, ts)
        for f in sorted(os.listdir(folder)):
            stem = f[:-4]
            img = _half(os.path.join(folder, f))
            alpha = stem.endswith("_BC") and ts in ("RoadPaint", "DecalStreaks", "DecalGround")
            lossless = alpha or stem.endswith("_N")       # alpha and normals stay PNG
            name = f if lossless else stem + ".jpg"
            img.filepath_raw = os.path.join(TEXOUT, name)
            img.file_format = "PNG" if lossless else "JPEG"
            scene.render.image_settings.quality = 88
            img.save()
            bpy.data.images.remove(img)
            files[stem] = name
    return files


def materials(files):
    out = {}
    for name, spec in kit_common.MATS.items():
        ts = spec.get("set")
        maps = {}
        if ts:
            for m in ("BC", "ORM", "N", "E"):
                key = f"T_{ts}_{m}"
                if key in files:
                    maps[m] = files[key]
        out["M_" + name] = {"master": spec["master"], "maps": maps,
                            **{k: spec[k] for k in ("tint", "rough_mul", "emit", "color", "rough", "wet") if k in spec}}
    out["_wetness"] = files["T_MacroWetness_M"]
    return out


def footprint(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return {"x": round(cx, 3), "z": round(-cy, 3), "hx": round((max(xs) - min(xs)) / 2, 3),
            "hz": round((max(ys) - min(ys)) / 2, 3)}


def layout():
    inst, lights, colliders = [], [], []
    for o in bpy.data.collections["STREET"].all_objects:
        if o.type == "MESH" and o.get("kit_asset"):
            a = o["kit_asset"]
            ov = {"M_" + k: "M_" + v for k, v in dict(o.get("kit_overrides", {})).items() if k != v}
            inst.append({"a": a, "p": to_three(o.location), "r": round(o.rotation_euler.z, 5), **({"o": ov} if ov else {})})
            src = bpy.data.objects[a]
            if src.get("kit_category") in SOLID_CATEGORIES and not a.endswith("_Glass") or a in SOLID_ASSETS:
                if a.startswith("SM_Arch_FloorBand") or a.startswith("SM_Arch_Parapet"):
                    continue
                if o.location.z > 1.0:          # only things at ground level block the player
                    continue
                colliders.append(footprint(o))
        elif o.type == "LIGHT":
            role = o.name.split(".")[0]
            if role not in LIGHT_WEB:
                continue
            d = o.matrix_world.to_3x3() @ Vector((0, 0, -1))
            e = dict(LIGHT_WEB[role])
            e.update({"role": role, "p": to_three(o.matrix_world.translation), "d": to_three(d)})
            lights.append(e)
    cams = {}
    for o in bpy.data.collections["Cameras"].objects:
        d = o.matrix_world.to_3x3() @ Vector((0, 0, -1))
        cams[o.name] = {"p": to_three(o.location), "d": to_three(d)}
    return inst, lights, colliders, cams


def main():
    names = export_models()
    files = export_textures()
    inst, lights, colliders, cams = layout()
    data = {"models": sorted(names), "materials": materials(files), "instances": inst, "lights": lights,
            "colliders": colliders, "cameras": cams,
            "bounds": {"xmin": -24.0, "xmax": 39.9, "zmin": -24.0, "zmax": 24.0}}
    json.dump(data, open(os.path.join(OUT, "kit.json"), "w"), separators=(",", ":"))
    print(f"web export: {len(names)} models, {len(files)} textures, {len(inst)} placements, "
          f"{len(lights)} lights, {len(colliders)} colliders")


main()
