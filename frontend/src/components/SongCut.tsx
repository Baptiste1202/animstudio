// Music mode, step Découpage: the chosen song cut into moments, one shot each, as the director hears it. One
// button does the next thing to do: create the shots, update those the song no longer fits (the others keep
// everything made), or go on to the scenes. Each moment is heard alone (▶); the cut is changed by hand behind
// "Modifier le découpage" (saved at once). SongSegment: one moment played alone, in the scene workshop.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Project, Scene, SongMoment } from "../types";

const ENERGY: Record<string, string> = { calme: "calme", moyen: "moyenne", fort: "forte", pic: "pic" };
const MIN_S = 0.5;          // shortest moment the editor makes

const linesOf = (m: SongMoment) => (m.sung ? m.lines ?? [{ singer: m.singer, text: m.text }] : []);

// The shot still made for this moment (same start and sung lines): it is kept when the cut changes, at the
// moment's length (its images still fit)
function shotOf(m: SongMoment, scenes: Scene[]): Scene | undefined {
  const lines = linesOf(m).map((x) => x.text);
  return scenes.find((s) => Math.abs(s.start_s - m.start) < 0.06
    && s.dialogues.length === lines.length && s.dialogues.every((d, i) => d.line === lines[i]));
}

// One moment of the chosen song, played alone (step Scènes: the music of the shot)
export function SongSegment({ project, start, end }: { project: Project; start: number; end: number }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [on, setOn] = useState(false);
  const [at, setAt] = useState(start);
  if (!project.music_chosen) return null;
  const toggle = () => {
    const a = audio.current;
    if (!a) return;
    if (on) { a.pause(); return; }
    a.currentTime = start;
    setOn(true);
    void a.play();
  };
  const fmt = (s: number) => s.toFixed(1).replace(".", ",");
  return (
    <span className="row" style={{ alignItems: "center", gap: 8 }}>
      <audio ref={audio} preload="none" src={`/media/projects/${project.id}/musique/${project.music_chosen}`}
             onTimeUpdate={(e) => { setAt(e.currentTarget.currentTime);
                                    if (e.currentTarget.currentTime >= end) e.currentTarget.pause(); }}
             onPause={() => { setOn(false); setAt(start); }} />
      <button onClick={toggle} title="Le moment de la chanson sur lequel ce plan est monté">
        {on ? "■ Arrêter" : "▶ Écouter le moment"}</button>
      <progress value={Math.max(0, at - start)} max={end - start} style={{ width: 120 }} />
      <span className="muted">{fmt(start)}–{fmt(end)} s de la chanson</span>
    </span>
  );
}

export default function SongCut({ project, openScene, goTo }: {
  project: Project; openScene: (sceneId: string) => void; goTo: (step: number) => void;
}) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const cast = new Set(project.cast.map((m) => m.slug));
  // a singer outside the cast (the lyricist's chorus, "Gang") is a voice off: nobody sings it on screen
  const name = (slug: string) => (cast.has(slug) ? chars.data?.find((c) => c.slug === slug)?.name ?? slug
                                                 : `${slug === "choeur" ? "Chœur" : slug} (voix off)`);
  const key = ["music-listen", project.id, project.music_chosen];
  const heard = useQuery({ queryKey: key, queryFn: () => api.listenMusic(project.id), enabled: !!project.music_chosen });
  const moments = heard.data?.moments ?? [];
  const starts = moments.map((m) => m.start);
  const total = moments.length ? moments[moments.length - 1].end : 0;
  const [editing, setEditing] = useState(false);

  // a change of the cut is saved at once: the shots it no longer fits show "à réécrire" until the update
  const recut = useMutation({
    mutationFn: (cuts: number[] | null) => api.saveCuts(project.id, cuts && [...cuts].sort((a, b) => a - b)),
    onSuccess: (out) => qc.setQueryData(key, out),
  });

  // one player for every moment: it plays [start, end] and stops
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState<number | null>(null);
  const stopAt = useRef(0);
  const play = (i: number) => {
    const a = audio.current;
    if (!a) return;
    if (playing === i) { a.pause(); setPlaying(null); return; }
    a.currentTime = moments[i].start;
    stopAt.current = moments[i].end;
    setPlaying(i);
    void a.play();
  };

  // an agent already working on the project (started from here before leaving the page, or elsewhere): the shots
  // show once it is done
  const agent = useQuery({ queryKey: ["storyBusy", project.id], queryFn: () => api.storyBusy(project.id),
                           refetchInterval: 3000 });
  const working = agent.data?.step ?? null;
  const wasWorking = useRef<string | null>(null);
  useEffect(() => {
    if (wasWorking.current && !working) qc.invalidateQueries({ queryKey: ["project", project.id] });
    wasWorking.current = working;
  }, [working, project.id, qc]);

  const scenes = project.scenes;
  const kept = moments.filter((m) => shotOf(m, scenes)).length;
  const toWrite = scenes.length ? moments.length - kept : moments.length;
  // the shots made (all of them, or only those the song no longer fits); the others keep everything made
  const shots = useMutation({
    mutationFn: (all: boolean) => api.storyRun(project.id, "breakdown",
      { confirmed: true, replace: scenes.length > 0, keep_unchanged: scenes.length > 0 && !all }),
    onSuccess: (r) => { qc.setQueryData(["project", project.id], r.project); setEditing(false); },
  });

  if (!project.music_chosen) {
    return (
      <div className="card stack">
        <p>Choisis d'abord la chanson de l'épisode : le clip est découpé sur elle.</p>
        <div className="row"><button className="primary" onClick={() => goTo(6)}>Aller à l'étape Chanson</button></div>
      </div>
    );
  }
  const busy = shots.isPending || recut.isPending || !!working;
  return (
    <div className="card stack">
      <audio ref={audio} preload="auto" src={`/media/projects/${project.id}/musique/${project.music_chosen}`}
             onTimeUpdate={(e) => { if (playing !== null && e.currentTarget.currentTime >= stopAt.current) {
               e.currentTarget.pause(); setPlaying(null); } }}
             onPause={() => setPlaying(null)} />
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
        <h3 style={{ margin: 0 }}>Le clip sur la chanson</h3>
        <span className="muted">{project.music_chosen.replace("proposition_", "version ").replace(/\.\w+$/, "")}
          {" "}· {Math.round(total)} s · {moments.length} moments, un plan chacun</span>
        <button className="link" onClick={() => goTo(6)}>changer de chanson</button>
      </div>
      <p className="muted" style={{ margin: 0 }}>Écoute chaque moment avec ▶. Le metteur en scène écrit le plan de chaque
        moment d'après ce qu'on y entend et l'image prévue : la tienne si ton pseudo-scénario donne des temps de la
        chanson (« 0:19 Léna se lève… »), sinon celle du parolier. Une ligne « 0:25 début » le fait commencer à 0:25 (l'intro
        laissée de côté), « 1:25 fin » l'arrête à 1:25, chaque fois sur la mesure la plus proche. Les coupes tombent sur les mesures de la musique.</p>

      {/* the one thing to do next */}
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
        {!scenes.length ? (
          <button className="primary" disabled={busy || !moments.length} onClick={() => shots.mutate(false)}>
            Créer les {moments.length} plans</button>
        ) : toWrite > 0 || scenes.length > kept ? (
          <button className="primary" disabled={busy} onClick={() => shots.mutate(false)}
                  title="Les plans marqués « à réécrire » sont réécrits ; les autres gardent tout ce qui est fait. Les images des plans réécrits restent dans les versions des nouveaux.">
            Mettre à jour les plans : {toWrite > 0 ? `${toWrite} à réécrire, ${kept} gardés`
                                                   : `${scenes.length - kept} en trop à retirer`}</button>
        ) : (
          <button className="primary" onClick={() => goTo(5)}>Les {scenes.length} plans suivent la chanson : passer aux scènes →</button>
        )}
        {(shots.isPending || working === "découpage") && <span className="muted">Le metteur en scène écrit les plans… (une à trois minutes)</span>}
        {working && working !== "découpage" && <span className="muted">Un agent travaille sur ce projet ({working}) : attends qu'il finisse.</span>}
        <span className="spacer" />
        <button className="link" disabled={busy} onClick={() => setEditing(!editing)}>
          {editing ? "Terminer les modifications" : "Modifier le découpage"}</button>
        {scenes.length > 0 && !editing && (
          <button className="link" disabled={busy}
                  onClick={() => confirm(`Le metteur en scène réécrit les ${moments.length} plans, même ceux qui suivent la chanson. `
                    + "Les images déjà faites restent dans les versions des nouveaux plans. Continuer ?") && shots.mutate(true)}>
            tout réécrire</button>)}
      </div>
      {editing && (
        <p className="notice" style={{ margin: 0 }}>Change l'heure de début d'un moment, coupe-le en deux ou fusionne-le avec le
          suivant : c'est enregistré tout de suite, et les plans qui ne suivent plus sont marqués « à réécrire ».
          {heard.data?.manual && <>{" "}<button className="link" disabled={busy}
            onClick={() => confirm("Revenir au découpage automatique de la chanson ?") && recut.mutate(null)}>
            Revenir au découpage automatique</button></>}</p>)}
      {heard.isLoading && <p className="muted">Écoute de la chanson… (jusqu'à une minute la première fois)</p>}
      {[heard.error, recut.error, shots.error].filter(Boolean).map((e, i) => <p key={i} className="error">{e!.message}</p>)}

      <table>
        <thead><tr><th /><th className="num">Début</th><th className="num">Durée</th><th>Chanté</th><th>Musique</th>
          <th title="Ton indication du pseudo-scénario minutée sur la chanson (« 0:19 … ») quand il y en a une, sinon l'image prévue par le parolier">Image prévue</th><th>Le plan</th>{editing && <th />}</tr></thead>
        <tbody>{moments.map((m, i) => {
          const shot = shotOf(m, scenes);
          return (
            <tr key={`${m.start}-${i}`} style={playing === i ? { background: "var(--accent-soft)" } : undefined}>
              <td><button className="link" onClick={() => play(i)} title="Écouter ce moment seul">
                {playing === i ? "■" : "▶"} {i + 1}</button></td>
              <td className="num">{editing && i > 0 ? (
                <input type="number" step={0.1} style={{ width: 72 }} defaultValue={m.start.toFixed(1)} key={m.start}
                       disabled={busy} title="Déplace la coupure entre ce moment et le précédent"
                       onBlur={(e) => {
                         const v = Math.min(Math.max(Number(e.target.value), starts[i - 1] + MIN_S), (starts[i + 1] ?? total) - MIN_S);
                         if (Number.isFinite(v) && Math.abs(v - m.start) >= 0.05)
                           recut.mutate(starts.map((x, j) => (j === i ? Math.round(v * 100) / 100 : x)));
                       }} />) : `${m.start.toFixed(1)} s`}</td>
              <td className="num">{m.duration.toFixed(1)} s</td>
              <td>{m.again && <span className="badge" title="Le compositeur chante cette ligne une deuxième fois">reprise</span>}
                {m.sung
                  ? linesOf(m).map((x, j) => <div key={j}><span className="muted">{name(x.singer)} :</span> {x.text}</div>)
                  : <span className="muted">sans paroles{m.kind && ` (${m.kind})`}</span>}</td>
              <td><span className={`badge ${m.energy === "pic" || m.burst ? "badge-warn" : ""}`}>
                {ENERGY[m.energy]}{m.rise && `, ${m.rise}`}{m.burst && ", explosion"}</span></td>
              <td>{m.direction ? <span><span className="badge">auteur</span> {m.direction}</span>
                               : <span className="muted">{m.picture}</span>}</td>
              <td>{shot ? (
                <span>
                  <button className="link" onClick={() => openScene(shot.id)} title="Ouvrir ce plan (étape Scènes)">
                    plan {shot.order + 1}{shot.validated ? " ✓" : ""}</button>
                  {" "}{shot.summary}
                  {shot.on_beat && <span className="badge" style={{ marginLeft: 6 }}>en rythme</span>}
                  {Math.abs(shot.duration_s - m.duration) >= 0.06 && <span className="muted"> (sa durée suivra)</span>}
                </span>) : scenes.length ? <span className="badge badge-warn">à réécrire</span>
                                         : <span className="muted">à créer</span>}</td>
              {editing && (
                <td style={{ whiteSpace: "nowrap" }}>
                  <button className="link" disabled={busy || m.duration < 2 * MIN_S}
                          title="Deux plans au lieu d'un, coupés au milieu (déplace ensuite la coupure)"
                          onClick={() => recut.mutate([...starts, Math.round((m.start + m.end) * 50) / 100])}>couper</button>
                  {i + 1 < moments.length && <>{" · "}
                    <button className="link" disabled={busy} title="Un seul plan pour ce moment et le suivant"
                            onClick={() => recut.mutate(starts.filter((_, j) => j !== i + 1))}>fusionner avec le suivant</button></>}
                </td>)}
            </tr>);
        })}</tbody>
      </table>
    </div>
  );
}
