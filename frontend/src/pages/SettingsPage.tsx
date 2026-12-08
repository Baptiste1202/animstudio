import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";

const CATEGORY_NAMES: Record<string, string> = {
  video: "Vidéo", image: "Images", tts: "Voix (synthèse)", lipsync: "Lèvres", sfx: "Bruitages",
  voice_conversion: "Conversion de voix",
};

// Everything runs on the tower's GPU: the page shows what is installed and running there.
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

  return (
    <div className="stack">
      <h1>Paramètres</h1>
      {save.error && <p className="error">{save.error.message}</p>}

      <div className="card stack">
        <h3>Agent scénario (LLM local)</h3>
        <label className="field" style={{ maxWidth: 360 }}>Modèle
          <select value={s.llm.model} onChange={(e) => save.mutate({ model: e.target.value })}>
            {s.available_models.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </label>
        <p className="muted">Le menu liste les modèles installés dans Ollama sur la tour : « ollama pull &lt;modèle&gt; » pour en ajouter un.</p>
      </div>

      <div className="card stack">
        <h3>Modèles installés sur la tour</h3>
        <table>
          <thead><tr><th>Catégorie</th><th>Modèle</th><th>État</th></tr></thead>
          <tbody>
            {providers.data?.map((p) => (
              <tr key={`${p.category}/${p.id}`}>
                <td>{CATEGORY_NAMES[p.category] ?? p.category}</td>
                <td>{p.label}</td>
                <td>{p.available
                  ? <span className="badge badge-ok">{p.mock ? "simulé" : "prêt"}</span>
                  : <span className="muted">indisponible : {p.reason}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted">Images et vidéos passent par ComfyUI (port 8188), le texte par Ollama. FFmpeg : {s.ffmpeg ? "✓" : "✗ introuvable"}.</p>
      </div>

      <div className="card stack">
        <h3>Mode simulation</h3>
        <label className="check">
          <input type="checkbox" checked={s.mock} onChange={(e) => save.mutate({ mock: e.target.checked })} />
          Ne rien générer : réponses d'exemple, pour tester l'interface sans occuper le GPU
        </label>
      </div>
    </div>
  );
}
