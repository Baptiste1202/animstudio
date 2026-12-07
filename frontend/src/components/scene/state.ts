// Where a scene stands at each stage, for the scene list and the panel header.
import type { Scene } from "../../types";

export type StageState = "todo" | "running" | "failed" | "done" | "validated" | "chained";

export const isChained = (s: Scene) => s.use_last_image && !s.is_hook;

export function imageState(s: Scene): StageState {
  if (s.image_status === "running") return "running";
  if (isChained(s)) return "chained";
  if (s.image_status === "failed") return "failed";
  if (s.image_validated && s.image_path) return "validated";
  return s.image_path ? "done" : "todo";
}

export function videoState(s: Scene): StageState {
  if (s.video_status === "running") return "running";
  if (s.video_status === "failed") return "failed";
  if (s.video_validated && s.video_path) return "validated";
  return s.video_path ? "done" : "todo";
}

export const planState = (s: Scene): StageState => (s.validated ? "validated" : "done");

export const STATE_LABEL: Record<StageState, string> = {
  todo: "à faire", running: "en cours…", failed: "échec du dernier essai", done: "faite", validated: "validée",
  chained: "reprise de la scène précédente",
};

export const sceneTitle = (s: Scene) => (s.is_hook ? "Accroche" : `Scène ${s.order + 1}`);
