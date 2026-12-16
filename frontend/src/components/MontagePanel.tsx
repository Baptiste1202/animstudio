// Montage: each shot's animated versions side by side. The author picks the one that goes in the film, or
// leaves the shot out, then edits the film with those choices (production step "film").
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { Project, Scene } from "../types";

export default function MontagePanel({ project }: { project: Project }) {
  const qc = useQueryClient();
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  // a version chosen here is validated: the verifier no longer redoes it
  const pick = useMutation({
    mutationFn: async ({ s, n }: { s: Scene; n: number }) => {
      await api.setCurrentVideo(project.id, s.id, n);
      return api.updateScene(project.id, s.id, { video_validated: true });
    }, onSuccess: set });
  const validate = useMutation({ mutationFn: (s: Scene) => api.updateScene(project.id, s.id, { video_validated: true }),
                                 onSuccess: set });
  const keep = useMutation({ mutationFn: ({ s, v }: { s: Scene; v: boolean }) => api.updateScene(project.id, s.id, { in_edit: v }),
                             onSuccess: set });
  const prod = useQuery({ queryKey: ["production", project.id], queryFn: () => api.production(project.id),
                          refetchInterval: 5000 });
  const edit = useMutation({ mutationFn: () => api.startProduction(project.id, ["film"], []),
                             onSuccess: (d) => qc.setQueryData(["production", project.id], d) });
  const running = prod.data?.status?.state === "running";
  const scenes = [...project.scenes].sort((a, b) => a.order - b.order);
  const kept = scenes.filter((s) => s.in_edit !== false && s.video_path);
  const seconds = kept.reduce((t, s) => t + s.duration_s, 0);
  const busy = pick.isPending || keep.isPending;

  return (
    <div className="card stack">
      <h3 style={{ margin: 0 }}>Montage : les plans du film</h3>
      <p className="muted">Pour chaque plan, regarde ses versions et choisis celle du film (elle devient validée : le
        vérificateur ne la refait plus), ou décoche « dans le montage » pour le laisser de côté (la fabrication ne le
        refait plus). Puis monte le film avec ces choix.</p>
      {scenes.map((s) => {
        const videos = s.versions.filter((v) => v.kind === "video" && v.path);
        const inEdit = s.in_edit !== false;
        const next = scenes.find((o) => o.order === s.order + 1);
        const line = s.dialogues[0]?.line;
        return (
          <div key={s.id} className="stack" style={{ opacity: inEdit ? 1 : 0.45, borderTop: "1px solid var(--border, #ddd)", paddingTop: 8 }}>
            <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <strong>Plan {s.order + 1}</strong>
              <span className="muted" style={{ flex: 1 }}>{line ? `« ${line} »` : s.summary}</span>
              <label className="check"><input type="checkbox" checked={inEdit} disabled={busy}
                onChange={(e) => keep.mutate({ s, v: e.target.checked })} />dans le montage</label>
            </div>
            {!inEdit && next?.use_last_image && (
              <span className="badge badge-warn">Le plan {next.order + 1} part de la dernière image de celui-ci : la coupe se verra</span>)}
            {videos.length === 0 ? <span className="muted">Pas encore de clip.</span> : (
              <div className="row" style={{ flexWrap: "wrap", alignItems: "flex-start" }}>
                {videos.map((v) => {
                  const current = v.path === s.video_path;
                  return (
                    <div key={v.n} className="stack" style={{ width: 150, gap: 4 }}>
                      <video src={`/media/${v.path}`} controls preload="metadata"
                             style={{ width: 150, height: 267, background: "#000", objectFit: "contain",
                                      outline: current && inEdit ? "3px solid var(--accent, #2a7)" : "none" }} />
                      <span className="muted" title={v.note} style={{ fontSize: 12 }}>v{v.n} · {v.note.split(" · ").slice(0, 2).join(" · ")}</span>
                      {current
                        ? <span className={`badge ${inEdit ? "badge-ok" : ""}`}>{inEdit ? `✓ dans le film${s.video_validated ? " · validée" : ""}` : "version choisie"}</span>
                        : <button disabled={busy} onClick={() => pick.mutate({ s, n: v.n })}>Mettre celle-ci</button>}
                      {current && inEdit && !s.video_validated && (
                        <button className="link" disabled={validate.isPending} onClick={() => validate.mutate(s)}>
                          la garder (validée)</button>)}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
      <div className="row" style={{ alignItems: "center" }}>
        <button className="primary" disabled={running || edit.isPending || kept.length === 0} onClick={() => edit.mutate()}>
          {running ? "Fabrication en cours…" : "Monter le film avec ces choix"}</button>
        <span className="muted">{kept.length} plan(s) sur {scenes.length}, environ {Math.round(seconds)} s avant accélération</span>
      </div>
      {running && <p className="muted">Une fabrication tourne : le bouton revient quand elle est finie.</p>}
      {(pick.error || keep.error || edit.error) && <p className="error">{(pick.error ?? keep.error ?? edit.error)?.message}</p>}
    </div>
  );
}
