"""The episode's lines in the characters' voices: voix/lignes.json from the scenes, three Qwen3-TTS takes per line
cloned from the character's voice sample (sheet: voice.samples, by emotion), and the take Whisper hears saying the
line best, in voix/choix.json. A take chosen by hand stays chosen while its line does not change."""

from __future__ import annotations

import json
import subprocess
from contextlib import nullcontext
from pathlib import Path

from pydantic import BaseModel

from animstudio.core.gpu_queue import gpu_job
from animstudio.core.schemas import Project, voice_sample
from animstudio.pipeline import clip_check

QWEN = Path.home() / ".local/share/tts-tests/qwen/bin/python"
WORKER = Path(__file__).resolve().parents[3] / "workers" / "voices" / "qwen_voices.py"
SEEDS = (1, 2, 3)


def lines_of(project: Project) -> list[dict]:
    return [{"id": f"s{s.order + 1:02d}_{i}", "scene": s.order + 1, "char": d.character, "text": d.line.strip(),
             "emotion": d.emotion, **({"say": d.say.strip()} if d.say.strip() else {})} for s in project.scenes for i, d in enumerate(s.dialogues) if d.line.strip()]


def _takes(voix: Path, line_id: str) -> list[Path]:
    return sorted(voix.glob(f"{line_id}_*_qwen.wav"))


def write_lines(work: Path, project: Project) -> list[dict]:
    """lignes.json from the scenes. A line whose words or speaker changed loses its takes and its choice."""
    voix = work / "voix"
    voix.mkdir(parents=True, exist_ok=True)
    lines = lines_of(project)
    old = {x["id"]: x for x in json.loads((voix / "lignes.json").read_text())} if (voix / "lignes.json").is_file() else {}
    pick = json.loads((voix / "choix.json").read_text()) if (voix / "choix.json").is_file() else {}
    for x in lines:
        before = old.get(x["id"])
        if before and (before["text"], before["char"], before.get("say")) != (x["text"], x["char"], x.get("say")):
            for f in _takes(voix, x["id"]):
                f.unlink()
            pick.pop(x["id"], None)
    pick = {k: v for k, v in pick.items() if k in {x["id"] for x in lines}}
    (voix / "lignes.json").write_text(json.dumps(lines, indent=1, ensure_ascii=False), encoding="utf-8")
    (voix / "choix.json").write_text(json.dumps(pick, indent=1, ensure_ascii=False), encoding="utf-8")
    return lines


def run_worker(job: dict, job_file: Path, before=None) -> None:
    """Qwen3-TTS in its own venv, its output in ours (and so in the production log). before: called once the GPU
    is ours (to free it), not when the job is queued: an agent may load the LLM back while the voice waits its turn
    (15 Dec 2026: two invented voices out of memory behind a breakdown)."""
    if not QWEN.is_file():
        raise RuntimeError(f"Qwen3-TTS n'est pas installé ({QWEN})")
    job_file.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    with nullcontext() if job.get("device") == "cpu" else gpu_job("Voix (Qwen3-TTS)"):
        if before is not None and job.get("device") != "cpu":
            before()
        _run(job_file)


def _run(job_file: Path) -> None:
    p = subprocess.Popen([str(QWEN), "-I", str(WORKER), str(job_file)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    tail = []
    for line in p.stdout:                       # type: ignore[union-attr]
        if line.startswith(("prise", "voix inventée")):
            print(line.rstrip(), flush=True)
        tail = (tail + [line])[-15:]
    if p.wait() != 0:
        raise RuntimeError("Qwen3-TTS : " + "".join(tail)[-800:])


def make_takes(c, work: Path, lines: list[dict]) -> None:
    """Three takes of every line that has none yet, each in the voice of the character's sample."""
    voix = work / "voix"
    takes, missing = [], set()
    used = _samples_used(voix)
    for x in lines:
        sample = voice_sample(c.library.get(x["char"]).voice, x["emotion"])
        if sample is not None and used.get(x["id"], sample.audio) != sample.audio:
            for f in _takes(voix, x["id"]):         # the character's voice changed: its lines are said again
                f.unlink()
        if _takes(voix, x["id"]):
            used.setdefault(x["id"], sample.audio if sample else "")
            continue
        if sample is None:
            missing.add(x["char"])
            continue
        used[x["id"]] = sample.audio
        takes += [{"text": x.get("say") or x["text"], "sample": str(c.storage.path(sample.audio)), "sample_text": sample.text,
                   "seed": seed, "out": str(voix / f"{x['id']}_{seed}_qwen.wav")} for seed in SEEDS]
    if missing:
        raise RuntimeError(f"pas de voix de référence pour : {', '.join(sorted(missing))} (fiche du personnage, "
                           "page Personnages)")
    if takes:
        print(f"voix : {len(takes)} prises à dire", flush=True)
        run_worker({"takes": takes}, work / "tmp" / "voix_job.json")
    (voix / SAMPLES_USED).write_text(json.dumps(used, indent=1, ensure_ascii=False), encoding="utf-8")


SAMPLES_USED = "echantillons.json"


def _samples_used(voix: Path) -> dict[str, str]:
    """Line id -> the voice sample its takes were said with (16 Dec 2026: La Cliente's voice was replaced, and the
    takes said with the old one would have stayed, since only a line's words and speaker were compared)."""
    f = voix / SAMPLES_USED
    return json.loads(f.read_text()) if f.is_file() else {}


def forget_picks(work: Path, line_ids: list[str]) -> None:
    """These lines' takes are chosen again at pick_takes (the takes stay)."""
    f = work / "voix" / "choix.json"
    if f.is_file():
        pick = json.loads(f.read_text())
        f.write_text(json.dumps({k: v for k, v in pick.items() if k not in line_ids}, indent=1, ensure_ascii=False),
                     encoding="utf-8")


def default_recordings(c, lines: list[dict]) -> dict[str, Path]:
    """slug -> the character's default voice recording: who each take must sound like."""
    out = {}
    for char in {x["char"] for x in lines}:
        sample = voice_sample(c.library.get(char).voice, None)
        if sample is not None:
            out[char] = c.storage.path(sample.audio)
    return out


def unheard(c, lines: list[dict]) -> list[str]:
    """Names of the speaking characters whose default voice the author has not listened to and kept."""
    out = []
    for slug in dict.fromkeys(x["char"] for x in lines):
        char = c.library.get(slug)
        default = voice_sample(char.voice, None)
        if default is not None and default.audio != char.voice.heard:
            out.append(char.name)
    return out


def pick_takes(work: Path, lines: list[dict], refs: dict[str, Path] | None = None) -> dict[str, str]:
    """For each line without a chosen take: among the takes Whisper hears saying it, the one that sounds most like
    the character (refs: slug -> its default recording); the one heard best when none says it."""
    voix = work / "voix"
    pick = json.loads((voix / "choix.json").read_text()) if (voix / "choix.json").is_file() else {}
    todo = [x for x in lines if not (pick.get(x["id"]) and (voix / pick[x["id"]]).is_file())]
    path = voix / "entendu.json"
    heard_best = json.loads(path.read_text()) if path.is_file() else {}
    files = [(x, f) for x in todo for f in _takes(voix, x["id"])]
    heard = clip_check.transcribe([f for _, f in files])
    like: dict[Path, float] = {}
    for char in {x["char"] for x in todo}:
        mine = [f for y, f in files if y["char"] == char]
        if refs and char in refs:
            like.update(zip(mine, clip_check.same_speaker(refs[char], mine)))
    for x in todo:
        scored = [(clip_check.said_ratio(x, h), like.get(f, 0.0), f.name, h) for (y, f), h in zip(files, heard) if y is x]
        if not scored:
            continue
        said = [s for s in scored if s[0] >= clip_check.VOICE_MIN]
        score, sim, name, h = max(said, key=lambda s: s[1]) if said else max(scored)
        pick[x["id"]] = name
        heard_best[x["id"]] = {"said": round(score, 2), "heard": h}
        print(f"{x['id']} : {name} ({score:.2f}, voix {sim:.2f}) « {h} »", flush=True)
    (voix / "choix.json").write_text(json.dumps(pick, indent=1, ensure_ascii=False), encoding="utf-8")
    (voix / "entendu.json").write_text(json.dumps(heard_best, indent=1, ensure_ascii=False), encoding="utf-8")
    return pick


def unsaid(work: Path, lines: list[dict]) -> list[dict]:
    """The lines whose chosen take does not say them (Whisper), each with what it heard."""
    path = work / "voix" / "entendu.json"
    heard = json.loads(path.read_text()) if path.is_file() else {}
    return [{**x, "heard": heard[x["id"]]["heard"]} for x in lines
            if x["id"] in heard and heard[x["id"]]["said"] < clip_check.VOICE_MIN]


class Respelling(BaseModel):
    id: str
    say: str


class Respellings(BaseModel):
    lines: list[Respelling]


RESPELL_SYSTEM = (
    "Une voix de synthèse française (Qwen3-TTS) lit les répliques d'une série. Pour certaines, Whisper a entendu "
    "autre chose que le texte : la voix les prononce mal. Pour chacune, écris le texte à lui faire lire pour "
    "qu'elle prononce juste : les mots étrangers en orthographe phonétique française (« For sure » se lit mal, "
    "« Fore shour » se lit bien), un nom propre difficile en syllabes, un sigle en lettres. Garde tous les mots, "
    "dans l'ordre, et la ponctuation ; ne change que l'écriture des mots mal prononcés.")


def respell(llm, bad: list[dict], project_id: str | None = None) -> dict[str, str]:
    """A spelling to read each badly said line with (the line's `say`), from the local LLM."""
    user = "\n".join(f"- id {x['id']} : texte « {x['text']} »"
                      + (f", lu comme « {x['say']} »" if x.get("say") else "") + f", entendu « {x['heard']} »"
                      for x in bad)
    out = llm.structured(output_model=Respellings, system=RESPELL_SYSTEM, user=user, purpose="voice_respell",
                         project_id=project_id, mock_answer=lambda: Respellings(lines=[]))
    ids = {x["id"] for x in bad}
    old = {x["id"]: {x["text"], x.get("say", "")} for x in bad}
    return {r.id: r.say.strip() for r in out.lines if r.id in ids and r.say.strip() and r.say.strip() not in old[r.id]}


def _alive(pid: int) -> bool:
    stat = Path(f"/proc/{pid}/stat")
    try:
        return stat.read_text().split(") ", 1)[1][0] != "Z"      # a zombie has finished
    except (OSError, IndexError):
        return False


def production_running(output_dir: Path) -> bool:
    """An episode production is running (it holds the GPU for hours): the app's voice tries then go to the
    processor instead of unloading the production's models."""
    for status in (output_dir / "episodes").glob("*/production.json"):
        try:
            data = json.loads(status.read_text())
        except (OSError, ValueError):
            continue
        if data.get("state") == "running" and data.get("pid") and _alive(int(data["pid"])):
            return True
    return False
