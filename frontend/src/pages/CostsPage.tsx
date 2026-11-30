import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, usd } from "../api";

const NO_PROJECT = "(hors projet)";

const STEP_NAMES: Record<string, string> = {
  llm: "Claude", image: "Images", video: "Vidéo", tts: "Voix", lipsync: "Lèvres", sfx: "Bruitages",
  voice_conversion: "Conversion de voix", music: "Musique",
};

export default function CostsPage() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const [projectId, setProjectId] = useState("");
  const costs = useQuery({ queryKey: ["costs", projectId], queryFn: () => api.costs(projectId || undefined),
                          refetchOnMount: "always", refetchOnWindowFocus: true });
  const s = costs.data?.summary;
  const titles = new Map((projects.data ?? []).map((p) => [p.id, p.title]));
  const projectName = (id: string | null) => (id && id !== NO_PROJECT ? titles.get(id) ?? id : "Bibliothèque (personnages)");

  return (
    <div className="stack">
      <div className="row">
        <h1 style={{ margin: 0 }}>Coûts</h1>
        <span className="spacer" />
        <select value={projectId} onChange={(e) => setProjectId(e.target.value)} style={{ width: 260 }}>
          <option value="">Tous les projets</option>
          {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
        </select>
        <button onClick={() => costs.refetch()}>Rafraîchir</button>
        <a href={`/api/costs/export.csv${projectId ? `?project_id=${projectId}` : ""}`}>Exporter en CSV</a>
      </div>
      {s && (
        <>
          <div className="grid">
            <Breakdown title={`Total : ${usd(s.total_usd)}`} data={projectId ? {} : s.by_project}
                       label={projectName} />
            <Breakdown title="Par étape" data={s.by_step} label={(k) => STEP_NAMES[k] ?? k} />
            <Breakdown title="Par modèle vidéo (Wan / Seedance)" data={s.by_video_model} />
            <Breakdown title="Par fournisseur" data={s.by_provider} />
          </div>
          <p className="muted">Le graphique dans le temps arrive en P4.</p>
          <div className="card" style={{ overflowX: "auto" }}>
            <table>
              <thead>
                <tr><th>Date</th><th>Projet</th><th>Étape</th><th>Détail</th><th>Fournisseur</th>
                  <th className="num">Unités</th><th className="num">Coût</th></tr>
              </thead>
              <tbody>
                {costs.data!.entries.length === 0 && <tr><td colSpan={7} className="muted">Aucune dépense enregistrée.</td></tr>}
                {[...costs.data!.entries].reverse().map((e) => (
                  <tr key={e.id}>
                    <td>{new Date(e.at).toLocaleString("fr-FR")}</td>
                    <td>{projectName(e.project_id)}</td>
                    <td>{STEP_NAMES[e.step.split(":")[0]] ?? e.step}</td><td>{e.note}</td><td>{e.provider}</td>
                    <td className="num">{e.units} {e.unit_label}</td>
                    <td className="num">{usd(e.usd)}{e.estimated ? " (est.)" : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

function Breakdown({ title, data, label = (k) => k }: {
  title: string;
  data: Record<string, number>;
  label?: (k: string) => string;
}) {
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1]);
  return (
    <div className="card">
      <h3>{title}</h3>
      {rows.length === 0 && <p className="muted">—</p>}
      <table><tbody>
        {rows.map(([k, v]) => <tr key={k}><td>{label(k)}</td><td className="num">{usd(v)}</td></tr>)}
      </tbody></table>
    </div>
  );
}
