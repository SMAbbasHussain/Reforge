"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  api,
  ApiError,
  type Approval,
  type Artifact,
  type BlueprintVersion,
  type Build,
  type BuildManifest,
  type EventRow,
  type Project,
  type User,
} from "@/lib/api";

const EVENT_TYPES = [
  "build.started",
  "build.stage_started",
  "build.stage_completed",
  "build.paused",
  "build.resumed",
  "build.cancelled",
  "build.completed",
  "build.failed",
  "test.started",
  "test.passed",
  "test.failed",
  "approval.requested",
  "approval.granted",
  "approval.rejected",
  "artifact.created",
];
type Snapshot = {
  selection: string | null;
  builds: Build[];
  build: Build | null;
  artifacts: Artifact[];
  approvals: Approval[];
};
type Intent = { buildId: string; signature: string; label: string };
function mergeEvents(old: EventRow[], added: EventRow[]) {
  return [...new Map([...old, ...added].map((row) => [row.id, row])).values()]
    .sort((a, b) => a.id - b.id)
    .slice(-100);
}

export function useBuildTimeline(
  projectId: string,
  requestedId: string | null,
) {
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [versions, setVersions] = useState<BlueprintVersion[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [metaError, setMetaError] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [intent, setIntent] = useState<Intent | null>(null);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [eventsError, setEventsError] = useState("");
  const [connection, setConnection] = useState<
    "connecting" | "live" | "reconnecting"
  >("connecting");
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [manifest, setManifest] = useState<BuildManifest | null>(null);
  const [manifestError, setManifestError] = useState("");
  const [manifestLoading, setManifestLoading] = useState(false);
  const [manifestBuildId, setManifestBuildId] = useState<string | null>(null);
  const [manifestAttempt, setManifestAttempt] = useState(0);
  const requests = useRef(0);
  const preferredId = useRef<string | null>(null);
  const previousState = useRef<{ id: string; status: string } | null>(null);
  const inFlight = useRef(false);

  const message = useCallback(
    (caught: unknown) => {
      if (caught instanceof ApiError && caught.status === 401)
        router.replace("/login");
      return caught instanceof Error
        ? caught.message
        : "Could not complete the request. Please try again.";
    },
    [router],
  );

  const loadMeta = useCallback(async () => {
    const [item, me, plans] = await Promise.all([
      api.getProject(projectId),
      api.me(),
      api.listBlueprints(projectId),
    ]);
    setProject(item);
    setUser(me);
    setVersions(plans);
    setMetaError("");
  }, [projectId]);
  useEffect(() => {
    let active = true;
    void loadMeta().catch((caught) => {
      if (active) setMetaError(message(caught));
    });
    return () => {
      active = false;
    };
  }, [loadMeta, message]);

  const refresh = useCallback(async () => {
    const version = ++requests.current;
    try {
      const [builds, approvals] = await Promise.all([
        api.listBuilds(projectId),
        api.listApprovals(projectId),
      ]);
      const id = requestedId ?? preferredId.current;
      const build = id
        ? (builds.find((row) => row.id === id) ?? null)
        : (builds.find((row) =>
            ["pending", "running", "paused"].includes(row.status),
          ) ??
          builds[0] ??
          null);
      const artifacts = build ? await api.listBuildArtifacts(build.id) : [];
      if (version !== requests.current) return false;
      if (build) preferredId.current = build.id;
      setSnapshot({
        selection: requestedId,
        builds,
        build,
        artifacts,
        approvals,
      });
      setLoadError("");
      setLastUpdated(new Date().toISOString());
      return true;
    } catch (caught) {
      if (version === requests.current) setLoadError(message(caught));
      return false;
    } finally {
      if (version === requests.current) setLoading(false);
    }
  }, [projectId, requestedId, message]);

  useEffect(() => {
    const activeRequests = requests;
    setLoading(true);
    setIntent(null);
    setError("");
    setNotice("");
    void refresh();
    return () => {
      activeRequests.current++;
    };
  }, [refresh]);
  const selectedSnapshot =
    snapshot?.selection === requestedId ? snapshot : null;
  const build = selectedSnapshot?.build ?? null;
  const status = build?.status;
  useEffect(() => {
    if (
      build &&
      previousState.current?.id === build.id &&
      previousState.current.status !== build.status
    ) {
      if (build.status === "completed")
        setNotice("Build complete. The preview and downloads are ready.");
      else if (build.status === "paused")
        setNotice(
          "Build paused. Review any pending approvals before resuming.",
        );
      else if (build.status === "cancelled")
        setNotice(
          "Build cancelled. Recorded stages and artifacts remain available.",
        );
      else if (build.status === "failed") setNotice("");
    }
    previousState.current = build
      ? { id: build.id, status: build.status }
      : null;
  }, [build]);
  useEffect(() => {
    const timer = setInterval(
      () => void refresh(),
      ["pending", "running", "paused"].includes(status ?? "") ? 2500 : 10000,
    );
    return () => clearInterval(timer);
  }, [refresh, status]);

  useEffect(() => {
    let active = true;
    let debounce: ReturnType<typeof setTimeout> | undefined;
    const source = new EventSource(`/api/projects/${projectId}/events`);
    source.onopen = () => setConnection("live");
    source.onerror = () => setConnection("reconnecting");
    const onEvent = (event: Event) => {
      try {
        const row = JSON.parse(
          (event as MessageEvent<string>).data,
        ) as EventRow;
        if (typeof row.id !== "number" || typeof row.type !== "string") return;
        setEvents((old) => mergeEvents(old, [row]));
      } catch {
        return;
      }
      if (debounce === undefined)
        debounce = setTimeout(() => {
          debounce = undefined;
          void refresh();
        }, 400);
    };
    EVENT_TYPES.forEach((type) => source.addEventListener(type, onEvent));
    void api
      .replayEvents(projectId)
      .then((rows) => {
        if (active) {
          setEvents((old) => mergeEvents(old, rows));
          setEventsError("");
        }
      })
      .catch((caught) => {
        if (active && !(caught instanceof ApiError && caught.status === 404))
          setEventsError(
            "Could not load earlier project events. Live updates and polling are still active.",
          );
      });
    return () => {
      active = false;
      source.close();
      if (debounce !== undefined) clearTimeout(debounce);
    };
  }, [projectId, refresh]);

  const signature = JSON.stringify(build);
  useEffect(() => {
    if (
      intent &&
      (build?.id !== intent.buildId || signature !== intent.signature)
    ) {
      setIntent(null);
      if (build?.id === intent.buildId) {
        if (build.status === "cancelled")
          setNotice(
            "Build cancelled. Recorded stages and artifacts remain available.",
          );
        else if (build.status === "paused")
          setNotice(
            "Build paused. Review any pending approvals before resuming.",
          );
        else if (build.status === "completed")
          setNotice("Build complete. The preview and downloads are ready.");
        else if (build.status === "running")
          setNotice("Build running. Live progress will continue below.");
      }
    }
  }, [intent, signature, build?.id, build?.status]);
  useEffect(() => {
    if (!intent) return;
    const timer = setTimeout(() => {
      setIntent(null);
      setNotice(
        "The control request was accepted. Its final state has not been confirmed yet; refresh to check before trying again.",
      );
    }, 12000);
    return () => clearTimeout(timer);
  }, [intent]);

  const manifestArtifact = selectedSnapshot?.artifacts.find(
    (row) => row.kind === "build-manifest",
  );
  const manifestId = manifestArtifact?.id;
  const manifestDigest = manifestArtifact?.content_digest;
  useEffect(() => {
    let active = true;
    setManifestBuildId(build?.id ?? null);
    setManifest(null);
    setManifestError("");
    if (!manifestId) {
      setManifestLoading(false);
      return;
    }
    setManifestLoading(true);
    void api
      .artifactJson<BuildManifest>(manifestId)
      .then((item) => {
        if (active) setManifest(item);
      })
      .catch((caught) => {
        if (active) setManifestError(message(caught));
      })
      .finally(() => {
        if (active) setManifestLoading(false);
      });
    return () => {
      active = false;
    };
  }, [build?.id, manifestId, manifestDigest, manifestAttempt, message]);

  async function act(
    key: string,
    operation: () => Promise<unknown>,
    success: string,
    trackIntent = false,
  ) {
    if (inFlight.current || (intent && key !== "refresh" && key !== "signout"))
      return;
    inFlight.current = true;
    setBusy(key);
    setError("");
    setNotice("");
    try {
      await operation();
      if (trackIntent && build)
        setIntent({
          buildId: build.id,
          signature: JSON.stringify(build),
          label: key,
        });
      const refreshed = key === "signout" ? true : await refresh();
      if (key !== "refresh" || refreshed) setNotice(success);
    } catch (caught) {
      setError(message(caught));
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  }
  const control = (key: string, stage?: string) => {
    if (!build) return;
    const operations: Record<
      string,
      { run: () => Promise<Build>; notice: string }
    > = {
      pause: {
        run: () => api.pauseBuild(build.id),
        notice:
          "Pause requested. The current stage can finish before the build pauses.",
      },
      cancel: {
        run: () => api.cancelBuild(build.id),
        notice:
          "Cancellation requested. Waiting for the build to confirm its state.",
      },
      resume: {
        run: () => api.resumeBuild(build.id),
        notice: "Resume requested. Waiting for the next stage to begin.",
      },
      run: {
        run: () => api.resumeBuild(build.id),
        notice: "Build start requested. Progress will appear below.",
      },
      retry: {
        run: () =>
          api.retryBuild(build.id, stage ?? build.current_stage ?? undefined),
        notice:
          "Retry requested. The selected stage and later stages will be rerun.",
      },
    };
    const operation = operations[key];
    if (operation) void act(key, operation.run, operation.notice, true);
  };
  const decideApproval = (
    id: string,
    decision: "granted" | "rejected",
    comment: string,
  ) =>
    act(
      `approval-${id}`,
      () => api.decideApproval(id, decision, comment.trim() || undefined),
      `Approval ${decision}. Review the build state before resuming.`,
    );
  const manualRefresh = () =>
    act("refresh", loadMeta, "Build state refreshed.");
  const signOut = () =>
    act(
      "signout",
      async () => {
        await api.logout();
        router.replace("/login");
      },
      "",
    );
  const selectBuild = (id: string) => {
    router.replace(
      `/projects/${projectId}/build?build=${encodeURIComponent(id)}`,
      { scroll: false },
    );
  };
  const invalidSelection =
    !loading && !!requestedId && !!snapshot && !snapshot.build;
  return {
    project,
    user,
    versions,
    builds: snapshot?.builds ?? [],
    build,
    artifacts: selectedSnapshot?.artifacts ?? [],
    approvals: snapshot?.approvals ?? [],
    loading:
      loading || (snapshot !== null && snapshot.selection !== requestedId),
    loadError: loadError || metaError,
    error,
    notice,
    busy,
    intent,
    events,
    eventsError,
    connection,
    lastUpdated,
    manifest: manifestBuildId === build?.id ? manifest : null,
    manifestError: manifestBuildId === build?.id ? manifestError : "",
    manifestLoading:
      manifestLoading || (!!manifestId && manifestBuildId !== build?.id),
    invalidSelection,
    control,
    decideApproval,
    manualRefresh,
    signOut,
    selectBuild,
    retryManifest: () => setManifestAttempt((value) => value + 1),
  };
}
export type BuildTimelineState = ReturnType<typeof useBuildTimeline>;
