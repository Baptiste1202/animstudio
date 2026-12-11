import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import VoiceSamples from "../components/VoiceSamples";
import { api } from "../api";
import ImageDropZone from "../components/ImageDropZone";
import { preview } from "../media";
import { VOICE_LANGUAGES, type Character, type ImageRole } from "../types";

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
      <StyleSwitch onChanged={refresh} />
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); if (form.name.trim()) create.mutate(); }}>
        <h3>Nouveau personnage</h3>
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
      {chars.data?.length === 0 && <p className="muted">La bibliothèque est vide.</p>}
      <div className="stack">
        {chars.data?.map((c) => <CharacterCard key={c.slug} character={c} onChanged={refresh} />)}
      </div>
    </div>
  );
}

// The style every character is shown and used in. Switching keeps the images of the other styles aside.
function StyleSwitch({ onChanged }: { onChanged: () => void }) {
  const qc = useQueryClient();
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const current = useQuery({ queryKey: ["library-style"], queryFn: api.libraryStyle });
  const change = useMutation({
    mutationFn: (id: string) => api.setLibraryStyle(id),
    onSuccess: (r) => { qc.setQueryData(["library-style"], r); onChanged(); },
  });
  if (!styles.data || !current.data) return null;
  const st = current.data;
  return (
    <div className="card row">
      <strong>Style des personnages</strong>
      <select value={st.style} disabled={change.isPending} onChange={(e) => {
        const s = styles.data!.find((x) => x.id === e.target.value)!;
        const n = st.with_images[s.id] ?? 0;
        if (confirm(`Passer tous les personnages en « ${s.name} » ?\n${n} sur ${st.characters} ont déjà des images `
                    + "finales dans ce style ; les autres n'en auront pas tant que tu ne les génères pas.\n"
                    + "Les images des autres styles sont gardées de côté, et les projets existants gardent les leurs."))
          change.mutate(s.id);
      }}>
        {styles.data.map((s) => (
          <option key={s.id} value={s.id}>{s.name} ({st.with_images[s.id] ?? 0}/{st.characters} avec images)</option>
        ))}
      </select>
      <span className="muted">Les nouveaux projets prennent ce style.</span>
      {change.error && <p className="error">{change.error.message}</p>}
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

function CharacterCard({ character: c, onChanged }: { character: Character; onChanged: () => void }) {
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
        <h3 style={{ margin: 0 }}>{c.name}</h3>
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
      <ImageStrip title={ROLE_HELP.final.title} help="utilisées dans les scènes" names={c.reference_images}
                  urls={c.image_urls} onRemove={(n) => removeImg.mutate(n)}
                  onFirst={c.reference_images.length > 1 ? (n) => first.mutate(n) : undefined} />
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
  const from = c.source_images.length ? "ses images de référence" : "ses images finales";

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
      <VoiceSamples character={c} />
    </div>
  );
}
