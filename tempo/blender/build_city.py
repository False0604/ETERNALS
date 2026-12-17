"""Builds every Neon City model in Blender, renders a preview of each and exports GLB.

Run headless from tempo/:
    blender -b -P blender/build_city.py            (all models)
    blender -b -P blender/build_city.py -- bar     (one or more by name)

Outputs
    game3d/public/models/<name>.glb      models the game loads
    game3d/public/models/models.json     footprint, height and type for each model
    game3d/public/textures/*.png         ground textures for the game
    blender/renders/<name>.png           Blender preview render of each model

Look: dense, wet, grimy streets with stacked lightbox signs, AC units, pipes and
warm shop light at street level (references: rainy Mong Kok streets and genre
concept art). Neon is used on signs and trim; walls are textured concrete and metal.

Axes: Blender is Z-up. Each building's front faces -Y, which becomes +Z in three.js.
Origins sit at ground level, centre of the footprint.
"""
import json
import math
import os
import random
import sys

import bmesh
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import textures  # noqa: E402

OUT_MODELS = os.path.join(ROOT, "game3d", "public", "models")
OUT_GAME_TEX = os.path.join(ROOT, "game3d", "public", "textures")
OUT_RENDERS = os.path.join(HERE, "renders")
TEX = os.path.join(HERE, "textures")
for d in (OUT_MODELS, OUT_RENDERS, TEX):
    os.makedirs(d, exist_ok=True)

ONLY = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

NEON = {"cyan": (0.0, 0.85, 1.0), "pink": (1.0, 0.1, 0.5), "amber": (1.0, 0.55, 0.08),
        "red": (1.0, 0.07, 0.07), "green": (0.15, 1.0, 0.4), "violet": (0.55, 0.2, 1.0),
        "yellow": (1.0, 0.85, 0.15), "white": (0.9, 0.95, 1.0), "warm": (1.0, 0.72, 0.45),
        "orange": (1.0, 0.35, 0.05)}
SIGN_COLORS = ["red", "amber", "cyan", "pink", "green", "yellow", "orange", "violet", "white"]
SIGN_WORDS = ["NOODLES", "KARAOKE", "PHARMACY", "JADE", "LUCKY 8", "TAILOR", "DUMPLING", "MAHJONG",
              "OPTICS", "PAWN", "24H", "SAUNA", "GOLD", "TEA", "HOTEL", "BAR", "RAMEN", "CYBERWARE",
              "IMPLANTS", "MEDS", "DATA", "BIKES", "SUSHI", "MASSAGE", "CHIPS", "REPAIR", "VINYL", "TATTOO"]

_mats = {}


# ------------------------------------------------------------------ materials
def _principled(m):
    m.use_nodes = True
    return m.node_tree.nodes.get("Principled BSDF"), m.node_tree


def _img(name):
    return bpy.data.images.load(os.path.join(TEX, name + ".png"), check_existing=True)


def tex_mat(key, base=None, emit=None, color=(0.5, 0.5, 0.5), rough=0.8, metal=0.0, strength=2.0):
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(key)
    p, nt = _principled(m)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if base:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = _img(base)
        nt.links.new(t.outputs["Color"], p.inputs["Base Color"])
    else:
        p.inputs["Base Color"].default_value = (*color, 1)
    if emit:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = _img(emit)
        nt.links.new(t.outputs["Color"], p.inputs["Emission Color"])
        p.inputs["Emission Strength"].default_value = strength
    _mats[key] = m
    return m


def flat(key, color, rough=0.75, metal=0.0):
    return tex_mat(key, color=color, rough=rough, metal=metal)


def glow(name, strength=4.0):
    key = f"neon_{name}_{strength}"
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(key)
    p, _ = _principled(m)
    p.inputs["Base Color"].default_value = (*NEON[name], 1)
    p.inputs["Emission Color"].default_value = (*NEON[name], 1)
    p.inputs["Emission Strength"].default_value = strength
    p.inputs["Roughness"].default_value = 0.35
    _mats[key] = m
    return m


def M(kind):
    """Shared surface materials."""
    return {
        "concrete": lambda: tex_mat("concrete", "concrete", rough=0.9),
        "metal": lambda: tex_mat("metal", "metal", rough=0.5, metal=0.6),
        "win0": lambda: tex_mat("win0", "windows0", "windows0_emit", rough=0.35, metal=0.2, strength=2.2),
        "win1": lambda: tex_mat("win1", "windows1", "windows1_emit", rough=0.35, metal=0.2, strength=2.2),
        "win2": lambda: tex_mat("win2", "windows2", "windows2_emit", rough=0.35, metal=0.2, strength=2.2),
        "glass": lambda: flat("glass", (0.04, 0.06, 0.09), rough=0.06, metal=0.85),
        "dark": lambda: flat("dark", (0.03, 0.03, 0.04), rough=0.6),
        "interior": lambda: tex_mat("interior", "interior", "interior", rough=0.5, strength=0.9),
        "ad_pink": lambda: tex_mat("ad_pink", "ad_pink", "ad_pink", strength=2.5),
        "ad_cyan": lambda: tex_mat("ad_cyan", "ad_cyan", "ad_cyan", strength=2.5),
        "ad_amber": lambda: tex_mat("ad_amber", "ad_amber", "ad_amber", strength=2.5),
        "rubber": lambda: flat("rubber", (0.02, 0.02, 0.02), rough=0.9),
        "paint_red": lambda: flat("paint_red", (0.4, 0.04, 0.05), rough=0.25, metal=0.5),
        "paint_teal": lambda: flat("paint_teal", (0.03, 0.22, 0.25), rough=0.25, metal=0.5),
        "paint_yellow": lambda: flat("paint_yellow", (0.6, 0.45, 0.05), rough=0.3, metal=0.4),
        "chrome": lambda: flat("chrome", (0.6, 0.62, 0.65), rough=0.12, metal=1.0),
        "skin": lambda: flat("skin", (0.55, 0.38, 0.30), rough=0.6),
        "skin2": lambda: flat("skin2", (0.30, 0.19, 0.13), rough=0.6),
        "cloth_black": lambda: flat("cloth_black", (0.025, 0.025, 0.03), rough=0.85),
        "cloth_olive": lambda: flat("cloth_olive", (0.12, 0.13, 0.07), rough=0.85),
        "cloth_red": lambda: flat("cloth_red", (0.35, 0.03, 0.05), rough=0.7),
        "leather": lambda: flat("leather", (0.06, 0.04, 0.03), rough=0.35, metal=0.1),
        "denim": lambda: flat("denim", (0.05, 0.08, 0.14), rough=0.9),
        "hair_pink": lambda: flat("hair_pink", (0.8, 0.1, 0.45), rough=0.5),
        "hair_black": lambda: flat("hair_black", (0.02, 0.02, 0.02), rough=0.5),
        "hair_white": lambda: flat("hair_white", (0.75, 0.75, 0.78), rough=0.5),
        "canvas_red": lambda: flat("canvas_red", (0.3, 0.04, 0.04), rough=0.9),
        "canvas_blue": lambda: flat("canvas_blue", (0.04, 0.08, 0.2), rough=0.9),
        "trash": lambda: flat("trash", (0.02, 0.02, 0.025), rough=0.3, metal=0.0),
    }[kind]()


# ------------------------------------------------------------------ geometry helpers
def world_uv(obj, tile=24.0):
    """Planar UVs in world metres so textures keep a real-world scale on every face."""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    uv = bm.loops.layers.uv.verify()
    mw = obj.matrix_world
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for loop in f.loops:
            co = mw @ loop.vert.co
            if ax == 2:
                u, v = co.x, co.y
            elif ax == 0:
                u, v = co.y * (1 if n.x > 0 else -1), co.z
            else:
                u, v = co.x * (-1 if n.y > 0 else 1), co.z
            loop[uv].uv = (u / tile, v / tile)
    bm.to_mesh(me)
    bm.free()


def _bevel(o, width):
    if width <= 0:
        return
    mod = o.modifiers.new("bev", "BEVEL")
    mod.width = width
    mod.segments = 2
    mod.limit_method = "ANGLE"
    bpy.ops.object.modifier_apply(modifier=mod.name)


def box(size, loc, material, rot=(0, 0, 0), bevel=0.0, tile=24.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _bevel(o, bevel)
    world_uv(o, tile)
    o.data.materials.append(material)
    return o


def cyl(r, h, loc, material, verts=16, rot=(0, 0, 0), bevel=0.0, tile=8.0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=h, location=loc, rotation=rot)
    o = bpy.context.active_object
    _bevel(o, bevel)
    world_uv(o, tile)
    o.data.materials.append(material)
    return o


def sphere(r, loc, material, seg=12, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2 + 1, radius=r, location=loc)
    o = bpy.context.active_object
    o.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(material)
    return o


def text(body, loc, size, material, rot=(math.pi / 2, 0, 0), extrude=0.03):
    bpy.ops.object.text_add(location=loc, rotation=rot)
    t = bpy.context.active_object
    t.data.body = body
    t.data.align_x = "CENTER"
    t.data.align_y = "CENTER"
    t.data.size = size
    t.data.extrude = extrude
    bpy.ops.object.convert(target="MESH")
    o = bpy.context.active_object
    o.data.materials.append(material)
    return o


def extrude_profile(points, width, material, loc=(0, 0, 0), bevel=0.05, axis="y"):
    """Side profile (x, z) extruded along y. Used for car bodies."""
    me = bpy.data.meshes.new("profile")
    bm = bmesh.new()
    front = [bm.verts.new((x, -width / 2, z)) for x, z in points]
    back = [bm.verts.new((x, width / 2, z)) for x, z in points]
    bm.faces.new(front[::-1])
    bm.faces.new(back)
    n = len(points)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new([front[i], front[j], back[j], back[i]])
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new("profile", me)
    bpy.context.collection.objects.link(o)
    o.location = loc
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    _bevel(o, bevel)
    world_uv(o, 4)
    o.data.materials.append(material)
    return o


# ------------------------------------------------------------------ city furniture
def lightbox(word, color, loc, facing="front", h=0.9):
    """Rectangular sign box: dark body, lit face, coloured edge."""
    w = max(1.6, len(word) * h * 0.55)
    x, y, z = loc
    if facing == "front":
        box((w, 0.35, h), loc, M("dark"), bevel=0.03)
        box((w + 0.08, 0.37, 0.06), (x, y, z + h / 2), glow(color, 3))
        box((w + 0.08, 0.37, 0.06), (x, y, z - h / 2), glow(color, 3))
        text(word, (x, y - 0.2, z), h * 0.6, glow(color, 5))
    else:  # blade sign sticking out of the facade toward -Y, readable from the street
        box((0.3, w, h), loc, M("dark"), bevel=0.03)
        box((0.32, w + 0.08, 0.06), (x, y, z + h / 2), glow(color, 3))
        text(word, (x + 0.17, y, z), h * 0.6, glow(color, 5), rot=(math.pi / 2, 0, math.pi / 2))
        text(word, (x - 0.17, y, z), h * 0.6, glow(color, 5), rot=(math.pi / 2, 0, -math.pi / 2))


def vblade(word, color, loc, cell=0.8):
    """Vertical blade sign, one letter per cell, visible from both directions along the street."""
    x, y, z = loc
    n = len(word)
    hgt = n * cell + 0.3
    box((0.3, cell + 0.3, hgt), (x, y, z), M("dark"), bevel=0.03)
    box((0.32, 0.06, hgt), (x, y - cell / 2 - 0.15, z), glow(color, 3))
    box((0.32, 0.06, hgt), (x, y + cell / 2 + 0.15, z), glow(color, 3))
    for i, ch in enumerate(word.replace(" ", "")):
        cz = z + hgt / 2 - 0.15 - cell * (i + 0.5)
        text(ch, (x + 0.17, y, cz), cell * 0.75, glow(color, 5), rot=(math.pi / 2, 0, math.pi / 2))
        text(ch, (x - 0.17, y, cz), cell * 0.75, glow(color, 5), rot=(math.pi / 2, 0, -math.pi / 2))


def sign_cluster(w, d, z0, z1, rng, count):
    """Stack of signs on the street face: blades out from the facade, boxes flat on it."""
    for _ in range(count):
        word = rng.choice(SIGN_WORDS)
        color = rng.choice(SIGN_COLORS)
        z = rng.uniform(z0, z1)
        if rng.random() < 0.55:
            x = rng.uniform(-w / 2 + 1, w / 2 - 1)
            if len(word) <= 7 and rng.random() < 0.5:
                vblade(word, color, (x, -d / 2 - 0.9, z))
            else:
                lightbox(word, color, (x, -d / 2 - 1.2, z), facing="side", h=rng.uniform(0.7, 1.1))
        else:
            lightbox(word, color, (rng.uniform(-w / 2 + 2, w / 2 - 2), -d / 2 - 0.2, z), h=rng.uniform(0.7, 1.3))


def ac_units(w, d, z0, z1, rng, n, face="front"):
    for _ in range(n):
        z = rng.uniform(z0, z1)
        if face == "front":
            loc = (rng.uniform(-w / 2 + 0.8, w / 2 - 0.8), -d / 2 - 0.35, z)
            box((0.9, 0.6, 0.6), loc, M("metal"), bevel=0.04, tile=2)
            cyl(0.22, 0.05, (loc[0], loc[1] - 0.31, z), M("dark"), verts=12, rot=(math.pi / 2, 0, 0))
        else:
            sx = rng.choice([-1, 1])
            box((0.6, 0.9, 0.6), (sx * (w / 2 + 0.35), rng.uniform(-d / 2 + 1, d / 2 - 1), z), M("metal"), bevel=0.04, tile=2)


def pipes(w, d, h, rng, n=3):
    for _ in range(n):
        x = rng.choice([-1, 1]) * (w / 2 + 0.15)
        y = rng.uniform(-d / 2 + 0.5, d / 2 - 0.5)
        cyl(0.12, h, (x, y, h / 2), M("metal"), verts=8)
    cyl(0.1, w, (0, -d / 2 - 0.15, rng.uniform(4, h - 2)), M("metal"), verts=8, rot=(0, math.pi / 2, 0))


def ledges(w, d, h, every, rng):
    z = every
    while z < h - 1:
        box((w + 0.5, d + 0.5, 0.35), (0, 0, z), M("concrete"), bevel=0.05)
        z += every * rng.choice([1, 1, 2])


def roof(w, d, h, rng, tank=True):
    box((w + 0.4, d + 0.4, 0.8), (0, 0, h + 0.4), M("concrete"), bevel=0.06)          # parapet
    box((w - 0.4, d - 0.4, 0.3), (0, 0, h + 0.6), M("dark"))
    if tank:
        tx, ty = rng.uniform(-w / 4, w / 4), rng.uniform(-d / 4, d / 4)
        for cx in (-0.9, 0.9):
            for cy in (-0.9, 0.9):
                cyl(0.08, 2, (tx + cx, ty + cy, h + 1.8), M("metal"), verts=6)
        cyl(1.3, 2.2, (tx, ty, h + 3.9), M("metal"), verts=16, bevel=0.05)
    for _ in range(rng.randint(1, 3)):
        cyl(0.05, rng.uniform(3, 8), (rng.uniform(-w / 2.5, w / 2.5), rng.uniform(-d / 2.5, d / 2.5), h + 3), M("metal"), verts=6)
    if rng.random() < 0.5:                                                              # dish
        sphere(0.9, (w / 2 - 1.5, d / 2 - 1.5, h + 1.6), M("metal"), seg=12, scale=(1, 1, 0.35))
    sphere(0.15, (0, 0, h + 8.2), glow("red", 8), seg=8)


def holo_ad(w, h, loc, tex="ad_pink", word=None, facing="front"):
    x, y, z = loc
    if facing == "front":
        box((w + 0.3, 0.3, h + 0.3), (x, y + 0.2, z), M("dark"))
        box((w, 0.05, h), (x, y, z), M(tex), tile=max(w, h))
        if word:
            text(word, (x, y - 0.06, z), h * 0.3, glow("white", 4))
    else:
        box((0.3, w + 0.3, h + 0.3), (x - 0.2, y, z), M("dark"))
        box((0.05, w, h), (x, y, z), M(tex), tile=max(w, h))
        if word:
            text(word, (x + 0.06, y, z), h * 0.3, glow("white", 4), rot=(math.pi / 2, 0, math.pi / 2))


def shopfront(w, d, rng, name, color, depth=1.0):
    """Ground floor shop: recessed glass, interior, awning, sign and canopy strip."""
    sh = 3.6
    box((w * 0.92, 0.1, sh * 0.8), (0, -d / 2 + depth * 0.5, sh * 0.45), M("glass"))
    box((w * 0.9, 0.05, sh * 0.78), (0, -d / 2 + depth * 0.5 + 0.2, sh * 0.45), M("interior"), tile=w)
    box((w, depth, 0.4), (0, -d / 2 + depth / 2, sh + 0.2), M("concrete"))             # lintel
    box((w * 0.92, 1.8, 0.08), (0, -d / 2 - 0.9, sh), rng.choice([M("canvas_red"), M("canvas_blue"), M("metal")]),
        rot=(math.radians(-10), 0, 0))
    box((w * 0.92, 0.05, 0.06), (0, -d / 2 - 1.75, sh - 0.2), glow(color, 3))
    lightbox(name, color, (0, -d / 2 - 0.2, sh + 1.1), h=1.0)


# ------------------------------------------------------------------ buildings
def tower_mass(w, d, h, rng, win=None, z0=0.0, glassy=False):
    mat = M("glass") if glassy else M(win or rng.choice(["win0", "win1", "win2"]))
    box((w, d, h), (0, 0, z0 + h / 2), mat, bevel=0.15)


def b_megablock(rng):
    w, d = 22, 20
    parts = [(22, 20, 40, 0, 0), (18, 16, 30, -1, 1), (12, 12, 26, 2, -1)]
    z = 0
    for pw, pd, ph, ox, oy in parts:
        box((pw, pd, ph), (ox, oy, z + ph / 2), M(rng.choice(["win0", "win1", "win2"])), bevel=0.2)
        box((pw + 0.6, pd + 0.6, 0.6), (ox, oy, z + ph), M("concrete"), bevel=0.06)
        z += ph
    shopfront(w, d, rng, "MARKET", "amber")
    sign_cluster(w, d, 5, 20, rng, 10)
    ac_units(w, d, 5, 38, rng, 26)
    ac_units(w, d, 5, 38, rng, 12, face="side")
    pipes(w, d, 40, rng, 4)
    holo_ad(9, 14, (w / 2 + 0.2, 0, 52), "ad_cyan", "SYNTH", facing="side")
    roof(12, 12, z, rng)
    return w + 2, d + 4, z + 8, "tower"


def b_arcology(rng):
    tiers = [(20, 18, 24), (16, 15, 22), (12, 11, 20), (8, 8, 16)]
    z = 0
    for i, (w, d, h) in enumerate(tiers):
        tower_mass(w, d, h, rng, z0=z)
        box((w + 1, d + 1, 0.5), (0, 0, z + h), M("metal"), bevel=0.05)
        box((w + 1.05, d + 1.05, 0.1), (0, 0, z + h - 0.2), glow(["amber", "cyan", "pink", "white"][i], 2))
        z += h
    shopfront(20, 18, rng, "ARCOLOGY", "cyan")
    sign_cluster(20, 18, 5, 14, rng, 6)
    cyl(0.4, 18, (0, 0, z + 9), M("metal"), verts=8)
    sphere(0.3, (0, 0, z + 18.3), glow("red", 8))
    return 22, 22, z + 18, "tower"


def b_glass_tower(rng):
    w, d, h = 16, 16, 78
    tower_mass(w, d, h, rng, glassy=True)
    for x in (-w / 2, -w / 4, 0, w / 4, w / 2):                                       # vertical light fins
        box((0.3, 0.6, h), (x, -d / 2 - 0.3, h / 2), M("metal"), bevel=0.03)
        box((0.08, 0.62, h), (x, -d / 2 - 0.32, h / 2), glow("cyan", 1.5))
    for z in range(4, h, 4):
        box((w + 0.1, d + 0.1, 0.25), (0, 0, z), M("metal"))
    holo_ad(10, 16, (w / 2 + 0.2, 0, 40), "ad_pink", "ARASHI", facing="side")
    shopfront(w, d, rng, "LOBBY", "white", depth=2)
    roof(w, d, h, rng, tank=False)
    return w + 2, d + 4, h + 8, "tower"


def b_twin_towers(rng):
    for sx, h in ((-6.5, 64), (6.5, 54)):
        box((10, 12, h), (sx, 0, h / 2), M(rng.choice(["win0", "win1"])), bevel=0.2)
        box((10.4, 12.4, 0.6), (sx, 0, h), M("concrete"))
        sphere(0.2, (sx, 0, h + 0.8), glow("red", 8))
    box((3.2, 4, 3), (0, 0, 34), M("glass"), bevel=0.1)                                # sky bridge
    box((3.3, 4.1, 0.12), (0, 0, 32.4), glow("violet", 3))
    box((3.3, 4.1, 0.12), (0, 0, 35.6), glow("violet", 3))
    sign_cluster(23, 12, 4, 16, rng, 8)
    ac_units(23, 12, 4, 50, rng, 20)
    shopfront(23, 12, rng, "TWIN CITY", "violet")
    return 24, 15, 64, "tower"


def b_corp_hq(rng):
    r, h = 10, 88
    cyl(r, h, (0, 0, h / 2), M("glass"), verts=32)
    for z in range(5, h, 5):
        cyl(r + 0.15, 0.5, (0, 0, z), M("metal"), verts=32)
    for k in range(12):                                                                # vertical light lines
        a = k / 12 * math.tau
        box((0.12, 0.12, h), (math.cos(a) * (r + 0.1), math.sin(a) * (r + 0.1), h / 2), glow("white", 1.2))
    cyl(r + 2, 1.5, (0, 0, h + 0.75), M("metal"), verts=32, bevel=0.1)
    cyl(r + 2.05, 0.3, (0, 0, h + 0.4), glow("amber", 3), verts=32)
    cyl(0.3, 16, (0, 0, h + 8), M("metal"), verts=8)
    sphere(0.3, (0, 0, h + 16.3), glow("red", 8))
    box((14, 8, 6), (0, -r - 2, 3), M("concrete"), bevel=0.15)                         # lobby podium
    lightbox("ORBITAL", "amber", (0, -r - 6.2, 4.5), h=1.6)
    box((6, 0.1, 3.5), (0, -r - 6.05, 1.75), M("glass"))
    return 24, 26, h + 16, "tower"


def b_kowloon_stack(rng):
    """Dense residential block: balconies, cages, laundry poles, AC units, signs everywhere."""
    w, d, h = 22, 12, 36
    box((w, d, h), (0, 0, h / 2), M("win2"), bevel=0.15)
    for z in range(4, h, 3):
        for x in range(-9, 10, 4):
            if rng.random() < 0.55:                                                   # window cages
                box((2.8, 0.7, 1.8), (x, -d / 2 - 0.35, z + 1), M("metal"), tile=2)
                box((2.6, 0.05, 1.6), (x, -d / 2 - 0.72, z + 1), M("dark"))
            if rng.random() < 0.2:                                                     # laundry pole
                box((0.04, 1.4, 0.04), (x + 1, -d / 2 - 0.9, z + 2), M("metal"))
                box((0.3, 0.05, 0.6), (x + 1, -d / 2 - 1.2, z + 1.7), M(rng.choice(["cloth_red", "denim", "canvas_blue"])))
    ac_units(w, d, 4, h - 2, rng, 30)
    shopfront(w, d, rng, "TEA HOUSE", "green")
    sign_cluster(w, d, 5, 14, rng, 9)
    pipes(w, d, h, rng, 5)
    roof(w, d, h, rng)
    return w + 2, d + 4, h + 8, "residential"


def b_capsule_hotel(rng):
    w, d, h = 12, 9, 22
    box((w, d, h), (0, 0, h / 2), M("concrete"), bevel=0.15)
    for z in [4 + i * 2 for i in range(9)]:
        for x in [-4.5 + i * 1.8 for i in range(6)]:
            lit = rng.random() < 0.5
            cyl(0.7, 0.4, (x, -d / 2 - 0.1, z), M("metal"), verts=16, rot=(math.pi / 2, 0, 0), bevel=0.04)
            cyl(0.58, 0.1, (x, -d / 2 - 0.32, z), glow(rng.choice(["cyan", "warm"]), 2) if lit else M("glass"),
                verts=16, rot=(math.pi / 2, 0, 0))
    vblade("PODS", "cyan", (w / 2 + 0.3, -d / 2 - 0.6, 12))
    shopfront(w, d, rng, "CAPSULE", "cyan")
    roof(w, d, h, rng, tank=False)
    return w + 1, d + 3, h + 8, "hotel"


def b_shophouse(rng):
    """Narrow 4-storey shophouse with living floors above the shop."""
    w, d, h = 8, 10, 14
    box((w, d, h), (0, 0, h / 2), M("win1"), bevel=0.12)
    for z in (6.5, 9.5, 12.5):
        box((w - 1, 1.1, 0.15), (0, -d / 2 - 0.55, z - 1.4), M("concrete"))           # balcony
        box((w - 1, 0.05, 1.0), (0, -d / 2 - 1.08, z - 0.9), M("metal"))
    shopfront(w, d, rng, rng.choice(["DUMPLING", "TAILOR", "PAWN", "OPTICS"]), rng.choice(SIGN_COLORS))
    vblade(rng.choice(["JADE", "GOLD", "TEA", "24H"]), rng.choice(SIGN_COLORS), (w / 2 - 0.4, -d / 2 - 0.9, 9))
    ac_units(w, d, 5, h - 1, rng, 5)
    roof(w, d, h, rng, tank=rng.random() < 0.5)
    return w + 1, d + 3, h + 8, "residential"


def b_container_home(rng):
    stack = [(0, 0, 0, 0, "paint_red"), (0.5, 0.3, 2.6, 0.1, "paint_teal"), (-0.6, -0.3, 5.2, -0.07, "metal"),
             (0.3, 0.2, 7.8, 0.05, "paint_yellow")]
    for x, y, z, rz, m in stack:
        box((6.1, 2.45, 2.6), (x, y, z + 1.3), M(m), rot=(0, 0, rz), bevel=0.05)
        for k in range(-5, 6):                                                         # corrugation
            box((0.08, 2.5, 2.5), (x + k * 0.5, y, z + 1.3), M(m), rot=(0, 0, rz))
        box((1.6, 0.06, 1.0), (x + 1.2, y - 1.27, z + 1.5), glow(rng.choice(["warm", "pink", "cyan"]), 1.8), rot=(0, 0, rz))
    box((0.1, 2.4, 10), (-3.4, 0, 5), M("metal"))
    lightbox("ROOMS", "pink", (0, -1.5, 10.8), h=0.8)
    return 7, 4, 11.5, "residential"


def _store(w, d, rng, name, color, floors=2, win="win0"):
    h = 4.2 + floors * 3
    box((w, d, h), (0, 0, h / 2), M(win), bevel=0.12)
    box((w + 0.2, d + 0.2, 4.2), (0, 0, 2.1), M("concrete"), bevel=0.08)
    shopfront(w, d + 0.4, rng, name, color)
    sign_cluster(w, d, 5.5, h - 1, rng, max(2, int(w / 4)))
    ac_units(w, d, 5, h - 1, rng, int(w / 2))
    roof(w, d, h, rng, tank=rng.random() < 0.4)
    return h


def b_noodle_shop(rng):
    w, d = 10, 9
    h = _store(w, d, rng, "NOODLES", "amber")
    for x in (-3, -1.8, -0.6):                                                         # stools and counter
        cyl(0.25, 0.75, (x, -d / 2 - 1.7, 0.38), M("chrome"), verts=12)
    box((4.5, 0.6, 1.0), (-1.8, -d / 2 - 1.0, 0.5), M("metal"), bevel=0.04)
    return w + 1, d + 3, h + 8, "store"


def b_convenience_store(rng):
    w, d = 13, 10
    h = _store(w, d, rng, "NITE MART", "green", floors=1, win="win1")
    box((1.1, 0.8, 1.9), (-w / 2 + 1, -d / 2 - 0.8, 0.95), M("paint_teal"), bevel=0.05)  # vending machines
    box((0.9, 0.05, 1.2), (-w / 2 + 1, -d / 2 - 1.22, 1.1), glow("cyan", 1.6))
    box((1.1, 0.8, 1.9), (-w / 2 + 2.3, -d / 2 - 0.8, 0.95), M("paint_red"), bevel=0.05)
    box((0.9, 0.05, 1.2), (-w / 2 + 2.3, -d / 2 - 1.22, 1.1), glow("pink", 1.6))
    return w + 1, d + 3, h + 8, "store"


def b_arcade(rng):
    w, d = 14, 12
    h = _store(w, d, rng, "ARCADE", "pink", floors=2, win="win2")
    holo_ad(8, 4, (0, -d / 2 - 0.3, h - 2.5), "ad_pink", "PLAY")
    return w + 1, d + 3, h + 8, "store"


def b_clinic(rng):
    w, d = 12, 11
    h = _store(w, d, rng, "IMPLANTS", "white", floors=3)
    box((0.5, 0.25, 2.2), (w / 2 - 1.3, -d / 2 - 0.3, h - 2.5), glow("green", 4))
    box((2.2, 0.25, 0.5), (w / 2 - 1.3, -d / 2 - 0.3, h - 2.5), glow("green", 4))
    return w + 1, d + 3, h + 8, "service"


def b_bar(rng):
    w, d = 9, 10
    h = _store(w, d, rng, "DATA BAR", "violet", floors=2)
    for x in (-3, 0, 3):
        sphere(0.3, (x, -d / 2 - 1.4, 3.2), glow("pink", 4))
    return w + 1, d + 3, h + 8, "store"


def b_repair_shop(rng):
    w, d = 11, 10
    h = _store(w, d, rng, "REPAIR", "cyan", floors=1, win="win1")
    for i in range(4):
        box((0.9, 0.6, 0.5), (-3.5 + i * 1.1, -d / 2 - 1.2, 0.25 + (i % 2) * 0.5), M("metal"), bevel=0.03, tile=2)
    return w + 1, d + 3, h + 8, "store"


def b_data_center(rng):
    w, d, h = 24, 16, 10
    box((w, d, h), (0, 0, h / 2), M("metal"), bevel=0.2, tile=8)
    for x in range(-10, 11, 4):
        box((2.6, 0.2, 7), (x, -d / 2 - 0.1, 4.5), M("dark"))
        for z in range(2, 8):
            box((2.4, 0.25, 0.08), (x, -d / 2 - 0.15, z + 0.5), M("metal"))
        box((2.6, 0.06, 0.1), (x, -d / 2 - 0.25, 8.3), glow("cyan", 2.5))
    for x in (-8, -3, 2, 7):
        cyl(1.7, 1.3, (x, 2, h + 0.65), M("metal"), verts=20, bevel=0.05)
        cyl(1.4, 0.05, (x, 2, h + 1.32), M("dark"), verts=20)
    lightbox("NODE 7", "cyan", (0, -d / 2 - 0.3, h - 0.6), h=1.0)
    return w, d + 1, h + 2, "industrial"


def b_parking_garage(rng):
    w, d, levels = 20, 16, 5
    for i in range(levels + 1):
        box((w, d, 0.45), (0, 0, i * 3), M("concrete"), bevel=0.05)
        if i:
            box((w, 0.25, 1.0), (0, -d / 2, i * 3 + 0.7), M("concrete"), bevel=0.04)
            box((w, 0.05, 0.08), (0, -d / 2 - 0.15, i * 3 - 0.3), glow("amber", 2))
    for x in (-9, -4.5, 0, 4.5, 9):
        for y in (-7.5, 7.5):
            box((0.6, 0.6, levels * 3), (x, y, levels * 1.5), M("concrete"))
    lightbox("PARK", "cyan", (w / 2 - 2.5, -d / 2 - 0.4, 5), h=1.4)
    return w, d + 1, levels * 3 + 1, "industrial"


def b_patrol_kiosk(rng):
    r, h = 2.3, 3.3
    cyl(r, h, (0, 0, h / 2), M("metal"), verts=8, bevel=0.05)
    cyl(r + 0.05, 1.1, (0, 0, 2.3), M("glass"), verts=8)
    cyl(r + 0.4, 0.3, (0, 0, h + 0.15), M("concrete"), verts=8)
    sphere(0.3, (-0.5, 0, h + 0.55), glow("red", 8))
    sphere(0.3, (0.5, 0, h + 0.55), glow("cyan", 8))
    lightbox("PATROL", "cyan", (0, -r - 0.15, 1.2), h=0.5)
    return 5.5, 5.5, h + 1, "service"


def b_market_stalls(rng):
    for i, x in enumerate((-5, 0, 5)):
        box((4.2, 3.2, 0.1), (x, 0, 2.7), M(["canvas_red", "canvas_blue", "canvas_red"][i]), rot=(math.radians(-6), 0, 0))
        for cx in (-1.9, 1.9):
            for cy in (-1.4, 1.4):
                cyl(0.05, 2.7, (x + cx, cy, 1.35), M("metal"), verts=6)
        box((3.8, 1.2, 0.9), (x, -0.8, 0.45), M("metal"), bevel=0.04)
        for k in range(5):
            box((0.45, 0.4, 0.3), (x - 1.4 + k * 0.7, -0.8, 1.05), M(rng.choice(["paint_red", "paint_yellow", "paint_teal"])))
        for k in range(6):                                                              # string lights
            sphere(0.07, (x - 1.8 + k * 0.72, -1.55, 2.5), glow(["warm", "amber", "pink"][i], 6), seg=6)
        lightbox(["SUSHI", "CHIPS", "TEA"][i], ["amber", "cyan", "pink"][i], (x, -1.4, 3.3), h=0.6)
    return 15, 4.5, 3.8, "store"


def b_hotel(rng):
    w, d, h = 16, 14, 46
    tower_mass(w, d, h, rng, win="win0")
    ledges(w, d, h, 6, rng)
    box((w + 2, 4, 0.3), (0, -d / 2 - 2, 4.6), M("concrete"))
    box((w + 2, 0.06, 0.12), (0, -d / 2 - 4, 4.45), glow("amber", 3))
    vblade("HOTEL", "amber", (w / 2 + 0.3, -d / 2 - 0.9, 24), cell=1.6)
    box((5, 0.1, 3.6), (0, -d / 2 - 0.05, 1.8), M("glass"))
    ac_units(w, d, 6, h - 2, rng, 18)
    roof(w, d, h, rng)
    return w + 2, d + 5, h + 8, "hotel"


def b_holo_tower(rng):
    cyl(0.8, 28, (0, 0, 14), M("metal"), verts=10, bevel=0.05)
    box((14, 0.8, 8), (0, 0, 30), M("dark"), bevel=0.1)
    box((13.4, 0.1, 7.4), (0, -0.42, 30), M("ad_amber"), tile=14)
    text("STAY AWAKE", (0, -0.5, 30), 1.8, glow("white", 4))
    box((13.4, 0.1, 7.4), (0, 0.42, 30), M("ad_cyan"), tile=14)
    for x in (-6.5, 6.5):
        sphere(0.25, (x, 0, 34.3), glow("red", 8))
    return 14, 2, 34.5, "landmark"


BUILDINGS = {
    "megablock": b_megablock, "arcology": b_arcology, "glass_tower": b_glass_tower, "twin_towers": b_twin_towers,
    "corp_hq": b_corp_hq, "kowloon_stack": b_kowloon_stack, "capsule_hotel": b_capsule_hotel,
    "shophouse": b_shophouse, "container_home": b_container_home, "noodle_shop": b_noodle_shop,
    "convenience_store": b_convenience_store, "arcade": b_arcade, "clinic": b_clinic, "bar": b_bar,
    "repair_shop": b_repair_shop, "data_center": b_data_center, "parking_garage": b_parking_garage,
    "patrol_kiosk": b_patrol_kiosk, "market_stalls": b_market_stalls, "hotel": b_hotel, "holo_tower": b_holo_tower,
}


# ------------------------------------------------------------------ vehicles
def wheel(x, y, r=0.38, w=0.28):
    cyl(r, w, (x, y, r), M("rubber"), verts=20, rot=(math.pi / 2, 0, 0), bevel=0.04)
    cyl(r * 0.6, w + 0.02, (x, y, r), M("chrome"), verts=12, rot=(math.pi / 2, 0, 0))


def p_car(rng):
    body = [(-2.3, 0.35), (2.3, 0.35), (2.35, 0.75), (1.4, 0.95), (0.7, 1.45), (-1.1, 1.5), (-2.0, 1.0), (-2.35, 0.9)]
    extrude_profile(body, 1.9, M("paint_red"), bevel=0.08)
    glass = [(1.25, 1.0), (0.65, 1.38), (-1.0, 1.42), (-1.8, 1.02)]
    extrude_profile(glass, 1.92, M("glass"), bevel=0.02)
    for x in (-1.45, 1.45):
        for y in (-0.88, 0.88):
            wheel(x, y)
    box((0.05, 1.5, 0.1), (2.36, 0, 0.72), glow("white", 6))
    box((0.05, 1.7, 0.08), (-2.36, 0, 0.88), glow("red", 6))
    box((4.0, 1.5, 0.03), (0, 0, 0.18), glow("cyan", 3))                                  # underglow
    return 4.7, 2.0, 1.5, "vehicle"


def p_taxi(rng):
    body = [(-2.4, 0.35), (2.4, 0.35), (2.45, 0.8), (1.3, 0.95), (0.8, 1.55), (-1.2, 1.55), (-2.0, 1.0), (-2.45, 0.95)]
    extrude_profile(body, 1.95, M("paint_yellow"), bevel=0.08)
    extrude_profile([(1.15, 1.0), (0.75, 1.48), (-1.1, 1.48), (-1.8, 1.02)], 1.97, M("glass"), bevel=0.02)
    for x in (-1.5, 1.5):
        for y in (-0.9, 0.9):
            wheel(x, y)
    lightbox("TAXI", "yellow", (0, 0, 1.85), h=0.35)
    box((0.05, 1.5, 0.1), (2.46, 0, 0.75), glow("white", 6))
    box((0.05, 1.7, 0.08), (-2.46, 0, 0.9), glow("red", 6))
    return 4.9, 2.0, 2.1, "vehicle"


def p_flying_car(rng):
    body = [(-2.2, -0.2), (2.4, -0.1), (2.5, 0.15), (1.0, 0.45), (0.3, 0.95), (-1.4, 0.9), (-2.3, 0.35)]
    extrude_profile(body, 2.0, M("metal"), loc=(0, 0, 0), bevel=0.1)
    extrude_profile([(0.85, 0.5), (0.25, 0.88), (-1.2, 0.84), (-1.6, 0.55)], 2.02, M("glass"), bevel=0.02)
    for x in (-1.5, 1.5):
        for y in (-1.3, 1.3):
            cyl(0.5, 0.3, (x, y, -0.15), M("metal"), verts=20, bevel=0.04)
            cyl(0.38, 0.05, (x, y, -0.32), glow("cyan", 5), verts=20)
    box((0.05, 1.6, 0.1), (2.52, 0, 0.1), glow("white", 6))
    box((0.05, 1.8, 0.1), (-2.31, 0, 0.35), glow("red", 6))
    return 5.0, 3.6, 1.4, "vehicle"


def p_bike(rng):
    for x in (-0.8, 0.8):
        cyl(0.38, 0.16, (x, 0, 0.38), M("rubber"), verts=20, rot=(math.pi / 2, 0, 0), bevel=0.03)
        cyl(0.39, 0.04, (x, 0, 0.38), glow("pink", 3), verts=20, rot=(math.pi / 2, 0, 0))
    extrude_profile([(-0.9, 0.55), (0.9, 0.6), (0.7, 1.05), (-0.2, 1.1), (-0.9, 0.85)], 0.35, M("paint_teal"), bevel=0.05)
    box((0.08, 0.7, 0.06), (0.75, 0, 1.15), M("chrome"))
    box((0.05, 0.25, 0.08), (0.95, 0, 0.8), glow("white", 6))
    return 2.1, 0.8, 1.2, "vehicle"


def p_train(rng):
    """Monorail car for the elevated line."""
    extrude_profile([(-7, 0), (7, 0), (7.4, 1.5), (7, 2.9), (-7, 2.9), (-7.4, 1.5)], 2.8, M("metal"), bevel=0.15)
    for x in range(-6, 7, 2):
        box((1.5, 2.85, 0.9), (x, 0, 1.9), M("glass"))
        box((1.4, 2.6, 0.8), (x, 0, 1.9), M("interior"), tile=3)
    box((14, 2.9, 0.08), (0, 0, 0.9), glow("cyan", 3))
    box((0.05, 2, 0.3), (7.42, 0, 1.5), glow("white", 6))
    return 14.8, 2.9, 3.0, "vehicle"


# ------------------------------------------------------------------ people (skin modifier bodies)
def _skin_part(verts, edges, radii, material):
    me = bpy.data.meshes.new("body")
    me.from_pydata(verts, edges, [])
    o = bpy.data.objects.new("body", me)
    bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    sk = o.modifiers.new("skin", "SKIN")
    for v, r in zip(o.data.skin_vertices[0].data, radii):
        v.radius = r
    o.data.skin_vertices[0].data[0].use_root = True
    sub = o.modifiers.new("sub", "SUBSURF")
    sub.levels = 1
    bpy.ops.object.modifier_apply(modifier=sk.name)
    bpy.ops.object.modifier_apply(modifier=sub.name)
    bpy.ops.object.shade_smooth()
    o.data.materials.append(material)
    return o


def _person(rng, jacket, pants, skin, hair, trim, coat=False, stride=0.0):
    s = stride
    # legs: hip -> knee -> ankle -> toe, front is -X
    for side in (-1, 1):
        y = side * 0.11
        f = s * side
        _skin_part([(0, y, 0.98), (-f * 0.5, y, 0.52), (-f, y, 0.08), (-f - 0.16, y, 0.05)],
                   [(0, 1), (1, 2), (2, 3)], [(0.085, 0.085), (0.065, 0.065), (0.05, 0.05), (0.05, 0.04)], M(pants))
    # torso + arms in the jacket
    tv = [(0, 0, 0.95), (0, 0, 1.2), (0, 0, 1.45), (0, -0.2, 1.42), (s * 0.4, -0.25, 1.15), (s * 0.5, -0.24, 0.9),
          (0, 0.2, 1.42), (-s * 0.4, 0.25, 1.15), (-s * 0.5, 0.24, 0.9)]
    te = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (2, 6), (6, 7), (7, 8)]
    tr = [(0.15, 0.12), (0.17, 0.11), (0.19, 0.11), (0.07, 0.07), (0.055, 0.055), (0.045, 0.045),
          (0.07, 0.07), (0.055, 0.055), (0.045, 0.045)]
    _skin_part(tv, te, tr, M(jacket))
    if coat:                                                                            # long coat skirt
        _skin_part([(0, 0, 0.95), (0.02, 0, 0.45)], [(0, 1)], [(0.17, 0.14), (0.2, 0.17)], M(jacket))
    _skin_part([(0, 0, 1.47), (0, 0, 1.55)], [(0, 1)], [(0.05, 0.05), (0.05, 0.05)], M(skin))   # neck
    sphere(0.11, (0, 0, 1.68), M(skin), seg=14, scale=(1.05, 0.9, 1.18))                        # head
    sphere(0.115, (0.025, 0, 1.73), M(hair), seg=14, scale=(1.05, 0.95, 0.85))                  # hair
    for side in (-1, 1):                                                                          # hands
        sphere(0.045, (side * s * 0.5 * -1, side * 0.24, 0.84), M(skin), seg=8)
    box((0.04, 0.2, 0.045), (-0.105, 0, 1.69), glow(trim, 6), bevel=0.01)                       # visor
    box((0.02, 0.03, 0.42), (-0.17, 0.05, 1.18), glow(trim, 4))                                 # jacket trim
    box((0.02, 0.32, 0.03), (-0.17, 0, 1.4), glow(trim, 4))
    return 0.5, 0.6, 1.85, "person"


def p_person_a(rng):
    return _person(rng, "leather", "cloth_black", "skin", "hair_pink", "cyan", stride=0.18)


def p_person_b(rng):
    return _person(rng, "cloth_olive", "denim", "skin2", "hair_black", "amber", coat=True, stride=0.1)


def p_person_c(rng):
    return _person(rng, "cloth_red", "cloth_black", "skin", "hair_white", "pink", stride=0.22)


def p_person_d(rng):
    return _person(rng, "cloth_black", "cloth_black", "skin2", "hair_black", "green", coat=True, stride=0.15)


# ------------------------------------------------------------------ props
def p_streetlamp(rng):
    cyl(0.12, 6.5, (0, 0, 3.25), M("metal"), verts=10, bevel=0.02)
    cyl(0.25, 0.4, (0, 0, 0.2), M("metal"), verts=10)
    box((1.6, 0.18, 0.15), (0.7, 0, 6.5), M("metal"), bevel=0.02)
    box((0.9, 0.35, 0.12), (1.2, 0, 6.38), M("dark"), bevel=0.02)
    box((0.8, 0.3, 0.03), (1.2, 0, 6.31), glow("warm", 8))
    return 1.8, 0.5, 6.6, "prop"


def p_holo_board(rng):
    cyl(0.12, 3.4, (0, 0, 1.7), M("metal"), verts=8)
    holo_ad(3.4, 1.8, (0, 0, 4.2), "ad_cyan", "RAMEN")
    return 3.6, 0.5, 5.2, "prop"


def p_vending(rng):
    box((1.1, 0.8, 2.0), (0, 0, 1.0), M("paint_red"), bevel=0.05)
    box((0.9, 0.05, 1.2), (0, -0.42, 1.2), M("ad_pink"), tile=1.2)
    box((0.3, 0.05, 0.2), (0.25, -0.42, 0.4), M("dark"))
    return 1.2, 0.9, 2.0, "prop"


def p_trash(rng):
    for i in range(5):
        sphere(rng.uniform(0.3, 0.45), (rng.uniform(-0.7, 0.7), rng.uniform(-0.4, 0.4), 0.3), M("trash"), seg=10,
               scale=(1, 1, 0.8))
    box((1.4, 0.9, 1.1), (0.4, 0.8, 0.55), M("paint_teal"), bevel=0.05)
    return 2.4, 2.0, 1.2, "prop"


def p_rail_segment(rng):
    """One 16 m span of elevated monorail track with its pillar."""
    cyl(0.9, 9, (0, 0, 4.5), M("concrete"), verts=16, bevel=0.05)
    box((3.2, 2.2, 0.8), (0, 0, 9.2), M("concrete"), bevel=0.08)
    box((16, 1.4, 1.0), (0, 0, 10.1), M("concrete"), bevel=0.08)
    box((16, 0.06, 0.08), (0, -0.72, 10.3), glow("cyan", 2.5))
    box((16, 0.06, 0.08), (0, 0.72, 10.3), glow("cyan", 2.5))
    return 16, 3.2, 10.6, "prop"


def p_shard(rng):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.35, location=(0, 0, 0))
    o = bpy.context.active_object
    o.scale = (0.6, 0.6, 1.3)
    o.data.materials.append(glow("cyan", 6))
    return 0.5, 0.5, 0.9, "pickup"


def p_exit_gate(rng):
    for x in (-2.6, 2.6):
        box((0.7, 0.7, 5.2), (x, 0, 2.6), M("metal"), bevel=0.06)
    box((6, 0.8, 0.8), (0, 0, 5.4), M("metal"), bevel=0.06)
    box((4.5, 0.05, 4.8), (0, 0, 2.5), glow("green", 1.5))
    lightbox("EXIT", "green", (0, -0.55, 6.3), h=0.7)
    return 6, 1.2, 6.7, "goal"


PROPS = {
    "car": p_car, "taxi": p_taxi, "flying_car": p_flying_car, "bike": p_bike, "train": p_train,
    "streetlamp": p_streetlamp, "holo_board": p_holo_board, "vending": p_vending, "trash": p_trash,
    "rail_segment": p_rail_segment, "shard": p_shard, "exit_gate": p_exit_gate,
    "person_a": p_person_a, "person_b": p_person_b, "person_c": p_person_c, "person_d": p_person_d,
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
    return "CYCLES"


def render_preview(name, size):
    w, d, h = size
    scene = bpy.context.scene
    set_engine(scene)
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.4
    scene.render.resolution_x = scene.render.resolution_y = 640
    scene.render.filepath = os.path.join(OUT_RENDERS, name + ".png")
    world = bpy.data.worlds.new("night")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.02, 0.012, 0.04, 1)
    scene.world = world
    bpy.ops.mesh.primitive_plane_add(size=max(w, d, h) * 4, location=(0, 0, 0))
    g = bpy.context.active_object
    g.data.materials.append(flat("wet", (0.02, 0.02, 0.025), rough=0.12, metal=0.3))
    bpy.ops.object.light_add(type="SUN", rotation=(math.radians(55), 0, math.radians(35)))
    bpy.context.active_object.data.energy = 0.4
    bpy.context.active_object.data.color = (0.6, 0.7, 1.0)
    for loc, col in (((-w, -d * 2, h * 0.6), (1.0, 0.3, 0.7)), ((w * 1.5, -d, h * 0.3), (0.3, 0.8, 1.0))):
        bpy.ops.object.light_add(type="AREA", location=loc)
        L = bpy.context.active_object
        L.data.energy = 60 * max(h, 3) ** 1.4
        L.data.size = max(w, h)
        L.data.color = col
        dx, dy, dz = (-loc[0], -loc[1], h * 0.4 - loc[2])
        L.rotation_euler = (math.atan2(math.hypot(dx, dy), -dz), 0, math.atan2(dy, dx) - math.pi / 2)
    span = max(w, d, h)
    dist = span * 1.45 + 2
    cam_loc = (dist * 0.55, -dist * 0.85, h * 0.3 + span * 0.1)
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    dx, dy, dz = (0 - cam_loc[0], 0 - cam_loc[1], h * 0.45 - cam_loc[2])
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
                              use_selection=True, export_apply=True, export_image_format="JPEG")
    render_preview(name, (w, d, h))
    print(f"built {name}: {w}x{d}x{h} {kind}")
    return {"w": w, "d": d, "h": h, "kind": kind}


def main():
    reset()
    textures.build_all(TEX, OUT_GAME_TEX)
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
    elif not ONLY:
        for f in os.listdir(OUT_MODELS):                       # drop models from the old version
            if f.endswith(".glb") and f[:-4] not in meta:
                os.remove(os.path.join(OUT_MODELS, f))
    json.dump(meta, open(path, "w"), indent=1)
    print("done:", len(meta), "models")


main()
