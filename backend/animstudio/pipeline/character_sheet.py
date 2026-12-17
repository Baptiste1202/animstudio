"""Redraw a character in a series style: source images (photos, other styles) + the style
board -> a final image (turnaround, portrait or expression sheet) with Seedream Edit.

No LLM call: the prompt is a template filled with the character's fields and the style's
text. Reference order matters and is stated in the prompt: first the person, then the
style images, whose faces must not leak into the result.
"""

from __future__ import annotations

from dataclasses import dataclass

from animstudio.core.catalog import Style
from animstudio.core.schemas import Character

MAX_SUBJECT_REFS = 3
MAX_STYLE_REFS = 3
SHEET_SIZE = (2560, 1440)  # 16:9, 3.7 MP: sharp enough to crop scene references and keep video quality


@dataclass(frozen=True)
class SheetView:
    label: str
    instruction: str


VIEWS = {
    "turnaround": SheetView(
        "Fiche complète (face, trois-quarts, profil, dos)",
        "Character turnaround sheet of this person: front view, three-quarter view, side profile view and back "
        "view, full body, neutral standing pose, plain warm parchment background, even soft lighting",
    ),
    "portrait": SheetView(
        "Portrait (buste de face)",
        "Head-and-shoulders portrait of this person, facing the camera, neutral expression, dark warm background, "
        "dramatic rim light",
    ),
    "costume": SheetView(
        "Tenue (en pied)",
        "Full-body image of this person standing, three-quarter view toward the camera, relaxed natural pose, arms "
        "loose, plain light grey background, soft even light, the whole outfit visible from head to toe, the face "
        "clearly visible and lit",
    ),
    "expressions": SheetView(
        "Planche d'expressions (8 visages)",
        "Expression sheet of this person: eight head-and-shoulders drawings in two rows (neutral, skeptical, angry "
        "shouting, laughing, winking, surprised, worried, sad), plain warm parchment background",
    ),
}


def pick_references(char: Character, char_keys: dict[str, str], board_keys: list[str]) -> tuple[list[str], list[str]]:
    """Subject references (source images first, else the final images) and style references."""
    subject_names = char.source_images or char.reference_images
    subject = [char_keys[n] for n in subject_names[:MAX_SUBJECT_REFS]]
    return subject, board_keys[:MAX_STYLE_REFS]


def build_prompt(char: Character, style: Style, view: str, n_subject: int, n_style: int) -> str:
    v = VIEWS[view]
    parts = [f"{v.instruction}."]
    if n_style and not n_subject:
        parts.append(f"The {n_style} reference image(s) only show the art style: draw in exactly that style, without "
                     "copying the face, hair, clothes or gender of the people in them.")
    elif n_style:
        parts.append(
            f"The first {n_subject} reference image(s) show the person to draw; the last {n_style} reference "
            "image(s) only show the art style. Redraw the person in exactly that art style (same rendering, "
            "brushwork, linework, lighting and palette). Do not copy the face, hair, clothes or gender of the "
            "people in the style images."
        )
    elif n_subject:
        parts.append("The reference image(s) show the person to draw.")
    if not n_subject:   # an invented character with no image yet (15 Dec 2026): drawn from its notes alone
        parts.append("An invented character, drawn from the notes below: an ordinary, believable face, not a "
                     "celebrity.")
        parts.append("Photorealistic: a real face, natural skin." if style.live_action else
                     "Stylized animated-film character, clearly non-photorealistic.")
    keep = ("Keep the person instantly recognizable: face shape, hairline and hairstyle, eyes, eyebrows, nose, mouth "
            "and smile, age.")
    # A live-action style (realiste_1789) keeps the real face as photographed: asking for a caricature there made
    # cartoon faces (Sébastien Lecornu's sheet, 11 Dec 2026)
    if n_subject:
        parts.append(f"{keep} Photorealistic: the same real face as in the photos, natural skin, same person in every "
                     "view." if style.live_action else
                     f"{keep} Stylized animated-film caricature, clearly non-photorealistic, same person in every view.")
    if char.description:
        parts.append(f"Character notes: {char.description}")
    if char.outfit:
        parts.append(f"Dress the person in this outfit, replacing the clothes seen in the reference images: "
                     f"{char.outfit}." if n_subject else f"Outfit: {char.outfit}.")
    if style.image_suffix:
        parts.append(style.image_suffix + ".")
    parts.append("No text, no labels, no watermark, no border.")
    return " ".join(parts)
