// Music mode: the episode sung on a rock / metal track in the spirit of a reference song. The lyricist turns the
// scenario into a song (every line word for word), ACE-Step composes versions, the author listens and chooses one;
// the clip will then be cut on it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { Project, ProjectMusic } from "../types";

const KIND: Record<string, string> = { intro: "Intro", couplet: "Couplet", "pré-refrain": "Pré-refrain",
  refrain: "Refrain", pont: "Pont", solo: "Solo", break: "Break", outro: "Outro" };

export default function MusicPanel({ project }: { project: Project }) {
  const qc = useQueryClient();
  const refs = useQuery({ queryKey: ["music-references"], queryFn: api.musicReferences });
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const music = useQuery({
    queryKey: ["music", project.id], queryFn: () => api.projectMusic(project.id),
    refetchInterval: (q) => (q.state.data?.status.state === "running" ? 5000 : false),
  });
  const set = (m: ProjectMusic) => qc.setQueryData(["music", project.id], m);
  const [reference, setReference] = useState(project.music_reference ?? "");
  useEffect(() => {
    if (!reference && refs.data?.length) setReference(project.music_reference || refs.data[0].slug);
  }, [refs.data, reference, project.music_reference]);
  const [n, setN] = useState(3);
  const compose = useMutation({ mutationFn: (rewrite: boolean) => api.composeMusic(project.id, reference, n, rewrite), onSuccess: set });
  const choose = useMutation({ mutationFn: (name: string) => api.chooseMusic(project.id, name), onSuccess: set });

  const m = music.data;
  const running = m?.status.state === "running";
  const ref = refs.data?.find((r) => r.slug === reference);
  const names = Object.fromEntries((chars.data ?? []).map((c) => [c.slug, c.name]));

  return (
    <div className="card stack">
      <strong>Musique : l'épisode en chanson</strong>
      <span className="muted">Les répliques sont chantées mot pour mot sur un morceau rock / métal dans l'esprit d'une
        chanson de référence (son style seulement : ni ses paroles, ni sa mélodie, ni sa voix). Le parolier écrit la
        chanson, puis le compositeur en fait plusieurs versions : écoute-les et choisis-en une, le clip sera monté
        dessus. Sans chanson choisie, l'épisode reste parlé.</span>
      <div className="row" style={{ flexWrap: "wrap", alignItems: "center" }}>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>Référence
          <select value={reference} onChange={(e) => setReference(e.target.value)} disabled={running}>
            {(refs.data ?? []).map((r) => <option key={r.slug} value={r.slug}>{r.artist} · {r.title} ({r.bpm} BPM)</option>)}
          </select></label>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>versions
          <input type="number" min={1} max={6} value={n} style={{ width: 56 }} onChange={(e) => setN(Number(e.target.value))} /></label>
        {!m?.song
          ? <button className="primary" disabled={!reference || running || compose.isPending} onClick={() => compose.mutate(false)}>
              Écrire la chanson et la composer</button>
          : <>
              <button className="primary" disabled={!reference || running || compose.isPending} onClick={() => compose.mutate(false)}
                      title={m.lyrics_stale ? "Le parolier réécrit d'abord les paroles sur le pseudo-scénario actuel" : "Mêmes paroles, autres versions"}>
                {m.lyrics_stale ? "Réécrire les paroles et composer" : "Composer d'autres versions"}</button>
              <button disabled={!reference || running || compose.isPending}
                      onClick={() => confirm("Le parolier réécrit la chanson ; les versions déjà faites restent. Continuer ?") && compose.mutate(true)}>
                Réécrire les paroles</button>
            </>}
      </div>
      {m?.lyrics_stale && <p className="notice">Le pseudo-scénario a changé depuis ces paroles : les prochaines versions
        seront composées sur des paroles réécrites à partir du pseudo-scénario actuel.</p>}
      {ref && <span className="muted">{ref.style_tags}</span>}
      {running && <p className="notice">En cours : {m?.status.step || "démarrage"}… (une minute par version, à son tour
        sur la carte graphique)</p>}
      {m?.status.state === "failed" && <p className="error">Échec : {m.status.error}</p>}
      {compose.error && <p className="error">{compose.error.message}</p>}
      {choose.error && <p className="error">{choose.error.message}</p>}

      {(m?.proposals.length ?? 0) > 0 && (
        <div className="stack">
          <strong>Versions</strong>
          {m!.proposals.map((v) => (
            <div key={v.name} className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <span style={{ minWidth: 90 }}>Version {v.n}</span>
              <audio controls preload="none" src={`/media/${v.key}`} style={{ height: 32, flex: 1, minWidth: 260 }} />
              <span className="muted">{Math.round(v.seconds)} s</span>
              {v.first_word_s != null && (
                <span className={`badge ${v.first_word_s <= 3 ? "badge-ok" : ""}`} title="Quand arrive la première parole chantée : dans les 3 premières secondes, elle retient le spectateur">
                  voix à {v.first_word_s.toFixed(1).replace(".", ",")} s</span>)}
              {v.heard_share != null && (
                <span className={`badge ${v.heard_share >= 0.85 ? "badge-ok" : ""}`}
                      title={v.missing?.length ? "Lignes mal comprises par Whisper :\n" + v.missing.join("\n") : "Toutes les lignes sont comprises"}>
                  paroles comprises {Math.round(v.heard_share * 100)} %{v.missing?.length ? ` · ${v.missing.length} ligne(s) à revoir` : ""}</span>)}
              {(v.tries?.length ?? 0) > 1 && (
                <span className="muted" title={"Paroles comprises à chaque composition : " + v.tries!.map((x) => Math.round(x * 100) + " %").join(", ")}>
                  meilleure de {v.tries!.length} compositions</span>)}
              {m!.chosen === v.name
                ? <><span className="badge badge-ok">✓ chanson de l'épisode</span>
                    <button className="link" onClick={() => choose.mutate("")}>retirer</button></>
                : <button disabled={choose.isPending} onClick={() => choose.mutate(v.name)}>Choisir cette chanson</button>}
            </div>
          ))}
        </div>
      )}

      {m?.song && (
        <details>
          <summary>Paroles et mise en scène ({m.song.sections.length} parties, {m.song.bpm} BPM)</summary>
          <div className="stack" style={{ marginTop: 8 }}>
            {m.song.sections.map((s, i) => (
              <div key={i}>
                <strong>{KIND[s.kind] ?? s.kind}</strong> <span className="muted">· {s.bars} mesures</span>
                {s.lines.length
                  ? s.lines.map((l, j) => <div key={j}><span className="muted">{names[l.singer] ?? l.singer} :</span> {l.text}</div>)
                  : <div className="muted">instrumental</div>}
                {s.picture && <div className="muted">à l'image : {s.picture}</div>}
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
