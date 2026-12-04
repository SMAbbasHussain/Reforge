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
import type { CheckProgress, StageDetail } from "@/lib/api";
import type { BuildTimelineState } from "./use-build-timeline";
import { resolveBuildStagePlan, stageDuration } from "./build-presentation";

const DETAIL_LABELS: Record<string, string> = {
  alignment_score: "Alignment score",
  satisfied: "Requirements satisfied",
  summary: "Verification summary",
  auto_repaired: "Auto repaired",
  mismatches: "Mismatches",
  missing_features: "Missing features",
  requirements_checked: "Requirements checked",
  modules_checked: "Modules checked",
  extracted_files: "Files extracted",
  extracted_lines: "Extracted lines",
  generated_glue_lines: "Generated glue lines",
  total_lines: "Total lines",
  removed_files: "Files removed",
  removed_modules: "Modules removed",
  pruned_references: "References pruned",
  conflicts: "Conflicts",
  adapters: "Adapters written",
  scaffold_files: "Scaffold files",
  ui_generated: "UI files",
  files: "Files written",
  dependencies: "Dependencies",
  modules_in_app: "Modules wired into app",
  integrated: "Modules integrated",
  deferred: "Modules deferred",
  cloned_count: "Repositories cloned",
  reuse_mode_count: "Package/API reuse modules",
  analyzed_count: "Snapshots analyzed",
  searched: "Modules searched",
  selected: "Repositories selected",
  planned: "Planned extractions",
  cloned: "Repositories cloned",
  analyzed: "Snapshots analyzed",
  modules: "Modules extracted",
  integration_order: "Integration order",
  composition_strategies: "Composition strategies",
  user_repositories: "User repositories",
  modules_searched: "Modules searched",
  command: "Command",
};

const LIST_KEYS = new Set([
  "mismatches",
  "missing_features",
  "requirements_checked",
  "modules_checked",
  "removed_modules",
  "modules_in_app",
  "integrated",
  "deferred",
  "integration_order",
  "user_repositories",
  "modules_searched",
  "ui_generated",
]);

function formatDetailValue(key: string, value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "string") return value;
  if (typeof value === "number") return String(value);
  if (Array.isArray(value)) {
    if (value.length === 0) return "None";
    if (LIST_KEYS.has(key)) {
      const items = value.map((item) =>
        typeof item === "object" && item !== null
          ? JSON.stringify(item)
          : String(item),
      );
      const shown = items.slice(0, 6).join(", ");
      return items.length > 6 ? `${shown} +${items.length - 6} more` : shown;
    }
    return `${value.length}`;
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) return "None";
    return entries
      .slice(0, 8)
      .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
      .join(", ");
  }
  return String(value);
}

function isSummaryKey(key: string): boolean {
  return (
    key !== "checks" &&
    key !== "current_check" &&
    key !== "checks_passed" &&
    key !== "checks_failed" &&
    !["searched", "selected", "planned", "cloned", "analyzed", "modules"].includes(
      key,
    )
  );
}

function CheckRow({ check }: { check: CheckProgress }) {
  const passed = check.status === "passed";
  const failed = check.status === "failed";
  return (
    <li>
      <span className="coven-stage-symbol">
        {passed ? (
          <Check size={14} aria-hidden="true" />
        ) : failed ? (
          <CircleAlert size={14} aria-hidden="true" />
        ) : (
          <LoaderCircle size={14} className="coven-spin" aria-hidden="true" />
        )}
      </span>
      <strong>{check.check}</strong>
      <span className="coven-stage-state">
        {passed ? "Passed" : failed ? "Failed" : "Running"}
        {typeof check.exit_code === "number" && check.exit_code !== 0
          ? ` · exit ${check.exit_code}`
          : ""}
      </span>
      {failed && check.output ? (
        <pre className="coven-stage-error">{check.output}</pre>
      ) : null}
    </li>
  );
}

function StageLiveDetail({ detail }: { detail: StageDetail | undefined }) {
  if (!detail) return null;
  const checks = detail.checks ?? [];
  const summaryEntries = Object.entries(detail).filter(
    ([key, value]) => isSummaryKey(key) && value !== null && value !== undefined,
  );
  const progressEntries = Object.entries(detail).filter(
    ([key, value]) =>
      !isSummaryKey(key) && Array.isArray(value) && value.length > 0,
  );
  if (checks.length === 0 && summaryEntries.length === 0 && progressEntries.length === 0)
    return null;
  return (
    <div className="coven-stage-live">
      {detail.current_check ? (
        <p className="coven-stage-current">
          <LoaderCircle size={14} className="coven-spin" aria-hidden="true" />
          Running: <strong>{detail.current_check}</strong>
        </p>
      ) : null}
      {checks.length > 0 && (
        <ul className="coven-stage-checks">
          {checks.map((check) => (
            <CheckRow key={check.check} check={check} />
          ))}
        </ul>
      )}
      {summaryEntries.length > 0 && (
        <dl>
          {summaryEntries.map(([key, value]) => (
            <div key={key}>
              <dt>{DETAIL_LABELS[key] ?? key}</dt>
              <dd>{formatDetailValue(key, value)}</dd>
            </div>
          ))}
        </dl>
      )}
      {progressEntries.map(([key, value]) => (
        <details key={key} className="coven-stage-progress-list">
          <summary>
            {DETAIL_LABELS[key] ?? key}{" "}
            <span className="coven-stage-state">{(value as unknown[]).length}</span>
          </summary>
          <ul>
            {(value as unknown[]).map((item, index) => (
              <li key={index}>
                {typeof item === "object" && item !== null
                  ? Object.entries(item as Record<string, unknown>)
                      .map(([k, v]) => `${k}: ${String(v)}`)
                      .join(" · ")
                  : String(item)}
              </li>
            ))}
          </ul>
        </details>
      ))}
    </div>
  );
}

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
                  <StageLiveDetail
                    detail={
                      state.stageDetails?.[build.id]?.[stage.key] ??
                      info?.detail
                    }
                  />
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
