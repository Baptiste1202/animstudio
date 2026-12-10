"""MMAudio on one clip: video (+ text) -> ambience and sound effects synchronized with the image.

  python /opt/run.py <video> <out.wav> --prompt "..." [--negative "..."] [--variant large_44k_v2]
                     [--seed 42] [--steps 25] [--cfg 4.5] [--text-only]

--text-only: the sound comes from the text alone, the video only gives the duration. Needed when people
speak on screen: from the image, MMAudio invents speech that matches the moving lips.

Runs in /cache: the model weights (./weights, ./ext_weights) and Hugging Face files land there on
the first run. Prints one JSON line (seconds, sampling rate, timings) on success.
"""

import argparse
import json
import time

import torch
import torchaudio

# Checkpoints are memory-mapped instead of read into RAM: loading CLIP ViT-H (3.9 GB) otherwise
# holds the model and a full copy of its weights at once, more than Docker's RAM on this PC.
_torch_load = torch.load


def _mmap_load(f, *args, **kwargs):
    if isinstance(f, (str, bytes)) or hasattr(f, "__fspath__"):
        kwargs.setdefault("mmap", True)
    return _torch_load(f, *args, **kwargs)


torch.load = _mmap_load

from mmaudio.eval_utils import all_model_cfg, generate, load_video
from mmaudio.model.flow_matching import FlowMatching
from mmaudio.model.networks import get_my_mmaudio
from mmaudio.model.utils.features_utils import FeaturesUtils


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("video")
    p.add_argument("out")
    p.add_argument("--prompt", default="")
    p.add_argument("--negative", default="human voice, speech, talking, singing, music")
    p.add_argument("--variant", default="large_44k_v2")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--steps", type=int, default=25)
    p.add_argument("--cfg", type=float, default=4.5)
    p.add_argument("--text-only", action="store_true", help="ignore the images (no invented speech)")
    a = p.parse_args()

    t0 = time.monotonic()
    cfg = all_model_cfg[a.variant]
    cfg.download_if_needed()
    seq = cfg.seq_cfg
    device, dtype = "cuda" if torch.cuda.is_available() else "cpu", torch.bfloat16
    if device == "cpu":
        dtype = torch.float32

    net = get_my_mmaudio(cfg.model_name).to(device, dtype).eval()
    net.load_weights(torch.load(cfg.model_path, map_location=device, weights_only=True))
    features = FeaturesUtils(tod_vae_ckpt=cfg.vae_path, synchformer_ckpt=cfg.synchformer_ckpt,
                             enable_conditions=True, mode=cfg.mode, bigvgan_vocoder_ckpt=cfg.bigvgan_16k_path,
                             need_vae_encoder=False).to(device, dtype).eval()
    t_load = time.monotonic()

    info = load_video(a.video, duration_sec=60)          # whole clip (MMAudio is trained on 8 s)
    seq.duration = info.duration_sec
    net.update_seq_lengths(seq.latent_seq_len, seq.clip_seq_len, seq.sync_seq_len)
    rng = torch.Generator(device=device)
    rng.manual_seed(a.seed)
    fm = FlowMatching(min_sigma=0, inference_mode="euler", num_steps=a.steps)
    with torch.inference_mode():
        clip, sync = (None, None) if a.text_only else (info.clip_frames.unsqueeze(0), info.sync_frames.unsqueeze(0))
        audio = generate(clip, sync, [a.prompt],
                         negative_text=[a.negative], feature_utils=features, net=net, fm=fm, rng=rng,
                         cfg_strength=a.cfg)
    torchaudio.save(a.out, audio.float().cpu()[0], seq.sampling_rate)
    print(json.dumps({"seconds": info.duration_sec, "sampling_rate": seq.sampling_rate, "variant": a.variant,
                      "text_only": a.text_only, "device": device, "load_s": round(t_load - t0, 1),
                      "generate_s": round(time.monotonic() - t_load, 1)}))


if __name__ == "__main__":
    main()
