#!/usr/bin/env python3
"""Generate satisfying physics Shorts ("will the ball escape?" family).

Modes:
  single  one ball, one rotating ring with an opening
  rings   one ball, N concentric rotating rings; each opening it finds breaks that ring
  grow    the ball grows on every bounce: will it get out before it gets stuck?
  race    four coloured balls in one ring: which colour gets out first?

The physics is honest: after the start nothing is scripted. We only try seeds
(starting positions) until the result lands at a watchable time.

    python3 ballgen.py --mode race --out out/race_01.mp4
    python3 ballgen.py --mode grow --want stuck --out out/grow_01.mp4
"""
import argparse, json, math, os, random, subprocess, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS, SUB = 1080, 1920, 30, 12
CX, CY = W // 2, 1000
SR = 44100
TAIL = 1.8
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

PALETTES = [
    {"bg": (12, 14, 26), "ball": (255, 255, 255),
     "rings": [(255, 200, 61), (255, 120, 80), (255, 70, 140), (170, 90, 255), (80, 170, 255), (60, 220, 180)]},
    {"bg": (6, 10, 12), "ball": (255, 255, 255),
     "rings": [(0, 255, 170), (0, 200, 255), (120, 130, 255), (255, 90, 200), (255, 210, 0), (255, 120, 40)]},
    {"bg": (20, 10, 30), "ball": (255, 250, 240),
     "rings": [(255, 90, 90), (255, 160, 60), (255, 230, 80), (120, 230, 120), (80, 200, 255), (180, 120, 255)]},
]
RACE = [("КРАСНЫЙ", (255, 70, 70)), ("СИНИЙ", (70, 150, 255)), ("ЗЕЛЁНЫЙ", (60, 220, 110)), ("ЖЁЛТЫЙ", (255, 210, 50))]

MODES = {
    "single": dict(rings=1, r0=380, step=0, gap_deg=34, omega=(0.8, 1.3), gravity=1400, ball_r=22, kick=40,
                   wall=14, window=(12, 22), first_min=0, spacing=0, balls=1, grow=0,
                   title="Выйдет ли шарик?"),
    "rings": dict(rings=5, r0=170, step=72, gap_deg=40, omega=(0.6, 1.4), gravity=1500, ball_r=16, kick=40,
                  wall=12, window=(25, 45), first_min=3, spacing=2.0, balls=1, grow=0,
                  title="Шарик выберется из {n} колец?"),
    "grow": dict(rings=1, r0=380, step=0, gap_deg=55, omega=(0.7, 1.1), gravity=1400, ball_r=20, kick=40,
                 wall=14, window=(10, 35), first_min=4, spacing=0, balls=1, grow=9,
                 title="Шарик растёт с каждым отскоком. Успеет выйти?"),
    "race": dict(rings=1, r0=400, step=0, gap_deg=30, omega=(0.7, 1.2), gravity=1400, ball_r=20, kick=30,
                 wall=14, window=(10, 24), first_min=0, spacing=0, balls=4, grow=0,
                 title="Какой цвет выйдет первым?"),
}
VMAX = 1500


def _ru_bounces(n, forms):
    one, few, many = forms
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {few}"
    return f"{n} {many}"


def _en_bounces(n):
    return f"{n} bounce" if n == 1 else f"{n} bounces"


TEXT = {
    "ru": {
        "title": {"single": "Выйдет ли шарик?", "rings": "Шарик выберется из {n} колец?",
                  "grow": "Шарик растёт с каждым отскоком. Успеет выйти?", "race": "Какой цвет выйдет первым?"},
        "info": {"single": "Отскоков: {b}", "rings": "Колец: {k}   ·   Отскоков: {b}",
                 "grow": "Отскоков: {b}   ·   Размер: ×{x}", "race": "Пиши свой цвет в комментариях!"},
        "escaped": "ВЫШЕЛ!",
        "escaped_sub": lambda t, b: f"за {t} · {_ru_bounces(b, ('отскок', 'отскока', 'отскоков'))}",
        "stuck": "НЕ УСПЕЛ!",
        "stuck_sub": lambda b: f"застрял после {_ru_bounces(b, ('отскока', 'отскоков', 'отскоков'))}",
        "win": "ПОБЕДИЛ {c}!", "win_sub": "за {t}",
        "colors": ["КРАСНЫЙ", "СИНИЙ", "ЗЕЛЁНЫЙ", "ЖЁЛТЫЙ"],
    },
    "en": {
        "title": {"single": "Will the ball escape?", "rings": "Can the ball escape {n} rings?",
                  "grow": "The ball grows with every bounce. Will it escape?", "race": "Which color escapes first?"},
        "info": {"single": "Bounces: {b}", "rings": "Rings: {k}   ·   Bounces: {b}",
                 "grow": "Bounces: {b}   ·   Size: ×{x}", "race": "Comment your color!"},
        "escaped": "ESCAPED!",
        "escaped_sub": lambda t, b: f"in {t} · {_en_bounces(b)}",
        "stuck": "STUCK!",
        "stuck_sub": lambda b: f"after {_en_bounces(b)}",
        "win": "{c} WINS!", "win_sub": "in {t}",
        "colors": ["RED", "BLUE", "GREEN", "YELLOW"],
    },
}


# ---------------------------------------------------------------- physics
def simulate(cfg, seed, max_t):
    rng = random.Random(seed)
    n, nb = cfg["rings"], cfg["balls"]
    radii = [cfg["r0"] + i * cfg["step"] for i in range(n)]
    gap = math.radians(cfg["gap_deg"])
    omegas = [rng.uniform(*cfg["omega"]) * (1 if i % 2 == 0 else -1) for i in range(n)]
    phase = [rng.uniform(0, 2 * math.pi) for _ in range(n)]
    balls = []
    for b in range(nb):
        if nb == 1:
            x, y = CX + rng.uniform(-30, 30), CY + rng.uniform(-30, 30)
        else:
            a = 2 * math.pi * b / nb + rng.uniform(-0.3, 0.3)
            x, y = CX + 110 * math.cos(a), CY + 110 * math.sin(a)
        a0, sp = rng.uniform(0, 2 * math.pi), rng.uniform(250, 450)
        balls.append(dict(x=x, y=y, vx=sp * math.cos(a0), vy=sp * math.sin(a0), r=float(cfg["ball_r"]),
                          out=False, stuck=False))
    g, dt = cfg["gravity"], 1.0 / (FPS * SUB)
    active, bounces, t = 0, 0, 0.0
    done_t = outcome = winner = None
    events, states = [], []
    for _ in range(int(max_t * FPS)):
        for _ in range(SUB):
            t += dt
            for bi, b in enumerate(balls):
                if b["stuck"]:
                    continue
                b["vy"] += g * dt
                b["x"] += b["vx"] * dt
                b["y"] += b["vy"] * dt
                if b["out"] or active >= n:
                    continue
                R = radii[active]
                dx, dy = b["x"] - CX, b["y"] - CY
                d = math.hypot(dx, dy)
                if d + b["r"] < R:
                    continue
                rel = (math.atan2(dy, dx) - (phase[active] + omegas[active] * t)) % (2 * math.pi)
                fits = 2 * R * math.sin(gap / 2) > 2 * b["r"] + 4
                if rel < gap and fits:
                    if d >= R:  # the ball's centre went through the opening
                        if nb > 1:
                            b["out"] = True
                            events.append((t, "out", bi))
                            if winner is None:
                                winner, done_t, outcome = bi, t, "win"
                        else:
                            events.append((t, "break", active))
                            active += 1
                            if active == n:
                                done_t, outcome = t, "escape"
                    continue
                nx, ny = dx / d, dy / d
                b["x"], b["y"] = CX + nx * (R - b["r"]), CY + ny * (R - b["r"])
                dot = b["vx"] * nx + b["vy"] * ny
                if dot <= 0:
                    continue
                b["vx"] -= 2 * dot * nx
                b["vy"] -= 2 * dot * ny
                k = rng.uniform(-cfg["kick"], cfg["kick"])
                b["vx"], b["vy"] = b["vx"] - ny * k, b["vy"] + nx * k
                spd = math.hypot(b["vx"], b["vy"])
                if spd > VMAX:
                    b["vx"], b["vy"] = b["vx"] / spd * VMAX, b["vy"] / spd * VMAX
                bounces += 1
                events.append((t, "bounce", bi))
                if cfg["grow"]:
                    b["r"] = min(b["r"] + cfg["grow"], R * 0.9)
                    b["x"], b["y"] = CX + nx * (R - b["r"]), CY + ny * (R - b["r"])
                    if b["r"] >= R * 0.9 and done_t is None:
                        done_t, outcome = t, "stuck"
                        b["stuck"] = True
            if nb > 1:
                live = [b for b in balls if not b["out"]]
                for i in range(len(live)):
                    for j in range(i + 1, len(live)):
                        p, q = live[i], live[j]
                        dx, dy = q["x"] - p["x"], q["y"] - p["y"]
                        d, m = math.hypot(dx, dy), p["r"] + q["r"]
                        if 0 < d < m:
                            nx, ny = dx / d, dy / d
                            rv = (q["vx"] - p["vx"]) * nx + (q["vy"] - p["vy"]) * ny
                            if rv < 0:
                                p["vx"] += rv * nx
                                p["vy"] += rv * ny
                                q["vx"] -= rv * nx
                                q["vy"] -= rv * ny
                                events.append((t, "clack", i))
                            o = (m - d) / 2
                            p["x"] -= nx * o
                            p["y"] -= ny * o
                            q["x"] += nx * o
                            q["y"] += ny * o
        states.append(dict(t=t, active=active, bounces=bounces,
                           balls=[(b["x"], b["y"], b["r"], b["out"]) for b in balls]))
        if done_t is not None and t > done_t + TAIL:
            break
    return dict(radii=radii, gap=gap, omegas=omegas, phase=phase, states=states, events=events,
                done_t=done_t, outcome=outcome, winner=winner, bounces=bounces)


def acceptable(cfg, sim, want):
    if sim["done_t"] is None:
        return False
    lo, hi = cfg["window"]
    if not lo <= sim["done_t"] <= hi:
        return False
    if want and sim["outcome"] != want:
        return False
    breaks = [e[0] for e in sim["events"] if e[1] == "break"]
    if breaks and breaks[0] < cfg["first_min"]:
        return False
    return all(b - a >= cfg["spacing"] for a, b in zip(breaks, breaks[1:]))


def find_seed(cfg, start, want, tries=3000):
    for s in range(start, start + tries):
        sim = simulate(cfg, s, cfg["window"][1] + TAIL + 1)
        if acceptable(cfg, sim, want):
            return s
    raise SystemExit("no seed found - widen the window")


# ---------------------------------------------------------------- sound
def tone(freq, dur, vol, decay):
    t = np.arange(int(SR * dur)) / SR
    w = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(4 * np.pi * freq * t) + 0.1 * np.sin(6 * np.pi * freq * t)
    return vol * w * np.exp(-t * decay) * np.minimum(1.0, t / 0.004)


def build_audio(sim, total_s, path, seed):
    rng = np.random.default_rng(seed)
    buf = np.zeros(int(SR * (total_s + 2)))
    scale = [523.25, 587.33, 659.25, 783.99, 880.0, 1046.5, 1174.66, 1318.51, 1567.98, 1760.0]

    def add(sig, at):
        i = int(at * SR)
        j = min(len(buf), i + len(sig))
        if i < len(buf):
            buf[i:j] += sig[: j - i]

    note, last = 0, -1.0
    for t, kind, idx in sim["events"]:
        if kind == "bounce" and t - last > 0.045:
            add(tone(scale[note % len(scale)], 0.35, 0.28, 14), t)
            note, last = note + 1, t
        elif kind == "clack" and t - last > 0.045:
            add(tone(1900, 0.05, 0.10, 90), t)
            last = t
        elif kind in ("break", "out"):
            root = 261.63 * (2 ** (idx / 4))
            for m in (1, 1.25, 1.5, 2):
                add(tone(root * m, 0.9, 0.16, 4), t)
            k = int(SR * 0.25)
            add(rng.standard_normal(k) * np.exp(-np.arange(k) / SR * 22) * 0.12, t)
    if sim["outcome"] in ("escape", "win"):
        for k, f in enumerate((523.25, 659.25, 783.99, 1046.5)):
            add(tone(f, 1.2, 0.22, 3), sim["done_t"] + 0.08 * k)
    elif sim["outcome"] == "stuck":
        for k, f in enumerate((392.0, 369.99, 349.23, 293.66)):
            add(tone(f, 0.9, 0.22, 3), sim["done_t"] + 0.22 * k)
    buf = buf[: int(SR * total_s)]
    buf = buf / max(1e-9, np.max(np.abs(buf))) * 0.85
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())


# ---------------------------------------------------------------- visuals
def ring_sprite(R, wall, color, gap):
    ss, outer = 4, R + wall
    size = 2 * outer + 8
    big = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    c = size * ss / 2
    ImageDraw.Draw(big).arc([c - outer * ss, c - outer * ss, c + outer * ss, c + outer * ss],
                            math.degrees(gap), 360, fill=color + (255,), width=wall * ss)
    return big.resize((size, size), Image.LANCZOS)


_BALLS = {}


def ball_sprite(r, color):
    key = (r, color)
    if key not in _BALLS:
        ss = 2 if r > 60 else 4
        size = 4 * r
        big = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
        c = size * ss / 2
        ImageDraw.Draw(big).ellipse([c - r * ss * 1.6, c - r * ss * 1.6, c + r * ss * 1.6, c + r * ss * 1.6],
                                    fill=color + (70,))
        glow = big.filter(ImageFilter.GaussianBlur(r * ss * 0.5))
        ImageDraw.Draw(glow).ellipse([c - r * ss, c - r * ss, c + r * ss, c + r * ss], fill=color + (255,))
        _BALLS[key] = glow.resize((size, size), Image.LANCZOS)
    return _BALLS[key]


def fit_font(text, max_w, size, min_size=28):
    for s in range(size, min_size - 1, -2):
        f = ImageFont.truetype(FONT, s)
        if f.getlength(text) <= max_w:
            return f
    return ImageFont.truetype(FONT, min_size)


def fit_title(title, max_w, size=76, min_size=56):
    """One line if it fits at >= min_size, otherwise two balanced lines."""
    f = fit_font(title, max_w, size, min_size)
    if f.getlength(title) <= max_w:
        return [title], f
    words = title.split()
    cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    lines = [" ".join(words[:cut]), " ".join(words[cut:])]
    return lines, fit_font(max(lines, key=len), max_w, size, 30)


def plural(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def mmss(t):
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def render(mode, cfg, sim, pal, title, out_mp4, wav, lang="en"):
    n, nb = cfg["rings"], cfg["balls"]
    ring_cols = [(230, 230, 240)] if mode == "race" else pal["rings"]
    sprites = [ring_sprite(R, cfg["wall"], ring_cols[i % len(ring_cols)], sim["gap"])
               for i, R in enumerate(sim["radii"])]
    ball_cols = [c for _, c in RACE] if nb > 1 else [pal["ball"]]
    title_lines, f_title = fit_title(title, W - 120)
    title_lh = int(f_title.size * 1.2)
    title_y0 = 250 - (len(title_lines) - 1) * title_lh // 2
    f_info = ImageFont.truetype(FONT, 54)
    rng = random.Random(7)
    particles, breaks_done, trails = [], set(), [[] for _ in range(nb)]
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "medium", "-crf", "19",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_mp4],
        stdin=subprocess.PIPE)
    snaps, last = {}, len(sim["states"]) - 1
    for fi, st in enumerate(sim["states"]):
        t, active, bounces = st["t"], st["active"], st["bounces"]
        for et, kind, ring in sim["events"]:
            if kind == "break" and et <= t and ring not in breaks_done:
                breaks_done.add(ring)
                R = sim["radii"][ring] + cfg["wall"] / 2
                g0 = sim["phase"][ring] + sim["omegas"][ring] * et
                col = ring_cols[ring % len(ring_cols)]
                tang = sim["omegas"][ring] * R
                for _ in range(90):
                    a = g0 + sim["gap"] + rng.uniform(0, 2 * math.pi - sim["gap"])
                    s = rng.uniform(150, 520)
                    particles.append((et, CX + R * math.cos(a), CY + R * math.sin(a),
                                      math.cos(a) * s - math.sin(a) * tang, math.sin(a) * s + math.cos(a) * tang, col))
        canvas = Image.new("RGBA", (W, H), pal["bg"] + (255,))
        d = ImageDraw.Draw(canvas)
        for i in range(active, n):
            spr = sprites[i].rotate(-math.degrees(sim["phase"][i] + sim["omegas"][i] * t), resample=Image.BICUBIC)
            canvas.alpha_composite(spr, (CX - spr.width // 2, CY - spr.height // 2))
        alive = []
        for p in particles:
            age = t - p[0]
            if age > 1.2:
                continue
            alive.append(p)
            x = p[1] + p[3] * age
            y = p[2] + p[4] * age + 0.5 * cfg["gravity"] * age * age
            s = 9 * (1 - age / 1.2)
            d.rectangle([x - s, y - s, x + s, y + s], fill=p[5] + (255,))
        particles = alive
        for bi, (bx, by, br, _out) in enumerate(st["balls"]):
            col = ball_cols[bi % len(ball_cols)]
            tr = trails[bi]
            tr.append((bx, by))
            del tr[:-10]
            for k, (tx, ty) in enumerate(tr[:-1]):
                f = (k + 1) / len(tr)
                c = tuple(int(pal["bg"][j] + (col[j] - pal["bg"][j]) * f * 0.5) for j in range(3))
                r = br * (0.35 + 0.5 * f)
                d.ellipse([tx - r, ty - r, tx + r, ty + r], fill=c + (255,))
            spr = ball_sprite(int(round(br)), col)
            canvas.alpha_composite(spr, (int(bx - spr.width / 2), int(by - spr.height / 2)))
        for k, line in enumerate(title_lines):
            d.text((W // 2, title_y0 + k * title_lh), line, font=f_title, fill=(255, 255, 255), anchor="mm")
        T = TEXT[lang]
        size = f"{st['balls'][0][2] / cfg['ball_r']:.1f}"
        info = T["info"][mode].format(k=n - active, b=bounces, x=size)
        d.text((W // 2, 1640), info, font=fit_font(info, W - 120, 54), fill=(220, 220, 230), anchor="mm")
        d.text((W // 2, 1730), mmss(t), font=f_info, fill=(150, 150, 170), anchor="mm")
        if sim["done_t"] is not None and t >= sim["done_t"]:
            when = mmss(sim["done_t"])
            if sim["outcome"] == "win":
                col = RACE[sim["winner"]][1]
                big = T["win"].format(c=T["colors"][sim["winner"]])
                sub, ybig = T["win_sub"].format(t=when), 420
            elif sim["outcome"] == "stuck":
                col = (255, 90, 90)
                big, sub, ybig = T["stuck"], T["stuck_sub"](bounces), 420
            else:
                col = ring_cols[0]
                big, sub, ybig = T["escaped"], T["escaped_sub"](when, bounces), CY - 60
            d.text((W // 2, ybig), big, font=fit_font(big, W - 100, 140, 60), fill=col, anchor="mm")
            d.text((W // 2, ybig + 105), sub, font=fit_font(sub, W - 120, 60), fill=(255, 255, 255), anchor="mm")
        frame = canvas.convert("RGB")
        if fi in (0, last // 2, last - 5):
            snaps[fi] = frame.copy()
        ff.stdin.write(frame.tobytes())
    ff.stdin.close()
    ff.wait()
    return snaps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=MODES, default="single")
    ap.add_argument("--rings", type=int)
    ap.add_argument("--seed", type=int, default=1, help="first seed to try")
    ap.add_argument("--want", help="required outcome: escape | stuck | win")
    ap.add_argument("--palette", type=int, default=0)
    ap.add_argument("--lang", choices=TEXT, default="en")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    cfg = dict(MODES[a.mode])
    if a.rings:
        cfg["rings"] = a.rings
    seed = find_seed(cfg, a.seed, a.want)
    sim = simulate(cfg, seed, cfg["window"][1] + TAIL + 1)
    total = len(sim["states"]) / FPS
    title = TEXT[a.lang]["title"][a.mode].format(n=cfg["rings"])
    pal = PALETTES[a.palette % len(PALETTES)]
    base = os.path.splitext(a.out)[0]
    build_audio(sim, total, base + ".wav", seed)
    snaps = render(a.mode, cfg, sim, pal, title, a.out, base + ".wav", a.lang)
    for fi, im in snaps.items():
        im.resize((W // 2, H // 2)).save(f"{base}_frame{fi:04d}.png")
    meta = dict(mode=a.mode, seed=seed, rings=cfg["rings"], title=title, duration_s=round(total, 2),
                end_s=round(sim["done_t"], 2), outcome=sim["outcome"],
                lang=a.lang,
                winner=TEXT[a.lang]["colors"][sim["winner"]] if sim["winner"] is not None else None,
                ring_breaks_s=[round(e[0], 2) for e in sim["events"] if e[1] == "break"],
                bounces=sim["bounces"])
    json.dump(meta, open(base + ".json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
