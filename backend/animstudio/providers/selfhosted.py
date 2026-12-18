"""Workers we host on our own RunPod Serverless endpoints (billed per GPU-second).

wan22_comfyui: Wan 2.2 14B image-to-video (4 steps, LightX2V) on worker-comfyui. A scene longer
than one clip (81 frames, ~5 s) is made of chained clips: each starts on the previous clip's
last frame, and the next job is sent as soon as the previous one ends, so the worker (idle
timeout 2 s) does not cool down between them.

voice_tools (workers/voice_tools): Demucs + Chatterbox VC. Converts the voice of a clip
(e.g. Seedance native audio) to the character's reference voice, keeps the background
sounds and the timing, so the lips stay in sync.
"""

from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import time
import uuid

from animstudio.core import gpu_session, media
from animstudio.core.config import AppConfig, ProviderConfig
from animstudio.core.costs import gpu_cost
from animstudio.core.storage import LocalStorage, compact_image
from animstudio.providers import comfy_graphs, specs
from animstudio.providers.base import (
    GenerationFailed,
    GenerationResult,
    ProviderStatus,
    VideoCapabilities,
    VideoRequest,
)
from animstudio.providers.local_comfy import LocalComfyClient
from animstudio.providers.runpod_client import RunpodClient

LOCAL_COMFYUI = "local_comfyui"


def make_client(cfg: ProviderConfig, runpod_key: str | None, app_cfg: AppConfig, transport=None):
    """ComfyUI on this PC (free) when the provider says so, else our RunPod endpoint."""
    if cfg.transport == LOCAL_COMFYUI:
        ollama = app_cfg.llm.ollama_url if app_cfg.llm.provider == "ollama" else None
        return LocalComfyClient(app_cfg.comfyui.url, transport, ollama)
    rp = app_cfg.runpod
    return RunpodClient(runpod_key or "", rp.api_base, rp.poll_interval_s, rp.request_limit_mb, transport)

PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
VIDEO_EXTS = (".mp4", ".webm", ".mov")


def render_workflow(workflow: dict, values: dict) -> dict:
    """Replace "{{name}}" strings by typed values (whole string) or text (inside a string)."""
    missing = set(PLACEHOLDER.findall(json.dumps(workflow, ensure_ascii=False))) - set(values)
    if missing:
        raise GenerationFailed(f"valeurs manquantes pour le workflow : {', '.join(sorted(missing))}")

    def walk(node):
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            whole = PLACEHOLDER.fullmatch(node)
            if whole:
                return values[whole.group(1)]
            return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), node)
        return node
    return walk(workflow)


class Wan22ComfyUI:
    def __init__(self, provider_id: str, category: str, cfg: ProviderConfig, storage: LocalStorage,
                 runpod_key: str, app_cfg: AppConfig, transport=None):
        self.id, self.category, self.cfg, self.storage, self.app_cfg = provider_id, category, cfg, storage, app_cfg
        self.label = cfg.label
        self.client = make_client(cfg, runpod_key, app_cfg, transport)
        if not cfg.workflow:
            raise GenerationFailed(f"{cfg.label} : workflow absent de config.yaml")
        self.workflow = json.loads((app_cfg.root / cfg.workflow).read_text(encoding="utf-8"))

    async def health(self) -> ProviderStatus:
        return ProviderStatus(id=self.id, category=self.category, label=self.label, available=True)

    def capabilities(self) -> VideoCapabilities:
        return specs.video_capabilities(self.cfg)

    def estimate_cost(self, req: VideoRequest) -> float:
        return specs.video_cost(self.cfg, req)

    def estimate_time(self, req: VideoRequest) -> float:
        return specs.video_time(self.cfg, req)

    def _image_b64(self, key: str) -> str:
        src = self.storage.path(key)
        dest = self.storage.path(f"cache/send/wan_{uuid.uuid4().hex[:12]}.jpg")
        compact_image(src, dest, self.app_cfg.runpod.image_max_side)
        try:
            return base64.b64encode(dest.read_bytes()).decode("ascii")
        finally:
            dest.unlink(missing_ok=True)

    def _save_video(self, output, dest_key: str) -> None:
        entries = output.get("images", []) if isinstance(output, dict) else []
        videos = [e for e in entries if str(e.get("filename", "")).lower().endswith(VIDEO_EXTS)]
        if not videos:
            names = ", ".join(str(e.get("filename", "?")) for e in entries) or "aucun"
            raise GenerationFailed(f"{self.label} : pas de vidéo dans la réponse (reçu : {names})")
        e = videos[0]
        if e.get("type") == "base64":
            self.storage.write_bytes(dest_key, base64.b64decode(e["data"]))
        else:
            raise GenerationFailed(f"{self.label} : format de sortie non géré ({e.get('type')})")

    async def generate(self, req: VideoRequest, dest_key: str) -> GenerationResult:
        prm = self.cfg.params
        if req.resolution not in prm.get("sizes", {}):
            raise GenerationFailed(f"{self.label} : résolution non prévue ({req.resolution})")
        width, height = prm["sizes"][req.resolution]
        frames = specs.wan_frames(self.cfg, req.duration_s)
        seed = req.seed if req.seed >= 0 else random.randint(1, 2**31 - 1)
        rate = self.cfg.pricing.get("usd_per_gpu_hour", 0)
        cold_ms = prm.get("estimated_cold_start_s", 340) * 1000
        started, cost, exec_ms, ids, clips = time.monotonic(), 0.0, 0, [], []
        start_image = req.image
        tag = uuid.uuid4().hex[:10]
        for i, length in enumerate(frames):
            name = f"animstudio_{tag}_{i}.jpg"
            workflow = render_workflow(self.workflow, {
                "prompt": req.prompt, "negative": req.negative_prompt or prm.get("negative", ""), "image": name,
                "width": width, "height": height, "length": length, "seed": seed + i,
                "prefix": f"animstudio/{tag}_{i}",
            })
            image_b64 = await asyncio.to_thread(self._image_b64, start_image)
            payload = {"workflow": workflow, "images": [{"name": name, "image": image_b64}]}
            resp = await self.client.run_and_wait(self.cfg.endpoint_id, payload, timeout_s=1800)
            clip_key = f"{dest_key}.clip{i}.mp4"
            self._save_video(resp.get("output"), clip_key)
            clips.append(clip_key)
            ids.append(resp.get("id", ""))
            exec_ms += resp.get("executionTime", 0)
            # delayTime = queue wait (not billed) + cold start (billed): count at most one cold start
            cost += gpu_cost(resp.get("executionTime", 0), min(resp.get("delayTime", 0), cold_ms), rate)
            if i < len(frames) - 1:
                start_image = f"{dest_key}.last{i}.jpg"
                await asyncio.to_thread(media.last_frame, self.storage.path(clip_key), self.storage.path(start_image))
        await asyncio.to_thread(media.join_clips, [self.storage.path(k) for k in clips], self.storage.path(dest_key),
                                req.duration_s)
        for i in range(len(frames)):
            self.storage.delete(f"{dest_key}.clip{i}.mp4")
            self.storage.delete(f"{dest_key}.last{i}.jpg")
        return GenerationResult(
            key=dest_key, cost_usd=round(cost, 6), estimated=True, provider=self.id, model="wan2.2-i2v-14b-fp8",
            request_id=",".join(ids), units=req.duration_s, unit_label="s",
            seconds=round(time.monotonic() - started, 1),
            meta={"clips": len(frames), "frames": frames, "execution_ms": exec_ms, "seed": seed},
        )


class ComfyEndpoint:
    """Our worker-comfyui serverless endpoint: a ComfyUI graph plus base64 input images per job."""

    def __init__(self, provider_id: str, category: str, cfg: ProviderConfig, storage: LocalStorage,
                 runpod_key: str, app_cfg: AppConfig, transport=None):
        self.id, self.category, self.cfg, self.storage, self.app_cfg = provider_id, category, cfg, storage, app_cfg
        self.label = cfg.label
        self.client = make_client(cfg, runpod_key, app_cfg, transport)

    async def health(self) -> ProviderStatus:
        return ProviderStatus(id=self.id, category=self.category, label=self.label, available=True)

    def _image_b64(self, key: str, max_side: int | None = None) -> str:
        src = self.storage.path(key)
        dest = self.storage.path(f"cache/send/comfy_{uuid.uuid4().hex[:12]}.jpg")
        compact_image(src, dest, max_side or self.app_cfg.runpod.image_max_side)
        try:
            return base64.b64encode(dest.read_bytes()).decode("ascii")
        finally:
            dest.unlink(missing_ok=True)

    def _input_b64(self, name: str, key: str) -> str:
        if name.lower().endswith((".wav", ".flac", ".mp3")):     # a soundtrack: sent as it is
            return base64.b64encode(self.storage.path(key).read_bytes()).decode("ascii")
        return self._image_b64(key)

    async def _run(self, workflow: dict, images: list[tuple[str, str]]) -> tuple[dict, float]:
        """images: (name in the graph, storage key). Returns the RunPod response and its cost."""
        encoded = [{"name": n, "image": await asyncio.to_thread(self._input_b64, n, k)} for n, k in images]
        gpu_session.touch()
        try:
            resp = await self.client.run_and_wait(self.cfg.endpoint_id, {"workflow": workflow, "images": encoded},
                                                  timeout_s=1800)
        finally:
            gpu_session.touch()             # the session's auto-off counts from the last generation
        cold_ms = self.cfg.params.get("estimated_cold_start_s", 120) * 1000
        # delayTime = queue wait (not billed) + cold start (billed): count at most one cold start
        cost = gpu_cost(resp.get("executionTime", 0), min(resp.get("delayTime", 0), cold_ms),
                        self.cfg.pricing.get("usd_per_gpu_hour", 0))
        return resp, cost

    def _save(self, output, dest_key: str, exts: tuple[str, ...]) -> None:
        entries = output.get("images", []) if isinstance(output, dict) else []
        found = [e for e in entries if str(e.get("filename", "")).lower().endswith(exts)]
        if not found:
            names = ", ".join(str(e.get("filename", "?")) for e in entries) or "aucun"
            raise GenerationFailed(f"{self.label} : rien d'utilisable dans la réponse (reçu : {names})")
        e = found[0]
        if e.get("type") != "base64":
            raise GenerationFailed(f"{self.label} : format de sortie non géré ({e.get('type')})")
        self.storage.write_bytes(dest_key, base64.b64decode(e["data"]))


class QwenEditComfyUI(ComfyEndpoint):
    """Qwen Image Edit 2511 (4 steps) on our endpoint: scene images from up to 3 references."""

    def estimate_cost(self, n: int = 1, size: tuple[int, int] = (720, 1280)) -> float:
        return specs.image_cost(self.cfg, n, size)

    def _size(self, size: tuple[int, int]) -> tuple[int, int]:
        """The requested aspect at no more than max_mp megapixels, multiples of 16 (Qwen is trained near 1.5 MP)."""
        w, h = size
        scale = min(1.0, (self.cfg.params.get("max_mp", 1.6) * 1_000_000 / (w * h)) ** 0.5)
        return max(256, int(w * scale) // 16 * 16), max(256, int(h * scale) // 16 * 16)

    async def generate(self, prompt: str, dest_key: str, references: list[str] | None = None,
                       size: tuple[int, int] = (720, 1280), seed: int = -1,
                       negative_prompt: str = "", style: str = "") -> GenerationResult:
        if not references:
            raise GenerationFailed(f"{self.label} a besoin d'au moins une image de référence")
        started = time.monotonic()
        tag = uuid.uuid4().hex[:10]
        refs = references[: self.cfg.params.get("max_refs", 3)]
        names = [f"animstudio_{tag}_{i}.jpg" for i in range(len(refs))]
        width, height = self._size(size)
        seed = seed if seed >= 0 else random.randint(1, 2**31 - 1)
        graph = comfy_graphs.qwen_edit(names, prompt, width, height, seed, f"animstudio/{tag}")
        resp, cost = await self._run(graph, list(zip(names, refs)))
        self._save(resp.get("output"), dest_key, (".png", ".jpg", ".jpeg", ".webp"))
        return GenerationResult(key=dest_key, cost_usd=round(cost, 6), estimated=True, provider=self.id,
                                model="qwen-image-edit-2511-lightning4", request_id=resp.get("id", ""), units=1,
                                unit_label="image", seconds=round(time.monotonic() - started, 1),
                                meta={"size": [width, height], "execution_ms": resp.get("executionTime"),
                                      "delay_ms": resp.get("delayTime"), "seed": seed})


def character_loras(loras: list[dict], prompt: str, style: str = "") -> list[tuple[str, float]]:
    """A character's LoRA, only when it is the one character drawn: with several, its features leak onto
    the others (Dec 2026: Léna's moles on La Cliente's face). See build_prompt's "Reference images" sentence.
    An entry with `styles` only applies to those styles (a cartoon LoRA must not draw a realistic scene)."""
    m = re.search(r"Reference images: (.*?)\. Draw each", prompt)
    # Characters without reference images (a crowd) are only described: the LoRA would give them its face too.
    if not m or ";" in m.group(1) or prompt.count(" looks like this (as in the references") > 1:
        return []
    return [(x["file"], x.get("strength", 1.0)) for x in loras if m.group(1).endswith(f" {x['name']}")
            and ("styles" not in x or style in x["styles"])]


class Flux2ComfyUI(QwenEditComfyUI):
    """FLUX on ComfyUI: FLUX.2 [dev] (32B, slow), FLUX.2 [klein] (4B or 9B distilled, fast) or FLUX 3 Image
    [klein] (variant "flux3")."""

    async def generate(self, prompt: str, dest_key: str, references: list[str] | None = None,
                       size: tuple[int, int] = (720, 1280), seed: int = -1,
                       negative_prompt: str = "", style: str = "") -> GenerationResult:
        prm = self.cfg.params
        started = time.monotonic()
        tag = uuid.uuid4().hex[:10]
        refs = (references or [])[: prm.get("max_refs", 4)]
        names = [f"animstudio_{tag}_{i}.jpg" for i in range(len(refs))]
        width, height = self._size(size)
        seed = seed if seed >= 0 else random.randint(1, 2**31 - 1)
        lora = prm.get("lora")
        steps = prm.get("steps_with_lora", 8) if lora else prm.get("steps", 20)
        variant = prm.get("variant", "dev")
        if variant == "flux3":
            graph = comfy_graphs.flux3_edit(names, prompt, width, height, seed, f"animstudio/{tag}", steps=steps,
                                            alpha=prm.get("alpha", 16.0),
                                            unet=prm.get("unet", comfy_graphs.FLUX3_UNET),
                                            clip=prm.get("clip", comfy_graphs.FLUX3_CLIP),
                                            upsampler=prm.get("upsampler"), ref_mp=prm.get("ref_mp", 1.0),
                                            loras=character_loras(prm.get("loras", []), prompt, style))
        else:
            graph = comfy_graphs.flux2_edit(names, prompt, width, height, seed, f"animstudio/{tag}", steps=steps,
                                            guidance=prm.get("guidance", 4.0), lora=lora, variant=variant,
                                            unet=prm.get("unet", comfy_graphs.FLUX2_UNET),
                                            clip=prm.get("clip", comfy_graphs.FLUX2_CLIP))
        resp, cost = await self._run(graph, list(zip(names, refs)))
        self._save(resp.get("output"), dest_key, (".png", ".jpg", ".jpeg", ".webp"))
        return GenerationResult(key=dest_key, cost_usd=round(cost, 6), estimated=True, provider=self.id,
                                model=prm.get("model_name", "flux2-dev-fp8") + ("+turbo" if lora else ""),
                                request_id=resp.get("id", ""),
                                units=1, unit_label="image", seconds=round(time.monotonic() - started, 1),
                                meta={"size": [width, height], "steps": steps, "seed": seed,
                                      "execution_ms": resp.get("executionTime"),
                                      "rewritten_prompt": "\n".join((resp.get("output") or {}).get("texts", []))})


class Qwen21ComfyUI(QwenEditComfyUI):
    """Qwen Image 2.1 on ComfyUI: up to 10 references."""

    async def generate(self, prompt: str, dest_key: str, references: list[str] | None = None,
                       size: tuple[int, int] = (720, 1280), seed: int = -1,
                       negative_prompt: str = "", style: str = "") -> GenerationResult:
        prm = self.cfg.params
        started = time.monotonic()
        tag = uuid.uuid4().hex[:10]
        refs = (references or [])[: prm.get("max_refs", 10)]
        names = [f"animstudio_{tag}_{i}.jpg" for i in range(len(refs))]
        width, height = self._size(size)
        seed = seed if seed >= 0 else random.randint(1, 2**31 - 1)
        steps = prm.get("steps", 40)
        graph = comfy_graphs.qwen21_edit(names, prompt, width, height, seed, f"animstudio/{tag}", steps=steps,
                                         unet=prm.get("unet", comfy_graphs.QWEN21_UNET),
                                         clip=prm.get("clip", comfy_graphs.QWEN21_CLIP), enhancer=prm.get("enhancer"))
        resp, cost = await self._run(graph, list(zip(names, refs)))
        self._save(resp.get("output"), dest_key, (".png", ".jpg", ".jpeg", ".webp"))
        return GenerationResult(key=dest_key, cost_usd=round(cost, 6), estimated=True, provider=self.id,
                                model=prm.get("model_name", "qwen-image-2.1"), request_id=resp.get("id", ""), units=1,
                                unit_label="image", seconds=round(time.monotonic() - started, 1),
                                meta={"size": [width, height], "steps": steps, "seed": seed,
                                      "execution_ms": resp.get("executionTime"),
                                      "rewritten_prompt": "\n".join((resp.get("output") or {}).get("texts", []))})


class LTX25ComfyUI(ComfyEndpoint):
    """LTX-2.5 distilled on our endpoint: image to video with the voice, lips and sounds in one pass."""

    def capabilities(self) -> VideoCapabilities:
        return specs.video_capabilities(self.cfg)

    def estimate_cost(self, req: VideoRequest) -> float:
        return specs.video_cost(self.cfg, req)

    def estimate_time(self, req: VideoRequest) -> float:
        return specs.video_time(self.cfg, req)

    async def generate(self, req: VideoRequest, dest_key: str) -> GenerationResult:
        sizes = self.cfg.params.get("sizes", {"480p": [480, 832], "720p": [704, 1280]})
        if req.resolution not in sizes:
            raise GenerationFailed(f"{self.label} : résolution non prévue ({req.resolution})")
        width, height = sizes[req.resolution]
        started = time.monotonic()
        tag = uuid.uuid4().hex[:10]
        name = f"animstudio_{tag}.jpg"
        seed = req.seed if req.seed >= 0 else random.randint(1, 2**31 - 1)
        graph = comfy_graphs.ltx25_i2v(name, req.prompt, req.duration_s, width, height, seed, f"animstudio/{tag}")
        files = [(name, req.image)]
        if req.audio:                       # before the end image: both rewire the latents
            comfy_graphs.ltx25_imposed_audio(graph, f"animstudio_{tag}.wav")
            files.append((f"animstudio_{tag}.wav", req.audio))
        if req.last_image:
            comfy_graphs.ltx25_end_image(graph, f"animstudio_{tag}_end.jpg")
            files.append((f"animstudio_{tag}_end.jpg", req.last_image))
        for lora, strength in req.loras:    # a character's identity, on their shots alone; a style's
            comfy_graphs.ltx25_lora(graph, lora, strength)
        resp, cost = await self._run(graph, files)
        self._save(resp.get("output"), dest_key, VIDEO_EXTS)
        return GenerationResult(key=dest_key, cost_usd=round(cost, 6), estimated=True, provider=self.id,
                                model="ltx-2.5-22b-distilled", request_id=resp.get("id", ""), units=req.duration_s,
                                unit_label="s", seconds=round(time.monotonic() - started, 1),
                                meta={"frames": comfy_graphs.ltx_frames(req.duration_s), "seed": seed,
                                      "loras": [f for f, _ in req.loras],
                                      "execution_ms": resp.get("executionTime"), "delay_ms": resp.get("delayTime")})


class VoiceToolsVC:
    def __init__(self, provider_id: str, category: str, cfg: ProviderConfig, storage: LocalStorage,
                 runpod_key: str, app_cfg: AppConfig, transport=None):
        self.id, self.category, self.cfg, self.storage = provider_id, category, cfg, storage
        self.label = cfg.label
        self.client = make_client(cfg, runpod_key, app_cfg, transport)

    async def health(self) -> ProviderStatus:
        return ProviderStatus(id=self.id, category=self.category, label=self.label, available=True)

    def estimate_cost(self, duration_s: float) -> float:
        return specs.vc_cost(self.cfg, duration_s)

    def _b64(self, key: str) -> str:
        return base64.b64encode(self.storage.read_bytes(key)).decode("ascii")

    async def convert(self, source_audio: str, reference_audio: str, dest_key: str,
                      separate: bool = True) -> GenerationResult:
        """source_audio: a clip (.mp4) or an audio file; dest_key: the remixed audio (.wav).
        The converted voice alone is saved next to it (<dest>.voice.wav)."""
        started = time.monotonic()
        field = "video_base64" if source_audio.lower().endswith((".mp4", ".mov", ".webm")) else "audio_base64"
        payload = {"action": "convert", field: self._b64(source_audio),
                   "target_voice_base64": self._b64(reference_audio), "separate": separate}
        resp = await self.client.run_and_wait(self.cfg.endpoint_id, payload, timeout_s=900)
        out = resp.get("output") or {}
        if not isinstance(out, dict) or "mix" not in out:
            raise GenerationFailed(f"{self.label} : réponse inattendue ({str(out)[:300]})")
        self.storage.write_bytes(dest_key, base64.b64decode(out["mix"]))
        self.storage.write_bytes(dest_key + ".voice.wav", base64.b64decode(out["voice"]))
        cost = gpu_cost(resp.get("executionTime", 0), resp.get("delayTime", 0),
                        self.cfg.pricing.get("usd_per_gpu_hour", 0))
        return GenerationResult(
            key=dest_key, cost_usd=cost, estimated=True, provider=self.id, model="chatterbox-vc+htdemucs",
            request_id=resp.get("id", ""), units=out.get("seconds", 0), unit_label="s audio",
            seconds=round(time.monotonic() - started, 1),
            meta={"timings": out.get("timings"), "execution_ms": resp.get("executionTime"),
                  "delay_ms": resp.get("delayTime")},
        )


    async def separate(self, source: str, vocals_key: str) -> GenerationResult:
        """The voice alone (Demucs) of a clip or an audio file, saved at vocals_key (.wav)."""
        started = time.monotonic()
        field = "video_base64" if source.lower().endswith((".mp4", ".mov", ".webm")) else "audio_base64"
        resp = await self.client.run_and_wait(self.cfg.endpoint_id, {"action": "separate", field: self._b64(source)},
                                              timeout_s=900)
        out = resp.get("output") or {}
        if not isinstance(out, dict) or "vocals" not in out:
            raise GenerationFailed(f"{self.label} : réponse inattendue ({str(out)[:300]})")
        self.storage.write_bytes(vocals_key, base64.b64decode(out["vocals"]))
        cost = gpu_cost(resp.get("executionTime", 0), resp.get("delayTime", 0),
                        self.cfg.pricing.get("usd_per_gpu_hour", 0))
        return GenerationResult(key=vocals_key, cost_usd=cost, estimated=True, provider=self.id, model="htdemucs",
                                request_id=resp.get("id", ""), units=out.get("seconds", 0), unit_label="s audio",
                                seconds=round(time.monotonic() - started, 1))


def replace_audio(video_key: str, audio_key: str, dest_key: str, storage: LocalStorage) -> str:
    """Put the converted audio back on the clip (video stream copied, not re-encoded)."""
    media.run([media.tool(), "-v", "error", "-y", "-i", str(storage.path(video_key)), "-i",
               str(storage.path(audio_key)), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
               "-shortest", str(storage.path(dest_key))])
    return dest_key
