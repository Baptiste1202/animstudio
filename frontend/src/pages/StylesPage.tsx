import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import type { Style } from "../types";
import { preview } from "../media";

export default function StylesPage() {
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  return (
    <div className="stack">
      <h1>Styles</h1>
      <p className="notice">
        Les modèles vidéo reprennent le style de l'image de départ : pour garder le même rendu d'un épisode à
        l'autre, chaque style a une <strong>planche de référence</strong> (2 à 4 images validées), envoyée au
        modèle d'image avec chaque scène, en plus des fiches des personnages. Le texte du style se modifie dans
        <code> styles.yaml</code>.
      </p>
      {styles.data?.map((s) => <StyleCard key={s.id} style={s} />)}
    </div>
  );
}

function StyleCard({ style: s }: { style: Style }) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const [slug, setSlug] = useState("");
  const done = () => qc.invalidateQueries({ queryKey: ["styles"] });
  const upload = useMutation({ mutationFn: (files: FileList) => api.uploadStyleImages(s.id, files), onSuccess: done });
  const copy = useMutation({ mutationFn: () => api.styleFromCharacter(s.id, slug), onSuccess: () => { setSlug(""); done(); } });
  const remove = useMutation({ mutationFn: (name: string) => api.deleteStyleImage(s.id, name), onSuccess: done });
  const tag = useMutation({
    mutationFn: ({ name, characters }: { name: string; characters: string[] }) => api.setStyleImageCharacters(s.id, name, characters),
    onSuccess: done,
  });
  const error = upload.error ?? copy.error ?? remove.error ?? tag.error;
  const charName = (slug: string) => chars.data?.find((c) => c.slug === slug)?.name ?? slug;
  const pure = s.board.filter((b) => !b.characters.length).length;

  return (
    <div className="card stack">
      <div className="row">
        <h3 style={{ margin: 0 }}>{s.name}</h3>
        <span className="badge badge-muted">{s.id}</span>
        <span className="badge badge-muted">{s.board.length} image(s) de référence</span>
        {s.board.length > 0 && <span className={`badge ${pure ? "badge-ok" : "badge-warn"}`}
          title="Seules les images sans personnage servent d'exemples de style pour les scènes">
          {pure} sans personnage (envoyées avec les scènes)</span>}
      </div>
      {s.board.length > 0 && <p className="muted">Indique sous chaque image les personnages qu'elle montre : ces
        images servent encore à styliser les personnages, mais ne sont plus envoyées avec les scènes (le modèle les
        redessinait : personnage en trop, ou deuxième version d'un personnage). Pour les scènes, préfère des décors vides.</p>}
      {s.board.length > 0 && (
        <div className="strip">
          {s.board.map((b) => (
            <div key={b.name} className="strip-item">
              <a href={b.url} target="_blank" rel="noreferrer"><img src={preview(b.url)} alt={b.name} /></a>
              <button className="strip-remove" title="Retirer de la planche"
                      onClick={() => confirm("Retirer cette image de la planche ?") && remove.mutate(b.name)}>×</button>
              <div className="muted" style={{ fontSize: 12 }}>
                {b.characters.length ? b.characters.map(charName).join(", ") : "aucun personnage"}
                {b.characters.length > 0 && <button style={{ marginLeft: 4, padding: "0 4px" }} title="Effacer"
                  onClick={() => tag.mutate({ name: b.name, characters: [] })}>✕</button>}
              </div>
              <select value="" style={{ width: "100%" }} onChange={(e) => e.target.value
                && tag.mutate({ name: b.name, characters: [...b.characters, e.target.value] })}>
                <option value="">+ personnage visible…</option>
                {chars.data?.filter((c) => !b.characters.includes(c.slug)).map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
              </select>
            </div>
          ))}
        </div>
      )}
      <div className="row">
        <label className="button">
          Ajouter des images
          <input type="file" accept="image/png,image/jpeg,image/webp" multiple hidden
                 onChange={(e) => e.target.files?.length && upload.mutate(e.target.files)} />
        </label>
        <select value={slug} onChange={(e) => setSlug(e.target.value)} style={{ width: 240 }}>
          <option value="">Copier les images d'un personnage…</option>
          {chars.data?.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
        </select>
        <button disabled={!slug || copy.isPending} onClick={() => copy.mutate()}>Copier</button>
      </div>
      <details>
        <summary className="muted">Texte du style</summary>
        <p className="muted"><strong>Image :</strong> {s.image_suffix}</p>
        <p className="muted"><strong>Vidéo :</strong> {s.video_suffix}</p>
        <p className="muted"><strong>À éviter :</strong> {s.negative}</p>
      </details>
      {error && <p className="error">{error.message}</p>}
    </div>
  );
}
