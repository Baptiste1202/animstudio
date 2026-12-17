"""Director agent: rereads one scene with the mode's staging rules (flexible) and proposes a better
staging: framing of the start image, acting, camera. It only proposes: nothing is saved here, the
author applies what they like. The dialogue and the story are never touched.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from animstudio.core.schemas import Scene, story_text
from animstudio.llm.base import LLMClient
from animstudio.pipeline.story import ACTION_POSE, MOTION_DETAIL, StoryContext, mentions, soften, staging_problems, unbracket, wide_framing


class DirectionOut(BaseModel):
    remarks: list[str] = Field(description="Ce qui ne va pas dans la mise en scène actuelle, en français, phrases courtes ; "
                                           "liste vide si la scène est déjà bonne")
    image_prompt: str = Field(description="Image de départ, en anglais, réécrite si besoin ; vide si elle l'était")
    animation_prompt: str = Field(description="Jeu des personnages et caméra, en anglais, gestes naturels, ceux qui "
                                              "écoutent réagissent, caméra fixe ou lente pendant une réplique ; "
                                              "se termine par 'no background music'")
    camera: str = Field(description="Valeur de plan et un seul mouvement de caméra, en anglais, quelques mots")
    end_image_prompt: str = Field("", description="Image de fin, en anglais : le cadrage où un mouvement lent arrive "
                                                  "(recul qui découvre la pièce, personnage qui entre ou apparaît), "
                                                  "jamais plus serré que l'image de départ, avec tous ses personnages ; "
                                                  "vide si le mouvement n'a pas à finir sur un cadrage précis")


# Wordless acting barely reads in the clips (episode 6: a startle "jumping slightly", a look "sparkling with irony"
# that showed nothing): the face is written as visible muscle moves, and a comic reaction is broad, in place.
SILENT_ACTING = ("Le jeu muet passe mal en vidéo : décris chaque expression concrètement et en grand, comme un acteur "
                 "de dessin animé (« she raises one eyebrow high and looks sideways at him, lips pursed, suspicious »), "
                 "jamais un état intérieur (irony in her eyes, sceptical) ni un mot qui l'éteint (slightly, subtle, "
                 "a little, faint). Une réaction comique est franche, sur place : un sursaut, c'est les épaules qui "
                 "remontent d'un coup, la tête qui part en arrière, les yeux qui s'ouvrent grand ; le visage et les "
                 "épaules jouent, sans sauter ni courir. Elle reste humaine : jamais de grimace, d'yeux exorbités, de "
                 "bouche béante ni de « to the maximum » (épisode 7 : des visages effrayants). Léna garde toujours un "
                 "beau visage : sourire en coin, clin d'œil, sourcil levé.")


DIRECTOR_SYSTEM = """Tu es le metteur en scène d'un dessin animé vertical (9:16) pour TikTok. On te donne une scène déjà
écrite. Tu améliores sa mise en scène : cadrage, place des personnages, regards, jeu, caméra. Tu ne changes ni
l'histoire, ni les répliques, ni les personnages présents, ni le lieu, ni les accessoires importants. Les règles sont
souples : tu peux garder une exception si elle sert le gag ou l'émotion, en le disant dans les remarques. Si la scène
est déjà bonne, tu la rends telle quelle."""


def director_request(ctx: StoryContext, scene: Scene) -> str:
    names = {m.slug: c.name for m, c in ctx.cast}
    scenes = sorted(ctx.project.scenes, key=lambda s: s.order)
    before = next((s.summary for s in reversed(scenes) if s.order < scene.order), "")
    nxt = next((s for s in scenes if s.order > scene.order), None)
    after = nxt.summary if nxt else ""
    off = [names.get(d.character, d.character) for d in scene.dialogues if d.character not in scene.characters]
    lines = ["## Règles de mise en scène (souples)", *[f"- {r}" for r in ctx.mode.staging.rules], "",
             f"## Scène {scene.order + 1} ({scene.duration_s:g} s)"]
    if before:
        lines.append(f"Scène d'avant : {before}")
    lines.append(f"Ce qui se passe : {scene.summary}")
    if after:
        lines.append(f"Scène d'après : {after}")
    first = scenes[0] if scenes else None
    if ctx.project.settings.loop and nxt is None and first is not None and first is not scene:
        lines.append("C'est la dernière scène et l'épisode tourne en boucle : le plan finit exactement sur l'image de "
                     f"départ de la scène 1 ({first.image_prompt.strip() or 'son image'}), donnée au modèle vidéo comme "
                     "image de fin. L'image de départ de cette scène en est proche (même lieu, même axe, même "
                     "personnage), l'animation y ramène (même place, même attitude) ; laisse end_image_prompt vide.")
    if nxt and nxt.use_last_image:
        arriving = [names.get(x, x) for x in nxt.characters if x not in scene.characters]
        lines.append("La scène d'après démarre sur la dernière image de celle-ci (plan enchaîné)"
                     + (f" : l'image de fin doit déjà montrer {', '.join(arriving)}, qui arrive." if arriving else "."))
    loc = next((l for l in ctx.project.bible.locations if l.name.strip().lower() == scene.location.strip().lower()), None)
    if loc:
        axis = next((v for v in ctx.views(loc.name) if v.id == scene.view), None)
        lines.append(f"Lieu : {loc.name} ({loc.description.strip().rstrip('.')})"
                     + (f" ; axe de caméra : {axis.name} ({axis.description})" if axis else "")
                     + ". Le décor de l'image reste ce lieu, vu de cet axe : n'en invente pas d'autre (palais, bureau...).")
    lines.append(f"Personnages à l'image : {', '.join(names.get(s, s) for s in scene.characters) or 'aucun'}.")
    lines += [f"Réplique de {names.get(d.character, d.character)} ({d.emotion}) : {d.line}" for d in scene.dialogues]
    if off:
        lines.append(f"Parle hors champ, ne doit pas être dessiné : {', '.join(dict.fromkeys(off))}.")
    if scene.use_last_image and scene.order > 0:
        lines.append("Cette scène continue la précédente : son image de départ n'est pas à écrire (laisse image_prompt vide).")
    elif not scene.image_prompt.strip():
        lines.append("Son image de départ n'est pas encore écrite (la scène partait de la dernière image d'une autre) : "
                     "écris image_prompt, ce qu'on voit au début du plan (qui, où, cadrage, attitude).")
    lines += [f"Image de départ actuelle : {scene.image_prompt or '(vide)'}",
              f"Animation actuelle : {scene.animation_prompt or '(vide)'}",
              f"Caméra actuelle : {scene.camera or '(vide)'}",
              f"Image de fin actuelle : {scene.end_image_prompt or '(aucune)'}", "",
              "Écris chaque prompt au propre, complet, sans renvoyer à l'ancien. L'image de départ nomme chaque personnage "
              "visible avec sa place, son orientation (facing camera, three-quarter view), son regard et son expression. "
              "Un personnage dessiné en entier n'apparaît qu'une fois. Le prompt d'animation dit qui fait quoi, dans l'ordre. "
              + MOTION_DETAIL + " Ceux qui écoutent réagissent (hochement, regard, respiration), jamais immobiles. "
              "Puis la caméra : fixe ou lente (slow push-in, gentle handheld) pendant une réplique, mouvement à vitesse "
              "naturelle sinon (travelling, recul lent, panoramique), jamais rapide (fast, quick, whip, crash zoom). "
              "Réduis-le à une action par personnage et retire les sauts, les courses et les grands gestes de bras "
              "(springs, jumps, leaps, runs, wildly), même s'ils sont dans l'ancien prompt. " + SILENT_ACTING + " Si deux "
               "personnages se répondent dans le même plan, la caméra est fixe. Propose une image de fin seulement quand un "
               "mouvement lent doit arriver sur un cadrage précis (recul qui découvre la pièce, quelqu'un qui entre, révélation) : "
               "jamais plus serrée que l'image de départ (un gros plan est une autre scène) et avec tous ses "
               "personnages ; sinon laisse-la vide : un simple push-in vers un visage n'en a pas besoin ; si la scène d'après est enchaînée, l'image de fin montre ceux qui y arrivent. Chaque remarque cite un défaut réellement écrit dans les prompts "
              "actuels : n'en invente pas."]
    return "\n".join(lines)


def check_direction(ctx: StoryContext, scene: Scene):
    names = {m.slug: c.name for m, c in ctx.cast}

    def check(d: DirectionOut) -> list[str]:
        d.image_prompt, d.animation_prompt, d.end_image_prompt = (
            unbracket(t, names) for t in (d.image_prompt, d.animation_prompt, d.end_image_prompt))
        d.camera, d.animation_prompt = soften(d.camera), soften(d.animation_prompt)
        prev = max((s for s in ctx.project.scenes if s.order < scene.order), key=lambda s: s.order, default=None)
        start = prev.end_image_prompt if scene.use_last_image and prev else d.image_prompt
        problems = staging_problems(d.camera, d.animation_prompt, start, d.end_image_prompt,
                                    [names.get(s, s) for s in scene.characters],
                                    [n for s, n in names.items() if s not in scene.characters])
        if scene.dialogues and (wide := wide_framing(d)):
            problems.append(f"plan large sur une réplique (« {wide} ») : plan moyen, rapproché ou gros plan")
        # a chained shot starts on the previous shot's last frame: no start image of its own to write
        own_start = bool(scene.image_prompt.strip()) or not (scene.use_last_image and scene.order > 0)
        if bool(d.image_prompt.strip()) != own_start:
            problems.append(f"image_prompt doit être {'rempli' if own_start else 'vide'}")
        if not d.animation_prompt.strip():
            problems.append("animation_prompt vide")
        elif "no background music" not in d.animation_prompt.lower():
            problems.append("animation_prompt doit se terminer par 'no background music'")
        if d.image_prompt.strip():
            problems += [f"image_prompt ne nomme pas {names[s]}" for s in scene.characters
                         if s in names and not mentions(names[s], d.image_prompt)]
        return problems
    return check


def direct(llm: LLMClient, ctx: StoryContext, scene: Scene) -> DirectionOut:
    def mock() -> DirectionOut:
        anim = scene.animation_prompt.strip() or "calm natural movements"
        return DirectionOut(remarks=["(simulation) Visage du personnage qui parle à garder visible."],
                            image_prompt=scene.image_prompt and
                            f"{scene.image_prompt} {', '.join(c.name for m, c in ctx.cast if m.slug in scene.characters)}",
                            animation_prompt=anim if "no background music" in anim.lower() else anim + ", no background music",
                            camera=scene.camera or "medium shot, static", end_image_prompt=scene.end_image_prompt)
    return llm.structured(output_model=DirectionOut, system=DIRECTOR_SYSTEM, user=director_request(ctx, scene),
                          purpose="direct", project_id=ctx.project.id, check=check_direction(ctx, scene), mock_answer=mock)


# --- Staging fitted to the drawn image ---------------------------------------------------------------
# The animation prompt is written with the scenario, before any image exists. Once the start image is
# drawn (or replaced), a vision model looks at it and rewrites the motion so it can be played from that
# exact picture: same story beat, same lines, gestures that start from the positions actually drawn.

class ImageStagingOut(BaseModel):
    seen: str = Field(description="Ce que montre l'image, en français, une ou deux phrases : qui est où, à quelle "
                                  "distance des objets, ce que chacun tient, vers où il regarde")
    fits_story: bool = Field(description="false si l'image empêche de raconter la scène (personnage qui parle absent, "
                                         "mauvais lieu, action principale impossible même adaptée, objet d'aujourd'hui "
                                         "que l'histoire ne prévoit pas : téléphone, écran ; personnage dessiné deux "
                                         "fois ou personne qui n'est pas prévue) ou si elle ne se "
                                         "lit pas sur un téléphone (personnages minuscules, visage de celui qui parle "
                                         "caché ou perdu dans la foule, visage dans le bas de l'image ou au bord droit)")
    remarks: list[str] = Field(description="Ce qui a été changé dans l'animation et pourquoi, en français, phrases "
                                           "courtes ; liste vide si l'ancienne animation allait déjà avec l'image")
    animation_prompt: str = Field(description="Jeu des personnages et caméra, en anglais, jouable depuis cette image ; "
                                              "se termine par 'no background music'")
    camera: str = Field(description="Valeur de plan et un seul mouvement de caméra, en anglais, quelques mots")


IMAGE_STAGING_SYSTEM = """Tu es le metteur en scène d'un dessin animé vertical (9:16) pour TikTok. L'image de départ d'une
scène vient d'être dessinée : tu la regardes et tu réécris le prompt d'animation pour qu'il se joue à partir de cette
image exacte. Le modèle vidéo part de l'image : un personnage ne peut pas toucher un objet trop loin de lui, ni montrer
un visage caché, ni tenir un accessoire qu'il n'a pas. Tu gardes le sens de la scène, les répliques et les
personnages. L'action principale de « Ce qui se passe » est celle de l'auteur : l'animation la montre telle quelle,
et tu ne la remplaces jamais par une autre plus facile (« tournoyer au-dessus de la tête » n'est pas « brandir ») ; si
l'image l'empêche (mains prises, objet absent, mauvais cadrage), fits_story à false, tu dis dans les remarques ce que
l'image doit montrer, et tu écris quand même l'action. Seuls les détails s'adaptent à l'image (trop loin du comptoir
pour le frapper avec la baguette : elle pointe la baguette vers la foule). Un selfie (bras tendu, téléphone hors champ) se joue caméra à la main, face à elle, sans couper le cadrage.
Hors selfie, un objet d'aujourd'hui dessiné par erreur (téléphone, écran, ordinateur) est une image ratée, pas un
accessoire : tu le dis (fits_story à false) et tu ne bâtis pas le jeu dessus (un geste prévu dans le vide reste
dans le vide). De même pour un personnage dessiné deux fois ou une personne qui n'est pas prévue à l'image :
l'image est ratée (fits_story à false), et tu ne leur donnes aucun rôle dans l'animation.
Le film se regarde sur un téléphone, dans TikTok : vérifie aussi que les personnages de la scène sont grands
dans l'image et que le visage de celui qui parle se voit ; sinon dis-le dans les remarques (image à refaire
plus serrée). Si l'ancienne animation va déjà avec l'image et donne des gestes explicites, tu la rends telle
quelle ; une animation vague (un état, une pose tenue) est à réécrire."""


def image_staging_request(ctx: StoryContext, scene: Scene, image_b64: str) -> list[dict]:
    names = {m.slug: c.name for m, c in ctx.cast}
    lines = [f"## Scène {scene.order + 1} ({scene.duration_s:g} s)", f"Ce qui se passe : {scene.summary}",
             f"Personnages prévus à l'image : {', '.join(names.get(s, s) for s in scene.characters) or 'aucun'}."]
    lines += [f"Réplique de {names.get(d.character, d.character)} ({d.emotion}) : {d.line}" for d in scene.dialogues]
    if getattr(ctx.project, "mode", "") == "musique" and scene.on_beat:
        lines.append("Plan « en rythme » : les personnages dansent sur la musique pendant tout le plan (balancement des "
                     "hanches et des épaules, tête qui hoche sur chaque temps, bras qui suivent) ; l'animation décrit cette "
                     "danse, jamais une pose immobile ou figée.")
    if getattr(ctx.project, "mode", "") == "musique" and scene.dialogues and not scene.lips_off:
        # 17 Dec 2026, Le Boulet scene 1: "her lips firmly set" kept Marine's mouth shut over her line
        lines.append("Clip musical : ces répliques sont chantées, la chanson est la bande-son du plan. Celui qui chante "
                     "n'a jamais la bouche fermée ni les lèvres serrées dans l'animation ; ne décris pas ses lèvres.")
    lines += [f"Prompt qui a servi à dessiner l'image : {scene.image_prompt or '(image importée)'}",
              f"Animation actuelle : {scene.animation_prompt or '(vide)'}",
              f"Caméra actuelle : {scene.camera or '(vide)'}", "",
              "Décris d'abord ce que montre l'image, puis écris l'animation : qui fait quoi, dans l'ordre, à vitesse "
              "naturelle. " + MOTION_DETAIL + " Ceux qui écoutent réagissent (hochement, regard, "
              "respiration), jamais immobiles. Puis la caméra : fixe ou lente pendant une réplique, à vitesse naturelle "
              "sinon, jamais rapide (fast, quick, whip, crash zoom). " + SILENT_ACTING + " "
              "Les répliques ne vont pas dans le prompt d'animation."]
    return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
            {"type": "text", "text": "\n".join(lines)}]


def check_image_staging(d: ImageStagingOut) -> list[str]:
    if not d.animation_prompt.strip():
        return ["animation_prompt vide"]
    if "no background music" not in d.animation_prompt.lower():
        return ["animation_prompt doit se terminer par 'no background music'"]
    return []


def stage_from_image(llm: LLMClient, ctx: StoryContext, scene: Scene, image_b64: str) -> ImageStagingOut:
    def mock() -> ImageStagingOut:
        anim = scene.animation_prompt.strip() or "calm natural movements"
        return ImageStagingOut(seen="(simulation) image non regardée", fits_story=True, remarks=[],
                               animation_prompt=anim if "no background music" in anim.lower()
                               else anim + ", no background music", camera=scene.camera or "medium shot, static")
    return llm.structured(output_model=ImageStagingOut, system=IMAGE_STAGING_SYSTEM,
                          user=image_staging_request(ctx, scene, image_b64), purpose="stage_from_image",
                          project_id=ctx.project.id, check=_unbracketed(ctx, check_image_staging), mock_answer=mock)


def _unbracketed(ctx: StoryContext, check):
    names = {m.slug: c.name for m, c in ctx.cast}

    def wrapped(d: ImageStagingOut) -> list[str]:
        d.animation_prompt = soften(unbracket(d.animation_prompt, names))
        d.camera = soften(d.camera)
        return check(d)
    return wrapped


# --- Prompts following the scene's story -------------------------------------------------------------
# The author changes what happens or a line in French: the English prompts written for the old version must
# tell the new one before the image is drawn and the scene animated. The fewer changes the better: an image
# prompt left word for word keeps the image already drawn.

class FollowOut(BaseModel):
    remarks: list[str] = Field(description="Ce qui a été changé dans les prompts et pourquoi, en français, phrases "
                                           "courtes ; liste vide si les prompts racontaient déjà la scène")
    image_prompt: str = Field(description="Image de départ, en anglais, recopiée mot pour mot si elle convient "
                                          "encore ; vide si elle l'était")
    end_image_prompt: str = Field("", description="Image de fin, en anglais, recopiée mot pour mot si elle convient "
                                                  "encore ; vide si elle l'était, sauf quand la scène découvre un "
                                                  "cadrage absent de l'image de départ (voir la consigne)")
    animation_prompt: str = Field(description="Jeu des personnages et caméra, en anglais ; se termine par "
                                              "'no background music'")
    camera: str = Field(description="Valeur de plan et un seul mouvement de caméra, en anglais, quelques mots")


FOLLOW_SYSTEM = """Tu es le metteur en scène d'un dessin animé vertical (9:16) pour TikTok. L'auteur a écrit en français
ce qui se passe dans une scène et ses répliques ; les prompts en anglais qui servent à dessiner l'image et à animer
la scène doivent raconter exactement cela. Tu corriges seulement ce qui ne colle pas avec la scène telle que l'auteur
l'a écrite (action, accessoires, expressions, regards, qui fait quoi) et tu recopies mot pour mot tout ce qui va
encore : une image de départ recopiée à l'identique n'est pas redessinée. Tu ne changes ni l'histoire, ni les
répliques, ni les personnages présents, ni le lieu.
L'image de départ : """ + ACTION_POSE + """
Si l'image de départ ne montre pas l'action ainsi, tu la réécris."""


def follow_request(ctx: StoryContext, scene: Scene, before: str) -> str:
    names = {m.slug: c.name for m, c in ctx.cast}

    def tell(text: str) -> str:              # story_text with names instead of slugs
        for slug, name in names.items():
            text = text.replace(f"\n{slug} (", f"\n{name} (")
        return text

    lines = [f"## Scène {scene.order + 1} ({scene.duration_s:g} s)"]
    if before:
        lines += ["L'auteur a changé la scène.", "### Avant", tell(before), "### Maintenant", tell(story_text(scene))]
    else:
        lines += [f"Ce qui se passe : {scene.summary}",
                  *(f"Réplique de {names.get(d.character, d.character)} ({d.emotion}) : {d.line}" for d in scene.dialogues)]
    loc = next((l for l in ctx.project.bible.locations if l.name.strip().lower() == scene.location.strip().lower()), None)
    if loc:
        lines.append(f"Lieu : {loc.name} ({loc.description.strip().rstrip('.')}).")
    lines.append(f"Personnages à l'image : {', '.join(names.get(s, s) for s in scene.characters) or 'aucun'}.")
    if scene.use_last_image and scene.order > 0:
        lines.append("Cette scène continue la précédente : son image de départ n'est pas à écrire (laisse image_prompt vide).")
    elif not scene.image_prompt.strip():
        lines.append("Son image de départ n'est pas encore écrite (la scène partait de la dernière image d'une autre) : "
                     "écris image_prompt, ce qu'on voit au début du plan (qui, où, cadrage, attitude).")
    lines += ["", "### Prompts actuels",
              f"image_prompt : {scene.image_prompt or '(vide)'}",
              f"end_image_prompt : {scene.end_image_prompt or '(vide)'}",
              f"animation_prompt : {scene.animation_prompt or '(vide)'}",
              f"camera : {scene.camera or '(vide)'}", "",
              ("Réécris ce qui raconte encore l'ancienne version ; " if before else
               "Vérifie que ces prompts racontent bien la scène ; corrige seulement ce qui ne colle pas ; ")
              + "recopie mot pour mot le reste. Les répliques ne vont pas dans les prompts. Le prompt d'animation "
                "dit qui fait quoi, dans l'ordre, et se termine par 'no background music'. " + MOTION_DETAIL
              + " Un prompt d'animation vague (un état, une pose tenue) ne colle pas : tu le réécris.",
              "Quand la scène découvre pendant le plan un cadrage que l'image de départ ne montre pas (la caméra part "
              "d'un gros plan sur un objet et remonte jusqu'au visage de celui qui le porte, ou découvre quelqu'un), "
              "il faut deux images : image_prompt est le cadrage de départ (l'objet seul, le visage hors du cadre) et "
              "end_image_prompt le cadrage d'arrivée (le visage, le personnage nommé), au même serrage. Sans image "
              "de fin, le modèle vidéo invente ce visage et le personnage n'est plus ressemblant."]
    return "\n".join(lines)


def follow_story(llm: LLMClient, ctx: StoryContext, scene: Scene, before: str) -> FollowOut:
    """Prompts made to tell the scene as the author wrote it. before: story_text of the version the prompts
    were written for ("": unknown, the prompts are checked against the scene as it is)."""
    direction = check_direction(ctx, scene)

    def check(d: FollowOut) -> list[str]:
        out = DirectionOut(remarks=d.remarks, image_prompt=d.image_prompt, animation_prompt=d.animation_prompt,
                           camera=d.camera, end_image_prompt=d.end_image_prompt)
        problems = direction(out)
        d.image_prompt, d.animation_prompt, d.end_image_prompt, d.camera = (
            out.image_prompt, out.animation_prompt, out.end_image_prompt, out.camera)
        # an end image may appear (a reveal the author wrote), never vanish: the author or the breakdown set it
        if scene.end_image_prompt.strip() and not d.end_image_prompt.strip():
            problems.append("end_image_prompt doit rester rempli")
        return problems

    def mock() -> FollowOut:
        anim = scene.animation_prompt.strip() or "calm natural movements"
        return FollowOut(remarks=["(simulation) prompts relus"],
                         image_prompt=scene.image_prompt and f"{scene.image_prompt}, {scene.summary.strip()}",
                         end_image_prompt=scene.end_image_prompt,
                         animation_prompt=anim if "no background music" in anim.lower() else anim + ", no background music",
                         camera=scene.camera or "medium shot, static")
    return llm.structured(output_model=FollowOut, system=FOLLOW_SYSTEM, user=follow_request(ctx, scene, before),
                          purpose="follow_story", project_id=ctx.project.id, check=check, mock_answer=mock)
