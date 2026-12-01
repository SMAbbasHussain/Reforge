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
import {
  clearDraft,
  clearUserDrafts,
  readDraft,
  writeDraft,
  type BlueprintJsonDraft,
  type IdeaDraft,
} from "@/lib/draft-storage";
import { triggerHaptic } from "@/lib/haptics";
import { useOperationStatus } from "@/lib/use-operation-status";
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
  const [ideaDraftRestored, setIdeaDraftRestored] = useState(false);
  const [editorDraftRestored, setEditorDraftRestored] = useState(false);
  const [discardedIdeaUndo, setDiscardedIdeaUndo] = useState<{
    idea: string;
    repoUrls: string[];
  } | null>(null);
  const [discardedEditorUndo, setDiscardedEditorUndo] = useState<string | null>(
    null,
  );
  const initialized = useRef(false);
  const requests = useRef(0);
  const inFlight = useRef(false);
  const activeAbort = useRef<AbortController | null>(null);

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

  const current = useMemo(
    () =>
      data?.versions.find(
        (row) => row.id === data.project.current_blueprint_version_id,
      ) ??
      [...(data?.versions ?? [])].sort((a, b) => b.version - a.version)[0] ??
      null,
    [data],
  );

  const savedIdea = useMemo(() => {
    if (!data) return "";
    const rawIdea = current?.document.metadata?.idea;
    return typeof rawIdea === "string"
      ? rawIdea
      : current?.document.project.description || data.project.description || "";
  }, [data, current]);

  const savedRepoUrls = useMemo(() => {
    const rawRepos = current?.document.metadata?.user_repositories;
    return Array.isArray(rawRepos)
      ? rawRepos.filter(
          (item): item is string => typeof item === "string" && !!item.trim(),
        )
      : [];
  }, [current]);

  const sourceJson = current ? JSON.stringify(current.document, null, 2) : "";
  const currentId = current?.id;
  const userId = data?.user.id;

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
      const baselineIdea =
        typeof savedBlueprint?.document.metadata?.idea === "string"
          ? savedBlueprint.document.metadata.idea
          : savedBlueprint?.document.project.description ||
            project.description ||
            "";
      const rawRepos = savedBlueprint?.document.metadata?.user_repositories;
      const baselineRepos = Array.isArray(rawRepos)
        ? rawRepos.filter(
            (item): item is string => typeof item === "string" && !!item.trim(),
          )
        : [];

      const draft = readDraft<IdeaDraft>(user.id, projectId, "idea");
      if (
        draft &&
        typeof draft.idea === "string" &&
        Array.isArray(draft.repoUrls) &&
        (draft.idea !== baselineIdea ||
          JSON.stringify(draft.repoUrls) !== JSON.stringify(baselineRepos))
      ) {
        setIdea(draft.idea);
        setRepoUrls(
          draft.repoUrls.filter(
            (item): item is string => typeof item === "string" && !!item.trim(),
          ),
        );
        setIdeaDraftRestored(true);
      } else {
        setIdea(baselineIdea);
        setRepoUrls(baselineRepos);
        setIdeaDraftRestored(false);
        clearDraft(user.id, projectId, "idea");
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
      activeAbort.current?.abort();
    };
  }, [load, handleError]);

  useEffect(() => {
    if (!currentId || !sourceJson) {
      setEditor(sourceJson);
      setEditorDraftRestored(false);
      return;
    }
    const draft = readDraft<BlueprintJsonDraft>(
      userId,
      projectId,
      `blueprint-json:${currentId}`,
    );
    if (
      draft &&
      typeof draft.editor === "string" &&
      draft.editor !== sourceJson
    ) {
      setEditor(draft.editor);
      setEditorDraftRestored(true);
    } else {
      setEditor(sourceJson);
      setEditorDraftRestored(false);
    }
  }, [sourceJson, currentId, userId, projectId]);

  const ideaDirty =
    !!data &&
    initialized.current &&
    (idea !== savedIdea ||
      JSON.stringify(repoUrls) !== JSON.stringify(savedRepoUrls));
  const editorDirty = !!current && editor !== sourceJson;
  const hasUnsavedChanges = ideaDirty || editorDirty;

  useEffect(() => {
    if (!userId || !initialized.current) return;
    if (ideaDirty) {
      writeDraft<IdeaDraft>(userId, projectId, "idea", {
        idea,
        repoUrls,
        updatedAt: new Date().toISOString(),
      });
    } else {
      clearDraft(userId, projectId, "idea");
    }
  }, [userId, projectId, idea, repoUrls, ideaDirty]);

  useEffect(() => {
    if (!userId || !currentId || !initialized.current) return;
    const key = `blueprint-json:${currentId}`;
    if (editorDirty) {
      writeDraft<BlueprintJsonDraft>(userId, projectId, key, {
        editor,
        updatedAt: new Date().toISOString(),
      });
    } else {
      clearDraft(userId, projectId, key);
    }
  }, [userId, projectId, currentId, editor, editorDirty]);

  useEffect(() => {
    if (!hasUnsavedChanges) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [hasUnsavedChanges]);

  const planningStatus = useOperationStatus({
    active: busy === "plan",
    projectId,
    mode: "planning",
    initialPhase: "Preparing planning request…",
  });

  const discoveryStatus = useOperationStatus({
    active: busy === "discovery",
    projectId,
    mode: "discovery",
    initialPhase: "Starting repository discovery…",
  });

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

  function stopWaiting() {
    activeAbort.current?.abort();
  }

  function discardIdeaDraft() {
    setDiscardedIdeaUndo({ idea, repoUrls });
    setIdea(savedIdea);
    setRepoUrls(savedRepoUrls);
    setIdeaDraftRestored(false);
    clearDraft(userId, projectId, "idea");
  }

  function undoDiscardIdeaDraft() {
    if (!discardedIdeaUndo) return;
    setIdea(discardedIdeaUndo.idea);
    setRepoUrls(discardedIdeaUndo.repoUrls);
    setDiscardedIdeaUndo(null);
  }

  function discardEditorDraft() {
    setDiscardedEditorUndo(editor);
    setEditor(sourceJson);
    setEditorDraftRestored(false);
    if (currentId) clearDraft(userId, projectId, `blueprint-json:${currentId}`);
  }

  function undoDiscardEditorDraft() {
    if (discardedEditorUndo === null) return;
    setEditor(discardedEditorUndo);
    setDiscardedEditorUndo(null);
  }

  function discardAllDrafts() {
    setIdea(savedIdea);
    setRepoUrls(savedRepoUrls);
    setEditor(sourceJson);
    setIdeaDraftRestored(false);
    setEditorDraftRestored(false);
    setDiscardedIdeaUndo(null);
    setDiscardedEditorUndo(null);
    clearDraft(userId, projectId, "idea");
    if (currentId) clearDraft(userId, projectId, `blueprint-json:${currentId}`);
  }

  async function act(key: string, operation: () => Promise<string | void>) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(key);
    setError("");
    setErrorDetails("");
    setNotice("");
    let keepLocked = false;
    try {
      const message = await operation();
      if (key === "signout" || key === "build") {
        keepLocked = true;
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
      if (caught instanceof ApiError && caught.code === "request_aborted") {
        setNotice(
          "Stopped waiting in your browser. Your work is still here, and the server may still finish in the background — refresh to check before trying again.",
        );
        return;
      }
      setError(handleError(caught));
      if (caught instanceof ApiError && caught.details)
        setErrorDetails(JSON.stringify(caught.details, null, 2));
      if (
        key !== "refresh" &&
        !(caught instanceof ApiError && caught.status === 401)
      ) {
        triggerHaptic("error");
      }
    } finally {
      activeAbort.current = null;
      if (!keepLocked) {
        inFlight.current = false;
        setBusy(null);
      }
    }
  }

  const generate = () =>
    act("plan", async () => {
      const trimmedIdea = idea.trim();
      if (trimmedIdea.length < 3)
        throw new Error(
          "Describe your idea in at least 3 characters before generating a blueprint.",
        );
      const controller = new AbortController();
      activeAbort.current = controller;
      const result = await api.startPlanning(
        projectId,
        trimmedIdea,
        repoUrls,
        { signal: controller.signal },
      );
      if (!result.blueprint_version_id)
        throw new Error(
          "Planning finished without a blueprint. Your idea is still here; try again.",
        );
      setIdea(trimmedIdea);
      setIdeaDraftRestored(false);
      setDiscardedIdeaUndo(null);
      clearDraft(userId, projectId, "idea");
      triggerHaptic("confirm");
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
      clearDraft(userId, projectId, `blueprint-json:${current.id}`);
      setEditorDraftRestored(false);
      setDiscardedEditorUndo(null);
      triggerHaptic("confirm");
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
      triggerHaptic("confirm");
      return value === "granted"
        ? `Blueprint v${current.version} approved. You can now start a build.`
        : `Blueprint v${current.version} rejected. Edit the plan or generate a new version to continue.`;
    });

  const discover = () =>
    act("discovery", async () => {
      if (!current) return;
      const controller = new AbortController();
      activeAbort.current = controller;
      const result = await api.discover(current.id, undefined, {
        signal: controller.signal,
      });
      triggerHaptic("confirm");
      const changed = result.reuse_changes?.length ?? 0;
      const upgrade = result.requires_approval
        ? ` Reuse planning produced version ${result.blueprint_version ?? ""}, which must be approved before building.`
        : "";
      return `Discovery complete for ${Object.keys(result.modules).length} modules.${changed ? ` ${changed} module${changed === 1 ? "" : "s"} moved to a reuse-first integration contract.` : ""}${upgrade}`;
    });

  const startBuild = () =>
    act("build", async () => {
      const build = await api.createBuild(projectId, true);
      setCreatedBuild(build);
      triggerHaptic("confirm");
      router.push(`/projects/${projectId}/build?build=${build.id}`);
      return "Build created. Opening the build timeline…";
    });

  const decideApproval = (id: string, value: "granted" | "rejected") =>
    act(`approval-${id}`, async () => {
      await api.decideApproval(id, value, comment.trim() || undefined);
      setComment("");
      triggerHaptic("confirm");
      return `Approval ${value}.`;
    });

  const refresh = () => act("refresh", async () => "Project updated.");
  const signOut = () =>
    act("signout", async () => {
      clearUserDrafts(userId);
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
    sourceJson,
    savedIdea,
    savedRepoUrls,
    ideaDirty,
    editorDirty,
    hasUnsavedChanges,
    ideaDraftRestored,
    editorDraftRestored,
    discardedIdeaUndo,
    discardedEditorUndo,
    discardIdeaDraft,
    undoDiscardIdeaDraft,
    discardEditorDraft,
    undoDiscardEditorDraft,
    discardAllDrafts,
    planningStatus,
    discoveryStatus,
    stopWaiting,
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
