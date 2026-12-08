import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { preview } from "../media";

/** Every image, clip and audio file produced for a project (newest first). */
export default function ProjectGallery({ projectId }: { projectId: string }) {
  const files = useQuery({ queryKey: ["project-files", projectId], queryFn: () => api.projectFiles(projectId) });
  if (!files.data?.length) return null;
  return (
    <div className="card stack">
      <h3>Fichiers générés ({files.data.length})</h3>
      <div className="gallery">
        {files.data.map((f) => (
          <figure key={f.key} className="gallery-item">
            {f.kind === "image" && <a href={f.url} target="_blank" rel="noreferrer"><img src={preview(f.url)} alt={f.name} /></a>}
            {f.kind === "video" && <video src={f.url} controls preload="metadata" />}
            {f.kind === "audio" && <audio src={f.url} controls preload="metadata" />}
            <figcaption className="muted">{f.name}</figcaption>
          </figure>
        ))}
      </div>
    </div>
  );
}
