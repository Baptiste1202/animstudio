"""Lip sync of one face in a clip with LatentSync 1.6.

  run.py <video> <voice> <out> [--track track.json] [--steps 40] [--guidance 1.5] [--seed 1247] [--no-deepcache]

<voice> holds only the lines of the face to sync (silence elsewhere: the mouth stays closed). LatentSync
redraws the largest face of the picture; with several people on screen, --track gives where the speaker's
face is over time ([[seconds, center x, center y, face height], ...]) and the face nearest to it is
redrawn instead. The output is at 25 fps (the model's rate) and keeps the clip's own audio track. A frame
where the face is not found (turned away, hidden, too far from the track) keeps its original picture
instead of stopping the whole clip.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path("/opt/LatentSync")
CKPT = Path("/cache/latentsync")
TMP = Path("/tmp/lipsync")
FPS = 25
TARGET: dict = {}         # "now": (x, y, h) where the speaker's face should be in the current frame


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def weights() -> None:
    from huggingface_hub import hf_hub_download
    for name in ("latentsync_unet.pt", "whisper/tiny.pt"):
        if not (CKPT / name).is_file():
            hf_hub_download("ByteDance/LatentSync-1.6", name, local_dir=CKPT)


def at(track: list[list[float]], t: float) -> tuple[float, float, float]:
    """The speaker's face (x, y, h) at time t, linearly interpolated between the samples."""
    if t <= track[0][0]:
        return tuple(track[0][1:])
    for a, b in zip(track, track[1:]):
        if a[0] <= t <= b[0]:
            k = (t - a[0]) / max(1e-6, b[0] - a[0])
            return tuple(u + k * (v - u) for u, v in zip(a[1:], b[1:]))
    return tuple(track[-1][1:])


def follow_the_speaker() -> None:
    """LatentSync's detector keeps only the face nearest to the speaker's track (none if too far)."""
    from latentsync.utils import face_detector as fd
    detect = fd.FaceDetector.__call__

    def call(self, frame, threshold=0.5):
        target = TARGET.get("now")
        if target is None:
            return detect(self, frame, threshold)
        x, y, h = target
        faces = self.app.get(frame)
        dist = lambda f: ((f.bbox[0] + f.bbox[2]) / 2 - x) ** 2 + ((f.bbox[1] + f.bbox[3]) / 2 - y) ** 2  # noqa: E731
        near = min(faces, key=dist, default=None)
        keep = [near] if near is not None and dist(near) ** 0.5 < max(h, 60) else []
        get, self.app.get = self.app.get, lambda _frame: keep
        try:
            return detect(self, frame, threshold)
        finally:
            self.app.get = get

    fd.FaceDetector.__call__ = call


def tolerate_missing_faces(track: list[list[float]] | None) -> None:
    import torch
    from latentsync.pipelines import lipsync_pipeline as lp

    def affine_transform_video(self, frames):
        found = []
        for i, frame in enumerate(frames):
            if track:
                TARGET["now"] = at(track, i / FPS)
            try:
                found.append(self.image_processor.affine_transform(frame))
            except RuntimeError:                # "Face not detected"
                found.append(None)
        ok = [i for i, r in enumerate(found) if r is not None]
        if not ok:
            raise RuntimeError("aucun visage trouvé dans le plan")
        self._missing = {i for i, r in enumerate(found) if r is None}
        print(f"visage trouvé sur {len(ok)}/{len(found)} images", flush=True)
        # the model needs a face for every frame: the nearest found one stands in, and is not pasted back
        found = [r if r is not None else found[min(ok, key=lambda j: abs(j - i))] for i, r in enumerate(found)]
        faces, boxes, matrices = zip(*found)
        return torch.stack(list(faces)), list(boxes), list(matrices)

    restore = lp.LipsyncPipeline.restore_video

    def restore_video(self, faces, video_frames, boxes, matrices):
        out = restore(self, faces, video_frames, boxes, matrices)
        for i in getattr(self, "_missing", ()):
            if i < len(out):
                out[i] = video_frames[i]
        return out

    lp.LipsyncPipeline.affine_transform_video = affine_transform_video
    lp.LipsyncPipeline.restore_video = restore_video


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("voice")
    ap.add_argument("out")
    ap.add_argument("--track", default="", help="json [[seconds, x, y, h], ...] of the speaker's face")
    ap.add_argument("--steps", type=int, default=40)
    ap.add_argument("--guidance", type=float, default=1.5)
    ap.add_argument("--seed", type=int, default=1247)
    ap.add_argument("--no-deepcache", action="store_true", help="slower, keeps more mouth detail")
    a = ap.parse_args()
    TMP.mkdir(parents=True, exist_ok=True)

    full = TMP / "full25.mp4"
    ffmpeg("-i", a.video, "-vf", f"fps={FPS}", "-an", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(full))
    track = json.loads(Path(a.track).read_text()) if a.track else None
    voice = TMP / "voice.wav"
    ffmpeg("-i", a.voice, "-af", f"apad,atrim=0:{duration(full):.3f}", "-ar", "16000", "-ac", "1", str(voice))

    weights()
    os.chdir(REPO)
    sys.path.insert(0, str(REPO))
    if track:
        follow_the_speaker()
    tolerate_missing_faces(track)
    from omegaconf import OmegaConf
    from scripts.inference import main as infer
    config_path = "configs/unet/stage2_512.yaml"
    synced = TMP / "synced.mp4"
    infer(OmegaConf.load(config_path), argparse.Namespace(
        unet_config_path=config_path, inference_ckpt_path=str(CKPT / "latentsync_unet.pt"), video_path=str(full),
        audio_path=str(voice), video_out_path=str(synced), inference_steps=a.steps, guidance_scale=a.guidance,
        temp_dir=str(TMP / "temp"), seed=a.seed, enable_deepcache=not a.no_deepcache))
    if not synced.is_file():
        raise SystemExit("LatentSync n'a rien produit")
    # Over the whole clip: a synced video a frame short (audio rounding) leaves the last frame as it was
    ffmpeg("-i", str(full), "-i", str(synced), "-i", a.video, "-filter_complex",
           "[0:v][1:v]overlay=0:0:eof_action=pass[v]", "-map", "[v]", "-map", "2:a?",
           "-c:v", "libx264", "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
           a.out)
    print("ok", a.out, flush=True)


if __name__ == "__main__":
    main()
