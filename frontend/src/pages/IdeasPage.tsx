// The author's ideas: a sentence or two jotted down on the fly and kept. One click asks the scenario agent to
// flesh one out (it waits its turn on the card); the author reads the proposal, asks for another with directions,
// or validates it, which creates the project, as from the Actualité page.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { AuthorIdea } from "../types";
import ScenarioProposal from "../components/ScenarioProposal";

export default function IdeasPage() {
  const qc = useQueryClient();
  const ideas = useQuery({
    queryKey: ["ideas"], queryFn: api.ideas,
    refetchInterval: (q) => (q.state.data?.some((i) => i.state === "writing") ? 3000 : false),
  });
  const jobs = useQuery({ queryKey: ["gpu-queue"], queryFn: api.gpuJobs, refetchInterval: 3000 });
  const [text, setText] = useState("");
  const add = useMutation({
    mutationFn: () => api.addIdea(text),
    onSuccess: (r) => { qc.setQueryData(["ideas"], r); setText(""); },
  });
  const running = (jobs.data ?? []).filter((j) => j.state === "running");
  const waiting = (jobs.data ?? []).filter((j) => j.state === "waiting").length;

  return (
    <div className="stack">
      <h1>Idées</h1>
      <div className="card stack">
        <p>Note une idée d'épisode en une phrase ou deux, elle est gardée ici. Quand tu veux, « Écrire le scénario »
          demande à l'agent de l'étoffer : tu relis sa proposition, et le projet n'est créé que si tu la valides.</p>
        <textarea className="short" value={text} placeholder="Ex. : Bardella découvre que le pain a augmenté et accuse Léna…"
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && text.trim()) add.mutate(); }} />
        <div className="row">
          <button className="primary" disabled={!text.trim() || add.isPending} onClick={() => add.mutate()}>
            Garder l'idée</button>
          <span className="muted">Ctrl + Entrée</span>
        </div>
        {add.error && <p className="error">{add.error.message}</p>}
        <p className="muted">
          {running.length === 0 && waiting === 0 ? "La carte est libre : un scénario s'écrit tout de suite (une à deux minutes)."
            : <>La carte travaille ({running.map((j) => j.label).join(", ") || "en attente"}
              {waiting > 0 && `, ${waiting} en attente`}) : un scénario lancé maintenant attendra son tour.</>}
        </p>
      </div>
      {ideas.error && <p className="error">{ideas.error.message}</p>}
      {ideas.data?.length === 0 && <p className="muted">Aucune idée pour l'instant.</p>}
      {ideas.data?.map((idea) => <Idea key={idea.id} idea={idea} />)}
    </div>
  );
}

const STATE: Record<AuthorIdea["state"], string> = {
  new: "à écrire", writing: "scénario en cours d'écriture", proposed: "proposition à relire", validated: "projet créé",
  failed: "échec",
};

function Idea({ idea }: { idea: AuthorIdea }) {
  const qc = useQueryClient();
  const set = (r: AuthorIdea[]) => qc.setQueryData(["ideas"], r);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(idea.text);
  const [notes, setNotes] = useState("");
  // who is right in this episode: Léna as usual, or a character the author gives the point to
  const [stance, setStance] = useState(idea.stance ?? "");
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const stancePick = (
    <label className="row muted" style={{ gap: 6 }}
           title="Par défaut Léna est la voix du bon sens et a le dernier mot. Choisis un autre personnage pour un épisode qui défend son point de vue : Léna ne le contredit plus, sa pique vise ce que l'épisode dénonce.">
      Qui a raison ?
      <select value={stance} onChange={(e) => setStance(e.target.value)}>
        <option value="">Léna (comme d'habitude)</option>
        {(chars.data ?? []).filter((c) => c.slug !== "lena").map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
      </select></label>);
  const [skip, setSkip] = useState<string[]>([]);
  const edit = useMutation({ mutationFn: () => api.editIdea(idea.id, draft), onSuccess: (r) => { set(r); setEditing(false); } });
  const remove = useMutation({ mutationFn: () => api.deleteIdea(idea.id), onSuccess: set });
  const write = useMutation({ mutationFn: () => api.writeIdea(idea.id, notes, stance), onSuccess: (r) => { set(r); setNotes(""); } });
  const validate = useMutation({
    mutationFn: () => api.validateIdea(idea.id, (idea.scenario?.new_characters ?? []).map((n) => n.name)
      .filter((n) => !skip.includes(n))),
    onSuccess: (r) => {
      set(r.ideas);
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["characters"] });
    },
  });
  const error = [edit, remove, write, validate].find((m) => m.error)?.error;
  const open = idea.state !== "writing" && !idea.project_id;

  return (
    <div className="card stack">
      <div className="row">
        <span className={`badge${idea.state === "failed" ? " badge-warn" : ""}`}>{STATE[idea.state]}</span>
        <span className="muted">{new Date(idea.created).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</span>
        {open && !editing && <button className="link" onClick={() => { setDraft(idea.text); setEditing(true); }}>modifier</button>}
        {idea.state !== "writing" && (
          <button className="link" disabled={remove.isPending} onClick={() => {
            if (confirm("Supprimer cette idée ?" + (idea.project_id ? " (son projet reste)" : ""))) remove.mutate();
          }}>supprimer</button>
        )}
      </div>
      {editing ? (
        <>
          <textarea className="short" value={draft} onChange={(e) => setDraft(e.target.value)} />
          <div className="row">
            <button className="primary" disabled={!draft.trim() || edit.isPending} onClick={() => edit.mutate()}>Enregistrer</button>
            <button onClick={() => setEditing(false)}>Annuler</button>
          </div>
        </>
      ) : <p><strong>{idea.text}</strong></p>}

      {idea.state === "failed" && <p className="error">{idea.error}</p>}
      {idea.state === "writing" && (
        <p className="muted">L'agent écrit le scénario{idea.notes && ` (consignes : ${idea.notes})`}. S'il attend la
          carte, il est dans la file à droite.</p>
      )}
      {(idea.state === "new" || idea.state === "failed") && !editing && (
        <div className="row">
          <button className="primary" disabled={write.isPending} onClick={() => write.mutate()}>Écrire le scénario</button>
          {stancePick}
        </div>
      )}

      {idea.scenario && idea.state !== "writing" && (
        <div className="panel stack">
          <ScenarioProposal sc={idea.scenario} skip={skip} setSkip={setSkip} locked={!!idea.project_id} />
          {idea.project_id ? (
            <p>Projet créé : <Link to={`/projets/${idea.project_id}`}>l'ouvrir</Link>
              {idea.scenario.new_characters.length > 0 && <> · les nouveaux personnages n'ont pas encore d'images :
                {" "}<Link to="/personnages">page Personnages</Link></>}</p>
          ) : (
            <>
              <div className="row">
                <button className="primary" disabled={validate.isPending} onClick={() => validate.mutate()}>
                  {validate.isPending ? "Création…" : "Valider et créer le projet"}</button>
                <span className="muted">Crée le projet avec ce scénario et son casting
                  {idea.scenario.new_characters.length > 0 && ", et les nouveaux personnages (sans images)"}.</span>
              </div>
              <textarea className="short" value={notes} placeholder="Consignes pour une autre proposition (facultatif)"
                        onChange={(e) => setNotes(e.target.value)} />
              <div className="row">
                <button disabled={write.isPending} onClick={() => {
                  if (confirm("Remplacer cette proposition par une nouvelle ?")) write.mutate();
                }}>Proposer un autre scénario</button>
                {stancePick}
              </div>
            </>
          )}
        </div>
      )}
      {error && <p className="error">{error.message}</p>}
    </div>
  );
}
