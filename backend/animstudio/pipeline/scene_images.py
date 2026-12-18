"""Step 5: the start image of each scene (vertical 9:16), redrawn by an image-edit model from
- the final images of the characters in the scene (exact look),
- the images of the scene's place, if it comes from the library (a guide, not a fixed backdrop),
- the style board (rendering only).

The prompt states which reference is which, because edit models take one flat list of images.
A scene may also have an end image (the video's last frame): drawn the same way from its own
prompt, with the start image as first reference so that both frames belong to one shot.
No LLM call: the scene's image prompt was written by the scenario agent (and edited by the author).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from animstudio.core.catalog import Style
from animstudio.core.schemas import Character, Location, Outfit, Project, Scene

SCENE_QUALITIES = {
    "hd": ("HD vertical (1080×1920)", (1080, 1920)),
    "2k": ("2K vertical (1440×2560)", (1440, 2560)),
}
MAX_PER_CHARACTER = 2             # at least, with several characters: they share the model's slots
MAX_SINGLE_CHARACTER = 6         # a scene with one character: more views of their face (Léa, 18 Dec 2026)
MAX_PLACE = 2
MAX_STYLE = 2


@dataclass
class References:
    keys: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)      # what each image is, in the same order
    roles: list[str] = field(default_factory=list)       # "start" | "character" | "place" | "style"


@dataclass
class SceneAssets:
    """What a scene can draw on, resolved from the project (cast snapshots, places, board)."""
    characters: dict[str, tuple[Character, list[str]]]   # slug -> (character, final image keys)
    place_images: dict[str, list[str]]                   # place slug -> image keys
    board: list[str]
    style: Style
    digests: dict[str, str] = field(default_factory=dict)   # image key -> content hash (to spot duplicates)
    # Finished frames of the film showing one character (from the style board): they carry the art
    # style better than model sheets, which may be drawn in another style.
    frames: set[str] = field(default_factory=set)
    # place slug -> camera axis id -> (its plate in this style: image key, what the axis shows)
    plates: dict[str, dict[str, tuple[str, str]]] = field(default_factory=dict)
    # slug -> costume name (lower case) -> image keys of the character wearing it, in this style
    costumes: dict[str, dict[str, list[str]]] = field(default_factory=dict)


def worn(char: Character, scene: Scene, slug: str) -> Outfit | None:
    """The costume of the character's wardrobe the shot gives them (by its name or its description), else None."""
    text = scene.outfits.get(slug, "").strip().rstrip(".").lower()
    if not text:
        return None
    return next((o for o in char.wardrobe
                 if text in (o.name.strip().lower(), o.description.strip().rstrip(".").lower())), None)


def costume_keys(assets: SceneAssets, scene: Scene, slug: str) -> list[str]:
    char = assets.characters[slug][0] if slug in assets.characters else None
    item = worn(char, scene, slug) if char else None
    return assets.costumes.get(slug, {}).get(item.name.strip().lower(), [])[:1] if item else []


def scene_plate(project: Project, scene: Scene, assets: SceneAssets) -> tuple[str, str, str] | None:
    """(axis id, plate key, axis description) of the scene: its own axis, else the place's first axis
    with a plate in this style; None when the place has no plate in this style."""
    loc = scene_location(project, scene)
    views = assets.plates.get(loc.place, {}) if loc and loc.place else {}
    vid = scene.view if scene.view in views else next(iter(views), None)
    return (vid, *views[vid]) if vid else None


def scene_location(project: Project, scene: Scene) -> Location | None:
    name = scene.location.strip().lower()
    return next((loc for loc in project.bible.locations if loc.name.strip().lower() == name), None) if name else None


def pick_references(project: Project, scene: Scene, assets: SceneAssets, max_refs: int,
                    with_place: bool = True) -> References:
    """The place's plate first when it has one in this style (the scene is drawn into it), then the
    characters (those with finished frames of the film first), then the place's other images; style
    examples only when no character is drawn (characters' frames carry the style, and examples of
    another subject pull the rendering away). Trimmed to the model's limit (style first, then extra
    character views; the place keeps one slot even in a crowded scene)."""
    # a character in one of their costumes: its image is picked first (never trimmed away) but sent after their
    # photos, for the clothes only: its face is drawn by the image model, not theirs (Léa, 18 Dec 2026)
    dressed = {slug: costume_keys(assets, scene, slug) for slug in scene.characters}
    chars = [(slug, (assets.characters[slug][0], [*dressed[slug], *assets.characters[slug][1]]))
             for slug in scene.characters if slug in assets.characters]
    in_costume = {k for ks in dressed.values() for k in ks}
    chars.sort(key=lambda sc: not any(k in assets.frames for k in sc[1][1]))
    loc = scene_location(project, scene)
    found = scene_plate(project, scene, assets) if with_place else None
    plate = found[1] if found else None
    # With a plate, the place's loose images (other angles, another style) would only contradict it.
    place = [] if plate else assets.place_images.get(loc.place, []) if with_place and loc and loc.place else []
    max_refs -= 1 if plate else 0
    # The board may hold a character's own final images (Léna defines the Arcane style): sending them
    # again as "style only, do not copy the characters" contradicts the character references.
    in_scene = {assets.digests.get(k, k) for _, (_, keys) in chars for k in keys}
    board = [] if chars else [k for k in assets.board if assets.digests.get(k, k) not in in_scene]
    # Alone, a character also has their LoRA (when they have one); with others there is no LoRA (it would
    # leak onto the other faces), so the characters share every slot left after the place's.
    per_char = MAX_SINGLE_CHARACTER if len(chars) == 1 else \
        max(MAX_PER_CHARACTER, (max_refs - (1 if place else 0)) // max(1, len(chars)))
    # a character with finished frames gets one more image: their face and the film's style
    per = {slug: per_char + (1 if len(chars) > 1 and any(k in assets.frames for k in keys) else 0)
           + len(dressed.get(slug, [])) for slug, (_, keys) in chars}
    caps = {slug: min(per[slug], len(keys)) for slug, (_, keys) in chars}
    n_place, n_style = min(MAX_PLACE, len(place)), min(MAX_STYLE, len(board))
    if sum(caps.values()) + n_place + n_style > max_refs:
        # Over the model's limit (Qwen: 3): fill the slots by priority. Each character's face, then
        # one finished frame of the film for those who have one (it carries the art style and the
        # proportions: without it the model draws in its own style), then the place, then the rest.
        per, cap_place, cap_style = {slug: 0 for slug in caps}, n_place, n_style
        n_place = n_style = 0
        left = max_refs
        # The place comes first: without it, each shot invents another room.
        steps = [("<place>", 1)] + [(slug, 1) for slug in caps] \
            + [(slug, 2) for slug, (_, keys) in chars if caps[slug] >= 2 and keys[1] in assets.frames] \
            + [("<style>", 1)]
        steps += [(slug, n) for n in range(2, max(caps.values(), default=0) + 1) for slug in caps] \
            + [("<place>", n) for n in range(2, cap_place + 1)] + [("<style>", n) for n in range(2, cap_style + 1)]
        for who, n in steps:
            if not left:
                break
            if who == "<place>":
                if n <= cap_place and n_place == n - 1:
                    n_place, left = n, left - 1
            elif who == "<style>":
                if n <= cap_style and n_style == n - 1:
                    n_style, left = n, left - 1
            elif n <= caps[who] and per[who] == n - 1:
                per[who], left = n, left - 1
    refs = References()
    if plate:
        refs.keys.append(plate), refs.labels.append(loc.name), refs.roles.append("plate")
        max_refs += 1
    for slug, (char, keys) in chars:
        mine = keys[:per[slug]]
        for k in [k for k in mine if k not in in_costume] + [k for k in mine if k in in_costume]:   # faces first
            if len(refs.keys) < max_refs:
                refs.keys.append(k), refs.labels.append(char.name)
                refs.roles.append("costume" if k in in_costume else "character")
    for k in place[:n_place]:
        refs.keys.append(k), refs.labels.append(loc.name if loc else "lieu"), refs.roles.append("place")
    for k in board[:n_style]:
        refs.keys.append(k), refs.labels.append("style"), refs.roles.append("style")
    return refs


def end_frame_scene(scene: Scene, assets: SceneAssets) -> Scene:
    """The scene as seen on its last frame: the end prompt, and the cast members named in it (the
    camera may leave some characters and reveal others, e.g. someone behind a window). If the prompt
    names nobody, the scene's characters. The end image may be in another place (the street once
    the lamps are out): its own location, if set."""
    text = scene.end_image_prompt.lower()
    named = [slug for slug, (char, _) in assets.characters.items()
             if char.name.strip() and re.search(rf"(?<!\w){re.escape(char.name.strip().lower())}(?!\w)", text)]
    return scene.model_copy(update={"image_prompt": scene.end_image_prompt, "characters": named or scene.characters,
                                    "location": scene.end_location.strip() or scene.location})


def pick_end_references(project: Project, scene: Scene, assets: SceneAssets, max_refs: int,
                        start_key: str | None = None) -> tuple[Scene, References]:
    """References of the end image: the image the shot starts from first (same shot), then as for
    a start image. `start_key` defaults to the scene's start image (a chained scene passes the
    previous scene's image: its video starts where that one ends)."""
    end = end_frame_scene(scene, assets)
    start = start_key if start_key is not None else scene.image_path
    # Same place as the first frame: that frame is the set (the place images may show another
    # version of the room and pull the end image away from it).
    same_place = not scene.end_location.strip() or scene.end_location.strip().lower() == scene.location.strip().lower()
    refs = pick_references(project, end, assets, max_refs - (1 if start else 0), with_place=not (start and same_place))
    if start:
        refs.keys.insert(0, start), refs.labels.insert(0, "première image"), refs.roles.insert(0, "start")
    return end, refs


def _show(refs: References, role: str, label: str | None = None) -> str:
    """'image 3 shows' / 'images 1 and 2 show' for the references of one role (and label)."""
    idx = [i + 1 for i, (r, lab) in enumerate(zip(refs.roles, refs.labels)) if r == role and label in (None, lab)]
    if len(idx) == 1:
        return f"image {idx[0]} shows"
    return f"images {', '.join(map(str, idx[:-1]))} and {idx[-1]} show"


def build_prompt(project: Project, scene: Scene, assets: SceneAssets, refs: References) -> str:
    style = assets.style
    live = style.live_action
    if live:
        parts = ["Vertical 9:16 frame: one single shot from a live-action period film, a real photograph "
                 "(not a drawing, not a painting, not a character sheet, not a collage)."]
        if refs.keys:
            parts.append("Rendering: the character references are photos of the actors in costume. Render the whole "
                         "frame, people and setting alike, as a real photograph of real people on a real set, "
                         "whatever the rendering of the place reference.")
    else:
        parts = ["Vertical 9:16 frame: one single shot from an animated film (not a character sheet, not a collage)."]
        if refs.keys:
            parts.append("Art style: every reference image is already drawn in the art style of this film. Render the "
                         "whole frame, characters and setting alike, in exactly that style (same brushwork, linework, "
                         "shading, lighting and color treatment), never in a different illustration style.")
    parts.append(scene.image_prompt.strip().rstrip(".") + ".")
    if scene.characters:
        # Watched on a phone, in TikTok: the people must read at a glance.
        parts.append("Framed for a phone screen: the characters of the shot are large in the frame, their faces "
                     "clearly visible and lit, never lost in a crowd or tiny in a wide room; keep the bottom fifth "
                     "and the right edge of the frame free of faces (captions and TikTok buttons).")
    speakers = [assets.characters[s][0].name for s in dict.fromkeys(d.character for d in scene.dialogues)
                if s in scene.characters and s in assets.characters and not scene.lips_off]
    if speakers and "start" not in refs.roles:
        # The video starts from this frame: a closed-mouth smile stayed closed in LTX, the lips barely moved
        # (16 Dec 2026, Lisnard's scenes 2 and 22: better once redrawn mid-sentence)
        parts.append(f"{' and '.join(speakers)} {'is' if len(speakers) == 1 else 'are'} caught mid-sentence, speaking: "
                     "lips slightly parted, never a closed-mouth smile.")
    if "start" in refs.roles:
        parts.append(f"{_show(refs, 'start').capitalize()} the first frame of this same shot; draw its last frame, "
                     "after the camera move: the same room, furniture, props and background details, seen from the "
                     "same side, with the same light, colors and rendering, so that the video can move continuously "
                     "from one to the other.")
    loc = scene_location(project, scene)
    if "plate" in refs.roles:
        # The plate fixes the room, not the framing: an edit of it froze every shot in the same wide view.
        found = scene_plate(project, scene, assets)
        axis = f" ({found[2].strip().rstrip('.')})" if found and found[2].strip() else ""
        parts.append(f"{_show(refs, 'plate').capitalize()} the empty set of this film, a wide view of the room on "
                     f"this side{axis}. Shoot this shot in that same room: same walls, beams, oven, counter, shelves, "
                     "windows, door, floor, materials and light, on the same side of the room. The framing is free: "
                     "move the camera into the room, closer to the people, at the height and angle the shot needs, "
                     "and show only the part of the room behind them, never a copy of the whole wide view. The "
                     "people move freely in it at the scale of the room.")
    elif loc and loc.description:
        parts.append(f"Setting: {loc.description.strip().rstrip('.')}.")
    names = list(dict.fromkeys(lab for lab, r in zip(refs.labels, refs.roles) if r == "character"))
    if names:
        which = "; ".join(f"{_show(refs, 'character', n)} {n}" for n in names)
        parts.append(f"Reference images: {which}. Draw each of these characters exactly as in their reference images "
                     "(face, hair, eye color, skin tone, body, outfit, colors and rendering), each one appearing only "
                     "once, posed and framed for this shot. A reference may be a model sheet (several views or "
                     "expressions side by side on a plain background): it shows one single person, to be drawn once, "
                     "inside the scene, never as a sheet. Draw no other person than the ones described.")
        frames = [i + 1 for i, k in enumerate(refs.keys) if k in assets.frames]
        if frames:
            which = f"Image {frames[0]} is a finished frame of this film: it sets" if len(frames) == 1 else                 f"Images {', '.join(map(str, frames[:-1]))} and {frames[-1]} are finished frames of this film: they set"
            parts.append(f"{which} the art style of the whole image "
                         f"({'photographic' if live else 'painted'} rendering, realistic proportions, lighting). "
                         "The other references only give "
                         "each character's look (face, hair, outfit, colors): redraw every character in the style "
                         "of the finished frames, with the same proportions and level of realism, never as a "
                         "caricature or a cartoon with a big head, whatever the style of their own sheet.")
        for slug in scene.characters:
            char = assets.characters.get(slug, (None, []))[0]
            if char and char.description.strip():
                parts.append(f"{char.name} looks like this (as in the references, face first): "
                             f"{char.description.strip().rstrip('.')}.")
            item = worn(char, scene, slug) if char else None
            dress = (item.description if item and item.description.strip() else
                     scene.outfits.get(slug, "")).strip().rstrip(".")
            if char and any(r == "costume" and lab == char.name for r, lab in zip(refs.roles, refs.labels)):
                parts.append(f"{_show(refs, 'costume', char.name).capitalize()} the costume {char.name} wears in this "
                             f"shot, on a stand-in: copy from it only the clothes, materials, colors, headwear, "
                             f"hairstyle and accessories, never the face. {char.name}'s face comes only from "
                             f"{char.name}'s photos ({_show(refs, 'character', char.name)} {char.name}): the same "
                             f"face shape, eyes, nose, mouth and smile, recognizable at first sight. "
                             f"{char.name} wears: {dress}.")
            elif char and dress:            # the shot's costume wins over the reference's
                parts.append(f"In this shot {char.name} does not wear the outfit of their reference images: "
                             f"take only their face, hair and body from them. {char.name} wears: {dress}.")
            elif char and char.outfit:
                parts.append(f"{char.name} wears: {char.outfit.strip().rstrip('.')}.")
    if "place" in refs.roles:
        parts.append(f"{_show(refs, 'place').capitalize()} the place: use it as a guide for the architecture, "
                     "materials and mood, not as a fixed backdrop, and not for its drawing style ("
                     + ("show it as a real location, photographed" if live else "render it in the film's style")
                     + "). Reframe it for this shot, change the camera angle, widen the space, add or move "
                     "furniture and props as the scene needs.")
    if "style" in refs.roles:
        parts.append(f"{_show(refs, 'style').capitalize()} more examples of the art style: match their rendering, "
                     "brushwork, linework and lighting; do not copy their characters or setting.")
    if project.bible.palette:
        parts.append(f"Color palette: {', '.join(project.bible.palette)}.")
    if style.image_suffix:
        parts.append(style.image_suffix.strip().rstrip(".") + ".")
    parts.append("No text, no letters, no signs with writing, no captions, no watermark, no border.")
    return " ".join(parts)
