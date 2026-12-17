// What a scene's video starts from. A chained scene starts on the last frame of the previous scene's
// video: its own image is only up to date once taken from that video (provider "dernière image").
import { preview } from "../media";
import type { Project, Scene } from "../types";

export function chainedStart(project: Project, s: Scene) {
  if (!s.use_last_image || s.is_hook) return null;
  const prev = project.scenes.find((o) => o.order === s.order - 1) ?? null;
  const current = s.versions.find((v) => v.kind === "image" && v.path === s.image_path);
  const fresh = !!current && current.provider === "dernière image" && !!prev?.video_path
    && current.note.endsWith(`scène ${prev.order + 1}`) && current.created_at >= (prevVideoDate(prev) ?? "");
  return { prev, fresh };
}

function prevVideoDate(prev: Scene) {
  return prev.versions.find((v) => v.kind === "video" && v.path === prev.video_path)?.created_at;
}

export default function StartFrame({ project, scene: s }: { project: Project; scene: Scene }) {
  const chain = chainedStart(project, s);
  if (chain && !chain.fresh) {
    const prev = chain.prev;
    if (prev?.video_path) {
      // the last frame of the previous video: a paused video seeked to its end
      return (
        <div className="stack" style={{ gap: 4 }}>
          <video className="scene-image" src={`/media/${prev.video_path}#t=${Math.max(0, prev.duration_s - 0.05)}`}
                 muted playsInline preload="auto" />
          <span className="muted">Départ : fin de la vidéo de la scène {prev.order + 1}</span>
        </div>
      );
    }
    if (prev?.image_path) {
      return (
        <div className="stack" style={{ gap: 4 }}>
          <img className="scene-image" src={preview(`/media/${prev.image_path}`, 640)} alt="" style={{ opacity: 0.6 }} />
          <span className="muted">Départ : fin de la vidéo de la scène {prev.order + 1} (pas encore animée ; image de départ de la scène {prev.order + 1} affichée)</span>
        </div>
      );
    }
    return <div className="scene-image placeholder">Démarre sur la fin de la scène {s.order}</div>;
  }
  return s.image_path
    ? <a href={`/media/${s.image_path}`} target="_blank" rel="noreferrer"><img className="scene-image" src={preview(`/media/${s.image_path}`, 640)} alt="" /></a>
    : <SetAside scene={s} />;
}

// No start image, but an earlier one set aside when its prompt changed: shown faded, to take back (tab Image)
function SetAside({ scene: s }: { scene: Scene }) {
  const old = [...s.versions].reverse().find((v) => v.kind === "image" && v.path);
  if (!old?.path) return <div className="scene-image placeholder">Pas d'image de départ</div>;
  return (
    <div className="stack" style={{ gap: 4 }}>
      <img className="scene-image" src={preview(`/media/${old.path}`, 640)} alt="" style={{ opacity: 0.45 }} />
      <span className="muted">Ancienne image, mise de côté quand le prompt a changé : à reprendre ou à regénérer
        (onglet Image)</span>
    </div>
  );
}
