// Who and where, editable from any step: characters as chips (✕ to remove, menu to add) and the place.
// A change rewrites the scene's prompts (local LLM) so they follow the characters, as in the Découpage.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { Project, Scene } from "../types";

export default function SceneCast({ project, scene: s, disabled }: { project: Project; scene: Scene; disabled?: boolean }) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const name = (slug: string) => chars.data?.find((c) => c.slug === slug)?.name ?? slug;
  const save = useMutation({
    mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, s.id, { ...changes, follow_characters: true }),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  const setChars = (characters: string[]) => save.mutate({ characters });
  const absent = project.cast.filter((m) => !s.characters.includes(m.slug));
  const off = disabled || save.isPending;

  return (
    <div className="row" style={{ gap: 6 }}>
      {s.characters.map((slug) => (
        <span key={slug} className="badge chip">
          {name(slug)}
          <button className="chip-x" disabled={off} title={`Retirer ${name(slug)} de la scène (les prompts sont réécrits)`}
                  onClick={() => setChars(s.characters.filter((c) => c !== slug))}>✕</button>
        </span>
      ))}
      {absent.length > 0 && (
        <select value="" disabled={off} style={{ width: "auto" }}
                onChange={(e) => e.target.value && setChars([...s.characters, e.target.value])}>
          <option value="">+ personnage</option>
          {absent.map((m) => <option key={m.slug} value={m.slug}>{name(m.slug)}</option>)}
        </select>
      )}
      <select value={s.location} disabled={off} style={{ width: "auto" }} title="Lieu de la scène"
              onChange={(e) => save.mutate({ location: e.target.value })}>
        <option value="">lieu libre</option>
        {project.bible.locations.map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
        {s.location && !project.bible.locations.some((l) => l.name === s.location) && <option value={s.location}>{s.location}</option>}
      </select>
      {save.isPending && <span className="muted">Mise à jour des prompts…</span>}
      {save.error && <span className="error">{save.error.message}</span>}
    </div>
  );
}
