"""Body-space modelling for parts worn on the Unreal mannequin (SKM_Manny_Simple).

Parts are modelled around the mannequin in "body space": Blender metres, Z up, the character facing -Y,
its left side on +X (the mannequin's reference pose as Unreal reports it, mirrored on Y the same way the
FBX export mirrors it). Before export each part is moved into the local space of the bone it is attached
to, so in Unreal it snaps onto that bone's socket and follows the animation.

Bone data comes from References/mannequin/manny_bones_cm.json, written in the editor with
SkeletalMeshComponent.get_socket_transform(bone, RTS_COMPONENT) on the reference pose.
"""
import json
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BONES_JSON = os.path.join(ROOT, "References", "mannequin", "manny_bones_cm.json")
MANNY_FBX = os.path.join(ROOT, "References", "mannequin", "SKM_Manny_Simple.fbx")
_BONES = None
C = Matrix(((1, 0, 0), (0, -1, 0), (0, 0, 1)))        # Unreal <-> Blender handedness flip


def bones():
    global _BONES
    if _BONES is None:
        _BONES = json.load(open(BONES_JSON))
    return _BONES


def bone_matrix(name):
    b = bones()[name]
    x, y, z, w = b["quat"]
    r_ue = Quaternion((w, x, y, z)).to_matrix()
    r_b = C @ r_ue @ C
    t = C @ Vector(b["loc"]) * 0.01
    m = r_b.to_4x4()
    m.translation = t
    return m


def P(name):
    """Bone head position in body space."""
    return bone_matrix(name).translation.copy()


def lerp(a, b, t):
    return a + (b - a) * t


# ------------------------------------------------------------------ geometry
def _obj_from_bm(bm, name, mat):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(bpy.data.materials[mat])
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def _frame(a, b, front):
    a, b = Vector(a), Vector(b)
    d = (b - a).normalized()
    f = Vector(front)
    u = (f - d * f.dot(d))
    if u.length < 1e-6:
        u = d.orthogonal()
    u.normalize()
    w = d.cross(u)
    return a, b, d, u, w


def plate(a, b, r1, r2, mat, front=(0, -1, 0), arc=360.0, turn=0.0, thick=0.008, ex=1.0, ey=1.0,
          rings=6, segs=None, bevel=0.003, bulge=0.0, name="plate"):
    """Curved plate (or closed tube when arc=360) around the axis a->b.

    front: body-space direction the middle of the arc faces; turn rotates the arc around the axis (deg).
    ex / ey: ellipse scale along front / side. bulge: extra radius in the middle of the length (0..1 of r).
    """
    a, b, d, u, w = _frame(a, b, front)
    if turn:
        q = Quaternion(d, math.radians(turn))
        u, w = q @ u, q @ w
    closed = arc >= 359.9
    segs = segs or max(6, int(arc / 12))
    bm = bmesh.new()
    grid = []
    for i in range(rings + 1):
        t = i / rings
        c = lerp(a, b, t)
        r = lerp(r1, r2, t) * (1.0 + bulge * math.sin(math.pi * t))
        row = []
        n = segs if closed else segs + 1
        for j in range(n):
            th = math.radians(-arc / 2 + arc * j / segs)
            p = c + (u * math.cos(th) * ex + w * math.sin(th) * ey) * r
            row.append(bm.verts.new(p))
        grid.append(row)
    for i in range(rings):
        n = len(grid[i])
        for j in range(n if closed else n - 1):
            j2 = (j + 1) % n
            bm.faces.new((grid[i][j], grid[i][j2], grid[i + 1][j2], grid[i + 1][j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = _obj_from_bm(bm, name, mat)
    if thick:
        s = o.modifiers.new("solid", "SOLIDIFY")
        s.thickness = thick
        s.offset = 1.0
        s.use_even_offset = True
    if bevel:
        bv = o.modifiers.new("bev", "BEVEL")
        bv.width = bevel
        bv.segments = 2
        bv.limit_method = "ANGLE"
    return o


def strip(a, b, r, mat, front=(0, -1, 0), width=0.012, turn=0.0, lift=0.004, ex=1.0, ey=1.0, r2=None):
    """Thin light line on a limb surface: a narrow plate standing just off the armour."""
    rr = r + lift
    rr2 = (r2 if r2 is not None else r) + lift
    arc = math.degrees(width / max(rr, 0.01))
    return plate(a, b, rr, rr2, mat, front=front, arc=arc, turn=turn, thick=0.004, ex=ex, ey=ey, rings=2,
                 segs=2, bevel=0, name="strip")


def orient(o, normal):
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(Vector(normal).normalized())
    return o


def disc(center, normal, r, depth, mat, verts=32, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=center, vertices=verts)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=depth, location=center, vertices=verts)
    o = orient(bpy.context.object, normal)
    o.data.materials.append(bpy.data.materials[mat])
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def ring(center, normal, R, r, mat, maj=40, mn=8):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, location=center, major_segments=maj,
                                     minor_segments=mn)
    o = orient(bpy.context.object, normal)
    o.data.materials.append(bpy.data.materials[mat])
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def blob(center, radii, mat, seg=32, rot=None):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=center, segments=seg, ring_count=seg // 2)
    o = bpy.context.object
    o.scale = radii
    if rot is not None:
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = rot
    bpy.ops.object.transform_apply(scale=True, rotation=True)
    o.data.materials.append(bpy.data.materials[mat])
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def slab(center, size, mat, normal=None, spin=0.0, bevel=0.006):
    """Box with its local Z along normal (default up), spun around that normal."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    o = bpy.context.object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.rotation_mode = "QUATERNION"
    q = Vector((0, 0, 1)).rotation_difference(Vector(normal or (0, 0, 1)).normalized())
    o.rotation_quaternion = q @ Quaternion((0, 0, 1), math.radians(spin))
    o.data.materials.append(bpy.data.materials[mat])
    if bevel:
        bv = o.modifiers.new("bev", "BEVEL")
        bv.width = bevel
        bv.segments = 2
        bv.limit_method = "ANGLE"
    return o


def bar(a, b, size_w, size_d, mat, up=(0, 0, 1), bevel=0.003):
    """Box from a to b (length axis), width along the side vector, depth along up."""
    a, b = Vector(a), Vector(b)
    d = (b - a)
    L = d.length
    d.normalize()
    upv = Vector(up)
    side = upv.cross(d)                      # right-handed basis: d x side = up
    if side.length < 1e-6:
        side = d.orthogonal()
    side.normalize()
    upv = d.cross(side).normalized()
    m = Matrix((d, side, upv)).transposed()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(a + b) / 2)
    o = bpy.context.object
    o.scale = (L, size_w, size_d)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = m.to_quaternion()
    o.data.materials.append(bpy.data.materials[mat])
    if bevel:
        bv = o.modifiers.new("bev", "BEVEL")
        bv.width = bevel
        bv.segments = 2
        bv.limit_method = "ANGLE"
    return o


# ------------------------------------------------------------------ parts
PARTS = []      # (object, bone) built in body space, for preview and export


def part(objs, name, bone, joinfn):
    o = joinfn(objs, name)
    o["bone"] = bone
    PARTS.append(o)
    return o


def to_bone_space(o):
    o.data.transform(bone_matrix(o["bone"]).inverted())
    o.data.update()


def to_body_space(o):
    o.data.transform(bone_matrix(o["bone"]))
    o.data.update()


def import_mannequin(mat="M_Char_Rubber"):
    """Reference body for previews (not exported)."""
    if not os.path.exists(MANNY_FBX):
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=MANNY_FBX)
    new = [o for o in bpy.data.objects if o not in before]
    body = None
    for o in new:
        if o.type == "MESH":
            body = o
            o.data.materials.clear()
            o.data.materials.append(bpy.data.materials[mat])
    return body, new
