"""Builds the providers listed in config.yaml and reports which ones can be used.

In mock mode every provider is a mock (available, free). Otherwise a real provider is
used when it is implemented and configured; the others are reported unavailable with
the reason, so the UI greys them out (e.g. an endpoint not created yet).
"""

from __future__ import annotations

from animstudio.core.config import AppConfig, ProviderConfig
from animstudio.core.storage import LocalStorage
from animstudio.core.costs import CostLog
from animstudio.core.schemas import CostEntry
from animstudio.providers import local, local_comfy, mock, public, selfhosted
from animstudio.providers.base import GenerationResult, ProviderStatus, ProviderUnavailable

MOCKS = {
    "video": mock.MockVideo,
    "image": mock.MockImage,
    "tts": mock.MockTTS,
    "lipsync": mock.MockLipSync,
    "sfx": mock.MockSfx,
    "voice_conversion": mock.MockVoiceConversion,
}

# Real implementations, filled in as they are written (P1). kind -> class
LOCAL_KINDS = {"voice_tools_docker"}     # run on this PC: no endpoint, no RunPod key

REAL: dict[str, type] = {
    "seedream_t2i": public.SeedreamT2I,
    "image_edit": public.ImageEdit,
    "minimax_tts": public.MinimaxTTS,
    "infinitetalk_public": public.InfiniteTalkPublic,
    "seedance": public.Seedance,
    "chatterbox_vc": selfhosted.VoiceToolsVC,
    "voice_tools_docker": local.LocalVoiceTools,
    "wan22_comfyui": selfhosted.Wan22ComfyUI,
    "qwen_edit_comfyui": selfhosted.QwenEditComfyUI,
    "flux2_comfyui": selfhosted.Flux2ComfyUI,
    "qwen21_comfyui": selfhosted.Qwen21ComfyUI,
    "ltx25_comfyui": selfhosted.LTX25ComfyUI,
}


class ProviderRegistry:
    def __init__(self, cfg: AppConfig, storage: LocalStorage, runpod_key: str | None):
        self.cfg = cfg
        self.storage = storage
        self.runpod_key = runpod_key
        self._cache: dict[tuple[str, str], object] = {}

    def configs(self) -> list[tuple[str, str, ProviderConfig]]:
        """The providers offered in the UI (hidden ones are left out)."""
        return [(cat, pid, p) for cat, items in self.cfg.providers.items() for pid, p in items.items()
                if not p.hidden]

    def _build(self, category: str, provider_id: str):
        p = self.cfg.provider(category, provider_id)
        if p.hidden:
            raise ProviderUnavailable(self.unavailable_reason(category, provider_id))
        if self.cfg.mock:
            cls = MOCKS[category]
            if category == "lipsync":
                return cls(provider_id, category, p, self.storage, mode="video" if p.kind == "infinitetalk_hub" else "image")
            return cls(provider_id, category, p, self.storage)
        reason = self.unavailable_reason(category, provider_id)
        if reason:
            raise ProviderUnavailable(reason)
        return REAL[p.kind](provider_id, category, p, self.storage, self.runpod_key, self.cfg)

    def get(self, category: str, provider_id: str):
        key = (category, provider_id)
        if key not in self._cache:
            self._cache[key] = self._build(category, provider_id)
        return self._cache[key]

    def unavailable_reason(self, category: str, provider_id: str) -> str | None:
        p = self.cfg.provider(category, provider_id)
        if p.hidden:
            return "retiré des menus (remplacé par un autre modèle)"
        if p.kind not in REAL:
            return "pas encore branché (prévu en P1)"
        if p.kind in LOCAL_KINDS:
            return local.docker_missing_reason()
        if p.transport == selfhosted.LOCAL_COMFYUI:
            return local_comfy.unreachable_reason(self.cfg.comfyui.url)
        if not p.endpoint_id:
            return "endpoint pas encore créé sur RunPod"
        if not self.runpod_key:
            return "RUNPOD_API_KEY absente du fichier env"
        return None

    @staticmethod
    def record(costs: CostLog, result: GenerationResult, step: str, project_id: str | None = None,
               scene_id: str | None = None, note: str = "") -> CostEntry:
        """Write one generation to the cost log (mock generations are logged at 0 $)."""
        return costs.record(CostEntry(
            project_id=project_id, scene_id=scene_id, step=step, provider=result.provider, model=result.model,
            units=result.units, unit_label=result.unit_label, usd=round(result.cost_usd, 6),
            estimated=result.estimated, request_id=result.request_id, note=note,
        ))

    async def statuses(self) -> list[ProviderStatus]:
        out = []
        for cat, pid, p in self.configs():
            if self.cfg.mock:
                out.append(await self.get(cat, pid).health())
                continue
            reason = self.unavailable_reason(cat, pid)
            if reason:
                out.append(ProviderStatus(id=pid, category=cat, label=p.label, available=False, reason=reason,
                                          deprecated=p.deprecated, replacement=p.replacement))
            else:
                out.append(await self.get(cat, pid).health())
        return out
