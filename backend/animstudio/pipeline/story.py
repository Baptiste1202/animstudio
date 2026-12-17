"""Scenario agent (steps 1 to 4): Claude reads the pseudo-script and the cast, then
1. analyses it (logline, characters found, matched to the cast) and asks clarification questions;
2. (the author answers or skips);
3. proposes the bible (locations, palette, mood);
4. proposes hook variants, then the full scene breakdown starting with the chosen hook.

Each step is one structured call with a semantic check (llm.structured retries once with the
problems found). Every cast member must appear in the breakdown: the cast is how the author
puts characters in the story, even when the pseudo-script does not name them.
The `_mock_*` builders give the mock client coherent answers (offline UI, tests).
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from animstudio.core.catalog import ModeDefinition, Style
from animstudio.core.config import AppConfig
from animstudio.core.series import Series, stance_rules
from animstudio.core.schemas import is_hero, is_public_figure
from animstudio.core.schemas import (
    Analysis,
    Bible,
    CastMember,
    Character,
    DialogueLine,
    HookVariant,
    Location,
    Place,
    PlaceView,
    Project,
    Question,
    Scene,
    StoryCharacter,
    VOICE_LANGUAGES,
)
from animstudio.llm.base import LLMClient

WORDS_PER_SECOND = 2.5
# Words per line: asked for (BFL advises about 12: rhythm, subtitles readable at a glance), and refused above
LINE_WORDS, MAX_LINE_WORDS = 12, 15
MAX_QUESTIONS = 5
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# Rough token budget of each call (input, output), for the price shown before clicking.
TOKENS = {"analyze": (3_000, 1_200), "bible": (3_500, 1_200), "hooks": (4_000, 1_500), "breakdown": (5_000, 9_000),
          "direct": (2_000, 700)}


def estimate_usd(cfg: AppConfig, step: str) -> float:
    price = cfg.llm.prices_usd_per_mtok.get(cfg.llm.model)
    if price is None:
        return 0.0
    tin, tout = TOKENS[step]
    return round((tin * price.input + tout * price.output) / 1_000_000, 4)


def script_hash(script: str) -> str:
    return hashlib.sha1(script.strip().encode("utf-8")).hexdigest()[:12]


def word_count(text: str) -> int:
    return len(re.findall(r"[\w'’-]+", text))


# --- fidelity to the script ------------------------------------------------------------------
# 11 Dec 2026: "La Cour de cassation me cale ça le 4 mars !" became "Tout est calé le 4 mars !" in the breakdown, and
# "Pour diriger la France, on n'a pas besoin d'être exemplaire" disappeared: nobody understood the episode. The
# words that carry a line's meaning must survive the cut into short lines.

FILLER = set("""alors comme quand juste avant apres toujours encore aussi toute toutes faire etre avoir cette celui
celle parce pourquoi comment votre notre leurs elles quelque chose choses depuis pendant contre entre ensuite voila
regardez ecoutez salut bonjour allez bisous merci franchement vraiment jamais desole desolee mesdames messieurs
attends attendez vraiment peut-etre quoi""".split())
QUOTED = re.compile(r'"([^"]+)"|«\s*([^»]+?)\s*»|“([^”]+)”')


def _plain_words(text: str) -> list[str]:
    import unicodedata
    text = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    return re.findall(r"[a-z0-9]+", "".join(ch for ch in text if not unicodedata.combining(ch)).replace("'", " "))


def lost_words(script: str, lines: list[str]) -> list[tuple[str, list[str]]]:
    """Script lines (quoted) not kept word for word in the breakdown's lines, in order: (line, words missing).
    Words of 3 letters or more must all be there, in the same order (a line may run over several shots).
    15 Dec 2026: "le seul candidat capable de me convaincre" had become "je suis capable de me convaincre", "déçu
    par son camp" had lost "par son camp": the meaning-only check, on the whole episode, let both through."""
    stream = _plain_words(" ".join(lines))
    out = []
    for m in QUOTED.finditer(script):
        said = next(g for g in m.groups() if g)
        words = [w for w in _plain_words(said) if len(w) >= 3]
        missing, pos = [], 0
        for w in words:
            try:
                pos = stream.index(w, pos) + 1
            except ValueError:
                missing.append(w)
        if missing:
            out.append((said, missing))
    return out


def key_words(text: str) -> set[str]:
    """The words that carry a line's meaning: 5 letters or more, or a number, minus the filler."""
    return {w for w in _plain_words(text) if (len(w) >= 5 or (w.isdigit() and len(w) >= 2)) and w not in FILLER}


def lost_meaning(script: str, lines: list[str]) -> list[tuple[str, list[str]]]:
    """Script lines (quoted) whose key words are mostly missing from the breakdown's lines: (line, missing words)."""
    kept = set(_plain_words(" ".join(lines)))
    out = []
    for m in QUOTED.finditer(script):
        said = next(g for g in m.groups() if g)
        words = key_words(said)
        missing = sorted(w for w in words if w not in kept)
        if len(missing) >= 2 and len(missing) >= 0.25 * len(words):
            out.append((said, missing))
    return out


# --- context -------------------------------------------------------------------------

@dataclass
class StoryContext:
    project: Project
    mode: ModeDefinition
    style: Style
    cast: list[tuple[CastMember, Character]]   # character at the version kept by the project
    places: list[Place] = field(default_factory=list)   # library of sets
    series: Series = field(default_factory=Series)      # the writing rules of the series (serie.yaml)

    @property
    def place_slugs(self) -> list[str]:
        return [p.slug for p in self.places]

    @property
    def slugs(self) -> list[str]:
        return [m.slug for m, _ in self.cast]

    @property
    def public_figures(self) -> list[str]:
        """Cast members who are real people (imported from photos of them), the episode's hero aside: the
        audience knows them, not the hero, so the opening shows one of them."""
        return [m.slug for m, ch in self.cast if is_public_figure(ch)]

    @property
    def heroes(self) -> list[str]:
        return [m.slug for m, ch in self.cast if is_hero(ch)]

    @property
    def hook_range(self) -> tuple[float, float]:
        return tuple(self.mode.hook.duration_s)  # type: ignore[return-value]

    @property
    def scene_range(self) -> tuple[float, float]:
        return tuple(self.mode.rhythms[self.project.settings.rhythm].scene_duration_s)  # type: ignore[return-value]

    @property
    def speed(self) -> float:
        """The edit plays every scene this much faster (images and voices): see mode.video.speed."""
        return float(self.mode.video.get("speed", 1.0) or 1.0)

    @property
    def planned_s(self) -> int:
        """Total length of the scenes to plan, so that the sped-up film lasts the target duration."""
        return math.ceil(self.project.target_duration_s * self.speed - 1e-6)

    def views(self, location: str) -> list[PlaceView]:
        """Camera axes of a bible location's place that have a plate in the project's style."""
        loc = next((x for x in self.project.bible.locations if x.name.strip().lower() == location.strip().lower()), None)
        place = next((p for p in self.places if loc and p.slug == loc.place), None)
        return [v for v in place.views if self.project.style in v.plates] if place else []

    def option(self, field: str) -> str:
        value = getattr(self.project.settings, field)
        return self.mode.options.get(field, {}).get(value, value)

    @property
    def no_dialogue(self) -> bool:
        return self.project.settings.dialogue_density == "aucun"


def brief(ctx: StoryContext, *, with_answers: bool = True, with_bible: bool = True,
          with_hook: bool = False, with_places: bool = False) -> str:
    """Everything the agent needs to know about the project, in French (the mode's language)."""
    p, mode = ctx.project, ctx.mode
    rhythm = mode.rhythms[p.settings.rhythm]
    lang = mode.options.get("language", {}).get(p.language, p.language)
    s = ctx.series
    lines = [
        *([f"## La série{f' : {s.name}' if s.name else ''}", s.universe.strip(), "Satire :",
           *[f"- {r}" for r in s.satire], ""] if s.universe.strip() else []),
        *([stance_rules(right), ""] if (right := next((c.name for _, c in ctx.cast if c.slug == p.stance), ""))
          else []),
        "## Projet",
        f"Titre : {p.title}",
        f"Durée cible : au moins {ctx.planned_s} s de scènes (format vertical 9:16)"
        + (f" ; le montage les accélère x{ctx.speed:g}, le film dure donc au moins {p.target_duration_s} s." if ctx.speed != 1 else "."),
        f"Langue des répliques : {lang}.",
        f"Ton : {ctx.option('tone')} · Public : {ctx.option('audience')}.",
        f"Style visuel : {ctx.style.name}. Le style est ajouté automatiquement aux prompts : ne le décris pas.",
        f"Rythme « {rhythm.name} » : scènes de {rhythm.scene_duration_s[0]:g} à {rhythm.scene_duration_s[1]:g} s ; "
        f"caméra : {rhythm.camera} ; mouvements : {rhythm.motion} ; dialogues : {rhythm.dialogues} ; "
        f"transitions : {rhythm.transitions}.",
        "",
        f"Accroche (scène 1, {ctx.hook_range[0]:g} à {ctx.hook_range[1]:g} s) :",
        *[f"- {r}" for r in [*ctx.series.opening, *mode.hook.rules]],
        *(["Déroulé de l'épisode :", *[f"- {r}" for r in ctx.series.rhythm]] if ctx.series.rhythm else []),
        "Fin :",
        *[f"- {r}" for r in [*ctx.series.ending, *mode.ending.rules]],
        "Dialogues :",
        *[f"- {r}" for r in [*ctx.series.language, *mode.dialogue.rules]],
        *(["Mise en scène (règles souples) :", *[f"- {r}" for r in mode.staging.rules]] if mode.staging.rules else []),
        "",
        "## Casting (identifiants entre crochets, à reprendre tels quels)",
    ]
    if not ctx.cast:
        lines.append("(aucun personnage au casting)")
    for m, c in ctx.cast:
        parts = [f"- [{m.slug}] {c.name}"]
        if m.role:
            parts.append(f"Rôle dans ce film : {m.role}.")
        if c.description:
            parts.append(f"Apparence : {c.description}.")
        if c.outfit:
            parts.append(f"Tenue : {c.outfit}.")
        if c.wardrobe:
            parts.append("Garde-robe (pour l'habiller ainsi dans un plan, donne le nom exact dans `outfits`) : "
                         + " ; ".join(f"« {o.name} »" + (f" ({o.description.strip().rstrip('.')})" if o.description.strip()
                                                         else "") for o in c.wardrobe) + ".")
        if c.colors:
            parts.append(f"Couleurs : {', '.join(c.colors)}.")
        if c.personality:
            parts.append(f"Personnalité : {c.personality}.")
        lang = c.voice.language.split("-")[0]
        if lang != p.language:
            parts.append(f"Parle {VOICE_LANGUAGES.get(c.voice.language, c.voice.language)} : ses répliques sont "
                         "dans cette langue (quelques mots de la langue du projet, avec son accent, sont possibles).")
        if c.voice.notes:
            parts.append(f"Voix : {c.voice.notes}.")
        lines.append(" ".join(parts))
    if with_places and ctx.places:
        lines += ["", "## Lieux déjà créés par l'auteur (identifiants entre crochets)",
                  "Leurs images guident le décor sans le figer : on peut recadrer, agrandir, ajouter du mobilier."]
        for pl in ctx.places:
            text = f"- [{pl.slug}] {pl.name}"
            if pl.description:
                text += f" : {pl.description}"
            if pl.notes:
                text += f" (notes : {pl.notes})"
            lines.append(text)
    lines += ["", "## Pseudo-scénario", p.script.strip() or "(vide)"]

    answered = [q for q in (p.analysis.questions if p.analysis else []) if q.answer.strip()]
    if with_answers and answered:
        lines += ["", "## Précisions de l'auteur"]
        lines += [f"- {q.question} → {q.answer.strip()}" for q in answered]
    b = p.bible
    if with_bible and (b.locations or b.palette or b.mood):
        lines += ["", "## Bible (validée par l'auteur)"]
        lines += [f"- Lieu « {loc.name} » : {loc.description}" for loc in b.locations]
        for loc in b.locations:
            views = ctx.views(loc.name)
            if views:
                lines.append(f"  Axes de caméra fixes de « {loc.name} » (identifiants entre crochets) : "
                             + " ; ".join(f"[{v.id}] {v.name}" + (f" ({v.description})" if v.description else "")
                                          for v in views))
        if b.palette:
            lines.append(f"Palette : {', '.join(b.palette)}")
        if b.mood:
            lines.append(f"Ambiance : {b.mood}")
    chosen = chosen_hook(p)
    if with_hook and chosen:
        lines += ["", "## Accroche choisie par l'auteur",
                  f"{chosen.title} — première image : {chosen.opening_image} ; action : {chosen.action}"
                  + (f" ; réplique de [{chosen.speaker}] : « {chosen.line} »" if chosen.line else "")]
    elif with_hook:   # no variant chosen: the author's own opening (15 Dec 2026: the hook step was a duplicate)
        lines += ["", "## Accroche : l'ouverture du pseudo-scénario",
                  "L'auteur a écrit son accroche : la scène 1 reprend la première ligne du pseudo-scénario telle "
                  "quelle (son image, son action, sa réplique mot pour mot)."]
    return "\n".join(lines)


def chosen_hook(p: Project) -> HookVariant | None:
    return next((v for v in p.hook.variants if v.id == p.hook.chosen), None)


# --- step 1: analysis + questions ----------------------------------------------------------

class CharacterFound(BaseModel):
    name: str = Field(description="Nom du personnage tel qu'il apparaît dans le pseudo-scénario")
    cast_slug: str | None = Field(description="Identifiant du casting s'il s'agit de ce personnage, sinon null")
    role: str = Field(description="Son rôle dans l'histoire, en quelques mots")


class QuestionOut(BaseModel):
    question: str
    why: str = Field(description="Pourquoi c'est important pour le film, en une phrase")
    suggestions: list[str] = Field(description="2 à 4 réponses possibles, courtes")


class AnalysisOut(BaseModel):
    logline: str = Field(description="L'histoire du film en une ou deux phrases")
    characters: list[CharacterFound]
    questions: list[QuestionOut]


# TikTok replays a short film: an ending that concludes lets the viewer go, one that leads back to the start keeps
# them for another round (16 Dec 2026: episode 1, which looped, held its audience better)
LOOP_RULE = ("- L'épisode tourne en boucle : la dernière scène revient sur le personnage de la scène 1, au même "
             "endroit et dans le même cadre, et sa dernière réplique relance la première (la réplique d'ouverture "
             "lui répond ou la continue). Pas de conclusion, de morale ni d'au revoir : le gag arrive juste avant.")


ANALYZE_TASK = f"""## Ta tâche : analyse (étape 1)
1. Résume en une ou deux phrases le film que tu en tirerais (logline).
2. Liste les personnages nommés ou clairement présents dans le pseudo-scénario. Si l'un d'eux
   correspond à un personnage du casting, mets son identifiant dans cast_slug, sinon null.
   Ne liste pas les personnages du casting absents du pseudo-scénario : ils auront quand même un rôle.
3. Pose au plus {MAX_QUESTIONS} questions, seulement sur ce qui manque vraiment pour écrire le film
   (la chute, une relation entre personnages, un lieu, une intention). Aucune question si tout est clair.
   Chaque question propose 2 à 4 réponses courtes. Écris tout en français."""


def check_analysis(ctx: StoryContext):
    def check(a: AnalysisOut) -> list[str]:
        problems = []
        for ch in a.characters:
            if ch.cast_slug is not None and ch.cast_slug not in ctx.slugs:
                problems.append(f"cast_slug inconnu pour {ch.name} : {ch.cast_slug} (casting : {ctx.slugs or 'vide'})")
        if len(a.questions) > MAX_QUESTIONS:
            problems.append(f"{len(a.questions)} questions : {MAX_QUESTIONS} au maximum")
        if not a.logline.strip():
            problems.append("logline vide")
        return problems
    return check


def _mock_analysis(ctx: StoryContext) -> AnalysisOut:
    return AnalysisOut(
        logline=f"(simulation) {ctx.project.title} : une histoire courte qui finit sur un gag.",
        characters=[CharacterFound(name=c.name, cast_slug=m.slug, role=m.role or "personnage principal")
                    for m, c in ctx.cast],
        questions=[QuestionOut(question="Comment l'histoire se termine-t-elle ?",
                               why="La chute décide de tout le découpage.",
                               suggestions=["Un gag", "Un retournement", "Une fin tendre"])],
    )


def analyze(llm: LLMClient, ctx: StoryContext) -> Analysis:
    out = llm.structured(output_model=AnalysisOut, system=ctx.mode.system_prompt,
                         user=brief(ctx, with_answers=False, with_bible=False) + "\n\n" + ANALYZE_TASK,
                         purpose="analyze", project_id=ctx.project.id, check=check_analysis(ctx),
                         mock_answer=lambda: _mock_analysis(ctx))
    previous = {q.question: q.answer for q in (ctx.project.analysis.questions if ctx.project.analysis else [])}
    return Analysis(
        logline=out.logline.strip(),
        characters=[StoryCharacter(name=c.name, cast_slug=c.cast_slug, role=c.role) for c in out.characters],
        questions=[Question(id=f"q{i + 1}", question=q.question, why=q.why, suggestions=q.suggestions,
                            answer=previous.get(q.question, "")) for i, q in enumerate(out.questions)],
        script_hash=script_hash(ctx.project.script),
    )


# --- step 3: bible --------------------------------------------------------------------------

class LocationOut(BaseModel):
    place_slug: str | None = Field(description="Identifiant d'un lieu déjà créé par l'auteur, s'il s'agit de lui, sinon null")
    name: str = Field(description="Nom court du lieu, en français")
    description: str = Field(description="Description visuelle en anglais, réutilisable telle quelle dans un prompt d'image")
    ambience: str = Field(description="Fond sonore continu du lieu, en anglais, quelques mots (room tone, bruits lointains)")


class BibleOut(BaseModel):
    locations: list[LocationOut]
    palette: list[str] = Field(description="4 à 6 couleurs au format hexadécimal #rrggbb")
    mood: str = Field(description="Ambiance générale (lumière, atmosphère), en français, une ou deux phrases")


BIBLE_TASK = """## Ta tâche : bible visuelle (étape 3)
Propose les lieux du film (1 à 5, chacun décrit en anglais : décor, époque, matières, lumière).
Si l'histoire se passe dans un lieu déjà créé par l'auteur, reprends-le (place_slug) et garde son
nom ; complète sa description si besoin (agencement, mobilier utile aux scènes). Propose ensuite
une palette de 4 à 6 couleurs (#rrggbb) cohérente avec le style et les couleurs des personnages,
et l'ambiance générale. Les lieux servent ensuite à toutes les images : sois précis et constant.
Pour chaque lieu, donne aussi son fond sonore continu, en anglais (ex. « warm bakery room tone, oven
crackle, muffled street crowd outside ») : il passe sous les dialogues de toutes ses scènes."""


def check_bible(ctx: StoryContext):
    def check(b: BibleOut) -> list[str]:
        problems = [f"place_slug inconnu : {loc.place_slug}" for loc in b.locations
                    if loc.place_slug is not None and loc.place_slug not in ctx.place_slugs]
        return problems + _check_bible_shape(b)
    return check


def _check_bible_shape(b: BibleOut) -> list[str]:
    problems = []
    if not 1 <= len(b.locations) <= 6:
        problems.append(f"{len(b.locations)} lieux : entre 1 et 5 attendus")
    names = [loc.name.strip().lower() for loc in b.locations]
    if len(set(names)) != len(names):
        problems.append("deux lieux portent le même nom")
    bad = [c for c in b.palette if not HEX.match(c.strip())]
    if bad:
        problems.append(f"couleurs hors format #rrggbb : {', '.join(bad)}")
    if not 3 <= len(b.palette) <= 8:
        problems.append(f"{len(b.palette)} couleurs : 4 à 6 attendues")
    return problems


def _mock_bible(ctx: StoryContext) -> BibleOut:
    return BibleOut(
        locations=[LocationOut(place_slug=pl.slug, name=pl.name, description=pl.description or pl.name,
                               ambience="quiet room tone") for pl in ctx.places[:2]]
        or [LocationOut(place_slug=None, name="Place du village", description="cobblestone village square, morning light",
                        ambience="birds, distant chatter"),
            LocationOut(place_slug=None, name="Intérieur", description="cozy wooden interior, warm candle light",
                        ambience="soft fire crackle")],
        palette=["#2b2d42", "#8d99ae", "#edf2f4", "#ef233c", "#d90429"],
        mood="(simulation) Lumière chaude du matin, ambiance de comédie.",
    )


def propose_bible(llm: LLMClient, ctx: StoryContext) -> Bible:
    out = llm.structured(output_model=BibleOut, system=ctx.mode.system_prompt,
                         user=brief(ctx, with_bible=False, with_places=True) + "\n\n" + BIBLE_TASK,
                         purpose="bible", project_id=ctx.project.id, check=check_bible(ctx),
                         mock_answer=lambda: _mock_bible(ctx))
    return Bible(locations=[Location(name=loc.name.strip(), description=loc.description.strip(),
                                     place=loc.place_slug, ambience=loc.ambience.strip()) for loc in out.locations],
                 palette=[c.strip().lower() for c in out.palette], mood=out.mood.strip())


# --- step 4a: hooks ---------------------------------------------------------------------------

class HookOut(BaseModel):
    title: str = Field(description="Titre court de la variante, en français")
    opening_image: str = Field(description="Ce que montre la toute première image, en français")
    action: str = Field(description="Le mouvement dès la première seconde, en français")
    line: str | None = Field(description="Réplique courte et intrigante, ou null")
    speaker: str | None = Field(description="Identifiant du personnage qui dit la réplique, ou null")
    characters: list[str] = Field(description="Identifiants des personnages du casting visibles")
    why: str = Field(description="Pourquoi le spectateur reste : question, surprise, conflit ou gag")


class HooksOut(BaseModel):
    variants: list[HookOut]


def hooks_task(ctx: StoryContext) -> str:
    lo, hi = ctx.hook_range
    max_words = int(WORDS_PER_SECOND * hi)
    figures = ", ".join(f"[{s}]" for s in ctx.public_figures)
    opening = (f"\nChaque variante ouvre sur une personnalité réelle du casting ({figures}), visible dès la première image ;"
               " si elle a une réplique, c'est elle qui la dit, pas l'héroïne." if figures else "")
    return f"""## Ta tâche : accroche (étape 4)
Propose exactement {ctx.mode.hook.variants} variantes différentes pour la scène d'ouverture
({lo:g} à {hi:g} s), en respectant les règles d'accroche. Varie les mécaniques (règle absurde, puissant au
quotidien, conflit déjà lancé, révélation) : la moitié des spectateurs doit rester après 3 secondes. La première
image montre l'anomalie en mouvement, la première réplique la nomme.{opening} Une réplique vise {max(1, max_words - 2)} mots, {max_words} au plus (compte-les){" ; ici, pas de réplique (dialogues : aucun)" if ctx.no_dialogue else ""}."""


_BRACKETED = re.compile(r"\[([A-Za-z0-9_\-]+)\]")


def unbracket(text: str, names: dict[str, str]) -> str:
    """Prompts go to image and video models, which know names, not identifiers: "[emmanuelle-macron-4]"
    (copied from the cast list of the brief) becomes the character's name."""
    return _BRACKETED.sub(lambda m: names.get(m.group(1), m.group(1)), text) if text else text


def _bare(ident: str | None) -> str | None:
    """Identifiers are shown as "[lena]" in the prompts; some models copy the brackets."""
    return ident.strip().strip("[]").strip() if ident else ident


def check_hooks(ctx: StoryContext):
    def check(h: HooksOut) -> list[str]:
        for v in h.variants:
            v.characters, v.speaker = [_bare(s) for s in v.characters], _bare(v.speaker)
        problems = []
        n = ctx.mode.hook.variants
        if len(h.variants) != n:
            problems.append(f"{len(h.variants)} variantes : {n} attendues")
        max_words = WORDS_PER_SECOND * ctx.hook_range[1]
        # Same one-word tolerance as check_breakdown, which re-checks this line as scene 1.
        tolerated = max_words + 1
        for i, v in enumerate(h.variants, 1):
            unknown = [s for s in v.characters if s not in ctx.slugs]
            if unknown:
                problems.append(f"variante {i} : personnages hors casting {unknown}")
            if ctx.public_figures and not set(v.characters) & set(ctx.public_figures):
                problems.append(f"variante {i} : l'accroche montre une personnalité réelle du casting "
                                f"({', '.join(ctx.public_figures)}), pas seulement l'héroïne")
            if v.line and ctx.public_figures and v.speaker in ctx.heroes:
                problems.append(f"variante {i} : la réplique d'ouverture est dite par la personnalité, pas par l'héroïne")
            if v.line:
                if ctx.no_dialogue:
                    problems.append(f"variante {i} : pas de réplique quand les dialogues sont « aucun »")
                if word_count(v.line) > tolerated:
                    problems.append(f"variante {i} : réplique de {word_count(v.line)} mots, {int(max_words)} au plus")
                if v.speaker not in ctx.slugs:
                    problems.append(f"variante {i} : speaker doit être un identifiant du casting")
        return problems
    return check


def _mock_hooks(ctx: StoryContext) -> HooksOut:
    who = ctx.slugs[:1]
    line = None if ctx.no_dialogue or not who else "Qui a volé le pain ?"
    return HooksOut(variants=[
        HookOut(title=f"Variante {i + 1} (simulation)", opening_image="Gros plan sur un visage surpris",
                action="La caméra recule brusquement", line=line, speaker=who[0] if line else None,
                characters=who, why="Une question immédiate")
        for i in range(ctx.mode.hook.variants)])


def propose_hooks(llm: LLMClient, ctx: StoryContext) -> list[HookVariant]:
    out = llm.structured(output_model=HooksOut, system=ctx.mode.system_prompt,
                         user=brief(ctx) + "\n\n" + hooks_task(ctx), purpose="hooks", project_id=ctx.project.id,
                         check=check_hooks(ctx), mock_answer=lambda: _mock_hooks(ctx))
    return [HookVariant(id=f"h{i + 1}", title=v.title, opening_image=v.opening_image, action=v.action,
                        line=(v.line or "").strip() or None, speaker=v.speaker if v.line else None,
                        characters=v.characters, why=v.why) for i, v in enumerate(out.variants)]


# --- step 4b: breakdown ----------------------------------------------------------------------

class DialogueOut(BaseModel):
    character: str = Field(description="Identifiant du personnage qui parle")
    line: str = Field(description="La réplique, dans la langue du projet, sans guillemets, 12 mots au plus")
    emotion: str = Field(description="Émotion en un mot anglais (neutral, angry, happy, sad, surprised...)")


class OutfitOut(BaseModel):
    character: str = Field(description="Identifiant du personnage")
    outfit: str = Field(description="Sa tenue dans ce plan, en anglais : vêtements, coiffure, accessoires, couleurs")


class SceneOut(BaseModel):
    summary: str = Field(description="Ce qui se passe, en français, une ou deux phrases")
    script_excerpt: str = Field(description="Passage du pseudo-scénario couvert par la scène (peut être vide)")
    location: str = Field(description="Nom exact d'un lieu de la bible")
    # Required (no default): with ~20 short shots the local model dropped optional fields on every scene.
    view: str = Field(description="Identifiant de l'axe de caméra fixe du lieu (entre crochets dans la bible), "
                                  "ou chaîne vide si le lieu n'a pas d'axes")
    characters: list[str] = Field(description="Identifiants des personnages du casting visibles")
    duration_s: float
    continues_previous: bool = Field(description="Vrai si le plan continue la scène précédente sans coupure "
                                                 "(départ sur sa dernière image, pas d'image à dessiner)")
    image_prompt: str = Field(description="Image de départ, en anglais : sujet, personnages nommés, pose, décor, cadrage, "
                                          "lumière ; vide si continues_previous")
    end_image_prompt: str = Field(description="Image de fin imposée, en anglais (cadrage où la caméra doit arriver, "
                                              "jamais plus serré que l'image de départ, mêmes personnages), "
                                              "ou chaîne vide (le plus souvent)")
    animation_prompt: str = Field(description="Mouvement des personnages et de la caméra, en anglais : les gestes "
                                              "explicites de chacun dans l'ordre, qui parle, comment réagissent ceux "
                                              "qui écoutent, caméra fixe ou lente ; se termine par "
                                              "'no background music'")
    camera: str = Field(description="Valeur de plan et mouvement de caméra, en anglais, quelques mots (ex. 'medium close-up, slow push-in on Léna') ; jamais de plan large quand quelqu'un parle")
    dialogues: list[DialogueOut] = Field(description="Répliques dans l'ordre, deux personnages au plus ; liste vide si personne")
    outfits: list[OutfitOut] = Field(description="La tenue de chaque personnage à l'image quand le pseudo-scénario "
                                                 "l'habille autrement que sa fiche (une époque, un déguisement), le "
                                                 "même texte mot pour mot sur tous les plans de la même tenue ; "
                                                 "liste vide quand chacun porte la sienne")
    sfx: str = Field(description="Bruitages ponctuels de la scène, en anglais, ou chaîne vide")
    ambience: str = Field(description="Fond sonore continu de la scène, en anglais (celui du lieu, adapté), ou chaîne vide")
    on_beat: bool = Field(False, description="Mode musique : vrai si les personnages bougent en rythme (tête qui "
                                             "hoche, épaules, quelques pas de danse)")
    card: str = Field("", description="Petite étiquette incrustée au montage, en français, quelques mots en minuscules "
                                      "(ellipse drôle : « 49,3 minutes plus tard… ») ; jamais le lieu ni la date "
                                      "(« Boulangerie de Léna, 1789 » : lourd), jamais le titre ; chaîne vide le plus souvent")


class BreakdownOut(BaseModel):
    scenes: list[SceneOut]
    caption: str = Field(description="Légende TikTok, en français, une ou deux phrases")
    hashtags: list[str] = Field(description="5 à 8 hashtags sans le #")


# the start image of a shot that carries an action (shared by the breakdown and the agent that follows the story)
ACTION_POSE = """Un plan qui porte une action (un geste, un objet manié) la montre déjà engagée,
  dans sa pose la plus parlante, avec les mains libres pour elle (« fait tournoyer le boulet au-dessus de sa tête » :
  le boulet tenu par sa chaîne, en l'air au-dessus de sa tête, les deux mains sur la chaîne) ; jamais une pose
  d'attente où l'objet est seulement tenu."""

# what a motion prompt says (shared by the breakdown, the director, the restaging on the image and the follow-up)
MOTION_DETAIL = """Le prompt d'animation donne vie au plan : des mouvements explicites et détaillés, dans l'ordre
  du plan, pour chaque personnage à l'image, ce que font son corps, sa tête, ses mains et son visage, avec leur
  ampleur et leur énergie (« she throws her head back, plants a fist on her hip, sweeps her free arm wide toward the
  crowd, then leans forward with a wide grin »). Deux à quatre gestes qui s'enchaînent sur la durée du plan, à vitesse
  naturelle, plutôt qu'une pose tenue ; des verbes concrets (lève, pivote, frappe du pied, se penche, pointe du
  doigt), jamais un état vague (« is singing », « stands confidently », « looks determined »)."""

SOUND_RULE = """- Son (en anglais) : `ambience` est le fond sonore continu de la scène, présent même dans les
  silences (celui du lieu de la bible, adapté : foule plus forte, pluie, cloches lointaines) ;
  `sfx` liste les bruits ponctuels de l'action (porte, chute, pas). Pas de musique."""

MAX_CHAINED = 2


def breakdown_task(ctx: StoryContext) -> str:
    lo, hi = ctx.scene_range
    hlo, hhi = ctx.hook_range
    target = ctx.planned_s
    cast = ", ".join(f"[{s}]" for s in ctx.slugs) or "(aucun)"
    return f"""## Ta tâche : découpage en scènes (étape 4)
Écris le film complet, scène par scène, dans l'ordre.
- La scène 1 est l'accroche (celle choisie, sinon la première ligne du pseudo-scénario) ({hlo:g} à {hhi:g} s). Les autres durent de {lo:g} à {hi:g} s.
- Durée totale : au moins {target} s. Plus long si les dialogues le demandent : la qualité des répliques passe
  avant la durée. Ne raccourcis jamais une réplique pour tenir un temps : allonge la scène, ou coupe en deux plans.
- Les répliques du pseudo-scénario sont celles de l'auteur : garde-les mot pour mot, dans l'ordre (sans rien
  retirer, même un petit mot qui porte le sens ou une apostrophe au personnage). Une réplique trop longue
  pour un plan se coupe sur plusieurs plans consécutifs du même personnage.
- Chaque personnage du casting ({cast}) apparaît dans au moins une scène, avec un rôle qui sert
  l'histoire, même si le pseudo-scénario ne le nomme pas. Un personnage hors casting peut apparaître
  en figurant décrit dans le prompt, mais pas dans `characters`.
- `characters` ne contient que des identifiants du casting ; `location` reprend le nom exact d'un lieu de la bible.
- Quand le lieu a des axes de caméra fixes, `view` en choisit un : le décor est alors exactement le même d'un plan
  à l'autre. Un dialogue se tourne en champ / contrechamp sur deux axes qui se font face (un personnage par plan
  quand c'est possible) ; une entrée se voit depuis l'axe qui montre la porte ; on varie les axes plutôt que de
  rester sur un seul.
- Le prompt d'image décrit l'image de départ et nomme les personnages visibles (leurs images de
  référence sont fournies au modèle). {ACTION_POSE} Pas de texte dans l'image, sauf l'inscription de l'accessoire-symbole
  (quelques mots, entre guillemets dans le prompt).
- Le prompt d'animation décrit seulement le mouvement et la caméra. {MOTION_DETAIL}
- Rythme des réseaux : un plan porte une réplique courte ou une action, puis on coupe. De préférence un
  seul personnage à l'image, deux au plus.
- Plans d'insert : rares (un ou deux par film), seulement quand l'objet se comprend seul (une
  inscription lisible, la miche qu'on pose) ; `characters` reste vide, le prompt d'image cadre l'objet
  assez large pour qu'on voie à qui il est (la main et la manche du costume), jamais un objet seul en
  très gros plan.
- Pour le moment, le modèle vidéo ne sait pas faire ces plans : un personnage de dos (s'il se retourne,
  son visage est inventé ; une sortie se filme de face ou de trois quarts, ou par la réaction de celui
  qui reste) ; un personnage nommé dans le prompt d'image sans être dans `characters` (il est dessiné,
  ou celui qui est là est dédoublé : écris « looking off-screen to the left ») ; des figurants (clients,
  passants) en gros plan (leurs visages sont inventés, souvent effrayants : la réaction passe par un
  personnage du casting) ; un même personnage en gros plan sur plusieurs plans enchaînés (son visage
  dérive : une réplique coupée en deux se tourne en deux plans, chacun avec son image).
- Un accessoire-symbole porte la satire (un objet avec une inscription, montré en insert) et un gag
  visuel revient deux ou trois fois dans le film, en s'aggravant. Si le pseudo-scénario en propose un,
  reprends celui-là, et montre-le à chaque retour du gag.
- Un insert ne montre jamais un fait qu'on ne peut pas vérifier sur une personnalité réelle (menottes,
  barreaux, liasses de billets, fiole de poison) : l'objet vient de l'histoire, pas d'une accusation.
- `card` : un carton de texte incrusté au montage (jamais dessiné dans l'image), seulement pour une
  ellipse drôle. Jamais de carton de lieu ou de date : le décor et les costumes situent la scène.
- Caméra : varie les valeurs de plan d'une scène à l'autre (moyen, rapproché, gros plan, plongée,
  contre-plongée) : le rythme vient des coupes entre plans, pas de la vitesse de la caméra.
  - Quand quelqu'un parle : caméra fixe ou mouvement lent (slow push-in, gentle handheld), visage de
    celui qui parle grand et de face ou de trois quarts.
  - Sans réplique, la caméra peut bouger, à vitesse naturelle : travelling qui suit un personnage qui
    marche (tracking shot), travelling latéral (truck), recul lent qui découvre la pièce (slow pull
    back), panoramique (pan). Écris le mouvement dans `camera` et dans le prompt d'animation.
  - Jamais de mouvement rapide (fast, quick, whip pan, crash zoom) : le modèle vidéo en fait un zoom
    saccadé. Pour un travelling, l'image de départ cadre le point de départ, avec de la place autour.
- Jeu : chaque personnage à l'image vit pendant tout le plan. Celui qui écoute réagit (hochement de
  tête, regard, sourcil levé, respiration, petit geste) ; n'écris jamais qu'il reste immobile
  (remains still, motionless).
- Raccords : pense le film comme une suite de mouvements qui s'enchaînent, pas comme des images
  posées côte à côte. Chaque scène a une image de départ ; le modèle vidéo peut aussi viser une
  image de fin (end_image_prompt) et une scène peut démarrer sur la dernière image de la précédente
  (continues_previous). Décide-les toi-même pour tout le film :
  - Image de fin : rare, quand un mouvement lent doit arriver sur un cadrage précis : un recul qui
    découvre la pièce, quelqu'un qui entre ou apparaît à la porte. Elle garde tous les personnages
    de l'image de départ et n'est jamais plus serrée qu'elle : un gros plan est une scène à part,
    avec une coupe. Décris ce dernier cadrage dans end_image_prompt et nomme les personnages
    visibles. Sinon laisse-le vide. Seule exception, la révélation : la caméra part d'un gros plan sur
    un objet et remonte lentement jusqu'au visage de celui qui le porte (même serrage, deux images) :
    l'image de départ ne montre que l'objet, l'image de fin le visage, le personnage nommé.
  - Plans enchaînés : quand l'action continue dans le même lieu (la caméra suit un personnage qui
    traverse la pièce, le nouveau venu qui s'avance), mets continues_previous à vrai : la scène démarre
    sur la dernière image de la précédente, sans coupure et sans image à dessiner (laisse image_prompt
    vide). Ses personnages sont déjà visibles à la fin de la scène précédente (dans ses personnages ou
    nommés dans son image de fin). Pas plus de 2 scènes enchaînées d'affilée, jamais pour la scène 1.
  - Exemple : l'accroche est un gros plan de Macron qui jure devant la vitrine ; son image de fin recule
    et montre la boulangerie, Léna au comptoir ; la scène suivante est enchaînée et Macron entre.
- De préférence un seul personnage parle par scène, deux au plus (une question et sa réponse) ; les
  répliques d'une scène font au plus {WORDS_PER_SECOND:g} mots par seconde de scène, et chaque réplique
  {LINE_WORDS} mots au plus (une phrase courte, lisible d'un coup d'œil en sous-titre ; une idée de plus
  devient une autre réplique ou une autre scène). Un personnage absent
  de `characters` parle hors champ (voix off, il n'est pas dessiné).
  Un échange devient une suite de plans (champ / contrechamp). Chaque personnage parle la langue indiquée au casting.
{"- Aucun dialogue dans ce film (narration visuelle)." if ctx.no_dialogue else ""}
{SOUND_RULE if ctx.project.settings.sfx else "- Pas de son d'ambiance : laisse sfx et ambience vides."}
{LOOP_RULE if ctx.project.settings.loop else "- Termine sur une chute."} Donne aussi la légende TikTok et les hashtags."""


# A wide framing makes the faces tiny on a phone (and the image model and LTX then deform them): never on a line.
WIDE_SHOT = re.compile(r"\b(?:(?:extreme |very )?(?:wide|long|establishing|full[- ]body)[- ]?shot|wide (?:view|angle|framing)"
                       r"|full[- ]body|plan (?:large|d'ensemble|général))\b", re.I)


def wide_framing(s: "SceneOut") -> str:
    """The wide-shot words of a scene's framing texts ('' when none)."""
    m = WIDE_SHOT.search(" ".join((s.camera, s.image_prompt, s.end_image_prompt)))
    return m.group(0) if m else ""


# What LTX renders badly (episode 4, Dec 2026): a fast camera move becomes a jerky zoom; a listener told to "remain
# still" turns into a statue; an end image tighter than the start (or without someone who was there) is reached by
# a sudden jump in the last frames or by people vanishing and coming back.
FAST_CAMERA = re.compile(r"\b(?:fast|quick|rapid|swift|sudden|abrupt|snappy|whip|crash)(?:ly)?\b"
                         r"(?:[\w\s'-]{0,25}?)\b(?:push|zoom|pull|dolly|pan|track|truck|orbit|crane|camera|move|tilt)", re.I)
STILL = re.compile(r"\b(?:remains?|remaining|stays?|staying|stands?|standing|keeps?|keeping|sits?|sitting|holds?)\s+"
                   r"(?:(?:perfectly|completely|totally|very|quite)\s+)?(?:still|motionless|immobile|frozen)\b|\bmotionless\b",
                   re.I)
# A modern object named in an image prompt gets drawn, even "as if holding a smartphone" (episode 6, scene 9: a
# swipe in empty air came out as a real phone). Léna's selfie is the one intended phone, kept out of frame.
MODERN = re.compile(r"\b(?:smart ?phones?|(?:mobile |cell |tele)?phones?|tablets?|laptops?|computers?|"
                    r"touch ?screens?|keyboards?|headphones?|earbuds?)\b", re.I)
# Shots LTX cannot play yet (episode 7): a character seen from behind turns round with an invented face; an
# object alone in an extreme close-up tells nothing (whose trumpet?).
BACK = re.compile(r"\b(?:back to (?:the )?camera|(?:seen )?from behind|from the back|rear view|back turned|"
                  r"(?:his|her) back (?:to|toward|towards|turned))\b", re.I)
# Extras have no reference images: in close-up their faces are invented (episode 7, scene 17: three customers
# with bulging eyes). Only flagged in a shot without cast members (a reaction insert).
EXTRAS = re.compile(r"\b(?:customers?|clients?|crowd|villagers?|passers?-by|onlookers?|bystanders?|townspeople|"
                    r"(?:two|three|four|several|a group of) (?:\w+ )?(?:people|men|women|faces))\b", re.I)
EXTREME = re.compile(r"\b(?:extreme|macro) close[- ]?up\b", re.I)
CLOSE_UP = re.compile(r"\b(?:(?:extreme |medium )?close[- ]?up|gros plan|tight shot|fills? the frame|filling the frame)\b",
                      re.I)


def soften(text: str) -> str:
    """Rewrites what the LLM keeps writing anyway: fast camera moves become slow ones, still listeners react."""
    text = re.sub(r"\bwhip[- ]pan\b", "slow pan", text, flags=re.I)
    text = re.sub(r"\bcrash[- ]zoom\b", "slow push-in", text, flags=re.I)
    text = FAST_CAMERA.sub(lambda m: re.sub(r"^\w+", lambda w: "slowly" if w.group(0).lower().endswith("ly") else "slow",
                                            m.group(0)), text)
    text = STILL.sub(lambda m: re.sub(r"(?:(?:perfectly|completely|totally|very|quite)\s+)?(?:still|motionless|immobile|frozen)$",
                                      "attentive, nodding and blinking naturally", m.group(0), flags=re.I)
                     if " " in m.group(0) else "attentive", text)
    return text


def staging_problems(camera: str, animation: str, start: str, end: str, names: list[str],
                     absent: list[str] = ()) -> list[str]:
    """Camera and acting that LTX turns into a jerky zoom, a statue or a jump. `start` is the framing the shot
    starts on (the start image, or the previous end image of a chained shot), `names` the characters in it,
    `absent` the cast members who are not."""
    problems = []
    # The start image only: an end image may show someone arriving for the next, chained shot.
    if named := [n for n in absent if mentions(n, start) or mentions(n.split()[-1], start)]:
        problems.append(f"le prompt d'image nomme {', '.join(named)}, qui n'est pas dans la scène : le modèle "
                        "d'image le dessine, ou dédouble celui qui est là ; écris « looking off-screen to the "
                        "left » sans le nommer, ou ajoute-le aux personnages de la scène")
    if names and (m := BACK.search(start)):
        problems.append(f"personnage de dos (« {m.group(0)} ») : s'il se retourne, le modèle vidéo invente son "
                        "visage ; filme-le de face ou de trois quarts (une sortie : il passe devant la caméra), ou "
                        "montre la réaction de celui qui reste")
    if not names and (m := EXTRAS.search(start)):
        problems.append(f"des figurants en gros plan (« {m.group(0)} ») : sans image de référence, leurs visages sont "
                        "inventés, souvent effrayants ; montre la réaction d'un personnage du casting, ou les "
                        "figurants de loin, à l'arrière-plan")
    if not names and start.strip() and EXTREME.search(start):
        problems.append("insert en très gros plan : on ne voit que l'objet sans savoir à qui il est ; cadre plus "
                        "large, la main et la manche du costume, ou supprime l'insert s'il ne raconte rien seul")
    if m := FAST_CAMERA.search(f"{camera} . {animation}"):
        problems.append(f"mouvement de caméra rapide (« {m.group(0)} ») : le modèle vidéo en fait un zoom saccadé ; "
                        "caméra fixe ou mouvement lent (slow push-in, gentle pull back)")
    if m := STILL.search(animation):
        problems.append(f"« {m.group(0)} » : un personnage figé devient une statue ; ceux qui écoutent réagissent "
                        "(hochement de tête, regard, respiration, petit geste)")
    for image in (start, end):
        if (m := MODERN.search(image)) and "selfie" not in image.lower():
            problems.append(f"« {m.group(0)} » dans un prompt d'image : le modèle d'image le dessine, même « as if » ; "
                            "décris le geste sans nommer l'objet (fingers swiping in empty air)")
            break
    if end.strip() and start.strip():
        if CLOSE_UP.search(end) and not CLOSE_UP.search(f"{start} {camera.split(',')[0]}"):
            problems.append("l'image de fin est un gros plan alors que le plan part plus large : le modèle vidéo y "
                            "saute dans les dernières images ; fais du gros plan une scène à part (coupe) et garde "
                            "une image de fin au même cadrage, ou aucune")
        gone = [n for n in names if mentions(n, start) and not mentions(n, end)]
        if gone:
            problems.append(f"{', '.join(gone)} disparai{'ssen' if len(gone) > 1 else ''}t de l'image de fin : le modèle "
                            "vidéo les efface puis les fait revenir ; l'image de fin garde tous ceux qui sont à l'image")
    return problems


CHORUS = "choeur"      # the singer of a line sung by a group outside the cast (the lyricist's "Gang", a crowd)


def sung(moments: list[dict], b: "BreakdownOut", slugs: list[str]) -> None:
    """Music mode: each shot gets its moment's length and sung line (its singer's, or the chorus's when a group
    outside the cast sings it), whatever the agent wrote; the song is the soundtrack (no ambience, no sound effects)."""
    for s, m in zip(b.scenes, moments):
        s.duration_s = m["duration"]
        # A chorus line stays in its shot (17 Dec 2026: the refrains of Le Boulet were dropped, the shots looked
        # wordless): nobody of the cast lip-syncs it, the shot shows the group or the action
        lines = (m.get("lines") or [{"singer": m["singer"], "text": m["text"]}]) if m["sung"] else []
        s.dialogues = [DialogueOut(character=x["singer"] if x["singer"] in slugs else CHORUS, line=x["text"],
                                   emotion="passionate") for x in lines]
        s.sfx, s.ambience = "", ""


def check_breakdown(ctx: StoryContext, moments: list[dict] | None = None):
    lo, hi = ctx.scene_range
    hlo, hhi = ctx.hook_range
    target = ctx.planned_s
    locations = {loc.name.strip().lower() for loc in ctx.project.bible.locations}

    asked = []                             # fidelity is asked for twice at most: never a reason to fail the breakdown

    def check(b: BreakdownOut) -> list[str]:
        problems = []
        if moments is not None:
            if len(b.scenes) != len(moments):
                return [f"{len(b.scenes)} plans : il en faut exactement {len(moments)}, un par moment de la chanson, "
                        "dans l'ordre"]
            sung(moments, b, ctx.slugs)
        elif len(b.scenes) < 2:
            return ["il faut au moins deux scènes (l'accroche puis la suite)"]
        if moments is None and len(asked) < 2 and not ctx.no_dialogue:
            asked.append(True)
            for said, missing in lost_words(ctx.project.script, [d.line for s in b.scenes for d in s.dialogues]):
                problems.append(f"la réplique de l'auteur « {said} » n'est pas gardée mot pour mot (manque : "
                                f"{', '.join(missing)}) : garde chacun de ses mots dans l'ordre ; trop longue pour un "
                                "plan, coupe-la en plusieurs plans consécutifs du même personnage, jamais raccourcie")
        total = sum(s.duration_s for s in b.scenes)
        if moments is None and total < target:
            problems.append(f"durée totale {total:g} s, il faut au moins {target} s")
        seen: set[str] = set()
        names = {m.slug: c.name for m, c in ctx.cast}
        for s in b.scenes:
            s.characters, s.view = [_bare(c) for c in s.characters], _bare(s.view) or ""
            s.image_prompt, s.end_image_prompt, s.animation_prompt = (
                unbracket(t, names) for t in (s.image_prompt, s.end_image_prompt, s.animation_prompt))
            s.camera, s.animation_prompt = soften(s.camera), soften(s.animation_prompt)
            for d in s.dialogues:
                d.character = _bare(d.character)
        for i, s in enumerate(b.scenes, 1):
            dlo, dhi = (hlo, hhi) if i == 1 else (lo, hi)
            if moments is not None:
                m = moments[i - 1]
                # the singer is on screen, unless the author's direction shows something else (an insert)
                if m["sung"] and m["singer"] in ctx.slugs and m["singer"] not in s.characters and not m.get("direction"):
                    problems.append(f"plan {i} : {names.get(m['singer'], m['singer'])} chante, il est à l'image "
                                    "(dans characters), bouche visible")
            elif not dlo - 0.01 <= s.duration_s <= dhi + 0.01:
                problems.append(f"scène {i} : {s.duration_s:g} s, attendu entre {dlo:g} et {dhi:g} s")
            unknown = [c for c in s.characters if c not in ctx.slugs]
            if unknown:
                problems.append(f"scène {i} : personnages hors casting {unknown}")
            seen.update(s.characters)
            if locations and s.location.strip().lower() not in locations:
                problems.append(f"scène {i} : lieu « {s.location} » absent de la bible")
            views = [v.id for v in ctx.views(s.location)]
            if views and not s.view and not s.continues_previous:
                # A missing axis is a small slip: keep the previous shot's axis in this place, else rotate.
                same = [x.view for x in b.scenes[:i - 1] if x.location == s.location and x.view in views]
                s.view = same[-1] if same else views[(i - 1) % len(views)]
            if views and s.view not in views and not s.continues_previous:
                problems.append(f"scène {i} : axe « {s.view} » inconnu pour {s.location} ({', '.join(views)})")
            speakers = {d.character for d in s.dialogues}
            # music mode: the lines are the song's (imposed), the chorus outside the cast sings them as a voice off
            if len(speakers) > 2 and moments is None:
                problems.append(f"scène {i} : {len(speakers)} personnages parlent, deux au plus")
            if speakers - set(ctx.slugs) - {CHORUS}:
                problems.append(f"scène {i} : {sorted(speakers - set(ctx.slugs) - {CHORUS})} parlent sans être au casting")
            if speakers - {CHORUS} and (wide := wide_framing(s)):
                problems.append(f"scène {i} : plan large sur une réplique (« {wide} ») ; cadrer en plan moyen, "
                                "rapproché ou gros plan pour que les visages se lisent sur un téléphone")
            prev = b.scenes[i - 2] if i > 1 else None
            start = prev.end_image_prompt if s.continues_previous and prev else s.image_prompt
            problems += [f"scène {i} : {p}" for p in staging_problems(
                s.camera, s.animation_prompt, start, s.end_image_prompt, [names.get(c, c) for c in s.characters],
                [n for slug, n in names.items() if slug not in s.characters])]
            if s.dialogues and ctx.no_dialogue and moments is None:
                problems.append(f"scène {i} : pas de dialogue dans ce film")
            for d in s.dialogues if moments is None else []:       # sung lines come from the song as they are
                if (n := word_count(d.line)) > MAX_LINE_WORDS:
                    problems.append(f"scène {i} : réplique de {n} mots (« {d.line[:40]}… »), {LINE_WORDS} au plus : "
                                    "coupe-la en deux répliques sur deux plans, sans retirer un mot")
            words = sum(word_count(d.line) for d in s.dialogues)
            if moments is None and words > WORDS_PER_SECOND * s.duration_s + 1:
                problems.append(f"scène {i} : {words} mots pour {s.duration_s:g} s, "
                                f"{int(WORDS_PER_SECOND * s.duration_s)} au plus : allonge la scène (jusqu'à "
                                f"{hi:g} s) ou coupe-la en deux plans, sans retirer de mots aux répliques")
            if s.continues_previous:
                prev = b.scenes[i - 2] if i > 1 else None
                if prev is None:
                    problems.append("scène 1 : l'accroche ne peut pas continuer une scène précédente")
                else:
                    names = {m.slug: c.name for m, c in ctx.cast}
                    new = {c for c in set(s.characters) - set(prev.characters)
                           if not mentions(names.get(c, c), prev.end_image_prompt)}   # seen arriving at its end
                    if new:
                        problems.append(f"scène {i} enchaînée : {sorted(new)} ni dans la scène {i - 1} ni dans son image de fin")
                    if s.location.strip().lower() != prev.location.strip().lower():
                        problems.append(f"scène {i} enchaînée : lieu différent de la scène {i - 1}")
                    run = 1
                    while i - 1 - run >= 1 and b.scenes[i - 1 - run].continues_previous:
                        run += 1
                    if run > MAX_CHAINED:
                        problems.append(f"scène {i} : plus de {MAX_CHAINED} scènes enchaînées d'affilée")
            elif not s.image_prompt.strip():
                problems.append(f"scène {i} : prompt d'image vide")
            if not s.animation_prompt.strip():
                problems.append(f"scène {i} : prompt d'animation vide")
        missing = [slug for slug in ctx.slugs if slug not in seen]
        if missing:
            problems.append(f"personnages du casting absents du film : {missing}")
        return problems
    return check


def _mock_breakdown(ctx: StoryContext) -> BreakdownOut:
    lo, hi = ctx.scene_range
    hook_s = ctx.hook_range[1]
    n = max(1, math.ceil((ctx.planned_s - hook_s) / hi - 1e-6))
    durations = [hook_s] + [hi] * n
    location = ctx.project.bible.locations[0].name if ctx.project.bible.locations else ""
    views = [v.id for v in ctx.views(location)] or [""]
    scenes = []
    for i, d in enumerate(durations):
        who = [ctx.slugs[i % len(ctx.slugs)]] if ctx.slugs else []
        talk = [] if ctx.no_dialogue or not who else [DialogueOut(character=who[0], line="Bonjour !", emotion="happy")]
        scenes.append(SceneOut(
            summary=f"(simulation) Scène {i + 1}", script_excerpt="", location=location, characters=who,
            view=views[i % len(views)],
            duration_s=d, continues_previous=False, end_image_prompt="",
            image_prompt=f"medium shot of {', '.join(who) or 'a village'}, morning light",
            animation_prompt="gentle push-in, natural movements, no background music", camera="medium shot, slow push-in",
            dialogues=talk, outfits=[], sfx="door creak" if ctx.project.settings.sfx else "",
            ambience="birds, distant crowd" if ctx.project.settings.sfx else ""))
    return BreakdownOut(scenes=scenes, caption="(simulation) Une histoire courte.", hashtags=["animation", "cartoon"])


def _video_defaults(cfg: AppConfig, talking: bool) -> dict:
    """LTX-2.5 (voice and sounds with the video, validated 17 Nov 2026) when it is set up, else
    Seedance native voice for talking scenes, else Wan 2.2. Editable per scene at step 5."""
    video = {pid: p for pid, p in cfg.providers.get("video", {}).items() if not p.hidden}
    ltx = video.get("ltx25_selfhosted")
    if ltx is not None and (ltx.endpoint_id or ltx.transport == "local_comfyui"):
        return {"video_provider": "ltx25_selfhosted", "voice_method": "native", "lipsync_method": "native"}
    if talking and "seedance15_pro" in video:
        return {"video_provider": "seedance15_pro", "voice_method": "native", "lipsync_method": "native"}
    default = "wan22_selfhosted" if "wan22_selfhosted" in video else next(iter(video), "wan22_selfhosted")
    return {"video_provider": default, "voice_method": "tts", "lipsync_method": "none"}


LOOP_CLIP = (" Le clip tourne en boucle, comme la chanson : le dernier plan\n  finit sur l'image de départ du "
             "premier (même lieu, même cadre, même personnage, même pose), pour qu'au retour de la\n  boucle la coupe "
             "ne se voie pas.")


def music_breakdown_task(ctx: StoryContext, moments: list[dict], heard: str) -> str:
    cast = ", ".join(f"[{s}]" for s in ctx.slugs) or "(aucun)"
    return f"""## Ta tâche : le découpage du clip, sur la chanson (étape 4, mode musique)
Le pseudo-scénario est devenu une chanson. Tu l'as écoutée : voici ses {len(moments)} moments, dans l'ordre, avec ce qui
est chanté, par qui, et l'énergie de la musique (mesurée sur le son : « pic » = les moments les plus forts,
« explosion » = la musique éclate après un moment plus calme, « montée » = elle grandit pendant le moment).

{heard}

Écris exactement {len(moments)} plans, un par moment, dans le même ordre : la durée et les paroles de chaque plan sont
celles de son moment (tu n'as pas à les écrire : `duration_s` et `dialogues` sont remplis d'après la chanson ;
laisse `sfx` et `ambience` vides, la chanson est la bande-son).
- Une indication de l'auteur (son pseudo-scénario, minuté sur la chanson) passe avant tout le reste, et remplace
  l'image prévue par le parolier : les plans de son intervalle la montrent telle qu'elle est écrite (cadre, lumière,
  lieu, qui fait quoi, qui est à l'image), ses actions réparties dans l'ordre sur ces plans. Un personnage qu'elle met
  à l'image y est, même s'il ne chante pas ; un insert qu'elle demande sur un autre que celui qui chante : celui qui
  chante est alors hors champ. Si elle ne précise pas tout, complète dans son esprit.
- L'image prévue par le parolier (quand l'auteur n'a rien indiqué) est imposée, comme une indication de l'auteur : le premier plan qui la porte la
  montre telle qu'elle est écrite, avec son action exacte (« fait tournoyer le boulet » : on voit le boulet tournoyer,
  pas une main posée dessus), dans `image_prompt` et `animation_prompt` ; les plans suivants de la même image la
  prolongent ou la font réagir, sans la perdre. Tu ne l'adoucis pas, tu ne la remplaces pas.
- Un moment chanté : le plan montre celui qui chante (dans `characters`), de face ou de trois quarts, bouche visible,
  qui chante avec conviction ; son décor vient de l'image prévue par le parolier et de l'histoire.
  Celui à qui il chante peut être à l'image et réagir ; il ne chante pas les paroles de l'autre. Une ligne chantée
  par le chœur (un groupe hors casting) : le personnage à l'image la chante avec lui, à pleine voix (17 Dec 2026 :
  un refrain bouche fermée paraît muet), ou le plan montre le groupe qui la chante, sans gros plan de figurants.
- Un moment sans paroles : un plan qui fait avancer l'histoire ou relance le gag (l'image prévue par le parolier
  quand il y en a une), jamais un plan vide ou une simple réaction. Un moment coupé en parties (1/2, 2/2) : une
  action par partie, qui s'enchaînent.
- Le clip suit l'énergie : plus la musique est forte, plus le plan est grand et spectaculaire (contre-plongée,
  contre-jour, ralenti, vent, poussière, étincelles) ; le plan le plus spectaculaire tombe sur une explosion ou un
  pic. Un moment calme : un plan plus serré, plus intime. La caméra reste lente (le modèle vidéo saccade les
  mouvements rapides) : la grandeur vient du cadre, de la lumière et du ralenti.
- Le rythme vient des coupes, posées sur les mesures de la musique : chaque plan est une nouvelle image, qui change
  de cadre ou de personnage par rapport au précédent (gros plan, plan rapproché, plan large, un autre axe du lieu,
  celui à qui l'on chante qui réagit, le public, les musiciens). `continues_previous` seulement pour un geste en cours
  qui doit continuer sans coupure.
- `on_beat` à vrai quand les personnages bougent en rythme (tête qui hoche, épaules, quelques pas de danse) : les
  refrains, les moments forts, un chœur ; à faux quand le plan porte une action précise ou un moment calme.
- L'histoire du pseudo-scénario reste lisible : le spectateur comprend qui veut quoi et le gag, d'un plan à l'autre.
- Chaque personnage du casting ({cast}) apparaît au moins une fois ; `characters` ne contient que des identifiants
  du casting ; `location` reprend le nom exact d'un lieu de la bible, `view` un de ses axes quand il en a.
- Le premier plan accroche dès la première image.{LOOP_CLIP if ctx.project.settings.loop else ""}
- Quand l'auteur habille ses personnages (une époque, un déguisement, une tenue de scène), `outfits` donne la
  tenue de chaque personnage à l'image, en anglais et précise (vêtements, matières, couleurs, coiffure,
  accessoires) : le nom exact d'une tenue de sa garde-robe quand l'une correspond, sinon celle que l'auteur décrit,
  sinon une tenue juste pour l'époque, qui se reconnaît au premier coup d'œil ; tous les plans de la même époque
  reprennent le même texte mot pour mot.
- Les règles d'image, de raccord et de mise en scène ci-dessus valent toujours (pas de dos, pas de figurants en gros
  plan, pas de mouvement rapide, des gestes explicites et détaillés). Donne aussi la légende TikTok et les hashtags."""


def same_costumes(scenes: list[SceneOut], moments: list[dict] | None, slugs: list[str]) -> list[dict[str, str]]:
    """Each shot's costumes (slug -> outfit, the characters on screen only). In music mode the shots of one
    direction of the author are one era: a character wears there the costume of its first shot that gives one, so
    it never changes from one shot to the next (17 Dec 2026: a clip through six eras)."""
    worn = [{_bare(o.character): o.outfit.strip() for o in s.outfits
             if _bare(o.character) in slugs and _bare(o.character) in s.characters and o.outfit.strip()}
            for s in scenes]
    if moments is not None:
        first: dict[tuple[str, str], str] = {}
        for i, s in enumerate(scenes):
            era = moments[i].get("direction", "") if i < len(moments) else ""
            for slug in s.characters:
                if era and (era, slug) in first:
                    worn[i][slug] = first[(era, slug)]
                elif era and slug in worn[i]:
                    first[(era, slug)] = worn[i][slug]
    return worn


def _mock_music_breakdown(ctx: StoryContext, moments: list[dict]) -> BreakdownOut:
    b = _mock_breakdown(ctx)
    first = b.scenes[0]
    b.scenes = [first.model_copy(update={"summary": f"(simulation) moment {i + 1}",
                                         "characters": [m["singer"]] if m["singer"] in ctx.slugs else first.characters})
                for i, m in enumerate(moments)]
    return b


def breakdown(llm: LLMClient, ctx: StoryContext, cfg: AppConfig, moments: list[dict] | None = None, heard: str = "",
              kept: dict[int, Scene] | None = None) -> tuple[list[Scene], str, list[str]]:
    """The episode cut into scenes. Music mode: `moments` is the chosen song as the director heard it
    (pipeline/listen.py), one shot per moment, timed by the song; `kept`: the shots of the moments the author's
    new cut did not change, kept as they are (by moment index)."""
    kept = kept or {}
    if moments is None:
        task, mock = breakdown_task(ctx), (lambda: _mock_breakdown(ctx))
    else:
        task, mock = music_breakdown_task(ctx, moments, heard), (lambda: _mock_music_breakdown(ctx, moments))
        if kept:
            task += ("\n\nL'auteur a recoupé la chanson. Ces plans sont déjà tournés et restent tels quels : "
                     "redonne-les sans rien changer, et écris les autres pour qu'ils s'enchaînent avec eux.\n"
                     + "\n".join(f"- plan {i + 1} : {s.summary}" for i, s in sorted(kept.items())))
    out = llm.structured(output_model=BreakdownOut, system=ctx.mode.system_prompt,
                         user=brief(ctx, with_hook=moments is None) + "\n\n" + task, purpose="breakdown",
                         project_id=ctx.project.id, check=check_breakdown(ctx, moments), mock_answer=mock)
    if moments is not None:
        sung(moments, out, ctx.slugs)         # the mock and a check that stopped early go through it too
    ambience = {loc.name.strip().lower(): loc.ambience for loc in ctx.project.bible.locations}
    costumes = same_costumes(out.scenes, moments, ctx.slugs)
    scenes = []
    for i, s in enumerate(out.scenes):
        scenes.append(Scene(
            use_last_image=s.continues_previous and i > 0, end_image_prompt=s.end_image_prompt.strip(),
            ambience="" if moments is not None else s.ambience.strip() or ambience.get(s.location.strip().lower(), ""),
            project_id=ctx.project.id, order=i, is_hook=i == 0, summary=s.summary.strip(),
            script_excerpt=s.script_excerpt.strip(), location=s.location.strip(), characters=s.characters,
            view=s.view.strip() if s.view.strip() in {v.id for v in ctx.views(s.location)} else "",
            duration_s=s.duration_s, image_prompt=s.image_prompt.strip(), animation_prompt=s.animation_prompt.strip(),
            **({"start_s": moments[i]["start"]} if moments is not None else {}),
            camera=s.camera.strip(), sfx=s.sfx.strip(), card=s.card.strip(), on_beat=moments is not None and s.on_beat,
            dialogues=[DialogueLine(character=d.character, line=d.line.strip().strip('"«» '), emotion=d.emotion)
                       for d in s.dialogues],
            outfits=costumes[i],
            **_video_defaults(cfg, bool(s.dialogues)),
        ))
    for i, s in kept.items():
        if i < len(scenes):
            scenes[i] = s.model_copy(update={"order": i, "is_hook": i == 0})
    hashtags = [h.strip().lstrip("#") for h in out.hashtags if h.strip()]
    return scenes, out.caption.strip(), hashtags


# --- scene edited by hand: prompts follow its characters ------------------------------------------

def mentions(name: str, text: str) -> bool:
    """The text names this character: full name, or first name alone when distinctive (Léna, not "Le")."""
    text = text.lower()
    first = name.split()[0].lower()
    return name.lower() in text or (len(first) >= 4 and re.search(rf"\b{re.escape(first)}\b", text) is not None)


class ScenePromptsOut(BaseModel):
    image_prompt: str = Field(description="Image de départ, en anglais ; vide si elle l'était")
    end_image_prompt: str = Field(description="Image de fin, en anglais ; vide si elle l'était")
    animation_prompt: str = Field(description="Animation, en anglais ; se termine par 'no background music'")


PROMPTS_SYSTEM = ("Tu réécris les prompts (en anglais) d'une scène de film d'animation après que l'auteur a changé "
                  "les personnages présents à l'image. Tu changes le moins de choses possible.")


def adapt_scene_prompts(llm: LLMClient, project_id: str, prompts: dict[str, str], present: list[str],
                        removed: list[str], added: list[str], descriptions: dict[str, str]) -> dict[str, str]:
    """prompts: image_prompt / end_image_prompt / animation_prompt. Characters are given by name.
    Returns the three prompts rewritten so that the removed characters are no longer in the frame and
    the added ones are."""
    lines = [f"Personnages désormais à l'image : {', '.join(present) or 'aucun'}."]
    if removed:
        lines.append(f"Retirés de l'image par l'auteur : {', '.join(removed)}. Ils ne doivent plus apparaître ni être "
                     "nommés dans aucun prompt ; ne les remplace par personne, recadre si besoin sur ce qui reste.")
    if added:
        lines.append("Ajoutés par l'auteur, à nommer et placer de façon cohérente dans l'image : "
                     + "; ".join(f"{n} ({descriptions.get(n, '')})" for n in added) + ".")
    lines.append("Garde tout le reste (cadrage, décor, lumière, action, mouvements de caméra). Un prompt vide reste vide. "
                 "Le prompt d'animation se termine par 'no background music'.")
    user = "\n".join(lines) + "\n\nPrompts actuels :\n" + "\n".join(f"{k}: {v or '(vide)'}" for k, v in prompts.items())

    def check(out: ScenePromptsOut) -> list[str]:
        problems = []
        for key in prompts:
            new = getattr(out, key).strip()
            if bool(new) != bool(prompts[key].strip()):
                problems.append(f"{key} doit rester {'vide' if not prompts[key].strip() else 'rempli'}")
            problems += [f"{key} nomme encore {n}" for n in removed if mentions(n, new)]
        if out.animation_prompt.strip() and "no background music" not in out.animation_prompt.lower():
            problems.append("animation_prompt doit se terminer par 'no background music'")
        return problems

    def mock() -> ScenePromptsOut:
        def strip(text: str) -> str:
            for n in removed:
                for w in (n, n.split()[0]):
                    text = re.sub(rf"\b{re.escape(w)}\b", "", text, flags=re.IGNORECASE)
            return re.sub(r"\s{2,}", " ", text).strip()
        return ScenePromptsOut(**{k: strip(v) for k, v in prompts.items()})

    out = llm.structured(output_model=ScenePromptsOut, system=PROMPTS_SYSTEM, user=user, purpose="scene_prompts",
                         project_id=project_id, check=check, mock_answer=mock)
    return {k: getattr(out, k).strip() for k in prompts}
