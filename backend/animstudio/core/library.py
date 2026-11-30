"""Global character library, shared by all projects.

Layout: storage/library/characters/<slug>/
  character.json      current version
  images/             reference images (imported or generated sheets)
  history/v<n>.json   previous versions (a project keeps the version it used)
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from animstudio.core.schemas import Character, slugify, utc_now
from animstudio.core.storage import LocalStorage, StorageError, check_key

LIBRARY = "library/characters"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
ROLES = {"final": ("ref", "reference_images"), "source": ("src", "source_images")}


class CharacterNotFound(LookupError):
    pass


class CharacterLibrary:
    def __init__(self, storage: LocalStorage):
        self.storage = storage

    def _dir(self, slug: str) -> Path:
        return self.storage.path(f"{LIBRARY}/{check_key(slug)}")

    def _json(self, slug: str) -> Path:
        return self._dir(slug) / "character.json"

    def list(self) -> list[Character]:
        root = self.storage.path(LIBRARY)
        if not root.is_dir():
            return []
        chars = [Character.model_validate_json(p.read_text(encoding="utf-8"))
                 for p in sorted(root.glob("*/character.json"))]
        return sorted(chars, key=lambda c: c.name.lower())

    def get(self, slug: str) -> Character:
        p = self._json(slug)
        if not p.is_file():
            raise CharacterNotFound(f"personnage introuvable : {slug}")
        return Character.model_validate_json(p.read_text(encoding="utf-8"))

    def unique_slug(self, name: str) -> str:
        base, n = slugify(name), 2
        slug = base
        while self._dir(slug).exists():
            slug, n = f"{base}-{n}", n + 1
        return slug

    def _write(self, char: Character) -> Character:
        d = self._dir(char.slug)
        (d / "images").mkdir(parents=True, exist_ok=True)
        self._json(char.slug).write_text(char.model_dump_json(indent=2), encoding="utf-8")
        return char

    def create(self, name: str, **fields) -> Character:
        char = Character(slug=self.unique_slug(name), name=name, **fields)
        return self._write(char)

    def update(self, slug: str, changes: dict) -> Character:
        """Apply changes and bump the version; the previous version goes to history/."""
        current = self.get(slug)
        hist = self._dir(slug) / "history"
        hist.mkdir(exist_ok=True)
        (hist / f"v{current.version}.json").write_text(current.model_dump_json(indent=2), encoding="utf-8")
        protected = {"id", "slug", "version", "created_at"}
        data = current.model_dump()
        data.update({k: v for k, v in changes.items() if k not in protected})
        data["version"] = current.version + 1
        data["updated_at"] = utc_now()
        return self._write(Character.model_validate(data))

    def duplicate(self, slug: str, new_name: str | None = None) -> Character:
        src = self.get(slug)
        name = new_name or f"{src.name} (copie)"
        new_slug = self.unique_slug(name)
        shutil.copytree(self._dir(slug) / "images", self._dir(new_slug) / "images")
        data = src.model_dump(exclude={"id", "slug", "name", "version", "created_at", "updated_at"})
        return self._write(Character(slug=new_slug, name=name, **data))

    def delete(self, slug: str) -> None:
        d = self._dir(slug)
        if not d.is_dir():
            raise CharacterNotFound(f"personnage introuvable : {slug}")
        shutil.rmtree(d)

    def add_image(self, slug: str, filename: str, data: bytes, role: str = "final") -> Character:
        return self.add_images(slug, [(filename, data)], role)

    def add_images(self, slug: str, files: list[tuple[str, bytes]], role: str = "final") -> Character:
        """Add images in one new version. role "final": used as is in scenes (ref_XX);
        role "source": only used to generate final images in a style (src_XX)."""
        if role not in ROLES:
            raise StorageError(f"rôle d'image inconnu : {role}")
        for filename, _ in files:
            ext = Path(filename).suffix.lower()
            if ext not in IMAGE_EXTS:
                raise StorageError(f"format d'image non accepté : {ext or '(aucun)'}")
        char = self.get(slug)
        images = self._dir(slug) / "images"
        images.mkdir(parents=True, exist_ok=True)
        prefix, field = ROLES[role]
        names = []
        for filename, data in files:
            ext = Path(filename).suffix.lower()
            n = 1
            while any((images / f"{prefix}_{n:02d}{e}").exists() for e in IMAGE_EXTS):
                n += 1
            name = f"{prefix}_{n:02d}{ext}"
            (images / name).write_bytes(data)
            names.append(name)
        return self.update(slug, {field: [*getattr(char, field), *names]})

    def remove_image(self, slug: str, name: str) -> Character:
        char = self.get(slug)
        for _, field in ROLES.values():
            if name in getattr(char, field):
                updated = self.update(slug, {field: [n for n in getattr(char, field) if n != name]})
                self.storage.delete(self.image_key(slug, name))   # history/ only lists names
                return updated
        raise CharacterNotFound(f"image introuvable pour {slug} : {name}")

    def make_first(self, slug: str, name: str) -> Character:
        """The main final image (sent first, it fixes the face): put it at the head of the list."""
        char = self.get(slug)
        if name not in char.reference_images:
            raise CharacterNotFound(f"image introuvable pour {slug} : {name}")
        return self.update(slug, {"reference_images": [name] + [n for n in char.reference_images if n != name]})

    def image_key(self, slug: str, name: str) -> str:
        return f"{LIBRARY}/{check_key(slug)}/images/{check_key(name)}"

    def snapshot(self, slug: str, dest_key: str) -> str:
        """Copy the current version (json + images) into a project folder; returns the key."""
        dest = self.storage.path(dest_key)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        shutil.copy2(self._json(slug), dest / "character.json")
        shutil.copytree(self._dir(slug) / "images", dest / "images")
        return dest_key

    def load_snapshot(self, dest_key: str) -> Character:
        return Character.model_validate(json.loads((self.storage.path(dest_key) / "character.json").read_text("utf-8")))
