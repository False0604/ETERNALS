"""ETERNALS game actors: collectibles, weapon, enemies, bosses and pickups, built from code.

Run from tempo/env/blender (Blender 5.3):
    blender -b --factory-startup -P Scripts/build_characters.py            build, render, export everything
    blender -b --factory-startup -P Scripts/build_characters.py -- sentry  one asset group

Writes Exports/Characters/<Name>.fbx, Exports/characters.json (material slots, pivots, sizes) and
renders/chars/<Name>.png. All designs are our own. Rigid parts only: enemies animate in Unreal by
moving their parts (torso yaw, bob, leg sway), and the humanoid bosses and the player wear these
parts on the stock Unreal mannequin skeleton.

Units are metres, Z up, X forward. Each asset's origin is its pivot in Unreal (feet centre for
bodies, the joint for moving parts, the grip for the carbine).
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "Exports", "Characters")
RENDERS = os.path.join(os.path.dirname(ROOT), "renders", "chars")

# Material slots. Unreal builds one instance per slot name (see eternals_game.py).
# kind: surface (Tint, roughness, metallic) or emissive (Color, strength)
MATS = {
    "M_Char_Armor":      {"kind": "surface", "color": (0.13, 0.14, 0.15), "rough": 0.45, "metal": 0.6},
    "M_Char_ArmorLight": {"kind": "surface", "color": (0.42, 0.42, 0.40), "rough": 0.5, "metal": 0.5},
    "M_Char_Olive":      {"kind": "surface", "color": (0.20, 0.22, 0.17), "rough": 0.55, "metal": 0.35},
    "M_Char_Rust":       {"kind": "surface", "color": (0.30, 0.20, 0.13), "rough": 0.7, "metal": 0.5},
    "M_Char_Black":      {"kind": "surface", "color": (0.015, 0.015, 0.018), "rough": 0.3, "metal": 0.2},
    "M_Char_Rubber":     {"kind": "surface", "color": (0.03, 0.03, 0.03), "rough": 0.85, "metal": 0.0},
    "M_Char_Gunmetal":   {"kind": "surface", "color": (0.07, 0.075, 0.08), "rough": 0.3, "metal": 0.9},
    "M_Char_Ceramic":    {"kind": "surface", "color": (0.62, 0.48, 0.26), "rough": 0.25, "metal": 0.85},
    "M_Char_Fabric":     {"kind": "surface", "color": (0.035, 0.035, 0.04), "rough": 0.9, "metal": 0.0},
    "M_Glow_Amber":      {"kind": "emissive", "color": (1.0, 0.42, 0.06), "emit": 12.0},
    "M_Glow_Yellow":     {"kind": "emissive", "color": (1.0, 0.78, 0.12), "emit": 10.0},
    "M_Glow_Cyan":       {"kind": "emissive", "color": (0.1, 0.85, 1.0), "emit": 10.0},
    "M_Glow_Magenta":    {"kind": "emissive", "color": (0.85, 0.12, 1.0), "emit": 12.0},
    "M_Glow_Red":        {"kind": "emissive", "color": (1.0, 0.05, 0.03), "emit": 14.0},
    "M_Glow_Blue":       {"kind": "emissive", "color": (0.15, 0.45, 1.0), "emit": 10.0},
    "M_Glow_Core":       {"kind": "emissive", "color": (0.35, 1.0, 0.85), "emit": 25.0},
    "M_Glow_White":      {"kind": "emissive", "color": (1.0, 1.0, 1.0), "emit": 8.0},
    # iteration 2 (concept sheets in References/characters)
    "M_Char_Satin":      {"kind": "surface", "color": (0.03, 0.031, 0.034), "rough": 0.38, "metal": 0.35},
    "M_Char_Visor":      {"kind": "surface", "color": (0.008, 0.009, 0.012), "rough": 0.08, "metal": 0.6},
    "M_Char_Hex":        {"kind": "surface", "color": (0.09, 0.095, 0.1), "rough": 0.55, "metal": 0.7},
    "M_Char_Gold":       {"kind": "surface", "color": (0.78, 0.58, 0.24), "rough": 0.28, "metal": 1.0},
    "M_Char_Chrome":     {"kind": "surface", "color": (0.62, 0.63, 0.66), "rough": 0.12, "metal": 1.0},
    "M_Char_Suit":       {"kind": "surface", "color": (0.018, 0.018, 0.02), "rough": 0.42, "metal": 0.0},
    "M_Char_SuitSilk":   {"kind": "surface", "color": (0.022, 0.022, 0.026), "rough": 0.18, "metal": 0.0},
    "M_Char_Shirt":      {"kind": "surface", "color": (0.16, 0.16, 0.17), "rough": 0.7, "metal": 0.0},
    "M_Char_Patch":      {"kind": "surface", "color": (0.035, 0.03, 0.026), "rough": 0.6, "metal": 0.25},
    "M_Char_Slate":      {"kind": "surface", "color": (0.11, 0.12, 0.13), "rough": 0.45, "metal": 0.5},
    "M_Char_Concrete":   {"kind": "surface", "color": (0.36, 0.35, 0.33), "rough": 0.85, "metal": 0.0},
    "M_Char_Wood":       {"kind": "surface", "color": (0.32, 0.22, 0.12), "rough": 0.75, "metal": 0.0},
    "M_Char_Steel":      {"kind": "surface", "color": (0.2, 0.24, 0.26), "rough": 0.45, "metal": 0.8},
    # street props (iteration 2)
    "M_Char_FabricRed":    {"kind": "surface", "color": (0.42, 0.04, 0.035), "rough": 0.85, "metal": 0.0},
    "M_Char_FabricTeal":   {"kind": "surface", "color": (0.02, 0.22, 0.24), "rough": 0.85, "metal": 0.0},
    "M_Char_FabricYellow": {"kind": "surface", "color": (0.5, 0.36, 0.05), "rough": 0.85, "metal": 0.0},
    "M_Char_PaintRed":     {"kind": "surface", "color": (0.25, 0.03, 0.03), "rough": 0.35, "metal": 0.6},
    "M_Char_Glass":        {"kind": "surface", "color": (0.025, 0.03, 0.04), "rough": 0.14, "metal": 0.45},
    "M_Char_Leaf":         {"kind": "surface", "color": (0.03, 0.08, 0.04), "rough": 0.8, "metal": 0.0},
    "M_Char_Paving":       {"kind": "surface", "color": (0.12, 0.12, 0.13), "rough": 0.7, "metal": 0.0},
    "M_Glow_Warm":         {"kind": "emissive", "color": (1.0, 0.55, 0.22), "emit": 6.0},
    "M_Glow_Window":       {"kind": "emissive", "color": (0.85, 0.82, 0.7), "emit": 1.6},
}


# ------------------------------------------------------------------ helpers
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for name, spec in MATS.items():
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes.get("Principled BSDF")
        c = spec["color"]
        if spec["kind"] == "surface":
            b.inputs["Base Color"].default_value = (*c, 1)
            b.inputs["Roughness"].default_value = spec["rough"]
            b.inputs["Metallic"].default_value = spec["metal"]
        else:
            b.inputs["Base Color"].default_value = (*c, 1)
            b.inputs["Emission Color"].default_value = (*c, 1)
            b.inputs["Emission Strength"].default_value = spec["emit"] * 0.4
        m.diffuse_color = (*c, 1)


def _finish(o, mat, bevel, segs=2):
    o.data.materials.append(bpy.data.materials[mat])
    if bevel:
        md = o.modifiers.new("bev", "BEVEL")
        md.width = bevel
        md.segments = segs
        md.limit_method = "ANGLE"
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def box(size, loc, mat, rot=(0, 0, 0), bevel=0.01):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=[math.radians(r) for r in rot])
    o = bpy.context.object
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    return _finish(o, mat, bevel)


def cyl(r, depth, loc, mat, rot=(0, 0, 0), verts=24, bevel=0.005, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=loc, vertices=verts,
                                            rotation=[math.radians(a) for a in rot])
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=depth, location=loc, vertices=verts,
                                        rotation=[math.radians(a) for a in rot])
    return _finish(bpy.context.object, mat, bevel)


def sphere(r, loc, mat, scale=(1, 1, 1), seg=32):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=seg, ring_count=seg // 2)
    o = bpy.context.object
    o.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    return _finish(o, mat, 0)


def torus(R, r, loc, mat, rot=(0, 0, 0), maj=48, mn=12):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, location=loc, major_segments=maj,
                                     minor_segments=mn, rotation=[math.radians(a) for a in rot])
    return _finish(bpy.context.object, mat, 0)


def ico_cage(r, thick, loc, mat, sub=1):
    bpy.ops.mesh.primitive_ico_sphere_add(radius=r, subdivisions=sub, location=loc)
    o = bpy.context.object
    w = o.modifiers.new("wire", "WIREFRAME")
    w.thickness = thick
    w.use_even_offset = True
    return _finish(o, mat, 0)


def limb(a, b, r, mat, r2=None):
    """Cylinder from point a to point b."""
    a, b = Vector(a), Vector(b)
    d = b - a
    o = cyl(r, d.length, (a + b) / 2, mat, verts=16, r2=r2)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d.normalized())
    return o


def mirror_y(objs):
    out = []
    for o in objs:
        c = o.copy()
        c.data = o.data.copy()
        bpy.context.collection.objects.link(c)
        c.location.y = -c.location.y
        if c.rotation_mode == "QUATERNION":
            q = c.rotation_quaternion
            c.rotation_quaternion = (q.w, -q.x, q.y, -q.z)
        else:
            c.rotation_euler.x = -c.rotation_euler.x
            c.rotation_euler.z = -c.rotation_euler.z
        out.append(c)
    return objs + out


def join(objs, name):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        for md in list(o.modifiers):
            bpy.ops.object.modifier_apply(modifier=md.name)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.object
    o.name = o.data.name = name
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    # merge duplicate material slots created by join
    seen, remap = {}, {}
    for i, s in enumerate(o.material_slots):
        n = s.material.name
        remap[i] = seen.setdefault(n, len(seen))
    mats = list(seen.keys())
    idx = [remap[p.material_index] for p in o.data.polygons]
    o.data.materials.clear()            # Blender 5 resets face material indices here, so restore them after
    for n in mats:
        o.data.materials.append(bpy.data.materials[n])
    for p, i in zip(o.data.polygons, idx):
        p.material_index = i
    return o


ASSETS = {}


def register(group):
    def deco(fn):
        ASSETS[group] = fn
        return fn
    return deco


# ------------------------------------------------------------------ resonance core
@register("core")
def build_core():
    # central energy chamber inside a faceted cage, held by four pylons; the rings spin in Unreal
    parts = [sphere(0.11, (0, 0, 0), "M_Glow_Core", seg=32),
             ico_cage(0.17, 0.012, (0, 0, 0), "M_Char_Gunmetal", sub=1),
             ico_cage(0.15, 0.006, (0, 0, 0), "M_Glow_Core", sub=2)]
    for k in range(4):
        a = math.radians(45 + 90 * k)
        parts.append(limb((0.12 * math.cos(a), 0.12 * math.sin(a), -0.12),
                          (0.19 * math.cos(a), 0.19 * math.sin(a), 0.0), 0.014, "M_Char_ArmorLight"))
    parts += [cyl(0.05, 0.035, (0, 0, 0.19), "M_Char_Gunmetal", verts=6),
              cyl(0.05, 0.035, (0, 0, -0.19), "M_Char_Gunmetal", verts=6)]
    base = join(parts, "SM_ResonanceCore")
    rings = join([torus(0.25, 0.012, (0, 0, 0), "M_Char_Ceramic", rot=(90, 0, 0)),
                  torus(0.27, 0.008, (0, 0, 0), "M_Glow_Core", rot=(0, 90, 0)),
                  box((0.05, 0.02, 0.02), (0.25, 0, 0), "M_Glow_Core", bevel=0.004),
                  box((0.05, 0.02, 0.02), (-0.25, 0, 0), "M_Glow_Core", bevel=0.004)], "SM_ResonanceCore_Rings")
    return [base, rings]


# ------------------------------------------------------------------ player weapon
@register("carbine")
def build_carbine():
    # "Arc Carbine": bullpup energy carbine, grip at the origin, muzzle on +X
    p = [box((0.34, 0.06, 0.11), (0.05, 0, 0.06), "M_Char_Black", bevel=0.012),
         box((0.22, 0.065, 0.05), (0.27, 0, 0.09), "M_Char_Gunmetal", bevel=0.01),
         cyl(0.016, 0.22, (0.47, 0, 0.085), "M_Char_Gunmetal", rot=(0, 90, 0)),
         cyl(0.026, 0.06, (0.56, 0, 0.085), "M_Char_Black", rot=(0, 90, 0), verts=8),
         box((0.05, 0.035, 0.12), (0.0, 0, -0.05), "M_Char_Rubber", rot=(0, -15, 0), bevel=0.01),
         box((0.07, 0.05, 0.12), (-0.09, 0, 0.0), "M_Char_Gunmetal", rot=(0, 10, 0), bevel=0.01),
         box((0.14, 0.05, 0.09), (-0.2, 0, 0.06), "M_Char_Black", bevel=0.015),
         box((0.12, 0.03, 0.03), (0.12, 0, 0.135), "M_Char_Gunmetal", bevel=0.006),
         box((0.04, 0.025, 0.04), (0.07, 0, 0.16), "M_Char_Black", bevel=0.004),
         box((0.18, 0.004, 0.012), (0.12, 0.031, 0.06), "M_Glow_Yellow", bevel=0),
         box((0.18, 0.004, 0.012), (0.12, -0.031, 0.06), "M_Glow_Yellow", bevel=0),
         cyl(0.022, 0.09, (-0.09, 0.04, 0.06), "M_Glow_Yellow", rot=(0, 90, 0), verts=12),
         box((0.01, 0.03, 0.02), (0.6, 0, 0.085), "M_Glow_Yellow", bevel=0)]
    return [join(p, "SM_ArcCarbine")]


# ------------------------------------------------------------------ enemies
def _quad_legs(hip_r, hip_z, knee_out, knee_z, foot_out, mat, mat_joint, thick=0.04, blade=True):
    legs = []
    for k in range(4):
        a = math.radians(45 + 90 * k)
        c, s = math.cos(a), math.sin(a)
        hip = (hip_r * c, hip_r * s, hip_z)
        knee = (knee_out * c, knee_out * s, knee_z)
        foot = (foot_out * c, foot_out * s, 0.02)
        legs += [sphere(thick * 1.6, hip, mat_joint, seg=16), limb(hip, knee, thick, mat),
                 sphere(thick * 1.4, knee, mat_joint, seg=16),
                 limb(knee, foot, thick * (1.1 if blade else 0.8), mat, r2=thick * 0.3 if blade else None)]
    return legs


@register("sentry")
def build_sentry():
    # Ranged sentry: squat four-legged walker, armoured ball body with a single sensor and a rotary gun
    legs = _quad_legs(0.18, 0.62, 0.55, 0.75, 0.7, "M_Char_ArmorLight", "M_Char_Gunmetal")
    legs += [cyl(0.24, 0.16, (0, 0, 0.62), "M_Char_Gunmetal", verts=8)]
    base = join(legs, "SM_Sentry_Legs")
    z = 0.95  # torso parts are built around the yaw joint at (0,0,0.62) and exported relative to it
    t = [sphere(0.36, (0, 0, z), "M_Char_Rust", scale=(1, 1, 0.9)),
         box((0.5, 0.82, 0.34), (-0.05, 0, z + 0.05), "M_Char_ArmorLight", bevel=0.05),
         box((0.3, 0.2, 0.42), (0.05, 0.46, z), "M_Char_ArmorLight", bevel=0.04),
         box((0.3, 0.2, 0.42), (0.05, -0.46, z), "M_Char_ArmorLight", bevel=0.04),
         cyl(0.16, 0.08, (0.33, 0, z - 0.02), "M_Char_Gunmetal", rot=(0, 90, 0)),
         sphere(0.11, (0.36, 0, z - 0.02), "M_Glow_Amber", seg=24),
         box((0.18, 0.5, 0.06), (0.2, 0, z - 0.3), "M_Char_Gunmetal", bevel=0.02)]
    # rotary gun on the back plate
    gz = z + 0.36
    t += [box((0.3, 0.2, 0.16), (-0.05, 0, gz), "M_Char_Gunmetal", bevel=0.02)]
    for k in range(6):
        a = math.radians(60 * k)
        t.append(cyl(0.022, 0.7, (0.45, 0.05 * math.cos(a), gz + 0.05 * math.sin(a)), "M_Char_Black", rot=(0, 90, 0), verts=10))
    t += [cyl(0.085, 0.06, (0.2, 0, gz), "M_Char_Gunmetal", rot=(0, 90, 0)),
          cyl(0.085, 0.04, (0.62, 0, gz), "M_Char_Gunmetal", rot=(0, 90, 0)),
          limb((-0.2, 0.1, gz - 0.05), (-0.25, 0.35, z - 0.1), 0.03, "M_Char_Rubber")]
    torso = join(t, "SM_Sentry_Torso")
    torso.location.z = 0  # pivot stays at origin; Unreal mounts it at the joint height below
    for v in torso.data.vertices:
        v.co.z -= 0.62
    return [base, torso]


@register("scout")
def build_scout():
    # Scout: light, fast, low-slung tracker with a wide sensor bar and antenna
    legs = _quad_legs(0.12, 0.42, 0.36, 0.5, 0.48, "M_Char_Gunmetal", "M_Char_Black", thick=0.025)
    base = join(legs + [cyl(0.15, 0.1, (0, 0, 0.42), "M_Char_Black", verts=6)], "SM_Scout_Legs")
    z = 0.12
    t = [box((0.55, 0.3, 0.18), (0, 0, z), "M_Char_ArmorLight", bevel=0.06),
         box((0.12, 0.36, 0.06), (0.26, 0, z + 0.02), "M_Char_Black", bevel=0.02),
         box((0.04, 0.3, 0.025), (0.32, 0, z + 0.02), "M_Glow_Amber", bevel=0),
         limb((-0.15, 0.08, z + 0.08), (-0.25, 0.1, z + 0.55), 0.008, "M_Char_Gunmetal"),
         sphere(0.018, (-0.25, 0.1, z + 0.56), "M_Glow_Amber", seg=12),
         box((0.2, 0.12, 0.08), (-0.15, 0, z + 0.12), "M_Char_Gunmetal", bevel=0.02)]
    return [base, join(t, "SM_Scout_Torso")]


@register("striker")
def build_striker():
    # Striker: hover sled with two folding blade arms; no legs, a thruster skirt instead
    base = join([cyl(0.42, 0.18, (0, 0, 0.35), "M_Char_Gunmetal", verts=8, r2=0.3),
                 torus(0.36, 0.03, (0, 0, 0.27), "M_Glow_Amber", maj=32),
                 cyl(0.2, 0.05, (0, 0, 0.24), "M_Glow_Amber", verts=16)], "SM_Striker_Base")
    z = 0.45
    t = [box((0.5, 0.42, 0.55), (0, 0, z + 0.25), "M_Char_Olive", rot=(0, -12, 0), bevel=0.06),
         box((0.3, 0.3, 0.2), (0.12, 0, z + 0.62), "M_Char_Armor", rot=(0, 10, 0), bevel=0.05),
         box((0.06, 0.22, 0.04), (0.28, 0, z + 0.62), "M_Glow_Amber", bevel=0)]
    arm = [box((0.12, 0.12, 0.4), (0.05, 0.3, z + 0.3), "M_Char_Armor", bevel=0.03),
           box((0.7, 0.03, 0.12), (0.4, 0.33, z + 0.12), "M_Char_ArmorLight", rot=(0, 10, 0), bevel=0.01),
           box((0.6, 0.008, 0.02), (0.42, 0.348, z + 0.1), "M_Glow_Amber", rot=(0, 10, 0), bevel=0)]
    t += mirror_y(arm)
    return [base, join(t, "SM_Striker_Torso")]


@register("heavy")
def build_heavy():
    # Heavy: two thick piston legs, slab armour and a shoulder mortar
    legs = []
    for side in (1, -1):
        y = 0.42 * side
        legs += [box((0.4, 0.3, 0.12), (0.05, y, 0.06), "M_Char_Rubber", bevel=0.03),
                 cyl(0.14, 0.7, (0, y, 0.45), "M_Char_Gunmetal"),
                 box((0.32, 0.26, 0.5), (0.05, y, 0.6), "M_Char_Rust", bevel=0.04),
                 sphere(0.17, (0, y, 0.95), "M_Char_Black", seg=16)]
    base = join(legs + [box((0.5, 1.0, 0.25), (0, 0, 1.05), "M_Char_Gunmetal", bevel=0.04)], "SM_Heavy_Legs")
    z = 0.2  # relative to the hip joint at 1.05 m
    t = [box((0.9, 1.3, 0.85), (0, 0, z + 0.45), "M_Char_Rust", bevel=0.08),
         box((0.95, 1.1, 0.25), (0.03, 0, z + 0.95), "M_Char_ArmorLight", bevel=0.05),
         box((0.12, 0.6, 0.12), (0.47, 0, z + 0.7), "M_Char_Black", bevel=0.02),
         box((0.04, 0.5, 0.05), (0.53, 0, z + 0.7), "M_Glow_Amber", bevel=0),
         box((0.35, 0.3, 0.3), (-0.05, 0.55, z + 1.2), "M_Char_Gunmetal", bevel=0.03),
         cyl(0.11, 0.6, (0.25, 0.55, z + 1.2), "M_Char_Black", rot=(0, 90, 0)),
         cyl(0.07, 0.05, (0.56, 0.55, z + 1.2), "M_Glow_Amber", rot=(0, 90, 0))]
    for side in (1, -1):
        t += [box((0.3, 0.25, 0.7), (0.15, 0.78 * side, z + 0.35), "M_Char_Armor", bevel=0.05),
              box((0.4, 0.3, 0.3), (0.35, 0.78 * side, z + 0.0), "M_Char_Gunmetal", bevel=0.04)]
    return [base, join(t, "SM_Heavy_Torso")]


@register("specialist")
def build_specialist():
    # Specialist: tripod with a shield projector dish; the dome is a separate translucent mesh
    legs = []
    for k in range(3):
        a = math.radians(120 * k)
        c, s = math.cos(a), math.sin(a)
        legs += [limb((0.1 * c, 0.1 * s, 0.75), (0.5 * c, 0.5 * s, 0.02), 0.03, "M_Char_ArmorLight"),
                 box((0.12, 0.12, 0.04), (0.5 * c, 0.5 * s, 0.02), "M_Char_Rubber", bevel=0.01)]
    base = join(legs + [cyl(0.16, 0.2, (0, 0, 0.75), "M_Char_Gunmetal", verts=6)], "SM_Specialist_Legs")
    t = [cyl(0.08, 0.5, (0, 0, 0.3), "M_Char_Gunmetal"),
         sphere(0.22, (0, 0, 0.6), "M_Char_ArmorLight", scale=(1, 1, 0.7)),
         cyl(0.32, 0.06, (0, 0, 0.78), "M_Char_Gunmetal", r2=0.2, verts=32),
         torus(0.26, 0.02, (0, 0, 0.81), "M_Glow_Cyan", maj=32),
         sphere(0.07, (0, 0, 0.86), "M_Glow_Cyan", seg=16),
         box((0.08, 0.2, 0.04), (0.21, 0, 0.58), "M_Glow_Cyan", bevel=0)]
    torso = join(t, "SM_Specialist_Torso")
    bpy.ops.mesh.primitive_ico_sphere_add(radius=3.0, subdivisions=3, location=(0, 0, 0))
    dome = bpy.context.object
    dome.name = dome.data.name = "SM_ShieldDome"
    dome.data.materials.append(bpy.data.materials["M_Glow_Cyan"])
    return [base, torso, dome]


@register("bastion")
def build_bastion():
    # Level 6 mini-boss "Bastion": four-legged siege walker, armoured hull, twin cannons, two missile pods
    legs = []
    for sx in (1, -1):
        for sy in (1, -1):
            hip = (0.9 * sx, 0.95 * sy, 1.7)
            knee = (1.4 * sx, 1.6 * sy, 1.5)
            foot = (1.5 * sx, 1.7 * sy, 0.35)
            legs += [sphere(0.28, hip, "M_Char_Black", seg=16),
                     box((0.6, 0.45, 0.45), ((hip[0] + knee[0]) / 2, (hip[1] + knee[1]) / 2, 1.65), "M_Char_Olive",
                         rot=(0, 0, 45 * sx * sy), bevel=0.06),
                     sphere(0.24, knee, "M_Char_Gunmetal", seg=16),
                     box((0.45, 0.45, 1.1), (foot[0], foot[1], 0.95), "M_Char_Olive", bevel=0.06),
                     cyl(0.35, 0.4, (foot[0], foot[1], 0.35), "M_Char_Rubber", rot=(90, 0, 0), verts=20),
                     cyl(0.2, 0.42, (foot[0], foot[1], 0.35), "M_Char_Gunmetal", rot=(90, 0, 0), verts=8)]
    base = join(legs + [box((1.6, 1.6, 0.4), (0, 0, 1.8), "M_Char_Gunmetal", bevel=0.06)], "SM_Bastion_Legs")
    z = 0.3  # relative to the yaw ring at 1.8 m
    t = [box((2.4, 1.9, 0.9), (0, 0, z + 0.45), "M_Char_Olive", bevel=0.12),
         box((1.4, 1.2, 0.5), (0.25, 0, z + 1.05), "M_Char_Olive", bevel=0.1),
         box((0.7, 0.9, 0.32), (0.55, 0, z + 1.35), "M_Glow_Blue", rot=(0, 12, 0), bevel=0.06),
         box((0.3, 0.6, 0.18), (1.25, 0, z + 0.5), "M_Char_Black", bevel=0.03),
         box((0.04, 0.5, 0.08), (1.4, 0, z + 0.5), "M_Glow_Blue", bevel=0),
         cyl(0.07, 0.8, (-0.6, 0.5, z + 1.2), "M_Char_Rubber", rot=(0, 80, 20)),
         cyl(0.07, 0.8, (-0.6, -0.5, z + 1.2), "M_Char_Rubber", rot=(0, 80, -20))]
    for sy in (1, -1):
        t += [box((0.7, 0.45, 0.5), (1.1, 0.85 * sy, z + 0.2), "M_Char_Gunmetal", bevel=0.06),
              cyl(0.11, 1.4, (1.9, 0.85 * sy, z + 0.2), "M_Char_Black", rot=(0, 90, 0)),
              cyl(0.16, 0.3, (2.5, 0.85 * sy, z + 0.2), "M_Char_Gunmetal", rot=(0, 90, 0), verts=8),
              box((0.6, 0.55, 0.85), (-0.2, 1.0 * sy, z + 1.3), "M_Char_Olive", rot=(0, -15, 0), bevel=0.06)]
        for i in range(3):
            for j in range(2):
                t.append(cyl(0.06, 0.04, (0.1, 1.0 * sy + (j - 0.5) * 0.22, z + 1.15 + i * 0.22), "M_Glow_Amber",
                             rot=(0, 75, 0), verts=12))
    return [base, join(t, "SM_Bastion_Hull")]


# ------------------------------------------------------------------ humanoid parts (worn on the mannequin)
# Mannequin head bone faces +X... in Unreal; parts are built facing +X with the origin at the bone pivot.
@register("operative")
def build_operative():
    # Player "Operative": rounded shell helmet with a smoked visor and an offset light bar, chest cell,
    # utility belt and shoulder plates. Black suit, yellow-gold light lines.
    helm = [sphere(0.15, (0.03, 0, 0.1), "M_Char_Black", scale=(1.15, 0.95, 1.05)),
            sphere(0.135, (0.07, 0, 0.08), "M_Char_Gunmetal", scale=(0.9, 0.98, 0.75)),
            box((0.05, 0.03, 0.1), (-0.02, 0.11, 0.17), "M_Glow_Yellow", rot=(0, 20, 0), bevel=0.008),
            box((0.012, 0.028, 0.012), (0.0, 0.135, 0.18), "M_Glow_Yellow", bevel=0),
            box((0.012, 0.028, 0.012), (0.02, 0.135, 0.16), "M_Glow_Yellow", bevel=0),
            box((0.012, 0.028, 0.012), (0.04, 0.135, 0.14), "M_Glow_Yellow", bevel=0),
            cyl(0.05, 0.02, (0.0, -0.14, 0.08), "M_Char_Gunmetal", rot=(90, 0, 0)),
            box((0.1, 0.22, 0.05), (-0.02, 0, -0.02), "M_Char_Fabric", bevel=0.015)]
    chest = [cyl(0.045, 0.025, (0.11, 0, 0.0), "M_Char_Gunmetal", rot=(0, 90, 0)),
             cyl(0.03, 0.03, (0.12, 0, 0.0), "M_Glow_Yellow", rot=(0, 90, 0)),
             box((0.03, 0.3, 0.012), (0.1, 0, -0.12), "M_Glow_Yellow", bevel=0),
             box((0.03, 0.012, 0.22), (0.1, 0.08, 0.0), "M_Glow_Yellow", bevel=0),
             box((0.03, 0.012, 0.22), (0.1, -0.08, 0.0), "M_Glow_Yellow", bevel=0)]
    belt = [torus(0.17, 0.025, (0, 0, 0), "M_Char_Fabric", maj=32, mn=8),
            cyl(0.03, 0.04, (0.17, 0, 0), "M_Glow_Yellow", rot=(0, 90, 0))]
    for a in (40, 80, 140, -40, -80, -140):
        r = math.radians(a)
        belt.append(box((0.06, 0.05, 0.07), (0.18 * math.cos(r), 0.18 * math.sin(r), -0.01), "M_Char_Gunmetal",
                        rot=(0, 0, a), bevel=0.01))
    shoulder = [sphere(0.09, (0, 0, 0.03), "M_Char_Gunmetal", scale=(1.1, 1.3, 0.6)),
                box((0.12, 0.01, 0.012), (0.0, 0.11, 0.04), "M_Glow_Yellow", bevel=0)]
    return [join(helm, "SM_Operative_Helmet"), join(chest, "SM_Operative_Chest"),
            join(belt, "SM_Operative_Belt"), join(shoulder, "SM_Operative_Shoulder")]


@register("vesper")
def build_vesper():
    # Level 9 antagonist "Vesper": long ceramic faceplate (no face, a scatter of magenta sensors),
    # an exposed segmented neck column and a raised collar. Tall, narrow, tailored.
    head = [sphere(0.11, (0.02, 0, 0.16), "M_Char_Ceramic", scale=(0.8, 0.85, 1.7)),
            box((0.05, 0.19, 0.3), (-0.04, 0, 0.14), "M_Char_Black", bevel=0.02),
            box((0.06, 0.02, 0.36), (0.07, 0, 0.16), "M_Char_Gunmetal", bevel=0.008)]
    for (y, zz) in ((0.04, 0.27), (0.055, 0.22), (-0.035, 0.25), (-0.05, 0.19), (0.03, 0.15), (-0.02, 0.31)):
        head.append(sphere(0.011, (0.098, y, zz), "M_Glow_Magenta", seg=10))
    for i in range(7):
        head += [cyl(0.032, 0.022, (0, 0, -0.02 - i * 0.035), "M_Char_Gunmetal", verts=12),
                 box((0.012, 0.05, 0.008), (0.03, 0, -0.02 - i * 0.035), "M_Glow_Magenta", bevel=0)]
    collar = []
    for sy in (1, -1):
        collar += [box((0.22, 0.03, 0.26), (0.0, 0.13 * sy, 0.1), "M_Char_Black", rot=(0, 0, 12 * sy), bevel=0.01),
                   box((0.2, 0.008, 0.012), (0.0, 0.147 * sy, 0.2), "M_Glow_Magenta", rot=(0, 0, 12 * sy), bevel=0)]
    blade = [box((1.0, 0.012, 0.05), (0.55, 0, 0), "M_Char_Gunmetal", bevel=0.004),
             box((0.95, 0.004, 0.008), (0.56, 0, 0.02), "M_Glow_Magenta", bevel=0),
             cyl(0.02, 0.18, (-0.02, 0, 0), "M_Char_Black", rot=(0, 90, 0))]
    return [join(head, "SM_Vesper_Head"), join(collar, "SM_Vesper_Collar"), join(blade, "SM_Vesper_Blade")]


@register("axiom")
def build_axiom():
    # Level 10 antagonist "AXIOM": the network's chosen body. Faceless angular helm with a red slit,
    # heavy chest carapace, a halo of command blades (spins) and a segmented tail in place of legs.
    helm = [box((0.24, 0.2, 0.27), (0.03, 0, 0.12), "M_Char_Black", bevel=0.04),
            box((0.12, 0.21, 0.08), (0.12, 0, 0.13), "M_Char_Gunmetal", rot=(0, -20, 0), bevel=0.02),
            box((0.02, 0.17, 0.014), (0.165, 0, 0.14), "M_Glow_Red", bevel=0),
            box((0.2, 0.02, 0.12), (0.0, 0.11, 0.2), "M_Char_Black", rot=(25, 0, 0), bevel=0.01),
            box((0.2, 0.02, 0.12), (0.0, -0.11, 0.2), "M_Char_Black", rot=(-25, 0, 0), bevel=0.01)]
    chest = [box((0.32, 0.5, 0.42), (0.04, 0, 0.0), "M_Char_Black", bevel=0.06),
             box((0.03, 0.04, 0.3), (0.2, 0.0, 0.0), "M_Glow_Red", bevel=0),
             box((0.03, 0.34, 0.03), (0.2, 0, 0.12), "M_Glow_Red", rot=(0, 0, 0), bevel=0),
             box((0.03, 0.2, 0.03), (0.2, 0.1, -0.1), "M_Glow_Red", rot=(30, 0, 0), bevel=0),
             box((0.03, 0.2, 0.03), (0.2, -0.1, -0.1), "M_Glow_Red", rot=(-30, 0, 0), bevel=0)]
    for sy in (1, -1):
        chest.append(box((0.3, 0.2, 0.18), (0.0, 0.33 * sy, 0.16), "M_Char_Black", rot=(10 * sy, 0, 0), bevel=0.05))
    halo = [torus(0.55, 0.015, (0, 0, 0), "M_Glow_Red", maj=64)]
    for k in range(8):
        a = math.radians(45 * k)
        halo.append(box((0.04, 0.22, 0.02), (0.62 * math.cos(a), 0.62 * math.sin(a), 0), "M_Char_Black",
                        rot=(0, 0, 45 * k), bevel=0.005))
    tail = []
    for i in range(8):
        tail += [sphere(0.13 - i * 0.012, (0, 0, -0.18 * i), "M_Char_Black", seg=16),
                 torus(0.1 - i * 0.01, 0.008, (0, 0, -0.18 * i), "M_Glow_Red", maj=24, mn=6)]
    tail.append(cyl(0.03, 0.2, (0, 0, -1.5), "M_Glow_Red", r2=0.0))
    return [join(helm, "SM_Axiom_Helm"), join(chest, "SM_Axiom_Chest"), join(halo, "SM_Axiom_Halo"),
            join(tail, "SM_Axiom_Tail")]


# ------------------------------------------------------------------ pickups, projectiles, set pieces
@register("pickups")
def build_pickups():
    ammo = [cyl(0.07, 0.24, (0, 0, 0.12), "M_Char_Gunmetal", verts=8),
            cyl(0.075, 0.04, (0, 0, 0.12), "M_Glow_Yellow", verts=8),
            cyl(0.05, 0.03, (0, 0, 0.255), "M_Char_Black", verts=8)]
    health = [box((0.3, 0.22, 0.16), (0, 0, 0.08), "M_Char_ArmorLight", bevel=0.03),
              box((0.02, 0.06, 0.18), (0.15, 0, 0.09), "M_Glow_Cyan", bevel=0),
              box((0.02, 0.18, 0.06), (0.15, 0, 0.09), "M_Glow_Cyan", bevel=0)]
    beacon = [cyl(0.9, 0.12, (0, 0, 0.06), "M_Char_Gunmetal", verts=8),
              torus(0.8, 0.03, (0, 0, 0.13), "M_Glow_Cyan", maj=48),
              box((0.25, 0.25, 2.4), (0, 0, 1.25), "M_Char_Armor", bevel=0.04),
              box((0.27, 0.05, 2.0), (0, 0, 1.25), "M_Glow_Cyan", bevel=0),
              cyl(0.3, 0.2, (0, 0, 2.5), "M_Char_Gunmetal", verts=8)]
    bolt = [cyl(0.05, 0.5, (0, 0, 0), "M_Glow_Amber", rot=(0, 90, 0), verts=10)]
    missile = [cyl(0.08, 0.6, (0, 0, 0), "M_Char_Olive", rot=(0, 90, 0), verts=12),
               cyl(0.08, 0.16, (0.38, 0, 0), "M_Char_Gunmetal", rot=(0, 90, 0), r2=0.0, verts=12),
               cyl(0.06, 0.06, (-0.33, 0, 0), "M_Glow_Amber", rot=(0, 90, 0), verts=12)]
    spire = [box((1.2, 1.2, 9.0), (0, 0, 4.5), "M_Char_Black", bevel=0.1)]
    for i in range(10):
        spire.append(box((1.22, 0.06, 0.06), (0, 0.0, 0.6 + i * 0.85), "M_Glow_Red", bevel=0))
        spire.append(box((0.06, 1.22, 0.06), (0, 0.0, 0.9 + i * 0.85), "M_Glow_Red", bevel=0))
    barricade = [box((2.4, 0.4, 1.1), (0, 0, 0.55), "M_Char_ArmorLight", bevel=0.06),
                 box((2.42, 0.42, 0.1), (0, 0, 0.8), "M_Glow_Amber", bevel=0)]
    return [join(ammo, "SM_AmmoCell"), join(health, "SM_HealthPack"), join(beacon, "SM_ExtractionBeacon"),
            join(bolt, "SM_EnemyBolt"), join(missile, "SM_Missile"), join(spire, "SM_AxiomSpire"),
            join(barricade, "SM_Barricade")]


# ------------------------------------------------------------------ iteration 2 (heroes.py)
sys.path.insert(0, HERE)
import body_parts  # noqa: E402
import heroes  # noqa: E402

heroes.setup(join, box, cyl, sphere, torus, limb, mirror_y)
HUMANOIDS = {"operative": heroes.build_operative, "vesper": heroes.build_vesper, "axiom": heroes.build_axiom,
             "bot_heavy": heroes.build_heavy_bot, "bot_spec": heroes.build_specialist_bot}
for _g, _fn in HUMANOIDS.items():
    ASSETS[_g] = _fn
ASSETS["sentry"] = heroes.build_sentry2
ASSETS["bastion"] = heroes.build_bastion2
ASSETS["carbine"] = heroes.build_carbine2
ASSETS["gloves"] = heroes.build_gloves
ASSETS["cover"] = heroes.build_cover
import streetprops  # noqa: E402

streetprops.setup(join, box, cyl, sphere, torus, limb)
ASSETS["streetprops"] = streetprops.build_all
ASSETS.pop("heavy", None)      # the heavy and specialist are humanoid bots now (bot_heavy, bot_spec);
                               # the specialist group stays for SM_ShieldDome


# ------------------------------------------------------------------ export and preview
def export(o, info):
    os.makedirs(OUT, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    path = os.path.join(OUT, o.name + ".fbx")
    bpy.ops.export_scene.fbx(
        filepath=path, use_selection=True, object_types={"MESH"}, global_scale=1.0, apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_UNITS", axis_forward="X", axis_up="Z", bake_space_transform=False,
        use_mesh_modifiers=True, mesh_smooth_type="FACE", use_tspace=True, use_triangles=False,
        add_leaf_bones=False, bake_anim=False, path_mode="STRIP", embed_textures=False)
    dims = [round(d, 3) for d in o.dimensions]
    info[o.name] = {"fbx": f"Characters/{o.name}.fbx", "material_slots": [s.material.name for s in o.material_slots],
                    "bounds_m": dims, "triangles": sum(len(p.vertices) - 2 for p in o.data.polygons)}


def render(objs, name):
    os.makedirs(RENDERS, exist_ok=True)
    scn = bpy.context.scene
    try:
        scn.render.engine = "BLENDER_EEVEE"
    except TypeError:
        scn.render.engine = "BLENDER_EEVEE_NEXT"
    scn.render.resolution_x, scn.render.resolution_y = 640, 640
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.02, 0.022, 0.03, 1)
    scn.world = world
    lo = Vector((min(min((o.matrix_world @ Vector(c)).x for c in o.bound_box) for o in objs),
                 min(min((o.matrix_world @ Vector(c)).y for c in o.bound_box) for o in objs),
                 min(min((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in objs)))
    hi = Vector((max(max((o.matrix_world @ Vector(c)).x for c in o.bound_box) for o in objs),
                 max(max((o.matrix_world @ Vector(c)).y for c in o.bound_box) for o in objs),
                 max(max((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in objs)))
    centre, size = (lo + hi) / 2, max((hi - lo).length, 0.3)
    bpy.ops.object.camera_add(location=centre + Vector((1.1, -0.9, 0.55)).normalized() * size * 1.6)
    cam = bpy.context.object
    cam.data.lens = 50
    d = centre - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    scn.camera = cam
    bpy.ops.object.light_add(type="AREA", location=centre + Vector((-1, -2, 3)) * size)
    key = bpy.context.object
    key.data.energy = 400 * size * size
    key.rotation_euler = (centre - key.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.light_add(type="AREA", location=centre + Vector((2, 1.5, 1)) * size)
    rim = bpy.context.object
    rim.data.energy = 250 * size * size
    rim.rotation_euler = (centre - rim.location).to_track_quat("-Z", "Y").to_euler()
    scn.render.filepath = os.path.join(RENDERS, name + ".png")
    bpy.ops.render.render(write_still=True)
    for o in (cam, key, rim):
        bpy.data.objects.remove(o)


def _bake(o):
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def run_humanoid(g, info):
    body_parts.PARTS.clear()
    extra = ASSETS[g]() or []
    parts = list(body_parts.PARTS)
    for o in parts:
        _bake(o)
        body_parts.to_bone_space(o)
        export(o, info)
        info[o.name]["group"] = g
        info[o.name]["bone"] = o["bone"]
        info[o.name]["mount_z_m"] = 0.0
        body_parts.to_body_space(o)
    for o in extra:
        export(o, info)
        info[o.name]["group"] = g
        info[o.name]["bone"] = ""
        info[o.name]["mount_z_m"] = 0.0
        o.location = (0.6, 0.6, 1.0 if o.name.endswith("Tail") else 1.5)
    man = body_parts.import_mannequin("M_Char_Suit" if g in ("vesper", "bot_heavy") else "M_Char_Satin")
    keep = []
    if man:
        body, new = man
        for o in new:
            if o.type == "MESH" and not o.name.endswith("LOD0") and "LOD" in o.name:
                o.hide_render = True
            elif o.type == "MESH":
                keep.append(o)
    render_figure(g)
    print(f"[chars] {g}: {[o.name for o in parts + extra]}")


def render_figure(name):
    """Full-body 3/4 view of a humanoid on the mannequin, with the light lines visible."""
    scn = bpy.context.scene
    try:
        scn.render.engine = "BLENDER_EEVEE"
    except TypeError:
        scn.render.engine = "BLENDER_EEVEE_NEXT"
    scn.render.resolution_x, scn.render.resolution_y = 900, 1300
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.03, 0.04, 0.05, 1)
    scn.world = world
    try:
        scn.view_settings.view_transform = "AgX"
    except TypeError:
        pass
    for m in bpy.data.materials:
        if m.name.startswith("M_Glow") and m.use_nodes:
            b = m.node_tree.nodes.get("Principled BSDF")
            if b:
                b.inputs["Emission Strength"].default_value = MATS[m.name]["emit"] * 0.5
    bpy.ops.object.camera_add(location=(1.15, -2.75, 1.25))
    cam = bpy.context.object
    cam.data.lens = 50
    cam.rotation_euler = (Vector((0, 0, 0.95)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scn.camera = cam
    for loc, e in (((-2.0, -2.5, 3.0), 350), ((2.5, 1.5, 2.0), 250), ((0, 2.5, 1.5), 300)):
        bpy.ops.object.light_add(type="AREA", location=loc)
        L = bpy.context.object
        L.data.energy = e
        L.data.size = 2.0
        L.rotation_euler = (Vector((0, 0, 1.0)) - L.location).to_track_quat("-Z", "Y").to_euler()
    scn.render.filepath = os.path.join(RENDERS, name + ".png")
    bpy.ops.render.render(write_still=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    groups = argv or list(ASSETS)
    info_path = os.path.join(ROOT, "Exports", "characters.json")
    info = json.load(open(info_path)).get("assets", {}) if os.path.exists(info_path) else {}
    for g in groups:
        reset()
        if g in HUMANOIDS:
            run_humanoid(g, info)
            continue
        objs = ASSETS[g]()
        # preview with parts placed where Unreal mounts them
        offsets = {"SM_Sentry_Torso": 0.62, "SM_Scout_Torso": 0.42, "SM_Striker_Torso": 0.0,
                   "SM_Heavy_Torso": 1.05, "SM_Specialist_Torso": 0.75, "SM_Bastion_Hull": 1.8}
        for o in objs:
            export(o, info)
            info[o.name]["group"] = g
            info[o.name]["mount_z_m"] = offsets.get(o.name, 0.0)
        for o in objs:
            o.location.z += offsets.get(o.name, 0.0)
        if g == "streetprops":
            for i, o in enumerate(objs):
                o.location.x += (i % 6) * 12.0
                o.location.y += (i // 6) * 14.0
        if g == "cover":
            for i, o in enumerate(objs):
                o.location.x += (i % 4 - 1.5) * 2.6
                o.location.y += (i // 4) * 2.0
        if g == "gloves":
            pass
        if g in ("pickups",):
            for i, o in enumerate(objs):
                o.location.x += 0 if g != "pickups" else 0
                o.location.y += (i - len(objs) / 2) * (0.5 if g != "pickups" else 1.6)
        visible = [o for o in objs if o.name != "SM_ShieldDome"]
        for o in objs:
            if o.name == "SM_ShieldDome":
                o.hide_render = True
        render(visible, g)
        print(f"[chars] {g}: {[o.name for o in objs]}")
    with open(info_path, "w") as f:
        json.dump({"materials": MATS, "assets": info}, f, indent=1)


main()
