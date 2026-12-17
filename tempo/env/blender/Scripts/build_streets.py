"""ETERNALS iteration 2: four more streets, one per pair of levels, written as Unreal layouts.

Pure Python (no Blender needed): every street is a placement list of street-kit assets (Exports/manifest.json)
and iteration-2 props (Scripts/streetprops.py), plus practical lights and the gameplay points the game mode
reads from tagged TargetPoint actors.

    python Scripts/build_streets.py        writes Exports/streets/<Street>.json

  L_NightMarket  levels 3-4  pedestrian market street: stalls, awnings, lantern strings, two lanes
  L_Junction     levels 5-6  four-way junction under an elevated road on pillars; Bastion's arena
  L_BackAlley    levels 7-8  narrow service alleys with two side branches, fire escapes, dumpsters
  L_TowerPlaza   levels 9-10 open plaza ringed by glass towers; Vesper and AXIOM fight here

Coordinates below are Blender metres (X along the street, +Y north, Z up) and are converted the same way
export_ue.py converts the test street: Unreal cm = (x*100, -y*100, z*100), yaw = -rz.
"""
import json
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXPORTS = os.path.join(ROOT, "Exports")
OUT = os.path.join(EXPORTS, "streets")
MANIFEST = json.load(open(os.path.join(EXPORTS, "manifest.json")))["assets"]
PROPS = "/Game/Eternals/Meshes/Streetprops"
BAY, FLOOR, GROUND = 3.0, 3.2, 4.5
PI = math.pi
SHOP = {"window": "SM_Arch_Shopfront_Window", "door": "SM_Arch_Shopfront_Door", "shutter": "SM_Arch_Shopfront_Shutter"}
BAYS = {"A": "SM_Arch_Bay_WindowA", "B": "SM_Arch_Bay_WindowB", "S": "SM_Arch_Bay_Solid"}


class Street:
    def __init__(self, name, seed):
        self.name = name
        self.rng = random.Random(seed)
        self.inst, self.lights, self.points = [], [], []
        self.start = None
        self.nav = None
        self.blockers = []

    # ---------------------------------------------------------------- placement
    def kit(self, asset, x, y, z=0.0, rz=0.0, group="Misc", overrides=None):
        ov = {f"MI_{k}": f"MI_{v}" for k, v in (overrides or {}).items() if k != v}
        for a in [asset] + MANIFEST[asset].get("companions", []):
            self.inst.append({"asset": a, "location_cm": cm(x, y, z), "yaw": round(-math.degrees(rz), 4),
                              "overrides": ov if a == asset else {}, "group": group})

    def prop(self, asset, x, y, z=0.0, rz=0.0, group="Props", scale=None):
        e = {"asset": asset, "path": f"{PROPS}/{asset}", "location_cm": cm(x, y, z),
             "yaw": round(-math.degrees(rz), 4), "overrides": {}, "group": group}
        if scale:
            e["scale"] = scale
        self.inst.append(e)

    def socket_world(self, asset, socket, x, y, z, rz):
        s = MANIFEST[asset]["sockets"][socket]
        c, sn = math.cos(rz), math.sin(rz)
        return x + s[0] * c - s[1] * sn, y + s[0] * sn + s[1] * c, z + s[2]

    # ---------------------------------------------------------------- lights (Unreal-ready)
    def spot(self, x, y, z, lumens=6000, kelvin=4000, cone=65, radius=2200, role="L_Street"):
        self.lights.append({"type": "SpotLight", "lumens": lumens, "kelvin": kelvin, "outer_cone": cone,
                            "inner_cone": cone * 0.6, "radius_cm": radius, "source_radius_cm": 12, "role": role,
                            "location_cm": cm(x, y, z), "rotation": {"pitch": -88.0, "yaw": 0.0, "roll": 0.0}})

    def rect(self, x, y, z, lumens=550, kelvin=3500, w=80, h=140, radius=800, role="L_Shop", color=None):
        e = {"type": "RectLight", "lumens": lumens, "width_cm": w, "height_cm": h, "radius_cm": radius, "role": role,
             "location_cm": cm(x, y, z), "rotation": {"pitch": -90.0, "yaw": 0.0, "roll": 0.0}}
        if color:
            e["color"] = color
        else:
            e["kelvin"] = kelvin
        self.lights.append(e)

    def point(self, x, y, z, lumens=400, color=(1.0, 0.55, 0.25), radius=900, role="L_Lantern"):
        self.lights.append({"type": "PointLight", "lumens": lumens, "color": color, "radius_cm": radius,
                            "source_radius_cm": 10, "role": role, "location_cm": cm(x, y, z),
                            "rotation": {"pitch": 0.0, "yaw": 0.0, "roll": 0.0}})

    # ---------------------------------------------------------------- gameplay points
    def pt(self, kind, x, y, index=None, extra=None, yaw=0.0):
        tags = [kind] + ([str(index)] if index is not None else []) + ([str(extra)] if extra is not None else [])
        self.points.append({"tags": tags, "location_cm": cm(x, y, 0.3), "yaw": round(-yaw, 3)})

    def cores(self, xy):
        assert len(xy) == 15, len(xy)
        for i, (x, y) in enumerate(xy):
            self.pt("Core", x, y, i)

    def spawns(self, xy):
        assert len(xy) == 10, len(xy)
        for i, (x, y) in enumerate(xy):
            self.pt("Spawn", x, y, i)

    def covers(self, items):
        assert len(items) == 10, len(items)
        for i, (x, y, yaw, kind) in enumerate(items):
            self.pt("Cover", x, y, i, kind, yaw=yaw)

    # ---------------------------------------------------------------- buildings
    def facade(self, xs, y, rz, floors, wall, shops, group, lit=0.5, pattern="ABAS", shop_light_every=2):
        """Bays along X at front line y (rz 0 faces -Y, rz pi faces +Y)."""
        for i, x in enumerate(xs):
            shop = shops[i % len(shops)]
            self.kit(SHOP[shop], x, y, 0, rz, group, {"Render_Warm": wall})
            if shop != "shutter" and i % shop_light_every == 0:
                lx, ly, lz = self.socket_world(SHOP[shop], "Light_Interior", x, y, 0, rz)
                self.rect(lx, ly, lz)
            for f in range(floors):
                z = GROUND + f * FLOOR
                kind = pattern[(i + f) % len(pattern)]
                ov = {"Render_Warm": wall}
                if kind in "AB":
                    ov["Interior_Lit"] = "Interior_Lit" if self.rng.random() < lit else "Interior_Dark"
                self.kit(BAYS[kind], x, y, z, rz, group, ov)
                self.kit("SM_Arch_FloorBand_3m", x, y, z, rz, group)
                if kind in "AB" and self.rng.random() < 0.3:
                    self.kit("SM_Prop_ACUnit", x, y, z + 0.12, rz, group)
            self.kit("SM_Arch_Parapet_3m", x, y, GROUND + floors * FLOOR, rz, group, {"Render_Warm": wall})

    def facade_y(self, ys, x, rz, floors, wall, shops, group, lit=0.5, pattern="ABAS", shop_light_every=2):
        """Bays along Y at front line x (rz pi/2 faces +X, -pi/2 faces -X)."""
        for i, y in enumerate(ys):
            shop = shops[i % len(shops)]
            self.kit(SHOP[shop], x, y, 0, rz, group, {"Render_Warm": wall})
            if shop != "shutter" and i % shop_light_every == 0:
                lx, ly, lz = self.socket_world(SHOP[shop], "Light_Interior", x, y, 0, rz)
                self.rect(lx, ly, lz)
            for f in range(floors):
                z = GROUND + f * FLOOR
                kind = pattern[(i + f) % len(pattern)]
                ov = {"Render_Warm": wall}
                if kind in "AB":
                    ov["Interior_Lit"] = "Interior_Lit" if self.rng.random() < lit else "Interior_Dark"
                self.kit(BAYS[kind], x, y, z, rz, group, ov)
                self.kit("SM_Arch_FloorBand_3m", x, y, z, rz, group)
            self.kit("SM_Arch_Parapet_3m", x, y, GROUND + floors * FLOOR, rz, group, {"Render_Warm": wall})

    def blank_wall_y(self, ys, x, rz, floors, wall, group):
        for y in ys:
            for z in [0.0, GROUND - FLOOR] + [GROUND + f * FLOOR for f in range(floors)]:
                self.kit("SM_Arch_Bay_Solid", x, y, z, rz, group, {"Render_Warm": wall})
            self.kit("SM_Arch_Parapet_3m", x, y, GROUND + floors * FLOOR, rz, group, {"Render_Warm": wall})

    def blank_wall_x(self, xs, y, rz, floors, wall, group):
        for x in xs:
            for z in [0.0, GROUND - FLOOR] + [GROUND + f * FLOOR for f in range(floors)]:
                self.kit("SM_Arch_Bay_Solid", x, y, z, rz, group, {"Render_Warm": wall})
            self.kit("SM_Arch_Parapet_3m", x, y, GROUND + floors * FLOOR, rz, group, {"Render_Warm": wall})

    def paving(self, x0, x1, y0, y1, group="Ground"):
        nx = max(1, round((x1 - x0) / 4.8))
        ny = max(1, round((y1 - y0) / 3.6))
        for i in range(nx):
            for j in range(ny):
                self.kit("SM_Street_Pavement_480x360cm", x0 + 2.4 + 4.8 * i, y0 + 1.8 + 3.6 * j, 0, 0.0, group)

    def write(self, extra=None):
        os.makedirs(OUT, exist_ok=True)
        d = {"name": self.name, "instances": self.inst, "lights": self.lights, "points": self.points,
             "player_start": self.start, "nav": self.nav, "blockers": self.blockers}
        d.update(extra or {})
        json.dump(d, open(os.path.join(OUT, self.name + ".json"), "w"), indent=0)
        print(f"{self.name}: {len(self.inst)} instances, {len(self.lights)} lights, {len(self.points)} points")


def cm(x, y, z):
    return [round(x * 100, 2), round(-y * 100, 2), round(z * 100, 2)]


def bays(a, b):
    """Bay centres from a to b (inclusive ends of the run)."""
    n = int(round((b - a) / BAY))
    return [a + BAY / 2 + BAY * i for i in range(n)]


# ------------------------------------------------------------------ L_NightMarket (levels 3-4)
def night_market():
    s = Street("L_NightMarket", 31)
    W = 8.0
    s.paving(-30, 30, -W, W)
    xs = bays(-30, 30)
    s.facade(xs[:7], W, 0.0, 5, "Render_Teal", ["window", "door", "shutter", "window"], "Bldg_N1")
    s.facade(xs[7:13], W, 0.0, 7, "Render_Warm", ["door", "window", "window", "shutter"], "Bldg_N2")
    s.facade(xs[13:], W, 0.0, 4, "Render_Grey", ["window", "shutter", "door"], "Bldg_N3")
    s.facade(xs[:9], -W, PI, 6, "Render_Warm", ["shutter", "window", "door"], "Bldg_S1")
    s.facade(xs[9:], -W, PI, 5, "Concrete", ["window", "door", "window", "shutter"], "Bldg_S2")
    s.facade_y(bays(-W, W), -30, PI / 2, 4, "Render_Grey", ["shutter", "window"], "Bldg_W")
    s.facade_y(bays(-W, W), 30, -PI / 2, 6, "Render_Teal", ["door", "window", "shutter"], "Bldg_E")
    colours = ["Red", "Teal", "Yellow"]
    # stalls along both sides, counters toward the lanes
    for k, x in enumerate(range(-26, 27, 5)):
        if x in (-1, 4):
            continue
        for side, rz in ((5.2, PI), (-5.2, 0.0)):
            s.prop("SM_Market_Stall", x, side, 0.15, rz, "Stalls")
            s.prop(f"SM_Market_Awning_{colours[(k + (side > 0)) % 3]}", x, side, 0.15, rz, "Stalls")
    # central islands: two stalls back to back
    for k, x in enumerate((-17, -5, 7, 19)):
        for rz in (0.0, PI):
            s.prop("SM_Market_Stall", x, 0.55 * (1 if rz == 0 else -1), 0.15, rz, "Stalls")
            s.prop(f"SM_Market_Awning_{colours[k % 3]}", x, 0.55 * (1 if rz == 0 else -1), 0.15, rz, "Stalls")
        s.prop("SM_Market_CrateStack", x + 1.8, 0, 0.15, 0.3, "Stalls")
    for x in range(-27, 28, 6):                                  # lantern strings across the street
        s.prop("SM_Market_LanternString", x, 0, 6.2, PI / 2, "Lanterns", scale=[1.0, 1.0, 1.0])
        s.point(x, 0, 5.4, lumens=450, color=(1.0, 0.72, 0.5), radius=1000)
    for x in (-21, -7, 7, 21):                                   # work lights strung high over the lanes
        s.spot(x, 0, 9.0, lumens=5000, kelvin=3600, cone=70, radius=1600, role="L_Street")
    for x in (-22.5, -7.5, 10.5, 25.5):
        s.prop("SM_Market_BladeSign", x, W - 0.3, 4.6, 0.0, "Signs")
    for x in (-13.5, 4.5, 19.5):
        s.prop("SM_Market_BladeSign", x, -W + 0.3, 4.6, PI, "Signs")
    s.cores([(-26, -3), (-21, 2.6), (-14, -2.6), (-10, 3), (-2, -2.5), (2, 2.6), (9, -2.8), (13, 2.8), (17, -3),
             (23, 2.8), (26, -2.8), (-24, 6.6), (24, -6.6), (-8, -6.6), (11, 6.6)])
    s.spawns([(-27, 0), (27, 0), (-12, 6.8), (12, -6.8), (0, 6.8), (0, -6.8), (22, 6.6), (-22, -6.6), (6, 0), (-8, 0)])
    s.covers([(-22, -2.8, 0, 1), (-15, 3.0, 0, 1), (-9, -3.0, 0, 2), (-1, 3.0, 0, 1), (3, -3.0, 0, 0), (12, 3.0, 0, 1),
              (15, -3.0, 0, 2), (22, 3.0, 0, 1), (-26, 3.0, 90, 0), (26, -3.0, 90, 0)])
    s.pt("Exit", 27.5, 0)
    s.pt("Arena", 24, 0)
    s.pt("Recovery", -25, 4)
    s.pt("Spire", 0, 0)                     # AXIOM's spire rises over the middle of the market from level 4
    s.start = {"location_cm": cm(-27, 0, 1.2), "yaw": 0.0}
    s.nav = {"center_cm": cm(0, 0, 2), "scale": [32, 9, 6]}
    s.write()


# ------------------------------------------------------------------ L_Junction (levels 5-6)
def junction():
    s = Street("L_Junction", 52)
    for k in range(9):                                           # main road along X and the cross road along Y
        x = -32 + 8 * k
        s.kit("SM_Street_Road_8m", x, 0, 0, 0.0, "Road")
        if abs(x) > 6:
            s.kit("SM_Street_RoadMarking_Dash3m", x, 0, 0, 0.0, "Road")
    for k in range(9):
        y = -32 + 8 * k
        if abs(y) < 6:
            continue
        s.kit("SM_Street_Road_8m", 0, y, 0, PI / 2, "Road")
    for qx in (-1, 1):                                           # pavements in the four corners
        for qy in (-1, 1):
            x0, x1 = (6, 36) if qx > 0 else (-36, -6)
            y0, y1 = (6, 10) if qy > 0 else (-10, -6)
            s.paving(x0, x1, y0, y1)
            s.paving(6 if qx > 0 else -10, 10 if qx > 0 else -6, 10 if qy > 0 else -36, 36 if qy > 0 else -10)
    s.facade(bays(-36, -9), 10.5, 0.0, 6, "Render_Warm", ["window", "door", "shutter"], "Bldg_NW", shop_light_every=3)
    s.facade(bays(9, 36), 10.5, 0.0, 8, "Concrete", ["door", "window", "window"], "Bldg_NE", shop_light_every=3)
    s.facade(bays(-36, -9), -10.5, PI, 5, "Render_Teal", ["shutter", "window", "door"], "Bldg_SW", shop_light_every=3)
    s.facade(bays(9, 36), -10.5, PI, 7, "Render_Grey", ["window", "shutter", "door"], "Bldg_SE", shop_light_every=3)
    s.facade_y(bays(10.5, 36), -10.5, PI / 2, 6, "Render_Warm", ["window", "shutter"], "Bldg_NW2", shop_light_every=3)
    s.facade_y(bays(10.5, 36), 10.5, -PI / 2, 8, "Concrete", ["door", "window"], "Bldg_NE2", shop_light_every=3)
    s.facade_y(bays(-36, -10.5), -10.5, PI / 2, 5, "Render_Teal", ["window", "door"], "Bldg_SW2", shop_light_every=3)
    s.facade_y(bays(-36, -10.5), 10.5, -PI / 2, 7, "Render_Grey", ["shutter", "window"], "Bldg_SE2", shop_light_every=3)
    s.blank_wall_y(bays(-10.5, 10.5), -36.5, PI / 2, 5, "Render_Grey", "Bldg_WEnd")
    s.blank_wall_y(bays(-10.5, 10.5), 36.5, -PI / 2, 6, "Concrete", "Bldg_EEnd")
    s.blank_wall_x(bays(-10.5, 10.5), 36.5, 0.0, 6, "Render_Warm", "Bldg_NEnd")
    s.blank_wall_x(bays(-10.5, 10.5), -36.5, PI, 5, "Render_Teal", "Bldg_SEnd")
    for k in range(7):                                           # elevated road along X on pillars
        s.prop("SM_Overpass_Deck", -30 + 10 * k, 0, 0, 0.0, "Overpass")
    for x in (-30, -20, -10, 10, 20, 30):
        for y in (-4.2, 4.2):
            s.prop("SM_Overpass_Pillar", x, y, 0, 0.0, "Overpass")
    for x, y, rz in ((-14, 3.5, 0.2), (15, -2.0, 2.9), (-4, -13, 1.5), (3, 16, 1.7), (24, 2.8, 3.0), (-25, -2.5, 0.1)):
        s.prop("SM_CarWreck", x, y, 0, rz, "Wrecks")
    for x, y, rz in ((7.2, 7.2, -PI / 2), (-7.2, -7.2, PI / 2), (7.2, -7.2, PI), (-7.2, 7.2, 0.0)):
        s.prop("SM_TrafficLight", x, y, 0.15, rz, "Furniture")
    for x, y, rz in ((-20, -5.0, 0.0), (20, 5.0, 0.0), (4.8, -22, PI / 2), (-4.8, 24, PI / 2)):
        s.prop("SM_JerseyRow", x, y, 0, rz, "Furniture")
    for x in (-28, -16, 16, 28):                                  # street lights along the outer pavements
        for side, rz in ((8.2, 0.0), (-8.2, PI)):
            s.kit("SM_Street_Light_8m", x, side, 0.15, rz, "StreetLights")
            lx, ly, lz = s.socket_world("SM_Street_Light_8m", "Light_Main", x, side, 0.15, rz)
            s.spot(lx, ly, lz)
    for x in (-25, -5, 5, 25):                                   # sodium lamps under the deck
        s.spot(x, 0, 6.2, lumens=3500, kelvin=2400, cone=70, radius=1500, role="L_Deck")
    s.cores([(-30, 3), (-22, -4), (-13, 4), (-5, -3), (5, 3.5), (13, -4), (22, 4), (30, -3), (-3, 25), (3, -25),
             (-2, 32), (2, -32), (0, 0), (-8, 8), (8, -8)])
    s.spawns([(-34, 0), (34, 0), (0, 34), (0, -34), (-20, 7), (20, -7), (-7, 20), (7, -20), (14, 6), (-14, -6)])
    s.covers([(-18, -2.5, 0, 0), (-9, 2.5, 0, 2), (9, -2.5, 0, 0), (18, 2.5, 0, 2), (-2.5, 12, 90, 0), (2.5, -12, 90, 2),
              (-3.5, 3.5, 45, 1), (3.5, -3.5, 45, 1), (-27, 2.5, 0, 1), (27, -2.5, 0, 1)])
    s.pt("Exit", 0, -33)
    s.pt("Arena", 0, 0)
    s.pt("Recovery", -30, -5)
    s.pt("Spire", 30, 25)
    s.start = {"location_cm": cm(-33, 0, 1.2), "yaw": 0.0}
    s.nav = {"center_cm": cm(0, 0, 2), "scale": [37, 37, 6]}
    s.write()


# ------------------------------------------------------------------ L_BackAlley (levels 7-8)
def back_alley():
    s = Street("L_BackAlley", 73)
    s.paving(-30, 30, -3.6, 3.6)
    s.paving(6, 12, 3.6, 24)
    s.paving(-15, -9, -24, -3.6)
    main = bays(-30, 30)
    north = [x for x in main if not (6 < x < 12)]
    south = [x for x in main if not (-15 < x < -9)]
    s.facade(north, 3.0, 0.0, 6, "Render_Grey", ["shutter", "shutter", "door"], "Bldg_N", lit=0.25, pattern="SSAS",
             shop_light_every=4)
    s.facade(south, -3.0, PI, 7, "Concrete", ["shutter", "door", "shutter"], "Bldg_S", lit=0.25, pattern="SASS",
             shop_light_every=4)
    s.facade_y(bays(3, 24), 6.0, PI / 2, 5, "Render_Warm", ["shutter"], "Bldg_A1", lit=0.2, pattern="SSA", shop_light_every=9)
    s.facade_y(bays(3, 24), 12.0, -PI / 2, 6, "Render_Teal", ["shutter", "door"], "Bldg_A2", lit=0.2, pattern="SAS",
               shop_light_every=9)
    s.blank_wall_x(bays(6, 12), 24.0, 0.0, 5, "Render_Grey", "Bldg_A3")
    s.facade_y(bays(-24, -3), -15.0, PI / 2, 6, "Concrete", ["shutter"], "Bldg_B1", lit=0.2, pattern="SAS", shop_light_every=9)
    s.facade_y(bays(-24, -3), -9.0, -PI / 2, 5, "Render_Grey", ["door", "shutter"], "Bldg_B2", lit=0.2, pattern="SSA",
               shop_light_every=9)
    s.blank_wall_x(bays(-15, -9), -24.0, PI, 6, "Render_Warm", "Bldg_B3")
    s.blank_wall_y(bays(-3, 3), -30.0, PI / 2, 6, "Concrete", "Bldg_W")
    s.blank_wall_y(bays(-3, 3), 30.0, -PI / 2, 7, "Render_Grey", "Bldg_E")
    for x in (-24, -12, 0, 18):                                  # fire escapes up the north wall
        for f in range(4):
            s.prop("SM_Alley_FireEscape", x, 2.95, GROUND + 0.8 + f * FLOOR, 0.0, "FireEscapes")
    for x in (-18, 6, 24):
        for f in range(3):
            s.prop("SM_Alley_FireEscape", x, -2.95, GROUND + 0.8 + f * FLOOR, PI, "FireEscapes")
    for x, y, rz in ((-26, 2.2, 0.0), (-6, -2.3, PI), (3, 2.2, 0.0), (15, -2.3, PI), (8, 20, PI / 2), (-12, -20, -PI / 2)):
        s.prop("SM_Alley_Dumpster", x, y, 0.15, rz, "Clutter")
    for x in (-21, -3, 13, 27):
        s.prop("SM_Alley_PipeRun", x, 2.95, 2.6, 0.0, "Clutter")
        s.prop("SM_Alley_PipeRun", x + 4, -2.95, 3.1, PI, "Clutter")
    for x, y in ((-17, 0.5), (10, 14), (-11, -11), (21, -0.8)):
        s.prop("SM_Alley_SteamVent", x, y, 0.15, 0.0, "Clutter")
    lamps = [(-27, 2.95, 0.0), (-15, -2.95, PI), (-3, 2.95, 0.0), (9, -2.95, PI), (21, 2.95, 0.0), (28, -2.95, PI),
             (6.05, 12, PI / 2), (11.95, 20, -PI / 2), (-14.95, -12, PI / 2), (-9.05, -20, -PI / 2)]
    for x, y, rz in lamps:
        s.prop("SM_Alley_WallLamp", x, y, 3.4, rz, "Lamps")
        fx, fy = math.sin(rz), -math.cos(rz)                   # the wall's outward direction
        s.point(x + 0.5 * fx, y + 0.5 * fy, 3.2, lumens=500, color=(1.0, 0.62, 0.35), radius=1000, role="L_WallLamp")
    for x in range(-26, 27, 9):
        s.prop("SM_Market_LanternString", x, 0, 7.5, PI / 2, "Cables", scale=[0.6, 1.0, 1.0])
    s.cores([(-27, -1.5), (-20, 1.8), (-12, -1.5), (-4, 1.6), (4, -1.8), (16, 1.6), (25, -1.8), (9, 8), (8, 17), (10, 22),
             (-12, -8), (-11, -17), (-13, -22), (0, 0), (20, 0)])
    s.spawns([(-28, 0), (28, 0), (9, 22), (-12, -22), (9, 10), (-12, -10), (15, 0), (-18, 0), (2, 0), (24, 1)])
    s.covers([(-23, -1.4, 0, 2), (-14, 1.6, 0, 1), (-7, -1.6, 0, 0), (1, 1.6, 0, 2), (6, -1.6, 0, 1), (18, -1.4, 0, 0),
              (9, 12, 90, 1), (-12, -14, 90, 2), (26, 1.4, 0, 1), (-27, 1.4, 0, 0)])
    s.pt("Exit", 9, 22.5)
    s.pt("Arena", 0, 0)
    s.pt("Recovery", -27, 1.5)
    s.pt("Spire", 20, -12)
    s.start = {"location_cm": cm(-28, 0, 1.2), "yaw": 0.0}
    s.nav = {"center_cm": cm(0, 0, 2), "scale": [31, 25, 6]}
    s.write()


# ------------------------------------------------------------------ L_TowerPlaza (levels 9-10)
def tower_plaza():
    s = Street("L_TowerPlaza", 97)
    R = 25.0
    for i in range(5):
        for j in range(5):
            s.prop("SM_Plaza_Paving", -20 + 10 * i, -20 + 10 * j, 0.1, 0.0, "Ground")
    rng = s.rng
    for side in range(4):                                        # glass towers on all four sides
        rz = [0.0, PI, PI / 2, -PI / 2][side]
        for k in range(17):
            t = -24 + 3 * k
            x, y = [(t, R), (t, -R), (-R, t), (R, t)][side]
            s.prop("SM_Tower_Podium", x, y, 0, rz, f"Tower{side}")
            for f in range(9):
                lit = rng.random() < 0.4
                s.prop("SM_Tower_CurtainBayLit" if lit else "SM_Tower_CurtainBay", x, y, 6.0 + 4.0 * f, rz, f"Tower{side}")
    s.prop("SM_Plaza_AdScreen", -6, R - 0.6, 7.5, 0.0, "Screens")
    s.prop("SM_Plaza_AdScreen", 8, -R + 0.6, 7.5, PI, "Screens")
    s.rect(-6, R - 3, 7.5, lumens=1200, color=(1.0, 0.25, 0.9), w=600, h=300, radius=2000, role="L_Screen")
    s.rect(8, -R + 3, 7.5, lumens=1200, color=(1.0, 0.25, 0.9), w=600, h=300, radius=2000, role="L_Screen")
    for x, y in ((-14, -14), (14, -14), (-14, 14), (14, 14), (-20, 0), (20, 0)):
        s.prop("SM_Plaza_Planter", x, y, 0, 0.0, "Planters")
    for x, y, rz in ((-10, -18, 0.0), (10, 18, PI), (-18, 8, PI / 2), (18, -8, -PI / 2)):
        s.prop("SM_Plaza_Bench", x, y, 0, rz, "Benches")
    s.prop("SM_Plaza_Steps", 0, R - 1.0, 0, 0.0, "Steps")
    for x, y, rz in ((-22, -22, PI / 4), (22, -22, 3 * PI / 4), (-22, 22, -PI / 4), (22, 22, -3 * PI / 4),
                     (0, -22, PI / 2), (0, 22, -PI / 2), (-22, 0, 0.0), (22, 0, PI)):
        s.kit("SM_Street_Light_8m", x, y, 0.0, rz, "Lamps")
        lx, ly, lz = s.socket_world("SM_Street_Light_8m", "Light_Main", x, y, 0.0, rz)
        s.spot(lx, ly, lz, lumens=3500, kelvin=4300)
    for x, y in ((-7, -7), (7, -7), (-7, 7), (7, 7)):          # floodlights on the tower faces over the centre
        s.spot(x, y, 14.0, lumens=4500, kelvin=5200, cone=60, radius=2500, role="L_Flood")
    s.cores([(-20, -10), (-10, 20), (10, -20), (20, 10), (-16, 16), (16, -16), (-5, -12), (5, 12), (0, -8), (0, 8),
             (8, 0), (-20, 20), (20, -20), (-8, 0), (12, 12)])
    s.spawns([(-22, -15), (22, 15), (-15, 22), (15, -22), (-22, 15), (22, -15), (0, 21), (0, -21), (-21, 0), (21, 4)])
    s.covers([(-10, -6, 0, 0), (10, 6, 0, 0), (-6, 10, 90, 2), (6, -10, 90, 2), (-16, 0, 90, 0), (16, 0, 90, 0),
              (-4, -4, 45, 1), (4, 4, 45, 1), (-11, 12, 0, 2), (11, -12, 0, 2)])
    s.pt("Exit", -21, -21)
    s.pt("Arena", 0, 0)
    s.pt("Recovery", -20, -18)
    s.pt("Spire", 0, 0)
    s.start = {"location_cm": cm(-20, -20, 1.2), "yaw": -45.0}
    s.nav = {"center_cm": cm(0, 0, 2), "scale": [26, 26, 6]}
    s.blockers = [{"location_cm": cm(0, 0, 40), "scale": [30, 30, 0.5]}]
    s.write()


if __name__ == "__main__":
    night_market()
    junction()
    back_alley()
    tower_plaza()
