"""A finished clip checked the way the author watches it, all local and free (11 Dec 2026).

- lips: does the speaker's mouth open with the voice? Correlation between the mouth's opening (dark pixels
  between the mouth corners found by YuNet) and the loudness of the voice, best over +-0.2 s. Crude, but on
  episode 5 it ranked the versions the way the eye did (0.24 to 0.46 on clips that speak, near 0 when the
  mouth stays shut).
- voice: does the take say the text? Whisper (its own venv) against the line, word by word: catches "Gléna"
  for "Léna" or a sentence that starts with a word that is not in the text.
- face: is it still the same person? SFace similarity of the clip's main face to the character's references,
  against the same measure on the start image: a face that drifts, or another man, falls well below it.
- look: Gemma (vision) on three frames: anachronisms (cars, street signs, modern clothes), deformed faces or
  hands, people who appear, text in the picture.

production/episode.py uses `lip_sync` to keep LTX's own mouth when it follows the voice as well as LatentSync's
(it is sharper), and its `verifier` command runs every check and redoes the clips that fail.
"""

from __future__ import annotations

import base64
import difflib
import json
import re
import subprocess
import unicodedata
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

# Calibrated on the author's review of episode 5 (11 Dec 2026): 0.18 judged good, 0.09 too soft
# 16 Dec 2026: 0.27 (Le Candidat Miroir, scene 15) still too soft next to 0.39-0.49: a clip under 0.30 is made
# again once, the better of the two kept
LIPS_MIN = 0.30             # under it, the mouth does not follow the voice well enough
VOICE_MIN = 0.8             # share of the line's words heard in the take
FACE_DROP = 0.2             # the clip's face this far below the start image's: someone else, or a drifted face
FACE_MIN = 0.45             # ... and under this: 0.53 and 0.56 (scenes 14, 15 of episode 5) looked fine to the author
WHISPER = Path.home() / ".local/share/whisper-venv/bin/python"
TRANSCRIBE = Path(__file__).resolve().parents[3] / "scripts" / "transcribe.py"
SPEAKER = Path.home() / ".local/share/voice-tools-venv/bin/python"       # Resemblyzer
SPEAKER_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "speaker_similarity.py"


# --- lips ------------------------------------------------------------------------------------

def sync_correlation(openness: np.ndarray, loudness: np.ndarray, max_lag: int = 5) -> float:
    """Best correlation between the mouth's opening and the voice's loudness (same frame rate), shifting the
    voice by up to `max_lag` frames either way; frames without a face (nan) are left out. -1 when unknown."""
    n = min(len(openness), len(loudness))
    o, v = np.asarray(openness[:n], float), np.asarray(loudness[:n], float)
    ok = ~np.isnan(o)
    if ok.sum() < 8:
        return -1.0
    best = -1.0
    for lag in range(-max_lag, max_lag + 1):
        a, b = o[ok], np.roll(v, lag)[ok]
        if a.std() > 0 and b.std() > 0:
            best = max(best, float(np.corrcoef(a, b)[0, 1]))
    return best


def _frames(video: Path) -> tuple[list[np.ndarray], float]:
    import cv2
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    out = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        out.append(f)
    cap.release()
    return out, fps


def _loudness(voice: Path, fps: float, n: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(voice), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(float)
    hop = int(16000 / fps)
    return np.array([np.sqrt((a[i * hop:(i + 1) * hop] ** 2).mean() + 1e-9) if i * hop < len(a) else 0.0
                     for i in range(n)])


def _openness(storage, frame: np.ndarray) -> float:
    import cv2
    from animstudio.pipeline import face_fix
    faces = face_fix.detect(storage, frame)
    if not faces:
        return float("nan")
    f = max(faces, key=lambda x: x.w * x.h).raw
    (rx, ry), (lx, ly) = f[10:12], f[12:14]               # mouth corners
    width, cy = abs(lx - rx), (ry + ly) / 2
    box = frame[max(0, int(cy - 0.45 * width)):int(cy + 0.45 * width), int(min(rx, lx)):int(max(rx, lx))]
    if box.size == 0:
        return float("nan")
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float((cv2.cvtColor(box, cv2.COLOR_BGR2GRAY) < np.percentile(gray, 12)).mean())


def lip_sync(storage, video: Path, voice: Path) -> float:
    """How well the main face's mouth follows `voice` over the clip (see sync_correlation)."""
    frames, fps = _frames(video)
    if not frames:
        return -1.0
    return sync_correlation(np.array([_openness(storage, f) for f in frames]), _loudness(voice, fps, len(frames)))


# --- voice -----------------------------------------------------------------------------------

def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.findall(r"[a-z0-9]+", text.replace("'", " "))


def heard_ratio(expected: str, heard: str) -> float:
    """Share of the expected words heard, in order (1.0: all of them); a first word that is not the line's
    (an added "Et", "Gléna") costs 0.25."""
    e, h = _words(expected), _words(heard)
    if not e:
        return 1.0
    if not h:
        return 0.0
    matched = sum(b.size for b in difflib.SequenceMatcher(None, e, h).get_matching_blocks())
    return max(0.0, matched / len(e) - (0.25 if h[0] != e[0] else 0.0))


def said_ratio(line: dict, heard: str) -> float:
    """heard_ratio of a line (lignes.json) against its words, or against its pronunciation when it has one
    (Whisper may write "Fore shour" as it was said, or as "for sure")."""
    return max(heard_ratio(x, heard) for x in (line["text"], line.get("say") or line["text"]))


def samples(path: Path, rate: int = 8000) -> np.ndarray:
    """A file's sound, mono float32."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def locate(sound: np.ndarray, within: np.ndarray, guess_s: float, reach_s: float = 0.2, rate: int = 8000) -> float:
    """Where `sound` plays in `within` (seconds), near `guess_s`: a clip's voice sits 50 ms before the time its
    scene file gives it (Lisnard, 16 Dec 2026), and a mute placed by the planned time misses a 0.1 s noise."""
    lo = max(0, int((guess_s - reach_s) * rate))
    hi = min(len(within), int((guess_s + reach_s) * rate) + len(sound))
    if hi - lo <= len(sound) or not sound.any():
        return guess_s
    window, s = np.abs(within[lo:hi]), np.abs(sound)
    score = np.correlate(window - window.mean(), s - s.mean(), "valid")
    return (lo + int(np.argmax(score))) / rate


def lead_noise(wav: Path, text: str) -> float:
    """Seconds of noise a take makes before its first word (a "ts" David Lisnard's samples taught the clone,
    Dec 2026): everything before its first voiced frame, less room for the first consonant. A clean take
    gives 0 or a few hundredths, which are silence."""
    rate = 16000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    n = len(x) // 160                       # 10 ms frames
    if not n:
        return 0.0
    frames = x[: n * 160].reshape(n, 160)
    loud = np.sqrt((frames ** 2).mean(axis=1))
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(160), axis=1))
    high = spectrum[:, 40:].sum(axis=1) / np.maximum(spectrum.sum(axis=1), 1e-9)      # share above 4 kHz
    voiced = np.flatnonzero((loud >= 0.3 * loud.max()) & (high < 0.3))
    if not len(voiced):
        return 0.0
    first = "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if ch.isalpha())
    if not first or first[0] in "aeiouyh":
        room = 0.0
    elif first[0] in "fsjvz" or first[:2] == "ch" or (first[0] == "c" and first[1:2] in "ei"):
        room = 0.12                         # a fricative is long and unvoiced
    else:
        room = 0.03                         # a plosive's burst, l, m, n, r
    return max(0.0, round(voiced[0] / 100 - room - 0.01, 2))


def extra_lead(text: str, heard: str) -> str:
    """The words heard before the text's first word (at most two), when a recording starts with words its text
    lacks: Qwen takes them for the way the character begins, and says them (or a "tseu") before every line
    (Marine Le Pen's "Et", David Lisnard's "et", Dec 2026). Empty when it starts as written or cannot tell."""
    expected, words = _words(text), _words(heard)
    if not expected or not words:
        return ""
    for i in (1, 2):
        if words[i:i + 2] == expected[:2] and words[0] not in expected[:2]:
            return " ".join(words[:i])
    return ""


def transcribe(wavs: list[Path]) -> list[str]:
    """Whisper (medium, CPU) on each file, in its own venv; empty texts when it is not installed."""
    if not WHISPER.is_file() or not wavs:
        return ["" for _ in wavs]
    p = subprocess.run([str(WHISPER), "-I", str(TRANSCRIBE), *map(str, wavs)], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("Whisper : " + p.stderr[-400:])
    return json.loads(p.stdout)


def transcribe_timed(wavs: list[Path]) -> list[dict]:
    """Like transcribe, with the seconds of the first and last words heard: {"text", "first", "last"}."""
    if not WHISPER.is_file() or not wavs:
        return [{"text": "", "first": None, "last": None} for _ in wavs]
    p = subprocess.run([str(WHISPER), "-I", str(TRANSCRIBE), "--timed", *map(str, wavs)], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("Whisper : " + p.stderr[-400:])
    return json.loads(p.stdout)


def transcribe_words(wavs: list[Path]) -> list[dict]:
    """Like transcribe, with every word heard and its seconds: {"text", "words": [[word, start, end], ...]}."""
    if not WHISPER.is_file() or not wavs:
        return [{"text": "", "words": []} for _ in wavs]
    p = subprocess.run([str(WHISPER), "-I", str(TRANSCRIBE), "--words", *map(str, wavs)], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("Whisper : " + p.stderr[-400:])
    return json.loads(p.stdout)


def same_speaker(reference: Path, wavs: list[Path]) -> list[float]:
    """How much each file sounds like the reference recording (about 0.6: drifted, 0.8: the same person);
    None-like zeros when the tool is not installed. 16 Dec 2026: of Louise Montangon's three takes of a line, the
    one picked on the words alone was the least like her (0.59, against 0.81)."""
    if not SPEAKER.is_file() or not wavs or not reference.is_file():
        return [0.0 for _ in wavs]
    p = subprocess.run([str(SPEAKER), "-I", str(SPEAKER_SCRIPT), str(reference), *map(str, wavs)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("Resemblyzer : " + p.stderr[-400:])
    return json.loads(p.stdout.strip().splitlines()[-1])


# --- face ------------------------------------------------------------------------------------

def identity(storage, image: np.ndarray, keys: list[str]) -> float:
    """Similarity of the picture's largest face to the references (-1: no face or no reference)."""
    from animstudio.pipeline import face_fix
    faces = face_fix.detect(storage, image)
    if not faces or not keys:
        return -1.0
    return face_fix.similarity(storage, image, max(faces, key=lambda x: x.w * x.h), keys)


def clip_identity(storage, video: Path, keys: list[str], n: int = 8) -> float:
    """Median identity over `n` frames spread over the clip (frames without a face left out)."""
    frames, _ = _frames(video)
    if not frames:
        return -1.0
    picks = [frames[int(i * (len(frames) - 1) / max(1, n - 1))] for i in range(n)]
    scores = [s for s in (identity(storage, f, keys) for f in picks) if s > -1]
    return float(np.median(scores)) if scores else -1.0


# --- look ------------------------------------------------------------------------------------

class LookOut(BaseModel):
    problems: list[str] = Field(description="Défauts visibles, en français, un par élément ; liste vide si rien")
    serious: bool = Field(description="true seulement si le plan est à refaire : personnage prévu absent, visage "
                                      "devenu quelqu'un d'autre, même personnage deux fois à l'image, élément "
                                      "moderne (voiture, rue, vêtement, "
                                      "téléphone ou écran hors selfie prévu)")


LOOK_SYSTEM = ("Tu es le monteur d'une série satirique : des personnalités d'aujourd'hui en costume de 1789, dans une "
               "boulangerie de Paris. Tu regardes trois images d'un plan vidéo, côte à côte de gauche à droite (début, milieu, fin), et tu relèves "
               "seulement ce qui est raté. Ce qui est voulu n'est pas un défaut : les mots d'aujourd'hui, un téléphone "
               "tenu en selfie par l'héroïne quand le plan prévoit un selfie, un accessoire avec une inscription. "
               "Tout autre objet d'aujourd'hui (téléphone dans une main, écran, ordinateur) est un anachronisme, "
               "même si le plan parle d'un geste comme sur un téléphone : le plan est à refaire. "
               "Les petits défauts (une main ratée, un accessoire qui disparaît, un objet qui change) ne rendent jamais "
               "le plan à refaire : le public les commente, c'est bon pour la vidéo. Note-les quand même.")


def look_request(frames_jpg: list[bytes], description: str, characters: list[str]) -> list[dict]:
    blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                           "data": base64.b64encode(b).decode()}} for b in frames_jpg]
    text = (f"Le plan doit montrer : {description}\nPersonnages prévus : {', '.join(characters) or 'aucun'}.\n\n"
            "Relève : voitures, panneaux, rues ou vêtements modernes ; téléphone, écran ou autre objet d'aujourd'hui "
            "(sauf le téléphone d'un selfie prévu) ; visage ou mains déformés ; visage qui change "
            "de personne d'une image à l'autre ; personnage qui apparaît sans être prévu ou qui disparaît ; même personnage deux fois à l'image ; texte "
            "illisible incrusté dans l'image. Puis dis si le plan est à refaire.")
    return blocks + [{"type": "text", "text": text}]


def look(llm, frames_jpg: list[bytes], description: str, characters: list[str], project_id: str | None = None) -> LookOut:
    return llm.structured(output_model=LookOut, system=LOOK_SYSTEM, user=look_request(frames_jpg, description, characters),
                          purpose="clip_check", project_id=project_id,
                          mock_answer=lambda: LookOut(problems=[], serious=False))


def three_frames(video: Path, width: int = 256) -> list[bytes]:
    """Start, middle and end of the clip side by side in one JPEG: one picture to encode for the vision model
    (three made Gemma 4 31B run out of the 24 GB, 11 Dec 2026)."""
    import cv2
    frames, _ = _frames(video)
    picks = [frames[i] for i in (2, len(frames) // 2, len(frames) - 3) if 0 <= i < len(frames)]
    if not picks:
        return []
    picks = [cv2.resize(f, (width, int(f.shape[0] * width / f.shape[1]))) for f in picks]
    return [cv2.imencode(".jpg", np.hstack(picks), [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()]
