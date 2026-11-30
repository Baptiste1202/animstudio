// Scenario agent screens: analysis (step 1), clarifications (2), bible (3), hook and breakdown (4).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import DialogueLines from "../components/DialogueLines";
import { useEffect, useState } from "react";
import SceneActions from "../components/SceneActions";
import { Link } from "react-router-dom";
import { api, ApiError, usd } from "../api";
import type { Bible, Character, HookVariant, Project, Scene, StoryStep } from "../types";

const STEP_LABELS: Record<StoryStep, string> = {
  analyze: "Analyser le scénario",
  bible: "Proposer la bible",
  hooks: "Proposer les accroches",
  breakdown: "Découper en scènes",
};

const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function useCharacters() {
  const q = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  return new Map((q.data ?? []).map((c) => [c.slug, c]));
}

/** Button running one agent step: price shown, budget confirmation, scene replacement confirmation. */
function RunButton({ project, step, again, primary = true, disabled = false, onDone }: {
  project: Project;
  step: StoryStep;
  again?: boolean;
  primary?: boolean;
  disabled?: boolean;
  onDone?: () => void;
}) {
  const qc = useQueryClient();
  const est = useQuery({ queryKey: ["story-estimates", project.id], queryFn: () => api.storyEstimates(project.id) });
  const [last, setLast] = useState<{ cost: number; mock: boolean } | null>(null);
  const run = useMutation({
    mutationFn: async () => {
      const body: { confirmed?: boolean; replace?: boolean } = {};
      if (step === "breakdown" && project.scenes.length > 0) {
        if (!confirm(`Remplacer les ${project.scenes.length} scènes actuelles par un nouveau découpage ?`)) return null;
        body.replace = true;
      }
      try {
        return await api.storyRun(project.id, step, body);
      } catch (e) {
        if (e instanceof ApiError && e.status === 428 && confirm(e.message + "\n\nContinuer quand même ?")) {
          return api.storyRun(project.id, step, { ...body, confirmed: true });
        }
        throw e;
      }
    },
    onSuccess: (r) => {
      if (!r) return;
      qc.setQueryData(["project", project.id], r.project);
      qc.invalidateQueries({ queryKey: ["costs"] });
      setLast({ cost: r.cost_usd, mock: r.mock });
      onDone?.();
    },
  });
  const price = est.data ? (est.data.mock ? "simulation" : `≈ ${usd(est.data.estimate_usd[step])}`) : "";
  const label = again ? `Refaire : ${STEP_LABELS[step].toLowerCase()}` : STEP_LABELS[step];
  return (
    <span className="row">
      <button className={primary ? "primary" : ""} disabled={disabled || run.isPending} onClick={() => run.mutate()}>
        {run.isPending ? "Claude réfléchit… (jusqu'à 1 min)" : `${label} (${price})`}
      </button>
      {last && !run.isPending && <span className="muted">{last.mock ? "Simulation, 0 $" : `Coût : ${usd(last.cost)}`}</span>}
      {run.error && <span className="error">{run.error.message}</span>}
    </span>
  );
}

// --- step 1 -------------------------------------------------------------------------------

export function AnalysisCard({ project }: { project: Project }) {
  const qc = useQueryClient();
  const library = useCharacters();
  const a = project.analysis;
  const add = useMutation({
    mutationFn: (slug: string) => api.addCast(project.id, slug),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  const found = new Set(a?.characters.map((c) => c.cast_slug).filter(Boolean));
  const notInScript = project.cast.filter((m) => !found.has(m.slug));
  const findInLibrary = (name: string) =>
    [...library.values()].find((c) => norm(c.name) === norm(name) || norm(c.name).split(" ").includes(norm(name)));

  return (
    <div className="card stack">
      <div className="row">
        <h3 style={{ margin: 0 }}>Agent scénario</h3>
        <span className="spacer" />
        <RunButton project={project} step="analyze" again={!!a} />
      </div>
      {!a && <p className="muted">Claude lit le pseudo-scénario et le casting, résume le film, repère les personnages
        et pose des questions s'il manque quelque chose. Les personnages du casting apparaîtront dans le film même si
        le scénario ne les nomme pas : donne-leur un rôle dans la carte Casting.</p>}
      {a && (
        <>
          {project.analysis_stale && <p className="badge badge-warn">Le scénario a changé depuis l'analyse : relance-la.</p>}
          <p><strong>Le film :</strong> {a.logline}</p>
          <table><tbody>
            {a.characters.map((ch) => {
              const lib = ch.cast_slug ? null : findInLibrary(ch.name);
              return (
                <tr key={ch.name}>
                  <td><strong>{ch.name}</strong></td>
                  <td className="muted">{ch.role}</td>
                  <td>
                    {ch.cast_slug ? <span className="badge badge-ok">au casting</span>
                      : lib ? <button disabled={add.isPending} onClick={() => add.mutate(lib.slug)}>Ajouter {lib.name} au casting</button>
                      : <span className="row"><span className="badge badge-warn">hors casting</span>
                          <Link to="/personnages" className="muted">créer le personnage</Link></span>}
                  </td>
                </tr>
              );
            })}
            {notInScript.map((m) => (
              <tr key={m.slug}>
                <td><strong>{library.get(m.slug)?.name ?? m.slug}</strong></td>
                <td className="muted">{m.role || "pas de rôle donné"}</td>
                <td><span className="badge badge-muted">pas dans le scénario : l'agent lui donnera un rôle</span></td>
              </tr>
            ))}
          </tbody></table>
          <p className="muted">
            {a.questions.length ? `${a.questions.length} question(s) à l'étape 2.` : "Aucune question : passe à la bible (étape 3)."}
            {" "}Un personnage hors casting n'apparaît qu'en figurant, sans image de référence.
          </p>
        </>
      )}
    </div>
  );
}

// --- step 2 -------------------------------------------------------------------------------

export function StepClarifications({ project, goTo }: { project: Project; goTo: (n: number) => void }) {
  const qc = useQueryClient();
  const a = project.analysis;
  const [answers, setAnswers] = useState<Record<string, string>>({});
  useEffect(() => setAnswers(Object.fromEntries((a?.questions ?? []).map((q) => [q.id, q.answer]))), [a]);
  const save = useMutation({
    mutationFn: (skip: boolean) => api.updateProject(project.id, {
      ...(skip ? {} : { answers }), current_step: Math.max(project.current_step, 3),
    }),
    onSuccess: (p) => { qc.setQueryData(["project", project.id], p); goTo(3); },
  });

  if (!a) return <div className="card notice">Lance d'abord l'analyse du scénario (étape 1).</div>;
  if (!a.questions.length) return (
    <div className="card stack">
      <p>Claude n'a pas de question : le scénario est assez clair.</p>
      <div><button className="primary" onClick={() => goTo(3)}>Continuer vers la bible</button></div>
    </div>
  );
  return (
    <div className="card stack">
      <h3>Questions de Claude</h3>
      <p className="muted">Réponds à celles qui comptent pour toi, ou passe : Claude choisira lui-même.</p>
      {a.questions.map((q) => (
        <div key={q.id} className="stack panel">
          <strong>{q.question}</strong>
          {q.why && <span className="muted">{q.why}</span>}
          <div className="row">
            {q.suggestions.map((s) => (
              <button key={s} onClick={() => setAnswers({ ...answers, [q.id]: s })}>{s}</button>
            ))}
          </div>
          <textarea className="short" value={answers[q.id] ?? ""} placeholder="Ta réponse (vide = Claude décide)"
                    onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.value })} />
        </div>
      ))}
      <div className="row">
        <button className="primary" disabled={save.isPending} onClick={() => save.mutate(false)}>Enregistrer et continuer</button>
        <button disabled={save.isPending} onClick={() => save.mutate(true)}>Passer</button>
        {save.error && <span className="error">{save.error.message}</span>}
      </div>
    </div>
  );
}

// --- step 3 -------------------------------------------------------------------------------

export function StepBible({ project, goTo }: { project: Project; goTo: (n: number) => void }) {
  const qc = useQueryClient();
  const library = useCharacters();
  const places = useQuery({ queryKey: ["places"], queryFn: api.places });
  const placeBySlug = new Map((places.data ?? []).map((p) => [p.slug, p]));
  const [bible, setBible] = useState<Bible>(project.bible);
  const unused = (places.data ?? []).filter((p) => !bible.locations.some((l) => l.place === p.slug));
  useEffect(() => setBible(project.bible), [project.bible]);
  const dirty = JSON.stringify(bible) !== JSON.stringify(project.bible);
  const save = useMutation({
    mutationFn: () => api.updateProject(project.id, { bible }),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  const has = bible.locations.length > 0 || bible.palette.length > 0 || bible.mood;
  const setLoc = (i: number, changes: Partial<Bible["locations"][number]>) =>
    setBible({ ...bible, locations: bible.locations.map((l, j) => (j === i ? { ...l, ...changes } : l)) });

  return (
    <div className="stack">
      <div className="card stack">
        <div className="row">
          <h3 style={{ margin: 0 }}>Bible du film</h3>
          <span className="spacer" />
          <RunButton project={project} step="bible" again={!!has} primary={!has} />
        </div>
        <p className="muted">Les lieux, la palette et l'ambiance servent à toutes les scènes. Modifie ce que tu veux,
          puis enregistre. Les descriptions des lieux sont en anglais : elles vont telles quelles dans les prompts d'image.</p>
        {bible.locations.map((loc, i) => (
          <div key={i} className="row panel" style={{ alignItems: "flex-start" }}>
            {loc.place && placeBySlug.get(loc.place)?.image_urls[0]
              ? <img className="thumb-sm" style={{ width: 86 }} src={placeBySlug.get(loc.place)!.image_urls[0]}
                     alt="" title={`Lieu de la bibliothèque : ${placeBySlug.get(loc.place)!.name}`} />
              : <span className="thumb-sm" style={{ width: 86 }} title="Pas d'image : décor inventé par le modèle" />}
            <input style={{ maxWidth: 220 }} value={loc.name} onChange={(e) => setLoc(i, { name: e.target.value })} />
            <div className="stack" style={{ flex: 1, gap: 6 }}>
              <textarea className="short" value={loc.description}
                        onChange={(e) => setLoc(i, { description: e.target.value })} />
              <input value={loc.ambience ?? ""} placeholder="Fond sonore continu (anglais) : room tone, foule lointaine…"
                     onChange={(e) => setLoc(i, { ambience: e.target.value })} />
            </div>
            <button className="danger" onClick={() => setBible({ ...bible, locations: bible.locations.filter((_, j) => j !== i) })}>✕</button>
          </div>
        ))}
        <div className="row">
          <button onClick={() => setBible({ ...bible, locations: [...bible.locations, { name: "Nouveau lieu", description: "", place: null }] })}>
            Ajouter un lieu</button>
          {unused.length > 0 && (
            <select style={{ width: 280 }} value="" onChange={(e) => {
              const pl = placeBySlug.get(e.target.value);
              if (pl) setBible({ ...bible, locations: [...bible.locations, { name: pl.name, description: pl.description, place: pl.slug }] });
            }}>
              <option value="">Ajouter un lieu de la bibliothèque…</option>
              {unused.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
            </select>
          )}
          <Link to="/lieux" className="muted">gérer les lieux</Link>
        </div>
        <div className="row">
          <strong>Palette</strong>
          {bible.palette.map((c, i) => (
            <span key={i} className="row" style={{ gap: 4 }}>
              <input type="color" value={c} style={{ width: 40, padding: 2 }}
                     onChange={(e) => setBible({ ...bible, palette: bible.palette.map((x, j) => (j === i ? e.target.value : x)) })} />
              <button className="danger" onClick={() => setBible({ ...bible, palette: bible.palette.filter((_, j) => j !== i) })}>✕</button>
            </span>
          ))}
          <button onClick={() => setBible({ ...bible, palette: [...bible.palette, "#888888"] })}>+</button>
        </div>
        <label className="field">Ambiance
          <textarea className="short" value={bible.mood} onChange={(e) => setBible({ ...bible, mood: e.target.value })} />
        </label>
        <div className="row">
          <button className="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>Enregistrer la bible</button>
          {dirty && <button onClick={() => setBible(project.bible)}>Annuler</button>}
          <span className="spacer" />
          <button disabled={dirty || !bible.locations.length} onClick={() => goTo(4)}>Continuer vers le découpage</button>
          {save.error && <span className="error">{save.error.message}</span>}
        </div>
      </div>
      <CastReferences project={project} library={library} />
    </div>
  );
}

function CastReferences({ project, library }: { project: Project; library: Map<string, Character> }) {
  return (
    <div className="card stack">
      <h3>Images de référence du casting</h3>
      <p className="muted">Ces images finales accompagneront chaque scène où le personnage apparaît.</p>
      {project.cast.length === 0 && <p className="muted">Aucun personnage au casting (étape 1).</p>}
      {project.cast.map((m) => {
        const c = library.get(m.slug);
        const newer = c && c.version > m.character_version;
        return (
          <div key={m.slug} className="stack panel">
            <div className="row">
              <strong>{c?.name ?? m.slug}</strong>
              <span className="muted">version {m.character_version}{m.role ? ` · ${m.role}` : ""}</span>
              {newer && <span className="badge badge-warn">version {c.version} disponible (carte Casting, étape 1)</span>}
            </div>
            {c && c.image_urls.length > 0 ? (
              <div className="strip">{c.image_urls.map((u) => <div key={u} className="strip-item"><img src={u} alt="" /></div>)}</div>
            ) : (
              <p className="badge badge-warn">Aucune image finale : génère-en une dans <Link to="/personnages">Personnages</Link>.</p>
            )}
          </div>
        );
      })}
    </div>
  );
}

// --- step 4 -------------------------------------------------------------------------------

export function StepBreakdown({ project }: { project: Project }) {
  const qc = useQueryClient();
  const library = useCharacters();
  const choose = useMutation({
    mutationFn: (id: string) => api.chooseHook(project.id, id),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  const variants = project.hook.variants;
  const name = (slug: string | null) => (slug ? library.get(slug)?.name ?? slug : "");
  const total = project.scenes.reduce((t, s) => t + s.duration_s, 0);
  const validated = project.scenes.filter((s) => s.validated).length;

  return (
    <div className="stack">
      <div className="card stack">
        <div className="row">
          <h3 style={{ margin: 0 }}>Accroche (0 à 4 s)</h3>
          <span className="spacer" />
          <RunButton project={project} step="hooks" again={variants.length > 0} primary={variants.length === 0} />
        </div>
        {!project.bible.locations.length && <p className="badge badge-warn">Pas encore de bible : les lieux seront inventés au découpage.</p>}
        <div className="grid">
          {variants.map((v) => (
            <HookCard key={v.id} project={project} variant={v} chosen={project.hook.chosen === v.id}
                      onChoose={() => choose.mutate(v.id)} name={name} />
          ))}
        </div>
        {variants.length > 0 && <p className="muted">Tu peux modifier chaque variante ; la version enregistrée sert au
          prochain découpage. Une fois le découpage fait, l'accroche se modifie dans sa scène ci-dessous.</p>}
      </div>

      <div className="card stack">
        <div className="row">
          <h3 style={{ margin: 0 }}>Découpage</h3>
          <span className={`badge ${total >= project.target_duration_s ? "badge-ok" : "badge-warn"}`}>
            {Math.round(total)} s / {project.target_duration_s} s visés</span>
          {project.scenes.length > 0 && <span className="muted">{validated} / {project.scenes.length} scènes validées</span>}
          <span className="spacer" />
          <RunButton project={project} step="breakdown" again={project.scenes.length > 0}
                     disabled={!project.hook.chosen} primary={project.scenes.length === 0} />
        </div>
        {!project.hook.chosen && <p className="muted">Choisis d'abord une accroche.</p>}
        <p className="muted">Chaque personnage du casting a au moins une scène. Les scènes parlées partent sur Seedance
          (voix native), les scènes muettes sur Wan 2.2 : tu pourras changer à l'étape 5.</p>
      </div>

      {project.scenes.map((s) => <SceneEditor key={s.id} project={project} scene={s} library={library} />)}
      {project.scenes.length > 0 && <CaptionCard project={project} />}
    </div>
  );
}

function HookCard({ project, variant, chosen, onChoose, name }: {
  project: Project; variant: HookVariant; chosen: boolean; onChoose: () => void; name: (slug: string | null) => string;
}) {
  const qc = useQueryClient();
  const [v, setV] = useState<HookVariant>(variant);
  useEffect(() => setV(variant), [variant]);
  const dirty = JSON.stringify(v) !== JSON.stringify(variant);
  const save = useMutation({
    mutationFn: () => {
      const line = v.line?.trim() || null;
      const edited = { ...v, line, speaker: line ? v.speaker ?? project.cast[0]?.slug ?? null : null };
      return api.updateProject(project.id, {
        hook: { ...project.hook, variants: project.hook.variants.map((x) => (x.id === v.id ? edited : x)) },
      });
    },
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  const area = (k: "opening_image" | "action" | "why", label: string) => (
    <label className="field">{label}
      <textarea className="short" value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
    </label>
  );
  return (
    <div className={`card stack hook ${chosen ? "chosen" : ""}`}>
      <span className="row">
        <input type="radio" style={{ width: "auto" }} checked={chosen} onChange={onChoose} title="Choisir cette accroche" />
        <input value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} style={{ flex: 1, fontWeight: 600 }} />
      </span>
      {area("opening_image", "Première image")}
      {area("action", "Action (première seconde)")}
      <label className="field">Réplique (facultative)
        <span className="row" style={{ gap: 6 }}>
          <select style={{ width: 130 }} value={v.speaker ?? ""} onChange={(e) => setV({ ...v, speaker: e.target.value || null })}>
            <option value="">—</option>
            {project.cast.map((m) => <option key={m.slug} value={m.slug}>{name(m.slug)}</option>)}
          </select>
          <input style={{ flex: 1 }} value={v.line ?? ""} onChange={(e) => setV({ ...v, line: e.target.value })} />
        </span>
      </label>
      {area("why", "Pourquoi ça accroche")}
      {dirty && (
        <div className="row">
          <button className="primary" disabled={save.isPending} onClick={() => save.mutate()}>Enregistrer</button>
          <button onClick={() => setV(variant)}>Annuler</button>
        </div>
      )}
      {save.error && <p className="error">{save.error.message}</p>}
    </div>
  );
}

type SceneDraft = Pick<Scene, "summary" | "location" | "characters" | "duration_s" | "image_prompt" |
  "animation_prompt" | "camera" | "dialogues" | "sfx" | "ambience" | "use_last_image" | "end_image_prompt">;

const draftOf = (s: Scene): SceneDraft => ({
  summary: s.summary, location: s.location, characters: s.characters, duration_s: s.duration_s,
  image_prompt: s.image_prompt, animation_prompt: s.animation_prompt, camera: s.camera, dialogues: s.dialogues, sfx: s.sfx,
  ambience: s.ambience, use_last_image: s.use_last_image, end_image_prompt: s.end_image_prompt,
});

function SceneEditor({ project, scene, library }: { project: Project; scene: Scene; library: Map<string, Character> }) {
  const qc = useQueryClient();
  const [d, setD] = useState<SceneDraft>(draftOf(scene));
  useEffect(() => setD(draftOf(scene)), [scene]);
  const dirty = JSON.stringify(d) !== JSON.stringify(draftOf(scene));
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const save = useMutation({ mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, scene.id, changes), onSuccess: set });
  const castName = (slug: string) => library.get(slug)?.name ?? slug;

  return (
    <div className={`card stack ${scene.validated ? "validated" : ""}`}>
      <div className="row">
        <strong>{scene.is_hook ? "Accroche" : `Scène ${scene.order + 1}`}</strong>
        <span className="muted">{clock(scene.start_s)} → {clock(scene.start_s + scene.duration_s)}</span>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>durée (s)
          <input type="number" min={1} max={30} step={0.5} style={{ width: 80 }} value={d.duration_s}
                 onChange={(e) => setD({ ...d, duration_s: Number(e.target.value) })} />
        </label>
        {!scene.is_hook && (
          <label className="check" title="La scène démarre sur la dernière image de la vidéo précédente : plan continu, pas d'image à générer">
            <input type="checkbox" checked={d.use_last_image}
                   onChange={(e) => setD({ ...d, use_last_image: e.target.checked })} />Enchaînée sur la précédente</label>
        )}
        <span className="spacer" />
        <label className="check"><input type="checkbox" checked={scene.validated} disabled={dirty}
          onChange={(e) => save.mutate({ validated: e.target.checked })} />Validée</label>
        <SceneActions project={project} scene={scene} />
      </div>
      <textarea className="short" value={d.summary} onChange={(e) => setD({ ...d, summary: e.target.value })} />
      <div className="row">
        <label className="field" style={{ minWidth: 200 }}>Lieu
          <select value={d.location} onChange={(e) => setD({ ...d, location: e.target.value })}>
            <option value="">—</option>
            {project.bible.locations.map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
            {d.location && !project.bible.locations.some((l) => l.name === d.location) && <option value={d.location}>{d.location}</option>}
          </select>
        </label>
        <span className="muted">Personnages :</span>
        {project.cast.map((m) => (
          <label key={m.slug} className="check">
            <input type="checkbox" checked={d.characters.includes(m.slug)}
                   onChange={(e) => setD({ ...d, characters: e.target.checked ? [...d.characters, m.slug]
                     : d.characters.filter((c) => c !== m.slug) })} />{castName(m.slug)}
          </label>
        ))}
      </div>
      <details open={dirty || undefined}>
        <summary className="muted">Prompts, caméra, dialogues, sons</summary>
        <div className="stack" style={{ marginTop: 8 }}>
          {d.use_last_image && !scene.is_hook
            ? <p className="muted">Image de départ : la dernière image de la vidéo de la scène {scene.order} (gratuit).</p>
            : <label className="field">Image de départ (anglais)
                <textarea className="short" value={d.image_prompt} onChange={(e) => setD({ ...d, image_prompt: e.target.value })} /></label>}
          <label className="field">Image de fin, optionnelle (anglais) : le cadrage où la caméra doit arriver
            <textarea className="short" value={d.end_image_prompt} placeholder="vide : pas d'image de fin"
                      onChange={(e) => setD({ ...d, end_image_prompt: e.target.value })} /></label>
          <label className="field">Animation (anglais)
            <textarea className="short" value={d.animation_prompt} onChange={(e) => setD({ ...d, animation_prompt: e.target.value })} /></label>
          <div className="form-grid">
            <label className="field">Caméra<input value={d.camera} onChange={(e) => setD({ ...d, camera: e.target.value })} /></label>
            <label className="field">Bruitages ponctuels (anglais)<input value={d.sfx} onChange={(e) => setD({ ...d, sfx: e.target.value })} /></label>
            <label className="field">Ambiance continue (anglais)<input value={d.ambience} placeholder="celle du lieu"
              onChange={(e) => setD({ ...d, ambience: e.target.value })} /></label>
          </div>
        </div>
      </details>
      <DialogueLines project={project} lines={d.dialogues} visible={d.characters} duration={d.duration_s} name={castName}
                     onChange={(dialogues) => setD({ ...d, dialogues })} />
      <div className="row">
        <span className="spacer" />
        {dirty && <button onClick={() => setD(draftOf(scene))}>Annuler</button>}
        <button className="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate({ ...d })}>Enregistrer</button>
        {save.error && <span className="error">{save.error.message}</span>}
      </div>
    </div>
  );
}

export function CaptionCard({ project }: { project: Project }) {
  const qc = useQueryClient();
  const [caption, setCaption] = useState(project.caption);
  const [tags, setTags] = useState(project.hashtags.join(" "));
  const [copied, setCopied] = useState(false);
  useEffect(() => { setCaption(project.caption); setTags(project.hashtags.join(" ")); }, [project.caption, project.hashtags]);
  const hashtags = tags.split(/[\s,]+/).map((t) => t.replace(/^#/, "")).filter(Boolean);
  const dirty = caption !== project.caption || hashtags.join(" ") !== project.hashtags.join(" ");
  const save = useMutation({
    mutationFn: () => api.updateProject(project.id, { caption, hashtags }),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  return (
    <div className="card stack">
      <h3>Légende TikTok</h3>
      <textarea className="short" value={caption} onChange={(e) => setCaption(e.target.value)} />
      <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="hashtags séparés par des espaces" />
      <div className="row">
        <button className="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>Enregistrer</button>
        <button onClick={() => navigator.clipboard.writeText(`${caption}

${hashtags.map((h) => `#${h}`).join(" ")}`)
          .then(() => setCopied(true))}>{copied ? "Copié" : "Copier légende + hashtags"}</button>
      </div>
    </div>
  );
}
