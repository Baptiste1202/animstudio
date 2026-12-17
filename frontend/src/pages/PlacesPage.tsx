import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import ImageDropZone from "../components/ImageDropZone";
import type { Place, PlaceView } from "../types";
import { preview } from "../media";

const EMPTY = { name: "", description: "", notes: "" };

export default function PlacesPage() {
  const qc = useQueryClient();
  const places = useQuery({ queryKey: ["places"], queryFn: api.places });
  const [form, setForm] = useState(EMPTY);
  const [files, setFiles] = useState<File[]>([]);
  const refresh = () => qc.invalidateQueries({ queryKey: ["places"] });

  const create = useMutation({
    mutationFn: async () => {
      const p = await api.createPlace(form);
      return files.length ? api.uploadPlaceImages(p.slug, files) : p;
    },
    onSuccess: () => { setForm(EMPTY); setFiles([]); refresh(); },
  });

  return (
    <div className="stack">
      <h1>Lieux</h1>
      <p className="muted">Les décors réutilisables d'une série (boulangerie, galerie des Glaces, rue…). Leurs images
        servent d'appui, pas de fond figé : le modèle d'image peut recadrer, agrandir la pièce, ajouter un siège ou
        un comptoir selon la scène. Une image marquée « plateau » d'un style (la pièce vide, verticale, vue d'un axe
        de caméra) devient au contraire le décor fixe : les scènes de ce style sont dessinées dedans, la pièce ne
        change plus d'un plan à l'autre. Un lieu par axe de caméra (face au four, vers la porte…).</p>
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); if (form.name.trim()) create.mutate(); }}>
        <h3>Nouveau lieu</h3>
        <div className="form-grid">
          <label className="field">Nom
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
        </div>
        <label className="field">Description visuelle, en anglais (facultatif : reprise dans les prompts d'image)
          <textarea className="short" value={form.description} placeholder="small 18th-century Paris bakery, stone walls, wooden counter, bread ovens…"
                    onChange={(e) => setForm({ ...form, description: e.target.value })} /></label>
        <label className="field">Notes (facultatif : ce qui peut changer, époque, ambiance)
          <textarea className="short" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></label>
        <ImageDropZone onFiles={(f) => setFiles([...files, ...f])} />
        {files.length > 0 && (
          <div className="row">
            {files.map((f, i) => (
              <span key={i} className="badge badge-muted">{f.name}{" "}
                <button type="button" className="strip-remove" style={{ position: "static" }}
                        onClick={() => setFiles(files.filter((_, j) => j !== i))}>×</button></span>
            ))}
          </div>
        )}
        <div className="row">
          <span className="spacer" />
          <button className="primary" disabled={!form.name.trim() || create.isPending}>
            {create.isPending ? "Création…" : "Créer le lieu"}</button>
        </div>
        {create.error && <p className="error">{create.error.message}</p>}
      </form>
      {places.data?.length === 0 && <p className="muted">Aucun lieu pour l'instant.</p>}
      {places.data?.map((p) => <PlaceCard key={p.slug} place={p} onChanged={refresh} />)}
    </div>
  );
}

function PlaceCard({ place: p, onChanged }: { place: Place; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState({ name: p.name, description: p.description, notes: p.notes });
  const upload = useMutation({ mutationFn: (files: File[]) => api.uploadPlaceImages(p.slug, files),
                               onSuccess: () => { setAdding(false); onChanged(); } });
  const removeImg = useMutation({ mutationFn: (name: string) => api.deletePlaceImage(p.slug, name), onSuccess: onChanged });

  const save = useMutation({ mutationFn: () => api.updatePlace(p.slug, f), onSuccess: () => { setEditing(false); onChanged(); } });
  const del = useMutation({ mutationFn: () => api.deletePlace(p.slug), onSuccess: onChanged });
  // an image of the empty place drawn from its description (a set nobody photographed)
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const [drawStyle, setDrawStyle] = useState("realiste_film");
  const draw = useMutation({ mutationFn: () => api.drawPlace(p.slug, drawStyle), onSuccess: onChanged });
  const error = upload.error ?? removeImg.error ?? save.error ?? del.error ?? draw.error;

  return (
    <div className="card stack">
      <div className="row">
        <h3 style={{ margin: 0 }}>{p.name}</h3>
        <span className="muted">{p.images.length} image(s)</span>
        <span className="spacer" />
        <button onClick={() => setAdding(!adding)}>{adding ? "Fermer" : "Ajouter des images"}</button>
        <button onClick={() => { setF({ name: p.name, description: p.description, notes: p.notes }); setEditing(!editing); }}>
          {editing ? "Fermer" : "Modifier"}</button>
        <button className="danger" onClick={() => confirm(`Supprimer le lieu « ${p.name} » et ses images ?`) && del.mutate()}>
          Supprimer</button>
      </div>
      {adding && <ImageDropZone onFiles={(files) => upload.mutate(files)} disabled={upload.isPending} />}
      <div className="row" style={{ alignItems: "center", gap: 8 }}>
        <button disabled={!p.description.trim() || draw.isPending} onClick={() => draw.mutate()}
                title={p.description.trim() ? "Une image du lieu vide, d'après sa description (une minute environ)" : "décris d'abord le lieu (Modifier)"}>
          {draw.isPending ? "Dessin…" : "Dessiner ce lieu d'après sa description"}</button>
        <select value={drawStyle} onChange={(e) => setDrawStyle(e.target.value)}>
          {(styles.data ?? []).map((st) => <option key={st.id} value={st.id}>{st.name}</option>)}
        </select>
      </div>
      {p.images.length > 0 ? (
        <div className="strip">
          {p.images.map((name, i) => (
            <div key={name} className="strip-item">
              <a href={p.image_urls[i]} target="_blank" rel="noreferrer"><img src={preview(p.image_urls[i])} alt={name} /></a>
              <button className="strip-remove" title="Retirer cette image"
                      onClick={() => confirm("Retirer cette image du lieu ?") && removeImg.mutate(name)}>×</button>
              <span className="muted strip-name">{name}</span>
            </div>
          ))}
        </div>
      ) : <p className="muted">Aucune image : ajoutes-en une pour guider le décor.</p>}
      {p.images.length > 0 && <ViewsEditor place={p} onChanged={onChanged} />}
      {editing ? (
        <div className="stack panel">
          <label className="field">Nom<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field">Description visuelle (anglais)
            <textarea className="short" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
          <label className="field">Notes
            <textarea className="short" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
          <div><button className="primary" disabled={save.isPending} onClick={() => save.mutate()}>Enregistrer</button></div>
        </div>
      ) : (
        <div className="muted">
          {p.description && <p>{p.description}</p>}
          {p.notes && <p>Notes : {p.notes}</p>}
        </div>
      )}
      {error && <p className="error">{error.message}</p>}
    </div>
  );
}

// Camera axes of the place (the plateau): for each axis, the image that is its plate in a style.
function ViewsEditor({ place: p, onChanged }: { place: Place; onChanged: () => void }) {
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const [style, setStyle] = useState("realiste_1789");
  const [views, setViews] = useState<PlaceView[]>(p.views);
  useEffect(() => setViews(p.views), [p.views]);
  const dirty = JSON.stringify(views) !== JSON.stringify(p.views);
  const save = useMutation({ mutationFn: () => api.setPlaceViews(p.slug, views), onSuccess: onChanged });
  // the axis's plate redrawn in this style from its plate in another one (same room, same framing)
  const draw = useMutation({ mutationFn: (viewId: string) => api.drawPlate(p.slug, viewId, style), onSuccess: onChanged });
  const styleName = styles.data?.find((st) => st.id === style)?.name ?? style;
  const url = (name: string) => p.image_urls[p.images.indexOf(name)];
  const setV = (i: number, ch: Partial<PlaceView>) => setViews(views.map((v, j) => (j === i ? { ...v, ...ch } : v)));
  const setPlate = (i: number, image: string) => {
    const plates = { ...views[i].plates };
    if (image) plates[style] = image; else delete plates[style];
    setV(i, { plates });
  };
  return (
    <div className="panel stack">
      <div className="row">
        <strong>Plateau : axes de caméra</strong>
        <span className="spacer" />
        <label className="field">Style
          <select value={style} onChange={(e) => setStyle(e.target.value)}>
            {styles.data?.map((st) => <option key={st.id} value={st.id}>{st.name}</option>)}
          </select></label>
      </div>
      <span className="muted">Chaque axe a son image fixe (la pièce vide, verticale, vue de là) : les scènes de ce style
        sont dessinées dedans et choisissent leur axe (champ / contrechamp). Sans axe, les images servent d'appui.</span>
      {views.map((v, i) => (
        <div key={i} className="row">
          <input value={v.name} placeholder="Nom (ex. Face au four)" onChange={(e) => setV(i, { name: e.target.value })} />
          <input value={v.description} placeholder="Ce que voit la caméra (anglais)" style={{ flex: 1 }}
                 onChange={(e) => setV(i, { description: e.target.value })} />
          {v.plates[style] && <a href={url(v.plates[style])} target="_blank" rel="noreferrer">
            <img src={preview(url(v.plates[style]))} alt="" style={{ height: 40, borderRadius: 4 }} /></a>}
          <select value={v.plates[style] ?? ""} onChange={(e) => setPlate(i, e.target.value)}>
            <option value="">pas de plateau</option>
            {p.images.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
          {v.id && !dirty && Object.keys(v.plates).some((st) => st !== style) && (
            <button disabled={draw.isPending} title="Même pièce, même cadrage, redessinée dans ce style (quelques minutes)"
                    onClick={() => (!v.plates[style] || confirm(`Redessiner le plateau « ${v.name} » en ${styleName} ? `
                      + "L'actuel reste dans les images du lieu.")) && draw.mutate(v.id)}>
              {draw.isPending && draw.variables === v.id ? "Dessin…" : `${v.plates[style] ? "Redessiner" : "Dessiner"} en ${styleName}`}</button>)}
          <button className="danger" onClick={() => setViews(views.filter((_, j) => j !== i))}>✕</button>
        </div>
      ))}
      <div className="row">
        <button onClick={() => setViews([...views, { id: "", name: "Nouvel axe", description: "", plates: {} }])}>Ajouter un axe</button>
        {dirty && <button onClick={() => setViews(p.views)}>Annuler</button>}
        <button className="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>Enregistrer les axes</button>
      </div>
      {save.error && <p className="error">{save.error.message}</p>}
      {draw.error && <p className="error">{draw.error.message}</p>}
    </div>
  );
}
