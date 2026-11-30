// One voice per character: take a clip's voice as the reference, convert other clips to it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { Project, Scene } from "../types";

export default function VoicePanel({ project, scene: s }: { project: Project; scene: Scene }) {
  const qc = useQueryClient();
  const chars = useQuery({ queryKey: ["characters"], queryFn: api.characters });
  const speakers = [...new Set(s.dialogues.map((d) => d.character))];
  const slug = speakers.length === 1 ? speakers[0] : null;
  const char = chars.data?.find((c) => c.slug === slug);
  const set = (p: Project) => qc.setQueryData(["project", project.id], p);
  const take = useMutation({
    mutationFn: () => api.takeVoiceReference(project.id, s.id),
    onSuccess: (r) => { set(r.project); qc.invalidateQueries({ queryKey: ["characters"] }); },
  });
  const unify = useMutation({ mutationFn: () => api.unifyVoice(project.id, s.id), onSuccess: (r) => set(r.project) });
  if (!s.video_path || !s.dialogues.length) return null;
  if (!slug || !char) {
    return <p className="muted">Voix : plusieurs personnages parlent dans ce clip, l'uniformisation de la voix ne
      s'applique qu'aux clips où un seul personnage parle.</p>;
  }
  const ref = char.voice.reference_audio;
  const fromHere = !!char.voice.reference_note && char.voice.reference_note.endsWith(`scène ${s.order + 1}`)
    && char.voice.reference_note.startsWith(project.title);
  const running = s.video_status === "running";
  return (
    <div className="stack panel" style={{ gap: 6 }}>
      <div className="row">
        <strong>Voix de {char.name}</strong>
        {ref
          ? <span className="muted">référence : {char.voice.reference_note || "définie"}</span>
          : <span className="badge badge-warn">pas encore de voix de référence</span>}
        {ref && <audio src={`/media/${ref}`} controls style={{ height: 28 }} />}
      </div>
      <div className="row">
        <button disabled={take.isPending || running}
                title="La voix de ce clip, isolée des bruitages, devient la voix de ce personnage pour tous les clips"
                onClick={() => (!ref || confirm(`Remplacer la voix de référence de ${char.name} par celle de ce clip ?`)) && take.mutate()}>
          {take.isPending ? "Extraction de la voix… (environ 1 min)" : "Prendre cette voix comme référence"}</button>
        <button disabled={!ref || fromHere || unify.isPending || running}
                title="Change le timbre de la voix de ce clip vers la référence, sans toucher au rythme ni aux bruitages : nouvelle version de la vidéo"
                onClick={() => unify.mutate()}>
          {running ? "Conversion en cours… (environ 2 min)" : "Uniformiser la voix sur la référence"}</button>
        {fromHere && <span className="muted">ce clip est la référence</span>}
      </div>
      {(take.error || unify.error) && <p className="error">{(take.error ?? unify.error)?.message}</p>}
    </div>
  );
}
