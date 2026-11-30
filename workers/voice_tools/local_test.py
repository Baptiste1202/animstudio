"""Run the handler once inside the container, without RunPod (CPU is enough for a 5 s clip).

  docker run --rm -v <dossier>:/data -v <ce dossier>:/test animstudio-voice-tools:dev \
      python /test/local_test.py /data/clip.mp4 /data/voix_reference.mp3 /data/sortie

Writes <sortie>_mix.wav (converted voice + original background) and <sortie>_voice.wav.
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


if __name__ == "__main__":
    clip, target, out = sys.argv[1:4]
    t0 = time.monotonic()
    key = "video_base64" if clip.endswith(".mp4") else "audio_base64"
    res = handler({"input": {"action": "convert", key: b64(clip), "target_voice_base64": b64(target)}})
    if "error" in res:
        sys.exit(res["error"])
    Path(out + "_mix.wav").write_bytes(base64.b64decode(res["mix"]))
    Path(out + "_voice.wav").write_bytes(base64.b64decode(res["voice"]))
    print(json.dumps({"seconds": res["seconds"], "timings": res["timings"], "device": res["device"],
                      "wall_s": round(time.monotonic() - t0, 1)}))
