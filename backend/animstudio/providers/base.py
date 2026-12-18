"""Provider interfaces, one per kind of generation. Implementations are swapped through
config.yaml (and replaced by mocks when `mock: true`).

All paths are storage keys (see core.storage). Every `generate`-like call returns a
GenerationResult carrying the produced file and its cost, so the caller can log it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel

Resolution = Literal["480p", "720p"]


class ProviderUnavailable(RuntimeError):
    """The provider cannot be used right now (endpoint missing, retired, scaled to 0...)."""


class GenerationFailed(RuntimeError):
    """The provider accepted the job but did not deliver (message shown in French)."""


class ProviderStatus(BaseModel):
    id: str
    category: str
    label: str
    available: bool
    reason: str | None = None
    mock: bool = False
    deprecated: bool = False
    replacement: str | None = None


@dataclass
class GenerationResult:
    key: str                       # storage key of the produced file
    cost_usd: float = 0.0
    estimated: bool = False        # True when priced from config, not from the API
    provider: str = ""
    model: str = ""
    request_id: str = ""
    units: float = 0.0
    unit_label: str = ""
    seconds: float = 0.0           # wall-clock duration of the generation
    meta: dict = field(default_factory=dict)


@dataclass
class VideoCapabilities:
    resolutions: list[Resolution]
    min_s: float
    max_s: float
    clip_s: float | None = None        # fixed clip length (Wan): longer scenes are chained clips
    durations: list[int] | None = None  # allowed exact durations (public Wan: 5, 8, 10, 15)
    native_audio: bool = False
    last_image: bool = False
    camera_fixed: bool = False
    negative_prompt: bool = False


@dataclass
class VideoRequest:
    prompt: str
    image: str                         # storage key of the start frame
    duration_s: float
    resolution: Resolution = "480p"
    aspect_ratio: str = "9:16"
    last_image: str | None = None
    negative_prompt: str = ""
    generate_audio: bool = False
    camera_fixed: bool = False
    seed: int = -1
    audio: str | None = None           # storage key of a soundtrack imposed as is (music mode: the song's moment)
    loras: list[tuple[str, float]] = field(default_factory=list)   # (file, strength) on the local video model


class Provider(Protocol):
    id: str
    category: str
    label: str

    async def health(self) -> ProviderStatus: ...


class VideoProvider(Provider, Protocol):
    def capabilities(self) -> VideoCapabilities: ...
    def estimate_cost(self, req: VideoRequest) -> float: ...
    def estimate_time(self, req: VideoRequest) -> float: ...
    async def generate(self, req: VideoRequest, dest_key: str) -> GenerationResult: ...


class ImageProvider(Provider, Protocol):
    def estimate_cost(self, n: int = 1, size: tuple[int, int] = (720, 1280)) -> float: ...
    async def generate(self, prompt: str, dest_key: str, references: list[str] | None = None,
                       size: tuple[int, int] = (720, 1280), seed: int = -1,
                       negative_prompt: str = "", style: str = "") -> GenerationResult: ...


class TTSProvider(Provider, Protocol):
    def estimate_cost(self, text: str) -> float: ...
    async def synthesize(self, text: str, voice: dict, dest_key: str) -> GenerationResult: ...


class LipSyncProvider(Provider, Protocol):
    mode: Literal["image", "video"]   # image -> talking video, or dubbing of an existing video

    def estimate_cost(self, duration_s: float, resolution: Resolution) -> float: ...
    async def lipsync(self, source: str, audio: str, prompt: str, dest_key: str,
                      resolution: Resolution = "480p") -> GenerationResult: ...


class SfxProvider(Provider, Protocol):
    def estimate_cost(self, duration_s: float) -> float: ...
    async def generate(self, video: str, prompt: str, dest_key: str,
                       negative_prompt: str = "speech, voice, talking, music") -> GenerationResult: ...


class VoiceConversionProvider(Provider, Protocol):
    def estimate_cost(self, duration_s: float) -> float: ...
    async def convert(self, source_audio: str, reference_audio: str, dest_key: str) -> GenerationResult: ...
