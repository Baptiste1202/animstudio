"""Numbered contact sheet of a folder of video clips, to pick which ones to keep (e.g. LoRA candidates).

Usage: python scripts/contact_sheet.py <folder> [--out sheet.jpg] [--frames 3]
Writes the sheet (one row per clip: number, name, duration, size, then frames taken across the clip)
and <sheet>.txt with the same numbering.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

VIDEO = {".mp4", ".mov", ".webm", ".mkv"}
THUMB_H = 240


def probe(path: Path) -> tuple[float, int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    st = data["streams"][0]
    return float(data["format"]["duration"]), int(st["width"]), int(st["height"])


def frame(path: Path, t: float, dest: Path) -> Image.Image:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                    "-vf", f"scale=-2:{THUMB_H}", str(dest)], check=True)
    return Image.open(dest).convert("RGB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--frames", type=int, default=3)
    args = ap.parse_args()
    clips = sorted(p for p in args.folder.iterdir() if p.suffix.lower() in VIDEO)
    out = args.out or args.folder.parent / f"planche_{args.folder.name}.jpg"
    font = ImageFont.load_default(size=22)
    rows, lines = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for i, clip in enumerate(clips, 1):
            dur, w, h = probe(clip)
            info = f"{i:02d}  {clip.name}  {dur:.1f} s  {w}x{h}"
            lines.append(info)
            # Frames at 15%, 50%, 85% of the clip (avoids black first/last frames)
            ts = [dur * (0.15 + 0.7 * k / max(args.frames - 1, 1)) for k in range(args.frames)]
            thumbs = [frame(clip, t, Path(tmp) / f"{i}_{k}.jpg") for k, t in enumerate(ts)]
            row = Image.new("RGB", (sum(t.width for t in thumbs) + 8 * len(thumbs), THUMB_H + 36), "white")
            ImageDraw.Draw(row).text((6, 6), info, fill="black", font=font)
            x = 0
            for t in thumbs:
                row.paste(t, (x, 36))
                x += t.width + 8
            rows.append(row)
    sheet = Image.new("RGB", (max(r.width for r in rows), sum(r.height + 12 for r in rows)), "white")
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height + 12
    sheet.save(out, quality=85)
    out.with_suffix(".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
