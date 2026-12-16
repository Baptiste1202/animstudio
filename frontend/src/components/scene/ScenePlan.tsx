// "Plan" tab: what happens in the scene. The only place where its summary, characters, place, duration,
// lines and sounds are edited. Characters and place are saved at once (the prompts are rewritten to
// follow them); the rest with "Enregistrer".
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../api";
import type { Project, Scene } from "../../types";
import DialogueLines from "../DialogueLines";
import SceneCast from "../SceneCast";
import SceneDirector from "./SceneDirector";

const draftOf = (s: Scene) => ({ summary: s.summary, duration_s: s.duration_s, dialogues: s.dialogues, sfx: s.sfx,
                                 ambience: s.ambience, card: s.card ?? "", outfits: s.outfits ?? {} });

export default function ScenePlan({ project, scene: s, onDirty }: {
  project: Project; scene: Scene; onDirty: (dirty: boolean) => void;
}) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const name = (slug: string) => chars.data?.find((c) => c.slug === slug)?.name ?? slug;
  const [d, setD] = useState(() => draftOf(s));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => setD(draftOf(s)), [s.summary, s.duration_s, JSON.stringify(s.dialogues), s.sfx, s.ambience, s.card, JSON.stringify(s.outfits)]);
  const dirty = JSON.stringify(d) !== JSON.stringify(draftOf(s));
  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  const save = useMutation({
    mutationFn: (changes: Record<string, unknown>) => api.updateScene(project.id, s.id, changes),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });
  const follow = useMutation({
    mutationFn: () => api.followScene(project.id, s.id),
    onSuccess: (p) => qc.setQueryData(["project", project.id], p),
  });

  return (
    <div className="stack">
      <label className="field">Ce qui se passe
        <textarea className="short" value={d.summary} onChange={(e) => setD({ ...d, summary: e.target.value })} />
      </label>
      <div className="field">Personnages à l'image et lieu
        <SceneCast project={project} scene={s} />
        <span className="muted">Retirer ou ajouter un personnage réécrit les prompts de l'image et de l'animation.</span>
      </div>
      {s.characters.length > 0 && (
        <div className="form-grid">
          {s.characters.map((slug) => (
            <label key={slug} className="field">Costume de {name(slug)} dans ce plan (anglais)
              <input value={d.outfits[slug] ?? ""} placeholder="le sien (fiche du personnage)"
                     title="Un déguisement : remplace le costume de sa fiche pour l'image de ce plan"
                     onChange={(e) => setD({ ...d, outfits: { ...d.outfits, [slug]: e.target.value } })} /></label>
          ))}
        </div>
      )}
      <div className="row">
        <strong>Répliques</strong>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>durée de la scène (s)
          <input type="number" min={1} max={30} step={0.5} style={{ width: 80 }} value={d.duration_s}
                 onChange={(e) => setD({ ...d, duration_s: Number(e.target.value) })} /></label>
      </div>
      <DialogueLines project={project} lines={d.dialogues} visible={s.characters} duration={d.duration_s} name={name}
                     onChange={(dialogues) => setD({ ...d, dialogues })} />
      <div className="form-grid">
        <label className="field">Bruitages ponctuels (anglais)
          <input value={d.sfx} onChange={(e) => setD({ ...d, sfx: e.target.value })} /></label>
        <label className="field">Ambiance continue (anglais)
          <input value={d.ambience} placeholder="celle du lieu" onChange={(e) => setD({ ...d, ambience: e.target.value })} /></label>
        <label className="field">Carton incrusté au montage (lieu et date, ellipse)
          <input value={d.card} placeholder="aucun" onChange={(e) => setD({ ...d, card: e.target.value })} /></label>
      </div>
      {s.stale_prompts && (
        <div className="notice row">
          <span>Ce qui se passe ou une réplique a changé : les prompts de l'image et de l'animation racontent encore
            l'ancienne version. La fabrication les met à jour d'elle-même avant de dessiner ; tu peux le faire maintenant
            pour les relire. Une image dont le prompt change est redessinée (l'ancienne reste dans les versions).</span>
          <button disabled={dirty || follow.isPending} onClick={() => follow.mutate()}>
            {follow.isPending ? "Mise à jour…" : "Mettre à jour les prompts"}</button>
        </div>
      )}
      {follow.error && <p className="error">{follow.error.message}</p>}
      <SceneDirector project={project} scene={s} disabled={dirty} />
      <div className="row">
        <label className="check" title="Sinon le montage coupe le plan sur ses premiers et derniers mots (1,8 s pour un plan muet)">
          <input type="checkbox" checked={!!s.whole_in_edit} disabled={dirty}
            onChange={(e) => save.mutate({ whole_in_edit: e.target.checked })} />Plan entier au montage</label>
        <label className="check"><input type="checkbox" checked={s.validated} disabled={dirty}
          onChange={(e) => save.mutate({ validated: e.target.checked })} />Plan validé</label>
        <span className="spacer" />
        {dirty && <button onClick={() => setD(draftOf(s))}>Annuler</button>}
        <button className="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(d)}>Enregistrer</button>
      </div>
      {save.error && <p className="error">{save.error.message}</p>}
    </div>
  );
}
