"""LTX-2.5 image-to-video with audio, two stages (half resolution, then x2 latent upscale), as in
ComfyUI's official video_ltx2_5_i2v template, without its optional prompt rewriter."""

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from comfy_test import C, ROOT, run  # noqa: E402

SCENES = json.load(open(Path(__file__).parent / "ltx_scenes.json", encoding="utf-8"))
FPS = 24
NEG = "pc game, console game, video game, childish, ugly, low quality, blurry, subtitles, captions, text, watermark"


def upload(key: str) -> str:
    p = ROOT / "storage" / key
    r = C.post("/upload/image", files={"image": (p.name.replace("image", Path(key).parts[-2]), p.read_bytes())},
               data={"overwrite": "true"})
    r.raise_for_status()
    return r.json()["name"]


def ltx_graph(image: str, text: str, seconds: float, width: int, height: int, seed: int) -> dict:
    length = int(round(seconds * FPS)) + 1
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "VAELoader", "inputs": {"vae_name": "ltx-2.5-video-vae-bf16.safetensors"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ltx-2.5-audio-vae-bf16.safetensors"}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": "gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors", "type": "ltxv", "device": "default"}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 0], "text": text}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 0], "text": NEG}},
        "7": {"class_type": "LTXVConditioning", "inputs": {"positive": ["5", 0], "negative": ["6", 0], "frame_rate": FPS}},
        "10": {"class_type": "LoadImage", "inputs": {"image": image}},
        "11": {"class_type": "ResizeImageMaskNode", "inputs": {"input": ["10", 0], "resize_type": "scale longer dimension",
                                                             "resize_type.longer_size": 1536, "scale_method": "lanczos"}},
        "12": {"class_type": "LTXVPreprocess", "inputs": {"image": ["11", 0], "img_compression": 18}},
        # stage 1: half resolution
        "20": {"class_type": "EmptyLTXVLatentVideo", "inputs": {"width": width // 2, "height": height // 2, "length": length, "batch_size": 1}},
        "21": {"class_type": "LTXVImgToVideoInplace", "inputs": {"vae": ["2", 0], "image": ["12", 0], "latent": ["20", 0], "strength": 0.7, "bypass": False}},
        "22": {"class_type": "LTXVEmptyLatentAudio", "inputs": {"audio_vae": ["3", 0], "frames_number": length, "frame_rate": FPS, "batch_size": 1}},
        "23": {"class_type": "LTXVConcatAVLatent", "inputs": {"video_latent": ["21", 0], "audio_latent": ["22", 0]}},
        "24": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "25": {"class_type": "LTXVDualCFGGuider", "inputs": {"model": ["1", 0], "positive": ["7", 0], "negative": ["7", 1]}},
        "26": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler_ancestral"}},
        "27": {"class_type": "ManualSigmas", "inputs": {"sigmas": "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"}},
        "28": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["24", 0], "guider": ["25", 0], "sampler": ["26", 0], "sigmas": ["27", 0], "latent_image": ["23", 0]}},
        "29": {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["28", 0]}},
        # stage 2: x2 latent upscale, 3 steps
        "30": {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"}},
        "31": {"class_type": "LTXVLatentUpsampler", "inputs": {"samples": ["29", 0], "upscale_model": ["30", 0], "vae": ["2", 0]}},
        "32": {"class_type": "LTXVImgToVideoInplace", "inputs": {"vae": ["2", 0], "image": ["12", 0], "latent": ["31", 0], "strength": 1, "bypass": False}},
        "33": {"class_type": "LTXVConcatAVLatent", "inputs": {"video_latent": ["32", 0], "audio_latent": ["29", 1]}},
        "34": {"class_type": "RandomNoise", "inputs": {"noise_seed": 42}},
        "35": {"class_type": "LTXVDualCFGGuider", "inputs": {"model": ["1", 0], "positive": ["7", 0], "negative": ["7", 1]}},
        "36": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler_ancestral"}},
        "37": {"class_type": "ManualSigmas", "inputs": {"sigmas": "0.85, 0.7250, 0.4219, 0.0"}},
        "38": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["34", 0], "guider": ["35", 0], "sampler": ["36", 0], "sigmas": ["37", 0], "latent_image": ["33", 0]}},
        "39": {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["38", 0]}},
        "40": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["39", 0], "vae": ["2", 0], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 16}},
        "41": {"class_type": "LTXVAudioVAEDecode", "inputs": {"samples": ["39", 1], "audio_vae": ["3", 0]}},
        "42": {"class_type": "CreateVideo", "inputs": {"images": ["40", 0], "audio": ["41", 0], "fps": FPS}},
        "43": {"class_type": "SaveVideo", "inputs": {"video": ["42", 0], "filename_prefix": "video/ltx25", "format": "auto", "codec": "auto"}},
    }


def fill_from_object_info(graph: dict) -> dict:
    """Add the default value of every required widget the graph does not set (names differ by version)."""
    info = {}
    for node in graph.values():
        ct = node["class_type"]
        if ct not in info:
            info[ct] = C.get(f"/object_info/{ct}").json()[ct]
        req = info[ct]["input"].get("required", {})
        for name, spec in req.items():
            if name in node["inputs"]:
                continue
            if isinstance(spec, list) and len(spec) > 1 and isinstance(spec[1], dict) and "default" in spec[1]:
                node["inputs"][name] = spec[1]["default"]
    return graph


if __name__ == "__main__":
    res_name = sys.argv[1]                         # 480p | 720p
    w, h = {"480p": (480, 832), "720p": (704, 1280)}[res_name]
    for sid in sys.argv[2:]:
        sc = SCENES[sid]
        name = upload(sc["image"])
        g = fill_from_object_info(ltx_graph(name, sc["prompt"], sc["duration"], w, h, random.randint(1, 2**31)))
        out = run(g, f"ltx25_{sid}_{res_name}", timeout_s=3600)
        print(json.dumps(out, ensure_ascii=False), flush=True)
        with (ROOT / "output" / "test-modeles-ouverts" / "timings.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"model": "ltx-2.5", "resolution": res_name, "seconds": sc["duration"], **out}, ensure_ascii=False) + "\n")
