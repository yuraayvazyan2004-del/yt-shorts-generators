"""More viral.py modes, from the Shorts trends of December 2026.

  soft      five soft blobs, 0% to 100% softness, drop into the same narrow glass funnel.
            Which ones squeeze through?  ("0% vs 100% softness" shorts: 40M, 37M, 20M, 19M)
  floors    one ball falls onto 100 glass floors; every floor it breaks doubles its power.
            ("1 ball, 100 glass floors, power x2" shorts, 2026)
  race      six marbles race down an obstacle course. Pick a color before the start.
            ("green or red?" marble races: 14M, 13M)
  colorwar  four colors fight for a grid; every ball flips the enemy cells it hits.
            ("Which color wins?" shorts, many channels in 2026)

Each class follows the viral.py interface: simulate(max_t), ok(), audio(path, total),
setup(), frame(bg, fi), plus .title, .states and .done.
"""
import math, random
import numpy as np
from PIL import Image, ImageDraw

from viral import (W, H, FPS, CX, CY, SR, TAIL, Mix, font, fit, text, hsv, glow, paste_ball, ball_sprite,
                   mmss, piano, marimba, pop, pluck, midi_hz, penta_hz, fanfare, env_t)

PAL8 = [((255, 70, 80), "RED"), ((70, 150, 255), "BLUE"), ((80, 225, 110), "GREEN"),
        ((255, 215, 60), "YELLOW"), ((190, 100, 255), "PURPLE"), ((255, 145, 50), "ORANGE"),
        ((255, 120, 200), "PINK"), ((80, 235, 235), "CYAN")]
PAL6 = [((255, 70, 80), "RED"), ((70, 150, 255), "BLUE"), ((80, 225, 110), "GREEN"),
        ((255, 215, 60), "YELLOW"), ((190, 100, 255), "PURPLE"), ((255, 145, 50), "ORANGE")]


def glass(freq, dur=0.35, seed=0):
    """A short glassy clink: inharmonic partials with a fast decay."""
    t = env_t(dur)
    s = np.zeros_like(t)
    for k, (m, d) in enumerate(((1.0, 14), (2.76, 22), (5.4, 34), (8.9, 48))):
        s += np.sin(2 * np.pi * freq * m * t + k) * np.exp(-t * d) / (k + 1)
    s += np.random.default_rng(seed).standard_normal(len(t)) * np.exp(-t * 220) * 0.25
    return (s * np.minimum(1, t / 0.001)).astype(np.float32)


def crash(dur=0.6, seed=0, bright=1.0):
    """Shattering glass: a noise burst plus a cluster of random clinks."""
    rng = np.random.default_rng(seed)
    t = env_t(dur)
    n = rng.standard_normal(len(t))
    n = n - np.concatenate([[0], n[:-1]]) * 0.6  # tilt towards highs
    s = n * np.exp(-t * 9) * 0.5
    for k in range(7):
        at = int(rng.uniform(0, 0.18) * SR)
        c = glass(rng.uniform(1800, 4200) * bright, 0.3, int(rng.integers(1 << 30)))
        j = min(len(s), at + len(c))
        s[at:j] += c[: j - at] * 0.5
    return s.astype(np.float32)


def squish(freq, dur=0.5):
    t = env_t(dur)
    f = freq * (1.4 - 0.6 * np.minimum(1, t / dur))
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-t * 5) * np.minimum(1, t / 0.03)
    return s.astype(np.float32)


def short_num(v):
    if v < 1000:
        return f"{int(v)}"
    for suf, p in (("K", 3), ("M", 6), ("B", 9), ("T", 12), ("Qa", 15), ("Qi", 18), ("Sx", 21), ("Sp", 24), ("Oc", 27)):
        if v < 10 ** (p + 3):
            x = v / 10 ** p
            return (f"{x:.1f}" if x < 100 else f"{x:.0f}") + suf
    e = int(math.log10(v))
    return f"{v / 10 ** e:.1f}e{e}"


# ------------------------------------------------------------------ soft
class Soft:
    title = "0% vs 100% softness.\nWhich ones squeeze through?"
    LEVELS = (0, 25, 50, 75, 100)
    NN = 30            # nodes per blob
    R = 66.0           # blob radius
    TOP, F0, F1, N1, N2, BOT = 600, 1060, 1190, 1270, 1370, 1760
    HW, GAP = 86.0, 30.0
    ALPHA = (0.05, 0.003, 0.0004, 0.00015, 0.0)
    KEDGE = (0.05, 0.008, 0.005, 0.0045, 0.004)
    FRIC = 0.85

    def __init__(self, seed):
        self.seed, self.rng = seed, random.Random(seed)
        self.lw = W / len(self.LEVELS)
        self.xc = [self.lw * (i + 0.5) for i in range(len(self.LEVELS))]
        self.grav = 1300 * self.rng.uniform(0.92, 1.08)

    def hw(self, y):
        """Half-width of a lane at height y, and its slope d(hw)/dy."""
        if y < self.F0:
            return self.HW, 0.0
        if y < self.F1:
            s = (self.GAP - self.HW) / (self.F1 - self.F0)
            return self.HW + s * (y - self.F0), s
        if y < self.N1:
            return self.GAP, 0.0
        if y < self.N2:
            s = (self.HW - self.GAP) / (self.N2 - self.N1)
            return self.GAP + s * (y - self.N1), s
        return self.HW, 0.0

    def hw_arr(self, y):
        out = np.full_like(y, self.HW)
        slope = np.zeros_like(y)
        m = (y >= self.F0) & (y < self.F1)
        s1 = (self.GAP - self.HW) / (self.F1 - self.F0)
        out[m] = self.HW + s1 * (y[m] - self.F0); slope[m] = s1
        m = (y >= self.F1) & (y < self.N1)
        out[m] = self.GAP
        m = (y >= self.N1) & (y < self.N2)
        s2 = (self.HW - self.GAP) / (self.N2 - self.N1)
        out[m] = self.GAP + s2 * (y[m] - self.N1); slope[m] = s2
        return out, slope

    def simulate(self, max_t):
        rng = self.rng
        nb, nn = len(self.LEVELS), self.NN
        ang = np.linspace(0, 2 * np.pi, nn, endpoint=False)
        q = np.stack([np.cos(ang), np.sin(ang)], 1) * self.R          # rest offsets (nn,2)
        P = np.zeros((nb, nn, 2))
        for i in range(nb):
            P[i] = q + [rng.uniform(-3, 3), self.TOP + self.R + 30 + rng.uniform(-6, 6)]
        O = P.copy()
        L0 = np.linalg.norm(q - np.roll(q, -1, 0), axis=1)[0]
        A0 = 0.5 * np.abs(np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]))
        soft = np.array(self.LEVELS) / 100.0
        alpha = np.array(self.ALPHA)                        # shape matching per substep
        kedge = np.array(self.KEDGE)                        # edge springs
        sub = 10
        dt = 1 / (FPS * sub)
        t = 0.0
        rn = 3.0
        passed = [None] * nb
        stuck = [None] * nb
        slow = np.zeros(nb)
        squeezed = [None] * nb
        states, events = [], []
        done = None
        prevc = P.mean(1)
        for fr in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                V = (P - O) * 0.9995
                O = P.copy()
                P = P + V
                P[:, :, 1] += self.grav * dt * dt
                # shape matching (rigidity)
                c = P.mean(1, keepdims=True)
                p = P - c
                num = np.sum(q[None, :, 0] * p[:, :, 1] - q[None, :, 1] * p[:, :, 0], 1)
                den = np.sum(q[None, :, 0] * p[:, :, 0] + q[None, :, 1] * p[:, :, 1], 1)
                th = np.arctan2(num, den)
                ct, st = np.cos(th)[:, None], np.sin(th)[:, None]
                gx = c[:, :, 0] + ct * q[None, :, 0] - st * q[None, :, 1]
                gy = c[:, :, 1] + st * q[None, :, 0] + ct * q[None, :, 1]
                P[:, :, 0] += alpha[:, None] * (gx - P[:, :, 0])
                P[:, :, 1] += alpha[:, None] * (gy - P[:, :, 1])
                # edge springs
                D = np.roll(P, -1, 1) - P
                L = np.linalg.norm(D, axis=2, keepdims=True) + 1e-9
                corr = (L - L0) / L * D * 0.5 * kedge[:, None, None]
                P += corr
                P -= np.roll(corr, 1, 1)
                # area (volume) preservation
                x, y = P[:, :, 0], P[:, :, 1]
                xn, yn = np.roll(x, -1, 1), np.roll(y, -1, 1)
                xp, yp = np.roll(x, 1, 1), np.roll(y, 1, 1)
                A = 0.5 * np.sum(x * yn - xn * y, 1)
                gxA, gyA = 0.5 * (yn - yp), 0.5 * (xp - xn)
                lam = (A0 - A) / (np.sum(gxA ** 2 + gyA ** 2, 1) + 1e-9)
                P[:, :, 0] += 0.9 * lam[:, None] * gxA
                P[:, :, 1] += 0.9 * lam[:, None] * gyA
                # lane walls
                for i in range(nb):
                    lx = P[i, :, 0]
                    ly = P[i, :, 1]
                    h, s = self.hw_arr(ly)
                    lim = h - rn
                    Ls = np.sqrt(1 + s * s)
                    for sign in (1, -1):
                        pen = (sign * lx - lim) / Ls
                        m = pen > 0
                        if m.any():
                            P[i, m, 0] -= sign * pen[m] / Ls[m]
                            P[i, m, 1] += s[m] * pen[m] / Ls[m]
                            O[i, m] = P[i, m] - (P[i, m] - O[i, m]) * self.FRIC   # friction
                    m = P[i, :, 1] > self.BOT - rn
                    if m.any():
                        P[i, m, 1] = self.BOT - rn
                        O[i, m] = P[i, m] - (P[i, m] - O[i, m]) * 0.5
            cen = P.mean(1)
            sp = np.linalg.norm(cen - prevc, axis=1) * FPS
            prevc = cen
            for i in range(nb):
                if passed[i] is None and P[i, :, 1].min() > self.N1:
                    passed[i] = t
                    events.append((t, "pass", i))
                if squeezed[i] is None and P[i, :, 1].max() > self.F1 + 10:
                    squeezed[i] = t
                    events.append((t, "squeeze", i))
                if passed[i] is None and t > 2:
                    slow[i] = slow[i] + 1 / FPS if sp[i] < 2.5 else 0
                    if slow[i] > 4.0 and stuck[i] is None:
                        stuck[i] = t - 4.0
                        events.append((t, "stuck", i))
                    if sp[i] > 15:
                        stuck[i] = None
            states.append((t, P.copy(), list(passed), list(stuck)))
            if done is None and all(passed[i] is not None or stuck[i] is not None for i in range(nb)) and t > 4:
                done = t
            if done is not None and t > done + TAIL:
                break
        self.states, self.events, self.done = states, events, done
        self.passed, self.stuck = passed, stuck
        return self

    def ok(self):
        if self.done is None or not 12 <= self.done <= 40:
            return False
        np_ = sum(p is not None for p in self.passed)
        if not 2 <= np_ <= 4:
            return False
        pts = sorted(p for p in self.passed if p is not None)
        return pts[0] > 3.5 and pts[-1] > 9  # a slow one keeps us watching

    def audio(self, path, total):
        mix = Mix(total)
        nb = len(self.LEVELS)
        for i in range(nb):
            mix.add(pop(220 + 40 * i, 0.3, i), 0.15 + 0.04 * i, 0.35, (self.xc[i] - CX) / 600)
        for t, kind, i in self.events:
            pan = (self.xc[i] - CX) / 600
            if kind == "squeeze":
                mix.add(squish(180 + 30 * i, 0.9), t, 0.7, pan)
            elif kind == "pass":
                mix.add(piano(midi_hz(72 + [0, 2, 4, 7, 9][i]), 2.0, i), t, 0.75, pan)
                mix.add(pop(500 + 60 * i, 0.2, i), t, 0.5, pan)
            elif kind == "stuck":
                mix.add(pluck(midi_hz(40 + i), 0.8), t, 0.5, pan)
        fanfare(mix, self.done + 0.1, 60)
        mix.write(path, total)

    def setup(self):
        self.f_title = fit(self.title, W - 110, 84)
        self.f_count = font(110)
        self.f_lbl = font(58)
        self.f_res = font(40)
        # static glass tubes
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        ys = np.arange(self.TOP, self.BOT + 1, 4, dtype=float)
        for i, xc in enumerate(self.xc):
            hws = [self.hw(y)[0] for y in ys]
            for sign in (1, -1):
                pts = [(xc + sign * (h + 5), y) for h, y in zip(hws, ys)]
                d.line(pts, fill=(150, 220, 255, 70), width=16)
                d.line(pts, fill=(200, 240, 255, 230), width=5)
            d.line([(xc - self.HW - 5, self.BOT + 5), (xc + self.HW + 5, self.BOT + 5)], fill=(200, 240, 255, 230), width=5)
            text(d, (xc, self.TOP - 45), f"{self.LEVELS[i]}%", self.f_lbl, fill=(255, 255, 255), stroke=5)
        self.static = lay
        self.cols = [hsv(0.0 + 0.16 * i, 0.72, 1.0) for i in range(len(self.LEVELS))]

    def frame(self, bg, fi):
        t, P, passed, stuck = self.states[fi]
        im = Image.fromarray(bg.copy())
        S = 2
        big = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        for i in range(len(self.LEVELS)):
            pts = P[i] + [self.xc[i], 0.0]
            c = pts.mean(0)
            col = self.cols[i]
            d.polygon([(x * S, y * S) for x, y in pts], fill=col + (255,))
            hi = c + (pts - c) * 0.55 + np.array([-0.18, -0.25]) * self.R
            hi = c + (hi - c) * 0.9
            lite = tuple(min(255, int(v * 0.5 + 128)) for v in col)
            inner = c + (pts - c) * 0.42 + np.array([-0.22, -0.3]) * self.R * 0.6
            d.polygon([(x * S, y * S) for x, y in inner], fill=lite + (120,))
            d.line([(x * S, y * S) for x, y in np.vstack([pts, pts[:1]])], fill=tuple(int(v * 0.55) for v in col) + (255,), width=6)
        im = im.convert("RGBA")
        im.alpha_composite(self.static)
        im.alpha_composite(big.resize((W, H), Image.LANCZOS))
        im = glow(im.convert("RGB"), 0.55)
        d = ImageDraw.Draw(im)
        text(d, (CX, 255), self.title, self.f_title)
        n = sum(p is not None for p in passed)
        done = self.done is not None and t >= self.done
        if done:
            text(d, (CX, 420), f"{n} of {len(self.LEVELS)} made it!", fit("5 of 5 made it!", W - 120, 110), fill=(255, 225, 90))
        else:
            text(d, (CX, 420), f"{n}/{len(self.LEVELS)} through", self.f_count)
        for i, xc in enumerate(self.xc):
            if passed[i] is not None:
                text(d, (xc, self.BOT + 75), f"{passed[i]:.1f}s",
                     self.f_res, fill=(120, 255, 140), stroke=4)
            elif stuck[i] is not None:
                text(d, (xc, self.BOT + 75), "STUCK", self.f_res, fill=(255, 110, 110), stroke=4)
        return im


# ------------------------------------------------------------------ floors
class Floors:
    title = "Every floor it breaks doubles\nits power. Can it break all {n}?"
    X0, X1 = 80, 1000
    R, TH = 26.0, 46
    GAPF = 300
    Y0 = 900

    def __init__(self, seed, n=100):
        self.seed, self.rng = seed, random.Random(seed)
        self.n = n
        a = self.rng.uniform(3.5, 6.5)
        b = self.rng.uniform(1.80, 1.87)
        self.hp = [float(math.ceil(a * b ** k)) for k in range(n)]
        self.fy = [self.Y0 + k * self.GAPF for k in range(n)]

    def simulate(self, max_t):
        rng = self.rng
        g, vmax = 2600.0, 3200.0
        x, y = CX + rng.uniform(-200, 200), 380.0
        vx, vy = rng.choice((-1, 1)) * rng.uniform(140, 240), 0.0
        k, hp_left, power = 0, self.hp[0], 1.0
        sub = 4
        dt = 1 / (FPS * sub)
        t, cam = 0.0, y
        states, events, done = [], [], None
        floor_ground = self.fy[-1] + 520
        self.hits = 0
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                vy = min(vy + g * dt, vmax)
                x += vx * dt
                y += vy * dt
                if x < self.X0 + self.R:
                    x, vx = 2 * (self.X0 + self.R) - x, -vx
                elif x > self.X1 - self.R:
                    x, vx = 2 * (self.X1 - self.R) - x, -vx
                if k < self.n and vy > 0 and y + self.R >= self.fy[k]:
                    dmg = min(power, hp_left)
                    hp_left -= dmg
                    if hp_left <= 0:
                        events.append((t, "break", k, x))
                        k += 1
                        power *= 2
                        hp_left = self.hp[k] if k < self.n else 0.0
                        vy *= 0.9
                        if k == self.n:
                            done = t
                    else:
                        self.hits += 1
                        events.append((t, "hit", k, x))
                        y = self.fy[k] - self.R
                        vy = -math.sqrt(2 * g * rng.uniform(120, 200))
                elif k == self.n and y + self.R >= floor_ground and vy > 0:
                    y = floor_ground - self.R
                    vy = -vy * 0.45
                    vx *= 0.8
            cam += (y - cam) * 0.18
            states.append((t, x, y, cam, k, hp_left, power))
            if done is not None and t > done + TAIL + 1.0:
                break
        self.states, self.events, self.done = states, events, done
        return self

    def ok(self):
        return self.done is not None and 22 <= self.done <= 42 and self.hits >= 14

    def audio(self, path, total):
        mix = Mix(total)
        nb = 0
        for t, kind, k, x in self.events:
            pan = (x - CX) / 600
            if kind == "hit":
                mix.add(glass(700 * 2 ** (min(k, 40) / 24), 0.4, k), t, 0.55, pan)
            else:
                nb += 1
                vol = 0.7 if k < 25 else 0.45
                mix.add(crash(0.5, k, 1 + min(k, 60) / 80), t, vol, pan)
                mix.add(piano(penta_hz(min(k, 24), 55), 1.2, k), t, 0.45 if k < 25 else 0.25, pan)
        fanfare(mix, self.done + 0.15, 60)
        mix.write(path, total)

    def setup(self):
        self.f_title = fit(self.title.format(n=self.n), W - 110, 80)
        self.f_floor = font(100)
        self.f_pow = font(66)
        self.f_hp = font(34)
        rng = random.Random(self.seed + 7)
        self.cracks = []
        for k in range(self.n):
            cx = rng.uniform(self.X0 + 120, self.X1 - 120)
            lines = []
            for _ in range(14):
                a = rng.uniform(0, 2 * math.pi)
                pts, px, py = [], cx, 0.0
                for _ in range(4):
                    px += math.cos(a) * rng.uniform(25, 60)
                    py = max(-self.TH / 2 + 3, min(self.TH / 2 - 3, py + math.sin(a) * rng.uniform(4, 12)))
                    a += rng.uniform(-0.6, 0.6)
                    pts.append((px, py))
                lines.append([(cx, 0.0)] + pts)
            self.cracks.append(lines)
        self.shards = {}
        for t, kind, k, x in self.events:
            if kind == "break":
                sh = []
                for _ in range(18):
                    sh.append((rng.uniform(self.X0 + 20, self.X1 - 20), rng.uniform(-260, 260) + (x - CX) * 0.2,
                               rng.uniform(-500, 100), rng.uniform(10, 26), rng.uniform(0, 6.28), rng.uniform(-8, 8)))
                self.shards[k] = (t, sh)
        self.broken_at = {k: t for t, kind, k, x in self.events if kind == "break"}

    def frame(self, bg, fi):
        t, x, y, cam, k, hp_left, power = self.states[fi]
        im = Image.fromarray(bg.copy()).convert("RGBA")
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        off = 1050 - cam
        d.line([(self.X0, 0), (self.X0, H)], fill=(120, 200, 255, 120), width=5)
        d.line([(self.X1, 0), (self.X1, H)], fill=(120, 200, 255, 120), width=5)
        for j in range(max(0, k - 1), self.n):
            sy = self.fy[j] + off
            if sy > H + 60:
                break
            if j < k or sy < -60:
                continue
            hue = (j / self.n) * 0.75 + 0.5
            col = hsv(hue % 1, 0.45, 1.0)
            d.rectangle([self.X0, sy, self.X1, sy + self.TH], fill=col + (70,), outline=col + (230,), width=4)
            d.line([(self.X0 + 10, sy + 9), (self.X1 - 10, sy + 9)], fill=(255, 255, 255, 90), width=3)
            hp = hp_left if j == k else self.hp[j]
            if j == k:
                frac = 1 - hp_left / self.hp[j]
                nl = int(round(frac * len(self.cracks[j])))
                for ln in self.cracks[j][:nl]:
                    d.line([(px, sy + self.TH / 2 + py) for px, py in ln], fill=(255, 255, 255, 220), width=3)
            text(d, (CX, sy + self.TH / 2 + 1), short_num(hp), self.f_hp, fill=(255, 255, 255), stroke=4)
            text(d, (self.X0 + 48, sy + self.TH / 2 + 1), f"{j + 1}", self.f_hp, fill=(200, 230, 255), stroke=4)
        for j in range(max(0, k - 6), k):
            t0, sh = self.shards[j]
            dtt = t - t0
            if dtt > 1.3:
                continue
            a = int(255 * (1 - dtt / 1.3))
            base = self.fy[j] + off + self.TH / 2
            for sx, svx, svy, sz, ang, spin in sh:
                px = sx + svx * dtt
                py = base + svy * dtt + 1300 * dtt * dtt
                an = ang + spin * dtt
                pts = [(px + sz * math.cos(an + q), py + sz * math.sin(an + q)) for q in (0, 2.3, 4.1)]
                d.polygon(pts, fill=(200, 240, 255, a))
        im.alpha_composite(lay)
        im = im.convert("RGB")
        paste_ball(im, x, y + off, self.R, (255, 230, 90))
        im = glow(im, 0.6)
        d = ImageDraw.Draw(im)
        text(d, (CX, 245), self.title.format(n=self.n), self.f_title)
        if self.done is not None and t >= self.done:
            text(d, (CX, 420), f"ALL {self.n} BROKEN!", fit(f"ALL {self.n} BROKEN!", W - 120, 110), fill=(255, 225, 90))
        else:
            text(d, (CX, 420), f"FLOOR {k + 1}/{self.n}", self.f_floor)
        text(d, (CX, 530), f"POWER x{short_num(power)}", self.f_pow, fill=(255, 215, 90))
        return im


# ------------------------------------------------------------------ colorwar
class ColorWar:
    title = "4 colors fight for the board.\nWhich color wins?"
    G, CELL = 32, 30
    X0, Y0 = 60, 640
    BR = 13.0
    PER = 3
    BOUNCE = 0.45   # a ball sometimes smashes on through: bigger swings

    def __init__(self, seed):
        self.seed, self.rng = seed, random.Random(seed)
        self.T = self.rng.uniform(28, 34)
        self.speed = self.rng.uniform(640, 760)
        self.cols = [PAL6[i] for i in (0, 1, 2, 3)]

    def simulate(self, max_t):
        rng, G, C = self.rng, self.G, self.CELL
        r_, c_ = np.mgrid[0:G, 0:G]
        grid = ((r_ >= G // 2) * 2 + (c_ >= G // 2)).astype(np.uint8)
        side = G * C
        pos, vel, own = [], [], []
        for i in [o for o in range(4) for _ in range(self.PER)]:
            own.append(i)
            qr, qc = divmod(i, 2)
            pos.append([self.X0 + (qc + 0.5) * side / 2 + rng.uniform(-80, 80),
                        self.Y0 + (qr + 0.5) * side / 2 + rng.uniform(-80, 80)])
            a = rng.uniform(0, 2 * math.pi)
            vel.append([math.cos(a) * self.speed, math.sin(a) * self.speed])
        sub = 6
        dt = 1 / (FPS * sub)
        t, states, events = 0.0, [], []
        last_snd = [-1.0] * 4
        lead, changes = None, 0
        x0, y0, x1, y1 = self.X0, self.Y0, self.X0 + side, self.Y0 + side
        br = self.BR
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                if t > self.T:
                    continue
                for bi in range(len(pos)):
                    p, v, i = pos[bi], vel[bi], own[bi]
                    p[0] += v[0] * dt
                    p[1] += v[1] * dt
                    if p[0] < x0 + br: p[0], v[0] = 2 * (x0 + br) - p[0], abs(v[0])
                    if p[0] > x1 - br: p[0], v[0] = 2 * (x1 - br) - p[0], -abs(v[0])
                    if p[1] < y0 + br: p[1], v[1] = 2 * (y0 + br) - p[1], abs(v[1])
                    if p[1] > y1 - br: p[1], v[1] = 2 * (y1 - br) - p[1], -abs(v[1])
                    flipped = False
                    for ax in (0, 1):
                        q = list(p)
                        q[ax] += math.copysign(br, v[ax])
                        cc, rr = int((q[0] - x0) // C), int((q[1] - y0) // C)
                        if 0 <= rr < G and 0 <= cc < G and grid[rr, cc] != i:
                            grid[rr, cc] = i
                            if rng.random() < self.BOUNCE:
                                v[ax] = -v[ax]
                            flipped = True
                    if flipped:
                        a = rng.uniform(-0.08, 0.08)
                        ca, sa = math.cos(a), math.sin(a)
                        v[0], v[1] = v[0] * ca - v[1] * sa, v[0] * sa + v[1] * ca
                        if t - last_snd[i] > 0.06:
                            events.append((t, i, p[0]))
                            last_snd[i] = t
            cnt = np.bincount(grid.ravel(), minlength=4)
            ld = int(np.argmax(cnt))
            if t > 3 and t <= self.T and lead is not None and ld != lead and cnt[ld] > cnt[lead]:
                changes += 1
            lead = ld
            states.append((min(t, self.T), grid.copy(), [tuple(p) for p in pos], cnt))
            if t > self.T + TAIL + 0.5:
                break
        self.states, self.events, self.done = states, events, self.T
        self.own = own
        self.changes = changes
        cnt = states[-1][3]
        srt = sorted(cnt, reverse=True)
        self.winner = int(np.argmax(cnt))
        self.margin = srt[0] - srt[1]
        self.meta = dict(winner=self.cols[self.winner][1])
        return self

    def ok(self):
        return self.changes >= 5 and 25 <= self.margin <= 200 and min(self.states[-1][3]) > 40

    def audio(self, path, total):
        mix = Mix(total)
        bases = (60, 64, 67, 71)
        for t, i, x in self.events:
            mix.add(marimba(penta_hz(int(t * 3 + i * 2) % 10, bases[i] - 12), 0.4), t, 0.3, (x - CX) / 600)
        for s in range(5, 0, -1):
            mix.add(pop(880, 0.15, s), self.T - s, 0.5, 0)
        fanfare(mix, self.T + 0.05, 60)
        mix.write(path, total)

    def setup(self):
        self.f_title = fit(self.title, W - 110, 80)
        self.f_timer = font(96)
        self.f_pct = font(40)
        side = self.G * self.CELL
        lay = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for k in range(self.G + 1):
            d.line([(k * self.CELL, 0), (k * self.CELL, side)], fill=(0, 0, 0, 120), width=3)
            d.line([(0, k * self.CELL), (side, k * self.CELL)], fill=(0, 0, 0, 120), width=3)
        d.rectangle([0, 0, side - 1, side - 1], outline=(255, 255, 255, 200), width=4)
        self.gridlay = lay
        self.lut = np.array([[int(v * 0.62) for v in c] for c, _ in self.cols], np.uint8)

    def frame(self, bg, fi):
        t, grid, pos, cnt = self.states[fi]
        im = Image.fromarray(bg.copy())
        side = self.G * self.CELL
        cells = Image.fromarray(self.lut[grid]).resize((side, side), Image.NEAREST).convert("RGBA")
        cells.alpha_composite(self.gridlay)
        im.paste(cells.convert("RGB"), (self.X0, self.Y0))
        d = ImageDraw.Draw(im)
        for (px, py), i in zip(pos, self.own):
            d.ellipse([px - self.BR - 4, py - self.BR - 4, px + self.BR + 4, py + self.BR + 4], fill=(255, 255, 255))
            paste_ball(im, px, py, self.BR, self.cols[i][0])
        im = glow(im, 0.5)
        d = ImageDraw.Draw(im)
        text(d, (CX, 245), self.title, self.f_title)
        tot = self.G * self.G
        if t >= self.T:
            c, name = self.cols[self.winner]
            text(d, (CX, 410), f"{name} WINS!", fit("YELLOW WINS!", W - 140, 116), fill=c)
        else:
            left = self.T - t
            text(d, (CX, 410), f"0:{int(math.ceil(left)):02d}", self.f_timer,
                 fill=(255, 120, 120) if left < 5.5 else (255, 255, 255))
        x = self.X0
        y0, y1 = 510, 590
        for i in range(4):
            w = side * cnt[i] / tot
            d.rounded_rectangle([x, y0, x + w, y1], radius=10, fill=self.cols[i][0])
            if w > 70:
                text(d, (x + w / 2, (y0 + y1) / 2), f"{100 * cnt[i] / tot:.0f}%", self.f_pct, stroke=4)
            x += w
        return im


# ------------------------------------------------------------------ race
class Race:
    title = "Pick a color before the start!\nWhich marble wins?"
    R = 22.0
    XL, XR = 70.0, 1010.0
    GATE_Y, GATE_T = 360.0, 3.0

    # track colors: (glow, line, pegs, bumpers)
    THEMES = [((120, 200, 255), (200, 240, 255), (200, 240, 255), (255, 120, 200)),   # ice
              ((255, 170, 60), (255, 225, 150), (255, 230, 170), (120, 220, 255)),    # gold
              ((210, 110, 255), (240, 200, 255), (245, 210, 255), (90, 255, 190)),    # violet
              ((90, 255, 150), (200, 255, 215), (210, 255, 220), (255, 200, 80))]     # lime

    def __init__(self, seed, n=6, theme=0):
        self.seed, self.rng = seed, random.Random(seed)
        self.n, self.theme = n, self.THEMES[theme % len(self.THEMES)]
        self.pal = PAL8[:n]
        self.build_course()

    def build_course(self):
        rng = self.rng
        segs, pegs = [], []
        XL, XR = self.XL, self.XR
        y = 440.0
        kinds = ["pegs", "zigzag", "funnel", "bumpers", "stairs"]
        order = []
        for _ in range(3):
            k = kinds[:]
            rng.shuffle(k)
            order += k
        order = order[:10]
        for kind in order:
            if kind == "pegs":
                rows = 5
                for r in range(rows):
                    off = 60 if r % 2 else 0
                    for px in np.arange(XL + 70 + off, XR - 50, 120):
                        pegs.append((float(px), y + 60 + r * 100, 12.0))
                y += 60 + rows * 100
            elif kind == "zigzag":
                gap = 165
                if rng.random() < 0.5:
                    segs.append((XL, y + 40, XR - gap, y + 230))
                    segs.append((XR, y + 320, XL + gap, y + 510))
                else:
                    segs.append((XR, y + 40, XL + gap, y + 230))
                    segs.append((XL, y + 320, XR - gap, y + 510))
                y += 600
            elif kind == "funnel":
                gx = rng.uniform(320, 760)
                hw = 58
                segs.append((XL, y + 30, gx - hw, y + 280))
                segs.append((XR, y + 30, gx + hw, y + 280))
                y += 380
            elif kind == "stairs":
                for k in range(5):
                    yy = y + 50 + k * 115
                    if (k + (rng.random() < 0.5)) % 2 == 0:
                        segs.append((XL, yy, XL + 470, yy + 70))
                    else:
                        segs.append((XR, yy, XR - 470, yy + 70))
                y += 50 + 5 * 115 + 60
            else:
                placed = []
                for _ in range(200):
                    if len(placed) == 4:
                        break
                    bx, by = rng.uniform(XL + 130, XR - 130), rng.uniform(y + 90, y + 430)
                    if all(math.hypot(bx - qx, by - qy) > 230 for qx, qy in placed):
                        placed.append((bx, by))
                for bx, by in placed:
                    pegs.append((bx, by, 52.0))
                y += 520
        self.finish = y + 150
        self.ground = self.finish + 300
        segs.append((XL, self.ground, XR, self.ground))
        self.segs = np.array(segs, float)
        self.pegs = np.array(pegs, float)
        self.order_kinds = order

    def simulate(self, max_t):
        rng = self.rng
        n, R = self.n, self.R
        slots = list(range(n))
        rng.shuffle(slots)
        xs = np.linspace(self.XL + 70, self.XR - 70, n)
        P = np.array([[xs[slots[i]] + rng.uniform(-4, 4), self.GATE_Y - R - rng.uniform(0, 30)] for i in range(n)])
        V = np.zeros((n, 2))
        A, B = self.segs[:, :2], self.segs[:, 2:]
        AB = B - A
        L2 = (AB ** 2).sum(1)
        PC, PR = self.pegs[:, :2], self.pegs[:, 2]
        g = 1500.0
        sub = 8
        dt = 1 / (FPS * sub)
        t = 0.0
        fin = [None] * n
        slow = np.zeros(n)
        states, events, last_snd = [], [], [-1.0] * n
        lead, changes, done = None, 0, None
        cam = self.GATE_Y
        e = 0.45
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                V[:, 1] += g * dt
                P += V * dt
                if t < self.GATE_T:
                    m = P[:, 1] > self.GATE_Y - R
                    P[m, 1] = self.GATE_Y - R
                    V[m, 1] = np.minimum(V[m, 1], 0) * 0
                    V[m, 0] *= 0.9
                # walls
                m = P[:, 0] < self.XL + R
                P[m, 0] = self.XL + R; V[m, 0] = np.abs(V[m, 0]) * e
                m = P[:, 0] > self.XR - R
                P[m, 0] = self.XR - R; V[m, 0] = -np.abs(V[m, 0]) * e
                # segments
                AP = P[:, None, :] - A[None]
                tt = np.clip((AP * AB[None]).sum(2) / L2[None], 0, 1)
                Cp = A[None] + tt[..., None] * AB[None]
                D = P[:, None, :] - Cp
                dist = np.sqrt((D ** 2).sum(2))
                ii, jj = np.nonzero(dist < R)
                hits = [(i, D[i, j] / max(dist[i, j], 1e-6), R - dist[i, j]) for i, j in zip(ii, jj)]
                # pegs
                if len(PC):
                    D2 = P[:, None, :] - PC[None]
                    d2 = np.sqrt((D2 ** 2).sum(2))
                    ii, jj = np.nonzero(d2 < R + PR[None])
                    hits += [(i, D2[i, j] / max(d2[i, j], 1e-6), R + PR[j] - d2[i, j]) for i, j in zip(ii, jj)]
                for i, nrm, pen in hits:
                    P[i] += nrm * pen
                    vn = V[i] @ nrm
                    if vn < 0:
                        V[i] -= (1 + e) * vn * nrm
                        V[i] -= (V[i] - (V[i] @ nrm) * nrm) * 0.004
                        if -vn > 260 and t - last_snd[i] > 0.08:
                            events.append((t, "hit", i, min(1.0, -vn / 900)))
                            last_snd[i] = t
                # marble-marble
                for i in range(n):
                    for j in range(i + 1, n):
                        dv = P[i] - P[j]
                        dd = math.hypot(dv[0], dv[1])
                        if dd < 2 * R and dd > 1e-6:
                            nrm = dv / dd
                            pen = 2 * R - dd
                            P[i] += nrm * pen / 2
                            P[j] -= nrm * pen / 2
                            rel = (V[i] - V[j]) @ nrm
                            if rel < 0:
                                imp = -(1 + 0.6) * rel / 2
                                V[i] += imp * nrm
                                V[j] -= imp * nrm
                sp = np.hypot(V[:, 0], V[:, 1])
                V[sp > 1600] *= (1600 / sp[sp > 1600])[:, None]
            # per frame: stuck nudges, finish, leader
            sp = np.hypot(V[:, 0], V[:, 1])
            for i in range(n):
                if t > self.GATE_T and fin[i] is None:
                    slow[i] = slow[i] + 1 / FPS if sp[i] < 25 else 0
                    if slow[i] > 1.2:
                        V[i] += [rng.choice((-1, 1)) * rng.uniform(150, 250), -120]
                        slow[i] = 0
                    if P[i, 1] > self.finish:
                        fin[i] = t
                        events.append((t, "finish", i, sum(f is not None for f in fin)))
            racing = [i for i in range(n) if fin[i] is None]
            ld = int(np.argmax(P[:, 1]))
            if t > self.GATE_T + 1.5 and all(f is None for f in fin):
                if lead is not None and ld != lead:
                    changes += 1
            lead = ld
            winner_done = any(f is not None for f in fin)
            target = P[ld, 1] if not winner_done else (P[racing, 1].max() if racing else self.finish)
            target = max(target, self.GATE_Y)
            cam += (target - cam) * 0.08
            if all(f is not None for f in fin) and done is None:
                done = t
            order = sorted(range(n), key=lambda i: (fin[i] if fin[i] is not None else 1e9, -P[i, 1]))
            states.append((t, P.copy(), cam, order, list(fin)))
            if done is not None and t > done + TAIL:
                break
        self.states, self.events, self.done = states, events, done
        self.changes = changes
        fins = [f for f in fin if f is not None]
        self.win_t = min(fins) if fins else None
        self.winner = fin.index(self.win_t) if fins else None
        if fins:
            self.meta = dict(winner=self.pal[self.winner][1], marbles=self.n)
        return self

    def ok(self):
        if self.done is None or self.win_t is None:
            return False
        return 18 <= self.win_t <= 36 and self.changes >= 3 and self.done - self.win_t <= 9

    def audio(self, path, total):
        mix = Mix(total)
        for s in (3, 2, 1):
            mix.add(pop(660, 0.18, s), self.GATE_T - s, 0.6, 0)
        mix.add(pop(1320, 0.3, 9), self.GATE_T, 0.8, 0)
        for t, kind, i, v in self.events:
            pan = 0.0
            if kind == "hit":
                mix.add(marimba(penta_hz(i * 2 + int(t * 2) % 3, 60), 0.35), t, 0.15 + 0.3 * v, pan)
            else:
                place = v
                if place == 1:
                    fanfare(mix, t + 0.05, 60)
                else:
                    mix.add(piano(midi_hz(72 - 2 * place), 1.4, place), t, 0.5, pan)
        mix.write(path, total)

    def setup(self):
        self.f_title = fit(self.title, W - 110, 78)
        self.f_big = font(220)
        self.f_rank = font(38)
        self.f_win = fit("PURPLE WINS!", W - 140, 116)
        Hc = int(self.ground + 1400)
        lay = Image.new("RGBA", (W, Hc), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        gl, ln, pg, bp = self.theme
        for xw in (self.XL, self.XR):
            d.line([(xw, 0), (xw, Hc)], fill=gl + (70,), width=16)
            d.line([(xw, 0), (xw, Hc)], fill=ln + (230,), width=5)
        for x1, y1, x2, y2 in self.segs:
            d.line([(x1, y1), (x2, y2)], fill=gl + (70,), width=18)
            d.line([(x1, y1), (x2, y2)], fill=ln + (240,), width=7)
        for px, py, pr in self.pegs:
            col = bp if pr > 30 else pg
            d.ellipse([px - pr - 5, py - pr - 5, px + pr + 5, py + pr + 5], fill=col + (60,))
            d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=col + (235,))
        sq = 30
        for k, x in enumerate(np.arange(self.XL, self.XR, sq)):
            for r in range(2):
                if (k + r) % 2 == 0:
                    d.rectangle([x, self.finish - sq + r * sq, x + sq, self.finish + r * sq], fill=(255, 255, 255, 200))
        text(d, (CX, self.finish - 70), "FINISH", font(70), fill=(255, 255, 255), stroke=6)
        self.course = lay

    def frame(self, bg, fi):
        t, P, cam, order, fin = self.states[fi]
        im = Image.fromarray(bg.copy()).convert("RGBA")
        top = int(round(cam - 1050))
        if top >= 0:
            crop = self.course.crop((0, top, W, top + H))
            im.alpha_composite(crop)
        else:
            crop = self.course.crop((0, 0, W, top + H))
            im.alpha_composite(crop, (0, -top))
        if t < self.GATE_T:
            gy = self.GATE_Y - top
            ImageDraw.Draw(im).line([(self.XL, gy), (self.XR, gy)], fill=(255, 90, 90, 255), width=8)
        im = im.convert("RGB")
        for i in range(len(P)):
            paste_ball(im, P[i, 0], P[i, 1] - top, self.R, self.pal[i][0])
        im = glow(im, 0.55)
        d = ImageDraw.Draw(im)
        text(d, (CX, 240), self.title, self.f_title)
        if t < self.GATE_T:
            text(d, (CX, 960), str(int(math.ceil(self.GATE_T - t))), self.f_big)
        elif t < self.GATE_T + 0.7:
            text(d, (CX, 960), "GO!", self.f_big, fill=(120, 255, 140))
        if self.win_t is not None and t >= self.win_t:
            c, name = self.pal[self.winner]
            text(d, (CX, 410), f"{name} WINS!", self.f_win, fill=c)
        # live standings
        y = 520
        gap = min(150, (W - 140) / self.n)
        for rank, i in enumerate(order):
            x = CX + (rank - (self.n - 1) / 2) * gap
            paste_ball(im, x, y, 30 if self.n <= 6 else 26, self.pal[i][0])
            text(d, (x, y), str(rank + 1), self.f_rank, stroke=4)
        return im
