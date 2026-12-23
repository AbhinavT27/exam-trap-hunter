#!/usr/bin/env python3
"""Build assets/demo.gif from the real demo run (samples/chem-midterm.txt -> tests/runs/demo.md). Needs Pillow.
Run it only after tests/runs/demo.md exists."""
import re
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, PAD = 900, 560, 26
BG, INK, HEAD, RED, GREEN, MUTED = (245, 247, 238), (32, 36, 28), (52, 92, 44), (170, 60, 30), (40, 110, 60), (110, 118, 104)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
f, fb, fh, fs, fm = (ImageFont.truetype(SANS, 17), ImageFont.truetype(BOLD, 17), ImageFont.truetype(BOLD, 24),
                     ImageFont.truetype(SANS, 14), ImageFont.truetype(MONO, 15))
PILL = "Exam Trap Hunter  |  past exam + notes in, traps + practice set out"
MESSAGE = "\"here's last year's midterm and my notes. what are the tricks?\""


def clean(s):
    s = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", s)
    return s.replace("**", "").replace("*", "").replace("`", "").strip()


def base(title):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 46], fill=HEAD)
    d.text((PAD, 12), PILL, font=fb, fill=(255, 255, 255))
    if title:
        d.text((PAD, 60), title, font=fh, fill=HEAD)
    return im, d


def text_frame(title, lines, mono=False, foot="Made-up sample data. Real run of the skill."):
    im, d = base(title)
    y = 102
    for color, bold, text in lines:
        for i, part in enumerate(textwrap.wrap(clean(text), 80 if not mono else 92) or [""]):
            if y > H - 50:
                break
            d.text((PAD, y), part, font=fm if mono else (fb if bold and i == 0 else f), fill=color)
            y += 22
        y += 3
    d.text((PAD, H - 28), foot, font=fs, fill=MUTED)
    return im


def section(run, emoji):
    m = re.search(rf"^#+\s*{emoji}[^\n]*\n(.*?)(?=^#+\s|\Z)", run, re.S | re.M)
    return m.group(1).strip() if m else ""


def main():
    run = (ROOT / "tests" / "runs" / "demo.md").read_text()
    exam = (ROOT / "samples" / "chem-midterm.txt").read_text().splitlines()
    start = next(i for i, l in enumerate(exam) if l.startswith("6."))
    frames = [text_frame(None, [(MUTED, False, l) for l in exam[start:start + 12]] + [(INK, True, MESSAGE)], mono=True)]
    dur = [4200]
    rows = [l for l in section(run, "🪤").splitlines() if l.startswith("|") and not re.match(r"^\|\s*:?-", l)]
    frames.append(text_frame("The traps, with question numbers", [(RED if i == 1 else INK, i == 0, " | ".join(c.strip() for c in r.strip("|").split("|"))) for i, r in enumerate(rows[:11])], mono=True))
    dur.append(7000)
    beat = [l for l in section(run, "🧭").splitlines() if l.strip().startswith(("-", "*"))]
    frames.append(text_frame("How to beat each trap", [(INK, False, l.lstrip("-* ")) for l in beat[:5]]))
    dur.append(7000)
    prac = section(run, "📝").splitlines()
    first = []
    for l in prac:
        if re.match(r"^\s*2\.", l):
            break
        if l.strip():
            first.append(l)
    frames.append(text_frame("Original practice, same trap", [(GREEN, False, l) for l in first[:8]]
                             + [(MUTED, False, "Answers live in a separate key at the end.")]))
    dur.append(6000)
    blind = [l for l in section(run, "🙈").splitlines() if l.strip()]
    if blind:
        frames.append(text_frame("Blind spots (labeled a guess)", [(INK, False, l) for l in blind[:5]]))
        dur.append(5500)
    out = ROOT / "assets" / "demo.gif"
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=dur, loop=0, optimize=True)
    frames[1].save(ROOT / "assets" / "demo-traps-frame.png")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
