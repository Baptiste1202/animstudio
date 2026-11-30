// Our serverless GPU, in the top bar: a work session keeps the machines warm (no 1-3 min cold start
// per job), switched on and off by hand, and off by itself after N min without generation.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import type { GpuStatus } from "../api";

const STATE: Record<GpuStatus["state"], [string, string]> = {
  off: ["GPU éteint", "badge-muted"],
  starting: ["GPU : démarrage…", "badge-warn"],
  ready: ["GPU prêt", "badge-ok"],
  busy: ["GPU : calcul en cours", "badge-ok"],
};
const usd = (v: number) => `${v.toFixed(2).replace(".", ",")} $`;

export default function GpuWidget() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const st = useQuery({
    queryKey: ["gpu"], queryFn: api.gpuStatus,
    refetchInterval: (q) => (q.state.data?.on ? 10000 : 60000),
  });
  const set = (s: GpuStatus) => qc.setQueryData(["gpu"], s);
  const start = useMutation({ mutationFn: api.gpuStart, onSuccess: set });
  const stop = useMutation({ mutationFn: api.gpuStop, onSuccess: set });
  const s = st.data;
  if (!s || !s.endpoint_id) return null;
  const [label, cls] = STATE[s.state];
  const [lo, hi] = s.usd_per_hour;
  const minutes = s.since_s ? Math.round(s.since_s / 60) : 0;
  const err = start.error ?? stop.error;

  return (
    <span className="gpu-widget">
      <button className={`badge ${cls}`} onClick={() => setOpen(!open)} title="Session de travail sur ton GPU RunPod">
        {label}{s.on ? ` · ${s.ready_machines}/${s.machines} · ${minutes} min` : ""}</button>
      {open && (
        <div className="gpu-panel card stack">
          <strong>Session de travail (endpoint {s.endpoint_id})</strong>
          <span className="muted">
            Allume {s.machines} machines avant de générer : plus de démarrage à froid, et deux générations
            calculées en même temps. Facturé en continu tant que c'est allumé : {usd(lo)} à {usd(hi)} de
            l'heure selon les cartes (4090 ou 5090). Le démarrage prend 1 à 3 min. S'éteint seul après{" "}
            {s.auto_off_min} min sans génération.</span>
          {s.on
            ? <div className="row">
                <button className="danger" disabled={stop.isPending} onClick={() => stop.mutate()}>Éteindre</button>
                <span className="muted">{s.ready_machines}/{s.machines} machine(s) prête(s) · allumé depuis {minutes} min
                  (≈ {usd((minutes / 60) * lo)} à {usd((minutes / 60) * hi)})
                  {s.auto_off_in_s != null ? ` · arrêt auto dans ${Math.ceil(s.auto_off_in_s / 60)} min` : ""}</span>
              </div>
            : <div><button className="primary" disabled={start.isPending} onClick={() => start.mutate()}>
                Allumer pour une session de travail</button></div>}
          {s.simulated && <span className="muted">Mode simulation : rien n'est allumé pour de vrai.</span>}
          {err && <p className="error">{err.message}</p>}
        </div>
      )}
    </span>
  );
}
