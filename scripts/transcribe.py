"""Whisper (medium, CPU, French) on each file given: prints a JSON list of the texts. Runs in Whisper's own venv
(~/.local/share/whisper-venv), called by animstudio.pipeline.clip_check.transcribe.

  ~/.local/share/whisper-venv/bin/python -I scripts/transcribe.py a.wav b.wav"""
import json
import sys

from faster_whisper import WhisperModel

model = WhisperModel("medium", device="cpu", compute_type="int8")
print(json.dumps(["".join(s.text for s in model.transcribe(f, language="fr")[0]).strip() for f in sys.argv[1:]],
                 ensure_ascii=False))
