"use client";

import { useState, type KeyboardEvent } from "react";
import {
  ArrowRight,
  Boxes,
  Check,
  ChevronDown,
  Code2,
  FileText,
  GitBranch,
  LoaderCircle,
  ShieldCheck,
  TriangleAlert,
  Undo2,
} from "lucide-react";
import { StatusBanner } from "@/components/feedback/status-banner";
import type { BlueprintPresentation } from "@/lib/api";
import type { ProjectPlanning } from "./use-project-planning";
import { formatProjectDate } from "@/lib/project-presentation";

const tabs = [
  { id: "overview", label: "Overview", icon: FileText },
  { id: "requirements", label: "Requirements", icon: Check },
  { id: "modules", label: "Modules", icon: Boxes },
  { id: "technical", label: "Technical details", icon: Code2 },
] as const;
type Tab = (typeof tabs)[number]["id"];

export function BlueprintReview({ state }: { state: ProjectPlanning }) {
  const [tab, setTab] = useState<Tab>("overview");
  const [localResetUndo, setLocalResetUndo] = useState<string | null>(null);
  const current = state.current!;
  const doc = current.document;
  const requirements = doc.requirements ?? [];
  const modules = doc.modules ?? [];
  const presentation = (doc.metadata?.presentation ??
    null) as BlueprintPresentation | null;
  const originalIdea =
    typeof doc.metadata?.idea === "string" ? doc.metadata.idea.trim() : "";
  const userRepositories = Array.isArray(doc.metadata?.user_repositories)
    ? doc.metadata.user_repositories.filter(
        (item): item is string => typeof item === "string" && !!item.trim(),
      )
    : [];
  const reviewHeading =
    presentation?.review_heading || "Your blueprint, taking shape.";
  const reviewSubheading =
    presentation?.review_subheading ||
    "Review what was understood before you give it the green light.";
  const overviewHeading =
    presentation?.overview_heading ||
    presentation?.project_title ||
    doc.project.name;
  const overviewSummary =
    presentation?.project_summary ||
    doc.project.description ||
    state.data!.project.description ||
    "No description recorded in this blueprint.";
  const disabled =
    state.busy !== null || !!state.loadError || !!state.pendingBuild;

  const saveDisabledReason = state.busy === "save"
    ? ""
    : state.loadError
      ? "Refresh the workspace before saving."
      : state.pendingBuild
        ? "Editing is locked while a build is active."
        : state.busy !== null
          ? "Wait for the current action to finish."
          : !state.editorDirty
            ? "Make a JSON edit above to enable saving a new version."
            : "";

  function resetEditsWithUndo() {
    setLocalResetUndo(state.editor);
    state.setEditor(state.sourceJson);
  }

  function undoResetEdits() {
    if (localResetUndo === null) return;
    state.setEditor(localResetUndo);
    setLocalResetUndo(null);
  }

  function changeTab(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const next =
      event.key === "ArrowRight"
        ? (index + 1) % tabs.length
        : event.key === "ArrowLeft"
          ? (index + tabs.length - 1) % tabs.length
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? tabs.length - 1
              : -1;
    if (next < 0) return;
    event.preventDefault();
    setTab(tabs[next].id);
    event.currentTarget.parentElement
      ?.querySelectorAll<HTMLButtonElement>("button")
      [next]?.focus();
  }
  return (
    <section
      className="coven-planning-panel coven-blueprint-review"
      aria-labelledby="blueprint-title"
    >
      <div className="coven-panel-heading">
        <div>
          <h2 id="blueprint-title">{reviewHeading}</h2>
          <p>{reviewSubheading}</p>
        </div>
        <div className="coven-panel-heading-meta">
          {state.editorDirty && (
            <span className="coven-draft-badge is-unsaved">Unsaved edits</span>
          )}
          <span className="coven-status neutral">Version {current.version}</span>
        </div>
      </div>
      <div
        className="coven-blueprint-tabs"
        role="tablist"
        aria-label="Blueprint sections"
      >
        {tabs.map(({ id, label, icon: Icon }, index) => (
          <button
            type="button"
            key={id}
            id={`blueprint-tab-${id}`}
            role="tab"
            aria-selected={tab === id}
            aria-controls={`blueprint-panel-${id}`}
            tabIndex={tab === id ? 0 : -1}
            onClick={() => setTab(id)}
            onKeyDown={(event) => changeTab(event, index)}
          >
            <Icon size={16} aria-hidden="true" />
            {label}
            {id === "requirements" && <span>{requirements.length}</span>}
            {id === "modules" && <span>{modules.length}</span>}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`blueprint-panel-${tab}`}
        aria-labelledby={`blueprint-tab-${tab}`}
        tabIndex={0}
        className="coven-blueprint-body"
      >
        {tab === "overview" && (
          <>
            <div className="coven-plan-summary">
              <FileText size={26} strokeWidth={1.5} aria-hidden="true" />
              <div>
                <h3>{overviewHeading}</h3>
                <p>{overviewSummary}</p>
                {originalIdea &&
                  originalIdea.toLowerCase() !==
                    overviewSummary.toLowerCase() && (
                    <details className="coven-original-idea">
                      <summary>
                        Original prompt{" "}
                        <ChevronDown size={13} aria-hidden="true" />
                      </summary>
                      <p>{originalIdea}</p>
                    </details>
                  )}
              </div>
            </div>
            <dl className="coven-plan-facts">
              <div>
                <dt>Platforms</dt>
                <dd>{doc.project.targets?.join(", ") || "Not specified"}</dd>
              </div>
              <div>
                <dt>Scope</dt>
                <dd>
                  {requirements.length} requirements · {modules.length} modules
                </dd>
              </div>
              <div>
                <dt>Target framework</dt>
                <dd>{doc.target_chassis?.framework || "Not specified"}</dd>
              </div>
              <div>
                <dt>Target license</dt>
                <dd>{doc.target_license}</dd>
              </div>
            </dl>
            {!!userRepositories.length && (
              <div className="coven-plan-user-repos">
                <h3>
                  <GitBranch size={16} aria-hidden="true" />
                  Reference repositories ({userRepositories.length})
                </h3>
                <p>
                  These links will be inspected during discovery and integrated
                  where they fit.
                </p>
                <ul>
                  {userRepositories.map((url) => (
                    <li key={url}>
                      <a href={url} target="_blank" rel="noreferrer">
                        {url}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="coven-plan-questions">
              <h3>
                {presentation?.questions_heading || "Questions to consider"}
              </h3>
              {doc.open_questions?.length ? (
                <ul>
                  {doc.open_questions.map((item) => (
                    <li key={item.id}>
                      <span
                        className={`coven-status ${item.blocking && !item.answer ? "warning" : "neutral"}`}
                      >
                        {item.blocking ? "Blocking" : "Open question"}
                      </span>
                      <p>{item.question}</p>
                      {item.answer && (
                        <p className="coven-question-answer">
                          Answer: {item.answer}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>
                  No open questions were recorded. Review the requirements to
                  make sure the scope matches your idea.
                </p>
              )}
            </div>
            {!!doc.risks?.length && (
              <div className="coven-plan-risks">
                <h3>
                  <TriangleAlert size={17} aria-hidden="true" />
                  {presentation?.risks_heading || "Risks to review"}
                </h3>
                <ul>
                  {doc.risks.map((risk) => (
                    <li key={risk.id}>
                      <strong>{risk.severity || "Unspecified severity"}</strong>
                      <p>{risk.description}</p>
                      {risk.mitigation && <p>Mitigation: {risk.mitigation}</p>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
        {tab === "requirements" && (
          <>
            {(presentation?.requirements_heading ||
              presentation?.requirements_subheading) && (
              <div className="coven-tab-intro">
                {presentation.requirements_heading && (
                  <h3>{presentation.requirements_heading}</h3>
                )}
                {presentation.requirements_subheading && (
                  <p>{presentation.requirements_subheading}</p>
                )}
              </div>
            )}
            {requirements.length ? (
              <ol className="coven-requirement-list">
                {requirements.map((requirement, index) => (
                  <li key={requirement.id}>
                    <span className="coven-requirement-number">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <div>
                      <div className="coven-requirement-meta">
                        <span>
                          {(requirement.type || "functional").replaceAll(
                            "_",
                            " ",
                          )}
                        </span>
                        <span>
                          {requirement.priority || "No priority specified"}
                        </span>
                        {typeof requirement.confidence === "number" && (
                          <span>
                            {Math.round(requirement.confidence * 100)}%
                            confidence
                          </span>
                        )}
                      </div>
                      <h3>{requirement.statement}</h3>
                      {!!requirement.acceptance_criteria?.length && (
                        <details>
                          <summary>
                            Acceptance criteria{" "}
                            <ChevronDown size={14} aria-hidden="true" />
                          </summary>
                          <ul>
                            {requirement.acceptance_criteria.map(
                              (criterion) => (
                                <li key={criterion.id}>
                                  <Check size={14} aria-hidden="true" />
                                  {criterion.statement}
                                </li>
                              ),
                            )}
                          </ul>
                        </details>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            ) : (
              <p>No requirements recorded in this version.</p>
            )}
          </>
        )}
        {tab === "modules" && (
          <>
            {(presentation?.modules_heading ||
              presentation?.modules_subheading) && (
              <div className="coven-tab-intro">
                {presentation.modules_heading && (
                  <h3>{presentation.modules_heading}</h3>
                )}
                {presentation.modules_subheading && (
                  <p>{presentation.modules_subheading}</p>
                )}
              </div>
            )}
            <div className="coven-module-list">
              {modules.map((module) => (
                <article key={module.id}>
                  <div className="coven-module-symbol">
                    <Boxes size={22} strokeWidth={1.5} aria-hidden="true" />
                  </div>
                  <div>
                    <h3>{module.name}</h3>
                    <p>{module.purpose || "No purpose recorded."}</p>
                    <span className="coven-status neutral">
                      {module.composition_strategy.replaceAll("_", " ")}
                    </span>
                    {module.integration && (
                      <details open>
                        <summary>
                          Integration contract{" "}
                          <ChevronDown size={14} aria-hidden="true" />
                        </summary>
                        <dl>
                          <dt>Reuse surface</dt>
                          <dd>
                            {module.integration.mode.replaceAll("_", " ")} · priority{" "}
                            {module.integration.priority}
                          </dd>
                          {module.integration.repository_url && (
                            <>
                              <dt>Upstream</dt>
                              <dd>
                                <a
                                  href={module.integration.repository_url}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  {module.integration.repository_url}
                                </a>
                              </dd>
                            </>
                          )}
                          {module.integration.dependency_name && (
                            <>
                              <dt>Dependency</dt>
                              <dd>
                                {module.integration.dependency_name}@
                                {module.integration.dependency_version || "latest"}
                              </dd>
                            </>
                          )}
                          {module.integration.base_url && (
                            <>
                              <dt>Base URL</dt>
                              <dd>{module.integration.base_url}</dd>
                            </>
                          )}
                          {!!module.integration.env_vars?.length && (
                            <>
                              <dt>Environment</dt>
                              <dd>
                                {module.integration.env_vars
                                  .map(
                                    (item) =>
                                      `${item.name}${item.required ? " (required)" : ""}`,
                                  )
                                  .join(", ")}
                              </dd>
                            </>
                          )}
                          {module.integration.license_spdx && (
                            <>
                              <dt>License</dt>
                              <dd>{module.integration.license_spdx}</dd>
                            </>
                          )}
                          <dt>Why</dt>
                          <dd>{module.integration.reason}</dd>
                          {module.integration.generated_reason && (
                            <>
                              <dt>Generated because</dt>
                              <dd>{module.integration.generated_reason}</dd>
                            </>
                          )}
                        </dl>
                      </details>
                    )}
                    <details>
                      <summary>
                        Module interfaces{" "}
                        <ChevronDown size={14} aria-hidden="true" />
                      </summary>
                      <dl>
                        <dt>Provides</dt>
                        <dd>
                          {module.provides?.join(", ") || "None recorded"}
                        </dd>
                        <dt>Requires</dt>
                        <dd>
                          {module.requires?.join(", ") || "None recorded"}
                        </dd>
                        <dt>Module ID</dt>
                        <dd>{module.id}</dd>
                      </dl>
                    </details>
                  </div>
                </article>
              ))}
            </div>
            {!modules.length && <p>No modules recorded.</p>}
            <div className="coven-module-dependencies">
              <h3>
                <GitBranch size={17} aria-hidden="true" />
                Dependencies <span>{doc.module_dependencies?.length || 0}</span>
              </h3>
              {doc.module_dependencies?.length ? (
                <ul>
                  {doc.module_dependencies.map((edge, index) => (
                    <li
                      key={`${edge.source_module_id}-${edge.target_module_id}-${index}`}
                    >
                      <span>
                        {modules.find(
                          (module) => module.id === edge.source_module_id,
                        )?.name || edge.source_module_id}
                      </span>
                      <ArrowRight size={14} aria-label="depends on" />
                      <span>
                        {modules.find(
                          (module) => module.id === edge.target_module_id,
                        )?.name || edge.target_module_id}
                      </span>
                      {edge.reason && <p>{edge.reason}</p>}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No module dependencies recorded.</p>
              )}
            </div>
          </>
        )}
        {tab === "technical" && (
          <>
            <h3>Architecture decisions</h3>
            <dl className="coven-technical-facts">
              {Object.entries(doc.architecture?.stack ?? {}).map(
                ([name, value]) => (
                  <div key={name}>
                    <dt>{name.replaceAll("_", " ")}</dt>
                    <dd>{value}</dd>
                  </div>
                ),
              )}
              {Object.entries(doc.target_chassis ?? {}).map(([name, value]) => (
                <div key={`chassis-${name}`}>
                  <dt>{name.replaceAll("_", " ")}</dt>
                  <dd>{Array.isArray(value) ? value.join(", ") : value}</dd>
                </div>
              ))}
              <div>
                <dt>Integration strategy</dt>
                <dd>
                  {doc.architecture?.integration_strategy || "Not specified"}
                </dd>
              </div>
            </dl>
            <details className="coven-json-editor" open={state.editorDirty}>
              <summary>
                <Code2 size={17} aria-hidden="true" />
                Advanced blueprint JSON editor{" "}
                <span
                  className={`coven-draft-badge ${state.editorDirty ? "is-unsaved" : "is-saved"}`}
                >
                  {state.editorDirty ? "Unsaved edits" : "Saved"}
                </span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              <p>
                Saving creates a new version for review. Material changes need
                fresh approval.
              </p>
              {state.editorDraftRestored && (
                <StatusBanner
                  tone="info"
                  message="Restored unsaved blueprint JSON edits from this browser."
                  actionLabel="Discard draft"
                  onAction={state.discardEditorDraft}
                  actionDisabled={disabled}
                />
              )}
              {state.discardedEditorUndo !== null && (
                <StatusBanner
                  tone="info"
                  message="Local JSON draft discarded."
                  actionLabel="Undo discard"
                  onAction={state.undoDiscardEditorDraft}
                  actionDisabled={disabled}
                />
              )}
              <label className="coven-field-label" htmlFor="blueprint-json">
                Blueprint JSON
              </label>
              <textarea
                id="blueprint-json"
                spellCheck={false}
                value={state.editor}
                onChange={(event) => {
                  setLocalResetUndo(null);
                  state.setEditor(event.target.value);
                }}
                disabled={disabled}
                rows={16}
              />
              {localResetUndo !== null && !state.editorDirty && (
                <div className="coven-example-feedback" role="status">
                  Edits reset to saved blueprint v{current.version}.
                  <button
                    type="button"
                    className="coven-text-button"
                    disabled={disabled}
                    onClick={undoResetEdits}
                  >
                    <Undo2 size={14} aria-hidden="true" />
                    Undo
                  </button>
                </div>
              )}
              <div>
                <button
                  type="button"
                  className="coven-secondary-button"
                  onClick={resetEditsWithUndo}
                  disabled={disabled || !state.editorDirty}
                >
                  Reset edits
                </button>
                <button
                  type="button"
                  className="coven-button"
                  disabled={disabled || !state.editorDirty}
                  aria-busy={state.busy === "save"}
                  onClick={() => void state.saveEdits()}
                >
                  {state.busy === "save" ? (
                    <LoaderCircle
                      className="coven-spin"
                      size={16}
                      aria-hidden="true"
                    />
                  ) : (
                    <Check size={16} aria-hidden="true" />
                  )}
                  {state.busy === "save" ? "Saving…" : "Save as new version"}
                </button>
              </div>
              {saveDisabledReason && (
                <p className="coven-inline-hint">{saveDisabledReason}</p>
              )}
            </details>
            <details className="coven-version-history">
              <summary>
                <FileText size={16} aria-hidden="true" />
                Version history ({state.data!.versions.length})
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              <ul>
                {[...state.data!.versions]
                  .sort((a, b) => b.version - a.version)
                  .map((version) => (
                    <li key={version.id}>
                      <strong>
                        Version {version.version}
                        {version.id === current.id ? " · Current" : ""}
                      </strong>
                      <time dateTime={version.created_at}>
                        {formatProjectDate(version.created_at)}
                      </time>
                      <p>
                        {version.change_summary.changed_sections?.join(", ") ||
                          "Initial blueprint"}
                        {version.is_material ? " · Material change" : ""}
                      </p>
                    </li>
                  ))}
              </ul>
            </details>
          </>
        )}
      </div>
      <div className="coven-blueprint-footnote">
        <ShieldCheck size={16} aria-hidden="true" />
        This is a plan for review. Approval and starting a build are separate
        actions.
      </div>
    </section>
  );
}
