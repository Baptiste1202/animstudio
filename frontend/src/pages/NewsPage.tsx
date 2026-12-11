// News agent: yesterday's headlines -> three episode ideas -> the scenario of one idea -> a project.
// Each step is a click; nothing is created (project, characters) before "Créer le projet".
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api";
import type { NewsRun, NewsScenario } from "../types";

// Paid LLM above the threshold: the server answers 428 and the author confirms.
async function withConfirm<T>(call: (confirmed: boolean) => Promise<T>): Promise<T> {
  try {
    return await call(false);
  } catch (e) {
    if (e instanceof ApiError && e.status === 428 && confirm(e.message + "\n\nContinuer quand même ?")) return call(true);
    throw e;
  }
}

export default function NewsPage() {
  const qc = useQueryClient();
  const latest = useQuery({ queryKey: ["news"], queryFn: api.newsLatest });
  const setRun = (run: NewsRun) => qc.setQueryData(["news"], { ...latest.data!, run });
  const read = useMutation({ mutationFn: () => withConfirm(api.newsIdeas), onSuccess: setRun });
  const run = latest.data?.run;

  return (
    <div className="stack">
      <h1>Actualité</h1>
      <div className="card stack">
        <p>L'agent lit les titres publiés depuis hier ({latest.data?.feeds.join(", ")}), puis propose trois idées
          d'épisodes transposées dans la série. Tu choisis une idée, il écrit le scénario, et tu crées le projet si
          il te plaît.</p>
        <div className="row">
          <button className="primary" disabled={read.isPending} onClick={() => read.mutate()}>
            {read.isPending ? "Lecture de l'actualité… (une à deux minutes)" : "Lire l'actualité d'hier"}</button>
          {latest.data?.mock && <span className="muted">Mode simulation : titres d'exemple, aucun site consulté.</span>}
        </div>
        {read.error && <p className="error">{read.error.message}</p>}
      </div>
      {run && <Run run={run} onRun={setRun} />}
    </div>
  );
}

function Run({ run, onRun }: { run: NewsRun; onRun: (r: NewsRun) => void }) {
  const [showHeadlines, setShowHeadlines] = useState(false);
  const byId = new Map(run.headlines.map((h) => [h.id, h]));
  return (
    <>
      <p className="muted">
        Revue du {new Date(run.day).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })}
        {" "}(lue le {new Date(run.fetched_at).toLocaleString("fr-FR")}) · {run.headlines.length} titres
        {!!run.excluded && ` · ${run.excluded} titres sensibles écartés (décès, violences, justice…)`}
        {run.failed.length > 0 && ` · flux illisibles : ${run.failed.join(" ; ")}`}
        {" · "}<button className="link" onClick={() => setShowHeadlines(!showHeadlines)}>
          {showHeadlines ? "masquer les titres" : "voir les titres"}</button>
      </p>
      {showHeadlines && (
        <ul className="card">
          {run.headlines.map((h) => (
            <li key={h.id}><span className="muted">[{h.id}] {h.source}</span>{" "}
              {h.link ? <a href={h.link} target="_blank" rel="noreferrer">{h.title}</a> : h.title}</li>
          ))}
        </ul>
      )}
      {run.ideas.map((idea, i) => (
        <div key={i} className="card stack">
          <h2>{i + 1}. {idea.title}</h2>
          <p><strong>Le fait :</strong> {idea.news}</p>
          <p><strong>L'idée :</strong> {idea.angle}</p>
          <p className="muted">
            Sources : {idea.headline_ids.map((id) => {
              const h = byId.get(id);
              return h ? <a key={id} href={h.link} target="_blank" rel="noreferrer" style={{ marginRight: 8 }}>{h.source}</a> : null;
            })}
          </p>
          <p className="muted">
            Personnages : {idea.characters.join(", ") || "aucun"}
            {idea.new_characters.length > 0 && <> · à créer : {idea.new_characters.join(", ")}</>}
          </p>
          <Scenario run={run} index={i} onRun={onRun} />
        </div>
      ))}
    </>
  );
}

function Scenario({ run, index, onRun }: { run: NewsRun; index: number; onRun: (r: NewsRun) => void }) {
  const qc = useQueryClient();
  const sc: NewsScenario | undefined = run.scenarios[String(index)];
  const projectId = run.projects[String(index)];
  const [skip, setSkip] = useState<string[]>([]);
  const write = useMutation({ mutationFn: () => withConfirm((c) => api.newsScenario(run.day, index, c)), onSuccess: onRun });
  const toProject = useMutation({
    mutationFn: () => api.updateProject(projectId!, { script: sc!.script }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["project", projectId] }),
  });
  const create = useMutation({
    mutationFn: () => api.newsProject(run.day, index,
      (sc?.new_characters ?? []).map((n) => n.name).filter((n) => !skip.includes(n))),
    onSuccess: (r) => {
      onRun({ ...run, projects: { ...run.projects, [String(index)]: r.project_id } });
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["characters"] });
    },
  });
  return (
    <div className="panel stack">
      <div className="row">
        <button disabled={write.isPending} onClick={() => {
          if (!sc || confirm("Réécrire le scénario de cette idée ?")) write.mutate();
        }}>
          {write.isPending ? "Écriture du scénario…" : sc ? "Réécrire le scénario" : "Écrire le scénario"}</button>
      </div>
      {write.error && <p className="error">{write.error.message}</p>}
      {sc && (
        <>
          <p><strong>{sc.title}</strong> — {sc.logline}</p>
          <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit" }}>{sc.script}</pre>
          {sc.cast.length > 0 && (
            <div><strong>Casting existant</strong>
              <ul>{sc.cast.map((m) => <li key={m.slug}>{m.slug} : {m.role}</li>)}</ul></div>
          )}
          {sc.new_characters.length > 0 && (
            <div><strong>Personnages à créer</strong> <span className="muted">(décoche ceux que tu ne veux pas)</span>
              <ul>{sc.new_characters.map((n) => (
                <li key={n.name}>
                  <label>
                    <input type="checkbox" checked={!skip.includes(n.name)} disabled={!!projectId}
                           onChange={(e) => setSkip(e.target.checked ? skip.filter((x) => x !== n.name) : [...skip, n.name])} />
                    {" "}<strong>{n.name}</strong>{n.public_figure && " (personnalité réelle)"} : {n.role}
                  </label>
                  <p className="muted">{n.description} · Tenue : {n.outfit}</p>
                </li>
              ))}</ul></div>
          )}
          {projectId ? (
            <p>Projet créé : <Link to={`/projets/${projectId}`}>l'ouvrir</Link>
              {" · "}<button className="link" disabled={toProject.isPending} onClick={() => {
                if (confirm("Remplacer le pseudo-scénario du projet par ce scénario ? Les étapes suivantes seront à relancer."))
                  toProject.mutate();
              }}>{toProject.isSuccess ? "scénario mis dans le projet" : "mettre ce scénario dans le projet"}</button>
              {sc.new_characters.length > 0 && <> · les nouveaux personnages n'ont pas encore d'images :
                {" "}<Link to="/personnages">page Personnages</Link></>}</p>
          ) : (
            <div className="row">
              <button className="primary" disabled={create.isPending} onClick={() => create.mutate()}>
                {create.isPending ? "Création…" : "Créer le projet"}</button>
              <span className="muted">Crée le projet avec ce scénario et son casting
                {sc.new_characters.length > 0 && ", et les nouveaux personnages (sans images)"}.</span>
            </div>
          )}
          {create.error && <p className="error">{create.error.message}</p>}
        </>
      )}
    </div>
  );
}
