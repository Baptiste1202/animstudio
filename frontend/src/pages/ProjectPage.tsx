import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, usd } from "../api";
import ProjectGallery from "../components/ProjectGallery";
import type { ModeDefinition, Project, Style } from "../types";
import { StepExport } from "./StepExport";
import { StepScenes } from "./StepScenes";
import { AnalysisCard, StepBible, StepBreakdown, StepClarifications } from "./StorySteps";

// n = the project's step number as stored by the server (1-7). The former steps 5 (images) and 6
// (animations) are now one scene workshop: 6 opens it too.
const STEPS = [
  { n: 1, name: "Scénario et casting" },
  { n: 2, name: "Clarifications" },
  { n: 3, name: "Bible" },
  { n: 4, name: "Découpage" },
  { n: 5, name: "Scènes" },
  { n: 7, name: "Export" },
];

export default function ProjectPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const project = useQuery({
    queryKey: ["project", id], queryFn: () => api.project(id),
    // poll while scene images are being generated in the background
    refetchInterval: (q) => (q.state.data?.scenes.some((s) => s.image_status === "running" || s.end_image_status === "running" || s.video_status === "running")
      ? 3000 : false),
  });
  // step and open scene live in the URL (?etape=5&scene=...): a reload or a shared link keeps them
  const [params, setParams] = useSearchParams();
  const setStep = (n: number) => setParams({ etape: String(n) });
  const openScene = (sceneId: string) => {
    const next = new URLSearchParams({ etape: "5", scene: sceneId });
    if (params.get("onglet")) next.set("onglet", params.get("onglet")!);   // keep the open tab from scene to scene
    setParams(next);
  };
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });

  const update = useMutation({
    mutationFn: (changes: Record<string, unknown>) => api.updateProject(id, changes),
    onSuccess: (p) => qc.setQueryData(["project", id], p),
  });

  if (project.isLoading) return <p className="muted">Chargement…</p>;
  if (project.error || !project.data) return <p className="error">{project.error?.message ?? "Projet introuvable"}</p>;
  const p = project.data;
  const asked = Number(params.get("etape")) || p.current_step;
  const current = asked === 6 ? 5 : asked;

  return (
    <div className="stack">
      <div className="row">
        <h1 style={{ margin: 0 }}>{p.title}</h1>
        <span className="spacer" />
        <span className="muted">Dépensé : {usd(p.spent_usd)} sur</span>
        <input key={p.budget_usd ?? "default"} type="number" min={0} step={1} style={{ width: 80 }}
               defaultValue={p.budget_usd ?? settings.data?.budget.default_project_usd ?? 5}
               title="Budget du projet : au-delà, chaque action demande une confirmation"
               onBlur={(e) => Number(e.target.value) !== (p.budget_usd ?? settings.data?.budget.default_project_usd)
                 && update.mutate({ budget_usd: Number(e.target.value) })} />
        <span className="muted">$ de budget</span>
      </div>
      <div className="stepper">
        {STEPS.map((s, i) => (
          <button key={s.n} className={`step ${s.n === current ? "active" : ""}`} onClick={() => setStep(s.n)}>
            <span className="num">{i + 1}</span>
            {s.name}
          </button>
        ))}
      </div>
      {update.error && <p className="error">{update.error.message}</p>}
      {current === 1 && <StepScript project={p} onChange={(changes) => update.mutate(changes)} saving={update.isPending} />}
      {current === 2 && <StepClarifications project={p} goTo={setStep} />}
      {current === 3 && <StepBible project={p} goTo={setStep} />}
      {current === 4 && <StepBreakdown project={p} openScene={openScene} />}
      {current === 5 && <StepScenes project={p} sceneId={params.get("scene")} onSelect={openScene} />}
      {current === 7 && <StepExport project={p} />}
      {current === 7 && <ProjectGallery projectId={p.id} />}
      {current === 1 && <DangerZone project={p} />}
    </div>
  );
}

function StepScript({ project, onChange, saving }: {
  project: Project;
  onChange: (changes: Record<string, unknown>) => void;
  saving: boolean;
}) {
  const mode = useQuery({ queryKey: ["mode", project.mode], queryFn: () => api.mode(project.mode) });
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const [script, setScript] = useState(project.script);
  useEffect(() => setScript(project.script), [project.id]);  // eslint-disable-line react-hooks/exhaustive-deps

  const dirty = script !== project.script;
  const m = mode.data;
  const setSetting = (key: string, value: unknown) => onChange({ settings: { [key]: value } });

  return (
    <div className="stack">
      <div className="card stack">
        <div className="row">
          <h3 style={{ margin: 0 }}>Pseudo-scénario</h3>
          <span className="spacer" />
          <span className="muted">{saving ? "Enregistrement…" : dirty ? "Modifications non enregistrées" : "Enregistré"}</span>
          <button className="primary" disabled={!dirty || saving} onClick={() => onChange({ script })}>Enregistrer</button>
        </div>
        <textarea value={script} onChange={(e) => setScript(e.target.value)} onBlur={() => dirty && onChange({ script })}
                  placeholder="Raconte l'histoire à ta façon : personnages, situation, rebondissements, chute…" />
      </div>

      {m && styles.data && <SettingsCard project={project} mode={m} styles={styles.data} onChange={onChange}
                                         setSetting={setSetting} />}
      <CastCard project={project} />
      <AnalysisCard project={project} />
    </div>
  );
}

function SettingsCard({ project, mode, styles, onChange, setSetting }: {
  project: Project;
  mode: ModeDefinition;
  styles: Style[];
  onChange: (changes: Record<string, unknown>) => void;
  setSetting: (key: string, value: unknown) => void;
}) {
  const s = project.settings;
  const rhythm = mode.rhythms[s.rhythm];
  const allowed = styles.filter((st) => mode.allowed_styles.length === 0 || mode.allowed_styles.includes(st.id));
  const opt = (field: string) => Object.entries(mode.options[field] ?? {});

  return (
    <div className="card stack">
      <h3>Réglages</h3>
      <div className="form-grid">
        <label className="field">Style
          <select value={project.style} onChange={(e) => onChange({ style: e.target.value })}>
            {allowed.map((st) => <option key={st.id} value={st.id}>{st.name}</option>)}
          </select>
        </label>
        <label className="field">Rythme
          <select value={s.rhythm} onChange={(e) => setSetting("rhythm", e.target.value)}>
            {Object.entries(mode.rhythms).map(([k, r]) => <option key={k} value={k}>{r.name}</option>)}
          </select>
        </label>
        <label className="field">Ton
          <select value={s.tone} onChange={(e) => setSetting("tone", e.target.value)}>
            {opt("tone").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="field">Public
          <select value={s.audience} onChange={(e) => setSetting("audience", e.target.value)}>
            {opt("audience").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="field">Dialogues
          <select value={s.dialogue_density} onChange={(e) => setSetting("dialogue_density", e.target.value)}>
            {opt("dialogue_density").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="field">Durée cible (s)
          <input type="number" min={15} max={600} defaultValue={project.target_duration_s}
                 onBlur={(e) => Number(e.target.value) !== project.target_duration_s &&
                   onChange({ target_duration_s: Number(e.target.value) })} />
        </label>
        <label className="field">Langue
          <select value={project.language} onChange={(e) => onChange({ language: e.target.value })}>
            {opt("language").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
      </div>
      <div className="row">
        <label className="check"><input type="checkbox" checked={s.subtitles}
          onChange={(e) => setSetting("subtitles", e.target.checked)} />Sous-titres</label>
        <label className="check"><input type="checkbox" checked={s.sfx}
          onChange={(e) => setSetting("sfx", e.target.checked)} />Bruitages</label>
        <label className="check"><input type="checkbox" checked={s.ai_label}
          onChange={(e) => setSetting("ai_label", e.target.checked)} />Mention « Contenu généré par IA »</label>
      </div>
      {rhythm && (
        <p className="muted">
          {rhythm.name} : scènes de {rhythm.scene_duration_s[0]} à {rhythm.scene_duration_s[1]} s · caméra : {rhythm.camera}
          {" "}· mouvements : {rhythm.motion} · transitions : {rhythm.transitions}. L'accroche (0–{mode.hook.duration_s[1]} s)
          reste vive quel que soit le rythme.
        </p>
      )}
    </div>
  );
}

function CastCard({ project }: { project: Project }) {
  const qc = useQueryClient();
  const library = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const [slug, setSlug] = useState("");
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const add = useMutation({ mutationFn: () => api.addCast(project.id, slug), onSuccess: (p) => { set(p); setSlug(""); } });
  const remove = useMutation({ mutationFn: (s: string) => api.removeCast(project.id, s), onSuccess: set });
  const upgrade = useMutation({ mutationFn: (s: string) => api.addCast(project.id, s), onSuccess: set });
  const role = useMutation({ mutationFn: ({ s, r }: { s: string; r: string }) => api.setCastRole(project.id, s, r), onSuccess: set });

  const bySlug = new Map((library.data ?? []).map((c) => [c.slug, c]));
  const available = (library.data ?? []).filter((c) => !project.cast.some((m) => m.slug === c.slug));

  return (
    <div className="card stack">
      <h3>Casting</h3>
      {project.cast.length === 0 && <p className="muted">Aucun personnage. Ajoute-les depuis la bibliothèque (page Personnages).</p>}
      {project.cast.map((m) => {
        const c = bySlug.get(m.slug);
        return (
          <div key={m.slug} className="row">
            {c?.image_urls[0] ? <img className="thumb-sm" src={c.image_urls[0]} alt="" /> : <span className="thumb-sm" />}
            <div style={{ minWidth: 140 }}>
              <strong>{c?.name ?? m.slug}</strong>
              <div className="muted">version {m.character_version}</div>
            </div>
            <input key={m.role} style={{ flex: 1, minWidth: 200 }} defaultValue={m.role}
                   placeholder="Rôle dans ce film (ex. : le roi tyrannique, l'héroïne du peuple)"
                   onBlur={(e) => e.target.value.trim() !== m.role && role.mutate({ s: m.slug, r: e.target.value })} />
            {c && c.version > m.character_version && (
              <button disabled={upgrade.isPending} onClick={() => upgrade.mutate(m.slug)}
                      title="Le projet garde une copie du personnage ; ce bouton reprend la dernière version de la bibliothèque">
                Passer à la version {c.version}</button>
            )}
            <button className="danger" onClick={() => remove.mutate(m.slug)}>Retirer</button>
          </div>
        );
      })}
      <div className="row">
        <select value={slug} onChange={(e) => setSlug(e.target.value)} style={{ flex: 1, minWidth: 200 }}>
          <option value="">Choisir dans la bibliothèque…</option>
          {available.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
        </select>
        <button disabled={!slug || add.isPending} onClick={() => add.mutate()}>Ajouter</button>
      </div>
      <p className="muted">Les personnages choisis ici apparaîtront dans le film, même si le pseudo-scénario ne les nomme pas.</p>
      {(add.error || remove.error || role.error || upgrade.error) &&
        <p className="error">{(add.error ?? remove.error ?? role.error ?? upgrade.error)?.message}</p>}
    </div>
  );
}

function DangerZone({ project }: { project: Project }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const del = useMutation({
    mutationFn: () => api.deleteProject(project.id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["projects"] }); navigate("/"); },
  });
  return (
    <div className="row" style={{ marginTop: 24 }}>
      <span className="spacer" />
      <button className="danger" onClick={() => {
        if (confirm(`Supprimer « ${project.title} » et tous ses fichiers ? C'est définitif.`)) del.mutate();
      }}>Supprimer le projet</button>
    </div>
  );
}
