"use client";

import { useEffect, useState } from "react";

export type OperationMode = "planning" | "discovery" | "preview" | "generic";

export function formatElapsed(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

const PLANNING_NODE_NEXT_PHASE: Record<string, string> = {
  intake: "Clarifying open questions…",
  clarify: "Extracting requirements from your idea…",
  requirements: "Structuring application modules…",
  decompose: "Designing target architecture…",
  architecture: "Synthesizing blueprint document…",
  synthesize: "Recording blueprint version…",
  record: "Finalizing blueprint…",
};

function mapEventToPhase(
  mode: OperationMode,
  eventType: string,
  payload: Record<string, unknown>,
): string | null {
  if (mode === "planning") {
    if (eventType === "planning.started") {
      return "Starting planning…";
    }
    if (eventType === "planning.node_completed") {
      const node = typeof payload.node === "string" ? payload.node : "";
      return PLANNING_NODE_NEXT_PHASE[node] ?? "Advancing planning step…";
    }
    if (eventType === "requirements.updated") {
      return "Requirements gathered; structuring modules…";
    }
    if (eventType === "module.decomposed") {
      return "Modules defined; designing architecture…";
    }
  } else if (mode === "discovery") {
    if (eventType === "repository.search.started") {
      return "Searching repositories for blueprint modules…";
    }
    if (eventType === "repository.candidate.found") {
      return "Inspecting candidate repositories…";
    }
    if (eventType === "repository.analysis.completed") {
      return "Scoring candidate fit and licenses…";
    }
    if (eventType === "candidate.selected") {
      return "Finalizing module recommendations…";
    }
  }
  return null;
}

const OBSERVED_EVENTS = [
  "planning.started",
  "planning.node_completed",
  "requirements.updated",
  "module.decomposed",
  "repository.search.started",
  "repository.candidate.found",
  "repository.analysis.completed",
  "candidate.selected",
];

export function useOperationStatus({
  active,
  projectId,
  mode,
  initialPhase,
}: {
  active: boolean;
  projectId?: string;
  mode: OperationMode;
  initialPhase: string;
}) {
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [phase, setPhase] = useState(initialPhase);

  useEffect(() => {
    if (!active) {
      setElapsedSeconds(0);
      setPhase(initialPhase);
      return;
    }
    const startedAt = Date.now();
    setElapsedSeconds(0);
    setPhase(initialPhase);

    const interval = setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);

    let source: EventSource | null = null;
    if (
      projectId &&
      (mode === "planning" || mode === "discovery") &&
      typeof EventSource !== "undefined"
    ) {
      source = new EventSource(`/api/projects/${projectId}/events`);
      const onEvent = (event: Event) => {
        try {
          const parsed = JSON.parse(
            (event as MessageEvent<string>).data,
          ) as { type?: string; payload?: Record<string, unknown> };
          if (!parsed.type) return;
          const next = mapEventToPhase(
            mode,
            parsed.type,
            parsed.payload ?? {},
          );
          if (next) setPhase(next);
        } catch {
          // Ignore malformed event payloads.
        }
      };
      for (const name of OBSERVED_EVENTS) {
        source.addEventListener(name, onEvent);
      }
    }

    return () => {
      clearInterval(interval);
      source?.close();
    };
  }, [active, projectId, mode, initialPhase]);

  return {
    active,
    elapsedSeconds,
    elapsedLabel: formatElapsed(elapsedSeconds),
    phase,
    isDelayed: active && elapsedSeconds >= 15,
    isVeryDelayed: active && elapsedSeconds >= 45,
  };
}
