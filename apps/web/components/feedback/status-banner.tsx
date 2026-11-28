"use client";

import { useEffect, useRef } from "react";
import { Check, CircleAlert, Info, TriangleAlert, X } from "lucide-react";

export type BannerTone = "success" | "error" | "warning" | "info";

type StatusBannerProps = {
  tone?: BannerTone;
  message: string;
  details?: string;
  actionLabel?: string;
  onAction?: () => void;
  actionDisabled?: boolean;
  onDismiss?: () => void;
  focusOnAppear?: boolean;
  className?: string;
};

export function StatusBanner({
  tone = "info",
  message,
  details,
  actionLabel,
  onAction,
  actionDisabled = false,
  onDismiss,
  focusOnAppear = false,
  className = "",
}: StatusBannerProps) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (focusOnAppear && message) {
      containerRef.current?.focus();
    }
  }, [focusOnAppear, message]);

  if (!message) return null;

  const isAlert = tone === "error";
  const Icon =
    tone === "success"
      ? Check
      : tone === "warning"
        ? TriangleAlert
        : tone === "error"
          ? CircleAlert
          : Info;

  return (
    <div
      ref={containerRef}
      tabIndex={focusOnAppear ? -1 : undefined}
      role={isAlert ? "alert" : "status"}
      aria-live={isAlert ? "assertive" : "polite"}
      className={`coven-status-banner is-${tone} ${className}`.trim()}
    >
      <Icon size={17} aria-hidden="true" />
      <div className="coven-status-banner-body">
        <p>{message}</p>
        {details && (
          <details>
            <summary>Technical error details</summary>
            <pre>{details}</pre>
          </details>
        )}
      </div>
      {actionLabel && onAction && (
        <button
          type="button"
          className="coven-text-button"
          onClick={onAction}
          disabled={actionDisabled}
        >
          {actionLabel}
        </button>
      )}
      {onDismiss && (
        <button
          type="button"
          className="coven-icon-button"
          aria-label="Dismiss message"
          onClick={onDismiss}
        >
          <X size={15} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
