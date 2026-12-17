"""News agent endpoints: read yesterday's headlines and propose ideas, write the scenario of one idea,
then (only when the author asks) create the missing characters and the project.

Each run is kept in storage/news/<day>.json (day = yesterday), so the page shows it again later."""

from __future__ import annotations

import json
from datetime import date, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.api.projects import CastAdd, ProjectCreate, add_cast, create_project
from animstudio.context import AppContext
from animstudio.core.budget import BudgetCheck, ConfirmationRequired
from animstudio.core.catalog import CatalogError, load_mode
from animstudio.core import story_lock
from animstudio.core.schemas import Voice, keep_script
from animstudio.pipeline import news

router = APIRouter(prefix="/api/news", tags=["news"])


def _key(day: str) -> str:
    date.fromisoformat(day)               # no path tricks: a real date or a 422-like error below
    return f"news/{day}.json"


def _load(c: AppContext, day: str) -> dict:
    try:
        key = _key(day)
    except ValueError:
        raise CatalogError(f"date invalide : {day}") from None
    if not c.storage.exists(key):
        raise CatalogError(f"aucune revue de presse pour le {day}")
    return json.loads(c.storage.read_bytes(key))


def _save(c: AppContext, run: dict) -> dict:
    c.storage.write_bytes(_key(run["day"]), json.dumps(run, ensure_ascii=False, indent=2, default=str).encode("utf-8"))
    return run


def _confirm(c: AppContext, step: str, confirmed: bool) -> None:
    """A paid LLM (Claude) asks for a confirmation above the usual threshold; the local one is free."""
    usd = news.estimate_usd(c.cfg, step)
    if usd > c.cfg.budget.confirm_above_usd and not confirmed:
        raise ConfirmationRequired(BudgetCheck(usd, 0.0, 0.0, True, False, f"Cette action coûte environ {usd:.2f} $."))


def _idea(run: dict, index: int) -> news.IdeaOut:
    if not 0 <= index < len(run["ideas"]):
        raise CatalogError(f"idée inconnue : {index + 1}")
    return news.IdeaOut.model_validate(run["ideas"][index])


def _duration(c: AppContext) -> int:
    return int(load_mode(c.root, "dessin_anime").defaults.get("target_duration_s", 60))


class Run(BaseModel):
    confirmed: bool = False
    notes: str = ""         # the author's directions for this version of the scenario (rewrite from the project)


@router.get("/latest")
def latest(c: AppContext = Depends(ctx)):
    folder = c.storage.path("news")
    files = sorted(folder.glob("*.json")) if folder.is_dir() else []
    return {"run": json.loads(files[-1].read_text(encoding="utf-8")) if files else None,
            "feeds": [f.name for f in c.cfg.news.feeds], "mock": c.cfg.mock}


@router.post("/ideas")
def ideas(body: Run, c: AppContext = Depends(ctx)):
    """Read the feeds (since yesterday 00:00) and propose three episode ideas. Replaces yesterday's run."""
    _confirm(c, "news_ideas", body.confirmed)
    today = datetime.now(news.PARIS).date()
    if c.cfg.mock:
        headlines, failed, excluded = news.sample_headlines(today), [], 0
    else:
        headlines, failed, excluded = news.fetch_headlines(c.cfg, today)
    if not headlines:
        raise CatalogError("aucun titre lu dans les flux d'actualité" + (f" ({'; '.join(failed)})" if failed else ""))
    chars = c.library.list()
    found = news.propose_ideas(c.llm, c.cfg, headlines, chars)
    return _save(c, {"day": str(news.window_start(today).date()), "fetched_at": datetime.now(news.PARIS).isoformat(),
                     "mock": c.cfg.mock, "failed": failed, "excluded": excluded,
                     "headlines": [h.model_dump(mode="json") for h in headlines],
                     "ideas": [i.model_dump() for i in found], "scenarios": {}, "projects": {}})


@router.post("/{day}/ideas/{index}/scenario")
def scenario(day: str, index: int, body: Run, c: AppContext = Depends(ctx)):
    """Write the pseudo-script of one idea (replaces the previous one for this idea)."""
    run = _load(c, day)
    idea = _idea(run, index)
    _confirm(c, "news_scenario", body.confirmed)
    headlines = [news.Headline.model_validate(h) for h in run["headlines"]]
    out = news.write_scenario(c.llm, c.cfg, idea, headlines, c.library.list(), _duration(c), body.notes)
    run["scenarios"][str(index)] = out.model_dump()
    return _save(c, run)


class MakeProject(BaseModel):
    new_characters: list[str] | None = None     # names to create; None = all those the scenario proposes


@router.post("/{day}/ideas/{index}/project")
def make_project(day: str, index: int, body: MakeProject, c: AppContext = Depends(ctx)):
    """Create the new characters (without images: to make in the Characters page) and the project,
    with the scenario as its pseudo-script and the whole cast."""
    run = _load(c, day)
    _idea(run, index)
    raw = run["scenarios"].get(str(index))
    if raw is None:
        raise CatalogError("écris d'abord le scénario de cette idée")
    out = project_from_scenario(c, news.ScenarioOut.model_validate(raw), body.new_characters)
    run["projects"][str(index)] = out["project_id"]
    _save(c, run)
    return out


def project_from_scenario(c: AppContext, sc: news.ScenarioOut, new_characters: list[str] | None,
                          tags: tuple[str, ...] = ("actu",)) -> dict:
    """The new characters (all, or those named; without images) and the project with the scenario as its
    pseudo-script and the whole cast. Shared with the author's ideas (page Idées)."""
    wanted = None if new_characters is None else {n.strip().lower() for n in new_characters}
    created = []
    for n in sc.new_characters:
        if wanted is not None and n.name.lower() not in wanted:
            continue
        char = c.library.create(n.name.strip(), description=n.description, outfit=n.outfit, personality=n.personality,
                                voice=Voice(language="fr-FR", notes=n.voice_notes), tags=list(tags), source="generated")
        created.append({"slug": char.slug, "name": char.name, "role": n.role})
    project = create_project(ProjectCreate(title=sc.title, script=sc.script), c)
    for m in [*sc.cast, *created]:
        slug, role = (m.slug, m.role) if isinstance(m, news.CastOut) else (m["slug"], m["role"])
        add_cast(project["id"], CastAdd(slug=slug, role=role), c)
    return {"project_id": project["id"], "created_characters": created}


# --- a project made from an idea: its scenario written again from the project page --------------------------

def _origin(c: AppContext, project_id: str) -> tuple[dict, int] | None:
    """The news run and the idea a project was made from, if any (latest run first)."""
    folder = c.storage.path("news")
    for f in sorted(folder.glob("*.json"), reverse=True) if folder.is_dir() else []:
        run = json.loads(f.read_text(encoding="utf-8"))
        for index, pid in run.get("projects", {}).items():
            if pid == project_id:
                return run, int(index)
    return None


@router.get("/origin/{project_id}")
def origin(project_id: str, c: AppContext = Depends(ctx)):
    found = _origin(c, project_id)
    if found is None:
        return None
    run, index = found
    return {"day": run["day"], "index": index, "title": run["ideas"][index]["title"]}


@router.post("/origin/{project_id}/scenario")
def rewrite_for_project(project_id: str, body: Run, c: AppContext = Depends(ctx)):
    """The news agent writes the idea's scenario again and it becomes the project's pseudo-script (the story
    steps are then to run again: the analysis shows it is out of date)."""
    found = _origin(c, project_id)
    if found is None:
        raise CatalogError("ce projet ne vient pas d'une idée de la page Actualité")
    run, index = found
    with story_lock.working(project_id, "nouveau scénario"):
        scenario(run["day"], index, body, c)
        sc = _load(c, run["day"])["scenarios"][str(index)]
        project = c.repo.get_project(project_id, with_scenes=False)
        keep_script(project, sc["script"], "avant la réécriture par l'agent d'actualité")
        c.repo.save_project(project)
    return {"script": sc["script"], "title": sc["title"], "logline": sc["logline"]}
