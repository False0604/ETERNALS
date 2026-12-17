"""Builds every Neon City model in Blender, renders a preview of each and exports GLB.

Run headless from tempo/:
    blender -b -P blender/build_city.py

Outputs
    game3d/public/models/<name>.glb      models the game loads
    game3d/public/models/models.json     footprint, height and type for each model
    blender/renders/<name>.png           Blender preview render of each model

Axes: Blender is Z-up. Each building's front faces -Y, which becomes +Z in three.js
after glTF export. Origins sit at ground level, centre of the footprint.
"""
import json
import math
import os
import random
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_MODELS = os.path.join(ROOT, "game3d", "public", "models")
OUT_RENDERS = os.path.join(HERE, "renders")
os.makedirs(OUT_MODELS, exist_ok=True)
os.makedirs(OUT_RENDERS, exist_ok=True)

ONLY = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

# Restrained palette: concrete and dark metal, neon used sparingly on signs and trim.
PAL = {
    "concrete": (0.20, 0.20, 0.22), "concrete_dark": (0.09, 0.09, 0.11), "metal": (0.30, 0.31, 0.34),
    "glass": (0.05, 0.08, 0.12), "asphalt": (0.04, 0.04, 0.05), "rust": (0.32, 0.14, 0.08),
    "brick": (0.28, 0.12, 0.10), "paint_teal": (0.06, 0.20, 0.22), "paint_red": (0.35, 0.05, 0.06),
    "skin": (0.62, 0.45, 0.36), "cloth_dark": (0.05, 0.05, 0.07), "cloth_olive": (0.15, 0.16, 0.10),
}
NEON = {"cyan": (0.0, 0.85, 1.0), "pink": (1.0, 0.12, 0.55), "amber": (1.0, 0.62, 0.12),
        "violet": (0.55, 0.25, 1.0), "green": (0.2, 1.0, 0.45), "red": (1.0, 0.08, 0.1),
        "warm": (1.0, 0.78, 0.5), "white": (0.9, 0.95, 1.0)}

_mats = {}


def mat(name, color, emit=0.0, rough=0.75, metal=0.0):
    key = (name, emit)
    if key in _mats and _mats[key].name in bpy.data.materials:
        return _mats[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if emit:
        ec = p.inputs.get("Emission Color") or p.inputs.get("Emission")
        ec.default_value = (*color, 1)
        p.inputs["Emission Strength"].default_value = emit
    _mats[key] = m
    return m


def solid(name, **kw):
    return mat(name, PAL[name], **kw)


def glow(name, strength=4.0):
    return mat("neon_" + name, NEON[name], emit=strength, rough=0.4)


# ------------------------------------------------------------------ primitives
def _finish(obj, material):
    if material:
        obj.data.materials.append(material)
    return obj


def box(size, loc, material, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.scale = size
    return _finish(o, material)


def cyl(r, h, loc, material, verts=16, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=h, location=loc, rotation=rot)
    return _finish(bpy.context.active_object, material)


def sphere(r, loc, material, seg=10):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2 + 1, radius=r, location=loc)
    return _finish(bpy.context.active_object, material)


def text(body, loc, size, material, rot=(math.pi / 2, 0, 0)):
    """Flat 3D lettering, converted to mesh so glTF can export it."""
    bpy.ops.object.text_add(location=loc, rotation=rot)
    t = bpy.context.active_object
    t.data.body = body
    t.data.align_x = "CENTER"
    t.data.align_y = "CENTER"
    t.data.size = size
    t.data.extrude = 0.02
    bpy.ops.object.convert(target="MESH")
    return _finish(bpy.context.active_object, material)


def sign(body, center, width, height, color, depth=0.15, facing="front"):
    """Dark backing panel with lit lettering, on the front (-Y) or side (+X) face."""
    x, y, z = center
    if facing == "front":
        box((width, depth, height), (x, y, z), solid("concrete_dark"))
        text(body, (x, y - depth / 2 - 0.03, z), height * 0.55, glow(color, 6))
    else:
        box((depth, width, height), (x, y, z), solid("concrete_dark"))
        text(body, (x + depth / 2 + 0.03, y, z), height * 0.55, glow(color, 6), rot=(math.pi / 2, 0, math.pi / 2))


def vsign(body, center, height, color):
    """Vertical blade sign sticking out from the facade corner."""
    x, y, z = center
    n = len(body)
    step = height / n
    box((0.12, 0.9, height + 0.3), (x, y, z), solid("concrete_dark"))
    for i, ch in enumerate(body):
        text(ch, (x + 0.09, y, z + height / 2 - step * (i + 0.5)), step * 0.75, glow(color, 6),
             rot=(math.pi / 2, 0, math.pi / 2))
        text(ch, (x - 0.09, y, z + height / 2 - step * (i + 0.5)), step * 0.75, glow(color, 6),
             rot=(math.pi / 2, 0, -math.pi / 2))


def window_bands(w, d, h, floor_h, color, z0=0.0, lit=0.55, rng=None, sides=True):
    """Lit window strips on each floor. Some floors stay dark so it doesn't look uniform."""
    rng = rng or random.Random(1)
    lit_m, dark_m = glow(color, 2.2), solid("glass", rough=0.15, metal=0.6)
    z = z0 + floor_h * 0.6
    while z < z0 + h - floor_h * 0.4:
        m = lit_m if rng.random() < lit else dark_m
        box((w * 0.86, 0.06, floor_h * 0.42), (0, -d / 2 - 0.02, z), m)
        if sides:
            m2 = lit_m if rng.random() < lit else dark_m
            box((0.06, d * 0.8, floor_h * 0.42), (w / 2 + 0.02, 0, z), m2)
            m3 = lit_m if rng.random() < lit * 0.8 else dark_m
            box((0.06, d * 0.8, floor_h * 0.42), (-w / 2 - 0.02, 0, z), m3)
        z += floor_h


def door(x, w, h, y, color="warm"):
    box((w, 0.08, h), (x, y - 0.04, h / 2), solid("glass", rough=0.1, metal=0.5))
    box((w + 0.2, 0.1, 0.08), (x, y - 0.06, h + 0.05), glow(color, 3))


def awning(w, y, z, color_mat):
    box((w, 1.4, 0.1), (0, y - 0.7, z), color_mat, rot=(math.radians(-12), 0, 0))


def rooftop_clutter(w, d, top, rng):
    for _ in range(rng.randint(2, 4)):
        sx, sy = rng.uniform(0.8, 2.2), rng.uniform(0.8, 2.2)
        box((sx, sy, rng.uniform(0.6, 1.6)),
            (rng.uniform(-w / 2 + sx, w / 2 - sx), rng.uniform(-d / 2 + sy, d / 2 - sy), top + 0.5), solid("metal"))
    cyl(0.06, rng.uniform(3, 7), (w * 0.3, d * 0.2, top + 2.5), solid("metal"), verts=6)


def beacon(loc):
    sphere(0.18, loc, glow("red", 8), seg=8)


# ------------------------------------------------------------------ buildings
def b_glass_tower(rng):
    w, d, h = 14, 14, 70
    box((w, d, h), (0, 0, h / 2), solid("glass", rough=0.12, metal=0.7))
    for c in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
        box((0.6, 0.6, h), (c[0] * w / 2, c[1] * d / 2, h / 2), solid("metal", metal=0.8, rough=0.4))
    window_bands(w, d, h, 3.4, "cyan", lit=0.45, rng=rng)
    box((w + 0.4, d + 0.4, 0.3), (0, 0, h + 0.15), glow("cyan", 2))
    box((w - 4, d - 4, 3), (0, 0, h + 1.5), solid("concrete_dark"))
    beacon((0, 0, h + 3.3))
    door(0, 4, 4, -d / 2)
    return w, d, h + 3, "tower"


def b_stepped_tower(rng):
    tiers = [(18, 16, 30), (13, 12, 22), (8, 8, 18)]
    z = 0
    for i, (w, d, h) in enumerate(tiers):
        box((w, d, h), (0, 0, z + h / 2), solid("concrete"))
        window_bands(w, d, h, 3.2, ["amber", "warm", "cyan"][i], z0=z, lit=0.5, rng=rng)
        box((w + 0.3, d + 0.3, 0.4), (0, 0, z + h), solid("concrete_dark"))
        z += h
    vsign("ZENITH", (18 / 2 + 0.1, -16 / 2 + 1, 18), 10, "pink")
    beacon((0, 0, z + 0.4))
    door(0, 5, 4.5, -8)
    return 18, 16, z, "tower"


def b_twin_towers(rng):
    for sx in (-6, 6):
        w, d, h = 8, 10, 56 if sx < 0 else 48
        box((w, d, h), (sx, 0, h / 2), solid("concrete_dark"))
        for z in range(4, int(h), 4):
            box((w * 0.8, 0.05, 1.4), (sx, -d / 2 - 0.02, z), glow("violet", 2) if rng.random() < 0.5
                else solid("glass", rough=0.1, metal=0.6))
        beacon((sx, 0, h + 0.3))
    box((4.5, 3, 2.4), (0, 0, 30), solid("glass", rough=0.1, metal=0.6))     # sky bridge
    box((4.6, 3.1, 0.15), (0, 0, 28.8), glow("violet", 3))
    door(-6, 3, 4, -5)
    return 20, 10, 56, "tower"


def b_corp_hq(rng):
    r, h = 9, 80
    cyl(r, h, (0, 0, h / 2), solid("glass", rough=0.12, metal=0.7), verts=24)
    for z in range(6, h, 6):
        cyl(r + 0.05, 0.5, (0, 0, z), glow("white", 1.6) if z % 12 == 0 else solid("metal"), verts=24)
    cyl(r + 1.5, 1.2, (0, 0, h + 0.6), glow("amber", 3), verts=24)                  # crown ring
    cyl(0.25, 14, (0, 0, h + 7), solid("metal"), verts=8)
    beacon((0, 0, h + 14.2))
    sign("ORBITAL", (0, -r - 0.3, 6), 10, 1.8, "amber")
    box((10, 6, 5), (0, -r - 1, 2.5), solid("concrete_dark"))                       # lobby
    door(0, 5, 4, -r - 4)
    return 22, 22, h + 14, "tower"


def b_apartment_block(rng):
    w, d, h = 22, 12, 30
    box((w, d, h), (0, 0, h / 2), solid("concrete"))
    for z in range(3, h, 3):
        for x in range(-9, 10, 3):
            if rng.random() < 0.6:
                box((1.6, 0.06, 1.1), (x, -d / 2 - 0.02, z + 0.4), glow(rng.choice(["warm", "warm", "cyan", "pink"]), 1.8))
            if rng.random() < 0.25:
                box((0.8, 0.5, 0.5), (x + 1, -d / 2 - 0.3, z), solid("metal"))              # AC unit
        box((w, 1.2, 0.15), (0, -d / 2 - 0.6, z - 0.4), solid("concrete_dark"))             # balcony slab
    rooftop_clutter(w, d, h, rng)
    door(0, 3, 3, -d / 2)
    return w, d + 1.2, h + 2, "residential"


def b_capsule_hotel(rng):
    w, d, h = 12, 8, 18
    box((w, d, h), (0, 0, h / 2), solid("concrete_dark"))
    for z in [2 + i * 2 for i in range(8)]:
        for x in [-4.5 + i * 1.8 for i in range(6)]:
            cyl(0.65, 0.2, (x, -d / 2 - 0.05, z), glow("cyan", 2) if rng.random() < 0.55 else solid("metal"),
                verts=12, rot=(math.pi / 2, 0, 0))
    vsign("PODS", (w / 2 + 0.1, -d / 2 + 0.6, 10), 7, "cyan")
    door(0, 3, 2.6, -d / 2)
    return w, d, h, "hotel"


def b_row_house(rng):
    w, d, h = 7, 9, 6.5
    box((w, d, h), (0, 0, h / 2), solid("brick"))
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=w * 0.75, depth=2.5, location=(0, 0, h + 1.25),
                                    rotation=(0, 0, math.pi / 4))
    _finish(bpy.context.active_object, solid("concrete_dark"))
    box((3.2, 0.1, 2.6), (-1.4, -d / 2 - 0.05, 1.3), solid("metal"))                     # garage door
    box((3.3, 0.12, 0.08), (-1.4, -d / 2 - 0.07, 2.65), glow("amber", 3))
    box((1.0, 0.1, 2.2), (2.2, -d / 2 - 0.05, 1.1), solid("paint_teal"))
    box((1.8, 0.06, 1.2), (1.2, -d / 2 - 0.03, 4.4), glow("warm", 1.6))
    box((0.6, 0.6, 1.4), (w / 2 - 0.6, d / 2 - 1, h + 0.7), solid("metal"))              # chimney / vent
    return w, d, h + 2.5, "residential"


def b_container_home(rng):
    colors = ["rust", "paint_teal", "paint_red", "metal"]
    stack = [(0, 0, 0, 0), (0.4, 0.2, 2.6, 0.12), (-0.6, -0.3, 5.2, -0.08)]
    for i, (x, y, z, rz) in enumerate(stack):
        box((6.1, 2.45, 2.6), (x, y, z + 1.3), solid(colors[i % 4], rough=0.6, metal=0.3), rot=(0, 0, rz))
        box((1.8, 0.06, 1.0), (x + 1.2, y - 1.26, z + 1.5), glow(rng.choice(["warm", "pink"]), 1.8), rot=(0, 0, rz))
    box((0.1, 2.4, 6), (-3.4, 0, 3), solid("metal"))                                     # stair rail
    return 7, 3, 7.8, "residential"


def _shopfront(w, d, h, name, color, rng, awning_mat=None):
    box((w, d, h), (0, 0, h / 2), solid("concrete"))
    box((w * 0.9, 0.08, h * 0.45), (0, -d / 2 - 0.04, h * 0.27), solid("glass", rough=0.1, metal=0.5))
    box((w * 0.88, 0.05, h * 0.43), (0, -d / 2 - 0.1, h * 0.27), mat("interior", (0.55, 0.38, 0.22), emit=0.35))      # interior light
    sign(name, (0, -d / 2 - 0.2, h * 0.72), w * 0.85, h * 0.2, color)
    if awning_mat:
        awning(w * 0.9, -d / 2, h * 0.55, awning_mat)
    door(w * 0.3, 1.4, 2.4, -d / 2 - 0.1)
    rooftop_clutter(w, d, h, rng)


def b_noodle_shop(rng):
    w, d, h = 9, 8, 5
    _shopfront(w, d, h, "NOODLE 24", "amber", rng, solid("paint_red"))
    for x in (-3, -1.5, 0):                                                              # stools
        cyl(0.3, 0.8, (x, -d / 2 - 1.6, 0.4), solid("metal"), verts=10)
    box((5, 0.6, 1.0), (-1.5, -d / 2 - 0.9, 0.5), solid("concrete_dark"))               # counter
    return w, d + 2, h + 1.6, "store"


def b_convenience_store(rng):
    w, d, h = 12, 10, 4.5
    _shopfront(w, d, h, "NITE MART", "green", rng)
    box((w + 0.2, 0.1, 0.15), (0, -d / 2 - 0.1, h - 0.1), glow("green", 3))
    box((1.2, 0.7, 1.8), (-w / 2 + 1, -d / 2 - 0.8, 0.9), solid("paint_teal"))          # vending machine
    box((1.0, 0.05, 1.2), (-w / 2 + 1, -d / 2 - 1.18, 1.1), glow("cyan", 2))
    return w, d + 1.5, h + 1.6, "store"


def b_arcade(rng):
    w, d, h = 14, 12, 7
    _shopfront(w, d, h, "ARCADE", "pink", rng)
    for x in range(-5, 6, 2):
        box((1.2, 0.05, 0.5), (x, -d / 2 - 0.12, 0.6), glow(rng.choice(["pink", "cyan", "violet"]), 3))
    vsign("PLAY", (w / 2 + 0.1, -d / 2 + 0.6, 4.5), 5, "violet")
    return w, d, h + 1.6, "store"


def b_clinic(rng):
    w, d, h = 12, 11, 8
    _shopfront(w, d, h, "CLINIC", "white", rng)
    box((0.5, 0.2, 2.2), (w / 2 - 1.4, -d / 2 - 0.2, h - 1.5), glow("green", 5))         # cross
    box((2.2, 0.2, 0.5), (w / 2 - 1.4, -d / 2 - 0.2, h - 1.5), glow("green", 5))
    return w, d, h + 1.6, "service"


def b_bar(rng):
    w, d, h = 8, 10, 6
    _shopfront(w, d, h, "DATA BAR", "violet", rng)
    box((0.1, 1.8, 0.1), (-w / 2 - 0.5, -d / 2 + 0.5, 3), solid("metal"))
    sphere(0.4, (-w / 2 - 0.5, -d / 2 - 0.4, 2.8), glow("pink", 5))                     # hanging lamp
    return w, d, h + 1.6, "store"


def b_repair_shop(rng):
    w, d, h = 10, 9, 5
    _shopfront(w, d, h, "FIX IT", "cyan", rng, solid("metal"))
    for i in range(3):
        box((0.9, 0.6, 0.5), (-3 + i * 1.2, -d / 2 - 1.0, 0.25 + i * 0.1), solid("metal"))  # crates of parts
    return w, d + 1.5, h + 1.6, "store"


def b_data_center(rng):
    w, d, h = 24, 16, 9
    box((w, d, h), (0, 0, h / 2), solid("concrete_dark"))
    for x in range(-10, 11, 4):
        box((2.6, 0.1, 6), (x, -d / 2 - 0.05, 4), solid("metal"))                        # vents
        box((2.6, 0.06, 0.15), (x, -d / 2 - 0.12, 7.2), glow("cyan", 2))
    for x in (-8, -3, 2, 7):
        cyl(1.6, 1.2, (x, 2, h + 0.6), solid("metal"), verts=16)                         # cooling fans
    sign("NODE 7", (0, -d / 2 - 0.2, h - 0.6), 6, 1.0, "cyan")
    return w, d, h + 1.2, "industrial"


def b_parking_garage(rng):
    w, d, levels = 20, 16, 4
    for i in range(levels + 1):
        box((w, d, 0.4), (0, 0, i * 3), solid("concrete"))
        if i:
            box((w, 0.2, 0.9), (0, -d / 2, i * 3 + 0.65), solid("concrete"))
            box((w, 0.05, 0.08), (0, -d / 2 - 0.12, i * 3 - 0.3), glow("amber", 2.5))
    for x in (-9, -3, 3, 9):
        for y in (-7, 7):
            box((0.6, 0.6, levels * 3), (x, y, levels * 1.5), solid("concrete"))
    sign("P", (w / 2 - 1.5, -d / 2 - 0.3, 4.5), 1.6, 2.2, "cyan")
    return w, d, levels * 3 + 1, "industrial"


def b_patrol_kiosk(rng):
    r, h = 2.2, 3.2
    cyl(r, h, (0, 0, h / 2), solid("concrete_dark"), verts=8)
    cyl(r + 0.05, 1.0, (0, 0, 2.2), solid("glass", rough=0.1, metal=0.6), verts=8)
    cyl(r + 0.4, 0.3, (0, 0, h + 0.15), solid("metal"), verts=8)
    sphere(0.3, (-0.5, 0, h + 0.5), glow("red", 8), seg=8)
    sphere(0.3, (0.5, 0, h + 0.5), glow("cyan", 8), seg=8)
    sign("PATROL", (0, -r - 0.1, 1.2), 3, 0.6, "cyan")
    return 5, 5, h + 0.8, "service"


def b_market_stalls(rng):
    for i, x in enumerate((-5, 0, 5)):
        box((4, 3, 0.1), (x, 0, 2.6), [solid("paint_red"), solid("paint_teal"), solid("rust")][i])
        for cx in (-1.8, 1.8):
            for cy in (-1.3, 1.3):
                cyl(0.05, 2.6, (x + cx, cy, 1.3), solid("metal"), verts=6)
        box((3.6, 1.2, 0.9), (x, -0.8, 0.45), solid("concrete_dark"))
        box((3.6, 0.05, 0.1), (x, -1.52, 2.45), glow(["amber", "cyan", "pink"][i], 4))
        for k in range(4):
            box((0.4, 0.4, 0.3), (x - 1.2 + k * 0.8, -0.8, 1.05), solid(rng.choice(["rust", "paint_teal", "metal"])))
    return 15, 4, 2.8, "store"


def b_hotel(rng):
    w, d, h = 16, 14, 42
    box((w, d, h), (0, 0, h / 2), solid("concrete"))
    window_bands(w, d, h, 3, "warm", lit=0.6, rng=rng)
    box((w + 2, 4, 0.3), (0, -d / 2 - 2, 4.5), solid("concrete_dark"))                  # entrance canopy
    box((w + 2, 0.06, 0.1), (0, -d / 2 - 4, 4.35), glow("amber", 3))
    vsign("HOTEL", (w / 2 + 0.1, -d / 2 + 0.6, 22), 14, "amber")
    door(0, 5, 4, -d / 2)
    rooftop_clutter(w, d, h, rng)
    return w, d + 4, h + 2, "hotel"


def b_billboard_tower(rng):
    cyl(0.6, 24, (0, 0, 12), solid("metal"), verts=8)
    box((12, 0.5, 6), (0, 0, 26), solid("concrete_dark"))
    box((11.4, 0.1, 5.4), (0, -0.3, 26), glow("violet", 1.2))
    text("STAY AWAKE", (0, -0.4, 26), 1.6, glow("white", 5))
    beacon((6, 0, 29.3))
    return 12, 2, 29.5, "landmark"


BUILDINGS = {
    "glass_tower": b_glass_tower, "stepped_tower": b_stepped_tower, "twin_towers": b_twin_towers,
    "corp_hq": b_corp_hq, "apartment_block": b_apartment_block, "capsule_hotel": b_capsule_hotel,
    "row_house": b_row_house, "container_home": b_container_home, "noodle_shop": b_noodle_shop,
    "convenience_store": b_convenience_store, "arcade": b_arcade, "clinic": b_clinic, "bar": b_bar,
    "repair_shop": b_repair_shop, "data_center": b_data_center, "parking_garage": b_parking_garage,
    "patrol_kiosk": b_patrol_kiosk, "market_stalls": b_market_stalls, "hotel": b_hotel,
    "billboard_tower": b_billboard_tower,
}


# ------------------------------------------------------------------ props, vehicles, people
def p_car(rng):
    box((4.4, 1.9, 0.8), (0, 0, 0.7), solid("paint_red", rough=0.35, metal=0.6))
    box((2.4, 1.7, 0.6), (-0.2, 0, 1.4), solid("glass", rough=0.05, metal=0.7))
    for x in (-1.4, 1.4):
        for y in (-0.95, 0.95):
            cyl(0.38, 0.3, (x, y, 0.38), solid("asphalt"), verts=12, rot=(math.pi / 2, 0, 0))
    box((0.05, 1.5, 0.12), (2.22, 0, 0.85), glow("white", 6))
    box((0.05, 1.5, 0.12), (-2.22, 0, 0.85), glow("red", 6))
    box((4.0, 1.6, 0.04), (0, 0, 0.22), glow("cyan", 3))                                 # underglow
    return 4.4, 1.9, 1.7, "vehicle"


def p_flying_car(rng):
    box((4.0, 2.0, 0.7), (0, 0, 0), solid("metal", rough=0.3, metal=0.8))
    box((2.0, 1.6, 0.55), (0.2, 0, 0.6), solid("glass", rough=0.05, metal=0.7))
    for x in (-1.4, 1.4):
        for y in (-1.2, 1.2):
            cyl(0.45, 0.25, (x, y, -0.15), solid("concrete_dark"), verts=12)
            cyl(0.35, 0.05, (x, y, -0.3), glow("cyan", 5), verts=12)
    box((0.05, 1.6, 0.1), (2.02, 0, 0.1), glow("white", 6))
    box((0.05, 1.6, 0.1), (-2.02, 0, 0.1), glow("red", 6))
    return 4.0, 3.0, 1.2, "vehicle"


def p_bike(rng):
    for x in (-0.75, 0.75):
        cyl(0.36, 0.12, (x, 0, 0.36), solid("asphalt"), verts=14, rot=(math.pi / 2, 0, 0))
        cyl(0.37, 0.04, (x, 0, 0.36), glow("pink", 3), verts=14, rot=(math.pi / 2, 0, 0))
    box((1.4, 0.3, 0.4), (0, 0, 0.75), solid("paint_teal", rough=0.4, metal=0.5))
    box((0.5, 0.1, 0.06), (0.8, 0, 1.0), solid("metal"))
    return 2.0, 0.6, 1.1, "vehicle"


def p_streetlamp(rng):
    cyl(0.1, 6, (0, 0, 3), solid("metal"), verts=8)
    box((1.4, 0.15, 0.15), (0.6, 0, 6), solid("metal"))
    box((0.8, 0.3, 0.1), (1.0, 0, 5.9), glow("warm", 8))
    return 1.6, 0.4, 6.1, "prop"


def p_holo_board(rng):
    cyl(0.12, 3.4, (0, 0, 1.7), solid("metal"), verts=8)
    box((3.4, 0.08, 1.6), (0, 0, 4.0), glow("cyan", 0.8))
    text("RAMEN", (0, -0.06, 4.0), 0.8, glow("white", 4))
    return 3.4, 0.3, 4.8, "prop"


def p_shard(rng):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.35, location=(0, 0, 0))
    o = bpy.context.active_object
    o.scale = (0.6, 0.6, 1.3)
    _finish(o, glow("cyan", 6))
    return 0.5, 0.5, 0.9, "pickup"


def p_exit_gate(rng):
    box((0.6, 0.6, 5), (-2.5, 0, 2.5), solid("metal"))
    box((0.6, 0.6, 5), (2.5, 0, 2.5), solid("metal"))
    box((5.6, 0.6, 0.6), (0, 0, 5.2), solid("metal"))
    box((4.4, 0.05, 4.6), (0, 0, 2.5), glow("green", 1.5))
    sign("EXIT", (0, -0.45, 5.9), 2.2, 0.7, "green")
    return 6, 1, 6.3, "goal"


def _person(rng, coat, trim, outfit):
    for y in (-0.12, 0.12):
        box((0.16, 0.16, 0.85), (0, y, 0.43), solid("cloth_dark"))
    torso_h = 0.7
    box((0.32, 0.5, torso_h), (0, 0, 0.85 + torso_h / 2), solid(coat))
    if outfit == "coat":
        box((0.34, 0.54, 0.6), (0, 0, 0.6), solid(coat))
    box((0.02, 0.03, torso_h * 0.9), (-0.17, 0, 0.85 + torso_h / 2), glow(trim, 4))       # chest trim
    box((0.02, 0.5, 0.03), (-0.17, 0, 1.45), glow(trim, 4))
    for y in (-0.31, 0.31):
        box((0.13, 0.13, 0.65), (0, y, 1.2), solid(coat))
    sphere(0.15, (0, 0, 1.78), solid("skin"), seg=10)
    box((0.06, 0.26, 0.06), (-0.13, 0, 1.8), glow(trim, 6))                               # visor
    box((0.3, 0.32, 0.08), (0.02, 0, 1.93), solid("cloth_dark"))                           # hair / cap
    return 0.4, 0.7, 2.0, "person"


def p_person_a(rng):
    return _person(rng, "cloth_dark", "cyan", "jacket")


def p_person_b(rng):
    return _person(rng, "cloth_olive", "amber", "coat")


def p_person_c(rng):
    return _person(rng, "paint_red", "pink", "jacket")


PROPS = {
    "car": p_car, "flying_car": p_flying_car, "bike": p_bike, "streetlamp": p_streetlamp,
    "holo_board": p_holo_board, "shard": p_shard, "exit_gate": p_exit_gate,
    "person_a": p_person_a, "person_b": p_person_b, "person_c": p_person_c,
}


# ------------------------------------------------------------------ render + export
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()


def set_engine(scene):
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            return eng
        except TypeError:
            continue
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 24
    return "CYCLES"


def render_preview(name, size):
    w, d, h = size
    scene = bpy.context.scene
    set_engine(scene)
    scene.view_settings.view_transform = "Standard"   # AgX bleaches strong emission to white
    scene.view_settings.exposure = 0.6
    scene.render.resolution_x = scene.render.resolution_y = 640
    scene.render.filepath = os.path.join(OUT_RENDERS, name + ".png")
    world = bpy.data.worlds.new("night")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.012, 0.010, 0.025, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    scene.world = world
    # ground
    bpy.ops.mesh.primitive_plane_add(size=max(w, d) * 4, location=(0, 0, 0))
    _finish(bpy.context.active_object, solid("asphalt", rough=0.25))
    # moonlight and a fill
    bpy.ops.object.light_add(type="SUN", rotation=(math.radians(55), 0, math.radians(35)))
    bpy.context.active_object.data.energy = 0.25
    bpy.context.active_object.data.color = (0.6, 0.7, 1.0)
    bpy.ops.object.light_add(type="AREA", location=(-w, -d * 2, h * 0.8))
    bpy.context.active_object.data.energy = 140 * max(h, 4) ** 1.3
    bpy.context.active_object.data.size = max(w, h)
    # camera at a 3/4 street-level angle, framing the whole model
    span = max(w, d, h)
    dist = span * 1.55 + 2
    cam_loc = (dist * 0.55, -dist * 0.85, h * 0.35 + span * 0.12)
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    target = (0, 0, h * 0.45)
    dx, dy, dz = (target[i] - cam_loc[i] for i in range(3))
    cam.rotation_euler = (math.atan2(math.hypot(dx, dy), -dz), 0, math.atan2(dy, dx) - math.pi / 2)
    cam.data.lens = 35
    scene.camera = cam
    bpy.ops.render.render(write_still=True)


def build(name, fn, seed):
    reset()
    rng = random.Random(seed)
    w, d, h, kind = fn(rng)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.join()
    obj = bpy.context.active_object
    obj.name = name
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT_MODELS, name + ".glb"), export_format="GLB",
                              use_selection=True, export_apply=True)
    render_preview(name, (w, d, h))
    print(f"built {name}: {w}x{d}x{h} {kind}")
    return {"w": w, "d": d, "h": h, "kind": kind}


def main():
    meta = {}
    items = list(BUILDINGS.items()) + list(PROPS.items())
    for i, (name, fn) in enumerate(items):
        if ONLY and name not in ONLY:
            continue
        meta[name] = build(name, fn, seed=100 + i)
    path = os.path.join(OUT_MODELS, "models.json")
    if ONLY and os.path.exists(path):
        old = json.load(open(path))
        old.update(meta)
        meta = old
    json.dump(meta, open(path, "w"), indent=1)
    print("done:", len(meta), "models")


main()
