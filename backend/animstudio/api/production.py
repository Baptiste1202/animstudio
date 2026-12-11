"""The app's "Fabrication" panel: runs animstudio.production.run for a project in the background (its own
process, so it survives a reload of the app), shows where it is and its log, and stops it."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.catalog import CatalogError
from animstudio.production.run import STEPS, work_dir

router = APIRouter(prefix="/api/projects/{project_id}/production", tags=["production"])


def _found(c: AppContext, project_id: str):
    """The episode's work folder if it exists (without creating it)."""
    root = c.cfg.output_dir / "episodes"
    for marker in root.glob("*/projet.json") if root.is_dir() else []:
        if json.loads(marker.read_text()).get("project") == project_id:
            return marker.parent
    return None


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def producing(c: AppContext, project_id: str) -> bool:
    """A production of this project is running (its process alive)."""
    work = _found(c, project_id)
    f = work / "production.json" if work else None
    if not f or not f.is_file():
        return False
    status = json.loads(f.read_text())
    return status.get("state") == "running" and _alive(status.get("pid"))


def check_not_producing(c: AppContext, project_id: str) -> None:
    """Adding or removing a scene renumbers the others: a running production would take a scene, or its voice
    lines, for another one."""
    if producing(c, project_id):
        raise CatalogError("une fabrication est en cours : ajouter ou supprimer une scène décalerait les suivantes "
                           "(images, voix). Arrête-la d'abord (Fabrication et export), ou attends qu'elle finisse.")


@router.get("")
def production_status(project_id: str, c: AppContext = Depends(ctx)):
    c.repo.get_project(project_id, with_scenes=False)          # 404 if unknown
    work = _found(c, project_id)
    status = json.loads((work / "production.json").read_text()) if work and (work / "production.json").is_file() else None
    if status and status["state"] == "running" and not _alive(status.get("pid")):
        status["state"] = "stopped"                         # killed without being able to say so
    log = (work / "production.log").read_text(encoding="utf-8", errors="replace").splitlines()[-80:] \
        if work and (work / "production.log").is_file() else []
    return {"steps": STEPS, "work": str(work) if work else None, "status": status, "log": log}


class Start(BaseModel):
    steps: list[str] = list(STEPS)
    scenes: list[int] = []
    retries: int = 1


@router.post("")
def start_production(project_id: str, body: Start, c: AppContext = Depends(ctx)):
    if c.cfg.mock:
        raise CatalogError("mode simulation : la fabrication utilise les vrais modèles de la tour, désactive-le")
    if unknown := [s for s in body.steps if s not in STEPS]:
        raise CatalogError(f"étapes inconnues : {', '.join(unknown)}")
    current = production_status(project_id, c)["status"]
    if current and current["state"] == "running":
        raise CatalogError("une fabrication est déjà en cours pour ce projet")
    work = work_dir(c, c.repo.get_project(project_id))
    cmd = [sys.executable, "-m", "animstudio.production.run", project_id, "--etapes", ",".join(body.steps),
           "--relancer", str(body.retries)] + (["--scenes", ",".join(map(str, body.scenes))] if body.scenes else [])
    with open(work / "production.log", "a", encoding="utf-8") as log:
        log.write(f"\n### {' '.join(cmd[1:])}\n")
        log.flush()
        subprocess.Popen(cmd, cwd=c.cfg.root, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                         env={**os.environ, "PYTHONUNBUFFERED": "1"})
    return production_status(project_id, c)


@router.post("/stop")
def stop_production(project_id: str, c: AppContext = Depends(ctx)):
    status = production_status(project_id, c)["status"]
    if not status or status["state"] != "running":
        raise CatalogError("aucune fabrication en cours")
    os.killpg(status["pid"], signal.SIGTERM)                 # the command and the programs it started
    return production_status(project_id, c)
