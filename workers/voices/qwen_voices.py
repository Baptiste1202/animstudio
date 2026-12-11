"""Voices with Qwen3-TTS 1.7B, on the tower's GPU. Runs in Qwen's own venv (~/.local/share/tts-tests/qwen), called by
animstudio.production.voices:

  python -I workers/voices/qwen_voices.py job.json

job.json: {"takes": [{"text", "sample", "sample_text", "seed", "out"}]}: a line said in the voice cloned from a
sample (Base model); outputs that exist are skipped.
          {"design": [{"text", "instruct", "seed", "out"}]}: a voice invented from a description (VoiceDesign
model), for a character with no real recording; its output then serves as their sample.
          {"device": "cpu"}: on the processor (slower), when an episode production holds the GPU."""
import json
import sys
from pathlib import Path

import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
takes = [t for t in job.get("takes", []) if not Path(t["out"]).exists()]
design = [t for t in job.get("design", []) if not Path(t["out"]).exists()]
cpu = job.get("device") == "cpu"
where = {"device_map": "cpu", "dtype": torch.float32} if cpu else {"device_map": "cuda:0", "dtype": torch.bfloat16}

if takes:
    m = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-Base", **where)
    prompts = {}
    for t in takes:
        if t["sample"] not in prompts:
            prompts[t["sample"]] = m.create_voice_clone_prompt(ref_audio=t["sample"], ref_text=t["sample_text"])
        torch.manual_seed(t["seed"])
        wavs, sr = m.generate_voice_clone(text=t["text"], language="French", voice_clone_prompt=prompts[t["sample"]])
        sf.write(t["out"], wavs[0], sr)
        print("prise", Path(t["out"]).name, flush=True)
    del m
    if not cpu:
        torch.cuda.empty_cache()

if design:
    m = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", **where)
    for t in design:
        torch.manual_seed(t.get("seed", 1))
        wavs, sr = m.generate_voice_design(text=t["text"], instruct=t["instruct"], language="French")
        sf.write(t["out"], wavs[0], sr)
        print("voix inventée", Path(t["out"]).name, flush=True)
