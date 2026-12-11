"""How close the main face of each clip (or image) is to a character's source photos.

Usage: python scripts/face_similarity.py <clip or image>... [--refs src_02.jpeg src_03.jpeg ...]
Prints, per file, the median and the lowest SFace cosine similarity over 10 frames, how many frames had a
face, and the median face height (share of the image). The same models as face_fix (storage/cache/face).

Calibration (10 Dec 2026, Léna's photos src_02-04): Gemini clips of Léna 0.76-0.79, her realistic portrait
0.81, another woman 0.23. Under about 0.55 the face is worth checking by eye; a small face (height under
0.10) also lowers the score.
"""

from __future__ import annotations

import argparse
import statistics
import subprocess
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FACE = ROOT / "storage/cache/face"
DEFAULT_REFS = [ROOT / f"storage/library/characters/lena/images/src_0{i}.jpeg" for i in (2, 3, 4)]
IMAGES = {".png", ".jpg", ".jpeg", ".webp"}

det = cv2.FaceDetectorYN.create(str(FACE / "face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.8)
rec = cv2.FaceRecognizerSF.create(str(FACE / "face_recognition_sface_2021dec.onnx"), "")


def largest_face(img):
    det.setInputSize((img.shape[1], img.shape[0]))
    _, rows = det.detect(img)
    return None if rows is None else max(rows, key=lambda r: r[2] * r[3])


def frames(video: Path, n: int = 10):
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(video)], capture_output=True, text=True, check=True).stdout)
    for k in range(n):
        t = dur * (0.05 + 0.9 * k / (n - 1))
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                              "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        # no frame near the end when the audio track outlasts the video one
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) if raw else None
        if img is not None:
            yield img


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--refs", nargs="+", type=Path, default=DEFAULT_REFS)
    args = ap.parse_args()
    refs = []
    for r in args.refs:
        img = cv2.imread(str(r))
        face = largest_face(img) if img is not None else None
        if face is None:
            raise SystemExit(f"no face in the reference {r}")
        refs.append(rec.feature(rec.alignCrop(img, face)))
    for path in args.files:
        imgs = [cv2.imread(str(path))] if path.suffix.lower() in IMAGES else list(frames(path))
        sims, sizes = [], []
        for img in imgs:
            face = largest_face(img)
            if face is not None:
                feat = rec.feature(rec.alignCrop(img, face))
                sims.append(max(float(rec.match(feat, r, 0)) for r in refs))
                sizes.append(face[3] / img.shape[0])
        if not sims:
            print(f"  -- no face  {path.name}")
            continue
        print(f"{statistics.median(sims):5.2f}  min {min(sims):5.2f}  faces {len(sims)}/{len(imgs)}  "
              f"size {statistics.median(sizes):4.2f}  {path.name}")


if __name__ == "__main__":
    main()
