// Director's opinion on a scene: remarks and a proposed staging. Nothing changes until "Appliquer".
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../../api";
import type { Project, Scene } from "../../types";

export default function SceneDirector({ project, scene: s, disabled }: { project: Project; scene: Scene; disabled: boolean }) {
  const qc = useQueryClient();
  const ask = useMutation({
    mutationFn: async () => {
      try {
        return await api.directScene(project.id, s.id);
      } catch (e) {
        if (e instanceof ApiError && e.status === 428 && confirm(e.message + "\n\nContinuer quand même ?"))
          return api.directScene(project.id, s.id, true);
        throw e;
      }
    },
  });
  const apply = useMutation({
    mutationFn: () => api.updateScene(project.id, s.id, { image_prompt: ask.data!.image_prompt,
      animation_prompt: ask.data!.animation_prompt, camera: ask.data!.camera, end_image_prompt: ask.data!.end_image_prompt }),
    onSuccess: (p) => { qc.setQueryData(["project", project.id], p); ask.reset(); },
  });
  const d = ask.data;
  const rows: [string, string, string][] = d ? [["Image de départ", s.image_prompt, d.image_prompt],
    ["Mouvement", s.animation_prompt, d.animation_prompt], ["Caméra", s.camera, d.camera],
    ["Image de fin", s.end_image_prompt, d.end_image_prompt]] : [];
  return (
    <div className="stack">
      <div className="row">
        <button disabled={disabled || ask.isPending} onClick={() => ask.mutate()}
                title={disabled ? "Enregistre d'abord" : "Relit la scène et propose un cadrage, un jeu et une caméra"}>
          {ask.isPending ? "Le metteur en scène relit…" : "Avis du metteur en scène"}</button>
        <span className="muted">Il propose, rien ne change sans ton accord.</span>
      </div>
      {(ask.error || apply.error) && <p className="error">{(ask.error ?? apply.error)?.message}</p>}
      {d && (
        <div className="panel stack">
          {d.remarks.length ? <ul>{d.remarks.map((r, i) => <li key={i}>{r}</li>)}</ul> : <p>Rien à redire sur cette scène.</p>}
          {rows.filter(([, a, b]) => a.trim() !== b.trim()).map(([label, a, b]) => (
            <div key={label}>
              <strong>{label}</strong>
              <p className="muted">Avant : {a || "(vide)"}</p>
              <p>Proposé : {b}</p>
            </div>
          ))}
          <div className="row">
            <button onClick={() => ask.reset()}>Ignorer</button>
            <button className="primary" disabled={disabled || apply.isPending} onClick={() => apply.mutate()}>Appliquer</button>
          </div>
        </div>
      )}
    </div>
  );
}
