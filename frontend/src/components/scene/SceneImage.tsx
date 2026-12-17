// "Image" tab: the start image of the scene. Prompt and generation first; right below, always visible,
// what the chosen model will receive (images and prompt), so that a change of character, place or
// prompt shows at once. Rare actions and the end image are folded away.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../api";
import type { ImageTarget } from "../../api";
import type { Project, Scene, SceneImagePreview } from "../../types";
import { preview as thumb } from "../../media";
import ImageDropZone from "../ImageDropZone";
import { chainedStart } from "../StartFrame";
import { isChained, sceneTitle } from "./state";

const ROLE_LABEL = { start: "image de départ", character: "personnage", place: "lieu (appui)", plate: "plateau (décor fixe)",
                     style: "style" } as const;

export interface ImageGen {
  model: string;          // the final image model (local), used for every image
  busy: boolean;
  generate: (target: ImageTarget) => void;
  draft: (() => void) | null;   // quick try with the fast local model; null when unavailable
}

export default function SceneImage({ project, scene: s, gen, active, onDirty }: {
  project: Project; scene: Scene; gen: ImageGen; active: boolean; onDirty: (dirty: boolean) => void;
}) {
  const qc = useQueryClient();
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const [prompt, setPrompt] = useState(s.image_prompt);
  useEffect(() => setPrompt(s.image_prompt), [s.image_prompt]);
  const dirty = prompt !== s.image_prompt;
  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  const chained = isChained(s);
  const preview = useQuery({
    queryKey: ["image-preview", s.id, gen.model, s.image_prompt, s.characters.join(), s.location, s.view],
    queryFn: () => api.imagePreview(project.id, s.id, gen.model), enabled: active && !!gen.model && !chained,
  });
  const save = useMutation({ mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, s.id, changes), onSuccess: set });
  const pick = useMutation({ mutationFn: (n: number) => api.setCurrentImage(project.id, s.id, n), onSuccess: set });
  const lastFrame = useMutation({ mutationFn: () => api.takeLastFrame(project.id, s.id), onSuccess: set });
  const faces = useMutation({ mutationFn: () => api.redrawFaces(project.id, s.id), onSuccess: set });
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const names = s.characters.map((slug) => chars.data?.find((c) => c.slug === slug)?.name ?? slug).join(" et ");
  const running = s.image_status === "running";
  const images = s.versions.filter((v) => v.kind === "image" && v.path);
  // Camera axes of the scene's place that have a plate in the project's style
  const places = useQuery({ queryKey: ["places"], queryFn: api.places });
  const place = places.data?.find((pl) => pl.slug === project.bible.locations.find((l) => l.name === s.location)?.place);
  const views = place?.views.filter((v) => v.plates[project.style]) ?? [];

  if (chained) {
    const chain = chainedStart(project, s);
    const current = s.versions.find((v) => v.kind === "image" && v.path === s.image_path);
    // the drift check went back to the previous scene's drawn image (a face it judged changed at the end of the
    // video, Le Boulet scene 2: a close-up taken for a drift): the author can start from the last frame anyway
    const redrawn = current?.note.startsWith("le visage avait dérivé");
    // One line says what the video will start from, one button changes it (Le Boulet scene 28, 17 Dec 2026: three
    // stacked notices, the author did not know what to do)
    const prevDone = !!chain?.prev?.video_path;
    const state = !prevDone ? `La scène ${s.order} n'est pas encore animée : son image de fin sera prise à l'animation.`
      : redrawn ? `Départ actuel : l'image dessinée de la scène ${s.order}, pas sa fin (le visage avait semblé changer).`
      : chain?.fresh ? `Départ : la fin de la vidéo de la scène ${s.order}.`
      : `Départ : la fin de la vidéo de la scène ${s.order}, prise à l'animation (sa vidéo a changé).`;
    return (
      <div className="stack">
        <div className="panel row" style={{ alignItems: "center", gap: 12 }}>
          {s.image_path && <img src={thumb(`/media/${s.image_path}`, 320)} alt="" style={{ width: 90 }} />}
          <span style={{ flex: 1 }}>{state}</span>
          {prevDone && (redrawn || !chain?.fresh) && (
            <button className="primary" disabled={lastFrame.isPending || running} onClick={() => lastFrame.mutate()}
                    title="Prend tout de suite la dernière image de la vidéo de la scène précédente, telle quelle ; l'animation la garde">
              Partir de la fin de la scène {s.order}</button>)}
          {prevDone && s.characters.length > 0 && (
            <button disabled={faces.isPending || running} onClick={() => faces.mutate()}
                    title={`Reprend la fin de la vidéo de la scène ${s.order} et redessine le visage de ${names} d'après ses images de référence (tout le reste de l'image est gardé). L'ancienne image reste dans les versions.`}>
              {running ? "Visage en cours…" : `Redessiner le visage de ${names}`}</button>)}
        </div>
        {lastFrame.error && <span className="error">{lastFrame.error.message}</span>}
        {faces.error && <span className="error">{faces.error.message}</span>}
        {s.image_error && <span className="error">{s.image_error}</span>}
        {current?.note.includes(" · ") && <p className="muted">Image actuelle (v{current.n}) : {current.note.split(" · ").slice(1).join(" · ")}</p>}
        {/* the versions of the start (the last frame as it is, its face redrawn, retouched): the one picked is animated */}
        {images.length > 1 && <Versions scene={s} kind="image" current={s.image_path} onPick={(n) => pick.mutate(n)} />}
        {pick.error && <p className="error">{pick.error.message}</p>}
        <p className="muted">Pour une coupe avec sa propre image dessinée, décoche « Enchaînée » en haut.</p>
        {s.image_path && <Retouch project={project} scene={s} />}
        <EndImage project={project} scene={s} gen={gen} active={active} />
      </div>
    );
  }

  // an image set aside (its prompt changed): taken back in one click, at the top
  const aside = !s.image_path ? [...images].reverse()[0] : undefined;
  return (
    <div className="stack">
      {aside && (
        <div className="panel row" style={{ alignItems: "center", gap: 12 }}>
          <img src={thumb(`/media/${aside.path}`, 320)} alt="" style={{ width: 90, opacity: 0.6 }} />
          <span className="muted" style={{ flex: 1 }}>L'image v{aside.n} a été mise de côté (son prompt a changé). Tu peux la
            reprendre telle quelle, ou en générer une nouvelle.</span>
          <button className="primary" disabled={pick.isPending || running} onClick={() => pick.mutate(aside.n)}>
            Reprendre cette image</button>
        </div>)}
      {views.length > 0 && (
        <label className="field" style={{ maxWidth: 420 }}>Axe de caméra ({s.location})
          <select value={views.some((v) => v.id === s.view) ? s.view : views[0].id} disabled={running}
                  onChange={(e) => save.mutate({ view: e.target.value })}>
            {views.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
        </label>
      )}
      <label className="field">Prompt de l'image (anglais)
        <textarea className="short" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
      </label>
      <div className="row">
        {dirty && <button onClick={() => setPrompt(s.image_prompt)}>Annuler</button>}
        <button disabled={!dirty || save.isPending} onClick={() => save.mutate({ image_prompt: prompt })}>Enregistrer le prompt</button>
        <button className={s.image_path ? "" : "primary"} disabled={running || gen.busy || dirty || !gen.model}
                onClick={() => gen.generate("start")} title={dirty ? "Enregistre d'abord le prompt" : ""}>
          {running ? "Génération…" : s.image_path ? "Régénérer" : "Générer"}</button>
        {gen.draft && (
          <button disabled={running || gen.busy || dirty} onClick={gen.draft}
                  title="Image d'essai en quelques secondes (modèle rapide, moins fidèle) pour tester le prompt ; elle reste dans les versions.">
            Essai rapide</button>
        )}
        <span className="spacer" />
        <label className="check"><input type="checkbox" checked={s.image_validated} disabled={!s.image_path || running}
          onChange={(e) => save.mutate({ image_validated: e.target.checked })} />Image validée</label>
      </div>
      {s.image_status === "failed" && <p className="error">Échec : {s.image_error}</p>}
      {(save.error || pick.error) && <p className="error">{(save.error ?? pick.error)?.message}</p>}

      <div className="panel stack">
        <strong>Ce qui sera envoyé</strong>
        {preview.data ? <SentPreview p={preview.data} /> : preview.error
          ? <p className="error">{preview.error.message}</p> : <span className="muted">Calcul…</span>}
      </div>

      {(images.length > 1 || (images.length > 0 && !s.image_path)) &&
        <Versions scene={s} kind="image" current={s.image_path} onPick={(n) => pick.mutate(n)} />}
      {s.image_path && <Retouch project={project} scene={s} />}
      <MoreImageActions project={project} scene={s} />
      <EndImage project={project} scene={s} gen={gen} active={active} />
    </div>
  );
}

// Images sent against the model's limit, characters without a reference, cast members the prompt
// names although they are not ticked, then the images and the full prompt.
export function SentPreview({ p }: { p: SceneImagePreview }) {
  const plural = (n: number, w: string) => `${n} ${w}${n > 1 ? "s" : ""}`;
  return (
    <div className="stack" style={{ gap: 8 }}>
      <span className="muted">
        {p.model} : {plural(p.references.length, "image")} sur {p.max_refs} au maximum
        · {plural(p.characters.length, "personnage")}{p.place_sent ? " · lieu envoyé" : " · lieu non envoyé"}</span>
      {p.characters_without_reference.length > 0 && (
        <span className="badge badge-warn">Sans image de référence (dessinés d'après leur seule description) :
          {" "}{p.characters_without_reference.join(", ")} — ajoute-leur des images finales dans la page Personnages</span>
      )}
      {p.named_not_ticked.length > 0 && (
        <span className="badge badge-warn">Le prompt nomme {p.named_not_ticked.join(", ")}, absent{p.named_not_ticked.length > 1 ? "s" : ""}
          {" "}de la scène : retire-le du prompt, ou ajoute-le dans l'onglet Plan (le prompt sera réécrit).</span>
      )}
      <div className="strip">
        {p.references.map((r, i) => (
          <figure key={i} className="strip-item" style={{ margin: 0 }}>
            <img src={r.url} alt="" style={{ height: 90 }} />
            <figcaption className="muted">{i + 1}. {r.role === "style" ? "style" : `${r.label} (${ROLE_LABEL[r.role]})`}</figcaption>
          </figure>
        ))}
      </div>
      <details>
        <summary className="muted">Prompt complet</summary>
        <code style={{ whiteSpace: "pre-wrap" }}>{p.prompt}</code>
      </details>
    </div>
  );
}

export function Versions({ scene: s, kind, current, onPick }: {
  scene: Scene; kind: "image" | "end_image"; current: string | null; onPick: (n: number) => void;
}) {
  const list = s.versions.filter((v) => v.kind === kind && v.path);
  return (
    <div className="row">
      <span className="muted">Versions :</span>
      {list.map((v) => (
        <img key={v.n} src={thumb(`/media/${v.path}`, 160)} alt={`v${v.n}`} title={`v${v.n} · ${v.provider ?? ""} ${v.note}`}
             className={`version-thumb ${v.path === current ? "current" : ""}`}
             onClick={() => v.path !== current && onPick(v.n)} />
      ))}
    </div>
  );
}

// Import an image, reuse another scene's image, add this one to the style board.
// The start image changed where the author says, the rest kept (Le Boulet, 17 Dec 2026: « mets Marine à la place de ce
// monsieur », « l'ÉNORME boulet comme dans la scène 1 »). The old image stays in the versions.
function Retouch({ project, scene: s }: { project: Project; scene: Scene }) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const name = (slug: string) => chars.data?.find((c) => c.slug === slug)?.name ?? slug;
  const [text, setText] = useState("");
  const [who, setWho] = useState<string[]>(s.characters);
  const [ref, setRef] = useState("");
  const go = useMutation({
    mutationFn: () => api.retouchImage(project.id, s.id, { instruction: text, characters: who, scene_ref: ref ? Number(ref) : null }),
    onSuccess: (p) => { qc.setQueryData(["project", project.id], p); setText(""); },
  });
  const running = s.image_status === "running";
  const others = project.scenes.filter((o) => o.id !== s.id && o.image_path);
  return (
    <details className="panel">
      <summary><strong>Retoucher l'image</strong> <span className="muted">changer un personnage, un objet, un geste ; le reste est gardé</span></summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <textarea className="short" value={text} onChange={(e) => setText(e.target.value)} disabled={running}
                  placeholder="Ex. : mets Marine à la place de l'homme, courbée et fatiguée comme lui ; garde tout le reste" />
        <div className="row" style={{ flexWrap: "wrap", gap: 12 }}>
          <span className="muted">Personnages à reproduire :</span>
          {project.cast.map((m) => (
            <label key={m.slug} className="check">
              <input type="checkbox" checked={who.includes(m.slug)} disabled={running}
                     onChange={(e) => setWho(e.target.checked ? [...who, m.slug] : who.filter((x) => x !== m.slug))} />
              {name(m.slug)}</label>))}
        </div>
        {others.length > 0 && (
          <label className="field" style={{ maxWidth: 420 }}>Avec l'image d'une autre scène comme modèle (facultatif)
            <select value={ref} disabled={running} onChange={(e) => setRef(e.target.value)}>
              <option value="">Aucune</option>
              {others.map((o) => <option key={o.id} value={o.order + 1}>{sceneTitle(o)} — {o.summary.slice(0, 50)}</option>)}
            </select>
          </label>)}
        <div className="row">
          <button className="primary" disabled={!text.trim() || running || go.isPending} onClick={() => go.mutate()}>
            {running ? "Retouche en cours…" : "Retoucher"}</button>
          <span className="muted">L'image actuelle reste dans les versions.</span>
        </div>
        {go.error && <p className="error">{go.error.message}</p>}
      </div>
    </details>
  );
}

function MoreImageActions({ project, scene: s }: { project: Project; scene: Scene }) {
  const qc = useQueryClient();
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const copy = useMutation({ mutationFn: (src: string) => api.copySceneImage(project.id, s.id, src), onSuccess: set });
  const upload = useMutation({ mutationFn: (file: File) => api.uploadSceneImage(project.id, s.id, file), onSuccess: set });
  const toBoard = useMutation({
    mutationFn: () => api.sceneImageToBoard(project.id, s.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["styles"] }),
  });
  const running = s.image_status === "running";
  const sources = project.scenes.filter((o) => o.id !== s.id && o.image_path);
  const err = copy.error ?? upload.error ?? toBoard.error;
  return (
    <details className="panel">
      <summary className="muted">Importer une image, reprendre celle d'une autre scène, planche du style</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <ImageDropZone disabled={upload.isPending || running} onFiles={(files) => upload.mutate(files[0])} />
        <span className="muted">{upload.isPending ? "Envoi…" : "Format vertical 9:16 conseillé. L'image actuelle reste dans les versions."}</span>
        {sources.length > 0 && (
          <label className="field">Reprendre l'image d'une autre scène (gratuit)
            <select value="" disabled={running || copy.isPending} onChange={(e) => {
              const src = sources.find((o) => o.id === e.target.value);
              if (src && (!s.image_path || confirm(`Remplacer l'image actuelle par celle de « ${sceneTitle(src)} » ? `
                + "L'image actuelle reste dans les versions."))) copy.mutate(src.id);
            }}>
              <option value="">Choisir une scène…</option>
              {sources.map((o) => <option key={o.id} value={o.id}>{sceneTitle(o)} — {o.summary.slice(0, 60)}</option>)}
            </select>
          </label>
        )}
        {s.image_path && (
          <div className="row">
            <button disabled={toBoard.isPending || toBoard.isSuccess} onClick={() => toBoard.mutate()}>
              {toBoard.isSuccess ? "Ajoutée à la planche du style" : "Ajouter cette image à la planche du style"}</button>
            <span className="muted">elle servira d'exemple de style pour les prochaines images</span>
          </div>
        )}
        {err && <p className="error">{err.message}</p>}
      </div>
    </details>
  );
}

// Optional last frame of the video: LTX-2.5 ends on it (a guide on its last frame); Wan 2.2 does not use it.
function EndImage({ project, scene: s, gen, active }: { project: Project; scene: Scene; gen: ImageGen; active: boolean }) {
  const qc = useQueryClient();
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const [open, setOpen] = useState(false);
  const [prompt, setPrompt] = useState(s.end_image_prompt);
  useEffect(() => setPrompt(s.end_image_prompt), [s.end_image_prompt]);
  const save = useMutation({ mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, s.id, changes), onSuccess: set });
  const upload = useMutation({ mutationFn: (file: File) => api.uploadSceneImage(project.id, s.id, file, "end"), onSuccess: set });
  const pick = useMutation({ mutationFn: (n: number) => api.setCurrentImage(project.id, s.id, n, "end"), onSuccess: set });
  const remove = useMutation({ mutationFn: () => api.removeEndImage(project.id, s.id), onSuccess: set });
  const preview = useQuery({
    queryKey: ["image-preview-end", s.id, gen.model, s.end_image_prompt, s.end_location, s.image_path, s.characters.join()],
    queryFn: () => api.imagePreview(project.id, s.id, gen.model, "end"),
    enabled: active && open && !!gen.model && !!s.end_image_prompt.trim(),
  });
  const running = s.end_image_status === "running";
  const dirty = prompt !== s.end_image_prompt;
  const versions = s.versions.filter((v) => v.kind === "end_image" && v.path);
  const err = save.error ?? upload.error ?? pick.error ?? remove.error;

  return (
    <details className="panel" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="muted">Image de fin (optionnelle){s.end_image_path ? " · définie" : ""}
        {s.end_image_prompt.trim() && !s.end_image_path ? " · prompt écrit" : ""}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="muted" style={{ margin: 0 }}>LTX-2.5 termine la vidéo sur cette image. Utile quand un visage n'apparaît
          qu'en fin de plan (un personnage qui se redresse, se retourne, entre) : il est dessiné d'après les photos au lieu
          d'être inventé par le modèle vidéo. Wan 2.2 ne s'en sert pas.</p>
        <div className="row" style={{ alignItems: "flex-start" }}>
          {s.end_image_path
            ? <a href={`/media/${s.end_image_path}`} target="_blank" rel="noreferrer">
                <img src={thumb(`/media/${s.end_image_path}`)} alt="" style={{ width: 110, borderRadius: 6 }} /></a>
            : <div className="scene-image placeholder" style={{ width: 110, height: 196 }}>{running ? "Génération…" : "Pas d'image de fin"}</div>}
          <div className="stack" style={{ flex: 1 }}>
            <label className="field">Cadrage d'arrivée (anglais) : nomme les personnages visibles
              <textarea className="short" value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label>
            <label className="field" style={{ maxWidth: 360 }}>Lieu de l'image de fin
              <select value={s.end_location} disabled={running} onChange={(e) => save.mutate({ end_location: e.target.value })}>
                <option value="">même lieu que la scène ({s.location || "aucun"})</option>
                {project.bible.locations.filter((l) => l.name !== s.location)
                  .map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
              </select>
            </label>
            <div className="row">
              {dirty && <button onClick={() => setPrompt(s.end_image_prompt)}>Annuler</button>}
              <button disabled={!dirty || save.isPending} onClick={() => save.mutate({ end_image_prompt: prompt })}>Enregistrer</button>
              <button disabled={running || gen.busy || dirty || !gen.model || !s.end_image_prompt.trim()} onClick={() => gen.generate("end")}>
                {s.end_image_path ? "Régénérer" : "Générer"} l'image de fin</button>
              {s.end_image_path && <button className="danger" disabled={running || remove.isPending} onClick={() => remove.mutate()}>Retirer</button>}
            </div>
            <ImageDropZone disabled={upload.isPending || running} onFiles={(files) => upload.mutate(files[0])} />
          </div>
        </div>
        {s.end_image_status === "failed" && <p className="error">Échec : {s.end_image_error}</p>}
        {err && <p className="error">{err.message}</p>}
        {preview.data && <SentPreview p={preview.data} />}
        {(versions.length > 1 || (versions.length > 0 && !s.end_image_path)) && <Versions scene={s} kind="end_image" current={s.end_image_path} onPick={(n) => pick.mutate(n)} />}
      </div>
    </details>
  );
}
