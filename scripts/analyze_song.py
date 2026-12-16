"""What a reference song is made of, for the music mode: tempo, key, sections, where the voice sings and where
the band plays alone. Run with the voice-tools venv (librosa, demucs):

    ~/.local/share/voice-tools-venv/bin/python -I scripts/analyze_song.py song.mp3 out.json [--vocals vocals.wav]

Without --vocals, Demucs (htdemucs, CPU) separates the voice first and writes it next to out.json.
Prints and writes JSON: {"bpm", "key", "duration", "sections": [{"start", "end", "energy", "sung"}], "sung_share"}.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import librosa
import numpy as np

KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Krumhansl-Schmuckler key profiles
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def key_of(y: np.ndarray, sr: int) -> str:
    chroma = librosa.feature.chroma_cqt(y=librosa.effects.harmonic(y), sr=sr).mean(axis=1)
    best = max(((np.corrcoef(np.roll(p, k), chroma)[0, 1], f"{KEYS[k]} {name}")
                for p, name in ((MAJOR, "major"), (MINOR, "minor")) for k in range(12)))
    return best[1]


def vocals_of(song: Path, out_dir: Path) -> Path:
    subprocess.run([sys.executable, "-m", "demucs", "--two-stems", "vocals", "-d", "cpu", "-n", "htdemucs",
                    "-o", str(out_dir), str(song)], check=True)
    return next(out_dir.glob(f"htdemucs/{song.stem}/vocals.wav"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("song", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--vocals", type=Path)
    a = ap.parse_args()
    y, sr = librosa.load(a.song, sr=22050, mono=True)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
    bpm = float(np.atleast_1d(tempo)[0])
    # sections: novelty boundaries on a beat-synchronous chroma + MFCC
    feats = np.vstack([librosa.feature.chroma_cqt(y=y, sr=sr), librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)])
    sync = librosa.util.sync(feats, beats)
    k = max(4, int(len(y) / sr / 20))                      # about one section per 20 s
    bounds = librosa.segment.agglomerative(sync, k)
    # sync() adds a column before the first beat: column i starts at beat i - 1
    starts = np.concatenate([[0.0], librosa.frames_to_time(beats, sr=sr)])
    times = [float(starts[b]) for b in bounds] + [len(y) / sr]
    rms = librosa.feature.rms(y=y)[0]
    rms_t = librosa.frames_to_time(np.arange(len(rms)), sr=sr)
    vocals = a.vocals or vocals_of(a.song, a.out.parent)
    v, _ = librosa.load(vocals, sr=sr, mono=True)
    vr = librosa.feature.rms(y=v)[0]
    sung_frames = vr > 0.25 * np.percentile(vr, 95)
    sections = []
    for s, e in zip(times[:-1], times[1:]):
        m = (rms_t >= s) & (rms_t < e)
        mv = m[: len(sung_frames)]
        sections.append({"start": round(s, 2), "end": round(e, 2),
                         "energy": round(float(rms[m].mean() / rms.max()), 2) if m.any() else 0.0,
                         "sung": round(float(sung_frames[mv].mean()), 2) if mv.any() else 0.0})
    out = {"bpm": round(bpm, 1), "key": key_of(y, sr), "duration": round(len(y) / sr, 1),
           "sung_share": round(float(sung_frames.mean()), 2), "sections": sections, "vocals": str(vocals)}
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
