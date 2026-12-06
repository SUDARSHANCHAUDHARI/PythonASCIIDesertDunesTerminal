#!/usr/bin/env python3
"""ASCII desert dunes for the terminal (truecolor, no dependencies).

Run:       python3 desert_dunes.py [--time day|sunset|night] [--wind calm|breeze|sandstorm]
Snapshot:  python3 desert_dunes.py --at 20 [--time T] [--wind W]   (one plain-text frame)

Keys:  T time of day · W wind · C send a caravan · Space pause · R restart · Q/Esc quit
Mouse: click the sand for a gust of wind; near the crests it lifts plumes of sand off them.
Tip:   shrink the terminal font (Cmd -) for more detail; the desert scales to fit.

The simulation is a line-for-line port of the SIM-START ... SIM-END block in the three.js page
(ThreeJSASCIIDesertDunes/index.html). Keep the two in step. The view is WORLD_H units tall with y up from the
bottom edge; x runs across, and the dunes keep their size, so a wider view shows more of them.
"""
import argparse
import math
import os
import re
import select
import shutil
import sys
import time

try:
    import termios
    import tty
except ImportError:  # non-POSIX: run without keyboard or mouse controls
    termios = tty = None

# ---------- simulation (port of the page's SIM block) ----------
TAU = math.tau
TIMES = ["day", "sunset", "night"]
WIND_MODES = ["calm", "breeze", "sandstorm"]
WIND = {"calm": (1.2, 0.04, 0), "breeze": (4.5, 0.16, 160), "sandstorm": (13, 0.88, 900)}   # wind (units/s), haze, flying grains
WORLD_H, HORIZON = 60, 30
# Dune ridges, far to near: base height, crest height, wavelength, phase, depth scale, fade into the sky, share of the wind haze
LAYERS = (
    (28.5, 3.4, 47, 0.3, 0.4, 0.5, 1),
    (22.5, 7.5, 66, 0.72, 0.58, 0.3, 0.8),
    (12, 13, 92, 0.18, 0.8, 0.1, 0.55),
    (-3, 14, 118, 0.62, 1, 0, 0.3),
)
CREST = 0.72              # where the crest sits in each dune's wave: a long windward slope, then a steep lee face
RSTEP, RX0 = 0.1, -12     # ridge tables: one height every RSTEP units from RX0
NSTARS, MAX_DUST, MAX_GRAINS = 260, 900, 1600
PLUME_RATE, PLUME_MIN = 9, 0.7   # grains per second off the crests for each unit of wind above PLUME_MIN
GUST_GRAINS, GUST_T, GUST_R, GUST_RATE = 160, 3, 16, 60
CAR_LAYER, CAR_S, CAR_SPEED, GUIDE_GAP, CAMEL_GAP, CAMELS = 2, 1.15, 2.2, 6, 7.4, 5
CAR_LEN = (GUIDE_GAP + (CAMELS - 1) * CAMEL_GAP + 2.5) * CAR_S
CAR_FIRST, CAR_GAP = (6, 12), (40, 60)
RIDERS = (True, False, True, False, True)
SHIMMER = 0.45
# Colours for day, sunset and night; the scene blends them by the time-of-day weights.
SKY_T = ((0.1, 0.3, 0.62), (0.13, 0.08, 0.28), (0.008, 0.012, 0.04))
SKY_M = ((0.35, 0.55, 0.8), (0.62, 0.24, 0.3), (0.02, 0.03, 0.08))
SKY_H = ((0.78, 0.8, 0.74), (1.0, 0.58, 0.24), (0.05, 0.07, 0.13))
SAND_LIT = ((1.0, 0.78, 0.46), (1.0, 0.52, 0.22), (0.3, 0.37, 0.55))
SAND_SHADE = ((0.42, 0.25, 0.14), (0.2, 0.06, 0.09), (0.025, 0.035, 0.07))
LIGHT = ((-0.55, 0.83), (0.96, 0.28), (-0.5, 0.86))   # light direction: high sun, low sunset sun from the right, moon
HAZEC = ((0.82, 0.66, 0.46), (0.78, 0.42, 0.26), (0.08, 0.075, 0.1))
RIP = (0, 0, 2.3, 1.8)                               # ripple frequency on each layer (none on the far ones)
M32 = 0xFFFFFFFF


def imul(a, b):
    return (a * b) & M32


class Rng:
    """mulberry32, bit for bit the same as the page's rng()."""

    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        t = self.a
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self()


def hash2(x, y):
    h = (imul(x & M32, 374761393) + imul(y & M32, 668265263)) & M32
    h = imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & M32) / 4294967296


def vnoise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u, v = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a, b, c, d = hash2(xi, yi), hash2(xi + 1, yi), hash2(xi, yi + 1), hash2(xi + 1, yi + 1)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def ss(a, b, x):
    t = clamp((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def ridge(i, x):
    """The crest line of dune layer i at x: a long windward slope that rolls over into a sharp brink, then a steep lee
    face that eases out at its foot. Value noise varies the spacing and gives every dune its own height."""
    base, amp, lam, ph = LAYERS[i][:4]
    u0 = x / lam + ph
    u = u0 + 0.45 * vnoise(u0 * 0.7, i * 7.7 + 1.3)
    p = u - math.floor(u)
    if p < CREST:
        s = p / CREST
        prof = s * s * (3 - 2 * s) * (0.75 + 0.25 * s)
    else:
        prof = (1 - (p - CREST) / (1 - CREST)) ** 1.7
    return base + amp * (0.45 + 0.8 * vnoise(math.floor(u) * 0.83 + i * 5.3, i * 3.1)) * prof


def face_x(i, x, d):
    """Dunes seen from in front: the face d units below the skyline at x lines up with the skyline at face_x(i, x, d).
    The slant and bend change from dune to dune, so the crest lines and slip-face shadows run down the dune in curves."""
    lam = LAYERS[i][2]
    k, b = vnoise(x / lam * 1.3 + i * 4.1, i * 2.3), vnoise(x / lam * 0.9 + 17.3, i * 5.9 + 0.7)
    return x + d * (1.2 * k - 0.2) + 0.09 * d * d * (b - 0.5) + 2.6 * (math.sin(d * 0.22 + TAU * b) - math.sin(TAU * b))


def r_at(sim, i, x):
    """The same, read from the layer's table."""
    row, f = sim.R[i], (x - RX0) / RSTEP
    k = min(len(row) - 2, max(0, math.floor(f)))
    t = f - k
    return row[k] + (row[k + 1] - row[k]) * t


def tod_w(tod):
    return [max(0, 1 - abs(tod)), max(0, 1 - abs(tod - 1)), max(0, 1 - abs(tod - 2))]


def mix_w(cols, w):
    return [cols[0][0] * w[0] + cols[1][0] * w[1] + cols[2][0] * w[2], cols[0][1] * w[0] + cols[1][1] * w[1] + cols[2][1] * w[2],
            cols[0][2] * w[0] + cols[1][2] * w[1] + cols[2][2] * w[2]]


def shade_of(c, w):
    """A coloured thing in the current light: full colour by day, a dark warm silhouette at sunset, a dim blue one at night."""
    return [c[0] * (w[0] + 0.3 * w[1] + 0.1 * w[2]) + 0.03 * w[1], c[1] * (w[0] + 0.17 * w[1] + 0.12 * w[2]),
            c[2] * (w[0] + 0.15 * w[1] + 0.2 * w[2]) + 0.012 * w[2]]


def haze_col(sim):
    return mix_w(HAZEC, sim.w)


def fog(sim, c, k):
    h, f = haze_col(sim), sim.haze * k
    return [c[0] + (h[0] - c[0]) * f, c[1] + (h[1] - c[1]) * f, c[2] + (h[2] - c[2]) * f]


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def make_sim(aspect, seed=1, tday="day", wind="breeze"):
    Wu = WORLD_H * aspect
    sim = Obj(seed=seed, Wu=Wu, Hu=WORLD_H, t=0.0, r=Rng(seed * 977 + 13), time=tday, windMode=wind,
              tod=float(TIMES.index(tday)), w=None, wind=WIND[wind][0], haze=WIND[wind][1], dustN=WIND[wind][2], R=[],
              crests=[], stars=[], dust=[], grains=[], gusts=[], plumeAcc=0.0, car=None)
    sim.w = tod_w(sim.tod)
    r, n = sim.r, math.ceil((Wu - 2 * RX0) / RSTEP) + 1
    for i in range(len(LAYERS)):
        sim.R.append([ridge(i, RX0 + k * RSTEP) for k in range(n)])
    for i in range(len(LAYERS)):                       # the crests the wind can lift sand from: high points no nearer dune hides
        row = sim.R[i]
        for k in range(1, n - 1):
            x, h = RX0 + k * RSTEP, row[k]
            if x < 0 or x > Wu or not (h > row[k - 1] and h >= row[k + 1]) or h - LAYERS[i][0] < 0.3 * LAYERS[i][1]:
                continue
            seen = True
            for j in range(i + 1, len(LAYERS)):
                if h - 0.1 < sim.R[j][k]:
                    seen = False
            if seen:
                sim.crests.append((i, x, h))
    for _ in range(NSTARS):
        x = r() * Wu
        y = HORIZON + (WORLD_H - HORIZON) * math.sqrt(r())
        b = 0.25 + 0.75 * r() * r()
        ph = r() * TAU
        tw = r()
        top = -math.inf
        for i in range(len(LAYERS)):
            top = max(top, r_at(sim, i, x))
        sim.stars.append(Obj(x=x, y=y, b=b, ph=ph, tw=tw, hidden=y < top + 0.6))
    for _ in range(MAX_DUST):
        x = r() * Wu
        y = WORLD_H * r() ** 1.6                        # most flying sand skims low over the dunes
        z = r()
        sim.dust.append(Obj(x=x, y=y, z=z, ph=r() * TAU))
    sim.car = Obj(state="gone", x=-1000, walk=0.0, timer=r.uniform(CAR_FIRST[0], CAR_FIRST[1]))
    return sim


def set_time(sim, t):
    if t in TIMES:
        sim.time = t


def set_wind(sim, m):
    if m in WIND_MODES:
        sim.windMode = m


def step_dust(sim, dt):
    n, r = math.floor(sim.dustN), sim.r
    for i in range(n):
        d = sim.dust[i]
        d.x += sim.wind * (0.5 + 0.9 * d.z) * dt
        d.y += (0.8 * math.sin(sim.t * (0.7 + d.z) + d.ph) - 0.4 * d.z) * dt
        if d.x > sim.Wu + 3 or d.y < -1 or d.y > sim.Hu + 1:   # back in at the left edge
            d.x -= sim.Wu + 6
            d.y = sim.Hu * r() ** 1.6


def spawn_grain(sim, c):
    r = sim.r
    i, x, y = sim.crests[c]
    s = LAYERS[i][4]
    gx = x + (r() - 0.5) * 1.5 * s
    gy = y + r() * 0.4 * s
    vx = sim.wind * s * (0.5 + 0.7 * r())
    vy = s * (0.5 + 1.2 * r())
    life = 1.2 + 2.4 * r()
    sim.grains.append(Obj(x=gx, y=gy, vx=vx, vy=vy, age=0.0, life=life, s=s, i=i))


def step_grains(sim, dt):
    r = sim.r
    sim.plumeAcc += PLUME_RATE * max(0, sim.wind - PLUME_MIN) * dt
    while sim.plumeAcc >= 1:                            # sand blown off the crests, more the stronger the wind
        sim.plumeAcc -= 1
        if sim.crests and len(sim.grains) < MAX_GRAINS:
            spawn_grain(sim, math.floor(r() * len(sim.crests)))
    for g in sim.gusts:                                 # a gust lifts extra plumes off the crests near it for GUST_T s
        g.age += dt
        g.acc += GUST_RATE * max(0, 1 - g.age / GUST_T) * dt
        while g.acc >= 1:
            g.acc -= 1
            if g.near and len(sim.grains) < MAX_GRAINS:
                spawn_grain(sim, g.near[math.floor(r() * len(g.near))])
    sim.gusts = [g for g in sim.gusts if g.age < GUST_T]
    for g in sim.grains:
        g.vx += (sim.wind * g.s * 1.1 - g.vx) * min(1, dt * 0.8)
        g.vy -= 1.1 * g.s * dt
        g.x += g.vx * dt
        g.y += g.vy * dt
        g.age += dt
    sim.grains = [g for g in sim.grains if g.age < g.life]


def step_caravan(sim, dt):
    c = sim.car
    if c.state == "gone":
        c.timer -= dt
        if c.timer <= 0:
            c.state, c.x, c.walk = "cross", -2, 0.0
        return
    c.x += CAR_SPEED * dt
    c.walk += 3.6 * dt
    if c.x > sim.Wu + CAR_LEN + 2:
        c.state, c.x = "gone", -1000
        c.timer = sim.r.uniform(CAR_GAP[0], CAR_GAP[1])


def send_caravan(sim):
    if sim.car.state != "gone":
        return "the caravan is already crossing"
    sim.car.timer = 0
    return "a caravan sets off"


def step_sim(sim, dt):
    sim.t += dt
    sim.tod += (TIMES.index(sim.time) - sim.tod) * min(1, dt * 0.45)
    sim.w = tod_w(sim.tod)
    W = WIND[sim.windMode]
    if sim.windMode == "sandstorm":
        gust = 1 + 0.3 * math.sin(sim.t * 0.5) + 0.15 * math.sin(sim.t * 1.9)
    else:
        gust = 1 + 0.25 * math.sin(sim.t * 0.3)
    sim.wind += (W[0] * gust - sim.wind) * min(1, dt * 0.8)
    sim.haze += (W[1] - sim.haze) * min(1, dt * 0.6)
    sim.dustN += (W[2] - sim.dustN) * min(1, dt * 0.6)
    step_dust(sim, dt)
    step_grains(sim, dt)
    step_caravan(sim, dt)


def poke(sim, x, y):
    """A click at (x, y): a gust sweeps up the sand there and lifts plumes off the crests near it."""
    r = sim.r
    n = 0
    while n < GUST_GRAINS and len(sim.grains) < MAX_GRAINS:
        a = r() * TAU
        sp = 3 + 6 * r()
        gx = x + (r() - 0.5) * 2
        gy = y + r() * 1.2
        life = 0.8 + 1.6 * r()
        sim.grains.append(Obj(x=gx, y=gy, vx=math.cos(a) * sp + sim.wind, vy=abs(math.sin(a)) * sp * 0.7 + 0.8, age=0.0,
                              life=life, s=1, i=len(LAYERS) - 1))
        n += 1
    near = []
    for k in range(len(sim.crests)):
        if math.hypot(sim.crests[k][1] - x, sim.crests[k][2] - y) < GUST_R:
            near.append(k)
    sim.gusts.append(Obj(x=x, y=y, age=0.0, acc=0.0, near=near))
    return "a gust lifts sand off the crests" if near else "a gust sweeps the sand"


def sky_bodies(sim):
    """The sun follows the time of day: high by day, drifting slowly, low and large at sunset, below the dunes at
    night, when the moon is up. Returns (sun (x, y, r), sun colour, moon (x, y, r))."""
    W, a, drift = sim.Wu, sim.tod, math.sin(sim.t * TAU / 300)
    if a <= 1:
        e = ss(0, 1, a)
        sx = W * (0.36 + 0.07 * drift * (1 - e) + 0.36 * e)
        sy = 50 + 1.5 * drift * (1 - e) + (HORIZON + 4 - 50) * e - 1.2 * (0.5 + 0.5 * drift) * e
        sr = 2.6 + 1.8 * e
    else:
        e = ss(1, 2, a)
        sx = W * (0.72 + 0.06 * e)
        sy = HORIZON + 4 - 1.2 * (0.5 + 0.5 * drift) * (1 - e) - 18 * e
        sr = 4.4
    e = ss(0, 1, a)
    m = ss(1, 2, a)
    return ((sx, sy, sr), (1.3, 1.18 - 0.6 * e, 0.92 - 0.7 * e),
            (W * (0.2 + 0.05 * m), HORIZON - 14 + (48 - HORIZON + 14) * m + 0.8 * drift * m, 2.3))


def car_text(sim):
    return "caravan in %d s" % math.ceil(sim.car.timer) if sim.car.state == "gone" else "caravan crossing"


def status_text(sim):
    return "desert dunes · %s · %s · %s · %d grains in the air" % (sim.time, sim.windMode, car_text(sim), len(sim.grains))


# ---- drawing as points: push(x, y, r, g, b, size, layer). Layers, back to front: 0 stars, 1 dry grass,
# 2 the caravan, 3 sand grains, 4 flying sand (round), 5 soft additive glow.
CAMEL, CAMEL_DARK, ROBE, WRAP = (0.6, 0.42, 0.25), (0.42, 0.28, 0.16), (0.86, 0.84, 0.78), (0.14, 0.24, 0.62)
SKIN, ROPE, SACK, DARK = (0.42, 0.27, 0.17), (0.3, 0.2, 0.11), (0.62, 0.5, 0.34), (0.12, 0.08, 0.05)
BLANKETS = ((0.72, 0.12, 0.1), (0.15, 0.26, 0.6), (0.8, 0.52, 0.1), (0.52, 0.1, 0.36), (0.1, 0.46, 0.42))
DRY = (0.36, 0.27, 0.12)


def blob(P, cx, cy, rx, ry, st, col):
    gy = -ry
    while gy < ry:
        gx = -rx
        while gx < rx:
            a, b = gx / rx, gy / ry
            if a * a + b * b < 1:
                P(cx + gx, cy + gy, col)
            gx += st
        gy += st


def seg(P, x0, y0, x1, y1, w, col):
    ln = math.hypot(x1 - x0, y1 - y0)
    n, m = max(1, math.ceil(ln / 0.18 - 1e-9)), max(1, math.ceil(w / 0.18 - 1e-9))
    nx, ny = -(y1 - y0) / (ln or 1), (x1 - x0) / (ln or 1)
    for a in range(n + 1):
        t = a / n
        x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        for b in range(m):
            o = (0 if m == 1 else b / (m - 1) - 0.5) * w
            P(x + nx * o, y + ny * o, col)


def car_put(sim, push, cx, g):
    """Every caravan point is in front of dune layer CAR_LAYER; skip the ones a nearer dune hides."""
    def P(lx, ly, col):
        X, Y = cx + lx * CAR_S, g + ly * CAR_S
        if Y >= r_at(sim, 3, X):
            push(X, Y, col[0], col[1], col[2], 0.3 * CAR_S, 2)
    return P


def camel_pose(sim, k):
    c = sim.car
    cx, wk = c.x - (GUIDE_GAP + k * CAMEL_GAP) * CAR_S, c.walk + k * 1.3
    return Obj(cx=cx, g=r_at(sim, CAR_LAYER, cx), wk=wk, bob=0.07 * math.sin(wk * 2), hb=0.12 * math.sin(wk * 2 + 1))


def emit_camel(sim, push, k, cols):
    p = camel_pose(sim, k)
    cx, g, wk, bob, hb = p.cx, p.g, p.wk, p.bob, p.hb
    P = car_put(sim, push, cx, g)

    def B(lx, ly, col):                                  # the body bobs as it walks
        P(lx, ly + bob, col)

    legs = ((1.15, math.pi), (-1.45, math.pi), (1.45, 0), (-1.15, 0))   # a pacing gait: both legs on a side move together; far side first
    for j in range(4):
        lx, ph = legs[j]
        sw, lift = math.sin(wk + ph), 0.4 * max(0, math.cos(wk + ph))
        fx = lx + 0.6 * sw
        fy = (r_at(sim, CAR_LAYER, cx + fx * CAR_S) - g) / CAR_S + lift
        kx, ky, col = (lx + fx) / 2 + 0.15, (2.75 + bob + fy) / 2 + 0.1, cols["dark"] if j < 2 else cols["fur"]
        seg(P, lx, 2.75 + bob, kx, ky, 0.34, col)
        seg(P, kx, ky, fx, fy, 0.24, col)
    blob(B, 0, 3.25, 1.95, 0.75, 0.2, cols["fur"])      # body, belly, hump and chest
    blob(B, 0.1, 2.95, 1.45, 0.45, 0.2, cols["fur"])
    blob(B, -0.15, 3.95, 1.15, 0.95, 0.2, cols["fur"])
    blob(B, 1.55, 3.3, 0.62, 0.62, 0.2, cols["fur"])
    neck = ((1.75, 3.55), (2.45, 3.05), (2.95, 3.35 + hb * 0.5), (3.2, 4.25 + hb))
    nw = (0.7, 0.55, 0.46)
    for j in range(3):
        seg(B, neck[j][0], neck[j][1], neck[j + 1][0], neck[j + 1][1], nw[j], cols["fur"])
    blob(B, 3.55, 4.42 + hb, 0.56, 0.26, 0.16, cols["fur"])   # head, brow and ear
    blob(B, 3.28, 4.55 + hb, 0.3, 0.24, 0.16, cols["fur"])
    seg(B, 3.15, 4.72 + hb, 3.05, 4.95 + hb, 0.12, cols["dark"])
    seg(B, -1.95, 3.45, -2.15 + 0.12 * math.sin(wk * 1.5), 2.45, 0.16, cols["dark"])   # tail
    bl = cols["blankets"][k]
    ly = 3.5
    while ly < 4.2:                                      # the saddle blanket, with a stripe and tassels
        lx = -1.2
        while lx < 0.95:
            B(lx, ly, cols["trim"] if (ly - 3.5) % 0.48 < 0.16 else bl)
            lx += 0.16
        ly += 0.16
    lx = -1.1
    while lx < 0.95:
        B(lx, 3.36, cols["trim"])
        lx += 0.42
    if RIDERS[k]:
        seg(B, -0.75, 4.95, 0.45, 4.95, 0.2, cols["dark"])   # saddle and pommel
        seg(B, 0.42, 4.95, 0.5, 5.35, 0.14, cols["dark"])
        seg(B, 0.0, 5.15, 0.42, 4.3, 0.26, cols["robe"])     # the rider: leg, robe, arm, head and head wrap
        blob(B, -0.15, 5.75, 0.4, 0.72, 0.16, cols["robe"])
        seg(B, 0.05, 6.0, 0.55, 5.3, 0.18, cols["robe"])
        blob(B, -0.05, 6.62, 0.27, 0.3, 0.14, cols["skin"])
        blob(B, -0.1, 6.85, 0.34, 0.2, 0.14, cols["wrap"])
        seg(B, -0.35, 6.75, -0.75 - 0.03 * sim.wind, 6.3 + 0.08 * math.sin(sim.t * 6 + k), 0.14, cols["wrap"])
    else:
        blob(B, -0.25, 4.95, 0.95, 0.4, 0.16, bl)            # a rolled carpet on top and sacks either side
        blob(B, -0.7, 3.8, 0.42, 0.55, 0.16, cols["sack"])
        blob(B, 0.5, 3.85, 0.38, 0.5, 0.16, cols["sack"])


def emit_guide(sim, push, cols):
    c = sim.car
    gx = c.x
    g = r_at(sim, CAR_LAYER, gx)
    P = car_put(sim, push, gx, g)
    for ph in (math.pi, 0):
        sw = 0.45 * math.sin(c.walk * 1.4 + ph)
        fy = (r_at(sim, CAR_LAYER, gx + sw * CAR_S) - g) / CAR_S + 0.25 * max(0, math.cos(c.walk * 1.4 + ph))
        seg(P, 0, 1.8, sw, fy, 0.24, cols["dark"] if ph else cols["robe"])
    ly = 0.8
    while ly < 3.2:                                      # a robe that widens toward the hem
        hw = 0.28 + 0.22 * (3.2 - ly) / 2.4
        lx = -hw
        while lx < hw:
            P(lx, ly, cols["robe"])
            lx += 0.15
        ly += 0.15
    seg(P, -0.1, 3.0, -0.5, 2.5, 0.16, cols["robe"])     # one arm back, holding the lead rope
    seg(P, 0.1, 3.0, 0.45, 2.45, 0.16, cols["robe"])     # the other forward, with a lantern
    blob(P, 0.05, 3.55, 0.26, 0.3, 0.13, cols["skin"])
    blob(P, 0.0, 3.78, 0.32, 0.2, 0.13, cols["wrap"])
    seg(P, -0.25, 3.7, -0.6 - 0.03 * sim.wind, 3.3 + 0.08 * math.sin(sim.t * 6), 0.13, cols["wrap"])
    seg(P, 0.47, 2.45, 0.47, 2.3, 0.08, cols["dark"])
    ly = 1.85
    while ly < 2.3:
        lx = 0.36
        while lx < 0.6:
            P(lx, ly, cols["lamp"])
            lx += 0.1
        ly += 0.1


def rope(sim, push, x0, y0, x1, y1, col):
    ln = math.hypot(x1 - x0, y1 - y0)
    n = max(1, math.ceil(ln / 0.16))
    for a in range(n + 1):
        t = a / n
        x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t - 0.35 * CAR_S * 4 * t * (1 - t)
        if y >= r_at(sim, 3, x):
            push(x, y, col[0], col[1], col[2], 0.2, 2)


def emit_caravan(sim, push):
    c = sim.car
    if c.state == "gone":
        return
    w, k, S = sim.w, LAYERS[CAR_LAYER][6], CAR_S

    def C(col):
        return fog(sim, shade_of(col, w), k)

    night, flick = w[2], 0.9 + 0.1 * math.sin(sim.t * 13) * math.sin(sim.t * 7.3)
    cols = {"fur": C(CAMEL), "dark": C(CAMEL_DARK), "robe": C(ROBE), "wrap": C(WRAP), "skin": C(SKIN), "trim": C(DARK),
            "sack": C(SACK), "blankets": [C(b) for b in BLANKETS],
            "lamp": [0.2 + 0.85 * night * flick, 0.14 + 0.6 * night * flick, 0.08 + 0.25 * night * flick]}
    rc = C(ROPE)
    if -6 < c.x < sim.Wu + 6:
        emit_guide(sim, push, cols)
    for i in range(CAMELS):
        p = camel_pose(sim, i)
        if -8 < p.cx < sim.Wu + 8:
            emit_camel(sim, push, i, cols)
    gx = c.x                                             # ropes: the guide's hand to the first nose, each tail to the next nose
    gg, p0 = r_at(sim, CAR_LAYER, gx), camel_pose(sim, 0)
    rope(sim, push, gx - 0.5 * S, gg + 2.5 * S, p0.cx + 3.95 * S, p0.g + (4.38 + p0.bob + p0.hb) * S, rc)
    for i in range(CAMELS - 1):
        a, b = camel_pose(sim, i), camel_pose(sim, i + 1)
        if a.cx < -10 or b.cx > sim.Wu + 10:
            continue
        rope(sim, push, a.cx - 1.95 * S, a.g + (3.4 + a.bob) * S, b.cx + 3.95 * S, b.g + (4.38 + b.bob + b.hb) * S, rc)
    if night > 0.02:                                     # the lantern's glow at night
        lx, ly = gx + 0.48 * S, gg + 2.07 * S
        push(lx, ly, 0.95 * night * flick, 0.55 * night * flick, 0.2 * night * flick, 9, 5)
        push(lx, ly, 0.6 * night * flick, 0.45 * night * flick, 0.25 * night * flick, 3, 5)


def emit_stars(sim, push):
    wn = sim.w[2]
    if wn < 0.01:
        return
    mo = sky_bodies(sim)[2]
    for s in sim.stars:
        if s.hidden or math.hypot(s.x - mo[0], s.y - mo[1]) < mo[2] + 0.6:
            continue
        k = s.b * (0.65 + 0.35 * math.sin(sim.t * (1.2 + 2.5 * s.tw) + s.ph)) * wn * (1 - 0.95 * sim.haze)
        if k < 0.02:
            continue
        push(s.x, s.y, k * 0.9, k * 0.93, k, 0.2 + 0.22 * s.b, 0)


def emit_grains(sim, push):
    lit = mix_w(SAND_LIT, sim.w)
    for g in sim.grains:
        hid = False
        for j in range(g.i + 1, len(LAYERS)):
            if g.y < r_at(sim, j, g.x):
                hid = True
        if hid:
            continue
        k = 0.8 + 0.5 * (1 - g.age / g.life)               # paler than the sand
        c = fog(sim, [lit[0] * k + 0.12, lit[1] * k + 0.1, lit[2] * k + 0.08], LAYERS[g.i][6])
        push(g.x, g.y, c[0], c[1], c[2], 0.24 + 0.3 * g.s, 3)


def emit_dust(sim, push):
    n, h, top = math.floor(sim.dustN), haze_col(sim), 32 + 30 * ss(6, 11, sim.wind)   # light winds keep the sand low
    for i in range(n):
        d = sim.dust[i]
        k, size = 0.75 + 0.6 * d.z, 0.16 + 0.34 * d.z
        if d.y > top:
            continue
        push(d.x, d.y, h[0] * k, h[1] * k, h[2] * k, size, 4)
        if sim.wind > 6 and d.z > 0.55:                  # streak
            push(d.x - 0.06 * sim.wind * d.z, d.y, h[0] * k * 0.6, h[1] * k * 0.6, h[2] * k * 0.6, size * 0.8, 4)


def emit_grass(sim, push):
    """Dry grass on the two nearest dunes, in the current light."""
    c = shade_of(DRY, sim.w)
    for i, n in ((2, 4), (3, 6)):
        f = fog(sim, c, LAYERS[i][6])
        s = LAYERS[i][4]
        for k in range(n):
            x = (k + 0.15 + 0.7 * hash2(k, i * 7 + 2)) * sim.Wu / n
            y = r_at(sim, i, x) - 0.15 * s
            if i == 2 and y < r_at(sim, 3, x):
                continue
            blades = 6 + math.floor(hash2(k, i + 40) * 5)
            for b in range(blades):
                a = math.pi / 2 + (b / (blades - 1) - 0.5) * 1.5 + 0.2 * (hash2(b, k + i * 31) - 0.5)
                ln = (1.4 + 1.4 * hash2(b + 9, k + i * 17)) * s
                t = 0
                while t <= ln:
                    push(x + math.cos(a) * t, y + math.sin(a) * t, f[0], f[1], f[2], 0.16 * s, 1)
                    t += 0.15


def emit_dynamic(sim, push):
    """Everything drawn as points changes with the light, so all of it is rebuilt every frame."""
    emit_stars(sim, push)
    emit_grass(sim, push)
    emit_caravan(sim, push)
    emit_grains(sim, push)
    emit_dust(sim, push)


# ---------- terminal rendering (ports the page's dune shader; the dunes' colours are cached per terminal size) ----------
RAMP = " .,:-~=+*vxo%#&W@"
BG = (7, 6, 10)
SEED = 1
FPS = 24
MIN_W, MIN_H = 40, 16
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1000l\x1b[?1006l"   # SGR click reports
MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESC_PREFIX_RE = re.compile(r"\x1b[\[O](<[\d;]*)?")
MOON_COL, MOON_GLOW = (0.82, 0.86, 0.95), (0.25, 0.3, 0.42)


def mix3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def sky_col(k, y):
    t = clamp((y - HORIZON) / (WORLD_H - HORIZON), 0, 1)
    return mix3(mix3(SKY_H[k], SKY_M[k], ss(0, 0.35, t)), SKY_T[k], ss(0.3, 1, t))


def dune_col(k, i, x, d, slope, crest, above):
    """The page's duneCol: d is the depth below the crest line, above the height over the nearer crest."""
    ln = math.hypot(slope, 1)
    dif = max(0, (-slope / ln) * LIGHT[k][0] + (1 / ln) * LIGHT[k][1])
    lit = 0.7 * ss(0.35, 0.5, dif) + 0.3 * dif               # a crisp edge between the lit and shaded faces
    c = mix3(SAND_SHADE[k], SAND_LIT[k], lit)
    f = (1 - 0.42 * ss(0, 0.75 * LAYERS[i][1], d)) * (1 - 0.35 * (1 - ss(0, 1.6, above)))   # troughs, and behind a nearer crest
    if RIP[i] > 0:                                           # wind ripples along the faces
        rp = math.sin((d + 0.8 * vnoise(x * 0.12, i * 3.0)) * RIP[i])
        f *= 1 - 0.1 * ss(0.5, 1, rp) * lit
    c = (c[0] * f, c[1] * f, c[2] * f)
    if crest or d < 0.25 + 0.35 * LAYERS[i][4]:              # the bright crest lines
        lt = SAND_LIT[k]
        c = mix3(c, (lt[0] * 1.2, lt[1] * 1.2, lt[2] * 1.2), 0.7 * max(lit, 0.45))
    return mix3(c, SKY_H[k], LAYERS[i][5])                   # far dunes fade into the sky


class Canvas:
    """The dunes and sky never move, so for each terminal size this works out once, for every cell, what the page's
    shader paints there by day, at sunset and at night, how much wind haze it takes, and whether it is sky."""

    def __init__(self, W, rows, sim):
        self.W, self.rows = W, rows
        self.cu, self.ru = sim.Wu / W, WORLD_H / rows
        cols = [(c + 0.5) * self.cu for c in range(W)]
        top = [[ridge(i, x) for x in cols] for i in range(len(LAYERS))]
        self.base, self.hz, self.sky = [], [], []
        for r in range(rows):
            y = (rows - 1 - r + 0.5) * self.ru
            brow, hrow, srow = [], [], []
            for c in range(W):
                x = cols[c]
                li, near = -1, -100.0
                for i in range(len(LAYERS) - 1, -1, -1):
                    if y < top[i][c]:
                        li = i
                        break
                    near = max(near, top[i][c])
                if li < 0:
                    brow.append([sky_col(k, y) for k in range(3)])
                    hrow.append(1.0)
                    srow.append(True)
                    continue
                # Below its skyline a dune is shaded from the skyline at face_x, so its faces run down toward us in curves.
                d, a, hw = top[li][c] - y, y - near, 0.12 + 0.2 * LAYERS[li][4]
                xs = face_x(li, x, d)
                ra, r0, rb = ridge(li, xs - hw), ridge(li, xs), ridge(li, xs + hw)
                sl, sr = (r0 - ra) / hw, (rb - r0) / hw
                slope, crest = 0.5 * (sl + sr), sl > 0 and sr < 0
                brow.append([dune_col(k, li, x, d, slope, crest, a) for k in range(3)])
                hrow.append(LAYERS[li][6])
                srow.append(False)
            self.base.append(brow)
            self.hz.append(hrow)
            self.sky.append(srow)

    def cell(self, x, y):
        return math.floor(x / self.cu), self.rows - 1 - math.floor(y / self.ru)


def render(sim, cv):
    W, rows, cu, ru = cv.W, cv.rows, cv.cu, cv.ru
    w0, w1, w2 = sim.w
    (sx, sy, sr), sc, (mx, my, mr) = sky_bodies(sim)
    hc, hk = haze_col(sim), sim.haze * 0.9
    glow = w1 + 0.5 * w0
    col = []
    for r in range(rows):
        y = (rows - 1 - r + 0.5) * ru
        band = max(0, 1 - abs(y - HORIZON - 1) / 4)
        shift = round(SHIMMER * w0 * math.sin(y * 5 + sim.t * 7) * band / cu) if band > 0 else 0   # heat shimmer by day
        brow, hrow, srow = cv.base[r], cv.hz[r], cv.sky[r]
        row = []
        for c in range(W):
            cc = min(W - 1, max(0, c + shift))
            b0, b1, b2 = brow[cc]
            cr = w0 * b0[0] + w1 * b1[0] + w2 * b2[0]
            cg = w0 * b0[1] + w1 * b1[1] + w2 * b2[1]
            cb = w0 * b0[2] + w1 * b1[2] + w2 * b2[2]
            hzw, sky = hrow[cc], srow[cc]
            x = (c + 0.5) * cu
            if glow > 0.01 or sky:
                dx, dy = (x - sx) / sr, (y - sy) / sr
                d2 = dx * dx + dy * dy
                if sky and d2 < 1:
                    cr, cg, cb = sc
                if glow > 0.01 and d2 < 400:
                    f = (0.4 * math.exp(-d2 / 9) + 0.14 * math.exp(-d2 / 60)) * hzw * glow
                    cr += sc[0] * f
                    cg += sc[1] * f
                    cb += sc[2] * f
            if w2 > 0.01:
                dx, dy = (x - mx) / mr, (y - my) / mr
                m2 = dx * dx + dy * dy
                if sky and m2 < 1:
                    k = 0.85 - 0.35 * vnoise(dx * 2.5 + 7, dy * 2.5)
                    cr, cg, cb = MOON_COL[0] * k, MOON_COL[1] * k, MOON_COL[2] * k
                if m2 < 60:
                    f = 0.35 * math.exp(-m2 / 5) * hzw * w2
                    cr += MOON_GLOW[0] * f
                    cg += MOON_GLOW[1] * f
                    cb += MOON_GLOW[2] * f
            t = hk * hzw
            row.append([cr + (hc[0] - cr) * t, cg + (hc[1] - cg) * t, cb + (hc[2] - cb) * t])
        col.append(row)

    layers = ([], [], [], [], [], [])
    emit_dynamic(sim, lambda x, y, r, g, b, size, layer: layers[layer].append((x, y, r, g, b, size)))

    def put(pts):
        for x, y, r, g, b, _ in pts:
            c, rr = cv.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                col[rr][c] = [r, g, b]

    def blend(pts):                                      # small round points, blended by the share of the cell they cover
        for x, y, r, g, b, size in pts:
            c, rr = cv.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                a = min(1.0, size * size / (cu * ru))
                cell = col[rr][c]
                cell[0] += (r - cell[0]) * a
                cell[1] += (g - cell[1]) * a
                cell[2] += (b - cell[2]) * a

    put(layers[0])
    put(layers[1])
    if w0 > 0.01:                                        # by day, sand-coloured camels need more contrast in a terminal:
        k, edge, seen = 1 - 0.35 * w0, 1 - 0.55 * w0, set()   # a slightly darker caravan with a dark rim around it
        for x, y, r, g, b, _ in layers[2]:
            c, rr = cv.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                col[rr][c] = [r * k, g * k, b * k]
                seen.add((rr, c))
        for rr, c in {(rr + dr, c + dc) for rr, c in seen for dr, dc in ((0, -1), (0, 1), (1, 0), (-1, 0))} - seen:
            if 0 <= c < W and 0 <= rr < rows:
                cell = col[rr][c]
                col[rr][c] = [cell[0] * edge, cell[1] * edge, cell[2] * edge]
    else:
        put(layers[2])
    blend(layers[3])
    blend(layers[4])
    for x, y, r, g, b, size in layers[5]:                # soft additive glow
        rad = size / 2
        ca0, rb = cv.cell(x - rad, y - rad)
        ca1, ra = cv.cell(x + rad, y + rad)
        for rr in range(max(0, ra), min(rows, rb + 1)):
            cy = (rows - 1 - rr + 0.5) * ru
            for c in range(max(0, ca0), min(W, ca1 + 1)):
                d = math.hypot((c + 0.5) * cu - x, cy - y) / rad
                if d < 1:
                    f = (1 - d) ** 2
                    cell = col[rr][c]
                    cell[0] += r * f
                    cell[1] += g * f
                    cell[2] += b * f

    chars, colours = [], []
    n = len(RAMP)
    for row in col:
        crow, ccol = [], []
        for rr, gg, bb in row:
            lum = max(rr, gg, bb)
            idx = int(min(0.999, max(0.0, lum ** 0.75 * 1.1 if lum > 0 else 0.0)) * n)
            crow.append(RAMP[idx])
            k = (0.45 + 0.75 * lum) / max(lum, 1e-3)
            ccol.append((min(255, max(0, int(rr * k * 255))), min(255, max(0, int(gg * k * 255))),
                         min(255, max(0, int(bb * k * 255)))))
        chars.append(crow)
        colours.append(ccol)
    return chars, colours


def status(sim, paused, W, last_click):
    line = " " + status_text(sim) + (" · paused" if paused else "") + (" · " + last_click if last_click else "")
    line += " · T W C click Space R Q"
    return line[:W].ljust(W)


def to_ansi(ch, co, line):
    out = ["\x1b[H", "\x1b[48;2;%d;%d;%dm" % BG]
    last = None
    for crow, ccol in zip(ch, co):
        for s, rgb in zip(crow, ccol):
            if rgb != last:
                out.append("\x1b[38;2;%d;%d;%dm" % rgb)
                last = rgb
            out.append(s)
        out.append("\r\n")
    out.append("\x1b[38;2;138;132;120m" + line)
    return "".join(out)


_pending = ""   # unfinished escape sequence carried over to the next read


def read_keys(fd):
    """Return keys pressed since the last frame: names, plus ("mouse", b, x, y, down) for SGR mouse events."""
    global _pending
    fresh = ""
    while select.select([fd], [], [], 0)[0]:
        chunk = os.read(fd, 64)
        if not chunk:
            break
        fresh += chunk.decode(errors="ignore")
    data, _pending = _pending + fresh, ""
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b":
            if data[i + 1:i + 2] in ("[", "O") and data[i + 2:i + 3] in ("A", "B", "C", "D"):
                i += 3                                   # arrow keys do nothing here
                continue
            m = MOUSE_RE.match(data, i)
            if m:
                keys.append(("mouse", int(m[1]), int(m[2]), int(m[3]), m[4] == "M"))
                i = m.end()
                continue
            if fresh and ESC_PREFIX_RE.fullmatch(data, i):   # split mid-sequence: finish it next frame
                _pending = data[i:]
                break
            if data.startswith("\x1b[<", i):   # malformed mouse report: skip it, never treat it as Esc
                i += 3
                continue
            keys.append("esc")
        else:
            keys.append(data[i].lower())
        i += 1
    return keys


def parse_args(argv):
    ap = argparse.ArgumentParser(description="ASCII desert dunes for the terminal.")
    ap.add_argument("--at", type=float, metavar="T", help="print one plain-text frame at T seconds and exit")
    ap.add_argument("--time", choices=TIMES, default="day", help="day, sunset or night (default day)")
    ap.add_argument("--wind", choices=WIND_MODES, default="breeze", help="calm, breeze or sandstorm (default breeze)")
    return ap.parse_args(argv)


def view_size():
    W, H = shutil.get_terminal_size((100, 40))
    return W, H - 1                      # the last row is the status line


def main():
    args = parse_args(sys.argv[1:])
    tday, wind = args.time, args.wind

    def new_sim(W, rows):
        return make_sim(W / (rows * 2), SEED, tday, wind)   # a terminal cell is about twice as tall as it is wide

    if args.at is not None:
        W, rows = view_size()
        if W < MIN_W or rows < MIN_H - 1:
            print("Make the terminal at least %dx%d." % (MIN_W, MIN_H))
            return
        sim = new_sim(W, rows)
        while sim.t + 1e-9 < args.at:
            step_sim(sim, min(1 / 30, args.at - sim.t))
        ch, _ = render(sim, Canvas(W, rows, sim))
        print("\n".join("".join(r).rstrip() for r in ch))
        print(status(sim, False, W, "").rstrip())
        return

    out = sys.stdout
    fd = sys.stdin.fileno()
    old = None
    if termios and sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG + (MOUSE_ON if old else ""))
    sim, cv, size, paused, last_click = None, None, None, False, ""
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            dt, last = min(0.1, now - last), now
            W, rows = view_size()
            if (W, rows) != size:
                size = (W, rows)
                out.write("\x1b[2J")
                if W >= MIN_W and rows >= MIN_H - 1:
                    sim = new_sim(W, rows)
                    cv = Canvas(W, rows, sim)
                    last = time.monotonic()        # building the view is not desert time
                else:
                    sim = cv = None
            for k in read_keys(fd) if old else []:
                if isinstance(k, tuple):
                    _, b, x, y, down = k
                    if down and not b & 64 and not b & 3 and sim:   # left button press; wheel ignored
                        last_click = poke(sim, (x - 0.5) * cv.cu, (rows - (y - 0.5)) * cv.ru)
                    continue
                if k in ("q", "esc"):
                    return
                if not sim:
                    continue
                if k == " ":
                    paused = not paused
                elif k == "r":
                    sim, last_click = new_sim(W, rows), ""
                elif k == "t":
                    tday = TIMES[(TIMES.index(tday) + 1) % len(TIMES)]
                    set_time(sim, tday)
                elif k == "w":
                    wind = WIND_MODES[(WIND_MODES.index(wind) + 1) % len(WIND_MODES)]
                    set_wind(sim, wind)
                elif k == "c":
                    last_click = send_caravan(sim)
            if not sim:
                out.write("\x1b[H\x1b[38;2;255;255;255mMake the terminal at least %dx%d." % (MIN_W, MIN_H))
                out.flush()
                time.sleep(0.3)
                continue
            if not paused:
                step_sim(sim, dt)
            ch, co = render(sim, cv)
            out.write(to_ansi(ch, co, status(sim, paused, W, last_click)))
            out.flush()
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write((MOUSE_OFF if old else "") + "\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
