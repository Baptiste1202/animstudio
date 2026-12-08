"""Library of places (sets), shared by all projects.

Layout: storage/library/places/<slug>/
  place.json   the place
  images/      reference images (img_XX): a guide for the set, not a fixed backdrop; one of them may
               be the plate of a style (Place.plates): the fixed set scenes of that style are drawn into
"""

from __future__ import annotations

import shutil
from pathlib import Path

from animstudio.core.schemas import Place, slugify, utc_now
from animstudio.core.storage import LocalStorage, StorageError, check_key

PLACES = "library/places"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


class PlaceNotFound(LookupError):
    pass


class PlaceLibrary:
    def __init__(self, storage: LocalStorage):
        self.storage = storage

    def _dir(self, slug: str) -> Path:
        return self.storage.path(f"{PLACES}/{check_key(slug)}")

    def _write(self, place: Place) -> Place:
        d = self._dir(place.slug)
        (d / "images").mkdir(parents=True, exist_ok=True)
        (d / "place.json").write_text(place.model_dump_json(indent=2), encoding="utf-8")
        return place

    def list(self) -> list[Place]:
        root = self.storage.path(PLACES)
        if not root.is_dir():
            return []
        places = [Place.model_validate_json(p.read_text(encoding="utf-8")) for p in root.glob("*/place.json")]
        return sorted(places, key=lambda p: p.name.lower())

    def get(self, slug: str) -> Place:
        p = self._dir(slug) / "place.json"
        if not p.is_file():
            raise PlaceNotFound(f"lieu introuvable : {slug}")
        return Place.model_validate_json(p.read_text(encoding="utf-8"))

    def create(self, name: str, **fields) -> Place:
        base, n = slugify(name), 2
        slug = base
        while self._dir(slug).exists():
            slug, n = f"{base}-{n}", n + 1
        return self._write(Place(slug=slug, name=name.strip() or "Sans nom", **fields))

    def update(self, slug: str, changes: dict) -> Place:
        data = self.get(slug).model_dump()
        data.update({k: v for k, v in changes.items() if k in {"name", "description", "notes", "tags"}})
        data["updated_at"] = utc_now()
        return self._write(Place.model_validate(data))

    def delete(self, slug: str) -> None:
        self.get(slug)
        shutil.rmtree(self._dir(slug))

    def add_images(self, slug: str, files: list[tuple[str, bytes]]) -> Place:
        for filename, _ in files:
            if Path(filename).suffix.lower() not in IMAGE_EXTS:
                raise StorageError(f"format d'image non accepté : {Path(filename).suffix or '(aucun)'}")
        place = self.get(slug)
        images = self._dir(slug) / "images"
        images.mkdir(parents=True, exist_ok=True)
        for filename, data in files:
            ext = Path(filename).suffix.lower()
            n = 1
            while any((images / f"img_{n:02d}{e}").exists() for e in IMAGE_EXTS):
                n += 1
            (images / f"img_{n:02d}{ext}").write_bytes(data)
            place.images.append(f"img_{n:02d}{ext}")
        place.updated_at = utc_now()
        return self._write(place)

    def remove_image(self, slug: str, name: str) -> Place:
        place = self.get(slug)
        if name not in place.images:
            raise PlaceNotFound(f"image introuvable pour {slug} : {name}")
        place.images.remove(name)
        place.plates = {s: n for s, n in place.plates.items() if n != name}
        self.storage.delete(self.image_key(slug, name))
        return self._write(place)

    def set_plate(self, slug: str, style: str, name: str | None) -> Place:
        """`name` becomes the plate of `style` (None: the style has no plate any more)."""
        place = self.get(slug)
        if name is None:
            place.plates.pop(style, None)
        elif name not in place.images:
            raise PlaceNotFound(f"image introuvable pour {slug} : {name}")
        else:
            place.plates[style] = name
        place.updated_at = utc_now()
        return self._write(place)

    def image_key(self, slug: str, name: str) -> str:
        return f"{PLACES}/{check_key(slug)}/images/{check_key(name)}"
