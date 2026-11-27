import { createContext, useContext } from "react";
import type { Screen, Theme } from "./data";

export type BuildStatus =
  "running" | "paused" | "failed" | "completed" | "cancelled";
export interface DemoContext {
  theme: Theme;
  screen: Screen;
  navigate: (screen: Screen, theme?: Theme) => void;
  notify: (message: string, kind?: "success" | "error") => void;
  projectName: string;
  setProjectName: (name: string) => void;
  idea: string;
  setIdea: (idea: string) => void;
  approved: boolean;
  setApproved: (approved: boolean) => void;
  buildStage: number;
  setBuildStage: (stage: number) => void;
  buildStatus: BuildStatus;
  setBuildStatus: (status: BuildStatus) => void;
  startBuild: () => void;
}
export const Demo = createContext<DemoContext | null>(null);
export function useDemo() {
  const value = useContext(Demo);
  if (!value) throw new Error("Design screens require the demo context.");
  return value;
}
