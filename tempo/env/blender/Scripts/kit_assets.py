"""Street kit asset definitions. Each function returns an Asset; dimensions are real-world metres.

Reference sizes used (typical Hong Kong / UK street furniture and residential construction):
    road 12 m kerb to kerb, 2.5 % crossfall, kerb upstand 150 mm, kerb 300 mm wide in 1 m lengths
    paving flags 600 x 600 mm, pavement 3.6 m deep
    floor to floor 3.2 m, ground floor (shop) 4.5 m, structural bay 3.0 m, wall 300 mm
    window 1.5 x 1.5 m, sill at 900 mm, set back 120 mm from the face
    street light: 8 m tapered galvanised pole, 1.5 m outreach, LED luminaire
    bollard 1.0 m, utility cabinet 1.1 x 0.42 x 1.25 m, split AC outdoor unit 800 x 300 x 550 mm
"""
import math

from kit_common import Asset

FLOOR = 3.2
GROUND = 4.5
BAY = 3.0
WALL = 0.3


# ================================================================== street
def road_8m():
    a = Asset("SM_Street_Road_8m", "Street")
    # cross-section in (y, z): gutters at the kerbs, crown on the centre line
    prof = [(-6.0, -0.3), (6.0, -0.3), (6.0, 0.0), (5.6, 0.02), (3.0, 0.065), (0.0, 0.1), (-3.0, 0.065), (-5.6, 0.02),
            (-6.0, 0.0)]
    a.prism(prof, 8.0, "Asphalt")
    a.size = (8.0, 12.0, 0.1)
    return a


def road_marking_dash():
    a = Asset("SM_Street_RoadMarking_Dash3m", "Street")
    # 100 mm centre line dash, 3 mm proud of the crown, follows the crossfall
    a.prism([(-0.05, 0.1), (0.05, 0.1), (0.05, 0.103), (-0.05, 0.103)], 3.0, "RoadPaint")
    a.size = (3.0, 0.1, 0.003)
    return a


def kerb_1m():
    a = Asset("SM_Street_Kerb_1m", "Street")
    # road face at y = 0 with a slight batter and a 30 mm chamfer, 995 mm long for a 5 mm joint
    prof = [(0.0, -0.2), (0.3, -0.2), (0.3, 0.15), (0.035, 0.15), (0.012, 0.128), (0.0, 0.0)]
    a.prism(prof, 0.995, "Granite", bevel=0.004)
    a.collide((1.0, 0.3, 0.35), (0, 0.15, -0.025))
    a.size = (1.0, 0.3, 0.15)
    return a


def pavement_section():
    a = Asset("SM_Street_Pavement_480x360cm", "Street")
    # 8 x 6 flags; both sides are multiples of 600 mm so joints run on across sections
    a.box((4.8, 3.6, 0.35), (0, 1.8, -0.025), "Paving")
    a.collide((4.8, 3.6, 0.35), (0, 1.8, -0.025))
    a.size = (4.8, 3.6, 0.15)
    return a


def gully_grate():
    a = Asset("SM_Street_GullyGrate", "Street", nanite=True)
    w, d = 0.50, 0.36
    a.box((w, d, 0.3), (0, 0, -0.15), "Void")                                    # dark sump under the bars
    for sx in (-1, 1):                                                            # cast frame
        a.box((0.04, d + 0.08, 0.05), (sx * (w / 2 + 0.02), 0, -0.02), "CastIron", bevel=0.005)
    for sy in (-1, 1):
        a.box((w + 0.08, 0.04, 0.05), (0, sy * (d / 2 + 0.02), -0.02), "CastIron", bevel=0.005)
    n = 9
    for i in range(n):                                                            # bars across the flow
        x = -w / 2 + (i + 0.5) * w / n
        a.box((0.022, d, 0.045), (x, 0, -0.022), "CastIron", bevel=0.004)
    a.box((w, 0.03, 0.045), (0, 0, -0.022), "CastIron", bevel=0.004)
    a.size = (w + 0.12, d + 0.12, 0.0)
    return a


def manhole_cover():
    a = Asset("SM_Street_ManholeCover", "Street")
    a.cyl(0.36, 0.06, (0, 0, -0.03), "CastIron", segs=40, bevel=0.006)
    a.cyl(0.30, 0.012, (0, 0, 0.004), "CastIron", segs=40, bevel=0.003)
    for i in range(6):                                                             # raised anti-slip bars
        y = -0.25 + i * 0.1
        half = math.sqrt(max(0.0, 0.28 ** 2 - y ** 2))
        a.box((half * 2, 0.025, 0.008), (0, y, 0.012), "CastIron", bevel=0.002)
    a.box((0.07, 0.03, 0.01), (0.2, 0, 0.012), "Void")                           # lifting slot
    a.size = (0.72, 0.72, 0.016)
    return a


def bollard():
    a = Asset("SM_Street_Bollard", "Street")
    a.cyl(0.11, 0.02, (0, 0, 0.01), "Stainless", segs=24, bevel=0.004)           # ground collar
    a.cyl(0.07, 0.96, (0, 0, 0.5), "PaintedSteel_Anthracite", segs=24, bevel=0.003)
    a.sphere(0.07, (0, 0, 0.98), "PaintedSteel_Anthracite", segs=24, scale=(1, 1, 0.45))
    for z in (0.78, 0.84):                                                       # two grooves, Stainless rings
        a.cyl(0.0705, 0.025, (0, 0, z), "Stainless", segs=24)
    a.collide((0.16, 0.16, 1.0), (0, 0, 0.5))
    a.size = (0.22, 0.22, 1.01)
    return a


def street_light():
    a = Asset("SM_Street_Light_8m", "Street")
    a.box((0.36, 0.36, 0.025), (0, 0, 0.0125), "Galvanised", bevel=0.004)       # base plate
    for sx in (-1, 1):
        for sy in (-1, 1):
            p = (sx * 0.14, sy * 0.14)
            a.cyl(0.012, 0.07, (p[0], p[1], 0.06), "Galvanised", segs=8)           # anchor bolt
            a.cyl(0.021, 0.018, (p[0], p[1], 0.034), "Galvanised", segs=6, bevel=0.002)  # nut
    a.cyl(0.13, 0.45, (0, 0, 0.25), "Galvanised", segs=8, r2=0.095, bevel=0.006)   # base shroud
    a.cyl(0.09, 7.6, (0, 0, 4.25), "Galvanised", segs=8, r2=0.045, bevel=0.003)    # tapered octagonal pole
    a.box((0.075, 0.012, 0.32), (0, 0.085, 0.85), "Galvanised", bevel=0.004)        # access door, rear side
    a.cyl(0.05, 0.08, (0, 0, 8.09), "Galvanised", segs=8, bevel=0.004)             # spigot cap
    tilt = math.radians(5)
    L = 1.5
    a.cyl(0.03, L, (0, -L / 2, 7.98 + math.sin(tilt) * L / 2), "Galvanised", segs=10,
          rot=(math.pi / 2 - tilt, 0, 0))                                          # outreach arm toward the road
    hx, hy, hz = 0, -L - 0.25, 7.98 + math.sin(tilt) * (L + 0.25)
    a.box((0.28, 0.62, 0.09), (hx, hy, hz), "Aluminium_DarkAnodised", rot=(-tilt, 0, 0), bevel=0.02, segments=3)
    for k in range(5):                                                             # cooling fins on top
        a.box((0.24, 0.006, 0.02), (hx, hy - 0.2 + k * 0.1, hz + 0.055), "Aluminium_DarkAnodised", rot=(-tilt, 0, 0))
    a.box((0.22, 0.5, 0.01), (hx, hy, hz - 0.046), "LED_Warm", rot=(-tilt, 0, 0))   # LED lens, flush underneath
    a.socket("Light_Main", (hx, hy, hz - 0.06), (-tilt, 0, 0))                     # Blender lights aim down -Z
    a.collide((0.3, 0.3, 8.1), (0, 0, 4.05))
    a.size = (0.4, 2.0, 8.15)
    return a


def utility_cabinet():
    a = Asset("SM_Street_UtilityCabinet", "Street")
    w, d, h = 1.1, 0.42, 1.25
    a.box((w + 0.1, d + 0.1, 0.15), (0, 0, 0.075), "Concrete", bevel=0.01)         # plinth
    a.box((w, d, h), (0, 0, 0.15 + h / 2), "PaintedSteel_Green", bevel=0.008)
    a.box((w + 0.04, d + 0.06, 0.03), (0, 0, 0.15 + h + 0.015), "PaintedSteel_Green", rot=(math.radians(-3), 0, 0),
          bevel=0.006)                                                              # sloped rain cap
    for sx in (-1, 1):                                                             # two doors, 4 mm proud
        a.box((w / 2 - 0.03, 0.006, h - 0.08), (sx * w / 4, -d / 2 - 0.003, 0.15 + h / 2), "PaintedSteel_Green",
              bevel=0.003)
        a.box((0.02, 0.025, 0.12), (sx * 0.06, -d / 2 - 0.016, 0.15 + h * 0.55), "Stainless", bevel=0.004)
        for k in range(5):                                                         # louvres low on each door
            a.box((w / 2 - 0.12, 0.02, 0.012), (sx * w / 4, -d / 2 - 0.012, 0.26 + k * 0.035), "PaintedSteel_Green",
                  rot=(math.radians(35), 0, 0))
    a.box((0.12, 0.004, 0.05), (-w / 4, -d / 2 - 0.008, 0.15 + h - 0.12), "Aluminium_Brushed")  # asset tag
    a.collide((w + 0.1, d + 0.1, h + 0.2), (0, 0, (h + 0.2) / 2))
    a.size = (w + 0.1, d + 0.1, h + 0.18)
    return a


# ================================================================== architecture
def _window(a, x0, x1, z0, z1, depth, interior_quadrant, split=True):
    """Aluminium window set back `depth` in the opening, glass, and a shallow room box behind it."""
    fw = 0.05
    fy = depth + 0.03
    a.box((x1 - x0, 0.06, fw), (0.5 * (x0 + x1), fy, z0 + fw / 2), "Aluminium_DarkAnodised", bevel=0.004)
    a.box((x1 - x0, 0.06, fw), (0.5 * (x0 + x1), fy, z1 - fw / 2), "Aluminium_DarkAnodised", bevel=0.004)
    a.box((fw, 0.06, z1 - z0), (x0 + fw / 2, fy, 0.5 * (z0 + z1)), "Aluminium_DarkAnodised", bevel=0.004)
    a.box((fw, 0.06, z1 - z0), (x1 - fw / 2, fy, 0.5 * (z0 + z1)), "Aluminium_DarkAnodised", bevel=0.004)
    if split:                                                                      # sliding pair, meeting stile
        xm = 0.5 * (x0 + x1)
        a.box((0.04, 0.05, z1 - z0 - 2 * fw), (xm - 0.012, fy - 0.012, 0.5 * (z0 + z1)), "Aluminium_DarkAnodised",
              bevel=0.003)
        a.box((0.04, 0.05, z1 - z0 - 2 * fw), (xm + 0.012, fy + 0.012, 0.5 * (z0 + z1)), "Aluminium_DarkAnodised",
              bevel=0.003)
        a.box((xm - x0 - fw, 0.006, z1 - z0 - 2 * fw), (0.5 * (x0 + xm) + fw / 4, fy - 0.012, 0.5 * (z0 + z1)), "Glass")
        a.box((x1 - xm - fw, 0.006, z1 - z0 - 2 * fw), (0.5 * (xm + x1) - fw / 4, fy + 0.012, 0.5 * (z0 + z1)), "Glass")
    else:
        a.box((x1 - x0 - 2 * fw, 0.006, z1 - z0 - 2 * fw), (0.5 * (x0 + x1), fy, 0.5 * (z0 + z1)), "Glass")
    # room box: dark reveal-coloured sides and an interior card 1.2 m back
    back = WALL + 1.2
    a.box((x1 - x0 + 0.4, 0.02, z1 - z0 + 0.6), (0.5 * (x0 + x1), back + 0.02, 0.5 * (z0 + z1)), "Render_Dark")
    for sx, xx in ((-1, x0 - 0.2), (1, x1 + 0.2)):
        a.box((0.02, back - WALL, z1 - z0 + 0.6), (xx, 0.5 * (WALL + back), 0.5 * (z0 + z1)), "Render_Dark")
    a.box((x1 - x0 + 0.4, back - WALL, 0.02), (0.5 * (x0 + x1), 0.5 * (WALL + back), z0 - 0.3), "Render_Dark")
    a.box((x1 - x0 + 0.4, back - WALL, 0.02), (0.5 * (x0 + x1), 0.5 * (WALL + back), z1 + 0.3), "Render_Dark")
    qx, qy = interior_quadrant % 2, 1 - interior_quadrant // 2
    u0, v0 = qx * 0.5, qy * 0.5
    a.quad([(x0 - 0.2, back, z0 - 0.3), (x1 + 0.2, back, z0 - 0.3), (x1 + 0.2, back, z1 + 0.3), (x0 - 0.2, back, z1 + 0.3)],
           [(u0, v0), (u0 + 0.5, v0), (u0 + 0.5, v0 + 0.5), (u0, v0 + 0.5)], "Interior_Lit")


def _sill(a, x0, x1, z):
    # precast sill: 60 mm thick, 50 mm proud of the face, with a drip groove underneath
    a.box((x1 - x0 + 0.16, 0.24, 0.06), (0.5 * (x0 + x1), 0.07, z - 0.03), "Concrete", bevel=0.006)
    a.box((x1 - x0 + 0.1, 0.012, 0.012), (0.5 * (x0 + x1), -0.02, z - 0.062), "Void")


def _streak(a, x0, x1, ztop, length, strip):
    """Mesh decal of rain staining under a sill: 2 mm off the wall, uses one strip of the streak atlas."""
    u0 = strip * 0.25
    y = -0.002
    a.quad([(x0, y, ztop - length), (x1, y, ztop - length), (x1, y, ztop), (x0, y, ztop)],
           [(u0, 0.0), (u0 + 0.25, 0.0), (u0 + 0.25, 1.0), (u0, 1.0)], "Decal_Streaks")


def bay_window_a():
    a = Asset("SM_Arch_Bay_WindowA", "Architecture")
    x0, x1, z0, z1 = -0.75, 0.75, 0.9, 2.4
    a.wall(BAY, FLOOR, WALL, [(x0, x1, z0, z1)], "Render_Warm")
    _window(a, x0, x1, z0, z1, 0.12, 0, split=True)
    _sill(a, x0, x1, z0)
    _streak(a, x0 - 0.05, x1 + 0.05, z0 - 0.065, 0.75, 0)
    a.size = (BAY, WALL, FLOOR)
    return a


def bay_window_b():
    a = Asset("SM_Arch_Bay_WindowB", "Architecture")
    # wider, lower fixed pane with a top-hung vent: a bedroom window
    x0, x1, z0, z1 = -0.9, 0.9, 1.0, 2.35
    a.wall(BAY, FLOOR, WALL, [(x0, x1, z0, z1)], "Render_Warm")
    _window(a, x0, x1, z0, z1, 0.12, 1, split=False)
    a.box((x1 - x0 - 0.1, 0.06, 0.04), (0, 0.15, z1 - 0.38), "Aluminium_DarkAnodised", bevel=0.004)   # vent rail
    _sill(a, x0, x1, z0)
    _streak(a, x0 - 0.05, x1 + 0.05, z0 - 0.065, 0.9, 2)
    a.size = (BAY, WALL, FLOOR)
    return a


def bay_solid():
    a = Asset("SM_Arch_Bay_Solid", "Architecture")
    # blank bay with a bathroom extract vent at high level
    vx0, vx1, vz0, vz1 = 0.6, 0.9, 2.45, 2.75
    a.wall(BAY, FLOOR, WALL, [(vx0, vx1, vz0, vz1)], "Render_Warm", bevel=0.006)
    for k in range(5):
        a.box((vx1 - vx0, 0.02, 0.012), (0.5 * (vx0 + vx1), 0.05, vz0 + 0.04 + k * 0.055), "Aluminium_DarkAnodised",
              rot=(math.radians(40), 0, 0))
    a.box((vx1 - vx0, 0.02, vz1 - vz0), (0.5 * (vx0 + vx1), 0.2, 0.5 * (vz0 + vz1)), "Void")
    _streak(a, vx0 - 0.04, vx1 + 0.04, vz0 - 0.005, 0.6, 3)
    a.size = (BAY, WALL, FLOOR)
    return a


def floor_band():
    a = Asset("SM_Arch_FloorBand_3m", "Architecture")
    # precast string course on the slab edge; covers the joint between floors
    a.box((BAY, 0.12, 0.28), (0, -0.06, 0.0), "Concrete", bevel=0.008)
    a.size = (BAY, 0.12, 0.28)
    return a


def corner_pier():
    a = Asset("SM_Arch_Pier", "Architecture")
    # 450 mm column on the party line between buildings, clad in mosaic tile, one storey tall
    a.box((0.45, 0.2, FLOOR), (0, -0.1, FLOOR / 2), "MosaicTile", bevel=0.01)
    a.size = (0.45, 0.2, FLOOR)
    return a


def pier_ground():
    a = Asset("SM_Arch_Pier_Ground", "Architecture")
    a.box((0.45, 0.2, GROUND), (0, -0.1, GROUND / 2), "MosaicTile", bevel=0.01)
    a.box((0.47, 0.22, 0.3), (0, -0.1, 0.15), "Granite", bevel=0.006)               # kick plinth
    a.collide((0.45, 0.2, GROUND), (0, -0.1, GROUND / 2))
    a.size = (0.47, 0.22, GROUND)
    return a


def parapet():
    a = Asset("SM_Arch_Parapet_3m", "Architecture")
    a.box((BAY, WALL, 0.9), (0, WALL / 2, 0.45), "Render_Warm")
    a.box((BAY, WALL + 0.1, 0.08), (0, WALL / 2, 0.94), "Concrete", bevel=0.01)  # coping, 50 mm overhang each side
    a.size = (BAY, WALL + 0.1, 0.98)
    return a


def _shop_room(a, light=True, shelves=True):
    """Shallow shop interior 3 m wide x 4 m deep behind the glazing line."""
    d0, d1 = 0.25, 4.25
    a.box((BAY, d1 - d0, 0.02), (0, 0.5 * (d0 + d1), 0.01), "Paving")
    a.box((BAY, 0.02, GROUND), (0, d1, GROUND / 2), "Render_Interior")
    a.box((BAY, d1 - d0, 0.02), (0, 0.5 * (d0 + d1), 3.4), "Render_Interior")
    for sx in (-1, 1):
        a.box((0.02, d1 - d0, 3.4), (sx * BAY / 2, 0.5 * (d0 + d1), 1.7), "Render_Interior")
    if light:
        a.box((0.6, 1.2, 0.03), (0, 2.0, 3.38), "LED_Panel")
        a.socket("Light_Interior", (0, 2.0, 3.3), (0, 0, 0))
    if shelves:
        for sx in (-1, 1):
            a.box((0.4, 2.6, 1.9), (sx * 1.2, 2.6, 0.97), "PaintedSteel_White", bevel=0.01)
            for k in range(4):
                a.box((0.42, 2.6, 0.02), (sx * 1.18, 2.6, 0.35 + k * 0.45), "PaintedSteel_White")


def _shop_frame(a, glaze=True, door=False):
    """Fascia band, transom, mullions, stall riser and glazing for one 3 m ground-floor bay."""
    a.box((BAY, 0.15, 1.1), (0, -0.075, 3.95), "PaintedSteel_Anthracite", bevel=0.006)     # fascia / sign band
    a.box((BAY, 0.25, 0.15), (0, 0.125, 3.32), "Concrete")                                  # soffit / lintel
    a.box((BAY, 0.08, 0.06), (0, 0.2, 2.6), "Aluminium_DarkAnodised", bevel=0.004)         # transom
    a.box((BAY, 0.08, 0.06), (0, 0.2, 3.37), "Aluminium_DarkAnodised", bevel=0.004)        # head
    for sx in (-1, 1):
        a.box((0.06, 0.08, 3.4), (sx * (BAY / 2 - 0.03), 0.2, 1.7), "Aluminium_DarkAnodised", bevel=0.004)
    a.box((BAY - 0.12, 0.06, 0.74), (0, 0.2, 2.98), "Glass")                               # transom light
    if door:
        dx0, dx1 = -1.44, -0.44                                                             # 1.0 m glass door
        a.box((0.06, 0.08, 2.6), (dx1 + 0.03, 0.2, 1.3), "Aluminium_DarkAnodised", bevel=0.004)
        a.box((dx1 - dx0 - 0.05, 0.012, 2.5), (0.5 * (dx0 + dx1) + 0.02, 0.2, 1.27), "Glass")
        a.box((0.03, 0.05, 1.0), (dx1 - 0.12, 0.13, 1.05), "Stainless", bevel=0.01)         # pull handle
        a.box((BAY - 0.12 - (dx1 - dx0) - 0.06, 0.25, 0.4), (0.5 * (dx1 + 0.06 + BAY / 2 - 0.06), 0.125, 0.2),
              "MosaicTile", bevel=0.006)                                                     # stall riser
        a.box((BAY / 2 - 0.06 - dx1 - 0.06, 0.012, 2.15), (0.5 * (dx1 + 0.06 + BAY / 2 - 0.06), 0.2, 1.5), "Glass")
        a.box((1.0, 0.25, 0.03), (0.5 * (dx0 + dx1), 0.125, 0.015), "Stainless")            # threshold
    elif glaze:
        a.box((BAY - 0.12, 0.25, 0.4), (0, 0.125, 0.2), "MosaicTile", bevel=0.006)
        a.box((BAY - 0.12, 0.012, 2.15), (0, 0.2, 1.5), "Glass")


def shopfront_window():
    a = Asset("SM_Arch_Shopfront_Window", "Architecture")
    _shop_frame(a, glaze=True)
    _shop_room(a)
    a.collide((BAY, 0.3, GROUND), (0, 0.15, GROUND / 2))
    a.size = (BAY, 0.3, GROUND)
    return a


def shopfront_door():
    a = Asset("SM_Arch_Shopfront_Door", "Architecture")
    _shop_frame(a, door=True)
    _shop_room(a, shelves=False)
    a.box((1.6, 0.6, 1.05), (0.6, 2.2, 0.525), "Aluminium_Brushed", bevel=0.01)              # counter
    a.collide((BAY, 0.3, GROUND), (0, 0.15, GROUND / 2))
    a.size = (BAY, 0.3, GROUND)
    return a


def shopfront_shutter():
    a = Asset("SM_Arch_Shopfront_Shutter", "Architecture")
    a.box((BAY, 0.15, 1.1), (0, -0.075, 3.95), "PaintedSteel_Anthracite", bevel=0.006)
    a.box((BAY, 0.36, 0.38), (0, 0.0, 3.2), "Galvanised", bevel=0.02, segments=3)          # shutter box
    for sx in (-1, 1):
        a.box((0.07, 0.09, 3.0), (sx * (BAY / 2 - 0.05), 0.03, 1.5), "Galvanised", bevel=0.004)   # guide rails
    n = 40
    for i in range(n):                                                                       # curved slats
        z = 0.08 + i * 0.075
        a.prism([(0.0, -0.035), (0.012, 0.0), (0.0, 0.035), (0.006, 0.035), (0.018, 0.0), (0.006, -0.035)],
                BAY - 0.14, "Galvanised", loc=(0, 0.02, z))
    a.box((BAY - 0.14, 0.06, 0.08), (0, 0.025, 0.04), "Aluminium_Brushed", bevel=0.006)    # bottom rail
    a.box((0.12, 0.03, 0.06), (0.6, -0.01, 0.12), "Stainless", bevel=0.005)                 # padlock hasp
    a.quad([(-1.2, -0.012, 0.05), (1.2, -0.012, 0.05), (1.2, -0.012, 1.4), (-1.2, -0.012, 1.4)],
           [(0.25, 0.0), (0.5, 0.0), (0.5, 1.0), (0.25, 1.0)], "Decal_Streaks")             # splash grime at the foot
    a.collide((BAY, 0.4, GROUND), (0, 0.05, GROUND / 2))
    a.size = (BAY, 0.36, GROUND)
    return a


# ================================================================== props on buildings
def ac_unit():
    a = Asset("SM_Prop_ACUnit", "Props")
    w, d, h = 0.80, 0.30, 0.55
    y0 = -0.06                                                                            # stand-off from wall
    cy = y0 - d / 2
    for sx in (-1, 1):                                                                    # L-brackets
        a.box((0.04, 0.42, 0.04), (sx * 0.3, -0.21, -0.02), "Galvanised", bevel=0.004)
        a.box((0.04, 0.04, 0.4), (sx * 0.3, -0.02, 0.18), "Galvanised", bevel=0.004)
        a.box((0.03, 0.4, 0.03), (sx * 0.3, -0.2, 0.18), "Galvanised", rot=(math.radians(-45), 0, 0))
    a.box((w, d, h), (0, cy, h / 2 + 0.01), "PaintedSteel_White", bevel=0.012, segments=3)
    gx = -0.08
    a.cyl(0.22, 0.02, (gx, y0 - d - 0.005, 0.285), "Void", segs=32, rot=(math.pi / 2, 0, 0))  # fan opening
    for r in (0.07, 0.12, 0.17, 0.215):                                                  # grille rings
        a.cyl(r, 0.006, (gx, y0 - d - 0.016, 0.285), "PaintedSteel_Anthracite", segs=32, rot=(math.pi / 2, 0, 0), caps=False)
    for k in range(4):
        a.box((0.44, 0.006, 0.008), (gx, y0 - d - 0.016, 0.285), "PaintedSteel_Anthracite", rot=(0, k * math.pi / 4, 0))
    a.cyl(0.045, 0.03, (gx, y0 - d - 0.02, 0.285), "PaintedSteel_Anthracite", segs=16, rot=(math.pi / 2, 0, 0))
    a.box((0.1, 0.006, 0.4), (0.31, y0 - d - 0.003, 0.3), "PaintedSteel_Anthracite")      # side grille panel
    for k in range(8):
        a.box((0.09, 0.008, 0.006), (0.31, y0 - d - 0.008, 0.13 + k * 0.045), "Void")
    # refrigerant lines in black insulation, entering the wall beside the unit
    a.cyl(0.018, 0.25, (w / 2 + 0.03, y0 - 0.1, 0.2), "Rubber", segs=10, rot=(0, math.pi / 2, 0))
    a.cyl(0.018, 0.17, (w / 2 + 0.15, -0.085, 0.2), "Rubber", segs=10, rot=(math.pi / 2, 0, 0))
    a.cyl(0.012, 0.25, (w / 2 + 0.03, y0 - 0.15, 0.12), "Copper", segs=10, rot=(0, math.pi / 2, 0))
    a.cyl(0.012, 0.22, (w / 2 + 0.15, -0.105, 0.12), "Copper", segs=10, rot=(math.pi / 2, 0, 0))
    a.cyl(0.008, 0.35, (-0.3, cy, -0.17), "Plastic_Grey", segs=8)                        # condensate drain
    a.size = (w + 0.2, 0.42, h)
    return a


def downpipe():
    a = Asset("SM_Prop_Downpipe_320cm", "Props")
    a.cyl(0.05, FLOOR, (0, -0.08, FLOOR / 2), "Plastic_Grey", segs=16)
    for z in (0.4, 2.0):
        a.cyl(0.058, 0.04, (0, -0.08, z), "Plastic_Grey", segs=16, bevel=0.003)          # socket
        a.box((0.1, 0.03, 0.03), (0, -0.015, z + 0.1), "Galvanised", bevel=0.003)         # bracket
        a.cyl(0.056, 0.03, (0, -0.08, z + 0.1), "Galvanised", segs=16, caps=False)
    a.size = (0.12, 0.13, FLOOR)
    return a


def downpipe_shoe():
    a = Asset("SM_Prop_Downpipe_Shoe", "Props")
    a.cyl(0.05, GROUND - 0.25, (0, -0.08, 0.25 + (GROUND - 0.25) / 2), "Plastic_Grey", segs=16)
    a.cyl(0.05, 0.25, (0, -0.13, 0.18), "Plastic_Grey", segs=16, rot=(math.radians(45), 0, 0))   # shoe kicks out
    for z in (1.2, 3.2):
        a.box((0.1, 0.03, 0.03), (0, -0.015, z), "Galvanised", bevel=0.003)
        a.cyl(0.056, 0.03, (0, -0.08, z), "Galvanised", segs=16, caps=False)
    a.size = (0.12, 0.2, GROUND)
    return a


# ================================================================== signs
def sign_noodle_bar():
    a = Asset("SM_Sign_Fascia_NoodleBar", "Signage")
    # channel letters 380 mm tall on a 100 mm raceway; lit faces, dark returns
    a.box((4.0, 0.08, 0.08), (0, -0.04, 0), "PaintedSteel_Anthracite", bevel=0.006)
    a.text("NOODLE BAR", (0, -0.1, 0.0), 0.5, "Aluminium_DarkAnodised", extrude=0.04, cap_mat="SignLetter_Warm",
           rot=(math.pi / 2, 0, 0), spacing=1.1)
    a.socket("Light_Sign", (0, -1.4, -0.9), (math.radians(-35), 0, 0))
    a.size = (4.2, 0.2, 0.5)
    return a


def sign_pharmacy_cross():
    a = Asset("SM_Sign_Blade_PharmacyCross", "Signage")
    # double-sided green cross lightbox on a wall bracket, projecting 0.9 m from the facade
    t = 0.14
    cx = 0.0
    arm, thick = 0.62, 0.2
    for (sx, sz) in ((thick, arm), (arm, thick)):
        a.box((t, sx, sz), (cx, -0.6, 0), "Aluminium_DarkAnodised", bevel=0.01)
    s = 0.005
    for face_x in (-t / 2 - s, t / 2 + s):
        sign = 1 if face_x > 0 else -1
        for (w, h) in ((thick - 0.02, arm - 0.02), (arm - 0.02, thick - 0.02)):
            y0, y1 = -0.6 - w / 2, -0.6 + w / 2
            z0, z1 = -h / 2, h / 2
            pts = [(face_x, y0, z0), (face_x, y1, z0), (face_x, y1, z1), (face_x, y0, z1)]
            uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
            if sign < 0:
                pts = pts[::-1]
                uvs = uvs[::-1]
            a.quad(pts, uvs, "SignFace_Green")
    for z in (-0.18, 0.18):                                                                 # bracket arms
        a.box((0.03, 0.28, 0.03), (0, -0.14, z), "Galvanised", bevel=0.004)
    a.box((0.12, 0.012, 0.5), (0, -0.006, 0), "Galvanised", bevel=0.003)                    # wall plate
    for z in (-0.2, 0.2):
        for x in (-0.04, 0.04):
            a.cyl(0.008, 0.012, (x, -0.016, z), "Stainless", segs=6, rot=(math.pi / 2, 0, 0))
    a.cyl(0.006, 0.5, (0, -0.02, -0.45), "Rubber", segs=6)                                  # supply cable
    a.socket("Light_Sign", (0, -0.6, 0), (0, 0, 0))
    a.size = (0.16, 0.95, 0.62)
    return a


def sign_laundry():
    a = Asset("SM_Sign_Fascia_Laundry", "Signage")
    # unlit cut-vinyl letters on a closed shop's fascia, faded
    a.text("KEE LAUNDRY", (0, -0.002, 0), 0.42, "Vinyl_White", extrude=0.001, rot=(math.pi / 2, 0, 0))
    a.size = (3.6, 0.004, 0.42)
    return a


def info_display():
    a = Asset("SM_Prop_InfoDisplay", "Props")
    # wall-mounted street information panel: time, weather, air quality
    w, h = 1.0, 0.6
    a.box((w + 0.06, 0.07, h + 0.06), (0, -0.035, 0), "Aluminium_DarkAnodised", bevel=0.012, segments=3)
    a.box((w, 0.01, h), (0, -0.07, 0), "Screen_Black")
    a.text("23:41", (-0.43, -0.076, 0.16), 0.16, "Screen_Cyan", extrude=0.0005, align="LEFT")
    a.text("14°C  RAIN", (-0.43, -0.076, -0.02), 0.08, "Screen_Cyan", extrude=0.0005, align="LEFT")
    a.text("AQI 62  MODERATE", (-0.43, -0.076, -0.14), 0.055, "LED_Cool", extrude=0.0005, align="LEFT")
    a.box((w - 0.08, 0.004, 0.006), (0, -0.076, 0.06), "LED_Cool")
    a.size = (w + 0.06, 0.08, h + 0.06)
    return a


# ================================================================== decals
def ground_decal(i, name):
    a = Asset(f"SM_Decal_Ground_{name}", "Decals", nanite=False)
    q = i % 2, 1 - i // 2
    u0, v0 = q[0] * 0.5, q[1] * 0.5
    s = 0.8
    a.quad([(-s, -s, 0.004), (s, -s, 0.004), (s, s, 0.004), (-s, s, 0.004)],
           [(u0, v0), (u0 + 0.5, v0), (u0 + 0.5, v0 + 0.5), (u0, v0 + 0.5)], "Decal_Ground")
    a.size = (2 * s, 2 * s, 0.0)
    return a


ASSETS = [
    road_8m, road_marking_dash, kerb_1m, pavement_section, gully_grate, manhole_cover, bollard, street_light,
    utility_cabinet,
    bay_window_a, bay_window_b, bay_solid, floor_band, corner_pier, pier_ground, parapet,
    shopfront_window, shopfront_door, shopfront_shutter,
    ac_unit, downpipe, downpipe_shoe, info_display,
    sign_noodle_bar, sign_pharmacy_cross, sign_laundry,
    lambda: ground_decal(0, "OilStain"), lambda: ground_decal(1, "TyreScuff"), lambda: ground_decal(2, "Gum"),
    lambda: ground_decal(3, "Silt"),
]
