"""Small-face repair: crop placement, mask and prompt (the detection models are not needed here)."""

import numpy as np

from animstudio.pipeline import face_fix
from animstudio.pipeline.face_fix import Face


def test_crop_stays_in_the_image_and_holds_the_head():
    f = Face(x=950, y=100, w=60, h=80, score=0.9, raw=np.zeros(15))
    left, top, side = face_fix._crop_box(f, 1072, 1920)
    assert side == int(face_fix.CROP * 80) and 0 <= left <= 1072 - side and 0 <= top
    assert left <= f.x and f.x + f.w <= left + side and top <= f.y and f.y + f.h <= top + side


def test_mask_covers_the_face_only():
    f = Face(x=100, y=100, w=60, h=80, score=0.9, raw=np.zeros(15))
    m = face_fix._mask(256, f, 30, 40)[..., 0]
    assert m[100 + 40 - 40, 100 + 30 - 30] > 0.9          # face center (crop coordinates)
    assert m[0, 0] < 0.01 and m[255, 255] < 0.01


def test_prompt_triggers_the_character_lora():
    from animstudio.providers.selfhosted import character_loras
    loras = [{"name": "Léna", "file": "lena.safetensors"}, {"name": "Macron", "file": "macron.safetensors"}]
    assert character_loras(loras, face_fix.prompt_for("Léna", 3)) == [("lena.safetensors", 1.0)]
    assert "image 2 shows Macron" in face_fix.prompt_for("Macron", 1)
