"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import {
  ArrowRight,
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
import { motion, useReducedMotion } from "motion/react";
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
  const input = useRef<HTMLTextAreaElement>(null);
  const reducedMotion = useReducedMotion();
  const disabled =
    state.busy !== null || !!state.loadError || !!state.pendingBuild;
  const generating = state.busy === "plan";

  function addRepoLinks(raw: string) {
    const pieces = raw
      .split(/[\n,\s]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    if (!pieces.length) return;
    const existing = new Set(state.repoUrls.map((url) => url.toLowerCase()));
    const next = [...state.repoUrls];
    for (const item of pieces) {
      if (next.length >= 20) break;
      const normalized = /^[^/\s]+\/[^/\s]+$/.test(item)
        ? `https://github.com/${item}`
        : item;
      if (!existing.has(normalized.toLowerCase())) {
        existing.add(normalized.toLowerCase());
        next.push(normalized);
      }
    }
    state.setRepoUrls(next);
    setRepoDraft("");
  }

  function removeRepoLink(url: string) {
    state.setRepoUrls(state.repoUrls.filter((item) => item !== url));
  }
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
            <span className="coven-step-label">Step 1 of 5</span>
          </div>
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
              Reference repositories <span>Optional</span>
            </label>
            <p className="coven-user-repos-help">
              Have GitHub repositories you’d like Reforge to consider? Add their
              links—usable components will be integrated into matching modules,
              and anything unsuitable will be listed with a reason.
            </p>
            <div className="coven-user-repos-input-row">
              <input
                id="user-repo-link"
                type="text"
                value={repoDraft}
                disabled={disabled}
                placeholder="https://github.com/owner/repo or owner/repo"
                onChange={(event) => setRepoDraft(event.target.value)}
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
            {!!state.repoUrls.length && (
              <ul className="coven-user-repo-chips" aria-label="Added repositories">
                {state.repoUrls.map((url) => (
                  <li key={url}>
                    <GitBranch size={13} aria-hidden="true" />
                    <span>{url}</span>
                    <button
                      type="button"
                      disabled={disabled}
                      aria-label={`Remove ${url}`}
                      onClick={() => removeRepoLink(url)}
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
              disabled={disabled || state.idea.trim().length < 3}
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
          {generating && (
            <motion.div
              className="coven-planning-progress"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: reducedMotion ? 0 : 0.2 }}
              role="status"
            >
              <span className="coven-planning-track">
                <motion.i
                  animate={reducedMotion ? undefined : { x: ["-100%", "300%"] }}
                  transition={{
                    duration: 2,
                    repeat: Infinity,
                    ease: "easeInOut",
                  }}
                />
              </span>
              <p>
                Turning your idea into requirements, modules, and architecture.
                This can take a moment; your blueprint will appear here when
                it’s ready.
              </p>
            </motion.div>
          )}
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
