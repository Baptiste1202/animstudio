"""News agent: reads the previous day's headlines from public RSS feeds and proposes episodes
transposed into the series' universe.

1. `fetch_headlines`: the feeds of `news.feeds` (config.yaml), items published since yesterday 00:00
   (Paris time). Feeds only keep their latest items, so today's are kept too: in the morning, that is
   "yesterday's news".
2. `propose_ideas`: three angles, each built on one or a few headlines.
3. `write_scenario`: the pseudo-script of the chosen idea, with the library characters it uses and
   the new characters to create (described like the library ones, in 1789 costume).
Nothing here creates a project or a character: the API does it when the author asks.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field

from animstudio.core.config import AppConfig
from animstudio.core.series import Series, load_series, rules, stance_rules
from animstudio.core.schemas import Character, is_public_figure
from animstudio.llm.base import LLMClient
from animstudio.pipeline.story import word_count

PARIS = ZoneInfo("Europe/Paris")
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AnimStudio-news"
ATOM = "{http://www.w3.org/2005/Atom}"

# Rough token budget (input, output) of each call, for the price shown when the LLM is paid.
TOKENS = {"news_ideas": (6_000, 1_200), "news_scenario": (4_000, 2_500)}

# The comic tradition the agent follows, and what it never laughs at.
# The satire rules, the series, its language, opening and ending: serie.yaml (core/series.py), one file
# every agent reads.


# Headlines the agent never sees: the local model does not follow the satire rules reliably enough
# (Dec 2026: an idea built on a death after an ambulance delay, another on a slap before a trial).
# Word starts, matched on the title and the summary; a few political headlines are lost with them.
# Judicial words (trial, conviction, investigation) are allowed: public figures' cases are fair game,
# and crimes against people are still caught by the words for the crime itself.
SENSITIVE = re.compile(
    r"\b(morte?s?\b|meurt|décè|décéd|tuée?s?\b|tuer\b|homicide|meurtr|assassin|attentat|terroris|viol|agress|gifl|"
    r"frapp|poignard|fusillade|accident|victime|drame|tragédi|suicid|pédo|enfant|mineure?s?\b|bébé|cancer|"
    r"incendie|noyade|disparue?s?\b|guerre|bombard|otage)", re.IGNORECASE)


def sensitive(title: str, summary: str = "") -> bool:
    return SENSITIVE.search(f"{title} {summary}") is not None


class Headline(BaseModel):
    id: int
    source: str
    title: str
    summary: str = ""
    link: str = ""
    published: datetime


def _clean(text: str | None, limit: int = 320) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _published(item: ET.Element) -> datetime | None:
    raw = item.findtext("pubDate") or item.findtext(f"{ATOM}published") or item.findtext(f"{ATOM}updated")
    if not raw:
        return None
    try:
        d = parsedate_to_datetime(raw) if "," in raw else datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=PARIS)


def parse_feed(raw: bytes, source: str) -> list[dict]:
    """RSS 2.0 or Atom items: title, summary, link, published (items without a date are skipped)."""
    root = ET.fromstring(raw)
    items = []
    for it in [*root.iter("item"), *root.iter(f"{ATOM}entry")]:
        when = _published(it)
        title = _clean(it.findtext("title") or it.findtext(f"{ATOM}title"), 200)
        if not when or not title:
            continue
        link = it.findtext("link") or ""
        if not link and (atom_link := it.find(f"{ATOM}link")) is not None:
            link = atom_link.get("href", "")
        summary = _clean(it.findtext("description") or it.findtext(f"{ATOM}summary"))
        items.append({"source": source, "title": title, "summary": summary if summary != title else "",
                      "link": link.strip(), "published": when})
    return items


def window_start(today: date) -> datetime:
    return datetime.combine(today - timedelta(days=1), time(0, 0), PARIS)


def select_headlines(items: list[dict], start: datetime, per_feed: int, limit: int) -> tuple[list[Headline], int]:
    """Items since `start`, newest first, at most `per_feed` per source, one per title, without the
    sensitive ones; and how many sensitive ones were set aside."""
    seen, per_source, kept, excluded = set(), {}, [], 0
    for it in sorted((i for i in items if i["published"] >= start), key=lambda i: i["published"], reverse=True):
        key = re.sub(r"\W+", " ", it["title"].lower()).strip()
        if key in seen or per_source.get(it["source"], 0) >= per_feed:
            continue
        if sensitive(it["title"], it["summary"]):
            seen.add(key)
            excluded += 1
            continue
        seen.add(key)
        per_source[it["source"]] = per_source.get(it["source"], 0) + 1
        kept.append(it)
    return [Headline(id=i + 1, **it) for i, it in enumerate(kept[:limit])], excluded


def fetch_headlines(cfg: AppConfig, today: date,
                    client: httpx.Client | None = None) -> tuple[list[Headline], list[str], int]:
    """Headlines of every feed since yesterday 00:00, the feeds that could not be read, and the number
    of sensitive headlines set aside."""
    http = client or httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    items, failed = [], []
    try:
        for feed in cfg.news.feeds:
            try:
                r = http.get(feed.url)
                r.raise_for_status()
                items += parse_feed(r.content, feed.name)
            except (httpx.HTTPError, ET.ParseError) as e:
                failed.append(f"{feed.name} : {type(e).__name__}")
    finally:
        if client is None:
            http.close()
    kept, excluded = select_headlines(items, window_start(today), cfg.news.per_feed, cfg.news.max_headlines)
    return kept, failed, excluded


def sample_headlines(today: date) -> list[Headline]:
    """Offline headlines (simulation mode and tests): no network call."""
    when = window_start(today) + timedelta(hours=10)
    titles = [("Exemple (simulation)", "Le gouvernement annonce une nouvelle taxe sur le pain",
               "Le ministre de l'Économie veut taxer la baguette pour réduire le déficit."),
              ("Exemple (simulation)", "Débat houleux à l'Assemblée sur le budget",
               "Les oppositions dénoncent un budget « de rigueur »."),
              ("Exemple (simulation)", "Un sondage place trois candidats à égalité pour 2027", "")]
    return [Headline(id=i + 1, source=s, title=t, summary=d, published=when) for i, (s, t, d) in enumerate(titles)]


# --- LLM ------------------------------------------------------------------------------

def _library(chars: list[Character], featured: set[str] = frozenset()) -> str:
    """The characters already made; those of the idea (featured slugs) keep their whole personality, which can carry
    what the satire needs (David Lisnard's 'Macron bis' persona, 15 Dec 2026), the others a short line."""
    lines = ["## Personnages déjà créés (identifiants entre crochets, à reprendre tels quels)"]
    for c in chars:
        who = c.personality.strip() or c.description.strip()
        lines.append(f"- [{c.slug}] {c.name} : {who if c.slug in featured else who[:220]}")
    return "\n".join(lines)


def _cult(chars: list[Character], slugs: list[str]) -> str:
    """The cult elements of the episode's characters, for the writer to pick from (empty: no section)."""
    picked = [c for c in chars if c.slug in slugs and c.cult]
    if not picked:
        return ""
    lines = ["## Éléments cultes des personnages prévus",
             "Des faits publics de chaque personnage : phrases célèbres, manies, image publique. Pioche seulement ceux "
             "qui servent cet épisode et son actualité, un ou deux par personnage au plus, jamais tous ; un élément "
             "qui commence par « Jamais » est un sujet interdit."]
    for c in picked:
        lines += [f"### {c.name} [{c.slug}]"] + [f"- {x}" for x in c.cult]
    return "\n".join(lines)


def _headlines(items: list[Headline]) -> str:
    lines = ["## Titres de l'actualité (depuis hier)"]
    for h in items:
        text = f"[{h.id}] ({h.source}, {h.published.astimezone(PARIS):%d/%m %H:%M}) {h.title}"
        lines.append(text + (f" — {h.summary}" if h.summary else ""))
    return "\n".join(lines)


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def named(name: str, text: str) -> bool:
    """The script names this character: one of its words of 4 letters or more, also when the script
    splits it ("Lepen" / "LE PEN")."""
    low = text.lower()
    words = [w for w in re.findall(r"[\w'-]+", name.lower()) if len(w) >= 4]
    return any(re.search(rf"\b{re.escape(w)}\b", low) or _key(w) in _key(text) for w in words)


def _display(value: str) -> str:
    """A name the model wrote as an identifier ("vincent-bollore") back to a readable one."""
    return value.replace("-", " ").title() if re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", value) else value


def _slug_of(value: str, chars: list[Character]) -> str | None:
    """A library slug from a slug or a name written by the model ("[lena]", "Léna", "Marine Le Pen")."""
    v = _key(value)
    return next((c.slug for c in chars if v in (_key(c.slug), _key(c.name))), None)


NEWS_SYSTEM = """Tu es l'auteur d'une série satirique en dessin animé. Chaque matin, tu lis l'actualité de la veille et tu
proposes des épisodes drôles et compréhensibles en une minute sur un téléphone. Tu écris en français."""


class IdeaOut(BaseModel):
    title: str = Field(description="Titre de l'épisode, court et drôle")
    headline_ids: list[int] = Field(description="Numéros des titres d'actualité dont l'idée part (1 à 3)")
    news: str = Field(description="Le fait d'actualité réel, en une phrase neutre")
    angle: str = Field(description="L'idée comique : la transposition en 1789 et le gag, en deux ou trois phrases")
    characters: list[str] = Field(description="Identifiants des personnages déjà créés qui jouent dans l'épisode")
    new_characters: list[str] = Field(description="Noms des personnages à créer (personnalités publiques absentes "
                                                  "de la liste, ou rôles nouveaux) ; liste vide si aucun")


class IdeasOut(BaseModel):
    ideas: list[IdeaOut]


def _series(cfg: AppConfig) -> Series:
    return load_series(cfg.root)


def ideas_request(cfg: AppConfig, headlines: list[Headline], chars: list[Character], count: int) -> str:
    s = _series(cfg)
    return "\n\n".join([
        "## La série", s.universe.strip(),
        _library(chars), _headlines(headlines),
        "## Règles de la satire", rules(s.satire),
        *(["## Le sujet", rules(s.subject)] if s.subject else []),
        f"## Ta tâche\nPropose {count} idées d'épisodes, chacune sur un sujet différent. Choisis les sujets qui parlent "
        "au plus grand nombre et qui se prêtent à un gag visuel. Réutilise de préférence les personnages déjà créés ; "
        "propose un nouveau personnage seulement si le sujet l'exige (une personnalité publique au cœur de l'actualité, "
        "absente de la liste). Léna peut servir de témoin ou de narratrice. Cite les numéros des titres utilisés. "
        "Écarte tout titre que les règles de la satire interdisent.",
    ])


def check_ideas(headlines: list[Headline], chars: list[Character], count: int):
    ids = {h.id for h in headlines}

    def check(out: IdeasOut) -> list[str]:
        # Small slips are fixed here rather than sent back: a name instead of an identifier, an
        # existing character listed as new, a missing one listed as existing.
        for idea in out.ideas:
            idea.headline_ids = list(dict.fromkeys(idea.headline_ids))[:3]
            every = [_display(x) for x in idea.characters + idea.new_characters]
            idea.characters = list(dict.fromkeys(k for k in map(lambda x: _slug_of(x, chars), every) if k))
            idea.new_characters = list(dict.fromkeys(x for x in every if not _slug_of(x, chars)))
        problems = [] if len(out.ideas) == count else [f"il faut exactement {count} idées"]
        for n, idea in enumerate(out.ideas, 1):
            if not idea.headline_ids or set(idea.headline_ids) - ids:
                problems.append(f"idée {n} : numéros de titres absents ou inconnus ({idea.headline_ids})")
            if not idea.characters and not idea.new_characters:
                problems.append(f"idée {n} : aucun personnage")
        return problems
    return check


def propose_ideas(llm: LLMClient, cfg: AppConfig, headlines: list[Headline], chars: list[Character],
                  count: int = 3) -> list[IdeaOut]:
    def mock() -> IdeasOut:
        slugs = [c.slug for c in chars][:2]
        return IdeasOut(ideas=[IdeaOut(title=f"(simulation) {h.title[:40]}", headline_ids=[h.id], news=h.title,
                                       angle="Transposé en 1789 : Léna commente la nouvelle au comptoir.",
                                       characters=slugs, new_characters=[] if slugs else ["Léna"])
                               for h in (headlines * count)[:count]])
    return llm.structured(output_model=IdeasOut, system=NEWS_SYSTEM, user=ideas_request(cfg, headlines, chars, count),
                          purpose="news_ideas", check=check_ideas(headlines, chars, count), mock_answer=mock).ideas


class CastOut(BaseModel):
    slug: str = Field(description="Identifiant d'un personnage déjà créé")
    role: str = Field(description="Son rôle dans cet épisode, une phrase")


class NewCharacterOut(BaseModel):
    name: str = Field(description="Nom affiché, par exemple le nom de la personnalité")
    public_figure: bool = Field(description="true si c'est une personnalité publique réelle")
    role: str = Field(description="Son rôle dans cet épisode, une phrase en français")
    description: str = Field(description="En anglais : âge, carrure, visage, cheveux, signes distinctifs "
                                         "reconnaissables, comme les personnages déjà créés ; sans vêtements")
    outfit: str = Field(description="En anglais : son costume de 1789, qui évoque sa fonction d'aujourd'hui")
    personality: str = Field(description="En anglais : son personnage transposé en 1789, son titre, ses manies")
    voice_notes: str = Field(description="En anglais : timbre, débit, intonation de sa voix")


HOOK_TRIES = 5          # hooks written and scored before the best one is developed (retention analysis, 17 Dec 2026)
HOOK_MECHANICS = ["règle absurde", "puissant au quotidien", "conflit déjà lancé", "révélation"]
FIRST_LINE_WORDS = 8    # the first line names the anomaly in this many words at most


class HookTryOut(BaseModel):
    mechanic: str = Field(description=f"La mécanique d'accroche : {', '.join(HOOK_MECHANICS)}")
    line: str = Field(description=f"La première réplique, {FIRST_LINE_WORDS} mots au plus, qui nomme l'anomalie")
    first_image: str = Field(description="Ce que montre la première image, en mouvement")
    score: int = Field(description="Sa note sur 16 selon la grille de contrôle")


class ScenarioOut(BaseModel):
    thesis: str = Field(default="", description="Avant d'écrire, en une ou deux phrases : ce que l'idée de l'auteur affirme "
                                                "(dans son sens, pas l'inverse), qui la porte dans l'épisode et ce qu'elle dénonce")
    situation: str = Field(default="", description="La situation concrète du quotidien où l'actualité se joue (payer, "
                                                   "faire la queue, travailler, se déplacer, se loger, manger), en une phrase")
    hooks: list[HookTryOut] = Field(default_factory=list, description=f"{HOOK_TRIES} accroches différentes, notées")
    hook: str = Field(default="", description="La première réplique de l'accroche retenue (la mieux notée), qui ouvre le script")
    title: str
    logline: str = Field(description="L'épisode en une phrase")
    script: str = Field(description="Pseudo-scénario en français : une ligne par moment, « Temps | Plan | Action | "
                                    "Dialogue », chaque moment sur sa propre ligne, les répliques entre guillemets précédées du NOM en majuscules")
    cast: list[CastOut] = Field(description="Personnages déjà créés qui jouent")
    new_characters: list[NewCharacterOut] = Field(description="Personnages à créer ; liste vide si aucun")


def scenario_request(cfg: AppConfig, idea: IdeaOut, headlines: list[Headline], chars: list[Character],
                     duration_s: int, notes: str = "", stance: str = "") -> str:
    """`stance`: the slug of who is right in this episode, when the author gives it to someone else than Léna."""
    used = [h for h in headlines if h.id in idea.headline_ids]
    words = int(duration_s * 2.5)
    s = _series(cfg)
    # a character "to create" may have been made since the idea (the project creates it): it is featured too
    wanted = {n.strip().lower() for n in idea.new_characters}
    featured = set(idea.characters) | {c.slug for c in chars if c.name.strip().lower() in wanted}
    return "\n\n".join([
        "## La série", s.universe.strip(),
        _library(chars, featured), *([_headlines(used)] if used else []),
        "## Règles de la satire", rules(s.satire),
        "## Comment on parle", rules(s.language),
        *(["## Le sujet", rules(s.subject)] if s.subject else []),
        "## Ouverture (les 3 premières secondes)", rules(s.opening),
        *(["## Le déroulé de l'épisode", rules(s.rhythm)] if s.rhythm else []),
        "## Fin", rules(s.ending),
        *([stance_rules(right)] if (right := next((c.name for c in chars if c.slug == stance), "")) else []),
        *([cult] if (cult := _cult(chars, idea.characters)) else []),
        f"## L'idée retenue\nTitre : {idea.title or 'à trouver'}\n"
        + (f"Fait réel : {idea.news}\nAngle : {idea.angle}\n" if idea.news else
           f"Idée de l'auteur, à étoffer sans trahir son intention : {idea.angle}\n"
           "Lis-la comme un argument, dans le sens où l'auteur l'écrit, et résume-la dans thesis avant d'écrire. Une "
           "phrase en « si X, on ferait Y » est souvent un raisonnement par l'absurde : comme on fait l'inverse de Y, "
           "l'auteur affirme que X est faux. "
           + (f"Cette thèse est celle de {right} : il la porte telle quelle et ne défend jamais la position qu'elle "
              "dénonce.\n" if right else "\n"))
        + f"Personnages prévus : {', '.join(idea.characters) or 'aucun'}"
        + (f" ; à créer : {', '.join(idea.new_characters)}" if idea.new_characters else "")
        + (f"\nPersonnalités réelles (l'une d'elles ouvre l'épisode) : {', '.join(real)}" if (real := real_people(idea, chars)[0]) else "")
        + (f"\nPersonnages inventés (jamais en ouverture) : {', '.join(fake)}" if (fake := real_people(idea, chars)[1]) else ""),
        f"## Ta tâche\nÉcris le pseudo-scénario de cet épisode de {duration_s} secondes (format vertical 9:16). "
        "D'abord situation : la situation du quotidien où l'idée se joue. Puis hooks : "
        f"{HOOK_TRIES} accroches différentes ({', '.join(HOOK_MECHANICS)}), chacune avec sa première réplique "
        f"({FIRST_LINE_WORDS} mots au plus, qui nomme l'anomalie), sa première image en mouvement et sa note sur 16 "
        "selon la grille ci-dessous ; hook reprend la première réplique de la mieux notée, et le script ne développe "
        "qu'elle. Une ouverture et une fin qui suivent les règles ci-dessus (l'épisode tourne en boucle : la fin ramène "
        "au début), entre les deux le déroulé de l'épisode. "
        f"Au plus {words} mots de répliques au total (on parle à environ 2,5 mots par seconde), des répliques courtes. "
        "Peu de lieux (un ou deux), peu de personnages (deux à cinq). Chaque personnage nommé dans le scénario est "
        "soit dans cast, soit dans new_characters. cast ne contient que des identifiants de la liste des personnages "
        f"déjà créés ({', '.join(c.slug for c in chars)}) ; tout autre personnage va dans new_characters, avec sa "
        "description. Un nouveau personnage réel est décrit fidèlement (traits reconnaissables, sans caricature "
        "blessante) et habillé en 1789.",
        "## Grille de contrôle (chaque critère de 0 à 2)\n" + "\n".join(f"{i}. {c}" for i, c in enumerate(CRITERIA, 1)),
        *([f"## Consignes de l'auteur pour cette version (prioritaires sur l'angle et sur tes propres opinions)\n"
           f"{notes.strip()}"] if notes.strip() else []),
    ])


def author_idea(note: str, chars: list[Character]) -> IdeaOut:
    """A sentence or two the author jotted down (page Idées), as an idea the scenario agent can flesh out: no
    headline, the characters it names already cast."""
    return IdeaOut(title="", headline_ids=[], news="", angle=note.strip(),
                   characters=[c.slug for c in chars if named(c.name, note) or _surname(c.name, note)],
                   new_characters=[])


def _surname(name: str, text: str) -> bool:
    """The text names the character by a surname of short words ("Le Pen" for Marine Le Pen)."""
    words = name.split()[1:]
    return len(_key("".join(words))) >= 4 and re.search(rf"\b{r'[\s-]*'.join(map(re.escape, words))}\b", text,
                                                         re.IGNORECASE) is not None


def real_people(idea: IdeaOut, chars: list[Character]) -> tuple[list[str], list[str]]:
    """Names of the episode's real public figures (one of them opens it) and of its invented characters."""
    cast = [c for c in chars if c.slug in idea.characters]
    real = [c.name for c in cast if is_public_figure(c)] + list(idea.new_characters)
    return real, [c.name for c in cast if not is_public_figure(c)]


# The ending of a looping episode (serie.yaml, "La fin"): no farewell to the viewer in its last moment
GOODBYE = re.compile(r"clin d['’]\s*[œo]e?il|selfie|face (à la )?caméra|\bmoralité\b", re.IGNORECASE)
# Conspiracy clichés the series never puts in anyone's mouth, even to mock them (serie.yaml, "satire")
CONSPIRACY = re.compile(r"mondialist\w*|grand remplacement|nouvel ordre mondial|complot (juif|mondial)\w*|"
                        r"\b(les )?illuminati\b", re.IGNORECASE)


QUOTED = re.compile(r"[«\"“]\s*([^»\"”]+?)\s*[»\"”]")


def check_scenario(idea: IdeaOut, chars: list[Character], duration_s: int):
    by_slug = {c.slug: c for c in chars}
    max_words = int(duration_s * 2.5 * 3)          # the script also holds the staging, not only the lines

    def check(out: ScenarioOut) -> list[str]:
        # Same small fixes as for the ideas: names instead of identifiers, existing characters listed as new.
        for m in out.cast:
            m.slug = _slug_of(m.slug, chars) or m.slug
        for n in [n for n in out.new_characters if _slug_of(n.name, chars)]:
            out.cast.append(CastOut(slug=_slug_of(n.name, chars), role=n.role))
            out.new_characters.remove(n)
        out.cast = list({m.slug: m for m in out.cast}.values())
        for c in chars:              # speakers written as identifiers ("EMMANUELLE-MACRON-4 :")
            out.script = re.sub(rf"\b{re.escape(c.slug)}\b", c.name.upper(), out.script, flags=re.IGNORECASE)
        problems = [f"[{m.slug}] n'est pas dans la liste des personnages déjà créés : retire-le de cast et ajoute-le "
                    "dans new_characters avec son nom, son rôle et sa description complète"
                    for m in out.cast if m.slug not in by_slug]
        problems += [f"{by_slug[m.slug].name} est au casting mais n'apparaît pas dans le scénario" for m in out.cast
                     if m.slug in by_slug and not named(by_slug[m.slug].name, out.script)]
        problems += [f"{n.name} est à créer mais n'apparaît pas dans le scénario" for n in out.new_characters
                     if not named(n.name, out.script)]
        problems += [f"description de {n.name} vide" for n in out.new_characters if not n.description.strip()]
        if not out.cast and not out.new_characters:
            problems.append("aucun personnage")
        real = [c.name for c in chars if c.slug in {m.slug for m in out.cast} and is_public_figure(c)]
        real += [n.name for n in out.new_characters if n.public_figure]
        first = next((l for l in out.script.splitlines() if l.strip()), "")
        if real and not any(named(n, first) for n in real):
            problems.append(f"le premier moment doit montrer une personnalité réelle ({', '.join(real)}) ; les "
                            "personnages inventés et Léna n'ouvrent jamais un épisode")
        last = next((l for l in reversed(out.script.splitlines()) if l.strip()), "")
        opener = [n for n in real if named(n, first)]
        if opener and last is not first and not any(named(n, last) for n in opener):
            problems.append(f"l'épisode tourne en boucle : le dernier moment revient sur {opener[0]}, qui l'ouvre, au "
                            "même endroit et dans le même cadre qu'au premier moment (Léna place sa pique avant)")
        if m := GOODBYE.search(last):
            problems.append(f"le dernier moment ne dit pas au revoir (« {m.group(0)} ») : pas de clin d'œil, de "
                            "selfie ni de réplique face caméra, la dernière réplique relance la première")
        problems += [f"« {m.group(0)} » est un cliché complotiste, interdit même dans la bouche d'un personnage "
                     "ridicule : trouve-lui une autre excuse" for m in CONSPIRACY.finditer(out.script)]
        if word_count(out.script) > max_words:
            problems.append(f"scénario trop long ({word_count(out.script)} mots, au plus {max_words}) : raccourcis")
        if not out.situation.strip():
            problems.append("situation vide : la situation du quotidien où l'idée se joue, en une phrase")
        if len(out.hooks) != HOOK_TRIES:
            problems.append(f"{len(out.hooks)} accroches dans hooks : il en faut {HOOK_TRIES}, différentes et notées")
        if word_count(out.hook) > FIRST_LINE_WORDS + 1:
            problems.append(f"la réplique d'accroche fait {word_count(out.hook)} mots : {FIRST_LINE_WORDS} au plus")
        said = QUOTED.search(first)
        if said and word_count(said.group(1)) > FIRST_LINE_WORDS + 1:
            problems.append(f"la première réplique du script fait {word_count(said.group(1))} mots : {FIRST_LINE_WORDS} "
                            "au plus, elle nomme l'anomalie (la suite va au moment suivant)")
        return problems
    return check


# --- the control before generation (retention analysis, 17 Dec 2026) -----------------------------------------------
CRITERIA = ["L'anomalie se comprend sans le son", f"La première phrase fait {FIRST_LINE_WORDS} mots ou moins",
            "Elle fait naître une question précise", "La situation touche au quotidien",
            "Il se passe du nouveau toutes les 2 à 3 secondes", "La chute surprend et répond à l'accroche",
            "La fin s'enchaîne avec le début", "On a envie de l'envoyer à quelqu'un"]
PASS_SCORE = 12
MUST = (1, 3)           # criteria that fail the scenario on their own at 0


class CriterionOut(BaseModel):
    criterion: int = Field(description="Numéro du critère (1 à 8)")
    score: int = Field(description="0, 1 ou 2")
    why: str = Field(description="Pourquoi, en une phrase courte")


class ReviewOut(BaseModel):
    scores: list[CriterionOut] = Field(description="Les 8 critères, dans l'ordre")
    fix: str = Field(description="Ce qu'il faut réécrire pour gagner des points, concrètement, en français ; vide si rien")


class Scenario(ScenarioOut):
    review: dict | None = None      # the critic's scores: {total, passed, scores, fix, rewritten}


REVIEW_SYSTEM = """Tu es le critique d'une série satirique en vidéos verticales pour TikTok. Ton seul critère est le temps
de visionnage : chaque seconde doit donner une raison de rester jusqu'à la suivante. Tu notes sans complaisance, comme
un spectateur pressé qui fait défiler son fil. Tu écris en français."""


def review_request(sc: ScenarioOut) -> str:
    return "\n\n".join([
        f"## Le scénario\nTitre : {sc.title}\nSituation : {sc.situation}\nAccroche : {sc.hook}\n\n{sc.script}",
        "## Ta tâche\nNote chaque critère de 0 à 2 (0 : non, 1 : en partie, 2 : oui), en une phrase chacun, puis dis ce "
        "qu'il faut réécrire pour gagner des points (dans fix).\n" + "\n".join(f"{i}. {c}" for i, c in enumerate(CRITERIA, 1)),
    ])


def check_review(r: ReviewOut) -> list[str]:
    nums = sorted(c.criterion for c in r.scores)
    problems = [] if nums == list(range(1, len(CRITERIA) + 1)) else [f"il faut les {len(CRITERIA)} critères, une fois chacun"]
    return problems + [f"critère {c.criterion} : note {c.score}, entre 0 et 2" for c in r.scores if not 0 <= c.score <= 2]


def review_scenario(llm: LLMClient, sc: ScenarioOut) -> dict:
    out = llm.structured(output_model=ReviewOut, system=REVIEW_SYSTEM, user=review_request(sc), purpose="scenario_review",
                         check=check_review, mock_answer=lambda: ReviewOut(
                             scores=[CriterionOut(criterion=i, score=2, why="(simulation)") for i in range(1, 9)], fix=""))
    scores = sorted(out.scores, key=lambda c: c.criterion)
    total = sum(c.score for c in scores)
    return {"total": total, "passed": total >= PASS_SCORE and all(c.score > 0 for c in scores if c.criterion in MUST),
            "scores": [{"criterion": CRITERIA[c.criterion - 1], "score": c.score, "why": c.why} for c in scores],
            "fix": out.fix.strip()}


def critique(review: dict) -> str:
    """The critic's notes, as the author's directions for the rewrite."""
    low = [f"- {s['criterion']} : {s['score']}/2 ({s['why']})" for s in review["scores"] if s["score"] < 2]
    return (f"Le critique a noté cette version {review['total']}/16 (il faut {PASS_SCORE}, et jamais 0 aux critères "
            f"{' et '.join(map(str, MUST))}). Ce qui perd des points :\n" + "\n".join(low)
            + (f"\nÀ réécrire : {review['fix']}" if review["fix"] else ""))


def write_scenario(llm: LLMClient, cfg: AppConfig, idea: IdeaOut, headlines: list[Headline],
                   chars: list[Character], duration_s: int = 60, notes: str = "", stance: str = "") -> Scenario:
    """The scenario, scored by the critic; written again once with its notes when it fails, the better kept."""
    sc = _write_scenario(llm, cfg, idea, headlines, chars, duration_s, notes, stance)
    review = review_scenario(llm, sc)
    if not review["passed"]:
        again = _write_scenario(llm, cfg, idea, headlines, chars, duration_s,
                                f"{notes.strip()}\n\n{critique(review)}".strip(), stance)
        second = review_scenario(llm, again)
        if second["total"] >= review["total"]:
            sc, review = again, second
        review["rewritten"] = True
    return Scenario(**sc.model_dump(), review=review)


def _write_scenario(llm: LLMClient, cfg: AppConfig, idea: IdeaOut, headlines: list[Headline],
                    chars: list[Character], duration_s: int, notes: str, stance: str) -> ScenarioOut:
    def mock() -> ScenarioOut:
        cast = [CastOut(slug=s, role="(simulation) témoin") for s in idea.characters if s in {c.slug for c in chars}]
        new = [NewCharacterOut(name=n, public_figure=False, role="(simulation) témoin", description="young woman",
                               outfit="1789 baker's dress", personality="(simulation)", voice_notes="clear voice")
               for n in idea.new_characters]
        names = [c.name for c in chars if c.slug in idea.characters] + idea.new_characters
        script = "\n".join(f"0–5 s | Boulangerie | {n} au comptoir. | {n.upper()} : « {idea.news} »" for n in names)
        if names:               # the first line names the anomaly in a few words
            script = f"0–2 s | Boulangerie | {names[0]} au comptoir. | {names[0].upper()} : « Qui a volé le pain ? »\n{script}"
        hooks = [HookTryOut(mechanic=HOOK_MECHANICS[i % 4], line="Qui a volé le pain ?", first_image="(simulation)",
                            score=12) for i in range(HOOK_TRIES)]
        return ScenarioOut(title=idea.title, logline=idea.angle, script=script, cast=cast, new_characters=new,
                           situation="(simulation) faire la queue à la boulangerie", hooks=hooks, hook="Qui a volé le pain ?")
    return llm.structured(output_model=ScenarioOut, system=NEWS_SYSTEM,
                          user=scenario_request(cfg, idea, headlines, chars, duration_s, notes, stance), purpose="news_scenario",
                          check=check_scenario(idea, chars, duration_s), mock_answer=mock)


def estimate_usd(cfg: AppConfig, step: str) -> float:
    price = cfg.llm.prices_usd_per_mtok.get(cfg.llm.model)
    if price is None:
        return 0.0
    tin, tout = TOKENS[step]
    return round((tin * price.input + tout * price.output) / 1_000_000, 4)

