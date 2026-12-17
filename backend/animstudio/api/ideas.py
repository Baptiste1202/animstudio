"""The author's episode ideas (page Idées): a sentence or two jotted down on the fly and kept, then, in one click,
the scenario agent fleshes one out (it waits its turn on the card like any agent call) and the author validates
the proposal, which creates the project, exactly as from the Actualité page.

The scenario is written in a thread of the app: the page does not wait for the card. storage/ideas/ideas.json
keeps the ideas and their proposals; an idea still "writing" when the app restarted is shown as interrupted."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.api.news import _duration, project_from_scenario
from animstudio.context import AppContext
from animstudio.core.catalog import CatalogError
from animstudio.pipeline import news

router = APIRouter(prefix="/api/ideas", tags=["ideas"])

KEY = "ideas/ideas.json"
_lock = threading.Lock()
_writing: set[str] = set()          # ideas whose scenario a thread of this app is writing


def _load(c: AppContext) -> list[dict]:
    ideas = json.loads(c.storage.read_bytes(KEY)) if c.storage.exists(KEY) else []
    for i in ideas:
        if i["state"] == "writing" and i["id"] not in _writing:
            i.update(state="failed", error="écriture interrompue (l'application a redémarré) : relance-la")
    return ideas


def _save(c: AppContext, ideas: list[dict]) -> None:
    c.storage.write_bytes(KEY, json.dumps(ideas, ensure_ascii=False, indent=2).encode("utf-8"))


def _change(c: AppContext, idea_id: str, **changes) -> dict:
    with _lock:
        ideas = _load(c)
        idea = next((i for i in ideas if i["id"] == idea_id), None)
        if idea is None:
            raise CatalogError("idée introuvable")
        idea.update(changes)
        _save(c, ideas)
        return idea


def _get(c: AppContext, idea_id: str) -> dict:
    idea = next((i for i in _load(c) if i["id"] == idea_id), None)
    if idea is None:
        raise CatalogError("idée introuvable")
    return idea


@router.get("")
def list_ideas(c: AppContext = Depends(ctx)):
    with _lock:
        return list(reversed(_load(c)))                    # newest first


class Note(BaseModel):
    text: str


@router.post("")
def add_idea(body: Note, c: AppContext = Depends(ctx)):
    if not body.text.strip():
        raise CatalogError("l'idée est vide")
    with _lock:
        ideas = _load(c)
        ideas.append({"id": uuid4().hex[:10], "text": body.text.strip(), "created": datetime.now().isoformat(timespec="seconds"),
                      "state": "new", "scenario": None, "notes": "", "error": "", "project_id": None})
        _save(c, ideas)
    return list_ideas(c)


@router.put("/{idea_id}")
def edit_idea(idea_id: str, body: Note, c: AppContext = Depends(ctx)):
    if not body.text.strip():
        raise CatalogError("l'idée est vide")
    if _get(c, idea_id)["state"] == "writing":
        raise CatalogError("le scénario de cette idée est en cours d'écriture")
    _change(c, idea_id, text=body.text.strip())
    return list_ideas(c)


@router.delete("/{idea_id}")
def delete_idea(idea_id: str, c: AppContext = Depends(ctx)):
    with _lock:
        ideas = _load(c)
        if any(i["id"] == idea_id and i["state"] == "writing" for i in ideas):
            raise CatalogError("le scénario de cette idée est en cours d'écriture : attends qu'il soit fini")
        _save(c, [i for i in ideas if i["id"] != idea_id])
    return list_ideas(c)


class Write(BaseModel):
    notes: str = ""         # the author's directions for a new version of the proposal
    stance: str = ""        # who is right in this episode (a character's slug); "": Léna, as usual


def _write(c: AppContext, idea_id: str, text: str, notes: str, stance: str = "") -> None:
    try:
        chars = c.library.list()
        idea = news.author_idea(text, chars)
        if stance and stance not in idea.characters:
            idea.characters.append(stance)          # who is right is in the episode
        sc = news.write_scenario(c.llm, c.cfg, idea, [], chars, _duration(c), notes, stance)
        _change(c, idea_id, state="proposed", scenario=sc.model_dump(), error="")
    except Exception as e:                                  # shown on the idea; the author relaunches it
        _change(c, idea_id, state="failed", error=str(e) or type(e).__name__)
    finally:
        _writing.discard(idea_id)


@router.post("/{idea_id}/scenario")
def write_scenario(idea_id: str, body: Write, c: AppContext = Depends(ctx)):
    """Starts writing the proposal (replaces the previous one); the page follows the idea's state."""
    with _lock:
        ideas = _load(c)
        idea = next((i for i in ideas if i["id"] == idea_id), None)
        if idea is None:
            raise CatalogError("idée introuvable")
        if idea["state"] == "writing":
            raise CatalogError("le scénario de cette idée est déjà en cours d'écriture")
        if idea["project_id"]:
            raise CatalogError("cette idée a déjà son projet : réécris le scénario depuis le projet")
        idea.update(state="writing", notes=body.notes.strip(), stance=body.stance, error="")
        _writing.add(idea_id)
        _save(c, ideas)
    threading.Thread(target=_write, args=(c, idea_id, idea["text"], body.notes, body.stance), daemon=True,
                     name=f"idea-{idea_id}").start()
    return list_ideas(c)


class Validate(BaseModel):
    new_characters: list[str] | None = None     # names to create; None = all those the proposal brings


@router.post("/{idea_id}/project")
def validate(idea_id: str, body: Validate, c: AppContext = Depends(ctx)):
    """The author validates the proposal: the characters it brings and the project are created."""
    idea = _get(c, idea_id)
    if idea["state"] != "proposed" or not idea["scenario"]:
        raise CatalogError("pas de scénario proposé à valider pour cette idée")
    if idea["project_id"]:
        raise CatalogError("le projet de cette idée existe déjà")
    out = project_from_scenario(c, news.ScenarioOut.model_validate(idea["scenario"]), body.new_characters,
                                tags=("idee",))
    if idea.get("stance"):                       # the later agents keep the episode's point of view
        project = c.repo.get_project(out["project_id"], with_scenes=False)
        project.stance = idea["stance"]
        c.repo.save_project(project)
    _change(c, idea_id, state="validated", project_id=out["project_id"])
    return {**out, "ideas": list_ideas(c)}
