"use client";

import {
  Check,
  ChevronDown,
  Circle,
  CircleAlert,
  Info,
  LoaderCircle,
  RotateCcw,
} from "lucide-react";
import type { BuildTimelineState } from "./use-build-timeline";
import { resolveBuildStagePlan, stageDuration } from "./build-presentation";

export function BuildStageList({ state }: { state: BuildTimelineState }) {
  const build = state.build!;
  const disabled = state.busy !== null || !!state.intent || !!state.loadError;
  const stagePlan = resolveBuildStagePlan(build);

  return (
    <section className="coven-build-stages" aria-labelledby="stages-title">
      <div className="coven-section-heading">
        <div>
          <h2 id="stages-title">The build, step by step.</h2>
          <p>Open any stage to inspect its result and execution details.</p>
        </div>
        <span>
          {stagePlan.stages.length} stages
          {stagePlan.pipelineVersion
            ? ` · v${stagePlan.pipelineVersion}`
            : stagePlan.isLegacyDerived
              ? " · recorded plan"
              : ""}
        </span>
      </div>
      <ol>
        {stagePlan.stages.map((stage, index) => {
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
                        aria-busy={state.busy === "retry"}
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
      {stagePlan.omittedCurrentStages.length > 0 && (
        <details className="coven-legacy-stages-note">
          <summary>
            <Info size={14} aria-hidden="true" />
            <span>
              {stagePlan.omittedCurrentStages.length} newer pipeline{" "}
              {stagePlan.omittedCurrentStages.length === 1
                ? "stage"
                : "stages"}{" "}
              did not apply to this build
            </span>
            <ChevronDown
              size={14}
              className="coven-stage-chevron"
              aria-hidden="true"
            />
          </summary>
          <div>
            <p>
              This build completed under an earlier pipeline plan. Newer stages
              below were not part of that plan and are excluded from this
              build’s completion count:
            </p>
            <ul>
              {stagePlan.omittedCurrentStages.map((stage) => (
                <li key={stage.key}>
                  <strong>{stage.label}</strong> — Not in this pipeline version
                </li>
              ))}
            </ul>
          </div>
        </details>
      )}
    </section>
  );
}
