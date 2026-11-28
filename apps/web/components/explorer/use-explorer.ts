"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  api,
  ApiError,
  type Artifact,
  type Build,
  type BuildManifest,
  type CleanupReport,
  type ProductVerificationReport,
  type Project,
  type ReviewReport,
  type User,
} from "@/lib/api";
import { clearUserDrafts } from "@/lib/draft-storage";

type ExportData = {
  project: Project;
  user: User;
  build: Build | null;
  latestBuild: Build | null;
  artifacts: Artifact[];
  files: Record<string, string>;
  manifest: BuildManifest | null;
  review: ReviewReport | null;
  productVerification: ProductVerificationReport | null;
  cleanupReport: CleanupReport | null;
  issues: string[];
};

export function useExplorer(projectId: string) {
  const router = useRouter();
  const [data, setData] = useState<ExportData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [signingOut, setSigningOut] = useState(false);
  const [notice, setNotice] = useState("");
  const sequence = useRef(0);
  const message = useCallback(
    (caught: unknown) => {
      if (caught instanceof ApiError && caught.status === 401)
        router.replace("/login");
      return caught instanceof Error
        ? caught.message
        : "Could not load this workspace. Please try again.";
    },
    [router],
  );
  const load = useCallback(async () => {
    const requestId = ++sequence.current;
    setRefreshing(true);
    setError("");
    try {
      const [project, user, builds] = await Promise.all([
        api.getProject(projectId),
        api.me(),
        api.listBuilds(projectId),
      ]);
      const build = builds.find((row) => row.status === "completed") ?? null;
      const artifacts = build ? await api.listBuildArtifacts(build.id) : [];
      const issues: string[] = [];
      async function read<T>(kind: string, label: string): Promise<T | null> {
        const artifact = artifacts.find((row) => row.kind === kind);
        if (!artifact) return null;
        try {
          return await api.artifactJson<T>(artifact.id);
        } catch (caught) {
          if (caught instanceof ApiError && caught.status === 401) throw caught;
          issues.push(`${label} could not be loaded. Refresh to try again.`);
          return null;
        }
      }
      const [manifest, review, productVerification, cleanupReport, listing] =
        await Promise.all([
          read<BuildManifest>("build-manifest", "The build manifest"),
          read<ReviewReport>("review-report", "The review report"),
          read<ProductVerificationReport>(
            "product-verification",
            "The requirements verification report",
          ),
          read<CleanupReport>("codebase-cleanup", "The cleanup report"),
          read<{ files: Record<string, string> }>(
            "source-listing",
            "The source listing",
          ),
        ]);
      if (requestId !== sequence.current) return false;
      const files = Object.fromEntries(
        Object.entries(listing?.files ?? {}).filter(
          ([, value]) => typeof value === "string",
        ),
      );
      setData({
        project,
        user,
        build,
        latestBuild: builds[0] ?? null,
        artifacts,
        files,
        manifest,
        review,
        productVerification,
        cleanupReport,
        issues,
      });
      return true;
    } catch (caught) {
      if (requestId === sequence.current) setError(message(caught));
      return false;
    } finally {
      if (requestId === sequence.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [projectId, message]);
  useEffect(() => {
    const requests = sequence;
    void load();
    return () => {
      requests.current++;
    };
  }, [load]);
  async function refresh() {
    setNotice("");
    if (await load())
      setNotice(
        "Workspace refreshed. Source and reports show the recorded build artifacts.",
      );
  }
  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    setError("");
    try {
      clearUserDrafts(data?.user.id);
      await api.logout();
      router.replace("/login");
    } catch (caught) {
      setError(message(caught));
      setSigningOut(false);
    }
  }
  return {
    data,
    loading,
    refreshing,
    error,
    notice,
    setNotice,
    refresh,
    signOut,
    signingOut,
  };
}
