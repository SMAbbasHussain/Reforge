import type { Build, StageInfo } from "@/lib/api";

export const BUILD_STAGES = [
  {
    key: "blueprint_validation",
    label: "Validate blueprint",
    description: "Check the approved plan before any composition begins.",
  },
  {
    key: "candidate_discovery",
    label: "Discover candidates",
    description: "Evaluate repositories against the blueprint’s modules.",
  },
  {
    key: "repository_acquisition",
    label: "Acquire repositories",
    description: "Capture the selected source repositories.",
  },
  {
    key: "repository_analysis",
    label: "Analyze repositories",
    description: "Inspect the source, dependencies, and licenses.",
  },
  {
    key: "candidate_selection",
    label: "Select components",
    description: "Choose suitable implementations for each module.",
  },
  {
    key: "extraction_planning",
    label: "Plan extraction",
    description: "Define the source boundaries and integration approach.",
  },
  {
    key: "source_extraction",
    label: "Extract source",
    description: "Prepare the chosen source and package dependencies.",
  },
  {
    key: "contract_generation",
    label: "Generate contracts",
    description: "Define the interfaces between application modules.",
  },
  {
    key: "compatibility_adaptation",
    label: "Adapt compatibility",
    description: "Connect differing models and interfaces.",
  },
  {
    key: "dependency_resolution",
    label: "Resolve dependencies",
    description: "Resolve the libraries required by the composed app.",
  },
  {
    key: "module_integration",
    label: "Integrate modules",
    description: "Assemble the application from its components.",
  },
  {
    key: "unit_validation",
    label: "Validate individual modules",
    description: "Run the configured unit validation checks.",
  },
  {
    key: "integration_validation",
    label: "Validate integration",
    description: "Check that the assembled modules work together.",
  },
  {
    key: "security_validation",
    label: "Review security",
    description: "Run the build’s configured security checks.",
  },
  {
    key: "end_to_end_validation",
    label: "Validate end to end",
    description: "Run the configured application flow checks.",
  },
  {
    key: "product_verification",
    label: "Verify against requirements",
    description:
      "Compare the built product and modules against your requirements, auto-correcting mismatches.",
  },
  {
    key: "codebase_cleanup",
    label: "Clean up unused code",
    description:
      "Remove unused files, temporary patches, dead imports, and stale references before packaging.",
  },
  {
    key: "artifact_packaging",
    label: "Package application",
    description: "Prepare the source, manifest, and application artifacts.",
  },
] as const;

export function stageLabel(key: string | null | undefined) {
  return (
    BUILD_STAGES.find((stage) => stage.key === key)?.label ??
    key?.replaceAll("_", " ") ??
    "Waiting to start"
  );
}
export function completedStages(build: Build) {
  return BUILD_STAGES.filter(
    (stage) => build.stages[stage.key]?.status === "completed",
  ).length;
}
export function stageDuration(info: StageInfo | undefined) {
  let duration = info?.duration_ms;
  if (typeof duration !== "number" && info?.started_at && info?.completed_at)
    duration = Date.parse(info.completed_at) - Date.parse(info.started_at);
  if (
    typeof duration !== "number" ||
    !Number.isFinite(duration) ||
    duration < 0
  )
    return null;
  return duration < 1000
    ? `${Math.round(duration)} ms`
    : `${(duration / 1000).toFixed(1)} s`;
}
export function buildTone(status: string) {
  return status === "completed"
    ? "success"
    : status === "failed"
      ? "error"
      : status === "paused"
        ? "warning"
        : ["running", "pending"].includes(status)
          ? "accent"
          : "neutral";
}
export function buildLabel(status: string) {
  return (
    (
      {
        completed: "Build complete",
        failed: "Needs attention",
        paused: "Build paused",
        running: "Build in progress",
        pending: "Ready to start",
        cancelled: "Build cancelled",
      } as Record<string, string>
    )[status] ?? status
  );
}
