// Music mode, step Chanson. Three stages, in the order the author goes through them, with one button that stands
// out at a time (the next thing to do):
//   1. Paroles: the lyricist turns the pseudo-script into a song (a minute at most) and imagines what we see on
//      each part (the director uses it at the cut). Written on demand, never behind the author's back.
//   2. Composer: the composers ticked make versions of these lyrics.
//   3. Écouter et choisir: listen, rate, choose; then on to the cut (step Découpage).
// The bench's old tests (other composers, voice conversions) are folded at the bottom.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { remember } from "../prefs";
import type { Project, ProjectMusic, SongVersion } from "../types";

// Short names of every composer a version or a test was made by (the app's and the bench's)
const COMPOSER: Record<string, string> = { import: "importée", heartmula_rl: "HeartMuLa 3B RL", heartmula_rl3b: "HeartMuLa 3B RL",
  heartmula: "HeartMuLa 3B", turbo: "ACE-Step turbo", xl_turbo: "ACE-Step XL turbo", xl_sft: "ACE-Step XL SFT",
  levo: "LeVo 2" };
const CONVERTER: Record<string, string> = { seedvc: "Seed-VC", ying: "YingMusic-SVC", vevo2: "Vevo2", rvc: "RVC" };
const KIND: Record<string, string> = { intro: "Intro", couplet: "Couplet", "pré-refrain": "Pré-refrain",
  refrain: "Refrain", pont: "Pont", solo: "Solo", break: "Break", outro: "Outro" };

const composerOf = (model?: string) => (model ? COMPOSER[model] ?? model : "—");
const duration = (s: number) => `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, "0")}`;

export default function MusicPanel({ project, goTo }: { project: Project; goTo: (step: number) => void }) {
  const qc = useQueryClient();
  const refs = useQuery({ queryKey: ["music-references"], queryFn: api.musicReferences });
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const music = useQuery({
    queryKey: ["music", project.id], queryFn: () => api.projectMusic(project.id),
    refetchInterval: (q) => (q.state.data?.status.state === "running" ? 4000 : false),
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
  // the composers ticked (all of them by default), remembered in this browser
  const [models, setModels] = useState<string[]>(() => remember("music-composers").split(",").filter(Boolean));
  const [byRating, setByRating] = useState(() => remember("music-sort") === "note");
  const lyrics = useMutation({ mutationFn: () => api.writeLyrics(project.id, reference), onSuccess: set });
  const compose = useMutation({ mutationFn: () => api.composeMusic(project.id, reference, n, ticked), onSuccess: set });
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
  const writing = running && (m?.status.task === "lyrics" || m?.status.step === "paroles");
  const ref = refs.data?.find((r) => r.slug === reference);
  const names = Object.fromEntries((chars.data ?? []).map((c) => [c.slug, c.name]));
  const notes = m?.ratings ?? {};
  const stars = (name: string) => <Stars value={notes[name]} onRate={(v) => rate.mutate({ name, stars: v })} />;
  const versions = [...(m?.proposals ?? [])].sort((a, b) =>
    byRating ? (notes[b.name] ?? -1) - (notes[a.name] ?? -1) || b.n - a.n : b.n - a.n);   // newest first
  const chosen = m?.proposals.find((v) => v.name === m.chosen);
  const hasLyrics = !!m?.song;
  const stale = hasLyrics && !!m?.lyrics_stale;
  const lines = m?.song?.sections.reduce((t, s) => t + s.lines.length, 0) ?? 0;
  const songSeconds = m?.song ? m.song.sections.reduce((t, s) => t + s.bars, 0) * 240 / m.song.bpm : 0;
  const count = n * ticked.length;
  // the one thing to do next is the button that stands out
  const next = !hasLyrics || stale ? "lyrics" : !versions.length ? "compose" : chosen ? "cut" : "choose";
  // a song the author likes: downloaded, or the start of a new project (this one's story, no shots)
  const navigate = useNavigate();
  const fromSong = useMutation({
    mutationFn: (name: string) => api.projectFromSong(project.id, name),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["projects"] }); navigate(`/projets/${r.id}`); },
  });
  const extra = (name: string, key: string, label: string) => (
    <SongActions file={key} download={`${project.title} - ${label}.flac`} busy={fromSong.isPending}
                 pending={fromSong.isPending && fromSong.variables === name}
                 onProject={() => confirm(`Créer un nouveau projet avec cette chanson (${label}) ? Il reprend le pseudo-scénario, `
                   + "le casting et la bible de ce projet, sans les plans ; la chanson y est déjà choisie : tu passes "
                   + "directement au découpage.") && fromSong.mutate(name)} />);
  const [singer, setSinger] = useState("");
  const brought = useMutation({ mutationFn: (file: File) => api.importMusic(project.id, file, singer), onSuccess: set });
  const error = [lyrics, compose, choose, rate, fromSong, brought].find((x) => x.error)?.error;

  return (
    <div className="stack">
      {chosen && (
        <div className="card row" style={{ alignItems: "center", flexWrap: "wrap" }}>
          <span>Chanson de l'épisode : <b>version {chosen.n}</b>{" "}
            <span className="muted">· {composerOf(chosen.model)} · {duration(chosen.seconds)}</span></span>
          <audio controls preload="none" src={`/media/${chosen.key}`} style={{ height: 32, flex: 1, minWidth: 240 }} />
          <button className={next === "cut" ? "primary" : ""} onClick={() => goTo(4)}>Découper le clip sur cette chanson →</button>
        </div>
      )}
      {running && <p className="notice">{writing ? "Le parolier écrit les paroles…" : `Composition en cours : ${m?.status.step || "démarrage"}…`}
        {" "}<span className="muted">(la page se met à jour toute seule)</span></p>}
      {m?.status.state === "failed" && <p className="error">Échec : {m.status.error}</p>}
      {error && <p className="error">{error.message}</p>}

      {/* or a song the author brings */}
      <div className="card stack">
        <h3 style={{ margin: 0 }}>Une chanson qui existe déjà</h3>
        <span className="muted">Importe un fichier (mp3, wav, flac…) : il devient la chanson de l'épisode, entière. Les
          paroles sont reconnues à l'écoute et le tempo mesuré (une minute environ). Tes temps du pseudo-scénario sont
          ceux du fichier ; « 0:25 début » laisse l'intro de côté.</span>
        <label className="row" style={{ alignItems: "center", gap: 8 }}>Chantée à l'image par
          <select value={singer} onChange={(e) => setSinger(e.target.value)} disabled={brought.isPending}>
            <option value="">— choisir —</option>
            {project.cast.map((c) => <option key={c.slug} value={c.slug}>{names[c.slug] ?? c.slug}</option>)}
          </select></label>
        <label className="row" style={{ alignItems: "center", gap: 8 }}>
          <input type="file" accept="audio/*" disabled={!singer || running || brought.isPending}
                 onChange={(e) => { const f = e.target.files?.[0]; if (f) brought.mutate(f); e.target.value = ""; }} />
          {brought.isPending && <span className="muted">écoute de la chanson…</span>}
          {!singer && <span className="muted">choisis d'abord qui la chante (le casting du projet)</span>}
        </label>
      </div>

      {/* 1. the lyrics */}
      <div className="card stack">
        <h3 style={{ margin: 0 }}>1. Les paroles</h3>
        <span className="muted">Le parolier fait chanter les répliques du pseudo-scénario mot pour mot, en une minute au
          plus, et imagine ce qu'on voit sur chaque partie : le metteur en scène s'en sert au découpage.</span>
        <label className="row" style={{ alignItems: "center", gap: 8 }}>Dans l'esprit de
          <select value={reference} onChange={(e) => setReference(e.target.value)} disabled={running} style={{ flex: 1 }}>
            {(refs.data ?? []).map((r) => <option key={r.slug} value={r.slug}>{r.artist} · {r.title} ({r.bpm} BPM)</option>)}
          </select></label>
        {ref && <span className="muted">Son style : {ref.style_tags}</span>}
        {stale && <p className="notice">Le pseudo-scénario a changé depuis ces paroles : réécris-les avant de composer.</p>}
        {hasLyrics && <SongText song={m!.song!} names={names} open={!versions.length}
                                summary={`${lines} lignes chantées · environ ${duration(songSeconds)} · ${m!.song!.bpm} BPM`} />}
        <div className="row">
          <button className={next === "lyrics" ? "primary" : ""} disabled={!reference || running || lyrics.isPending}
                  onClick={() => (!hasLyrics || confirm("Le parolier réécrit toute la chanson. Les versions déjà composées "
                    + "restent, sur les anciennes paroles. Continuer ?")) && lyrics.mutate()}>
            {hasLyrics ? "Réécrire les paroles" : "Écrire les paroles"}</button>
          <span className="muted">une à deux minutes</span>
        </div>
      </div>

      {/* 2. the composers */}
      <div className="card stack">
        <h3 style={{ margin: 0 }}>2. Composer</h3>
        {!hasLyrics || stale ? <p className="muted">D'abord les paroles (1).</p> : (
          <>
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
              <button className={next === "compose" ? "primary" : ""} disabled={!count || running || compose.isPending}
                      onClick={() => compose.mutate()}>
                Composer {count} version{count > 1 ? "s" : ""}</button>
              <span className="muted">une à deux minutes par version, chacune à son tour sur la carte graphique</span>
            </div>
          </>
        )}
      </div>

      {/* 3. listen, rate, choose */}
      <div className="card stack">
        <div className="row" style={{ alignItems: "center" }}>
          <h3 style={{ margin: 0 }}>3. Écouter et choisir</h3>
          <span className="spacer" />
          {versions.length > 1 && (
            <label className="row muted" style={{ gap: 6 }}>
              <input type="checkbox" style={{ width: "auto" }} checked={byRating}
                     onChange={(e) => { remember("music-sort", e.target.checked ? "note" : ""); setByRating(e.target.checked); }} />
              les mieux notées d'abord</label>)}
        </div>
        {!versions.length ? <p className="muted">Pas encore de version (2).</p> : (
          <table>
            <thead><tr><th>Version</th><th>Compositeur</th><th>Écouter</th><th className="num">Durée</th>
              <th className="num" title="Part des paroles que Whisper comprend">Paroles</th><th>Ta note</th><th /><th /></tr></thead>
            <tbody>{versions.map((v) => <VersionRow key={v.name} v={v} chosen={m!.chosen === v.name} stars={stars(v.name)}
                                                     onChoose={() => choose.mutate(v.name)} busy={choose.isPending}
                                                     onUnchoose={() => choose.mutate("")}
                                                     extra={extra(v.name, v.key, `version ${v.n}`)} />)}</tbody>
          </table>
        )}
      </div>

      {m && <OldTests project={project} m={m} names={names} stars={stars} running={running} set={set} extra={extra} />}
    </div>
  );
}

// The lyrics as the lyricist wrote them: each part, who sings what, and what we see
function SongText({ song, names, open, summary }: {
  song: NonNullable<ProjectMusic["song"]>; names: Record<string, string>; open: boolean; summary: string;
}) {
  return (
    <details open={open}>
      <summary>Les paroles : {summary}</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        {song.sections.map((s, i) => (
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
  );
}

// Download a song, or start a new project with it
function SongActions({ file, download, onProject, busy, pending }: {
  file: string; download: string; onProject: () => void; busy: boolean; pending: boolean;
}) {
  return (
    <span className="muted" style={{ whiteSpace: "nowrap" }}>
      <a href={`/media/${file}`} download={download} title="Télécharger la chanson (FLAC)">télécharger</a>
      {" · "}
      <button className="link" disabled={busy} onClick={onProject}
              title="Un nouveau projet avec cette chanson déjà choisie (le pseudo-scénario, le casting et la bible de ce projet, sans les plans)">
        {pending ? "création… (une minute)" : "nouveau projet"}</button>
    </span>
  );
}

function VersionRow({ v, chosen, stars, onChoose, onUnchoose, busy, extra }: {
  v: SongVersion; chosen: boolean; stars: React.ReactNode; onChoose: () => void; onUnchoose: () => void; busy: boolean;
  extra: React.ReactNode;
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
      <td style={{ whiteSpace: "nowrap" }}>{chosen
        ? <><span className="badge badge-ok">✓ choisie</span>{" "}
            <button className="link" disabled={busy} onClick={onUnchoose} title="Ne plus la choisir">retirer</button></>
        : <button disabled={busy} onClick={onChoose}>Choisir</button>}</td>
      <td>{extra}</td>
    </tr>
  );
}

// The bench's tests, folded: other composers on the same lyrics (one can still become a version) and the voice
// conversions tried on some versions (rejected, 17 Dec 2026)
function OldTests({ project, m, names, stars, running, set, extra }: {
  project: Project; m: ProjectMusic; names: Record<string, string>; stars: (name: string) => React.ReactNode;
  running: boolean; set: (m: ProjectMusic) => void; extra: (name: string, key: string, label: string) => React.ReactNode;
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
            <th>Ta note</th><th /><th /></tr></thead>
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
              <td>{extra(t.name, t.key, `${composerOf(t.model)}, tirage ${t.seed}`)}</td>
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
