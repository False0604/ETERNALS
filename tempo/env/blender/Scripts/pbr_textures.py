"""PBR texture sets for the ETERNALS street kit, generated with numpy.

Every map is made here from code, so there are no third-party images in the repo.
All tiling maps wrap seamlessly (noise is built in frequency space, filters wrap).

Run inside Blender (or any Python with numpy):
    blender -b --factory-startup -P Scripts/pbr_textures.py            (missing sets only)
    blender -b --factory-startup -P Scripts/pbr_textures.py -- --force (rebuild all)

Output: Textures/<Set>/T_<Set>_<Map>.png
    BC   base colour, sRGB (RGBA for decals and road paint, alpha = coverage)
    ORM  linear: R ambient occlusion, G roughness, B metallic (Unreal packing)
    N    tangent-space normal, OpenGL convention (green = +V). Unreal import flips green.
    H    height, linear greyscale, only for sets that use it
    E    emissive mask/colour, sRGB, only for sets that emit

Coverage (metres per tile) is fixed per set in SETS so texel density is predictable.
"""
import math
import os
import struct
import sys
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TEX_DIR = os.path.join(os.path.dirname(HERE), "Textures")
S = 1024


# ------------------------------------------------------------------ io
def write_png(path, img):
    """8-bit PNG writer (L, RGB or RGBA) so texture generation needs nothing but numpy."""
    a = np.clip(np.asarray(img, dtype=np.float64), 0, 1)
    if a.ndim == 2:
        a = a[..., None]
    h, w, c = a.shape
    data = (a * 255 + 0.5).astype(np.uint8)
    ctype = {1: 0, 3: 2, 4: 6}[c]
    raw = b"".join(b"\x00" + data[y].tobytes() for y in range(h))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(raw, 7)))
        f.write(chunk(b"IEND", b""))


# ------------------------------------------------------------------ tileable signal tools
def _freq(h, w):
    fy = np.fft.fftfreq(h)[:, None] * h
    fx = np.fft.fftfreq(w)[None, :] * w
    return fx, fy


def spectral(rng, beta=2.0, fmin=1.0, fmax=None, shape=(S, S), aniso=(1.0, 1.0)):
    """Fractal noise with a 1/f^beta power spectrum. Wraps on both axes. Returns 0..1."""
    h, w = shape
    fx, fy = _freq(h, w)
    k = np.sqrt((fx * aniso[0]) ** 2 + (fy * aniso[1]) ** 2)
    amp = np.zeros_like(k)
    band = k >= fmin
    if fmax:
        band &= k <= fmax
    amp[band] = k[band] ** (-beta / 2)
    out = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal(shape)) * amp))
    out -= out.min()
    return out / max(out.max(), 1e-9)


def blur(a, sx, sy=None):
    """Gaussian blur in frequency space (wraps). sx, sy in pixels."""
    sy = sx if sy is None else sy
    h, w = a.shape
    fx, fy = _freq(h, w)
    g = np.exp(-2 * math.pi ** 2 * ((fx / w * sx) ** 2 + (fy / h * sy) ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def normal_from_height(h, strength):
    """OpenGL tangent normal. h is 0..1, strength scales the slope."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    dy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) * 0.5      # image rows go down, V goes up
    nx, ny, nz = -dx * strength, -dy * strength, np.ones_like(h)
    ln = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)
    return np.stack([nx / ln, ny / ln, nz / ln], -1) * 0.5 + 0.5


def ao_from_height(h, radius=6, amount=2.5):
    cav = np.clip(blur(h, radius) - h, 0, None)
    return np.clip(1 - cav * amount, 0, 1)


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def tint(v, rgb):
    return v[..., None] * np.array(rgb)[None, None, :]


def disc_mask(shape, pts, radii, soft=1.0):
    """Union of soft discs, wrapping at the edges."""
    h, w = shape
    m = np.zeros(shape)
    yy, xx = np.mgrid[0:h, 0:w]
    for (px, py), r in zip(pts, radii):
        dx = (xx - px + w / 2) % w - w / 2
        dy = (yy - py + h / 2) % h - h / 2
        d = np.sqrt(dx * dx + dy * dy)
        m = np.maximum(m, 1 - smoothstep(r - soft, r + soft, d))
    return m


def orm(ao, rough, metal):
    return np.stack([ao, rough, metal if np.ndim(metal) else np.full_like(ao, metal)], -1)


# ------------------------------------------------------------------ material sets
def concrete(rng):
    """Cast-in-place concrete, 2.4 m tile: two 1.2 m formwork panels each way, tie holes, pores."""
    n1 = spectral(rng, 2.4)
    n2 = spectral(rng, 1.0, fmin=40)
    stains = spectral(rng, 3.0, fmax=12)
    pores = blur((rng.random((S, S)) > 0.9965).astype(float), 0.8)
    pores = np.clip(pores / max(pores.max(), 1e-6), 0, 1)
    height = 0.5 + 0.18 * n1 + 0.08 * n2 - 0.45 * pores
    yy, xx = np.mgrid[0:S, 0:S]
    seam = np.zeros((S, S))
    for k in (0, S // 2):
        seam = np.maximum(seam, 1 - smoothstep(0.6, 1.8, np.minimum(np.abs(xx - k), S - np.abs(xx - k))))
        seam = np.maximum(seam, 1 - smoothstep(0.6, 1.8, np.minimum(np.abs(yy - k), S - np.abs(yy - k))))
    ties = [(x, y) for x in (S * 0.125, S * 0.375, S * 0.625, S * 0.875) for y in (S * 0.17, S * 0.33, S * 0.67, S * 0.83)]
    ties = [p for i, p in enumerate(ties) if i % 2 == 0]
    holes = disc_mask((S, S), ties, [5.0] * len(ties), soft=1.2)
    height = height - 0.12 * seam - 0.5 * holes
    v = 0.47 + 0.07 * (n1 - 0.5) + 0.03 * (n2 - 0.5) - 0.10 * (stains - 0.5) - 0.12 * pores - 0.10 * holes - 0.05 * seam
    bc = tint(v, (1.0, 0.985, 0.955))
    rough = np.clip(0.86 + 0.08 * n2 - 0.06 * (stains - 0.5), 0, 1)
    ao = ao_from_height(height, 4, 3.0)
    return {"BC": bc, "ORM": orm(ao, rough, 0.0), "N": normal_from_height(height, 6.0), "H": height}


def asphalt(rng):
    """Worn asphalt, 4 m tile: bitumen binder, exposed aggregate, two sealed cracks."""
    base = spectral(rng, 2.0)
    fine = spectral(rng, 0.6, fmin=120)
    agg = smoothstep(0.62, 0.70, spectral(rng, 0.9, fmin=90))
    agg2 = smoothstep(0.66, 0.74, spectral(rng, 0.9, fmin=60)) * 0.6
    stone = np.clip(agg + agg2, 0, 1)
    tone = rng.random((S, S))
    height = 0.45 + 0.25 * stone + 0.08 * fine + 0.1 * base
    crack = np.zeros((S, S))
    for _ in range(1):
        x, y = rng.uniform(0, S), rng.uniform(0, S)
        ang = rng.uniform(0, math.tau)
        for _ in range(1400):
            ang += rng.normal(0, 0.07)
            x, y = (x + math.cos(ang)) % S, (y + math.sin(ang)) % S
            crack[int(y), int(x)] = 1
    crack = np.clip(blur(crack, 1.6) * 6, 0, 1)
    height -= 0.18 * crack
    v = 0.20 + 0.05 * (base - 0.5) + stone * (0.14 + 0.12 * tone) + 0.03 * fine
    v = v * (1 - 0.55 * crack)
    bc = tint(v, (1.0, 1.0, 1.04))
    rough = np.clip(0.82 - 0.14 * stone + 0.05 * fine - 0.25 * crack, 0, 1)
    ao = ao_from_height(height, 3, 2.0)
    return {"BC": bc, "ORM": orm(ao, rough, 0.0), "N": normal_from_height(height, 5.0), "H": height}


def paving(rng):
    """Precast concrete flags 600 x 600 mm, 2.4 m tile (4 x 4), 6 mm sand joints, gum, chipped corners."""
    cells = 4
    c = S // cells
    yy, xx = np.mgrid[0:S, 0:S]
    lx, ly = xx % c, yy % c
    ix, iy = xx // c, yy // c
    edge = np.minimum(np.minimum(lx, c - 1 - lx), np.minimum(ly, c - 1 - ly)).astype(float)
    joint = 1 - smoothstep(0.5, 2.0, edge)
    rnd = rng.random((cells, cells))
    tilt_x = rng.normal(0, 0.06, (cells, cells))
    tilt_y = rng.normal(0, 0.06, (cells, cells))
    slab_tone = (rnd[iy, ix] - 0.5) * 0.07
    slab_tilt = tilt_x[iy, ix] * (lx / c - 0.5) + tilt_y[iy, ix] * (ly / c - 0.5)
    fine = spectral(rng, 1.1, fmin=50)
    mid = spectral(rng, 2.2)
    grime = spectral(rng, 3.0, fmax=10)
    chips = np.zeros((S, S))
    for _ in range(9):
        cx, cy = rng.integers(0, cells, 2)
        corner = (cx * c + rng.choice([2, c - 3]), cy * c + rng.choice([2, c - 3]))
        chips = np.maximum(chips, disc_mask((S, S), [corner], [rng.uniform(5, 11)], 1.5))
    gum_pts = [(rng.uniform(0, S), rng.uniform(0, S)) for _ in range(14)]
    gum = disc_mask((S, S), gum_pts, list(rng.uniform(2.5, 5, len(gum_pts))), 0.8)
    height = 0.6 + slab_tilt + 0.05 * fine + 0.05 * mid - 0.45 * joint - 0.25 * chips + 0.03 * gum
    v = 0.52 + slab_tone + 0.05 * (mid - 0.5) + 0.03 * (fine - 0.5) - 0.12 * (grime - 0.5)
    v = v - 0.28 * joint - 0.06 * chips
    v = v * (1 - 0.55 * gum)
    bc = tint(v, (1.0, 0.98, 0.95))
    rough = np.clip(0.8 + 0.08 * fine + 0.1 * joint - 0.2 * gum, 0, 1)
    ao = ao_from_height(height, 3, 2.5)
    return {"BC": bc, "ORM": orm(ao, rough, 0.0), "N": normal_from_height(height, 7.0), "H": height}


def granite(rng):
    """Sawn grey granite for kerbs, 1 m tile: black mica, white feldspar, grey quartz grains."""
    a = spectral(rng, 0.9, fmin=60)
    b = spectral(rng, 0.9, fmin=60)
    c = spectral(rng, 1.6)
    black = smoothstep(0.62, 0.66, a)
    white = smoothstep(0.64, 0.69, b) * (1 - black)
    v = 0.46 + 0.08 * (c - 0.5) - 0.33 * black + 0.25 * white
    bc = tint(v, (1.0, 1.0, 1.02))
    rough = np.clip(0.55 - 0.15 * black + 0.08 * (c - 0.5), 0, 1)
    height = 0.5 + 0.03 * a + 0.02 * c
    ao = ao_from_height(height, 2, 1.0)
    return {"BC": bc, "ORM": orm(ao, rough, 0.0), "N": normal_from_height(height, 2.0)}


def painted_steel(rng, paint_rgb):
    """Powder-coated steel, 1 m tile: chips to bare metal with rust halos, short scratches, dust."""
    chip_n = spectral(rng, 2.6)
    detail = spectral(rng, 1.0, fmin=80)
    chips = smoothstep(0.80, 0.815, chip_n + 0.04 * detail)
    halo = np.clip(smoothstep(0.74, 0.80, chip_n + 0.04 * detail) - chips, 0, 1)
    scratch = np.zeros((S, S))
    for _ in range(40):
        x, y = rng.uniform(0, S, 2)
        ang = rng.uniform(-0.4, 0.4) + rng.choice([0, math.pi / 2])
        ln = rng.uniform(15, 70)
        for t in np.linspace(0, ln, int(ln * 2)):
            scratch[int(y + math.sin(ang) * t) % S, int(x + math.cos(ang) * t) % S] = 1
    scratch = np.clip(blur(scratch, 0.6) * 3, 0, 1) * (1 - chips)
    dust = spectral(rng, 3.0, fmax=16)
    orange = spectral(rng, 1.4, fmin=6)
    paint = np.array(paint_rgb)[None, None, :] * (0.94 + 0.08 * orange[..., None]) * (1 - 0.12 * (dust[..., None] - 0.5))
    metal_c = np.array([0.42, 0.42, 0.43])[None, None, :] * (0.85 + 0.3 * detail[..., None])
    rust_c = np.array([0.30, 0.14, 0.06])[None, None, :] * (0.7 + 0.5 * detail[..., None])
    rusty = smoothstep(0.4, 0.7, detail)[..., None] * chips[..., None]
    bare = metal_c * (1 - rusty) + rust_c * rusty
    bc = paint * (1 - chips[..., None]) + bare * chips[..., None]
    bc = bc * (1 - halo[..., None] * 0.5) + rust_c * halo[..., None] * 0.5
    bc = bc * (1 - scratch[..., None]) + np.array([0.5, 0.5, 0.5]) * scratch[..., None]
    rough = 0.42 + 0.1 * (dust - 0.5) + 0.04 * detail
    rough = rough * (1 - chips) + (0.35 * (1 - rusty[..., 0]) + 0.85 * rusty[..., 0]) * chips
    rough = np.clip(rough + 0.25 * halo, 0, 1)
    metal = chips * (1 - rusty[..., 0]) + scratch * 0.8
    height = 0.6 - 0.25 * chips - 0.08 * scratch + 0.01 * orange
    ao = ao_from_height(height, 2, 1.5)
    return {"BC": bc, "ORM": orm(ao, rough, np.clip(metal, 0, 1)), "N": normal_from_height(height, 4.0)}


def brushed_metal(rng):
    """Brushed aluminium, 1 m tile, brushing along U. Stainless steel uses the same set with a tint."""
    streak = blur(rng.standard_normal((S, S)), 60, 0.6)
    streak = (streak - streak.min()) / (streak.max() - streak.min())
    fine = blur(rng.standard_normal((S, S)), 12, 0.4)
    fine = (fine - fine.min()) / (fine.max() - fine.min())
    smudge = spectral(rng, 3.0, fmax=10)
    v = 0.80 + 0.06 * (streak - 0.5) + 0.03 * (fine - 0.5) - 0.06 * (smudge - 0.5)
    bc = tint(v, (0.98, 0.99, 1.0))
    rough = np.clip(0.27 + 0.10 * (streak - 0.5) + 0.05 * (fine - 0.5) + 0.12 * smoothstep(0.6, 0.9, smudge), 0, 1)
    height = 0.5 + 0.06 * streak + 0.03 * fine
    return {"BC": bc, "ORM": orm(np.ones((S, S)), rough, 1.0), "N": normal_from_height(height, 3.0)}


def galvanised(rng):
    """Hot-dip galvanised steel (lamp poles), 1 m tile: spangle crystals, dull white bloom."""
    pts = rng.uniform(0, S, (260, 2))
    vals = rng.uniform(0, 1, 260)
    # nearest-seed (Voronoi) cells computed on a coarse grid then upsampled; wraps with an offset copy
    g = 256
    yy, xx = np.mgrid[0:g, 0:g] * (S / g)
    best = np.full((g, g), 1e9)
    cell = np.zeros((g, g))
    for (px, py), val in zip(pts, vals):
        dx = (xx - px + S / 2) % S - S / 2
        dy = (yy - py + S / 2) % S - S / 2
        d = dx * dx + dy * dy
        m = d < best
        best[m] = d[m]
        cell[m] = val
    cell = np.kron(cell, np.ones((S // g, S // g)))
    bloom = spectral(rng, 2.5, fmax=20)
    fine = spectral(rng, 0.8, fmin=100)
    v = 0.58 + 0.035 * (cell - 0.5) + 0.05 * smoothstep(0.55, 0.85, bloom) + 0.02 * fine
    bc = tint(v, (0.97, 0.99, 1.0))
    rough = np.clip(0.5 + 0.06 * (cell - 0.5) + 0.15 * smoothstep(0.55, 0.85, bloom), 0, 1)
    metal = np.clip(1 - 0.5 * smoothstep(0.6, 0.9, bloom), 0, 1)
    height = 0.5 + 0.02 * cell + 0.02 * fine
    return {"BC": bc, "ORM": orm(np.ones((S, S)), rough, metal), "N": normal_from_height(height, 2.0)}


def rubber(rng):
    fine = spectral(rng, 0.8, fmin=60)
    dust = spectral(rng, 3.0, fmax=10)
    v = 0.10 + 0.02 * fine + 0.05 * smoothstep(0.5, 0.9, dust)
    bc = tint(v, (1, 1, 1))
    rough = np.clip(0.82 + 0.08 * fine + 0.06 * dust, 0, 1)
    return {"BC": bc, "ORM": orm(np.ones((S, S)), rough, 0.0), "N": normal_from_height(fine, 2.5)}


def render_paint(rng):
    """Painted cement render, 2 m tile: sand texture, patch repairs in a slightly different paint, hairline cracks.
    Neutral light grey so the material instance tint sets the colour."""
    sand = spectral(rng, 0.7, fmin=80)
    mid = spectral(rng, 2.3)
    patches = smoothstep(0.58, 0.70, spectral(rng, 3.2, fmax=8))
    crack = np.zeros((S, S))
    for _ in range(3):
        x, y = rng.uniform(0, S, 2)
        ang = rng.uniform(0, math.tau)
        for _ in range(420):
            ang += rng.normal(0, 0.12)
            x, y = (x + math.cos(ang)) % S, (y + math.sin(ang)) % S
            crack[int(y), int(x)] = 1
    crack = np.clip(blur(crack, 0.7) * 4, 0, 1)
    height = 0.5 + 0.10 * sand + 0.05 * mid + 0.02 * patches - 0.15 * crack
    v = 0.74 + 0.03 * (mid - 0.5) + 0.02 * (sand - 0.5) + 0.015 * patches - 0.18 * crack
    bc = tint(v, (1.0, 0.99, 0.97))
    rough = np.clip(0.86 + 0.06 * sand - 0.04 * patches, 0, 1)
    ao = ao_from_height(height, 2, 2.0)
    return {"BC": bc, "ORM": orm(ao, rough, 0.0), "N": normal_from_height(height, 5.0)}


def mosaic_tile(rng):
    """Glazed 50 mm ceramic mosaic, common on older Hong Kong facades. 1 m tile = 20 x 20 tiles."""
    n = 20
    c = S / n
    yy, xx = np.mgrid[0:S, 0:S]
    lx, ly = xx % c, yy % c
    ix, iy = (xx // c).astype(int), (yy // c).astype(int)
    edge = np.minimum(np.minimum(lx, c - 1 - lx), np.minimum(ly, c - 1 - ly))
    grout = 1 - smoothstep(1.0, 2.6, edge)
    tone = rng.random((n, n))
    bevel = smoothstep(1.5, 6, edge)
    glaze = spectral(rng, 1.2, fmin=30)
    dirt = spectral(rng, 3.0, fmax=8)
    v_tile = 0.60 + 0.08 * (tone[iy % n, ix % n] - 0.5) + 0.02 * glaze
    tile_c = tint(v_tile, (0.82, 0.88, 0.86))
    grout_c = tint(0.42 + 0.1 * dirt, (1.0, 0.97, 0.92))
    bc = tile_c * (1 - grout[..., None]) + grout_c * grout[..., None]
    bc = bc * (1 - 0.15 * dirt[..., None])
    rough = np.clip(0.18 + 0.06 * glaze + 0.15 * dirt, 0, 1) * (1 - grout) + 0.9 * grout
    height = 0.4 + 0.5 * bevel * (1 - grout) + 0.02 * glaze
    ao = ao_from_height(height, 2, 1.5)
    return {"BC": bc, "ORM": orm(ao, rough, 0.0), "N": normal_from_height(height, 6.0), "H": height}


def cast_iron(rng):
    """Cast iron for gully grates and covers, 1 m tile: casting texture, rust, polished wear on top."""
    cast = spectral(rng, 1.3, fmin=20)
    rust = smoothstep(0.55, 0.8, spectral(rng, 2.4))
    v = 0.18 + 0.05 * cast
    base = tint(v, (1, 1, 1.02))
    rust_c = tint(0.22 + 0.08 * cast, (1.3, 0.6, 0.3))
    bc = base * (1 - rust[..., None]) + rust_c * rust[..., None]
    rough = np.clip(0.55 + 0.1 * cast + 0.3 * rust, 0, 1)
    metal = np.clip(0.85 - 0.85 * rust, 0, 1)
    height = 0.5 + 0.1 * cast
    return {"BC": bc, "ORM": orm(np.ones((S, S)), rough, metal), "N": normal_from_height(height, 4.0)}


def interior(rng):
    """Window interiors, 2 x 2 atlas (one room per quadrant). BC is the room, E is what lights it.
    Quadrants: 0 warm living room with curtain, 1 bedroom with blinds, 2 cool TV glow, 3 bare stairwell."""
    bc = np.zeros((S, S, 3))
    em = np.zeros((S, S, 3))
    q = S // 2
    yy, xx = np.mgrid[0:q, 0:q] / q
    rooms = [((0.55, 0.42, 0.30), (1.0, 0.72, 0.45), "curtain"), ((0.45, 0.40, 0.36), (1.0, 0.82, 0.62), "blinds"),
             ((0.25, 0.27, 0.32), (0.45, 0.75, 1.0), "tv"), ((0.50, 0.50, 0.48), (0.85, 0.9, 1.0), "bare")]
    for i, (wall, light, kind) in enumerate(rooms):
        oy, ox = (i // 2) * q, (i % 2) * q
        vign = 1 - 0.6 * ((xx - 0.5) ** 2 + (yy - 0.35) ** 2) * 2.5
        room = np.array(wall)[None, None, :] * vign[..., None]
        floor = (yy > 0.78)[..., None]
        room = np.where(floor, room * 0.45, room)
        lamp = np.exp(-(((xx - 0.6) / 0.25) ** 2 + ((yy - 0.15) / 0.2) ** 2))
        glow = np.array(light)[None, None, :] * (0.35 + 0.65 * lamp[..., None]) * vign[..., None]
        if kind == "curtain":
            folds = 0.75 + 0.25 * np.sin(xx * 60)
            cur = ((xx < 0.22) | (xx > 0.82))[..., None]
            room = np.where(cur, np.array([0.45, 0.12, 0.10]) * folds[..., None], room)
            glow = np.where(cur, glow * 0.35 * folds[..., None], glow)
            sofa = ((yy > 0.62) & (yy < 0.8) & (xx > 0.3) & (xx < 0.75))[..., None]
            room = np.where(sofa, room * 0.25, room)
            glow = np.where(sofa, glow * 0.1, glow)
        elif kind == "blinds":
            slats = ((yy * 40) % 1 < 0.55)[..., None]
            room = np.where(slats, np.array([0.7, 0.68, 0.62]), room)
            glow = np.where(slats, glow * 0.45, glow)
        elif kind == "tv":
            tv = ((yy > 0.42) & (yy < 0.62) & (xx > 0.25) & (xx < 0.6))
            glow = glow * 0.25
            glow[tv] = np.array([0.55, 0.85, 1.0]) * 1.6
            room[tv] = 0.05
        else:
            rail = ((np.abs(yy - (0.9 - xx * 0.6)) < 0.012))[..., None]
            room = np.where(rail, 0.08, room)
        bc[oy:oy + q, ox:ox + q] = np.clip(room, 0, 1)
        em[oy:oy + q, ox:ox + q] = np.clip(glow, 0, 1)
    return {"BC": bc, "E": em}


def diffuser(rng):
    """Lightbox acrylic face: brighter over each LED row, slightly dimmer at the frame. Greyscale emissive."""
    yy, xx = np.mgrid[0:S, 0:S] / S
    rows = 0.9 + 0.1 * np.cos(yy * math.tau * 6) ** 2
    frame = smoothstep(0.0, 0.06, np.minimum(np.minimum(xx, 1 - xx), np.minimum(yy, 1 - yy)))
    v = rows * (0.75 + 0.25 * frame) + 0.02 * spectral(rng, 2.0)
    return {"E": tint(np.clip(v, 0, 1), (1, 1, 1))}


def road_paint(rng):
    """Thermoplastic road marking, 1 m tile. Alpha carries wear, so it is used as a decal or masked mesh."""
    wear = spectral(rng, 2.0)
    fine = spectral(rng, 0.8, fmin=80)
    alpha = smoothstep(0.30, 0.38, wear + 0.15 * fine)
    v = 0.78 + 0.06 * (fine - 0.5) - 0.12 * smoothstep(0.6, 0.9, spectral(rng, 3.0, fmax=10))
    bc = np.concatenate([tint(v, (1.0, 0.99, 0.95)), alpha[..., None]], -1)
    rough = np.clip(0.55 + 0.15 * fine, 0, 1)
    height = 0.5 + 0.3 * alpha + 0.05 * fine
    return {"BC": bc, "ORM": orm(np.ones((S, S)), rough, 0.0), "N": normal_from_height(height, 3.0)}


def decal_streaks(rng):
    """Rain staining below sills and fixings. 4 x 1 atlas, each strip is one streak, alpha = coverage.
    Dark grey-brown, the colour of washed-down dirt on paint and concrete."""
    w, h = S, S // 2
    a = np.zeros((h, w))
    strip = w // 4
    for k in range(4):
        x0 = k * strip
        cols = np.zeros(strip)
        for _ in range(rng.integers(5, 9)):
            cx = rng.uniform(strip * 0.12, strip * 0.88)
            cols += np.exp(-((np.arange(strip) - cx) / rng.uniform(3, 12)) ** 2) * rng.uniform(0.4, 1.0)
        cols = np.clip(cols, 0, 1)
        length = rng.uniform(0.55, 0.95)
        yy = np.linspace(0, 1, h)[:, None]
        fade = np.clip(1 - yy / length, 0, 1) ** 1.6
        a[:, x0:x0 + strip] = cols[None, :] * fade
    noise = spectral(rng, 1.5, shape=(h, w))
    a = np.clip(a * (0.6 + 0.6 * noise), 0, 1) * 0.85
    edge = np.ones(w)
    for k in range(4):
        edge[k * strip:k * strip + 6] = np.linspace(0, 1, 6)
        edge[(k + 1) * strip - 6:(k + 1) * strip] = np.linspace(1, 0, 6)
    a *= edge[None, :]
    bc = np.concatenate([tint(np.full((h, w), 0.16), (1.0, 0.92, 0.82)), a[..., None]], -1)
    return {"BC": bc}


def decal_ground(rng):
    """Ground grime, 2 x 2 atlas: oil stain, tyre scuffs, gum cluster, drain silt fan."""
    q = S // 2
    out = np.zeros((S, S, 4))
    yy, xx = np.mgrid[0:q, 0:q] / q
    r = np.sqrt((xx - 0.5) ** 2 + (yy - 0.5) ** 2)
    n = spectral(rng, 1.8, shape=(q, q))
    oil = np.clip(1 - smoothstep(0.15, 0.45, r + 0.12 * (n - 0.5)), 0, 1) * 0.8
    tyre = np.zeros((q, q))
    for off in (0.32, 0.68):
        tyre += np.exp(-((xx - off - 0.05 * np.sin(yy * 4)) / 0.06) ** 2) * (0.5 + 0.5 * n)
    tyre = np.clip(tyre, 0, 1) * 0.55
    gum = disc_mask((q, q), [tuple(p) for p in rng.uniform(q * 0.15, q * 0.85, (30, 2))],
                    list(rng.uniform(3, 7, 30)), 1.0) * 0.9
    silt = np.clip(1 - smoothstep(0.1, 0.5, np.sqrt((xx - 0.5) ** 2 * 3 + (yy - 0.05) ** 2)), 0, 1)
    silt *= (0.5 + 0.5 * n) * 0.85
    layers = [(oil, (0.03, 0.03, 0.035)), (tyre, (0.05, 0.05, 0.05)), (gum, (0.12, 0.11, 0.10)), (silt, (0.20, 0.16, 0.11))]
    for i, (alpha, col) in enumerate(layers):
        oy, ox = (i // 2) * q, (i % 2) * q
        frame = smoothstep(0.0, 0.08, np.minimum(np.minimum(xx, 1 - xx), np.minimum(yy, 1 - yy)))
        out[oy:oy + q, ox:ox + q, :3] = col
        out[oy:oy + q, ox:ox + q, 3] = alpha * frame
    rough = np.full((S, S), 0.6)
    rough[:q, :q] = 0.15                          # oil reads glossy
    return {"BC": out, "ORM": orm(np.ones((S, S)), rough, 0.0)}


def macro_wetness(rng):
    """Large-scale wetness mask, 32 m tile, sampled in world space so it never lines up with the surface tiles.
    1 = standing water. Used by road, kerb and paving materials."""
    n = spectral(rng, 3.2, fmax=40)
    d = spectral(rng, 1.5, fmin=20)
    m = smoothstep(0.60, 0.68, n + 0.06 * (d - 0.5))
    damp = smoothstep(0.45, 0.65, n) * 0.5
    return {"M": np.maximum(m, damp)}


# coverage in metres per tile; maps to write
SETS = {
    "Concrete": (concrete, 2.4),
    "Asphalt": (asphalt, 4.0),
    "Paving": (paving, 2.4),
    "Granite": (granite, 1.0),
    "PaintedSteelAnthracite": (lambda r: painted_steel(r, (0.11, 0.12, 0.13)), 1.0),
    "PaintedSteelGreen": (lambda r: painted_steel(r, (0.20, 0.27, 0.23)), 1.0),
    "PaintedSteelWhite": (lambda r: painted_steel(r, (0.70, 0.70, 0.68)), 1.0),
    "BrushedMetal": (brushed_metal, 1.0),
    "Galvanised": (galvanised, 1.0),
    "Rubber": (rubber, 0.5),
    "Render": (render_paint, 2.0),
    "MosaicTile": (mosaic_tile, 1.0),
    "CastIron": (cast_iron, 1.0),
    "Interior": (interior, None),
    "Diffuser": (diffuser, None),
    "RoadPaint": (road_paint, 1.0),
    "DecalStreaks": (decal_streaks, None),
    "DecalGround": (decal_ground, None),
    "MacroWetness": (macro_wetness, 32.0),
}


def path_for(set_name, m):
    return os.path.join(TEX_DIR, set_name, f"T_{set_name}_{m}.png")


def build(force=False, only=None):
    for i, (name, (fn, _cov)) in enumerate(SETS.items()):
        if only and name not in only:
            continue
        if not force and os.path.exists(path_for(name, "BC" if name not in ("Diffuser", "MacroWetness") else
                                                     ("E" if name == "Diffuser" else "M"))):
            continue
        rng = np.random.default_rng(1000 + i)
        maps = fn(rng)
        for m, img in maps.items():
            write_png(path_for(name, m), img)
        print(f"textures: {name} -> {', '.join(maps)}")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    build(force="--force" in args, only=[a for a in args if not a.startswith("--")] or None)
