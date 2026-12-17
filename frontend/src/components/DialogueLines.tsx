// Lines of a scene, in the order they are said; a speaker not among the visible characters is a voice-over.
import type { DialogueLine, Project } from "../types";

const WORDS_PER_SECOND = 2.5;
const words = (s: string) => s.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;

export default function DialogueLines({ project, lines, visible, duration, name, onChange }: {
  project: Project; lines: DialogueLine[]; visible: string[]; duration: number;
  name: (slug: string) => string; onChange: (lines: DialogueLine[]) => void;
}) {
  const set = (i: number, changes: Partial<DialogueLine>) => onChange(lines.map((l, j) => (j === i ? { ...l, ...changes } : l)));
  const move = (i: number, by: number) => {
    const next = [...lines];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    onChange(next);
  };
  const total = lines.reduce((t, l) => t + words(l.line), 0);
  const needed = Math.ceil(total / WORDS_PER_SECOND);
  return (
    <div className="stack" style={{ gap: 6 }}>
      {lines.map((l, i) => (
        <div key={i} className="row">
          <select style={{ width: 170 }} value={l.character} onChange={(e) => set(i, { character: e.target.value })}>
            {project.cast.map((m) => <option key={m.slug} value={m.slug}>{name(m.slug)}</option>)}
            {l.character === "choeur" && <option value="choeur">Chœur</option>}
          </select>
          {!visible.includes(l.character) && <span className="badge badge-muted" title="Pas coché parmi les personnages visibles : on entend sa voix, il n'est pas dessiné">hors champ</span>}
          <input style={{ flex: 1 }} value={l.line} onChange={(e) => set(i, { line: e.target.value })} />
          <input style={{ width: 130 }} value={l.say ?? ""} placeholder="prononciation"
            title="Facultatif : ce que la voix dit si l'écriture serait mal lue (« For sure » → « Fore shour »). Les sous-titres gardent la réplique."
            onChange={(e) => set(i, { say: e.target.value })} />
          <input style={{ width: 110 }} value={l.emotion} title="émotion, en anglais" onChange={(e) => set(i, { emotion: e.target.value })} />
          <button disabled={i === 0} title="Dire plus tôt" onClick={() => move(i, -1)}>↑</button>
          <button disabled={i === lines.length - 1} title="Dire plus tard" onClick={() => move(i, 1)}>↓</button>
          <button className="danger" onClick={() => onChange(lines.filter((_, j) => j !== i))}>✕</button>
        </div>
      ))}
      <div className="row">
        {project.cast.length > 0 && (
          <button onClick={() => onChange([...lines, { character: visible.find((c) => !lines.some((l) => l.character === c))
            ?? visible[0] ?? project.cast[0].slug, line: "", emotion: "neutral" }])}>Ajouter une réplique</button>
        )}
        {total > 0 && (
          <span className={needed > duration ? "badge badge-warn" : "muted"}>
            {total} mots : environ {needed} s de parole pour {duration} s de scène
            {needed > duration ? " (allonge la scène ou raccourcis)" : ""}</span>
        )}
      </div>
    </div>
  );
}
