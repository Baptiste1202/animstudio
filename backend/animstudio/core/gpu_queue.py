"""The GPU queue: one job at a time on the tower's single card, shared by the app and the episode productions
(separate processes), first come first served.

Every piece of work that needs the card (an agent's LLM call, an image, a video, a voice, a production step)
runs inside `gpu_job(label)`: it waits its turn instead of failing when the card is taken, shows in the app's
side panel, and can be cancelled while it waits. A production takes the card one shot at a time, so what the
author asks for in the meantime runs between two of its shots.

Nested calls (an image drawn inside a production's shot, the LLM called by an agent step that already holds
the card) go through: the card already belongs to them. State: storage/gpu/queue.json, guarded by a lock file.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import fcntl
import json
import os
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

POLL_S = 1.0
KEEP_FINISHED = 30
_held: contextvars.ContextVar[str | None] = contextvars.ContextVar("gpu_job", default=None)
_root: Path | None = None


class JobCancelled(ValueError):
    """The author removed the job from the queue before it started (a ValueError: shown as a plain message)."""


def configure(storage_root: Path) -> None:
    global _root
    _root = storage_root / "gpu"
    _root.mkdir(parents=True, exist_ok=True)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().split(") ", 1)[1][0] != "Z"
    except (OSError, IndexError):
        return False


@contextlib.contextmanager
def _state():
    """The queue, read and written under an exclusive lock (between processes too)."""
    if _root is None:
        raise RuntimeError("gpu_queue.configure() first")
    with open(_root / "queue.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = _root / "queue.json"
        jobs = json.loads(path.read_text()) if path.is_file() else []
        for j in jobs:                                  # a process that died without saying so
            if j["state"] in ("waiting", "running") and not _alive(j["pid"]):
                j.update(state="failed", error="programme arrêté", finished=_now())
        yield jobs
        live = [j for j in jobs if j["state"] in ("waiting", "running")]
        done = [j for j in jobs if j["state"] not in ("waiting", "running")][-KEEP_FINISHED:]
        path.write_text(json.dumps(done + live, ensure_ascii=False, indent=1))


def jobs() -> list[dict]:
    if _root is None:
        return []
    with _state() as js:
        return [dict(j) for j in js]


def cancel(job_id: str) -> bool:
    """A waiting job leaves the queue (a running one is stopped by its own button, e.g. the production's)."""
    with _state() as js:
        for j in js:
            if j["id"] == job_id and j["state"] == "waiting":
                j.update(state="cancelled", finished=_now())
                return True
    return False


def _enter(label: str, project_id: str | None) -> str:
    job_id = uuid4().hex[:10]
    with _state() as js:
        js.append({"id": job_id, "label": label, "project_id": project_id, "pid": os.getpid(), "state": "waiting",
                   "created": _now(), "started": None, "finished": None, "error": ""})
    return job_id


def _try_start(job_id: str) -> bool:
    """True when the job got the card: nothing is running and it is the first one waiting."""
    with _state() as js:
        me = next(j for j in js if j["id"] == job_id)
        if me["state"] == "cancelled":
            raise JobCancelled("retiré de la file d'attente")
        if any(j["state"] == "running" for j in js):
            return False
        first = next(j for j in js if j["state"] == "waiting")
        if first["id"] != job_id:
            return False
        me.update(state="running", started=_now())
        return True


def _leave(job_id: str, error: str = "") -> None:
    with _state() as js:
        for j in js:
            if j["id"] == job_id and j["state"] in ("waiting", "running"):
                j.update(state="failed" if error else "done", error=error[:300], finished=_now())


@contextlib.contextmanager
def gpu_job(label: str, project_id: str | None = None):
    """Wait for the card (blocking), hold it for the block. Nested: goes through."""
    if _root is None or _held.get():
        yield
        return
    job_id = _enter(label, project_id)
    try:
        while not _try_start(job_id):
            time.sleep(POLL_S)
    except BaseException as e:
        _leave(job_id, "annulé" if isinstance(e, JobCancelled) else str(e) or type(e).__name__)
        raise
    token = _held.set(job_id)
    try:
        yield
    except BaseException as e:
        _leave(job_id, str(e) or type(e).__name__)
        raise
    finally:
        _held.reset(token)
    _leave(job_id)


@contextlib.asynccontextmanager
async def gpu_job_async(label: str, project_id: str | None = None):
    """The same, for async code: waiting does not block the event loop."""
    if _root is None or _held.get():
        yield
        return
    job_id = _enter(label, project_id)
    try:
        while not await asyncio.to_thread(_try_start, job_id):
            await asyncio.sleep(POLL_S)
    except BaseException as e:
        _leave(job_id, "annulé" if isinstance(e, JobCancelled) else str(e) or type(e).__name__)
        raise
    token = _held.set(job_id)
    try:
        yield
    except BaseException as e:
        _leave(job_id, str(e) or type(e).__name__)
        raise
    finally:
        _held.reset(token)
    _leave(job_id)


def episode_label(project) -> str:
    """"Épisode 6 · Le Bug de Gaspard", or the title alone."""
    return f"Épisode {project.episode} · {project.title}" if getattr(project, "episode", None) else project.title


def holding() -> bool:
    return _held.get() is not None
