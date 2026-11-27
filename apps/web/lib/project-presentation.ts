import type { Project } from "./api";

type ProjectPresentation = {
  label: string;
  tone: "neutral" | "accent" | "warning" | "success" | "error";
  action: string;
  href: string;
  needsAttention: boolean;
};

export function presentProject(project: Project): ProjectPresentation {
  const base = `/projects/${project.id}`;
  const states: Record<
    string,
    Omit<ProjectPresentation, "href" | "needsAttention">
  > = {
    draft: { label: "Draft", tone: "neutral", action: "Shape your idea" },
    planning: {
      label: "Planning in progress",
      tone: "accent",
      action: "Open planning",
    },
    awaiting_approval: {
      label: "Needs your approval",
      tone: "warning",
      action: "Review blueprint",
    },
    approved: {
      label: "Ready to build",
      tone: "accent",
      action: "Continue to build",
    },
    building: {
      label: "Build in progress",
      tone: "accent",
      action: "View build",
    },
    testing: {
      label: "Validation in progress",
      tone: "accent",
      action: "View validation",
    },
    completed: {
      label: "Ready to explore",
      tone: "success",
      action: "Explore application",
    },
    failed: {
      label: "Needs attention",
      tone: "error",
      action: "Review project",
    },
    cancelled: { label: "Cancelled", tone: "neutral", action: "Open project" },
    archived: { label: "Archived", tone: "neutral", action: "Open project" },
  };
  const state = states[project.status] ?? {
    label: "Project",
    tone: "neutral" as const,
    action: "Open project",
  };
  return {
    ...state,
    href:
      project.status === "completed"
        ? `${base}/explorer`
        : ["building", "testing"].includes(project.status)
          ? `${base}/build`
          : base,
    needsAttention: ["awaiting_approval", "failed"].includes(project.status),
  };
}

export function projectCover(id: string): "plum" | "sage" | "ember" {
  const hash = Array.from(id).reduce(
    (value, character) => value + character.charCodeAt(0),
    0,
  );
  return (["plum", "sage", "ember"] as const)[hash % 3];
}

export function formatProjectDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Update time unavailable";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}
