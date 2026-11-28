"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import {
  ArrowLeft,
  ArrowRight,
  ChevronRight,
  CircleAlert,
  Code2,
  FolderTree,
  LoaderCircle,
  Monitor,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { CovenHeader } from "@/components/coven/coven-header";
import {
  ProjectNavigation,
  ProjectWorkflow,
} from "@/components/coven/project-navigation";
import { DownloadButton } from "@/components/build/download-button";
import { SourceBrowser } from "@/components/explorer/source-browser";
import { PreviewWorkspace } from "@/components/explorer/preview-workspace";
import { BuildReports } from "@/components/explorer/build-reports";
import { useExplorer } from "@/components/explorer/use-explorer";
import { api } from "@/lib/api";
import { formatProjectDate } from "@/lib/project-presentation";

const views = [
  { id: "preview", label: "Preview & customize", Icon: Monitor },
  { id: "source", label: "Source files", Icon: Code2 },
  { id: "reports", label: "Reports & attribution", Icon: ShieldCheck },
] as const;
type View = (typeof views)[number]["id"];

export function Explorer({ projectId }: { projectId: string }) {
  const state = useExplorer(projectId);
  const { data } = state;
  const build = data?.build;
  const [view, setView] = useState<View>("preview");
  const tabs = useRef<Array<HTMLButtonElement | null>>([]);
  const reducedMotion = useReducedMotion();
  const hasBlueprint = !!data?.project.current_blueprint_version_id;
  function switchView(next: View) {
    setView(next);
  }
  return (
    <div className="coven-workspace coven-planning coven-explorer">
      <a href="#explorer-main" className="coven-skip-link">
        Skip to source workspace
      </a>
      <CovenHeader
        user={data?.user ?? null}
        onSignOut={() => void state.signOut()}
        signingOut={state.signingOut}
        navigation={
          <ProjectNavigation
            projectId={projectId}
            active="explore"
            hasBlueprint={hasBlueprint}
            hasBuild={!!data?.latestBuild}
            canExplore={!!build}
          />
        }
      />
      <main id="explorer-main" className="coven-main coven-planning-main">
        <div className="coven-project-context">
          <Link href="/" aria-label="Back to projects">
            <ArrowLeft size={15} aria-hidden="true" />
            Projects
          </Link>
          <ChevronRight size={13} aria-hidden="true" />
          <span>{data?.project.name || "Source workspace"}</span>
          {build && (
            <span className="coven-status success">Build complete</span>
          )}
          <button
            type="button"
            className="coven-text-button"
            disabled={state.refreshing}
            aria-busy={state.refreshing}
            onClick={() => void state.refresh()}
          >
            <RefreshCw
              size={14}
              className={state.refreshing ? "coven-spin" : ""}
              aria-hidden="true"
            />
            {state.refreshing ? "Refreshing…" : "Refresh"}
          </button>
        </div>
        <ProjectWorkflow
          projectId={projectId}
          active="explore"
          hasBlueprint={hasBlueprint}
          hasBuild={!!data?.latestBuild}
          canExplore={!!build}
          approved={!!data?.latestBuild}
          discovered={!!build}
        />
        <div className="coven-explorer-title">
          <div>
            <h1>Nothing behind the curtain.</h1>
            <p>
              Explore the application, make it yours, and take the source with
              you.
            </p>
          </div>
          {build && (
            <DownloadButton
              key={build.id}
              url={api.codeDownloadUrl(build.id)}
              label="Download source (.zip)"
              filename="reforge-source.zip"
              readyMessage="Source ZIP prepared — handed to your browser."
            />
          )}
        </div>
        {state.error && (
          <div className="coven-alert" role="alert">
            <CircleAlert size={19} aria-hidden="true" />
            <p>
              {state.error}
              {data ? " Showing the last loaded workspace." : ""}
            </p>
            <button
              type="button"
              className="coven-text-button"
              disabled={state.refreshing}
              onClick={() => void state.refresh()}
            >
              Try again
            </button>
          </div>
        )}
        {state.loading ? (
          <div className="coven-route-loading" role="status">
            <LoaderCircle size={22} className="coven-spin" aria-hidden="true" />
            Loading your source workspace…
          </div>
        ) : !build ? (
          !state.error && (
            <div className="coven-empty">
              <FolderTree size={32} aria-hidden="true" />
              <h2>Your source story starts after the build.</h2>
              <p>
                {data?.latestBuild
                  ? "There isn’t a completed build to explore yet. Follow its progress in the build timeline."
                  : "Review and approve a blueprint, then complete a build to preview, inspect, and export your application."}
              </p>
              <Link
                className="coven-button"
                href={
                  data?.latestBuild
                    ? `/projects/${projectId}/build`
                    : `/projects/${projectId}?view=${hasBlueprint ? "blueprint" : "idea"}`
                }
              >
                {data?.latestBuild
                  ? "Open build timeline"
                  : hasBlueprint
                    ? "Review blueprint"
                    : "Describe your idea"}
                <ArrowRight size={16} aria-hidden="true" />
              </Link>
            </div>
          )
        ) : (
          <>
            <div className="coven-explorer-handoff">
              <div>
                <ShieldCheck size={19} aria-hidden="true" />
                <span>
                  <strong>
                    Latest completed build · #{build.id.slice(-8)}
                  </strong>
                  <small>
                    {build.completed_at
                      ? `Completed ${formatProjectDate(build.completed_at)}`
                      : "Recorded build output"}{" "}
                    · Preview edits are included in current workspace downloads.
                  </small>
                </span>
              </div>
              <DownloadButton
                key={`bundle-${build.id}`}
                url={api.executableDownloadUrl(build.id)}
                label="Download runnable bundle"
                filename="reforge-runnable-bundle"
                readyMessage="Runnable bundle prepared — handed to your browser."
              />
            </div>
            {!!data?.issues.length && (
              <div className="coven-alert" role="alert">
                <CircleAlert size={18} aria-hidden="true" />
                <div>
                  {data.issues.map((issue) => (
                    <p key={issue}>{issue}</p>
                  ))}
                </div>
              </div>
            )}
            <p className="coven-explorer-update" role="status">
              {state.notice}
            </p>
            <div
              role="tablist"
              aria-label="Explore this build"
              className="coven-explorer-tabs"
            >
              {views.map(({ id, label, Icon }, index) => (
                <button
                  type="button"
                  role="tab"
                  key={id}
                  id={`explorer-tab-${id}`}
                  aria-selected={view === id}
                  aria-controls={`explorer-panel-${id}`}
                  tabIndex={view === id ? 0 : -1}
                  ref={(element) => {
                    tabs.current[index] = element;
                  }}
                  onClick={() => switchView(id)}
                  onKeyDown={(event) => {
                    const next =
                      event.key === "ArrowRight"
                        ? (index + 1) % views.length
                        : event.key === "ArrowLeft"
                          ? (index + views.length - 1) % views.length
                          : event.key === "Home"
                            ? 0
                            : event.key === "End"
                              ? views.length - 1
                              : null;
                    if (next !== null) {
                      event.preventDefault();
                      switchView(views[next].id);
                      tabs.current[next]?.focus();
                    }
                  }}
                >
                  <Icon size={17} aria-hidden="true" />
                  {label}
                  {view === id && (
                    <motion.span
                      className="coven-explorer-tab-mark"
                      layoutId="explorer-view"
                      transition={{
                        duration: reducedMotion ? 0 : 0.2,
                        ease: [0.16, 1, 0.3, 1],
                      }}
                    />
                  )}
                </button>
              ))}
            </div>
            <div
              role="tabpanel"
              id="explorer-panel-preview"
              aria-labelledby="explorer-tab-preview"
              hidden={view !== "preview"}
              tabIndex={0}
            >
              <PreviewWorkspace
                key={build.id}
                buildId={build.id}
                onUpdated={state.setNotice}
              />
            </div>
            <div
              role="tabpanel"
              id="explorer-panel-source"
              aria-labelledby="explorer-tab-source"
              hidden={view !== "source"}
              tabIndex={0}
            >
              <SourceBrowser key={build.id} files={data?.files ?? {}} />
            </div>
            <div
              role="tabpanel"
              id="explorer-panel-reports"
              aria-labelledby="explorer-tab-reports"
              hidden={view !== "reports"}
              tabIndex={0}
            >
              <BuildReports
                manifest={data?.manifest ?? null}
                review={data?.review ?? null}
                productVerification={data?.productVerification ?? null}
                cleanupReport={data?.cleanupReport ?? null}
                artifacts={data?.artifacts ?? []}
              />
            </div>
          </>
        )}
        <footer className="coven-planning-footer">
          <Link href={`/projects/${projectId}/build`}>
            <ArrowLeft size={15} aria-hidden="true" />
            Build timeline
          </Link>
          <span>
            <ShieldCheck size={15} aria-hidden="true" />
            Your source. Your decisions.
          </span>
        </footer>
      </main>
    </div>
  );
}
