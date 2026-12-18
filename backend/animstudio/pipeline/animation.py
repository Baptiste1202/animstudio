"""Step 6: the video prompt of a scene, from its animation prompt, camera, dialogues and sounds.

- Models with native audio (Seedance) get the lines to say, with the language and the voice
  description of each speaker, and the sound effects: the voice and the lips come together.
- Other models (Wan) get the motion only; a speaking character just moves their mouth: the voice
  and the lip sync are added at step 7.
- Several lines are said in order ("First, ... Then, ..."). A speaker who is not among the scene's
  visible characters is off-screen: a voice-over, nobody on screen moves their lips for it.
"""

from __future__ import annotations

import re

from animstudio.core.catalog import Style
from animstudio.core.config import ProviderConfig
from animstudio.core.schemas import Character, Project, Scene
from animstudio.providers import specs

# How the video model is told which language and accent to use.
LANGUAGE_PROMPTS = {
    "fr-FR": "French",
    "en-US": "English with an American accent",
    "en-GB": "English with a British accent",
    "es-ES": "Spanish",
    "de-DE": "German",
    "it-IT": "Italian",
}


def native_audio(pcfg: ProviderConfig, project: Project, scene: Scene) -> bool:
    """Generate the sound with the video: lines said by the model, or sound effects."""
    if not specs.video_capabilities(pcfg).native_audio:
        return False
    talks = bool(scene.dialogues) and scene.voice_method in ("native", "native_vc")
    return talks or (project.settings.sfx and bool(scene.sfx.strip() or scene.ambience.strip()))


def on_beat_sentence(scene: Scene, characters: dict[str, Character]) -> str:
    """Music mode, a shot ticked "en rythme": who moves to the beat. Plain prose (LTX draws what it reads)."""
    names = [characters[s].name if s in characters else s for s in scene.characters]
    who = " and ".join(names)
    one = len(names) == 1
    return (f"{who} {'dances' if one else 'dance'} to the music all along, never standing still: a steady bounce on "
            "every beat, head nodding in rhythm, shoulders and hips swaying from side to side, arms moving with the music.")


def video_prompt(project: Project, scene: Scene, characters: dict[str, Character], style: Style,
                 pcfg: ProviderConfig) -> tuple[str, bool]:
    """(prompt, generate_audio) for one scene and one video model."""
    audio = native_audio(pcfg, project, scene)
    if pcfg.kind in specs.LTX_KINDS:
        return ltx_prompt(project, scene, characters, style, audio), audio
    parts = [scene.animation_prompt.strip().rstrip(".") + "."]
    if scene.camera.strip():
        parts.append(f"Camera: {scene.camera.strip().rstrip('.')}.")
    lines = scene.dialogues
    for i, d in enumerate(lines):
        char = characters.get(d.character)
        name = char.name if char else d.character
        lead = ("First, " if i == 0 else "Then, ") if len(lines) > 1 else ""
        visible = d.character in scene.characters and not scene.lips_off
        if audio and scene.voice_method in ("native", "native_vc") and scene.lips_off:
            parts.append(f'{lead}the voice of {name} is heard ({d.emotion}), as a voice-over: "{d.line.strip()}"')
        elif audio and scene.voice_method in ("native", "native_vc"):
            lang = LANGUAGE_PROMPTS.get(char.voice.language if char else "fr-FR", "French")
            voice = f", {char.voice.notes.strip().rstrip('.')}" if char and char.voice.notes.strip() else ""
            if visible:
                parts.append(f'{lead}{name} says in {lang} ({d.emotion}{voice}), lips in sync: "{d.line.strip()}"')
            else:
                parts.append(f'{lead}off-screen, the voice of {name} (not visible) says in {lang} ({d.emotion}{voice}): '
                             f'"{d.line.strip()}" (voice-over: nobody on screen moves their lips for it)')
        elif visible:
            parts.append(f"{lead}{name} is talking ({d.emotion}), mouth moving naturally.")
    # Native audio gives a line to whoever is on screen: say who stays silent.
    speakers = {d.character for d in lines}
    silent = [characters[s].name if s in characters else s for s in scene.characters
              if scene.lips_off or s not in speakers]
    if lines and silent:
        parts.append(f"{' and '.join(silent)} {'does' if len(silent) == 1 else 'do'} not speak: mouth closed, "
                     "no lip movement.")
    if scene.on_beat and scene.characters:
        parts.append(on_beat_sentence(scene, characters))
    if audio:
        if project.settings.sfx and scene.ambience.strip():
            parts.append(f"Background ambience all along, quieter than the voices: {scene.ambience.strip().rstrip('.')}.")
        if project.settings.sfx and scene.sfx.strip():
            parts.append(f"Sound effects: {scene.sfx.strip().rstrip('.')}.")
        if not scene.dialogues:
            parts.append("No dialogue, no voice.")
        parts.append("No background music.")
    if style.video_suffix.strip():
        parts.append(style.video_suffix.strip().rstrip(".") + ".")
    # Models with speech tend to burn the quoted line as a caption: subtitles are added at editing.
    parts.append("No subtitles, no captions, no on-screen text.")
    return " ".join(parts), audio


# --- LTX-2.5 -----------------------------------------------------------------------------------
# LTX-2.5 (distilled, guidance 1) ignores the negative prompt and renders what it reads: a quoted
# line or the word "subtitles" comes out as burnt-in captions, a word in parentheses ("happy") as
# on-screen text, "dramatic rim light" or "expressive acting" as hard shadows and grimaces (tested
# on 17 Nov 2026). Its prompt is plain prose: no quotes, no parentheses, no mention of text.

EMOTION_ADVERBS = {
    "neutral": "calmly", "happy": "cheerfully", "angry": "angrily", "sad": "sadly", "surprised": "in surprise",
    "smug": "smugly", "excited": "excitedly", "scared": "fearfully", "tired": "wearily", "ironic": "ironically",
}
LTX_DEFAULT_STYLE = "Animated film look, stable textures, the lighting and colors of the first frame kept as they are"


def _clean(text: str) -> str:
    """No quotes or parentheses: LTX tends to draw them as text on screen."""
    for ch in '"«»“”()[]':
        text = text.replace(ch, "")
    return " ".join(text.split()).strip().rstrip(".")


_NEGATED = re.compile(r"[\s,;:-]*(?:\band\s+)?\b(?:with\s+)?(?:no|without)\s+(?:any\s+)?(?:[\w-]+\s+)?"
                      r"(?:music|subtitles?|captions?|text)\b", re.I)


def _drop_clauses(text: str, named: re.Pattern) -> str:
    """The text without its clauses (between commas, or after "while") where `named` is found."""
    out = []
    for s in re.split(r"\.(?!\d)", text):           # not the point of "49.3"
        if named.search(s):
            pieces = re.split(r"(,\s+|;\s+|\s+while\s+)", s)
            kept = ""
            for sep, piece in zip(["", *pieces[1::2]], pieces[::2]):
                if not named.search(piece):
                    kept += (sep if kept else "") + piece
            s = kept
        if s.strip():
            out.append(s.strip())
    return ". ".join(out)


def _without(text: str, words: tuple[str, ...]) -> str:
    """An animation prompt without its "no background music", "no subtitles": LTX reads the nouns, not the
    negation. Only those words go: the director ends a shot's one sentence with them, and the whole motion went
    too (18 Dec 2026, an explosion that never came). Then the clauses that do ask for one of `words` are dropped,
    unless nothing would be left: a shot never goes without its motion."""
    text = ". ".join(s.strip(" ,;") for s in re.split(r"\.(?!\d)", _NEGATED.sub("", text)) if s.strip(" ,;"))
    return _drop_clauses(text, re.compile(rf"\b(?:{'|'.join(words)})s?\b", re.I)) or text


_VOICED = re.compile(r"\b(?:sing|sings|singing|sung|speak|speaks|speaking|talk|talks|talking|lyrics|lips?|mouths?|jaw)\b", re.I)


def _lips_still(text: str) -> str:
    """The motion of a shot with its lips off, without what it says of singing or speaking: LTX plays it."""
    return _drop_clauses(text, _VOICED)


def ltx_prompt(project: Project, scene: Scene, characters: dict[str, Character], style: Style, audio: bool) -> str:
    # Music mode: the song's moment is the soundtrack (imposed): the lines are sung over it, no voice to describe,
    # no sound to make (author, 17 Dec 2026: Marine's lips followed the song in the trial of the Boulet's scene 1)
    sung = getattr(project, "mode", "") == "musique"
    parts = []
    # sung: moving to the music is the point of the shot; elsewhere, music named is music made
    motion = _clean(_without(scene.animation_prompt, ("subtitle", "caption", "text") + (() if sung else ("music",))))
    if scene.lips_off:
        motion = _lips_still(motion)
    if scene.on_beat and scene.characters:      # first: the dance is the shot's main motion
        parts.append(on_beat_sentence(scene, characters))
    if motion:
        parts.append(motion + ".")
    if scene.camera.strip():
        parts.append(f"The camera: {_clean(scene.camera)}.")
    # One scene = one generation: a cut invented by LTX breaks the way to the end image and the chaining
    # to the next scene (wording recommended by Black Forest Labs for an uncut shot)
    parts.append("Single continuous shot, no cuts.")
    lines = scene.dialogues
    for i, d in enumerate(lines):
        char = characters.get(d.character)
        name = char.name if char else d.character
        lead = ("First, " if i == 0 else "Then, ") if len(lines) > 1 else ""
        how = EMOTION_ADVERBS.get(d.emotion.strip().lower(), "with a " + _clean(d.emotion) + " tone")
        line = _clean(d.line)
        line += "" if line[-1:] in "!?…" else "."
        if sung:                             # a chorus off screen or a voice off: heard in the song, nobody sings it
            if not scene.lips_off and d.character in scene.characters:
                parts.append(f"{lead}{name} sings {how} in French over the music, lips moving with the sung words: {line}")
        elif scene.lips_off:                   # a voice off, even from someone on screen: no mouth moves
            if audio and scene.voice_method in ("native", "native_vc"):
                parts.append(f"{lead}the voice of {name} is heard {how}: {line}")
        elif audio and scene.voice_method in ("native", "native_vc"):
            lang = LANGUAGE_PROMPTS.get(char.voice.language if char else "fr-FR", "French")
            voice = f" {name} has a voice that is {_clean(char.voice.notes)}." if char and char.voice.notes.strip() else ""
            if d.character in scene.characters:
                parts.append(f"{lead}{name} speaks {how} in {lang}, lips moving with the words: {line}{voice}")
            else:
                parts.append(f"{lead}{name}, who is not on screen, is heard speaking {how} in {lang}: {line}{voice}")
        elif d.character in scene.characters:
            parts.append(f"{lead}{name} talks {how}, mouth moving naturally.")
    silent = [characters[s].name if s in characters else s for s in scene.characters
              if scene.lips_off or s not in {d.character for d in lines}]
    if silent and (lines or sung and scene.lips_off):
        parts.append(f"{' and '.join(silent)} {'keeps' if len(silent) == 1 else 'keep'} quiet, mouth closed"
                     + (", lips still, while moving and acting" if scene.lips_off else "") + ".")
    if scene.characters:
        parts.append("Every face keeps the look of the first frame, with natural"
                     + (" expressions." if sung else ", relaxed expressions and calm eyes."))
    if audio and project.settings.sfx and not sung:
        if scene.ambience.strip():
            parts.append(f"Background sound: {_clean(scene.ambience)}.")
        if scene.sfx.strip():
            parts.append(f"Sounds: {_clean(scene.sfx)}.")
    parts.append((style.video_suffix_ltx.strip() or LTX_DEFAULT_STYLE).rstrip(".") + ".")
    return " ".join(parts)
