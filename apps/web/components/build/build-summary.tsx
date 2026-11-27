"use client";

import Link from "next/link";
import { useRef } from "react";
import { motion, useReducedMotion } from "motion/react";
import {
  ArrowRight,
  CheckCheck,
  CircleAlert,
  ExternalLink,
  LoaderCircle,
  Pause,
  Play,
  RotateCcw,
  Square,
} from "lucide-react";
import { api } from "@/lib/api";
import { formatProjectDate } from "@/lib/project-presentation";
import {
  BUILD_STAGES,
  completedStages,
  stageLabel,
} from "./build-presentation";
import { DownloadButton } from "./download-button";
import type { BuildTimelineState } from "./use-build-timeline";

export function BuildSummary({ state }: { state: BuildTimelineState }) {
  const build = state.build!;
  const reducedMotion = useReducedMotion();
  const dialog = useRef<HTMLDialogElement>(null);
  const done = completedStages(build);
  const totalStages = BUILD_STAGES.length;
  const disabled = state.busy !== null || !!state.intent || !!state.loadError;
  const complete = build.status === "completed";
  const failed = build.status === "failed";
  const latestCompleted = state.builds.find(
    (row) => row.status === "completed",
  );
  const title = complete
    ? "Your application is ready to explore."
    : failed
      ? "This build needs a little attention."
      : build.status === "paused"
        ? "Paused, with a clear path forward."
        : build.status === "cancelled"
          ? "This build has been cancelled."
          : build.status === "pending"
            ? "Your build is ready to begin."
            : stageLabel(build.current_stage);
  const text = complete
    ? "Open the preview, inspect the validation evidence, or download this build."
    : failed
      ? "Read the stage error below, then retry from the stage that needs work."
      : build.status === "paused"
        ? "Review any pending approvals, then resume when you’re ready."
        : build.status === "cancelled"
          ? "The recorded stages remain available. Return to the blueprint to start another build."
          : build.status === "pending"
            ? "Start the approved build to begin composing your application."
            : "Progress comes from the build service. Pause or cancel requests take effect at a stage boundary.";
  const busyIcon = (
    <LoaderCircle size={16} className="coven-spin" aria-hidden="true" />
  );
  return (
    <>
      <section
        className={`coven-build-summary ${failed ? "has-failure" : ""} ${complete ? "is-complete" : ""}`}
        aria-labelledby="build-status-title"
      >
        <div className="coven-build-summary-icon">
          {complete ? (
            <CheckCheck size={28} strokeWidth={1.5} aria-hidden="true" />
          ) : failed ? (
            <CircleAlert size={28} aria-hidden="true" />
          ) : build.status === "running" ? (
            <LoaderCircle size={28} className="coven-spin" aria-hidden="true" />
          ) : build.status === "paused" ? (
            <Pause size={28} aria-hidden="true" />
          ) : (
            <Square size={25} aria-hidden="true" />
          )}
        </div>
        <div className="coven-build-summary-copy">
          <h2 id="build-status-title">{title}</h2>
          <p>{text}</p>
          <div
            className="coven-build-progress"
            role="progressbar"
            aria-label="Build stages completed"
            aria-valuemin={0}
            aria-valuemax={totalStages}
            aria-valuenow={done}
            aria-valuetext={`${done} of ${totalStages} stages complete`}
          >
            <motion.div
              initial={false}
              animate={{ width: `${(done / totalStages) * 100}%` }}
              transition={{
                duration: reducedMotion ? 0 : 0.4,
                ease: "easeOut",
              }}
            />
          </div>
          <div className="coven-build-progress-label">
            <span>
              {done} of {totalStages} stages complete
            </span>
            <span>{Math.round((done / totalStages) * 100)}%</span>
          </div>
          {state.intent && (
            <p className="coven-control-pending" role="status">
              {busyIcon}
              {
                (
                  {
                    pause: "Pause requested; waiting for the current stage.",
                    cancel: "Cancellation requested; awaiting confirmation.",
                    resume: "Resume requested; waiting for progress.",
                    run: "Start requested; waiting for progress.",
                    retry: "Retry requested; waiting for progress.",
                  } as Record<string, string>
                )[state.intent.label]
              }
            </p>
          )}
        </div>
        <div className="coven-build-actions">
          {complete ? (
            <>
              <a
                href={api.previewUrl(build.id)}
                className="coven-button"
                target="_blank"
                rel="noreferrer"
              >
                Preview this build
                <ExternalLink size={15} aria-hidden="true" />
              </a>
              {latestCompleted?.id === build.id && (
                <Link
                  href={`/projects/${build.project_id}/explorer`}
                  className="coven-secondary-button"
                >
                  Source & customize
                  <ArrowRight size={15} aria-hidden="true" />
                </Link>
              )}
            </>
          ) : (
            <>
              {build.status === "pending" && (
                <button
                  type="button"
                  className="coven-button"
                  disabled={disabled}
                  onClick={() => state.control("run")}
                >
                  {state.busy === "run" ? (
                    busyIcon
                  ) : (
                    <Play size={16} aria-hidden="true" />
                  )}
                  {state.busy === "run" ? "Starting…" : "Start build"}
                </button>
              )}
              {build.status === "running" && (
                <button
                  type="button"
                  className="coven-secondary-button"
                  disabled={disabled}
                  onClick={() => state.control("pause")}
                >
                  {state.busy === "pause" ? (
                    busyIcon
                  ) : (
                    <Pause size={16} aria-hidden="true" />
                  )}
                  {state.busy === "pause" ? "Requesting pause…" : "Pause build"}
                </button>
              )}
              {build.status === "paused" && (
                <button
                  type="button"
                  className="coven-button"
                  disabled={disabled}
                  onClick={() => state.control("resume")}
                >
                  {state.busy === "resume" ? (
                    busyIcon
                  ) : (
                    <Play size={16} aria-hidden="true" />
                  )}
                  {state.busy === "resume" ? "Resuming…" : "Resume build"}
                </button>
              )}
              {failed && (
                <button
                  type="button"
                  className="coven-button"
                  disabled={disabled}
                  onClick={() => state.control("retry")}
                >
                  {state.busy === "retry" ? (
                    busyIcon
                  ) : (
                    <RotateCcw size={16} aria-hidden="true" />
                  )}
                  {state.busy === "retry"
                    ? "Requesting retry…"
                    : "Retry failed stage"}
                </button>
              )}
              {["pending", "running", "paused"].includes(build.status) && (
                <button
                  type="button"
                  className="coven-reject-button"
                  disabled={disabled}
                  onClick={() => dialog.current?.showModal()}
                >
                  <Square size={14} aria-hidden="true" />
                  Cancel build
                </button>
              )}
              {build.status === "cancelled" && (
                <Link
                  href={`/projects/${build.project_id}?view=blueprint`}
                  className="coven-button"
                >
                  Return to blueprint
                  <ArrowRight size={15} aria-hidden="true" />
                </Link>
              )}
            </>
          )}
        </div>
        <div className="coven-build-record">
          <span>
            {build.started_at ? (
              <>
                Started{" "}
                <time dateTime={build.started_at}>
                  {formatProjectDate(build.started_at)}
                </time>
              </>
            ) : (
              "Not started"
            )}
          </span>
          {build.completed_at && (
            <span>
              Finished{" "}
              <time dateTime={build.completed_at}>
                {formatProjectDate(build.completed_at)}
              </time>
            </span>
          )}
          <span>{build.repair_attempts} repair attempts</span>
          <details>
            <summary>Build identifiers</summary>
            <p>
              Build: <code>{build.id}</code>
            </p>
            <p>
              Blueprint: <code>{build.blueprint_version_id}</code>
            </p>
          </details>
        </div>
        {build.failure_summary && (
          <div
            className={`coven-build-failure ${failed ? "error" : "warning"}`}
          >
            <CircleAlert size={17} aria-hidden="true" />
            <p>{build.failure_summary}</p>
          </div>
        )}
        {complete && (
          <div className="coven-build-downloads">
            <DownloadButton
              key={`code-${build.id}`}
              url={api.codeDownloadUrl(build.id)}
              label="Download source (.zip)"
              filename="reforge-source.zip"
            />
            <DownloadButton
              key={`exe-${build.id}`}
              url={api.executableDownloadUrl(build.id)}
              label="Download runnable bundle"
              filename="reforge-application"
            />
            <p>The runnable format depends on the build environment.</p>
          </div>
        )}
      </section>
      <dialog
        ref={dialog}
        className="coven-build-dialog"
        aria-labelledby="cancel-title"
        aria-describedby="cancel-description"
      >
        <h2 id="cancel-title">Cancel this build?</h2>
        <p id="cancel-description">
          This stops the remaining work. Recorded stages and artifacts stay
          available. You can start another build from the approved blueprint.
        </p>
        <form method="dialog">
          <button className="coven-secondary-button" type="submit" autoFocus>
            Keep building
          </button>
          <button
            className="coven-cancel-confirm"
            type="button"
            onClick={() => {
              dialog.current?.close();
              state.control("cancel");
            }}
          >
            Cancel build
          </button>
        </form>
      </dialog>
    </>
  );
}
