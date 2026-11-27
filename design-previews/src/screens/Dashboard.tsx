import { useState } from "react";
import {
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  Clock3,
  GitBranch,
  LayoutGrid,
  List,
  MessageSquare,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import { useDemo } from "../context";
import { themes, type Screen } from "../data";
import { BrandArt } from "../components/BrandArt";
import { Badge, Button, IconButton } from "../components/ui";

const projectSamples: {
  name: string;
  description: string;
  status: string;
  kind: "warning" | "success" | "neutral";
  icon: LucideIcon;
  stage: number;
  target: Screen;
  color: string;
}[] = [
  {
    name: "Team Messenger",
    description: "A better place for conversations and shared ideas.",
    status: "Needs your approval",
    kind: "warning",
    icon: MessageSquare,
    stage: 2,
    target: "blueprint",
    color: "purple",
  },
  {
    name: "Personal Space",
    description: "Files, beautifully organized. Always within reach.",
    status: "Ready to explore",
    kind: "success",
    icon: LayoutGrid,
    stage: 5,
    target: "preview",
    color: "green",
  },
  {
    name: "The Daily Ritual",
    description: "A thoughtful habit tracker for everyday progress.",
    status: "Draft",
    kind: "neutral",
    icon: Clock3,
    stage: 1,
    target: "idea",
    color: "peach",
  },
];
export function Dashboard() {
  const { theme, navigate, notify } = useDemo();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [list, setList] = useState(false);
  const projects = projectSamples.filter(
    (p) =>
      p.name.toLowerCase().includes(search.toLowerCase()) &&
      (filter !== "attention" || p.kind === "warning"),
  );
  return (
    <div className="dashboard">
      <section className="dashboard-hero">
        <div className="hero-copy">
          <p className="greeting">
            Good evening, Alex{" "}
            <span className="greeting-mark" aria-hidden="true">
              /
            </span>{" "}
            let's make something.
          </p>
          <h1>
            {theme === "coven" ? (
              <>
                Something brilliant
                <br />
                is <em>brewing.</em>
              </>
            ) : theme === "ion" ? (
              <>
                Big ideas.
                <br />
                <span>Forward motion.</span>
              </>
            ) : (
              <>
                Make room for your
                <br />
                next <em>good idea.</em>
              </>
            )}
          </h1>
          <p className="hero-description">
            Describe what you imagine. Shape the plan.
            <br className="desktop-break" /> Build something you can call your
            own.
          </p>
          <Button icon={Plus} onClick={() => navigate("idea")}>
            {theme === "coven"
              ? "Bring an idea to life"
              : theme === "ion"
                ? "Start something new"
                : "Create your next project"}
            <ArrowUpRight size={16} />
          </Button>
          <div className="hero-footnote">
            <ShieldCheck size={14} /> You stay in control. Every build starts
            with your approval.
          </div>
        </div>
        <BrandArt theme={theme} />
      </section>
      <div className="workspace-content">
        <section className="projects-section">
          <div className="section-title">
            <div>
              <h2>
                {theme === "atelier" ? "On your worktable" : "Your projects"}{" "}
                <span className="count">3</span>
              </h2>
              <p>A few ideas, at different stages of becoming.</p>
            </div>
            <Button
              variant="quiet"
              icon={ArrowUpRight}
              onClick={() => {
                setSearch("");
                setFilter("all");
                notify("Showing all three sample projects.");
              }}
            >
              View all
            </Button>
          </div>
          <div className="project-toolbar">
            <div
              className="filter-tabs"
              role="group"
              aria-label="Filter projects"
            >
              <button
                type="button"
                className={filter === "all" ? "active" : ""}
                onClick={() => setFilter("all")}
              >
                All projects
              </button>
              <button
                type="button"
                className={filter === "attention" ? "active" : ""}
                onClick={() => setFilter("attention")}
              >
                Needs attention <span>1</span>
              </button>
            </div>
            <div className="project-tools">
              <label className="search-field">
                <Search size={15} />
                <input
                  aria-label="Search projects"
                  placeholder="Find a project…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              <IconButton
                icon={list ? LayoutGrid : List}
                label={
                  list ? "Show projects as cards" : "Show projects as a list"
                }
                onClick={() => setList(!list)}
              />
            </div>
          </div>
          <div className={`project-collection ${list ? "as-list" : ""}`}>
            {projects.map((project, i) => {
              const Icon = project.icon;
              return (
                <button
                  type="button"
                  key={project.name}
                  className={`project-card project-${project.color}`}
                  onClick={() => navigate(project.target)}
                >
                  <div className="project-cover">
                    <Icon size={30} strokeWidth={1.4} />
                    <div className="cover-geometry">
                      <i />
                      <i />
                      <i />
                    </div>
                    <span className="project-cover-index">
                      {String(i + 1).padStart(2, "0")}
                    </span>
                  </div>
                  <div className="project-card-content">
                    <div className="project-card-title">
                      <h3>{project.name}</h3>
                      <ArrowUpRight size={17} />
                    </div>
                    <p>{project.description}</p>
                    <Badge kind={project.kind}>{project.status}</Badge>
                    <div className="project-footer">
                      <div
                        className="mini-workflow"
                        aria-label={`${project.stage} of 5 workflow steps reached`}
                      >
                        {Array.from({ length: 5 }, (_, i) => (
                          <span
                            className={i < project.stage ? "filled" : ""}
                            key={i}
                          />
                        ))}
                      </div>
                      <span>
                        {project.stage === 5
                          ? "Explore app"
                          : project.stage === 2
                            ? "Review blueprint"
                            : "Continue idea"}
                        <ArrowRight size={13} />
                      </span>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
          {!projects.length && (
            <div className="empty-state">
              <Search size={26} />
              <h3>No matching projects</h3>
              <p>Try a different name or clear your filters.</p>
              <Button
                variant="secondary"
                onClick={() => {
                  setSearch("");
                  setFilter("all");
                }}
              >
                Clear filters
              </Button>
            </div>
          )}
        </section>
        <aside className="activity-section">
          <div className="section-title">
            <h2>In the making</h2>
            <span className="live-label">
              <span />
              Activity
            </span>
          </div>
          <div className="activity-item">
            <span className="activity-icon">
              <GitBranch size={16} />
            </span>
            <div>
              <strong>A plan, ready for you</strong>
              <p>Review the Team Messenger blueprint before its first build.</p>
              <button
                type="button"
                className="text-link"
                onClick={() => navigate("blueprint")}
              >
                Review blueprint <ArrowRight size={13} />
              </button>
              <small>12 minutes ago · Sample</small>
            </div>
          </div>
          <div className="activity-item">
            <span className="activity-icon">
              <ArrowDownToLine size={16} />
            </span>
            <div>
              <strong>Personal Space is ready</strong>
              <p>Your files, source, and preview are waiting.</p>
              <small>Yesterday · Sample</small>
            </div>
          </div>
          <div className="activity-item">
            <span className="activity-icon">
              <Sparkles size={16} />
            </span>
            <div>
              <strong>Every project starts here</strong>
              <p>Your next idea doesn't need to be perfectly formed.</p>
              <small>{themes[theme].descriptor}</small>
            </div>
          </div>
          <div className="workflow-tip">
            <span className="tip-heading">A clear path from idea to app</span>
            <div>
              <span>Describe</span>
              <ArrowRight size={12} />
              <span>Review</span>
              <ArrowRight size={12} />
              <span>Build</span>
            </div>
            <p>You choose the direction. Reforge connects the pieces.</p>
          </div>
        </aside>
      </div>
    </div>
  );
}
