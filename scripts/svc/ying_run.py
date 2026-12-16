"""YingMusic-SVC on one voice track (scripts/music_bench.py): run from its repository (~/voice-models/YingMusic-SVC)
in ~/voice-models/svc-venv. The pitch shift is forced (0: the song's key and octave kept), the checkpoint comes
from Hugging Face (GiantAILab/YingMusic-SVC).

  python ying_run.py <voice.wav> <reference.wav> <output dir> [semitones]"""
import argparse
import sys
from pathlib import Path

import torch
from huggingface_hub import hf_hub_download

sys.path.insert(0, ".")
import my_inference as ying                                         # noqa: E402

src, ref, out = sys.argv[1:4]
shift = int(sys.argv[4]) if len(sys.argv) > 4 else 0
args = argparse.Namespace(
    source=src, target=ref, diffusion_steps=100, expname="", cuda=torch.device("cuda:0"), fp16=True, accompany=None,
    config="./configs/YingMusic-SVC.yml", checkpoint=hf_hub_download("GiantAILab/YingMusic-SVC", "YingMusic-SVC-full.pt"),
    length_adjust=1.0, inference_cfg_rate=0.7, f0_condition=True, semi_tone_shift=shift, output=str(Path(out)))
print(ying.run_inference(args, ying.load_models_api(args, device=args.cuda), device=args.cuda))
