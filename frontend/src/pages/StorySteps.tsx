// Scenario agent screens: analysis (step 1), clarifications (2), bible (3), hook and breakdown (4);
// the scenes themselves are edited in the scene workshop (StepScenes).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Bible, Character, HookVariant, Project, StoryStep } from "../types";
import { preview } from "../media";
import SongCut from "../components/SongCut";

const STEP_LABELS: Record<StoryStep, string> = {
  analyze: "Analyser le scénario",
  bible: "Proposer la bible",
  hooks: "Proposer les accroches",
  breakdown: "Découper en scènes",
  // music mode: the same step, on the song
  redo: "Refaire l'histoire avec ce scénario",
};

const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

function useCharacters() {
  const q = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  return new Map((q.data ?? []).map((c) => [c.slug, c]));
}

/** Button running one agent step (local LLM), with the scene replacement confirmation. */
function RunButton({ project, step, again, primary = true, disabled = false, onDone, label: named }: {
  project: Project;
  step: StoryStep;
  label?: string;
  again?: boolean;
  primary?: boolean;
  disabled?: boolean;
  onDone?: () => void;
}) {
  const qc = useQueryClient();
  const run = useMutation({
    mutationFn: async () => {
      const body: { confirmed?: boolean; replace?: boolean } = { confirmed: true };
      if (step === "breakdown" && project.scenes.length > 0) {
        if (!confirm(`Remplacer les ${project.scenes.length} scènes actuelles par un nouveau découpage ?`)) return null;
        body.replace = true;
      }
      return api.storyRun(project.id, step, body);
    },
    onSuccess: (r) => {
      if (!r) return;
      qc.setQueryData(["project", project.id], r.project);
      onDone?.();
    },
  });
  const label = named ?? (again ? `Refaire : ${STEP_LABELS[step].toLowerCase()}` : STEP_LABELS[step]);
  return (
    <span className="row">
      <button className={primary ? "primary" : ""} disabled={disabled || run.isPending} onClick={() => run.mutate()}>
        {run.isPending ? "L'agent réfléchit… (une à trois minutes)" : label}
      </button>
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
      {!a && <p className="muted">L'agent lit le pseudo-scénario et le casting, résume le film, repère les personnages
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
      <p>L'agent n'a pas de question : le scénario est assez clair.</p>
      <div><button className="primary" onClick={() => goTo(3)}>Continuer vers la bible</button></div>
    </div>
  );
  return (
    <div className="card stack">
      <h3>Questions de l'agent</h3>
      <p className="muted">Réponds à celles qui comptent pour toi, ou passe : l'agent choisira lui-même.</p>
      {a.questions.map((q) => (
        <div key={q.id} className="stack panel">
          <strong>{q.question}</strong>
          {q.why && <span className="muted">{q.why}</span>}
          <div className="row">
            {q.suggestions.map((s) => (
              <button key={s} onClick={() => setAnswers({ ...answers, [q.id]: s })}>{s}</button>
            ))}
          </div>
          <textarea className="short" value={answers[q.id] ?? ""} placeholder="Ta réponse (vide = l'agent décide)"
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
              ? <img className="thumb-sm" style={{ width: 86 }} src={preview(placeBySlug.get(loc.place)!.image_urls[0], 160)}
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
              <div className="strip">{c.image_urls.map((u) => <div key={u} className="strip-item"><img src={preview(u)} alt="" /></div>)}</div>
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

export function StepBreakdown({ project, openScene }: { project: Project; openScene: (sceneId: string) => void }) {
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

  const music = project.mode === "musique";

  return (
    <div className="stack">
      {music ? (
        <div className="card stack">
          <h3 style={{ margin: 0 }}>Découpage sur la chanson</h3>
          <p className="muted">Le metteur en scène écoute la version choisie (étape Chanson) : un plan par ligne chantée
            et par moment sans paroles, à la durée de la musique. Les moments sans paroles reçoivent une action qui fait
            avancer l'histoire ; plus la musique est forte, plus le plan est spectaculaire.</p>
          {project.music_chosen ? (
            <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <span>Chanson choisie : <b>{project.music_chosen.replace("proposition_", "version ").replace(/\.\w+$/, "")}</b></span>
              <audio controls preload="none" src={`/media/projects/${project.id}/musique/${project.music_chosen}`}
                     style={{ height: 32, flex: 1, minWidth: 260 }} />
            </div>
          ) : <p className="badge badge-warn">Choisis d'abord la chanson de l'épisode (étape Chanson).</p>}
          {project.music_chosen && (
            <SongCut project={project} openScene={openScene} create={
              <RunButton project={project} step="breakdown" primary={project.scenes.length === 0}
                         label={project.scenes.length ? "Recréer toutes les scènes" : "Créer les scènes"} />} />)}
        </div>
      ) : (
      <div className="card stack">
        <div className="row">
          <h3 style={{ margin: 0 }}>Accroche (0 à 4 s)</h3>
          <span className="spacer" />
          <RunButton project={project} step="hooks" again={variants.length > 0} primary={false} />
        </div>
        {!project.bible.locations.length && <p className="badge badge-warn">Pas encore de bible : les lieux seront inventés au découpage.</p>}
        <label className={`card row hook ${!project.hook.chosen ? "chosen" : ""}`} style={{ cursor: "pointer" }}>
          <input type="radio" style={{ width: "auto" }} checked={!project.hook.chosen}
                 onChange={() => choose.mutate("")} title="Garder l'ouverture écrite dans le scénario" />
          <span><b>L'ouverture du scénario</b> <span className="muted">— la première ligne telle que tu l'as écrite
            devient la scène 1 (par défaut). Les variantes de l'agent ci-dessous sont facultatives.</span></span>
        </label>
        <div className="grid">
          {variants.map((v) => (
            <HookCard key={v.id} project={project} variant={v} chosen={project.hook.chosen === v.id}
                      onChoose={() => choose.mutate(v.id)} name={name} />
          ))}
        </div>
        {variants.length > 0 && <p className="muted">Tu peux modifier chaque variante ; la version enregistrée sert au
          prochain découpage. Une fois le découpage fait, l'accroche se modifie dans sa scène ci-dessous.</p>}
      </div>
      )}

      <div className="card stack">
        <div className="row">
          <h3 style={{ margin: 0 }}>Découpage</h3>
          {music ? <span className="muted">{Math.round(total)} s</span> :
          <span className={`badge ${total >= project.target_duration_s ? "badge-ok" : "badge-warn"}`}>
            {Math.round(total)} s / {project.target_duration_s} s visés</span>}
          {project.scenes.length > 0 && <span className="muted">{validated} / {project.scenes.length} scènes validées</span>}
          <span className="spacer" />
          {!music && <RunButton project={project} step="breakdown" again={project.scenes.length > 0}
                                primary={project.scenes.length === 0} />}
        </div>
        {!music && <p className="muted">Scène 1 : {project.hook.chosen ? "l'accroche choisie" : "l'ouverture du scénario"}.</p>}
        <p className="muted">Chaque personnage du casting a au moins une scène. Chaque scène se travaille ensuite dans
          l'atelier (étape Scènes) : plan, personnages, image, animation et voix au même endroit.</p>
      </div>

      {project.scenes.length > 0 && !music && (
        <div className="card">
          <table>
            <thead><tr><th>Scène</th>{music && <><th className="num">Temps</th><th>Chanté</th></>}
              <th>Ce qui se passe</th><th>Personnages</th><th className="num">Durée</th><th /></tr></thead>
            <tbody>
              {project.scenes.map((s) => (
                <tr key={s.id} className="clickable" onClick={() => openScene(s.id)}>
                  <td>{music ? s.order + 1 : s.is_hook ? "Accroche" : s.order + 1}{s.validated ? " ✓" : ""}</td>
                  {music && <>
                    <td className="num">{s.start_s.toFixed(1)} s</td>
                    <td>{s.dialogues.length
                      ? s.dialogues.map((d, j) => <div key={j}><span className="muted">{d.character === "choeur" ? "Chœur" : name(d.character)} :</span> {d.line}</div>)
                      : <span className="muted">musique seule</span>}</td></>}
                  <td>{s.summary}{s.on_beat && <span className="badge" style={{ marginLeft: 6 }}>en rythme</span>}</td>
                  <td>{s.characters.map((c) => name(c)).join(", ") || "—"}</td>
                  <td className="num">{s.duration_s} s</td>
                  <td><button onClick={(e) => { e.stopPropagation(); openScene(s.id); }}>Ouvrir</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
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
