"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import {
  Check,
  ChevronRight,
  Code2,
  FileText,
  FolderKanban,
  Hammer,
  Lightbulb,
  Search,
} from "lucide-react";

export type ProjectView =
  "idea" | "blueprint" | "discovery" | "build" | "explore";
type NavigationProps = {
  projectId: string;
  active: ProjectView;
  hasBlueprint: boolean;
  hasBuild: boolean;
  canExplore: boolean;
};

export function ProjectNavigation({
  projectId,
  active,
  hasBlueprint,
  hasBuild,
  canExplore,
}: NavigationProps) {
  const base = `/projects/${projectId}`;
  const links = [
    {
      id: "projects",
      label: "Projects",
      href: "/",
      icon: FolderKanban,
      available: true,
    },
    {
      id: "idea",
      label: "Idea",
      href: `${base}?view=idea`,
      icon: Lightbulb,
      available: true,
    },
    {
      id: "blueprint",
      label: "Blueprint",
      href: `${base}?view=blueprint`,
      icon: FileText,
      available: hasBlueprint,
    },
    {
      id: "discovery",
      label: "Discovery",
      href: `${base}?view=discovery`,
      icon: Search,
      available: hasBlueprint,
    },
    {
      id: "build",
      label: "Build",
      href: `${base}/build`,
      icon: Hammer,
      available: hasBuild || active === "build",
    },
    {
      id: "explore",
      label: "Source",
      href: `${base}/explorer`,
      icon: Code2,
      available: canExplore,
    },
  ];
  return (
    <>
      {links
        .filter((link) => link.available)
        .map(({ id, label, href, icon: Icon }) => (
          <Link
            key={id}
            href={href}
            className={active === id ? "is-current" : ""}
            aria-current={active === id ? "page" : undefined}
            title={
              id === "explore"
                ? "Source workspace for the latest completed build"
                : undefined
            }
          >
            <Icon size={17} aria-hidden="true" />
            {label}
          </Link>
        ))}
    </>
  );
}

export function ProjectWorkflow({
  projectId,
  active,
  hasBlueprint,
  hasBuild,
  canExplore,
  approved,
  discovered = false,
}: NavigationProps & { approved: boolean; discovered?: boolean }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const nav = ref.current;
    const link = nav?.querySelector<HTMLElement>('[aria-current="step"]');
    if (nav && link) {
      const item = link.getBoundingClientRect();
      const bounds = nav.getBoundingClientRect();
      if (item.left < bounds.left || item.right > bounds.right)
        nav.scrollLeft += item.left - bounds.left - 10;
    }
  }, [active, hasBlueprint, hasBuild, canExplore, approved, discovered]);
  const base = `/projects/${projectId}`;
  const steps = [
    {
      id: "idea",
      label: "Describe",
      href: `${base}?view=idea`,
      available: true,
      done: hasBlueprint,
    },
    {
      id: "blueprint",
      label: "Review",
      href: `${base}?view=blueprint`,
      available: hasBlueprint,
      done: approved,
    },
    {
      id: "discovery",
      label: "Discover",
      href: `${base}?view=discovery`,
      available: hasBlueprint,
      done: discovered,
    },
    {
      id: "build",
      label: "Build",
      href: `${base}/build`,
      available: hasBuild || active === "build",
      done: canExplore,
    },
    {
      id: "explore",
      label: "Explore",
      href: `${base}/explorer`,
      available: canExplore,
      done: false,
    },
  ];
  return (
    <nav
      className="coven-planning-steps"
      aria-label="Project workflow"
      ref={ref}
    >
      <ol>
        {steps.map((step, index) => (
          <li
            key={step.id}
            className={
              active === step.id ? "is-current" : step.done ? "is-done" : ""
            }
          >
            {step.available ? (
              <Link
                href={step.href}
                aria-current={active === step.id ? "step" : undefined}
              >
                <span>
                  {step.done && active !== step.id ? (
                    <Check size={13} aria-hidden="true" />
                  ) : (
                    index + 1
                  )}
                </span>
                {step.label}
              </Link>
            ) : (
              <span
                aria-disabled="true"
                title={
                  index < 3
                    ? "Generate a blueprint to unlock this step"
                    : index === 4
                      ? "Available after a build completes"
                      : "Available after a build is created"
                }
              >
                <span>{index + 1}</span>
                {step.label}
              </span>
            )}
            {index < steps.length - 1 && (
              <ChevronRight size={13} aria-hidden="true" />
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
