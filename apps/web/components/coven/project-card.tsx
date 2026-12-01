"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  Blocks,
  LoaderCircle,
  Trash2,
} from "lucide-react";
import type { Project } from "@/lib/api";
import {
  formatProjectDate,
  presentProject,
  projectCover,
} from "@/lib/project-presentation";

export function ProjectCard({
  project,
  deleting = false,
  onDelete,
}: {
  project: Project;
  deleting?: boolean;
  onDelete?: (project: Project) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const presentation = presentProject(project);
  return (
    <article
      className={`coven-project-card cover-${projectCover(project.id)}`}
    >
      <Link href={presentation.href} className="coven-project-card-link">
        <div className="coven-project-cover" aria-hidden="true">
          <Blocks size={32} strokeWidth={1.4} />
          <div className="coven-cover-lines">
            <i />
            <i />
            <i />
          </div>
        </div>
        <div className="coven-project-content">
          <div className="coven-project-title">
            <h3>{project.name}</h3>
            <ArrowUpRight size={18} aria-hidden="true" />
          </div>
          <p>
            {project.description ||
              "Your next idea is ready to take shape. Add its details in the planning workspace."}
          </p>
          <span className={`coven-status ${presentation.tone}`}>
            <span aria-hidden="true" />
            {presentation.label}
          </span>
          <div className="coven-project-footer">
            <time dateTime={project.updated_at}>
              Updated {formatProjectDate(project.updated_at)}
            </time>
            <span>
              {presentation.action}
              <ArrowRight size={14} aria-hidden="true" />
            </span>
          </div>
        </div>
      </Link>
      {onDelete && !confirming && (
        <button
          type="button"
          className="coven-project-delete"
          aria-label={`Delete project ${project.name}`}
          title="Delete project and all local files"
          disabled={deleting}
          onClick={() => setConfirming(true)}
        >
          <Trash2 size={14} aria-hidden="true" />
        </button>
      )}
      {onDelete && confirming && (
        <div
          className="coven-project-delete-confirm"
          role="alertdialog"
          aria-label={`Confirm deletion of ${project.name}`}
        >
          <p>
            Delete <strong>{project.name}</strong>? This permanently removes the
            project and all local files from disk.
          </p>
          <div>
            <button
              type="button"
              className="coven-secondary-button"
              disabled={deleting}
              onClick={() => setConfirming(false)}
            >
              Cancel
            </button>
            <button
              type="button"
              className="coven-cancel-confirm"
              disabled={deleting}
              onClick={() => onDelete(project)}
            >
              {deleting ? (
                <LoaderCircle
                  size={14}
                  className="coven-spin"
                  aria-hidden="true"
                />
              ) : (
                <Trash2 size={14} aria-hidden="true" />
              )}
              {deleting ? "Deleting…" : "Delete"}
            </button>
          </div>
        </div>
      )}
    </article>
  );
}
