"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Download, LoaderCircle } from "lucide-react";

export function DownloadButton({
  url,
  label,
  filename,
  compact = false,
}: {
  url: string;
  label: string;
  filename: string;
  compact?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  async function download() {
    if (controller.current) return;
    const request = new AbortController();
    controller.current = request;
    setBusy(true);
    setError("");
    setReady(false);
    try {
      const response = await fetch(url, {
        credentials: "include",
        cache: "no-store",
        signal: request.signal,
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(
          body?.error?.message ||
            `Download could not be prepared (${response.status}). Please try again.`,
        );
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const header = response.headers.get("content-disposition") ?? "";
      const actualFilename =
        /filename="([^"]+)"/i.exec(header)?.[1] ?? filename;
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = actualFilename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
      setReady(true);
    } catch (caught) {
      if (!request.signal.aborted)
        setError(
          caught instanceof Error
            ? caught.message
            : "Download failed. Please try again.",
        );
    } finally {
      controller.current = null;
      if (!request.signal.aborted) setBusy(false);
    }
  }
  return (
    <div className={`coven-download-control ${compact ? "compact" : ""}`}>
      <button
        type="button"
        className={compact ? "coven-text-button" : "coven-secondary-button"}
        onClick={() => void download()}
        disabled={busy}
        aria-busy={busy}
      >
        {busy ? (
          <LoaderCircle size={15} className="coven-spin" aria-hidden="true" />
        ) : ready ? (
          <Check size={15} aria-hidden="true" />
        ) : (
          <Download size={15} aria-hidden="true" />
        )}
        {busy ? "Preparing download…" : label}
      </button>
      {error && <p role="alert">{error}</p>}
      <span className="coven-visually-hidden" role="status">
        {ready ? `${label}: file prepared and handed to your browser.` : ""}
      </span>
    </div>
  );
}
