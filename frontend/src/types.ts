// Mirrors of the backend Pydantic models (backend/animstudio/core/schemas.py).

export type Status = "draft" | "pending" | "running" | "ready" | "validated" | "failed";

export interface Voice {
  provider: string;
  voice_id: string;
  language: string;
  speed: number;
  pitch: number;
  emotion: string;
  reference_audio: string | null;
  reference_note: string;
  notes: string;
  samples?: VoiceSample[];
  heard?: string;
}

export interface VoiceSample {
  audio: string;
  text: string;
  emotions: string[];
  source: string;
}

// A sentence said with a character's cloned voice, to hear what it gives before an episode
export interface VoiceTry {
  audio: string;
  text: string;
  emotion: string;
  sample: string;     // the reference extract it was cloned from
  at: string;
  label?: string;     // a candidate voice: what it is (invented, other reference…)
  adopt?: { audio: string; text: string; source: string };   // a candidate: what becomes the sample if kept
  kept?: boolean;             // the candidate kept: the character's voice now
}

export interface Character {
  id: string;
  slug: string;
  video_lora?: string;
  name: string;
  description: string;
  outfit: string;
  colors: string[];
  personality: string;
  cult: string[];               // famous lines, habits, public image: the news writer picks the ones that fit
  voice: Voice;
  reference_images: string[];   // final images, used as is in scenes
  image_urls: string[];
  source_images: string[];      // reference images (photos...), only used to generate final images
  source_urls: string[];
  style_images: Record<string, string[]>;   // final images of the other styles, kept aside
  style: string;                            // the style the library is shown in (active)
  wardrobe?: Outfit[];                      // costumes the shots may give them
  wardrobe_urls?: Record<string, string[]>[];
  source: "import" | "generated";
  tags: string[];
  version: number;
}

export interface Outfit {
  name: string;                             // as the shots name it (« poilu »)
  description: string;                      // in English, for the prompts
  images: Record<string, string[]>;         // style id -> the character wearing it
}

export interface ProjectSettings {
  rhythm: string;
  tone: string;
  audience: string;
  dialogue_density: string;
  subtitles: boolean;
  ai_label: boolean;
  sfx: boolean;
  loop: boolean;
  in_series?: boolean;
}

export interface CastMember {
  character_id: string;
  slug: string;
  character_version: number;
  snapshot_dir: string | null;
  role: string;
}

export interface StoryCharacter {
  name: string;
  cast_slug: string | null;
  role: string;
}

export interface Question {
  id: string;
  question: string;
  why: string;
  suggestions: string[];
  answer: string;
}

export interface Analysis {
  logline: string;
  characters: StoryCharacter[];
  questions: Question[];
  script_hash: string;
}

export interface Location {
  name: string;
  description: string;
  place: string | null;
  ambience?: string;
}

export interface Place {
  id: string;
  slug: string;
  name: string;
  description: string;
  notes: string;
  images: string[];
  image_urls: string[];
  views: PlaceView[];               // camera axes, each with its plate per style
  tags: string[];
}

// A camera axis of a place: its plates (empty room seen from there, one image per style) are the fixed
// set the scenes are drawn into.
export interface PlaceView {
  id: string;
  name: string;
  description: string;
  plates: Record<string, string>;   // style id -> image name of the place
}

export interface Bible {
  locations: Location[];
  palette: string[];
  mood: string;
}

export interface HookVariant {
  id: string;
  title: string;
  opening_image: string;
  action: string;
  line: string | null;
  speaker: string | null;
  characters: string[];
  why: string;
}

export interface DialogueLine {
  character: string;
  line: string;
  emotion: string;
  say?: string;      // what the voice says when the spelling would be misread; subtitles keep `line`
}

export interface Scene {
  id: string;
  order: number;
  is_hook: boolean;
  start_s: number;
  summary: string;
  script_excerpt: string;
  characters: string[];
  location: string;
  view: string;                     // camera axis of the location's place ("": its first axis with a plate)
  validated: boolean;
  image_prompt: string;
  image_status: Status;
  image_path: string | null;
  image_error: string;
  image_validated: boolean;
  versions: { n: number; kind: string; path: string | null; provider: string | null; cost_usd: number; note: string;
              created_at: string }[];
  animation_prompt: string;
  animation_image: string | null;   // start image the motion was fitted to
  staging_note: string;             // what the director changed when fitting the motion to the image
  prompts_written_for: string;      // the story the prompts were written for, while they have not followed a change
  stale_prompts: boolean;           // the author changed what happens or a line since the prompts were written
  video_prompt_override: string;
  camera: string;
  dialogues: DialogueLine[];
  sfx: string;
  ambience: string;
  card: string;
  whole_in_edit?: boolean;
  in_edit?: boolean;
  outfits?: Record<string, string>;
  use_last_image: boolean;
  on_beat: boolean;
  lips_off: boolean;
  end_image_prompt: string;
  end_location: string;
  end_image_path: string | null;
  end_image_status: Status;
  end_image_error: string;
  duration_s: number;
  video_provider: string;
  voice_method: "tts" | "native" | "native_vc";
  lipsync_method: "none" | "infinitetalk_image" | "infinitetalk_dub" | "native";
  video_status: Status;
  video_path: string | null;
  video_error: string;
  video_validated: boolean;
}

export interface Project {
  id: string;
  slug: string;
  title: string;
  episode: number | null;
  music_reference?: string;
  music_chosen?: string;
  script_history?: { text: string; at: string; note: string }[];
  mode: string;
  stance: string;
  style: string;
  settings: ProjectSettings;
  target_duration_s: number;
  language: string;
  script: string;
  cast: CastMember[];
  analysis: Analysis | null;
  analysis_stale: boolean;
  bible: Bible;
  hook: { variants: HookVariant[]; chosen: string | null };
  caption: string;
  hashtags: string[];
  scenes: Scene[];
  budget_usd: number | null;
  current_step: number;
  spent_usd: number;
  updated_at: string;
}

/** The "Fabrication" panel: the background production of an episode. */
export interface Production {
  steps: string[];
  work: string | null;
  status: {
    state: "running" | "done" | "failed" | "stopped";
    step: string | null;
    done: string[];
    error: string;
    started_at: string;
    finished_at: string | null;
  } | null;
  log: string[];
}

/** The series bible (serie.yaml): the writing rules every agent reads. */
export interface Series {
  name: string;
  universe: string;
  subject: string[];
  satire: string[];
  language: string[];
  opening: string[];
  rhythm: string[];
  ending: string[];
}

/** "Épisode 6 · Le Bug de Gaspard"; the title alone when it is already "Episode 3" or the project has no number. */
export function episodeName(p: Pick<Project, "episode" | "title">): string {
  if (p.episode == null || /^[ÉéEe]pisode\s*\d+$/.test(p.title.trim())) return p.title;
  return `Épisode ${p.episode} · ${p.title}`;
}

export interface RhythmPreset {
  name: string;
  scene_duration_s: [number, number];
  camera: string;
  motion: string;
  dialogues: string;
  transitions: string;
  music_bpm: [number, number];
}

export interface ModeDefinition {
  id: string;
  name: string;
  description: string;
  allowed_styles: string[];
  defaults: Record<string, unknown>;
  options: Record<string, Record<string, string>>;
  rhythms: Record<string, RhythmPreset>;
  hook: { duration_s: [number, number]; variants: number; rules: string[] };
}

export interface Style {
  id: string;
  name: string;
  image_suffix: string;
  video_suffix: string;
  negative: string;
  board: { name: string; url: string; characters: string[] }[];
}

export interface ProjectFile {
  key: string;
  url: string;
  name: string;
  kind: "image" | "video" | "audio";
  size: number;
  modified: number;
}

export interface ProviderStatus {
  id: string;
  category: string;
  label: string;
  available: boolean;
  reason: string | null;
  mock: boolean;
  deprecated: boolean;
  replacement: string | null;
}

export interface Settings {
  mock: boolean;
  llm: { model: string; effort: string; fallbacks: string | null };
  llm_provider: string;
  available_models: string[];
  efforts: string[];
  env_file: string | null;
  env_file_found: boolean;
  keys: Record<string, boolean>;
  ffmpeg: boolean;
  budget: { default_project_usd: number; confirm_above_usd: number };
}

export interface CostEntry {
  id: number;
  at: string;
  project_id: string | null;
  scene_id: string | null;
  step: string;
  provider: string;
  model: string;
  units: number;
  unit_label: string;
  usd: number;
  estimated: boolean;
  note: string;
}

export interface CostsResponse {
  summary: {
    total_usd: number;
    count: number;
    by_project: Record<string, number>;
    by_step: Record<string, number>;
    by_provider: Record<string, number>;
    by_model: Record<string, number>;
    by_video_model: Record<string, number>;
    by_day: Record<string, number>;
  };
  entries: CostEntry[];
}

export type ImageRole = "final" | "source";

export interface ImageModel {
  id: string;
  label: string;
  note: string;
  available: boolean;
  reason: string | null;
  estimate_usd: Record<string, number>;
}

export interface SheetViews {
  views: { id: string; label: string }[];
  models: ImageModel[];
  qualities: { id: string; label: string }[];
  default_model: string | null;
  estimate_usd: number;
  mock: boolean;
}

export interface StylizeResult {
  character: Character;
  cost_usd: number;
  mock: boolean;
  prompt: string;
  references: { subject: number; style: number };
  model: string;
  quality: string;
}

export type StoryStep = "analyze" | "bible" | "hooks" | "breakdown" | "redo";

export interface StoryEstimates {
  estimate_usd: Record<StoryStep | "direct", number>;
  model: string;
  mock: boolean;
}

export interface Direction {
  remarks: string[];
  image_prompt: string;
  animation_prompt: string;
  camera: string;
  end_image_prompt: string;
}

export interface StoryResult {
  project: Project;
  cost_usd: number;
  mock: boolean;
}

// Mirror of VOICE_LANGUAGES (backend/animstudio/core/schemas.py).
export const VOICE_LANGUAGES: Record<string, string> = {
  "fr-FR": "Français",
  "en-US": "Anglais américain",
  "en-GB": "Anglais britannique",
  "es-ES": "Espagnol",
  "de-DE": "Allemand",
  "it-IT": "Italien",
};

export interface SceneImageOptions {
  models: ImageModel[];
  qualities: { id: string; label: string }[];
  default_model: string | null;
  final_model: string | null;
  mock: boolean;
}

export interface SceneImagePreview {
  prompt: string;
  references: { url: string; label: string; role: "start" | "character" | "place" | "plate" | "style" }[];
  model: string;
  max_refs: number;
  characters: string[];
  characters_without_reference: string[];
  place_sent: boolean;
  named_not_ticked: string[];
}

export interface VideoModel {
  id: string;
  label: string;
  available: boolean;
  reason: string | null;
  native_audio: boolean;
  last_image: boolean;
  resolutions: string[];
  deprecated: boolean;
  cold_start_usd: number;
}

export interface VideoOptions {
  models: VideoModel[];
  resolutions: { id: string; label: string }[];
  estimates: Record<string, Record<string, number>>;
  mock: boolean;
}

export interface VideoPreview {
  prompt: string;
  auto_prompt: string;
  custom: boolean;
  generate_audio: boolean;
  model: string;
  last_image: boolean;
  last_image_supported: boolean;
  clips: number[];
  estimate_usd: number;
}

// --- News agent ---
export interface Headline { id: number; source: string; title: string; summary: string; link: string; published: string }
export interface NewsIdea { title: string; headline_ids: number[]; news: string; angle: string; characters: string[]; new_characters: string[] }
export interface NewsCharacter { name: string; public_figure: boolean; role: string; description: string; outfit: string;
  personality: string; voice_notes: string }
/** The scenario agent's work before the script (retention analysis): five hooks scored, the best kept. */
export interface HookTry { mechanic: string; line: string; first_image: string; score: number }
/** The critic's control before generation: 8 criteria scored 0 to 2, 12/16 to pass. */
export interface ScenarioReview { total: number; passed: boolean; scores: { criterion: string; score: number; why: string }[];
  fix: string; rewritten?: boolean }
export interface NewsScenario { thesis?: string; situation?: string; hooks?: HookTry[]; hook?: string;
  review?: ScenarioReview | null; title: string; logline: string; script: string; cast: { slug: string; role: string }[];
  new_characters: NewsCharacter[] }
export interface NewsRun { day: string; fetched_at: string; mock: boolean; failed: string[]; excluded?: number; headlines: Headline[];
  ideas: NewsIdea[]; scenarios: Record<string, NewsScenario>; projects: Record<string, string> }

// The author's own ideas (api/ideas.py): jotted down, fleshed out by the scenario agent, validated into a project
export interface AuthorIdea { id: string; text: string; created: string;
  state: "new" | "writing" | "proposed" | "validated" | "failed"; scenario: NewsScenario | null; notes: string;
  stance?: string;
  error: string; project_id: string | null }

// One piece of work on the tower's card (core/gpu_queue.py)
export interface GpuJob {
  id: string;
  label: string;
  project_id: string | null;
  state: "waiting" | "running" | "done" | "failed" | "cancelled";
  created: string;
  started: string | null;
  finished: string | null;
  error: string;
}

export interface LibraryStyle { style: string; with_images: Record<string, number>; characters: number }

// Music mode (api/music.py)
export interface MusicReference { slug: string; title: string; artist: string; bpm: number; style_tags: string; usage: string }
export interface SongLine { singer: string; text: string }
export interface SongSection { kind: string; bars: number; lines: SongLine[]; picture: string }
export interface Song { title: string; tags: string; bpm: number; sections: SongSection[]; remarks: string[] }
export interface SongVersion { n: number; name: string; key: string; seed: number; seconds: number; tags: string;
  lyrics: string; made_at: string; reference: string; heard_share?: number; missing?: string[];
  first_word_s?: number | null; tries?: number[]; model?: string; test?: string; lyrics_set?: string;
  voices?: { converter: string; key: string }[] }
/** A composition of the same lyrics by another ACE-Step model (test bench, scripts/music_bench.py). */
// A moment of the chosen song as the director hears it (pipeline/listen.py)
export interface SongMoment { start: number; end: number; duration: number; kind: string; sung: boolean; singer: string;
  text: string; picture: string; direction?: string; part: string; energy: "calme" | "moyen" | "fort" | "pic"; energy_db: number;
  rise: string; burst: boolean ; lines?: { singer: string; text: string }[]; again?: boolean }
/** The chosen song as the director hears it, cut automatically or by the author (step Découpage). */
export interface SongHeard { moments: SongMoment[]; text: string; manual: boolean }
export interface SongTrial { name: string; key: string; model: string; seed: number; cfg?: number; shift?: number;
  timbre?: string | null; tags?: string; adopted?: string;
  compute_s: number; seconds: number;
  heard_share: number; missing: string[]; first_word_s: number | null; lyrics_set?: string }
export interface ProjectMusic {
  ratings?: Record<string, number>;
  reference: string; chosen: string; song: Song | null; lyrics: string; proposals: SongVersion[]; trials?: SongTrial[];
  lyrics_stale?: boolean;
  composers?: { id: string; name: string }[];
  status: { state?: string; step?: string; error?: string; task?: "lyrics" | "compose" };
}
