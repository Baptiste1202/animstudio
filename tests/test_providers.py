import asyncio
from typing import Literal

import pytest
from pydantic import BaseModel

from animstudio.core import media
from animstudio.llm.base import LLMError
from animstudio.llm.mock import MockLLM, fake_instance, register_fixture
from animstudio.providers import local_comfy, mock, specs
from animstudio.providers.base import ProviderUnavailable, VideoRequest
from animstudio.providers.registry import ProviderRegistry
from tests.conftest import needs_ffmpeg


# --- specs: constraints and estimates ---

def test_split_clips_per_provider(cfg):
    wan = cfg.provider("video", "wan22_selfhosted")
    assert specs.split_clips(wan, 5) == [5.062]
    assert len(specs.split_clips(wan, 12)) == 3                 # chained ~5 s clips
    assert specs.wan_frames(wan, 7) == [57, 57]                 # split evenly, 4n+1 frames each
    assert specs.wan_frames(wan, 3) == [49]
    pub = cfg.provider("video", "wan22_public")
    assert specs.split_clips(pub, 6) == [8.0]
    assert specs.split_clips(pub, 20) == [15.0, 5.0]
    sd = cfg.provider("video", "seedance15_pro")
    assert specs.split_clips(sd, 3) == [4.0]                    # 4 s minimum
    assert specs.split_clips(sd, 14) == [7.0, 7.0]              # 12 s maximum per clip


def test_video_costs(cfg):
    req = VideoRequest(prompt="p", image="x.png", duration_s=5, resolution="480p")
    assert specs.video_cost(cfg.provider("video", "seedance15_pro"), req) == pytest.approx(0.12)
    assert specs.video_cost(cfg.provider("video", "wan22_public"), req.__class__(**{**req.__dict__, "resolution": "720p"})) == pytest.approx(0.30)
    wan = cfg.provider("video", "wan22_selfhosted")
    assert specs.video_cost(wan, req) == 0 and specs.cold_start_cost(wan) == 0          # local ComfyUI: free
    rented = wan.model_copy(update={"pricing": {"usd_per_gpu_hour": 1.89}})            # same graph on a RunPod GPU
    assert specs.video_cost(rented, req) == pytest.approx(90 * 1.89 / 3600, abs=1e-4)
    assert specs.cold_start_cost(rented) == pytest.approx(60 * 1.89 / 3600, abs=1e-4)
    assert specs.lipsync_cost(cfg.provider("lipsync", "infinitetalk_public"), 5, "480p") == 0.25
    assert specs.tts_cost(cfg.provider("tts", "minimax"), "x" * 200) == pytest.approx(0.01)


# --- registry ---

def test_registry_mock_all_available(context):
    statuses = asyncio.run(context.providers.statuses())
    assert statuses and all(s.available and s.mock for s in statuses)
    assert "seedance15_pro" not in {s.id for s in statuses}                # paid, hidden
    with pytest.raises(ProviderUnavailable, match="retiré"):
        context.providers.get("video", "seedance15_pro")


def test_registry_real_mode_reports_reasons(cfg, context, monkeypatch):
    monkeypatch.setattr(local_comfy, "unreachable_reason", lambda url: f"ComfyUI ne répond pas sur {url}")
    real_cfg = cfg.model_copy(update={"mock": False})
    reg = ProviderRegistry(real_cfg, context.storage, runpod_key=None)
    statuses = {s.id: s for s in asyncio.run(reg.statuses())}
    assert not statuses["ltx25_selfhosted"].available
    assert "ComfyUI" in statuses["ltx25_selfhosted"].reason                 # local: no RunPod key needed
    assert "ComfyUI" in statuses["qwen_edit_selfhosted"].reason
    assert "nano_banana_pro_edit" not in statuses                          # paid, hidden: everything runs on the tower
    assert "P1" in statuses["chatterbox"].reason
    monkeypatch.setattr(local_comfy, "unreachable_reason", lambda url: None)
    assert reg.unavailable_reason("video", "ltx25_selfhosted") is None


# --- mock LLM ---

class _Variant(BaseModel):
    title: str
    kind: Literal["gag", "surprise"]
    seconds: float


class _Answer(BaseModel):
    variants: list[_Variant]
    note: str | None = None


def test_mock_llm_generic_and_fixture():
    llm = MockLLM()
    ans = llm.structured(output_model=_Answer, system="s", user="u", purpose="test")
    assert ans.variants[0].kind == "gag" and ans.note is None
    register_fixture(_Answer, lambda user: _Answer(variants=[_Variant(title="A", kind="surprise", seconds=3.5)] * 3))
    ans = llm.structured(output_model=_Answer, system="s", user="u", purpose="hook")
    assert len(ans.variants) == 3
    with pytest.raises(LLMError):
        llm.structured(output_model=_Answer, system="s", user="u", purpose="hook",
                       check=lambda a: ["trop long"] if a.variants[0].seconds > 3 else [])
    assert [c["purpose"] for c in llm.calls] == ["test", "hook", "hook"]


def test_fake_instance_project():
    from animstudio.core.schemas import Project
    p = fake_instance(Project)
    assert p.title and p.slug


# --- mock providers (real files, no network) ---

@needs_ffmpeg
def test_mock_pipeline_files(context):
    reg, st = context.providers, context.storage

    async def scenario():
        img = await reg.get("image", "qwen_edit_selfhosted").generate("a fox in a hat", "t/start.png", references=["r.png"])
        voice = await reg.get("tts", "chatterbox").synthesize("Bonjour, je suis le renard.", {"voice_id": "Wise_Woman"},
                                                             "t/voice.wav")
        clip = await reg.get("video", "ltx25_selfhosted").generate(
            VideoRequest(prompt="fox jumps", image=img.key, duration_s=4, generate_audio=True), "t/clip.mp4")
        # lip-sync models are all retired (hidden): their mocks still work when built directly
        lip = context.cfg.providers["lipsync"]
        talk = await mock.MockLipSync("infinitetalk_public", "lipsync", lip["infinitetalk_public"], st, mode="image").lipsync(
            img.key, voice.key, "fox talks", "t/talk.mp4")
        dub = await mock.MockLipSync("infinitetalk_dub", "lipsync", lip["infinitetalk_dub"], st, mode="video").lipsync(
            clip.key, voice.key, "fox talks", "t/dub.mp4")
        sfx = await reg.get("sfx", "mmaudio").generate(clip.key, "leaves rustling", "t/sfx.wav")
        return img, voice, clip, talk, dub, sfx

    img, voice, clip, talk, dub, sfx = asyncio.run(scenario())
    for r in (img, voice, clip, talk, dub, sfx):
        assert st.path(r.key).is_file() and r.cost_usd == 0.0 and r.provider.startswith("mock:")
    assert media.probe_duration(st.path(clip.key)) == pytest.approx(4, abs=0.3)
    assert st.path("t/clip.mp4.native.wav").is_file()            # LTX mock "native audio"
    assert media.probe_duration(st.path(talk.key)) == pytest.approx(voice.meta["duration_s"], abs=0.3)
