// "Fabrication": the whole episode made on the tower (images, voices, clips, check, film) by one background
// command, with the settings the author validated. The panel shows where it is and its log, and stops it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";

const NAMES: Record<string, string> = {
  images: "Images de départ", voix: "Voix (3 prises, la meilleure choisie)", clips: "Clips vidéo (720p, lèvres)",
  verifier: "Vérification (et nouvel essai des plans ratés)", film: "Film coupé sur les mots",
};
const STATES: Record<string, string> = { running: "en cours", done: "terminée", failed: "en échec", stopped: "arrêtée" };

export default function ProductionPanel({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const st = useQuery({
    queryKey: ["production", projectId], queryFn: () => api.production(projectId),
    refetchInterval: (q) => (q.state.data?.status?.state === "running" ? 5000 : false),
  });
  const [steps, setSteps] = useState<string[] | null>(null);
  const [scenes, setScenes] = useState("");
  const set = (d: Awaited<ReturnType<typeof api.production>>) => qc.setQueryData(["production", projectId], d);
  const start = useMutation({
    mutationFn: () => api.startProduction(projectId, steps ?? st.data!.steps,
      scenes.split(/[ ,;]+/).map(Number).filter((n) => n > 0)),
    onSuccess: set,
  });
  const stop = useMutation({ mutationFn: () => api.stopProduction(projectId), onSuccess: set });
  if (!st.data) return null;
  const s = st.data.status;
  const chosen = steps ?? st.data.steps;
  const running = s?.state === "running";

  return (
    <div className="card stack">
      <h3 style={{ margin: 0 }}>Fabrication de l'épisode</h3>
      <p className="muted">Tout se fait sur la tour, gratuitement, avec les réglages validés. Compter plusieurs heures
        pour un épisode entier : la page peut être fermée, la fabrication continue.</p>
      {s && (
        <p>Fabrication {STATES[s.state] ?? s.state}
          {running && s.step && <> : <strong>{NAMES[s.step] ?? s.step}</strong></>}
          {" "}<span className="muted">(lancée le {new Date(s.started_at).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}
            {s.done.length > 0 && ` · faites : ${s.done.join(", ")}`})</span>
          {s.error && <span className="error"> · {s.error}</span>}</p>
      )}
      {!running && (
        <>
          <div className="row" style={{ flexWrap: "wrap" }}>
            {st.data.steps.map((k) => (
              <label key={k} className="check">
                <input type="checkbox" checked={chosen.includes(k)}
                       onChange={(e) => setSteps(e.target.checked ? st.data!.steps.filter((x) => chosen.includes(x) || x === k)
                         : chosen.filter((x) => x !== k))} />
                {NAMES[k] ?? k}</label>
            ))}
          </div>
          <div className="row">
            <input placeholder="Scènes (toutes si vide), ex. 3, 5" value={scenes} onChange={(e) => setScenes(e.target.value)}
                   style={{ width: 260 }} />
            <button className="primary" disabled={!chosen.length || start.isPending} onClick={() => start.mutate()}>
              Lancer la fabrication</button>
          </div>
        </>
      )}
      {running && <div className="row"><button disabled={stop.isPending} onClick={() => {
        if (confirm("Arrêter la fabrication ? Ce qui est déjà fait est gardé.")) stop.mutate();
      }}>Arrêter</button></div>}
      {(start.error || stop.error) && <p className="error">{(start.error ?? stop.error)!.message}</p>}
      {st.data.log.length > 0 && (
        <details open={running}>
          <summary className="muted">Journal{st.data.work && ` (${st.data.work})`}</summary>
          <pre style={{ maxHeight: 320, overflow: "auto", fontSize: 12, whiteSpace: "pre-wrap" }}>{st.data.log.join("\n")}</pre>
        </details>
      )}
    </div>
  );
}
