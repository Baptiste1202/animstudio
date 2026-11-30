"""Real public-endpoint providers against a fake RunPod API (httpx.MockTransport): checks the
payloads we send, the download of the output, and how the cost is read."""

import asyncio
import json

import httpx
import pytest
from PIL import Image

from animstudio.providers import public
from animstudio.providers.base import GenerationFailed, VideoRequest
from animstudio.providers.runpod_client import output_url
from tests.conftest import needs_ffmpeg


class FakeRunpod:
    def __init__(self, output: dict, status: str = "COMPLETED"):
        self.output = output
        self.final = status
        self.bodies: list[dict] = []
        self.polls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/run"):
            self.bodies.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "job-1", "status": "IN_QUEUE"})
        if "/status/" in url:
            self.polls += 1
            if self.polls == 1:
                return httpx.Response(200, json={"id": "job-1", "status": "IN_PROGRESS"})
            return httpx.Response(200, json={"id": "job-1", "status": self.final, "output": self.output,
                                             "executionTime": 4200, "delayTime": 30})
        if url.startswith("https://files.example/"):
            return httpx.Response(200, content=b"FILE:" + url.encode())
        return httpx.Response(404)


def _provider(cls, context, category, pid, fake):
    cfg = context.cfg.model_copy(update={"runpod": context.cfg.runpod.model_copy(update={"poll_interval_s": 0.01})})
    return cls(pid, category, cfg.provider(category, pid), context.storage, "key", cfg,
               transport=httpx.MockTransport(fake))


def _png(context, key="in/start.png"):
    path = context.storage.path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1080, 1920), (120, 60, 30)).save(path)
    return key


@needs_ffmpeg
def test_seedance_payload_and_cost(context):
    fake = FakeRunpod({"result": "https://files.example/v/output.mp4", "cost": 0.12})
    p = _provider(public.Seedance, context, "video", "seedance15_pro", fake)
    req = VideoRequest(prompt='Elle dit : "Bonjour"', image=_png(context), duration_s=5.4, resolution="480p",
                       generate_audio=True, camera_fixed=True)
    res = asyncio.run(p.generate(req, "out/clip.mp4"))
    body = fake.bodies[0]["input"]
    assert body["aspect_ratio"] == "9:16" and body["duration"] == 5 and body["resolution"] == "480p"
    assert body["generate_audio"] is True and body["camera_fixed"] is True
    assert body["image"].startswith("data:image/jpeg;base64,")
    assert res.cost_usd == 0.12 and not res.estimated and res.key == "out/clip.mp4"
    assert context.storage.read_bytes(res.key).startswith(b"FILE:")


@needs_ffmpeg
def test_seedream_edit_sends_references(context):
    fake = FakeRunpod({"result": "https://files.example/i/output.png", "cost": 0.027})
    p = _provider(public.SeedreamEdit, context, "image", "seedream_edit", fake)
    res = asyncio.run(p.generate("same woman, at the bakery", "out/scene.png", references=[_png(context)],
                                 size=(1080, 1920)))
    body = fake.bodies[0]["input"]
    assert body["size"] == "1080*1920" and len(body["images"]) == 1
    assert res.cost_usd == 0.027


def test_minimax_keeps_delivered_extension_and_estimates_cost(context):
    fake = FakeRunpod({"result": "https://files.example/a/speech.mp3"})       # no cost returned
    p = _provider(public.MinimaxTTS, context, "tts", "minimax", fake)
    text = "Tant que j'aurai du levain, personne n'aura faim !"
    res = asyncio.run(p.synthesize(text, {"voice_id": "Wise_Woman", "emotion": "happy"}, "out/voice.wav"))
    assert fake.bodies[0]["input"]["voice_id"] == "Wise_Woman" and fake.bodies[0]["input"]["prompt"] == text
    assert res.key == "out/voice.mp3" and res.estimated and res.cost_usd == pytest.approx(len(text) / 1000 * 0.05)


def test_failed_job_raises_french_message(context):
    fake = FakeRunpod({"error": "Invalid image URL"}, status="FAILED")
    p = _provider(public.MinimaxTTS, context, "tts", "minimax", fake)
    with pytest.raises(GenerationFailed, match="FAILED"):
        asyncio.run(p.synthesize("Bonjour", {}, "out/v.wav"))


def test_raw_base64_transport(context):
    cfg = context.cfg
    pcfg = cfg.provider("tts", "minimax").model_copy(update={"transport": "base64"})
    p = public.MinimaxTTS("minimax", "tts", pcfg, context.storage, "key", cfg)
    key = context.storage.write_bytes("in/a.wav", b"RIFF")
    assert p.ref(key) == "UklGRg=="


def test_output_url_variants():
    assert output_url({"result": "https://x/a.mp4"}) == "https://x/a.mp4"
    assert output_url({"video_url": "https://x/b.mp4", "cost": 1}) == "https://x/b.mp4"
    assert output_url([{"audio_url": "https://x/c.wav"}]) == "https://x/c.wav"
    assert output_url({"cost": 1}) is None


def test_voice_tools_convert_saves_mix_and_voice(context):
    from animstudio.providers.selfhosted import VoiceToolsVC

    out = {"mix": "TUlY", "voice": "Vk9J", "seconds": 5.1, "timings": {"total_s": 9}}

    class Fake(FakeRunpod):
        def __call__(self, request):
            resp = super().__call__(request)
            if "/status/" in str(request.url) and self.polls > 1:
                return httpx.Response(200, json={"id": "job-1", "status": "COMPLETED", "output": out,
                                                 "executionTime": 12_000, "delayTime": 60_000})
            return resp

    fake = Fake(out)
    cfg = context.cfg.model_copy(update={"runpod": context.cfg.runpod.model_copy(update={"poll_interval_s": 0.01})})
    pcfg = cfg.provider("voice_conversion", "chatterbox_vc").model_copy(update={"endpoint_id": "abc123"})
    p = VoiceToolsVC("chatterbox_vc", "voice_conversion", pcfg, context.storage, "key", cfg,
                     transport=httpx.MockTransport(fake))
    clip = context.storage.write_bytes("in/clip.mp4", b"MP4")
    ref = context.storage.write_bytes("in/lena.mp3", b"MP3")
    res = asyncio.run(p.convert(clip, ref, "out/mix.wav"))
    body = fake.bodies[0]["input"]
    assert body["action"] == "convert" and "video_base64" in body and body["target_voice_base64"] == "TVAz"
    assert context.storage.read_bytes("out/mix.wav") == b"MIX"
    assert context.storage.read_bytes("out/mix.wav.voice.wav") == b"VOI"
    assert res.cost_usd == pytest.approx(72 / 3600 * 0.75, abs=1e-4) and res.estimated


@needs_ffmpeg
@pytest.mark.parametrize("pid,expected,cost", [
    ("nano_banana_pro_edit", {"resolution": "4k", "aspect_ratio": "16:9", "enable_safety_checker": True}, 0.24),
    ("nano_banana_2_edit", {"resolution": "4k", "aspect_ratio": "16:9"}, 0.175),
    ("qwen_image_edit_2511", {"size": "1536*1080"}, 0.02),
    ("seedream_edit", {"size": "3840*2160", "enable_safety_checker": True}, None),
])
def test_image_edit_models_size_fields(context, pid, expected, cost):
    fake = FakeRunpod({"result": "https://files.example/i/out.png"})
    p = _provider(public.ImageEdit, context, "image", pid, fake)
    asyncio.run(p.generate("redraw", "out/x.png", references=[_png(context)], size=(3840, 2160)))
    body = fake.bodies[0]["input"]
    for k, v in expected.items():
        assert body[k] == v, (pid, k, body.get(k))
    if cost is not None:
        assert p.estimate_cost(1, (3840, 2160)) == cost


@needs_ffmpeg
def test_wan_selfhosted_chains_clips(context):
    import base64

    from animstudio.core import media
    from animstudio.providers.selfhosted import Wan22ComfyUI

    clip = context.storage.path("in/clip.mp4")
    media.still_to_video(context.storage.path(_png(context)), clip, 57 / 16, (480, 832), 16)
    out = {"images": [{"filename": "animstudio_00001.png", "type": "base64", "data": "AAAA"},
                      {"filename": "animstudio_00001.mp4", "type": "base64",
                       "data": base64.b64encode(clip.read_bytes()).decode()}]}
    fake = FakeRunpod(out)
    p = _provider(Wan22ComfyUI, context, "video", "wan22_selfhosted", fake)
    res = asyncio.run(p.generate(VideoRequest(prompt="she waves", image=_png(context), duration_s=7,
                                              resolution="480p", seed=7), "out/scene.mp4"))
    assert len(fake.bodies) == 2                                       # 7 s = two chained clips
    first, second = (b["input"] for b in fake.bodies)
    assert first["workflow"]["12"]["inputs"]["length"] == 57 and first["workflow"]["12"]["inputs"]["width"] == 480
    assert first["workflow"]["9"]["inputs"]["text"] == "she waves" and second["workflow"]["13"]["inputs"]["noise_seed"] == 8
    assert first["images"][0]["image"] != second["images"][0]["image"]   # 2nd clip starts on the last frame
    assert media.probe_duration(context.storage.path(res.key)) == pytest.approx(7, abs=0.1)
    assert res.cost_usd == pytest.approx(2 * 4.23 / 3600 * 1.89, abs=1e-4) and res.meta["clips"] == 2
    assert not context.storage.path("out/scene.mp4.clip0.mp4").exists()


def test_qwen_edit_on_our_endpoint(context):
    import base64

    from animstudio.providers.selfhosted import QwenEditComfyUI

    out = {"images": [{"filename": "animstudio_00001_.png", "type": "base64", "data": base64.b64encode(b"PNGDATA").decode()}]}
    fake = FakeRunpod(out)
    p = _provider(QwenEditComfyUI, context, "image", "qwen_edit_selfhosted", fake)
    refs = [_png(context, f"in/ref{i}.png") for i in range(4)]
    res = asyncio.run(p.generate("Léna in her bakery", "out/scene.png", references=refs, size=(1080, 1920), seed=3))
    body = fake.bodies[0]["input"]
    assert len(body["images"]) == 3                                   # Qwen takes 3 references at most
    g = body["workflow"]
    assert g["10"]["inputs"]["prompt"] == "Léna in her bakery" and g["10"]["inputs"]["image3"] == ["402", 0]
    w, h = g["20"]["inputs"]["width"], g["20"]["inputs"]["height"]
    assert w % 16 == 0 and h % 16 == 0 and w * h <= 1.6e6 and abs(h / w - 16 / 9) < 0.02
    assert context.storage.read_bytes(res.key) == b"PNGDATA"
    assert res.cost_usd == pytest.approx(4.23 / 3600 * 1.89, abs=1e-4)


def test_ltx25_on_our_endpoint(context):
    import base64

    from animstudio.providers.selfhosted import LTX25ComfyUI

    out = {"images": [{"filename": "animstudio_00001.mp4", "type": "base64", "data": base64.b64encode(b"MP4").decode()}]}
    fake = FakeRunpod(out)
    p = _provider(LTX25ComfyUI, context, "video", "ltx25_selfhosted", fake)
    res = asyncio.run(p.generate(VideoRequest(prompt="Léna speaks", image=_png(context), duration_s=6.5,
                                              resolution="480p", seed=5, generate_audio=True), "out/clip.mp4"))
    g = fake.bodies[0]["input"]["workflow"]
    assert g["20"]["inputs"]["length"] == 161 and (161 - 1) % 8 == 0     # 8n+1 frames at 24 fps
    assert g["20"]["inputs"]["width"] == 240 and g["5"]["inputs"]["text"] == "Léna speaks"
    assert g["25"]["inputs"]["video_cfg"] == 3.0 and g["43"]["class_type"] == "SaveVideo"
    assert context.storage.read_bytes(res.key) == b"MP4" and res.model == "ltx-2.5-22b-distilled"
