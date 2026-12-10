#!/usr/bin/env python3
"""Pick today's format (no repeats within a 7-day cycle, never the same type two days running),
render it, and write out_daily/<date>/post.json with title/description for publishing.

Usage: python3 daily.py [--date 2026-12-08]
"""
import argparse, datetime as dt, json, os, random, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
# pendulum appears twice per 7-day cycle (Yura: pendulum waves get the most views); galton/split/ripple dropped
NEW = ["layers", "melody", "pendulum", "sort", "pendulum", "billiard"]
BALL = ["single", "race", "grow", "rings"]
EPOCH = dt.date(2026, 12, 8)  # Dec 5-7 already scheduled with ball videos

TAGS = {
    "layers": "#satisfying #simulation #physics #oddlysatisfying #shorts",
    "melody": "#satisfying #music #guessthesong #bouncingball #shorts",
    "galton": "#satisfying #math #bellcurve #probability #shorts",
    "split": "#satisfying #simulation #physics #oddlysatisfying #shorts",
    "sort": "#satisfying #coding #algorithm #sortingalgorithm #shorts",
    "pendulum": "#satisfying #physics #pendulumwave #oddlysatisfying #shorts",
    "billiard": "#satisfying #physics #geometry #simulation #shorts",
    "ball": "#satisfying #simulation #bouncingball #oddlysatisfying #shorts",
}
DESC = {
    "layers": "One ball, many layers. Every hit cracks the ring. How long until it breaks out? Honest physics simulation, no cuts.",
    "melody": "Every bounce plays the next note. Comment your guess before the reveal!",
    "galton": "Every ball goes left or right at random, yet the same shape appears every time: the bell curve.",
    "split": "Every time a ball touches the wall, a new ball is born. Watch it explode.",
    "sort": "A sorting algorithm, visualized and turned into sound. Each tone is the height of a bar.",
    "pendulum": "Each pendulum swings at a slightly different speed. Waves, chaos... will they ever line up again? Watch to the end.",
    "billiard": "One light beam, bouncing inside a polygon. Every wall reflects it exactly, and every wall plays a note. Can you predict the next wall?",
    "ball": "Real physics simulation, nothing scripted. What did you predict?",
}


def pick(day):
    n = (day - EPOCH).days
    cyc, pos = divmod(n, 7)
    def order(c):
        r = random.Random(1000 + c)
        o = NEW[:] + [r.choice(BALL)]
        while True:
            r.shuffle(o)
            if o[0] in BALL or any(o[i] == o[i + 1] for i in range(len(o) - 1)):
                continue
            return o
    o = order(cyc)
    if pos == 0 and cyc > 0 and order(cyc - 1)[-1] == o[0]:
        o[0], o[1] = o[1], o[0]
    return o[pos], random.Random(day.toordinal()).randint(1, 10 ** 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.datetime.utcnow().date().isoformat())
    ap.add_argument("--fmt")
    a = ap.parse_args()
    day = dt.date.fromisoformat(a.date)
    fmt, seed = pick(day)
    fmt = a.fmt or fmt
    outdir = os.path.join(HERE, "out_daily", day.isoformat())
    os.makedirs(outdir, exist_ok=True)
    mp4 = os.path.join(outdir, f"{fmt}.mp4")
    if fmt in BALL:
        want = {"single": "escape", "rings": "escape", "grow": random.Random(seed).choice(["escape", "stuck"]),
                "race": None}[fmt]
        cmd = [sys.executable, os.path.join(HERE, "ballgen.py"), "--mode", fmt, "--seed", str(seed % 5000),
               "--palette", str(seed % 7), "--out", mp4]
        if want:
            cmd += ["--want", want]
    else:
        cmd = [sys.executable, os.path.join(HERE, "satisfy.py"), "--fmt", fmt, "--seed", str(seed), "--out", mp4]
        if random.Random(seed + 7).random() < 0.35:
            cmd.append("--no-voice")
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip().splitlines()[-1]
    meta = json.loads(out)
    key = "ball" if fmt in BALL else fmt
    title = meta["title"]
    if len(title) + len(" #shorts") <= 100:
        title += " #shorts"
    post = {"date": day.isoformat(), "fmt": fmt, "file": mp4, "title": title,
            "description": DESC[key] + "\n\n" + TAGS[key], "meta": meta}
    json.dump(post, open(os.path.join(outdir, "post.json"), "w"), indent=1)
    print(json.dumps(post, indent=1))


if __name__ == "__main__":
    main()
