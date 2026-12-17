"""Builds the ETERNALS street kit, assembles a 48 m test street from it, lights it and renders it.

Run from tempo/env/blender:
    blender -b --factory-startup -P Scripts/build_kit.py                 build, save .blend, render
    blender -b --factory-startup -P Scripts/build_kit.py -- --no-render  build and save only

Outputs
    Scenes/ETERNALS_StreetKit.blend   KIT collection (one object per asset, excluded from the view layer)
                                      and STREET collection (linked duplicates of the kit, lights, cameras)
    ../renders/after_<camera>.png     comparison renders, same cameras as render_before.py
"""
import math
import os
import random
import sys

import bpy
from mathutils import Euler, Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kit_assets  # noqa: E402
import kit_common  # noqa: E402
import pbr_textures  # noqa: E402

ROOT = os.path.dirname(HERE)
SCENE_PATH = os.path.join(ROOT, "Scenes", "ETERNALS_StreetKit.blend")
RENDERS = os.path.join(os.path.dirname(ROOT), "renders")
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

FACADE_Y = 9.9          # road half-width 6 + kerb 0.3 + pavement 3.6
BAY = kit_assets.BAY
FLOOR = kit_assets.FLOOR
GROUND = kit_assets.GROUND


# ------------------------------------------------------------------ helpers
def coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c


KIT = {}            # asset name -> object
STREET = None
COLLS = {}


def place(asset, loc, rot_z=0.0, group="Misc", overrides=None, name=None):
    """Linked duplicate of a kit asset (and its glass companion) in the street."""
    src = KIT[asset]
    targets = [src] + [KIT[c] for c in src.get("kit_companions", [])]
    made = []
    for s in targets:
        o = bpy.data.objects.new(f"{name or group}_{s.name}", s.data)
        o.location = loc
        o.rotation_euler = (0, 0, rot_z)
        o["kit_asset"] = s.name
        if group not in COLLS:
            COLLS[group] = coll(group, STREET)
        COLLS[group].objects.link(o)
        if overrides and s is src:
            o["kit_overrides"] = overrides
            for i, slot in enumerate(o.material_slots):
                base = slot.material.name[2:] if slot.material else ""
                if base in overrides:
                    slot.link = "OBJECT"
                    slot.material = kit_common.material(overrides[base])
        made.append(o)
    return made[0]


def world_socket(obj, name):
    s = KIT[obj["kit_asset"]].get("kit_sockets", {}).get(name)
    if not s:
        return None
    m = obj.matrix_world
    loc = m @ Vector(s[:3])
    rot = (m.to_3x3() @ Euler(s[3:]).to_matrix()).to_euler()
    return loc, rot


def add_light(kind, loc, rot, energy, color, size=0.3, size_y=None, spot=None, name="L", group="Lights"):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    if kind == "SPOT":
        ld.spot_size = spot or math.radians(120)
        ld.spot_blend = 0.7
        ld.shadow_soft_size = size
    elif kind == "AREA":
        ld.shape = "RECTANGLE"
        ld.size = size
        ld.size_y = size_y or size
    else:
        ld.shadow_soft_size = size
    o = bpy.data.objects.new(name, ld)
    o.location = loc
    o.rotation_euler = rot
    if group not in COLLS:
        COLLS[group] = coll(group, STREET)
    COLLS[group].objects.link(o)
    return o


def kelvin(k):
    """Approximate RGB of a black body, good enough for 2700-6500 K practical lights."""
    t = k / 100.0
    r = 1.0 if t <= 66 else min(1, 1.292936186 * (t - 60) ** -0.1332047592)
    g = (0.390081579 * math.log(t) - 0.631841444) if t <= 66 else 1.129890861 * (t - 60) ** -0.0755148492
    b = 1.0 if t >= 66 else (0 if t <= 19 else 0.543206789 * math.log(t - 10) - 1.19625409)
    return (max(0, min(1, r)), max(0, min(1, g)), max(0, min(1, b)))


# ------------------------------------------------------------------ build kit
def build_kit():
    root = coll("KIT")
    for fn in kit_assets.ASSETS:
        a = fn()
        c = COLLS.get("KIT_" + a.category) or coll("KIT_" + a.category, root)
        COLLS["KIT_" + a.category] = c
        objs = a.finalize(c)
        for o in objs.values():
            KIT[o.name] = o
        print(f"kit: {a.name}")
    bpy.context.view_layer.layer_collection.children["KIT"].exclude = True


# ------------------------------------------------------------------ street layout
BUILDINGS = [
    # side, first bay, bays, upper floors, wall material, ground floor per bay, window pattern
    ("N", 0, 6, 5, "Render_Warm", ["shutter", "shutter", "door", "window", "window", "door"], "ABSABA"),
    ("N", 6, 4, 7, "Render_Teal", ["door", "window", "window", "door"], "BAAB"),
    ("N", 10, 6, 4, "Concrete", ["window", "door", "shutter", "window", "door", "window"], "AASAAB"),
    ("S", 0, 8, 6, "Render_Grey", ["door", "window", "shutter", "shutter", "window", "door", "window", "window"], "ABABSABA"),
    ("S", 8, 8, 5, "Render_Warm", ["window", "door", "window", "window", "shutter", "door", "window", "door"], "BAABAABS"),
]
SHOP = {"window": "SM_Arch_Shopfront_Window", "door": "SM_Arch_Shopfront_Door", "shutter": "SM_Arch_Shopfront_Shutter"}
BAYS = {"A": "SM_Arch_Bay_WindowA", "B": "SM_Arch_Bay_WindowB", "S": "SM_Arch_Bay_Solid"}


def terrace(xf, rz, ys, floors, wall, g, lit_rng, shops):
    """A row of bays facing along X (rz = +-pi/2), front face on x = xf."""
    for k, y in enumerate(ys):
        place(SHOP[shops[k % len(shops)]], (xf, y, 0), rz, group=g, overrides={"Render_Warm": wall})
        for f in range(floors):
            z = GROUND + f * FLOOR
            kind = "ABAS"[(k + f) % 4]
            ov = {"Render_Warm": wall}
            if kind in "AB":
                ov["Interior_Lit"] = "Interior_Lit" if lit_rng.random() < 0.5 else "Interior_Dark"
            place(BAYS[kind], (xf, y, z), rz, group=g, overrides=ov)
            place("SM_Arch_FloorBand_3m", (xf, y, z), rz, group=g)
        place("SM_Arch_Parapet_3m", (xf, y, GROUND + floors * FLOOR), rz, group=g, overrides={"Render_Warm": wall})


def bay_x(i):
    return -22.5 + BAY * i


def street():
    rng = random.Random(7)
    # road, markings, drainage
    for k in range(6):
        x = -20 + 8 * k
        place("SM_Street_Road_8m", (x, 0, 0), group="Road")
        place("SM_Street_RoadMarking_Dash3m", (x, 0, 0), group="Road")
    for side, ys, rz in (("N", 1, 0.0), ("S", -1, math.pi)):
        for k in range(48):                                    # 1 m kerbs with a few mm of settlement
            x = -23.5 + k
            place("SM_Street_Kerb_1m", (x, 6.0 * ys, rng.uniform(-0.004, 0.0)),
                  rz + math.radians(rng.uniform(-0.15, 0.15)), group="Kerb")
        for k in range(10):
            place("SM_Street_Pavement_480x360cm", (-21.6 + 4.8 * k, 6.3 * ys, 0), rz, group="Pavement")
    for x in (-20, -4, 12):
        place("SM_Street_GullyGrate", (x, 5.75, 0.01), group="Road")
    for x in (-12, 4, 20):
        place("SM_Street_GullyGrate", (x, -5.75, 0.01), math.pi, group="Road")
    place("SM_Street_ManholeCover", (6, 2.4, 0.075), group="Road")

    # buildings
    lit_rng = random.Random(23)
    tallest_at = {}
    for side, b0, nb, floors, wall, shops, pattern in BUILDINGS:
        ys, rz = (FACADE_Y, 0.0) if side == "N" else (-FACADE_Y, math.pi)
        g = f"Bldg_{side}{b0:02d}"
        for i in range(nb):
            x = bay_x(b0 + i)
            place(SHOP[shops[i]], (x, ys, 0), rz, group=g, overrides={"Render_Warm": wall})
            for f in range(floors):
                z = GROUND + f * FLOOR
                kind = pattern[i]
                ov = {"Render_Warm": wall}
                if kind in "AB":
                    ov["Interior_Lit"] = "Interior_Lit" if lit_rng.random() < 0.5 else "Interior_Dark"
                place(BAYS[kind], (x, ys, z), rz, group=g, overrides=ov)
                place("SM_Arch_FloorBand_3m", (x, ys, z), rz, group=g)
                # AC units hang under some windows; same household, same floor, so not on every bay
                if kind in "AB" and lit_rng.random() < 0.35:
                    off = 0.85 if kind == "A" else 0.0
                    place("SM_Prop_ACUnit", (x + (off if side == "N" else -off), ys, z + 0.12), rz, group=g)
            place("SM_Arch_Parapet_3m", (x, ys, GROUND + floors * FLOOR), rz, group=g, overrides={"Render_Warm": wall})
        # downpipe at the building's left end
        dx = bay_x(b0) - BAY / 2 + 0.45
        if side == "S":
            dx = bay_x(b0 + nb - 1) + BAY / 2 - 0.45
        place("SM_Prop_Downpipe_Shoe", (dx, ys, 0), rz, group=g)
        for f in range(floors):
            place("SM_Prop_Downpipe_320cm", (dx, ys, GROUND + f * FLOOR), rz, group=g)
        for edge in (b0, b0 + nb):
            key = (side, edge)
            tallest_at[key] = max(tallest_at.get(key, 0), floors)
    for (side, edge), floors in tallest_at.items():
        ys, rz = (FACADE_Y, 0.0) if side == "N" else (-FACADE_Y, math.pi)
        x = -24 + BAY * edge
        x = min(max(x, -23.78), 23.78)
        place("SM_Arch_Pier_Ground", (x, ys, 0), rz, group="Piers")
        for f in range(floors):
            place("SM_Arch_Pier", (x, ys, GROUND + f * FLOOR), rz, group="Piers")

    # far end of the street: cross road, then a terrace facing back down the street (front toward -X)
    for k in range(7):
        place("SM_Street_Road_8m", (30.0, -24 + 8 * k, 0), math.pi / 2, group="Road")
    terrace(39.9, -math.pi / 2, [22.5 - BAY * k for k in range(16)], 6, "Render_Grey", "Bldg_End", lit_rng,
            ["door", "window", "shutter", "window"])
    # west end: the street is a dead end against an older, lower terrace facing back up the street (+X)
    terrace(-24.0, math.pi / 2, [-9.0 + BAY * k for k in range(7)], 4, "Render_Teal", "Bldg_West", lit_rng,
            ["window", "shutter", "door", "window", "window", "shutter", "door"])
    # flank walls where the street buildings meet the cross road (front toward +X)
    for ys, floors in ((1, 4), (-1, 5)):
        for k in range(3):
            y = ys * (FACADE_Y + 1.5 + BAY * k)
            for z in (0.0, GROUND - FLOOR) + tuple(GROUND + f * FLOOR for f in range(floors)):
                place("SM_Arch_Bay_Solid", (24.0, y, z), math.pi / 2, group="Bldg_Flank",
                      overrides={"Render_Warm": "Concrete" if ys > 0 else "Render_Warm"})
            place("SM_Arch_Parapet_3m", (24.0, y, GROUND + floors * FLOOR), math.pi / 2, group="Bldg_Flank",
                  overrides={"Render_Warm": "Concrete" if ys > 0 else "Render_Warm"})
    for k in range(10):
        place("SM_Street_Pavement_480x360cm", (36.3, -21.6 + 4.8 * k, 0), -math.pi / 2, group="Pavement")

    # signage: one lit sign per open business, nothing on shut shops but the old vinyl
    place("SM_Sign_Fascia_Laundry", (bay_x(0) + BAY / 2, FACADE_Y - 0.15, 3.95), group="Signs")
    place("SM_Sign_Fascia_NoodleBar", (bay_x(2) + BAY / 2, FACADE_Y - 0.15, 3.95), group="Signs")
    place("SM_Sign_Blade_PharmacyCross", (-6 + 0.0, FACADE_Y - 0.2, 5.6), group="Signs")
    place("SM_Prop_InfoDisplay", (0.0, -FACADE_Y + 0.2, 2.1), math.pi, group="Signs")

    # street furniture
    for x in (-16, 0, 16):
        place("SM_Street_Light_8m", (x, 6.75, 0.15), group="StreetLights")
    for x in (-8, 8):
        place("SM_Street_Light_8m", (x, -6.75, 0.15), math.pi, group="StreetLights")
    for x in (-17.0, -15.6, -14.2):
        place("SM_Street_Bollard", (x, 6.6, 0.15), group="Furniture")
    place("SM_Street_UtilityCabinet", (10.5, -9.35, 0.15), math.pi, group="Furniture")

    # ground decals
    place("SM_Decal_Ground_OilStain", (3.0, -3.4, 0.065), 0.4, group="Decals")
    place("SM_Decal_Ground_TyreScuff", (-9.0, 3.2, 0.06), math.pi / 2, group="Decals")
    place("SM_Decal_Ground_Silt", (-20.0, 5.2, 0.02), math.pi, group="Decals")
    place("SM_Decal_Ground_Gum", (-15.5, 8.0, 0.15), 0.0, group="Decals")
    place("SM_Decal_Ground_Gum", (1.5, -8.2, 0.15), 1.1, group="Decals")


# ------------------------------------------------------------------ lighting
def lighting():
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    sodium = kelvin(3000)
    for o in COLLS["StreetLights"].objects:
        if not o.get("kit_asset", "").endswith("Light_8m"):
            continue
        loc, rot = world_socket(o, "Light_Main")
        add_light("SPOT", loc, rot, 1800, sodium, size=0.25, spot=math.radians(130), name="L_Street")
    for g, c in COLLS.items():
        if not g.startswith("Bldg_"):
            continue
        for o in c.objects:
            a = o.get("kit_asset", "")
            if a in ("SM_Arch_Shopfront_Window", "SM_Arch_Shopfront_Door"):
                loc, rot = world_socket(o, "Light_Interior")
                add_light("AREA", loc, rot, 70, kelvin(3500), size=0.8, size_y=1.4, name="L_Shop")
    for o in COLLS["Signs"].objects:
        a = o.get("kit_asset", "")
        if a == "SM_Sign_Fascia_NoodleBar":
            loc, rot = world_socket(o, "Light_Sign")
            add_light("AREA", loc, rot, 25, (1.0, 0.82, 0.62), size=3.5, size_y=0.3, name="L_SignNoodle")
        elif a == "SM_Sign_Blade_PharmacyCross":
            loc, _ = world_socket(o, "Light_Sign")
            add_light("POINT", loc, (0, 0, 0), 25, (0.1, 1.0, 0.35), size=0.3, name="L_SignPharmacy")
        elif a == "SM_Prop_InfoDisplay":
            add_light("AREA", o.location + Vector((0, 0.4, 0)), (math.radians(90), 0, 0), 6, (0.4, 0.8, 1.0),
                      size=1.0, size_y=0.6, name="L_Display")
    # moonlit overcast sky: dim, cool, enough to read the rooflines
    sun = add_light("SUN", (0, 0, 50), (math.radians(60), 0, math.radians(-30)), 0.04, kelvin(9000), name="L_Moon")
    sun.data.angle = math.radians(8)
    world = bpy.data.worlds.new("NightOvercast")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes["Background"].inputs[0].default_value = (0.045, 0.055, 0.08, 1)
    nt.nodes["Background"].inputs[1].default_value = 1.0
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Density"].default_value = 0.0018
    vol.inputs["Anisotropy"].default_value = 0.4
    vol.inputs["Color"].default_value = (0.8, 0.85, 0.95, 1)
    nt.links.new(vol.outputs["Volume"], nt.nodes["World Output"].inputs["Volume"])
    scene.world = world


# ------------------------------------------------------------------ cameras + render
CAMERAS = {
    # eye height 1.7 m, same as the game
    "eye_street": ((-22.0, -2.5, 1.7), (10.0, 3.5, 4.0), 24),
    "eye_shopfront": ((-12.5, 3.8, 1.7), (-17.5, 9.9, 2.4), 24),
    "wide": ((-27.0, -4.5, 9.0), (6.0, 2.5, 6.0), 24),
}


def cameras():
    c = coll("Cameras", STREET)
    out = {}
    for name, (loc, target, lens) in CAMERAS.items():
        cd = bpy.data.cameras.new("CAM_" + name)
        cd.lens = lens
        cd.clip_end = 400
        o = bpy.data.objects.new("CAM_" + name, cd)
        o.location = loc
        d = Vector(target) - Vector(loc)
        o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        c.objects.link(o)
        out[name] = o
    return out


def render_settings(scene):
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x, scene.render.resolution_y = 1600, 900
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    scene.view_settings.exposure = 0.5
    ee = scene.eevee
    for attr, val in (("taa_render_samples", 64), ("shadow_pool_size", "1024"), ("use_raytracing", True), ("use_shadows", True),
                      ("volumetric_tile_size", "4"), ("volumetric_end", 140.0), ("use_volumetric_shadows", True),
                      ("fast_gi_method", "GLOBAL_ILLUMINATION"), ("use_fast_gi", True)):
        try:
            setattr(ee, attr, val)
        except (AttributeError, TypeError) as e:
            print("eevee setting skipped:", attr, e)
    try:
        ee.ray_tracing_options.resolution_scale = "1"
    except Exception:
        pass


def render_all(cams, prefix):
    scene = bpy.context.scene
    os.makedirs(RENDERS, exist_ok=True)
    for name, cam in cams.items():
        scene.camera = cam
        scene.render.filepath = os.path.join(RENDERS, f"{prefix}_{name}.png")
        bpy.ops.render.render(write_still=True)
        print("rendered", scene.render.filepath)


def main():
    global STREET
    pbr_textures.build(force=False)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    kit_common.clear_cache()
    build_kit()
    STREET = coll("STREET")
    street()
    lighting()
    cams = cameras()
    render_settings(bpy.context.scene)
    os.makedirs(os.path.dirname(SCENE_PATH), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=SCENE_PATH, relative_remap=True)
    print("saved", SCENE_PATH)
    if "--no-render" not in ARGS:
        only = [a for a in ARGS if not a.startswith("--")]
        render_all({k: v for k, v in cams.items() if not only or k in only}, "after")


if __name__ == "__main__":
    main()
