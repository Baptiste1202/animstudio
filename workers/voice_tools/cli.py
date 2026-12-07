"""Run the worker's handler on local files, inside the container, without RunPod.
Same code path as the serverless worker; used by AnimStudio's local provider and for tests.

  python /tools/cli.py separate <clip.mp4|audio> <out_prefix>
      -> <out_prefix>_vocals.wav, <out_prefix>_background.wav
  python /tools/cli.py convert <clip.mp4|audio> <target_voice> <out_prefix> [--no-separate]
      -> <out_prefix>_mix.wav, <out_prefix>_voice.wav
  python /tools/cli.py tts <text.txt> <voice_prompt.wav> <out_prefix> [--lang fr] [--exaggeration 0.5]
                           [--cfg 0.5] [--seed N]
      -> <out_prefix>_voice.wav   (the text file holds the exact line, UTF-8)

Prints one JSON line (seconds, timings, device) on success; exits with the error otherwise.
"""

import base64
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/app")
from handler import handler  # noqa: E402


def b64(path: str) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def source(path: str) -> dict:
    key = "video_base64" if path.lower().endswith((".mp4", ".mov", ".webm")) else "audio_base64"
    return {key: b64(path)}


def main(argv: list[str]) -> None:
    t0 = time.monotonic()
    action = argv[0]
    if action == "separate":
        clip, out = argv[1:3]
        res = handler({"input": {"action": "separate", **source(clip)}})
        files = {"_vocals.wav": "vocals", "_background.wav": "background"}
    elif action == "convert":
        clip, target, out = argv[1:4]
        res = handler({"input": {"action": "convert", **source(clip), "target_voice_base64": b64(target),
                                 "separate": "--no-separate" not in argv}})
        files = {"_mix.wav": "mix", "_voice.wav": "voice"}
    elif action == "tts":
        text, prompt, out = argv[1:4]
        opt = {argv[i]: argv[i + 1] for i in range(4, len(argv) - 1) if argv[i].startswith("--")}
        res = handler({"input": {"action": "tts", "text": Path(text).read_text(encoding="utf-8"),
                                 "voice_prompt_base64": b64(prompt), "language": opt.get("--lang", "fr"),
                                 "exaggeration": opt.get("--exaggeration", 0.5), "cfg_weight": opt.get("--cfg", 0.5),
                                 **({"seed": opt["--seed"]} if "--seed" in opt else {})}})
        files = {"_voice.wav": "voice"}
    else:
        sys.exit(f"action inconnue : {action}")
    if "error" in res:
        sys.exit(res["error"])
    for suffix, field in files.items():
        Path(out + suffix).write_bytes(base64.b64decode(res[field]))
    print(json.dumps({"seconds": res.get("seconds"), "timings": res.get("timings"), "device": res.get("device"),
                      "wall_s": round(time.monotonic() - t0, 1)}))


if __name__ == "__main__":
    main(sys.argv[1:])
