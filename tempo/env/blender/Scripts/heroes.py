"""ETERNALS character upgrade (iteration 2), built from the concept sheets in References/characters/.

Our own models, built from code, following the user's concept pictures:
  01 operative   black armoured suit, motorbike-style helmet with a wrap visor and a yellow LED bar,
                 yellow light lines, a light ring on the chest, waist and right thigh
  02 sentry      round armoured pod with one big yellow eye, claw arms, four insect legs, rotary gun
  03 bastion     four-legged siege walker on wheel feet, glass canopy, X visor, twin cannons, two pods
  04 axiom       sleek black armour, red light seams, slit eyes, ear discs
  05 vesper      tall figure in a black suit, ornate gold mask with violet sensors, segmented neck
  06 heavy       faceted black suit robot with a red visor bar
  07 specialist  angular dark armour with red joint lights and exposed cables

Humanoids are parts on the Unreal mannequin, modelled in body space (body_parts.py) and exported in
the local space of their bone. Every other asset follows the conventions in build_characters.py.
"""
import math

import bmesh
import bpy
from mathutils import Quaternion, Vector

import body_parts as B
from body_parts import P, bar, blob, disc, lerp, plate, ring, slab, strip

J = None        # join function, set by build_characters
BOX = CYL = SPH = TOR = LIMB = MIRROR = None


def setup(join, box, cyl, sphere, torus, limb, mirror_y):
    global J, BOX, CYL, SPH, TOR, LIMB, MIRROR
    J, BOX, CYL, SPH, TOR, LIMB, MIRROR = join, box, cyl, sphere, torus, limb, mirror_y


def part(objs, name, bone):
    return B.part(objs, name, bone, J)


def side_sign(s):
    return 1.0 if s == "l" else -1.0


def V(*a):
    return Vector(a)


# ------------------------------------------------------------------ shared limb pieces
def limb_shell(s, mat, line_mat, r_up=(0.058, 0.05), r_fore=(0.05, 0.04), arc=360.0, line=True, prefix="X",
               ring_mat=None, ring_at_wrist=False):
    """Upper arm and forearm shells for side s ('l'/'r'), plus light lines down the outside."""
    k = side_sign(s)
    ua, la, ha = P("upperarm_" + s), P("lowerarm_" + s), P("hand_" + s)
    out = V(k, 0, 0)
    up = [plate(lerp(ua, la, 0.12), lerp(ua, la, 0.95), r_up[0], r_up[1], mat, front=out, arc=arc, ex=1.0,
                ey=0.95, thick=0.008)]
    fo = [plate(lerp(la, ha, 0.06), lerp(la, ha, 0.9), r_fore[0], r_fore[1], mat, front=out, arc=arc, thick=0.008)]
    if line:
        up.append(strip(lerp(ua, la, 0.15), lerp(ua, la, 0.92), r_up[0] + 0.008, line_mat, front=out, r2=r_up[1] + 0.008))
        fo.append(strip(lerp(la, ha, 0.1), lerp(la, ha, 0.85), r_fore[0] + 0.008, line_mat, front=out,
                        r2=r_fore[1] + 0.008))
    if ring_mat:
        t = 0.8 if ring_at_wrist else 0.12
        c = lerp(la, ha, t)
        d = (ha - la).normalized()
        fo.append(ring(c, d, r_fore[0] * (0.9 if ring_at_wrist else 1.05) + 0.01, 0.006, ring_mat, maj=32, mn=6))
    return part(up, f"SM_{prefix}_UpperArm_{s.upper()}", "upperarm_" + s), part(fo, f"SM_{prefix}_Forearm_{s.upper()}",
                                                                                 "lowerarm_" + s)


def leg_shell(s, mat, line_mat, prefix, r_th=(0.095, 0.07), r_calf=(0.068, 0.048), thigh_arc=360.0, calf_arc=360.0,
              knee_mat=None, line_front=False):
    k = side_sign(s)
    th, ca, ft = P("thigh_" + s), P("calf_" + s), P("foot_" + s)
    out = V(k * 0.7, -0.7, 0).normalized()
    t = [plate(lerp(th, ca, 0.08), lerp(th, ca, 0.92), r_th[0], r_th[1], mat, front=out, arc=thigh_arc, thick=0.008)]
    t.append(strip(lerp(th, ca, 0.1), lerp(th, ca, 0.95), r_th[0] + 0.008, line_mat, front=V(k, 0.1, 0),
                   r2=r_th[1] + 0.008))
    c = [plate(lerp(ca, ft, 0.12), lerp(ca, ft, 0.85), r_calf[0], r_calf[1], mat, front=V(0, -1, 0), arc=calf_arc,
               thick=0.008)]
    c.append(strip(lerp(ca, ft, 0.16), lerp(ca, ft, 0.8), r_calf[0] + 0.008, line_mat,
                   front=V(k * 0.35, -1, 0) if line_front else V(k, 0, 0), r2=r_calf[1] + 0.008))
    if knee_mat:
        c.append(blob(ca + V(0, -0.055, 0.01), (0.048, 0.026, 0.055), knee_mat, seg=20))
    return part(t, f"SM_{prefix}_Thigh_{s.upper()}", "thigh_" + s), part(c, f"SM_{prefix}_Shin_{s.upper()}", "calf_" + s)


def boot(s, mat, sole_mat, prefix, glossy_line=None):
    ft, bl = P("foot_" + s), P("ball_" + s)
    mid = lerp(ft, bl, 0.45)
    toe = bl + V(0, -0.06, 0.0)
    o = [blob(V(mid.x, mid.y - 0.005, 0.065), (0.046, 0.115, 0.055), mat, seg=24),
         blob(V(ft.x, ft.y + 0.01, 0.1), (0.047, 0.055, 0.075), mat, seg=20),
         slab(V(mid.x, mid.y - 0.01, 0.01), (0.085, 0.25, 0.02), sole_mat, bevel=0.006)]
    if glossy_line:
        o.append(bar(V(ft.x, ft.y - 0.05, 0.13), V(toe.x, toe.y + 0.04, 0.06), 0.01, 0.006, glossy_line))
    return part(o, f"SM_{prefix}_Boot_{s.upper()}", "foot_" + s)


def glove(s, mat, line_mat, prefix):
    h = P("hand_" + s)
    m = B.bone_matrix("hand_" + s)
    x = m.col[0].xyz.normalized()          # along the fingers
    z = m.col[2].xyz.normalized()
    k = side_sign(s)
    back = z * (-k)                        # back of the hand
    o = [slab(h + x * 0.05 + back * 0.022, (0.075, 0.07, 0.012), mat, normal=back, bevel=0.004)]
    if line_mat:
        o.append(slab(h + x * 0.05 + back * 0.03, (0.06, 0.008, 0.004), line_mat, normal=back, bevel=0))
    return part(o, f"SM_{prefix}_Glove_{s.upper()}", "hand_" + s)


# ------------------------------------------------------------------ 01 operative
def build_operative():
    Y, BL, SAT, GM, VIS, HEX = "M_Glow_Yellow", "M_Char_Black", "M_Char_Satin", "M_Char_Gunmetal", "M_Char_Visor", "M_Char_Hex"
    # helmet: rounded shell, wrap visor, chin guard, top ridge, LED bar on the right brow, ear discs
    hc = V(0, -0.02, 1.705)
    hm = [blob(hc, (0.118, 0.132, 0.13), BL, seg=40),
          plate(V(0, -0.02, 1.615), V(0, -0.02, 1.745), 0.128, 0.118, VIS, front=V(0, -1, 0), arc=150, ex=1.07,
                thick=0.012, rings=8, segs=20, bevel=0.004),
          plate(V(0, -0.01, 1.57), V(0, -0.01, 1.625), 0.1, 0.122, BL, front=V(0, -1, 0), arc=170, ex=1.05,
                thick=0.012, rings=3),
          bar(V(0, -0.125, 1.80), V(0, 0.11, 1.825), 0.028, 0.014, GM),
          slab(hc + V(-0.07, -0.035, 0.095), (0.06, 0.05, 0.012), GM, normal=V(-0.45, -0.25, 1), bevel=0.004)]
    for i in range(5):
        hm.append(slab(hc + V(-0.075 + 0.006 * i, -0.06 + 0.016 * i, 0.1 + 0.002 * i), (0.034, 0.008, 0.006), Y,
                       normal=V(-0.45, -0.25, 1), spin=-25, bevel=0))
    for k in (1, -1):
        hm += [disc(hc + V(0.12 * k, 0.01, -0.02), V(k, 0, 0), 0.034, 0.016, GM),
               disc(hc + V(0.128 * k, 0.01, -0.02), V(k, 0, 0), 0.016, 0.01, BL)]
    hm.append(slab(hc + V(0.05, -0.115, -0.04), (0.03, 0.012, 0.02), GM, normal=V(0.3, -1, 0), bevel=0.003))
    part(hm, "SM_Operative_Helmet", "head")
    part([plate(V(0, 0.0, 1.5), V(0, 0.01, 1.6), 0.066, 0.058, SAT, arc=360, thick=0.01, rings=4)] +
         [ring(V(0, 0.005, 1.51 + 0.022 * i), V(0, 0, 1), 0.067, 0.004, GM, maj=24, mn=4) for i in range(4)],
         "SM_Operative_Neck", "neck_01")
    # chest: fitted plates, centre zip, light ring, lines from the shoulders under the chest
    ch = [plate(V(0, -0.008, 1.27), V(0, 0.0, 1.5), 0.152, 0.16, SAT, front=V(0, -1, 0), arc=165, ex=0.86, ey=1.12,
                thick=0.012, rings=8, bulge=0.06),
          plate(V(0, 0.0, 1.27), V(0, 0.0, 1.5), 0.152, 0.16, SAT, front=V(0, 1, 0), arc=150, ex=0.8, ey=1.12,
                thick=0.01, rings=6),
          bar(V(0, -0.148, 1.49), V(0, -0.142, 1.27), 0.014, 0.008, GM),
          disc(V(0, -0.15, 1.40), V(0, -1, 0.1), 0.032, 0.016, GM),
          ring(V(0, -0.158, 1.40), V(0, -1, 0.1), 0.026, 0.006, Y, maj=32, mn=6),
          disc(V(0, -0.159, 1.40), V(0, -1, 0.1), 0.016, 0.006, "M_Glow_Amber")]
    ta, tb = V(0, -0.008, 1.27), V(0, 0.0, 1.5)
    for k in (1, -1):
        ch += [strip(V(0, -0.006, 1.31), V(0, 0.0, 1.49), 0.158, Y, front=V(0.85 * k, -0.55, 0), ex=0.86, ey=1.12,
                     r2=0.162, lift=0.012),
               plate(V(0, -0.005, 1.300), V(0, -0.005, 1.313), 0.17, 0.17, Y, front=V(0.45 * k, -0.9, 0), arc=40,
                     ex=0.86, ey=1.12, thick=0.004, rings=1, bevel=0),
               slab(V(0.07 * k, -0.152, 1.455), (0.05, 0.022, 0.012), GM, normal=V(0, -1, 0.15), bevel=0.003),
               slab(V(0.07 * k, -0.156, 1.425), (0.03, 0.014, 0.008), BL, normal=V(0, -1, 0.15), bevel=0.002)]
    part(ch, "SM_Operative_Chest", "spine_05")
    # midriff: honeycomb band, ribs, centre line; waist light ring
    ab = [plate(V(0, -0.02, 1.06), V(0, -0.02, 1.24), 0.135, 0.145, HEX, front=V(0, -1, 0), arc=175, ex=0.84,
                ey=1.06, thick=0.008, rings=5)]
    for i in range(3):
        z = 1.08 + 0.05 * i
        ab.append(plate(V(0, -0.02, z), V(0, -0.02, z + 0.014), 0.14 + 0.002 * i, 0.14 + 0.002 * i, SAT,
                        front=V(0, -1, 0), arc=120, ex=0.86, ey=1.05, thick=0.008, rings=1))
    ab.append(bar(V(0, -0.135, 1.24), V(0, -0.13, 1.03), 0.014, 0.008, GM))
    part(ab, "SM_Operative_Midriff", "spine_02")
    wa = [plate(V(0, -0.02, 0.93), V(0, -0.02, 1.01), 0.155, 0.15, SAT, arc=360, ex=0.8, ey=1.1, thick=0.012, rings=3),
          disc(V(0, -0.15, 0.985), V(0, -1, 0), 0.03, 0.016, GM),
          ring(V(0, -0.158, 0.985), V(0, -1, 0), 0.024, 0.006, Y, maj=32, mn=6),
          disc(V(0, -0.159, 0.985), V(0, -1, 0), 0.014, 0.006, "M_Glow_Amber")]
    for k in (1, -1):
        wa += [bar(V(0.16 * k, -0.07, 0.99), V(0.07 * k, -0.14, 0.93), 0.012, 0.006, Y),
               bar(V(0.07 * k, -0.14, 0.93), V(0.035 * k, -0.135, 0.86), 0.012, 0.006, Y)]
    part(wa, "SM_Operative_Waist", "pelvis")
    for s in ("l", "r"):
        k = side_sign(s)
        ua = P("upperarm_" + s)
        part([blob(ua + V(0.02 * k, 0.0, 0.035), (0.075, 0.08, 0.058), SAT, seg=24),
              bar(ua + V(0.045 * k, -0.06, 0.06), ua + V(0.085 * k, 0.04, 0.04), 0.01, 0.006, Y)],
             f"SM_Operative_Shoulder_{s.upper()}", "upperarm_" + s)
        limb_shell(s, SAT, Y, prefix="Operative", ring_mat=Y, ring_at_wrist=(s == "r"))
        leg_shell(s, SAT, Y, "Operative", r_th=(0.088, 0.066), r_calf=(0.064, 0.046), knee_mat=BL, line_front=True)
        boot(s, BL, "M_Char_Rubber", "Operative")
        glove(s, BL, Y, "Operative")
    # right thigh light ring, as on the concept
    th, ca = P("thigh_r"), P("calf_r")
    c = lerp(th, ca, 0.3) + V(-0.07, -0.055, 0)
    part([disc(c, V(-0.7, -1, 0), 0.034, 0.016, GM), ring(c + V(-0.004, -0.008, 0), V(-0.7, -1, 0), 0.026, 0.006, Y),
          disc(c + V(-0.005, -0.01, 0), V(-0.7, -1, 0), 0.014, 0.006, "M_Glow_Amber")], "SM_Operative_ThighRing_R", "thigh_r")


# ------------------------------------------------------------------ 05 vesper
def suit(prefix, jacket, shirt, tie, cuff=None, lapel=None, faceted=False):
    """Tailored suit shell: jacket (upper, lower, skirt), lapels, shirt, tie, sleeves, trousers, shoes."""
    lapel = lapel or jacket
    up = [plate(V(0, -0.005, 1.2), V(0, 0.0, 1.5), 0.158, 0.168, jacket, arc=360, ex=0.84, ey=1.15, thick=0.012,
                rings=8, segs=36, bulge=0.04)]
    # shirt and tie in the V of the lapels
    up += [plate(V(0, -0.005, 1.3), V(0, 0.0, 1.5), 0.162, 0.17, shirt, front=V(0, -1, 0), arc=40, ex=0.86,
                 ey=1.15, thick=0.004, rings=3),
           bar(V(0, -0.15, 1.49), V(0, -0.148, 1.3), 0.03, 0.01, tie),
           slab(V(0, -0.152, 1.485), (0.04, 0.02, 0.03), tie, normal=V(0, -1, 0), bevel=0.006)]
    for k in (1, -1):
        up += [bar(V(0.045 * k, -0.15, 1.5), V(0.075 * k, -0.155, 1.3), 0.05, 0.008, lapel, up=V(0, -1, 0)),
               bar(V(0.07 * k, -0.145, 1.5), V(0.13 * k, -0.1, 1.47), 0.04, 0.008, lapel, up=V(0, -1, 0.4)),
               slab(V(0.1 * k, -0.15, 1.38), (0.05, 0.012, 0.006), shirt if faceted else jacket, normal=V(0, -1, 0),
                    bevel=0.002),
               slab(V(0.19 * k, 0.0, 1.47), (0.08, 0.15, 0.03), jacket, normal=V(0.2 * k, 0, 1), bevel=0.01)]
    part(up, f"SM_{prefix}_Jacket", "spine_05")
    lo = [plate(V(0, -0.015, 0.95), V(0, -0.01, 1.22), 0.15, 0.158, jacket, arc=360, ex=0.84, ey=1.1, thick=0.012,
                rings=6, segs=36)]
    for i in range(3):
        lo.append(disc(V(0.0, -0.135, 1.17 - 0.07 * i), V(0, -1, 0), 0.009, 0.008, "M_Char_Black"))
    for k in (1, -1):
        lo.append(slab(V(0.09 * k, -0.125, 1.0), (0.07, 0.012, 0.008), jacket, normal=V(0.25 * k, -1, 0), bevel=0.002))
    part(lo, f"SM_{prefix}_JacketLower", "spine_02")
    part([plate(V(0, -0.01, 0.97), V(0, 0.0, 0.78), 0.165, 0.185, jacket, front=V(0, 1, 0), arc=290, ex=0.84, ey=1.1,
                thick=0.01, rings=4)], f"SM_{prefix}_JacketSkirt", "pelvis")
    for s in ("l", "r"):
        k = side_sign(s)
        ua, la, ha = P("upperarm_" + s), P("lowerarm_" + s), P("hand_" + s)
        part([plate(lerp(ua, la, 0.0), lerp(ua, la, 1.0), 0.062, 0.054, jacket, arc=360, thick=0.008, rings=4)],
             f"SM_{prefix}_Sleeve_{s.upper()}", "upperarm_" + s)
        fo = [plate(lerp(la, ha, -0.03), lerp(la, ha, 0.86), 0.054, 0.047, jacket, arc=360, thick=0.008, rings=4)]
        if cuff:
            fo.append(plate(lerp(la, ha, 0.84), lerp(la, ha, 0.92), 0.047, 0.045, cuff, arc=360, thick=0.006, rings=1))
        part(fo, f"SM_{prefix}_Cuff_{s.upper()}", "lowerarm_" + s)
        th, ca, ft = P("thigh_" + s), P("calf_" + s), P("foot_" + s)
        part([plate(lerp(th, ca, 0.0), lerp(th, ca, 1.0), 0.1, 0.072, jacket, arc=360, thick=0.008, rings=5),
              strip(lerp(th, ca, 0.05), lerp(th, ca, 0.98), 0.1, shirt if faceted else "M_Char_Black",
                    front=V(0, -1, 0), width=0.004, lift=0.008, r2=0.072)], f"SM_{prefix}_Trouser_{s.upper()}",
             "thigh_" + s)
        part([plate(lerp(ca, ft, 0.0), lerp(ca, ft, 0.92), 0.072, 0.058, jacket, arc=360, thick=0.008, rings=5)],
             f"SM_{prefix}_TrouserLow_{s.upper()}", "calf_" + s)
        boot(s, "M_Char_Visor", "M_Char_Black", prefix)


def build_vesper():
    GOLD, CHR, MAG, BL = "M_Char_Gold", "M_Char_Chrome", "M_Glow_Magenta", "M_Char_Black"
    hc = V(0, -0.03, 1.73)
    head = [blob(hc, (0.102, 0.122, 0.17), GOLD, seg=40),
            blob(hc + V(0, 0.03, -0.01), (0.105, 0.11, 0.16), BL, seg=32),
            bar(hc + V(0, -0.124, 0.15), hc + V(0, -0.116, -0.13), 0.012, 0.008, CHR)]
    for k in (1, -1):
        head += [plate(hc + V(0.0, 0.0, -0.14), hc + V(0.0, 0.0, 0.13), 0.112, 0.104, CHR, front=V(0.75 * k, -0.6, 0),
                       arc=26, thick=0.008, rings=4),
                 bar(hc + V(0.06 * k, -0.1, 0.1), hc + V(0.085 * k, -0.065, -0.08), 0.006, 0.006, BL),
                 bar(hc + V(0.025 * k, -0.12, 0.05), hc + V(0.078 * k, -0.09, 0.07), 0.005, 0.005, BL)]
    for (x, z) in ((0.028, 0.06), (0.045, 0.02), (-0.03, 0.045), (-0.047, 0.005), (0.018, -0.01), (-0.016, 0.085),
                   (0.034, 0.1), (-0.038, 0.115)):
        head.append(blob(hc + V(x * 1.2, -0.12 + abs(x) * 0.45, z), (0.01, 0.007, 0.01), MAG, seg=12))
    part(head, "SM_Vesper_Head", "head")
    neck = []
    for i in range(6):
        z = 1.50 + 0.026 * i
        neck += [disc(V(0, 0.0, z), V(0, 0, 1), 0.045 - 0.002 * i, 0.016, CHR, verts=20),
                 slab(V(0, -0.044, z), (0.03, 0.006, 0.006), MAG, normal=V(0, -1, 0), bevel=0)]
    for k in (1, -1):
        neck.append(bar(V(0.035 * k, 0.0, 1.49), V(0.03 * k, -0.02, 1.64), 0.01, 0.01, BL))
    part(neck, "SM_Vesper_Collar", "neck_01")
    suit("Vesper", "M_Char_Suit", "M_Char_Shirt", "M_Char_Black", cuff="M_Char_Shirt", lapel="M_Char_SuitSilk")
    hr = P("hand_r")
    m = B.bone_matrix("hand_r")
    x = m.col[0].xyz.normalized()
    blade = [bar(hr + x * 0.06, hr + x * 1.05, 0.05, 0.012, "M_Char_Chrome", up=m.col[1].xyz),
             bar(hr + x * 0.08, hr + x * 1.0, 0.008, 0.014, MAG, up=m.col[1].xyz),
             bar(hr - x * 0.03, hr + x * 0.07, 0.03, 0.03, BL, up=m.col[1].xyz)]
    part(blade, "SM_Vesper_Blade", "hand_r")


# ------------------------------------------------------------------ 04 axiom
def build_axiom():
    BL, RED, GL = "M_Char_Visor", "M_Glow_Red", "M_Char_Satin"
    hc = V(0, -0.02, 1.71)
    helm = [blob(hc, (0.1, 0.118, 0.132), BL, seg=40),
            plate(V(0, -0.02, 1.62), V(0, -0.02, 1.78), 0.112, 0.118, BL, front=V(0, -1, 0), arc=100, ex=1.02, thick=0.01,
                  rings=6),
            bar(V(0, -0.12, 1.82), V(0, 0.08, 1.84), 0.03, 0.02, BL)]
    for k in (1, -1):
        helm += [bar(hc + V(0.012 * k, -0.125, 0.025), hc + V(0.06 * k, -0.105, 0.045), 0.008, 0.014, RED),
                 disc(hc + V(0.1 * k, 0.01, 0.0), V(k, 0, 0), 0.032, 0.02, BL),
                 ring(hc + V(0.11 * k, 0.01, 0.0), V(k, 0, 0), 0.022, 0.004, RED, maj=24, mn=4),
                 disc(hc + V(0.112 * k, 0.01, 0.0), V(k, 0, 0), 0.008, 0.01, RED)]
    part(helm, "SM_Axiom_Helm", "head")
    neck = [plate(V(0, 0.01, 1.49), V(0, 0.0, 1.6), 0.07, 0.06, BL, arc=360, thick=0.008)]
    for a in range(6):
        ang = math.radians(60 * a)
        neck.append(bar(V(0.05 * math.cos(ang), 0.05 * math.sin(ang), 1.5), V(0.045 * math.cos(ang), 0.045 * math.sin(ang), 1.6),
                        0.012, 0.012, GL))
    part(neck, "SM_Axiom_Neck", "neck_01")
    ch = [plate(V(0, 0.0, 1.27), V(0, 0.005, 1.5), 0.16, 0.172, BL, arc=360, ex=0.86, ey=1.14, thick=0.014, rings=8,
                bulge=0.05)]
    for k in (1, -1):
        ch += [blob(V(0.075 * k, -0.125, 1.39), (0.085, 0.05, 0.08), BL, seg=28),
               bar(V(0.15 * k, -0.11, 1.33), V(0.03 * k, -0.175, 1.33), 0.008, 0.008, RED),
               bar(V(0.17 * k, -0.06, 1.49), V(0.07 * k, -0.15, 1.45), 0.008, 0.008, RED),
               slab(V(0.11 * k, -0.08, 1.5), (0.08, 0.06, 0.02), GL, normal=V(0.3 * k, -0.4, 1), bevel=0.006),
               bar(V(0.165 * k, -0.05, 1.32), V(0.15 * k, -0.07, 1.22), 0.008, 0.008, RED)]
    ch.append(bar(V(0, -0.17, 1.47), V(0, -0.168, 1.3), 0.02, 0.012, GL))
    part(ch, "SM_Axiom_Chest", "spine_05")
    ab = [plate(V(0, -0.015, 1.02), V(0, -0.01, 1.25), 0.14, 0.15, BL, arc=360, ex=0.84, ey=1.06, thick=0.01, rings=6)]
    for i in range(3):
        for k in (1, -1):
            ab.append(slab(V(0.035 * k, -0.125, 1.2 - 0.06 * i), (0.055, 0.02, 0.05), GL, normal=V(0.15 * k, -1, 0),
                           bevel=0.008))
    for k in (1, -1):
        ab.append(bar(V(0.13 * k, -0.08, 1.22), V(0.06 * k, -0.13, 1.03), 0.008, 0.008, RED))
    part(ab, "SM_Axiom_Abdomen", "spine_02")
    part([plate(V(0, -0.02, 0.88), V(0, -0.02, 1.0), 0.165, 0.158, BL, arc=360, ex=0.82, ey=1.1, thick=0.012, rings=3)] +
         [bar(V(0.14 * k, -0.1, 0.98), V(0.04 * k, -0.15, 0.86), 0.008, 0.008, RED) for k in (1, -1)],
         "SM_Axiom_Pelvis", "pelvis")
    for s in ("l", "r"):
        k = side_sign(s)
        ua = P("upperarm_" + s)
        part([blob(ua + V(0.025 * k, 0.0, 0.04), (0.095, 0.1, 0.075), BL, seg=28),
              bar(ua + V(0.06 * k, -0.08, 0.04), ua + V(0.105 * k, 0.05, 0.03), 0.008, 0.008, RED),
              disc(ua + V(0.11 * k, 0.0, 0.0), V(k, 0, 0.2), 0.012, 0.01, RED)],
             f"SM_Axiom_Pauldron_{s.upper()}", "upperarm_" + s)
        limb_shell(s, BL, RED, r_up=(0.062, 0.054), r_fore=(0.056, 0.044), prefix="Axiom")
        leg_shell(s, BL, RED, "Axiom", r_th=(0.1, 0.075), r_calf=(0.072, 0.05), knee_mat=GL)
        boot(s, BL, "M_Char_Black", "Axiom", glossy_line=RED)
        glove(s, BL, RED, "Axiom")
    # a thin command halo behind the shoulders, spun from the Blueprint
    # modelled flat (normal +Z) around the origin: the Blueprint tilts it upright behind the back and
    # spins it about its local Z
    halo = [ring(V(0, 0, 0), V(0, 0, 1), 0.24, 0.007, RED, maj=64, mn=6)]
    for i in range(8):
        a = math.radians(45 * i)
        halo.append(slab(V(0.27 * math.cos(a), 0.27 * math.sin(a), 0), (0.05, 0.016, 0.012), BL, spin=math.degrees(a),
                         bevel=0.003))
    h = J(halo, "SM_Axiom_Halo")
    h["bone"] = ""
    # the hover thruster under the pelvis
    tail = [disc(V(0, 0, 0), V(0, 0, 1), 0.08, 0.05, BL), ring(V(0, 0, -0.03), V(0, 0, 1), 0.07, 0.008, RED),
            disc(V(0, 0, -0.05), V(0, 0, 1), 0.05, 0.02, RED)]
    t = J(tail, "SM_Axiom_Tail")
    t["bone"] = ""
    return [h, t]


# ------------------------------------------------------------------ 06 heavy, 07 specialist (humanoid bots)
def build_heavy_bot():
    RED = "M_Glow_Red"
    hc = V(0, -0.02, 1.71)
    head = [blob(hc, (0.104, 0.122, 0.13), "M_Char_Patch", seg=24),
            plate(V(0, -0.02, 1.68), V(0, -0.02, 1.76), 0.118, 0.11, "M_Char_Visor", front=V(0, -1, 0), arc=70,
                  thick=0.012, rings=2),
            bar(hc + V(0.04, -0.122, 0.04), hc + V(-0.04, -0.122, 0.04), 0.014, 0.008, RED),
            disc(hc + V(-0.105, 0.0, 0.01), V(-1, 0, 0), 0.035, 0.018, "M_Char_Gunmetal"),
            disc(hc + V(0.105, 0.0, 0.01), V(1, 0, 0), 0.035, 0.018, "M_Char_Gunmetal")]
    part(head, "SM_BotHeavy_Head", "head")
    neck = [ring(V(0, 0.005, 1.5 + 0.018 * i), V(0, 0, 1), 0.06 - 0.002 * i, 0.012, "M_Char_Gunmetal", maj=20, mn=6)
            for i in range(6)]
    part(neck, "SM_BotHeavy_Neck", "neck_01")
    suit("BotHeavy", "M_Char_Patch", "M_Char_Gunmetal", "M_Char_Black", faceted=True)
    hr = P("hand_r")
    part([blob(hr + V(-0.02, -0.02, 0.0), (0.06, 0.06, 0.05), "M_Char_Gunmetal", seg=16),
          slab(hr + V(-0.01, -0.05, -0.02), (0.03, 0.05, 0.012), "M_Glow_Amber", normal=V(0, -1, 0), bevel=0)],
         "SM_BotHeavy_Cannon", "hand_r")


def build_specialist_bot():
    RED, AR, DK = "M_Glow_Red", "M_Char_Slate", "M_Char_Visor"
    hc = V(0, -0.02, 1.72)
    head = [blob(hc, (0.104, 0.12, 0.135), DK, seg=28),
            slab(hc + V(-0.025, -0.1, 0.02), (0.05, 0.02, 0.05), AR, normal=V(-0.2, -1, 0), bevel=0.006),
            disc(hc + V(-0.04, -0.112, 0.02), V(-0.2, -1, 0), 0.016, 0.01, RED),
            bar(hc + V(0.02, -0.11, 0.02), hc + V(0.05, -0.1, 0.03), 0.01, 0.006, RED)]
    part(head, "SM_BotSpec_Head", "head")
    part([bar(V(0.03 * math.cos(a), 0.03 * math.sin(a) - 0.01, 1.5), V(0.02 * math.cos(a), 0.02 * math.sin(a) - 0.02, 1.62),
              0.008, 0.008, "M_Char_Black") for a in [math.radians(40 * i) for i in range(9)]], "SM_BotSpec_Neck", "neck_01")
    ch = [plate(V(0, 0.0, 1.27), V(0, 0.005, 1.5), 0.158, 0.168, AR, arc=360, ex=0.86, ey=1.14, thick=0.014, rings=4,
                segs=10)]
    for k in (1, -1):
        ch += [slab(V(0.1 * k, -0.12, 1.43), (0.12, 0.06, 0.04), AR, normal=V(0.3 * k, -1, 0.3), spin=15 * k, bevel=0.002),
               slab(V(0.22 * k, 0.0, 1.47), (0.14, 0.2, 0.06), AR, normal=V(0.5 * k, 0, 1), spin=10, bevel=0.002),
               disc(V(0.1 * k, -0.155, 1.36), V(0, -1, 0), 0.012, 0.01, RED)]
    part(ch, "SM_BotSpec_Chest", "spine_05")
    ab = [bar(V(0.04 * math.cos(a), -0.02 + 0.04 * math.sin(a), 1.05), V(0.05 * math.cos(a), -0.02 + 0.05 * math.sin(a), 1.25),
              0.014, 0.014, "M_Char_Black") for a in [math.radians(30 * i) for i in range(12)]]
    for k in (1, -1):
        ab += [slab(V(0.06 * k, -0.11, 1.15), (0.06, 0.03, 0.12), AR, normal=V(0.3 * k, -1, 0), bevel=0.002),
               slab(V(0.08 * k, -0.125, 1.1), (0.004, 0.006, 0.03), RED, normal=V(0.3 * k, -1, 0), bevel=0)]
    part(ab, "SM_BotSpec_Abdomen", "spine_02")
    part([plate(V(0, -0.02, 0.86), V(0, -0.02, 1.0), 0.17, 0.16, AR, arc=360, ex=0.82, ey=1.1, thick=0.012, rings=2,
                segs=8)], "SM_BotSpec_Pelvis", "pelvis")
    for s in ("l", "r"):
        k = side_sign(s)
        ua, la, th, ca = P("upperarm_" + s), P("lowerarm_" + s), P("thigh_" + s), P("calf_" + s)
        part([slab(ua + V(0.03 * k, 0, 0.04), (0.13, 0.15, 0.08), AR, normal=V(0.4 * k, 0, 1), spin=8, bevel=0.002),
              disc(la + V(0.04 * k, 0, 0), V(k, 0, 0), 0.016, 0.01, RED)], f"SM_BotSpec_Shoulder_{s.upper()}", "upperarm_" + s)
        limb_shell(s, AR, RED, r_up=(0.06, 0.052), r_fore=(0.056, 0.044), prefix="BotSpec", line=False)
        leg_shell(s, AR, RED, "BotSpec", r_th=(0.1, 0.07), r_calf=(0.07, 0.05))
        part([disc(ca + V(0, -0.07, 0), V(0, -1, 0), 0.016, 0.012, RED)], f"SM_BotSpec_Knee_{s.upper()}", "calf_" + s)
        boot(s, "M_Char_Black", "M_Char_Black", "BotSpec")


# ------------------------------------------------------------------ 02 sentry (static parts, torso yaws)
def build_sentry2():
    RU, AR, GM, BL = "M_Char_Rust", "M_Char_ArmorLight", "M_Char_Gunmetal", "M_Char_Black"
    legs = []
    for k in range(4):
        a = math.radians(35 + 110 * (k % 2) + 180 * (k // 2))
        c, s = math.cos(a), math.sin(a)
        hip, knee, foot = (0.16 * c, 0.16 * s, 0.62), (0.45 * c, 0.45 * s, 0.7), (0.62 * c, 0.62 * s, 0.0)
        legs += [SPH(0.06, hip, GM, seg=16), LIMB(hip, knee, 0.045, AR), SPH(0.055, knee, GM, seg=16),
                 LIMB(knee, foot, 0.05, AR, r2=0.008),
                 BOX((0.12, 0.06, 0.06), ((knee[0] + foot[0]) / 2 + 0.0, (knee[1] + foot[1]) / 2, 0.42), RU,
                     rot=(0, 0, math.degrees(a)), bevel=0.01)]
    legs.append(CYL(0.2, 0.12, (0, 0, 0.62), GM, verts=10))
    base = J(legs, "SM_Sentry_Legs")
    z = 1.0
    t = [SPH(0.34, (0, 0, z), RU, scale=(1, 1, 0.95)),
         BOX((0.18, 0.5, 0.5), (0.2, 0, z), AR, bevel=0.05),
         CYL(0.17, 0.1, (0.33, 0, z + 0.02), GM, rot=(0, 90, 0)),
         CYL(0.125, 0.06, (0.39, 0, z + 0.02), BL, rot=(0, 90, 0)),
         SPH(0.1, (0.39, 0, z + 0.02), "M_Glow_Yellow", seg=24),
         TOR(0.135, 0.012, (0.4, 0, z + 0.02), "M_Glow_Amber", rot=(0, 90, 0)),
         BOX((0.24, 0.3, 0.08), (0.12, 0, z - 0.3), GM, bevel=0.02),
         BOX((0.3, 0.5, 0.4), (-0.25, 0, z + 0.05), GM, bevel=0.04)]
    for sy in (1, -1):
        t += [BOX((0.36, 0.2, 0.34), (0.0, 0.38 * sy, z + 0.12), AR, rot=(8 * sy, 0, 0), bevel=0.05),
              LIMB((0.05, 0.42 * sy, z - 0.05), (0.2, 0.36 * sy, z - 0.38), 0.045, GM),
              LIMB((0.2, 0.36 * sy, z - 0.38), (0.32, 0.25 * sy, z - 0.5), 0.04, AR),
              SPH(0.05, (0.2, 0.36 * sy, z - 0.38), BL, seg=12)]
        for f in range(3):
            fa = math.radians(-30 + 30 * f)
            t.append(LIMB((0.32, 0.25 * sy, z - 0.5), (0.4, (0.25 + 0.05 * math.sin(fa)) * sy, z - 0.6 - 0.03 * f),
                          0.014, BL, r2=0.004))
        for i in range(4):
            t.append(SPH(0.012, (0.11 - 0.07 * i, 0.47 * sy, z + 0.22), GM, seg=8))
    gz = z + 0.42
    t += [BOX((0.3, 0.2, 0.18), (-0.1, -0.22, gz), GM, bevel=0.02),
          CYL(0.09, 0.08, (0.12, -0.22, gz), GM, rot=(0, 90, 0)),
          CYL(0.09, 0.05, (0.68, -0.22, gz), GM, rot=(0, 90, 0))]
    for k in range(6):
        a = math.radians(60 * k)
        t.append(CYL(0.022, 0.62, (0.42, -0.22 + 0.05 * math.cos(a), gz + 0.05 * math.sin(a)), BL, rot=(0, 90, 0), verts=10))
    t.append(LIMB((-0.2, -0.1, gz - 0.05), (-0.2, 0.15, z + 0.2), 0.03, "M_Char_Rubber"))
    torso = J(t, "SM_Sentry_Torso")
    for v in torso.data.vertices:
        v.co.z -= 0.62
    return [base, torso]


# ------------------------------------------------------------------ 03 bastion
def build_bastion2():
    OL, GM, BL, RU = "M_Char_Olive", "M_Char_Gunmetal", "M_Char_Black", "M_Char_Rubber"
    legs = []
    for sx in (1, -1):
        for sy in (1, -1):
            hip = (0.95 * sx, 1.0 * sy, 1.75)
            knee = (1.45 * sx, 1.55 * sy, 1.35)
            foot = (1.55 * sx, 1.65 * sy, 0.42)
            legs += [SPH(0.3, hip, BL, seg=20),
                     BOX((0.75, 0.55, 0.55), ((hip[0] + knee[0]) / 2, (hip[1] + knee[1]) / 2, 1.6), OL,
                         rot=(0, 0, 45 * sx * sy), bevel=0.08),
                     SPH(0.27, knee, GM, seg=20),
                     BOX((0.6, 0.55, 0.95), (foot[0], foot[1], 0.95), OL, bevel=0.07),
                     BOX((0.5, 0.62, 0.25), (foot[0], foot[1], 1.3), GM, bevel=0.04),
                     CYL(0.06, 0.6, (foot[0] - 0.1 * sx, foot[1], 1.1), RU, rot=(0, 10, 0))]
            for w in (-1, 1):                             # wheel feet with tread blocks
                wx = foot[0] + 0.28 * w
                legs += [CYL(0.33, 0.34, (wx, foot[1], 0.33), RU, rot=(90, 0, 0), verts=24),
                         CYL(0.2, 0.36, (wx, foot[1], 0.33), GM, rot=(90, 0, 0), verts=10),
                         CYL(0.08, 0.38, (wx, foot[1], 0.33), BL, rot=(90, 0, 0), verts=8)]
                for tb in range(10):
                    a = math.radians(36 * tb)
                    legs.append(BOX((0.08, 0.36, 0.05), (wx + 0.34 * math.cos(a), foot[1], 0.33 + 0.34 * math.sin(a)), BL,
                                    rot=(0, -math.degrees(a), 0), bevel=0.01))
    base = J(legs + [BOX((1.7, 1.7, 0.45), (0, 0, 1.8), GM, bevel=0.08)], "SM_Bastion_Legs")
    z = 0.3
    t = [BOX((2.4, 1.9, 0.95), (0, 0, z + 0.45), OL, bevel=0.14),
         BOX((1.5, 1.3, 0.5), (0.15, 0, z + 1.05), OL, bevel=0.12),
         BOX((0.9, 1.0, 0.36), (0.35, 0, z + 1.38), "M_Glow_Blue", rot=(0, 12, 0), bevel=0.08),
         BOX((0.95, 1.06, 0.06), (0.35, 0, z + 1.58), GM, rot=(0, 12, 0), bevel=0.02),
         BOX((0.5, 0.75, 0.42), (1.2, 0, z + 0.55), GM, bevel=0.06),
         BOX((0.04, 0.32, 0.05), (1.46, 0, z + 0.55), "M_Glow_Blue", rot=(45, 0, 0), bevel=0),
         BOX((0.04, 0.32, 0.05), (1.46, 0, z + 0.55), "M_Glow_Blue", rot=(-45, 0, 0), bevel=0),
         BOX((0.06, 0.5, 0.3), (1.44, 0, z + 0.55), BL, bevel=0.02),
         CYL(0.07, 0.9, (-0.7, 0.45, z + 1.15), RU, rot=(0, 80, 20)),
         CYL(0.07, 0.9, (-0.7, -0.45, z + 1.15), RU, rot=(0, 80, -20))]
    for sy in (1, -1):
        t += [BOX((0.7, 0.5, 0.5), (1.05, 0.85 * sy, z + 0.2), GM, bevel=0.06),
              CYL(0.12, 1.4, (1.85, 0.85 * sy, z + 0.2), BL, rot=(0, 90, 0)),
              CYL(0.17, 0.35, (2.5, 0.85 * sy, z + 0.2), GM, rot=(0, 90, 0), verts=8),
              CYL(0.1, 0.05, (2.69, 0.85 * sy, z + 0.2), BL, rot=(0, 90, 0), verts=8),
              BOX((0.8, 0.55, 1.0), (-0.25, 1.02 * sy, z + 1.35), OL, rot=(0, -20, 0), bevel=0.08),
              BOX((0.08, 0.5, 0.75), (0.12, 1.02 * sy, z + 1.5), BL, rot=(0, -20, 0), bevel=0.02)]
        for i in range(4):
            for j in range(3):
                t.append(CYL(0.045, 0.03, (0.17, 1.02 * sy + (j - 1) * 0.15, z + 1.25 + i * 0.16), "M_Glow_Amber",
                             rot=(0, 70, 0), verts=10))
    return [base, J(t, "SM_Bastion_Hull")]


# ------------------------------------------------------------------ carbine (split for reload) and first-person gloves
def build_carbine2():
    BL, GM, Y, RU = "M_Char_Black", "M_Char_Gunmetal", "M_Glow_Yellow", "M_Char_Rubber"
    body = [BOX((0.36, 0.064, 0.115), (0.04, 0, 0.065), BL, bevel=0.012),
            BOX((0.26, 0.07, 0.055), (0.29, 0, 0.09), GM, bevel=0.012),
            BOX((0.2, 0.074, 0.02), (0.3, 0, 0.055), BL, bevel=0.006),
            CYL(0.017, 0.26, (0.5, 0, 0.088), GM, rot=(0, 90, 0)),
            CYL(0.028, 0.08, (0.62, 0, 0.088), BL, rot=(0, 90, 0), verts=8),
            CYL(0.03, 0.012, (0.665, 0, 0.088), GM, rot=(0, 90, 0), verts=8),
            BOX((0.05, 0.036, 0.13), (0.0, 0, -0.05), RU, rot=(0, -15, 0), bevel=0.012),
            BOX((0.11, 0.012, 0.04), (0.04, 0, -0.005), GM, bevel=0.004),
            BOX((0.16, 0.055, 0.095), (-0.21, 0, 0.06), BL, bevel=0.018),
            BOX((0.04, 0.06, 0.12), (-0.3, 0, 0.05), RU, bevel=0.012),
            BOX((0.22, 0.026, 0.018), (0.14, 0, 0.133), GM, bevel=0.004),
            BOX((0.05, 0.04, 0.05), (0.13, 0, 0.165), BL, bevel=0.006),
            BOX((0.004, 0.034, 0.04), (0.105, 0, 0.17), "M_Char_Visor", bevel=0),
            BOX((0.004, 0.004, 0.012), (0.106, 0, 0.17), Y, bevel=0),
            BOX((0.2, 0.004, 0.012), (0.12, 0.033, 0.065), Y, bevel=0),
            BOX((0.2, 0.004, 0.012), (0.12, -0.033, 0.065), Y, bevel=0),
            BOX((0.012, 0.03, 0.02), (0.66, 0, 0.088), Y, bevel=0)]
    for i in range(4):
        body.append(BOX((0.03, 0.074, 0.01), (0.22 + 0.045 * i, 0, 0.118), BL, bevel=0.003))
    mag = [BOX((0.075, 0.05, 0.13), (-0.11, 0, -0.03), GM, rot=(0, 12, 0), bevel=0.01),
           BOX((0.077, 0.052, 0.02), (-0.124, 0, -0.1), BL, rot=(0, 12, 0), bevel=0.006),
           BOX((0.06, 0.054, 0.01), (-0.11, 0, -0.03), Y, rot=(0, 12, 0), bevel=0)]
    bolt = [BOX((0.04, 0.018, 0.016), (-0.02, -0.042, 0.1), GM, bevel=0.004),
            CYL(0.008, 0.02, (-0.005, -0.054, 0.1), BL, rot=(90, 0, 0), verts=8)]
    return [J(body, "SM_ArcCarbine"), J(mag, "SM_ArcCarbine_Mag"), J(bolt, "SM_ArcCarbine_Bolt")]


def _finger(base, direction, curl_axis, lengths, r, mat, curl_deg):
    pts = [Vector(base)]
    d = Vector(direction).normalized()
    out = []
    for i, L in enumerate(lengths):
        d = Quaternion(Vector(curl_axis), math.radians(curl_deg)) @ d
        nxt = pts[-1] + d * L
        out += [LIMB(tuple(pts[-1]), tuple(nxt), r * (1 - 0.12 * i), mat), SPH(r * (1 - 0.12 * i), tuple(nxt), mat, seg=10)]
        pts.append(nxt)
    return out


def build_gloves():
    BL, Y, SAT = "M_Char_Black", "M_Glow_Yellow", "M_Char_Satin"
    # right hand on the grip (gun space: grip at origin, +X muzzle, +Y left, Z up); forearm back toward the camera
    r = [BOX((0.07, 0.03, 0.09), (-0.03, -0.03, -0.03), BL, rot=(0, -15, 0), bevel=0.012),
         LIMB((-0.05, -0.04, -0.06), (-0.2, -0.1, -0.34), 0.042, SAT, r2=0.048),
         TOR(0.046, 0.006, (-0.15, -0.08, -0.25), Y, rot=(0, 30, 10)),
         BOX((0.012, 0.006, 0.16), (-0.12, -0.115, -0.2), Y, rot=(0, -25, 8), bevel=0)]
    for i in range(4):
        r += _finger((0.0, -0.025, -0.0 - 0.028 * i), (1, 0, 0), (0, 0, 1), (0.03, 0.025, 0.02), 0.011, BL, 55)
    r += _finger((-0.02, 0.0, 0.03), (0.6, 0.3, 0.2), (0, 0, 1), (0.03, 0.025), 0.012, BL, 30)
    # left hand under the handguard
    l = [BOX((0.09, 0.03, 0.06), (0.29, 0.03, 0.03), BL, rot=(0, 0, 10), bevel=0.012),
         LIMB((0.26, 0.05, 0.0), (0.12, 0.2, -0.32), 0.04, SAT, r2=0.048),
         TOR(0.045, 0.006, (0.17, 0.15, -0.2), Y, rot=(0, 25, -30)),
         BOX((0.012, 0.006, 0.14), (0.2, 0.15, -0.14), Y, rot=(0, -20, -30), bevel=0)]
    for i in range(4):
        l += _finger((0.27 + 0.022 * i, 0.04, 0.03), (0, -1, 0.2), (1, 0, 0), (0.03, 0.025, 0.02), 0.01, BL, -40)
    return [J(r, "SM_FP_Glove_R"), J(l, "SM_FP_Glove_L")]


# ------------------------------------------------------------------ destructible cover, 3 kinds x 4 stages
def _chunks(o, cutters):
    for c in cutters:
        c.data.materials.append(o.material_slots[0].material)   # cut faces take the main material
        md = o.modifiers.new("cut", "BOOLEAN")
        md.operation = "DIFFERENCE"
        md.object = c
        md.solver = "EXACT"
        c.hide_render = True
    bpy.context.view_layer.objects.active = o
    for md in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=md.name)
    for c in cutters:
        bpy.data.objects.remove(c)
    for i in reversed(range(len(o.material_slots))):           # drop any slot the boolean left empty
        if o.material_slots[i].material is None:
            o.active_material_index = i
            bpy.ops.object.material_slot_remove()
    return o


def _cutter(loc, size, rot):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=[math.radians(a) for a in rot])
    c = bpy.context.object
    c.scale = size
    return c


def _rubble(rng, w, d, mat, n=14, h=0.3):
    out = []
    for i in range(n):
        s = rng.uniform(0.12, 0.3)
        out.append(BOX((s, s * rng.uniform(0.6, 1.2), s * rng.uniform(0.5, 0.9)),
                       (rng.uniform(-w / 2, w / 2), rng.uniform(-d / 2, d / 2), s * 0.35),
                       mat, rot=(rng.uniform(-25, 25), rng.uniform(-25, 25), rng.uniform(0, 90)), bevel=0.02))
    return out


def build_cover():
    import random
    out = []
    kinds = {
        # name: (width, depth, height, main material, accent)
        "Barrier": (2.0, 0.6, 1.15, "M_Char_Concrete", "M_Glow_Amber"),
        "Crates": (1.8, 0.9, 1.2, "M_Char_Wood", "M_Char_Gunmetal"),
        "Cabinet": (1.6, 0.7, 1.25, "M_Char_Steel", "M_Glow_Cyan"),
    }
    for name, (w, d, h, mat, acc) in kinds.items():
        rng = random.Random(hash(name) & 0xffff)
        for stage in range(4):
            if name == "Barrier":
                parts = [BOX((w, d, h * 0.45), (0, 0, h * 0.225), mat, bevel=0.03),
                         BOX((w, d * 0.45, h * 0.6), (0, 0, h * 0.7), mat, bevel=0.03),
                         BOX((w * 0.98, 0.02, 0.08), (0, -d * 0.24, h * 0.8), acc, bevel=0),
                         BOX((w * 0.98, 0.02, 0.08), (0, d * 0.24, h * 0.8), acc, bevel=0)]
            elif name == "Crates":
                parts = [BOX((0.9, 0.85, 0.6), (-0.45, 0, 0.3), mat, bevel=0.02),
                         BOX((0.88, 0.85, 0.6), (0.45, 0, 0.3), mat, rot=(0, 0, 3), bevel=0.02),
                         BOX((0.95, 0.8, 0.6), (-0.2, 0.02, 0.9), mat, rot=(0, 0, -6), bevel=0.02)]
                for cx in (-0.45, 0.45):
                    parts += [BOX((0.92, 0.87, 0.05), (cx, 0, 0.1), acc, bevel=0.005),
                              BOX((0.92, 0.87, 0.05), (cx, 0, 0.5), acc, bevel=0.005)]
            else:
                parts = [BOX((w, d, h * 0.92), (0, 0, h * 0.46), mat, bevel=0.03),
                         BOX((w * 1.02, d * 1.04, 0.06), (0, 0, h * 0.95), "M_Char_Gunmetal", bevel=0.01),
                         BOX((w * 0.3, 0.02, 0.06), (-w * 0.25, -d / 2 - 0.01, h * 0.8), acc, bevel=0),
                         BOX((w * 0.4, 0.02, h * 0.5), (w * 0.15, -d / 2 - 0.005, h * 0.4), "M_Char_Gunmetal", bevel=0.01)]
            if stage == 3:
                o = J(_rubble(rng, w, d, mat), f"SM_Cover_{name}_S3")
            else:
                o = J(parts, f"SM_Cover_{name}_S{stage}")
                cut = []
                if stage >= 1:                                # chipped corners and edges
                    for i in range(5):
                        cut.append(_cutter((rng.choice((-1, 1)) * rng.uniform(w * 0.2, w * 0.55), rng.uniform(-d, d) * 0.6,
                                            rng.uniform(h * 0.5, h * 1.05)), (0.35, 0.3, 0.3),
                                           (rng.uniform(0, 60), rng.uniform(0, 60), rng.uniform(0, 90))))
                if stage == 2:                                # cracked through, the top half broken away
                    for i in range(4):
                        cut.append(_cutter((rng.uniform(-w / 2, w / 2), 0, h * rng.uniform(0.75, 1.0)), (0.7, d * 2.5, 0.5),
                                           (0, rng.uniform(-25, 25), rng.uniform(-10, 10))))
                    for i in range(3):
                        cut.append(_cutter((rng.uniform(-w / 3, w / 3), 0, rng.uniform(0.3, 0.6)), (0.12, d * 3, 0.1),
                                           (rng.uniform(-30, 30), 0, rng.uniform(-10, 10))))
                if cut:
                    _chunks(o, cut)
            out.append(o)
    return out


ASSETS = {}
