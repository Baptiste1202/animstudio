"""Which story agent is working on which project, so that nothing else changes its scenario meanwhile.

A story step reads the project, waits minutes for the language model, then writes its result: an edit made in
between (by the author or another agent) was overwritten by the stale copy (15 Dec 2026: the author's retouched
"Candidat miroir" scenario lost twice). While an agent works, the scenario is locked: the page shows it read-only,
the server refuses to change it, and a second story run on the same project is refused.
One server process (uvicorn), so a dict in memory is enough. Re-entrant within the thread that holds it: "redo"
runs the analysis, the bible and the hooks one after the other in the same request."""

from __future__ import annotations

import threading
from contextlib import contextmanager

from animstudio.core.catalog import CatalogError

_lock = threading.Lock()
_busy: dict[str, tuple[int, list[str]]] = {}     # project id -> (holding thread, steps running, outermost first)


def busy(project_id: str) -> str | None:
    """The step an agent is running on this project (the outermost one), or None."""
    with _lock:
        held = _busy.get(project_id)
        return held[1][0] if held else None


def refuse_if_busy(project_id: str, what: str = "le scénario") -> None:
    """For a change coming from elsewhere (the page, another request) while an agent works on the project."""
    with _lock:
        held = _busy.get(project_id)
        if held and held[0] != threading.get_ident():
            raise CatalogError(f"un agent travaille sur ce projet ({held[1][0]}) : {what} ne peut pas changer "
                               "avant qu'il ait fini")


@contextmanager
def working(project_id: str, step: str):
    """Hold the project for a story step; refused while another request holds it."""
    me = threading.get_ident()
    with _lock:
        held = _busy.get(project_id)
        if held and held[0] != me:
            raise CatalogError(f"un agent travaille déjà sur ce projet ({held[1][0]}) : attends qu'il ait fini")
        if held is None:
            held = _busy[project_id] = (me, [])
        held[1].append(step)
    try:
        yield
    finally:
        with _lock:
            held = _busy.get(project_id)
            if held:
                held[1].pop()
                if not held[1]:
                    _busy.pop(project_id, None)
