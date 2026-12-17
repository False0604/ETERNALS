"""Procedural textures for Neon City, made with numpy inside Blender.

Called by build_city.py. Writes PNGs to blender/textures/ once; later runs reuse them.
Everything is generated, so there are no third-party images in the repo.
"""
import os

import numpy as np

S = 512


def _blur(a, r=2, n=2):
    for _ in range(n):
        a = sum(np.roll(a, k, 0) for k in range(-r, r + 1)) / (2 * r + 1)
        a = sum(np.roll(a, k, 1) for k in range(-r, r + 1)) / (2 * r + 1)
    return a


def noise(rng, octaves=(8, 16, 32, 64, 128), size=S):
    out = np.zeros((size, size))
    amp = 1.0
    for o in octaves:
        g = rng.random((o, o))
        up = np.kron(g, np.ones((size // o, size // o)))
        out += _blur(up, max(1, size // o // 2), 1) * amp
        amp *= 0.55
    out -= out.min()
    return out / out.max()


def rgb(a):
    return np.clip(a, 0, 1)


def concrete(rng):
    n = noise(rng)
    base = 0.13 + 0.10 * n
    # rain streaks: random columns that darken toward the bottom
    streak = np.zeros((S, S))
    for _ in range(70):
        x = rng.integers(0, S)
        w = rng.integers(2, 7)
        top = rng.integers(0, S // 2)
        length = rng.integers(S // 6, S // 2)
        col = np.linspace(0, 1, length) * rng.uniform(0.04, 0.10)
        streak[top:top + length, x:x + w] += col[: S - top, None][: min(length, S - top)]
    base = base - streak
    img = np.stack([base * 0.95, base * 0.95, base * 1.08], -1)
    return rgb(img)


def windows(rng, cols=8, rows=8):
    """Facade atlas: base colour (frames + glass) and emission (lit windows only).
    One tile covers 8 floors x 8 bays. The game maps one tile to 24 m."""
    base = np.zeros((S, S, 3))
    emit = np.zeros((S, S, 3))
    cw, ch = S // cols, S // rows
    frame = concrete(rng) * 0.9
    base[:] = frame
    warm, white = np.array([1.0, 0.66, 0.36]), np.array([0.85, 0.9, 1.0])
    palette = [(warm, 0.48), (white, 0.22), (np.array([0.2, 0.9, 1.0]), 0.1),
               (np.array([1.0, 0.25, 0.6]), 0.1), (np.array([0.4, 1.0, 0.5]), 0.05), (np.array([1.0, 0.2, 0.15]), 0.05)]
    cols_p = [p[0] for p in palette]
    weights = np.array([p[1] for p in palette])
    for r in range(rows):
        for c in range(cols):
            y0, x0 = r * ch + 8, c * cw + 6
            y1, x1 = (r + 1) * ch - 14, (c + 1) * cw - 6
            h, w = y1 - y0, x1 - x0
            grad = np.linspace(0.0, 1.0, h)[:, None, None]
            if rng.random() < 0.42:
                col = cols_p[rng.choice(len(cols_p), p=weights / weights.sum())]
                inten = rng.uniform(0.45, 1.0)
                pane = col * inten * (0.75 + 0.25 * grad)
                # blinds or curtains on some windows
                if rng.random() < 0.45:
                    stripes = (np.arange(h) // 3 % 2)[:, None, None]
                    pane = pane * (0.55 + 0.45 * stripes)
                if rng.random() < 0.15:     # someone standing at the window
                    sx = rng.integers(w // 4, w // 2)
                    pane[h // 3:, sx:sx + w // 5] *= 0.15
                base[y0:y1, x0:x1] = pane * 0.6
                emit[y0:y1, x0:x1] = pane
            else:
                glass = np.array([0.05, 0.07, 0.10]) + np.array([0.06, 0.05, 0.10]) * (1 - grad)
                base[y0:y1, x0:x1] = glass
            # sill
            base[y1:y1 + 3, x0 - 2:x1 + 2] = 0.30
    return rgb(base), rgb(emit)


def metal(rng):
    n = noise(rng, (16, 32, 64, 128))
    base = 0.16 + 0.08 * n
    img = np.stack([base, base * 1.02, base * 1.08], -1)
    for k in range(0, S, 128):                      # panel seams
        img[k:k + 2, :] *= 0.4
        img[:, k:k + 2] *= 0.4
    for k in range(0, S, 64):                       # rivets
        img[k + 6:k + 9, ::32] = 0.35
    rust = (noise(rng, (8, 32, 64)) > 0.72)[..., None]
    img = np.where(rust, img * np.array([1.5, 0.85, 0.55]), img)
    return rgb(img)


def asphalt(rng):
    n = noise(rng, (32, 64, 128, 256))
    base = 0.05 + 0.06 * n
    speck = (rng.random((S, S)) > 0.985) * 0.08
    img = np.stack([base + speck, base + speck, base * 1.15 + speck], -1)
    return rgb(img)


def pavement(rng):
    n = noise(rng, (16, 64, 128))
    base = 0.17 + 0.07 * n
    img = np.stack([base, base, base * 1.06], -1)
    for k in range(0, S, 64):
        img[k:k + 2, :] = 0.07
        img[:, k:k + 2] = 0.07
    return rgb(img)


def ad_screen(rng, hue):
    """Animated-looking advert panel: gradient with bars, used as emission."""
    y = np.linspace(0, 1, S)[:, None]
    x = np.linspace(0, 1, S)[None, :]
    a = np.array(hue)
    b = np.roll(a, 1)
    img = a * (1 - y[..., None]) + b * y[..., None] * 0.6
    bars = ((np.sin(x * 40 + y * 6) > 0.6) * 0.25)[..., None]
    scan = ((np.arange(S) % 4 == 0) * -0.15)[:, None, None]
    img = img * (0.6 + 0.4 * noise(rng, (4, 8, 16))[..., None]) + bars + scan
    return rgb(img)


def interior(rng):
    """Shop interior seen through glass: shelves and lamps, warm."""
    img = np.zeros((S, S, 3)) + np.array([0.35, 0.22, 0.12])
    for r in range(4):
        y = 120 + r * 90
        img[y:y + 10, 20:-20] = [0.12, 0.08, 0.05]
        for x in range(30, S - 40, 26):
            if rng.random() < 0.8:
                c = rng.random(3) * 0.6 + 0.2
                hh = rng.integers(20, 60)
                img[y - hh:y, x:x + 18] = c
    for x in range(60, S, 140):
        img[10:40, x - 20:x + 20] = [1.0, 0.85, 0.6]
    return rgb(img)


def save(img, path):
    import bpy
    h, w, _ = img.shape
    im = bpy.data.images.new(os.path.basename(path), w, h, alpha=False)
    rgba = np.concatenate([img[::-1], np.ones((h, w, 1))], -1).astype(np.float32)
    im.pixels.foreach_set(rgba.ravel())
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)


def build_all(out_dir, game_tex_dir):
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(game_tex_dir, exist_ok=True)
    rng = np.random.default_rng(42)
    jobs = {
        "concrete": lambda: concrete(rng),
        "metal": lambda: metal(rng),
        "interior": lambda: interior(rng),
        "ad_pink": lambda: ad_screen(rng, [1.0, 0.15, 0.55]),
        "ad_cyan": lambda: ad_screen(rng, [0.1, 0.85, 1.0]),
        "ad_amber": lambda: ad_screen(rng, [1.0, 0.6, 0.1]),
    }
    for name, fn in jobs.items():
        p = os.path.join(out_dir, name + ".png")
        if not os.path.exists(p):
            save(fn(), p)
    for i in range(3):
        pb, pe = os.path.join(out_dir, f"windows{i}.png"), os.path.join(out_dir, f"windows{i}_emit.png")
        if not os.path.exists(pb):
            b, e = windows(np.random.default_rng(100 + i))
            save(b, pb)
            save(e, pe)
    for name, fn in {"asphalt": asphalt, "pavement": pavement}.items():
        p = os.path.join(game_tex_dir, name + ".png")
        if not os.path.exists(p):
            save(fn(rng), p)
