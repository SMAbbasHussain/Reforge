"use client";

import {
  Check,
  ChevronDown,
  Circle,
  CircleAlert,
  LoaderCircle,
  RotateCcw,
} from "lucide-react";
import type { BuildTimelineState } from "./use-build-timeline";
import { BUILD_STAGES, stageDuration } from "./build-presentation";

export function BuildStageList({ state }: { state: BuildTimelineState }) {
  const build = state.build!;
  const disabled = state.busy !== null || !!state.intent || !!state.loadError;
  return (
    <section className="coven-build-stages" aria-labelledby="stages-title">
      <div className="coven-section-heading">
        <div>
          <h2 id="stages-title">The build, step by step.</h2>
          <p>Open any stage to inspect its result and execution details.</p>
        </div>
        <span>{BUILD_STAGES.length} stages</span>
      </div>
      <ol>
        {BUILD_STAGES.map((stage, index) => {
          const info = build.stages[stage.key];
          const status = info?.status ?? "pending";
          const running = status === "running" && build.status === "running";
          const current =
            build.current_stage === stage.key &&
            !["completed", "cancelled"].includes(build.status);
          const label =
            status === "completed"
              ? "Complete"
              : status === "failed"
                ? "Failed"
                : running
                  ? "In progress"
                  : status === "running" && build.status === "paused"
                    ? "Paused"
                    : status === "running" && build.status === "cancelled"
                      ? "Stopped"
                      : build.status === "cancelled"
                        ? "Not run"
                        : "Waiting";
          const duration = stageDuration(info);
          const canRetry =
            ["failed", "paused"].includes(build.status) &&
            ["completed", "failed"].includes(status);
          return (
            <li
              key={stage.key}
              className={`coven-build-stage ${status === "completed" ? "complete" : ""} ${status === "failed" ? "failed" : ""} ${current ? "current" : ""}`}
            >
              <details>
                <summary>
                  <span className="coven-stage-symbol">
                    {status === "completed" ? (
                      <Check size={16} aria-hidden="true" />
                    ) : status === "failed" ? (
                      <CircleAlert size={16} aria-hidden="true" />
                    ) : running ? (
                      <LoaderCircle
                        size={16}
                        className="coven-spin"
                        aria-hidden="true"
                      />
                    ) : (
                      <Circle size={13} aria-hidden="true" />
                    )}
                  </span>
                  <span className="coven-stage-index">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <strong>{stage.label}</strong>
                  <span className="coven-stage-state">{label}</span>
                  {duration && (
                    <time className="coven-stage-duration">{duration}</time>
                  )}
                  <ChevronDown
                    size={14}
                    className="coven-stage-chevron"
                    aria-hidden="true"
                  />
                </summary>
                <div className="coven-stage-detail">
                  <p>{stage.description}</p>
                  <dl>
                    <div>
                      <dt>Status</dt>
                      <dd>{label}</dd>
                    </div>
                    <div>
                      <dt>Attempts</dt>
                      <dd>{info?.attempts ?? "Not started"}</dd>
                    </div>
                    {duration && (
                      <div>
                        <dt>Recorded duration</dt>
                        <dd>{duration}</dd>
                      </div>
                    )}
                  </dl>
                  {info?.error && (
                    <pre className="coven-stage-error">{info.error}</pre>
                  )}
                  {canRetry && (
                    <div className="coven-stage-retry">
                      <p>
                        Retrying here reruns this stage and every stage after
                        it.
                      </p>
                      <button
                        type="button"
                        className="coven-secondary-button"
                        disabled={disabled}
                        onClick={() => state.control("retry", stage.key)}
                      >
                        <RotateCcw size={14} aria-hidden="true" />
                        Retry from this stage
                      </button>
                    </div>
                  )}
                </div>
              </details>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
