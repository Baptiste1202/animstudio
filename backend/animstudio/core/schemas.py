"""Domain models: characters, projects, scenes, versions, costs.

Projects and scenes are stored as JSON documents in SQLite (one row per scene, so that
parallel generations never overwrite each other). Characters live on disk in the
library (storage/library/characters/<slug>/character.json).

Timecodes (`start_s`) and a separate audio description per scene are kept from day one:
the Phase 2 "sung clip" mode will drive the timeline from a song instead of the scenes.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from enum import StrEnum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, computed_field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:10]}"


def slugify(text: str, max_len: int = 48) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return (slug[:max_len].strip("-")) or "sans-nom"


class Status(StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    RUNNING = "running"
    READY = "ready"
    VALIDATED = "validated"
    FAILED = "failed"


# --- Characters ---------------------------------------------------------------------

# Languages a character's voice can speak (BCP 47 code -> French label for prompts and the UI).
VOICE_LANGUAGES = {
    "fr-FR": "français",
    "en-US": "anglais américain",
    "en-GB": "anglais britannique",
    "es-ES": "espagnol",
    "de-DE": "allemand",
    "it-IT": "italien",
}


class VoiceSample(BaseModel):
    """A short recording of the character's voice and its exact words: what our TTS (Qwen3-TTS) clones."""
    audio: str                      # storage key of the .wav
    text: str                       # its exact words
    emotions: list[str] = Field(default_factory=list)   # the lines' emotions it is used for; empty: the default one
    source: str = ""                # where it comes from (interview and date, licence, "voix inventée")


class Voice(BaseModel):
    provider: str = "minimax"
    voice_id: str = ""
    language: str = "fr-FR"        # key of VOICE_LANGUAGES
    # Minimax settings (used when the line is synthesized by Minimax, not by a video model)
    speed: float = Field(1.0, ge=0.5, le=2.0)
    pitch: int = Field(0, ge=-12, le=12)  # semitones
    emotion: str = "neutral"
    # Storage key of a short sample of this voice, used as the target of voice conversion
    # (Seedance native audio) and as the reference for voice cloning.
    reference_audio: str | None = None
    reference_note: str = ""       # where the reference comes from ("Episode 2, scène 3")
    notes: str = ""
    samples: list[VoiceSample] = Field(default_factory=list)   # the episode voices are cloned from these
    # Storage key of the default sample the author listened to and kept: a production stops before the clips
    # while a speaking character's default sample is another one (La Cliente's voice, refused once 7 clips
    # were made with it, 16 Dec 2026)
    heard: str = ""


def is_hero(c: "Character") -> bool:
    return any(t.lower() in ("héroïne", "héros") for t in c.tags)


def is_public_figure(c: "Character") -> bool:
    """A real person (imported from photos of them), the series' hero aside: the audience knows them, so an
    episode opens on one of them. Gaspard le Crieur, the delivery boy, the customer are invented."""
    return bool(c.source_images) and not is_hero(c)


def voice_sample(voice: Voice, emotion: str | None) -> VoiceSample | None:
    """The sample for a line said with this emotion: the one made for it, else the default one."""
    tagged = next((s for s in voice.samples if emotion and emotion in s.emotions), None)
    return tagged or next((s for s in voice.samples if not s.emotions), None) or next(iter(voice.samples), None)


class Outfit(BaseModel):
    """A costume of a character (17 Dec 2026: a clip through six eras): what the prompts say of it, and images of the
    character wearing it, drawn from their own images, by style. A shot names it in its `outfits`."""
    name: str                      # short, as the shots name it (« poilu »)
    description: str = ""          # in English: garments, materials, colors, headwear, hair, accessories
    images: dict[str, list[str]] = Field(default_factory=dict)   # style id -> image file names (character's images/)


class Character(BaseModel):
    id: str = Field(default_factory=lambda: new_id("chr"))
    slug: str
    name: str
    description: str = ""          # visual description used in image prompts
    outfit: str = ""
    colors: list[str] = Field(default_factory=list)
    personality: str = ""
    # Cult elements of a real person (famous lines, habits, public image; "Jamais : ..." marks a topic to avoid):
    # the news scenario writer picks the ones that fit the episode, never all of them
    cult: list[str] = Field(default_factory=list)
    voice: Voice = Field(default_factory=Voice)
    # LTX-2.5 video LoRA ("file.safetensors:strength", in ComfyUI's models/loras), used on the shots where this
    # character is alone on screen; empty: none
    video_lora: str = ""
    wardrobe: list[Outfit] = Field(default_factory=list)       # costumes the shots may give them
    # Final images, already in the series style: sent with every scene (UI: "images finales").
    reference_images: list[str] = Field(default_factory=list)
    # Source images (photos, drawings in another style): only used to generate final images in
    # the chosen style, never sent with scenes (UI: "images de référence").
    source_images: list[str] = Field(default_factory=list)
    # Final images of the other styles, by style id: the library shows and sends one style at a time
    # (the active one, in reference_images); switching style swaps the lists.
    style_images: dict[str, list[str]] = Field(default_factory=dict)
    source: Literal["import", "generated"] = "generated"
    tags: list[str] = Field(default_factory=list)
    version: int = 1
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


# --- Places ---------------------------------------------------------------------------

class PlaceView(BaseModel):
    """A camera axis of a set (facing the oven, toward the door, from behind the counter). Its plates
    are images of the place, empty and vertical, seen from that axis, one per style: scenes of that
    style are drawn into the plate, so the room stays the same from one shot to the next and a
    dialogue can cut between two axes (shot / reverse shot)."""
    id: str                        # short id used by the scenes ("four", "porte")
    name: str
    description: str = ""          # what the camera sees from there, in English
    plates: dict[str, str] = Field(default_factory=dict)   # style id -> image name of the place


class Place(BaseModel):
    """A set (bakery, Hall of Mirrors, street). Its images are a guide, not a fixed backdrop:
    scene images may reframe it, widen it, add furniture or props, unless the scene uses one of the
    place's camera axes that has a plate in the project's style (see PlaceView)."""

    id: str = Field(default_factory=lambda: new_id("plc"))
    slug: str
    name: str
    description: str = ""          # visual description, in English, reused in image prompts
    notes: str = ""                # author's notes (what may change, era, mood)
    images: list[str] = Field(default_factory=list)
    views: list[PlaceView] = Field(default_factory=list)   # camera axes, each with its plates
    tags: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


# --- Projects -----------------------------------------------------------------------

class ProjectSettings(BaseModel):
    rhythm: str = "equilibre"
    tone: str = "humoristique"
    audience: str = "tout_public"
    dialogue_density: str = "peu"
    subtitles: bool = True
    ai_label: bool = True          # reminder to tick TikTok's "Contenu généré par IA" label (metadata, not burnt in)
    sfx: bool = True               # sound effects (MMAudio or native audio)
    # The episode loops on TikTok: the last shot lands on the first shot's start image and the edit keeps both,
    # so the film starts again with no visible cut. Off for the episodes made before the rule (mode defaults: on)
    loop: bool = False
    # Part of the series (Dans le pétrin): its bible reaches every agent. Off for a film of its own (17 Dec 2026: a
    # clip for the author's partner, no Léna, no satire)
    in_series: bool = True


class CastMember(BaseModel):
    character_id: str
    slug: str
    character_version: int
    role: str = ""                 # role in this project, given to the scenario agent ("the tyrant king")
    # Copy of the character (json + images) at the version used by this project.
    snapshot_dir: str | None = None


class Location(BaseModel):
    name: str
    description: str = ""
    place: str | None = None       # slug of a library place (its images guide the scene images)
    ambience: str = ""             # continuous background sound of the place, in English


class Bible(BaseModel):
    locations: list[Location] = Field(default_factory=list)
    palette: list[str] = Field(default_factory=list)
    mood: str = ""


class HookVariant(BaseModel):
    id: str
    title: str
    opening_image: str             # what the very first frame shows
    action: str                    # movement in the first second
    line: str | None = None        # optional short, intriguing line
    speaker: str | None = None     # slug of the character saying the line
    characters: list[str] = Field(default_factory=list)
    why: str = ""                  # why it hooks (question, surprise, conflict, gag)


class Hook(BaseModel):
    variants: list[HookVariant] = Field(default_factory=list)
    chosen: str | None = None


class StoryCharacter(BaseModel):
    """A character found in the pseudo-script by the analysis (step 1)."""
    name: str
    cast_slug: str | None = None   # matching cast member, None if not cast
    role: str = ""


class Question(BaseModel):
    """A clarification question (step 2); the author answers it or skips it."""
    id: str
    question: str
    why: str = ""
    suggestions: list[str] = Field(default_factory=list)
    answer: str = ""


class Analysis(BaseModel):
    logline: str = ""
    characters: list[StoryCharacter] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    script_hash: str = ""          # script analysed, to flag a stale analysis


class Music(BaseModel):
    source: Literal["none", "generated", "upload"] = "none"
    prompt: str = ""
    path: str | None = None


class DialogueLine(BaseModel):
    character: str                 # character slug
    line: str
    emotion: str = "neutral"
    # What the voice says when the line's spelling would be misread (16 Dec 2026: Lisnard's "For sure !", read the
    # French way, came out "force"; "Fore shour !" is said right). The subtitles and the checks keep `line`.
    say: str = ""


VoiceMethod = Literal["tts", "native", "native_vc"]
LipSyncMethod = Literal["none", "infinitetalk_image", "infinitetalk_dub", "native"]


class Clip(BaseModel):
    """One generated video piece. A scene longer than the model's clip length is made of
    several clips chained by their last frame."""

    index: int
    provider: str
    prompt: str = ""
    duration_s: float
    start_image: str | None = None
    end_image: str | None = None
    status: Status = Status.PENDING
    job_id: str | None = None
    path: str | None = None
    cost_usd: float = 0.0


class SceneAudio(BaseModel):
    voice_paths: list[str] = Field(default_factory=list)
    native_path: str | None = None     # audio track generated with the video (Seedance)
    sfx_path: str | None = None
    mix_path: str | None = None


class Version(BaseModel):
    n: int
    kind: Literal["image", "end_image", "animation_prompt", "video", "voice", "sfx"]
    created_at: datetime = Field(default_factory=utc_now)
    prompt: str = ""
    path: str | None = None
    provider: str | None = None
    cost_usd: float = 0.0
    note: str = ""


class Scene(BaseModel):
    id: str = Field(default_factory=lambda: new_id("scn"))
    project_id: str
    order: int
    is_hook: bool = False
    start_s: float = 0.0               # computed from the order and the durations
    summary: str = ""
    script_excerpt: str = ""
    passage_ids: list[int] = Field(default_factory=list)
    characters: list[str] = Field(default_factory=list)       # slugs
    location: str = ""                 # name of a bible location
    view: str = ""                     # camera axis of the location's place ("": its first axis with a plate)
    validated: bool = False            # step 4 (breakdown)

    image_prompt: str = ""
    image_status: Status = Status.DRAFT
    image_path: str | None = None
    image_error: str = ""
    image_validated: bool = False

    animation_prompt: str = ""
    # Start image the animation prompt was last fitted to (by the director looking at it, or by the author
    # editing the prompt): when the image changes, the motion is fitted again before animating.
    animation_image: str | None = None
    staging_note: str = ""             # what the director changed, or why the image does not fit the story
    # The story of the scene (see story_text) the prompts were written for, kept when the author changes the
    # summary or a line and the prompts have not followed yet ("": they agree with the scene as it is).
    prompts_written_for: str = ""
    # Full video prompt written by the author at step 6; replaces the one built from the scene.
    video_prompt_override: str = ""
    camera: str = ""
    dialogues: list[DialogueLine] = Field(default_factory=list)
    sfx: str = ""
    ambience: str = ""                 # continuous background sound (room tone), in English
    card: str = ""                     # on-screen text card burnt in at the edit (place and date, time skip...)
    # Costume a character wears in this shot instead of their own (a disguise: Macron in Lisnard's coat)
    outfits: dict[str, str] = Field(default_factory=dict)
    whole_in_edit: bool = False        # the edit keeps the whole clip, not only its words (or 1.8 s when silent)
    duration_s: float = 5.0
    # Chained shot: the start image is the last frame of the previous scene's current video
    # (taken at step 6, free): one continuous camera move across a cut, no image to generate.
    use_last_image: bool = False
    # Music mode: the characters move to the beat (head nodding, shoulders, a few dance steps). The prompt asks for
    # it; the beat itself comes from the song slice imposed on LTX with the drums, which the video model hears.
    on_beat: bool = False
    # Voice off on screen: the lines are heard but nobody's lips move (no lip sync); the characters still act,
    # and dance when on_beat
    lips_off: bool = False
    # Optional last frame: the video moves from the start image to this one (a reveal, a framing
    # to land on). Drawn like the start image, with the start image as an extra reference.
    end_image_prompt: str = ""
    end_location: str = ""             # bible location of the end image ("": the scene's location)
    end_image_path: str | None = None
    end_image_status: Status = Status.DRAFT
    end_image_error: str = ""
    video_provider: str = "wan22_selfhosted"
    voice_method: VoiceMethod = "tts"
    lipsync_method: LipSyncMethod = "infinitetalk_dub"
    animation_validated: bool = False

    clips: list[Clip] = Field(default_factory=list)
    audio: SceneAudio = Field(default_factory=SceneAudio)
    video_status: Status = Status.DRAFT
    video_path: str | None = None
    video_error: str = ""
    video_validated: bool = False
    # In the film: False when the author leaves this shot out of the edit (Montage panel); production then spends
    # no GPU on it, and the film skips it. The version in the film is video_path.
    in_edit: bool = True
    versions: list[Version] = Field(default_factory=list)

    @property
    def speakers(self) -> set[str]:
        return {d.character for d in self.dialogues}

    @computed_field
    @property
    def stale_prompts(self) -> bool:
        """For the app: the prompts still tell the story as it was before the author's last change."""
        return prompts_stale(self)


class ScriptVersion(BaseModel):
    """A pseudo-script the project had before: nothing the author wrote or chose is ever lost."""
    text: str
    at: datetime = Field(default_factory=utc_now)
    note: str = ""


def keep_script(project: "Project", new: str, note: str = "") -> None:
    """The project's current pseudo-script goes to its history before `new` replaces it."""
    if project.script.strip() and new.strip() != project.script.strip():
        project.script_history = [*project.script_history, ScriptVersion(text=project.script, note=note)][-30:]
    project.script = new


class Project(BaseModel):
    id: str = Field(default_factory=lambda: new_id("prj"))
    slug: str
    title: str
    episode: int | None = None      # number in the series (projects list: "Épisode 6 · Le Bug de Gaspard")
    mode: str = "dessin_anime"
    # Music mode: the reference song (storage/library/musiques/<slug>) and the version of the episode's song
    # chosen by the author (a file of projects/<id>/musique/); empty: an episode with spoken lines
    music_reference: str = ""
    music_chosen: str = ""
    # Who is right in this episode (a character's slug); "": Léna, as the series has it
    stance: str = ""
    style: str = "illustratif_2d"
    settings: ProjectSettings = Field(default_factory=ProjectSettings)
    target_duration_s: int = 60
    language: str = "fr"
    script: str = ""
    script_history: list[ScriptVersion] = Field(default_factory=list)   # previous pseudo-scripts, oldest first
    cast: list[CastMember] = Field(default_factory=list)
    analysis: Analysis | None = None
    bible: Bible = Field(default_factory=Bible)
    hook: Hook = Field(default_factory=Hook)
    music: Music = Field(default_factory=Music)
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    budget_usd: float | None = None
    current_step: int = 1
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    scenes: list[Scene] = Field(default_factory=list)   # filled from the scenes table


# --- Costs --------------------------------------------------------------------------

class CostEntry(BaseModel):
    id: int | None = None
    at: datetime = Field(default_factory=utc_now)
    project_id: str | None = None
    scene_id: str | None = None
    step: str                      # e.g. "llm:breakdown", "image", "video", "tts", "lipsync", "sfx"
    provider: str
    model: str
    units: float = 0.0
    unit_label: str = ""           # "tokens", "s", "image", "1k chars", "gpu-s"
    usd: float = 0.0
    estimated: bool = False        # True when computed from a unit price, not returned by the API
    request_id: str = ""
    note: str = ""


def story_text(scene: Scene) -> str:
    """What the scene tells, as far as its prompts are concerned: what happens and who says what, how."""
    return "\n".join([scene.summary.strip(), *(f"{d.character} ({d.emotion}) : {d.line.strip()}" for d in scene.dialogues)])


def prompts_stale(scene: Scene) -> bool:
    """The author changed what happens or a line since the image and animation prompts were written."""
    return bool(scene.prompts_written_for) and scene.prompts_written_for != story_text(scene)
