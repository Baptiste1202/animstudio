"""RunPod public endpoints: Seedream (images), Minimax (voice), InfiniteTalk (talking video
from an image) and Seedance 1.5 Pro (video).

Files are sent inline (base64), never published: "data_uri" sends "data:<mime>;base64,...",
"base64" sends the raw base64 string. RunPod documents these fields as URLs; IA_farm's
benchmark showed base64 accepted by Seedance. Images are first compacted to a JPEG
(longest side <= runpod.image_max_side) to stay under the 10 MB request limit.
"""

from __future__ import annotations

import base64
import hashlib
import mimetypes
import time
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from animstudio.core.config import AppConfig, ProviderConfig
from animstudio.core.storage import LocalStorage, compact_image
from animstudio.providers import specs
from animstudio.providers.base import (
    GenerationFailed,
    GenerationResult,
    ProviderStatus,
    VideoCapabilities,
    VideoRequest,
)
from animstudio.providers.runpod_client import RunpodClient, output_cost, output_url

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


class PublicEndpoint:
    def __init__(self, provider_id: str, category: str, cfg: ProviderConfig, storage: LocalStorage,
                 runpod_key: str, app_cfg: AppConfig, transport=None):
        self.id = provider_id
        self.category = category
        self.cfg = cfg
        self.label = cfg.label
        self.storage = storage
        self.app_cfg = app_cfg
        rp = app_cfg.runpod
        self.client = RunpodClient(runpod_key, rp.api_base, rp.poll_interval_s, rp.request_limit_mb, transport)

    async def health(self) -> ProviderStatus:
        return ProviderStatus(id=self.id, category=self.category, label=self.label, available=True,
                              deprecated=self.cfg.deprecated, replacement=self.cfg.replacement)

    # --- files out ---

    def ref(self, key: str) -> str:
        path = self.storage.path(key)
        if path.suffix.lower() in IMAGE_EXTS:
            # Compacted copies live in a cache, out of the character / project folders.
            stamp = f"{key}:{path.stat().st_mtime_ns}:{self.app_cfg.runpod.image_max_side}"
            digest = hashlib.sha1(stamp.encode("utf-8")).hexdigest()[:16]
            cached = self.storage.path(f"cache/send/{digest}.jpg")
            path = cached if cached.is_file() else compact_image(path, cached, self.app_cfg.runpod.image_max_side)
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        if self.cfg.transport == "base64":
            return data
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        return f"data:{mime};base64,{data}"

    # --- files in ---

    async def _deliver(self, payload: dict, dest_key: str, started: float, *, estimate: float,
                       units: float, unit_label: str, timeout_s: float = 1800) -> GenerationResult:
        resp = await self.client.run_and_wait(self.cfg.endpoint_id, payload, timeout_s)
        output = resp.get("output")
        url = output_url(output)
        if not url:
            raise GenerationFailed(f"{self.label} : aucun fichier dans la réponse ({str(output)[:300]})")
        data = await self.client.download(url)
        key = _with_ext(dest_key, url)
        self.storage.write_bytes(key, data)
        cost = output_cost(output)
        return GenerationResult(
            key=key, cost_usd=cost if cost is not None else estimate, estimated=cost is None,
            provider=self.id, model=self.cfg.endpoint_id or self.cfg.kind, request_id=resp.get("id", ""),
            units=units, unit_label=unit_label, seconds=round(time.monotonic() - started, 1),
            meta={"execution_ms": resp.get("executionTime"), "delay_ms": resp.get("delayTime")},
        )


def _with_ext(dest_key: str, url: str) -> str:
    """Keep the extension of the delivered file (e.g. mp3 instead of the wav we asked for)."""
    ext = PurePosixPath(urlparse(url).path).suffix.lower()
    if not ext or ext == PurePosixPath(dest_key).suffix.lower():
        return dest_key
    return str(PurePosixPath(dest_key).with_suffix(ext))


def _size(size: tuple[int, int]) -> str:
    return f"{size[0]}*{size[1]}"


class SeedreamT2I(PublicEndpoint):
    def estimate_cost(self, n: int = 1, size: tuple[int, int] = (720, 1280)) -> float:
        return specs.image_cost(self.cfg, n, size)

    async def generate(self, prompt: str, dest_key: str, references: list[str] | None = None,
                       size: tuple[int, int] = (720, 1280), seed: int = -1,
                       negative_prompt: str = "", style: str = "") -> GenerationResult:
        if references:
            raise GenerationFailed("Seedream T2I n'accepte pas d'image de référence : utilise Seedream Edit")
        payload = {"prompt": prompt, "negative_prompt": negative_prompt, "size": _size(size), "seed": seed,
                   "enable_safety_checker": True}
        return await self._deliver(payload, dest_key, time.monotonic(), estimate=self.estimate_cost(1, size),
                                   units=1, unit_label="image")


class ImageEdit(PublicEndpoint):
    """Image editing from reference images (Seedream Edit, Nano Banana 2 / Pro, Qwen Edit).
    Models differ by how the output size is given: size_mode in config.yaml."""

    def estimate_cost(self, n: int = 1, size: tuple[int, int] = (720, 1280)) -> float:
        return specs.image_cost(self.cfg, n, size)

    def size_fields(self, size: tuple[int, int]) -> dict:
        prm = self.cfg.params
        mode = prm.get("size_mode", "pixels")
        if mode == "resolution":
            return {"resolution": specs.resolution_label(size),
                    "aspect_ratio": specs.aspect_ratio(size, prm.get("aspect_ratios", ["1:1", "16:9", "9:16"])),
                    "output_format": "png"}
        if mode == "fixed":
            return {"size": specs.fixed_size(size, prm["sizes"]), "output_format": "png"}
        return {"size": _size(size)}

    async def generate(self, prompt: str, dest_key: str, references: list[str] | None = None,
                       size: tuple[int, int] = (720, 1280), seed: int = -1,
                       negative_prompt: str = "", style: str = "") -> GenerationResult:
        if not references:
            raise GenerationFailed(f"{self.label} a besoin d'au moins une image de référence")
        max_refs = self.cfg.params.get("max_refs", 10)
        payload = {"prompt": prompt, "images": [self.ref(k) for k in references[:max_refs]],
                   **self.size_fields(size)}
        if self.cfg.params.get("safety_param"):
            payload["enable_safety_checker"] = True
        return await self._deliver(payload, dest_key, time.monotonic(), estimate=self.estimate_cost(1, size),
                                   units=1, unit_label="image")


SeedreamEdit = ImageEdit   # kept for older imports


class MinimaxTTS(PublicEndpoint):
    def estimate_cost(self, text: str) -> float:
        return specs.tts_cost(self.cfg, text)

    async def synthesize(self, text: str, voice: dict, dest_key: str) -> GenerationResult:
        payload = {
            "prompt": text,
            "voice_id": voice.get("voice_id") or "Wise_Woman",
            "speed": voice.get("speed", 1.0),
            "volume": 1,
            "pitch": int(round(voice.get("pitch", 0))),   # Minimax takes whole semitones
            "emotion": voice.get("emotion", "neutral"),
            "english_normalization": False,
        }
        return await self._deliver(payload, dest_key, time.monotonic(), estimate=self.estimate_cost(text),
                                   units=len(text), unit_label="caractères")


class InfiniteTalkPublic(PublicEndpoint):
    mode = "image"

    def estimate_cost(self, duration_s: float, resolution: str) -> float:
        return specs.lipsync_cost(self.cfg, duration_s, resolution)

    async def lipsync(self, source: str, audio: str, prompt: str, dest_key: str,
                      resolution: str = "480p") -> GenerationResult:
        if Path(source).suffix.lower() not in IMAGE_EXTS:
            raise GenerationFailed("InfiniteTalk public part d'une image fixe, pas d'une vidéo")
        payload = {"prompt": prompt, "image": self.ref(source), "audio": self.ref(audio), "size": resolution,
                   "enable_safety_checker": True}
        return await self._deliver(payload, dest_key, time.monotonic(),
                                   estimate=self.estimate_cost(0, resolution), units=1, unit_label="vidéo")


class Seedance(PublicEndpoint):
    def capabilities(self) -> VideoCapabilities:
        return specs.video_capabilities(self.cfg)

    def estimate_cost(self, req: VideoRequest) -> float:
        return specs.video_cost(self.cfg, req)

    def estimate_time(self, req: VideoRequest) -> float:
        return specs.video_time(self.cfg, req)

    async def generate(self, req: VideoRequest, dest_key: str) -> GenerationResult:
        prm = self.cfg.params
        duration = int(round(min(max(req.duration_s, prm.get("min_s", 4)), prm.get("max_s", 12))))
        payload = {
            "prompt": req.prompt,
            "image": self.ref(req.image),
            "duration": duration,
            "resolution": req.resolution,
            "aspect_ratio": req.aspect_ratio,
            "camera_fixed": req.camera_fixed,
            "generate_audio": req.generate_audio,
            "seed": req.seed,
        }
        if req.last_image:
            payload["last_image"] = self.ref(req.last_image)
        estimate = self.estimate_cost(VideoRequest(**{**req.__dict__, "duration_s": duration}))
        return await self._deliver(payload, dest_key, time.monotonic(), estimate=estimate,
                                   units=duration, unit_label="s")
