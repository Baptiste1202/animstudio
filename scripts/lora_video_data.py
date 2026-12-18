"""Datasets for the characters' video LoRAs (LTX-2.5, ai-toolkit), 18 Dec 2026.

For each person: source videos (a local folder, or a YouTube search downloaded with yt-dlp), cut into clips of 81
frames at 24 fps (3.4 s, as Léna's v1) where that person's face is big enough and the same person as their reference
photos (SFace), without a shot change; each clip cropped to 9:16 around the face (tighter when someone else is beside
them), 720x1280, no sound. A person with few videos may take shorter takes, slowed down to 81 frames. Then one caption per clip written by the local LLM from three of its frames, and the ai-toolkit config.

  python scripts/lora_video_data.py clips      [--only slug,slug]   # download if needed, cut, sort (processor)
  python scripts/lora_video_data.py captions   [--only slug,slug]   # Gemma via Ollama (GPU)
  python scripts/lora_video_data.py configs                          # ai-toolkit yaml, one per person

scripts/train_video_loras.py runs captions, configs and every training in one command.
Datasets: ~/ai-toolkit/datasets/<slug>_video_v1/ (clip.mp4 + clip.txt), a contact sheet per person beside it."""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[1]
TOOLKIT = Path.home() / "ai-toolkit"
FACE_DIR = REPO / "storage/cache/face"
DETECTOR, RECOGNIZER = FACE_DIR / "face_detection_yunet_2023mar.onnx", FACE_DIR / "face_recognition_sface_2021dec.onnx"
OLLAMA = "http://127.0.0.1:11434"
LLM = "gemma4:31b"

FPS, FRAMES = 24, 81
CLIP_S = FRAMES / FPS                   # 3.375 s
STEP_S = 0.25                           # one sampled frame every quarter second
MIN_FACE = 0.08                         # face height / frame height
SAME = 0.36                             # SFace cosine similarity to the person's photos (median of a clip: 0.45)
MISSES = 3                              # samples in a row without the face before a take ends (a blink, a blur)
CUT = 0.6                               # histogram distance between two samples: a shot change
GAP_S = 0.25                            # between two clips of the same take
PER_SOURCE, PER_PERSON = 10, 40


@dataclass
class Person:
    slug: str
    name: str                           # the trigger word, as the app's prompts name them
    gender: str                         # "a woman" / "a man", as in Léna's captions
    refs: str                           # folder of photos of their face (identity filter)
    folders: list[str] = field(default_factory=list)  # local source videos
    search: list[str] = field(default_factory=list)   # YouTube searches (yt-dlp), when there is no folder
    same: float = SAME                  # a sample is that person from this similarity on
    take_median: float = 0.45           # ... and a take from this median
    min_take_s: float = CLIP_S          # a shorter take is slowed down to CLIP_S (few videos of that person)
    stride_s: float = CLIP_S + GAP_S    # between two clips' starts in a long take (overlapping when shorter than CLIP_S)


OURS = [str(REPO / "photos_perso/videos_lora"), str(REPO / "photos_perso/videos_lora_2")]   # Baptiste and Léa
PEOPLE = [
    Person("marine-lepen", "Marine Le Pen", "a woman", str(TOOLKIT / "datasets/reel/marine-lepen"),
           search=["Marine Le Pen interview plateau", "Marine Le Pen entretien télévisé", "Marine Le Pen discours meeting"]),
    Person("emmanuel-macron", "Macron", "a man", str(TOOLKIT / "datasets/reel/emmanuelle-macron-4"),
           search=["Emmanuel Macron interview télévisée", "Emmanuel Macron entretien", "Emmanuel Macron discours"]),
    Person("jordan-bardella", "Jordan Bardella", "a man", str(TOOLKIT / "datasets/reel/jordan-bardella"),
           search=["Jordan Bardella interview plateau", "Jordan Bardella entretien", "Jordan Bardella discours meeting"]),
    Person("baptiste", "Baptiste", "a man", str(REPO / "photos_perso/baptiste"), folders=OURS, min_take_s=2.6, stride_s=1.7),
    Person("lea", "Léa", "a woman", str(REPO / "photos_perso/lea"), folders=OURS,
           same=0.32, take_median=0.40, min_take_s=2.6, stride_s=1.7),
]
SEARCH_N, MAX_DURATION_S = 5, 40 * 60        # 5 videos a search, the ones longer than 40 min left out


def dataset(p: Person) -> Path:
    return TOOLKIT / f"datasets/{p.slug.replace('-', '_')}_video_v1"


class Faces:
    def __init__(self):
        self.det = cv2.FaceDetectorYN.create(str(DETECTOR), "", (320, 320), 0.8)
        self.rec = cv2.FaceRecognizerSF.create(str(RECOGNIZER), "")

    def find(self, img: np.ndarray) -> np.ndarray:
        h, w = img.shape[:2]
        self.det.setInputSize((w, h))
        _, faces = self.det.detect(img)
        return faces if faces is not None else np.zeros((0, 15))

    def feature(self, img: np.ndarray, face: np.ndarray) -> np.ndarray:
        return self.rec.feature(self.rec.alignCrop(img, face))

    def match(self, a: np.ndarray, b: np.ndarray) -> float:
        return float(self.rec.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


def reference_features(f: Faces, folder: str) -> list[np.ndarray]:
    out = []
    for path in sorted(Path(folder).glob("*")):
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        img = cv2.imread(str(path))
        if img is None:
            continue
        faces = f.find(img)
        if len(faces):
            out.append(f.feature(img, max(faces, key=lambda x: x[3])))
    return out


def sources(p: Person) -> list[Path]:
    if p.folders:
        return sorted(x for d in p.folders for x in Path(d).glob("*")
                      if x.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv"))
    raw = dataset(p).parent / f"_sources/{p.slug}"
    raw.mkdir(parents=True, exist_ok=True)
    done = raw / ".complete"                # a download cut short is taken up again
    if done.is_file():
        return sorted(raw.glob("*.mp4"))
    ytdlp = REPO / ".venv/bin/yt-dlp"
    for q in p.search:
        subprocess.run([str(ytdlp), f"ytsearch{SEARCH_N}:{q}", "-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720]",
                        "--merge-output-format", "mp4", "--match-filter", f"!is_live & live_status!=is_upcoming & duration < {MAX_DURATION_S}",
                        "--no-playlist", "-o", str(raw / "%(id)s.%(ext)s"), "--quiet", "--no-warnings"], check=False)
    if len(have := sorted(raw.glob("*.mp4"))) >= 4:
        done.touch()
    return have


def samples(video: Path):
    """(time, frame) every STEP_S, frames scaled to 640 px on their long side."""
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(fps * STEP_S))
    i = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if i % step == 0:
            ok, img = cap.retrieve()
            if ok:
                s = 640 / max(img.shape[:2])
                yield cap.get(cv2.CAP_PROP_POS_MSEC) / 1000 or i / fps, cv2.resize(img, None, fx=s, fy=s) if s < 1 else img
        i += 1
    cap.release()


Take = tuple[float, float, float, float, float, bool]   # start, center x, center y, face height, length, crowded


def takes(video: Path, f: Faces, p: Person, refs: list[np.ndarray], rivals: list[np.ndarray] = ()) -> list[Take]:
    """Clips (start, center x, center y, face height as fractions of the frame; length; someone else beside) where one
    face is big enough and recognized as the person (closer to their photos than to a rival's: Baptiste and Léa share
    their videos, and are often side by side), without a shot change, for p.min_take_s at least; a few samples in a
    row may miss the face (a blink, a blur). A long take gives several clips."""
    out, run, prev_hist, misses = [], [], None, 0
    def take(inside, t, length):
        return (t, float(np.median([r[1] for r in inside])), float(np.median([r[2] for r in inside])),
                float(np.median([r[3] for r in inside])), length, sum(r[5] for r in inside) > len(inside) / 3)
    def close():
        length = run[-1][0] - run[0][0] + STEP_S if run else 0
        if length >= p.min_take_s and np.median([r[4] for r in run]) >= p.take_median:
            t, end = run[0][0], run[0][0] + length
            if length < CLIP_S:
                out.append(take(run, t, length))
            while t + CLIP_S <= end:
                inside = [r for r in run if t <= r[0] < t + CLIP_S]
                if inside:
                    out.append(take(inside, t, CLIP_S))
                t += p.stride_s
        run.clear()
    for t, img in samples(video):
        hist = cv2.calcHist([cv2.cvtColor(img, cv2.COLOR_BGR2HSV)], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        if prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > CUT:
            close()
        prev_hist = hist
        h, w = img.shape[:2]
        faces = [x for x in f.find(img) if x[3] / h >= MIN_FACE]
        good, best = False, None
        for face in faces:                  # the person's face, wherever it is in the frame
            feat = f.feature(img, face)
            sim = max((f.match(feat, r) for r in refs), default=-1)
            if sim >= p.same and sim > max((f.match(feat, r) for r in rivals), default=-1) and (not best or sim > best[1]):
                best = (face, sim)
        if best:
            face, sim = best
            run.append((t, (face[0] + face[2] / 2) / w, (face[1] + face[3] / 2) / h, face[3] / h, sim, len(faces) > 1))
            good = True
        misses = 0 if good else misses + 1
        if misses >= MISSES:
            close()
    close()
    return out


def cut(video: Path, take: Take, dest: Path) -> bool:
    """The clip cropped to 9:16 around the face (the face a fifth of the height at least, a third when someone is
    beside them), 720x1280, 24 fps; a short take slowed down to 81 frames."""
    t, cx, cy, fh, length, crowded = take
    cap = cv2.VideoCapture(str(video))      # the frame as shown (a phone video is often stored turned by 90°)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    ch = (min(h, int(fh * h * 3.2)) if crowded     # a close-up: the other face out of the frame
          else min(h, max(int(fh * h * 5), int(min(h, w * 16 / 9) * 0.6))))   # a medium shot: the face ~1/5 of the height
    cw = int(ch * 9 / 16)
    if cw > w:
        cw, ch = w, int(w * 16 / 9)
    x = int(min(max(cx * w - cw / 2, 0), w - cw))
    y = int(min(max(cy * h - ch * 0.38, 0), h - ch))
    slow = f"setpts=PTS*{CLIP_S / length:.4f}," if length < CLIP_S else ""
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-an",
                        "-vf", f"{slow}crop={cw - cw % 2}:{ch - ch % 2}:{x}:{y},scale=720:1280:flags=lanczos,fps={FPS}",
                        "-frames:v", str(FRAMES), "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(dest)])
    ok = r.returncode == 0 and dest.is_file()
    if ok:
        n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_frames", "-of", "csv=p=0", str(dest)], capture_output=True, text=True).stdout
        ok = n.strip().isdigit() and int(n) >= FRAMES
        if not ok:
            dest.unlink()
    return ok


def keep(clip: Path, f: Faces, p: Person, refs: list[np.ndarray], rivals: list[np.ndarray]) -> bool:
    """The cut clip itself, checked on 9 of its frames: the person's face seen whole in 6 of them at least (a selfie
    camera that turns to the landscape, a forehead at the top of a close-up are thrown away)."""
    cap, seen = cv2.VideoCapture(str(clip)), 0
    for n in np.linspace(0, FRAMES - 1, 9).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n))
        ok, img = cap.read()
        if not ok:
            continue
        h, w = img.shape[:2]
        for face in f.find(img):
            x, y, fw, fh = face[:4]
            if not (0.12 <= fh / h <= 0.75 and x >= 0 and y >= 0 and x + fw <= w and y + fh <= h):
                continue
            feat = f.feature(img, face)
            sim = max((f.match(feat, r) for r in refs), default=-1)
            if sim >= p.same and sim > max((f.match(feat, r) for r in rivals), default=-1):
                seen += 1
                break
    cap.release()
    return seen >= 6


def make_clips(p: Person, f: Faces) -> None:
    out = dataset(p)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.mp4"):           # cut again from scratch (the captions of a clip go with it)
        old.unlink()
        old.with_suffix(".txt").unlink(missing_ok=True)
    refs = reference_features(f, p.refs)
    rivals = [x for o in PEOPLE if o.slug != p.slug and o.folders and o.folders == p.folders
              for x in reference_features(f, o.refs)]
    print(f"{p.slug}: {len(refs)} reference faces, {len(rivals)} of the others in the same videos", flush=True)
    if not refs:
        return
    vids = sources(p)
    found = {v: takes(v, f, p, refs, rivals) for v in vids}
    print(f"{p.slug}: {len(vids)} videos, {sum(map(len, found.values()))} possible clips", flush=True)
    # spread over the sources: round robin, PER_SOURCE at most from one video
    picked, k = [], 0
    while len(picked) < PER_PERSON * 2 and any(k < min(len(t), PER_SOURCE) for t in found.values()):
        for v, t in found.items():
            if k < min(len(t), PER_SOURCE) and len(picked) < PER_PERSON * 2:
                picked.append((v, t[k]))
        k += 1
    n = 0
    for v, take in picked:
        if n >= PER_PERSON:
            break
        dest = out / f"{n:03d}.mp4"
        if cut(v, take, dest):
            if keep(dest, f, p, refs, rivals):
                n += 1
            else:
                dest.unlink()
    print(f"{p.slug}: {n} clips in {out} (of {len(picked)} cut)", flush=True)
    sheet(out)


def sheet(out: Path) -> None:
    """One frame of each clip, side by side: to check the sort at a glance."""
    thumbs = []
    for clip in sorted(out.glob("*.mp4")):
        cap = cv2.VideoCapture(str(clip))
        cap.set(cv2.CAP_PROP_POS_FRAMES, FRAMES // 2)
        ok, img = cap.read()
        cap.release()
        if ok:
            img = cv2.resize(img, (180, 320))
            cv2.putText(img, clip.stem, (6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            thumbs.append(img)
    if thumbs:
        rows = [np.hstack(thumbs[i:i + 10] + [np.zeros_like(thumbs[0])] * (10 - len(thumbs[i:i + 10])))
                for i in range(0, len(thumbs), 10)]
        cv2.imwrite(str(out.parent / f"{out.name}_planche.jpg"), np.vstack(rows))


CAPTION = """Three frames of one short video clip (start, middle, end). Write its caption for training a video model, one
paragraph in English, exactly in this form:
"{name}, {gender}, in a <shot size> with a <static|handheld|moving> camera, <what the person does, in order>, <how
the expression changes>. {pronoun} wears <clothes and accessories>. {pronoun2} hair is <hair>. {pronoun} is <where:
background, light>."
Describe only what is seen; no other names, no opinions, no text on screen. Answer with the caption only."""


def frames_b64(clip: Path) -> list[str]:
    cap = cv2.VideoCapture(str(clip))
    out = []
    for n in (2, FRAMES // 2, FRAMES - 3):
        cap.set(cv2.CAP_PROP_POS_FRAMES, n)
        ok, img = cap.read()
        if ok:
            out.append(base64.b64encode(cv2.imencode(".jpg", cv2.resize(img, (360, 640)))[1].tobytes()).decode())
    cap.release()
    return out


def make_captions(p: Person) -> None:
    she = p.gender == "a woman"
    prompt = CAPTION.format(name=p.name, gender=p.gender, pronoun="She" if she else "He", pronoun2="Her" if she else "His")
    for clip in sorted(dataset(p).glob("*.mp4")):
        txt = clip.with_suffix(".txt")
        if txt.is_file():
            continue
        body = json.dumps({"model": LLM, "prompt": prompt, "images": frames_b64(clip), "stream": False,
                           "options": {"temperature": 0.2}}).encode()
        req = urllib.request.Request(f"{OLLAMA}/api/generate", data=body, headers={"Content-Type": "application/json"})
        text = json.load(urllib.request.urlopen(req, timeout=600))["response"].strip().strip('"')
        if not text.startswith(p.name):
            text = f"{p.name}, {p.gender}, " + text
        txt.write_text(text + "\n", encoding="utf-8")
        print(f"{p.slug} {clip.stem}: {text[:90]}", flush=True)


def steps(p: Person) -> int:
    """Léna's 2000 steps for her 26 clips, as many per clip for fewer (1000 at least), by 250."""
    n = len(list(dataset(p).glob("*.mp4")))
    return min(2000, max(1000, round(n * 2000 / 26 / 250) * 250))


def make_config(p: Person) -> Path:
    """Léna's v1 settings (rank 32, 512 px, 81 frames) for this person, the steps after their number of clips."""
    base = (TOOLKIT / "config/lena/lena_video_ltx25_v1.yaml").read_text(encoding="utf-8")
    name = f"{p.slug.replace('-', '_')}_video_ltx25_v1"
    cfg = (base.replace("lena_video_ltx25_v1", name)
               .replace('trigger_word: "Léna"', f'trigger_word: "{p.name}"')
               .replace("/datasets/lena_video_v1\"", f"/datasets/{dataset(p).name}\"")
               .replace("Léna identity LoRA", f"{p.name} identity LoRA")
               .replace("        steps: 2000\n", f"        steps: {steps(p)}\n")
               .replace('"Léna, a woman, in a static medium shot, laughs behind the counter of a rustic 1789 bakery."',
                        f'"{p.name}, {p.gender}, in a static medium shot, talks and smiles."'))
    dest = TOOLKIT / f"config/video/{name}.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(cfg, encoding="utf-8")
    return dest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["clips", "captions", "configs"])
    ap.add_argument("--only", default="", help="slugs separated by commas (all by default)")
    a = ap.parse_args()
    people = [p for p in PEOPLE if not a.only or p.slug in a.only.split(",")]
    if a.step == "clips":
        f = Faces()
        for p in people:
            make_clips(p, f)
    elif a.step == "captions":
        for p in people:
            make_captions(p)
    else:
        for p in people:
            print(make_config(p))


if __name__ == "__main__":
    sys.exit(main())
