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
  type StageDetail,
  type User,
} from "@/lib/api";
import { clearUserDrafts } from "@/lib/draft-storage";
import { triggerHaptic } from "@/lib/haptics";
import {
  deriveServerPendingIntent,
  evaluateControlIntent,
  type ControlAction,
  type ControlIntent,
} from "./build-control-state";

const EVENT_TYPES = [
  "build.started",
  "build.stage_started",
  "build.stage_completed",
  "build.paused",
  "build.resumed",
  "build.cancelled",
  "build.completed",
  "build.failed",
  "extraction.planned",
  "source.extracted",
  "module.integrated",
  "test.started",
  "test.passed",
  "test.failed",
  "approval.requested",
  "approval.granted",
  "approval.rejected",
  "artifact.created",
];

/** Live per-stage detail, keyed by build id then stage key. */
export type StageDetailMap = Record<string, Record<string, StageDetail>>;

type Snapshot = {
  selection: string | null;
  builds: Build[];
  build: Build | null;
  artifacts: Artifact[];
  approvals: Approval[];
};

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
  const [intent, setIntent] = useState<ControlIntent | null>(null);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [eventsError, setEventsError] = useState("");
  const [stageDetails, setStageDetails] = useState<StageDetailMap>({});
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
  const lastAnnouncement = useRef("");

  const announceNotice = useCallback((text: string) => {
    if (!text) return;
    if (lastAnnouncement.current === text) return;
    lastAnnouncement.current = text;
    setNotice(text);
  }, []);

  // Fold stage lifecycle and per-check test events into live detail keyed by
  // build id + stage, so expanded stage tiles show what is happening right now
  // instead of only the final persisted outcome.
  const applyStageEvent = useCallback((row: EventRow) => {
    const buildId = typeof row.build_id === "string" ? row.build_id : "";
    if (!buildId) return;
    const payload = (row.payload ?? {}) as Record<string, unknown>;
    const stage = typeof payload.stage === "string" ? payload.stage : "";
    if (!stage) return;

    if (row.type === "build.stage_started") {
      const detail =
        payload.detail && typeof payload.detail === "object"
          ? (payload.detail as StageDetail)
          : {};
      setStageDetails((old) => ({
        ...old,
        [buildId]: { ...(old[buildId] ?? {}), [stage]: detail },
      }));
      return;
    }
    if (row.type === "build.stage_completed") {
      const detail =
        payload.detail && typeof payload.detail === "object"
          ? (payload.detail as StageDetail)
          : undefined;
      setStageDetails((old) => {
        const forBuild = old[buildId] ?? {};
        return {
          ...old,
          [buildId]: {
            ...forBuild,
            [stage]: detail ?? forBuild[stage] ?? {},
          },
        };
      });
      return;
    }
    if (
      row.type === "test.started" ||
      row.type === "test.passed" ||
      row.type === "test.failed"
    ) {
      const checkName = typeof payload.check === "string" ? payload.check : "";
      if (!checkName) return;
      const entry = {
        check: checkName,
        category:
          typeof payload.category === "string" ? payload.category : "check",
        status:
          row.type === "test.started"
            ? "started"
            : row.type === "test.passed"
              ? "passed"
              : "failed",
        exit_code:
          typeof payload.exit_code === "number" ? payload.exit_code : undefined,
        output: typeof payload.output === "string" ? payload.output : undefined,
      };
      setStageDetails((old) => {
        const forBuild = old[buildId] ?? {};
        const detail = forBuild[stage] ?? {};
        const checks = (detail.checks ?? []).filter(
          (item) => item.check !== checkName,
        );
        checks.push(entry);
        const next: StageDetail = {
          ...detail,
          checks,
          current_check:
            row.type === "test.started"
              ? checkName
              : detail.current_check === checkName
                ? null
                : (detail.current_check ?? null),
          checks_passed: checks.filter((item) => item.status === "passed")
            .length,
          checks_failed: checks.filter((item) => item.status === "failed")
            .length,
        };
        return { ...old, [buildId]: { ...forBuild, [stage]: next } };
      });
    }
  }, []);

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
    lastAnnouncement.current = "";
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
      previousState.current.status !== build.status &&
      !intent
    ) {
      if (build.status === "completed")
        announceNotice("Build complete. The preview and downloads are ready.");
      else if (build.status === "paused")
        announceNotice(
          "Build paused. Review any pending approvals before resuming.",
        );
      else if (build.status === "cancelled")
        announceNotice(
          "Build cancelled. Recorded stages and artifacts remain available.",
        );
      else if (build.status === "failed") {
        lastAnnouncement.current = "";
        setNotice("");
      }
    }
    previousState.current = build
      ? { id: build.id, status: build.status }
      : null;
  }, [build, intent, announceNotice]);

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
      let row: EventRow;
      try {
        row = JSON.parse(
          (event as MessageEvent<string>).data,
        ) as EventRow;
        if (typeof row.id !== "number" || typeof row.type !== "string") return;
        setEvents((old) => mergeEvents(old, [row]));
      } catch {
        return;
      }
      applyStageEvent(row);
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
          rows.forEach(applyStageEvent);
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
  }, [projectId, refresh, applyStageEvent]);

  // Evaluate pending control intents strictly against observed target state,
  // and hydrate server-side pause_requested/cancel_requested flags on reload.
  useEffect(() => {
    if (!intent) {
      const serverIntent = deriveServerPendingIntent(build);
      if (serverIntent) {
        setIntent(serverIntent);
      }
      return;
    }

    const evaluation = evaluateControlIntent(intent, build);
    if (evaluation.outcome === "confirmed") {
      setIntent(null);
      announceNotice(evaluation.notice);
      if (evaluation.shouldHaptic) {
        triggerHaptic("confirm");
      }
      return;
    }
    if (evaluation.outcome === "superseded") {
      setIntent(null);
      if (evaluation.notice) announceNotice(evaluation.notice);
      return;
    }

    if (intent.source === "server" && !deriveServerPendingIntent(build)) {
      setIntent(null);
    }
  }, [intent, build, announceNotice]);

  // Transition accepted_waiting -> delayed after 12s without dropping the pending state.
  useEffect(() => {
    if (!intent || intent.phase !== "accepted_waiting") return;
    const remainingMs = Math.max(0, 12000 - (Date.now() - intent.startedAt));
    const timer = setTimeout(() => {
      setIntent((current) =>
        current &&
        current.buildId === intent.buildId &&
        current.action === intent.action &&
        current.phase === "accepted_waiting"
          ? { ...current, phase: "delayed" }
          : current,
      );
    }, remainingMs);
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
    intentDraft?: Omit<ControlIntent, "phase" | "startedAt">,
  ) {
    if (inFlight.current || (intent && key !== "refresh" && key !== "signout"))
      return;
    inFlight.current = true;
    setBusy(key);
    setError("");
    lastAnnouncement.current = "";
    setNotice("");
    let keepLocked = false;
    try {
      const result = await operation();
      if (key === "signout") {
        keepLocked = true;
        return;
      }

      if (intentDraft) {
        const candidateIntent: ControlIntent = {
          ...intentDraft,
          phase: "accepted_waiting",
          startedAt: Date.now(),
        };
        const returnedBuild =
          result && typeof result === "object" && "status" in result
            ? (result as Build)
            : null;
        const immediate = returnedBuild
          ? evaluateControlIntent(candidateIntent, returnedBuild)
          : { outcome: "pending" as const };

        if (immediate.outcome === "confirmed") {
          setIntent(null);
          announceNotice(immediate.notice);
          if (immediate.shouldHaptic) triggerHaptic("confirm");
        } else if (immediate.outcome === "superseded") {
          setIntent(null);
          if (immediate.notice) announceNotice(immediate.notice);
        } else {
          setIntent(candidateIntent);
          announceNotice(success);
        }
        await refresh();
        return;
      }

      const refreshed = await refresh();
      if (key !== "refresh" || refreshed) {
        announceNotice(success);
        if (key.startsWith("approval-")) {
          triggerHaptic("confirm");
        }
      }
    } catch (caught) {
      setError(message(caught));
      if (
        key !== "refresh" &&
        !(caught instanceof ApiError && caught.status === 401)
      ) {
        triggerHaptic("error");
      }
    } finally {
      if (!keepLocked) {
        inFlight.current = false;
        setBusy(null);
      }
    }
  }

  const control = (key: ControlAction, stage?: string) => {
    if (!build) return;
    const targetStage =
      key === "retry" ? (stage ?? build.current_stage ?? undefined) : undefined;
    const baselineStageInfo = targetStage
      ? build.stages?.[targetStage]
      : undefined;

    const operations: Record<
      ControlAction,
      { run: () => Promise<Build>; notice: string }
    > = {
      pause: {
        run: () => api.pauseBuild(build.id),
        notice:
          "Pause request accepted. Waiting for the current stage boundary.",
      },
      cancel: {
        run: () => api.cancelBuild(build.id),
        notice:
          "Cancellation request accepted. Waiting for the build to confirm its state.",
      },
      resume: {
        run: () => api.resumeBuild(build.id),
        notice: "Resume request accepted. Waiting for the next stage to begin.",
      },
      run: {
        run: () => api.resumeBuild(build.id),
        notice: "Build start requested. Progress will appear below.",
      },
      retry: {
        run: () => api.retryBuild(build.id, targetStage),
        notice:
          "Retry request accepted. The selected stage and later stages will rerun.",
      },
    };

    const operation = operations[key];
    void act(key, operation.run, operation.notice, {
      buildId: build.id,
      action: key,
      targetStage: targetStage ?? null,
      baselineStatus: build.status,
      baselineStageAttempts: baselineStageInfo?.attempts ?? 0,
      baselineStageStatus: baselineStageInfo?.status,
      source: "user",
    });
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
        clearUserDrafts(user?.id);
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
    stageDetails,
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
