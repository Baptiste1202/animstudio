// The series bible (serie.yaml): the writing rules every agent reads (news ideas, scenario, hook, breakdown).
// One rule per line; saved as is, the next agent run uses it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { Series } from "../types";
import SeriesStyle from "../components/SeriesStyle";

type ListKey = "subject" | "satire" | "language" | "opening" | "rhythm" | "ending";
const LISTS: { key: ListKey; label: string; help: string }[] = [
  { key: "subject", label: "Le sujet", help: "Comment on choisit le sujet : une situation que tout le monde a vécue, un abus de pouvoir visible…" },
  { key: "opening", label: "Ouverture (les 3 premières secondes)", help: "Ce qui doit accrocher le spectateur." },
  { key: "rhythm", label: "Le déroulé de l'épisode", help: "Seconde par seconde, de l'accroche à la chute." },
  { key: "ending", label: "Fin", help: "La dernière scène, le dernier mot." },
  { key: "language", label: "Comment on parle", help: "La langue des répliques." },
  { key: "satire", label: "Satire : ce dont on se moque, ce qu'on ne fait jamais", help: "Lu aussi par l'agent d'actualité pour choisir les sujets." },
];

type Form = { name: string; universe: string } & Record<(typeof LISTS)[number]["key"], string>;

const toForm = (s: Series): Form => ({
  name: s.name, universe: s.universe,
  ...Object.fromEntries(LISTS.map(({ key }) => [key, (s[key] ?? []).join("\n")])) as Record<(typeof LISTS)[number]["key"], string>,
});

const toSeries = (f: Form): Series => ({
  name: f.name, universe: f.universe,
  ...Object.fromEntries(LISTS.map(({ key }) => [key, f[key].split("\n").map((l) => l.trim()).filter(Boolean)])) as
    Pick<Series, ListKey>,
});

export default function SeriesPage() {
  const qc = useQueryClient();
  const series = useQuery({ queryKey: ["series"], queryFn: api.series });
  const [form, setForm] = useState<Form | null>(null);
  useEffect(() => { if (series.data) setForm(toForm(series.data)); }, [series.data]);
  const save = useMutation({ mutationFn: (f: Form) => api.saveSeries(toSeries(f)), onSuccess: (s) => qc.setQueryData(["series"], s) });

  if (!form || !series.data) return <p className="muted">Chargement…</p>;
  const dirty = JSON.stringify(toSeries(form)) !== JSON.stringify(toSeries(toForm(series.data)));

  return (
    <div className="stack">
      <div className="row">
        <h1 style={{ margin: 0 }}>Série</h1>
        <span className="spacer" />
        <span className="muted">{save.isPending ? "Enregistrement…" : dirty ? "Modifications non enregistrées" : "Enregistré"}</span>
        <button className="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(form)}>Enregistrer</button>
      </div>
      <p className="muted">Les règles d'écriture que lisent tous les agents : idées d'actualité, scénario, accroche et
        découpage. Une règle par ligne. Les règles de cinéma (cadrage, caméra, durée des plans) sont propres au mode,
        les éléments cultes sont sur la fiche de chaque personnage.</p>
      {save.error && <p className="error">{save.error.message}</p>}
      <SeriesStyle />
      <div className="card stack">
        <label className="field">Nom de la série
          <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
        <label className="field">L'univers, en quelques phrases
          <textarea rows={8} value={form.universe} onChange={(e) => setForm({ ...form, universe: e.target.value })} /></label>
      </div>
      {LISTS.map(({ key, label, help }) => (
        <div key={key} className="card stack">
          <label className="field">{label} <span className="muted">{help}</span>
            <textarea rows={Math.max(3, form[key].split("\n").length + 1)} value={form[key]}
                      onChange={(e) => setForm({ ...form, [key]: e.target.value })} /></label>
        </div>
      ))}
    </div>
  );
}
