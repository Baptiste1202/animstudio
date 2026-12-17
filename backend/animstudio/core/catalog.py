"""Editable YAML catalogs: visual styles (styles.yaml) and modes (modes/<id>.yaml)."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from animstudio.core.storage import check_key


class Style(BaseModel):
    id: str
    name: str
    image_suffix: str = ""
    video_suffix: str = ""
    # Style text for LTX-2.5: it renders literally what it reads (lighting words become harsh
    # shadows, "expressive acting" becomes grimaces), so it gets a calmer description.
    video_suffix_ltx: str = ""
    negative: str = ""
    # Photographed style (real actors, real sets): the scene prompts talk about a live-action film and
    # photos instead of an animated film and its drawing style.
    live_action: bool = False
    # Video LoRA of the style ("file.safetensors:strength"), trained on the series' own clips of that style and
    # applied to every LTX shot of it. It belongs to the style, not to the author: the app does not show it and
    # keeps it when it saves the styles.
    video_lora: str = ""


class RhythmPreset(BaseModel):
    name: str
    scene_duration_s: tuple[float, float]
    camera: str
    motion: str
    dialogues: str
    transitions: str
    music_bpm: tuple[int, int]


class HookRules(BaseModel):
    duration_s: tuple[float, float] = (3, 4)
    variants: int = 3
    rules: list[str] = Field(default_factory=list)


class RuleList(BaseModel):
    rules: list[str] = Field(default_factory=list)


class ModeDefinition(BaseModel):
    id: str
    name: str
    description: str = ""
    allowed_styles: list[str] = Field(default_factory=list)
    defaults: dict = Field(default_factory=dict)
    options: dict[str, dict[str, str]] = Field(default_factory=dict)
    rhythms: dict[str, RhythmPreset]
    hook: HookRules = Field(default_factory=HookRules)
    ending: RuleList = Field(default_factory=RuleList)
    dialogue: RuleList = Field(default_factory=RuleList)
    staging: RuleList = Field(default_factory=RuleList)      # director's rules, flexible
    video: dict = Field(default_factory=dict)
    system_prompt: str


class CatalogError(ValueError):
    pass


def styles_path(root: Path) -> Path:
    return root / "styles.yaml"


def load_styles(root: Path) -> list[Style]:
    raw = yaml.safe_load(styles_path(root).read_text(encoding="utf-8")) or {}
    return [Style.model_validate(s) for s in raw.get("styles", [])]


STYLES_HEADER = """\
# Styles visuels (modifiables depuis l'interface).
# image_suffix : ajouté à chaque prompt d'image ; video_suffix : ajouté à chaque prompt d'animation ;
# negative : envoyé seulement aux modèles qui tiennent compte d'un prompt négatif
# (sans effet sur Wan 2.2 auto-hébergé en 4 étapes LightX2V).
# Les images de référence de chaque style (planches) sont dans storage/library/styles/<id>/.
"""


def save_styles(root: Path, styles: list[Style]) -> None:
    """Rewrite styles.yaml from the UI. Comments other than the header are not kept."""
    ids = [s.id for s in styles]
    if len(ids) != len(set(ids)):
        raise CatalogError("deux styles ont le même identifiant")
    before = {s.id: s.video_lora for s in load_styles(root)} if styles_path(root).is_file() else {}
    styles = [s.model_copy(update={"video_lora": before.get(s.id, "")}) for s in styles]
    data = {"styles": [s.model_dump() for s in styles]}
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120)
    styles_path(root).write_text(STYLES_HEADER + body, encoding="utf-8")


def mode_path(root: Path, mode_id: str) -> Path:
    return root / "modes" / f"{check_key(mode_id)}.yaml"


def list_modes(root: Path) -> list[ModeDefinition]:
    return [load_mode(root, p.stem) for p in sorted((root / "modes").glob("*.yaml"))]


def _merge(base: dict, child: dict) -> dict:
    """A mode built on another (`base:`): mappings are merged, other values replaced; a key ending in "+" adds its
    list to the base's (e.g. `rules+:` adds rules to the base mode's)."""
    out = dict(base)
    for k, v in child.items():
        if k.endswith("+"):
            out[k[:-1]] = list(out.get(k[:-1], [])) + list(v)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _resolve(root: Path, data: dict, seen: tuple[str, ...] = ()) -> dict:
    base = data.pop("base", None)
    if not base:
        return data
    if base in seen:
        raise CatalogError(f"modes qui se citent en boucle : {' → '.join((*seen, base))}")
    p = mode_path(root, base)
    if not p.is_file():
        raise CatalogError(f"mode de base inconnu : {base}")
    return _merge(_resolve(root, yaml.safe_load(p.read_text(encoding="utf-8")), (*seen, base)), data)


def load_mode(root: Path, mode_id: str) -> ModeDefinition:
    p = mode_path(root, mode_id)
    if not p.is_file():
        raise CatalogError(f"mode inconnu : {mode_id}")
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    return ModeDefinition.model_validate(_resolve(root, data, (data.get("id", mode_id),)))


def save_mode_text(root: Path, mode_id: str, text: str) -> ModeDefinition:
    """Validate then save the raw YAML edited in the UI (keeps the user's comments)."""
    try:
        data = yaml.safe_load(text)
        mode = ModeDefinition.model_validate(_resolve(root, data, (data.get("id", mode_id),)))
    except Exception as e:  # yaml or pydantic error: shown to the user as is
        raise CatalogError(f"YAML invalide : {e}") from e
    if mode.id != mode_id:
        raise CatalogError("l'identifiant du mode ne peut pas changer")
    mode_path(root, mode_id).write_text(text, encoding="utf-8")
    return mode
