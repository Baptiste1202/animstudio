"""The series bible: the writing rules every agent reads (news ideas, scenario, hook, breakdown), kept in one
file, serie.yaml at the project root, and edited from the app's "Série" page.

The film grammar that holds for any cartoon (framing, shot length, camera) stays in the mode
(modes/<mode>.yaml); each character's cult elements are on their sheet."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

FILE = "serie.yaml"


class Series(BaseModel):
    name: str = ""
    universe: str = ""                                       # the series in a few sentences
    subject: list[str] = Field(default_factory=list)         # what makes a subject: one everyday situation, one joke
    satire: list[str] = Field(default_factory=list)          # what is mocked, what never is
    language: list[str] = Field(default_factory=list)        # how the characters speak
    opening: list[str] = Field(default_factory=list)         # the first seconds
    rhythm: list[str] = Field(default_factory=list)          # the run of the episode, second by second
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


# the section comments of the hand-written file, kept when the app saves it
SECTIONS = {"subject": "Le sujet", "satire": "Ce dont on se moque, et ce qu'on ne fait jamais",
            "language": "Comment on parle", "opening": "Les 3 premières secondes",
            "rhythm": "Le déroulé de l'épisode", "ending": "La fin"}


ADDED = {"subject", "rhythm"}           # sections added on 17 Dec 2026 (retention analysis)


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)        # a JSON string is a valid YAML double-quoted scalar


def dump(series: Series) -> str:
    """The file as one would write it by hand: the universe as a block (its line breaks kept), one quoted rule per
    line, each section under its comment. yaml.safe_dump would drop the comments and fold the universe."""
    try:
        plain = yaml.safe_load(f"name: {series.name}") == {"name": series.name}
    except yaml.YAMLError:
        plain = False
    out = [f"name: {series.name if plain else _quoted(series.name)}", "", "universe: |"]
    out += [f"  {line}".rstrip() for line in series.universe.rstrip("\n").split("\n")]
    for key, title in SECTIONS.items():
        items = getattr(series, key)
        if not items and key in ADDED:
            continue                    # a section added since the file was written by hand: left out while empty
        out += ["", f"# {title}", f"{key}:" if items else f"{key}: []"] + [f"  - {_quoted(r)}" for r in items]
    return HEADER + "\n".join(out) + "\n"


def save_series(root: Path, series: Series) -> Series:
    clean = Series(name=series.name.strip(),
                   universe="\n".join(line.rstrip() for line in series.universe.strip().split("\n")) + "\n",
                   **{k: [r.strip() for r in getattr(series, k) if r.strip()]
                      for k in SECTIONS})
    (root / FILE).write_text(dump(clean), encoding="utf-8")
    return clean


def rules(items: list[str]) -> str:
    return "\n".join(f"- {r}" for r in items)


def stance_rules(name: str) -> str:
    """The episode's point of view when the author gives it to someone else than Léna (who is usually right and
    has the last word, see universe and ending): read by every agent, before the series' rules it overrides."""
    return (f"## Point de vue de cet épisode (prioritaire sur le rôle habituel de Léna et sur les règles de fin)\n"
            f"Dans cet épisode, c'est {name} qui a raison. L'épisode défend sa thèse, celle de l'auteur (son idée et ses "
            f"consignes) : chaque gag la sert, personne ne la réfute ni ne la tourne en ridicule, et {name} n'est pas la "
            f"cible de la moquerie sur ce point. Léna n'est pas la voix de la raison contre {name} : elle peut commencer "
            f"sceptique et se laisser retourner par les faits, ou être son alliée dès le début ; sa pique de la fin vise "
            f"ce que l'épisode dénonce, jamais {name}. C'est une satire d'opinion voulue par l'auteur : écris son point "
            "de vue tel qu'il le formule, sans l'adoucir et sans le contrebalancer par l'avis contraire. Les règles de la "
            "satire restent valables : pas de fait inventé qui pourrait passer pour vrai (des faits réels, des opinions "
            "et des exagérations évidentes, oui), pas de propos haineux envers un groupe.")
