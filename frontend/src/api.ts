import type {
  MusicReference,
  ProjectMusic,
  Character,
  CostsResponse,
  Direction,
  LibraryStyle,
  NewsRun,
  AuthorIdea,
  SongHeard,
  ImageRole,
  ModeDefinition,
  Place,
  PlaceView,
  Project,
  VoiceTry,
  GpuJob,
  ProjectFile,
  SceneImageOptions,
  SceneImagePreview,
  VideoOptions,
  VideoPreview,
  ProviderStatus,
  Settings,
  SheetViews,
  StoryEstimates,
  StoryResult,
  StoryStep,
  Style,
  StylizeResult,
  Series,
  Production,
} from "./types";

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, message: string, body: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const res = await fetch(url, init);
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const detail = data && typeof data.detail === "string" ? data.detail : `Erreur ${res.status}`;
    throw new ApiError(res.status, detail, data);
  }
  return data as T;
}

export type ImageTarget = "start" | "end";

export interface GpuStatus {
  state: "off" | "starting" | "ready" | "busy";
  on: boolean;
  simulated: boolean;
  endpoint_id: string | null;
  since_s: number | null;
  auto_off_in_s: number | null;
  auto_off_min: number;
  machines: number;
  ready_machines: number;
  usd_per_hour: [number, number];
}

export const api = {
  gpuStatus: () => request<GpuStatus>("GET", "/api/gpu"),
  musicReferences: () => request<MusicReference[]>("GET", "/api/music/references"),
  projectMusic: (pid: string) => request<ProjectMusic>("GET", `/api/projects/${pid}/music`),
  writeLyrics: (pid: string, reference: string) =>
    request<ProjectMusic>("POST", `/api/projects/${pid}/music/lyrics`, { reference }),
  composeMusic: (pid: string, reference: string, n: number, models: string[]) =>
    request<ProjectMusic>("POST", `/api/projects/${pid}/music`, { reference, n, models }),
  rateMusic: (pid: string, name: string, stars: number | null) =>
    request<ProjectMusic>("PUT", `/api/projects/${pid}/music/ratings`, { name, stars }),
  listenMusic: (pid: string) => request<SongHeard>("GET", `/api/projects/${pid}/music/listen`),
  previewCuts: (pid: string, cuts: number[] | null) => request<SongHeard>("POST", `/api/projects/${pid}/music/cuts/preview`, { cuts }),
  saveCuts: (pid: string, cuts: number[] | null) => request<SongHeard>("PUT", `/api/projects/${pid}/music/cuts`, { cuts }),
  projectFromSong: (pid: string, name: string) =>
    request<{ id: string; title: string }>("POST", `/api/projects/${pid}/music/new-project`, { name }),
  takeLastFrame: (pid: string, sceneId: string) =>
    request<Project>("POST", `/api/projects/${pid}/videos/scenes/${sceneId}/last-frame`),
  redrawFaces: (pid: string, sceneId: string, characters: string[] = []) =>
    request<Project>("POST", `/api/projects/${pid}/videos/scenes/${sceneId}/redraw-faces`, { characters }),
  importMusic: (pid: string, file: File, singer: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("singer", singer);
    return request<ProjectMusic>("POST", `/api/projects/${pid}/music/import`, form);
  },
  adoptMusic: (pid: string, name: string) => request<ProjectMusic>("POST", `/api/projects/${pid}/music/adopt`, { name }),
  chooseMusic: (pid: string, name: string) => request<ProjectMusic>("PUT", `/api/projects/${pid}/music/chosen`, { name }),
  gpuStart: () => request<GpuStatus>("POST", "/api/gpu/start"),
  gpuStop: () => request<GpuStatus>("POST", "/api/gpu/stop"),
  settings: () => request<Settings>("GET", "/api/settings"),
  series: () => request<Series>("GET", "/api/series"),
  production: (projectId: string) => request<Production>("GET", `/api/projects/${projectId}/production`),
  startProduction: (projectId: string, steps: string[], scenes: number[]) =>
    request<Production>("POST", `/api/projects/${projectId}/production`, { steps, scenes }),
  stopProduction: (projectId: string) => request<Production>("POST", `/api/projects/${projectId}/production/stop`),
  saveSeries: (s: Series) => request<Series>("PUT", "/api/series", s),
  updateSettings: (body: Partial<{ mock: boolean; model: string; effort: string }>) =>
    request<Settings>("PUT", "/api/settings", body),
  providers: () => request<ProviderStatus[]>("GET", "/api/providers"),

  styles: () => request<Style[]>("GET", "/api/styles"),
  uploadStyleImages: (id: string, files: FileList) => request<Style>("POST", `/api/styles/${id}/images`, toForm(files)),
  setStyleImageCharacters: (styleId: string, name: string, characters: string[]) =>
    request<Style>("PUT", `/api/styles/${styleId}/images/${encodeURIComponent(name)}/characters`, { characters }),
  styleFromCharacter: (id: string, slug: string) =>
    request<Style>("POST", `/api/styles/${id}/images/from-character`, { slug }),
  deleteStyleImage: (id: string, name: string) => request<Style>("DELETE", `/api/styles/${id}/images/${name}`),
  mode: (id: string) => request<ModeDefinition>("GET", `/api/modes/${id}`),
  modes: () => request<{ id: string; name: string; description: string }[]>("GET", "/api/modes"),

  projects: () => request<Project[]>("GET", "/api/projects"),
  project: (id: string) => request<Project>("GET", `/api/projects/${id}`),
  createProject: (title: string, mode = "dessin_anime") => request<Project>("POST", "/api/projects", { title, mode }),
  updateProject: (id: string, changes: Record<string, unknown>) =>
    request<Project>("PATCH", `/api/projects/${id}`, changes),
  deleteProject: (id: string) => request<unknown>("DELETE", `/api/projects/${id}`),
  projectFiles: (id: string) => request<ProjectFile[]>("GET", `/api/projects/${id}/files`),
  addCast: (id: string, slug: string) => request<Project>("POST", `/api/projects/${id}/cast`, { slug }),
  removeCast: (id: string, slug: string) => request<Project>("DELETE", `/api/projects/${id}/cast/${slug}`),
  setCastRole: (id: string, slug: string, role: string) =>
    request<Project>("PATCH", `/api/projects/${id}/cast/${slug}`, { role }),
  updateScene: (id: string, sceneId: string, changes: Record<string, unknown>) =>
    request<Project>("PATCH", `/api/projects/${id}/scenes/${sceneId}`, changes),
  insertScene: (id: string, afterOrder?: number) =>
    request<Project>("POST", `/api/projects/${id}/scenes`, { after_order: afterOrder ?? null }),
  deleteScene: (id: string, sceneId: string) => request<Project>("DELETE", `/api/projects/${id}/scenes/${sceneId}`),

  newsLatest: () => request<{ run: NewsRun | null; feeds: string[]; mock: boolean }>("GET", "/api/news/latest"),
  newsIdeas: (confirmed = false) => request<NewsRun>("POST", "/api/news/ideas", { confirmed }),
  newsScenario: (day: string, index: number, confirmed = false) =>
    request<NewsRun>("POST", `/api/news/${day}/ideas/${index}/scenario`, { confirmed }),
  newsOrigin: (projectId: string) =>
    request<{ day: string; index: number; title: string } | null>("GET", `/api/news/origin/${projectId}`),
  newsRewriteForProject: (projectId: string, notes = "", confirmed = false) =>
    request<{ script: string; title: string; logline: string }>("POST", `/api/news/origin/${projectId}/scenario`,
      { confirmed, notes }),
  newsProject: (day: string, index: number, newCharacters: string[]) =>
    request<{ project_id: string; created_characters: { slug: string; name: string; role: string }[] }>(
      "POST", `/api/news/${day}/ideas/${index}/project`, { new_characters: newCharacters }),

  ideas: () => request<AuthorIdea[]>("GET", "/api/ideas"),
  addIdea: (text: string) => request<AuthorIdea[]>("POST", "/api/ideas", { text }),
  editIdea: (id: string, text: string) => request<AuthorIdea[]>("PUT", `/api/ideas/${id}`, { text }),
  deleteIdea: (id: string) => request<AuthorIdea[]>("DELETE", `/api/ideas/${id}`),
  writeIdea: (id: string, notes = "", stance = "") =>
    request<AuthorIdea[]>("POST", `/api/ideas/${id}/scenario`, { notes, stance }),
  validateIdea: (id: string, newCharacters: string[]) =>
    request<{ project_id: string; ideas: AuthorIdea[] }>("POST", `/api/ideas/${id}/project`, { new_characters: newCharacters }),

  storyBusy: (id: string) => request<{ step: string | null }>("GET", `/api/projects/${id}/story/busy`),
  storyEstimates: (id: string) => request<StoryEstimates>("GET", `/api/projects/${id}/story/estimates`),
  storyRun: (id: string, step: StoryStep, body: { confirmed?: boolean; replace?: boolean; keep_unchanged?: boolean } = {}) =>
    request<StoryResult>("POST", `/api/projects/${id}/story/${step}`, body),
  directScene: (id: string, sceneId: string, confirmed = false) =>
    request<Direction>("POST", `/api/projects/${id}/story/direct/${sceneId}`, { confirmed }),
  restageScene: (id: string, sceneId: string) =>
    request<Project>("POST", `/api/projects/${id}/story/restage/${sceneId}`),
  followScene: (id: string, sceneId: string) =>
    request<Project>("POST", `/api/projects/${id}/story/follow/${sceneId}`),
  followScenes: (id: string, everyScene = false) =>
    request<Project>("POST", `/api/projects/${id}/story/follow`, { every_scene: everyScene }),
  imageOptions: (id: string) => request<SceneImageOptions>("GET", `/api/projects/${id}/images/options`),
  imagePreview: (id: string, sceneId: string, providerId: string, target: ImageTarget = "start") =>
    request<SceneImagePreview>("GET", `/api/projects/${id}/images/preview/${sceneId}?provider_id=${providerId}&target=${target}`),
  generateImages: (id: string, body: { scene_ids?: string[]; provider_id: string; quality: string; target?: ImageTarget;
                                       confirmed?: boolean }) =>
    request<{ project: Project; started: number; estimate_usd: number; mock: boolean }>(
      "POST", `/api/projects/${id}/images/generate`, body),
  copySceneImage: (id: string, sceneId: string, sourceSceneId: string, target: ImageTarget = "start") =>
    request<Project>("PUT", `/api/projects/${id}/images/scenes/${sceneId}/copy`, { source_scene_id: sourceSceneId, target }),
  uploadSceneImage: (id: string, sceneId: string, file: File, target: ImageTarget = "start") => {
    const form = new FormData();
    form.append("file", file);
    return request<Project>("POST", `/api/projects/${id}/images/scenes/${sceneId}/upload?target=${target}`, form);
  },
  removeEndImage: (id: string, sceneId: string) =>
    request<Project>("DELETE", `/api/projects/${id}/images/scenes/${sceneId}/end`),
  sceneImageToBoard: (id: string, sceneId: string) =>
    request<{ style: string; name: string }>("POST", `/api/projects/${id}/images/scenes/${sceneId}/to-board`),
  retouchImage: (id: string, sceneId: string, body: { instruction: string; characters: string[]; scene_ref: number | null }) =>
    request<Project>("POST", `/api/projects/${id}/images/scenes/${sceneId}/retouch`, body),
  setCurrentImage: (id: string, sceneId: string, version: number, target: ImageTarget = "start") =>
    request<Project>("PUT", `/api/projects/${id}/images/scenes/${sceneId}/current`, { version, target }),
  videoOptions: (id: string) => request<VideoOptions>("GET", `/api/projects/${id}/videos/options`),
  videoPreview: (id: string, sceneId: string, resolution: string) =>
    request<VideoPreview>("GET", `/api/projects/${id}/videos/preview/${sceneId}?resolution=${resolution}`),
  takeVoiceReference: (id: string, sceneId: string) =>
    request<{ project: Project; character: string; reference_audio: string; note: string }>(
      "POST", `/api/projects/${id}/voices/scenes/${sceneId}/reference`, {}),
  unifyVoice: (id: string, sceneId: string) =>
    request<{ project: Project; provider: string }>("POST", `/api/projects/${id}/voices/scenes/${sceneId}/unify`),
  generateVideos: (id: string, body: { scene_ids?: string[]; resolution: string; confirmed?: boolean }) =>
    request<{ project: Project; started: number; estimate_usd: number; mock: boolean }>(
      "POST", `/api/projects/${id}/videos/generate`, body),
  setCurrentVideo: (id: string, sceneId: string, version: number) =>
    request<Project>("PUT", `/api/projects/${id}/videos/scenes/${sceneId}/current`, { version }),
  musicFilm: (id: string) =>
    request<{ seconds: number; held: number[]; url: string }>("POST", `/api/projects/${id}/export/music-film`),
  exportSummary: (id: string, includeUnvalidated: boolean) =>
    request<{ files: { scene_id: string; order: number; name: string; validated: boolean; url: string }[];
              missing: number[]; size_mb: number;
              film: { label: string; name: string; url: string; size_mb: number; updated_at: number }[];
              film_outdated?: number[] }>(
      "GET", `/api/projects/${id}/export/summary${includeUnvalidated ? "?include_unvalidated=true" : ""}`),
  chooseHook: (id: string, variantId: string) =>
    request<Project>("PUT", `/api/projects/${id}/story/hooks/chosen`, { variant_id: variantId }),

  characters: () => request<Character[]>("GET", "/api/characters"),
  libraryStyle: () => request<LibraryStyle>("GET", "/api/characters/style"),
  setLibraryStyle: (styleId: string) => request<LibraryStyle>("PUT", "/api/characters/style", { style_id: styleId }),
  createCharacter: (body: Partial<Character> & { name: string }) =>
    request<Character>("POST", "/api/characters", body),
  addVoiceSample: (slug: string, file: File, text: string, emotions: string, source: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("text", text);
    form.append("emotions", emotions);
    form.append("source", source);
    return request<Character>("POST", `/api/characters/${slug}/voice-samples`, form);
  },
  proposeVoice: (slug: string, file: File, text: string, source: string, say: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("text", text);
    form.append("source", source);
    form.append("say", say);
    return request<VoiceTry[]>("POST", `/api/characters/${slug}/voice-candidates`, form);
  },
  removeVoiceSample: (slug: string, index: number) =>
    request<Character>("DELETE", `/api/characters/${slug}/voice-samples/${index}`),
  designVoice: (slug: string, instruct: string, text: string) =>
    request<VoiceTry[]>("POST", `/api/characters/${slug}/voice-design`, { instruct, text }),
  voiceHeard: (slug: string) => request<Character>("POST", `/api/characters/${slug}/voice-heard`),
  adoptVoice: (slug: string, stem: string) =>
    request<Character>("POST", `/api/characters/${slug}/voice-tries/${stem}/adopt`),
  removeVoiceTry: (slug: string, stem: string) =>
    request<VoiceTry[]>("DELETE", `/api/characters/${slug}/voice-tries/${stem}`),
  gpuJobs: () => request<GpuJob[]>("GET", "/api/gpu-queue/jobs"),
  cancelGpuJob: (id: string) => request<GpuJob[]>("DELETE", `/api/gpu-queue/jobs/${id}`),
  voiceTries: (slug: string) => request<VoiceTry[]>("GET", `/api/characters/${slug}/voice-tries`),
  tryVoice: (slug: string, text: string, emotion: string) =>
    request<VoiceTry[]>("POST", `/api/characters/${slug}/voice-tries`, { text, emotion }),
  updateCharacter: (slug: string, changes: Record<string, unknown>) =>
    request<Character>("PUT", `/api/characters/${slug}`, changes),
  duplicateCharacter: (slug: string) => request<Character>("POST", `/api/characters/${slug}/duplicate`, {}),
  deleteCharacter: (slug: string) => request<unknown>("DELETE", `/api/characters/${slug}`),
  uploadImages: (slug: string, files: FileList | File[], role: ImageRole = "final", style?: string) =>
    request<Character>("POST", `/api/characters/${slug}/images?role=${role}${style ? `&style=${style}` : ""}`,
                       toForm(files)),
  sheetViews: () => request<SheetViews>("GET", "/api/characters/sheet-views"),
  stylize: (slug: string, body: { style_id: string; view: string; provider_id: string; quality: string;
                                  confirmed?: boolean }) =>
    request<StylizeResult>("POST", `/api/characters/${slug}/stylize`, body),
  makeCharacterImageFirst: (slug: string, name: string) =>
    request<Character>("PUT", `/api/characters/${slug}/images/${encodeURIComponent(name)}/first`),
  deleteCharacterImage: (slug: string, name: string) =>
    request<Character>("DELETE", `/api/characters/${slug}/images/${name}`),

  drawOutfit: (slug: string, index: number, style_id: string) =>
    request<Character>("POST", `/api/characters/${slug}/wardrobe/${index}/draw`, { style_id }),
  drawPlace: (slug: string, style_id: string) => request<Place>("POST", `/api/places/${slug}/draw`, { style_id }),
  places: () => request<Place[]>("GET", "/api/places"),
  createPlace: (body: { name: string; description?: string; notes?: string }) =>
    request<Place>("POST", "/api/places", body),
  updatePlace: (slug: string, changes: Record<string, unknown>) => request<Place>("PUT", `/api/places/${slug}`, changes),
  deletePlace: (slug: string) => request<unknown>("DELETE", `/api/places/${slug}`),
  uploadPlaceImages: (slug: string, files: File[]) => request<Place>("POST", `/api/places/${slug}/images`, toForm(files)),
  drawPlate: (slug: string, viewId: string, style_id: string) =>
    request<Place>("POST", `/api/places/${slug}/views/${viewId}/plate`, { style_id }),
  setPlaceViews: (slug: string, views: PlaceView[]) => request<Place>("PUT", `/api/places/${slug}/views`, views),
  deletePlaceImage: (slug: string, name: string) => request<Place>("DELETE", `/api/places/${slug}/images/${name}`),

  costs: (projectId?: string) =>
    request<CostsResponse>("GET", `/api/costs${projectId ? `?project_id=${projectId}` : ""}`),
};

function toForm(files: FileList | File[]): FormData {
  const form = new FormData();
  Array.from(files).forEach((f) => form.append("files", f));
  return form;
}

// Local models cost nothing: show "gratuit" rather than 0.000 $.
export const usd = (v: number) => (v === 0 ? "gratuit" : `${v.toFixed(v < 1 ? 3 : 2)} $`);
