#!/usr/bin/env python3
"""Satisfying Shorts generator: several original formats, honest simulations, synth audio,
optional local AI narration (Piper). 1080x1920 @ 30 fps.

Formats: layers, split, melody, pendulum, galton, sort
Usage: python3 satisfy.py --fmt layers --seed 3 --out out_daily/x.mp4 [--voice]
"""
import argparse, colorsys, json, math, os, random, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS, SR = 1080, 1920, 30, 44100
CX, CY = W // 2, 1010
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
VOICE_MODEL = os.path.join(HERE, "voices", "en-us-ryan-high.onnx")

BGS = [(10, 12, 24), (8, 10, 14), (18, 10, 28), (6, 16, 22), (20, 14, 12)]


def F(size):
    return ImageFont.truetype(FONT, size)


def hue(h, s=0.75, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


def circle(d, x, y, r, fill=None, outline=None, width=1):
    d.ellipse((x - r, y - r, x + r, y + r), fill=fill, outline=outline, width=width)


def fit_lines(text, max_w, size=74, min_size=66):
    for s in range(size, min_size - 1, -2):
        if F(s).getlength(text) <= max_w:
            return [text], F(s)
    words = text.split()
    cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    lines = [" ".join(words[:cut]), " ".join(words[cut:])]
    for s in range(size, 30, -2):
        if F(s).getlength(max(lines, key=lambda l: F(s).getlength(l))) <= max_w:
            return lines, F(s)
    return lines, F(30)


def ctext(d, y, text, font, fill=(255, 255, 255), stroke=6):
    w = font.getlength(text)
    d.text(((W - w) / 2, y), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


# ---------------------------------------------------------------- audio
def tone(freq, dur, vol, decay, harm=(1.0, 0.35, 0.1)):
    t = np.arange(int(SR * dur)) / SR
    w = sum(a * np.sin(2 * np.pi * freq * (k + 1) * t) for k, a in enumerate(harm))
    return vol * w * np.exp(-t * decay) * np.minimum(1.0, t / 0.004)


def noise_burst(dur, vol, decay, seed=0):
    t = np.arange(int(SR * dur)) / SR
    n = np.random.default_rng(seed).standard_normal(len(t))
    n = np.convolve(n, np.ones(6) / 6, mode="same")
    return vol * n * np.exp(-t * decay)


def mix(total_s, events, voice_wav=None, voice_at=0.25):
    out = np.zeros(int(SR * (total_s + 1.0)))
    for ev in events:
        t0 = ev[0]
        s = ev[1]
        i = int(t0 * SR)
        if i >= len(out):
            continue
        n = min(len(s), len(out) - i)
        out[i:i + n] += s[:n]
    peak = np.max(np.abs(out)) or 1.0
    out = out / peak * 0.75
    if voice_wav:
        with wave.open(voice_wav) as wf:
            sr = wf.getframerate()
            v = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float64) / 32768
        v = np.interp(np.arange(0, len(v) * SR / sr) * sr / SR, np.arange(len(v)), v)
        v = v / (np.max(np.abs(v)) or 1) * 0.95
        i = int(voice_at * SR)
        n = min(len(v), len(out) - i)
        duck = np.ones(len(out))
        duck[i:i + n] = 0.35
        out = out * duck
        out[i:i + n] += v[:n]
    out = np.clip(out, -1, 1)
    return (out * 32767).astype(np.int16)


def write_wav(path, pcm):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def speak(text, path):
    if not os.path.exists(VOICE_MODEL):
        return None
    r = subprocess.run([sys.executable, "-m", "piper", "-m", VOICE_MODEL, "-f", path],
                       input=text.encode(), capture_output=True)
    return path if r.returncode == 0 and os.path.exists(path) else None


# ---------------------------------------------------------------- formats
class Fmt:
    """Subclasses fill: title, frames (int), events [(t, samples)], voice (str|None), meta, draw(d, img, i)."""
    voice = None
    footer = None

    def __init__(self, seed):
        self.seed = seed
        self.rng = random.Random(seed)
        self.events = []
        self.meta = {}
        self.bg = self.rng.choice(BGS)

    def ev(self, t, samples):
        self.events.append((t, samples))


# ---- 1. LAYERS: ball breaks through rings, each ring has HP
class Layers(Fmt):
    def __init__(self, seed):
        super().__init__(seed)
        rng = self.rng
        self.n = rng.choice([8, 10, 12])
        self.radii = [150 + i * (330 // (self.n - 1)) for i in range(self.n)]
        self.hp0 = [rng.randint(2, 4) + i // 3 for i in range(self.n)]
        h0 = rng.random()
        self.cols = [hue(h0 + i / self.n * 0.8, 0.7, 1.0) for i in range(self.n)]
        self.title = f"Can the ball break all {self.n} layers?"
        self.voice = rng.choice([f"Can this ball break all {self.n} layers?",
                                 f"{self.n} layers. One ball. Will it break out?"])
        self.simulate()

    def simulate(self):
        rng = self.rng
        br, g, wid = 20, 1500.0, 20
        x, y = 0.0, 0.0
        ang = rng.uniform(0, 2 * math.pi)
        vx, vy = 900 * math.cos(ang), 900 * math.sin(ang)
        hp = list(self.hp0)
        k = 0
        parts = []  # [x,y,vx,vy,born,color]
        sub = 16
        dt = 1 / FPS / sub
        self.states = []
        t = 0.0
        done_at = None
        maxf = FPS * 58
        for f in range(maxf):
            for _ in range(sub):
                t += dt
                vy += g * dt
                x += vx * dt
                y += vy * dt
                if k < self.n:
                    R = self.radii[k] - wid / 2 - br
                    dist = math.hypot(x, y)
                    if dist > R:
                        nx, ny = x / dist, y / dist
                        x, y = nx * R, ny * R
                        dot = vx * nx + vy * ny
                        if dot > 0:
                            vx -= 2 * dot * nx
                            vy -= 2 * dot * ny
                            sp = math.hypot(vx, vy)
                            ns = min(max(sp, 1050), 1700)
                            vx, vy = vx / sp * ns, vy / sp * ns
                            hp[k] -= 1
                            if hp[k] <= 0:
                                c = self.cols[k]
                                for j in range(46):
                                    a = j / 46 * 2 * math.pi + rng.uniform(-.05, .05)
                                    rr = self.radii[k]
                                    s = rng.uniform(150, 650)
                                    parts.append([rr * math.cos(a), rr * math.sin(a), s * math.cos(a), s * math.sin(a) - 200, t, c])
                                self.ev(t, tone(110 + 25 * k, 0.6, 0.9, 6) + noise_burst(0.6, 0.5, 9, k)[:int(0.6 * SR)])
                                k += 1
                                if k == self.n:
                                    done_at = t
                            else:
                                self.ev(t, tone(330 * 2 ** ((k * 2 + (self.hp0[k] - hp[k])) / 12 % 2), 0.35, 0.45, 9))
                elif dist_out(x, y) > 1300:
                    pass
            parts = [p for p in parts if t - p[4] < 1.6]
            for p in parts:
                p[0] += p[2] / FPS
                p[1] += p[3] / FPS
                p[3] += 1400 / FPS
            self.states.append((x, y, list(hp), k, [(p[0], p[1], t - p[4], p[5]) for p in parts], t))
            if done_at and t > done_at + 2.6:
                break
        self.frames = len(self.states)
        self.done_at = done_at
        self.meta = {"layers": self.n, "hp": self.hp0, "done_at": done_at}

    def draw(self, d, img, i):
        x, y, hp, k, parts, t = self.states[i]
        for j in range(self.n - 1, -1, -1):
            if hp[j] <= 0:
                continue
            frac = hp[j] / self.hp0[j]
            c = tuple(int(v * (0.35 + 0.65 * frac)) for v in self.cols[j])
            R = self.radii[j]
            circle(d, CX, CY, R, outline=c, width=20)
            if j == k:
                f = F(30)
                s = str(hp[j])
                d.text((CX - f.getlength(s) / 2, CY - R - 17), s, font=f, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
        for px, py, age, c in parts:
            a = max(0, 1 - age / 1.6)
            r = 9 * a + 2
            circle(d, CX + px, CY + py, r, fill=tuple(int(v * a) for v in c))
        circle(d, CX + x, CY + y, 20, fill=(255, 255, 255))
        ctext(d, 1560, f"LAYERS LEFT: {self.n - k}", F(58))
        if self.done_at and t >= self.done_at:
            ctext(d, 400, "ALL LAYERS BROKEN!", F(84), fill=(255, 225, 80))
            ctext(d, 510, f"in {self.done_at:.1f} seconds", F(50))


def dist_out(x, y):
    return math.hypot(x, y)


# ---- 2. SPLIT: every wall bounce adds a ball
class Split(Fmt):
    def __init__(self, seed):
        super().__init__(seed)
        self.target = self.rng.choice([500, 1000])
        self.title = f"Every bounce adds a ball. How fast to {self.target:,}?"
        self.voice = f"Every time a ball hits the wall, a new one appears. How fast can it reach {self.target:,}?"
        self.simulate()

    def simulate(self):
        rng = self.rng
        R, br, g = 440, 13, 900.0
        Rb = R - 8 - br
        a = rng.uniform(0, 2 * math.pi)
        balls = [[0.0, -150.0, 500 * math.cos(a), 500 * math.sin(a), 0]]
        sub, dt = 8, 1 / FPS / 8
        t, last_snd, done = 0.0, -1, None
        self.states = []
        h0 = rng.random()
        self.h0 = h0
        for f in range(FPS * 55):
            for _ in range(sub):
                t += dt
                new = []
                for b in balls:
                    b[3] += g * dt
                    b[0] += b[2] * dt
                    b[1] += b[3] * dt
                    dist = math.hypot(b[0], b[1])
                    if dist > Rb:
                        nx, ny = b[0] / dist, b[1] / dist
                        b[0], b[1] = nx * Rb, ny * Rb
                        dot = b[2] * nx + b[3] * ny
                        if dot > 0:
                            b[2] -= 2 * dot * nx
                            b[3] -= 2 * dot * ny
                            sp = math.hypot(b[2], b[3])
                            ns = min(max(sp, 700), 1300)
                            b[2], b[3] = b[2] / sp * ns, b[3] / sp * ns
                            if done is None and len(balls) + len(new) < self.target:
                                ra = rng.uniform(-0.6, 0.6)
                                c, s = math.cos(ra), math.sin(ra)
                                new.append([b[0] * 0.97, b[1] * 0.97, b[2] * c - b[3] * s, b[2] * s + b[3] * c,
                                            len(balls) + len(new)])
                                if t - last_snd > 0.035:
                                    last_snd = t
                                    n = len(balls) + len(new)
                                    step = int(math.log2(n) * 3)
                                    pent = [0, 2, 4, 7, 9]
                                    semi = 12 * (step // 5) + pent[step % 5]
                                    self.ev(t, tone(220 * 2 ** (semi / 12), 0.25, 0.35, 12))
                balls.extend(new)
                if done is None and len(balls) >= self.target:
                    done = t
                    self.ev(t, tone(523, 1.2, 0.8, 2.5) + tone(659, 1.2, 0.6, 2.5) + tone(784, 1.2, 0.5, 2.5))
            self.states.append(([(b[0], b[1], b[4]) for b in balls], t))
            if done and t > done + 3:
                break
            if not done and t > 50:
                break
        self.frames = len(self.states)
        self.done = done
        self.meta = {"target": self.target, "done_at": done}

    def draw(self, d, img, i):
        balls, t = self.states[i]
        circle(d, CX, CY, 440, outline=(230, 230, 240), width=8)
        for x, y, n in balls:
            circle(d, CX + x, CY + y, 13, fill=hue(self.h0 + n / 700, 0.75, 1.0))
        ctext(d, 1520, f"{len(balls):,}", F(110))
        ctext(d, 1650, f"{min(t, self.done or t):.1f} s", F(52), fill=(200, 200, 210))
        if self.done and t >= self.done:
            ctext(d, 420, f"{self.target:,} BALLS!", F(92), fill=(255, 225, 80))


# ---- 3. MELODY: every bounce plays the next note of a public-domain tune
NOTE = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}


def nf(s):  # 'E4' -> Hz
    name, octv = s[:-1], int(s[-1])
    return 440 * 2 ** ((NOTE[name] - 9) / 12 + (octv - 4))


SONGS = {
    "Ode to Joy (Beethoven)": "E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 E4 D4 D4 E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 D4 C4 C4",
    "Twinkle Twinkle Little Star": "C4 C4 G4 G4 A4 A4 G4 F4 F4 E4 E4 D4 D4 C4 G4 G4 F4 F4 E4 E4 D4 G4 G4 F4 F4 E4 E4 D4",
    "Jingle Bells": "E4 E4 E4 E4 E4 E4 E4 G4 C4 D4 E4 F4 F4 F4 F4 F4 E4 E4 E4 E4 D4 D4 E4 D4 G4",
    "Fur Elise (Beethoven)": "E5 D#5 E5 D#5 E5 B4 D5 C5 A4 C4 E4 A4 B4 E4 G#4 B4 C5 E4 E5 D#5 E5 D#5 E5 B4 D5 C5 A4",
    "Frere Jacques": "C4 D4 E4 C4 C4 D4 E4 C4 E4 F4 G4 E4 F4 G4 G4 A4 G4 F4 E4 C4 G4 A4 G4 F4 E4 C4",
    "In the Hall of the Mountain King (Grieg)": "B3 C#4 D4 E4 F#4 D4 F#4 F4 C#4 F4 E4 C4 E4 B3 C#4 D4 E4 F#4 D4 F#4 B4 A4 F#4 D4 F#4 A4",
}


class Melody(Fmt):
    def __init__(self, seed, song=None):
        super().__init__(seed)
        self.song = song or self.rng.choice(sorted(SONGS))
        self.notes = [nf(s) for s in SONGS[self.song].split()]
        self.title = "Every bounce plays a note. Guess the song!"
        self.voice = self.rng.choice(["Every bounce plays a note. Can you guess the song?",
                                      "Turn your sound on. Can you name this song before it ends?"])
        self.simulate()

    def simulate(self):
        rng = self.rng
        R, g = 430, 1700.0
        br = 24.0
        x, y = rng.uniform(-60, 60), -120.0
        vx, vy = rng.uniform(-500, 500), 0.0
        sub, dt = 12, 1 / FPS / 12
        t, k = 0.0, 0
        trail = []
        flashes = []
        self.states = []
        h0 = rng.random()
        self.h0 = h0
        while True:
            for _ in range(sub):
                t += dt
                vy += g * dt
                x += vx * dt
                y += vy * dt
                Rb = R - 6 - br
                dist = math.hypot(x, y)
                if dist > Rb and k < len(self.notes):
                    nx, ny = x / dist, y / dist
                    x, y = nx * Rb, ny * Rb
                    dot = vx * nx + vy * ny
                    if dot > 0:
                        vx -= 2 * dot * nx
                        vy -= 2 * dot * ny
                        sp = math.hypot(vx, vy)
                        ns = min(max(sp, 1000), 1500)
                        vx, vy = vx / sp * ns, vy / sp * ns
                        f0 = self.notes[k]
                        self.ev(t, tone(f0, 0.9, 0.7, 3.5, (1, 0.5, 0.25, 0.12)) + tone(f0 * 2, 0.9, 0.12, 6))
                        flashes.append((math.atan2(ny, nx), t, k))
                        k += 1
                        br += 1.0
                elif k >= len(self.notes) and dist > Rb:
                    nx, ny = x / dist, y / dist
                    x, y = nx * Rb, ny * Rb
                    dot = vx * nx + vy * ny
                    if dot > 0:
                        vx -= 2 * dot * nx * 0.75 + 0 * dot
                        vy -= 2 * dot * ny * 0.75
            trail = (trail + [(x, y, br)])[-14:]
            self.states.append((x, y, br, list(trail), [fl for fl in flashes if t - fl[1] < 0.5], k, t))
            if k >= len(self.notes):
                if not hasattr(self, "done"):
                    self.done = t
                if t > self.done + 3.2:
                    break
            if t > 75:
                self.done = getattr(self, "done", t)
                break
        self.frames = len(self.states)
        self.meta = {"song": self.song, "notes": len(self.notes)}

    def draw(self, d, img, i):
        x, y, br, trail, flashes, k, t = self.states[i]
        col = hue(self.h0 + k / 30, 0.65, 1.0)
        circle(d, CX, CY, 430, outline=col, width=12)
        for ang, t0, n in flashes:
            a = 1 - (t - t0) / 0.5
            for wdt, rr in ((26, 0), (10, 22)):
                pass
            px, py = CX + 430 * math.cos(ang), CY + 430 * math.sin(ang)
            circle(d, px, py, 30 + 50 * (1 - a), outline=tuple(int(255 * a) for _ in range(3)), width=6)
        for j, (tx, ty, tr) in enumerate(trail):
            a = (j + 1) / len(trail)
            circle(d, CX + tx, CY + ty, tr * a, fill=tuple(int(c * a * 0.6) for c in col))
        circle(d, CX + x, CY + y, br, fill=(255, 255, 255))
        ctext(d, 1530, f"NOTE {min(k, len(self.notes))}/{len(self.notes)}", F(56))
        if t >= getattr(self, "done", 1e9) + 0.4:
            ctext(d, 380, "Did you guess it?", F(80), fill=(255, 225, 80))
            lines, f = fit_lines(self.song, 980, 56, 40)
            for j, l in enumerate(lines):
                ctext(d, 490 + j * 66, l, f)


# ---- 4. PENDULUM WAVE
class Pendulum(Fmt):
    def __init__(self, seed):
        super().__init__(seed)
        rng = self.rng
        self.n = rng.choice([12, 15, 18])
        self.cycle = rng.choice([30.0, 36.0])
        self.base = rng.choice([18, 21, 24])
        self.amp = 0.42
        self.title = rng.choice([f"Will these {self.n} pendulums ever sync up again?",
                                 f"{self.n} pendulums, all different speeds. Can they line up again?",
                                 f"Can {self.n} pendulums find their way back into one line?",
                                 f"Why do {self.n} random-looking pendulums line up again?",
                                 f"How long until {self.n} pendulums swing as one?"])
        self.voice = rng.choice([f"{self.n} pendulums, each a tiny bit different. Will they ever line up again?",
                                 "Each pendulum is a little shorter than the last. Can they sync up again?"])
        self.frames = int((self.cycle + 3) * FPS)
        self.h0 = rng.random()
        periods = [self.cycle / (self.base + i) for i in range(self.n)]
        self.periods = periods
        Lmax = 1180
        self.L = [Lmax * (p / periods[0]) ** 2 for p in periods]
        pent = [0, 2, 4, 7, 9]
        for i, p in enumerate(periods):
            semi = 12 * (i // 5) + pent[i % 5]
            f0 = 196 * 2 ** (semi / 12)
            k = 0
            while True:
                t = p * (0.25 + k)  # extreme positions (sin peaks), alternating sides
                if t > self.cycle + 1.5:
                    break
                if k % 2 == 0:
                    self.ev(t, tone(f0, 0.5, 0.25, 7, (1, 0.25)))
                k += 1
        self.ev(self.cycle, tone(392, 2.0, 0.9, 1.5) + tone(523, 2.0, 0.6, 1.5) + tone(659, 2.0, 0.5, 1.5))
        self.meta = {"n": self.n, "cycle": self.cycle}

    def draw(self, d, img, i):
        t = i / FPS
        y0, y1, A = 420, 1560, 400
        d.line((CX, y0 - 40, CX, y1 + 40), fill=(60, 60, 75), width=2)
        for j in range(self.n):
            y = y0 + (y1 - y0) * j / (self.n - 1)
            ph = math.sin(2 * math.pi * t / self.periods[j])
            x = CX + A * ph
            c = hue(self.h0 + j / self.n * 0.85, 0.7, 1.0)
            d.line((CX - A - 30, y, CX + A + 30, y), fill=(40, 40, 52), width=2)
            d.line((CX, y, x, y), fill=tuple(v // 3 for v in c), width=6)
            circle(d, x, y, 28, fill=c, outline=(255, 255, 255), width=3)
        if t >= self.cycle - 0.2:
            ctext(d, 1650, "BACK IN SYNC!", F(80), fill=(255, 225, 80))
        else:
            ctext(d, 1660, f"{self.cycle - t:4.1f}", F(64), fill=(200, 200, 210))


# ---- 5. GALTON BOARD
class Galton(Fmt):
    def __init__(self, seed):
        super().__init__(seed)
        rng = self.rng
        self.rows = 13
        self.sp = 64
        self.nballs = rng.choice([300, 400])
        self.top = 470
        self.bin_top = self.top + self.rows * self.sp + 40
        self.bin_bot = 1800
        self.title = f"Will {self.nballs} random balls make a perfect curve?"
        self.voice = rng.choice(["Every ball goes left or right at random. So why does this shape appear?",
                                 f"{self.nballs} balls. Totally random. Watch the shape they make."])
        self.h0 = rng.random()
        drop = 0.055 if self.nballs == 400 else 0.07
        self.row_t = 0.085
        self.balls = []
        for b in range(self.nballs):
            path = [rng.random() < 0.5 for _ in range(self.rows)]
            t0 = 0.8 + b * drop
            self.balls.append((t0, path, sum(path)))
        counts = [0] * (self.rows + 1)
        self.land = []
        for t0, path, bin_ in self.balls:
            fall_t = t0 + self.rows * self.row_t
            depth = (self.bin_bot - self.bin_top)
            slot = counts[bin_]
            counts[bin_] += 1
            self.land.append((fall_t + 0.25, slot))
            self.ev(fall_t + 0.25, tone(300 + 45 * bin_, 0.12, 0.25, 30, (1, 0.2)))
        self.counts = counts
        self.end = max(l[0] for l in self.land)
        self.frames = int((self.end + 3.5) * FPS)
        self.ev(self.end + 0.4, tone(523, 1.5, 0.8, 2) + tone(659, 1.5, 0.6, 2))
        self.meta = {"balls": self.nballs, "counts": counts}

    def peg(self, r, k):
        return CX + (k - r / 2) * self.sp, self.top + r * self.sp

    def draw(self, d, img, i):
        t = i / FPS
        for r in range(self.rows):
            for k in range(r + 1):
                x, y = self.peg(r, k)
                circle(d, x, y, 7, fill=(150, 150, 170))
        nb = self.rows + 1
        bw = self.sp
        x0 = CX - nb / 2 * bw
        for k in range(nb + 1):
            d.line((x0 + k * bw, self.bin_top, x0 + k * bw, self.bin_bot), fill=(90, 90, 110), width=3)
        d.line((x0, self.bin_bot, x0 + nb * bw, self.bin_bot), fill=(90, 90, 110), width=3)
        per = 4
        rad = bw / per / 2 - 1
        for (t0, path, bin_), (tl, slot) in zip(self.balls, self.land):
            if t < t0:
                continue
            c = hue(self.h0 + bin_ / nb * 0.8, 0.7, 1.0)
            if t >= tl:
                col, row = slot % per, slot // per
                x = x0 + bin_ * bw + (col + 0.5) * bw / per
                y = self.bin_bot - (row + 0.5) * (2 * rad + 1)
                circle(d, x, y, rad, fill=c)
                continue
            s = (t - t0) / self.row_t
            if s < self.rows:
                r = int(s)
                fr = s - r
                k = sum(path[:r])
                xa, ya = self.peg(r, k)
                xb, yb = self.peg(r + 1, k + (1 if path[r] else 0)) if r + 1 <= self.rows else (xa, ya + self.sp)
                x = xa + (xb - xa) * fr
                y = ya - 14 + (yb - ya) * fr - 30 * math.sin(math.pi * fr)
            else:
                k = sum(path)
                xa, ya = self.peg(self.rows - 1, 0)
                x = x0 + k * bw + bw / 2
                fr = (t - (t0 + self.rows * self.row_t)) / 0.25
                y = self.top + self.rows * self.sp - 14 + fr * (self.bin_bot - 300 - self.top - self.rows * self.sp)
            circle(d, x, y, rad, fill=c)
        if t > self.end + 0.4:
            n = self.nballs
            pts = []
            for k10 in range(0, nb * 10 + 1):
                kk = k10 / 10 - 0.5
                mu, sd = self.rows / 2, math.sqrt(self.rows) / 2
                dens = n * math.exp(-((kk - mu) ** 2) / (2 * sd * sd)) / (sd * math.sqrt(2 * math.pi))
                h = dens / per * (2 * rad + 1)
                pts.append((x0 + (kk + 0.5) * bw, self.bin_bot - h))
            d.line(pts, fill=(255, 255, 255), width=6)
            ctext(d, 345, "PERFECT BELL CURVE!", F(62), fill=(255, 225, 80))


# ---- 6. SORT visualizer with sound
def gen_sort(name, a):
    a = list(a)
    n = len(a)
    if name == "Bubble Sort":
        for i in range(n):
            for j in range(n - 1 - i):
                if a[j] > a[j + 1]:
                    a[j], a[j + 1] = a[j + 1], a[j]
                yield a, (j, j + 1)
    elif name == "Insertion Sort":
        for i in range(1, n):
            j = i
            while j > 0 and a[j - 1] > a[j]:
                a[j - 1], a[j] = a[j], a[j - 1]
                j -= 1
                yield a, (j, j + 1)
    elif name == "Quick Sort":
        def qs(lo, hi):
            if lo >= hi:
                return
            p = a[hi]
            i = lo
            for j in range(lo, hi):
                if a[j] < p:
                    a[i], a[j] = a[j], a[i]
                    i += 1
                yield a, (i, j)
            a[i], a[hi] = a[hi], a[i]
            yield a, (i, hi)
            yield from qs(lo, i - 1)
            yield from qs(i + 1, hi)
        yield from qs(0, n - 1)
    elif name == "Merge Sort":
        def ms(lo, hi):
            if hi - lo <= 1:
                return
            m = (lo + hi) // 2
            yield from ms(lo, m)
            yield from ms(m, hi)
            merged = sorted(a[lo:hi])
            for k, v in enumerate(merged):
                a[lo + k] = v
                yield a, (lo + k, lo + k)
        yield from ms(0, n)
    elif name == "Heap Sort":
        def sift(start, end):
            root = start
            while 2 * root + 1 <= end:
                c = 2 * root + 1
                if c + 1 <= end and a[c] < a[c + 1]:
                    c += 1
                if a[root] < a[c]:
                    a[root], a[c] = a[c], a[root]
                    yield a, (root, c)
                    root = c
                else:
                    return
        for s in range((n - 2) // 2, -1, -1):
            yield from sift(s, n - 1)
        for end in range(n - 1, 0, -1):
            a[0], a[end] = a[end], a[0]
            yield a, (0, end)
            yield from sift(0, end - 1)
    elif name == "Shell Sort":
        gap = n // 2
        while gap:
            for i in range(gap, n):
                j = i
                while j >= gap and a[j - gap] > a[j]:
                    a[j - gap], a[j] = a[j], a[j - gap]
                    yield a, (j - gap, j)
                    j -= gap
            gap //= 2


class Sort(Fmt):
    ALGOS = ["Quick Sort", "Merge Sort", "Heap Sort", "Shell Sort", "Insertion Sort", "Bubble Sort"]

    def __init__(self, seed, algo=None):
        super().__init__(seed)
        rng = self.rng
        self.algo = algo or rng.choice(self.ALGOS)
        self.n = {"Bubble Sort": 60, "Insertion Sort": 70}.get(self.algo, rng.choice([80, 100]))
        arr = list(range(1, self.n + 1))
        rng.shuffle(arr)
        steps = [(list(s), hl) for s, hl in gen_sort(self.algo, arr)]
        assert steps[-1][0] == sorted(arr)
        target = 24 * FPS
        per = max(1, math.ceil(len(steps) / target))
        self.snaps = [steps[k] for k in range(0, len(steps), per)] + [steps[-1]]
        self.title = f"{self.algo}, visualized (sound on)"
        self.voice = rng.choice([f"This is {self.algo}, sorting {self.n} bars. Turn the sound on.",
                                 f"Watch {self.algo} put {self.n} shuffled bars in order."])
        self.intro = int(1.0 * FPS)
        self.sweep = int(2.0 * FPS)
        self.frames = self.intro + len(self.snaps) + self.sweep + int(1.5 * FPS)
        self.start = arr
        self.h0 = rng.random()
        for f, (s, hl) in enumerate(self.snaps):
            v = s[hl[1]] if hl[1] < self.n else s[-1]
            self.ev((self.intro + f) / FPS, tone(180 + v / self.n * 900, 0.06, 0.3, 25, (1, 0.3)))
        t0 = (self.intro + len(self.snaps)) / FPS
        for k in range(self.n):
            self.ev(t0 + k / self.n * self.sweep / FPS, tone(180 + (k + 1) / self.n * 900, 0.05, 0.25, 30, (1, 0.3)))
        self.meta = {"algo": self.algo, "n": self.n, "steps": len(steps)}

    def draw(self, d, img, i):
        n = self.n
        x0, x1, ybot, hmax = 60, W - 60, 1640, 1050
        bw = (x1 - x0) / n
        hl = ()
        green = -1
        if i < self.intro:
            arr = self.start
        elif i < self.intro + len(self.snaps):
            arr, hl = self.snaps[i - self.intro]
        else:
            arr = self.snaps[-1][0]
            green = int((i - self.intro - len(self.snaps)) / self.sweep * n)
        for k, v in enumerate(arr):
            if k <= green:
                c = (60, 230, 120)
            elif k in hl:
                c = (255, 255, 255)
            else:
                c = hue(self.h0 + v / n * 0.85, 0.7, 1.0)
            h = v / n * hmax
            d.rectangle((x0 + k * bw + 1, ybot - h, x0 + (k + 1) * bw - 1, ybot), fill=c)
        ctext(d, 1700, self.algo.upper(), F(60))


# ---- 7. RIPPLE: drops hit a pond, rings spread and interfere (no balls)
class Ripple(Fmt):
    PENTA = [220.0, 261.63, 293.66, 329.63, 392.0, 440.0, 523.25, 587.33]

    def __init__(self, seed):
        super().__init__(seed)
        rng = self.rng
        self.gw, self.gh = 216, 384  # low-res field, upscaled to 1080x1920
        self.n = rng.choice([14, 16, 18])
        self.speed = rng.uniform(55, 75)   # grid cells per second
        self.decay = rng.uniform(0.18, 0.3)
        self.wl = rng.uniform(14, 20)      # wavelength in grid cells
        self.drops = []
        t = 0.8
        for _ in range(self.n):
            x = rng.uniform(20, self.gw - 20)
            y = rng.uniform(20, self.gh - 20)
            self.drops.append((t, x, y))
            t += rng.uniform(0.45, 0.9)
        self.tend = t
        self.title = "Every drop sends out rings. What happens when they meet?"
        self.tlines, self.tfont = fit_lines(self.title, 980)
        self.voice = rng.choice([f"{self.n} drops hit the pond. Every ring spreads out. Watch what happens when they meet.",
                                 f"Watch {self.n} drops hit one pond. Can you predict where the rings cancel out?"])
        yy, xx = np.mgrid[0:self.gh, 0:self.gw].astype(np.float64)
        self.dist = [np.hypot(xx - x, yy - y) for _, x, y in self.drops]
        for t0, x, y in self.drops:
            k = min(len(self.PENTA) - 1, int(x / self.gw * len(self.PENTA)))
            self.ev(t0, tone(self.PENTA[k], 1.3, 0.3, 2.8, (1.0, 0.25, 0.08)))
            self.ev(t0, noise_burst(0.06, 0.18, 70, seed=int(t0 * 1000) + seed_offset(self.seed)))
        self.frames = int((self.tend + 3.5) * FPS)
        self.meta = {"drops": self.n}

    def field(self, t):
        v = np.zeros((self.gh, self.gw))
        for (t0, _, _), D in zip(self.drops, self.dist):
            age = t - t0
            if age <= 0:
                continue
            amp = np.exp(-age * self.decay) * np.exp(-D / (self.gw * 0.9))
            wave = np.sin((D - self.speed * age) * 2 * math.pi / self.wl)
            v += np.where(D < self.speed * age, wave * amp, 0.0)
        return v

    def draw(self, d, img, i):
        v = self.field(i / FPS)
        a = np.tanh(v * 0.9)
        bg = np.array([10, 14, 30], float)
        warm = np.array([255, 200, 90], float)
        cool = np.array([70, 170, 255], float)
        p = np.clip(a, 0, 1)[..., None]
        q = np.clip(-a, 0, 1)[..., None]
        rgb = bg * (1 - p - q) + warm * p + cool * q
        field_img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
        img.paste(field_img, (0, 0))
        for j, line in enumerate(self.tlines):
            ctext(d, 120 + j * (self.tfont.size + 14), line, self.tfont)
        ctext(d, 1700, "REAL WAVE PHYSICS", F(56))


def seed_offset(seed):
    return (seed * 7919) % 100000


# ---- 8. CLACKS: two blocks slide toward a wall; every elastic hit is a clack.
# Exact event simulation (mass ratio 10^4). Total hits = floor(pi * 100) = 314.
class Clacks(Fmt):
    def __init__(self, seed):
        super().__init__(seed)
        rng = self.rng
        self.M = 10000.0
        self.g = 90 / 560  # block 1 width in model units (rods touch when x2 - x1 == g)
        x1 = rng.uniform(0.15, 0.35)
        x2 = x1 + self.g + rng.uniform(0.15, 0.35)
        self.states, self.kinds = self.simulate(x1, x2, 0.0, -0.5)
        self.N = len(self.kinds)
        self.title = "Two blocks, one wall. Count every clack. Where does pi hide?"
        self.voice = "Two blocks, one wall. Every hit is a clack. Count them. The answer is pi."
        self.frames = int(18 * FPS)
        self.meta = {"clacks": self.N, "pi_hundreds": round(self.N / 100, 2)}
        for k, kind in enumerate(self.kinds):
            t = 1.0 + (k + 1) / self.N * 14.0
            self.ev(t, tone(880 if kind == "p" else 260, 0.08, 0.3, 40, (1.0, 0.4, 0.15)))

    def simulate(self, x1, x2, v1, v2):
        g, M = self.g, self.M
        states, kinds = [(x1, x2)], []
        for _ in range(200000):
            tw1 = x1 / -v1 if v1 < 0 else math.inf
            tw2 = x2 / -v2 if v2 < 0 else math.inf
            tp = (x2 - x1 - g) / (v1 - v2) if v1 > v2 else math.inf
            tmin = min(tw1, tw2, tp)
            if tmin == math.inf:
                break
            x1 += v1 * tmin
            x2 += v2 * tmin
            if tmin == tp:
                x2 = x1 + g
                v1, v2 = ((1 - M) * v1 + 2 * M * v2) / (1 + M), (2 * v1 + (M - 1) * v2) / (1 + M)
                kind = "p"
            elif tmin == tw2:
                x2, v2, kind = 0.0, -v2, "w2"
            else:
                x1, v1, kind = 0.0, -v1, "w1"
            states.append((x1, x2))
            kinds.append(kind)
        return states, kinds

    def draw(self, d, img, i):
        t = i / FPS
        e = min(1.0, max(0.0, (t - 1.0) / 14.0)) * self.N
        k = min(int(e), self.N - 1)
        f = e - k
        (a1, a2), (b1, b2) = self.states[k], self.states[k + 1]
        x1 = a1 + (b1 - a1) * f
        x2 = a2 + (b2 - a2) * f
        sx = lambda x: 150 + x * 560
        cy = 1000
        d.rectangle((140, cy - 330, 150, cy + 200), fill=(200, 200, 215))
        d.rectangle((sx(x1), cy - 45, sx(x1) + 90, cy + 45), fill=hue(0.6, 0.6, 1.0))
        d.rectangle((sx(x2), cy - 110, sx(x2) + 220, cy + 110), fill=hue(0.08, 0.6, 1.0))
        ctext(d, 1330, str(min(int(e), self.N)), F(170))
        ctext(d, 1530, "CLACKS", F(52))
        if t >= 15.0:
            ctext(d, 1640, f"{self.N} clacks = pi", F(64))


# ---- 9. BILLIARD: a light beam bounces inside a regular polygon (exact reflections), painting its path.
class Billiard(Fmt):
    NAMES = {5: "pentagon", 6: "hexagon", 7: "heptagon"}
    NOTES = [330, 392, 440, 494, 523, 587, 659]

    def __init__(self, seed):
        super().__init__(seed)
        rng = self.rng
        self.sides = rng.choice([5, 6, 7])
        self.cx, self.cy, self.R = CX, 880, 430
        phi = rng.uniform(0, 2 * math.pi)
        self.verts = [(self.cx + self.R * math.cos(phi + 2 * math.pi * k / self.sides),
                       self.cy + self.R * math.sin(phi + 2 * math.pi * k / self.sides)) for k in range(self.sides)]
        self.pts, self.edges = self.trace(rng, 240)
        self.N = len(self.edges)
        self.h0 = rng.random()
        name = self.NAMES[self.sides]
        self.title = f"A light beam bounces inside a {name}. Where will it hit next?"
        self.voice = f"A light beam bounces inside a {name}. Each wall it touches plays a note. Can you predict the next wall?"
        self.frames = int(18 * FPS)
        self.meta = {"sides": self.sides, "bounces": self.N}
        for k, e in enumerate(self.edges):
            t = 1.0 + (k + 1) / self.N * 14.0
            self.ev(t, tone(self.NOTES[e % len(self.NOTES)], 0.12, 0.25, 25, (1.0, 0.2)))

    def trace(self, rng, n):
        p = (self.cx + rng.uniform(-150, 150), self.cy + rng.uniform(-150, 150))
        ang = rng.uniform(0, 2 * math.pi)
        d = (math.cos(ang), math.sin(ang))
        pts, edges, last = [p], [], -1
        m = self.sides
        for _ in range(n):
            best = None
            for e in range(m):
                if e == last:
                    continue
                a = self.verts[e]
                b = self.verts[(e + 1) % m]
                ex, ey = b[0] - a[0], b[1] - a[1]
                den = d[0] * ey - d[1] * ex
                if abs(den) < 1e-12:
                    continue
                w0, w1 = a[0] - p[0], a[1] - p[1]
                t = (w0 * ey - ex * w1) / den
                s = (w0 * d[1] - w1 * d[0]) / den
                if t > 1e-6 and -1e-9 <= s <= 1 + 1e-9 and (best is None or t < best[0]):
                    best = (t, e)
            t, e = best
            p = (p[0] + t * d[0], p[1] + t * d[1])
            a, b = self.verts[e], self.verts[(e + 1) % m]
            ex, ey = b[0] - a[0], b[1] - a[1]
            L = math.hypot(ex, ey)
            nx, ny = -ey / L, ex / L
            dot = d[0] * nx + d[1] * ny
            d = (d[0] - 2 * dot * nx, d[1] - 2 * dot * ny)
            pts.append(p)
            edges.append(e)
            last = e
        return pts, edges

    def draw(self, d, img, i):
        t = i / FPS
        e = min(1.0, max(0.0, (t - 1.0) / 14.0)) * self.N
        k = min(int(e), self.N - 1)
        f = e - k
        d.polygon(self.verts, outline=(200, 200, 220), width=6)
        for j in range(k):
            d.line([self.pts[j], self.pts[j + 1]], fill=hue(self.h0 + j / self.N * 0.9, 0.8, 1.0), width=5)
        a, b = self.pts[k], self.pts[k + 1]
        head = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        d.line([a, head], fill=hue(self.h0 + k / self.N * 0.9, 0.8, 1.0), width=5)
        circle(d, head[0], head[1], 13, fill=(255, 255, 255))
        ctext(d, 1400, str(min(int(e), self.N)), F(150))
        ctext(d, 1580, "BOUNCES", F(52))
        if t >= 15.0:
            ctext(d, 1700, "Did you predict the last wall?", F(46))


FORMATS = {"layers": Layers, "split": Split, "melody": Melody, "pendulum": Pendulum, "galton": Galton, "sort": Sort,
           "ripple": Ripple, "billiard": Billiard}


# ---------------------------------------------------------------- render
def render(fm, out_mp4, use_voice=True):
    base = os.path.splitext(out_mp4)[0]
    voice_wav = None
    if use_voice and fm.voice:
        voice_wav = speak(fm.voice, base + "_voice.wav")
    dur = fm.frames / FPS
    pcm = mix(dur, fm.events, voice_wav)
    wav = base + ".wav"
    write_wav(wav, pcm[: int(SR * dur)])
    bg = Image.new("RGB", (W, H), fm.bg)
    gd = ImageDraw.Draw(bg)
    for r in range(900, 0, -30):  # soft glow behind center
        a = (900 - r) / 900
        c = tuple(int(fm.bg[k] + 14 * a) for k in range(3))
        circle(gd, CX, CY, r, fill=c)
    lines, tf = fit_lines(fm.title, 980)
    for j, l in enumerate(lines):
        ctext(gd, 120 + j * (tf.size + 14), l, tf)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_mp4]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    snaps = {int(fm.frames * q) for q in (0.15, 0.5, 0.97)}
    for i in range(fm.frames):
        img = bg.copy()
        fm.draw(ImageDraw.Draw(img), img, i)
        if i in snaps:
            img.resize((360, 640)).save(f"{base}_f{i}.png")
        p.stdin.write(img.tobytes())
    p.stdin.close()
    p.wait()
    meta = dict(fm.meta, fmt=type(fm).__name__.lower(), seed=fm.seed, title=fm.title, voice=fm.voice if voice_wav else None,
                duration=round(dur, 2))
    with open(base + ".json", "w") as f:
        json.dump(meta, f, indent=1)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fmt", required=True, choices=sorted(FORMATS))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-voice", action="store_true")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    fm = FORMATS[a.fmt](a.seed)
    print(json.dumps(render(fm, a.out, not a.no_voice)))


if __name__ == "__main__":
    main()
