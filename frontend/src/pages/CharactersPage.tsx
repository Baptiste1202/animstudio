import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import VoiceSamples from "../components/VoiceSamples";
import { api } from "../api";
import ImageDropZone from "../components/ImageDropZone";
import { preview } from "../media";
import { VOICE_LANGUAGES, type Character, type ImageRole, type Outfit } from "../types";

const EMPTY = { name: "", description: "", outfit: "", personality: "", voice_notes: "", voice_language: "fr-FR" };
type Form = typeof EMPTY;

const ROLE_HELP: Record<ImageRole, { title: string; help: string }> = {
  final: {
    title: "Images finales",
    help: "Déjà dans le style de la série (fiche, portrait, expressions…) : utilisées telles quelles pour les scènes.",
  },
  source: {
    title: "Images de référence",
    help: "Photos ou images dans un autre style : servent seulement à générer les images finales dans le style choisi.",
  },
};

export default function CharactersPage() {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const [form, setForm] = useState<Form>(EMPTY);
  const [files, setFiles] = useState<File[]>([]);
  const [role, setRole] = useState<ImageRole>("final");
  const refresh = () => qc.invalidateQueries({ queryKey: ["characters"] });
  const [view, setView] = useState("");      // "": the series style

  // Import flow: name + images (+ optional text), no AI call.
  const create = useMutation({
    mutationFn: async () => {
      const c = await api.createCharacter({
        name: form.name, description: form.description, outfit: form.outfit, personality: form.personality,
        source: files.length ? "import" : "generated",
        voice: { provider: "chatterbox", voice_id: "", language: form.voice_language, speed: 1, pitch: 0,
                 emotion: "neutral", reference_audio: null, reference_note: "", notes: form.voice_notes },
      });
      return files.length ? api.uploadImages(c.slug, files, role) : c;
    },
    onSuccess: () => { setForm(EMPTY); setFiles([]); refresh(); },
  });

  return (
    <div className="stack">
      <h1>Personnages</h1>
      <StyleView view={view} setView={setView} />
      <details className="card">
      <summary><strong>Nouveau personnage</strong></summary>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (form.name.trim()) create.mutate(); }}>
        <div className="form-grid">
          <Field form={form} setForm={setForm} k="name" label="Nom" />
          <Field form={form} setForm={setForm} k="description" label="Description visuelle (facultatif)" />
          <Field form={form} setForm={setForm} k="outfit" label="Tenue (facultatif)" />
          <Field form={form} setForm={setForm} k="personality" label="Personnalité (facultatif)" />
          <Field form={form} setForm={setForm} k="voice_notes" label="Notes sur la voix" placeholder="grave, débit lent, accent new-yorkais…" />
          <LanguageSelect value={form.voice_language} onChange={(v) => setForm({ ...form, voice_language: v })} />
        </div>
        <RoleChoice role={role} setRole={setRole} name="new-role" />
        <ImageDropZone onFiles={(f) => setFiles([...files, ...f])} />
        <PendingFiles files={files} onRemove={(i) => setFiles(files.filter((_, j) => j !== i))} />
        <div className="row">
          <span className="muted">Aucune IA n'est appelée à la création.</span>
          <span className="spacer" />
          <button className="primary" disabled={!form.name.trim() || create.isPending}>
            {create.isPending ? "Création…" : "Créer"}
          </button>
        </div>
        {create.error && <p className="error">{create.error.message}</p>}
      </form>
      </details>
      {chars.data?.length === 0 && <p className="muted">La bibliothèque est vide.</p>}
      <div className="stack">
        {chars.data?.map((c) => <CharacterCard key={c.slug} character={c} view={view} onChanged={refresh} />)}
      </div>
    </div>
  );
}

// Only what the page shows: each character's final images in another style, side by side. Nothing changes:
// the series style (what scenes and new projects use) is chosen in the "Série" page.
function StyleView({ view, setView }: { view: string; setView: (v: string) => void }) {
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const current = useQuery({ queryKey: ["library-style"], queryFn: api.libraryStyle });
  if (!styles.data || !current.data) return null;
  const st = current.data;
  const seriesStyle = styles.data.find((s) => s.id === st.style);
  return (
    <div className="card row">
      <strong>Voir les personnages en</strong>
      <select value={view || st.style} onChange={(e) => setView(e.target.value === st.style ? "" : e.target.value)}>
        {styles.data.map((s) => (
          <option key={s.id} value={s.id}>{s.name}{s.id === st.style ? " (style de la série)" : ""}
            {" "}· {st.with_images[s.id] ?? 0}/{st.characters} avec images</option>
        ))}
      </select>
      <span className="muted">Affichage seulement. Le style de la série ({seriesStyle?.name ?? st.style}) se change dans la
        page Série.</span>
    </div>
  );
}

function RoleChoice({ role, setRole, name }: { role: ImageRole; setRole: (r: ImageRole) => void; name: string }) {
  return (
    <div className="choice">
      {(["final", "source"] as ImageRole[]).map((r) => (
        <label key={r}>
          <input type="radio" name={name} checked={role === r} onChange={() => setRole(r)} />
          <span><strong>{ROLE_HELP[r].title}</strong> — {ROLE_HELP[r].help}</span>
        </label>
      ))}
    </div>
  );
}

function PendingFiles({ files, onRemove }: { files: File[]; onRemove: (i: number) => void }) {
  const urls = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => urls.forEach((u) => URL.revokeObjectURL(u)), [urls]);
  if (!files.length) return null;
  return (
    <div className="strip">
      {urls.map((u, i) => (
        <div key={u} className="strip-item">
          <img src={u} alt={files[i].name} />
          <button type="button" className="strip-remove" onClick={() => onRemove(i)}>×</button>
        </div>
      ))}
    </div>
  );
}

function LanguageSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label className="field">Langue de la voix
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {Object.entries(VOICE_LANGUAGES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
    </label>
  );
}

function Field({ form, setForm, k, label, placeholder = "" }: {
  form: Form; setForm: (f: Form) => void; k: keyof Form; label: string; placeholder?: string;
}) {
  return (
    <label className="field">{label}
      <input value={form[k]} placeholder={placeholder} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
    </label>
  );
}

function ImageStrip({ title, help, names, urls, onRemove, onFirst }: {
  title: string; help: string; names: string[]; urls: string[]; onRemove: (name: string) => void;
  onFirst?: (name: string) => void;
}) {
  if (!names.length) return null;
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div><strong>{title}</strong> <span className="muted">— {help}</span></div>
      <div className="strip">
        {names.map((name, i) => (
          <div key={name} className="strip-item">
            <a href={urls[i]} target="_blank" rel="noreferrer"><img src={preview(urls[i])} alt={name} /></a>
            <button className="strip-remove" title="Retirer cette image"
                    onClick={() => confirm("Retirer cette image du personnage ?") && onRemove(name)}>×</button>
            {onFirst && (i === 0
              ? <div className="muted" style={{ fontSize: 12 }}>principale</div>
              : <button style={{ fontSize: 12, padding: "0 4px" }} title="Image envoyée en premier : elle fixe le visage"
                        onClick={() => onFirst(name)}>Mettre en premier</button>)}
          </div>
        ))}
      </div>
    </div>
  );
}

function CharacterCard({ character: c, view, onChanged }: { character: Character; view: string; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const other = view && view !== c.style;          // looking at another style than the series'
  const names = other ? c.style_images[view] ?? [] : c.reference_images;
  const thumb = other ? (names[0] && `/media/library/characters/${c.slug}/images/${names[0]}`) : c.image_urls[0];
  if (!open) {
    return (
      <button className="card row character-fold" onClick={() => setOpen(true)} title="Déplier la fiche">
        <span aria-hidden>▸</span>
        {thumb && <img src={preview(thumb, 80)} alt="" style={{ height: 40, borderRadius: 4 }} />}
        <strong>{c.name}</strong>
        <span className="spacer" />
        {!(c.voice.samples ?? []).length && <span className="badge badge-warn">sans voix</span>}
        {!names.length && <span className="badge badge-warn">sans image{other ? " dans ce style" : ""}</span>}
      </button>
    );
  }
  return <CharacterSheet character={c} view={view} onChanged={onChanged} onFold={() => setOpen(false)} />;
}

function CharacterSheet({ character: c, view, onChanged, onFold }: {
  character: Character; view: string; onChanged: () => void; onFold: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [role, setRole] = useState<ImageRole>("final");
  const upload = useMutation({
    mutationFn: (files: File[]) => api.uploadImages(c.slug, files, role),
    onSuccess: () => { setAdding(false); onChanged(); },
  });
  const removeImg = useMutation({ mutationFn: (name: string) => api.deleteCharacterImage(c.slug, name), onSuccess: onChanged });
  const first = useMutation({ mutationFn: (name: string) => api.makeCharacterImageFirst(c.slug, name), onSuccess: onChanged });
  const dup = useMutation({ mutationFn: () => api.duplicateCharacter(c.slug), onSuccess: onChanged });
  const del = useMutation({ mutationFn: () => api.deleteCharacter(c.slug), onSuccess: onChanged });
  const error = upload.error ?? removeImg.error ?? dup.error ?? del.error ?? first.error;
  const hasImages = c.reference_images.length + c.source_images.length > 0;

  return (
    <div className="card stack">
      <div className="row">
        <button className="link" onClick={onFold} title="Replier la fiche">▾</button>
        <h3 style={{ margin: 0, cursor: "pointer" }} onClick={onFold}>{c.name}</h3>
        <span className="badge badge-muted">v{c.version}</span>
        <span className="spacer" />
        <button onClick={() => setAdding(!adding)}>{adding ? "Fermer" : "Ajouter des images"}</button>
        <button onClick={() => setEditing(!editing)}>{editing ? "Fermer" : "Modifier"}</button>
        <button onClick={() => dup.mutate()}>Dupliquer</button>
        <button className="danger" onClick={() => confirm(`Supprimer ${c.name} de la bibliothèque ?`) && del.mutate()}>
          Supprimer
        </button>
      </div>
      {adding && (
        <div className="stack panel">
          <RoleChoice role={role} setRole={setRole} name={`role-${c.slug}`} />
          <ImageDropZone onFiles={(f) => upload.mutate(f)} disabled={upload.isPending} />
          {upload.isPending && <span className="muted">Envoi…</span>}
        </div>
      )}
      {view && view !== c.style ? (
        <StyleImages character={c} style={view} onRemove={(n) => removeImg.mutate(n)} onFirst={(n) => first.mutate(n)} />
      ) : (
        <ImageStrip title={ROLE_HELP.final.title} help="utilisées dans les scènes" names={c.reference_images}
                    urls={c.image_urls} onRemove={(n) => removeImg.mutate(n)}
                    onFirst={c.reference_images.length > 1 ? (n) => first.mutate(n) : undefined} />
      )}
      <ImageStrip title={ROLE_HELP.source.title} help="servent seulement à générer les images finales"
                  names={c.source_images} urls={c.source_urls} onRemove={(n) => removeImg.mutate(n)} />
      {!hasImages && <p className="muted">Aucune image.</p>}
      {hasImages && <StylizePanel character={c} onDone={onChanged} />}
      {editing ? <EditForm character={c} onSaved={() => { setEditing(false); onChanged(); }} /> : (
        <div className="muted">
          {c.description && <p>{c.description}</p>}
          {c.outfit && <p>Tenue : {c.outfit}</p>}
          <p>Voix : {VOICE_LANGUAGES[c.voice.language] ?? c.voice.language}
            {c.voice.reference_audio ? " · voix de référence enregistrée" : ""}
            {c.voice.notes ? ` · ${c.voice.notes}` : ""}</p>
        </div>
      )}
      <div className="panel"><Wardrobe character={c} style={view || c.style} onChanged={onChanged} /></div>
      <div className="panel"><VoiceSamples character={c} /></div>
      {error && <p className="error">{error.message}</p>}
    </div>
  );
}

// The character's costumes (17 Dec 2026: a clip through six eras): a shot that names one sends the image of the
// character wearing it first among their references.
function Wardrobe({ character: c, style, onChanged }: { character: Character; style: string; onChanged: () => void }) {
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const items = c.wardrobe ?? [];
  const [draft, setDraft] = useState<Outfit[]>(items);
  useEffect(() => setDraft(c.wardrobe ?? []), [JSON.stringify(c.wardrobe)]);
  const save = useMutation({ mutationFn: (w: Outfit[]) => api.updateCharacter(c.slug, { wardrobe: w }), onSuccess: onChanged });
  const draw = useMutation({ mutationFn: (i: number) => api.drawOutfit(c.slug, i, style), onSuccess: onChanged });
  const removeImg = useMutation({ mutationFn: (name: string) => api.deleteCharacterImage(c.slug, name), onSuccess: onChanged });
  const changed = JSON.stringify(draft) !== JSON.stringify(items);
  const styleName = styles.data?.find((s) => s.id === style)?.name ?? style;
  const set = (i: number, k: "name" | "description", v: string) =>
    setDraft(draft.map((o, j) => (j === i ? { ...o, [k]: v } : o)));
  const error = save.error ?? draw.error ?? removeImg.error;
  return (
    <div className="stack">
      <div className="row" style={{ alignItems: "center" }}>
        <b>Garde-robe</b>
        <span className="muted">les tenues que les plans peuvent lui donner (une époque, un déguisement) ; un plan qui
          en nomme une montre {c.name} avec son image</span>
      </div>
      {draft.map((o, i) => {
        const names = o.images[style] ?? [];
        const urls = c.wardrobe_urls?.[i]?.[style] ?? [];
        return (
          <div key={i} className="stack" style={{ borderTop: "1px solid var(--border, #ddd)", paddingTop: 6 }}>
            <div className="row" style={{ alignItems: "center", gap: 8 }}>
              <input value={o.name} placeholder="nom (poilu, marin…)" onChange={(e) => set(i, "name", e.target.value)}
                     style={{ width: 160 }} />
              <input value={o.description} placeholder="description en anglais : vêtements, matières, couleurs, coiffure, accessoires"
                     onChange={(e) => set(i, "description", e.target.value)} style={{ flex: 1 }} />
              <button className="link danger" onClick={() => confirm(`Retirer la tenue « ${o.name} » ?`)
                && save.mutate(draft.filter((_, j) => j !== i))}>retirer</button>
            </div>
            <div className="row" style={{ alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              {urls.map((u, k) => (
                <span key={u} className="stack" style={{ alignItems: "center" }}>
                  <a href={u} target="_blank" rel="noreferrer"><img src={u} alt={o.name} style={{ height: 120 }} /></a>
                  <button className="link" onClick={() => removeImg.mutate(names[k])}>supprimer</button>
                </span>
              ))}
              <button disabled={changed || !o.description.trim() || draw.isPending}
                      title={changed ? "enregistre d'abord la garde-robe" : ""}
                      onClick={() => draw.mutate(i)}>
                {draw.isPending && draw.variables === i ? "dessin en cours…" : `Dessiner ${c.name} dans cette tenue (${styleName})`}
              </button>
              {!urls.length && <span className="muted">pas encore d'image dans ce style : le plan n'aura que la description</span>}
            </div>
          </div>
        );
      })}
      <div className="row">
        <button onClick={() => setDraft([...draft, { name: "", description: "", images: {} }])}>Ajouter une tenue</button>
        {changed && <button className="primary" onClick={() => save.mutate(draft)} disabled={save.isPending}>
          Enregistrer la garde-robe</button>}
      </div>
      <span className="muted">Après un changement, mets à jour le personnage dans le casting du projet (il garde la
        version qu'il a reçue).</span>
      {error && <p className="error">{error.message}</p>}
    </div>
  );
}

const remember = (k: string, v?: string): string => {
  try {
    if (v !== undefined) localStorage.setItem(k, v);
    return localStorage.getItem(k) ?? "";
  } catch {
    return v ?? "";
  }
};

function StylizePanel({ character: c, onDone }: { character: Character; onDone: () => void }) {
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const views = useQuery({ queryKey: ["sheet-views"], queryFn: api.sheetViews });
  const [styleId, setStyleId] = useState("");
  const [view, setView] = useState("turnaround");
  const [quality, setQuality] = useState(() => remember("animstudio.imageQuality") || "2k");
  const defaultStyle = styles.data?.find((s) => s.id === c.style) ?? styles.data?.[0];
  const style = styles.data?.find((s) => s.id === (styleId || defaultStyle?.id));
  // the local model chosen by the server for character sheets (no choice to make)
  const model = views.data?.models.find((m) => m.id === views.data?.default_model && m.available)
    ?? views.data?.models.find((m) => m.available);
  const run = useMutation({
    mutationFn: () => api.stylize(c.slug, { style_id: style!.id, view, provider_id: model!.id, quality, confirmed: true }),
    onSuccess: onDone,
  });
  if (!styles.data || !views.data || !style) return null;
  if (!model) return <p className="muted">Aucun modèle d'image disponible : ComfyUI tourne-t-il sur la tour ?</p>;
  const from = c.source_images.length ? "ses images de référence"
    : c.reference_images.length ? "ses images finales"
    : "sa description seulement (pas encore d'image : commence par le portrait, il servira ensuite de référence)";

  return (
    <div className="stack panel">
      <strong>Générer une image finale dans un style</strong>
      <div className="form-grid">
        <label className="field">Style
          <select value={style.id} onChange={(e) => setStyleId(e.target.value)}>
            {styles.data.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.board.length} réf.)</option>)}
          </select>
        </label>
        <label className="field">Vue
          <select value={view} onChange={(e) => setView(e.target.value)}>
            {views.data.views.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </select>
        </label>
        <label className="field">Définition
          <select value={quality} onChange={(e) => setQuality(remember("animstudio.imageQuality", e.target.value))}>
            {views.data.qualities.map((q) => <option key={q.id} value={q.id}>{q.label}</option>)}
          </select>
        </label>
      </div>
      <div className="row">
        <button className="primary" disabled={run.isPending} onClick={() => run.mutate()}>
          {run.isPending ? "Génération… (quelques minutes)" : "Générer"}
        </button>
      </div>
      <span className="muted">
        À partir de {from}{style.board.length ? ` et de la planche du style (${style.board.length} image(s))` : ""}.
        Le résultat s'ajoute aux images finales ; supprime-le s'il ne te plaît pas.
        {style.board.length === 0 && " Ce style n'a pas encore de planche : ajoute-en une dans la page Styles."}
      </span>
      {run.error && <p className="error">{run.error.message}</p>}
      {run.data && (
        <details>
          <summary className="muted">
            Dernière génération : {run.data.model} {run.data.quality.toUpperCase()}
            {run.data.mock ? " (simulée)" : ""} · prompt envoyé
          </summary>
          <p className="muted">{run.data.prompt}</p>
        </details>
      )}
    </div>
  );
}

function EditForm({ character: c, onSaved }: { character: Character; onSaved: () => void }) {
  const [f, setF] = useState({
    name: c.name, description: c.description, outfit: c.outfit, personality: c.personality,
    cult: (c.cult ?? []).join("\n"), voice_notes: c.voice.notes, tags: c.tags.join(", "),
    video_lora: c.video_lora ?? "",
  });
  const [language, setLanguage] = useState(c.voice.language ?? "fr-FR");
  const save = useMutation({
    mutationFn: () => api.updateCharacter(c.slug, {
      name: f.name, description: f.description, outfit: f.outfit, personality: f.personality,
      cult: f.cult.split("\n").map((t) => t.trim()).filter(Boolean),
      tags: f.tags.split(",").map((t) => t.trim()).filter(Boolean),
      voice: { ...c.voice, notes: f.voice_notes, language },
      video_lora: f.video_lora.trim(),
    }),
    onSuccess: onSaved,
  });
  const text = (k: keyof typeof f, label: string, area = false) => (
    <label className="field">{label}
      {area ? <textarea style={{ minHeight: 70 }} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
            : <input value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />}
    </label>
  );
  return (
    <div className="stack panel">
      <div className="form-grid">
        {text("name", "Nom")}
        {text("tags", "Mots-clés (séparés par des virgules)")}
        <LanguageSelect value={language} onChange={setLanguage} />
      </div>
      {text("description", "Description visuelle", true)}
      {text("outfit", "Tenue", true)}
      {text("personality", "Personnalité", true)}
      <label className="field">Éléments cultes : un par ligne (phrases célèbres, manies, image publique ;
        « Jamais : … » pour un sujet à éviter). Le scénariste de l'actualité pioche ceux qui collent à l'épisode.
        <textarea style={{ minHeight: 180 }} value={f.cult} onChange={(e) => setF({ ...f, cult: e.target.value })} />
      </label>
      {text("voice_notes", "Notes sur la voix (en anglais : reprises dans les prompts vidéo)", true)}
      {text("video_lora", "LoRA vidéo (fichier.safetensors:force, ex. lena_video_ltx25_v1.safetensors:1.0 ; utilisé sur ses plans seul ; vide : aucun)")}
      <div className="row">
        <button className="primary" disabled={save.isPending} onClick={() => save.mutate()}>Enregistrer (nouvelle version)</button>
        {save.error && <span className="error">{save.error.message}</span>}
      </div>
    </div>
  );
}

// The character's final images in a style other than the series one: shown only (they are used again if the
// series switches to that style).
function StyleImages({ character: c, style, onRemove, onFirst }: {
  character: Character; style: string; onRemove: (name: string) => void; onFirst: (name: string) => void;
}) {
  const qc = useQueryClient();
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const name = styles.data?.find((s) => s.id === style)?.name ?? style;
  const names = c.style_images[style] ?? [];
  const urls = names.map((n) => `/media/library/characters/${c.slug}/images/${n}`);
  // an image already drawn in this style, kept for the projects of this style (the series style is not changed)
  const add = useMutation({ mutationFn: (files: FileList) => api.uploadImages(c.slug, files, "final", style),
                            onSuccess: () => qc.invalidateQueries({ queryKey: ["characters"] }) });
  return (
    <div className="stack" style={{ gap: 6 }}>
      {names.length ? (
        <ImageStrip title={`${ROLE_HELP.final.title} en « ${name} »`} help="utilisées dans les épisodes de ce style"
                    names={names} urls={urls} onRemove={onRemove} onFirst={names.length > 1 ? onFirst : undefined} />
      ) : <p className="muted">Pas encore d'image finale en « {name} ».</p>}
      <label className="muted" style={{ fontSize: 13 }}>Ajouter une image déjà en « {name} » :{" "}
        <input type="file" accept="image/*" multiple disabled={add.isPending}
               onChange={(e) => e.target.files?.length && add.mutate(e.target.files)} /></label>
      {add.error && <p className="error">{add.error.message}</p>}
    </div>
  );
}

