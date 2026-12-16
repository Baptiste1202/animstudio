"""Whisper (medium, CPU, French) on each file given: prints a JSON list of the texts. Runs in Whisper's own venv
(~/.local/share/whisper-venv), called by animstudio.pipeline.clip_check.transcribe.

  ~/.local/share/whisper-venv/bin/python -I scripts/transcribe.py [--timed] a.wav b.wav

--timed: each item is {"text", "first", "last"}, the seconds where the first word starts and the last one ends
(null when nothing is heard). --words: each item is {"text", "words": [[word, start, end], ...]}."""
import json
import sys

from faster_whisper import WhisperModel

timed, words_too = "--timed" in sys.argv, "--words" in sys.argv
files = [a for a in sys.argv[1:] if a not in ("--timed", "--words")]
model = WhisperModel("medium", device="cpu", compute_type="int8")
out = []
for f in files:
    segments = list(model.transcribe(f, language="fr", word_timestamps=timed or words_too)[0])
    text = "".join(s.text for s in segments).strip()
    if words_too:
        out.append({"text": text, "words": [[w.word.strip(), round(w.start, 2), round(w.end, 2)]
                                            for s in segments for w in (s.words or [])]})
    elif timed:
        words = [w for s in segments for w in (s.words or [])]
        out.append({"text": text, "first": round(words[0].start, 2) if words else None,
                    "last": round(words[-1].end, 2) if words else None})
    else:
        out.append(text)
print(json.dumps(out, ensure_ascii=False))
