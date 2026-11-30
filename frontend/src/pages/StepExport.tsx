// Step 7 (for now): download the validated clips in film order, to edit them elsewhere.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import type { Project } from "../types";
import { CaptionCard } from "./StorySteps";

export function StepExport({ project }: { project: Project }) {
  const [all, setAll] = useState(false);
  const validatedKey = project.scenes.map((s) => `${s.id}:${s.video_validated}:${s.video_path}`).join();
  const summary = useQuery({
    queryKey: ["export", project.id, all, validatedKey],
    queryFn: () => api.exportSummary(project.id, all),
  });
  const files = summary.data?.files ?? [];
  const href = `/api/projects/${project.id}/export/clips.zip${all ? "?include_unvalidated=true" : ""}`;

  return (
    <div className="stack">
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
      <p className="muted">Plus tard dans cette étape : voix et lèvres des scènes Wan, bruitages, montage automatique,
        sous-titres incrustés et mention IA.</p>
    </div>
  );
}
