"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import {
  ArrowRight,
  CircleAlert,
  FileText,
  GitBranch,
  Lightbulb,
  LoaderCircle,
  Plus,
  ShieldCheck,
  Sparkles,
  Undo2,
  X,
} from "lucide-react";
import { OperationStatus } from "@/components/feedback/operation-status";
import { StatusBanner } from "@/components/feedback/status-banner";
import { triggerHaptic } from "@/lib/haptics";
import { parseRepoInputBatch } from "@/lib/repo-validation";
import type { ProjectPlanning } from "./use-project-planning";

const examples = [
  {
    name: "Team messenger",
    idea: "A messaging app for small teams with secure sign-in, direct conversations, shared channels, and file attachments.",
  },
  {
    name: "Habit tracker",
    idea: "A personal habit tracker with daily check-ins, weekly reflections, reminders, and a simple progress view.",
  },
  {
    name: "File workspace",
    idea: "A shared file workspace with secure sign-in, organized folders, uploads, permission controls, and search.",
  },
];

export function IdeaIntake({ state }: { state: ProjectPlanning }) {
  const [previousIdea, setPreviousIdea] = useState<string | null>(null);
  const [repoDraft, setRepoDraft] = useState("");
  const [repoError, setRepoError] = useState("");
  const [repoStatus, setRepoStatus] = useState("");
  const [removedRepo, setRemovedRepo] = useState<{
    url: string;
    index: number;
  } | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const repoInput = useRef<HTMLInputElement>(null);
  const disabled =
    state.busy !== null || !!state.loadError || !!state.pendingBuild;
  const generating = state.busy === "plan";

  function addRepoLinks(raw: string) {
    const result = parseRepoInputBatch(raw, state.repoUrls, 20);
    if (!result.added.length && !result.duplicates.length && !result.invalid.length && !result.overLimit.length) {
      return;
    }

    if (result.added.length > 0) {
      state.setRepoUrls(result.nextUrls);
      setRemovedRepo(null);
    }

    const retained = [
      ...result.invalid.map((item) => item.input),
      ...result.overLimit,
    ];
    setRepoDraft(retained.join(" "));

    const errorParts: string[] = [];
    if (result.invalid.length > 0) {
      errorParts.push(
        result.invalid.length === 1
          ? result.invalid[0].reason
          : `${result.invalid[0].reason} (${result.invalid.length - 1} other invalid link${result.invalid.length === 2 ? "" : "s"} kept in the input.)`,
      );
    }
    if (result.overLimit.length > 0) {
      errorParts.push(
        "Maximum of 20 reference repositories reached; extra links were kept in the input.",
      );
    }

    if (errorParts.length > 0) {
      setRepoError(errorParts.join(" "));
      triggerHaptic("error");
      repoInput.current?.focus();
    } else {
      setRepoError("");
    }

    const statusParts: string[] = [];
    if (result.added.length > 0) {
      statusParts.push(
        `Added ${result.added.length} repositor${result.added.length === 1 ? "y" : "ies"}.`,
      );
    }
    if (result.duplicates.length > 0) {
      statusParts.push(
        `Skipped ${result.duplicates.length} duplicate${result.duplicates.length === 1 ? "" : "s"}.`,
      );
    }
    setRepoStatus(statusParts.join(" "));
  }

  function removeRepoLink(url: string, index: number) {
    state.setRepoUrls(state.repoUrls.filter((item) => item !== url));
    setRemovedRepo({ url, index });
    setRepoError("");
    setRepoStatus("");
  }

  function undoRemoveRepo() {
    if (!removedRepo) return;
    if (
      state.repoUrls.length < 20 &&
      !state.repoUrls.some(
        (item) => item.toLowerCase() === removedRepo.url.toLowerCase(),
      )
    ) {
      const next = [...state.repoUrls];
      next.splice(Math.min(removedRepo.index, next.length), 0, removedRepo.url);
      state.setRepoUrls(next);
      setRepoStatus(`Restored ${removedRepo.url}.`);
    }
    setRemovedRepo(null);
  }

  const submitDisabled = disabled || state.idea.trim().length < 3;
  const submitReason = generating
    ? ""
    : state.loadError
      ? "Refresh the workspace above before generating."
      : state.pendingBuild
        ? "Plan updates wait until the active build finishes."
        : state.busy !== null
          ? "Wait for the current action to finish."
          : state.idea.trim().length < 3
            ? "Describe your idea in at least 3 characters to generate a blueprint."
            : "";

  return (
    <div className="coven-idea-layout">
      <section
        className="coven-planning-panel coven-idea-panel"
        aria-labelledby="idea-form-title"
      >
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void state.generate();
          }}
          aria-busy={generating}
        >
          <div className="coven-panel-heading">
            <div>
              <h2 id="idea-form-title">What would you like to make?</h2>
              <p>Start with the people, the problem, and what matters most.</p>
            </div>
            <div className="coven-panel-heading-meta">
              <span
                className={`coven-draft-badge ${state.ideaDirty ? "is-unsaved" : "is-saved"}`}
              >
                {state.ideaDirty ? "Unsaved draft" : "Saved"}
              </span>
              <span className="coven-step-label">Step 1 of 5</span>
            </div>
          </div>

          {state.ideaDraftRestored && (
            <StatusBanner
              tone="info"
              message="Restored your unsaved idea and repository draft from this browser."
              actionLabel="Discard draft"
              onAction={state.discardIdeaDraft}
              actionDisabled={disabled}
            />
          )}
          {state.discardedIdeaUndo && (
            <StatusBanner
              tone="info"
              message="Local draft discarded; restored the saved version."
              actionLabel="Undo discard"
              onAction={state.undoDiscardIdeaDraft}
              actionDisabled={disabled}
            />
          )}

          <label className="coven-field-label" htmlFor="product-idea">
            Your idea
          </label>
          <textarea
            ref={input}
            id="product-idea"
            className="coven-idea-input"
            value={state.idea}
            onChange={(event) => state.setIdea(event.target.value)}
            placeholder="An app that helps people… Tell us who it’s for and the features they’ll need."
            rows={8}
            maxLength={20000}
            required
            minLength={3}
            disabled={disabled}
            aria-describedby="idea-help idea-length"
          />
          <div className="coven-idea-helper">
            <span id="idea-help">
              Plain language is perfect. You can refine the plan afterward.
            </span>
            <span id="idea-length">
              {state.idea.length.toLocaleString()} / 20,000
            </span>
          </div>
          <div className="coven-examples">
            <p>Need a starting point? Try an example.</p>
            <div>
              {examples.map((example) => (
                <button
                  type="button"
                  key={example.name}
                  disabled={disabled}
                  onClick={() => {
                    setPreviousIdea(state.idea);
                    state.setIdea(example.idea);
                    input.current?.focus();
                  }}
                >
                  <Sparkles size={14} aria-hidden="true" />
                  {example.name}
                </button>
              ))}
            </div>
          </div>
          {previousIdea !== null && (
            <div className="coven-example-feedback" role="status">
              Example added. Make it your own.
              <button
                type="button"
                className="coven-text-button"
                disabled={disabled}
                onClick={() => {
                  state.setIdea(previousIdea);
                  setPreviousIdea(null);
                  input.current?.focus();
                }}
              >
                <Undo2 size={14} aria-hidden="true" />
                Undo
              </button>
            </div>
          )}
          <div className="coven-user-repos">
            <label className="coven-field-label" htmlFor="user-repo-link">
              Reference repositories <span>Optional · up to 20</span>
            </label>
            <p className="coven-user-repos-help">
              Have GitHub repositories you’d like Reforge to consider? Add their
              links—usable components will be integrated into matching modules,
              and anything unsuitable will be listed with a reason.
            </p>
            <div className="coven-user-repos-input-row">
              <input
                ref={repoInput}
                id="user-repo-link"
                type="text"
                value={repoDraft}
                disabled={disabled}
                placeholder="https://github.com/owner/repo or owner/repo"
                aria-invalid={!!repoError}
                aria-describedby={
                  [
                    repoError ? "repo-input-error" : "",
                    repoStatus ? "repo-input-status" : "",
                  ]
                    .filter(Boolean)
                    .join(" ") || undefined
                }
                onChange={(event) => {
                  setRepoDraft(event.target.value);
                  if (repoError) setRepoError("");
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    addRepoLinks(repoDraft);
                  }
                }}
              />
              <button
                type="button"
                className="coven-secondary-button"
                disabled={disabled || !repoDraft.trim()}
                onClick={() => addRepoLinks(repoDraft)}
              >
                <Plus size={15} aria-hidden="true" />
                Add repo
              </button>
            </div>
            {repoError && (
              <p
                id="repo-input-error"
                className="coven-field-error"
                role="alert"
              >
                <CircleAlert size={15} aria-hidden="true" />
                <span>{repoError}</span>
              </p>
            )}
            {repoStatus && (
              <p
                id="repo-input-status"
                className="coven-repo-feedback"
                role="status"
              >
                {repoStatus}
              </p>
            )}
            {removedRepo && (
              <div className="coven-example-feedback" role="status">
                Removed {removedRepo.url}.
                <button
                  type="button"
                  className="coven-text-button"
                  disabled={disabled}
                  onClick={undoRemoveRepo}
                >
                  <Undo2 size={14} aria-hidden="true" />
                  Undo
                </button>
              </div>
            )}
            {!!state.repoUrls.length && (
              <ul
                className="coven-user-repo-chips"
                aria-label="Added repositories"
              >
                {state.repoUrls.map((url, index) => (
                  <li key={url}>
                    <GitBranch size={13} aria-hidden="true" />
                    <span>{url}</span>
                    <button
                      type="button"
                      disabled={disabled}
                      aria-label={`Remove ${url}`}
                      onClick={() => removeRepoLink(url, index)}
                    >
                      <X size={13} aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {state.current && (
            <div className="coven-version-note">
              <FileText size={18} aria-hidden="true" />
              <p>
                Blueprint v{state.current.version} is already saved. Generating
                again creates a new version for review.
              </p>
              <Link href={`/projects/${state.data!.project.id}?view=blueprint`}>
                Review saved plan
                <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </div>
          )}
          {state.pendingBuild && (
            <p className="coven-inline-warning">
              A build is {state.pendingBuild.status}. Open its timeline before
              changing the plan.
            </p>
          )}
          <div className="coven-idea-submit">
            <span>
              <ShieldCheck size={17} aria-hidden="true" />
              Planning only. No code is executed.
            </span>
            <button
              className="coven-button"
              type="submit"
              disabled={submitDisabled}
              aria-busy={generating}
            >
              {generating ? (
                <LoaderCircle
                  size={17}
                  className="coven-spin"
                  aria-hidden="true"
                />
              ) : (
                <Sparkles size={17} aria-hidden="true" />
              )}
              {generating
                ? "Shaping your blueprint…"
                : state.current
                  ? "Generate new version"
                  : "Shape my blueprint"}
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          </div>
          {submitReason && <p className="coven-inline-hint">{submitReason}</p>}
          <OperationStatus
            active={generating}
            phase={state.planningStatus.phase}
            elapsedLabel={state.planningStatus.elapsedLabel}
            isDelayed={state.planningStatus.isDelayed}
            isVeryDelayed={state.planningStatus.isVeryDelayed}
            onStopWaiting={state.stopWaiting}
            description="Turning your idea into requirements, modules, and architecture. Your blueprint will appear here when ready."
          />
        </form>
      </section>
      <aside className="coven-idea-guide" aria-label="Planning guide">
        <Lightbulb size={27} strokeWidth={1.5} aria-hidden="true" />
        <h2>
          A thought, not a<br />
          technical spec.
        </h2>
        <p>
          You don’t need to choose a framework or database. Begin with the
          people and the problem.
        </p>
        <ol>
          <li>
            <span>1</span>
            <div>
              <h3>Tell us what matters</h3>
              <p>Who is it for? What should they be able to do?</p>
            </div>
          </li>
          <li>
            <span>2</span>
            <div>
              <h3>Make the plan yours</h3>
              <p>Review the requirements, modules, and decisions.</p>
            </div>
          </li>
          <li>
            <span>3</span>
            <div>
              <h3>Give it the green light</h3>
              <p>Approve the exact blueprint before a build can start.</p>
            </div>
          </li>
        </ol>
        <div className="coven-guide-note">
          <FileText size={22} aria-hidden="true" />
          <p>
            Your next step is an editable blueprint.
            <strong>You have the final say.</strong>
          </p>
        </div>
      </aside>
    </div>
  );
}
