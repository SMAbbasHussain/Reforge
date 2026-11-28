"use client";

import Link from "next/link";
import {
  ArrowRight,
  CheckCheck,
  ChevronDown,
  LoaderCircle,
  LockKeyhole,
  ShieldCheck,
  X,
} from "lucide-react";
import type { ProjectPlanning } from "./use-project-planning";
import { formatProjectDate } from "@/lib/project-presentation";

export function ApprovalPanel({ state }: { state: ProjectPlanning }) {
  const archived = state.data?.project.status === "archived";
  const disabled =
    state.busy !== null ||
    !!state.loadError ||
    !!state.pendingBuild ||
    archived;
  const rejected = state.decision?.status === "rejected";

  const lockHint = archived
    ? "This project is archived; decisions and builds are locked."
    : state.loadError
      ? "Refresh the workspace before making a decision."
      : state.pendingBuild
        ? "Approval actions and new builds wait until the active build finishes."
        : state.busy !== null &&
            !["approve", "reject", "build"].includes(state.busy)
          ? "Wait for the current planning action to finish."
          : "";

  return (
    <aside
      className="coven-approval-aside"
      aria-label="Blueprint approval and build"
    >
      <section
        className={`coven-approval-panel ${state.approved ? "is-approved" : ""}`}
      >
        <span className="coven-approval-symbol">
          {state.approved ? (
            <CheckCheck size={27} strokeWidth={1.5} aria-hidden="true" />
          ) : rejected ? (
            <X size={27} strokeWidth={1.5} aria-hidden="true" />
          ) : (
            <LockKeyhole size={27} strokeWidth={1.5} aria-hidden="true" />
          )}
        </span>
        <h2>
          {state.approved
            ? "You gave it the green light."
            : rejected
              ? "A little more shaping."
              : "Your idea. Your call."}
        </h2>
        <p>
          {state.approved
            ? `Blueprint v${state.current!.version} is approved. Starting a build is your next decision.`
            : rejected
              ? "This version was rejected. Edit the blueprint or generate a new version before approving."
              : "Take a moment to review the plan. Build Mode stays locked until you approve this exact version."}
        </p>
        <dl className="coven-approval-summary">
          <div>
            <dt>Reviewing</dt>
            <dd>Blueprint v{state.current!.version}</dd>
          </div>
          <div>
            <dt>Decision</dt>
            <dd className={state.approved ? "coven-success-text" : ""}>
              {state.approved
                ? "Approved"
                : rejected
                  ? "Rejected"
                  : "Awaiting your review"}
            </dd>
          </div>
        </dl>
        {!state.decision && (
          <>
            <label className="coven-field-label" htmlFor="approval-comment">
              Decision comment <span>Optional</span>
            </label>
            <textarea
              id="approval-comment"
              value={state.comment}
              onChange={(event) => state.setComment(event.target.value)}
              rows={2}
              placeholder="Anything to note about your decision?"
              disabled={disabled}
            />
            <button
              type="button"
              className="coven-button"
              disabled={disabled}
              aria-busy={state.busy === "approve"}
              onClick={() => void state.decide("granted")}
            >
              {state.busy === "approve" ? (
                <LoaderCircle
                  size={17}
                  className="coven-spin"
                  aria-hidden="true"
                />
              ) : (
                <ShieldCheck size={17} aria-hidden="true" />
              )}
              {state.busy === "approve"
                ? "Recording approval…"
                : "Approve blueprint"}
            </button>
            <button
              type="button"
              className="coven-reject-button"
              disabled={disabled}
              aria-busy={state.busy === "reject"}
              onClick={() => void state.decide("rejected")}
            >
              {state.busy === "reject"
                ? "Recording rejection…"
                : "Reject this version"}
            </button>
          </>
        )}
        {state.approved && !state.pendingBuild && (
          <button
            type="button"
            className="coven-button"
            disabled={disabled}
            aria-busy={state.busy === "build"}
            onClick={() => void state.startBuild()}
          >
            {state.busy === "build" ? (
              <LoaderCircle
                size={17}
                className="coven-spin"
                aria-hidden="true"
              />
            ) : (
              <ArrowRight size={17} aria-hidden="true" />
            )}
            {state.busy === "build" ? "Starting build…" : "Start build"}
          </button>
        )}
        {state.pendingBuild && (
          <Link
            href={`/projects/${state.data!.project.id}/build?build=${state.pendingBuild.id}`}
            className="coven-button"
          >
            {state.pendingBuild.status === "paused"
              ? "Open paused build"
              : "Open active build"}
            <ArrowRight size={16} aria-hidden="true" />
          </Link>
        )}
        {lockHint && <p className="coven-inline-hint">{lockHint}</p>}
        <Link
          className="coven-text-button"
          href={`/projects/${state.data!.project.id}?view=idea`}
        >
          Refine your idea
          <ArrowRight size={14} aria-hidden="true" />
        </Link>
        {state.latestBuild && (
          <p className="coven-latest-build">
            Latest build: <strong>{state.latestBuild.status}</strong>
            {state.latestBuild.current_stage && (
              <> · {state.latestBuild.current_stage.replaceAll("_", " ")}</>
            )}
            <Link
              href={`/projects/${state.data!.project.id}/build?build=${state.latestBuild.id}`}
            >
              View timeline
              <ArrowRight size={13} aria-hidden="true" />
            </Link>
          </p>
        )}
      </section>
      <details className="coven-approval-history">
        <summary>
          Approval history <ChevronDown size={15} aria-hidden="true" />
        </summary>
        {state.data!.approvals.length ? (
          <ul>
            {state.data!.approvals.map((row) => (
              <li key={row.id}>
                <div>
                  <strong>{row.approval_type.replaceAll("_", " ")}</strong>
                  <span
                    className={`coven-status ${row.status === "granted" ? "success" : row.status === "rejected" ? "error" : "warning"}`}
                  >
                    {row.status}
                  </span>
                </div>
                <time dateTime={row.requested_at}>
                  {formatProjectDate(row.requested_at)}
                </time>
                {row.decision_comment && <p>{row.decision_comment}</p>}
                {row.status === "pending" &&
                  row.approval_type !== "blueprint" && (
                    <>
                      <details>
                        <summary>Decision details</summary>
                        <pre>{JSON.stringify(row.payload, null, 2)}</pre>
                      </details>
                      <label
                        className="coven-field-label"
                        htmlFor={`gate-${row.id}`}
                      >
                        Decision comment
                      </label>
                      <input
                        id={`gate-${row.id}`}
                        value={state.comment}
                        onChange={(event) =>
                          state.setComment(event.target.value)
                        }
                        disabled={state.busy !== null}
                      />
                      <div className="coven-gate-actions">
                        <button
                          className="coven-secondary-button"
                          type="button"
                          onClick={() =>
                            void state.decideApproval(row.id, "granted")
                          }
                          disabled={state.busy !== null || !!state.loadError}
                          aria-busy={state.busy === `approval-${row.id}`}
                        >
                          Grant
                        </button>
                        <button
                          className="coven-reject-button"
                          type="button"
                          onClick={() =>
                            void state.decideApproval(row.id, "rejected")
                          }
                          disabled={state.busy !== null || !!state.loadError}
                          aria-busy={state.busy === `approval-${row.id}`}
                        >
                          Reject
                        </button>
                      </div>
                    </>
                  )}
              </li>
            ))}
          </ul>
        ) : (
          <p>No approval decisions recorded yet.</p>
        )}
      </details>
    </aside>
  );
}
