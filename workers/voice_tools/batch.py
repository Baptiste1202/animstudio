"""Many voice jobs in one container run (the models are loaded once), same code as the worker.

  python /tools/batch.py /data/jobs.json

jobs.json: list of {"do": "separate"|"tts"|"convert", "out": path, ...}; a job whose output exists is skipped.
  separate: clip            -> the voice alone
  tts:      text, prompt (or null: the model's own voice), exaggeration, cfg, seed
  convert:  source, target  -> the source voice turned into the target voice
"""

import base64
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/app")
from handler import handler  # noqa: E402


def b64(p):
    return base64.b64encode(Path(p).read_bytes()).decode("ascii")


for job in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")):
    out = Path(job["out"])
    if out.exists():
        continue
    t0 = time.monotonic()
    if job["do"] == "separate":
        res, field = handler({"input": {"action": "separate", "video_base64": b64(job["clip"])}}), "vocals"
    elif job["do"] == "tts":
        inp = {"action": "tts", "text": job["text"], "language": "fr", "exaggeration": job.get("exaggeration", 0.5),
               "cfg_weight": job.get("cfg", 0.5), "seed": job.get("seed", 1)}
        if job.get("prompt"):
            inp["voice_prompt_base64"] = b64(job["prompt"])
        res, field = handler({"input": inp}), "voice"
    else:
        res, field = handler({"input": {"action": "convert", "audio_base64": b64(job["source"]),
                                        "target_voice_base64": b64(job["target"]), "separate": False}}), "voice"
    if "error" in res:
        print("ERROR", out.name, res["error"], flush=True)
        continue
    out.write_bytes(base64.b64decode(res[field]))
    print("ok", out.name, res.get("seconds"), res.get("device"), round(time.monotonic() - t0, 1), "s", flush=True)
