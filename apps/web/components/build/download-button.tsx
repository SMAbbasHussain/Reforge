"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Download, LoaderCircle } from "lucide-react";

const DOWNLOAD_TIMEOUT_MS = 120_000;

export function DownloadButton({
  url,
  label,
  filename,
  readyMessage,
  compact = false,
}: {
  url: string;
  label: string;
  filename: string;
  readyMessage?: string;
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
    let timedOut = false;
    const timeoutId = setTimeout(() => {
      timedOut = true;
      request.abort();
    }, DOWNLOAD_TIMEOUT_MS);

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
      if (timedOut) {
        setError(
          "Preparing the download took longer than expected. Please try again.",
        );
      } else if (!request.signal.aborted) {
        setError(
          caught instanceof Error
            ? caught.message
            : "Download failed. Please try again.",
        );
      }
    } finally {
      clearTimeout(timeoutId);
      controller.current = null;
      if (!request.signal.aborted || timedOut) setBusy(false);
    }
  }

  return (
    <div className={`coven-download-control ${compact ? "compact" : ""}`}>
      <button
        type="button"
        className={`${compact ? "coven-text-button" : "coven-secondary-button"} ${ready ? "is-ready" : ""}`.trim()}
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
      {error && (
        <p className="coven-download-error" role="alert">
          {error}
        </p>
      )}
      {ready && !error && (
        <p className="coven-download-ready" role="status">
          <Check size={13} aria-hidden="true" />
          <span>
            {readyMessage ?? `${label} prepared — handed to your browser.`}
          </span>
        </p>
      )}
    </div>
  );
}
