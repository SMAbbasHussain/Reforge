"use client";

import { useState } from "react";
import {
  Boxes,
  Check,
  ChevronDown,
  CircleAlert,
  FileArchive,
  LoaderCircle,
  Radio,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/lib/api";
import { formatProjectDate } from "@/lib/project-presentation";
import { DownloadButton } from "./download-button";
import { stageLabel } from "./build-presentation";
import type { BuildTimelineState } from "./use-build-timeline";

export function BuildEvidence({ state }: { state: BuildTimelineState }) {
  const [query, setQuery] = useState("");
  const checks = [
    { label: "Build checks", value: state.manifest?.validation?.build_passed },
    {
      label: "Unit tests",
      value: state.manifest?.validation?.unit_tests_passed,
    },
    {
      label: "Integration tests",
      value: state.manifest?.validation?.integration_tests_passed,
    },
    {
      label: "End-to-end checks",
      value: state.manifest?.validation?.end_to_end_passed,
    },
  ];
  const events = state.events
    .filter((row) =>
      `${row.type} ${JSON.stringify(row.payload)}`
        .toLowerCase()
        .includes(query.toLowerCase()),
    )
    .slice()
    .reverse();
  return (
    <aside
      className="coven-build-evidence"
      aria-label="Build evidence and project activity"
    >
      <section className="coven-build-evidence-panel">
        <h2>
          <ShieldCheck size={19} aria-hidden="true" />
          Validation evidence
        </h2>
        <p>Results reported in this build’s manifest.</p>
        {state.manifestLoading ? (
          <p role="status">
            <LoaderCircle size={16} className="coven-spin" aria-hidden="true" />
            Loading validation results…
          </p>
        ) : state.manifestError ? (
          <div className="coven-evidence-error" role="alert">
            <p>{state.manifestError}</p>
            <button
              type="button"
              className="coven-text-button"
              onClick={state.retryManifest}
            >
              Retry validation report
            </button>
          </div>
        ) : !state.manifest ? (
          <p>
            Validation results will appear when the build produces its manifest.
          </p>
        ) : (
          <ul className="coven-validation-list">
            {checks.map((check) => (
              <li key={check.label}>
                <span>{check.label}</span>
                <strong
                  className={
                    check.value === true
                      ? "passed"
                      : check.value === false
                        ? "failed"
                        : ""
                  }
                >
                  {check.value === true ? (
                    <Check size={14} aria-hidden="true" />
                  ) : check.value === false ? (
                    <CircleAlert size={14} aria-hidden="true" />
                  ) : null}
                  {check.value === true
                    ? "Passed"
                    : check.value === false
                      ? "Failed"
                      : "Not reported"}
                </strong>
              </li>
            ))}
          </ul>
        )}
      </section>
      {!!state.manifest?.integrations?.length && (
        <section className="coven-build-evidence-panel">
          <h2>
            <Boxes size={19} aria-hidden="true" />
            Reuse integrations
            <span className="coven-count">
              {state.manifest.integrations.length}
            </span>
          </h2>
          <p>
            Upstream packages, APIs and services consumed instead of being
            reimplemented.
          </p>
          <ul className="coven-validation-list">
            {state.manifest.integrations.map((integration) => (
              <li key={integration.module_id}>
                <span>{integration.module_id}</span>
                <strong>{integration.mode.replaceAll("_", " ")}</strong>
                <details>
                  <summary>
                    Contract{" "}
                    <ChevronDown size={14} aria-hidden="true" />
                  </summary>
                  <dl>
                    {integration.repository && (
                      <>
                        <dt>Upstream</dt>
                        <dd>{integration.repository}</dd>
                      </>
                    )}
                    {integration.dependency?.name && (
                      <>
                        <dt>Dependency</dt>
                        <dd>
                          {integration.dependency.name}@
                          {integration.dependency.version || "latest"}
                        </dd>
                      </>
                    )}
                    {integration.base_url && (
                      <>
                        <dt>Base URL</dt>
                        <dd>{integration.base_url}</dd>
                      </>
                    )}
                    {integration.service?.upstream_url && (
                      <>
                        <dt>Upstream service</dt>
                        <dd>
                          {integration.service.upstream_url} (health:{" "}
                          {integration.service.health_path || "/health"})
                        </dd>
                      </>
                    )}
                    {!!integration.env_vars.length && (
                      <>
                        <dt>Environment</dt>
                        <dd>{integration.env_vars.join(", ")}</dd>
                      </>
                    )}
                    {integration.license && (
                      <>
                        <dt>License</dt>
                        <dd>{integration.license}</dd>
                      </>
                    )}
                    {!!integration.glue_files.length && (
                      <>
                        <dt>Generated glue</dt>
                        <dd>{integration.glue_files.join(", ")}</dd>
                      </>
                    )}
                  </dl>
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="coven-build-evidence-panel">
        <h2>
          <FileArchive size={19} aria-hidden="true" />
          Build artifacts
          <span className="coven-count">{state.artifacts.length}</span>
        </h2>
        <p>Files produced by the selected build.</p>
        {state.artifacts.length ? (
          <details className="coven-artifact-disclosure">
            <summary>
              Browse artifacts
              <ChevronDown size={15} aria-hidden="true" />
            </summary>
            <ul className="coven-build-artifact-list">
              {state.artifacts.map((artifact) => (
                <li key={artifact.id}>
                  <div>
                    <h3>{artifact.kind.replaceAll("-", " ")}</h3>
                    <p>{(artifact.size_bytes / 1024).toFixed(1)} KB</p>
                    <details>
                      <summary>Content digest</summary>
                      <code>{artifact.content_digest}</code>
                    </details>
                  </div>
                  <DownloadButton
                    url={api.artifactUrl(artifact.id)}
                    label={`Download ${artifact.kind}`}
                    filename={artifact.kind}
                    compact
                  />
                </li>
              ))}
            </ul>
          </details>
        ) : (
          <p>No artifacts have been produced by this build yet.</p>
        )}
      </section>
      <section className="coven-build-evidence-panel">
        <h2>
          <Radio size={19} aria-hidden="true" />
          Project activity
        </h2>
        <p>
          Project-wide events, including planning and other builds. Open the
          technical log for payload details.
        </p>
        {state.eventsError && (
          <p className="coven-evidence-error" role="alert">
            {state.eventsError}
          </p>
        )}
        <ol className="coven-activity-summary">
          {state.events
            .slice(-3)
            .reverse()
            .map((row) => (
              <li key={row.id}>
                <span aria-hidden="true" />
                <div>
                  <strong>
                    {row.type.replaceAll(".", " · ").replaceAll("_", " ")}
                  </strong>
                  {typeof row.payload.stage === "string" && (
                    <p>{stageLabel(row.payload.stage)}</p>
                  )}
                  {row.created_at && (
                    <time dateTime={row.created_at}>
                      {formatProjectDate(row.created_at)}
                    </time>
                  )}
                </div>
              </li>
            ))}
        </ol>
        {!state.events.length && <p>No recorded project events yet.</p>}
        <details className="coven-build-event-log">
          <summary>
            Technical event log
            <ChevronDown size={15} aria-hidden="true" />
          </summary>
          <label htmlFor="build-event-filter">
            Filter project events
            <input
              id="build-event-filter"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Stage, event, or payload…"
            />
          </label>
          <p role="status">{events.length} matching events</p>
          <ol>
            {events.map((row) => (
              <li key={row.id}>
                <strong>{row.type}</strong>
                {row.created_at && (
                  <time dateTime={row.created_at}>
                    {formatProjectDate(row.created_at)}
                  </time>
                )}
                <pre>{JSON.stringify(row.payload, null, 2)}</pre>
              </li>
            ))}
          </ol>
          {!events.length && <p>No events match this filter.</p>}
        </details>
      </section>
    </aside>
  );
}

export function BuildApprovals({ state }: { state: BuildTimelineState }) {
  const pending = state.approvals.filter(
    (row) => row.status === "pending" && row.approval_type !== "blueprint",
  );
  const [comments, setComments] = useState<Record<string, string>>({});
  if (!pending.length) return null;
  return (
    <section
      className="coven-build-approvals"
      aria-labelledby="build-approvals-title"
    >
      <h2 id="build-approvals-title">
        <ShieldCheck size={20} aria-hidden="true" />
        Project approvals need a decision
      </h2>
      <p>
        Review these project-wide requests. A paused build may need an approval
        before it can continue.
      </p>
      {pending.map((row) => (
        <details key={row.id}>
          <summary>
            {row.approval_type.replaceAll("_", " ")}
            <ChevronDown size={16} aria-hidden="true" />
          </summary>
          <p>
            {String(
              row.payload.why ??
                row.payload.decision_required ??
                "Review the proposed change before deciding.",
            )}
          </p>
          <pre>{JSON.stringify(row.payload, null, 2)}</pre>
          <label className="coven-field-label" htmlFor={`build-gate-${row.id}`}>
            Decision comment <span>Optional</span>
            <textarea
              id={`build-gate-${row.id}`}
              value={comments[row.id] ?? ""}
              onChange={(event) =>
                setComments((old) => ({ ...old, [row.id]: event.target.value }))
              }
              rows={2}
              disabled={state.busy !== null}
            />
          </label>
          <div>
            <button
              className="coven-secondary-button"
              type="button"
              disabled={
                state.busy !== null || !!state.intent || !!state.loadError
              }
              aria-busy={state.busy === `approval-${row.id}`}
              onClick={() =>
                void state.decideApproval(
                  row.id,
                  "granted",
                  comments[row.id] ?? "",
                )
              }
            >
              Grant request
            </button>
            <button
              className="coven-reject-button"
              type="button"
              disabled={
                state.busy !== null || !!state.intent || !!state.loadError
              }
              aria-busy={state.busy === `approval-${row.id}`}
              onClick={() =>
                void state.decideApproval(
                  row.id,
                  "rejected",
                  comments[row.id] ?? "",
                )
              }
            >
              Reject request
            </button>
            {state.busy === `approval-${row.id}` && (
              <span role="status">Recording decision…</span>
            )}
          </div>
        </details>
      ))}
    </section>
  );
}
