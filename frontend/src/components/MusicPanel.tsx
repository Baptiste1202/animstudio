// Music mode: the episode sung on a rock / metal track in the spirit of a reference song. The lyricist turns the
// scenario into a song (every line word for word), HeartMuLa composes versions, the author listens and chooses one;
// the clip will then be cut on it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { remember } from "../prefs";
import type { Project, ProjectMusic } from "../types";

// Composer models and voice converters tried on the bench (scripts/music_bench.py), 16 Dec 2026
const MODEL: Record<string, string> = { turbo: "ACE-Step turbo 2B, 8 étapes (compositeur de l'application jusqu'au 17 déc.)",
  xl_turbo: "ACE-Step XL turbo 4B, 8 étapes", xl_sft: "ACE-Step XL SFT 4B, 50 étapes (plus lent)",
  heartmula: "HeartMuLa 3B (licence Apache)", heartmula_rl: "HeartMuLa 3B RL (janvier 2026, suit mieux le style)",
  heartmula_rl3b: "HeartMuLa 3B RL (compositeur de l'application)", levo: "LeVo 2 medium (Tencent)" };
const CONVERTER: Record<string, string> = { seedvc: "Seed-VC", ying: "YingMusic-SVC", vevo2: "Vevo2",
  rvc: "RVC (modèle entraîné sur la voix du personnage)" };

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
  // the composers ticked for the next versions (all of the top ones by default), remembered in this browser
  const [models, setModels] = useState<string[]>(() => remember("music-composers").split(",").filter(Boolean));
  const compose = useMutation({ mutationFn: (rewrite: boolean) => api.composeMusic(project.id, reference, n, rewrite, ticked),
                                onSuccess: set });
  const choose = useMutation({ mutationFn: (name: string) => api.chooseMusic(project.id, name), onSuccess: set });
  const adopt = useMutation({ mutationFn: (name: string) => api.adoptMusic(project.id, name), onSuccess: set });
  const [versionsOpen, setVersionsOpen] = useState(() => remember("music-versions-open") !== "0");
  useEffect(() => { remember("music-versions-open", versionsOpen ? "1" : "0"); }, [versionsOpen]);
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
  // Everything the author rated, best first: what to keep and what to drop
  const rated = [
    ...(m?.proposals ?? []).flatMap((v) => [
      { name: v.name, key: v.key, label: `Version ${v.n}` },
      ...(v.voices ?? []).map((x) => ({ name: x.key.split("/").pop()!, key: x.key,
                                        label: `Version ${v.n} · voix ${CONVERTER[x.converter] ?? x.converter}` }))]),
    ...(m?.trials ?? []).map((t) => ({ name: t.name, key: t.key, label: `${MODEL[t.model] ?? t.model} · tirage ${t.seed}`
      + (t.timbre ? ` · voix de ${names[t.timbre] ?? t.timbre}` : "")
      + (t.tags && !t.model.startsWith("turbo") && !t.model.startsWith("xl") ? ` · ${t.tags.split(",")[0]}` : "") })),
  ].filter((x) => notes[x.name] != null).sort((a, b) => notes[b.name] - notes[a.name]);

  return (
    <div className="card stack">
      <strong>Musique : l'épisode en chanson</strong>
      <span className="muted">Les répliques sont chantées mot pour mot sur un morceau rock / métal dans l'esprit d'une
        chanson de référence (son style seulement : ni ses paroles, ni sa mélodie, ni sa voix). Le parolier écrit la
        chanson (une minute au plus), puis chaque compositeur coché en fait plusieurs versions : écoute-les, note-les
        et choisis-en une, le clip sera monté dessus.</span>
      <div className="row" style={{ flexWrap: "wrap", alignItems: "center" }}>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>Référence
          <select value={reference} onChange={(e) => setReference(e.target.value)} disabled={running}>
            {(refs.data ?? []).map((r) => <option key={r.slug} value={r.slug}>{r.artist} · {r.title} ({r.bpm} BPM)</option>)}
          </select></label>
        <span>Compositeurs :</span>
        {offered.map((o) => (
          <label key={o.id} className="row" style={{ gap: 4 }}>
            <input type="checkbox" style={{ width: "auto" }} checked={ticked.includes(o.id)} disabled={running}
                   onChange={(e) => tick(o.id, e.target.checked)} />{o.name}</label>))}
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>versions chacun
          <input type="number" min={1} max={6} value={n} style={{ width: 56 }} onChange={(e) => setN(Number(e.target.value))} /></label>
        {!m?.song
          ? <button className="primary" disabled={!reference || !ticked.length || running || compose.isPending} onClick={() => compose.mutate(false)}>
              Écrire la chanson et la composer</button>
          : <>
              <button className="primary" disabled={!reference || !ticked.length || running || compose.isPending} onClick={() => compose.mutate(false)}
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
      {running && <p className="notice">En cours : {m?.status.step || "démarrage"}… (une à deux minutes par version, à son
        tour sur la carte graphique)</p>}
      {m?.status.state === "failed" && <p className="error">Échec : {m.status.error}</p>}
      {compose.error && <p className="error">{compose.error.message}</p>}
      {choose.error && <p className="error">{choose.error.message}</p>}
      {adopt.error && <p className="error">{adopt.error.message}</p>}

      {rated.length > 0 && (
        <details className="stack" open>
          <summary><strong>Classement</strong> <span className="muted">({rated.length} notée{rated.length > 1 ? "s" : ""},
            de la meilleure à la pire)</span></summary>
          {rated.map((x) => (
            <div key={x.name} className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <span style={{ minWidth: 120 }}>{stars(x.name)}</span>
              <span style={{ minWidth: 260 }}>{x.label}</span>
              <audio controls preload="none" src={`/media/${x.key}`} style={{ height: 32, flex: 1, minWidth: 260 }} />
            </div>))}
        </details>
      )}

      {(m?.proposals.length ?? 0) > 0 && (
        <details className="stack" open={versionsOpen} onToggle={(e) => setVersionsOpen((e.target as HTMLDetailsElement).open)}>
          <summary><strong>Versions</strong> <span className="muted">({m!.proposals.length})</span></summary>
          {m!.proposals.map((v) => (
            <div key={v.name} className="stack" style={{ gap: 4, borderTop: "1px solid var(--border, #ddd)", paddingTop: 6 }}>
            <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <span style={{ minWidth: 200 }} title={v.model ? MODEL[v.model] ?? v.model : ""}>Version {v.n}
                {v.model && <span className="muted"> · {offered.find((o) => o.id === v.model)?.name
                  ?? (v.model.startsWith("heartmula") ? "HeartMuLa" : "ACE-Step turbo")}</span>}</span>
              {v.lyrics_set && <span className="badge" title="Les paroles changent quand le pseudo-scénario change ou que le parolier les réécrit : même lettre, mêmes paroles">paroles {v.lyrics_set}</span>}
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
                : <>
                    <button disabled={choose.isPending} onClick={() => choose.mutate(v.name)}>Choisir cette chanson</button>
                  </>}
              {stars(v.name)}
            </div>
            {v.test && <span className="muted">Testé : {v.test}</span>}
            {(v.voices?.length ?? 0) > 0 && (
              <details style={{ paddingLeft: 90 }}><summary className="muted">essais de voix des personnages ({v.voices!.length})</summary>
            {v.voices!.map((x) => (
              <div key={x.key} className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
                <span style={{ minWidth: 200 }} title="Le chant est séparé de l'orchestre, chaque ligne est rechantée avec la voix de son personnage (ses vrais échantillons de voix), puis remixée">
                  voix des personnages · {CONVERTER[x.converter] ?? x.converter}</span>
                <audio controls preload="none" src={`/media/${x.key}`} style={{ height: 32, flex: 1, minWidth: 260 }} />
                {stars(x.key.split("/").pop()!)}
              </div>))}
              </details>)}
            {v.lyrics && (
              <details style={{ paddingLeft: 90 }}><summary className="muted">paroles {v.lyrics_set} envoyées au compositeur</summary>
                <pre style={{ whiteSpace: "pre-wrap", margin: 0 }}>{v.lyrics}</pre></details>)}
            </div>
          ))}
        </details>
      )}

      {m?.chosen && <Listening projectId={project.id} chosen={m.chosen} names={names} />}
      {m?.chosen && project.mode === "musique" && (
        <p className="notice">Chanson choisie. Étape suivante : <Link to="?etape=4">Découpage</Link>, où tu la réécoutes
          avant de lancer le découpage du clip.</p>)}

      {(m?.trials?.length ?? 0) > 0 && (
        <div className="stack">
          <strong>Essais d'autres modèles de compositeur</strong>
          <span className="muted">Mêmes paroles et même style, composées par des modèles plus gros qui ne sont pas encore dans
            l'application ; coupées comme les versions. Écoute-les pour comparer le son et la diction.</span>
          {m!.trials!.map((t) => (
            <div key={t.name} className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <span style={{ minWidth: 260 }}>{MODEL[t.model] ?? t.model} · tirage {t.seed}
                {t.cfg != null && t.model === "xl_sft" && <span className="muted"> · CFG {t.cfg}{t.shift != null && t.shift !== 3 ? ` · shift ${t.shift}` : ""}</span>}
                {t.timbre && <span title="Le compositeur chante directement avec le timbre de ses vrais extraits de voix (30 s au plus), sans séparation ni conversion">
                  {" "}· voix de référence : <strong>{names[t.timbre] ?? t.timbre}</strong></span>}
                {t.tags && !t.model.startsWith("turbo") && !t.model.startsWith("xl") &&
                  <span className="muted"> · style demandé : {t.tags}</span>}</span>
              {t.lyrics_set && <span className="badge">paroles {t.lyrics_set}</span>}
              <audio controls preload="none" src={`/media/${t.key}`} style={{ height: 32, flex: 1, minWidth: 260 }} />
              <span className="muted">{Math.round(t.seconds)} s · {Math.round(t.compute_s)} s de calcul</span>
              {t.first_word_s != null && <span className={`badge ${t.first_word_s <= 3 ? "badge-ok" : ""}`}>voix à {t.first_word_s.toFixed(1).replace(".", ",")} s</span>}
              <span className={`badge ${t.heard_share >= 0.85 ? "badge-ok" : ""}`}
                    title={t.missing.length ? "Lignes mal comprises par Whisper :\n" + t.missing.join("\n") : "Toutes les lignes sont comprises"}>
                paroles comprises {Math.round(t.heard_share * 100)} %</span>
              {stars(t.name)}
              {t.adopted
                ? <span className="muted">{m!.chosen === t.adopted ? "✓ chanson de l'épisode" : "devenue une version"}
                    {" "}({t.adopted.replace("proposition_", "version ").replace(".flac", "")})</span>
                : <button disabled={adopt.isPending || running} onClick={() => adopt.mutate(t.name)}
                          title="Cet essai devient une version de la chanson (ses lignes sont placées, une minute environ) et la chanson de l'épisode">
                    {adopt.isPending && adopt.variables === t.name ? "Placement des lignes…" : "Choisir cette chanson"}</button>}
            </div>))}
        </div>
      )}

      {rate.error && <p className="error">{rate.error.message}</p>}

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

// The chosen version as the director hears it before cutting the clip: each moment, sung or not, and the energy
function Listening({ projectId, chosen, names }: { projectId: string; chosen: string; names: Record<string, string> }) {
  const heard = useQuery({ queryKey: ["music-listen", projectId, chosen], queryFn: () => api.listenMusic(projectId) });
  const ENERGY: Record<string, string> = { calme: "calme", moyen: "moyenne", fort: "forte", pic: "pic" };
  return (
    <details className="stack">
      <summary><strong>Ce qu'entend le metteur en scène</strong> <span className="muted">(version choisie
        {heard.data ? `, ${heard.data.moments.length} moments, un plan chacun` : ""})</span></summary>
      {heard.error && <p className="error">{heard.error.message}</p>}
      {heard.data && (
        <table>
          <thead><tr><th>Temps</th><th>Moment</th><th>Énergie</th><th>Image prévue par le parolier</th></tr></thead>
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
