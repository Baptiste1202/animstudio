// Music mode, step Découpage: the chosen song cut into moments, one shot each, as the director hears it. The
// author listens to each moment alone, and can cut it again by hand (move a cut, split a moment, merge two):
// validated, the shots of the moments that changed are written again, the others keep their images and videos.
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

export default function SongCut({ project, create, openScene }: {
  project: Project; create?: React.ReactNode; openScene?: (sceneId: string) => void;
}) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const cast = new Set(project.cast.map((m) => m.slug));
  // a singer outside the cast (the lyricist's chorus, "Gang") is a voice off: nobody sings it on screen
  const name = (slug: string) => (cast.has(slug) ? chars.data?.find((c) => c.slug === slug)?.name ?? slug
                                                 : `${slug === "choeur" ? "Chœur" : slug} (voix off)`);
  const saved = useQuery({ queryKey: ["music-listen", project.id, project.music_chosen],
                           queryFn: () => api.listenMusic(project.id), enabled: !!project.music_chosen });
  // the cut being edited (start time of each moment), null when the saved one is shown
  const [draft, setDraft] = useState<number[] | null>(null);
  useEffect(() => setDraft(null), [project.music_chosen]);
  const preview = useQuery({ queryKey: ["music-cut-preview", project.id, draft], enabled: draft !== null,
                             queryFn: () => api.previewCuts(project.id, draft), placeholderData: (p) => p });
  const shown = (draft !== null ? preview.data : saved.data)?.moments ?? [];
  const starts = shown.map((m) => m.start);
  const total = shown.length ? shown[shown.length - 1].end : 0;
  const edit = (next: number[]) => setDraft([...next].sort((a, b) => a - b));

  // one player for every moment: it plays [start, end] and stops
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState<number | null>(null);
  const stopAt = useRef(0);
  const play = (i: number) => {
    const a = audio.current;
    if (!a) return;
    if (playing === i) { a.pause(); setPlaying(null); return; }
    a.currentTime = shown[i].start;
    stopAt.current = shown[i].end;
    setPlaying(i);
    void a.play();
  };

  const scenes = project.scenes;
  const kept = shown.filter((m) => shotOf(m, scenes)).length;
  const validate = useMutation({
    mutationFn: async (cuts: number[] | null) => {
      const redo = scenes.length ? shown.length - kept : 0;
      if (scenes.length && !confirm(redo
        ? `${redo} plan${redo > 1 ? "s" : ""} sur ${shown.length} change${redo > 1 ? "nt" : ""} : le metteur en scène les réécrit `
          + `(leurs images passent dans les versions des nouveaux plans au même moment) ; les ${kept} autres restent tels quels. Continuer ?`
        : "Aucun plan ne change. Enregistrer ce découpage ?")) return null;
      const out = await api.saveCuts(project.id, cuts);
      if (scenes.length && redo) {
        const r = await api.storyRun(project.id, "breakdown", { confirmed: true, replace: true, keep_unchanged: true });
        qc.setQueryData(["project", project.id], r.project);
      }
      return out;
    },
    onSuccess: (out) => {
      if (!out) return;
      qc.setQueryData(["music-listen", project.id, project.music_chosen], out);
      setDraft(null);
    },
  });

  // the moments heard again differently (a line found sung a second time): only their shots are written again
  const stale = scenes.length && draft === null ? shown.length - kept : 0;
  const touched = useMutation({
    mutationFn: async () => {
      if (!confirm(`${stale} plan${stale > 1 ? "s" : ""} ne correspond${stale > 1 ? "ent" : ""} plus à la chanson : le `
        + `metteur en scène les réécrit ; leurs images passent dans les versions des nouveaux plans au même moment de la chanson. Les ${kept} autres restent tels quels. Continuer ?`)) return null;
      return api.storyRun(project.id, "breakdown", { confirmed: true, replace: true, keep_unchanged: true });
    },
    onSuccess: (r) => { if (r) qc.setQueryData(["project", project.id], r.project); },
  });

  if (!project.music_chosen) return null;
  return (
    <div className="stack">
      <audio ref={audio} preload="auto" src={`/media/projects/${project.id}/musique/${project.music_chosen}`}
             onTimeUpdate={(e) => { if (playing !== null && e.currentTarget.currentTime >= stopAt.current) {
               e.currentTarget.pause(); setPlaying(null); } }}
             onPause={() => setPlaying(null)} />
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
        <strong>Les {shown.length} moments de la chanson</strong>
        <span className="muted">
          {draft !== null ? "découpage modifié, pas encore validé" : saved.data?.manual ? "découpés à la main" : "découpés automatiquement"}
          {" "}· un plan chacun</span>
        <span className="spacer" />
        {draft !== null ? (
          <>
            <button onClick={() => setDraft(null)} disabled={validate.isPending}>Annuler</button>
            <button className="primary" disabled={validate.isPending || preview.isFetching} onClick={() => validate.mutate(draft)}>
              {validate.isPending ? "Le metteur en scène réécrit les plans… (une à trois minutes)"
                : scenes.length ? "Valider ce découpage et refaire les plans touchés" : "Valider ce découpage"}</button>
          </>
        ) : saved.data?.manual && (
          <button className="link" disabled={validate.isPending} onClick={() => validate.mutate(null)}>
            revenir au découpage automatique</button>
        )}
      </div>
      {(saved.error || preview.error || validate.error) && (
        <p className="error">{(saved.error ?? preview.error ?? validate.error)!.message}</p>)}
      <table>
        <thead><tr><th /><th className="num">Début</th><th className="num">Durée</th><th>Chanté</th><th>Musique</th>
          <th>Image prévue par le parolier</th>{scenes.length > 0 && <th>Le plan</th>}<th /></tr></thead>
        <tbody>{shown.map((m, i) => {
          const shot = shotOf(m, scenes);
          return (
            <tr key={`${m.start}-${i}`} style={playing === i ? { background: "var(--accent-soft)" } : undefined}>
              <td><button className="link" onClick={() => play(i)} title="Écouter ce moment seul">
                {playing === i ? "■" : "▶"} {i + 1}</button></td>
              <td className="num">{i === 0 ? "0,0 s" : (
                <input type="number" step={0.1} style={{ width: 72 }} defaultValue={m.start.toFixed(1)} key={m.start}
                       title="Déplace la coupure entre ce moment et le précédent"
                       onBlur={(e) => {
                         const v = Math.min(Math.max(Number(e.target.value), starts[i - 1] + MIN_S), (starts[i + 1] ?? total) - MIN_S);
                         if (Number.isFinite(v) && Math.abs(v - m.start) >= 0.05) edit(starts.map((x, j) => (j === i ? Math.round(v * 100) / 100 : x)));
                       }} />)}</td>
              <td className="num">{m.duration.toFixed(1)} s</td>
              <td>{m.again && <span className="badge" title="Le compositeur chante cette ligne une deuxième fois (entendue par Whisper dans ce passage)">reprise</span>}
                {m.sung
                ? linesOf(m).map((x, j) => <div key={j}><span className="muted">{name(x.singer)} :</span> {x.text}</div>)
                : <span className="muted">sans paroles{m.kind && ` (${m.kind})`}</span>}</td>
              <td><span className={`badge ${m.energy === "pic" || m.burst ? "badge-warn" : ""}`}>
                {ENERGY[m.energy]}{m.rise && `, ${m.rise}`}{m.burst && ", explosion"}</span></td>
              <td className="muted">{m.picture}</td>
              {scenes.length > 0 && <td>{shot ? <span>
                  <button className="link" onClick={() => openScene?.(shot.id)} title="Ouvrir ce plan dans l'atelier (étape Scènes)">
                    plan {shot.order + 1}{shot.validated ? " ✓" : ""}</button>
                  {Math.abs(shot.duration_s - m.duration) >= 0.06 && <span className="muted"> (gardé, durée ajustée)</span>}
                  {" "}{shot.summary}
                  {shot.on_beat && <span className="badge" style={{ marginLeft: 6 }}>en rythme</span>}</span>
                                                : <span className="badge badge-warn">à refaire</span>}</td>}
              <td style={{ whiteSpace: "nowrap" }}>
                <button className="link" disabled={m.duration < 2 * MIN_S} title="Couper ce moment en deux plans, au milieu (déplace ensuite la coupure)"
                        onClick={() => edit([...starts, Math.round((m.start + m.end) * 50) / 100])}>couper</button>
                {i + 1 < shown.length && <>{" · "}
                  <button className="link" title="Un seul plan pour ce moment et le suivant"
                          onClick={() => edit(starts.filter((_, j) => j !== i + 1))}>fusionner avec le suivant</button></>}
              </td>
            </tr>);
        })}</tbody>
      </table>
      {stale > 0 && (
        <div className="row" style={{ alignItems: "center" }}>
          <button className="primary" disabled={touched.isPending} onClick={() => touched.mutate()}>
            {touched.isPending ? "Le metteur en scène réécrit les plans… (une à trois minutes)"
              : `Refaire les ${stale} plan${stale > 1 ? "s" : ""} qui ne correspond${stale > 1 ? "ent" : ""} plus`}</button>
          <span className="muted">les plans marqués « à refaire » ; les autres gardent leurs images et vidéos</span>
          {touched.error && <span className="error">{touched.error.message}</span>}
        </div>)}
      {create && (draft === null
        ? <div className="row" style={{ alignItems: "center" }}>{create}
            <span className="muted">un plan par moment ; le metteur en scène écrit chacun d'après ce qu'on y entend et l'image
              prévue par le parolier</span></div>
        : <p className="muted">Valide ou annule d'abord ce découpage, puis crée les scènes.</p>)}
    </div>
  );
}
