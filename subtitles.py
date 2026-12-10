#!/usr/bin/env python3
"""Burn word-by-word subtitles into a hearing+animation short.

Transcribes the video's audio with whisper.cpp (run ./setup_whisper.sh first),
groups words into short chunks and burns them in with ffmpeg + libass.
The active word is highlighted. Captions sit just above the seam between the hearing
clip (top half) and the animation (bottom half) by default.

  python3 subtitles.py in.mp4 out.mp4
  python3 subtitles.py in.mp4 out.mp4 --prompt "Nvidia, Jensen Huang, Senator Kennedy"
  python3 subtitles.py in.mp4 --srt-only        # just write in.srt / in.ass
"""
import argparse, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "whisper", "bin", "whisper-cli")


def transcribe(video, model, prompt, threads):
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", video,
                        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav], check=True)
        cmd = [CLI, "-m", model, "-f", wav, "-t", str(threads), "-ml", "1", "-sow",
               "-oj", "-of", os.path.join(td, "t"), "-np"]
        if prompt:
            cmd += ["--prompt", prompt]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            sys.exit("whisper-cli failed:\n" + r.stderr[-2000:])
        data = json.load(open(os.path.join(td, "t.json"), encoding="utf-8"))
    words = []
    for seg in data["transcription"]:
        w = seg["text"].strip()
        if not w or re.fullmatch(r"\[.*\]|\(.*\)", w):  # skip [MUSIC], (laughs)
            continue
        words.append([seg["offsets"]["from"] / 1000, seg["offsets"]["to"] / 1000, w])
    return words


def chunk(words, max_words, max_chars, gap=0.6):
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words
                    or len(" ".join(x[2] for x in cur + [w])) > max_chars
                    or w[0] - cur[-1][1] > gap):
            out.append(cur); cur = []
        cur.append(w)
        if re.search(r"[.?!,;:]$", w[2]):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def ts_ass(t):
    cs = int(round(t * 100)); h, cs = divmod(cs, 360000); m, cs = divmod(cs, 6000); s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def ts_srt(t):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def write_ass(chunks, path, w, h, y, size, upper):
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,DejaVu Sans,{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{max(3, size // 12)},{max(2, size // 24)},5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for ci, c in enumerate(chunks):
        end_all = c[-1][1]
        if ci + 1 < len(chunks):  # hold the chunk on screen until the next one (max 0.5s extra)
            end_all = min(max(end_all, chunks[ci + 1][0][0]), end_all + 0.5)
        toks = [esc(x[2].upper() if upper else x[2]) for x in c]
        for i, wd in enumerate(c):
            st = wd[0]
            en = c[i + 1][0] if i + 1 < len(c) else end_all
            if en <= st:
                continue
            txt = " ".join(("{\\c&H00E5FF&}" + t + "{\\c&HFFFFFF&}") if j == i else t
                           for j, t in enumerate(toks))
            lines.append(f"Dialogue: 0,{ts_ass(st)},{ts_ass(en)},Cap,,0,0,0,,{{\\pos({w // 2},{y})}}{txt}")
    open(path, "w", encoding="utf-8").write(hdr + "\n".join(lines) + "\n")


def write_srt(chunks, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, c in enumerate(chunks, 1):
            f.write(f"{i}\n{ts_srt(c[0][0])} --> {ts_srt(c[-1][1])}\n{' '.join(x[2] for x in c)}\n\n")


def probe_size(video):
    o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0", video],
                       capture_output=True, text=True, check=True).stdout.strip()
    w, h = o.split(",")[:2]
    return int(w), int(h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--model", default=os.path.join(HERE, "whisper", "models", "ggml-small.en.bin"))
    ap.add_argument("--prompt", default="", help="names/terms to help spelling, e.g. 'Nvidia, Jensen Huang'")
    ap.add_argument("--y", type=float, default=0.465, help="caption centre, fraction of height (0.5 = seam)")
    ap.add_argument("--size", type=int, default=0, help="font size in px (default: width/14)")
    ap.add_argument("--words", type=int, default=3, help="max words per caption")
    ap.add_argument("--chars", type=int, default=20, help="max characters per caption")
    ap.add_argument("--no-upper", action="store_true")
    ap.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--srt-only", action="store_true")
    a = ap.parse_args()
    if not os.path.exists(CLI):
        sys.exit("whisper-cli not found: run ./setup_whisper.sh first")
    w, h = probe_size(a.input)
    words = transcribe(a.input, a.model, a.prompt, a.threads)
    chunks = chunk(words, a.words, a.chars)
    base = os.path.splitext(a.output or a.input)[0]
    write_srt(chunks, base + ".srt")
    write_ass(chunks, base + ".ass", w, h, int(h * a.y), a.size or w // 14, not a.no_upper)
    print(f"{len(words)} words, {len(chunks)} captions -> {base}.srt / {base}.ass")
    if a.srt_only:
        return
    if not a.output:
        sys.exit("give an output path, or --srt-only")
    ass = base + ".ass"
    vf = "ass=" + ass.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", a.input, "-vf", vf,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart", a.output], check=True)
    print("wrote", a.output)


if __name__ == "__main__":
    main()
