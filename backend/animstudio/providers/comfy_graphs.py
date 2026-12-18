"""ComfyUI graphs (API format) of the open models validated on 17 Nov 2026 on an RTX 4090, run by the
"animstudio-comfyui" serverless endpoint (worker-comfyui 5.10, ComfyUI 0.34; weights on the network
volume, see workers/open_models/setup_pod.sh).

- Qwen Image Edit 2511, 4-step Lightning version: ~25 s per 1.5 Mpx image, up to 3 references.
- LTX-2.5 distilled, image to video with voice and sounds, two stages (half size, then x2 latent
  upscale), as ComfyUI's video_ltx2_5_i2v template: ~8 s of GPU per second of 480p video.
"""

from __future__ import annotations

import math
from pathlib import Path

QWEN_UNET = "qwen_image_edit_2511_fp8_e4m3fn_scaled_lightning_comfyui_4steps_v1.0.safetensors"
QWEN_CLIP = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
QWEN_VAE = "qwen_image_vae.safetensors"
LTX_UNET = "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors"
LTX_UNET_DEV = "ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors"
LTX_CLIP = "gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"
LTX_VAE = "ltx-2.5-video-vae-bf16.safetensors"
LTX_AUDIO_VAE = "ltx-2.5-audio-vae-bf16.safetensors"
LTX_UPSCALER = "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
FLUX2_UNET = "flux2_dev_fp8mixed.safetensors"
FLUX2_CLIP = "mistral_3_small_flux2_fp8.safetensors"
FLUX2_VAE = "flux2-vae.safetensors"
FLUX3_UNET = "flux3-image-klein-int8-convrot.safetensors"
FLUX3_CLIP = "qwen3vl_4b_int8_convrot.safetensors"
QWEN21_UNET = "qwen_image_2.1_bf16.safetensors"
QWEN21_CLIP = "qwen3vl_8b_bf16.safetensors"
QWEN21_VAE = "qwen_image_2.1_vae_bf16.safetensors"
PROMPTS = Path(__file__).parent / "prompts"      # official instructions of the prompt upsamplers
LTX_FPS = 24
# Cars and a modern street: LTX puts them behind the bakery windows (more with Léna's video LoRA, trained on
# clips filmed in today's Paris, 11 Dec 2026). Used by the full recipe only (the distilled one has no guidance).
LTX_NEGATIVE = ("pc game, console game, video game, childish, ugly, low quality, blurry, subtitles, captions, text, watermark, "
                "cars, modern vehicles, modern street, asphalt, street signs, modern clothes")


def qwen_edit(images: list[str], prompt: str, width: int, height: int, seed: int, prefix: str) -> dict:
    """images: names of the uploaded references (at most 3), in the order the prompt cites them."""
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": QWEN_UNET, "weight_dtype": "default"}},
        "2": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.1}},
        "3": {"class_type": "CFGNorm", "inputs": {"model": ["2", 0], "strength": 1}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": QWEN_CLIP, "type": "qwen_image", "device": "default"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": QWEN_VAE}},
        "20": {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "30": {"class_type": "KSampler", "inputs": {"model": ["3", 0], "positive": ["12", 0], "negative": ["13", 0],
                                                   "latent_image": ["20", 0], "seed": seed, "steps": 4, "cfg": 1,
                                                   "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
        "31": {"class_type": "VAEDecode", "inputs": {"samples": ["30", 0], "vae": ["5", 0]}},
        "32": {"class_type": "SaveImage", "inputs": {"images": ["31", 0], "filename_prefix": prefix}},
    }
    pos = {"clip": ["4", 0], "vae": ["5", 0], "prompt": prompt}
    neg = {"clip": ["4", 0], "vae": ["5", 0], "prompt": ""}
    for i, name in enumerate(images[:3]):
        g[f"40{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        pos[f"image{i + 1}"] = neg[f"image{i + 1}"] = [f"40{i}", 0]
    g["10"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": pos}
    g["11"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": neg}
    for out, src in (("12", "10"), ("13", "11")):
        g[out] = {"class_type": "FluxKontextMultiReferenceLatentMethod",
                  "inputs": {"conditioning": [src, 0], "reference_latents_method": "index_timestep_zero"}}
    return g


def flux2_edit(images: list[str], prompt: str, width: int, height: int, seed: int, prefix: str,
               steps: int = 20, guidance: float = 4.0, lora: str | None = None, variant: str = "dev",
               unet: str = FLUX2_UNET, clip: str = FLUX2_CLIP) -> dict:
    """FLUX.2 with reference images. Each reference is encoded at ~1 Mpx and chained as a ReferenceLatent.
    variant "dev": FLUX.2 [dev] (graph tested on 17 Nov 2026), FluxGuidance + BasicGuider; lora: e.g. the
    Turbo LoRA (fewer steps). variant "klein": FLUX.2 [klein] distilled (ComfyUI template
    image_flux2_klein_image_edit_4b_distilled): CFGGuider at cfg 1, zeroed negative, ~4 steps."""
    model = ["1", 0]
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": unet, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": clip, "type": "flux2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": FLUX2_VAE}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
    }
    if variant == "dev":
        g["5"] = {"class_type": "FluxGuidance", "inputs": {"conditioning": ["4", 0], "guidance": guidance}}
        cond = ["5", 0]
    else:
        g["5"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}}
        cond, neg = ["4", 0], ["5", 0]
    if lora:
        g["6"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": model, "lora_name": lora, "strength_model": 1.0}}
        model = ["6", 0]
    for i, name in enumerate(images):
        g[f"40{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        g[f"41{i}"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": [f"40{i}", 0], "upscale_method": "area",
                                                                            "megapixels": 1, "resolution_steps": 1}}
        g[f"42{i}"] = {"class_type": "VAEEncode", "inputs": {"pixels": [f"41{i}", 0], "vae": ["3", 0]}}
        g[f"43{i}"] = {"class_type": "ReferenceLatent", "inputs": {"conditioning": cond, "latent": [f"42{i}", 0]}}
        cond = [f"43{i}", 0]
        if variant != "dev":
            g[f"44{i}"] = {"class_type": "ReferenceLatent", "inputs": {"conditioning": neg, "latent": [f"42{i}", 0]}}
            neg = [f"44{i}", 0]
    g["20"] = ({"class_type": "BasicGuider", "inputs": {"model": model, "conditioning": cond}} if variant == "dev" else
               {"class_type": "CFGGuider", "inputs": {"model": model, "positive": cond, "negative": neg, "cfg": guidance}})
    g.update({
        "21": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "22": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "23": {"class_type": "Flux2Scheduler", "inputs": {"steps": steps, "width": width, "height": height}},
        "24": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "25": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["21", 0], "guider": ["20", 0], "sampler": ["22", 0],
                                                                 "sigmas": ["23", 0], "latent_image": ["24", 0]}},
        "26": {"class_type": "VAEDecode", "inputs": {"samples": ["25", 0], "vae": ["3", 0]}},
        "27": {"class_type": "SaveImage", "inputs": {"images": ["26", 0], "filename_prefix": prefix}},
    })
    return g


def flux3_edit(images: list[str], prompt: str, width: int, height: int, seed: int, prefix: str,
               steps: int = 16, alpha: float = 16.0, unet: str = FLUX3_UNET, clip: str = FLUX3_CLIP,
               upsampler: str | None = None, loras: list[tuple[str, float]] = (), ref_mp: float = 1.0) -> dict:
    """FLUX 3 Image [klein] distilled with reference images, as the official workflow
    flux3_klein_int8_mi2i: ReferenceMultiLatent (each reference resized to ~1 Mpx), ModelSamplingFlux
    with both shifts at log(alpha), KSampler at cfg 1, 16 steps. upsampler: text model that looks at the
    references and rewrites the prompt as the full caption the model is trained on (its answer is returned
    as a text output, node 93). loras: (file, strength), chained on the model."""
    shift = math.log(alpha)
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": unet, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": clip, "type": "flux3", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": FLUX2_VAE}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": ""}},
        "6": {"class_type": "ModelSamplingFlux", "inputs": {"model": ["1", 0], "max_shift": shift, "base_shift": shift,
                                                            "width": 1024, "height": 1024}},
        "24": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "25": {"class_type": "KSampler", "inputs": {"model": ["6", 0], "positive": ["7", 0], "negative": ["7", 1],
                                                   "latent_image": ["24", 0], "seed": seed, "steps": steps, "cfg": 1.0,
                                                   "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
        "26": {"class_type": "VAEDecode", "inputs": {"samples": ["25", 0], "vae": ["3", 0]}},
        "27": {"class_type": "SaveImage", "inputs": {"images": ["26", 0], "filename_prefix": prefix}},
    }
    refs = {"positive": ["4", 0], "negative": ["5", 0], "vae": ["3", 0],
            "resolution": "resize", "resolution.megapixels": ref_mp}
    for i, name in enumerate(images):
        g[f"40{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        refs[f"images.image{i}"] = [f"40{i}", 0]
    g["7"] = {"class_type": "ReferenceMultiLatent", "inputs": refs}
    for i, (name, strength) in enumerate(loras):
        g[f"8{i}"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": g["6"]["inputs"]["model"], "lora_name": name,
                                                                     "strength_model": strength}}
        g["6"]["inputs"]["model"] = [f"8{i}", 0]
    if upsampler:
        g["4"]["inputs"]["text"] = ["93", 0]
        g.update(_upsample(upsampler, "flux3", (PROMPTS / "flux3_upsampler.txt").read_text(encoding="utf-8").strip(),
                           "Reference images follow in order (the first image, the second image, ...).\n"
                           f"User request: {prompt}\nOutput the caption.", len(images), top_k=1, max_length=3584))
    return g


def _upsample(model: str, clip_type: str, system: str, request: str, n_images: int, top_k: int,
              max_length: int) -> dict:
    """Nodes 91-93: a text model sees the references (LoadImage nodes 400, 401...) and rewrites the prompt."""
    ask = {"clip": ["91", 0], "prompt": request, "system_prompt": system, "max_length": max_length,
           "sampling_mode": "on", "sampling_mode.temperature": 1.0, "sampling_mode.top_k": top_k,
           "sampling_mode.top_p": 0.95, "sampling_mode.min_p": 0.0, "sampling_mode.repetition_penalty": 1.0,
           "sampling_mode.presence_penalty": 0.0, "sampling_mode.seed": 0, "thinking": False,
           "use_default_template": True, "mtp": "off"}
    for i in range(n_images):
        ask[f"images.image{i + 1}"] = [f"40{i}", 0]
    return {"91": {"class_type": "CLIPLoader", "inputs": {"clip_name": model, "type": clip_type, "device": "default"}},
            "92": {"class_type": "TextGenerateV2", "inputs": ask},
            "93": {"class_type": "PreviewAny", "inputs": {"source": ["92", 0]}}}


def qwen21_edit(images: list[str], prompt: str, width: int, height: int, seed: int, prefix: str,
                steps: int = 40, unet: str = QWEN21_UNET, clip: str = QWEN21_CLIP, enhancer: str | None = None) -> dict:
    """Qwen Image 2.1 with reference images (up to 10), as ComfyUI's image_qwen_image_2_1_image_edit
    template (cfg 1, euler/simple); 40 steps, the model card's setting. enhancer: its official prompt
    rewriting model (its answer is returned as a text output, node 93)."""
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": unet, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": clip, "type": "qwen_image", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": QWEN21_VAE}},
        "6": {"class_type": "QwenImage21Cache", "inputs": {"model": ["1", 0], "device": "auto", "dtype": "default"}},
        "24": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "25": {"class_type": "KSampler", "inputs": {"model": ["6", 0], "positive": ["7", 0], "negative": ["7", 1],
                                                   "latent_image": ["24", 0], "seed": seed, "steps": steps, "cfg": 1.0,
                                                   "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
        "26": {"class_type": "VAEDecode", "inputs": {"samples": ["25", 0], "vae": ["3", 0]}},
        "27": {"class_type": "SaveImage", "inputs": {"images": ["26", 0], "filename_prefix": prefix}},
    }
    enc = {"clip": ["2", 0], "vae": ["3", 0], "prompt": prompt, "negative_prompt": "", "resolution": 1024}
    for i, name in enumerate(images):
        g[f"40{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        enc[f"images.image_{i + 1}"] = [f"40{i}", 0]
    g["7"] = {"class_type": "TextEncodeQwenImage21", "inputs": enc}
    if enhancer:
        enc["prompt"] = ["93", 0]
        g.update(_upsample(enhancer, "qwen_image", (PROMPTS / "qwen21_enhancer.txt").read_text(encoding="utf-8").strip(),
                           prompt, len(images), top_k=20, max_length=4096))
    return g


def ltx_frames(seconds: float) -> int:
    """LTX takes 8n+1 frames."""
    return 8 * max(1, round(seconds * LTX_FPS / 8)) + 1


def ltx25_full(g: dict) -> dict:
    """Turn an ltx25_i2v graph into the official full recipe: the dev model with guidance in stage 1
    (30 steps), the distilled model in stage 2. Slower, steadier motion and cleaner faces."""
    g["60"] = {"class_type": "UNETLoader", "inputs": {"unet_name": LTX_UNET_DEV, "weight_dtype": "default"}}
    g["61"] = {"class_type": "LTXVSpatioTemporalGuidance", "inputs": {"model": ["60", 0], "scale": 1.0, "blocks": "28",
                                                                     "start_percent": 0.0, "end_percent": 1.0}}
    g["62"] = {"class_type": "LTXVModalityGuidance", "inputs": {"model": ["61", 0], "modality_scale": 3.0,
                                                               "start_percent": 0.0, "end_percent": 1.0}}
    g["25"]["inputs"].update(model=["62", 0], video_cfg=3.0, audio_cfg=7.0)
    g["26"]["inputs"]["sampler_name"] = "euler"
    g["27"] = {"class_type": "LTXVScheduler", "inputs": {"steps": 30, "max_shift": 2.05, "base_shift": 0.95, "stretch": True,
                                                         "terminal": 0.1, "latent": ["21", 0]}}
    return g


def ltx25_i2v(image: str, prompt: str, seconds: float, width: int, height: int, seed: int, prefix: str) -> dict:
    length = ltx_frames(seconds)
    guider = {"model": ["1", 0], "positive": ["7", 0], "negative": ["7", 1], "video_cfg": 1.0, "audio_cfg": 1.0}   # distilled: no guidance
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": LTX_UNET, "weight_dtype": "default"}},
        "2": {"class_type": "VAELoader", "inputs": {"vae_name": LTX_VAE}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": LTX_AUDIO_VAE}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": LTX_CLIP, "type": "ltxv", "device": "default"}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 0], "text": prompt}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 0], "text": LTX_NEGATIVE}},
        "7": {"class_type": "LTXVConditioning", "inputs": {"positive": ["5", 0], "negative": ["6", 0], "frame_rate": LTX_FPS}},
        "10": {"class_type": "LoadImage", "inputs": {"image": image}},
        "11": {"class_type": "ResizeImageMaskNode", "inputs": {"input": ["10", 0], "resize_type": "scale longer dimension",
                                                             "resize_type.longer_size": 1536, "scale_method": "lanczos"}},
        "12": {"class_type": "LTXVPreprocess", "inputs": {"image": ["11", 0], "img_compression": 18}},
        # stage 1: half size, 8 steps
        "20": {"class_type": "EmptyLTXVLatentVideo", "inputs": {"width": width // 2, "height": height // 2, "length": length, "batch_size": 1}},
        "21": {"class_type": "LTXVImgToVideoInplace", "inputs": {"vae": ["2", 0], "image": ["12", 0], "latent": ["20", 0], "strength": 1, "bypass": False}},
        "22": {"class_type": "LTXVEmptyLatentAudio", "inputs": {"audio_vae": ["3", 0], "frames_number": length, "frame_rate": LTX_FPS, "batch_size": 1}},
        "23": {"class_type": "LTXVConcatAVLatent", "inputs": {"video_latent": ["21", 0], "audio_latent": ["22", 0]}},
        "24": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "25": {"class_type": "LTXVDualCFGGuider", "inputs": dict(guider)},
        "26": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler_ancestral"}},
        "27": {"class_type": "ManualSigmas", "inputs": {"sigmas": "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"}},
        "28": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["24", 0], "guider": ["25", 0], "sampler": ["26", 0], "sigmas": ["27", 0], "latent_image": ["23", 0]}},
        "29": {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["28", 0]}},
        # stage 2: x2 latent upscale, 3 steps
        "30": {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": LTX_UPSCALER}},
        "31": {"class_type": "LTXVLatentUpsampler", "inputs": {"samples": ["29", 0], "upscale_model": ["30", 0], "vae": ["2", 0]}},
        "32": {"class_type": "LTXVImgToVideoInplace", "inputs": {"vae": ["2", 0], "image": ["12", 0], "latent": ["31", 0], "strength": 1, "bypass": False}},
        "33": {"class_type": "LTXVConcatAVLatent", "inputs": {"video_latent": ["32", 0], "audio_latent": ["29", 1]}},
        "34": {"class_type": "RandomNoise", "inputs": {"noise_seed": 42}},
        "35": {"class_type": "LTXVDualCFGGuider", "inputs": dict(guider)},
        "36": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler_ancestral"}},
        "37": {"class_type": "ManualSigmas", "inputs": {"sigmas": "0.85, 0.7250, 0.4219, 0.0"}},
        "38": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["34", 0], "guider": ["35", 0], "sampler": ["36", 0], "sigmas": ["37", 0], "latent_image": ["33", 0]}},
        "39": {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["38", 0]}},
        "40": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["39", 0], "vae": ["2", 0], "tile_size": 512, "overlap": 64,
                                                         "temporal_size": 64, "temporal_overlap": 16}},
        "41": {"class_type": "LTXVAudioVAEDecode", "inputs": {"samples": ["39", 1], "audio_vae": ["3", 0]}},
        "42": {"class_type": "CreateVideo", "inputs": {"images": ["40", 0], "audio": ["41", 0], "fps": LTX_FPS}},
        "43": {"class_type": "SaveVideo", "inputs": {"video": ["42", 0], "filename_prefix": prefix, "format": "auto",
                                                    "format.codec": "auto", "codec": "auto"}},
    }



def ltx25_lora(g: dict, lora: str, strength: float = 1.0) -> dict:
    """A video LoRA (a style, or a character's identity, trained with ai-toolkit) on every transformer of an
    ltx25_i2v graph: the distilled one, and the dev one of ltx25_full (call this after it). Called again, the
    LoRAs stack. A character's LoRA only for shots of that character alone: on a shared shot its face leaks
    onto the others."""
    n = next(i for i in range(5) if f"7{i}" not in g)           # LoRA loaders already there: 70-74 (and 75-79)
    prev = [f"7{n - 1}", 0] if n else ["1", 0]
    g[f"7{n}"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": prev, "lora_name": lora,
                                                                  "strength_model": strength}}
    for guider in ("25", "35"):
        if g[guider]["inputs"]["model"] == prev:
            g[guider]["inputs"]["model"] = [f"7{n}", 0]
    if "60" in g:
        g[f"7{n + 5}"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": [f"7{n + 4}", 0] if n else ["60", 0],
                                                                          "lora_name": lora, "strength_model": strength}}
        g["61"]["inputs"]["model"] = [f"7{n + 5}", 0]
    return g


def ltx25_imposed_audio(g: dict, audio: str) -> dict:
    """Gives an ltx25_i2v graph its soundtrack, kept as is (frozen latent): the picture is made around it, lips on
    the voice, bodies on the beat (our voices in production, the song's moment in music mode). Before
    ltx25_end_image, which rewires the same latents."""
    g["50"] = {"class_type": "LoadAudio", "inputs": {"audio": audio}}
    g["51"] = {"class_type": "LTXVAudioVAEEncode", "inputs": {"audio": ["50", 0], "audio_vae": ["3", 0]}}
    g["53"] = {"class_type": "LTXVFreezeLatent", "inputs": {"latent": ["51", 0]}}
    del g["22"]
    g["23"]["inputs"]["audio_latent"] = g["33"]["inputs"]["audio_latent"] = ["53", 0]
    return g


def ltx25_end_image(g: dict, image: str) -> dict:
    """Adds a last frame to an ltx25_i2v graph: the video moves from the start image to this one (a camera
    pull-back, a character who has come in). The image is a guide appended to the latent at the last frame
    (LTXVAddGuide, at both stages) and removed after each sampling (LTXVCropGuides)."""
    g["13"] = {"class_type": "LoadImage", "inputs": {"image": image}}
    g["14"] = {"class_type": "ResizeImageMaskNode", "inputs": {"input": ["13", 0], "resize_type": "scale longer dimension",
                                                             "resize_type.longer_size": 1536, "scale_method": "lanczos"}}
    g["15"] = {"class_type": "LTXVPreprocess", "inputs": {"image": ["14", 0], "img_compression": 18}}
    for add, crop, latent, concat, guider, sampled in (("16", "17", "21", "23", "25", "29"),
                                                       ("18", "19", "32", "33", "35", "39")):
        cond = g[guider]["inputs"]
        g[add] = {"class_type": "LTXVAddGuide", "inputs": {"positive": cond["positive"], "negative": cond["negative"],
                                                            "vae": ["2", 0], "latent": [latent, 0], "image": ["15", 0],
                                                            "frame_idx": -1, "strength": 1.0}}
        g[concat]["inputs"]["video_latent"] = [add, 2]
        cond["positive"], cond["negative"] = [add, 0], [add, 1]
        g[crop] = {"class_type": "LTXVCropGuides", "inputs": {"positive": [add, 0], "negative": [add, 1],
                                                               "latent": [sampled, 0]}}
    g["31"]["inputs"]["samples"] = ["17", 2]            # stage 2 starts from the stage-1 video without the guide
    g["18"]["inputs"]["positive"], g["18"]["inputs"]["negative"] = ["17", 0], ["17", 1]
    g["40"]["inputs"]["samples"] = ["19", 2]
    return g
