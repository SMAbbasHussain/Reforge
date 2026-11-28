import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";
import type { Build } from "../../apps/web/lib/api.ts";
import {
  clearDraft,
  clearUserDrafts,
  readDraft,
  writeDraft,
  type IdeaDraft,
} from "../../apps/web/lib/draft-storage.ts";
import {
  getHapticsEnabled,
  setHapticsEnabled,
  triggerHaptic,
} from "../../apps/web/lib/haptics.ts";
import {
  parseRepoInputBatch,
  validateAndNormalizeRepo,
} from "../../apps/web/lib/repo-validation.ts";
import {
  BUILD_STAGES,
  completedStages,
  resolveBuildStagePlan,
} from "../../apps/web/components/build/build-presentation.ts";
import {
  controlPendingText,
  deriveServerPendingIntent,
  evaluateControlIntent,
  type ControlIntent,
} from "../../apps/web/components/build/build-control-state.ts";
import {
  buildFileTree,
  flattenVisibleTree,
  resolveTreeKeyAction,
} from "../../apps/web/components/explorer/file-tree-nav.ts";

function makeBuild(overrides: Partial<Build> = {}): Build {
  return {
    id: "bld_test_1",
    project_id: "prj_test_1",
    blueprint_version_id: "bpv_1",
    status: "running",
    current_stage: "source_extraction",
    stages: {},
    metrics: {},
    started_at: "2026-11-28T10:00:00Z",
    completed_at: null,
    failure_summary: null,
    repair_attempts: 0,
    pause_requested: false,
    cancel_requested: false,
    ...overrides,
  };
}

function makeMemoryStorage() {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    key(index: number) {
      return [...store.keys()][index] ?? null;
    },
    getItem(key: string) {
      return store.get(key) ?? null;
    },
    setItem(key: string, value: string) {
      store.set(key, value);
    },
    removeItem(key: string) {
      store.delete(key);
    },
  };
}

describe("build stage plan & legacy progress", () => {
  it("reports 16 of 16 (100%) for a legacy 16-stage completed build and excludes newer stages", () => {
    const legacyKeys = BUILD_STAGES.map((s) => s.key).filter(
      (k) => k !== "product_verification" && k !== "codebase_cleanup",
    );
    const stages = Object.fromEntries(
      legacyKeys.map((key) => [key, { status: "completed", duration_ms: 120 }]),
    );
    const legacyBuild = makeBuild({
      status: "completed",
      current_stage: "artifact_packaging",
      stages,
      metrics: {},
    });

    const plan = resolveBuildStagePlan(legacyBuild);
    const done = completedStages(legacyBuild, plan);

    assert.equal(plan.stages.length, 16);
    assert.equal(done, 16);
    assert.equal(plan.isLegacyDerived, true);
    assert.deepEqual(
      plan.omittedCurrentStages.map((s) => s.key),
      ["product_verification", "codebase_cleanup"],
    );
  });

  it("uses recorded metrics.stage_plan when present and preserves pipelineVersion", () => {
    const stageKeys = BUILD_STAGES.map((s) => s.key);
    const stages = Object.fromEntries(
      stageKeys.map((k) => [k, { status: "completed" }]),
    );
    const modernBuild = makeBuild({
      status: "completed",
      stages,
      metrics: { pipeline_version: "2.1", stage_plan: stageKeys },
    });

    const plan = resolveBuildStagePlan(modernBuild);
    assert.equal(plan.stages.length, 18);
    assert.equal(completedStages(modernBuild, plan), 18);
    assert.equal(plan.pipelineVersion, "2.1");
    assert.equal(plan.isLegacyDerived, false);
    assert.deepEqual(plan.omittedCurrentStages, []);
  });

  it("handles a completed build with empty stages safely without false 100%", () => {
    const emptyCompleted = makeBuild({
      status: "completed",
      stages: {},
      metrics: {},
    });
    const plan = resolveBuildStagePlan(emptyCompleted);
    assert.equal(plan.stages.length, BUILD_STAGES.length);
    assert.equal(completedStages(emptyCompleted, plan), 0);
  });

  it("preserves unknown historical stage names recorded on legacy builds", () => {
    const build = makeBuild({
      status: "completed",
      stages: {
        blueprint_validation: { status: "completed" },
        legacy_custom_step: { status: "completed" },
        artifact_packaging: { status: "completed" },
      },
    });
    const plan = resolveBuildStagePlan(build);
    assert.equal(plan.stages.length, 3);
    assert.equal(completedStages(build, plan), 3);
    assert.ok(plan.stages.some((s) => s.key === "legacy_custom_step"));
  });
});

describe("build control confirmation state machine", () => {
  it("does not clear a pending pause when routine stage progress occurs", () => {
    const intent: ControlIntent = {
      buildId: "bld_1",
      action: "pause",
      phase: "accepted_waiting",
      startedAt: 1000,
      baselineStatus: "running",
      source: "user",
    };
    const nextStageBuild = makeBuild({
      id: "bld_1",
      status: "running",
      current_stage: "module_integration",
      pause_requested: true,
      stages: { source_extraction: { status: "completed" } },
    });

    const result = evaluateControlIntent(intent, nextStageBuild);
    assert.equal(result.outcome, "pending");
  });

  it("confirms pause only when status transitions to paused", () => {
    const intent: ControlIntent = {
      buildId: "bld_1",
      action: "pause",
      phase: "delayed",
      startedAt: 1000,
      baselineStatus: "running",
      source: "user",
    };
    const pausedBuild = makeBuild({
      id: "bld_1",
      status: "paused",
      pause_requested: false,
    });

    const result = evaluateControlIntent(intent, pausedBuild);
    assert.equal(result.outcome, "confirmed");
    if (result.outcome === "confirmed") {
      assert.equal(result.shouldHaptic, true);
      assert.match(result.notice, /paused/i);
    }
  });

  it("reports honestly when a build completes before pause or cancel settles", () => {
    const cancelIntent: ControlIntent = {
      buildId: "bld_1",
      action: "cancel",
      phase: "accepted_waiting",
      startedAt: 1000,
      baselineStatus: "running",
      source: "user",
    };
    const finished = makeBuild({ id: "bld_1", status: "completed" });
    const evalResult = evaluateControlIntent(cancelIntent, finished);
    assert.equal(evalResult.outcome, "superseded");
    if (evalResult.outcome === "superseded") {
      assert.match(evalResult.notice, /completed before cancellation/i);
    }
  });

  it("keeps retry pending while failed at baseline attempts, and confirms once running or attempts advance", () => {
    const retryIntent: ControlIntent = {
      buildId: "bld_1",
      action: "retry",
      phase: "accepted_waiting",
      startedAt: 1000,
      targetStage: "unit_validation",
      baselineStatus: "failed",
      baselineStageAttempts: 2,
      baselineStageStatus: "failed",
      source: "user",
    };

    const stillFailedSameAttempt = makeBuild({
      id: "bld_1",
      status: "failed",
      stages: { unit_validation: { status: "failed", attempts: 2 } },
    });
    assert.equal(
      evaluateControlIntent(retryIntent, stillFailedSameAttempt).outcome,
      "pending",
    );

    const runningRetry = makeBuild({
      id: "bld_1",
      status: "running",
      current_stage: "unit_validation",
    });
    assert.equal(
      evaluateControlIntent(retryIntent, runningRetry).outcome,
      "confirmed",
    );

    const failedAgainNextAttempt = makeBuild({
      id: "bld_1",
      status: "failed",
      stages: { unit_validation: { status: "failed", attempts: 3 } },
    });
    assert.equal(
      evaluateControlIntent(retryIntent, failedAgainNextAttempt).outcome,
      "superseded",
    );
  });

  it("hydrates server-side pause_requested / cancel_requested flags and renders delayed messaging", () => {
    const runningWithCancel = makeBuild({
      id: "bld_srv",
      status: "running",
      cancel_requested: true,
      pause_requested: true,
    });
    const derived = deriveServerPendingIntent(runningWithCancel);
    assert.ok(derived);
    assert.equal(derived.action, "cancel");
    assert.equal(derived.source, "server");

    const delayedText = controlPendingText(
      { ...derived, phase: "delayed" },
      "Validate integration",
    );
    assert.match(delayedText, /Refresh to verify/);
    assert.match(delayedText, /Validate integration/);
  });
});

describe("GitHub repository validation", () => {
  it("rejects non-repository strings and malformed URLs with clear reasons", () => {
    const badInputs = [
      "this-is-not-a-github-repository",
      "https://gitlab.com/acme/widget",
      "https://github.com/acme/widget/issues/42",
      "https://github.com/acme/widget?tab=readme",
      "https://github.com/acme",
      "../evil",
      "ftp://github.com/acme/widget",
    ];

    for (const raw of badInputs) {
      const result = validateAndNormalizeRepo(raw);
      assert.equal(result.ok, false, `Expected failure for ${raw}`);
      if (!result.ok) {
        assert.ok(result.reason.length > 10);
      }
    }
  });

  it("normalizes supported GitHub formats and enforces duplicates + 20-link cap", () => {
    const shorthand = validateAndNormalizeRepo("vercel/next.js");
    assert.deepEqual(shorthand, {
      ok: true,
      url: "https://github.com/vercel/next.js",
    });

    const dotGit = validateAndNormalizeRepo(
      "http://www.github.com/facebook/react.git/",
    );
    assert.deepEqual(dotGit, {
      ok: true,
      url: "https://github.com/facebook/react",
    });

    const existing = Array.from(
      { length: 19 },
      (_, idx) => `https://github.com/org/repo-${idx}`,
    );
    const batch = parseRepoInputBatch(
      "org/repo-0 this-is-not-a-github-repository org/repo-19 org/repo-20",
      existing,
      20,
    );
    assert.deepEqual(batch.duplicates, ["https://github.com/org/repo-0"]);
    assert.equal(batch.invalid.length, 1);
    assert.equal(
      batch.invalid[0].input,
      "this-is-not-a-github-repository",
    );
    assert.deepEqual(batch.added, ["https://github.com/org/repo-19"]);
    assert.deepEqual(batch.overLimit, ["org/repo-20"]);
    assert.equal(batch.nextUrls.length, 20);
  });
});

describe("draft storage isolation & resilience", () => {
  const originalWindow = (globalThis as { window?: unknown }).window;

  afterEach(() => {
    if (originalWindow === undefined) {
      delete (globalThis as { window?: unknown }).window;
    } else {
      (globalThis as { window?: unknown }).window = originalWindow;
    }
  });

  it("isolates drafts per user and clears safely on sign-out or corruption", () => {
    const storage = makeMemoryStorage();
    (globalThis as { window: unknown }).window = { localStorage: storage };

    const draft: IdeaDraft = {
      idea: "Draft idea text",
      repoUrls: ["https://github.com/acme/app"],
      updatedAt: new Date().toISOString(),
    };
    assert.equal(writeDraft("user-a", "prj-1", "idea", draft), true);
    assert.deepEqual(readDraft<IdeaDraft>("user-a", "prj-1", "idea"), draft);
    assert.equal(readDraft<IdeaDraft>("user-b", "prj-1", "idea"), null);

    // Corrupted JSON recovers cleanly and deletes the corrupt key.
    storage.setItem("reforge:draft:v1:user-a:prj-1:corrupt", "{bad json");
    assert.equal(readDraft("user-a", "prj-1", "corrupt"), null);
    assert.equal(
      storage.getItem("reforge:draft:v1:user-a:prj-1:corrupt"),
      null,
    );

    // Expired drafts are purged automatically.
    const expired: IdeaDraft = {
      idea: "Old",
      repoUrls: [],
      updatedAt: "2020-01-01T00:00:00Z",
    };
    writeDraft("user-a", "prj-2", "idea", expired);
    assert.equal(readDraft<IdeaDraft>("user-a", "prj-2", "idea"), null);

    // Clearing user-a drafts does not delete user-b drafts.
    writeDraft("user-b", "prj-1", "idea", draft);
    clearUserDrafts("user-a");
    assert.equal(readDraft<IdeaDraft>("user-a", "prj-1", "idea"), null);
    assert.deepEqual(readDraft<IdeaDraft>("user-b", "prj-1", "idea"), draft);

    clearDraft("user-b", "prj-1", "idea");
    assert.equal(readDraft<IdeaDraft>("user-b", "prj-1", "idea"), null);
  });
});

describe("file tree keyboard navigation", () => {
  it("supports ArrowRight expand/enter, ArrowLeft collapse/parent, Up/Down/Home/End, Enter/Space, *, and type-ahead", () => {
    const { roots } = buildFileTree([
      "src/app/main.ts",
      "src/lib/helper.ts",
      "README.md",
      "package.json",
    ]);

    // Folders sort before root files alphabetically.
    const collapsedVisible = flattenVisibleTree(roots, new Set(), false);
    assert.deepEqual(
      collapsedVisible.map((i) => i.path),
      ["src", "package.json", "README.md"],
    );

    // Pressing ArrowRight on collapsed `src` requests expand.
    assert.deepEqual(
      resolveTreeKeyAction("ArrowRight", "src", collapsedVisible),
      { type: "expand", path: "src" },
    );

    // Once `src` is expanded, ArrowRight enters its first child (`src/app`).
    const expandedSrc = flattenVisibleTree(roots, new Set(["src"]), false);
    assert.deepEqual(
      resolveTreeKeyAction("ArrowRight", "src", expandedSrc),
      { type: "focus", path: "src/app" },
    );

    // ArrowLeft on collapsed `src/app` jumps back to parent `src`.
    assert.deepEqual(
      resolveTreeKeyAction("ArrowLeft", "src/app", expandedSrc),
      { type: "focus", path: "src" },
    );

    // ArrowLeft on expanded `src` collapses `src`.
    assert.deepEqual(
      resolveTreeKeyAction("ArrowLeft", "src", expandedSrc),
      { type: "collapse", path: "src" },
    );

    // ArrowDown, ArrowUp, Home, End, and type-ahead navigate visible items.
    assert.deepEqual(
      resolveTreeKeyAction("ArrowDown", "src", expandedSrc),
      { type: "focus", path: "src/app" },
    );
    assert.deepEqual(
      resolveTreeKeyAction("End", "src", expandedSrc),
      { type: "focus", path: "README.md" },
    );
    assert.deepEqual(
      resolveTreeKeyAction("Home", "README.md", expandedSrc),
      { type: "focus", path: "src" },
    );
    assert.deepEqual(
      resolveTreeKeyAction("p", "src", expandedSrc),
      { type: "focus", path: "package.json" },
    );
    assert.deepEqual(
      resolveTreeKeyAction("Enter", "package.json", expandedSrc),
      { type: "select", path: "package.json" },
    );
    assert.deepEqual(
      resolveTreeKeyAction(" ", "src", expandedSrc),
      { type: "toggle", path: "src" },
    );

    // `*` expands all collapsed sibling folders at current parent level.
    assert.deepEqual(
      resolveTreeKeyAction("*", "src/app", expandedSrc),
      { type: "expand_siblings", paths: ["src/app", "src/lib"] },
    );
  });
});

describe("opt-in haptics safety & preference", () => {
  const originalWindow = (globalThis as { window?: unknown }).window;
  const originalDocument = (globalThis as { document?: unknown }).document;
  const originalNavigator = Object.getOwnPropertyDescriptor(
    globalThis,
    "navigator",
  );

  afterEach(() => {
    if (originalWindow === undefined) {
      delete (globalThis as { window?: unknown }).window;
    } else {
      (globalThis as { window?: unknown }).window = originalWindow;
    }
    if (originalDocument === undefined) {
      delete (globalThis as { document?: unknown }).document;
    } else {
      (globalThis as { document?: unknown }).document = originalDocument;
    }
    if (originalNavigator) {
      Object.defineProperty(globalThis, "navigator", originalNavigator);
    }
  });

  it("defaults to off, suppresses hidden pages, and triggers restrained pulses only when enabled", () => {
    const storage = makeMemoryStorage();
    const calls: (number | number[])[] = [];
    (globalThis as { window: unknown }).window = {
      localStorage: storage,
      dispatchEvent: () => true,
    };
    (globalThis as { document: unknown }).document = {
      visibilityState: "visible",
    };
    Object.defineProperty(globalThis, "navigator", {
      configurable: true,
      value: {
        vibrate: (pattern: number | number[]) => {
          calls.push(pattern);
          return true;
        },
      },
    });

    assert.equal(getHapticsEnabled(), false);
    assert.equal(triggerHaptic("confirm"), false);
    assert.equal(calls.length, 0);

    // Test button works even while preference is off.
    assert.equal(triggerHaptic("confirm", { forceTest: true }), true);
    assert.deepEqual(calls, [18]);

    // Enabling fires on confirm and error when visible, never when hidden.
    setHapticsEnabled(true);
    assert.equal(getHapticsEnabled(), true);
    assert.equal(triggerHaptic("error"), true);
    assert.deepEqual(calls, [18, [24, 45, 24]]);

    (globalThis as { document: unknown }).document = {
      visibilityState: "hidden",
    };
    assert.equal(triggerHaptic("confirm"), false);
    assert.equal(calls.length, 2);
  });
});
