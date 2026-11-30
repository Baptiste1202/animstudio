// Step 5: start image of each scene (characters + place + style board), versions, validation.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError, usd } from "../api";
import type { ImageTarget } from "../api";
import ImageDropZone from "../components/ImageDropZone";
import SceneActions from "../components/SceneActions";
import StartFrame from "../components/StartFrame";
import type { Project, Scene } from "../types";

const remember = (k: string, v?: string): string => {
  try {
    if (v !== undefined) localStorage.setItem(k, v);
    return localStorage.getItem(k) ?? "";
  } catch {
    return v ?? "";
  }
};

const ROLE_LABEL = { start: "image de départ", character: "personnage", place: "lieu (appui)", style: "style" } as const;

export function StepImages({ project }: { project: Project }) {
  const qc = useQueryClient();
  const opts = useQuery({ queryKey: ["image-options", project.id], queryFn: () => api.imageOptions(project.id) });
  const [model, setModel] = useState(() => remember("scene-image-model"));
  const [quality, setQuality] = useState(() => remember("scene-image-quality") || "hd");
  useEffect(() => {
    const ok = opts.data?.models.some((m) => m.id === model && m.available);
    if (opts.data && !ok && opts.data.default_model) setModel(opts.data.default_model);
  }, [opts.data, model]);

  const m = opts.data?.models.find((x) => x.id === model);
  const unit = m?.estimate_usd[quality] ?? 0;
  const scenes = project.scenes;
  const running = scenes.filter((s) => s.image_status === "running").length
    + scenes.filter((s) => s.end_image_status === "running").length;
  const chained = (s: Scene) => s.use_last_image && !s.is_hook;
  const missing = scenes.filter((s) => !s.image_path && !chained(s) && s.image_status !== "running");
  // end images are generated only where the author wrote an end prompt
  const missingEnds = scenes.filter((s) => s.end_image_prompt.trim() && !s.end_image_path && s.end_image_status !== "running");
  const toMake = missing.length + missingEnds.length;
  const validated = scenes.filter((s) => s.image_validated).length;

  const gen = useMutation({
    mutationFn: async (arg?: { ids: string[]; target?: ImageTarget }) => {
      const body = { scene_ids: arg?.ids, provider_id: model, quality, target: arg?.target ?? "start" };
      try {
        return await api.generateImages(project.id, body);
      } catch (e) {
        if (e instanceof ApiError && e.status === 428 && confirm(e.message + "\n\nContinuer quand même ?")) {
          return api.generateImages(project.id, { ...body, confirmed: true });
        }
        throw e;
      }
    },
    onSuccess: (r) => qc.setQueryData(["project", project.id], r.project),
  });
  const price = (n: number) => (opts.data?.mock ? "simulation" : `≈ ${usd(unit * n)}`);

  if (!scenes.length) return <div className="card notice">Fais d'abord le découpage en scènes (étape 4).</div>;
  return (
    <div className="stack">
      <div className="card stack">
        <h3 style={{ margin: 0 }}>Images de départ</h3>
        <p className="muted">Chaque image est dessinée à partir des images finales des personnages de la scène, des
          images du lieu (simple appui : le décor peut être recadré, agrandi, meublé) et de la planche du style.
          Elle devient la première image de l'animation.</p>
        <div className="form-grid">
          <label className="field">Modèle d'image
            <select value={model} onChange={(e) => setModel(remember("scene-image-model", e.target.value))}>
              {opts.data?.models.map((x) => (
                <option key={x.id} value={x.id} disabled={!x.available}>
                  {x.label} — {usd(x.estimate_usd[quality] ?? 0)}{x.available ? "" : ` (${x.reason})`}
                </option>
              ))}
            </select>
          </label>
          <label className="field">Définition
            <select value={quality} onChange={(e) => setQuality(remember("scene-image-quality", e.target.value))}>
              {opts.data?.qualities.map((q) => <option key={q.id} value={q.id}>{q.label}</option>)}
            </select>
          </label>
        </div>
        {m?.note && <p className="muted">{m.note}</p>}
        <div className="row">
          <button className="primary" disabled={!model || !toMake || gen.isPending}
                  onClick={() => gen.mutate(undefined)}>
            Générer les {toMake} image(s) manquante(s)
            {missingEnds.length ? `, dont ${missingEnds.length} image(s) de fin` : ""} ({price(toMake)})</button>
          {running > 0 && <span className="badge badge-warn">{running} en cours… (environ 20 à 60 s chacune)</span>}
          <span className="spacer" />
          <span className="muted">{validated} / {scenes.length} images validées</span>
        </div>
        {gen.error && <p className="error">{gen.error.message}</p>}
      </div>
      {scenes.map((s) => (
        <SceneImageCard key={s.id} project={project} scene={s} model={model} unitPrice={price(1)}
                        onGenerate={() => gen.mutate({ ids: [s.id] })}
                        onGenerateEnd={() => gen.mutate({ ids: [s.id], target: "end" })} busy={gen.isPending} />
      ))}
    </div>
  );
}

function SceneImageCard({ project, scene: s, model, unitPrice, onGenerate, onGenerateEnd, busy }: {
  project: Project; scene: Scene; model: string; unitPrice: string; onGenerate: () => void; onGenerateEnd: () => void;
  busy: boolean;
}) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const names = new Map((chars.data ?? []).map((c) => [c.slug, c.name]));
  const [prompt, setPrompt] = useState(s.image_prompt);
  useEffect(() => setPrompt(s.image_prompt), [s.image_prompt]);
  const [showPreview, setShowPreview] = useState(false);
  const preview = useQuery({
    queryKey: ["image-preview", s.id, model, s.image_prompt, s.characters.join(), s.location],
    queryFn: () => api.imagePreview(project.id, s.id, model), enabled: showPreview && !!model,
  });
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const save = useMutation({ mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, s.id, changes), onSuccess: set });
  const pick = useMutation({ mutationFn: (n: number) => api.setCurrentImage(project.id, s.id, n), onSuccess: set });
  const copy = useMutation({ mutationFn: (src: string) => api.copySceneImage(project.id, s.id, src), onSuccess: set });
  const [importing, setImporting] = useState(false);
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadSceneImage(project.id, s.id, file),
    onSuccess: (p) => { set(p); setImporting(false); },
  });
  const toBoard = useMutation({
    mutationFn: () => api.sceneImageToBoard(project.id, s.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["styles"] }),
  });
  const sources = project.scenes.filter((o) => o.id !== s.id && o.image_path);
  const label = (o: Scene) => `${o.is_hook ? "Accroche" : `Scène ${o.order + 1}`} — ${o.summary.slice(0, 60)}`;
  const images = s.versions.filter((v) => v.kind === "image" && v.path);
  const running = s.image_status === "running";
  const dirty = prompt !== s.image_prompt;
  const chained = s.use_last_image && !s.is_hook;
  const chainBox = !s.is_hook && (
    <label className="check" title="Plan continu : la scène démarre sur la dernière image de la vidéo précédente">
      <input type="checkbox" checked={s.use_last_image} disabled={running}
             onChange={(e) => save.mutate({ use_last_image: e.target.checked })} />Enchaînée sur la scène {s.order}</label>
  );

  if (chained) {
    return (
      <div className="card scene-row">
        <div className="stack" style={{ gap: 6 }}>
          <StartFrame project={project} scene={s} />
        </div>
        <div className="stack">
          <div className="row">
            <strong>Scène {s.order + 1}</strong>
            <span className="muted">{s.duration_s} s · {s.location || "lieu libre"} · {s.characters.map((c) => names.get(c) ?? c).join(", ") || "aucun personnage"}</span>
            <span className="spacer" />
            {chainBox}
            <SceneActions project={project} scene={s} />
          </div>
          <span className="muted">{s.summary}</span>
          <p className="muted">Pas d'image à générer : à l'étape 6, cette scène démarre sur la dernière image de la vidéo
            de la scène {s.order} (reprise à chaque animation, gratuit). Décoche pour lui donner sa propre image.</p>
          {save.error && <p className="error">{save.error.message}</p>}
          <EndImagePanel project={project} scene={s} model={model} unitPrice={unitPrice} onGenerate={onGenerateEnd} busy={busy} />
        </div>
      </div>
    );
  }

  return (
    <div className={`card scene-row ${s.image_validated ? "validated" : ""}`}>
      <div className="stack" style={{ gap: 6 }}>
        {s.image_path
          ? <a href={`/media/${s.image_path}`} target="_blank" rel="noreferrer"><img className="scene-image" src={`/media/${s.image_path}`} alt="" /></a>
          : <div className="scene-image placeholder">{running ? "Génération…" : "Pas encore d'image"}</div>}
        {running && s.image_path && <span className="badge badge-warn">nouvelle version en cours…</span>}
      </div>
      <div className="stack">
        <div className="row">
          <strong>{s.is_hook ? "Accroche" : `Scène ${s.order + 1}`}</strong>
          <span className="muted">{s.duration_s} s · {s.location || "lieu libre"} · {s.characters.map((c) => names.get(c) ?? c).join(", ") || "aucun personnage"}</span>
          <span className="spacer" />
          {chainBox}
          <label className="check"><input type="checkbox" checked={s.image_validated} disabled={!s.image_path || running}
            onChange={(e) => save.mutate({ image_validated: e.target.checked })} />Image validée</label>
          <SceneActions project={project} scene={s} />
        </div>
        <span className="muted">{s.summary}</span>
        <label className="field">Prompt de l'image (anglais)
          <textarea className="short" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
        </label>
        <div className="row">
          {dirty && <button onClick={() => setPrompt(s.image_prompt)}>Annuler</button>}
          <button disabled={!dirty || save.isPending} onClick={() => save.mutate({ image_prompt: prompt })}>Enregistrer le prompt</button>
          <button className={s.image_path ? "" : "primary"} disabled={running || busy || dirty || !model} onClick={onGenerate}
                  title={dirty ? "Enregistre d'abord le prompt" : ""}>
            {s.image_path ? "Régénérer" : "Générer"} ({unitPrice})</button>
          <button onClick={() => setShowPreview(!showPreview)}>{showPreview ? "Masquer" : "Voir"} le prompt envoyé</button>
          <button disabled={running} onClick={() => setImporting(!importing)}>
            {importing ? "Fermer" : "Importer mon image"}</button>
          {s.image_path && (
            <button disabled={toBoard.isPending || toBoard.isSuccess} onClick={() => toBoard.mutate()}
                    title="Cette image servira d'exemple de style pour les prochaines générations">
              {toBoard.isSuccess ? "Ajoutée à la planche du style" : "Ajouter à la planche du style"}</button>
          )}
        </div>
        {importing && (
          <div className="stack panel">
            <ImageDropZone disabled={upload.isPending} onFiles={(files) => upload.mutate(files[0])} />
            <span className="muted">{upload.isPending ? "Envoi…" : "Format vertical 9:16 conseillé. L'image actuelle reste dans les versions."}</span>
          </div>
        )}
        {sources.length > 0 && (
          <label className="field">Ou reprendre l'image d'une autre scène (gratuit)
            <select value="" disabled={running || copy.isPending} onChange={(e) => {
              const src = sources.find((o) => o.id === e.target.value);
              if (src && (!s.image_path || confirm(`Remplacer l'image actuelle par celle de « ${label(src)} » ? `
                + "L'image actuelle reste dans les versions."))) copy.mutate(src.id);
            }}>
              <option value="">Choisir une scène…</option>
              {sources.map((o) => <option key={o.id} value={o.id}>{label(o)}</option>)}
            </select>
          </label>
        )}
        {s.image_status === "failed" && <p className="error">Échec : {s.image_error}</p>}
        {(save.error || pick.error || copy.error || toBoard.error || upload.error) &&
          <p className="error">{(save.error ?? pick.error ?? copy.error ?? toBoard.error ?? upload.error)?.message}</p>}
        {showPreview && preview.data && (
          <div className="stack panel">
            <div className="strip">
              {preview.data.references.map((r, i) => (
                <figure key={i} className="strip-item" style={{ margin: 0 }}>
                  <img src={r.url} alt="" style={{ height: 90 }} />
                  <figcaption className="muted">{i + 1}. {r.role === "style" ? "style" : `${r.label} (${ROLE_LABEL[r.role]})`}</figcaption>
                </figure>
              ))}
            </div>
            <code style={{ whiteSpace: "pre-wrap" }}>{preview.data.prompt}</code>
          </div>
        )}
        {showPreview && preview.error && <p className="error">{preview.error.message}</p>}
        {images.length > 1 && (
          <div className="row">
            <span className="muted">Versions :</span>
            {images.map((v) => (
              <img key={v.n} src={`/media/${v.path}`} alt={`v${v.n}`} title={`v${v.n} · ${v.provider ?? ""} ${v.note} · ${usd(v.cost_usd)}`}
                   className={`version-thumb ${v.path === s.image_path ? "current" : ""}`}
                   onClick={() => v.path !== s.image_path && pick.mutate(v.n)} />
            ))}
          </div>
        )}
        <EndImagePanel project={project} scene={s} model={model} unitPrice={unitPrice} onGenerate={onGenerateEnd} busy={busy} />
      </div>
    </div>
  );
}

// Optional last frame: the video moves from the start image to this one (a reveal, a framing to land on).
function EndImagePanel({ project, scene: s, model, unitPrice, onGenerate, busy }: {
  project: Project; scene: Scene; model: string; unitPrice: string; onGenerate: () => void; busy: boolean;
}) {
  const qc = useQueryClient();
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const [prompt, setPrompt] = useState(s.end_image_prompt);
  useEffect(() => setPrompt(s.end_image_prompt), [s.end_image_prompt]);
  const [importing, setImporting] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const save = useMutation({ mutationFn: () => api.updateScene(project.id, s.id, { end_image_prompt: prompt }), onSuccess: set });
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadSceneImage(project.id, s.id, file, "end"),
    onSuccess: (p) => { set(p); setImporting(false); },
  });
  const copy = useMutation({ mutationFn: (src: string) => api.copySceneImage(project.id, s.id, src, "end"), onSuccess: set });
  const pick = useMutation({ mutationFn: (n: number) => api.setCurrentImage(project.id, s.id, n, "end"), onSuccess: set });
  const remove = useMutation({ mutationFn: () => api.removeEndImage(project.id, s.id), onSuccess: set });
  const preview = useQuery({
    queryKey: ["image-preview-end", s.id, model, s.end_image_prompt, s.end_location, s.image_path, s.characters.join()],
    queryFn: () => api.imagePreview(project.id, s.id, model, "end"),
    enabled: showPreview && !!model && !!s.end_image_prompt.trim(),
  });
  const running = s.end_image_status === "running";
  const dirty = prompt !== s.end_image_prompt;
  const versions = s.versions.filter((v) => v.kind === "end_image" && v.path);
  const sources = project.scenes.filter((o) => o.image_path);
  const label = (o: Scene) => `${o.id === s.id ? "Image de départ de cette scène" : o.is_hook ? "Accroche" : `Scène ${o.order + 1}`}`
    + (o.id === s.id ? "" : ` — ${o.summary.slice(0, 50)}`);
  const err = save.error ?? upload.error ?? copy.error ?? pick.error ?? remove.error;

  return (
    <details className="panel" open={!!(s.end_image_path || s.end_image_prompt || running) || undefined}>
      <summary><strong>Image de fin</strong> <span className="muted">(optionnelle : la vidéo arrive sur ce cadrage)</span>
        {s.end_image_path && <span className="badge badge-ok" style={{ marginLeft: 8 }}>active</span>}</summary>
      <div className="row" style={{ alignItems: "flex-start", marginTop: 8 }}>
        {s.end_image_path
          ? <a href={`/media/${s.end_image_path}`} target="_blank" rel="noreferrer">
              <img src={`/media/${s.end_image_path}`} alt="" style={{ width: 110, borderRadius: 6 }} /></a>
          : <div className="scene-image placeholder" style={{ width: 110, minHeight: 0, height: 196 }}>
              {running ? "Génération…" : "Pas d'image de fin"}</div>}
        <div className="stack" style={{ flex: 1 }}>
          <span className="muted">La vidéo part de l'image de départ et finit sur celle-ci (Seedance ; Wan ne la gère pas
            encore). Décris le cadrage d'arrivée et nomme les personnages visibles : leurs images, celles du lieu et
            l'image de départ sont envoyées comme références.</span>
          <textarea className="short" value={prompt} placeholder="ex. close-up on a palace window, through the glass we see Macron watching, smug"
                    onChange={(e) => setPrompt(e.target.value)} />
          <div className="row">
            {dirty && <button onClick={() => setPrompt(s.end_image_prompt)}>Annuler</button>}
            <button disabled={!dirty || save.isPending} onClick={() => save.mutate()}>Enregistrer le prompt</button>
            <button disabled={running || busy || dirty || !model || !s.end_image_prompt.trim()} onClick={onGenerate}
                    title={!s.image_path ? "Conseillé : génère d'abord l'image de départ (elle sert de référence)" : ""}>
              {s.end_image_path ? "Régénérer" : "Générer"} l'image de fin ({unitPrice})</button>
            <button disabled={!s.end_image_prompt.trim()} onClick={() => setShowPreview(!showPreview)}>
              {showPreview ? "Masquer" : "Voir"} le prompt envoyé</button>
            <button disabled={running} onClick={() => setImporting(!importing)}>{importing ? "Fermer" : "Importer"}</button>
            {s.end_image_path && <button className="danger" disabled={running || remove.isPending}
              onClick={() => remove.mutate()} title="La vidéo n'aura plus de dernière image imposée (l'image reste dans les versions)">Retirer</button>}
          </div>
          <label className="field" style={{ maxWidth: 360 }}>Lieu de l'image de fin
            <select value={s.end_location} disabled={running}
                    onChange={(e) => api.updateScene(project.id, s.id, { end_location: e.target.value }).then(set)}>
              <option value="">même lieu que la scène ({s.location || "aucun"})</option>
              {project.bible.locations.filter((l) => l.name !== s.location)
                .map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
            </select>
          </label>
          {!s.image_path && !s.use_last_image && <span className="muted">Génère d'abord l'image de départ : elle sert de
            référence pour que les deux images forment un même plan.</span>}
          {importing && (
            <div className="stack">
              <ImageDropZone disabled={upload.isPending} onFiles={(files) => upload.mutate(files[0])} />
              <span className="muted">{upload.isPending ? "Envoi…" : "Format vertical 9:16, même cadre que l'image de départ."}</span>
            </div>
          )}
          {sources.length > 0 && (
            <label className="field">Ou reprendre une image existante (gratuit)
              <select value="" disabled={running || copy.isPending} onChange={(e) => e.target.value && copy.mutate(e.target.value)}>
                <option value="">Choisir…</option>
                {sources.map((o) => <option key={o.id} value={o.id}>{label(o)}</option>)}
              </select>
            </label>
          )}
          {s.end_image_status === "failed" && <p className="error">Échec : {s.end_image_error}</p>}
          {err && <p className="error">{err.message}</p>}
          {showPreview && preview.data && (
            <div className="stack">
              <div className="strip">
                {preview.data.references.map((r, i) => (
                  <figure key={i} className="strip-item" style={{ margin: 0 }}>
                    <img src={r.url} alt="" style={{ height: 90 }} />
                    <figcaption className="muted">{i + 1}. {r.role === "style" ? "style" : `${r.label} (${ROLE_LABEL[r.role]})`}</figcaption>
                  </figure>
                ))}
              </div>
              <code style={{ whiteSpace: "pre-wrap" }}>{preview.data.prompt}</code>
            </div>
          )}
          {versions.length > 1 && (
            <div className="row">
              <span className="muted">Versions :</span>
              {versions.map((v) => (
                <img key={v.n} src={`/media/${v.path}`} alt={`v${v.n}`} title={`v${v.n} · ${v.provider ?? ""} ${v.note} · ${usd(v.cost_usd)}`}
                     className={`version-thumb ${v.path === s.end_image_path ? "current" : ""}`}
                     onClick={() => v.path !== s.end_image_path && pick.mutate(v.n)} />
              ))}
            </div>
          )}
        </div>
      </div>
    </details>
  );
}
