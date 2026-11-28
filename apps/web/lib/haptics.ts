const HAPTICS_STORAGE_KEY = "reforge:pref:haptics";
const HAPTICS_EVENT = "reforge:haptics-change";

export type HapticKind = "confirm" | "error";

export function isHapticsSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof navigator !== "undefined" &&
    typeof navigator.vibrate === "function"
  );
}

export function getHapticsEnabled(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(HAPTICS_STORAGE_KEY) === "on";
  } catch {
    return false;
  }
}

export function setHapticsEnabled(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(HAPTICS_STORAGE_KEY, enabled ? "on" : "off");
  } catch {
    // Ignore storage access restrictions.
  }
  try {
    window.dispatchEvent(new CustomEvent(HAPTICS_EVENT, { detail: enabled }));
  } catch {
    // Ignore event dispatch errors in restricted environments.
  }
}

export function subscribeHapticsPreference(
  onChange: (enabled: boolean) => void,
): () => void {
  if (typeof window === "undefined") return () => {};
  const onCustom = () => onChange(getHapticsEnabled());
  const onStorage = (event: StorageEvent) => {
    if (event.key === HAPTICS_STORAGE_KEY) onChange(getHapticsEnabled());
  };
  window.addEventListener(HAPTICS_EVENT, onCustom);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(HAPTICS_EVENT, onCustom);
    window.removeEventListener("storage", onStorage);
  };
}

export function triggerHaptic(
  kind: HapticKind,
  options?: { forceTest?: boolean },
): boolean {
  if (!isHapticsSupported()) return false;
  if (
    typeof document !== "undefined" &&
    document.visibilityState !== "visible"
  ) {
    return false;
  }
  if (!options?.forceTest && !getHapticsEnabled()) {
    return false;
  }
  const pattern = kind === "confirm" ? 18 : [24, 45, 24];
  try {
    return navigator.vibrate(pattern);
  } catch {
    return false;
  }
}
