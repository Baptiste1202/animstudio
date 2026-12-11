"""Small faces redrawn large: a face that is small in a scene image (a two-shot, a character in the
doorway) comes out blurred or deformed, and the video model deforms it further at 704x1280. Each small
face is found (OpenCV YuNet), recognized among the scene's characters (SFace, against their reference
images), cropped, redrawn four times larger by the image model with that character's LoRA (alone in the
crop, so the provider applies it), then pasted back through a soft oval mask on the face only.

A redraw whose face moved or changed size is dropped: the original stays rather than a misplaced face.
The models (two small ONNX files from opencv_zoo, Apache 2.0) live in storage/cache/face; without them the
pass is skipped. To install them:
  curl -L -o storage/cache/face/face_detection_yunet_2023mar.onnx \
    https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
  curl -L -o storage/cache/face/face_recognition_sface_2021dec.onnx \
    https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

import numpy as np

log = logging.getLogger(__name__)

DETECTOR = "cache/face/face_detection_yunet_2023mar.onnx"
RECOGNIZER = "cache/face/face_recognition_sface_2021dec.onnx"
SMALL = 0.12          # face height / image height under which a face is redrawn
TINY = 0.025          # smaller: a texture or a far-away extra, left alone
MIN_SCORE = 0.8
SAME_PERSON = 0.30    # SFace cosine similarity from which a face is taken for a character
CROP = 3.2            # crop side, in face heights
REDRAW = 1024         # side of the redrawn crop
MAX_SHIFT = 0.18      # the redrawn face may move this much (in face heights) before it is dropped


@dataclass
class Face:
    x: float
    y: float
    w: float
    h: float
    score: float
    raw: np.ndarray       # YuNet row (box, landmarks, score), for SFace alignment

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


@lru_cache(maxsize=1)
def _models(detector: str, recognizer: str):
    import cv2
    return (cv2.FaceDetectorYN.create(detector, "", (320, 320), MIN_SCORE),
            cv2.FaceRecognizerSF.create(recognizer, ""))


def available(storage) -> bool:
    return storage.path(DETECTOR).is_file() and storage.path(RECOGNIZER).is_file()


def detect(storage, image) -> list[Face]:
    det, _ = _models(str(storage.path(DETECTOR)), str(storage.path(RECOGNIZER)))
    h, w = image.shape[:2]
    det.setInputSize((w, h))
    _, rows = det.detect(image)
    return [Face(*map(float, r[:4]), float(r[14]), r) for r in (rows if rows is not None else [])]


def _feature(storage, image, face: Face):
    _, rec = _models(str(storage.path(DETECTOR)), str(storage.path(RECOGNIZER)))
    return rec.feature(rec.alignCrop(image, face.raw))


@lru_cache(maxsize=64)
def _ref_features(storage, key: str):
    import cv2
    img = cv2.imread(str(storage.path(key)))
    if img is None:
        return None
    faces = sorted(detect(storage, img), key=lambda f: f.w * f.h, reverse=True)
    return _feature(storage, img, faces[0]) if faces else None


def identify(storage, image, face: Face, characters: dict[str, list[str]]) -> str | None:
    """The character (slug) this face belongs to: the only one in the scene, else the closest reference."""
    if len(characters) == 1:
        return next(iter(characters))
    _, rec = _models(str(storage.path(DETECTOR)), str(storage.path(RECOGNIZER)))
    feat = _feature(storage, image, face)
    best, slug_best = SAME_PERSON, None
    for slug, keys in characters.items():
        for k in keys[:4]:
            ref = _ref_features(storage, k)
            if ref is not None:
                score = float(rec.match(feat, ref, 0))      # 0: cosine similarity
                if score > best:
                    best, slug_best = score, slug
    return slug_best


def similarity(storage, image, face: Face, keys: list[str]) -> float:
    """How close this face is to a character's references (best SFace cosine similarity, -1 without any)."""
    _, rec = _models(str(storage.path(DETECTOR)), str(storage.path(RECOGNIZER)))
    feat = _feature(storage, image, face)
    scores = [float(rec.match(feat, ref, 0)) for k in keys[:4] for ref in [_ref_features(storage, k)] if ref is not None]
    return max(scores, default=-1.0)


def _crop_box(face: Face, w: int, h: int) -> tuple[int, int, int]:
    """Square crop (left, top, side) around the face and the hair, shifted to stay in the image."""
    side = int(min(w, h, max(64, CROP * face.h)))
    cx, cy = face.center
    left = int(min(max(0, cx - side / 2), w - side))
    top = int(min(max(0, cy - side * 0.45), h - side))
    return left, top, side


def _mask(side: int, face: Face, left: int, top: int):
    """Soft oval over the head (face and hair, chin to the top of the hair), in crop coordinates: a sharp face
    under blurred hair would show the seam."""
    import cv2
    m = np.zeros((side, side), np.float32)
    cx, cy = face.center
    cv2.ellipse(m, (int(cx - left), int(cy - top - face.h * 0.12)), (int(face.w * 0.85), int(face.h * 1.0)),
                0, 0, 360, 1.0, -1)
    k = max(3, int(face.h * 0.45) | 1)
    return cv2.GaussianBlur(m, (k, k), face.h * 0.15)[..., None]


def prompt_for(name: str, n_refs: int) -> str:
    refs = ", ".join(f"image {i + 2}" for i in range(n_refs - 1)) + f" and image {n_refs + 1}" if n_refs > 1 \
        else "image 2"
    return (f"Image 1 is a crop of a photograph. Redraw image 1 exactly: same framing, same head position, size and "
            f"angle, same expression, same hair, clothes, light, colors and background. Only make the face of "
            f"{name} sharp, natural and anatomically correct (well-formed, symmetric eyes with clear irises, nose, "
            f"mouth, teeth), as in a high-resolution close-up. Reference images: {refs} show{'s' if n_refs == 1 else ''} "
            f"{name}. Draw each person exactly as in the references. Photorealistic, natural skin texture, "
            f"no text.")


async def fix_small_faces(storage, provider, image_key: str, characters: dict[str, tuple[str, list[str]]],
                          style: str, seed: int = 7) -> list[str]:
    """Redraws the small faces of `image_key` in place. characters: slug -> (name, reference keys) of the
    characters drawn in the image. Returns the names of the faces redrawn."""
    import cv2
    if not characters or not available(storage):
        return []
    path = storage.path(image_key)
    image = cv2.imread(str(path))
    if image is None:
        return []
    h, w = image.shape[:2]
    faces = [f for f in detect(storage, image) if TINY <= f.h / h < SMALL]
    done = []
    for face in faces:
        slug = identify(storage, image, face, {s: keys for s, (_, keys) in characters.items()})
        if slug is None:
            continue
        name, keys = characters[slug]
        left, top, side = _crop_box(face, w, h)
        crop = image[top:top + side, left:left + side]
        src, dst = storage.path(f"tmp/face_fix/{uuid4().hex}_in.png"), f"tmp/face_fix/{uuid4().hex}_out.png"
        src.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(src), cv2.resize(crop, (REDRAW, REDRAW), interpolation=cv2.INTER_LANCZOS4))
        refs = keys[:3]
        try:
            res = await provider.generate(prompt_for(name, len(refs)), dst, references=[storage.key_of(src), *refs],
                                          size=(REDRAW, REDRAW), seed=seed, style=style)
            out = cv2.imread(str(storage.path(res.key)))
        except Exception as e:                      # noqa: BLE001 - the image stays as it was
            log.warning("face fix %s failed: %s", image_key, e)
            out = None
        finally:
            src.unlink(missing_ok=True)
            storage.path(dst).unlink(missing_ok=True)
        if out is None:
            continue
        out = cv2.resize(out, (side, side), interpolation=cv2.INTER_AREA)
        again = [f for f in detect(storage, out) if f.h > face.h * 0.5]
        cx, cy = face.center[0] - left, face.center[1] - top
        near = min(again, key=lambda f: abs(f.center[0] - cx) + abs(f.center[1] - cy), default=None)
        if near is None or abs(near.center[0] - cx) > MAX_SHIFT * face.h or abs(near.center[1] - cy) > MAX_SHIFT * face.h \
                or not 0.8 <= near.h / face.h <= 1.25:
            log.info("face fix %s: %s moved in the redraw, kept as it was", image_key, name)
            continue
        m = _mask(side, face, left, top)
        region = image[top:top + side, left:left + side].astype(np.float32)
        image[top:top + side, left:left + side] = (out.astype(np.float32) * m + region * (1 - m)).astype(np.uint8)
        done.append(name)
    if done:
        cv2.imwrite(str(path), image)
    return done
