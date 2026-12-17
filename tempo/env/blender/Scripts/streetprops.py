"""Street props for the four new streets (iteration 2). Our own designs, built from code.

Night Market (levels 3-4), Junction and overpass (5-6), Back alleys (7-8), Tower plaza (9-10).
Same conventions as build_characters.py: metres, Z up, X forward, origin at the base centre.
"""
import math

BOX = CYL = SPH = TOR = LIMB = J = None


def setup(join, box, cyl, sphere, torus, limb):
    global BOX, CYL, SPH, TOR, LIMB, J
    J, BOX, CYL, SPH, TOR, LIMB = join, box, cyl, sphere, torus, limb


# ------------------------------------------------------------------ night market
def market():
    out = []
    GM, WD, RU = "M_Char_Gunmetal", "M_Char_Wood", "M_Char_Rubber"
    # stall: counter, back shelf, four posts, a canopy frame; awnings are separate so colours can vary
    st = [BOX((2.4, 0.9, 0.95), (0, 0.35, 0.475), WD, bevel=0.02),
          BOX((2.5, 0.95, 0.05), (0, 0.35, 0.97), GM, bevel=0.01),
          BOX((2.4, 0.4, 1.6), (0, -0.55, 0.8), WD, bevel=0.02),
          BOX((2.3, 0.35, 0.03), (0, -0.5, 1.2), GM, bevel=0.005)]
    for x in (-1.2, 1.2):
        for y in (-0.75, 0.8):
            st.append(CYL(0.03, 2.4, (x, y, 1.2), GM, verts=8))
    for k in range(6):                       # goods on the counter
        st.append(BOX((0.25, 0.25, 0.18), (-0.95 + 0.38 * k, 0.4, 1.08), "M_Char_FabricYellow" if k % 2 else "M_Char_FabricTeal",
                      rot=(0, 0, 10 * k), bevel=0.02))
    st.append(BOX((2.2, 0.02, 0.06), (0, 0.82, 1.7), "M_Glow_Warm", bevel=0))
    out.append(J(st, "SM_Market_Stall"))
    for name, mat in (("Red", "M_Char_FabricRed"), ("Teal", "M_Char_FabricTeal"), ("Yellow", "M_Char_FabricYellow")):
        aw = [BOX((2.7, 1.9, 0.03), (0, 0.05, 2.42), mat, rot=(-12, 0, 0), bevel=0.005)]
        for k in range(9):
            aw.append(BOX((0.3, 0.02, 0.22), (-1.2 + 0.3 * k, 1.0, 2.15), mat, bevel=0.004))
        out.append(J(aw, f"SM_Market_Awning_{name}"))
    # lantern string, 10 m span along X, sagging; lanterns glow
    ls = []
    pts = [(-5 + i, 0, -0.6 * (1 - ((i - 5) / 5) ** 2)) for i in range(11)]
    for a, b in zip(pts, pts[1:]):
        ls.append(LIMB(a, b, 0.006, "M_Char_Black"))
    for i, p in enumerate(pts[1:-1]):
        mat = "M_Glow_Red" if i % 4 == 1 else "M_Glow_Warm"
        ls += [CYL(0.12, 0.26, (p[0], 0, p[2] - 0.2), mat, verts=12),
               CYL(0.08, 0.04, (p[0], 0, p[2] - 0.05), "M_Char_Black", verts=12)]
    out.append(J(ls, "SM_Market_LanternString"))
    cs = [BOX((0.6, 0.45, 0.4), (-0.4, 0, 0.2), WD, bevel=0.015), BOX((0.6, 0.45, 0.4), (0.25, 0.05, 0.2), WD, rot=(0, 0, 8), bevel=0.015),
          BOX((0.55, 0.45, 0.4), (-0.1, 0.0, 0.6), WD, rot=(0, 0, -6), bevel=0.015),
          BOX((0.5, 0.4, 0.3), (0.7, -0.1, 0.15), "M_Char_FabricRed", bevel=0.02)]
    out.append(J(cs, "SM_Market_CrateStack"))
    sign = [BOX((0.08, 1.2, 2.6), (0, 0, 1.3), "M_Char_Black", bevel=0.01),
            BOX((0.1, 1.0, 2.3), (0, 0, 1.3), "M_Glow_Red", bevel=0),
            BOX((0.11, 0.8, 0.05), (0, 0, 0.6), "M_Glow_Yellow", bevel=0)]
    out.append(J(sign, "SM_Market_BladeSign"))
    return out


# ------------------------------------------------------------------ junction and overpass
def junction():
    out = []
    CO, GM, BL = "M_Char_Concrete", "M_Char_Gunmetal", "M_Char_Black"
    deck = [BOX((10.0, 12.0, 1.2), (0, 0, 7.0), CO, bevel=0.05),
            BOX((10.0, 0.4, 1.1), (0, 5.8, 8.15), CO, bevel=0.03),
            BOX((10.0, 0.4, 1.1), (0, -5.8, 8.15), CO, bevel=0.03),
            BOX((10.0, 0.05, 0.1), (0, 5.58, 8.3), "M_Glow_Amber", bevel=0),
            BOX((10.0, 0.05, 0.1), (0, -5.58, 8.3), "M_Glow_Amber", bevel=0)]
    for x in (-3.0, 3.0):
        deck.append(BOX((0.2, 11.0, 0.5), (x, 0, 6.2), GM, bevel=0.02))
    out.append(J(deck, "SM_Overpass_Deck"))
    out.append(J([BOX((1.4, 1.4, 6.4), (0, 0, 3.2), CO, bevel=0.06), BOX((2.0, 2.0, 0.6), (0, 0, 6.3), CO, bevel=0.05),
                  BOX((1.5, 1.5, 0.2), (0, 0, 0.1), GM, bevel=0.02),
                  BOX((1.42, 0.03, 0.4), (0, 0.71, 2.5), "M_Glow_Amber", bevel=0)], "SM_Overpass_Pillar"))
    tl = [CYL(0.09, 5.5, (0, 0, 2.75), GM, verts=12), LIMB((0, 0, 5.3), (0, 3.5, 5.5), 0.06, GM),
          BOX((0.35, 0.3, 1.0), (0.0, 3.4, 4.95), BL, bevel=0.03)]
    for i, m in enumerate(("M_Glow_Red", "M_Char_Gunmetal", "M_Char_Gunmetal")):
        tl.append(CYL(0.1, 0.05, (0.18, 3.4, 5.3 - 0.3 * i), m, rot=(0, 90, 0), verts=16))
    out.append(J(tl, "SM_TrafficLight"))
    car = [BOX((4.3, 1.8, 0.7), (0, 0, 0.6), "M_Char_PaintRed", bevel=0.12),
           BOX((2.3, 1.6, 0.6), (-0.2, 0, 1.2), "M_Char_PaintRed", bevel=0.15),
           BOX((2.1, 1.62, 0.45), (-0.2, 0, 1.22), "M_Char_Visor", bevel=0.1),
           BOX((0.05, 1.5, 0.15), (2.16, 0, 0.75), "M_Glow_White", bevel=0),
           BOX((0.05, 1.5, 0.12), (-2.16, 0, 0.8), "M_Glow_Red", bevel=0)]
    for x in (-1.4, 1.4):
        for y in (-0.85, 0.85):
            car.append(CYL(0.34, 0.25, (x, y, 0.34), "M_Char_Rubber", rot=(90, 0, 0), verts=16))
    out.append(J(car, "SM_CarWreck"))
    jb = [BOX((3.0, 0.6, 0.35), (0, 0, 0.175), CO, bevel=0.03), BOX((3.0, 0.25, 0.55), (0, 0, 0.6), CO, bevel=0.03),
          BOX((3.0, 0.02, 0.08), (0, 0.13, 0.7), "M_Glow_Amber", bevel=0)]
    out.append(J(jb, "SM_JerseyRow"))
    return out


# ------------------------------------------------------------------ back alleys
def alley():
    out = []
    GM, RU, ST = "M_Char_Gunmetal", "M_Char_Rust", "M_Char_Steel"
    out.append(J([BOX((1.9, 1.1, 1.2), (0, 0, 0.7), "M_Char_Olive", bevel=0.03),
                  BOX((2.0, 1.2, 0.08), (0, 0, 1.34), RU, rot=(6, 0, 0), bevel=0.01),
                  CYL(0.08, 0.06, (-0.8, -0.5, 0.08), "M_Char_Rubber", rot=(90, 0, 0)),
                  CYL(0.08, 0.06, (0.8, -0.5, 0.08), "M_Char_Rubber", rot=(90, 0, 0))], "SM_Alley_Dumpster"))
    fe = []                                     # one storey of fire escape: platform, rails, stair
    fe += [BOX((3.0, 1.2, 0.05), (0, -0.6, 0), GM, bevel=0.005), BOX((3.0, 0.03, 0.03), (0, -1.2, 1.0), GM, bevel=0)]
    for x in (-1.5, -0.5, 0.5, 1.5):
        fe.append(BOX((0.03, 0.03, 1.0), (x, -1.2, 0.5), GM, bevel=0))
    for i in range(10):
        fe.append(BOX((0.6, 0.25, 0.03), (-1.1 + 0.22 * i, -0.85, -0.32 * i), GM, bevel=0))
    fe.append(LIMB((-1.2, -1.0, 0.0), (1.1, -1.0, -3.1), 0.02, GM))
    out.append(J(fe, "SM_Alley_FireEscape"))
    out.append(J([BOX((0.3, 0.15, 0.2), (0, -0.075, 0), "M_Char_Black", bevel=0.02),
                  BOX((0.22, 0.02, 0.12), (0, -0.16, 0), "M_Glow_Warm", bevel=0)], "SM_Alley_WallLamp"))
    pr = []
    for k, (z, r) in enumerate(((0.0, 0.08), (0.25, 0.05), (0.45, 0.04))):
        pr.append(CYL(r, 3.0, (0, -0.2 - 0.05 * k, z), ST if k else RU, rot=(0, 90, 0), verts=12))
    for x in (-1.2, 1.2):
        pr.append(BOX((0.05, 0.3, 0.6), (x, -0.15, 0.2), GM, bevel=0))
    out.append(J(pr, "SM_Alley_PipeRun"))
    out.append(J([CYL(0.25, 0.4, (0, 0, 0.2), GM, verts=12), CYL(0.27, 0.05, (0, 0, 0.42), "M_Char_Black", verts=12),
                  CYL(0.18, 0.02, (0, 0, 0.45), "M_Glow_Amber", verts=12)], "SM_Alley_SteamVent"))
    return out


# ------------------------------------------------------------------ tower plaza
def plaza():
    out = []
    GL, GM, CO = "M_Char_Glass", "M_Char_Gunmetal", "M_Char_Concrete"
    cb = [BOX((3.0, 0.08, 4.0), (0, 0, 2.0), GL, bevel=0)]
    for x in (-1.5, 0.0, 1.5):
        cb.append(BOX((0.08, 0.25, 4.0), (x, -0.08, 2.0), GM, bevel=0.005))
    cb.append(BOX((3.0, 0.3, 0.12), (0, -0.1, 0.06), GM, bevel=0.005))
    out.append(J(cb, "SM_Tower_CurtainBay"))
    lit = [BOX((3.0, 0.08, 4.0), (0, 0, 2.0), "M_Glow_Window", bevel=0)]
    for x in (-1.5, 0.0, 1.5):
        lit.append(BOX((0.08, 0.25, 4.0), (x, -0.08, 2.0), GM, bevel=0.005))
    lit.append(BOX((3.0, 0.3, 0.12), (0, -0.1, 0.06), GM, bevel=0.005))
    out.append(J(lit, "SM_Tower_CurtainBayLit"))
    out.append(J([BOX((3.0, 0.5, 6.0), (0, 0.25, 3.0), CO, bevel=0.03),
                  BOX((2.6, 0.06, 4.2), (0, -0.02, 2.3), "M_Char_Visor", bevel=0),
                  BOX((2.6, 0.05, 0.12), (0, -0.05, 4.6), "M_Glow_Cyan", bevel=0)], "SM_Tower_Podium"))
    pl = [BOX((3.0, 3.0, 0.7), (0, 0, 0.35), CO, bevel=0.06), BOX((2.7, 2.7, 0.1), (0, 0, 0.66), "M_Char_Rubber", bevel=0.02),
          CYL(0.12, 2.4, (0, 0, 1.8), "M_Char_Wood", verts=10)]
    for k in range(5):
        a = math.radians(72 * k)
        pl.append(SPH(0.9, (0.45 * math.cos(a), 0.45 * math.sin(a), 3.0 + 0.15 * (k % 2)), "M_Char_Leaf", scale=(1, 1, 0.75), seg=12))
    out.append(J(pl, "SM_Plaza_Planter"))
    out.append(J([BOX((2.0, 0.5, 0.08), (0, 0, 0.45), "M_Char_Wood", bevel=0.01), BOX((0.1, 0.45, 0.45), (-0.85, 0, 0.22), GM, bevel=0.01),
                  BOX((0.1, 0.45, 0.45), (0.85, 0, 0.22), GM, bevel=0.01)], "SM_Plaza_Bench"))
    ad = [BOX((7.0, 0.4, 4.0), (0, 0, 2.0), "M_Char_Black", bevel=0.05),
          BOX((6.6, 0.05, 3.6), (0, -0.21, 2.0), "M_Glow_Magenta", bevel=0),
          BOX((2.0, 0.06, 2.6), (-1.8, -0.23, 2.0), "M_Glow_Cyan", bevel=0)]
    out.append(J(ad, "SM_Plaza_AdScreen"))
    stp = [BOX((10.0, 0.5, 0.18 * (3 - i)), (0, -0.5 * i, 0.09 * (3 - i)), CO, bevel=0.01) for i in range(3)]
    out.append(J(stp, "SM_Plaza_Steps"))
    out.append(J([BOX((10.0, 10.0, 0.2), (0, 0, -0.1), "M_Char_Paving", bevel=0.01)] +
                 [BOX((10.0, 0.04, 0.01), (0, -5 + 2.5 * i, 0.0), "M_Char_Concrete", bevel=0) for i in range(1, 4)] +
                 [BOX((0.04, 10.0, 0.01), (-5 + 2.5 * i, 0, 0.0), "M_Char_Concrete", bevel=0) for i in range(1, 4)],
                 "SM_Plaza_Paving"))
    return out


def build_all():
    return market() + junction() + alley() + plaza()
