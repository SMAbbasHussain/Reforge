"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { api, ApiError, type Project, type User } from "@/lib/api";
import { StatusPill } from "@/components/status-pill";

export function Dashboard() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    try {
      const [me, list] = await Promise.all([api.me(), api.listProjects()]);
      setUser(me);
      setProjects(list);
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        router.replace("/login");
        return;
      }
      setError(caught instanceof ApiError ? caught.message : "Could not load projects");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    void load();
  }, [load]);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const project = await api.createProject(name.trim(), description.trim());
      setName("");
      setDescription("");
      router.push(`/projects/${project.id}`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Could not create the project");
    } finally {
      setCreating(false);
    }
  }

  async function signOut() {
    await api.logout();
    router.replace("/login");
  }

  if (loading) {
    return <p className="text-sm text-slate-400">Loading your workspace…</p>;
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Projects</h1>
          <p className="mt-1 text-sm text-slate-400">
            Describe an application, review the plan, approve it, then compose and validate it.
          </p>
        </div>
        <div className="flex items-center gap-3 text-sm text-slate-400">
          {user && <span>{user.display_name || user.email}</span>}
          <button className="btn-secondary" onClick={() => void signOut()} type="button">
            Sign out
          </button>
        </div>
      </div>

      {error && (
        <p className="rounded-xl border border-rose-800 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {error}
        </p>
      )}

      <form onSubmit={create} className="card space-y-4">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-400">
          New project
        </h2>
        <div className="grid gap-4 md:grid-cols-[1fr_2fr_auto] md:items-end">
          <div>
            <label className="label" htmlFor="project-name">
              Name
            </label>
            <input
              id="project-name"
              className="input"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Team messenger"
              required
            />
          </div>
          <div>
            <label className="label" htmlFor="project-description">
              Description
            </label>
            <input
              id="project-description"
              className="input"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Optional context for the planner"
            />
          </div>
          <button className="btn-primary" type="submit" disabled={creating || !name.trim()}>
            {creating ? "Creating…" : "Create project"}
          </button>
        </div>
      </form>

      {projects.length === 0 ? (
        <div className="card text-sm text-slate-400">
          No projects yet. Create one to start Planning Mode.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {projects.map((project) => (
            <Link
              key={project.id}
              href={`/projects/${project.id}`}
              className="card transition hover:border-indigo-500/60"
            >
              <div className="flex items-start justify-between gap-3">
                <h2 className="text-lg font-semibold">{project.name}</h2>
                <StatusPill value={project.status} />
              </div>
              <p className="mt-2 line-clamp-2 text-sm text-slate-400">
                {project.description || "No description yet."}
              </p>
              <p className="mt-4 text-[11px] uppercase tracking-wide text-slate-500">
                Updated {new Date(project.updated_at).toLocaleString()}
              </p>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
