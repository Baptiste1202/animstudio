// The GPU queue, on the side of every page: what runs on the tower's card, what waits its turn (a cross takes it
// out of the queue), what just finished. Folded, a small tab with the number of jobs running or waiting.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import { remember } from "../prefs";
import type { GpuJob } from "../types";

const since = (iso: string | null, now: number) => {
  if (!iso) return "";
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
};

export default function GpuQueue() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(() => remember("gpu-queue-open") === "1");
  const [now, setNow] = useState(Date.now());
  const jobs = useQuery({ queryKey: ["gpu-queue"], queryFn: api.gpuJobs, refetchInterval: 3000 });
  const cancel = useMutation({ mutationFn: (id: string) => api.cancelGpuJob(id),
                               onSuccess: (r) => qc.setQueryData(["gpu-queue"], r) });
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const toggle = () => { remember("gpu-queue-open", open ? "0" : "1"); setOpen(!open); };

  const all = jobs.data ?? [];
  const running = all.filter((j) => j.state === "running");
  const waiting = all.filter((j) => j.state === "waiting");
  const finished = all.filter((j) => !["running", "waiting"].includes(j.state)).slice(-8).reverse();
  const busy = running.length + waiting.length;

  if (!open) {
    return (
      <button className="gpu-tab" onClick={toggle} title="File de la carte graphique">
        Carte graphique{busy > 0 && <span className="badge badge-warn">{busy}</span>}
      </button>
    );
  }
  const row = (j: GpuJob) => (
    <li key={j.id} className={`gpu-job gpu-${j.state}`}>
      <div>{j.label}</div>
      <div className="muted">
        {j.state === "running" && `en cours depuis ${since(j.started, now)}`}
        {j.state === "waiting" && `en attente depuis ${since(j.created, now)}`}
        {j.state === "done" && `fini il y a ${since(j.finished, now)}`}
        {j.state === "failed" && `échec : ${j.error}`}
        {j.state === "cancelled" && "retiré de la file"}
      </div>
      {j.state === "waiting" && (
        <button className="link gpu-cancel" title="Retirer de la file" onClick={() => cancel.mutate(j.id)}>×</button>)}
    </li>
  );
  return (
    <aside className="gpu-panel">
      <div className="row">
        <strong>Carte graphique</strong>
        <span className="spacer" />
        <button className="link" onClick={toggle} title="Replier">›</button>
      </div>
      <p className="muted">Une seule tâche à la fois. Ce que tu lances pendant une fabrication attend son tour et passe
        entre deux plans.</p>
      {busy === 0 && <p className="muted">Libre.</p>}
      <ul className="gpu-list">{running.map(row)}{waiting.map(row)}</ul>
      {finished.length > 0 && <><div className="muted">Récemment</div><ul className="gpu-list">{finished.map(row)}</ul></>}
      {cancel.error && <p className="error">{cancel.error.message}</p>}
    </aside>
  );
}
