import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import MusicPanel from "../components/MusicPanel";
import ProjectGallery from "../components/ProjectGallery";
import { episodeName } from "../types";
import type { ModeDefinition, Project, Style } from "../types";
import { StepExport } from "./StepExport";
import { StepScenes } from "./StepScenes";
import { AnalysisCard, StepBible, StepBreakdown, StepClarifications } from "./StorySteps";
import { preview } from "../media";

// n = the project's step number as stored by the server (1-7). The former steps 5 (images) and 6
// (animations) are now one scene workshop: 6 opens it too.
const STEPS = [
  { n: 1, name: "Scénario et casting" },
  { n: 2, name: "Clarifications" },
  { n: 3, name: "Bible" },
  { n: 4, name: "Découpage" },
  { n: 5, name: "Scènes" },
  { n: 7, name: "Fabrication et export" },
];
// Music mode: the song comes before the cut, which follows it (step numbers stay those of the story mode)
const MUSIC_STEPS = [...STEPS.slice(0, 3), { n: 6, name: "Chanson" }, ...STEPS.slice(3)];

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
  const update = useMutation({
    mutationFn: (changes: Record<string, unknown>) => api.updateProject(id, changes),
    onSuccess: (p) => qc.setQueryData(["project", id], p),
  });
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const nameOf = (slug: string) => chars.data?.find((c) => c.slug === slug)?.name ?? slug;

  if (project.isLoading) return <p className="muted">Chargement…</p>;
  if (project.error || !project.data) return <p className="error">{project.error?.message ?? "Projet introuvable"}</p>;
  const p = project.data;
  const asked = Number(params.get("etape")) || p.current_step;
  const music = p.mode === "musique";
  const steps = music ? MUSIC_STEPS : STEPS;
  const current = asked === 6 && !music ? 5 : asked;          // 6 was a story step once: the scenes

  return (
    <div className="stack">
      <div className="row">
        <h1 style={{ margin: 0 }}>{episodeName(p)}</h1>
        <label className="muted" title="Numéro de l'épisode dans la série (liste des projets)">Épisode n°{" "}
          <input type="number" min={1} style={{ width: 64 }} defaultValue={p.episode ?? ""} key={p.episode ?? "none"}
                 onBlur={(e) => {
                   const n = e.target.value ? Number(e.target.value) : null;
                   if (n !== p.episode) update.mutate({ episode: n });
                 }} /></label>
        <label className="muted" title="Histoire : un dessin animé parlé. Musique : les répliques deviennent une chanson et le clip suit la musique.">
          Mode{" "}
          <select value={p.mode} disabled={update.isPending} onChange={(e) => {
            const next = e.target.value;
            if (confirm(`Passer ce projet en mode « ${next === "musique" ? "Musique" : "Histoire"} » ? Son rythme change ; `
                        + "le découpage déjà fait reste tel quel jusqu'à ce que tu le relances.")) update.mutate({ mode: next });
          }}>
            <option value="dessin_anime">Histoire</option>
            <option value="musique">Musique</option>
          </select></label>
        <label className="muted" title="Par défaut Léna est la voix du bon sens et a le dernier mot. Un autre personnage : l'épisode défend son point de vue, tous les agents le lisent (prochaines étapes relancées).">
          Qui a raison ?{" "}
          <select value={p.stance} disabled={update.isPending} onChange={(e) => update.mutate({ stance: e.target.value })}>
            <option value="">Léna (comme d'habitude)</option>
            {p.cast.filter((m) => m.slug !== "lena").map((m) => <option key={m.slug} value={m.slug}>{nameOf(m.slug)}</option>)}
          </select></label>
      </div>
      <div className="stepper">
        {steps.map((s, i) => (
          <button key={s.n} className={`step ${s.n === current ? "active" : ""}`} onClick={() => setStep(s.n)}>
            <span className="num">{i + 1}</span>
            {s.name}
          </button>
        ))}
      </div>
      {update.error && <p className="error">{update.error.message}</p>}
      {current === 1 && <StepScript project={p} onChange={(changes) => update.mutate(changes)} saving={update.isPending}
                                    goTo={setStep} />}
      {current === 2 && <StepClarifications project={p} goTo={setStep} />}
      {current === 3 && <StepBible project={p} goTo={setStep} />}
      {current === 4 && <StepBreakdown project={p} openScene={openScene} goTo={setStep} />}
      {current === 5 && <StepScenes project={p} sceneId={params.get("scene")} onSelect={openScene} />}
      {current === 7 && <StepExport project={p} music={music} />}
      {current === 7 && <ProjectGallery projectId={p.id} />}
      {current === 6 && music && <MusicPanel project={p} goTo={setStep} />}
      {current === 1 && <DangerZone project={p} />}
    </div>
  );
}

function StepScript({ project, onChange, saving, goTo }: {
  project: Project;
  onChange: (changes: Record<string, unknown>) => void;
  saving: boolean;
  goTo: (step: number) => void;
}) {
  const mode = useQuery({ queryKey: ["mode", project.mode], queryFn: () => api.mode(project.mode) });
  const styles = useQuery({ queryKey: ["styles"], queryFn: api.styles });
  const [script, setScript] = useState(project.script);
  // follows the server's text (a restored version, the news agent's), so that a stale page never saves an old one back
  useEffect(() => setScript(project.script), [project.id, project.script]);

  const dirty = script !== project.script;
  const m = mode.data;
  const qc = useQueryClient();
  const origin = useQuery({ queryKey: ["newsOrigin", project.id], queryFn: () => api.newsOrigin(project.id) });
  const [notes, setNotes] = useState("");   // the author's directions for the news agent's next version
  const rewrite = useMutation({
    mutationFn: () => api.newsRewriteForProject(project.id, notes),   // a paid LLM answers 428: shown as the error
    onSuccess: (r) => {
      setScript(r.script);
      qc.invalidateQueries({ queryKey: ["project", project.id] });
    },
  });
  const redo = useMutation({
    mutationFn: () => api.storyRun(project.id, "redo"),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["project", project.id] }); goTo(4); },
  });
  // an agent working on this project (from this page or elsewhere): the scenario is read-only until it is done,
  // so that its result never overwrites an edit made meanwhile (lost twice on 15 Dec 2026)
  const busy = useQuery({ queryKey: ["storyBusy", project.id], queryFn: () => api.storyBusy(project.id),
                          refetchInterval: 3000 });
  const working = busy.data?.step ?? null;
  const wasWorking = useRef<string | null>(null);
  useEffect(() => {
    if (wasWorking.current && !working) qc.invalidateQueries({ queryKey: ["project", project.id] });
    wasWorking.current = working;
  }, [working, project.id, qc]);
  const locked = !!working || redo.isPending || rewrite.isPending;
  const history = [...(project.script_history ?? [])].reverse();
  const setSetting = (key: string, value: unknown) => onChange({ settings: { [key]: value } });

  return (
    <div className="stack">
      <div className="card stack">
        <div className="row">
          <h3 style={{ margin: 0 }}>Pseudo-scénario</h3>
          <span className="spacer" />
          <span className="muted">{saving ? "Enregistrement…" : dirty ? "Modifications non enregistrées" : "Enregistré"}</span>
          <button className="primary" disabled={!dirty || saving || locked} onClick={() => onChange({ script })}>Enregistrer</button>
        </div>
        <div className="row" style={{ flexWrap: "wrap" }}>
          <button className="primary" disabled={dirty || locked} title="Le scénario n'est pas modifié"
                  onClick={() => {
                    if (confirm(project.mode === "musique"
                      ? "Refaire l'analyse et la bible à partir de ce scénario (il n'est pas modifié). Ensuite, à l'étape "
                        + "Chanson : compose et choisis la chanson, puis découpe le clip dessus. Continuer ?"
                      : "Refaire l'analyse, la bible et les accroches à partir de ce scénario (il n'est pas modifié). "
                        + "Ensuite, à l'étape Découpage : choisis l'accroche et découpe en scènes. Continuer ?")) redo.mutate();
                  }}>
            {redo.isPending ? (project.mode === "musique" ? "Analyse et bible… (quelques minutes)"
                                                          : "Analyse, bible et accroches… (quelques minutes)")
                            : "Refaire l'histoire avec ce scénario"}</button>
          {origin.data && (
            <button disabled={locked || dirty} title={`Idée « ${origin.data.title} » de la revue du ${origin.data.day}`}
                    onClick={() => {
                      if (confirm("L'agent d'actualité écrit un NOUVEAU scénario, qui remplace celui-ci. "
                        + "Celui-ci reste dans les versions précédentes, juste en dessous. Continuer ?"))
                        rewrite.mutate();
                    }}>
              {rewrite.isPending ? "Écriture… (une à deux minutes)" : "Demander un nouveau scénario à l'agent"}</button>
          )}
        </div>
        {origin.data && (
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3}
                    placeholder="Consignes pour le nouveau scénario (facultatif) : un détail à ajouter, un angle, un tic de langage…" />
        )}
        {(rewrite.error || redo.error) && <p className="error">{(rewrite.error ?? redo.error)!.message}</p>}
        {working && <p className="muted">Un agent travaille sur ce projet ({working}) : le scénario est verrouillé
          jusqu'à la fin, pour que son résultat n'écrase pas une modification.</p>}
        <textarea value={script} readOnly={locked} onChange={(e) => setScript(e.target.value)}
                  onBlur={() => dirty && !locked && onChange({ script })}
                  placeholder="Raconte l'histoire à ta façon : personnages, situation, rebondissements, chute…" />
        {history.length > 0 && (
          <details>
            <summary className="muted">Versions précédentes ({history.length})</summary>
            {history.map((v, i) => (
              <div key={i} className="panel stack">
                <div className="row">
                  <span className="muted">{new Date(v.at).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}
                    {v.note && ` · ${v.note}`}</span>
                  <span className="spacer" />
                  <button disabled={locked} onClick={() => {
                    if (confirm("Revenir à cette version ? Le scénario actuel est gardé dans les versions précédentes."))
                      onChange({ script: v.text });
                  }}>Revenir à cette version</button>
                </div>
                <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", margin: 0 }}>{v.text}</pre>
              </div>
            ))}
          </details>
        )}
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
        <label className="check" title="La dernière scène revient sur le personnage de la première et son dernier plan finit sur l'image de départ de la scène 1 : le film repart sans coupure sur TikTok.">
          <input type="checkbox" checked={s.loop}
          onChange={(e) => setSetting("loop", e.target.checked)} />Épisode en boucle (dernière image = première)</label>
        <label className="check" title="Décoché : un film à part (un clip perso…) ; les agents ne reçoivent pas la bible de la série (Léna, la satire, 1789).">
          <input type="checkbox" checked={s.in_series ?? true}
          onChange={(e) => setSetting("in_series", e.target.checked)} />Épisode de la série</label>
        <label className="check"><input type="checkbox" checked={s.ai_label}
          onChange={(e) => setSetting("ai_label", e.target.checked)} />Rappel : cocher « Contenu généré par IA » sur TikTok</label>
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
            {c?.image_urls[0] ? <img className="thumb-sm" src={preview(c.image_urls[0], 160)} alt="" /> : <span className="thumb-sm" />}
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
