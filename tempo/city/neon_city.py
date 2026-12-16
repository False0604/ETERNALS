"""Neon City: a basic cyberpunk-style game environment (pygame-ce).

Original art made from shapes in code: rainy night, layered skyline with lit
windows and flickering neon signs, flying cars, street traffic, and pedestrians
in glowing tech outfits. Walk the player with A/D or the arrow keys.

Run:         python city/neon_city.py
Screenshot:  python city/neon_city.py --screenshot city/preview.png
"""
import argparse
import math
import os
import random

import pygame

W, H = 1280, 720
WORLD_W = 5200
GROUND_Y = 560          # top of the sidewalk
ROAD_Y = 610            # top of the road
FPS = 60

# palette
SKY_TOP = (8, 4, 24)
SKY_BOTTOM = (48, 10, 64)
NEON = [(0, 240, 255), (255, 40, 170), (250, 230, 40), (150, 80, 255), (60, 255, 140)]
SIGN_WORDS = ["NOODLE 24", "SYNTH", "VOLT", "ETERNA", "DATA BAR", "KIRA", "HOTEL", "RAMEN",
              "NEXUS", "BYTE", "CHROME", "OPEN", "ZERO", "PULSE", "ARCADE", "CLINIC"]


def glow_surface(radius, color, strength=160):
    """Soft radial glow, drawn with additive blending."""
    # Additive blending ignores alpha, so the falloff is baked into the RGB values.
    s = pygame.Surface((radius * 2, radius * 2))
    s.fill((0, 0, 0))
    k = strength / 255 * 0.55
    for r in range(radius, 0, -2):
        f = k * (1 - r / radius) ** 2.2
        pygame.draw.circle(s, tuple(int(c * f) for c in color), (radius, radius), r)
    return s


_glow_cache = {}


def glow(surf, color, pos, radius, strength=160):
    key = (color, radius, strength)
    if key not in _glow_cache:
        _glow_cache[key] = glow_surface(radius, color, strength)
    g = _glow_cache[key]
    surf.blit(g, (pos[0] - radius, pos[1] - radius), special_flags=pygame.BLEND_RGB_ADD)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---------------------------------------------------------------- skyline
class Building:
    def __init__(self, x, w, h, depth, rng):
        self.x, self.w, self.h, self.depth = x, w, h, depth
        shade = 14 + depth * 10
        self.color = (shade, shade // 2 + 4, shade + 14)
        self.surface = self._render(rng)
        self.sign = None
        self.beacon = rng.random() < 0.6
        if depth >= 1 and rng.random() < 0.7:
            word = rng.choice(SIGN_WORDS)
            col = rng.choice(NEON)
            vertical = rng.random() < 0.5
            self.sign = (word, col, vertical, rng.uniform(0, 6.28), rng.random() < 0.3)

    def _render(self, rng):
        s = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        s.fill(self.color)
        # roof details
        pygame.draw.rect(s, lerp(self.color, (0, 0, 0), 0.4), (0, 0, self.w, 6))
        win_col = rng.choice(NEON[:3] + [(255, 200, 120)])
        cell = 10 if self.depth == 0 else 14
        for wy in range(14, self.h - 10, cell + 6):
            for wx in range(6, self.w - 8, cell):
                if rng.random() < 0.38:
                    c = win_col if rng.random() < 0.8 else rng.choice(NEON)
                    dim = 0.35 + 0.3 * self.depth
                    pygame.draw.rect(s, lerp((0, 0, 0), c, dim), (wx, wy, cell - 5, cell // 2 + 2))
        # vertical edge light
        if rng.random() < 0.5:
            edge = rng.choice(NEON)
            pygame.draw.line(s, lerp((0, 0, 0), edge, 0.7), (1, 8), (1, self.h), 2)
        return s


class Skyline:
    """Three parallax layers, far to near."""

    def __init__(self, rng):
        self.layers = []
        for depth, (factor, hmin, hmax, wmin, wmax) in enumerate(
            [(0.2, 180, 340, 60, 120), (0.45, 240, 430, 80, 150), (0.75, 300, 500, 110, 190)]
        ):
            blds, x = [], -200
            span = int(WORLD_W * factor) + W + 400
            while x < span:
                w = rng.randint(wmin, wmax)
                h = rng.randint(hmin, hmax)
                blds.append(Building(x, w, h, depth, rng))
                x += w + rng.randint(4, 30)
            self.layers.append((factor, blds))

    def draw(self, surf, cam_x, t):
        for factor, blds in self.layers:
            off = cam_x * factor
            for b in blds:
                sx = b.x - off
                if sx > W or sx + b.w < 0:
                    continue
                top = GROUND_Y - b.h
                surf.blit(b.surface, (sx, top))
                if b.beacon and int(t * 2 + b.x) % 2 == 0:
                    pygame.draw.circle(surf, (255, 30, 60), (int(sx + b.w / 2), top - 6), 3)
                    glow(surf, (255, 30, 60), (int(sx + b.w / 2), top - 6), 14, 120)
                if b.sign:
                    self._sign(surf, b, sx, top, t)

    def _sign(self, surf, b, sx, top, t):
        word, col, vertical, phase, flicker = b.sign
        on = not flicker or (math.sin(t * 9 + phase) > -0.6 and random.random() > 0.04)
        c = col if on else lerp(col, (0, 0, 0), 0.75)
        font = FONT_SIGN_V if vertical else FONT_SIGN
        if vertical:
            x = int(sx + b.w - 26)
            y = top + 30
            pygame.draw.rect(surf, (10, 6, 20), (x - 6, y - 6, 30, len(word) * 22 + 10))
            for i, ch in enumerate(word.replace(" ", "")):
                img = font.render(ch, True, c)
                surf.blit(img, (x, y + i * 22))
            if on:
                glow(surf, col, (x + 8, y + len(word) * 11), 40, 70)
        else:
            img = font.render(word, True, c)
            x = int(sx + (b.w - img.get_width()) / 2)
            y = top + 22
            pygame.draw.rect(surf, (10, 6, 20), (x - 8, y - 4, img.get_width() + 16, img.get_height() + 8))
            pygame.draw.rect(surf, c, (x - 8, y - 4, img.get_width() + 16, img.get_height() + 8), 2)
            surf.blit(img, (x, y))
            if on:
                glow(surf, col, (x + img.get_width() // 2, y + 10), 60, 60)


# ---------------------------------------------------------------- vehicles
class FlyingCar:
    def __init__(self, rng):
        self.rng = rng
        self.reset(initial=True)

    def reset(self, initial=False):
        r = self.rng
        self.lane = r.choice([150, 200, 250, 300])
        self.dir = 1 if self.lane in (150, 250) else -1
        self.speed = r.uniform(140, 260) * self.dir
        self.factor = r.choice([0.45, 0.6, 0.75])
        self.x = r.uniform(0, WORLD_W) if initial else (-200 if self.dir > 0 else WORLD_W * 0.8 + W)
        self.body = r.choice([(70, 70, 90), (30, 30, 45), (110, 20, 60), (20, 60, 90)])
        self.light = r.choice(NEON[:2] + [(255, 255, 255)])
        self.y_phase = r.uniform(0, 6.28)

    def update(self, dt):
        self.x += self.speed * dt
        if self.x > WORLD_W * self.factor + W + 300 or self.x < -300:
            self.reset()

    def draw(self, surf, cam_x, t):
        sx = self.x - cam_x * self.factor
        if sx < -120 or sx > W + 120:
            return
        y = self.lane + math.sin(t * 2 + self.y_phase) * 3
        scale = self.factor
        w, h = int(90 * scale), int(22 * scale)
        rect = pygame.Rect(int(sx), int(y), w, h)
        pygame.draw.rect(surf, self.body, rect, border_radius=int(9 * scale))
        pygame.draw.rect(surf, (140, 220, 255), (rect.x + w * 0.3, rect.y - h * 0.4, w * 0.35, h * 0.55),
                         border_radius=4)
        front = rect.right if self.dir > 0 else rect.left
        back = rect.left if self.dir > 0 else rect.right
        glow(surf, (255, 255, 230), (front, rect.centery), int(26 * scale), 140)
        glow(surf, (255, 30, 60), (back, rect.centery), int(18 * scale), 160)
        glow(surf, self.light, (rect.centerx, rect.bottom + 2), int(30 * scale), 90)   # thruster


class StreetCar:
    def __init__(self, rng, x, lane):
        self.x = x
        self.lane = lane
        self.dir = 1 if lane == 0 else -1
        self.speed = rng.uniform(160, 300) * self.dir
        self.kind = rng.choice(["car", "car", "bike"])
        self.body = rng.choice([(40, 40, 55), (90, 10, 40), (15, 50, 70), (60, 60, 20)])
        self.under = rng.choice(NEON)

    def update(self, dt):
        self.x += self.speed * dt
        if self.x > WORLD_W + 200:
            self.x = -200
        if self.x < -200:
            self.x = WORLD_W + 200

    def draw(self, surf, cam_x, t):
        sx = self.x - cam_x
        if sx < -200 or sx > W + 200:
            return
        base = ROAD_Y + 40 + self.lane * 46
        if self.kind == "bike":
            w, h = 70, 18
            pygame.draw.rect(surf, self.body, (sx, base - h, w, h), border_radius=8)
            pygame.draw.circle(surf, (20, 20, 20), (int(sx + 12), base), 11)
            pygame.draw.circle(surf, (20, 20, 20), (int(sx + w - 12), base), 11)
            pygame.draw.circle(surf, self.under, (int(sx + 12), base), 11, 2)
            pygame.draw.circle(surf, self.under, (int(sx + w - 12), base), 11, 2)
            pygame.draw.rect(surf, (25, 25, 35), (sx + 26, base - h - 18, 14, 20), border_radius=5)   # rider
            pygame.draw.rect(surf, self.under, (sx + 28, base - h - 16, 10, 4))                     # visor
        else:
            w, h = 150, 34
            pygame.draw.rect(surf, self.body, (sx, base - h, w, h), border_radius=10)
            pygame.draw.polygon(surf, (120, 200, 240), [(sx + 40, base - h), (sx + 60, base - h - 18),
                                                         (sx + 104, base - h - 18), (sx + 118, base - h)])
            for wx in (sx + 30, sx + w - 30):
                pygame.draw.circle(surf, (15, 15, 15), (int(wx), base), 14)
                pygame.draw.circle(surf, (90, 90, 100), (int(wx), base), 6)
        front = sx + w if self.dir > 0 else sx
        back = sx if self.dir > 0 else sx + w
        glow(surf, self.under, (int(sx + w / 2), base + 6), 50, 110)
        glow(surf, (255, 255, 220), (int(front), base - 16), 30, 150)
        glow(surf, (255, 20, 50), (int(back), base - 16), 20, 160)


# ---------------------------------------------------------------- people
class Person:
    def __init__(self, rng, x=None, player=False):
        self.player = player
        self.x = x if x is not None else rng.uniform(0, WORLD_W)
        self.y = GROUND_Y + rng.randint(8, 34) if not player else GROUND_Y + 22
        self.speed = 0 if player else rng.uniform(30, 70) * rng.choice([-1, 1])
        self.coat = rng.choice([(25, 25, 35), (50, 15, 45), (15, 35, 50), (40, 40, 40), (60, 20, 20)])
        self.trim = (0, 240, 255) if player else rng.choice(NEON)
        self.hair = rng.choice([(255, 40, 170), (0, 240, 255), (240, 240, 240), (20, 20, 20), (250, 230, 40)])
        self.outfit = rng.choice(["jacket", "coat", "suit"])
        self.visor = player or rng.random() < 0.6
        self.phase = rng.uniform(0, 6.28)
        self.facing = 1

    def update(self, dt, move=0):
        if self.player:
            self.speed = move * 220
        self.x += self.speed * dt
        if self.speed:
            self.facing = 1 if self.speed > 0 else -1
            self.phase += abs(self.speed) * dt * 0.12
        if not self.player:
            if self.x > WORLD_W:
                self.x = 0
            if self.x < 0:
                self.x = WORLD_W
        self.x = max(20, min(WORLD_W - 20, self.x))

    def draw(self, surf, cam_x, t):
        sx = int(self.x - cam_x)
        if sx < -40 or sx > W + 40:
            return
        y = int(self.y)
        s = 1.25 if self.player else 1.0
        swing = math.sin(self.phase) * 7 * s if self.speed else 0
        leg = int(22 * s)
        # legs
        pygame.draw.line(surf, (20, 20, 28), (sx, y - leg), (sx + swing, y), int(5 * s))
        pygame.draw.line(surf, (20, 20, 28), (sx, y - leg), (sx - swing, y), int(5 * s))
        # body
        body_h = int(30 * s)
        body = pygame.Rect(sx - int(9 * s), y - leg - body_h, int(18 * s), body_h)
        if self.outfit == "coat":
            pygame.draw.polygon(surf, self.coat, [(body.left - 3, body.bottom + 8), (body.left, body.top),
                                                 (body.right, body.top), (body.right + 3, body.bottom + 8)])
        pygame.draw.rect(surf, self.coat, body, border_radius=4)
        # glowing trim on the outfit
        pygame.draw.line(surf, self.trim, (body.centerx, body.top + 3), (body.centerx, body.bottom - 2), 2)
        if self.outfit != "suit":
            pygame.draw.line(surf, self.trim, (body.left, body.top + 6), (body.right, body.top + 6), 2)
        else:
            pygame.draw.rect(surf, self.trim, body, 1, border_radius=4)
        # arms
        pygame.draw.line(surf, self.coat, (body.left, body.top + 4), (body.left - 2 - swing * 0.5, body.bottom), int(4 * s))
        pygame.draw.line(surf, self.coat, (body.right, body.top + 4), (body.right + 2 + swing * 0.5, body.bottom), int(4 * s))
        # head and hair
        head = (sx, body.top - int(9 * s))
        pygame.draw.circle(surf, (200, 160, 140), head, int(8 * s))
        pygame.draw.arc(surf, self.hair, (head[0] - 9 * s, head[1] - 10 * s, 18 * s, 14 * s), 0, math.pi, int(4 * s))
        if self.visor:
            vx = head[0] - int(7 * s) if self.facing < 0 else head[0] - int(2 * s)
            pygame.draw.rect(surf, self.trim, (vx, head[1] - 2, int(9 * s), int(4 * s)))
        glow(surf, self.trim, (sx, body.centery), int(24 * s), 70)
        if self.player:
            tag = FONT_SMALL.render("YOU", True, (0, 240, 255))
            surf.blit(tag, (sx - tag.get_width() // 2, body.top - int(36 * s)))


# ---------------------------------------------------------------- street
class Street:
    def __init__(self, rng):
        self.lamps = list(range(150, WORLD_W, 340))
        self.lamp_cols = [rng.choice(NEON[:2] + [(255, 200, 120)]) for _ in self.lamps]
        self.holo = [(x, rng.choice(SIGN_WORDS), rng.choice(NEON)) for x in range(600, WORLD_W, 1100)]

    def draw_back(self, surf, cam_x, t):
        # sidewalk and road
        pygame.draw.rect(surf, (22, 18, 34), (0, GROUND_Y, W, ROAD_Y - GROUND_Y))
        pygame.draw.line(surf, (255, 40, 170), (0, GROUND_Y), (W, GROUND_Y), 2)
        pygame.draw.rect(surf, (12, 10, 20), (0, ROAD_Y, W, H - ROAD_Y))
        pygame.draw.line(surf, (60, 50, 80), (0, ROAD_Y), (W, ROAD_Y), 3)
        dash_off = -(cam_x % 80)
        mid = ROAD_Y + 58
        for x in range(int(dash_off), W, 80):
            pygame.draw.rect(surf, (250, 230, 40), (x, mid, 40, 3))
        # holographic billboards on poles
        for x, word, col in self.holo:
            sx = x - cam_x
            if -300 < sx < W + 300:
                pygame.draw.rect(surf, (40, 40, 55), (sx + 96, GROUND_Y - 150, 8, 150))
                a = 0.75 + 0.25 * math.sin(t * 3 + x)
                img = FONT_HOLO.render(word, True, lerp((0, 0, 0), col, a))
                panel = pygame.Rect(sx, GROUND_Y - 250, max(200, img.get_width() + 30), 90)
                pygame.draw.rect(surf, lerp((0, 0, 0), col, 0.15), panel)
                pygame.draw.rect(surf, col, panel, 2)
                surf.blit(img, (panel.centerx - img.get_width() // 2, panel.centery - img.get_height() // 2))
                for sy in range(panel.top, panel.bottom, 4):    # scanlines
                    pygame.draw.line(surf, (0, 0, 0), (panel.left, sy), (panel.right, sy))
                glow(surf, col, panel.center, 140, 40)

    def draw_lamps(self, surf, cam_x):
        for x, col in zip(self.lamps, self.lamp_cols):
            sx = x - cam_x
            if -60 < sx < W + 60:
                pygame.draw.line(surf, (50, 50, 65), (sx, GROUND_Y + 4), (sx, GROUND_Y - 130), 4)
                pygame.draw.line(surf, (50, 50, 65), (sx, GROUND_Y - 130), (sx + 30, GROUND_Y - 130), 4)
                pygame.draw.rect(surf, col, (sx + 22, GROUND_Y - 128, 18, 5))
                glow(surf, col, (int(sx + 31), GROUND_Y - 120), 90, 90)


class Rain:
    def __init__(self, rng, n=260):
        self.drops = [[rng.uniform(0, W), rng.uniform(0, H), rng.uniform(500, 900)] for _ in range(n)]
        self.rng = rng

    def update(self, dt):
        for d in self.drops:
            d[1] += d[2] * dt
            d[0] -= d[2] * dt * 0.15
            if d[1] > H:
                d[1] = self.rng.uniform(-40, 0)
                d[0] = self.rng.uniform(0, W + 100)

    def draw(self, surf):
        for x, y, v in self.drops:
            pygame.draw.line(surf, (120, 140, 200), (x, y), (x - v * 0.012, y + v * 0.025), 1)


# ---------------------------------------------------------------- world
def make_sky():
    sky = pygame.Surface((W, H))
    for y in range(H):
        pygame.draw.line(sky, lerp(SKY_TOP, SKY_BOTTOM, min(1, y / GROUND_Y)), (0, y), (W, y))
    # haze moon
    glow(sky, (255, 60, 160), (980, 140), 220, 60)
    pygame.draw.circle(sky, (255, 190, 220), (980, 140), 46)
    return sky


class NeonCity:
    def __init__(self, seed=7):
        rng = random.Random(seed)
        self.sky = make_sky()
        self.skyline = Skyline(rng)
        self.street = Street(rng)
        self.flyers = [FlyingCar(rng) for _ in range(16)]
        self.cars = [StreetCar(rng, rng.uniform(0, WORLD_W), lane) for lane in (0, 1) for _ in range(5)]
        self.people = [Person(rng) for _ in range(40)]
        self.player = Person(rng, x=W / 2, player=True)
        self.rain = Rain(rng)
        self.cam_x = 0.0
        self.t = 0.0

    def update(self, dt, move):
        self.t += dt
        for f in self.flyers:
            f.update(dt)
        for c in self.cars:
            c.update(dt)
        for p in self.people:
            p.update(dt)
        self.player.update(dt, move)
        target = self.player.x - W / 2
        self.cam_x += (target - self.cam_x) * min(1, dt * 5)
        self.cam_x = max(0, min(WORLD_W - W, self.cam_x))
        self.rain.update(dt)

    def draw(self, surf, fps=None):
        surf.blit(self.sky, (0, 0))
        far_flyers = [f for f in self.flyers if f.factor < 0.75]
        near_flyers = [f for f in self.flyers if f.factor >= 0.75]
        for f in far_flyers:
            f.draw(surf, self.cam_x, self.t)
        self.skyline.draw(surf, self.cam_x, self.t)
        for f in near_flyers:
            f.draw(surf, self.cam_x, self.t)
        self.street.draw_back(surf, self.cam_x, self.t)
        self.street.draw_lamps(surf, self.cam_x)
        for p in sorted(self.people + [self.player], key=lambda p: p.y):
            p.draw(surf, self.cam_x, self.t)
        for c in sorted(self.cars, key=lambda c: c.lane):
            c.draw(surf, self.cam_x, self.t)
        # wet-road reflection of the upper scene
        refl = pygame.transform.flip(surf.subsurface((0, ROAD_Y - 120, W, 120)), False, True)
        refl.set_alpha(45)
        surf.blit(refl, (0, ROAD_Y + 4))
        self.rain.draw(surf)
        # HUD
        title = FONT_HUD.render("NEON DISTRICT", True, (0, 240, 255))
        surf.blit(title, (20, 16))
        hint = FONT_SMALL.render("A/D or arrows to walk   ESC to quit", True, (200, 180, 230))
        surf.blit(hint, (22, 52))
        if fps is not None:
            surf.blit(FONT_SMALL.render(f"{fps:.0f} fps", True, (120, 120, 140)), (W - 80, 16))


def load_fonts():
    global FONT_SIGN, FONT_SIGN_V, FONT_HOLO, FONT_HUD, FONT_SMALL
    FONT_SIGN = pygame.font.SysFont("consolas,couriernew,monospace", 18, bold=True)
    FONT_SIGN_V = pygame.font.SysFont("consolas,couriernew,monospace", 20, bold=True)
    FONT_HOLO = pygame.font.SysFont("consolas,couriernew,monospace", 34, bold=True)
    FONT_HUD = pygame.font.SysFont("consolas,couriernew,monospace", 28, bold=True)
    FONT_SMALL = pygame.font.SysFont("consolas,couriernew,monospace", 15)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--screenshot", help="render a few seconds headless and save a PNG here")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    if args.screenshot:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    pygame.init()
    load_fonts()
    screen = pygame.display.set_mode((W, H))
    pygame.display.set_caption("Neon City")
    city = NeonCity(args.seed)

    if args.screenshot:
        for i in range(180):                    # 3 s of simulated time, walking right
            city.update(1 / FPS, move=1 if i > 30 else 0)
        city.draw(screen)
        pygame.image.save(screen, args.screenshot)
        print("saved", args.screenshot)
        pygame.quit()
        return

    clock = pygame.time.Clock()
    running = True
    while running:
        dt = clock.tick(FPS) / 1000
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                running = False
        keys = pygame.key.get_pressed()
        move = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
        city.update(dt, move)
        city.draw(screen, clock.get_fps())
        pygame.display.flip()
    pygame.quit()


if __name__ == "__main__":
    main()
