// A scenario written by the agent (from a news idea or one of the author's ideas): the story, the cast, and the
// new characters it brings, each one unticked to leave it out of the project.
import type { NewsScenario } from "../types";

export default function ScenarioProposal({ sc, skip, setSkip, locked }: {
  sc: NewsScenario; skip: string[]; setSkip: (s: string[]) => void; locked: boolean;
}) {
  return (
    <>
      {sc.thesis && <p className="notice" style={{ margin: 0 }} title="Ce que l'agent a compris de ton idée avant d'écrire : si c'est à l'envers, dis-le dans les consignes">
        Lecture de ton idée : {sc.thesis}</p>}
      {sc.situation && <p style={{ margin: 0 }}><strong>Situation</strong> : {sc.situation}</p>}
      {!!sc.hooks?.length && (
        <details><summary>Accroches essayées ({sc.hooks.length}) — gardée : « {sc.hook} »</summary>
          <ul>{sc.hooks.map((h, i) => (
            <li key={i} style={{ fontWeight: h.line === sc.hook ? 600 : undefined }}>
              {h.score}/16 · {h.mechanic} · « {h.line} » <span className="muted">— {h.first_image}</span></li>
          ))}</ul></details>
      )}
      {sc.review && (
        <details><summary className={sc.review.passed ? undefined : "error"}>
          Contrôle avant génération : {sc.review.total}/16{sc.review.rewritten ? " · réécrit une fois" : ""}
          {!sc.review.passed && " · sous le seuil"}</summary>
          <ul>{sc.review.scores.map((c, i) => <li key={i}>{c.score}/2 · {c.criterion}{c.why && <span className="muted"> — {c.why}</span>}</li>)}</ul>
          {sc.review.fix && <p className="muted">À corriger : {sc.review.fix}</p>}</details>
      )}
      <p><strong>{sc.title}</strong> — {sc.logline}</p>
      <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit" }}>{sc.script}</pre>
      {sc.cast.length > 0 && (
        <div><strong>Casting existant</strong>
          <ul>{sc.cast.map((m) => <li key={m.slug}>{m.slug} : {m.role}</li>)}</ul></div>
      )}
      {sc.new_characters.length > 0 && (
        <div><strong>Personnages à créer</strong> <span className="muted">(décoche ceux que tu ne veux pas)</span>
          <ul>{sc.new_characters.map((n) => (
            <li key={n.name}>
              <label>
                <input type="checkbox" checked={!skip.includes(n.name)} disabled={locked}
                       onChange={(e) => setSkip(e.target.checked ? skip.filter((x) => x !== n.name) : [...skip, n.name])} />
                {" "}<strong>{n.name}</strong>{n.public_figure && " (personnalité réelle)"} : {n.role}
              </label>
              <p className="muted">{n.description} · Tenue : {n.outfit}</p>
            </li>
          ))}</ul></div>
      )}
    </>
  );
}
