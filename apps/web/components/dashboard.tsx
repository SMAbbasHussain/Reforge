"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  CircleAlert,
  FolderPlus,
  LayoutGrid,
  List,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { api, ApiError, type Project, type User } from "@/lib/api";
import { clearProjectDrafts, clearUserDrafts } from "@/lib/draft-storage";
import { triggerHaptic } from "@/lib/haptics";
import { formatProjectDate, presentProject } from "@/lib/project-presentation";
import { CovenArt } from "@/components/coven/coven-art";
import { CovenHeader } from "@/components/coven/coven-header";
import { ProjectCard } from "@/components/coven/project-card";

export function Dashboard() {
  const router = useRouter();
  const reducedMotion = useReducedMotion();
  const [user, setUser] = useState<User | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "attention">("all");
  const [view, setView] = useState<"grid" | "list">("grid");
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const requestVersion = useRef(0);
  const createInFlight = useRef(false);
  const nameInput = useRef<HTMLInputElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const createSection = useRef<HTMLElement>(null);
  const createTrigger = useRef<HTMLButtonElement>(null);

  const load = useCallback(
    async (manual = false) => {
      const version = ++requestVersion.current;
      setRefreshing(manual);
      setLoadError("");
      if (manual) setNotice("");
      try {
        const [me, list] = await Promise.all([api.me(), api.listProjects()]);
        if (version !== requestVersion.current) return;
        setUser(me);
        setProjects(list);
        if (manual) setNotice("Your projects are up to date.");
      } catch (caught) {
        if (version !== requestVersion.current) return;
        if (caught instanceof ApiError && caught.status === 401) {
          router.replace("/login");
          return;
        }
        setLoadError(
          caught instanceof ApiError
            ? caught.message
            : "Could not load your projects. Please try again.",
        );
      } finally {
        if (version === requestVersion.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [router],
  );

  useEffect(() => {
    const activeRequests = requestVersion;
    void load();
    return () => {
      activeRequests.current++;
    };
  }, [load]);
  useEffect(() => {
    if (showCreate) {
      nameInput.current?.focus({ preventScroll: true });
      createSection.current?.scrollIntoView({
        behavior: reducedMotion ? "instant" : "smooth",
        block: "center",
      });
    }
  }, [showCreate, reducedMotion]);

  const sortedProjects = useMemo(
    () =>
      [...projects].sort(
        (a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at),
      ),
    [projects],
  );
  const attentionCount = projects.filter(
    (project) => presentProject(project).needsAttention,
  ).length;
  const visibleProjects = sortedProjects.filter(
    (project) =>
      (filter === "all" || presentProject(project).needsAttention) &&
      `${project.name} ${project.description}`
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );

  function openCreate() {
    setShowCreate(true);
    setCreateError("");
    if (showCreate) {
      nameInput.current?.focus({ preventScroll: true });
      createSection.current?.scrollIntoView({
        behavior: reducedMotion ? "instant" : "smooth",
        block: "center",
      });
    }
  }
  function closeCreate() {
    setShowCreate(false);
    createTrigger.current?.focus();
  }
  async function deleteProject(project: Project) {
    if (deletingId) return;
    setDeletingId(project.id);
    setActionError("");
    try {
      await api.deleteProject(project.id);
      clearProjectDrafts(user?.id, project.id);
      setProjects((prev) => prev.filter((item) => item.id !== project.id));
      setNotice(`"${project.name}" and its local workspace files were deleted.`);
      triggerHaptic("confirm");
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        router.replace("/login");
        return;
      }
      setActionError(
        caught instanceof ApiError
          ? caught.message
          : "Could not delete project. Please try again.",
      );
      triggerHaptic("error");
    } finally {
      setDeletingId(null);
    }
  }
  async function create(event: React.FormEvent) {
    event.preventDefault();
    if (createInFlight.current) return;
    if (!name.trim()) {
      setCreateError("Give your project a name to continue.");
      triggerHaptic("error");
      nameInput.current?.focus();
      return;
    }
    createInFlight.current = true;
    setCreating(true);
    setCreateError("");
    let navigated = false;
    try {
      const project = await api.createProject(name.trim(), description.trim());
      setNotice(`${project.name} created. Opening your planning workspace…`);
      triggerHaptic("confirm");
      navigated = true;
      router.push(`/projects/${project.id}`);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        navigated = true;
        router.replace("/login");
        return;
      }
      triggerHaptic("error");
      setCreateError(
        caught instanceof ApiError
          ? caught.message
          : "Could not create your project. Your details are saved here; please try again.",
      );
    } finally {
      if (!navigated) {
        createInFlight.current = false;
        setCreating(false);
      }
    }
  }
  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    setActionError("");
    try {
      clearUserDrafts(user?.id);
      await api.logout();
      router.replace("/login");
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        router.replace("/login");
        return;
      }
      setActionError(
        caught instanceof ApiError
          ? caught.message
          : "Could not sign out. Please try again.",
      );
      setSigningOut(false);
    }
  }
  function clearFilters() {
    setQuery("");
    setFilter("all");
    searchInput.current?.focus();
  }

  return (
    <div className="coven-workspace">
      <a className="coven-skip-link" href="#workspace-main">
        Skip to projects
      </a>
      <CovenHeader
        user={user}
        onCreate={openCreate}
        createOpen={showCreate}
        onSignOut={() => void signOut()}
        signingOut={signingOut}
      />
      <main id="workspace-main" className="coven-main">
        <section className="coven-hero" aria-labelledby="workspace-title">
          <div className="coven-hero-copy">
            <p className="coven-greeting">
              <Sparkles
                className="coven-greeting-icon"
                size={13}
                aria-hidden="true"
              />
              {user
                ? `Hello, ${user.display_name?.split(" ")[0] || "there"}`
                : "Your creative workspace"}
              <span aria-hidden="true"> / </span>let’s make something.
            </p>
            <h1 id="workspace-title">
              Something brilliant
              <br />
              is <em>brewing.</em>
            </h1>
            <p className="coven-hero-description">
              Describe what you imagine. Shape the plan.
              <br className="coven-desktop-break" /> Build something you can
              call your own.
            </p>
            <button
              ref={createTrigger}
              className="coven-button"
              type="button"
              onClick={openCreate}
              aria-expanded={showCreate}
              aria-controls="new-project"
            >
              <Plus size={18} aria-hidden="true" />
              Bring an idea to life
              <ArrowUpRight size={17} aria-hidden="true" />
            </button>
            <p className="coven-footnote">
              <ShieldCheck size={15} aria-hidden="true" />
              You stay in control. Every build starts with your approval.
            </p>
          </div>
          <CovenArt />
        </section>

        {actionError && (
          <div className="coven-alert" role="alert">
            <CircleAlert size={18} aria-hidden="true" />
            <p>{actionError}</p>
            <button
              type="button"
              className="coven-icon-button"
              aria-label="Dismiss error"
              onClick={() => setActionError("")}
            >
              <X size={17} />
            </button>
          </div>
        )}

        <AnimatePresence>
          {showCreate && (
            <motion.section
              ref={createSection}
              id="new-project"
              className="coven-create"
              aria-labelledby="create-title"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reducedMotion ? 0 : 0.2 }}
            >
              <div className="coven-section-heading">
                <div>
                  <h2 id="create-title">What shall we make?</h2>
                </div>
                <button
                  type="button"
                  className="coven-icon-button"
                  aria-label="Close new project form"
                  onClick={closeCreate}
                  disabled={creating}
                >
                  <X size={19} />
                </button>
              </div>
              <form onSubmit={create} aria-busy={creating}>
                <div className="coven-form-fields">
                  <label htmlFor="project-name">
                    Project name <span>Required</span>
                    <input
                      ref={nameInput}
                      id="project-name"
                      placeholder="e.g. Team messenger"
                      value={name}
                      onChange={(event) => setName(event.target.value)}
                      maxLength={200}
                      required
                      disabled={creating}
                      aria-invalid={!!createError}
                      aria-describedby={
                        createError ? "create-error" : undefined
                      }
                    />
                  </label>
                  <label htmlFor="project-description">
                    A few words about your idea <span>Optional</span>
                    <textarea
                      id="project-description"
                      placeholder="Who is it for? What should it help them do?"
                      value={description}
                      onChange={(event) => setDescription(event.target.value)}
                      rows={2}
                      disabled={creating}
                    />
                  </label>
                </div>
                {createError && (
                  <p
                    className="coven-field-error"
                    id="create-error"
                    role="alert"
                  >
                    <CircleAlert size={16} aria-hidden="true" />
                    {createError}
                  </p>
                )}
                <div className="coven-form-footer">
                  <p>
                    <ShieldCheck size={15} aria-hidden="true" />
                    Creating a project doesn’t start a build.
                  </p>
                  <button
                    className="coven-button"
                    type="submit"
                    disabled={creating}
                    aria-busy={creating}
                  >
                    {creating ? (
                      <LoaderCircle
                        size={17}
                        className="coven-spin"
                        aria-hidden="true"
                      />
                    ) : (
                      <ArrowRight size={17} aria-hidden="true" />
                    )}
                    {creating ? "Creating your project…" : "Create project"}
                  </button>
                </div>
              </form>
            </motion.section>
          )}
        </AnimatePresence>

        <div className="coven-workspace-content">
          <section
            className="coven-projects-section"
            aria-labelledby="projects-title"
            aria-busy={loading || refreshing}
          >
            <div className="coven-section-heading">
              <div>
                <h2 id="projects-title">
                  Your projects{" "}
                  {!loading && (
                    <span className="coven-count">{projects.length}</span>
                  )}
                </h2>
                <p>Your ideas, at every stage of becoming.</p>
              </div>
              <button
                className="coven-text-button"
                type="button"
                onClick={() => void load(true)}
                disabled={loading || refreshing}
                aria-busy={refreshing}
              >
                <RefreshCw
                  size={15}
                  className={refreshing ? "coven-spin" : ""}
                  aria-hidden="true"
                />
                {refreshing ? "Refreshing…" : "Refresh"}
              </button>
            </div>
            <div
              className="coven-notice coven-notice-inline"
              role="status"
              aria-live="polite"
            >
              {notice && (
                <>
                  <Check size={16} aria-hidden="true" />
                  <span>{notice}</span>
                </>
              )}
            </div>
            <div className="coven-project-toolbar">
              <div
                className="coven-filter-tabs"
                role="group"
                aria-label="Filter projects"
              >
                <button
                  type="button"
                  aria-pressed={filter === "all"}
                  onClick={() => setFilter("all")}
                >
                  All projects
                </button>
                <button
                  type="button"
                  aria-pressed={filter === "attention"}
                  onClick={() => setFilter("attention")}
                >
                  Needs attention{!loading && <span>{attentionCount}</span>}
                </button>
              </div>
              <div className="coven-project-tools">
                <div className="coven-search">
                  <Search size={16} aria-hidden="true" />
                  <input
                    ref={searchInput}
                    aria-label="Search projects"
                    placeholder="Find a project…"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                  />
                  {query && (
                    <button
                      type="button"
                      aria-label="Clear search"
                      onClick={() => {
                        setQuery("");
                        searchInput.current?.focus();
                      }}
                    >
                      <X size={15} aria-hidden="true" />
                    </button>
                  )}
                </div>
                <div
                  className="coven-view-switch"
                  role="group"
                  aria-label="Project view"
                >
                  <button
                    type="button"
                    aria-label="Grid view"
                    aria-pressed={view === "grid"}
                    onClick={() => setView("grid")}
                  >
                    <LayoutGrid size={17} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    aria-label="List view"
                    aria-pressed={view === "list"}
                    onClick={() => setView("list")}
                  >
                    <List size={18} aria-hidden="true" />
                  </button>
                </div>
              </div>
            </div>
            {loadError && (
              <div className="coven-alert" role="alert">
                <CircleAlert size={18} aria-hidden="true" />
                <p>
                  {loadError}
                  {projects.length > 0 && " Showing your last loaded projects."}
                </p>
                <button
                  className="coven-text-button"
                  type="button"
                  onClick={() => void load(true)}
                  disabled={refreshing}
                >
                  Try again
                </button>
              </div>
            )}
            {loading ? (
              <div className="coven-loading">
                <p role="status">
                  <LoaderCircle
                    size={18}
                    className="coven-spin"
                    aria-hidden="true"
                  />
                  Loading your workspace…
                </p>
                <div className="coven-project-grid" aria-hidden="true">
                  <div className="coven-skeleton" />
                  <div className="coven-skeleton" />
                </div>
              </div>
            ) : projects.length > 0 ? (
              <>
                <p className="coven-result-count" role="status">
                  {visibleProjects.length === projects.length
                    ? `${projects.length} project${projects.length === 1 ? "" : "s"}`
                    : `${visibleProjects.length} of ${projects.length} projects`}
                </p>
                {visibleProjects.length ? (
                  <div
                    className={`coven-project-grid ${view === "list" ? "as-list" : ""}`}
                  >
                    {visibleProjects.map((project) => (
                      <ProjectCard
                        key={project.id}
                        project={project}
                        deleting={deletingId === project.id}
                        onDelete={(target) => void deleteProject(target)}
                      />
                    ))}
                  </div>
                ) : (
                  <div className="coven-empty">
                    <Search size={28} aria-hidden="true" />
                    <h3>
                      {filter === "attention" && !query
                        ? "You’re all caught up."
                        : "No projects found."}
                    </h3>
                    <p>
                      {filter === "attention" && !query
                        ? "No projects currently need your approval or attention."
                        : "Try another name or clear your filters to see every project."}
                    </p>
                    <button
                      type="button"
                      className="coven-text-button"
                      onClick={clearFilters}
                    >
                      Show all projects
                      <ArrowRight size={15} aria-hidden="true" />
                    </button>
                  </div>
                )}
              </>
            ) : (
              !loadError && (
                <div className="coven-empty coven-first-project">
                  <FolderPlus size={32} strokeWidth={1.5} aria-hidden="true" />
                  <h3>Your first idea belongs here.</h3>
                  <p>
                    Start with a name. We’ll help you work through the details
                    in your planning workspace.
                  </p>
                  <button
                    type="button"
                    className="coven-button"
                    onClick={openCreate}
                  >
                    <Plus size={17} aria-hidden="true" />
                    Create your first project
                  </button>
                </div>
              )
            )}
          </section>

          <aside
            className="coven-workspace-aside"
            aria-label="Workspace guide and updates"
          >
            <section className="coven-recent">
              <h2>Recent updates</h2>
              {sortedProjects.length ? (
                <ol>
                  {sortedProjects.slice(0, 3).map((project) => {
                    const state = presentProject(project);
                    return (
                      <li key={project.id}>
                        <span
                          className={`coven-activity-dot ${state.tone}`}
                          aria-hidden="true"
                        />
                        <div>
                          <Link href={state.href}>
                            {project.name}
                            <ArrowUpRight size={13} aria-hidden="true" />
                          </Link>
                          <p>{state.label}</p>
                          <time dateTime={project.updated_at}>
                            {formatProjectDate(project.updated_at)}
                          </time>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <p className="coven-aside-note">
                  {loading
                    ? "Your latest project updates will appear here."
                    : "Once you create a project, its latest status will appear here."}
                </p>
              )}
            </section>
            <section className="coven-workflow">
              <Sparkles size={22} strokeWidth={1.5} aria-hidden="true" />
              <h2>One idea. A clear path.</h2>
              <p>
                Take it one step at a time. You make the important decisions.
              </p>
              <ol>
                <li>
                  <span>01</span>
                  <div>
                    <strong>Describe</strong>
                    <p>Tell us what you want to create.</p>
                  </div>
                </li>
                <li>
                  <span>02</span>
                  <div>
                    <strong>Review</strong>
                    <p>Shape and approve your blueprint.</p>
                  </div>
                </li>
                <li>
                  <span>03</span>
                  <div>
                    <strong>Build & explore</strong>
                    <p>Follow progress. Inspect the result.</p>
                  </div>
                </li>
              </ol>
            </section>
          </aside>
        </div>
        <footer className="coven-footer">
          <span>A little imagination. A lot of possibility.</span>
          <span>Made with intention. Built with your approval.</span>
        </footer>
      </main>
    </div>
  );
}
