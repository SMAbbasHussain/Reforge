"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  api,
  ApiError,
  type Approval,
  type BlueprintVersion,
  type Build,
  type Candidate,
  type Project,
  type User,
} from "@/lib/api";
import type { Blueprint } from "@/lib/generated/blueprint";

type PlanningData = {
  project: Project;
  versions: BlueprintVersion[];
  candidates: Candidate[];
  approvals: Approval[];
  builds: Build[];
  user: User;
};

export function useProjectPlanning(projectId: string) {
  const router = useRouter();
  const [data, setData] = useState<PlanningData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [errorDetails, setErrorDetails] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [idea, setIdea] = useState("");
  const [repoUrls, setRepoUrls] = useState<string[]>([]);
  const [editor, setEditor] = useState("");
  const [comment, setComment] = useState("");
  const [createdBuild, setCreatedBuild] = useState<Build | null>(null);
  const initialized = useRef(false);
  const requests = useRef(0);
  const inFlight = useRef(false);

  const handleError = useCallback(
    (caught: unknown) => {
      if (caught instanceof ApiError && caught.status === 401) {
        router.replace("/login");
        return "Your session expired. Please sign in again.";
      }
      return caught instanceof Error
        ? caught.message
        : "The request failed. Please try again.";
    },
    [router],
  );

  const load = useCallback(async () => {
    const version = ++requests.current;
    const [project, versions, candidates, approvals, builds, user] =
      await Promise.all([
        api.getProject(projectId),
        api.listBlueprints(projectId),
        api.listCandidates(projectId),
        api.listApprovals(projectId),
        api.listBuilds(projectId),
        api.me(),
      ]);
    if (version !== requests.current) return;
    setData({ project, versions, candidates, approvals, builds, user });
    setCreatedBuild(null);
    if (!initialized.current) {
      const savedBlueprint =
        versions.find(
          (row) => row.id === project.current_blueprint_version_id,
        ) ?? [...versions].sort((a, b) => b.version - a.version)[0];
      const savedIdea = savedBlueprint?.document.metadata?.idea;
      setIdea(
        typeof savedIdea === "string"
          ? savedIdea
          : savedBlueprint?.document.project.description ||
              project.description ||
              "",
      );
      const savedRepos = savedBlueprint?.document.metadata?.user_repositories;
      if (Array.isArray(savedRepos)) {
        setRepoUrls(
          savedRepos.filter(
            (item): item is string => typeof item === "string" && !!item.trim(),
          ),
        );
      }
      initialized.current = true;
    }
    setLoadError("");
  }, [projectId]);

  useEffect(() => {
    const activeRequests = requests;
    let active = true;
    void load()
      .catch((caught) => {
        if (active) setLoadError(handleError(caught));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      activeRequests.current++;
    };
  }, [load, handleError]);

  const current = useMemo(
    () =>
      data?.versions.find(
        (row) => row.id === data.project.current_blueprint_version_id,
      ) ??
      [...(data?.versions ?? [])].sort((a, b) => b.version - a.version)[0] ??
      null,
    [data],
  );
  const sourceJson = current ? JSON.stringify(current.document, null, 2) : "";
  const currentId = current?.id;
  useEffect(() => {
    setEditor(sourceJson);
  }, [sourceJson, currentId]);
  const decision =
    data?.approvals.find(
      (row) =>
        row.approval_type === "blueprint" &&
        row.subject_blueprint_version_id === current?.id &&
        ["granted", "rejected"].includes(row.status),
    ) ?? null;
  const approved = decision?.status === "granted";
  const pendingBuild =
    createdBuild ??
    data?.builds.find((row) =>
      ["pending", "running", "paused"].includes(row.status),
    ) ??
    null;
  const latestBuild = pendingBuild ?? data?.builds[0] ?? null;

  async function act(key: string, operation: () => Promise<string | void>) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(key);
    setError("");
    setErrorDetails("");
    setNotice("");
    try {
      const message = await operation();
      if (key === "signout" || key === "build") {
        if (message) setNotice(message);
        return;
      }
      try {
        await load();
        if (message) setNotice(message);
      } catch (caught) {
        setLoadError(
          key === "refresh"
            ? `${handleError(caught)} Could not refresh this view. Please try again.`
            : `${handleError(caught)} The action completed, but this view could not refresh. Refresh before continuing.`,
        );
      }
    } catch (caught) {
      setError(handleError(caught));
      if (caught instanceof ApiError && caught.details)
        setErrorDetails(JSON.stringify(caught.details, null, 2));
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  }

  const generate = () =>
    act("plan", async () => {
      if (idea.trim().length < 3)
        throw new Error(
          "Describe your idea in at least 3 characters before generating a blueprint.",
        );
      const result = await api.startPlanning(projectId, idea.trim(), repoUrls);
      if (!result.blueprint_version_id)
        throw new Error(
          "Planning finished without a blueprint. Your idea is still here; try again.",
        );
      router.replace(`/projects/${projectId}?view=blueprint`, {
        scroll: false,
      });
      return `Blueprint v${result.version} is ready: ${result.requirements} requirements and ${result.modules.length} modules. Review it before approving.`;
    });
  const saveEdits = () =>
    act("save", async () => {
      if (!current) return;
      let parsed: Blueprint;
      try {
        parsed = JSON.parse(editor) as Blueprint;
      } catch {
        throw new Error(
          "This blueprint contains invalid JSON. Check its syntax and save again; your edits are still here.",
        );
      }
      const version = await api.editBlueprint(current.id, parsed);
      return `Saved blueprint v${version.version}. Review and approve this version before starting a build.`;
    });
  const decide = (value: "granted" | "rejected") =>
    act(value === "granted" ? "approve" : "reject", async () => {
      if (!current) return;
      await api.approveBlueprint(
        current.id,
        value,
        comment.trim() || undefined,
      );
      setComment("");
      return value === "granted"
        ? `Blueprint v${current.version} approved. You can now start a build.`
        : `Blueprint v${current.version} rejected. Edit the plan or generate a new version to continue.`;
    });
  const discover = () =>
    act("discovery", async () => {
      if (!current) return;
      const result = await api.discover(current.id);
      return `Discovery complete for ${Object.keys(result.modules).length} modules. Review the candidate evidence below.`;
    });
  const startBuild = () =>
    act("build", async () => {
      const build = await api.createBuild(projectId, true);
      setCreatedBuild(build);
      router.push(`/projects/${projectId}/build?build=${build.id}`);
      return "Build created. Opening the build timeline…";
    });
  const decideApproval = (id: string, value: "granted" | "rejected") =>
    act(`approval-${id}`, async () => {
      await api.decideApproval(id, value, comment.trim() || undefined);
      setComment("");
      return `Approval ${value}.`;
    });
  const refresh = () => act("refresh", async () => "Project updated.");
  const signOut = () =>
    act("signout", async () => {
      await api.logout();
      router.replace("/login");
    });

  return {
    data,
    loading,
    loadError,
    error,
    errorDetails,
    notice,
    busy,
    idea,
    setIdea,
    repoUrls,
    setRepoUrls,
    editor,
    setEditor,
    comment,
    setComment,
    current,
    decision,
    approved,
    pendingBuild,
    latestBuild,
    generate,
    saveEdits,
    decide,
    discover,
    startBuild,
    decideApproval,
    refresh,
    signOut,
  };
}

export type ProjectPlanning = ReturnType<typeof useProjectPlanning>;
