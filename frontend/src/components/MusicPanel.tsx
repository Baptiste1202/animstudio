// Music mode, step "Chanson": the episode sung on a track in the spirit of a reference song. Read top to bottom:
// the song chosen for the episode, then 1. the lyrics (the lyricist turns the pseudo-script into a song of a minute
// at most, with what we see on each part), 2. the composers ticked make their versions, 3. the author listens,
// rates and chooses. The old bench tests (other composers, voice conversions) are folded at the bottom.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { remember } from "../prefs";
import type { Project, ProjectMusic, SongVersion } from "../types";

// Short names of every composer a version or a test was made by (the app's and the bench's)
const COMPOSER: Record<string, string> = { heartmula_rl: "HeartMuLa 3B RL", heartmula_rl3b: "HeartMuLa 3B RL",
  heartmula: "HeartMuLa 3B", turbo: "ACE-Step turbo", xl_turbo: "ACE-Step XL turbo", xl_sft: "ACE-Step XL SFT",
  levo: "LeVo 2" };
const CONVERTER: Record<string, string> = { seedvc: "Seed-VC", ying: "YingMusic-SVC", vevo2: "Vevo2", rvc: "RVC" };
const KIND: Record<string, string> = { intro: "Intro", couplet: "Couplet", "pré-refrain": "Pré-refrain",
  refrain: "Refrain", pont: "Pont", solo: "Solo", break: "Break", outro: "Outro" };

const composerOf = (model?: string) => (model ? COMPOSER[model] ?? model : "—");
const duration = (s: number) => `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, "0")}`;

export default function MusicPanel({ project }: { project: Project }) {
  const qc = useQueryClient();
  const refs = useQuery({ queryKey: ["music-references"], queryFn: api.musicReferences });
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const music = useQuery({
    queryKey: ["music", project.id], queryFn: () => api.projectMusic(project.id),
    refetchInterval: (q) => (q.state.data?.status.state === "running" ? 5000 : false),
  });
  const set = (m: ProjectMusic) => {
    qc.setQueryData(["music", project.id], m);
    qc.invalidateQueries({ queryKey: ["project", project.id] });        // the chosen song shows in Découpage
  };
  const [reference, setReference] = useState(project.music_reference ?? "");
  useEffect(() => {
    if (!reference && refs.data?.length) setReference(project.music_reference || refs.data[0].slug);
  }, [refs.data, reference, project.music_reference]);
  const [n, setN] = useState(3);
  // the composers ticked for the next versions (all of them by default), remembered in this browser
  const [models, setModels] = useState<string[]>(() => remember("music-composers").split(",").filter(Boolean));
  const [byRating, setByRating] = useState(() => remember("music-sort") === "note");
  const compose = useMutation({ mutationFn: (rewrite: boolean) => api.composeMusic(project.id, reference, n, rewrite, ticked),
                                onSuccess: set });
  const choose = useMutation({ mutationFn: (name: string) => api.chooseMusic(project.id, name), onSuccess: set });
  const rate = useMutation({ mutationFn: ({ name, stars }: { name: string; stars: number | null }) =>
    api.rateMusic(project.id, name, stars), onSuccess: set });

  const m = music.data;
  const offered = m?.composers ?? [];
  const ticked = models.length ? models.filter((x) => offered.some((o) => o.id === x)) : offered.map((o) => o.id);
  const tick = (id: string, on: boolean) => {
    const next = on ? [...ticked, id] : ticked.filter((x) => x !== id);
    remember("music-composers", next.join(","));
    setModels(next.length ? next : ["-"]);              // "-": none ticked (an empty list means all)
  };
  const running = m?.status.state === "running";
  const ref = refs.data?.find((r) => r.slug === reference);
  const names = Object.fromEntries((chars.data ?? []).map((c) => [c.slug, c.name]));
  const notes = m?.ratings ?? {};
  const stars = (name: string) => <Stars value={notes[name]} onRate={(v) => rate.mutate({ name, stars: v })} />;
  const versions = [...(m?.proposals ?? [])].sort((a, b) =>
    byRating ? (notes[b.name] ?? -1) - (notes[a.name] ?? -1) || b.n - a.n : b.n - a.n);   // newest first
  const chosen = m?.proposals.find((v) => v.name === m.chosen);
  const lines = m?.song?.sections.reduce((t, s) => t + s.lines.length, 0) ?? 0;
  const songSeconds = m?.song ? m.song.sections.reduce((t, s) => t + s.bars, 0) * 240 / m.song.bpm : 0;

  return (
    <div className="stack">
      {/* the song chosen for the episode */}
      <div className="card stack">
        <h3>La chanson de l'épisode</h3>
        {chosen ? (
          <>
            <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <b>Version {chosen.n}</b>
              <span className="muted">{composerOf(chosen.model)} · {duration(chosen.seconds)}</span>
              <audio controls preload="none" src={`/media/${chosen.key}`} style={{ height: 32, flex: 1, minWidth: 260 }} />
              {stars(chosen.name)}
              <button className="link" disabled={choose.isPending} onClick={() => choose.mutate("")}>ne plus la choisir</button>
            </div>
            <p className="muted">Étape suivante : <Link to="?etape=4">Découpage</Link>, le clip découpé sur cette chanson.</p>
          </>
        ) : <p className="muted">Pas encore choisie : compose des versions (2), écoute-les, puis choisis-en une (3).</p>}
      </div>

      {/* 1. the lyrics */}
      <div className="card stack">
        <h3>1. Paroles</h3>
        <span className="muted">Le parolier chante les répliques du pseudo-scénario mot pour mot, en une minute au plus,
          et imagine ce qu'on voit sur chaque partie. La chanson tourne en boucle : sa dernière ligne relance la première.</span>
        <label className="row" style={{ alignItems: "center", gap: 8 }}>Dans l'esprit de
          <select value={reference} onChange={(e) => setReference(e.target.value)} disabled={running} style={{ flex: 1 }}>
            {(refs.data ?? []).map((r) => <option key={r.slug} value={r.slug}>{r.artist} · {r.title} ({r.bpm} BPM)</option>)}
          </select></label>
        {ref && <span className="muted">Son style : {ref.style_tags}</span>}
        {m?.song ? (
          <>
            {m.lyrics_stale && <p className="notice">Le pseudo-scénario a changé depuis ces paroles : elles seront
              réécrites avant les prochaines versions.</p>}
            <details>
              <summary>Les paroles : {lines} lignes chantées, environ {duration(songSeconds)}, {m.song.bpm} BPM</summary>
              <div className="stack" style={{ marginTop: 8 }}>
                {m.song.sections.map((s, i) => (
                  <div key={i}>
                    <strong>{KIND[s.kind] ?? s.kind}</strong>
                    {s.lines.length
                      ? s.lines.map((l, j) => <div key={j}><span className="muted">{names[l.singer] ?? l.singer} :</span> {l.text}</div>)
                      : <div className="muted">sans paroles</div>}
                    {s.picture && <div className="muted">à l'image : {s.picture}</div>}
                  </div>
                ))}
              </div>
            </details>
            <div className="row">
              <button disabled={!reference || running || compose.isPending}
                      onClick={() => confirm("Le parolier réécrit la chanson et des versions sont composées dessus ; les "
                                             + "versions déjà faites restent. Continuer ?") && compose.mutate(true)}>
                Réécrire les paroles</button>
            </div>
          </>
        ) : <p className="muted">Pas encore écrites : elles le sont au premier « Composer ».</p>}
      </div>

      {/* 2. the composers */}
      <div className="card stack">
        <h3>2. Composer</h3>
        <div className="row" style={{ flexWrap: "wrap", alignItems: "center", gap: 16 }}>
          {offered.map((o) => (
            <label key={o.id} className="row" style={{ gap: 6 }}>
              <input type="checkbox" style={{ width: "auto" }} checked={ticked.includes(o.id)} disabled={running}
                     onChange={(e) => tick(o.id, e.target.checked)} />{o.name}</label>))}
          <label className="row" style={{ gap: 6, alignItems: "center" }}>
            <input type="number" min={1} max={6} value={n} style={{ width: 56 }} onChange={(e) => setN(Number(e.target.value))} />
            versions chacun</label>
        </div>
        <div className="row">
          <button className="primary" disabled={!reference || !ticked.length || running || compose.isPending}
                  onClick={() => compose.mutate(false)}>
            {!m?.song || m.lyrics_stale ? "Écrire les paroles et composer" : "Composer"} {n * ticked.length} version
            {n * ticked.length > 1 ? "s" : ""}</button>
          <span className="muted">une à deux minutes par version, chacune à son tour sur la carte graphique</span>
        </div>
        {running && <p className="notice">En cours : {m?.status.step || "démarrage"}…</p>}
        {m?.status.state === "failed" && <p className="error">Échec : {m.status.error}</p>}
        {compose.error && <p className="error">{compose.error.message}</p>}
      </div>

      {/* 3. listen, rate, choose */}
      {versions.length > 0 && (
        <div className="card stack">
          <div className="row" style={{ alignItems: "center" }}>
            <h3 style={{ margin: 0 }}>3. Écouter, noter et choisir</h3>
            <span className="spacer" />
            <label className="row muted" style={{ gap: 6 }}>
              <input type="checkbox" style={{ width: "auto" }} checked={byRating}
                     onChange={(e) => { remember("music-sort", e.target.checked ? "note" : ""); setByRating(e.target.checked); }} />
              les mieux notées d'abord</label>
          </div>
          <table>
            <thead><tr><th>Version</th><th>Compositeur</th><th>Écouter</th><th className="num">Durée</th>
              <th className="num" title="Part des paroles que Whisper comprend">Paroles</th><th>Ta note</th><th /></tr></thead>
            <tbody>{versions.map((v) => <VersionRow key={v.name} v={v} chosen={m!.chosen === v.name} stars={stars(v.name)}
                                                     onChoose={() => choose.mutate(v.name)} busy={choose.isPending} />)}</tbody>
          </table>
          {(choose.error || rate.error) && <p className="error">{(choose.error ?? rate.error)!.message}</p>}
        </div>
      )}

      {m && <OldTests project={project} m={m} names={names} stars={stars} running={running} set={set} />}
    </div>
  );
}

function VersionRow({ v, chosen, stars, onChoose, busy }: {
  v: SongVersion; chosen: boolean; stars: React.ReactNode; onChoose: () => void; busy: boolean;
}) {
  return (
    <tr style={chosen ? { background: "var(--accent-soft)" } : undefined}>
      <td><b>{v.n}</b></td>
      <td>{composerOf(v.model)}</td>
      <td style={{ minWidth: 260 }}><audio controls preload="none" src={`/media/${v.key}`} style={{ height: 32, width: "100%" }} /></td>
      <td className="num">{duration(v.seconds)}</td>
      <td className="num" title={v.missing?.length ? "Lignes mal comprises :\n" + v.missing.join("\n") : "Toutes les lignes sont comprises"}>
        {v.heard_share != null ? `${Math.round(v.heard_share * 100)} %` : "—"}</td>
      <td>{stars}</td>
      <td>{chosen ? <span className="badge badge-ok">✓ choisie</span>
                  : <button disabled={busy} onClick={onChoose}>Choisir</button>}</td>
    </tr>
  );
}

// The bench's tests, folded: other composers on the same lyrics (one can still become a version) and the voice
// conversions tried on some versions (rejected, 17 Dec 2026)
function OldTests({ project, m, names, stars, running, set }: {
  project: Project; m: ProjectMusic; names: Record<string, string>; stars: (name: string) => React.ReactNode;
  running: boolean; set: (m: ProjectMusic) => void;
}) {
  const adopt = useMutation({ mutationFn: (name: string) => api.adoptMusic(project.id, name), onSuccess: set });
  const trials = m.trials ?? [];
  const voices = m.proposals.flatMap((v) => (v.voices ?? []).map((x) => ({ ...x, n: v.n })));
  if (!trials.length && !voices.length) return null;
  return (
    <details className="card">
      <summary className="muted">Anciens essais du banc de test ({trials.length + voices.length})</summary>
      {trials.length > 0 && (
        <table style={{ marginTop: 8 }}>
          <thead><tr><th>Compositeur</th><th>Écouter</th><th className="num">Durée</th><th className="num">Paroles</th>
            <th>Ta note</th><th /></tr></thead>
          <tbody>{trials.map((t) => (
            <tr key={t.name}>
              <td>{composerOf(t.model)} · tirage {t.seed}
                {t.timbre && <span className="muted"> · voix de {names[t.timbre] ?? t.timbre}</span>}
                {t.tags && !t.model.startsWith("turbo") && !t.model.startsWith("xl") &&
                  <div className="muted">{t.tags.split(",").slice(0, 3).join(", ")}</div>}</td>
              <td style={{ minWidth: 220 }}><audio controls preload="none" src={`/media/${t.key}`} style={{ height: 32, width: "100%" }} /></td>
              <td className="num">{duration(t.seconds)}</td>
              <td className="num">{Math.round(t.heard_share * 100)} %</td>
              <td>{stars(t.name)}</td>
              <td>{t.adopted
                ? <span className="muted">version {t.adopted.replace("proposition_", "").replace(".flac", "")}</span>
                : <button disabled={adopt.isPending || running} onClick={() => adopt.mutate(t.name)}
                          title="Cet essai devient une version (ses lignes sont placées, une minute environ) et la chanson de l'épisode">
                    {adopt.isPending && adopt.variables === t.name ? "Placement des lignes…" : "En faire une version"}</button>}</td>
            </tr>))}</tbody>
        </table>
      )}
      {voices.length > 0 && (
        <table style={{ marginTop: 8 }}>
          <thead><tr><th>Voix des personnages (conversion)</th><th>Écouter</th><th>Ta note</th></tr></thead>
          <tbody>{voices.map((x) => (
            <tr key={x.key}>
              <td>Version {x.n} · {CONVERTER[x.converter] ?? x.converter}</td>
              <td style={{ minWidth: 220 }}><audio controls preload="none" src={`/media/${x.key}`} style={{ height: 32, width: "100%" }} /></td>
              <td>{stars(x.key.split("/").pop()!)}</td>
            </tr>))}</tbody>
        </table>
      )}
      {adopt.error && <p className="error">{adopt.error.message}</p>}
    </details>
  );
}

// 0 to 5 stars: a click on a star gives that mark, on "0" gives none of them; a click on the current mark
// removes it (not rated)
function Stars({ value, onRate }: { value?: number; onRate: (v: number | null) => void }) {
  const pick = (v: number) => onRate(value === v ? null : v);
  return (
    <span className="stars" title={value == null ? "Pas encore noté" : `${value} / 5 (clique la même note pour l'enlever)`}>
      <button className={`link star-zero${value === 0 ? " on" : ""}`} onClick={() => pick(0)} title="0 étoile">0</button>
      {[1, 2, 3, 4, 5].map((v) => (
        <button key={v} className={`link star${value != null && v <= value ? " on" : ""}`} onClick={() => pick(v)}
                title={`${v} étoile${v > 1 ? "s" : ""}`}>★</button>))}
    </span>
  );
}

// The chosen song as the director hears it before cutting the clip (step Découpage): each moment, sung or not,
// and the energy of the music
export function Listening({ project }: { project: Project }) {
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const names = Object.fromEntries((chars.data ?? []).map((c) => [c.slug, c.name]));
  const heard = useQuery({ queryKey: ["music-listen", project.id, project.music_chosen],
                           queryFn: () => api.listenMusic(project.id), enabled: !!project.music_chosen });
  const ENERGY: Record<string, string> = { calme: "calme", moyen: "moyenne", fort: "forte", pic: "pic" };
  return (
    <details>
      <summary>Ce qu'entend le metteur en scène
        {heard.data && <span className="muted"> : {heard.data.moments.length} moments, un plan chacun</span>}</summary>
      {heard.error && <p className="error">{heard.error.message}</p>}
      {heard.data && (
        <table style={{ marginTop: 8 }}>
          <thead><tr><th>Temps</th><th>Moment</th><th>Musique</th><th>Image prévue par le parolier</th></tr></thead>
          <tbody>{heard.data.moments.map((x, i) => (
            <tr key={i}>
              <td className="num">{x.start.toFixed(1)}–{x.end.toFixed(1)} s</td>
              <td>{x.sung ? <><b>{names[x.singer] ?? x.singer}</b> : « {x.text} »</>
                          : <span className="muted">sans paroles ({x.kind}{x.part && ` ${x.part}`})</span>}</td>
              <td><span className={`badge ${x.energy === "pic" || x.burst ? "badge-warn" : ""}`}>
                {ENERGY[x.energy]}{x.rise && `, ${x.rise}`}{x.burst && ", explosion"}</span></td>
              <td className="muted">{x.picture}</td>
            </tr>))}</tbody>
        </table>
      )}
    </details>
  );
}
