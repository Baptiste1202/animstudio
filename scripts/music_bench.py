"""Music mode, test bench (16 Dec 2026): which models make the best song, and can each character sing their own
lines in their own voice? The results go to projects/<id>/musique/essais/ for the author to listen to.

  compose  the episode's lyrics (chanson.json) by each ACE-Step 1.5 model, cut as the app cuts its versions
  voices   a composed song, one voice for everyone, sung again by the characters: the voice is split from the band
           (demucs), Whisper places each sung line, a singing voice conversion model turns the whole voice into
           each singer's timbre (from the character's default voice sample, speech), and each line is taken from
           its singer's version, over the band

  .venv/bin/python scripts/music_bench.py compose <project_id> [--models turbo,xl_turbo,xl_sft] [--seed 1]
  .venv/bin/python scripts/music_bench.py voices <project_id> <song file> [--converters seedvc,ying]

The conversion models run in their own environment (~/voice-models/svc-venv), each waiting its turn on the GPU
queue like the app's jobs."""

from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np

from animstudio.context import build_context
from animstudio.core import gpu_queue
from animstudio.core.config import load_config
from animstudio.pipeline import clip_check, music
from animstudio.production import song as song_run
from animstudio.production import voices
from animstudio.providers.local_comfy import free_comfyui, unload_ollama

SR = 44100
HERE = Path(__file__).resolve().parent
TOOLS = Path.home() / ".local/share/voice-tools-venv/bin/python"      # demucs
WHISPER = Path.home() / ".local/share/whisper-venv/bin/python"
MODELS = Path.home() / "voice-models"
SVC = MODELS / "svc-venv/bin/python"
FADE_S = 0.04          # crossfade between two singers


def read(path: Path) -> np.ndarray:
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.float32).reshape(-1, 2).copy()


def write(path: Path, x: np.ndarray, loudness: float | None = None) -> None:
    af = ["-af", f"loudnorm=I={loudness}:TP=-1:LRA=11"] if loudness is not None else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-", *af,
                    "-ar", str(SR), str(path)], input=x.astype(np.float32).tobytes(), check=True)


def fit(x: np.ndarray, n: int) -> np.ndarray:
    return x[:n] if len(x) >= n else np.concatenate([x, np.zeros((n - len(x), 2), np.float32)])


def norm(word: str) -> str:
    w = unicodedata.normalize("NFD", word.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in w if unicodedata.category(ch) != "Mn"))


# --- compose: the same lyrics by each ACE-Step model ------------------------------------------------------

def timbre_reference(c, slug: str) -> str:
    """The character's real voice clips end to end (30 s at most, what ACE-Step reads), in ComfyUI's input folder."""
    clips = sorted(c.storage.path(f"library/characters/{slug}/voice").glob("*.wav"))
    name = f"animstudio_timbre_{slug}.wav"
    dst = Path.home() / "ComfyUI" / "input" / name
    inputs = sum((["-i", str(p)] for p in clips), [])
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
                    "".join(f"[{i}:a]" for i in range(len(clips))) + f"concat=n={len(clips)}:v=0:a=1[a]", "-map", "[a]",
                    "-t", "30", "-ar", "48000", "-ac", "2", str(dst)], check=True)
    return name


# Other song models, each in its own environment under ~/music-models (16 Dec 2026)
SONG_MODELS = Path.home() / "music-models"
HEART = SONG_MODELS / "heartlib"         # HeartMuLa 3B (Apache 2.0), lyrics in ACE-Step's format
LEVO = SONG_MODELS / "LeVo"              # LeVo 2 medium (Tencent), voice and band rendered apart


def heartmula_lyrics(song: music.Song) -> str:
    rename = {"[Pre-Chorus]": "[Prechorus]", "[Guitar Solo]": "[Interlude]", "[Breakdown]": "[Interlude]"}
    return "\n".join(rename.get(r, r) for r in music.ace_lyrics(song, {}).splitlines() if r != "[Instrumental]")


LEVO_SECTION = {"intro": "[intro-short]", "couplet": "[verse]", "pré-refrain": "[verse]", "refrain": "[chorus]",
                "pont": "[bridge]", "solo": "[inst-short]", "break": "[inst-short]", "outro": "[outro-short]"}


def levo_lyrics(song: music.Song) -> str:
    """LeVo's format: sections apart with ' ; ', sung phrases ending with a full stop; an instrumental label
    ([intro-*], [inst-*], [outro-*]) carries no words."""
    parts = []
    for s in song.sections:
        text = " ".join(t if t[-1:] in ".!?" else t + "." for t in (l.text.strip().rstrip(",;: ") for l in s.lines) if t)
        tag = LEVO_SECTION.get(s.kind, "[verse]")
        if text and tag[1:].startswith(("intro", "inst", "outro")):
            parts += [f"[verse] {text}"] + (["[outro-short]"] if s.kind == "outro" else [])
        else:
            parts.append(f"{tag} {text}".strip())
    return " ; ".join(parts)


def levo_description(song: music.Song) -> str:
    gender = "female" if "female" in song.tags.lower() else "male"
    return f"{gender}, hard rock, intense, electric guitar and drums, the bpm is {song.bpm}."


# HeartMuLa reads short tags, one genre first (its training used one genre per song); long descriptions such as
# ACE-Step's are mostly ignored (17 Dec 2026: the author heard good singing in the wrong style). "metal" is said
# to be weak: rock is its closest anchor.
HEART_GENRES = (("metal", "rock"), ("punk", "rock"), ("rock", "rock"), ("hip hop", "hip-hop"), ("rap", "hip-hop"),
                ("electro", "electronic"), ("disco", "disco"), ("funk", "funk"), ("reggae", "reggae"),
                ("jazz", "jazz"), ("folk", "folk"), ("country", "country"), ("pop", "pop"))
HEART_EXTRAS = {"rock": "electric guitar,drums,energetic,powerful,rebellious,intense", "hip-hop": "drums,bass,confident"}


def heartmula_tags(song: music.Song) -> str:
    t = song.tags.lower()
    genre = next((g for k, g in HEART_GENRES if k in t), "pop")
    return f"{genre},{'female' if 'female' in t else 'male'},{HEART_EXTRAS.get(genre, 'energetic')}"


def render_heartmula(song: music.Song, base: Path, tags: str, version: str = "3B") -> Path:
    work = base.parent / f"{base.name}_entrees"
    work.mkdir(exist_ok=True)
    (work / "lyrics.txt").write_text(heartmula_lyrics(song), encoding="utf-8")
    (work / "tags.txt").write_text(tags, encoding="utf-8")
    dst = base.parent / f"{base.name}.mp3"
    subprocess.run([str(HEART / ".venv/bin/python"), "examples/run_music_generation.py", "--model_path", "./ckpt",
                    "--version", version, "--lyrics", str(work / "lyrics.txt"), "--tags", str(work / "tags.txt"),
                    "--save_path", str(dst), "--max_audio_length_ms", str(int((music.seconds(song) + 30) * 1000)),
                    "--lazy_load", "true"], cwd=HEART, check=True)
    return dst


def render_levo(song: music.Song, base: Path, tags: str) -> Path:
    """The mixed song; its voice alone and its band alone are kept next to it (_voix, _musique) for the voices."""
    work = base.parent / f"{base.name}_entrees"
    work.mkdir(exist_ok=True)
    idx = base.name
    (work / "input.jsonl").write_text(json.dumps({"idx": idx, "gt_lyric": levo_lyrics(song),
                                                  "descriptions": tags}, ensure_ascii=False) + "\n")
    env = {**os.environ, "TRANSFORMERS_CACHE": str(LEVO / "third_party/hub"), "OMP_NUM_THREADS": "1",
           # LeVo's own checkpoints (prompt bank, tokenizers) are full pickles, refused by torch>=2.6's default
           "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD": "1",
           "PYTHONPATH": ":".join(str(LEVO / p) for p in ("codeclm/tokenizer", "", "codeclm/tokenizer/Flow1dVAE"))}
    subprocess.run([str(LEVO / ".venv/bin/python"), "generate.py", "--ckpt_path", str(SONG_MODELS / "levo-v2-medium"),
                    "--input_jsonl", str(work / "input.jsonl"), "--save_dir", str(work), "--low_mem",
                    "--generate_type", "separate"], cwd=LEVO, env=env, check=True)
    audios = work / "audios"
    for part, label in (("_vocal", "_voix"), ("_bgm", "_musique")):
        shutil.copyfile(audios / f"{idx}{part}.flac", base.parent / f"{base.name}{label}.flac")
    dst = base.parent / f"{base.name}.flac"
    shutil.copyfile(audios / f"{idx}.flac", dst)
    return dst


EXTERNAL = {"heartmula": render_heartmula, "levo": render_levo,
            # the January 2026 version, trained further to follow styles and tags
            "heartmula_rl": lambda song, base, tags: render_heartmula(song, base, tags, version="RL3B")}


# --- train-voice: a singing voice model per character (RVC, Applio), 17 Dec 2026 ---------------------------
# Zero-shot converters had a few seconds of each voice and the author rejected them; an RVC model learns the
# voice from 15-40 min of it (Marine: public speeches, Léna: her voice said by Qwen3-TTS).
APPLIO = SONG_MODELS / "Applio"
RVC_DIR = SONG_MODELS / "rvc"           # Applio's logs: one folder per character, its weights and index
RVC_SR = "40000"


def applio(*args: str) -> None:
    subprocess.run([str(APPLIO / ".venv/bin/python"), "core.py", *args], cwd=APPLIO, check=True,
                   env={**os.environ, "APPLIO_LOGS_DIR": str(RVC_DIR)})


def rvc_model(slug: str) -> tuple[Path, Path]:
    """The character's latest trained weights and their index."""
    d = RVC_DIR / slug
    weights = sorted((f for f in d.glob(f"{slug}_*e_*s.pth")), key=lambda f: f.stat().st_mtime)
    index = next(d.glob("*.index"), None)
    if not weights or index is None:
        raise RuntimeError(f"pas de modèle de voix entraîné pour {slug} (train-voice)")
    return weights[-1], index


def train_voice(c, slug: str, dataset: Path, epochs: int) -> None:
    t = time.time()
    applio("preprocess", "--model-name", slug, "--dataset-path", str(dataset), "--sample-rate", RVC_SR,
           "--cpu-cores", "8")
    with gpu_queue.gpu_job(f"Modèle de voix chantée : {slug}"):
        free_comfyui(c.cfg.comfyui.url, need_gb=20, wait_s=60)
        asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
        applio("extract", "--model-name", slug, "--f0-method", "rmvpe", "--gpu", "0", "--sample-rate", RVC_SR,
               "--embedder-model", "contentvec")
        applio("train", "--model-name", slug, "--total-epoch", str(epochs), "--save-every-epoch", str(max(10, epochs // 4)),
               "--sample-rate", RVC_SR, "--batch-size", "8", "--gpu", "0")
    applio("index", "--model-name", slug, "--index-algorithm", "Auto")
    weights, index = rvc_model(slug)
    print(f"modèle de voix {slug} : {weights.name}, {(time.time() - t) / 60:.0f} min", flush=True)


def compose(c, pid: str, models: list[str], seed: int, cfg: float | None = None, shift: float | None = None,
            timbre: str | None = None, tags: str | None = None) -> None:
    out = song_run.folder(c, pid) / "essais"
    out.mkdir(parents=True, exist_ok=True)
    project = c.repo.get_project(pid)
    song = music.fit_bars(music.Song.model_validate_json((song_run.folder(c, pid) / "chanson.json").read_text()))
    lyrics = music.ace_lyrics(song, {})
    for model in models:
        # sampler settings other than the model's defaults (16 Dec 2026: XL SFT at CFG 7 sounded metallic)
        name = (f"{model}_s{seed}" + (f"_cfg{cfg:g}" if cfg else "") + (f"_shift{shift:g}".replace(".", "p") if shift else "")
                + (f"_voix-{timbre}" if timbre else "") + (f"_tags-{tags.split(',')[0].strip()}" if tags else ""))
        sent = tags or (heartmula_tags(song) if model.startswith("heartmula") else levo_description(song)
                        if model == "levo" else song.tags)
        graph = None
        with gpu_queue.gpu_job(f"{gpu_queue.episode_label(project)} · essai chanson {model}", pid):
            free_comfyui(c.cfg.comfyui.url, need_gb=22 if model in EXTERNAL else 20, wait_s=60)
            asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
            t = time.time()
            if model in EXTERNAL:       # no seed option in their scripts: each run is a new draw
                raw = EXTERNAL[model](song, out / f"{name}_brut", sent)
            else:
                graph = music.ace_graph(sent, lyrics, song.bpm, music.seconds(song) + music.INTRO_SLACK_S,
                                        seed=seed, prefix=f"animstudio/musique/{pid}_{model}_{seed}", model=model)
                if timbre:      # the composer sings in the character's own timbre: no separation, no conversion
                    music.with_timbre(graph, timbre_reference(c, timbre))
                if cfg:
                    graph["3"]["inputs"]["cfg"] = cfg
                if shift:
                    graph["78"]["inputs"]["shift"] = shift
                raw = music.compose(c.cfg.comfyui.url, graph, out / f"{name}_brut", timeout_s=1800)
            took = time.time() - t
        heard = clip_check.transcribe_timed([raw])[0]
        a, b = music.start_cut(heard["first"], song.bpm), music.end_cut(heard["last"], song, song_run.audio_seconds(raw))
        dst = out / f"{name}.flac"
        song_run.trim(raw, dst, a, b)
        share, missing = music.lyrics_heard(song, heard["text"])
        info = {"model": model, "seed": seed, "cfg": graph and graph["3"]["inputs"]["cfg"],
                "shift": graph and graph["78"]["inputs"]["shift"], "timbre": timbre, "tags": sent,
                "compute_s": round(took), "heard_share": share, "missing": missing,
                "first_word_s": None if heard["first"] is None else round(heard["first"] - a, 2),
                "seconds": round(b - a, 1), "heard": heard["text"], "lyrics": lyrics}
        (out / f"{name}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1))
        print(f"{model} : {took:.0f} s de calcul, paroles comprises {share:.0%}, voix à {info['first_word_s']} s, "
              f"{info['seconds']} s, manquent {len(missing)}", flush=True)


# --- voices: each character sings their own lines -----------------------------------------------------------

def separate(src: Path, work: Path) -> tuple[Path, Path]:
    subprocess.run([str(TOOLS), "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs", "-o", str(work), str(src)],
                   check=True, capture_output=True)
    d = work / "htdemucs" / src.stem
    return d / "vocals.wav", d / "no_vocals.wav"


def heard_words(wav: Path) -> list[list]:
    p = subprocess.run([str(WHISPER), "-I", str(HERE / "transcribe.py"), "--words", str(wav)],
                       capture_output=True, text=True, check=True)
    return json.loads(p.stdout)[0]["words"]


def segments(placed: list[dict], total: float) -> list[tuple[float, float, str]]:
    """The whole song shared between the singers: a change of singer halfway between two lines."""
    out, t0 = [], 0.0
    for x, nxt in zip(placed, placed[1:] + [None]):
        t1 = total if nxt is None else (x["end"] + nxt["start"]) / 2
        if nxt is not None and nxt["singer"] == x["singer"]:
            continue
        out.append((t0, t1, x["singer"]))
        t0 = t1
    return out


def convert(converter: str, src: Path, ref: Path, out_dir: Path, shift: int = 0) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    before = set(out_dir.glob("*.wav"))
    if converter == "seedvc":
        cmd = [str(SVC), "inference.py", "--source", str(src), "--target", str(ref), "--output", str(out_dir),
               "--diffusion-steps", "50", "--f0-condition", "True", "--auto-f0-adjust", "False",
               "--semi-tone-shift", str(shift), "--fp16", "True"]
        cwd = MODELS / "seed-vc"
    elif converter == "vevo2":
        cmd = [str(SVC), str(HERE / "svc" / "vevo2_run.py"), str(src), str(ref), str(out_dir)]
        cwd = MODELS / "Amphion"
    elif converter == "rvc":           # ref: the character's slug, their trained model
        weights, index = rvc_model(str(ref))
        dst = out_dir / f"{src.stem}_rvc.wav"
        cmd = [str(APPLIO / ".venv/bin/python"), "core.py", "infer", "--input-path", str(src), "--output-path", str(dst),
               "--pth-path", str(weights), "--index-path", str(index), "--pitch", str(shift), "--f0-method", "rmvpe",
               "--index-rate", "0.75", "--protect", "0.33"]
        cwd = APPLIO
    elif converter == "ying":
        cmd = [str(SVC), str(HERE / "svc" / "ying_run.py"), str(src), str(ref), str(out_dir), str(shift)]
        cwd = MODELS / "YingMusic-SVC"
    else:
        raise ValueError(converter)
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"{converter} : {p.stderr[-1500:]}")
    made = sorted(set(out_dir.glob("*.wav")) - before, key=lambda f: f.stat().st_mtime)
    if not made:
        raise RuntimeError(f"{converter} : pas de fichier ({p.stdout[-500:]})")
    return made[-1]


def sing(c, pid: str, src: Path, converters: list[str], song_json: Path | None = None) -> None:
    project = c.repo.get_project(pid)
    folder = song_run.folder(c, pid) / "essais"
    work = folder / f"travail_{src.stem}"
    work.mkdir(parents=True, exist_ok=True)
    # the lyrics the version was composed on (chanson.json changes when the lyrics are rewritten)
    song = music.Song.model_validate_json((song_json or song_run.folder(c, pid) / "chanson.json").read_text())
    names = {norm(c.library.get(m.slug).name): m.slug for m in project.cast}
    names.update({norm(c.library.get(m.slug).name.split()[0]): m.slug for m in project.cast})

    def slug_of(singer: str) -> str | None:
        return names.get(norm(singer)) or names.get(norm(singer.split()[0])) if singer.strip() else None

    print("séparation voix / musique (demucs)…", flush=True)
    vocals, band = separate(src, work)
    print("placement des lignes (Whisper)…", flush=True)
    placed = music.place_lines([(l.singer, l.text) for s in song.sections for l in s.lines], heard_words(vocals))
    total = len(read(vocals)) / SR
    parts = segments(placed, total)
    singers = sorted({slug_of(s) for _, _, s in parts} - {None})
    refs = {}
    for slug in singers:
        sample = voices.voice_sample(c.library.get(slug).voice, None)
        if sample is not None:
            refs[slug] = c.storage.path(sample.audio)
    (work / "placement.json").write_text(json.dumps({"lines": placed, "parts": parts}, ensure_ascii=False, indent=1))
    print("parties : " + ", ".join(f"{a:.1f}-{b:.1f} {s}" for a, b, s in parts), flush=True)
    orig, music_bed = read(vocals), read(band)
    n = len(orig)
    for conv in converters:
        made = {}
        with gpu_queue.gpu_job(f"{gpu_queue.episode_label(project)} · essai voix chantées {conv}", pid):
            free_comfyui(c.cfg.comfyui.url, need_gb=12, wait_s=60)
            asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
            for slug, ref in refs.items():
                t = time.time()
                try:
                    made[slug] = fit(read(convert(conv, vocals, slug if conv == "rvc" else ref, work / conv / slug)), n)
                except Exception as e:                      # noqa: BLE001 - the other models still run
                    print(f"{conv} / {slug} : échec ({e})", flush=True)
                    break
                print(f"{conv} / {slug} : {time.time() - t:.0f} s", flush=True)
        if len(made) != len(refs):
            continue
        voice = np.zeros_like(orig)
        ramp = int(FADE_S * SR)
        for a, b, singer in parts:
            slug = slug_of(singer)
            take = made[slug] if slug in made else orig     # the crowd (gang vocals) stays as composed
            i, j = int(a * SR), min(n, int(b * SR))
            w = np.ones(j - i, np.float32)
            if i > 0:
                w[:ramp] = np.linspace(0, 1, min(ramp, len(w)))
            if j < n:
                w[-ramp:] = np.linspace(1, 0, min(ramp, len(w)))
            voice[i:j] += take[i:j] * w[:, None]
        write(folder / f"{src.stem}_{conv}_voix.wav", voice)
        write(folder / f"{src.stem}_{conv}.flac", voice + fit(music_bed, n), loudness=-14)
        print(f"→ {folder / f'{src.stem}_{conv}.flac'}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("compose")
    a.add_argument("project")
    a.add_argument("--models", default="turbo,xl_turbo,xl_sft")
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--cfg", type=float, help="classifier-free guidance (default: the model's)")
    a.add_argument("--shift", type=float, help="sampling shift (default 3)")
    a.add_argument("--timbre", help="character whose real voice clips set the singing timbre")
    a.add_argument("--tags", help="style sent to the composer instead of the song's (HeartMuLa: short tags)")
    v = sub.add_parser("voices")
    v.add_argument("project")
    v.add_argument("song")
    v.add_argument("--converters", default="seedvc,ying")
    v.add_argument("--song-json", type=Path, help="lyrics of an older version (default: chanson.json)")
    t = sub.add_parser("train-voice")
    t.add_argument("slug")
    t.add_argument("dataset", type=Path, help="folder of clean voice recordings of the character")
    t.add_argument("--epochs", type=int, default=100)
    args = ap.parse_args()
    c = build_context(load_config())
    if args.cmd == "compose":
        compose(c, args.project, args.models.split(","), args.seed, args.cfg, args.shift, args.timbre, args.tags)
    elif args.cmd == "train-voice":
        train_voice(c, args.slug, args.dataset, args.epochs)
    else:
        sing(c, args.project, Path(args.song), args.converters.split(","), args.song_json)


if __name__ == "__main__":
    sys.exit(main())
