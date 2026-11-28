"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  CircleAlert,
  Hammer,
  LoaderCircle,
  Radio,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { CovenHeader } from "@/components/coven/coven-header";
import {
  ProjectNavigation,
  ProjectWorkflow,
} from "@/components/coven/project-navigation";
import { BuildSummary } from "@/components/build/build-summary";
import { BuildStageList } from "@/components/build/build-stage-list";
import {
  BuildApprovals,
  BuildEvidence,
} from "@/components/build/build-evidence";
import {
  buildLabel,
  buildTone,
  stageLabel,
} from "@/components/build/build-presentation";
import { useBuildTimeline } from "@/components/build/use-build-timeline";
import { formatProjectDate } from "@/lib/project-presentation";

export function BuildTimeline({ projectId }: { projectId: string }) {
  const params = useSearchParams();
  const state = useBuildTimeline(projectId, params.get("build"));
  const build = state.build;
  const feedback = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (state.error) feedback.current?.focus();
  }, [state.error]);
  const blueprint = state.versions.find(
    (row) => row.id === build?.blueprint_version_id,
  );
  const hasBlueprint = !!state.project?.current_blueprint_version_id;
  const latestCompleted = state.builds.find(
    (row) => row.status === "completed",
  );
  const title =
    build?.status === "completed"
      ? "A little idea. A working beginning."
      : build?.status === "failed"
        ? "A small pause. A clear next step."
        : build?.status === "cancelled"
          ? "Every build leaves a trail."
          : "Watch your idea take shape.";
  return (
    <div className="coven-workspace coven-planning coven-build">
      <a href="#build-main" className="coven-skip-link">
        Skip to build timeline
      </a>
      <CovenHeader
        user={state.user}
        onSignOut={() => void state.signOut()}
        signingOut={state.busy === "signout"}
        navigation={
          <ProjectNavigation
            projectId={projectId}
            active="build"
            hasBlueprint={hasBlueprint}
            hasBuild={state.builds.length > 0}
            canExplore={!!latestCompleted}
          />
        }
      />
      <main id="build-main" className="coven-main coven-planning-main">
        <div className="coven-project-context">
          <Link href="/" aria-label="Back to projects">
            <ArrowLeft size={15} aria-hidden="true" />
            Projects
          </Link>
          <ChevronRight size={13} aria-hidden="true" />
          <span>{state.project?.name || "Project workspace"}</span>
          {build && !state.loading && (
            <span className={`coven-status ${buildTone(build.status)}`}>
              {buildLabel(build.status)}
            </span>
          )}
          <button
            type="button"
            className="coven-text-button"
            disabled={state.busy !== null || state.loading}
            aria-busy={state.busy === "refresh"}
            onClick={() => void state.manualRefresh()}
          >
            <RefreshCw
              size={14}
              className={state.busy === "refresh" ? "coven-spin" : ""}
              aria-hidden="true"
            />
            {state.busy === "refresh" ? "Refreshing…" : "Refresh"}
          </button>
        </div>
        <ProjectWorkflow
          projectId={projectId}
          active="build"
          hasBlueprint={hasBlueprint}
          hasBuild={state.builds.length > 0}
          canExplore={!!latestCompleted}
          approved={!!build}
          discovered={build?.stages.candidate_discovery?.status === "completed"}
        />
        <div className="coven-planning-title coven-build-title">
          <div>
            <h1>{title}</h1>
            <p>
              {state.project?.name || "Build workspace"}
              {blueprint && <> · Blueprint v{blueprint.version}</>}
              {build && <> · Build #{build.id.slice(-8)}</>}
            </p>
          </div>
          <div
            className={`coven-build-connection ${state.connection}`}
            role="status"
          >
            <Radio size={15} aria-hidden="true" />
            <span>
              {state.connection === "live"
                ? "Live project updates"
                : state.connection === "connecting"
                  ? "Connecting · polling active"
                  : "Reconnecting · polling active"}
            </span>
          </div>
        </div>
        {state.loadError && (
          <div className="coven-alert" role="alert">
            <CircleAlert size={18} aria-hidden="true" />
            <p>
              {state.loadError}
              {build ? " Showing the last loaded build state." : ""}
            </p>
            <button
              type="button"
              className="coven-text-button"
              disabled={state.busy !== null}
              onClick={() => void state.manualRefresh()}
            >
              Try again
            </button>
          </div>
        )}
        <div
          ref={feedback}
          tabIndex={-1}
          className={state.error ? "coven-action-feedback" : ""}
        >
          {state.error && (
            <div className="coven-alert" role="alert">
              <CircleAlert size={18} aria-hidden="true" />
              <p>{state.error}</p>
            </div>
          )}
        </div>
        <div className="coven-planning-notice" role="status" aria-live="polite">
          {state.notice && (
            <>
              <Check size={17} aria-hidden="true" />
              <span>{state.notice}</span>
            </>
          )}
        </div>
        {state.builds.length > 0 && (
          <div className="coven-build-selector">
            <label htmlFor="build-selection">
              Viewing build
              <select
                id="build-selection"
                value={build?.id ?? ""}
                onChange={(event) => state.selectBuild(event.target.value)}
                disabled={
                  state.loading || state.busy !== null || !!state.intent
                }
              >
                {!build && (
                  <option value="" disabled>
                    Choose a build
                  </option>
                )}
                {state.builds.map((row) => (
                  <option key={row.id} value={row.id}>
                    #{row.id.slice(-8)} · {buildLabel(row.status)} ·{" "}
                    {row.started_at
                      ? formatProjectDate(row.started_at)
                      : "Not started"}
                  </option>
                ))}
              </select>
            </label>
            {state.lastUpdated && (
              <p>
                Last checked{" "}
                <time dateTime={state.lastUpdated}>
                  {formatProjectDate(state.lastUpdated)}
                </time>
              </p>
            )}
          </div>
        )}
        {state.loading ? (
          <div className="coven-route-loading" role="status">
            <LoaderCircle size={21} className="coven-spin" aria-hidden="true" />
            Loading build state…
          </div>
        ) : state.invalidSelection ? (
          <div className="coven-empty">
            <CircleAlert size={30} aria-hidden="true" />
            <h2>This build isn’t in this project.</h2>
            <p>
              Choose a build from the list above, or return to the planning
              workspace.
            </p>
            <Link
              href={`/projects/${projectId}?view=blueprint`}
              className="coven-button"
            >
              Open blueprint
              <ArrowRight size={16} aria-hidden="true" />
            </Link>
          </div>
        ) : build ? (
          <>
            <BuildSummary key={build.id} state={state} />
            <BuildApprovals state={state} />
            <div className="coven-build-layout">
              <BuildStageList state={state} />
              <BuildEvidence key={build.id} state={state} />
            </div>
            <div className="coven-build-bottom-note">
              <ShieldCheck size={16} aria-hidden="true" />
              <p>
                Stage status and validation results come from this build’s
                recorded data.{" "}
                <span>Current stage: {stageLabel(build.current_stage)}.</span>
              </p>
            </div>
          </>
        ) : !state.loadError ? (
          <div className="coven-empty coven-build-empty">
            <Hammer size={34} strokeWidth={1.5} aria-hidden="true" />
            <h2>The next chapter starts with your approval.</h2>
            <p>
              No build has been created yet. Shape your idea, review the
              blueprint, and approve the version you want to build.
            </p>
            <Link
              href={`/projects/${projectId}?view=${hasBlueprint ? "blueprint" : "idea"}`}
              className="coven-button"
            >
              {hasBlueprint ? "Review your blueprint" : "Describe your idea"}
              <ArrowRight size={16} aria-hidden="true" />
            </Link>
          </div>
        ) : null}
        <footer className="coven-planning-footer">
          <span>
            <ShieldCheck size={15} aria-hidden="true" />
            Your idea. Your decisions. Your approval.
          </span>
          <Link href={`/projects/${projectId}?view=blueprint`}>
            Back to blueprint
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </footer>
      </main>
    </div>
  );
}
