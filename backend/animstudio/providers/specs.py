"""What each provider kind can do and what it costs, derived from config.yaml.

Shared by the real providers and their mocks, so that mock mode shows the same
constraints and cost estimates as the real thing (while spending nothing).
"""

from __future__ import annotations

import math

from animstudio.core.config import ProviderConfig
from animstudio.providers.base import VideoCapabilities, VideoRequest

WAN_KINDS = ("wan22_comfyui",)
LTX_KINDS = ("ltx25_comfyui",)
QWEN_KINDS = ("qwen_edit_comfyui", "flux2_comfyui", "qwen21_comfyui")    # ComfyUI image graphs, priced per GPU time
IMAGE_EDIT_KINDS = ("image_edit",) + QWEN_KINDS     # image models that redraw from references


def video_capabilities(p: ProviderConfig) -> VideoCapabilities:
    prm = p.params
    if p.kind == "wan22_comfyui":
        clip_s = prm.get("frames_per_clip", 81) / prm.get("fps", 16)
        # Clips are chained by their last frame, but the workflow takes no end image (yet).
        return VideoCapabilities(resolutions=["480p", "720p"], min_s=2.0, max_s=30.0, clip_s=round(clip_s, 3))
    if p.kind == "wan22_public":
        durations = prm.get("durations", [5, 8, 10, 15])
        return VideoCapabilities(resolutions=prm.get("resolutions", ["720p"]), min_s=min(durations),
                                 max_s=60.0, durations=durations, negative_prompt=True)
    if p.kind == "seedance":
        return VideoCapabilities(resolutions=prm.get("resolutions", ["480p", "720p"]), min_s=prm.get("min_s", 4),
                                 max_s=60.0, native_audio=True, last_image=True, camera_fixed=True)
    if p.kind in LTX_KINDS:                           # voice and sounds with the video, first/last frame
        # the first/last-frame workflow is not wired yet: no end image
        return VideoCapabilities(resolutions=prm.get("resolutions", ["480p", "720p"]), min_s=prm.get("min_s", 2),
                                 max_s=60.0, native_audio=True)
    raise ValueError(f"type de fournisseur vidéo inconnu : {p.kind}")


def wan_frames(p: ProviderConfig, duration_s: float) -> list[int]:
    """Frames of each chained Wan clip (4n+1 each, at most frames_per_clip). The scene is split
    evenly; each clip after the first starts on the previous clip's last frame."""
    fps, max_frames = p.params.get("fps", 16), p.params.get("frames_per_clip", 81)
    total = max(1, math.ceil(duration_s * fps - 1e-6))          # frames after the first one
    n = max(1, math.ceil(total / (max_frames - 1)))
    per = 4 * math.ceil(total / n / 4)
    return [min(max_frames, per + 1)] * n


def split_clips(p: ProviderConfig, duration_s: float) -> list[float]:
    """Durations of the clips needed for one scene (chained when the model's clip is shorter)."""
    caps = video_capabilities(p)
    if caps.clip_s:                                   # Wan self-hosted: chained clips of up to ~5 s
        fps = p.params.get("fps", 16)
        return [round(f / fps, 3) for f in wan_frames(p, duration_s)]
    if caps.durations:                                # public Wan: pick allowed durations
        longest = max(caps.durations)
        clips: list[float] = []
        rest = duration_s
        while rest > longest:
            clips.append(longest)
            rest -= longest
        clips.append(min(d for d in caps.durations if d >= rest) if rest > 0 else min(caps.durations))
        return [float(c) for c in clips]
    max_clip = p.params.get("max_s", 12)              # Seedance: 4-12 s per clip
    n = max(1, math.ceil(duration_s / max_clip))
    each = max(caps.min_s, math.ceil(duration_s / n))
    return [float(each)] * n


def video_cost(p: ProviderConfig, req: VideoRequest) -> float:
    pricing, prm = p.pricing, p.params
    clips = split_clips(p, req.duration_s)
    if p.kind == "wan22_comfyui":                    # GPU time grows with the number of frames
        exec_s = prm.get("estimated_exec_s", {}).get(req.resolution, 120)
        full = prm.get("frames_per_clip", 81)
        seconds = sum(exec_s * f / full for f in wan_frames(p, req.duration_s))
        return round(seconds * pricing.get("usd_per_gpu_hour", 0) / 3600, 4)
    if p.kind == "wan22_public":
        table = {int(k): v for k, v in pricing.get("per_clip_usd", {}).items()}
        return round(sum(table.get(int(c), 0.06 * c) for c in clips), 4)
    if p.kind == "seedance":
        rate = pricing.get("usd_per_second", {}).get(req.resolution, 0)
        return round(sum(clips) * rate, 4)
    if p.kind in LTX_KINDS:                           # GPU seconds per second of video, measured
        per_s = prm.get("exec_s_per_video_s", {}).get(req.resolution, 12)
        return round(sum(clips) * per_s * pricing.get("usd_per_gpu_hour", 0) / 3600, 4)
    return 0.0


def cold_start_cost(p: ProviderConfig) -> float:
    """Self-hosted endpoints only: model loading billed once per batch of jobs."""
    if p.kind not in WAN_KINDS + LTX_KINDS:
        return 0.0
    return round(p.params.get("estimated_cold_start_s", 300) * p.pricing.get("usd_per_gpu_hour", 0) / 3600, 4)


def video_time(p: ProviderConfig, req: VideoRequest) -> float:
    clips = split_clips(p, req.duration_s)
    if p.kind == "wan22_comfyui":
        return len(clips) * p.params.get("estimated_exec_s", {}).get(req.resolution, 120)
    if p.kind == "wan22_public":
        return 70.0 * len(clips)
    if p.kind in LTX_KINDS:
        return sum(clips) * p.params.get("exec_s_per_video_s", {}).get(req.resolution, 12)
    return 60.0 * len(clips)


def resolution_label(size: tuple[int, int]) -> str:
    """1k / 2k / 4k class of an output size (longest side)."""
    side = max(size)
    return "4k" if side > 2600 else "2k" if side > 1400 else "1k"


def aspect_ratio(size: tuple[int, int], allowed: list[str]) -> str:
    """Allowed ratio closest to the requested size."""
    target = size[0] / size[1]
    def value(r: str) -> float:
        a, b = r.split(":")
        return int(a) / int(b)
    return min(allowed, key=lambda r: abs(value(r) - target))


def fixed_size(size: tuple[int, int], allowed: list[str]) -> str:
    """Allowed "w*h" with the closest ratio, then the largest area."""
    target = size[0] / size[1]
    def key(s: str):
        w, h = (int(x) for x in s.split("*"))
        return (round(abs(w / h - target), 2), -w * h)
    return min(allowed, key=key)


def image_cost(p: ProviderConfig, n: int = 1, size: tuple[int, int] = (1024, 1024)) -> float:
    if p.kind in QWEN_KINDS:                          # GPU time: one cold start, then ~25 s per image
        seconds = p.params.get("estimated_cold_start_s", 90) + n * p.params.get("estimated_exec_s", 27)
        return round(seconds * p.pricing.get("usd_per_gpu_hour", 0) / 3600, 4)
    if "per_resolution_usd" in p.pricing:
        return round(n * p.pricing["per_resolution_usd"].get(resolution_label(size), 0), 4)
    mp = size[0] * size[1] / 1_000_000
    if "usd_per_megapixel" in p.pricing:
        return round(n * mp * p.pricing["usd_per_megapixel"], 4)
    # Seedream: measured flat (0.027 $) at 0.9, 1.3 and 2.1 MP; the docs show 0.113 $ for 4.2 MP, so
    # above the largest measured size we assume a per-MP price (upper bound) until a real call says otherwise.
    unit = p.pricing.get("usd_per_image", 0)
    flat_up_to = p.pricing.get("flat_up_to_mp")
    if flat_up_to is None:
        return round(n * unit, 4)
    return round(n * (unit if mp <= flat_up_to else unit * mp), 4)


def tts_cost(p: ProviderConfig, text: str) -> float:
    if "usd_per_1k_chars" in p.pricing:
        return round(len(text) / 1000 * p.pricing["usd_per_1k_chars"], 5)
    return gpu_estimate(p, 10)


def lipsync_cost(p: ProviderConfig, duration_s: float, resolution: str) -> float:
    if "per_video_usd" in p.pricing:
        return p.pricing["per_video_usd"].get(resolution, 0.0)
    return gpu_estimate(p, 12 * duration_s)        # rough: ~12 GPU-s per second of video, to measure


def sfx_cost(p: ProviderConfig, duration_s: float) -> float:
    return gpu_estimate(p, 10 + 2 * duration_s)


def vc_cost(p: ProviderConfig, duration_s: float) -> float:
    return gpu_estimate(p, 10 + duration_s)


def gpu_estimate(p: ProviderConfig, gpu_seconds: float) -> float:
    return round(gpu_seconds * p.pricing.get("usd_per_gpu_hour", 0) / 3600, 4)
