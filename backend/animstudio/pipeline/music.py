"""Music mode: the episode becomes a song, and the clip is cut on it.

16 Dec 2026, the author's wish: instead of lines said one by one (they sound cut up), the scenario's lines are sung
on one rock / metal track in the spirit of a reference song he chose (Ultra Vomit, "La Puissance du Pouvoir"), then
the images and the animations follow the music, its sung lines and its instrumental moments.

- References: storage/library/musiques/<slug>/ (musique.json: style tags, tempo; analyse.json from
  scripts/analyze_song.py; the recording itself stays on the tower). Only the style is taken, never the words,
  the melody or the voice.
- The lyricist (local LLM) turns the scenario into a song: every line of the author kept word for word and in
  order (a strong one may come back as the chorus), sections with a singer, a length in bars, and for the
  instrumental ones what the picture shows (a gag of the scenario, never an empty shot).
- ACE-Step 1.5 (ComfyUI) composes and sings it: one job per proposal, each waiting its turn on the GPU queue.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.request
from pathlib import Path

from pydantic import BaseModel, Field

from animstudio.core.config import MusicConfig
from animstudio.pipeline.clip_check import _words

SONGS = "library/musiques"
COMFY_OUT = Path.home() / "ComfyUI" / "output"
KINDS = ("intro", "couplet", "pré-refrain", "refrain", "pont", "solo", "break", "outro")


class SongLine(BaseModel):
    singer: str                      # character slug
    text: str


class SongSection(BaseModel):
    kind: str                        # one of KINDS
    bars: int                        # 4/4 bars at the song's tempo
    lines: list[SongLine] = Field(default_factory=list)       # empty: instrumental
    picture: str = ""                # what we see: for an instrumental section, the gag it stages


class Song(BaseModel):
    title: str
    tags: str                        # ACE-Step style, in English
    bpm: int
    sections: list[SongSection]
    remarks: list[str] = Field(default_factory=list)


def reference(storage_root: Path, slug: str) -> dict:
    folder = storage_root / SONGS / slug
    data = json.loads((folder / "musique.json").read_text())
    if (folder / "analyse.json").is_file():
        data["analysis"] = json.loads((folder / "analyse.json").read_text())
    return data


def references(storage_root: Path) -> list[dict]:
    return [reference(storage_root, p.parent.name) for p in sorted((storage_root / SONGS).glob("*/musique.json"))]


MAX_SONG_S = 60.0       # a song lasts a minute at most (author, 17 Dec 2026)
MAX_INSTRUMENTAL = 2    # sections without words (intro aside): the author wants few of them (17 Dec 2026)
FIRST_WORD_S = 3.0      # the first sung word within the first seconds: it holds the viewer (author, 16 Dec 2026)


BARS_PER_LINE = 2       # a sung line of up to 12 syllables in 2 bars: in one bar ACE-Step swallows or merges lines


def fit_bars(song: Song) -> Song:
    """Each sung section given 2 bars per line at least, whatever the lyricist counted: the time ACE-Step is given
    follows (16 Dec 2026: 24 lines in 35 bars, a third of them never sung, the chorus merged into nonsense)."""
    for s in song.sections:
        s.bars = max(s.bars, BARS_PER_LINE * len(s.lines))
    return song


def seconds(song: Song) -> float:
    return sum(s.bars for s in song.sections) * 4 * 60 / song.bpm


SONG_SYSTEM = """Tu es le parolier et l'arrangeur d'une série satirique en dessins animés pour TikTok (format vertical,
environ une minute). Cet épisode devient une chanson rock / métal, dans l'esprit d'un morceau de référence (énergie,
humour, refrain hymne repris en chœur), sans jamais reprendre ses paroles ni sa mélodie.

Règles :
- Les répliques du scénario sont chantées mot pour mot, dans l'ordre, par le personnage qui les dit. Tu peux
  couper une longue réplique en deux lignes chantées, jamais changer un mot, ni en ajouter, ni en enlever.
- La chanson dure une minute au plus. Si toutes les répliques n'y tiennent pas, garde celles qui racontent l'histoire
  et le gag (l'ouverture, le conflit, la chute) et laisse les autres : on retire des répliques entières, on n'en
  raccourcit jamais une, on n'en invente jamais.
- Le refrain est UNE seule réplique forte et courte du scénario (10 syllabes au plus, la plus drôle ou la plus
  absurde), reprise mot pour mot, chantée une ou deux fois de suite ; il revient deux fois dans la chanson. Jamais deux
  répliques différentes dans un refrain (le compositeur les fond en une phrase qui ne veut rien dire). Tu n'inventes
  aucune parole.
- Une ligne chantée fait au plus 12 syllabes ; une réplique plus longue se coupe en deux lignes.
- Sections : intro, couplet, pré-refrain, refrain, pont, solo, break, outro. Peu de moments sans paroles : deux
  sections instrumentales au plus dans toute la chanson (un solo, un break), jamais deux à la suite, et la chanson
  finit sur la voix (pas d'outro instrumentale). Une section instrumentale dure 2 à 4 mesures, une intro une mesure
  au plus ; chacune montre un gag visuel du scénario (picture : ce qu'on voit, concret et filmable, par
  exemple « le boulet s'écrase sur les pavés, la poussière vole ») : jamais un plan vide ou une simple réaction.
- La chanson commence par la voix : la première réplique est chantée dans les 2 à 3 premières secondes (pas
  d'intro, ou une intro d'une seule mesure). Le gag qu'aurait montré l'intro va dans un break plus loin.
- Le début accroche : les 10 premières secondes décident si on reste. La chanson s'ouvre sur sa ligne la plus forte
  (le refrain, ou la réplique la plus drôle ou la plus provocante), jamais sur une ligne qui pose le décor ; des
  lignes courtes et rapides au début (une ligne toutes les 2 mesures au plus), l'énergie pleine dès la première
  mesure, sans montée progressive. Les tags le disent au compositeur (par exemple punchy opening, full energy from
  the first bar, no build-up).
- Durée : une minute au plus, sans presser les répliques. Une section chantée compte 2 mesures
  par ligne chantée (bars = 2 × nombre de lignes), une section instrumentale 2 à 4 mesures. Ne raccourcis jamais une
  section chantée pour tenir une durée : pressées, les lignes sont avalées ou fondues par le compositeur.
- picture des sections chantées : qui chante et ce qu'il fait, en une phrase.
- tags : le style musical en anglais pour le compositeur (genre, instruments, voix, énergie), inspiré de la
  référence ; précise la voix qui chante, femme ou homme comme les personnages qui chantent (par exemple
  powerful raspy female rock vocals) ; sans nom d'artiste."""


# The episode loops (TikTok replays it, serie.yaml "La fin"): so does its song (author, 17 Dec 2026)
LOOP_SONG = ("La chanson tourne en boucle : TikTok la rejoue sans arrêt, sa fin s'enchaîne sur son début. Sa dernière "
             "ligne relance la première (une question, un défi ou une provocation à laquelle la première ligne répond, "
             "chantée par l'autre personnage si possible). Elle finit sur la voix, sans conclusion ni outro : pas de "
             "« fin », pas d'accord final tenu.")


def song_request(title: str, lines: list[dict], names: dict[str, str], ref: dict,
                 looks: dict[str, str] | None = None, loop: bool = False) -> str:
    a = ref.get("analysis", {})
    parts = [f"Épisode : {title}", "",
             f"Morceau de référence : « {ref['title']} » ({ref['artist']}), {ref.get('bpm', a.get('bpm', 120))} BPM.",
             f"Son style : {ref['style_tags']}.", f"Sa construction : {ref.get('structure_notes', '')}", "",
             "Répliques du scénario, dans l'ordre (identifiant du personnage : texte) :"]
    parts += [f"- {x['char']} ({names.get(x['char'], x['char'])}) : {x['text']}" + (f"   [à l'image : {x['action']}]"
              if x.get("action") else "") for x in lines]
    if looks:
        parts += ["", "Qui chante (la voix doit leur ressembler) :"]
        parts += [f"- {names.get(s, s)} : {looks[s]}" for s in dict.fromkeys(x["char"] for x in lines) if s in looks]
    bpm = ref.get("bpm", 120)
    line_s = BARS_PER_LINE * 4 * 60 / bpm
    parts += ["", f"Tempo de la chanson : {bpm} BPM (garde-le). À ce tempo, une ligne chantée dure {line_s:.1f} s : "
              f"{int(MAX_SONG_S / line_s)} lignes chantées au plus en tout (refrains et moments sans paroles compris, "
              f"une minute au plus)."]
    if loop:
        parts += ["", LOOP_SONG]
    return "\n".join(parts)


def song_problems(song: Song, lines: list[dict]) -> list[str]:
    """Every line sung word for word and in order (repeats allowed), nothing else sung, a sensible length."""
    problems = []
    sung = [(l.singer, _words(l.text)) for s in song.sections for l in s.lines]
    flat = [w for _, ws in sung for w in ws]
    pos = 0
    length = seconds(fit_bars(song.model_copy(deep=True)))
    line_s = BARS_PER_LINE * 4 * 60 / song.bpm
    absent = []
    for x in lines:
        want = _words(x["text"])
        # the line, possibly split over consecutive sung lines, found at or after the previous one
        found = next((i for i in range(pos, len(flat) - len(want) + 1) if flat[i:i + len(want)] == want), None)
        if found is None:
            absent.append(x["text"])
        else:
            pos = found + len(want)
    # a minute at most (author, 17 Dec 2026): whole lines may be left out, but only when there is no room for them
    if absent and length + line_s <= MAX_SONG_S:
        problems += [f"réplique absente ou modifiée (mot pour mot, dans l'ordre), alors qu'il reste de la place dans "
                     f"la minute : « {t} »" for t in absent]
    if length > MAX_SONG_S + 0.5:
        problems.append(f"chanson de {length:.0f} s : une minute au plus ; retire des répliques entières (garde "
                        "l'ouverture, le conflit et la chute), ou chante le refrain moins souvent")
    texts = {" ".join(_words(x["text"])) for x in lines}
    for singer, ws in sung:
        if ws and not any(" ".join(ws) in t for t in texts):
            problems.append(f"ligne chantée qui n'est pas une réplique du scénario : « {' '.join(ws)} »")
    for s in song.sections:
        if s.kind not in KINDS:
            problems.append(f"section inconnue : {s.kind}")
        if not s.lines and not s.picture.strip():
            problems.append(f"section instrumentale ({s.kind}) sans gag à l'image")
    if not re.search(r"\b(female|male|woman|man|women|men)\b.*\bvocals?\b|\bvocals?\b.*\b(female|male)\b", song.tags.lower()):
        problems.append("tags : précise la voix (female vocals ou male vocals, comme les personnages qui chantent)")
    lead = 0
    for s in song.sections:
        if s.lines:
            break
        lead += s.bars
    if lead * 4 * 60 / song.bpm > FIRST_WORD_S:
        problems.append(f"{lead} mesures avant la première réplique ({lead * 240 / song.bpm:.1f} s) : la voix arrive "
                        f"dans les {FIRST_WORD_S:g} premières secondes (une mesure d'intro au plus)")
    # Few moments without words (author, 17 Dec 2026): the clip has to fill each one with a shot that tells something
    bare = [s for s in song.sections if not s.lines and s.kind != "intro"]
    if len(bare) > MAX_INSTRUMENTAL:
        problems.append(f"{len(bare)} sections instrumentales : {MAX_INSTRUMENTAL} au plus (un solo, un break), les "
                        "autres moments sont chantés")
    if any(not a.lines and not b.lines for a, b in zip(song.sections, song.sections[1:])):
        problems.append("deux sections instrumentales à la suite : sépare-les par une section chantée")
    if song.sections and not song.sections[-1].lines:
        problems.append("la chanson finit sur la voix : pas d'outro instrumentale")
    if length < 20:
        problems.append(f"durée de {length:.0f} s : chante toutes les répliques du scénario")
    return problems


def write_song(llm, title: str, lines: list[dict], names: dict[str, str], ref: dict,
               project_id: str | None = None, looks: dict[str, str] | None = None, loop: bool = False) -> Song:
    def check(song: Song) -> list[str]:
        song.bpm = int(ref.get("bpm", song.bpm) or song.bpm)
        fit_bars(song)
        return song_problems(song, lines)

    def mock() -> Song:
        return Song(title=title, tags=ref["style_tags"] + ", female vocals", bpm=int(ref.get("bpm", 120)), sections=[
            SongSection(kind="intro", bars=1, picture="(simulation) le décor"),
            *[SongSection(kind="couplet", bars=2, lines=[SongLine(singer=x["char"], text=x["text"])],
                          picture=f"{x['char']} chante") for x in lines]])
    return llm.structured(output_model=Song, system=SONG_SYSTEM, user=song_request(title, lines, names, ref, looks, loop),
                          purpose="song", project_id=project_id, check=check, mock_answer=mock)


def line_heard(line: str, heard_words: list[str]) -> float:
    """Share of a sung line's words heard in order somewhere in the song's transcription."""
    want = _words(line)
    if not want:
        return 1.0
    span = len(want) + 3
    best = 0
    for i in range(max(1, len(heard_words) - len(want) + 1)):
        blocks = difflib.SequenceMatcher(None, want, heard_words[i:i + span]).get_matching_blocks()
        best = max(best, sum(b.size for b in blocks))
    return best / len(want)


def lyrics_heard(song: Song, heard: str) -> tuple[float, list[str]]:
    """How faithfully a composed version sings the lyrics (Whisper's transcription of it): the share of the
    sung lines heard, and the ones missing or garbled (under 0.6 of their words)."""
    words = _words(heard)
    lines = list(dict.fromkeys(l.text for s in song.sections for l in s.lines))
    scores = {t: line_heard(t, words) for t in lines}
    return (round(sum(scores.values()) / len(scores), 2) if scores else 0.0,
            [t for t, v in scores.items() if v < 0.6])


def ace_lyrics(song: Song, names: dict[str, str]) -> str:
    """The lyrics as ACE-Step reads them: [Section] headers, one sung line per row, [Instrumental] for the band."""
    head = {"intro": "Intro", "couplet": "Verse", "pré-refrain": "Pre-Chorus", "refrain": "Chorus", "pont": "Bridge",
            "solo": "Guitar Solo", "break": "Breakdown", "outro": "Outro"}
    out = []
    for s in song.sections:
        out.append(f"[{head.get(s.kind, s.kind.title())}]")
        out += [l.text for l in s.lines] if s.lines else ["[Instrumental]"]
        out.append("")
    return "\n".join(out).strip()


# --- HeartMuLa, the app's composer -----------------------------------------------------------------------------

# HeartMuLa reads short tags, one genre first (its training used one genre per song); long descriptions such as
# ACE-Step's are mostly ignored (17 Dec 2026: good singing in the wrong style). "metal" is said to be weak: rock is
# its closest anchor.
HEART_GENRES = (("metal", "rock"), ("punk", "rock"), ("rock", "rock"), ("hip hop", "hip-hop"), ("rap", "hip-hop"),
                ("electro", "electronic"), ("disco", "disco"), ("funk", "funk"), ("reggae", "reggae"),
                ("jazz", "jazz"), ("folk", "folk"), ("country", "country"), ("pop", "pop"))
HEART_EXTRAS = {"rock": "electric guitar,drums,energetic,powerful,rebellious,intense", "hip-hop": "drums,bass,confident"}


def heartmula_tags(song: Song) -> str:
    t = song.tags.lower()
    genre = next((g for k, g in HEART_GENRES if k in t), "pop")
    return f"{genre},{'female' if 'female' in t else 'male'},{HEART_EXTRAS.get(genre, 'energetic')}"


def heartmula_lyrics(song: Song) -> str:
    """ACE-Step's layout with HeartMuLa's section names; an instrumental section is its header alone."""
    rename = {"[Pre-Chorus]": "[Prechorus]", "[Guitar Solo]": "[Interlude]", "[Breakdown]": "[Interlude]"}
    return "\n".join(rename.get(r, r) for r in ace_lyrics(song, {}).splitlines() if r != "[Instrumental]")


def heartmula_compose(cfg: MusicConfig, song: Song, base: Path, tags: str | None = None,
                      version: str | None = None) -> Path:
    """One draw of the song (HeartMuLa has no seed: each run is a new one) in base.mp3; its inputs in base_entrees/.
    The caller holds the card (GPU queue) and has freed it."""
    work = base.parent / f"{base.name}_entrees"
    work.mkdir(parents=True, exist_ok=True)
    (work / "lyrics.txt").write_text(heartmula_lyrics(song), encoding="utf-8")
    (work / "tags.txt").write_text(tags or heartmula_tags(song), encoding="utf-8")
    dst = base.parent / f"{base.name}.mp3"
    heart = cfg.heartmula_dir
    log = work / "heartmula.log"
    with open(log, "w", encoding="utf-8") as out:
        p = subprocess.run([str(heart / ".venv/bin/python"), "examples/run_music_generation.py", "--model_path",
                            "./ckpt", "--version", version or cfg.heartmula_version, "--lyrics", str(work / "lyrics.txt"),
                            "--tags", str(work / "tags.txt"), "--save_path", str(dst),
                            # room for the song as written (a minute at most) to end on its own, never cut short
                            "--max_audio_length_ms", str(int((seconds(song) + 20) * 1000)),
                            "--lazy_load", "true"],
                           cwd=heart, stdout=out, stderr=subprocess.STDOUT)
    if p.returncode or not dst.is_file():
        tail = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
        raise RuntimeError("HeartMuLa a échoué : " + " / ".join(tail))
    return dst


# ACE-Step 1.5 models: the 2B turbo all-in-one checkpoint, or a 4B "XL" diffusion model with the turbo checkpoint's
# text encoders and VAE (turbo: 8 steps; sft: 50 steps, cleaner)
ACE_MODELS = {"turbo": (None, 8, 1.0), "xl_turbo": ("acestep_v1.5_xl_turbo_bf16.safetensors", 8, 1.0),
              "xl_sft": ("acestep_v1.5_xl_sft_bf16.safetensors", 50, 7.0)}


def ace_graph(tags: str, lyrics: str, bpm: int, seconds_: float, seed: int, prefix: str,
              keyscale: str = "C major", language: str = "fr", model: str = "turbo") -> dict:
    """ComfyUI graph of ACE-Step 1.5 (turbo: 8 steps, as tried on 16 Dec 2026 in scripts/test_ace_step.py)."""
    unet, steps, cfg = ACE_MODELS[model]
    graph = {
        "97": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "ace_step_1.5_turbo_aio.safetensors"}},
        "78": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["97", 0], "shift": 3}},
        "94": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": {
            "clip": ["97", 1], "tags": tags, "lyrics": lyrics, "seed": seed, "bpm": int(bpm), "duration": float(seconds_),
            "timesignature": "4", "language": language, "keyscale": keyscale, "generate_audio_codes": True,
            "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9, "top_k": 0, "min_p": 0.0}},
        "47": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["94", 0]}},
        "98": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": float(seconds_), "batch_size": 1}},
        "3": {"class_type": "KSampler", "inputs": {"model": ["78", 0], "positive": ["94", 0], "negative": ["47", 0],
                                                    "latent_image": ["98", 0], "seed": seed, "steps": steps, "cfg": cfg,
                                                    "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "18": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["3", 0], "vae": ["97", 2]}},
        "106": {"class_type": "SaveAudio", "inputs": {"audio": ["18", 0], "filename_prefix": prefix}},
    }
    if unet:
        graph["96"] = {"class_type": "UNETLoader", "inputs": {"unet_name": unet, "weight_dtype": "default"}}
        graph["78"]["inputs"]["model"] = ["96", 0]
    return graph


INTRO_SLACK_S = 20.0    # ACE-Step adds an intro of its own (8 to 18 s on 16 Dec 2026): extra time, cut afterwards


def start_cut(first_word_s: float | None, bpm: int) -> float:
    """Where a composed version starts in the episode: one bar before its first sung word (the end of the band's
    intro, on the beat the voice comes in on), never later than the word itself."""
    if first_word_s is None:
        return 0.0
    return round(max(0.0, first_word_s - 4 * 60 / bpm), 3)


def _norm(word: str) -> str:
    w = unicodedata.normalize("NFD", word.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in w if unicodedata.category(ch) != "Mn"))


def place_lines(lines: list[tuple[str, str]], words: list[list]) -> list[dict]:
    """Each sung line (singer, text), in the song's order, placed on Whisper's words ([word, start, end]): its
    start and end in seconds and its index in `lines`. A line Whisper does not find is left out. A shout heard
    in the band's intro ("Ouah ça !", 16 Dec 2026) is not taken for the first line."""
    heard = [_norm(w) for w, _, _ in words]
    out, pos = [], 0
    for k, (singer, text) in enumerate(lines):
        want = [w for w in map(_norm, text.split()) if w]
        if not want:
            continue
        best = None
        for i in range(pos, min(len(heard), pos + 80)):
            sm = difflib.SequenceMatcher(None, want, heard[i:i + len(want) + 2], autojunk=False)
            blocks = [b for b in sm.get_matching_blocks() if b.size]
            score = sum(b.size for b in blocks) / len(want)
            if blocks and (best is None or score - 0.004 * (i - pos) > best[0]):
                best = (score - 0.004 * (i - pos), score, i, blocks)
        if best is None or best[1] < 0.45:
            continue
        _, score, i, blocks = best
        a, b = i + blocks[0].b, i + blocks[-1].b + blocks[-1].size - 1
        out.append({"i": k, "singer": singer, "text": text, "start": words[a][1], "end": words[b][2],
                    "score": round(score, 2)})
        pos = b + 1
    return out


def sung_span(song: Song, words: list[list]) -> tuple[float | None, float | None, list[dict]]:
    """Where the song's first line starts and its last one ends (None when Whisper hears nothing), and the
    placed lines. When the first line is not found, the first word heard stands for it."""
    lines = [(l.singer, l.text) for s in song.sections for l in s.lines]
    placed = place_lines(lines, words)
    if not words:
        return None, None, placed
    first = placed[0]["start"] if placed and placed[0]["i"] == 0 else words[0][1]
    last = placed[-1]["end"] if placed and placed[-1]["i"] == len(lines) - 1 else words[-1][2]
    return first, last, placed


def end_cut(last_word_s: float | None, song: Song, total_s: float) -> float:
    """Where it ends: after its last sung word, the instrumental sections written after it and one bar to ring out
    (ACE-Step, given extra time, may play on)."""
    if last_word_s is None:
        return total_s
    tail = 0
    for s in reversed(song.sections):
        if s.lines:
            break
        tail += s.bars
    return round(min(total_s, last_word_s + (tail + 1) * 4 * 60 / song.bpm), 3)


def with_timbre(graph: dict, audio_name: str) -> dict:
    """The graph singing in the timbre of a reference voice (ACE-Step 1.5, at most 30 s are used): audio_name is a
    file in ComfyUI's input folder, encoded by the checkpoint's VAE, set on the positive conditioning."""
    graph["200"] = {"class_type": "LoadAudio", "inputs": {"audio": audio_name}}
    graph["201"] = {"class_type": "VAEEncodeAudio", "inputs": {"audio": ["200", 0], "vae": ["97", 2]}}
    graph["202"] = {"class_type": "ReferenceTimbreAudio", "inputs": {"conditioning": ["94", 0], "latent": ["201", 0]}}
    graph["3"]["inputs"]["positive"] = ["202", 0]
    return graph


def compose(comfy_url: str, graph: dict, dest: Path, timeout_s: int = 900) -> Path:
    """Runs one ACE-Step graph in ComfyUI and copies its audio to dest (the caller holds the GPU queue)."""
    req = urllib.request.Request(f"{comfy_url}/prompt", json.dumps({"prompt": graph}).encode(),
                                 {"Content-Type": "application/json"})
    pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        hist = json.loads(urllib.request.urlopen(f"{comfy_url}/history/{pid}", timeout=60).read())
        if pid in hist:
            status = hist[pid].get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError("ACE-Step : " + json.dumps(status)[:600])
            files = [f for node in hist[pid]["outputs"].values() for f in node.get("audio", [])]
            if files:
                src = COMFY_OUT / files[0]["subfolder"] / files[0]["filename"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, dest.with_suffix(src.suffix))
                return dest.with_suffix(src.suffix)
        time.sleep(2)
    raise TimeoutError("ACE-Step : pas de son au bout de 15 min")


def scenario_lines(script: str, slugs: dict[str, str]) -> list[dict]:
    """The lines of a news scenario's script ("00:05 | Plan large | action | MARINE : \"...\""), each with its
    speaker's slug (slugs: upper-case name without accents -> slug) and the action of its shot."""
    out = []
    for row in script.splitlines():
        cells = [c.strip() for c in row.split("|")]
        if len(cells) < 4:
            continue
        m = re.match(r"^([^:]+?)\s*:\s*[\"«“]\s*(.+?)\s*[\"»”]\s*$", cells[-1])
        if not m:
            continue
        who = _words(m.group(1))
        slug = next((s for name, s in slugs.items() if _words(name) == who), " ".join(who))
        out.append({"char": slug, "text": m.group(2), "action": cells[2]})
    return out
