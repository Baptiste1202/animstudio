// Actions in the header of every scene card (breakdown, images, animations): add a scene just
// below this one, delete this one. The hook stays first and cannot be deleted.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { Project, Scene } from "../types";

export default function SceneActions({ project, scene }: { project: Project; scene: Scene }) {
  const qc = useQueryClient();
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const insert = useMutation({ mutationFn: () => api.insertScene(project.id, scene.order), onSuccess: set });
  const del = useMutation({ mutationFn: () => api.deleteScene(project.id, scene.id), onSuccess: set });
  const busy = insert.isPending || del.isPending;
  const error = insert.error ?? del.error;
  const name = scene.is_hook ? "l'accroche" : `la scène ${scene.order + 1}`;
  return (
    <>
      <button className="round" disabled={busy} onClick={() => insert.mutate()}
              title={`Ajouter une scène juste après ${name}`} aria-label={`Ajouter une scène juste après ${name}`}>+</button>
      {!scene.is_hook && (
        <button className="danger" disabled={busy}
                onClick={() => confirm(`Supprimer ${name} ? Son image et sa vidéo ne feront plus partie du film.`) && del.mutate()}>
          Supprimer</button>
      )}
      {error && <span className="error">{error.message}</span>}
    </>
  );
}
