// Step 5, the scene workshop. Toolbar: the models and batch runs. Left: every scene and where it
// stands. Right: one scene, everything about it in four tabs (plan, image, animation, voice), each
// field editable in one place only.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, usd } from "../api";
import type { ImageTarget } from "../api";
import SceneActions from "../components/SceneActions";
import SceneImage, { type ImageGen } from "../components/scene/SceneImage";
import SceneList from "../components/scene/SceneList";
import ScenePlan from "../components/scene/ScenePlan";
import SceneVideo, { type VideoGen } from "../components/scene/SceneVideo";
import { imageState, isChained, sceneTitle, STATE_LABEL, videoState } from "../components/scene/state";
import StartFrame from "../components/StartFrame";
import VoicePanel from "../components/VoicePanel";
import { remember } from "../prefs";
import type { Project, Scene, VideoOptions } from "../types";

type Tab = "plan" | "image" | "video" | "voice";
const TABS: [Tab, string][] = [["plan", "Plan"], ["image", "Image"], ["video", "Animation"], ["voice", "Voix"]];

// Retry a batch after the budget confirmation (HTTP 428).
async function withConfirm<T>(run: (confirmed: boolean) => Promise<T>): Promise<T> {
  try {
    return await run(false);
  } catch (e) {
    if (e instanceof ApiError && e.status === 428 && confirm(e.message + "\n\nContinuer quand même ?")) return run(true);
    throw e;
  }
}

export function StepScenes({ project, sceneId, onSelect }: {
  project: Project; sceneId: string | null; onSelect: (id: string) => void;
}) {
  const qc = useQueryClient();
  const scenes = project.scenes;
  const imgOpts = useQuery({ queryKey: ["image-options", project.id], queryFn: () => api.imageOptions(project.id) });
  const scenesKey = scenes.map((s) => `${s.id}:${s.video_provider}:${s.duration_s}:${s.voice_method}`).join();
  const vidOpts = useQuery({ queryKey: ["video-options", project.id, scenesKey], queryFn: () => api.videoOptions(project.id) });
  const [imageModel, setImageModel] = useState(() => remember("scene-image-model"));
  const [quality, setQuality] = useState(() => remember("scene-image-quality") || "hd");
  const [resolution, setResolution] = useState(() => remember("video-resolution") || "480p");
  const models = imgOpts.data?.models ?? [];
  const model = models.find((m) => m.id === imageModel && m.available)
    ?? models.find((m) => m.id === imgOpts.data?.default_model) ?? models.find((m) => m.available);
  const finalModel = models.find((m) => m.id === imgOpts.data?.final_model && m.id !== model?.id);
  const mock = !!imgOpts.data?.mock;
  const unit = model?.estimate_usd[quality] ?? 0;
  const imagePrice = (n: number) => (mock ? "simulation" : unit ? `≈ ${usd(unit * n)}` : "gratuit");

  // batch: start images missing (not chained), end images whose prompt is written
  const missing = scenes.filter((s) => !s.image_path && !isChained(s) && s.image_status !== "running");
  const missingEnds = scenes.filter((s) => s.end_image_prompt.trim() && !s.end_image_path && s.end_image_status !== "running");
  const toMake = missing.length + missingEnds.length;
  // same rule as the server: a chained scene is ready when the previous one has a video or is in the batch
  const ready: Scene[] = [];
  for (const s of scenes) {
    if (s.video_path || s.video_status === "running") continue;
    const prev = scenes.find((o) => o.order === s.order - 1);
    if (isChained(s) ? !!prev && (!!prev.video_path || ready.includes(prev)) : !!s.image_path) ready.push(s);
  }
  const vModels = vidOpts.data?.models ?? [];
  const est = (s: Scene) => vidOpts.data?.estimates[s.id]?.[resolution] ?? 0;
  const coldStart = (list: Scene[]) => [...new Set(list.map((s) => s.video_provider))]
    .reduce((t, id) => t + (vModels.find((m) => m.id === id)?.cold_start_usd ?? 0), 0);
  const videoPrice = (v: number) => (vidOpts.data?.mock ? "simulation" : v ? `≈ ${usd(v)}` : "gratuit");
  const running = scenes.filter((s) => s.image_status === "running" || s.end_image_status === "running"
    || s.video_status === "running").length;

  const set = (r: { project: Project }) => qc.setQueryData(["project", project.id], r.project);
  const genImages = useMutation({
    mutationFn: (arg?: { ids: string[]; target?: ImageTarget; model?: string }) => withConfirm((confirmed) => api.generateImages(project.id, {
      scene_ids: arg?.ids, provider_id: arg?.model ?? model?.id ?? "", quality, target: arg?.target ?? "start", confirmed })),
    onSuccess: set,
  });
  const genVideos = useMutation({
    mutationFn: (ids?: string[]) => withConfirm((confirmed) => api.generateVideos(project.id, { scene_ids: ids, resolution, confirmed })),
    onSuccess: set,
  });

  // unsaved edits of the open scene: asked before leaving it
  const dirty = useRef<Record<string, boolean>>({});
  const select = (id: string) => {
    if (Object.values(dirty.current).some(Boolean)
        && !confirm("Des modifications de cette scène ne sont pas enregistrées. Les abandonner ?")) return;
    dirty.current = {};
    onSelect(id);
  };

  if (!scenes.length) return <div className="card notice">Fais d'abord le découpage en scènes (étape Découpage).</div>;
  const current = scenes.find((s) => s.id === sceneId) ?? scenes[0];

  return (
    <div className="stack">
      <div className="card toolbar">
        <label className="field">Modèle d'image
          <select value={model?.id ?? ""} onChange={(e) => setImageModel(remember("scene-image-model", e.target.value))}>
            {models.map((x) => (
              <option key={x.id} value={x.id} disabled={!x.available}>
                {x.label} — {usd(x.estimate_usd[quality] ?? 0)}{x.available ? "" : ` (${x.reason})`}</option>
            ))}
          </select>
        </label>
        <label className="field">Définition
          <select value={quality} onChange={(e) => setQuality(remember("scene-image-quality", e.target.value))}>
            {imgOpts.data?.qualities.map((q) => <option key={q.id} value={q.id}>{q.label}</option>)}
          </select>
        </label>
        <label className="field">Résolution vidéo
          <select value={resolution} onChange={(e) => setResolution(remember("video-resolution", e.target.value))}>
            {vidOpts.data?.resolutions.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
        </label>
        <div className="toolbar-actions">
          <button disabled={!model || !toMake || genImages.isPending} onClick={() => genImages.mutate(undefined)}
                  title={missingEnds.length ? `dont ${missingEnds.length} image(s) de fin` : ""}>
            Générer les {toMake} image(s) manquante(s) ({imagePrice(toMake)})</button>
          <button disabled={!ready.length || genVideos.isPending} onClick={() => genVideos.mutate(undefined)}>
            Animer les {ready.length} scène(s) prête(s) ({videoPrice(ready.reduce((t, s) => t + est(s), 0) + coldStart(ready))})</button>
          {running > 0 && <span className="badge badge-warn">{running} en cours…</span>}
        </div>
        {(genImages.error || genVideos.error) && <p className="error">{(genImages.error ?? genVideos.error)?.message}</p>}
      </div>

      <div className="workbench">
        <SceneList project={project} selected={current.id} onSelect={select} />
        <ScenePanel key={current.id} project={project} scene={current} dirty={dirty} onSelect={select}
                    videoOptions={vidOpts.data}
                    imageGen={{ model: model?.id ?? "", modelLabel: model?.label ?? "—", unitPrice: imagePrice(1),
                                busy: genImages.isPending,
                                generate: (target) => genImages.mutate({ ids: [current.id], target }),
                                final: finalModel ? { label: finalModel.label.split(" (")[0],
                                  generate: () => genImages.mutate({ ids: [current.id], model: finalModel.id }) } : null }}
                    videoGen={{ resolution, price: videoPrice(est(current) + coldStart([current])), busy: genVideos.isPending,
                                generate: () => genVideos.mutate([current.id]) }} />
      </div>
    </div>
  );
}

function ScenePanel({ project, scene: s, dirty, onSelect, videoOptions, imageGen, videoGen }: {
  project: Project; scene: Scene; dirty: React.MutableRefObject<Record<string, boolean>>; onSelect: (id: string) => void;
  videoOptions?: VideoOptions; imageGen: ImageGen; videoGen: VideoGen;
}) {
  const qc = useQueryClient();
  // open tab: in the URL (?onglet=image), else the last one used
  const [params, setParams] = useSearchParams();
  const fromUrl = TABS.find(([t]) => t === params.get("onglet"))?.[0];
  const tab: Tab = fromUrl ?? ((remember("scene-tab") as Tab) || "plan");
  const setTab = (t: Tab) => {
    remember("scene-tab", t);
    const next = new URLSearchParams(params);
    next.set("onglet", t);
    setParams(next, { replace: true });
  };
  const mark = useMemo(() => {
    const m = (k: string) => (d: boolean) => { dirty.current[k] = d; };
    return { plan: m("plan"), image: m("image"), video: m("video") };
  }, [dirty]);
  const chain = useMutation({
    mutationFn: (on: boolean) => api.updateScene(project.id, s.id, { use_last_image: on }),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  const i = project.scenes.findIndex((o) => o.id === s.id);
  const prev = project.scenes[i - 1];
  const next = project.scenes[i + 1];
  const iState = imageState(s);
  const vState = videoState(s);
  const voiceNote = !s.dialogues.length ? "Personne ne parle dans cette scène."
    : !s.video_path ? "La voix se règle une fois la scène animée." : null;

  return (
    <section className="card stack scene-panel">
      <div className="row">
        <button disabled={!prev} onClick={() => prev && onSelect(prev.id)} title="Scène précédente">←</button>
        <h3 style={{ margin: 0 }}>{sceneTitle(s)}</h3>
        <button disabled={!next} onClick={() => next && onSelect(next.id)} title="Scène suivante">→</button>
        <span className="muted">{s.duration_s} s · {s.location || "lieu libre"}</span>
        <span className="spacer" />
        {!s.is_hook && (
          <label className="check" title="Plan continu : la scène démarre sur la dernière image de la vidéo précédente">
            <input type="checkbox" checked={s.use_last_image} disabled={chain.isPending || s.image_status === "running"}
                   onChange={(e) => chain.mutate(e.target.checked)} />Enchaînée sur la précédente</label>
        )}
        <SceneActions project={project} scene={s} />
      </div>
      <p className="muted" style={{ margin: 0 }}>{s.summary}</p>

      <div className="scene-media">
        <figure>
          <StartFrame project={project} scene={s} />
          <figcaption className="muted">Image : {STATE_LABEL[iState]}</figcaption>
        </figure>
        <figure>
          {s.video_path
            ? <video className="scene-image" src={`/media/${s.video_path}`} controls
                     poster={s.image_path && !isChained(s) ? `/media/${s.image_path}` : undefined} />
            : <div className="scene-image placeholder">{s.video_status === "running" ? "Animation en cours…" : "Pas encore de vidéo"}</div>}
          <figcaption className="muted">Vidéo : {STATE_LABEL[vState]}</figcaption>
        </figure>
      </div>

      <div className="tabs" role="tablist">
        {TABS.map(([t, label]) => (
          <button key={t} role="tab" aria-selected={tab === t} className={`tab ${tab === t ? "active" : ""}`} onClick={() => setTab(t)}>
            {label}</button>
        ))}
      </div>
      {/* every tab stays mounted (hidden): switching tabs keeps unsaved edits */}
      <div hidden={tab !== "plan"}><ScenePlan project={project} scene={s} onDirty={mark.plan} /></div>
      <div hidden={tab !== "image"}>
        <SceneImage project={project} scene={s} gen={imageGen} active={tab === "image"} onDirty={mark.image} /></div>
      <div hidden={tab !== "video"}>
        <SceneVideo project={project} scene={s} options={videoOptions} gen={videoGen} active={tab === "video"} onDirty={mark.video} /></div>
      <div hidden={tab !== "voice"}>
        {voiceNote ? <p className="muted">{voiceNote}</p> : <VoicePanel project={project} scene={s} />}</div>
    </section>
  );
}
