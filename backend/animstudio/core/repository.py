"""Read and write projects and scenes (Pydantic <-> SQLite rows)."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from animstudio.core.db import ProjectRow, SceneRow
from animstudio.core.schemas import Project, Scene, Status, slugify, utc_now


class NotFound(LookupError):
    pass


class HookSceneProtected(ValueError):
    """The hook scene can be edited but never deleted."""


class Repository:
    def __init__(self, sessions: sessionmaker):
        self.sessions = sessions

    # --- projects ---

    def list_projects(self) -> list[Project]:
        with self.sessions() as s:
            rows = s.scalars(select(ProjectRow).order_by(ProjectRow.updated_at.desc())).all()
            return [Project.model_validate(r.data) for r in rows]

    def get_project(self, project_id: str, with_scenes: bool = True) -> Project:
        with self.sessions() as s:
            row = s.get(ProjectRow, project_id)
            if row is None:
                raise NotFound(f"projet introuvable : {project_id}")
            project = Project.model_validate(row.data)
        if with_scenes:
            project.scenes = self.list_scenes(project_id)
        return project

    def unique_slug(self, title: str, exclude_id: str | None = None) -> str:
        base = slugify(title)
        with self.sessions() as s:
            taken = {
                slug for (slug, pid) in s.execute(select(ProjectRow.slug, ProjectRow.id)).all()
                if pid != exclude_id
            }
        slug, n = base, 2
        while slug in taken:
            slug, n = f"{base}-{n}", n + 1
        return slug

    def save_project(self, project: Project) -> Project:
        """Upsert the project document. Scenes are saved separately (save_scene)."""
        project.updated_at = utc_now()
        data = project.model_dump(mode="json", exclude={"scenes"})
        with self.sessions() as s, s.begin():
            row = s.get(ProjectRow, project.id)
            if row is None:
                s.add(ProjectRow(id=project.id, slug=project.slug, title=project.title, data=data,
                                 created_at=project.created_at, updated_at=project.updated_at))
            else:
                row.slug, row.title, row.data, row.updated_at = project.slug, project.title, data, project.updated_at
        return project

    def delete_project(self, project_id: str) -> None:
        with self.sessions() as s, s.begin():
            s.execute(delete(SceneRow).where(SceneRow.project_id == project_id))
            s.execute(delete(ProjectRow).where(ProjectRow.id == project_id))

    # --- scenes ---

    def list_scenes(self, project_id: str) -> list[Scene]:
        with self.sessions() as s:
            rows = s.scalars(
                select(SceneRow).where(SceneRow.project_id == project_id).order_by(SceneRow.order)
            ).all()
            scenes = [Scene.model_validate(r.data) for r in rows]
        return with_timecodes(scenes)

    def get_scene(self, scene_id: str) -> Scene:
        with self.sessions() as s:
            row = s.get(SceneRow, scene_id)
            if row is None:
                raise NotFound(f"scène introuvable : {scene_id}")
            return Scene.model_validate(row.data)

    def save_scene(self, scene: Scene) -> Scene:
        data = scene.model_dump(mode="json")
        with self.sessions() as s, s.begin():
            row = s.get(SceneRow, scene.id)
            if row is None:
                s.add(SceneRow(id=scene.id, project_id=scene.project_id, order=scene.order, data=data))
            else:
                row.order, row.data, row.updated_at = scene.order, data, utc_now()
        return scene

    def delete_scene(self, scene_id: str) -> None:
        scene = self.get_scene(scene_id)
        if scene.is_hook:
            raise HookSceneProtected("la scène d'accroche ne peut pas être supprimée (seulement modifiée)")
        with self.sessions() as s, s.begin():
            s.execute(delete(SceneRow).where(SceneRow.id == scene_id))
        self.renumber(scene.project_id)

    def reset_running(self) -> int:
        """Generations do not survive a server restart: mark the ones left running as failed."""
        n = 0
        with self.sessions() as s:
            rows = s.scalars(select(SceneRow)).all()
            stuck = [Scene.model_validate(r.data) for r in rows
                     if "running" in (r.data.get("image_status"), r.data.get("video_status"),
                                      r.data.get("end_image_status"))]
        message = "interrompu (serveur redémarré) : relance la génération"
        for sc in stuck:
            if sc.image_status == Status.RUNNING:
                sc.image_status, sc.image_error = Status.FAILED, message
            if sc.end_image_status == Status.RUNNING:
                sc.end_image_status, sc.end_image_error = Status.FAILED, message
            if sc.video_status == Status.RUNNING:
                sc.video_status, sc.video_error = Status.FAILED, message
            self.save_scene(sc)
            n += 1
        return n

    def replace_scenes(self, project_id: str, scenes: list[Scene]) -> list[Scene]:
        """Drop every scene of the project and store the new breakdown."""
        with self.sessions() as s, s.begin():
            s.execute(delete(SceneRow).where(SceneRow.project_id == project_id))
        for sc in scenes:
            self.save_scene(sc)
        return self.renumber(project_id)

    def renumber(self, project_id: str) -> list[Scene]:
        """Make orders contiguous (hook first) and recompute timecodes."""
        scenes = sorted(self.list_scenes(project_id), key=lambda sc: (not sc.is_hook, sc.order))
        for i, sc in enumerate(scenes):
            sc.order = i
        for sc in with_timecodes(scenes):
            self.save_scene(sc)
        return scenes


def with_timecodes(scenes: list[Scene]) -> list[Scene]:
    """Each scene starts where the one before ends; the first keeps its start (a music clip that starts at 0:23.8,
    after the song's intro, 17 Dec 2026: a duration edited sent every shot 24 s early on the song)."""
    ordered = sorted(scenes, key=lambda x: x.order)
    t = ordered[0].start_s if ordered and ordered[0].start_s > 0 else 0.0
    for sc in ordered:
        sc.start_s = round(t, 3)
        t += sc.duration_s
    return scenes
