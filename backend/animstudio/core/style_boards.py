"""Style boards: a few validated reference images per visual style.

The video models copy the style of their start image, so keeping one style across
episodes is mostly about the images. A style board (storage/library/styles/<style_id>/)
is sent to the image model with every scene, next to the character sheets, so that
the rendering does not drift from one episode to the next. Text suffixes in styles.yaml
describe the style; the board shows it.

Each image records the characters it shows (_shows.json). An image showing characters is not
sent as a style example for a scene: the image model tends to draw them again (an extra
person, or a second, slightly different version of a character of the scene).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from animstudio.core.library import IMAGE_EXTS, CharacterLibrary
from animstudio.core.storage import LocalStorage, StorageError, check_key

BOARDS = "library/styles"
SHOWS = "_shows.json"


class StyleBoards:
    def __init__(self, storage: LocalStorage):
        self.storage = storage

    def _dir(self, style_id: str) -> Path:
        return self.storage.path(f"{BOARDS}/{check_key(style_id)}")

    def key(self, style_id: str, name: str) -> str:
        return f"{BOARDS}/{check_key(style_id)}/{check_key(name)}"

    def images(self, style_id: str) -> list[str]:
        d = self._dir(style_id)
        if not d.is_dir():
            return []
        return sorted(p.name for p in d.iterdir() if p.suffix.lower() in IMAGE_EXTS)

    def keys(self, style_id: str) -> list[str]:
        return [self.key(style_id, n) for n in self.images(style_id)]

    def shows(self, style_id: str) -> dict[str, list[str]]:
        """Image name -> slugs of the characters it shows (missing: none known)."""
        p = self._dir(style_id) / SHOWS
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}

    def set_shows(self, style_id: str, name: str, characters: list[str]) -> None:
        if not self.storage.path(self.key(style_id, name)).is_file():
            raise StorageError(f"image introuvable dans la planche {style_id} : {name}")
        data = self.shows(style_id)
        data[name] = sorted(set(characters))
        if not data[name]:
            del data[name]
        d = self._dir(style_id)
        d.mkdir(parents=True, exist_ok=True)
        (d / SHOWS).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _next_name(self, style_id: str, ext: str, stem: str = "ref") -> str:
        d = self._dir(style_id)
        n = 1
        while any((d / f"{stem}_{n:02d}{e}").exists() for e in IMAGE_EXTS):
            n += 1
        return f"{stem}_{n:02d}{ext}"

    def add(self, style_id: str, filename: str, data: bytes, characters: list[str] | None = None) -> str:
        ext = Path(filename).suffix.lower()
        if ext not in IMAGE_EXTS:
            raise StorageError(f"format d'image non accepté : {ext or '(aucun)'}")
        d = self._dir(style_id)
        d.mkdir(parents=True, exist_ok=True)
        name = self._next_name(style_id, ext)
        (d / name).write_bytes(data)
        if characters:
            self.set_shows(style_id, name, characters)
        return name

    def add_from_character(self, style_id: str, library: CharacterLibrary, slug: str) -> list[str]:
        """Copy a character's reference images into the board (e.g. Léna defines the style)."""
        char = library.get(slug)
        d = self._dir(style_id)
        d.mkdir(parents=True, exist_ok=True)
        added = []
        for img in char.reference_images:
            src = self.storage.path(library.image_key(slug, img))
            name = self._next_name(style_id, src.suffix.lower(), stem=check_key(slug))
            shutil.copyfile(src, d / name)
            self.set_shows(style_id, name, [slug])
            added.append(name)
        return added

    def remove(self, style_id: str, name: str) -> None:
        p = self.storage.path(self.key(style_id, name))
        if not p.is_file():
            raise StorageError(f"image introuvable dans la planche {style_id} : {name}")
        p.unlink()
        data = self.shows(style_id)
        if data.pop(name, None) is not None:
            (self._dir(style_id) / SHOWS).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
