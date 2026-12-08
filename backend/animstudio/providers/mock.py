"""Mock providers: same interface, same constraints and estimates as the real ones,
but they produce local placeholder files with FFmpeg/Pillow and cost nothing."""

from __future__ import annotations

import asyncio
import hashlib
import textwrap
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from animstudio.core import media
from animstudio.core.config import ProviderConfig
from animstudio.core.storage import LocalStorage
from animstudio.providers import specs
from animstudio.providers.base import (
    GenerationResult,
    ProviderStatus,
    VideoCapabilities,
    VideoRequest,
)

SIZES = {"480p": (480, 832), "720p": (720, 1280)}
MOCK_DELAY_S = 0.2


def _color(text: str) -> tuple[int, int, int]:
    h = hashlib.sha1(text.encode("utf-8")).digest()
    return 60 + h[0] % 160, 60 + h[1] % 160, 60 + h[2] % 160


def placeholder_image(dest: Path, text: str, size: tuple[int, int] = (720, 1280)) -> Path:
    img = Image.new("RGB", size, _color(text))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=max(16, size[0] // 22))
    body = "\n".join(textwrap.wrap(text, width=28)[:14])
    draw.multiline_text((size[0] // 14, size[1] // 10), "SIMULATION\n\n" + body, fill=(255, 255, 255), font=font,
                        spacing=8)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest)
    return dest


class _MockBase:
    def __init__(self, provider_id: str, category: str, cfg: ProviderConfig, storage: LocalStorage):
        self.id = provider_id
        self.category = category
        self.cfg = cfg
        self.label = f"{cfg.label} (simulé)"
        self.storage = storage

    async def health(self) -> ProviderStatus:
        return ProviderStatus(id=self.id, category=self.category, label=self.label, available=True, mock=True,
                              deprecated=self.cfg.deprecated, replacement=self.cfg.replacement)

    def _result(self, key: str, started: float, **kw) -> GenerationResult:
        return GenerationResult(key=key, cost_usd=0.0, provider=f"mock:{self.id}", model=self.cfg.kind,
                                seconds=round(time.monotonic() - started, 2), **kw)


class MockVideo(_MockBase):
    def capabilities(self) -> VideoCapabilities:
        return specs.video_capabilities(self.cfg)

    def estimate_cost(self, req: VideoRequest) -> float:
        return specs.video_cost(self.cfg, req)

    def estimate_time(self, req: VideoRequest) -> float:
        return specs.video_time(self.cfg, req)

    async def generate(self, req: VideoRequest, dest_key: str) -> GenerationResult:
        started = time.monotonic()
        await asyncio.sleep(MOCK_DELAY_S)
        audio = None
        if req.generate_audio and self.capabilities().native_audio:
            audio = media.tone(self.storage.path(dest_key + ".native.wav"), req.duration_s, 330, 0.1)
        await asyncio.to_thread(media.still_to_video, self.storage.path(req.image), self.storage.path(dest_key),
                                req.duration_s, SIZES[req.resolution], 16, audio)
        return self._result(dest_key, started, units=req.duration_s, unit_label="s")


class MockImage(_MockBase):
    def estimate_cost(self, n: int = 1, size: tuple[int, int] = (720, 1280)) -> float:
        return specs.image_cost(self.cfg, n, size)

    async def generate(self, prompt: str, dest_key: str, references: list[str] | None = None,
                       size: tuple[int, int] = (720, 1280), seed: int = -1,
                       negative_prompt: str = "", style: str = "") -> GenerationResult:
        started = time.monotonic()
        await asyncio.sleep(MOCK_DELAY_S)
        refs = f" [{len(references)} réf.]" if references else ""
        await asyncio.to_thread(placeholder_image, self.storage.path(dest_key), prompt + refs, size)
        return self._result(dest_key, started, units=1, unit_label="image")


class MockTTS(_MockBase):
    def estimate_cost(self, text: str) -> float:
        return specs.tts_cost(self.cfg, text)

    async def synthesize(self, text: str, voice: dict, dest_key: str) -> GenerationResult:
        started = time.monotonic()
        seconds = max(1.0, len(text.split()) / 2.5)            # ~2.5 words per second
        freq = 200 + int(hashlib.sha1(str(voice.get("voice_id", "")).encode()).hexdigest(), 16) % 400
        await asyncio.to_thread(media.tone, self.storage.path(dest_key), seconds, freq)
        return self._result(dest_key, started, units=len(text), unit_label="caractères", meta={"duration_s": seconds})


class MockLipSync(_MockBase):
    def __init__(self, *a, mode: str = "image", **kw):
        super().__init__(*a, **kw)
        self.mode = mode

    def estimate_cost(self, duration_s: float, resolution: str) -> float:
        return specs.lipsync_cost(self.cfg, duration_s, resolution)

    async def lipsync(self, source: str, audio: str, prompt: str, dest_key: str,
                      resolution: str = "480p") -> GenerationResult:
        started = time.monotonic()
        audio_path = self.storage.path(audio)
        seconds = await asyncio.to_thread(media.probe_duration, audio_path)
        src = self.storage.path(source)
        if self.mode == "video":
            still = await asyncio.to_thread(media.last_frame, src, self.storage.path(dest_key + ".frame.jpg"))
        else:
            still = src
        await asyncio.to_thread(media.still_to_video, still, self.storage.path(dest_key), seconds,
                                SIZES.get(resolution, SIZES["480p"]), 16, audio_path)
        return self._result(dest_key, started, units=seconds, unit_label="s")


class MockSfx(_MockBase):
    def estimate_cost(self, duration_s: float) -> float:
        return specs.sfx_cost(self.cfg, duration_s)

    async def generate(self, video: str, prompt: str, dest_key: str,
                       negative_prompt: str = "speech, voice, talking, music") -> GenerationResult:
        started = time.monotonic()
        seconds = await asyncio.to_thread(media.probe_duration, self.storage.path(video))
        await asyncio.to_thread(media.noise, self.storage.path(dest_key), seconds)
        return self._result(dest_key, started, units=seconds, unit_label="s")


class MockVoiceConversion(_MockBase):
    def estimate_cost(self, duration_s: float) -> float:
        return specs.vc_cost(self.cfg, duration_s)

    async def convert(self, source_audio: str, reference_audio: str, dest_key: str,
                      separate: bool = True) -> GenerationResult:
        started = time.monotonic()
        await asyncio.to_thread(media.extract_audio, self.storage.path(source_audio), self.storage.path(dest_key))
        return self._result(dest_key, started)

    async def separate(self, source: str, vocals_key: str) -> GenerationResult:
        started = time.monotonic()
        await asyncio.to_thread(media.extract_audio, self.storage.path(source), self.storage.path(vocals_key))
        return self._result(vocals_key, started)
