"""Shared pieces for the street kit: material table, Blender shader setup and the mesh builder.

Conventions (also in docs/PIPELINE.md):
    Units        metres, Blender Z up. Unreal gets centimetres through the FBX unit scale.
    Front        every asset's street side faces -Y. Wall modules have their front face on y = 0
                 and extend into the building along +Y.
    Origin       ground level. Props: centre of footprint. Wall modules: bottom centre of the front face.
    Names        SM_<Category>_<Name>, M_<Material> (MI_<Material> in Unreal), T_<Set>_<Map>,
                 UCX_<Mesh>_NN for convex collision, <Mesh>_Glass for the translucent part of a mesh.
    UV0 "UVMap"       tiling materials: box projection in object space at the material's coverage,
                      so texel density is the same on every asset. Unique parts keep their own UVs.
    UV1 "UVLightmap"  non-overlapping, for baked lighting if it is ever needed (Lumen does not use it).
"""
import math
import os

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
BLEND_ROOT = os.path.dirname(HERE)
TEX_DIR = os.path.join(BLEND_ROOT, "Textures")

# ------------------------------------------------------------------ material table
# set: texture set in Textures/<set>/; tile: metres per texture repeat (None = unique UVs)
# master: Unreal master material the instance is made from
# tint, rough_mul: instance parameters; wet: reads the world-space wetness mask
MATS = {
    "Concrete":               dict(set="Concrete", tile=2.4, master="M_Master_Surface"),
    "Asphalt":                dict(set="Asphalt", tile=4.0, master="M_Master_Surface", wet=True),
    "Paving":                 dict(set="Paving", tile=2.4, master="M_Master_Surface", wet=True),
    "Granite":                dict(set="Granite", tile=1.0, master="M_Master_Surface", wet=True),
    "PaintedSteel_Anthracite": dict(set="PaintedSteelAnthracite", tile=1.0, master="M_Master_Surface"),
    "PaintedSteel_Green":     dict(set="PaintedSteelGreen", tile=1.0, master="M_Master_Surface"),
    "PaintedSteel_White":     dict(set="PaintedSteelWhite", tile=1.0, master="M_Master_Surface"),
    "Aluminium_Brushed":      dict(set="BrushedMetal", tile=1.0, master="M_Master_Surface"),
    "Aluminium_DarkAnodised": dict(set="BrushedMetal", tile=1.0, master="M_Master_Surface",
                                   tint=(0.13, 0.13, 0.14), rough_mul=1.5),
    "Stainless":              dict(set="BrushedMetal", tile=1.0, master="M_Master_Surface",
                                   tint=(0.72, 0.72, 0.73), rough_mul=0.85),
    "Copper":                 dict(set="BrushedMetal", tile=1.0, master="M_Master_Surface",
                                   tint=(0.95, 0.62, 0.48), rough_mul=1.3),
    "Galvanised":             dict(set="Galvanised", tile=1.0, master="M_Master_Surface"),
    "Rubber":                 dict(set="Rubber", tile=0.5, master="M_Master_Surface"),
    "Plastic_Grey":           dict(set="Rubber", tile=0.5, master="M_Master_Surface",
                                   tint=(3.6, 3.6, 3.5), rough_mul=0.6),
    "Render_Warm":            dict(set="Render", tile=2.0, master="M_Master_Surface", tint=(0.86, 0.81, 0.72)),
    "Render_Teal":            dict(set="Render", tile=2.0, master="M_Master_Surface", tint=(0.56, 0.66, 0.64)),
    "Render_Grey":            dict(set="Render", tile=2.0, master="M_Master_Surface", tint=(0.62, 0.62, 0.62)),
    "Render_Interior":        dict(set="Render", tile=2.0, master="M_Master_Surface", tint=(0.52, 0.47, 0.40)),
    "Render_Dark":            dict(set="Render", tile=2.0, master="M_Master_Surface", tint=(0.18, 0.17, 0.16)),
    "MosaicTile":             dict(set="MosaicTile", tile=1.0, master="M_Master_Surface"),
    "CastIron":               dict(set="CastIron", tile=1.0, master="M_Master_Surface", wet=True),
    "RoadPaint":              dict(set="RoadPaint", tile=1.0, master="M_Master_Masked", wet=True),
    "Glass":                  dict(set=None, master="M_Master_Glass"),
    "Interior_Lit":           dict(set="Interior", tile=None, master="M_Master_Interior", emit=1.0),
    "Interior_Dark":          dict(set="Interior", tile=None, master="M_Master_Interior", emit=0.0),
    "LED_Warm":               dict(set=None, master="M_Master_Emissive", color=(1.0, 0.80, 0.58), emit=40.0),
    "LED_Panel":              dict(set=None, master="M_Master_Emissive", color=(1.0, 0.9, 0.78), emit=4.0),
    "LED_Cool":               dict(set=None, master="M_Master_Emissive", color=(0.85, 0.93, 1.0), emit=6.0),
    "SignFace_Green":         dict(set="Diffuser", tile=None, master="M_Master_Emissive", color=(0.05, 1.0, 0.32), emit=5.0),
    "SignLetter_Warm":        dict(set=None, master="M_Master_Emissive", color=(1.0, 0.86, 0.66), emit=6.0),
    "Screen_Cyan":            dict(set=None, master="M_Master_Emissive", color=(0.35, 0.85, 1.0), emit=3.0),
    "Screen_Black":           dict(set=None, master="M_Master_Surface", color=(0.01, 0.012, 0.015), rough=0.08),
    "Vinyl_White":            dict(set=None, master="M_Master_Surface", color=(0.62, 0.6, 0.55), rough=0.6),
    "Void":                   dict(set=None, master="M_Master_Surface", color=(0.004, 0.004, 0.004), rough=1.0),
    "Decal_Streaks":          dict(set="DecalStreaks", tile=None, master="M_Master_Decal"),
    "Decal_Ground":           dict(set="DecalGround", tile=None, master="M_Master_Decal", wet=True),
}


def tex_path(set_name, m):
    return os.path.join(TEX_DIR, set_name, f"T_{set_name}_{m}.png")


# ------------------------------------------------------------------ Blender shaders
_mat_cache = {}


def _img(path, non_color):
    im = bpy.data.images.load(path, check_existing=True)
    if non_color:
        im.colorspace_settings.name = "Non-Color"
    return im


def material(name):
    """Build (once) the Blender preview of a material. Unreal rebuilds it from the same maps."""
    if name in _mat_cache:
        return _mat_cache[name]
    spec = MATS[name]
    m = bpy.data.materials.new("M_" + name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes.get("Principled BSDF")
    out = nt.nodes.get("Material Output")
    L = nt.links.new
    ts = spec.get("set")
    tint = spec.get("tint")
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"

    def tex(map_name, non_color):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = _img(tex_path(ts, map_name), non_color)
        L(uv.outputs["UV"], t.inputs["Vector"])
        return t

    master = spec["master"]
    if master in ("M_Master_Surface", "M_Master_Masked", "M_Master_Decal") and ts:
        bc = tex("BC", False)
        base = bc.outputs["Color"]
        if tint:
            mul = nt.nodes.new("ShaderNodeMix")
            mul.data_type = "RGBA"
            mul.blend_type = "MULTIPLY"
            mul.inputs["Factor"].default_value = 1.0
            L(base, mul.inputs["A"])
            mul.inputs["B"].default_value = (*tint, 1)
            base = mul.outputs["Result"]
        rough_out = None
        metal_out = None
        if os.path.exists(tex_path(ts, "ORM")):
            orm = tex("ORM", True)
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            L(orm.outputs["Color"], sep.inputs["Color"])
            rough_out, metal_out = sep.outputs["Green"], sep.outputs["Blue"]
            # AO is not a Principled input; darken base colour slightly so the preview reads like Unreal
            ao_mix = nt.nodes.new("ShaderNodeMix")
            ao_mix.data_type = "RGBA"
            ao_mix.blend_type = "MULTIPLY"
            ao_mix.inputs["Factor"].default_value = 0.6
            L(base, ao_mix.inputs["A"])
            L(sep.outputs["Red"], ao_mix.inputs["B"])
            base = ao_mix.outputs["Result"]
            if spec.get("rough_mul"):
                rm = nt.nodes.new("ShaderNodeMath")
                rm.operation = "MULTIPLY"
                rm.use_clamp = True
                L(rough_out, rm.inputs[0])
                rm.inputs[1].default_value = spec["rough_mul"]
                rough_out = rm.outputs[0]
        normal_in = None
        if os.path.exists(tex_path(ts, "N")):
            n = tex("N", True)
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nm.uv_map = "UVMap"
            L(n.outputs["Color"], nm.inputs["Color"])
            normal_in = nm
        if spec.get("wet"):
            # world-space wetness mask (32 m tile): water darkens the surface, makes it glossy and flattens the normal
            geo = nt.nodes.new("ShaderNodeNewGeometry")
            sc = nt.nodes.new("ShaderNodeVectorMath")
            sc.operation = "SCALE"
            sc.inputs["Scale"].default_value = 1 / 32.0
            L(geo.outputs["Position"], sc.inputs[0])
            wt = nt.nodes.new("ShaderNodeTexImage")
            wt.image = _img(tex_path("MacroWetness", "M"), True)
            L(sc.outputs["Vector"], wt.inputs["Vector"])
            wet = wt.outputs["Color"]
            dark = nt.nodes.new("ShaderNodeMix")
            dark.data_type = "RGBA"
            dark.blend_type = "MULTIPLY"
            L(wet, dark.inputs["Factor"])
            L(base, dark.inputs["A"])
            dark.inputs["B"].default_value = (0.55, 0.55, 0.55, 1)
            base = dark.outputs["Result"]
            if rough_out is not None:
                rmix = nt.nodes.new("ShaderNodeMix")
                rmix.data_type = "FLOAT"
                L(wet, rmix.inputs["Factor"])
                L(rough_out, rmix.inputs["A"])
                rmix.inputs["B"].default_value = 0.04
                # whole street is damp from rain: drop roughness 25 % even outside puddles
                damp = nt.nodes.new("ShaderNodeMath")
                damp.operation = "MULTIPLY"
                L(rmix.outputs["Result"], damp.inputs[0])
                damp.inputs[1].default_value = 0.75
                rough_out = damp.outputs[0]
            if normal_in is not None:
                ns = nt.nodes.new("ShaderNodeMath")
                ns.operation = "SUBTRACT"
                ns.inputs[0].default_value = 1.0
                L(wet, ns.inputs[1])
                L(ns.outputs[0], normal_in.inputs["Strength"])
        L(base, p.inputs["Base Color"])
        if rough_out is not None:
            L(rough_out, p.inputs["Roughness"])
            L(metal_out, p.inputs["Metallic"])
        if normal_in is not None:
            L(normal_in.outputs["Normal"], p.inputs["Normal"])
        if master in ("M_Master_Masked", "M_Master_Decal"):
            L(bc.outputs["Alpha"], p.inputs["Alpha"])
            m.surface_render_method = "DITHERED" if master == "M_Master_Masked" else "BLENDED"
            if master == "M_Master_Decal":
                m.use_backface_culling = True
    elif master == "M_Master_Glass":
        # thin clear glass: mostly see-through, reflections come from the specular lobe
        p.inputs["Base Color"].default_value = (0.02, 0.025, 0.025, 1)
        p.inputs["Roughness"].default_value = 0.04
        p.inputs["IOR"].default_value = 1.52
        p.inputs["Alpha"].default_value = 0.14
        m.surface_render_method = "BLENDED"
        m.use_transparency_overlap = False
    elif master == "M_Master_Interior":
        bc = tex("BC", False)
        em = tex("E", False)
        L(bc.outputs["Color"], p.inputs["Base Color"])
        L(em.outputs["Color"], p.inputs["Emission Color"])
        p.inputs["Emission Strength"].default_value = spec["emit"] * 2.5
        p.inputs["Roughness"].default_value = 0.9
    elif master == "M_Master_Emissive":
        col = (*spec["color"], 1)
        p.inputs["Base Color"].default_value = (0.6, 0.6, 0.6, 1)
        p.inputs["Roughness"].default_value = 0.3
        p.inputs["Emission Strength"].default_value = spec["emit"]
        if ts:
            e = tex("E", False)
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            L(e.outputs["Color"], mix.inputs["A"])
            mix.inputs["B"].default_value = col
            L(mix.outputs["Result"], p.inputs["Emission Color"])
        else:
            p.inputs["Emission Color"].default_value = col
    else:  # untextured surface
        p.inputs["Base Color"].default_value = (*spec.get("color", (0.5, 0.5, 0.5)), 1)
        p.inputs["Roughness"].default_value = spec.get("rough", 0.5)
    _mat_cache[name] = m
    return m


def clear_cache():
    _mat_cache.clear()


# ------------------------------------------------------------------ mesh builder
def _mtx(loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    return Matrix.LocRotScale(Vector(loc), Euler(rot), Vector(scale))


class Asset:
    """Collects geometry for one kit asset. Glass goes to a second mesh so the main mesh can be Nanite."""

    def __init__(self, name, category, nanite=True):
        self.name = name
        self.category = category
        self.nanite = nanite
        self.parts = {"main": bmesh.new(), "glass": bmesh.new()}
        self.mats = {"main": [], "glass": []}
        for bm in self.parts.values():
            bm.faces.layers.int.new("uvlock")
            bm.loops.layers.uv.new("UVMap")
        self.collision = []          # (size, loc, rot)
        self.sockets = {}            # name -> (loc, rot), e.g. light emitters for the level builder
        self.size = None

    # -- internals
    def _target(self, mat):
        return "glass" if mat == "Glass" else "main"

    def _mi(self, key, mat):
        lst = self.mats[key]
        if mat not in lst:
            lst.append(mat)
        return lst.index(mat)

    def _finish_part(self, key, faces, mat, bevel, bevel_segments=2, bevel_angle=40, skip_edges=None):
        bm = self.parts[key]
        mi = self._mi(key, mat)
        for f in faces:
            f.material_index = mi
        if bevel > 0:
            edges = {e for f in faces for e in f.edges}
            edges = [e for e in edges if e.is_manifold and e.calc_face_angle(0) > math.radians(bevel_angle)]
            if skip_edges:
                edges = [e for e in edges if not skip_edges(e)]
            if edges:
                res = bmesh.ops.bevel(bm, geom=edges, offset=bevel, offset_type="OFFSET", segments=bevel_segments,
                                      profile=0.5, affect="EDGES", clamp_overlap=True)
                for f in res["faces"]:
                    f.material_index = mi

    # -- primitives
    def box(self, size, loc, mat, rot=(0, 0, 0), bevel=0.0, segments=2):
        key = self._target(mat)
        bm = self.parts[key]
        r = bmesh.ops.create_cube(bm, size=1.0, matrix=_mtx(loc, rot, size))
        faces = list({f for v in r["verts"] for f in v.link_faces})
        self._finish_part(key, faces, mat, bevel, segments)

    def cyl(self, r, h, loc, mat, segs=16, rot=(0, 0, 0), bevel=0.0, r2=None, caps=True):
        key = self._target(mat)
        bm = self.parts[key]
        res = bmesh.ops.create_cone(bm, cap_ends=caps, cap_tris=False, segments=segs, radius1=r,
                                    radius2=r if r2 is None else r2, depth=h, matrix=_mtx(loc, rot))
        faces = list({f for v in res["verts"] for f in v.link_faces})
        self._finish_part(key, faces, mat, bevel)

    def sphere(self, r, loc, mat, segs=16, scale=(1, 1, 1)):
        key = self._target(mat)
        bm = self.parts[key]
        res = bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=max(4, segs // 2), radius=r,
                                        matrix=_mtx(loc, (0, 0, 0), scale))
        faces = list({f for v in res["verts"] for f in v.link_faces})
        for f in faces:
            f.smooth = True
        self._finish_part(key, faces, mat, 0)

    def prism(self, profile, length, mat, loc=(0, 0, 0), rot=(0, 0, 0), bevel=0.0, axis="x"):
        """Extrude a closed 2D profile. axis 'x': profile is (y, z) pairs, extruded along X, centred.
        axis 'y': profile is (x, z) pairs, extruded along Y, centred."""
        key = self._target(mat)
        bm = self.parts[key]
        M = _mtx(loc, rot)
        if axis == "x":
            a = [bm.verts.new(M @ Vector((-length / 2, p[0], p[1]))) for p in profile]
            b = [bm.verts.new(M @ Vector((length / 2, p[0], p[1]))) for p in profile]
        else:
            a = [bm.verts.new(M @ Vector((p[0], -length / 2, p[1]))) for p in profile]
            b = [bm.verts.new(M @ Vector((p[0], length / 2, p[1]))) for p in profile]
        faces = [bm.faces.new(a[::-1]), bm.faces.new(b)]
        n = len(profile)
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new([a[i], a[j], b[j], b[i]]))
        bmesh.ops.recalc_face_normals(bm, faces=faces)
        self._finish_part(key, faces, mat, bevel)

    def quad(self, corners, uvs, mat, double=False):
        """One face with fixed UVs (decals, interiors, sign faces). corners: 4 points, counter-clockwise seen
        from the side the face shows to."""
        key = self._target(mat)
        bm = self.parts[key]
        uvl = bm.loops.layers.uv["UVMap"]
        lock = bm.faces.layers.int["uvlock"]
        vs = [bm.verts.new(Vector(c)) for c in corners]
        f = bm.faces.new(vs)
        for loop, uv in zip(f.loops, uvs):
            loop[uvl].uv = uv
        f[lock] = 1
        f.material_index = self._mi(key, mat)
        if double:
            vs2 = [bm.verts.new(Vector(c)) for c in corners[::-1]]
            f2 = bm.faces.new(vs2)
            for loop, uv in zip(f2.loops, uvs[::-1]):
                loop[uvl].uv = uv
            f2[lock] = 1
            f2.material_index = f.material_index

    def wall(self, width, height, thick, openings, mat, loc=(0, 0, 0), bevel=0.012):
        """Wall slab from x -width/2..width/2, z 0..height, y 0..thick, with rectangular openings
        (x0, x1, z0, z1). Only the reveal edges are bevelled so modules butt together without grooves."""
        key = self._target(mat)
        bm = self.parts[key]
        xs = sorted({-width / 2, width / 2, *[o[0] for o in openings], *[o[1] for o in openings]})
        zs = sorted({0.0, height, *[o[2] for o in openings], *[o[3] for o in openings]})
        ox, oy, oz = loc
        grid = {}

        def vert(i, j):
            if (i, j) not in grid:
                grid[(i, j)] = bm.verts.new((xs[i] + ox, oy, zs[j] + oz))
            return grid[(i, j)]

        front = []
        for i in range(len(xs) - 1):
            for j in range(len(zs) - 1):
                cx, cz = (xs[i] + xs[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
                if any(o[0] < cx < o[1] and o[2] < cz < o[3] for o in openings):
                    continue
                front.append(bm.faces.new([vert(i, j), vert(i + 1, j), vert(i + 1, j + 1), vert(i, j + 1)]))
        res = bmesh.ops.extrude_face_region(bm, geom=front, use_keep_orig=True)
        moved = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, vec=Vector((0, thick, 0)), verts=moved)
        faces = list({f for v in list(grid.values()) + moved for f in v.link_faces})
        bmesh.ops.recalc_face_normals(bm, faces=faces)
        bmesh.ops.remove_doubles(bm, verts=list(grid.values()) + moved, dist=1e-5)
        faces = [f for f in faces if f.is_valid]

        def on_perimeter(e):
            def outer(v):
                x, z = v.co.x - ox, v.co.z - oz
                return abs(abs(x) - width / 2) < 1e-4 or abs(z) < 1e-4 or abs(z - height) < 1e-4
            return outer(e.verts[0]) and outer(e.verts[1])

        self._finish_part(key, faces, mat, bevel, skip_edges=on_perimeter)

    def text(self, body, loc, size, mat, rot=(math.pi / 2, 0, 0), extrude=0.02, cap_mat=None, align="CENTER",
             spacing=1.0):
        """Extruded text. cap_mat goes on the faces that point toward the reader (-Y before rotation),
        mat on the returns, the way real channel letters are built."""
        cu = bpy.data.curves.new("txt", "FONT")
        cu.body = body
        cu.size = size
        cu.extrude = extrude
        cu.align_x = align
        cu.align_y = "CENTER"
        cu.space_character = spacing
        ob = bpy.data.objects.new("txt", cu)
        bpy.context.scene.collection.objects.link(ob)
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        bpy.data.objects.remove(ob)
        bpy.data.curves.remove(cu)
        key = self._target(mat)
        bm = self.parts[key]
        M = _mtx(loc, rot)
        mi = self._mi(key, mat)
        ci = self._mi(key, cap_mat) if cap_mat else mi
        fwd = (M.to_3x3() @ Vector((0, 0, 1))).normalized()   # font +Z (front cap) after rotation
        # copy vertex by vertex: bm.from_mesh() into a bmesh that already has geometry does not keep
        # the existing faces at the front of the face list, so material tagging by index goes wrong
        vmap = [bm.verts.new(M @ v.co) for v in me.vertices]
        for poly in me.polygons:
            try:
                f = bm.faces.new([vmap[i] for i in poly.vertices])
            except ValueError:
                continue
            f.normal_update()
            f.material_index = ci if f.normal.dot(fwd) > 0.9 else mi
        bpy.data.meshes.remove(me)

    def collide(self, size, loc, rot=(0, 0, 0)):
        self.collision.append((size, loc, rot))

    def socket(self, name, loc, rot=(0, 0, 0)):
        self.sockets[name] = (tuple(loc), tuple(rot))

    # -- output
    def finalize(self, collection):
        objs = {}
        for key in ("main", "glass"):
            bm = self.parts[key]
            if not bm.faces:
                bm.free()
                continue
            name = self.name if key == "main" else self.name + "_Glass"
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
            _box_uv(bm, [MATS[m].get("tile") for m in self.mats[key]])
            me = bpy.data.meshes.new(name)
            bm.to_mesh(me)
            bm.free()
            for layer in [l for l in me.uv_layers if l.name != "UVMap"]:
                me.uv_layers.remove(layer)
            if "uvlock" in me.attributes:
                me.attributes.remove(me.attributes["uvlock"])
            for m in self.mats[key]:
                me.materials.append(material(m))
            ob = bpy.data.objects.new(name, me)
            collection.objects.link(ob)
            _shade(ob)
            _lightmap_uv(ob)
            ob["kit_category"] = self.category
            ob["kit_nanite"] = bool(self.nanite and key == "main")
            objs[key] = ob
        main = objs.get("main")
        for i, (size, loc, rot) in enumerate(self.collision):
            cme = bpy.data.meshes.new(f"UCX_{self.name}_{i:02d}")
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0, matrix=_mtx(loc, rot, size))
            bm.to_mesh(cme)
            bm.free()
            co = bpy.data.objects.new(cme.name, cme)
            collection.objects.link(co)
            co.display_type = "WIRE"
            co.hide_render = True
            co["kit_owner"] = self.name
        if main:
            main["kit_sockets"] = {k: list(v[0]) + list(v[1]) for k, v in self.sockets.items()}
            if "glass" in objs:
                main["kit_companions"] = [objs["glass"].name]
            if self.size:
                main["kit_size"] = list(self.size)
        return objs


def _box_uv(bm, tiles):
    """Object-space box projection per face at its material's tile size, oriented so U runs to the right
    and V up when looking at the face from outside (keeps tangent-space normals the right way round)."""
    uvl = bm.loops.layers.uv["UVMap"]
    lock = bm.faces.layers.int["uvlock"]
    for f in bm.faces:
        if f[lock]:
            continue
        t = tiles[f.material_index] if f.material_index < len(tiles) else None
        if not t:
            t = 1.0
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for loop in f.loops:
            x, y, z = loop.vert.co
            if ax == 2:
                u, v = x, (y if n.z > 0 else -y)
            elif ax == 0:
                u, v = (y if n.x > 0 else -y), z
            else:
                u, v = (-x if n.y > 0 else x), z
            loop[uvl].uv = (u / t, v / t)


def _shade(ob):
    me = ob.data
    for f in me.polygons:
        f.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(35))
    # weighted normals make bevelled edges catch light like real chamfers; applied into the mesh so
    # linked duplicates and the FBX carry the same custom normals
    with bpy.context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
        mod = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        mod.keep_sharp = True
        mod.weight = 50
        bpy.ops.object.modifier_apply(modifier=mod.name)


def _lightmap_uv(ob):
    me = ob.data
    if "UVLightmap" not in me.uv_layers:
        me.uv_layers.new(name="UVLightmap")
    me.uv_layers.active = me.uv_layers["UVLightmap"]
    view_layer = bpy.context.view_layer
    for o in view_layer.objects:
        o.select_set(False)
    view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.02, area_weight=0.0, scale_to_bounds=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    me.uv_layers.active = me.uv_layers["UVMap"]
    me.uv_layers["UVMap"].active_render = True
    ob.select_set(False)
