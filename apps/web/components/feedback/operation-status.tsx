"use client";

import { Clock, LoaderCircle } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";

type OperationStatusProps = {
  active: boolean;
  phase: string;
  elapsedLabel: string;
  description?: string;
  isDelayed?: boolean;
  isVeryDelayed?: boolean;
  onStopWaiting?: () => void;
  stopLabel?: string;
  compact?: boolean;
};

export function OperationStatus({
  active,
  phase,
  elapsedLabel,
  description,
  isDelayed = false,
  isVeryDelayed = false,
  onStopWaiting,
  stopLabel = "Stop waiting in browser",
  compact = false,
}: OperationStatusProps) {
  const reducedMotion = useReducedMotion();

  if (!active) return null;

  return (
    <div
      className={`coven-op-status ${compact ? "is-compact" : ""}`.trim()}
      role="status"
      aria-live="polite"
    >
      <div className="coven-op-status-header">
        <span className="coven-op-status-phase">
          <LoaderCircle
            size={15}
            className="coven-spin"
            aria-hidden="true"
          />
          <span>{phase}</span>
        </span>
        <span className="coven-op-status-elapsed">
          <Clock size={13} aria-hidden="true" />
          <span>{elapsedLabel}</span>
        </span>
      </div>
      <span className="coven-planning-track" aria-hidden="true">
        <motion.i
          animate={reducedMotion ? undefined : { x: ["-100%", "300%"] }}
          transition={{
            duration: 2,
            repeat: Infinity,
            ease: "easeInOut",
          }}
        />
      </span>
      {description && <p className="coven-op-status-desc">{description}</p>}
      {isDelayed && (
        <p className="coven-op-status-delay">
          {isVeryDelayed
            ? "Still running on the server. Your input is preserved here; you can keep waiting or stop waiting in this tab and refresh later."
            : "Taking a little longer than usual — waiting on the server. Your input is safe."}
        </p>
      )}
      {onStopWaiting && (
        <div className="coven-op-status-actions">
          <button
            type="button"
            className="coven-text-button"
            onClick={onStopWaiting}
          >
            {stopLabel}
          </button>
          <span>Stops waiting in this tab only; server work may finish in the background.</span>
        </div>
      )}
    </div>
  );
}
