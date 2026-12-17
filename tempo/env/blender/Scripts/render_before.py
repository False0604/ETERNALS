"""Renders the old three.js models (tempo/game3d/public/models/*.glb) on the same street with the same
cameras, sky and street-light rig as build_kit.py, for before/after comparison.

Run from tempo/env/blender:
    blender -b --factory-startup -P Scripts/render_before.py
Output: ../renders/before_<camera>.png
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_kit as bk  # noqa: E402

TEMPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
MODELS = os.path.join(TEMPO, "game3d", "public", "models")
GAME_TEX = os.path.join(TEMPO, "game3d", "public", "textures")


def load_glb(name, loc, rz):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(MODELS, name + ".glb"))
    new = [o for o in bpy.data.objects if o not in before]
    roots = [o for o in new if o.parent is None]
    for r in roots:
        # glTF import is Y-up converted to Z-up; fronts end up facing -Y as in the old build script
        r.location = loc
        r.rotation_euler = (0, 0, rz)


def textured_plane(size, loc, tex, tile, rough):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc)
    o = bpy.context.active_object
    o.scale = (size[0], size[1], 1)
    m = bpy.data.materials.new("old_" + tex)
    m.use_nodes = True
    nt = m.node_tree
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(os.path.join(GAME_TEX, tex + ".png"))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (size[0] / tile, size[1] / tile, 1)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], t.inputs["Vector"])
    p = nt.nodes["Principled BSDF"]
    nt.links.new(t.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = rough
    o.data.materials.append(m)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    meta = json.load(open(os.path.join(MODELS, "models.json")))
    bk.STREET = bk.coll("STREET")
    textured_plane((80, 12), (6, 0, 0), "asphalt", 6, 0.3)
    for ys in (1, -1):
        textured_plane((80, 3.9), (6, ys * 7.95, 0.15), "pavement", 4, 0.6)
    # same street frontage as the kit test: buildings from x = -24 to 24 on both sides
    order = ["noodle_shop", "convenience_store", "arcade", "clinic", "bar", "repair_shop", "shophouse"]
    for side, ys, rz in (("N", bk.FACADE_Y, 0.0), ("S", -bk.FACADE_Y, math.pi)):
        x = -24.0
        k = 0 if side == "N" else 3
        while x < 24:
            name = order[k % len(order)]
            w, d = meta[name]["w"] - 1, meta[name]["d"] - 3
            load_glb(name, (x + w / 2, ys + (d / 2 if side == "N" else -d / 2), 0), rz)
            x += w
            k += 1
    for k in range(7):                                       # end of street, as in the kit scene
        name = order[k % len(order)]
        load_glb(name, (39.9 + meta[name]["d"] / 2, 20 - k * 6.5, 0), -math.pi / 2)
    sodium = bk.kelvin(3000)
    for x, ys, rz in [(-16, 1, 0), (0, 1, 0), (16, 1, 0), (-8, -1, math.pi), (8, -1, math.pi)]:
        # old lamp arm points along +X; turn it to face the road
        load_glb("streetlamp", (x, ys * 6.75, 0.15), (-math.pi / 2 if ys > 0 else math.pi / 2))
        bk.add_light("SPOT", (x, ys * 5.55, 8.0), (0, 0, 0), 1800, sodium, size=0.25, spot=math.radians(130),
                     name="L_Street")
    # same sky, moon and haze as the kit scene
    sun = bk.add_light("SUN", (0, 0, 50), (math.radians(60), 0, math.radians(-30)), 0.04, bk.kelvin(9000), name="L_Moon")
    sun.data.angle = math.radians(8)
    world = bpy.data.worlds.new("NightOvercast")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes["Background"].inputs[0].default_value = (0.045, 0.055, 0.08, 1)
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Density"].default_value = 0.0018
    vol.inputs["Anisotropy"].default_value = 0.4
    vol.inputs["Color"].default_value = (0.8, 0.85, 0.95, 1)
    nt.links.new(vol.outputs["Volume"], nt.nodes["World Output"].inputs["Volume"])
    bpy.context.scene.world = world
    cams = bk.cameras()
    bk.render_settings(bpy.context.scene)
    bk.render_all(cams, "before")


main()
