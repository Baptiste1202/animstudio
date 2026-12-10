import type {
  Character,
  CostsResponse,
  Direction,
  LibraryStyle,
  NewsRun,
  ImageRole,
  ModeDefinition,
  Place,
  PlaceView,
  Project,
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
  gpuStart: () => request<GpuStatus>("POST", "/api/gpu/start"),
  gpuStop: () => request<GpuStatus>("POST", "/api/gpu/stop"),
  settings: () => request<Settings>("GET", "/api/settings"),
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

  projects: () => request<Project[]>("GET", "/api/projects"),
  project: (id: string) => request<Project>("GET", `/api/projects/${id}`),
  createProject: (title: string) => request<Project>("POST", "/api/projects", { title }),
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
  newsProject: (day: string, index: number, newCharacters: string[]) =>
    request<{ project_id: string; created_characters: { slug: string; name: string; role: string }[] }>(
      "POST", `/api/news/${day}/ideas/${index}/project`, { new_characters: newCharacters }),

  storyEstimates: (id: string) => request<StoryEstimates>("GET", `/api/projects/${id}/story/estimates`),
  storyRun: (id: string, step: StoryStep, body: { confirmed?: boolean; replace?: boolean } = {}) =>
    request<StoryResult>("POST", `/api/projects/${id}/story/${step}`, body),
  directScene: (id: string, sceneId: string, confirmed = false) =>
    request<Direction>("POST", `/api/projects/${id}/story/direct/${sceneId}`, { confirmed }),
  restageScene: (id: string, sceneId: string) =>
    request<Project>("POST", `/api/projects/${id}/story/restage/${sceneId}`),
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
  exportSummary: (id: string, includeUnvalidated: boolean) =>
    request<{ files: { scene_id: string; order: number; name: string; validated: boolean; url: string }[];
              missing: number[]; size_mb: number;
              film: { label: string; name: string; url: string; size_mb: number; updated_at: number }[] }>(
      "GET", `/api/projects/${id}/export/summary${includeUnvalidated ? "?include_unvalidated=true" : ""}`),
  chooseHook: (id: string, variantId: string) =>
    request<Project>("PUT", `/api/projects/${id}/story/hooks/chosen`, { variant_id: variantId }),

  characters: () => request<Character[]>("GET", "/api/characters"),
  libraryStyle: () => request<LibraryStyle>("GET", "/api/characters/style"),
  setLibraryStyle: (styleId: string) => request<LibraryStyle>("PUT", "/api/characters/style", { style_id: styleId }),
  createCharacter: (body: Partial<Character> & { name: string }) =>
    request<Character>("POST", "/api/characters", body),
  updateCharacter: (slug: string, changes: Record<string, unknown>) =>
    request<Character>("PUT", `/api/characters/${slug}`, changes),
  duplicateCharacter: (slug: string) => request<Character>("POST", `/api/characters/${slug}/duplicate`, {}),
  deleteCharacter: (slug: string) => request<unknown>("DELETE", `/api/characters/${slug}`),
  uploadImages: (slug: string, files: FileList | File[], role: ImageRole = "final") =>
    request<Character>("POST", `/api/characters/${slug}/images?role=${role}`, toForm(files)),
  sheetViews: () => request<SheetViews>("GET", "/api/characters/sheet-views"),
  stylize: (slug: string, body: { style_id: string; view: string; provider_id: string; quality: string;
                                  confirmed?: boolean }) =>
    request<StylizeResult>("POST", `/api/characters/${slug}/stylize`, body),
  makeCharacterImageFirst: (slug: string, name: string) =>
    request<Character>("PUT", `/api/characters/${slug}/images/${encodeURIComponent(name)}/first`),
  deleteCharacterImage: (slug: string, name: string) =>
    request<Character>("DELETE", `/api/characters/${slug}/images/${name}`),

  places: () => request<Place[]>("GET", "/api/places"),
  createPlace: (body: { name: string; description?: string; notes?: string }) =>
    request<Place>("POST", "/api/places", body),
  updatePlace: (slug: string, changes: Record<string, unknown>) => request<Place>("PUT", `/api/places/${slug}`, changes),
  deletePlace: (slug: string) => request<unknown>("DELETE", `/api/places/${slug}`),
  uploadPlaceImages: (slug: string, files: File[]) => request<Place>("POST", `/api/places/${slug}/images`, toForm(files)),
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
