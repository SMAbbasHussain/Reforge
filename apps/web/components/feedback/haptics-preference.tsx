"use client";

import { useEffect, useState } from "react";
import { Vibrate } from "lucide-react";
import {
  getHapticsEnabled,
  isHapticsSupported,
  setHapticsEnabled,
  subscribeHapticsPreference,
  triggerHaptic,
} from "@/lib/haptics";

export function HapticsPreference() {
  const [supported, setSupported] = useState(false);
  const [enabled, setEnabled] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [testNote, setTestNote] = useState("");

  useEffect(() => {
    setSupported(isHapticsSupported());
    setEnabled(getHapticsEnabled());
    const mq =
      typeof window !== "undefined" && typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-reduced-motion: reduce)")
        : null;
    setReducedMotion(Boolean(mq?.matches));
    const onMqChange = (event: MediaQueryListEvent) =>
      setReducedMotion(event.matches);
    mq?.addEventListener?.("change", onMqChange);
    const unsubscribe = subscribeHapticsPreference(setEnabled);
    return () => {
      mq?.removeEventListener?.("change", onMqChange);
      unsubscribe();
    };
  }, []);

  if (!supported) return null;

  function toggle() {
    const next = !enabled;
    setHapticsEnabled(next);
    setEnabled(next);
    setTestNote(
      next
        ? "Vibration feedback turned on for key outcomes."
        : "Vibration feedback turned off.",
    );
  }

  function runTest() {
    const requested = triggerHaptic("confirm", { forceTest: true });
    setTestNote(
      requested
        ? "Pulse requested — whether you feel it depends on device and browser settings."
        : "Browser declined the vibration request on this device.",
    );
  }

  return (
    <div className="coven-haptics-pref">
      <div className="coven-haptics-pref-row">
        <div className="coven-haptics-pref-copy">
          <span id="haptics-pref-label">
            <Vibrate size={14} aria-hidden="true" />
            Vibration feedback
          </span>
          <small>
            Optional subtle pulse on confirmed approvals, cancellations, and
            errors.
          </small>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-labelledby="haptics-pref-label"
          className={`coven-haptics-switch ${enabled ? "is-on" : ""}`}
          onClick={toggle}
        >
          {enabled ? "On" : "Off"}
        </button>
      </div>
      {reducedMotion && !enabled && (
        <p className="coven-haptics-note">
          Reduced motion is active; vibration stays off unless enabled.
        </p>
      )}
      <div className="coven-haptics-actions">
        <button
          type="button"
          className="coven-text-button"
          onClick={runTest}
        >
          Test pulse
        </button>
      </div>
      {testNote && (
        <p className="coven-haptics-note" role="status">
          {testNote}
        </p>
      )}
    </div>
  );
}
