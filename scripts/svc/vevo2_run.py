"""Vevo2 (Amphion), style-preserved singing voice conversion on one voice track (scripts/music_bench.py): run from
the Amphion repository (~/voice-models/Amphion) in ~/voice-models/svc-venv. The melody is kept as sung (no pitch
shift: the song's key), the timbre is the reference's. A long track is converted in pieces cut at its quietest
moments (about every 15 s). Output at 24 kHz.

  python vevo2_run.py <voice.wav> <reference.wav> <output dir>"""
import os
import sys
import tempfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

sys.path.insert(0, ".")
from models.svc.vevo2.infer_vevo2_fm import load_inference_pipeline        # noqa: E402
import models.svc.vevo2.infer_vevo2_fm as fm                                # noqa: E402

src, ref, out = sys.argv[1:4]
Path(out).mkdir(parents=True, exist_ok=True)
pipe = load_inference_pipeline()
fm.inference_pipeline = pipe
SR = 24000
wav, _ = librosa.load(src, sr=SR, mono=True)
hop = SR // 50
energy = np.array([np.sqrt(np.mean(wav[i:i + hop] ** 2)) for i in range(0, len(wav), hop)])
cuts, t = [0], 15 * SR
while t < len(wav) - 5 * SR:
    lo, hi = (t - 3 * SR) // hop, min(len(energy), (t + 3 * SR) // hop)
    cuts.append((lo + int(np.argmin(energy[lo:hi]))) * hop)
    t = cuts[-1] + 15 * SR
cuts.append(len(wav))
pieces = []
with tempfile.TemporaryDirectory() as tmp:
    for k, (a, b) in enumerate(zip(cuts, cuts[1:])):
        part = os.path.join(tmp, f"in_{k}.wav")
        sf.write(part, wav[a:b], SR)
        gen = pipe.inference_fm(src_wav_path=part, timbre_ref_wav_path=ref, use_pitch_shift=False,
                                flow_matching_steps=32)
        y = (gen.detach().float().cpu().numpy() if hasattr(gen, "detach") else np.asarray(gen)).astype(np.float32).reshape(-1)
        pieces.append(np.pad(y, (0, max(0, (b - a) - len(y))))[: b - a])
result = Path(out) / f"{Path(src).stem}_vevo2.wav"
sf.write(result, np.concatenate(pieces), SR)
print(result)
