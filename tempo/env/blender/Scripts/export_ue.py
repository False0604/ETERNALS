"""Exports the street kit for Unreal Engine 5 and checks the result.

Run from tempo/env/blender after build_kit.py:
    blender -b Scenes/ETERNALS_StreetKit.blend -P Scripts/export_ue.py

Writes Exports/ (the transfer package):
    FBX/<Category>/SM_*.fbx    one file per mesh, with its UCX_ collision; glass parts are their own file
    Textures/<Set>/T_*.png     every texture set the kit uses
    manifest.json              assets, material slots, Nanite flags, sockets, triangle counts, materials
    layout.json                the test street in Unreal space (cm, left-handed) plus lights and cameras
    validation_report.md       result of re-importing every FBX into an empty scene

Coordinate convention: Blender (x, y, z) metres -> Unreal (x, -y, z) centimetres. FBX is written
X forward / Z up with unit scale applied, so Unreal's "Convert Scene" maps it the same way.
Blender yaw (counter-clockwise from above) becomes Unreal yaw = -yaw.
"""
import json
import re
import math
import os
import shutil
import sys

import bpy
from mathutils import Euler, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kit_common  # noqa: E402
import pbr_textures  # noqa: E402

ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "Exports")
FBX_DIR = os.path.join(OUT, "FBX")
TEX_OUT = os.path.join(OUT, "Textures")

# Photometric targets for Unreal, by light role (Blender watts do not convert one to one).
# Street light: 60 W LED luminaire, ~7000 lm. Shop: two 600 x 600 LED panels, ~3400 lm per bay.
LIGHT_UE = {
    "L_Street": dict(type="SpotLight", lumens=7000, kelvin=3000, outer_cone=65, inner_cone=40, radius_cm=2200,
                     source_radius_cm=12),
    "L_Shop": dict(type="RectLight", lumens=3400, kelvin=3500, width_cm=60, height_cm=120, radius_cm=900),
    "L_SignNoodle": dict(type="RectLight", lumens=500, kelvin=3200, width_cm=350, height_cm=30, radius_cm=600),
    "L_SignPharmacy": dict(type="PointLight", lumens=250, color=(0.1, 1.0, 0.35), radius_cm=500, source_radius_cm=25),
    "L_Display": dict(type="RectLight", lumens=60, color=(0.4, 0.8, 1.0), width_cm=100, height_cm=60, radius_cm=300),
    "L_Moon": dict(type="DirectionalLight", lux=0.3, kelvin=9000),
}


def ue_loc(v):
    return [round(v[0] * 100, 3), round(-v[1] * 100, 3), round(v[2] * 100, 3)]


def ue_dir_rot(direction):
    """Pitch/yaw (degrees) of an Unreal actor whose +X should point along a Blender direction."""
    d = Vector((direction[0], -direction[1], direction[2])).normalized()
    pitch = math.degrees(math.asin(max(-1, min(1, d.z))))
    yaw = math.degrees(math.atan2(d.y, d.x))
    return {"pitch": round(pitch, 3), "yaw": round(yaw, 3), "roll": 0.0}


def tri_count(me):
    return sum(len(p.vertices) - 2 for p in me.polygons)


def kit_objects():
    lc = bpy.context.view_layer.layer_collection.children["KIT"]
    lc.exclude = False
    objs = []
    for c in bpy.data.collections["KIT"].children:
        for o in c.objects:
            objs.append(o)
    return objs


def export_fbx(obj, collisions, path):
    bpy.ops.object.select_all(action="DESELECT")
    for o in [obj] + collisions:
        o.hide_set(False)
        o.select_set(True)
    bpy.context.view_layer.objects.active = obj
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bpy.ops.export_scene.fbx(
        filepath=path, use_selection=True, object_types={"MESH"}, global_scale=1.0, apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_UNITS", axis_forward="X", axis_up="Z", bake_space_transform=False,
        use_mesh_modifiers=True, mesh_smooth_type="FACE", use_tspace=True, use_triangles=False,
        use_custom_props=False, add_leaf_bones=False, bake_anim=False, path_mode="STRIP", embed_textures=False,
        use_metadata=True)


def material_manifest():
    out = {}
    for name, spec in kit_common.MATS.items():
        maps = {}
        ts = spec.get("set")
        if ts:
            for m in ("BC", "ORM", "N", "H", "E"):
                if os.path.exists(kit_common.tex_path(ts, m)):
                    maps[m] = f"T_{ts}_{m}"
        if spec.get("wet"):
            maps["Wetness"] = "T_MacroWetness_M"
        params = {k: spec[k] for k in ("tint", "rough_mul", "emit", "color", "rough") if k in spec}
        if spec.get("tile"):
            params["tile_m"] = spec["tile"]
        params["wet"] = bool(spec.get("wet"))
        out["MI_" + name] = {"master": spec["master"], "blender_material": "M_" + name, "textures": maps,
                             "params": params}
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    if os.path.isdir(FBX_DIR):
        shutil.rmtree(FBX_DIR)
    objs = kit_objects()
    ucx = {}
    for o in objs:
        if o.name.startswith("UCX_"):
            ucx.setdefault(o.get("kit_owner"), []).append(o)
    assets = {}
    for o in objs:
        if o.type != "MESH" or o.name.startswith("UCX_"):
            continue
        if "." in o.name:
            raise ValueError(f"{o.name}: Unreal asset names cannot contain '.'")
        cat = o.get("kit_category", "Misc")
        rel = f"FBX/{cat}/{o.name}.fbx"
        export_fbx(o, ucx.get(o.name, []), os.path.join(OUT, rel))
        dims = [round(x, 4) for x in o.dimensions]
        assets[o.name] = {
            "fbx": rel, "category": cat, "nanite": bool(o.get("kit_nanite", False)),
            "material_slots": ["MI_" + m.name[2:] for m in o.data.materials],
            "companions": list(o.get("kit_companions", [])),
            "sockets": {k: list(v) for k, v in o.get("kit_sockets", {}).items()},
            "triangles": tri_count(o.data), "collision_hulls": len(ucx.get(o.name, [])),
            "bounds_m": dims, "uv_sets": [l.name for l in o.data.uv_layers],
        }
        print("exported", rel)

    # textures
    if os.path.isdir(TEX_OUT):
        shutil.rmtree(TEX_OUT)
    used_sets = {s["set"] for s in kit_common.MATS.values() if s.get("set")} | {"MacroWetness"}
    for ts in sorted(used_sets):
        shutil.copytree(os.path.join(kit_common.TEX_DIR, ts), os.path.join(TEX_OUT, ts))
    tex_info = {}
    for ts in sorted(used_sets):
        for f in sorted(os.listdir(os.path.join(TEX_OUT, ts))):
            m = f[:-4].split("_")[-1]
            tex_info[f[:-4]] = {"file": f"Textures/{ts}/{f}", "srgb": m in ("BC", "E"),
                                "compression": {"BC": "Default", "E": "Default", "N": "Normalmap", "ORM": "Masks",
                                                "H": "Grayscale", "M": "Grayscale"}[m],
                                "flip_green": m == "N",
                                "coverage_m": pbr_textures.SETS[ts][1]}

    manifest = {"units": "Blender metres; FBX unit scale applied, Unreal reads centimetres",
                "axes": "Blender (x,y,z) -> Unreal (x,-y,z); asset fronts face Blender -Y = Unreal +Y",
                "assets": assets, "materials": material_manifest(), "textures": tex_info}
    json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w"), indent=1)

    # layout of the test street
    inst, lights, cams = [], [], []
    for o in bpy.data.collections["STREET"].all_objects:
        if o.type == "MESH" and o.get("kit_asset"):
            ov = {}
            for k, v in dict(o.get("kit_overrides", {})).items():
                if k != v:
                    ov["MI_" + k] = "MI_" + v
            inst.append({"asset": o["kit_asset"], "location_cm": ue_loc(o.location),
                         "yaw": round(-math.degrees(o.rotation_euler.z), 4), "overrides": ov,
                         "group": o.users_collection[0].name})
        elif o.type == "LIGHT":
            role = o.name.split(".")[0]
            d = o.matrix_world.to_3x3() @ Vector((0, 0, -1))
            e = dict(LIGHT_UE.get(role, {}))
            e.update({"role": role, "location_cm": ue_loc(o.matrix_world.translation), "rotation": ue_dir_rot(d),
                      "blender_type": o.data.type, "blender_watts": o.data.energy})
            lights.append(e)
        elif o.type == "CAMERA":
            d = o.matrix_world.to_3x3() @ Vector((0, 0, -1))
            fov = math.degrees(o.data.angle)
            cams.append({"name": o.name, "location_cm": ue_loc(o.location), "rotation": ue_dir_rot(d),
                         "horizontal_fov": round(fov, 3)})
    json.dump({"instances": inst, "lights": lights, "cameras": cams}, open(os.path.join(OUT, "layout.json"), "w"),
              indent=1)
    print(f"layout: {len(inst)} instances, {len(lights)} lights, {len(cams)} cameras")
    validate(assets)


def validate(assets):
    """Re-import every FBX into an empty scene and compare against the source."""
    rows, failures = [], 0
    for name, a in sorted(assets.items()):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=os.path.join(OUT, a["fbx"]), axis_forward="X", axis_up="Z")
        meshes = {re.sub(r"\.\d{3}$", "", o.name): o for o in bpy.context.scene.objects if o.type == "MESH"}
        problems = []
        o = meshes.get(name)
        if not o:
            problems.append("mesh missing")
        else:
            bpy.context.view_layer.update()
            dims = [round(x, 3) for x in o.dimensions]
            if any(abs(x - y) > 0.005 for x, y in zip(dims, a["bounds_m"])):
                problems.append(f"bounds {dims} != {a['bounds_m']}")
            if len(o.data.uv_layers) != 2:
                problems.append(f"{len(o.data.uv_layers)} UV sets")
            mats = ["MI_" + m.name[2:] for m in o.data.materials if m]
            if mats != a["material_slots"]:
                problems.append(f"materials {mats}")
            if tri_count(o.data) != a["triangles"]:
                problems.append("triangle count changed")
        nucx = len([k for k in meshes if k.startswith("UCX_")])
        if nucx != a["collision_hulls"]:
            problems.append(f"{nucx} collision hulls, expected {a['collision_hulls']}")
        failures += bool(problems)
        rows.append(f"| {name} | {a['triangles']} | {a['collision_hulls']} | {'yes' if a['nanite'] else 'no'} | "
                    f"{'OK' if not problems else '; '.join(problems)} |")
    lines = ["# FBX validation (Blender round trip)", "",
             "Each FBX was imported back into an empty Blender scene and compared with the source mesh:",
             "bounds (5 mm tolerance), UV set count, material slot order, triangle count and UCX hulls.",
             "This proves the files are complete and correctly scaled. It does not prove how Unreal reads",
             "them; that is the import checklist in docs/PIPELINE.md.", "",
             f"Result: {len(assets) - failures} of {len(assets)} assets passed.", "",
             "| Asset | Triangles | Collision hulls | Nanite | Result |", "|---|---|---|---|---|"] + rows
    open(os.path.join(OUT, "validation_report.md"), "w").write("\n".join(lines) + "\n")
    print(f"validation: {len(assets) - failures}/{len(assets)} passed")


main()
