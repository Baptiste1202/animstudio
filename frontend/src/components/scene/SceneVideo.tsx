// "Animation" tab: the video of the scene, from its start image. Model, motion and camera, the prompt
// sent (editable), versions. Lines and duration are in the "Plan" tab.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../api";
import type { Project, Scene, VideoOptions } from "../../types";
import { isChained } from "./state";
import { chainedStart } from "../StartFrame";

export interface VideoGen {
  resolution: string;
  busy: boolean;
  generate: () => void;
  note?: string;             // what this animation is (music mode: a trial of the motion, without the song)
}

const draftOf = (s: Scene) => ({ animation_prompt: s.animation_prompt, camera: s.camera });

export default function SceneVideo({ project, scene: s, options, gen, active, onDirty }: {
  project: Project; scene: Scene; options?: VideoOptions; gen: VideoGen; active: boolean; onDirty: (dirty: boolean) => void;
}) {
  const qc = useQueryClient();
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const [draft, setDraft] = useState(() => draftOf(s));
  useEffect(() => setDraft(draftOf(s)), [s.animation_prompt, s.camera]);  // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftOf(s));
  const custom = !!s.video_prompt_override.trim();
  const [showSent, setShowSent] = useState(false);
  const preview = useQuery({
    queryKey: ["video-preview", s.id, gen.resolution, s.animation_prompt, s.camera, s.video_provider, s.voice_method,
               s.video_prompt_override, s.dialogues.map((d) => d.line).join("|")],
    queryFn: () => api.videoPreview(project.id, s.id, gen.resolution), enabled: active && showSent,
  });
  const [sent, setSent] = useState("");
  useEffect(() => { if (preview.data) setSent(preview.data.prompt); }, [preview.data]);
  const sentDirty = !!preview.data && sent.trim() !== preview.data.prompt;
  useEffect(() => onDirty(dirty || sentDirty), [dirty, sentDirty, onDirty]);
  const save = useMutation({ mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, s.id, changes), onSuccess: set });
  const restage = useMutation({ mutationFn: () => api.restageScene(project.id, s.id), onSuccess: set });
  // The start image changed since the motion was written: it is fitted again before animating.
  const stale = !!s.image_path && s.animation_image !== s.image_path && !custom && !isChained(s);
  const pick = useMutation({ mutationFn: (n: number) => api.setCurrentVideo(project.id, s.id, n), onSuccess: set });
  const saveSent = () => save.mutate({ video_prompt_override: sent.trim() === preview.data?.auto_prompt ? "" : sent.trim() });
  const videos = s.versions.filter((v) => v.kind === "video" && v.path);
  const running = s.video_status === "running";
  const model = options?.models.find((m) => m.id === s.video_provider);
  const prevHasVideo = !!project.scenes.find((o) => o.order === s.order - 1)?.video_path;
  const canStart = !!s.image_path || (isChained(s) && prevHasVideo);

  const setModel = (id: string) => {
    const m = options?.models.find((x) => x.id === id);
    // Native-audio models say the lines themselves; the others get the voice afterwards.
    save.mutate(m?.native_audio ? { video_provider: id, voice_method: "native", lipsync_method: "native" }
      : { video_provider: id, voice_method: "tts", lipsync_method: "none" });
  };

  return (
    <div className="stack">
      <div className="row">
        <label className="field" style={{ minWidth: 280 }}>Modèle vidéo
          <select value={s.video_provider} disabled={running} onChange={(e) => setModel(e.target.value)}>
            {options?.models.map((m) => (
              <option key={m.id} value={m.id} disabled={!m.available}>
                {m.label}{m.native_audio ? " — voix et sons" : " — sans son"}{m.available ? "" : ` (${m.reason})`}
              </option>
            ))}
          </select>
        </label>
        <span className="spacer" />
        <label className="check"><input type="checkbox" checked={s.video_validated} disabled={!s.video_path || running}
          onChange={(e) => save.mutate({ video_validated: e.target.checked })} />Vidéo validée</label>
      </div>
      {custom && <p className="badge badge-warn">Prompt envoyé personnalisé : le mouvement, la caméra et les répliques ne
        le modifient plus (« Revenir au prompt automatique » ci-dessous pour les réutiliser).</p>}
      {stale && <p className="badge badge-warn">L'image a changé depuis l'écriture du mouvement : le metteur en scène
        l'adaptera à l'image avant d'animer.</p>}
      {!stale && s.staging_note && <p className="muted">Adapté à l'image : {s.staging_note}</p>}
      <label className="field">Mouvement (anglais)
        <textarea className="short" value={draft.animation_prompt} onChange={(e) => setDraft({ ...draft, animation_prompt: e.target.value })} />
      </label>
      <label className="field">Caméra
        <input value={draft.camera} onChange={(e) => setDraft({ ...draft, camera: e.target.value })} />
      </label>
      <div className="row">
        {dirty && <button onClick={() => setDraft(draftOf(s))}>Annuler</button>}
        <button disabled={!dirty || save.isPending} onClick={() => save.mutate(draft)}>Enregistrer</button>
        {/* a chained shot can be fitted once its start is taken from the previous video (Le Boulet scene 3) */}
        <button disabled={!s.image_path || (isChained(s) && !chainedStart(project, s)?.fresh) || dirty || running || restage.isPending}
                onClick={() => restage.mutate()}
                title="Le metteur en scène regarde l'image de départ et réécrit le mouvement pour qu'il se joue depuis elle">
          {restage.isPending ? "Adaptation…" : "Adapter à l'image"}</button>
        <button className={s.video_path ? "" : "primary"} disabled={!canStart || running || gen.busy || dirty || sentDirty}
                onClick={gen.generate} title={!canStart ? "Il faut d'abord une image de départ (onglet Image)" : dirty || sentDirty ? "Enregistre d'abord" : ""}>
          {running ? "Animation en cours…" : s.video_path ? "Réanimer" : "Animer"} en {gen.resolution}</button>
      </div>
      {gen.note && <p className="muted">{gen.note}</p>}
      {!canStart && <span className="muted">Il faut d'abord une image de départ (onglet Image).</span>}
      {s.video_status === "failed" && <p className="error">Échec : {s.video_error}</p>}
      {(save.error || pick.error || restage.error) && <p className="error">{(save.error ?? pick.error ?? restage.error)?.message}</p>}

      <details className="panel" onToggle={(e) => setShowSent((e.target as HTMLDetailsElement).open)}>
        <summary className="muted">Prompt envoyé au modèle vidéo{custom ? " (personnalisé)" : ""}</summary>
        {preview.data && (
          <div className="stack" style={{ marginTop: 8 }}>
            <span className="muted">{preview.data.model} · {preview.data.clips.length} clip(s) de {preview.data.clips.join(" + ")} s
              {preview.data.generate_audio ? " · son généré avec la vidéo" : " · sans son"}</span>
            <textarea value={sent} onChange={(e) => setSent(e.target.value)} style={{ minHeight: 160 }} />
            <div className="row">
              <button className="primary" disabled={!sentDirty || !sent.trim() || save.isPending} onClick={saveSent}>Enregistrer ce prompt</button>
              {sentDirty && <button onClick={() => setSent(preview.data!.prompt)}>Annuler</button>}
              {preview.data.custom && <button disabled={save.isPending} onClick={() => save.mutate({ video_prompt_override: "" })}>
                Revenir au prompt automatique</button>}
            </div>
          </div>
        )}
        {preview.error && <p className="error">{preview.error.message}</p>}
      </details>

      {videos.length > 1 && (
        <div className="row">
          <span className="muted">Versions :</span>
          {videos.map((v) => (
            <button key={v.n} className={v.path === s.video_path ? "primary" : ""} disabled={v.path === s.video_path}
                    title={v.provider ?? ""} onClick={() => pick.mutate(v.n)}>v{v.n} · {v.note}</button>
          ))}
        </div>
      )}
      {model?.deprecated && <span className="badge badge-warn">modèle annoncé comme bientôt retiré</span>}
    </div>
  );
}
