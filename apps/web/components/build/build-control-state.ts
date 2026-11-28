import type { Build } from "../../lib/api";

export type ControlAction = "pause" | "cancel" | "resume" | "run" | "retry";

export type ControlIntent = {
  buildId: string;
  action: ControlAction;
  phase: "accepted_waiting" | "delayed";
  startedAt: number;
  targetStage?: string | null;
  baselineStatus: string;
  baselineStageAttempts?: number;
  baselineStageStatus?: string;
  source: "user" | "server";
};

export type ControlEvaluation =
  | { outcome: "pending" }
  | { outcome: "confirmed"; notice: string; shouldHaptic: boolean }
  | { outcome: "superseded"; notice: string };

export function evaluateControlIntent(
  intent: ControlIntent,
  build: Build | null,
): ControlEvaluation {
  if (!build || build.id !== intent.buildId) {
    return { outcome: "superseded", notice: "" };
  }

  switch (intent.action) {
    case "pause": {
      if (build.status === "paused") {
        return {
          outcome: "confirmed",
          notice: "Build paused. Review any pending approvals before resuming.",
          shouldHaptic: true,
        };
      }
      if (
        build.status === "completed" ||
        build.status === "failed" ||
        build.status === "cancelled"
      ) {
        return {
          outcome: "superseded",
          notice: `Build ${build.status} before the pause request took effect.`,
        };
      }
      return { outcome: "pending" };
    }
    case "cancel": {
      if (build.status === "cancelled") {
        return {
          outcome: "confirmed",
          notice:
            "Build cancelled. Recorded stages and artifacts remain available.",
          shouldHaptic: true,
        };
      }
      if (build.status === "completed" || build.status === "failed") {
        return {
          outcome: "superseded",
          notice: `Build ${build.status} before cancellation took effect.`,
        };
      }
      return { outcome: "pending" };
    }
    case "resume":
    case "run": {
      if (build.status === "running") {
        return {
          outcome: "confirmed",
          notice: "Build running. Live progress will continue below.",
          shouldHaptic: false,
        };
      }
      if (build.status === "completed") {
        return {
          outcome: "confirmed",
          notice: "Build complete. The preview and downloads are ready.",
          shouldHaptic: false,
        };
      }
      if (build.status === "failed" || build.status === "cancelled") {
        return {
          outcome: "superseded",
          notice: "",
        };
      }
      return { outcome: "pending" };
    }
    case "retry": {
      if (build.status === "running") {
        return {
          outcome: "confirmed",
          notice: "Retry running. Progress will continue below.",
          shouldHaptic: false,
        };
      }
      if (build.status === "completed") {
        return {
          outcome: "confirmed",
          notice: "Build complete. The preview and downloads are ready.",
          shouldHaptic: false,
        };
      }
      if (build.status === "cancelled") {
        return {
          outcome: "superseded",
          notice: "Build was cancelled.",
        };
      }
      if (intent.targetStage) {
        const stageInfo = build.stages?.[intent.targetStage];
        const attempts = stageInfo?.attempts ?? 0;
        const baselineAttempts = intent.baselineStageAttempts ?? 0;
        if (attempts > baselineAttempts) {
          if (build.status === "failed") {
            return {
              outcome: "superseded",
              notice: "The retried stage ran and needs attention.",
            };
          }
          return {
            outcome: "confirmed",
            notice: "Retry running. Progress will continue below.",
            shouldHaptic: false,
          };
        }
        if (
          intent.baselineStageStatus === "failed" &&
          (stageInfo?.status === "running" || stageInfo?.status === "completed")
        ) {
          return {
            outcome: "confirmed",
            notice: "Retry running. Progress will continue below.",
            shouldHaptic: false,
          };
        }
      }
      return { outcome: "pending" };
    }
  }
}

export function deriveServerPendingIntent(
  build: Build | null,
): ControlIntent | null {
  if (!build || build.status !== "running") return null;
  if (build.cancel_requested) {
    return {
      buildId: build.id,
      action: "cancel",
      phase: "accepted_waiting",
      startedAt: Date.now(),
      baselineStatus: build.status,
      source: "server",
    };
  }
  if (build.pause_requested) {
    return {
      buildId: build.id,
      action: "pause",
      phase: "accepted_waiting",
      startedAt: Date.now(),
      baselineStatus: build.status,
      source: "server",
    };
  }
  return null;
}

export function controlPendingText(
  intent: ControlIntent,
  currentStageLabel?: string,
): string {
  const stageSuffix =
    currentStageLabel && currentStageLabel !== "Waiting to start"
      ? ` (${currentStageLabel})`
      : "";
  if (intent.phase === "delayed") {
    return (
      {
        pause: `Pause request accepted; still waiting for the current stage boundary${stageSuffix}. Refresh to verify before trying again.`,
        cancel: `Cancellation request accepted; still waiting for the stage boundary to settle${stageSuffix}. Refresh to verify before trying again.`,
        resume:
          "Resume request accepted; waiting for the worker to pick up the build. Refresh to verify.",
        run: "Start request accepted; waiting for the worker to begin. Refresh to verify.",
        retry:
          "Retry request accepted; waiting for the stage to restart. Refresh to verify.",
      } as Record<ControlAction, string>
    )[intent.action];
  }
  return (
    {
      pause: `Pause request accepted — waiting for a stage boundary${stageSuffix}.`,
      cancel: `Cancellation request accepted — waiting for a stage boundary${stageSuffix}.`,
      resume: "Resume request accepted — waiting for the next stage to begin.",
      run: "Start request accepted — waiting for the build to begin.",
      retry: "Retry request accepted — waiting for the selected stage to start.",
    } as Record<ControlAction, string>
  )[intent.action];
}
