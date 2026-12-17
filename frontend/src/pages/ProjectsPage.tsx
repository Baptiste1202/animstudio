import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { episodeName } from "../types";

export default function ProjectsPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const [title, setTitle] = useState("");
  const [mode, setMode] = useState("dessin_anime");
  const modes = useQuery({ queryKey: ["modes"], queryFn: api.modes });

  const create = useMutation({
    mutationFn: () => api.createProject(title, mode),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/projets/${p.id}`);
    },
  });

  return (
    <div className="stack">
      <h1>Projets</h1>
      <form className="card row" onSubmit={(e) => { e.preventDefault(); if (title.trim()) create.mutate(); }}>
        <input placeholder="Titre du nouvel épisode" value={title} onChange={(e) => setTitle(e.target.value)}
               style={{ flex: 1, minWidth: 200 }} />
        {(modes.data ?? []).map((m) => (
          <label key={m.id} className="row" style={{ gap: 4 }} title={m.description}>
            <input type="radio" name="mode" style={{ width: "auto" }} checked={mode === m.id} onChange={() => setMode(m.id)} />
            {m.name}
          </label>))}
        <button className="primary" disabled={!title.trim() || create.isPending}>Créer</button>
      </form>
      {create.error && <p className="error">{create.error.message}</p>}
      {projects.isLoading && <p className="muted">Chargement…</p>}
      {projects.data?.length === 0 && <p className="muted">Aucun projet pour l'instant.</p>}
      <div className="grid">
        {[...(projects.data ?? [])]
          // the episodes first, the latest on top; then the other projects, as the server sorts them
          .sort((a, b) => (b.episode ?? 0) - (a.episode ?? 0))
          .map((p) => (
          <Link key={p.id} to={`/projets/${p.id}`} className="card" style={{ textDecoration: "none", color: "inherit" }}>
            <h3>{episodeName(p)}</h3>
            <p className="muted">{p.mode === "musique" ? "Musique · " : ""}Étape {p.current_step} / 7 · {p.target_duration_s} s</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
