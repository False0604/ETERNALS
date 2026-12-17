"""ETERNALS sound effects, synthesised with numpy (no recorded or downloaded audio).

    python tempo/env/audio/make_sfx.py      -> tempo/env/audio/wav/S_*.wav (48 kHz, 16-bit mono)
"""
import os
import wave

import numpy as np

SR = 48000
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wav")
rng = np.random.default_rng(7)


def t(sec):
    return np.arange(int(SR * sec)) / SR


def env(n, attack=0.002, decay=0.1, sec=None):
    x = np.arange(n) / SR
    a = np.clip(x / max(attack, 1e-4), 0, 1)
    return a * np.exp(-x / decay)


def noise(n):
    return rng.uniform(-1, 1, n)


def lowpass(x, k):
    """one-pole low pass, k in (0,1]: smaller is darker"""
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc += k * (v - acc)
        y[i] = acc
    return y


def sweep(f0, f1, sec):
    x = t(sec)
    f = np.linspace(f0, f1, len(x))
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def save(name, x, gain=0.9):
    os.makedirs(OUT, exist_ok=True)
    x = x / (np.max(np.abs(x)) + 1e-9) * gain
    with wave.open(os.path.join(OUT, name + ".wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def main():
    # player carbine: bright crack + electric zap tail
    n = int(SR * 0.22)
    crack = lowpass(noise(n), 0.5) * env(n, 0.001, 0.03)
    zap = sweep(1800, 300, 0.22) * env(n, 0.001, 0.06) * 0.6
    thump = np.sin(2 * np.pi * 90 * t(0.22)) * env(n, 0.001, 0.04)
    save("S_PlayerShot", crack + zap + thump)

    # enemy bolt: lower, buzzy
    n = int(SR * 0.3)
    buzz = np.sign(sweep(600, 180, 0.3)) * env(n, 0.003, 0.08) * 0.5
    save("S_EnemyShot", buzz + lowpass(noise(n), 0.2) * env(n, 0.001, 0.05))

    # hit marker: short metallic tick
    n = int(SR * 0.12)
    tick = (np.sin(2 * np.pi * 2400 * t(0.12)) + 0.5 * np.sin(2 * np.pi * 3700 * t(0.12))) * env(n, 0.0005, 0.02)
    save("S_HitMarker", tick, 0.6)

    # player hurt: dull thud with filtered noise
    n = int(SR * 0.35)
    save("S_PlayerHurt", np.sin(2 * np.pi * 70 * t(0.35)) * env(n, 0.002, 0.08) + lowpass(noise(n), 0.05) * env(n, 0.002, 0.12))

    # core collected: rising three-note chime with shimmer
    parts = []
    for f in (660, 880, 1320):
        x = t(0.18)
        parts.append((np.sin(2 * np.pi * f * x) + 0.3 * np.sin(2 * np.pi * f * 2.01 * x)) * env(len(x), 0.004, 0.12))
    tail = t(0.8)
    shimmer = np.sin(2 * np.pi * 1760 * tail) * np.sin(2 * np.pi * 6 * tail) * env(len(tail), 0.01, 0.35) * 0.5
    save("S_CoreCollected", np.concatenate(parts + [shimmer]))

    # ammo / health pickup: two quick blips
    a = np.sin(2 * np.pi * 900 * t(0.07)) * env(int(SR * 0.07), 0.001, 0.03)
    b = np.sin(2 * np.pi * 1350 * t(0.09)) * env(int(SR * 0.09), 0.001, 0.04)
    save("S_Pickup", np.concatenate([a, b]), 0.6)

    # explosion: low boom and crackle
    n = int(SR * 1.2)
    boom = np.sin(2 * np.pi * np.cumsum(np.linspace(120, 35, n)) / SR) * env(n, 0.002, 0.35)
    crackle = lowpass(noise(n), 0.15) * env(n, 0.001, 0.25)
    save("S_Explosion", boom + crackle * 0.8)

    # telegraph warning: rising tone
    n = int(SR * 0.6)
    save("S_Warning", sweep(300, 900, 0.6) * np.clip(t(0.6) / 0.05, 0, 1) * np.exp(-t(0.6) * 1.5), 0.5)

    # dash whoosh
    n = int(SR * 0.3)
    save("S_Dash", lowpass(noise(n), 0.3) * np.sin(np.pi * t(0.3) / 0.3), 0.5)

    # reload: two clicks and a charge hum
    c1 = lowpass(noise(int(SR * 0.04)), 0.6) * env(int(SR * 0.04), 0.0005, 0.01)
    gap = np.zeros(int(SR * 0.25))
    hum = sweep(200, 700, 0.5) * np.sin(np.pi * t(0.5) / 0.5) * 0.4
    save("S_Reload", np.concatenate([c1, gap, c1, gap * 0.4, hum]), 0.6)

    # enemy death: falling servo + crunch
    n = int(SR * 0.8)
    save("S_EnemyDeath", sweep(900, 80, 0.8) * env(n, 0.002, 0.3) * 0.6 + lowpass(noise(n), 0.25) * env(n, 0.001, 0.15))

    # boss stinger: deep drone with a dissonant fifth
    x = t(3.0)
    drone = (np.sin(2 * np.pi * 55 * x) + 0.6 * np.sin(2 * np.pi * 82.4 * x) + 0.3 * np.sin(2 * np.pi * 116.5 * x))
    drone *= np.clip(x / 0.3, 0, 1) * np.exp(-x * 0.8)
    save("S_BossStinger", drone + lowpass(noise(len(x)), 0.02) * np.exp(-x * 1.2) * 0.8)

    # exit open: wide rising chord
    x = t(1.5)
    chord = sum(np.sin(2 * np.pi * f * x) for f in (440, 554, 659, 880)) * np.clip(x / 0.2, 0, 1) * np.exp(-x * 1.4)
    save("S_ExitOpen", chord, 0.6)
    print("wrote", sorted(os.listdir(OUT)))


if __name__ == "__main__":
    main()
