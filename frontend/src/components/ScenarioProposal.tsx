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
