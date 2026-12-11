"""Lip sync pass: per-speaker voice tracks (the LatentSync container is not run here)."""

import subprocess

import numpy as np

from animstudio.pipeline import lipsync


def test_track_keeps_only_the_speakers_lines(tmp_path):
    voice = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-ar", "16000", "-ac", "1", str(voice)], check=True)
    lines = [{"char": "lena", "start": 0.5, "end": 1.5}, {"char": "macron", "start": 2.2, "end": 3.5}]
    out = lipsync.track_of(voice, lines, "lena", tmp_path / "lena.wav")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    pcm = np.abs(np.frombuffer(raw, np.int16).astype(np.float32))
    level = lambda a, b: pcm[int(a * 16000):int(b * 16000)].mean()      # noqa: E731
    assert level(0.7, 1.3) > 1000 and level(2.4, 3.3) < 10 and level(0.0, 0.3) < 10
    assert lipsync.track_of(voice, lines, "melenchon", tmp_path / "x.wav") is None


def test_speaker_in_three_quarter_view_found_by_elimination(tmp_path, monkeypatch):
    import cv2
    from animstudio.pipeline import face_fix
    video = tmp_path / "v.mp4"
    w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 24, (64, 128))
    for _ in range(12):
        w.write(np.zeros((128, 64, 3), np.uint8))
    w.release()
    macron = face_fix.Face(5, 10, 20, 20, 0.9, np.zeros(15))
    lena = face_fix.Face(35, 10, 20, 20, 0.9, np.zeros(15))
    monkeypatch.setattr(face_fix, "detect", lambda storage, frame: [macron, lena])
    monkeypatch.setattr(face_fix, "identify", lambda storage, frame, f, chars: "macron" if f is macron else None)
    chars = {"lena": ["a"], "macron": ["b"]}
    track = lipsync.speaker_track(None, video, "lena", chars)
    assert track and all(t[1] == 45 for t in track)
    # a third, unknown face: no guess
    monkeypatch.setattr(face_fix, "detect", lambda storage, frame: [macron, lena, lena])
    assert lipsync.speaker_track(None, video, "lena", chars) is None


def test_extra_not_taken_for_the_only_character(tmp_path, monkeypatch):
    # 11 Dec 2026: Léna alone in the cast, an extra (bigger face) beside her got her lines
    import cv2
    from animstudio.pipeline import face_fix
    video = tmp_path / "v.mp4"
    w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 24, (64, 128))
    for _ in range(12):
        w.write(np.zeros((128, 64, 3), np.uint8))
    w.release()
    lena = face_fix.Face(5, 10, 20, 20, 0.9, np.zeros(15))
    extra = face_fix.Face(35, 10, 26, 26, 0.9, np.zeros(15))
    monkeypatch.setattr(face_fix, "detect", lambda storage, frame: [lena, extra])
    monkeypatch.setattr(face_fix, "similarity", lambda storage, frame, f, keys: 0.6 if f is lena else 0.2)
    track = lipsync.speaker_track(None, video, "lena", {"lena": ["a"]})
    assert track and all(t[1] == 15 for t in track)
