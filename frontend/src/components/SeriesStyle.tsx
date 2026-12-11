// The series' visual style: the character images the scenes and the new projects use. Changing it is a
// deliberate act (a button and a confirmation), never a side effect of looking at the characters.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";

export default function SeriesStyle() {
  const qc = useQueryClient();
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const current = useQuery({ queryKey: ["library-style"], queryFn: api.libraryStyle });
  const [choice, setChoice] = useState("");
  const change = useMutation({
    mutationFn: (id: string) => api.setLibraryStyle(id),
    onSuccess: (r) => { qc.setQueryData(["library-style"], r); qc.invalidateQueries({ queryKey: ["characters"] }); setChoice(""); },
  });
  if (!styles.data || !current.data) return null;
  const st = current.data;
  const target = styles.data.find((s) => s.id === choice);
  return (
    <div className="card stack">
      <div className="row">
        <strong>Style visuel de la série</strong>
        <select value={choice || st.style} onChange={(e) => setChoice(e.target.value === st.style ? "" : e.target.value)}>
          {styles.data.map((s) => (
            <option key={s.id} value={s.id}>{s.name} ({st.with_images[s.id] ?? 0}/{st.characters} personnages avec images)</option>
          ))}
        </select>
        {target && (
          <button className="primary" disabled={change.isPending}
                  onClick={() => confirm(`Passer la série en « ${target.name} » ?\n\nLes nouveaux épisodes et les images de `
                    + `personnages générées ensuite seront dans ce style. ${st.with_images[target.id] ?? 0} personnages sur `
                    + `${st.characters} y ont déjà des images. Les épisodes existants ne changent pas.`) && change.mutate(target.id)}>
            {change.isPending ? "Changement…" : `Passer la série en « ${target.name} »`}</button>
        )}
      </div>
      <span className="muted">Pour seulement regarder les personnages dans un autre style, utilise le choix en haut de la page
        Personnages : il ne change rien.</span>
      {change.error && <p className="error">{change.error.message}</p>}
    </div>
  );
}
