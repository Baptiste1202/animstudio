// Step 6: animate each scene from its start image (Wan 2.2 or Seedance with native voice).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import DialogueLines from "../components/DialogueLines";
import SceneActions from "../components/SceneActions";
import StartFrame from "../components/StartFrame";
import VoicePanel from "../components/VoicePanel";
import { useEffect, useState } from "react";
import { api, ApiError, usd } from "../api";
import type { Project, Scene, VideoOptions } from "../types";

const remember = (k: string, v?: string): string => {
  try {
    if (v !== undefined) localStorage.setItem(k, v);
    return localStorage.getItem(k) ?? "";
  } catch {
    return v ?? "";
  }
};

const chainedScene = (s: Scene) => s.use_last_image && !s.is_hook;

export function StepAnimations({ project }: { project: Project }) {
  const qc = useQueryClient();
  const scenesKey = project.scenes.map((s) => `${s.id}:${s.video_provider}:${s.duration_s}:${s.voice_method}`).join();
  const opts = useQuery({ queryKey: ["video-options", project.id, scenesKey], queryFn: () => api.videoOptions(project.id) });
  const [resolution, setResolution] = useState(() => remember("video-resolution") || "480p");
  const scenes = project.scenes;
  // Same rule as the server: a chained scene is ready when the previous one has a video or is in the batch.
  const ready: Scene[] = [];
  for (const s of scenes) {
    if (s.video_path || s.video_status === "running") continue;
    const prev = scenes.find((o) => o.order === s.order - 1);
    const ok = chainedScene(s) ? !!prev && (!!prev.video_path || ready.includes(prev)) : !!s.image_path;
    if (ok) ready.push(s);
  }
  const running = scenes.filter((s) => s.video_status === "running").length;
  const validated = scenes.filter((s) => s.video_validated).length;
  const noImage = scenes.filter((s) => !s.image_path && !chainedScene(s)).length;
  const est = (s: Scene) => opts.data?.estimates[s.id]?.[resolution] ?? 0;
  const models = opts.data?.models ?? [];
  const coldStart = (list: Scene[]) => [...new Set(list.map((s) => s.video_provider))]
    .reduce((t, id) => t + (models.find((m) => m.id === id)?.cold_start_usd ?? 0), 0);
  const total = (list: Scene[]) => list.reduce((t, s) => t + est(s), 0) + coldStart(list);
  const price = (v: number) => (opts.data?.mock ? "simulation" : `≈ ${usd(v)}`);

  const gen = useMutation({
    mutationFn: async (sceneIds?: string[]) => {
      const body = { scene_ids: sceneIds, resolution };
      try {
        return await api.generateVideos(project.id, body);
      } catch (e) {
        if (e instanceof ApiError && e.status === 428 && confirm(e.message + "\n\nContinuer quand même ?")) {
          return api.generateVideos(project.id, { ...body, confirmed: true });
        }
        throw e;
      }
    },
    onSuccess: (r) => qc.setQueryData(["project", project.id], r.project),
  });

  if (!scenes.length) return <div className="card notice">Fais d'abord le découpage en scènes (étape 4).</div>;
  return (
    <div className="stack">
      <div className="card stack">
        <h3 style={{ margin: 0 }}>Animations</h3>
        <p className="muted">Chaque scène est animée à partir de son image de départ. Seedance génère aussi la voix
          (répliques, langue et voix du personnage) et les bruitages ; Wan 2.2 anime sans son : la voix et la
          synchronisation des lèvres viendront à l'étape 7. Commence en 480p pour vérifier, puis passe en 720p
          les scènes validées.</p>
        <div className="row">
          <label className="field" style={{ minWidth: 200 }}>Résolution
            <select value={resolution} onChange={(e) => setResolution(remember("video-resolution", e.target.value))}>
              {opts.data?.resolutions.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
          </label>
          <button className="primary" disabled={!ready.length || gen.isPending} onClick={() => gen.mutate(undefined)}>
            Animer les {ready.length} scène(s) prête(s) ({price(total(ready))})</button>
          {running > 0 && <span className="badge badge-warn">{running} en cours… (1 à 5 min chacune, plus le démarrage de Wan)</span>}
          <span className="spacer" />
          <span className="muted">{validated} / {scenes.length} vidéos validées</span>
        </div>
        {noImage > 0 && <p className="muted">{noImage} scène(s) sans image de départ : fais-les à l'étape 5.</p>}
        {coldStart(ready) > 0 && !opts.data?.mock && (
          <p className="muted">Le prix inclut un démarrage de ton endpoint Wan (≈ {usd(coldStart(ready))}, chargement
            du modèle) : il s'arrête 2 s après le dernier clip.</p>
        )}
        {gen.error && <p className="error">{gen.error.message}</p>}
      </div>
      {scenes.map((s) => (
        <SceneVideoCard key={s.id} project={project} scene={s} options={opts.data} resolution={resolution}
                        price={price(est(s) + coldStart([s]))} onGenerate={() => gen.mutate([s.id])} busy={gen.isPending} />
      ))}
    </div>
  );
}

function SceneVideoCard({ project, scene: s, options, resolution, price, onGenerate, busy }: {
  project: Project; scene: Scene; options?: VideoOptions; resolution: string; price: string;
  onGenerate: () => void; busy: boolean;
}) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const names = new Map((chars.data ?? []).map((c) => [c.slug, c.name]));
  const draftOf = () => ({ animation_prompt: s.animation_prompt, camera: s.camera, dialogues: s.dialogues,
                           duration_s: s.duration_s });
  const [draft, setDraft] = useState(draftOf);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => setDraft(draftOf()), [s.animation_prompt, s.camera, JSON.stringify(s.dialogues), s.duration_s]);
  const custom = !!s.video_prompt_override.trim();
  const [showPreview, setShowPreview] = useState(false);
  const preview = useQuery({
    queryKey: ["video-preview", s.id, resolution, s.animation_prompt, s.camera, s.video_provider, s.voice_method,
               s.video_prompt_override, s.dialogues.map((d) => d.line).join("|")],
    queryFn: () => api.videoPreview(project.id, s.id, resolution), enabled: showPreview,
  });
  const [sent, setSent] = useState("");
  useEffect(() => { if (preview.data) setSent(preview.data.prompt); }, [preview.data]);
  const sentDirty = !!preview.data && sent.trim() !== preview.data.prompt;
  const saveSent = () => save.mutate({ video_prompt_override: sent.trim() === preview.data?.auto_prompt ? "" : sent.trim() });
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const save = useMutation({ mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, s.id, changes), onSuccess: set });
  const pick = useMutation({ mutationFn: (n: number) => api.setCurrentVideo(project.id, s.id, n), onSuccess: set });
  const videos = s.versions.filter((v) => v.kind === "video" && v.path);
  const running = s.video_status === "running";
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftOf());
  const model = options?.models.find((m) => m.id === s.video_provider);
  const prevHasVideo = !!project.scenes.find((o) => o.order === s.order - 1)?.video_path;

  const setModel = (id: string) => {
    const m = options?.models.find((x) => x.id === id);
    // Native-audio models say the lines themselves; others need a voice added at step 7.
    save.mutate(m?.native_audio ? { video_provider: id, voice_method: "native", lipsync_method: "native" }
      : { video_provider: id, voice_method: "tts", lipsync_method: s.dialogues.length ? "infinitetalk_dub" : "none" });
  };

  return (
    <div className={`card scene-row ${s.video_validated ? "validated" : ""}`}>
      <div className="stack" style={{ gap: 6 }}>
        {s.video_path
          ? <video className="scene-image" src={`/media/${s.video_path}`}
                   poster={s.image_path && !chainedScene(s) ? `/media/${s.image_path}` : undefined} controls />
          : <StartFrame project={project} scene={s} />}
        {s.end_image_path && <a href={`/media/${s.end_image_path}`} target="_blank" rel="noreferrer" className="muted">
          → image de fin <img src={`/media/${s.end_image_path}`} alt="" style={{ width: 48, verticalAlign: "middle", borderRadius: 4 }} /></a>}
        {running && <span className="badge badge-warn">Animation en cours…</span>}
      </div>
      <div className="stack">
        <div className="row">
          <strong>{s.is_hook ? "Accroche" : `Scène ${s.order + 1}`}</strong>
          <span className="muted">{s.duration_s} s · {s.characters.map((c) => names.get(c) ?? c).join(", ") || "aucun personnage"}</span>
          {chainedScene(s) && <span className="badge badge-muted" title="Image de départ reprise de la fin de la vidéo précédente à chaque animation">enchaînée sur la scène {s.order}</span>}
          {s.end_image_path && (model?.last_image
            ? <span className="badge badge-ok" title="La vidéo arrive sur l'image de fin choisie à l'étape 5">avec image de fin</span>
            : <span className="badge badge-warn" title="Passe la scène sur Seedance pour utiliser l'image de fin">image de fin ignorée par ce modèle</span>)}
          <span className="spacer" />
          <label className="check"><input type="checkbox" checked={s.video_validated} disabled={!s.video_path || running}
            onChange={(e) => save.mutate({ video_validated: e.target.checked })} />Vidéo validée</label>
          <SceneActions project={project} scene={s} />
        </div>
        <div className="row">
          <label className="field" style={{ minWidth: 260 }}>Modèle vidéo
            <select value={s.video_provider} disabled={running} onChange={(e) => setModel(e.target.value)}>
              {options?.models.map((m) => (
                <option key={m.id} value={m.id} disabled={!m.available}>
                  {m.label}{m.native_audio ? " — voix et sons" : " — sans son"}{m.available ? "" : ` (${m.reason})`}
                </option>
              ))}
            </select>
          </label>
          {model?.deprecated && <span className="badge badge-warn">annoncé comme bientôt retiré</span>}
        </div>
        {custom && <p className="badge badge-warn">Prompt envoyé personnalisé : le mouvement, la caméra et les répliques
          ci-dessous ne le modifient plus (« Revenir au prompt automatique » pour les réutiliser).</p>}
        <label className="field">Mouvement (anglais)
          <textarea className="short" value={draft.animation_prompt} onChange={(e) => setDraft({ ...draft, animation_prompt: e.target.value })} />
        </label>
        <label className="field">Caméra
          <input value={draft.camera} onChange={(e) => setDraft({ ...draft, camera: e.target.value })} />
        </label>
        <div className="row">
          <strong>Répliques</strong>
          <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>durée de la scène (s)
            <input type="number" min={1} max={30} step={0.5} style={{ width: 80 }} value={draft.duration_s}
                   onChange={(e) => setDraft({ ...draft, duration_s: Number(e.target.value) })} /></label>
        </div>
        <DialogueLines project={project} lines={draft.dialogues} visible={s.characters} duration={draft.duration_s}
                       name={(slug) => names.get(slug) ?? slug} onChange={(dialogues) => setDraft({ ...draft, dialogues })} />
        <div className="row">
          {dirty && <button onClick={() => setDraft(draftOf())}>Annuler</button>}
          <button disabled={!dirty || save.isPending} onClick={() => save.mutate(draft)}>Enregistrer</button>
          <button className={s.video_path ? "" : "primary"}
                  disabled={!(s.image_path || (chainedScene(s) && prevHasVideo)) || running || busy || dirty || sentDirty}
                  onClick={onGenerate} title={dirty || sentDirty ? "Enregistre d'abord" : ""}>
            {s.video_path ? "Réanimer" : "Animer"} en {resolution} ({price})</button>
          <button onClick={() => setShowPreview(!showPreview)}>
            {showPreview ? "Masquer le prompt envoyé" : custom ? "Modifier le prompt envoyé (personnalisé)" : "Voir / modifier le prompt envoyé"}</button>
        </div>
        <VoicePanel project={project} scene={s} />
        {s.video_status === "failed" && <p className="error">Échec : {s.video_error}</p>}
        {(save.error || pick.error) && <p className="error">{(save.error ?? pick.error)?.message}</p>}
        {showPreview && preview.data && (
          <div className="stack panel">
            <span className="muted">{preview.data.model} · {preview.data.clips.length} clip(s) de {preview.data.clips.join(" + ")} s
              {preview.data.generate_audio ? " · son généré avec la vidéo" : " · sans son"}
              {preview.data.custom ? " · prompt personnalisé" : " · prompt automatique"}</span>
            <textarea value={sent} onChange={(e) => setSent(e.target.value)} style={{ minHeight: 160 }} />
            <div className="row">
              <button className="primary" disabled={!sentDirty || !sent.trim() || save.isPending} onClick={saveSent}>
                Enregistrer ce prompt</button>
              {sentDirty && <button onClick={() => setSent(preview.data!.prompt)}>Annuler</button>}
              {preview.data.custom && (
                <button disabled={save.isPending} onClick={() => save.mutate({ video_prompt_override: "" })}>
                  Revenir au prompt automatique</button>
              )}
            </div>
            <span className="muted">Le prompt est envoyé tel quel au modèle. Avec Seedance, garde les répliques entre
              guillemets et la langue de chaque personnage, sinon la voix ne suivra pas.</span>
          </div>
        )}
        {showPreview && preview.error && <p className="error">{preview.error.message}</p>}
        {videos.length > 1 && (
          <div className="row">
            <span className="muted">Versions :</span>
            {videos.map((v) => (
              <button key={v.n} className={v.path === s.video_path ? "primary" : ""} disabled={v.path === s.video_path}
                      title={`${v.provider ?? ""} · ${usd(v.cost_usd)}`} onClick={() => pick.mutate(v.n)}>
                v{v.n} · {v.note}</button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
