import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, usd } from "../api";

const CATEGORY_NAMES: Record<string, string> = {
  video: "Vidéo", image: "Images", tts: "Voix (synthèse)", lipsync: "Lèvres (InfiniteTalk)", sfx: "Bruitages",
  voice_conversion: "Conversion de voix",
};

export default function SettingsPage() {
  const qc = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const providers = useQuery({ queryKey: ["providers"], queryFn: api.providers });
  const save = useMutation({
    mutationFn: api.updateSettings,
    onSuccess: (s) => {
      qc.setQueryData(["settings"], s);
      qc.invalidateQueries({ queryKey: ["providers"] });
    },
  });

  const s = settings.data;
  if (!s) return <p className="muted">Chargement…</p>;
  const local = s.llm_provider === "ollama";

  return (
    <div className="stack">
      <h1>Paramètres</h1>
      {save.error && <p className="error">{save.error.message}</p>}

      <div className="card stack">
        <h3>Mode simulation</h3>
        <label className="check">
          <input type="checkbox" checked={s.mock} onChange={(e) => save.mutate({ mock: e.target.checked })} />
          Simuler tous les appels (aucune dépense) — pour construire et tester l'interface
        </label>
      </div>

      <div className="card stack">
        <h3>{local ? "Agent scénario (LLM local, Ollama)" : "Modèle Claude"}</h3>
        <div className="form-grid">
          <label className="field">Modèle
            <select value={s.llm.model} onChange={(e) => save.mutate({ model: e.target.value })}>
              {s.available_models.map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </label>
          {s.efforts.length > 0 && (
            <label className="field">Effort de réflexion
              <select value={s.llm.effort} onChange={(e) => save.mutate({ effort: e.target.value })}>
                {s.efforts.map((x) => <option key={x} value={x}>{x}</option>)}
              </select>
            </label>
          )}
        </div>
        <p className="muted">{local
          ? "Gratuit. Le menu liste les modèles installés dans Ollama : « ollama pull <modèle> » pour en ajouter un."
          : `Repli automatique côté serveur si le modèle refuse : ${s.llm.fallbacks ?? "désactivé"}.`}</p>
      </div>

      <div className="card stack">
        <h3>Installation</h3>
        <table><tbody>
          <tr><td>Fichier env</td><td>{s.env_file ?? "—"} {s.env_file_found ? "✓" : "✗ introuvable"}</td></tr>
          {Object.entries(s.keys).map(([k, ok]) => <tr key={k}><td>{k}</td><td>{ok ? "✓ présente" : "✗ absente"}</td></tr>)}
          <tr><td>FFmpeg</td><td>{s.ffmpeg ? "✓" : "✗ introuvable"}</td></tr>
          <tr><td>Budget par défaut</td><td>{usd(s.budget.default_project_usd)} par projet, confirmation au-delà de {usd(s.budget.confirm_above_usd)} par action</td></tr>
        </tbody></table>
      </div>

      <div className="card stack">
        <h3>Fournisseurs</h3>
        <table>
          <thead><tr><th>Catégorie</th><th>Fournisseur</th><th>État</th></tr></thead>
          <tbody>
            {providers.data?.map((p) => (
              <tr key={`${p.category}/${p.id}`}>
                <td>{CATEGORY_NAMES[p.category] ?? p.category}</td>
                <td>{p.label}{p.deprecated && <span className="badge badge-warn" style={{ marginLeft: 8 }}>bientôt retiré</span>}</td>
                <td>{p.available
                  ? <span className="badge badge-ok">{p.mock ? "simulé" : "disponible"}</span>
                  : <span className="muted">indisponible : {p.reason}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
