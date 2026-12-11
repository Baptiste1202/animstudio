// Left column of the scene workshop: every scene, with a thumbnail and where its plan, image and
// video stand. Clicking a scene opens it on the right.
import { preview } from "../../media";
import type { Project, Scene } from "../../types";
import { imageState, planState, sceneTitle, STATE_LABEL, videoState, type StageState } from "./state";

function Dot({ state, what }: { state: StageState; what: string }) {
  return <span className={`dot dot-${state}`} title={`${what} : ${STATE_LABEL[state]}`} />;
}

export default function SceneList({ project, selected, onSelect }: {
  project: Project; selected: string; onSelect: (id: string) => void;
}) {
  const total = project.scenes.reduce((t, s) => t + s.duration_s, 0);
  return (
    <nav className="scene-list" aria-label="Scènes">
      <div className="muted scene-list-head">
        {project.scenes.length} scènes · {Math.round(total)} s
        <span className="legend"><Dot state="validated" what="validée" /> validée <Dot state="done" what="faite" /> faite
          <Dot state="todo" what="à faire" /> à faire</span>
      </div>
      {project.scenes.map((s: Scene) => (
        <button key={s.id} className={`scene-item ${s.id === selected ? "active" : ""}`} onClick={() => onSelect(s.id)}>
          {s.image_path
            ? <img src={preview(`/media/${s.image_path}`, 160)} alt="" />
            : <span className="scene-item-ph">{s.order + 1}</span>}
          <span className="scene-item-text">
            <strong>{sceneTitle(s)}</strong> <span className="muted">{s.duration_s} s</span>
            {s.stale_prompts && <span className="badge badge-warn" title="Ce qui se passe ou une réplique a changé : prompts à mettre à jour">prompts</span>}
            <span className="scene-item-summary">{s.summary}</span>
            <span className="scene-item-dots">
              <span>plan</span><Dot state={planState(s)} what="Plan" />
              <span>image</span><Dot state={imageState(s)} what="Image" />
              <span>vidéo</span><Dot state={videoState(s)} what="Vidéo" />
            </span>
          </span>
        </button>
      ))}
    </nav>
  );
}
