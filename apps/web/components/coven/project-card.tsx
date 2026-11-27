import Link from "next/link";
import { ArrowRight, ArrowUpRight, Blocks } from "lucide-react";
import type { Project } from "@/lib/api";
import {
  formatProjectDate,
  presentProject,
  projectCover,
} from "@/lib/project-presentation";

export function ProjectCard({ project }: { project: Project }) {
  const presentation = presentProject(project);
  return (
    <Link
      href={presentation.href}
      className={`coven-project-card cover-${projectCover(project.id)}`}
    >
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
  );
}
