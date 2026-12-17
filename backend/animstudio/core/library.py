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
STYLE_FILE = "library/characters_style.json"     # the style the library is shown and used in
DEFAULT_STYLE = "peinture_arcane"                # the series style before styles could be switched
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

    # --- styles -------------------------------------------------------------------------

    def active_style(self) -> str:
        p = self.storage.path(STYLE_FILE)
        return json.loads(p.read_text(encoding="utf-8"))["style"] if p.is_file() else DEFAULT_STYLE

    def set_style(self, style_id: str) -> list[Character]:
        """Show and use every character in another style: its current final images are put aside
        under the old style, those of the new style (possibly none yet) become the final images.
        One new version per character that changes; projects keep the versions they use."""
        old = self.active_style()
        if style_id != old:
            for char in self.list():
                others = {k: v for k, v in char.style_images.items() if k != style_id}
                if char.reference_images:
                    others[old] = char.reference_images
                new = char.style_images.get(style_id, [])
                if new or char.reference_images:
                    self.update(char.slug, {"reference_images": new, "style_images": others})
            self.storage.write_bytes(STYLE_FILE, json.dumps({"style": style_id}).encode("utf-8"))
        return self.list()

    # --- images -------------------------------------------------------------------------

    def add_image(self, slug: str, filename: str, data: bytes, role: str = "final") -> Character:
        return self.add_images(slug, [(filename, data)], role)

    def add_images(self, slug: str, files: list[tuple[str, bytes]], role: str = "final",
                   style: str | None = None) -> Character:
        """Add images in one new version. role "final": used as is in scenes (ref_XX);
        role "source": only used to generate final images in a style (src_XX). A final image of
        `style` other than the active one is put aside with that style."""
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
        if role == "final" and style and style != self.active_style():
            kept = {**char.style_images, style: [*char.style_images.get(style, []), *names]}
            return self.update(slug, {"style_images": kept})
        return self.update(slug, {field: [*getattr(char, field), *names]})

    def add_outfit_image(self, slug: str, outfit: str, filename: str, data: bytes, style: str) -> Character:
        """An image of the character wearing one of their costumes, in a style (out_XX), in one new version."""
        char = self.get(slug)
        if not any(o.name == outfit for o in char.wardrobe):
            raise CharacterNotFound(f"tenue introuvable pour {slug} : {outfit}")
        ext = Path(filename).suffix.lower()
        if ext not in IMAGE_EXTS:
            raise StorageError(f"format d'image non accepté : {ext or '(aucun)'}")
        images = self._dir(slug) / "images"
        images.mkdir(parents=True, exist_ok=True)
        n = 1
        while any((images / f"out_{n:02d}{e}").exists() for e in IMAGE_EXTS):
            n += 1
        name = f"out_{n:02d}{ext}"
        (images / name).write_bytes(data)
        wardrobe = [o.model_copy(update={"images": {**o.images, style: [*o.images.get(style, []), name]}})
                    if o.name == outfit else o for o in char.wardrobe]
        return self.update(slug, {"wardrobe": [o.model_dump() for o in wardrobe]})

    def remove_image(self, slug: str, name: str) -> Character:
        char = self.get(slug)
        for _, field in ROLES.values():
            if name in getattr(char, field):
                updated = self.update(slug, {field: [n for n in getattr(char, field) if n != name]})
                self.storage.delete(self.image_key(slug, name))   # history/ only lists names
                return updated
        for style, names in char.style_images.items():
            if name in names:
                updated = self.update(slug, {"style_images": {**char.style_images,
                                                              style: [n for n in names if n != name]}})
                self.storage.delete(self.image_key(slug, name))
                return updated
        if any(name in names for o in char.wardrobe for names in o.images.values()):
            wardrobe = [o.model_copy(update={"images": {s: [n for n in ns if n != name] for s, ns in o.images.items()}})
                        for o in char.wardrobe]
            updated = self.update(slug, {"wardrobe": [o.model_dump() for o in wardrobe]})
            self.storage.delete(self.image_key(slug, name))
            return updated
        raise CharacterNotFound(f"image introuvable pour {slug} : {name}")

    def make_first(self, slug: str, name: str) -> Character:
        """The main final image (sent first, it fixes the face): put it at the head of its list, the active
        style's or the one of the style it is kept aside for."""
        char = self.get(slug)
        if name in char.reference_images:
            return self.update(slug, {"reference_images": [name] + [n for n in char.reference_images if n != name]})
        for style, names in char.style_images.items():
            if name in names:
                return self.update(slug, {"style_images": {**char.style_images,
                                                           style: [name] + [n for n in names if n != name]}})
        raise CharacterNotFound(f"image introuvable pour {slug} : {name}")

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
