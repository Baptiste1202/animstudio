"""File storage behind an interface, so that S3/R2 can replace the local disk later.

Files are addressed by a *key*: a relative POSIX path inside the storage root, e.g.
"projects/prj_x/scenes/scn_y/image_v2.png". Keys never contain ".." and never start
with "/", so a key coming from the UI cannot escape the storage folder.

`public_ref` turns a key into something a remote endpoint can read:
- "data_uri": the file inlined as base64 (what IA_farm did; nothing is published);
- "tunnel": a temporary public URL served by AnimStudio behind a cloudflared tunnel
  (fallback for endpoints that refuse base64; implemented in P1 if needed).
"""

from __future__ import annotations

import base64
import mimetypes
import shutil
import subprocess
from pathlib import Path, PurePosixPath
from typing import Protocol


class StorageError(RuntimeError):
    pass


def check_key(key: str) -> str:
    p = PurePosixPath(key.replace("\\", "/"))
    if not key or p.is_absolute() or ".." in p.parts:
        raise StorageError(f"clé de fichier invalide : {key!r}")
    return p.as_posix()


class StorageProvider(Protocol):
    def path(self, key: str) -> Path: ...
    def exists(self, key: str) -> bool: ...
    def write_bytes(self, key: str, data: bytes) -> str: ...
    def read_bytes(self, key: str) -> bytes: ...
    def copy_in(self, src: Path, key: str) -> str: ...
    def delete(self, key: str) -> None: ...
    def public_ref(self, key: str, mode: str = "data_uri") -> str: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        full = (self.root / check_key(key)).resolve()
        if self.root not in full.parents and full != self.root:
            raise StorageError(f"clé hors du stockage : {key!r}")
        return full

    def exists(self, key: str) -> bool:
        return self.path(key).exists()

    def write_bytes(self, key: str, data: bytes) -> str:
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return check_key(key)

    def read_bytes(self, key: str) -> bytes:
        p = self.path(key)
        if not p.is_file():
            raise StorageError(f"fichier introuvable : {key}")
        return p.read_bytes()

    def copy_in(self, src: Path, key: str) -> str:
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, p)
        return check_key(key)

    def delete(self, key: str) -> None:
        p = self.path(key)
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()

    def key_of(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def public_ref(self, key: str, mode: str = "data_uri") -> str:
        if mode == "data_uri":
            return data_uri(self.path(key))
        if mode == "tunnel":
            raise StorageError("transport « tunnel » pas encore branché (prévu en P1 si un endpoint refuse le base64)")
        raise StorageError(f"transport inconnu : {mode}")


def data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def compact_image(src: Path, dest: Path, max_side: int = 1280) -> Path:
    """JPEG copy whose longest side is at most `max_side` (keeps the aspect ratio).
    Same approach as IA_farm: keeps base64 requests well under RunPod's 10 MB limit."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise StorageError("ffmpeg introuvable : installe FFmpeg et rouvre le terminal")
    dest.parent.mkdir(parents=True, exist_ok=True)
    scale = f"scale='if(gt(iw,ih),min({max_side},iw),-2)':'if(gt(iw,ih),-2,min({max_side},ih))'"
    proc = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(src), "-vf", scale, "-q:v", "2", str(dest)],
                          capture_output=True)
    if proc.returncode != 0:
        raise StorageError("conversion de l'image impossible : " + proc.stderr.decode("utf-8", "replace")[-300:])
    return dest
