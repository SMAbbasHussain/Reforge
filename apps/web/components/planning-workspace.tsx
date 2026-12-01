"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Boxes,
  Check,
  ChevronRight,
  CircleAlert,
  LoaderCircle,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { clearProjectDrafts } from "@/lib/draft-storage";
import { CovenHeader } from "@/components/coven/coven-header";
import {
  ProjectNavigation,
  ProjectWorkflow,
} from "@/components/coven/project-navigation";
import { presentProject } from "@/lib/project-presentation";
import { useProjectPlanning } from "@/components/planning/use-project-planning";
import { IdeaIntake } from "@/components/planning/idea-intake";
import { BlueprintReview } from "@/components/planning/blueprint-review";
import { ApprovalPanel } from "@/components/planning/approval-panel";
import { CandidateDiscovery } from "@/components/planning/candidate-discovery";

export function PlanningWorkspace({ projectId }: { projectId: string }) {
  const router = useRouter();
  const state = useProjectPlanning(projectId);
  const params = useSearchParams();
  const requestedView = params.get("view");
  const view =
    requestedView === "idea"
      ? "idea"
      : state.current
        ? requestedView === "discovery"
          ? "discovery"
          : "blueprint"
        : "idea";
  const base = `/projects/${projectId}`;
  const heading = useRef<HTMLHeadingElement>(null);
  const feedback = useRef<HTMLDivElement>(null);
  const leaveDialog = useRef<HTMLDialogElement>(null);
  const deleteDialog = useRef<HTMLDialogElement>(null);
  const [pendingNavHref, setPendingNavHref] = useState<string | null>(null);
  const [deletingProject, setDeletingProject] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const hasLoaded = !!state.data;
  useEffect(() => {
    if (hasLoaded) heading.current?.focus({ preventScroll: true });
  }, [view, hasLoaded]);
  useEffect(() => {
    if (state.error) feedback.current?.focus();
  }, [state.error]);

  function handleNavigationAttempt(event: MouseEvent<HTMLDivElement>) {
    if (
      !state.hasUnsavedChanges ||
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    ) {
      return;
    }
    const anchor = (event.target as HTMLElement | null)?.closest(
      "a[href]",
    ) as HTMLAnchorElement | null;
    if (!anchor || anchor.hasAttribute("download") || anchor.target === "_blank")
      return;
    let targetUrl: URL;
    try {
      targetUrl = new URL(anchor.href, window.location.href);
    } catch {
      return;
    }
    if (
      targetUrl.origin === window.location.origin &&
      targetUrl.pathname !== window.location.pathname
    ) {
      event.preventDefault();
      event.stopPropagation();
      setPendingNavHref(
        `${targetUrl.pathname}${targetUrl.search}${targetUrl.hash}`,
      );
      leaveDialog.current?.showModal();
    }
  }

  const title =
    view === "idea"
      ? "What shall we bring to life?"
      : view === "discovery"
        ? "Good ideas deserve good foundations."
        : "A little vision. A clear plan.";
  const description =
    view === "idea"
      ? "You bring the idea. We’ll help you find its shape."
      : view === "discovery"
        ? "Explore the components that could bring your blueprint to life."
        : "Make sure the blueprint feels like your idea before the build begins.";
  return (
    <div
      className="coven-workspace coven-planning"
      onClickCapture={handleNavigationAttempt}
    >
      <a className="coven-skip-link" href="#planning-main">
        Skip to planning
      </a>
      <CovenHeader
        user={state.data?.user ?? null}
        onSignOut={() => void state.signOut()}
        signingOut={state.busy === "signout"}
        navigation={
          <ProjectNavigation
            projectId={projectId}
            active={view}
            hasBlueprint={!!state.current}
            hasBuild={!!state.latestBuild}
            canExplore={state.latestBuild?.status === "completed"}
          />
        }
      />
      <main id="planning-main" className="coven-main coven-planning-main">
        <div className="coven-project-context">
          <Link href="/" aria-label="Back to projects">
            <ArrowLeft size={15} aria-hidden="true" />
            Projects
          </Link>
          <ChevronRight size={13} aria-hidden="true" />
          <span>{state.data?.project.name || "Project workspace"}</span>
          {state.data && (
            <span
              className={`coven-status ${presentProject(state.data.project).tone}`}
            >
              {presentProject(state.data.project).label}
            </span>
          )}
          {state.hasUnsavedChanges && (
            <span className="coven-draft-badge is-unsaved" role="status">
              Unsaved draft
            </span>
          )}
          <button
            type="button"
            className="coven-text-button"
            onClick={() => void state.refresh()}
            disabled={state.busy !== null || state.loading}
            aria-busy={state.busy === "refresh"}
          >
            <RefreshCw
              size={14}
              className={state.busy === "refresh" ? "coven-spin" : ""}
              aria-hidden="true"
            />
            {state.busy === "refresh" ? "Refreshing…" : "Refresh"}
          </button>
          <button
            type="button"
            className="coven-text-button coven-danger-link"
            onClick={() => {
              setDeleteError("");
              deleteDialog.current?.showModal();
            }}
            disabled={deletingProject || state.loading}
          >
            <Trash2 size={14} aria-hidden="true" />
            Delete project
          </button>
        </div>
        {state.data && (
          <ProjectWorkflow
            projectId={projectId}
            active={view}
            hasBlueprint={!!state.current}
            hasBuild={!!state.latestBuild}
            canExplore={state.latestBuild?.status === "completed"}
            approved={state.approved}
          />
        )}
        <div className="coven-planning-title">
          <h1 ref={heading} tabIndex={-1}>
            {title}
          </h1>
          <p>{description}</p>
        </div>
        {state.loadError && (
          <div className="coven-alert" role="alert">
            <CircleAlert size={18} aria-hidden="true" />
            <p>{state.loadError}</p>
            <button
              type="button"
              className="coven-text-button"
              onClick={() => void state.refresh()}
              disabled={state.busy !== null}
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
              <div>
                <p>{state.error}</p>
                {state.errorDetails && (
                  <details>
                    <summary>Technical error details</summary>
                    <pre>{state.errorDetails}</pre>
                  </details>
                )}
              </div>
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
        {state.loading ? (
          <div className="coven-route-loading" role="status">
            <LoaderCircle size={21} className="coven-spin" aria-hidden="true" />
            Loading your planning workspace…
          </div>
        ) : state.data ? (
          <>
            {view === "idea" ? (
              <IdeaIntake state={state} />
            ) : (
              <div className="coven-review-layout">
                {view === "discovery" ? (
                  <CandidateDiscovery state={state} />
                ) : (
                  <BlueprintReview state={state} />
                )}
                <ApprovalPanel state={state} />
              </div>
            )}
            <footer className="coven-planning-footer">
              <span>
                <ShieldCheck size={15} aria-hidden="true" />
                Your idea. Your decisions. Your approval.
              </span>
              {view === "idea" && state.current ? (
                <Link href={`${base}?view=blueprint`}>
                  Review blueprint v{state.current.version}
                  <ArrowRight size={15} aria-hidden="true" />
                </Link>
              ) : view === "blueprint" ? (
                <Link href={`${base}?view=discovery`}>
                  Explore building blocks
                  <Boxes size={16} aria-hidden="true" />
                </Link>
              ) : (
                <Link href="/">
                  Back to projects
                  <ArrowRight size={15} aria-hidden="true" />
                </Link>
              )}
            </footer>
          </>
        ) : null}
      </main>
      <dialog
        ref={leaveDialog}
        className="coven-build-dialog"
        aria-labelledby="unsaved-leave-title"
        aria-describedby="unsaved-leave-desc"
      >
        <h2 id="unsaved-leave-title">Leave with unsaved changes?</h2>
        <p id="unsaved-leave-desc">
          Your edited idea, repository links, or blueprint JSON have not been
          submitted yet. Keeping your local draft lets you restore them when you
          return.
        </p>
        <form method="dialog">
          <button
            className="coven-secondary-button"
            type="submit"
            autoFocus
            onClick={() => setPendingNavHref(null)}
          >
            Stay here
          </button>
          <button
            className="coven-secondary-button"
            type="button"
            onClick={() => {
              const href = pendingNavHref;
              setPendingNavHref(null);
              leaveDialog.current?.close();
              if (href) router.push(href);
            }}
          >
            Leave (keep local draft)
          </button>
          <button
            className="coven-cancel-confirm"
            type="button"
            onClick={() => {
              const href = pendingNavHref;
              setPendingNavHref(null);
              state.discardAllDrafts();
              leaveDialog.current?.close();
              if (href) router.push(href);
            }}
          >
            Discard &amp; leave
          </button>
        </form>
      </dialog>
      <dialog
        ref={deleteDialog}
        className="coven-build-dialog"
        aria-labelledby="delete-project-title"
        aria-describedby="delete-project-desc"
      >
        <h2 id="delete-project-title">Delete this project?</h2>
        <p id="delete-project-desc">
          Deleting{" "}
          <strong>{state.data?.project.name || "this project"}</strong>{" "}
          permanently removes the project, its blueprints, builds, artifacts,
          and all local workspace files from disk. This cannot be undone.
        </p>
        {deleteError && (
          <p className="coven-field-error" role="alert">
            {deleteError}
          </p>
        )}
        <form method="dialog">
          <button
            className="coven-secondary-button"
            type="submit"
            disabled={deletingProject}
            autoFocus
          >
            Cancel
          </button>
          <button
            className="coven-cancel-confirm"
            type="button"
            disabled={deletingProject}
            onClick={() => {
              void (async () => {
                setDeletingProject(true);
                setDeleteError("");
                try {
                  await api.deleteProject(projectId);
                  clearProjectDrafts(state.data?.user?.id, projectId);
                  deleteDialog.current?.close();
                  router.replace("/");
                } catch (caught) {
                  setDeleteError(
                    caught instanceof ApiError
                      ? caught.message
                      : "Could not delete project. Please try again.",
                  );
                  setDeletingProject(false);
                }
              })();
            }}
          >
            {deletingProject ? "Deleting…" : "Delete project"}
          </button>
        </form>
      </dialog>
    </div>
  );
}
