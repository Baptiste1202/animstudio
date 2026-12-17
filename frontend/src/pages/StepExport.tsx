// Step 7 (for now): download the edited film when there is one, and the clips in film order to edit elsewhere.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import type { Project } from "../types";
import { CaptionCard } from "./StorySteps";
import ProductionPanel from "../components/ProductionPanel";
import MontagePanel from "../components/MontagePanel";

/** Music mode: the shots joined on the song's timeline, the whole song underneath (production/music_film.py). */
function MusicFilmCard({ project }: { project: Project }) {
  const qc = useQueryClient();
  const build = useMutation({
    mutationFn: () => api.musicFilm(project.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["export", project.id] }),
  });
  const notReady = project.scenes.filter((s) => s.video_status !== "ready").map((s) => s.order + 1);
  return (
    <div className="card stack">
      <h3 style={{ margin: 0 }}>Monter le clip</h3>
      <p className="muted">Chaque plan est posé sur son moment de la chanson, et la chanson entière passe dessous. Un plan
        sans vidéo ou hors montage garde l'image du plan précédent, pour que les suivants restent calés sur leurs
        paroles. Le montage prend environ deux minutes.</p>
      {notReady.length > 0 && <span className="badge badge-warn">Pas prêtes : scène(s) {notReady.join(", ")} (leur
        vidéo actuelle est prise si elle existe)</span>}
      <div className="row">
        <button className="primary" disabled={build.isPending} onClick={() => build.mutate()}>
          {build.isPending ? "Montage en cours…" : "Monter le clip"}</button>
        {build.data && <span>Clip monté : {build.data.seconds} s{build.data.held.length > 0 &&
          ` · image tenue sur la scène ${build.data.held.join(", ")}`}</span>}
      </div>
      {build.error && <p className="error">{build.error.message}</p>}
    </div>
  );
}

export function StepExport({ project, music = false }: { project: Project; music?: boolean }) {
  const [all, setAll] = useState(false);
  const validatedKey = project.scenes.map((s) => `${s.id}:${s.video_validated}:${s.video_path}`).join();
  const summary = useQuery({
    queryKey: ["export", project.id, all, validatedKey],
    queryFn: () => api.exportSummary(project.id, all),
  });
  const files = summary.data?.files ?? [];
  const film = summary.data?.film ?? [];
  const href = `/api/projects/${project.id}/export/clips.zip${all ? "?include_unvalidated=true" : ""}`;

  return (
    <div className="stack">
      {music ? <MusicFilmCard project={project} /> : <>
        <ProductionPanel projectId={project.id} />
        <MontagePanel project={project} />
      </>}
      <div className="card stack">
        <h3 style={{ margin: 0 }}>Télécharger le film</h3>
        {film.length > 0 ? (
          <>
            <p className="muted">{music ? "Le clip monté sur la chanson" : "Le film monté (voix, sons, accéléré)"}, monté le{" "}
              {new Date(film[0].updated_at * 1000).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}.</p>
            <div className="row">
              {film.map((f) => (
                <a key={f.name} className="button-link" href={f.url} download={f.name}>
                  Télécharger le film {f.label} ({f.size_mb} Mo)</a>
              ))}
              <a href={film[0].url} target="_blank" rel="noreferrer">voir</a>
            </div>
          </>
        ) : (
          <p className="muted">Pas encore de film monté pour ce projet : il apparaît ici une fois le montage
            final fait ({music ? "bouton « Monter le clip » ci-dessus" : "étape « Film » de la fabrication ci-dessus"}).</p>
        )}
      </div>
      <div className="card stack">
        <h3 style={{ margin: 0 }}>Télécharger les clips</h3>
        <p className="muted">Un fichier zip avec les clips dans l'ordre du film (01_accroche.mp4, 02_…), sans
          recompression, plus <code>sous-titres.srt</code> (répliques placées sur la durée réelle des clips, à ajuster
          au montage) et <code>montage.txt</code> (ordre, durées, répliques, légende et hashtags TikTok).</p>
        <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          Inclure aussi les vidéos non validées</label>
        <div className="row">
          <a className={`button-link ${files.length ? "" : "disabled"}`} href={files.length ? href : undefined} download>
            Télécharger {files.length} clip(s){summary.data ? ` (${summary.data.size_mb} Mo)` : ""}</a>
          {summary.data && summary.data.missing.length > 0 && (
            <span className="badge badge-warn">Absentes : scène(s) {summary.data.missing.join(", ")}</span>
          )}
        </div>
        {summary.error && <p className="error">{summary.error.message}</p>}
      </div>
      {files.length > 0 && (
        <div className="card">
          <table><tbody>
            {files.map((f) => (
              <tr key={f.scene_id}>
                <td><code>{f.name}</code></td>
                <td>{f.validated ? <span className="badge badge-ok">validée</span> : <span className="badge badge-muted">non validée</span>}</td>
                <td><a href={f.url} target="_blank" rel="noreferrer">voir</a></td>
                <td><a href={f.url} download={f.name} title={`Télécharger ${f.name}`}>télécharger</a></td>
              </tr>
            ))}
          </tbody></table>
        </div>
      )}
      <CaptionCard project={project} />
      {!music && <p className="muted">Plus tard dans cette étape : voix et lèvres des scènes Wan, bruitages, montage automatique,
        sous-titres incrustés et mention IA.</p>}
    </div>
  );
}
