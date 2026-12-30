#!/usr/bin/env python3
"""Higher-quality satisfying Shorts, built on the mechanics behind the most-watched ones.

Modes (each copies a mechanic that pulls millions of views, not anyone's look):
  escape    one ball inside hundreds of thin rotating rings; touching a ring's gap breaks it.
            "Can the ball escape 300 rings?"  (top examples: 86M, 37M, 1.5M views)
  song      every bounce plays the next note of a public-domain tune; the ball grows and
            leaves strings to every point it touched.  "Which song is the ball playing?" (39M, 27M)
  multiply  every bounce adds one more ball, until the ring cannot hold them.  (2.7M, 1.9M, 1.3M)
  grow      the ball grows every bounce until it fills the circle.  (10.9M)
  trap      the ball's path becomes a wall after every bounce, until it is trapped.
  gap       the opening shrinks every bounce: escape before it closes?
  sides     a triangle gains a side every bounce until it is a circle.

What changed against ballgen.py / satisfy.py: 60 fps, glow, antialiased ring field,
stereo sound with reverb and a piano voice, a big counter, and an ending with a payoff.
The physics is still honest: we only pick seeds whose outcome lands at a watchable time.

    python3 viral.py --mode escape --out out_viral/escape.mp4
    python3 viral.py --mode song --song jingle --out out_viral/song.mp4
    python3 viral.py --mode multiply --out out_viral/multiply.mp4
"""
import argparse, colorsys, json, math, os, random, subprocess, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 60
CX, CY = W // 2, 1060
SR = 44100
TAIL = 2.6


def font(size, black=True):
    for p in ("/usr/share/fonts/opentype/inter/Inter-Black.otf" if black else
              "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def hue_lut(n=1024, s=0.82, v=1.0, h0=0.0, h1=1.0):
    return np.array([[int(255 * c) for c in colorsys.hsv_to_rgb((h0 + (h1 - h0) * i / n) % 1, s, v)]
                     for i in range(n)], dtype=np.uint8)


def hsv(h, s=0.8, v=1.0):
    return tuple(int(255 * c) for c in colorsys.hsv_to_rgb(h % 1, s, v))


def background():
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt((x - CX) ** 2 + ((y - CY) * 0.8) ** 2) / 1100
    d = np.clip(d, 0, 1)[..., None]
    inner, outer = np.array([24, 20, 44], np.float32), np.array([4, 4, 10], np.float32)
    return (inner * (1 - d) + outer * d).astype(np.uint8)


def glow(im, strength=0.9, radius=6):
    small = im.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(radius))
    up = np.asarray(small.resize((W, H), Image.BILINEAR), dtype=np.uint16)
    base = np.asarray(im, dtype=np.uint16)
    return Image.fromarray(np.minimum(255, base + (up * strength).astype(np.uint16)).astype(np.uint8))


def text(d, xy, s, f, fill=(255, 255, 255), stroke=7, anchor="mm"):
    lines = s.split("\n")
    lh = int(f.size * 1.15)
    y0 = xy[1] - (len(lines) - 1) * lh // 2
    for k, line in enumerate(lines):
        d.text((xy[0], y0 + k * lh), line, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=(0, 0, 0))


def fit(s, max_w, size, min_size=40, black=True):
    s = max(s.split("\n"), key=len)
    for z in range(size, min_size - 1, -2):
        f = font(z, black)
        if f.getlength(s) <= max_w:
            return f
    return font(min_size, black)


def ball_sprite(r, col, cache={}):
    key = (int(r), col)
    if key not in cache:
        r = max(2, int(r))
        size = int(r * 3.2) * 2 + 2
        im = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
        dd = ImageDraw.Draw(im)
        c = size
        dd.ellipse([c - 2 * r, c - 2 * r, c + 2 * r, c + 2 * r], fill=col + (90,))
        im = im.filter(ImageFilter.GaussianBlur(r * 0.9))
        dd = ImageDraw.Draw(im)
        dd.ellipse([c - 2 * r, c - 2 * r, c + 2 * r, c + 2 * r], fill=col + (255,))
        hi = tuple(min(255, int(v * 0.45 + 255 * 0.55)) for v in col)
        dd.ellipse([c - r * 1.1, c - r * 1.3, c + r * 0.3, c + r * 0.1], fill=hi + (200,))
        cache[key] = im.resize((size, size), Image.LANCZOS)
    return cache[key]


def paste_ball(im, x, y, r, col):
    s = ball_sprite(r, col)
    im.paste(s, (int(x - s.width / 2), int(y - s.height / 2)), s)


def mmss(t):
    return f"{int(t) // 60}:{int(t) % 60:02d}"


# ------------------------------------------------------------------ audio
class Mix:
    def __init__(self, total):
        self.buf = np.zeros((2, int(SR * (total + 3))), np.float32)

    def add(self, sig, at, vol=1.0, pan=0.0):
        i = int(at * SR)
        if i >= self.buf.shape[1] or i < 0:
            return
        j = min(self.buf.shape[1], i + len(sig))
        a = (pan + 1) * math.pi / 4
        self.buf[0, i:j] += sig[: j - i] * vol * math.cos(a)
        self.buf[1, i:j] += sig[: j - i] * vol * math.sin(a)

    def write(self, path, total, wet=0.22):
        n = int(SR * total)
        ir_n = int(SR * 1.4)
        rng = np.random.default_rng(3)
        out = []
        for ch in range(2):
            ir = rng.standard_normal(ir_n).astype(np.float32) * np.exp(-np.arange(ir_n) / SR * 4.2)
            ir[: int(SR * 0.012)] = 0
            x = self.buf[ch]
            m = 1 << int(math.ceil(math.log2(len(x) + ir_n)))
            rev = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(ir, m), m)[: len(x)]
            rev /= max(1e-9, np.max(np.abs(rev)))
            out.append(x / max(1e-9, np.max(np.abs(x))) + wet * rev)
        y = np.stack(out)[:, :n]
        fade = int(SR * 0.6)
        y[:, -fade:] *= np.linspace(1, 0, fade)
        y = y / max(1e-9, np.max(np.abs(y))) * 0.89
        with wave.open(path, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((y.T * 32767).astype(np.int16).tobytes())


def env_t(dur):
    return np.arange(int(SR * dur)) / SR


def piano(freq, dur=1.8, seed=0):
    t = env_t(dur)
    out = np.zeros_like(t)
    for k in range(1, 11):
        f = freq * k * math.sqrt(1 + 0.0004 * k * k)
        if f > 16000:
            break
        amp = 1 / k ** 1.4
        dec = 1.6 + 0.9 * k
        for det in (-0.0006, 0.0006):
            out += amp * 0.5 * np.sin(2 * np.pi * f * (1 + det) * t) * np.exp(-t * dec)
    click = np.random.default_rng(seed).standard_normal(len(t)) * np.exp(-t * 400) * 0.08
    return ((out + click) * np.minimum(1, t / 0.003)).astype(np.float32)


def marimba(freq, dur=0.6):
    t = env_t(dur)
    s = np.sin(2 * np.pi * freq * t) * np.exp(-t * 9) + 0.35 * np.sin(2 * np.pi * freq * 3.93 * t) * np.exp(-t * 28)
    return (s * np.minimum(1, t / 0.002)).astype(np.float32)


def pop(freq, dur=0.16, seed=0):
    t = env_t(dur)
    f = freq * (1 + 0.6 * np.exp(-t * 60))
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-t * 26) + 0.25 * np.sin(2 * ph) * np.exp(-t * 40)
    s += np.random.default_rng(seed).standard_normal(len(t)) * np.exp(-t * 300) * 0.3
    return s.astype(np.float32)


def pluck(freq, dur=0.5):
    t = env_t(dur)
    s = sum(np.sin(2 * np.pi * freq * k * t) * np.exp(-t * (6 + 5 * k)) / k for k in range(1, 6))
    return (s * np.minimum(1, t / 0.002)).astype(np.float32)


def midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


PENTA = [0, 2, 4, 7, 9]


def penta_hz(i, base=60):
    o, k = divmod(i, 5)
    return midi_hz(base + 12 * o + PENTA[k])


def fanfare(mix, at, root=60):
    for k, m in enumerate((0, 4, 7, 12, 16, 19, 24)):
        mix.add(piano(midi_hz(root + m), 2.4, k), at + 0.06 * k, 0.32, (k - 3) / 4)


# ------------------------------------------------------------------ ring field (escape)
class Escape:
    title = "Can the ball escape {n} rings?"

    def __init__(self, seed, n=300, gap_deg=44.0, gexp=0.8):
        self.n, self.gexp = n, gexp
        rng = random.Random(seed)
        self.seed = seed
        self.r0, self.r1 = 150.0, 505.0
        self.sp = (self.r1 - self.r0) / n
        self.gap = math.radians(gap_deg + rng.uniform(-3, 3))
        self.twist = math.radians(rng.uniform(1.0, 3.5)) * rng.choice((-1, 1))
        self.omega = rng.uniform(0.9, 1.4) * rng.choice((-1, 1))
        self.wind = rng.uniform(0.15, 0.4)
        self.phase0 = rng.uniform(0, 2 * math.pi)
        self.rng = rng
        radii = self.r0 + np.arange(n) * self.sp
        self.gaps = self.gap * (330.0 / radii) ** self.gexp

    def gap_at(self, k, t):
        return self.phase0 + k * self.twist + self.omega * (1 + self.wind * k / self.n) * t

    def simulate(self, max_t):
        rng = self.rng
        x, y = CX + rng.uniform(-20, 20), CY + rng.uniform(-20, 20)
        a = rng.uniform(0, 2 * math.pi)
        vx, vy, br, g = 600 * math.cos(a), 600 * math.sin(a), 13.0, 1250.0
        sub = 8
        dt = 1 / (FPS * sub)
        t, active = 0.0, 0
        events, states, done = [], [], None
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                vy += g * dt
                x += vx * dt
                y += vy * dt
                while active < self.n:
                    R = self.r0 + active * self.sp
                    dx, dy = x - CX, y - CY
                    d = math.hypot(dx, dy)
                    if d + br < R:
                        break
                    marg = math.asin(min(1, br / R))
                    rel = (math.atan2(dy, dx) - self.gap_at(active, t)) % (2 * math.pi)
                    if marg < rel < self.gaps[active] - marg:
                        events.append((t, "break", active, x))
                        active += 1
                        if active == self.n:
                            done = t
                        continue
                    nx, ny = dx / d, dy / d
                    x, y = CX + nx * (R - br), CY + ny * (R - br)
                    dot = vx * nx + vy * ny
                    if dot > 0:
                        vx, vy = vx - 2 * dot * nx, vy - 2 * dot * ny
                        k = rng.uniform(-70, 70)
                        vx, vy = vx - ny * k, vy + nx * k
                        s = math.hypot(vx, vy)
                        s2 = min(1500, max(650, s))
                        vx, vy = vx / s * s2, vy / s * s2
                        events.append((t, "bounce", active, x))
                    break
            states.append((t, x, y, active))
            if done is not None and t > done + TAIL:
                break
        self.events, self.states, self.done, self.br = events, states, done, br
        return self

    def ok(self, lo=30, hi=48):
        if self.done is None or not lo <= self.done <= hi:
            return False
        br = [e[0] for e in self.events if e[1] == "break"]
        half = sum(1 for b in br if b < self.done / 2) / self.n
        if not 0.3 <= half <= 0.68:
            return False
        gaps = np.diff([0.0] + br)
        return gaps.max() < 6.0 and br[0] > 0.8

    # ---- audio
    def audio(self, path, total):
        mix = Mix(total)
        last_b = last_p = -1
        for t, kind, k, x in self.events:
            pan = (x - CX) / 600
            if kind == "break" and t - last_p > 0.028:
                p = k / self.n
                mix.add(pop(penta_hz(int(p * 17)), seed=k), t, 0.55, pan)
                last_p = t
            elif kind == "bounce" and t - last_b > 0.06:
                mix.add(marimba(midi_hz(45 + (k * 7) % 12)), t, 0.5, pan)
                last_b = t
        fanfare(mix, self.done, 67)
        mix.write(path, total)

    # ---- video
    def setup(self):
        S = int(self.r1 + 12)
        self.box = (CX - S, CY - S, CX + S, CY + S)
        y, x = np.mgrid[-S:S, -S:S].astype(np.float32)
        self.R = np.sqrt(x * x + y * y)
        self.TH = np.arctan2(y, x)
        self.K = np.floor((self.R - self.r0) / self.sp).astype(np.int32)
        self.lut = hue_lut(self.n, 0.78, 1.0, 0.0, 0.83)
        self.ringfrac = ((self.R - self.r0) / self.sp) % 1.0
        self.stripe = 0.78 + 0.22 * np.cos(2 * np.pi * (self.R - self.r0) / (self.sp * 6))
        self.trail = []
        self.particles = []
        self.prng = random.Random(11)
        self.bi = 0
        self.f_title = fit(self.title.format(n=self.n), W - 110, 86)
        self.f_count = font(150)
        self.f_small = font(52, False)

    def frame(self, bg, fi):
        t, bx, by, active = self.states[fi]
        arr = bg.copy()
        x0, y0, x1, y1 = self.box
        sub = arr[y0:y1, x0:x1]
        R, K = self.R, self.K
        Rin = self.r0 + active * self.sp
        valid = (K >= active) & (K < self.n)
        if valid.any():
            kk = np.clip(K, 0, self.n - 1)
            g = (self.phase0 + kk * self.twist + self.omega * (1 + self.wind * kk / self.n) * t)
            gp = self.gaps[kk]
            rel = (self.TH - g) % (2 * np.pi)
            dist = np.where(rel < gp, -np.minimum(rel, gp - rel), np.minimum(rel - gp, 2 * np.pi - rel)) * R
            a = np.clip(dist + 0.5, 0, 1)
            a *= np.clip(R - Rin + 0.5, 0, 1) * np.clip(self.r1 - R + 0.5, 0, 1)
            if self.sp >= 3:
                a *= 0.55 + 0.45 * np.sin(np.pi * self.ringfrac)
            else:
                a *= self.stripe
            a = np.where(valid, a, 0)[..., None]
            col = self.lut[kk]
            sub[:] = (sub * (1 - a) + col * a).astype(np.uint8)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im, "RGBA")
        while self.bi < len(self.events) and self.events[self.bi][0] <= t:
            et, kind, k, _ = self.events[self.bi]
            self.bi += 1
            if kind != "break":
                continue
            Rk = self.r0 + k * self.sp
            col = tuple(int(c) for c in self.lut[k])
            for _ in range(5):
                a = self.prng.uniform(0, 2 * math.pi)
                s = self.prng.uniform(80, 420)
                self.particles.append([et, CX + Rk * math.cos(a), CY + Rk * math.sin(a),
                                       math.cos(a) * s, math.sin(a) * s - 150, col])
        alive = []
        for p in self.particles:
            age = t - p[0]
            if age > 2.2:
                continue
            alive.append(p)
            px, py = p[1] + p[3] * age, p[2] + p[4] * age + 600 * age * age
            s = 5 * max(0, 1 - age / 2.2) + 1
            d.rectangle([px - s, py - s, px + s, py + s], fill=p[5] + (int(255 * max(0, 1 - age / 2.2)),))
        self.particles = alive[-1500:]
        if self.done is not None and t >= self.done and not getattr(self, "confetti", None):
            self.confetti = True
            for k in range(420):
                a = self.prng.uniform(0, 2 * math.pi)
                s = self.prng.uniform(200, 1300)
                self.particles.append([t, bx, by, math.cos(a) * s, math.sin(a) * s - 500,
                                       hsv(self.prng.random(), 0.75, 1.0)])
        self.trail.append((bx, by))
        self.trail = self.trail[-14:]
        for k, (tx, ty) in enumerate(self.trail[:-1]):
            f = (k + 1) / len(self.trail)
            rr = self.br * (0.3 + 0.6 * f)
            d.ellipse([tx - rr, ty - rr, tx + rr, ty + rr], fill=(255, 255, 255, int(150 * f)))
        paste_ball(im, bx, by, self.br, (255, 255, 255))
        im = glow(im)
        d = ImageDraw.Draw(im)
        text(d, (CX, 285), self.title.format(n=self.n), self.f_title)
        left = self.n - active
        if self.done is not None and t >= self.done:
            text(d, (CX, 455), "ESCAPED!", font(150), fill=(255, 225, 90))
            text(d, (CX, 1660), f"{self.n} rings in {mmss(self.done)}", self.f_small, stroke=5)
        else:
            text(d, (CX, 455), f"{left}", self.f_count, fill=tuple(int(c) for c in self.lut[min(active, self.n - 1)]))
            text(d, (CX, 1660), "rings left", self.f_small, fill=(210, 210, 225), stroke=5)
        return im


# ------------------------------------------------------------------ song
SONGS = {  # public-domain melodies, MIDI note numbers
    "jingle": ("Jingle Bells", [64, 64, 64, 64, 64, 64, 64, 67, 60, 62, 64, 65, 65, 65, 65, 65, 64, 64, 64, 64,
                                64, 62, 62, 64, 62, 67, 64, 64, 64, 64, 64, 64, 64, 67, 60, 62, 64, 65, 65, 65,
                                65, 65, 64, 64, 64, 67, 67, 65, 62, 60]),
    "ode": ("Ode to Joy", [64, 64, 65, 67, 67, 65, 64, 62, 60, 60, 62, 64, 64, 62, 62, 64, 64, 65, 67, 67, 65,
                           64, 62, 60, 60, 62, 64, 62, 60, 60]),
    "elise": ("Für Elise", [76, 75, 76, 75, 76, 71, 74, 72, 69, 60, 64, 69, 71, 64, 68, 71, 72, 64, 76, 75, 76,
                            75, 76, 71, 74, 72, 69, 60, 64, 69, 71, 64, 72, 71, 69]),
    "mountain": ("In the Hall of the Mountain King", [59, 61, 62, 64, 66, 62, 66, 65, 61, 65, 64, 60, 64, 59, 61,
                                                       62, 64, 66, 62, 66, 71, 69, 66, 62, 66, 69]),
    "merry": ("We Wish You a Merry Christmas", [62, 67, 67, 69, 67, 66, 64, 64, 64, 69, 69, 71, 69, 67, 66, 62,
                                                62, 71, 71, 72, 71, 69, 67, 64, 62, 62, 64, 69, 66, 67]),
}


class Song:
    title = "Which song is the ball playing?"

    def __init__(self, seed, song="jingle", target_notes=60):
        self.seed, self.rng = seed, random.Random(seed)
        self.name, self.notes = SONGS[song]
        self.Rw, self.thick = 440.0, 16
        self.r0 = 22.0
        self.total_notes = len(self.notes) * max(1, round(target_notes / len(self.notes)))
        self.grow = (0.33 * self.Rw - self.r0) / self.total_notes

    def simulate(self, max_t):
        rng = self.rng
        x, y = CX + rng.uniform(-60, 60), CY - rng.uniform(80, 200)
        a = rng.uniform(0, 2 * math.pi)
        vx, vy, r, g = 900 * math.cos(a), 900 * math.sin(a), self.r0, 2600.0
        sub, t = 8, 0.0
        dt = 1 / (FPS * sub)
        events, states, done = [], [], None
        hits = 0
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                vy += g * dt
                x += vx * dt
                y += vy * dt
                dx, dy = x - CX, y - CY
                d = math.hypot(dx, dy)
                if d + r >= self.Rw:
                    nx, ny = dx / d, dy / d
                    dot = vx * nx + vy * ny
                    if dot > 0:
                        vx, vy = vx - 2 * dot * nx, vy - 2 * dot * ny
                        k = rng.uniform(-90, 90)
                        vx, vy = vx - ny * k, vy + nx * k
                        s = math.hypot(vx, vy)
                        s2 = min(1900, max(1150, s))
                        vx, vy = vx / s * s2, vy / s * s2
                        if done is None:
                            events.append((t, hits, CX + nx * self.Rw, CY + ny * self.Rw))
                            hits += 1
                            r = min(r + self.grow, self.Rw * 0.4)
                            if hits >= self.total_notes:
                                done = t
                    x, y = CX + nx * (self.Rw - r), CY + ny * (self.Rw - r)
            states.append((t, x, y, r, hits))
            if done is not None and t > done + TAIL + 0.6:
                break
        self.events, self.states, self.done = events, states, done
        return self

    def ok(self, lo=20, hi=42):
        if self.done is None or not lo <= self.done <= hi:
            return False
        ts = [e[0] for e in self.events]
        gaps = np.diff([0.0] + ts)
        return gaps.max() < 1.1 and gaps[1:].min() > 0.11

    def audio(self, path, total):
        mix = Mix(total)
        for t, i, px, _ in self.events:
            m = self.notes[i % len(self.notes)]
            mix.add(piano(midi_hz(m), 1.8, i), t, 0.6, (px - CX) / 600)
            mix.add(piano(midi_hz(m - 12), 1.2, i + 999), t, 0.18, 0)
        fanfare(mix, self.done + 0.35, 60)
        mix.write(path, total, wet=0.28)

    def setup(self):
        S = int(self.Rw + self.thick + 8)
        self.box = (CX - S, CY - S, CX + S, CY + S)
        y, x = np.mgrid[-S:S, -S:S].astype(np.float32)
        R = np.sqrt(x * x + y * y)
        self.ring_a = (np.clip(R - self.Rw + 0.5, 0, 1) * np.clip(self.Rw + self.thick - R + 0.5, 0, 1))[..., None]
        self.TH = (np.arctan2(y, x) / (2 * np.pi)) % 1.0
        self.lut = hue_lut(1024, 0.75, 1.0)
        self.ei = 0
        self.flash = []
        self.f_title = fit(self.title, W - 110, 84)
        self.f_count = font(110)
        self.f_small = font(52, False)

    def frame(self, bg, fi):
        t, bx, by, r, hits = self.states[fi]
        arr = bg.copy()
        x0, y0, x1, y1 = self.box
        sub = arr[y0:y1, x0:x1]
        idx = ((self.TH + t * 0.06) % 1.0 * 1023).astype(np.int32)
        col = self.lut[idx]
        sub[:] = (sub * (1 - self.ring_a) + col * self.ring_a).astype(np.uint8)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im, "RGBA")
        while self.ei < len(self.events) and self.events[self.ei][0] <= t:
            self.flash.append(self.events[self.ei])
            self.ei += 1
        pts = self.flash[-140:]
        bcol = hsv(hits * 0.045, 0.7, 1.0)
        for k, (et, i, px, py) in enumerate(pts):
            c = hsv(i * 0.045, 0.75, 1.0)
            fade = 0.25 + 0.75 * (k + 1) / len(pts)
            d.line([(px, py), (bx, by)], fill=c + (int(170 * fade),), width=3)
        for et, i, px, py in pts[-12:]:
            age = t - et
            if age < 0.45:
                rr = 10 + 70 * age
                d.ellipse([px - rr, py - rr, px + rr, py + rr], outline=(255, 255, 255, int(255 * (1 - age / 0.45))), width=4)
        paste_ball(im, bx, by, r, bcol)
        im = glow(im, 0.85)
        d = ImageDraw.Draw(im)
        text(d, (CX, 290), self.title, self.f_title)
        if self.done is not None and t >= self.done + 0.35:
            text(d, (CX, 450), "It was...", font(70, False), fill=(220, 220, 235))
            text(d, (CX, 1655), self.name, fit(self.name, W - 100, 96), fill=(255, 225, 90))
        else:
            text(d, (CX, 450), f"{hits}", self.f_count, fill=bcol)
            text(d, (CX, 1655), "Comment your guess!", self.f_small, fill=(210, 210, 225), stroke=5)
        return im


# ------------------------------------------------------------------ multiply
class Multiply:
    title = "Every bounce adds a ball.\nCan it reach {n}?"

    def __init__(self, seed, target=2027, speed=330.0):
        self.seed, self.rng = seed, np.random.default_rng(seed)
        self.target, self.speed = target, speed
        self.Rw, self.thick, self.br = 440.0, 16, 7.0

    def simulate(self, max_t):
        rng = self.rng
        a = rng.uniform(0, 2 * np.pi)
        X = np.array([CX + rng.uniform(-40, 40)]); Y = np.array([CY + rng.uniform(-40, 40)])
        VX = np.array([self.speed * math.cos(a)]); VY = np.array([self.speed * math.sin(a)])
        HU = np.array([rng.uniform(0, 1)])
        sub, t = 3, 0.0
        dt = 1 / (FPS * sub)
        states, events, done = [], [], None
        lim = self.Rw - self.br
        for _ in range(int(max_t * FPS)):
            new = []
            for _ in range(sub):
                t += dt
                X += VX * dt
                Y += VY * dt
                if done is not None:
                    continue
                dx, dy = X - CX, Y - CY
                d = np.hypot(dx, dy)
                hit = d >= lim
                if hit.any():
                    nx, ny = dx[hit] / d[hit], dy[hit] / d[hit]
                    dot = VX[hit] * nx + VY[hit] * ny
                    rvx, rvy = VX[hit] - 2 * dot * nx, VY[hit] - 2 * dot * ny
                    VX[hit], VY[hit] = rvx, rvy
                    X[hit], Y[hit] = CX + nx * lim, CY + ny * lim
                    room = self.target - len(X) - sum(len(n[0]) for n in new)
                    if room > 0:
                        m = min(room, int(hit.sum()))
                        ang = rng.uniform(-0.45, 0.45, m)
                        ca, sa = np.cos(ang), np.sin(ang)
                        nvx = rvx[:m] * ca - rvy[:m] * sa
                        nvy = rvx[:m] * sa + rvy[:m] * ca
                        new.append((X[hit][:m].copy(), Y[hit][:m].copy(), nvx, nvy, HU[hit][:m] + 0.11))
                        for px in X[hit][:m][:3]:
                            events.append((t, "spawn", float(px)))
            for nx_, ny_, nvx, nvy, nh in new:
                X, Y = np.concatenate([X, nx_]), np.concatenate([Y, ny_])
                VX, VY = np.concatenate([VX, nvx]), np.concatenate([VY, nvy])
                HU = np.concatenate([HU, nh])
            if done is None and len(X) >= self.target:
                done = t
                events.append((t, "burst", CX))
                dx, dy = X - CX, Y - CY
                d = np.maximum(1, np.hypot(dx, dy))
                boost = rng.uniform(1.6, 3.2, len(X))
                VX, VY = VX * 0.4 + dx / d * self.speed * boost, VY * 0.4 + dy / d * self.speed * boost
            states.append((t, X.copy(), Y.copy(), HU.copy(), min(len(X), self.target)))
            if done is not None and t > done + TAIL:
                break
        self.states, self.events, self.done = states, events, done
        return self

    def ok(self, lo=17, hi=34):
        return self.done is not None and lo <= self.done <= hi

    def audio(self, path, total):
        mix = Mix(total)
        per_frame = {}
        for t, kind, px in self.events:
            if kind == "spawn":
                per_frame.setdefault(int(t * FPS), []).append((t, px))
        rng = random.Random(self.seed)
        cnt = 0
        for f in sorted(per_frame):
            evs = per_frame[f][:3]
            for t, px in evs:
                cnt += 1
                mix.add(pluck(penta_hz(rng.randrange(0, 14), 60)), t, 0.35 / math.sqrt(len(evs)), (px - CX) / 600)
        k = int(SR * 0.9)
        noise = np.random.default_rng(5).standard_normal(k).astype(np.float32) * np.exp(-np.arange(k) / SR * 5)
        mix.add(noise, self.done, 0.5)
        mix.add(pop(90, 0.8), self.done, 1.0)
        fanfare(mix, self.done + 0.1, 62)
        mix.write(path, total)

    def setup(self):
        S = int(self.Rw + self.thick + 8)
        self.box = (CX - S, CY - S, CX + S, CY + S)
        y, x = np.mgrid[-S:S, -S:S].astype(np.float32)
        R = np.sqrt(x * x + y * y)
        self.ring_a = (np.clip(R - self.Rw + 0.5, 0, 1) * np.clip(self.Rw + self.thick - R + 0.5, 0, 1))[..., None]
        self.TH = np.arctan2(y, x)
        self.lut = hue_lut(1024, 0.75, 1.0)
        self.frags = None
        self.f_title = fit(self.title.format(n=self.target), W - 110, 84)
        self.f_count = font(140)
        self.f_small = font(52, False)
        self.colcache = [hsv(i / 64, 0.72, 1.0) for i in range(64)]

    def frame(self, bg, fi):
        t, X, Y, HU, n = self.states[fi]
        arr = bg.copy()
        burst = self.done is not None and t >= self.done
        im = None
        if not burst:
            x0, y0, x1, y1 = self.box
            sub = arr[y0:y1, x0:x1]
            idx = (((self.TH / (2 * np.pi)) + t * 0.05) % 1.0 * 1023).astype(np.int32)
            a = self.ring_a * min(1.0, 0.55 + 0.45 * n / self.target)
            sub[:] = (sub * (1 - a) + self.lut[idx] * a).astype(np.uint8)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im, "RGBA")
        if burst:
            if self.frags is None:
                rr = random.Random(2)
                self.frags = [(i * 2 * math.pi / 48, rr.uniform(300, 900), rr.uniform(-6, 6)) for i in range(48)]
            age = t - self.done
            for k, (a0, s, spin) in enumerate(self.frags):
                R = self.Rw + s * age
                aa = a0 + spin * age * 0.1
                c = tuple(int(v) for v in self.lut[int((k / 48) * 1023)])
                pts = [(CX + R * math.cos(aa + j * 0.02), CY + R * math.sin(aa + j * 0.02) + 500 * age * age)
                       for j in range(7)]
                d.line(pts, fill=c + (255,), width=14)
        r = self.br
        if fi > 0 and not burst:
            _, PX, PY, _, _ = self.states[fi - 1]
            m = len(PX)
            for x, y, px, py, h in zip(X[:m], Y[:m], PX, PY, HU[:m]):
                c = self.colcache[int((h % 1) * 64)]
                d.line([(px - (x - px) * 3, py - (y - py) * 3), (x, y)], fill=c + (80,), width=int(2 * r))
        big = len(X) < 200
        for x, y, h in zip(X, Y, HU):
            if -20 < x < W + 20 and -20 < y < H + 20:
                c = self.colcache[int((h % 1) * 64)]
                if big:
                    paste_ball(im, x, y, r, c)
                else:
                    d.ellipse([x - r, y - r, x + r, y + r], fill=c + (255,))
        im = glow(im, 1.0)
        d = ImageDraw.Draw(im)
        text(d, (CX, 255), self.title.format(n=self.target), self.f_title)
        if burst:
            text(d, (CX, 455), f"{self.target}!", font(170), fill=(255, 225, 90))
            text(d, (CX, 1660), f"reached in {mmss(self.done)}", self.f_small, stroke=5)
        else:
            text(d, (CX, 455), f"{n:,}", self.f_count, fill=(255, 255, 255))
            text(d, (CX, 1660), "balls", self.f_small, fill=(210, 210, 225), stroke=5)
        return im


# ------------------------------------------------------------------ shared ring helpers
class RingBase:
    Rw, thick = 440.0, 16

    def ring_setup(self):
        S = int(self.Rw + self.thick + 8)
        self.box = (CX - S, CY - S, CX + S, CY + S)
        y, x = np.mgrid[-S:S, -S:S].astype(np.float32)
        R = np.sqrt(x * x + y * y)
        self.Rgrid = R
        self.ring_a = (np.clip(R - self.Rw + 0.5, 0, 1) * np.clip(self.Rw + self.thick - R + 0.5, 0, 1))[..., None]
        self.TH = np.arctan2(y, x)
        self.lut = hue_lut(1024, 0.75, 1.0)

    def draw_ring(self, arr, t, alpha=None, spin=0.06):
        x0, y0, x1, y1 = self.box
        sub = arr[y0:y1, x0:x1]
        idx = (((self.TH / (2 * np.pi)) + t * spin) % 1.0 * 1023).astype(np.int32)
        a = self.ring_a if alpha is None else alpha
        sub[:] = (sub * (1 - a) + self.lut[idx] * a).astype(np.uint8)

    def fonts(self):
        self.f_title = fit(self.title, W - 110, 84)
        self.f_count = font(140)
        self.f_small = font(52, False)

    def hud(self, im, count, label, end=None, sub=None, endcol=(255, 225, 90), countcol=(255, 255, 255)):
        d = ImageDraw.Draw(im)
        text(d, (CX, 255), self.title, self.f_title)
        if end:
            text(d, (CX, 455), end, fit(end, W - 100, 150), fill=endcol)
            text(d, (CX, 1660), sub, self.f_small, stroke=5)
        else:
            text(d, (CX, 455), count, self.f_count, fill=countcol)
            text(d, (CX, 1660), label, self.f_small, fill=(210, 210, 225), stroke=5)
        return im


def bounce_vel(vx, vy, nx, ny, rng, kick, lo, hi):
    dot = vx * nx + vy * ny
    vx, vy = vx - 2 * dot * nx, vy - 2 * dot * ny
    k = rng.uniform(-kick, kick)
    vx, vy = vx - ny * k, vy + nx * k
    s = math.hypot(vx, vy)
    s2 = min(hi, max(lo, s))
    return vx / s * s2, vy / s * s2


# ------------------------------------------------------------------ grow
class Grow(RingBase):
    title = "The ball grows every bounce.\nWill it fill the circle?"

    def __init__(self, seed, step=4.2):
        self.seed, self.rng, self.step = seed, random.Random(seed), step
        self.r0 = 16.0

    def simulate(self, max_t):
        rng = self.rng
        x, y = CX + rng.uniform(-80, 80), CY - rng.uniform(50, 200)
        a = rng.uniform(0, 2 * math.pi)
        vx, vy, r, g = 700 * math.cos(a), 700 * math.sin(a), self.r0, 1700.0
        sub, t = 10, 0.0
        dt = 1 / (FPS * sub)
        events, states, done, n = [], [], None, 0
        full = self.Rw * 0.965
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                if done is None:
                    vy += g * dt
                    x += vx * dt
                    y += vy * dt
                dx, dy = x - CX, y - CY
                d = math.hypot(dx, dy) or 1e-6
                if done is None and d + r >= self.Rw:
                    nx, ny = dx / d, dy / d
                    if vx * nx + vy * ny > 0:
                        vx, vy = bounce_vel(vx, vy, nx, ny, rng, 80, 900, 1700)
                        n += 1
                        r = min(full, r + self.step)
                        events.append((t, n, CX + nx * self.Rw, r))
                        if r >= full:
                            done = t
                    x, y = CX + nx * (self.Rw - r), CY + ny * (self.Rw - r)
                if done is not None:
                    x += (CX - x) * 0.02
                    y += (CY - y) * 0.02
            states.append((t, x, y, r, n))
            if done is not None and t > done + TAIL:
                break
        self.events, self.states, self.done = events, states, done
        return self

    def ok(self, lo=24, hi=42):
        if self.done is None or not lo <= self.done <= hi:
            return False
        ts = [e[0] for e in self.events]
        return np.diff([0.0] + ts).max() < 1.2

    def audio(self, path, total):
        mix = Mix(total)
        last = -1
        for t, n, px, r in self.events:
            if t - last > 0.05:
                mix.add(marimba(penta_hz(int(r / self.Rw * 16), 48)), t, 0.6, (px - CX) / 600)
                last = t
        mix.add(pop(70, 0.9), self.done, 1.0)
        fanfare(mix, self.done + 0.05, 60)
        mix.write(path, total)

    def setup(self):
        self.ring_setup()
        self.fonts()
        self.ghosts = []
        self.ei = 0

    def frame(self, bg, fi):
        t, bx, by, r, n = self.states[fi]
        arr = bg.copy()
        self.draw_ring(arr, t)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im, "RGBA")
        while self.ei < len(self.events) and self.events[self.ei][0] <= t:
            self.ghosts.append((self.events[self.ei][0], bx, by, r))
            self.ei += 1
        col = hsv(0.6 - 0.6 * r / self.Rw, 0.75, 1.0)
        for gt, gx, gy, gr in self.ghosts[-8:]:
            age = t - gt
            if age < 0.6:
                d.ellipse([gx - gr, gy - gr, gx + gr, gy + gr], outline=col + (int(200 * (1 - age / 0.6)),), width=4)
        done = self.done is not None and t >= self.done
        if done:
            age = t - self.done
            d.ellipse([CX - r, CY - r, CX + r, CY + r], fill=col + (255,))
            if age < 0.5:
                d.rectangle([0, 0, W, H], fill=(255, 255, 255, int(200 * (1 - age / 0.5))))
        else:
            paste_ball(im, bx, by, r, col)
        im = glow(im, 0.8)
        pct = int(round(100 * r / (self.Rw * 0.965))) if not done else 100
        return self.hud(im, f"{pct}%", f"{n} bounces", end="FULL!" if done else None,
                        sub=f"{n} bounces in {mmss(self.done or 0)}", countcol=col)


# ------------------------------------------------------------------ trap
TRAP_SPEED = 300.0


class Trap(RingBase):
    title = "Its path becomes a wall.\nWill it get trapped?"

    def __init__(self, seed, speed=None):
        self.seed, self.rng, self.speed = seed, random.Random(seed), speed or TRAP_SPEED
        self.br = 12.0

    def simulate(self, max_t):
        rng = self.rng
        x, y = CX + rng.uniform(-30, 30), CY + rng.uniform(-30, 30)
        a = rng.uniform(0, 2 * math.pi)
        vx, vy = self.speed * math.cos(a), self.speed * math.sin(a)
        segs = np.zeros((0, 4))
        armed = np.zeros(0, bool)
        sub, t = 8, 0.0
        dt = 1 / (FPS * sub)
        events, states, done = [], [], None
        last_pt = (x, y)
        lens, pts_hist = [], []
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                if done is not None:
                    continue
                x += vx * dt
                y += vy * dt
                hit = None
                dx, dy = x - CX, y - CY
                d = math.hypot(dx, dy)
                if d + self.br >= self.Rw:
                    nx, ny = dx / d, dy / d
                    if vx * nx + vy * ny > 0:
                        hit = (nx, ny)
                    x, y = CX + nx * (self.Rw - self.br), CY + ny * (self.Rw - self.br)
                elif len(segs):
                    ax, ay, bx2, by2 = segs[:, 0], segs[:, 1], segs[:, 2], segs[:, 3]
                    ex, ey = bx2 - ax, by2 - ay
                    L2 = np.maximum(ex * ex + ey * ey, 1e-6)
                    u = np.clip(((x - ax) * ex + (y - ay) * ey) / L2, 0, 1)
                    px, py = ax + u * ex, ay + u * ey
                    qx, qy = x - px, y - py
                    dist = np.hypot(qx, qy)
                    armed |= dist > self.br + 1.5
                    dd = np.where(armed, dist, 1e9)
                    k = int(np.argmin(dd))
                    if dd[k] < self.br and dd[k] > 1e-6:
                        nx, ny = -qx[k] / dist[k], -qy[k] / dist[k]
                        if vx * nx + vy * ny > 0:
                            hit = (nx, ny)
                        x, y = px[k] - nx * self.br, py[k] - ny * self.br
                if hit:
                    nx, ny = hit
                    vx, vy = bounce_vel(vx, vy, nx, ny, rng, 60, self.speed, self.speed)
                    if math.hypot(x - last_pt[0], y - last_pt[1]) > 4:
                        segs = np.vstack([segs, [last_pt[0], last_pt[1], x, y]])
                        armed = np.append(armed, False)
                    events.append((t, len(segs), x))
                    last_pt = (x, y)
                    pts_hist.append((x, y))
                    if len(pts_hist) >= 14:
                        q = np.array(pts_hist[-14:])
                        if np.hypot(*(q - q.mean(0)).T).max() < 55:
                            done = t
            states.append((t, x, y, len(segs)))
            if done is not None and t > done + TAIL:
                break
        self.segs, self.events, self.states, self.done = segs, events, states, done
        return self

    def ok(self, lo=11, hi=22):
        if self.done is None or not lo <= self.done <= hi:
            return False
        return len(self.segs) >= 28

    def audio(self, path, total):
        mix = Mix(total)
        last = -1
        for t, n, px in self.events:
            if t - last > 0.04:
                mix.add(pluck(penta_hz(min(n, 70) // 4, 55)), t, 0.5, (px - CX) / 600)
                last = t
        for k, m in enumerate((67, 63, 60, 55)):
            mix.add(piano(midi_hz(m), 2.2, k), self.done + 0.2 * k, 0.4)
        mix.write(path, total)

    def setup(self):
        self.ring_setup()
        self.fonts()

    def frame(self, bg, fi):
        t, bx, by, n = self.states[fi]
        arr = bg.copy()
        self.draw_ring(arr, t)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im, "RGBA")
        for k in range(n):
            ax, ay, ex, ey = self.segs[k]
            d.line([(ax, ay), (ex, ey)], fill=hsv(k * 0.037, 0.75, 1.0) + (255,), width=6)
        done = self.done is not None and t >= self.done
        col = (255, 255, 255)
        if done and int((t - self.done) * 6) % 2 == 0:
            col = (255, 90, 90)
        paste_ball(im, bx, by, self.br, col)
        im = glow(im, 0.9)
        return self.hud(im, f"{n}", "walls", end="TRAPPED!" if done else None,
                        sub=f"after {n} walls, {mmss(self.done or 0)}", endcol=(255, 110, 110))


# ------------------------------------------------------------------ shrinking gap
GAP0, SHRINK = 36.0, 0.965


class Gap(RingBase):
    title = "The gap shrinks every bounce.\nWill it escape in time?"

    def __init__(self, seed, want="escape"):
        self.seed, self.rng, self.want = seed, random.Random(seed), want
        self.br, self.gap0, self.shrink = 18.0, math.radians(GAP0), SHRINK
        self.omega = self.rng.uniform(0.7, 1.2) * self.rng.choice((-1, 1))
        self.phase = self.rng.uniform(0, 2 * math.pi)

    def simulate(self, max_t):
        rng = self.rng
        x, y = CX + rng.uniform(-40, 40), CY + rng.uniform(-40, 40)
        a = rng.uniform(0, 2 * math.pi)
        vx, vy, g = 600 * math.cos(a), 600 * math.sin(a), 1400.0
        gap, sub, t = self.gap0, 8, 0.0
        dt = 1 / (FPS * sub)
        events, states, done, outcome, n = [], [], None, None, 0
        minimum = 2 * math.asin((self.br + 2) / self.Rw)
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                vy += g * dt
                x += vx * dt
                y += vy * dt
                if outcome:
                    continue
                dx, dy = x - CX, y - CY
                d = math.hypot(dx, dy)
                if d + self.br < self.Rw:
                    continue
                marg = math.asin(self.br / self.Rw)
                rel = (math.atan2(dy, dx) - (self.phase + self.omega * t)) % (2 * math.pi)
                if marg < rel < gap - marg:
                    if d >= self.Rw:
                        outcome, done = "escape", t
                        events.append((t, "escape", n, x))
                    continue
                nx, ny = dx / d, dy / d
                x, y = CX + nx * (self.Rw - self.br), CY + ny * (self.Rw - self.br)
                if vx * nx + vy * ny > 0:
                    vx, vy = bounce_vel(vx, vy, nx, ny, rng, 60, 700, 1450)
                    n += 1
                    gap *= self.shrink
                    events.append((t, "bounce", n, x))
                    if gap < minimum:
                        outcome, done = "closed", t
                        events.append((t, "closed", n, x))
            states.append((t, x, y, gap, n))
            if done is not None and t > done + TAIL:
                break
        self.events, self.states, self.done, self.outcome = events, states, done, outcome
        self.min_gap = minimum
        return self

    def ok(self, lo=14, hi=34):
        if self.done is None or not lo <= self.done <= hi or self.outcome != self.want:
            return False
        if self.want == "escape":
            return self.states[-1][3] < 2.1 * self.min_gap
        return True

    def audio(self, path, total):
        mix = Mix(total)
        for t, kind, n, x in self.events:
            if kind == "bounce":
                mix.add(marimba(midi_hz(48 + PENTA[n % 5] + 12 * min(2, n // 15))), t, 0.55, (x - CX) / 600)
        if self.outcome == "escape":
            fanfare(mix, self.done, 64)
        else:
            for k, m in enumerate((67, 63, 60, 55)):
                mix.add(piano(midi_hz(m), 2.2, k), self.done + 0.2 * k, 0.4)
        mix.write(path, total)

    def setup(self):
        self.ring_setup()
        self.fonts()
        self.trail = []
        self.particles = []

    def frame(self, bg, fi):
        t, bx, by, gap, n = self.states[fi]
        arr = bg.copy()
        rel = (self.TH - (self.phase + self.omega * t)) % (2 * np.pi)
        dist = np.where(rel < gap, -np.minimum(rel, gap - rel), np.minimum(rel - gap, 2 * np.pi - rel)) * self.Rw
        open_now = not (self.outcome == "closed" and t >= self.done)
        a = self.ring_a * (np.clip(dist + 0.5, 0, 1)[..., None] if open_now else 1)
        self.draw_ring(arr, t, a)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im, "RGBA")
        if open_now:
            for ang in (self.phase + self.omega * t, self.phase + self.omega * t + gap):
                ex, ey = CX + (self.Rw + 8) * math.cos(ang), CY + (self.Rw + 8) * math.sin(ang)
                d.ellipse([ex - 12, ey - 12, ex + 12, ey + 12], fill=(255, 255, 255, 255))
        self.trail.append((bx, by))
        self.trail = self.trail[-12:]
        for k, (tx, ty) in enumerate(self.trail[:-1]):
            f = (k + 1) / len(self.trail)
            rr = self.br * (0.3 + 0.6 * f)
            d.ellipse([tx - rr, ty - rr, tx + rr, ty + rr], fill=(255, 255, 255, int(130 * f)))
        paste_ball(im, bx, by, self.br, (255, 255, 255))
        im = glow(im)
        done = self.done is not None and t >= self.done
        if done and self.outcome == "escape":
            return self.hud(im, "", "", end="ESCAPED!", sub=f"gap was {math.degrees(gap):.0f}° · {n} bounces")
        if done:
            return self.hud(im, "", "", end="TOO LATE!", sub=f"closed after {n} bounces", endcol=(255, 110, 110))
        return self.hud(im, f"{math.degrees(gap):.0f}°", "gap size",
                        countcol=hsv(0.33 * (gap - self.min_gap) / (self.gap0 - self.min_gap), 0.75, 1.0))


# ------------------------------------------------------------------ polygon sides
class Sides(RingBase):
    title = "Every bounce adds a side.\nTriangle to circle?"

    def __init__(self, seed, target=40):
        self.seed, self.rng, self.target = seed, random.Random(seed), target
        self.br = 16.0
        self.omega = self.rng.uniform(0.35, 0.6) * self.rng.choice((-1, 1))

    def simulate(self, max_t):
        rng = self.rng
        x, y = CX + rng.uniform(-30, 30), CY + rng.uniform(-30, 30)
        a = rng.uniform(0, 2 * math.pi)
        vx, vy, g = 650 * math.cos(a), 650 * math.sin(a), 1500.0
        sides, sub, t = 3, 10, 0.0
        dt = 1 / (FPS * sub)
        events, states, done = [], [], None
        for _ in range(int(max_t * FPS)):
            for _ in range(sub):
                t += dt
                vy += g * dt
                x += vx * dt
                y += vy * dt
                rot = self.omega * t
                seg = 2 * math.pi / sides
                ang = math.atan2(y - CY, x - CX)
                i = math.floor(((ang - rot) % (2 * math.pi)) / seg)
                na = rot + (i + 0.5) * seg
                nx, ny = math.cos(na), math.sin(na)
                apo = self.Rw * math.cos(math.pi / sides)
                p = (x - CX) * nx + (y - CY) * ny
                if p + self.br >= apo:
                    x, y = x - nx * (p + self.br - apo), y - ny * (p + self.br - apo)
                    if vx * nx + vy * ny > 0:
                        vx, vy = bounce_vel(vx, vy, nx, ny, rng, 60, 950, 1600)
                        if done is None:
                            sides += 1
                            events.append((t, sides, x))
                            if sides >= self.target:
                                done = t
            states.append((t, x, y, sides))
            if done is not None and t > done + TAIL:
                break
        self.events, self.states, self.done = events, states, done
        return self

    def ok(self, lo=18, hi=40):
        if self.done is None or not lo <= self.done <= hi:
            return False
        ts = [e[0] for e in self.events]
        return np.diff([0.0] + ts).max() < 1.4

    def audio(self, path, total):
        mix = Mix(total)
        for t, s, x in self.events:
            mix.add(piano(penta_hz(s - 3, 52), 1.4, s), t, 0.55, (x - CX) / 600)
        fanfare(mix, self.done + 0.05, 64)
        mix.write(path, total)

    def setup(self):
        self.ring_setup()
        self.fonts()
        self.trail = []

    def frame(self, bg, fi):
        t, bx, by, sides = self.states[fi]
        arr = bg.copy()
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im, "RGBA")
        rot = self.omega * t
        Rv = self.Rw + 8
        pts = [(CX + Rv * math.cos(rot + k * 2 * math.pi / sides), CY + Rv * math.sin(rot + k * 2 * math.pi / sides))
               for k in range(sides)]
        for k in range(sides):
            c = hsv(k / sides + t * 0.05, 0.75, 1.0)
            d.line([pts[k], pts[(k + 1) % sides]], fill=c + (255,), width=16)
        for p in pts:
            d.ellipse([p[0] - 7, p[1] - 7, p[0] + 7, p[1] + 7], fill=(255, 255, 255, 255))
        self.trail.append((bx, by))
        self.trail = self.trail[-12:]
        for k, (tx, ty) in enumerate(self.trail[:-1]):
            f = (k + 1) / len(self.trail)
            rr = self.br * (0.3 + 0.6 * f)
            d.ellipse([tx - rr, ty - rr, tx + rr, ty + rr], fill=(255, 255, 255, int(130 * f)))
        paste_ball(im, bx, by, self.br, (255, 255, 255))
        im = glow(im)
        done = self.done is not None and t >= self.done
        return self.hud(im, f"{sides}", "sides", end="CIRCLE!" if done else None,
                        sub=f"{self.target} sides in {mmss(self.done or 0)}")


# ------------------------------------------------------------------ driver
MORE_MODES = ("soft", "floors", "race", "colorwar")


def build(mode, seed, a):
    if mode in MORE_MODES:
        import viral_more
        if mode == "soft":
            return viral_more.Soft(seed)
        if mode == "floors":
            return viral_more.Floors(seed, a.target if a.target != 2027 else 100)
        if mode == "race":
            return viral_more.Race(seed, a.marbles, a.theme)
        return viral_more.ColorWar(seed)
    if mode == "escape":
        return Escape(seed, n=a.rings)
    if mode == "song":
        return Song(seed, a.song)
    if mode == "grow":
        return Grow(seed)
    if mode == "trap":
        return Trap(seed)
    if mode == "gap":
        return Gap(seed, a.want or "escape")
    if mode == "sides":
        return Sides(seed)
    return Multiply(seed, a.target, a.speed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["escape", "song", "multiply", "grow", "trap", "gap", "sides", *MORE_MODES],
                    required=True)
    ap.add_argument("--seed", type=int, default=1, help="first seed to try")
    ap.add_argument("--rings", type=int, default=300)
    ap.add_argument("--song", choices=SONGS, default="jingle")
    ap.add_argument("--target", type=int, default=2027)
    ap.add_argument("--speed", type=float, default=330.0)
    ap.add_argument("--want", choices=["escape", "closed"], help="gap mode: required outcome")
    ap.add_argument("--marbles", type=int, default=6, help="race mode: 2 to 8 marbles")
    ap.add_argument("--theme", type=int, default=0, help="race mode: track color theme 0-3")
    ap.add_argument("--tries", type=int, default=1500)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    for s in range(a.seed, a.seed + a.tries):
        sim = build(a.mode, s, a).simulate(55)
        if sim.ok():
            break
    else:
        raise SystemExit("no seed found")
    sim.setup()
    total = len(sim.states) / FPS
    base = os.path.splitext(a.out)[0]
    sim.audio(base + ".wav", total)
    bg = background()
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", base + ".wav", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", a.out],
        stdin=subprocess.PIPE)
    thumb_at = int(min(len(sim.states) - 1, (sim.done or total) * FPS * 0.55))
    for fi in range(len(sim.states)):
        im = sim.frame(bg, fi)
        if fi == thumb_at:
            im.save(base + "_thumb.jpg", quality=90)
        ff.stdin.write(im.tobytes())
    ff.stdin.close()
    ff.wait()
    title = sim.title.format(n=getattr(sim, "n", getattr(sim, "target", ""))).replace("\n", " ")
    meta = dict(mode=a.mode, seed=s, title=title, duration_s=round(total, 2), done_s=round(sim.done, 2))
    meta.update(getattr(sim, "meta", {}))
    if a.mode == "song":
        meta["song"] = sim.name
    json.dump(meta, open(base + ".json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
