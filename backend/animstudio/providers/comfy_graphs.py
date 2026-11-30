"""ComfyUI graphs (API format) of the open models validated on 17 Nov 2026 on an RTX 4090, run by the
"animstudio-comfyui" serverless endpoint (worker-comfyui 5.10, ComfyUI 0.34; weights on the network
volume, see workers/open_models/setup_pod.sh).

- Qwen Image Edit 2511, 4-step Lightning version: ~25 s per 1.5 Mpx image, up to 3 references.
- LTX-2.5 distilled, image to video with voice and sounds, two stages (half size, then x2 latent
  upscale), as ComfyUI's video_ltx2_5_i2v template: ~8 s of GPU per second of 480p video.
"""

from __future__ import annotations

QWEN_UNET = "qwen_image_edit_2511_fp8_e4m3fn_scaled_lightning_comfyui_4steps_v1.0.safetensors"
QWEN_CLIP = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
QWEN_VAE = "qwen_image_vae.safetensors"
LTX_UNET = "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors"
LTX_CLIP = "gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"
LTX_VAE = "ltx-2.5-video-vae-bf16.safetensors"
LTX_AUDIO_VAE = "ltx-2.5-audio-vae-bf16.safetensors"
LTX_UPSCALER = "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
LTX_FPS = 24
LTX_NEGATIVE = "pc game, console game, video game, childish, ugly, low quality, blurry, subtitles, captions, text, watermark"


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


def ltx_frames(seconds: float) -> int:
    """LTX takes 8n+1 frames."""
    return 8 * max(1, round(seconds * LTX_FPS / 8)) + 1


def ltx25_i2v(image: str, prompt: str, seconds: float, width: int, height: int, seed: int, prefix: str) -> dict:
    length = ltx_frames(seconds)
    guider = {"model": ["1", 0], "positive": ["7", 0], "negative": ["7", 1], "video_cfg": 3.0, "audio_cfg": 7.0}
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
        "21": {"class_type": "LTXVImgToVideoInplace", "inputs": {"vae": ["2", 0], "image": ["12", 0], "latent": ["20", 0], "strength": 0.7, "bypass": False}},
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
