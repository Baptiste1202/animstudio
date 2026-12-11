"""The series bible: the writing rules every agent reads (news ideas, scenario, hook, breakdown), kept in one
file, serie.yaml at the project root, and edited from the app's "Série" page.

The film grammar that holds for any cartoon (framing, shot length, camera) stays in the mode
(modes/<mode>.yaml); each character's cult elements are on their sheet."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

FILE = "serie.yaml"


class Series(BaseModel):
    name: str = ""
    universe: str = ""                                       # the series in a few sentences
    satire: list[str] = Field(default_factory=list)          # what is mocked, what never is
    language: list[str] = Field(default_factory=list)        # how the characters speak
    opening: list[str] = Field(default_factory=list)         # the first seconds
    ending: list[str] = Field(default_factory=list)          # the last scene


def load_series(root: Path) -> Series:
    path = root / FILE
    if not path.is_file():
        return Series()
    return Series.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


HEADER = """# La bible de la série : les règles d'écriture que lisent tous les agents (idées d'actualité, scénario,
# accroche, découpage). Un seul endroit : modifiable dans l'application, page « Série ».
# Les règles de cinéma qui valent pour tout dessin animé (cadrage, durée des plans, caméra) restent dans
# modes/dessin_anime.yaml ; les éléments cultes de chaque personnage sont sur sa fiche (page Personnages).

"""


def save_series(root: Path, series: Series) -> Series:
    clean = Series(name=series.name.strip(), universe=series.universe.strip() + "\n",
                   **{k: [r.strip() for r in getattr(series, k) if r.strip()]
                      for k in ("satire", "language", "opening", "ending")})
    body = yaml.safe_dump(clean.model_dump(), allow_unicode=True, sort_keys=False, width=110)
    (root / FILE).write_text(HEADER + body, encoding="utf-8")
    return clean


def rules(items: list[str]) -> str:
    return "\n".join(f"- {r}" for r in items)
