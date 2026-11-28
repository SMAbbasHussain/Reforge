"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  Check,
  CircleAlert,
  ExternalLink,
  LoaderCircle,
  Monitor,
  RefreshCw,
  Send,
  Smartphone,
  Sparkles,
} from "lucide-react";
import { useReducedMotion } from "motion/react";
import { OperationStatus } from "@/components/feedback/operation-status";
import {
  api,
  ApiError,
  type PreviewChatMessage,
  type PreviewInfo,
} from "@/lib/api";
import { triggerHaptic } from "@/lib/haptics";
import { useOperationStatus } from "@/lib/use-operation-status";

const MAX_CHAT_LENGTH = 2000;

export function PreviewWorkspace({
  buildId,
  onUpdated,
}: {
  buildId: string;
  onUpdated: (message: string) => void;
}) {
  const reducedMotion = useReducedMotion();
  const [device, setDevice] = useState("desktop");
  const [revision, setRevision] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [frameState, setFrameState] = useState<
    "checking" | "loading" | "ready" | "error"
  >("checking");
  const [frameError, setFrameError] = useState("");
  const [info, setInfo] = useState<PreviewInfo | null>(null);
  const [infoError, setInfoError] = useState("");
  const [infoAttempt, setInfoAttempt] = useState(0);
  const [launching, setLaunching] = useState(false);
  const [emulatorNotice, setEmulatorNotice] = useState("");
  const [emulatorError, setEmulatorError] = useState(false);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<PreviewChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [chatError, setChatError] = useState("");
  const [chatNotice, setChatNotice] = useState("");
  const [hasUnreadReply, setHasUnreadReply] = useState(false);
  const requestBusy = useRef(false);
  const chatAbort = useRef<AbortController | null>(null);
  const launchBusy = useRef(false);
  const active = useRef(true);
  const log = useRef<HTMLDivElement>(null);
  const nearBottomRef = useRef(true);
  const url = `${api.previewUrl(buildId, revision)}${revision ? "&" : "?"}view=${refresh}`;

  const chatStatus = useOperationStatus({
    active: busy,
    mode: "preview",
    initialPhase: "Applying your request…",
  });

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      chatAbort.current?.abort();
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    setInfoError("");
    void api
      .previewInfo(buildId)
      .then((value) => {
        if (mounted) setInfo(value);
      })
      .catch(() => {
        if (mounted) setInfoError("Device availability could not be checked.");
      });
    return () => {
      mounted = false;
    };
  }, [buildId, infoAttempt]);

  useEffect(() => {
    const controller = new AbortController();
    setFrameState("checking");
    setFrameError("");
    void fetch(url, {
      credentials: "include",
      cache: "no-store",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          const body = await response.json().catch(() => null);
          throw new Error(
            body?.error?.message ||
              `Preview could not load (${response.status}).`,
          );
        }
        if (!response.headers.get("content-type")?.includes("text/html"))
          throw new Error("The preview did not return an application page.");
        if (!controller.signal.aborted) setFrameState("loading");
      })
      .catch((caught) => {
        if (!controller.signal.aborted) {
          setFrameError(
            caught instanceof Error
              ? caught.message
              : "Could not load the preview.",
          );
          setFrameState("error");
        }
      });
    return () => controller.abort();
  }, [url]);

  function scrollLogToBottom() {
    const area = log.current;
    if (!area) return;
    area.scrollTo({
      top: area.scrollHeight,
      behavior: reducedMotion ? "instant" : "smooth",
    });
    nearBottomRef.current = true;
    setHasUnreadReply(false);
  }

  function handleLogScroll() {
    const area = log.current;
    if (!area) return;
    const isNear = area.scrollHeight - area.scrollTop - area.clientHeight <= 48;
    nearBottomRef.current = isNear;
    if (isNear && hasUnreadReply) {
      setHasUnreadReply(false);
    }
  }

  useEffect(() => {
    const area = log.current;
    if (!area) return;
    const hasActivity = messages.length > 0 || busy || chatError;
    if (!hasActivity) return;
    if (nearBottomRef.current) {
      area.scrollTo({
        top: area.scrollHeight,
        behavior: reducedMotion ? "instant" : "smooth",
      });
    } else if (
      messages.length > 0 &&
      messages[messages.length - 1]?.role === "assistant"
    ) {
      setHasUnreadReply(true);
    }
  }, [messages, busy, chatError, reducedMotion]);

  function stopWaiting() {
    chatAbort.current?.abort();
  }

  async function send() {
    const instruction = input.trim();
    if (!instruction || requestBusy.current) return;
    requestBusy.current = true;
    const controller = new AbortController();
    chatAbort.current = controller;
    nearBottomRef.current = true;
    setHasUnreadReply(false);
    setBusy(true);
    setChatError("");
    setChatNotice("");
    const history: PreviewChatMessage[] = [
      ...messages,
      { role: "user", content: instruction },
    ];
    setMessages(history);
    try {
      const result = await api.previewChat(buildId, instruction, history, {
        signal: controller.signal,
      });
      if (!active.current) return;
      setMessages([...history, { role: "assistant", content: result.reply }]);
      setInput("");
      if (result.updated) {
        setRevision(result.revision);
        setRefresh((value) => value + 1);
        setChatNotice(`Update applied · revision ${result.revision}.`);
        triggerHaptic("confirm");
        onUpdated(
          "Preview updated. New code and runnable downloads include this change; source snapshots and reports remain from the original build.",
        );
      } else setChatNotice("The agent replied without applying a change.");
    } catch (caught) {
      if (!active.current) return;
      if (caught instanceof ApiError && caught.code === "request_aborted") {
        setChatNotice(
          "Stopped waiting in your browser. Your request is kept below; reload the preview to see if the edit finished.",
        );
      } else {
        triggerHaptic("error");
        setChatError(
          `${caught instanceof Error ? caught.message : "The update could not be applied."} Your request is kept below. Check the preview before trying again.`,
        );
      }
    } finally {
      chatAbort.current = null;
      requestBusy.current = false;
      if (active.current) setBusy(false);
    }
  }

  async function launch() {
    if (launchBusy.current) return;
    launchBusy.current = true;
    setLaunching(true);
    setEmulatorNotice("");
    setEmulatorError(false);
    try {
      const result = await api.launchEmulator(buildId);
      if (!active.current) return;
      setEmulatorNotice(
        result.message ||
          (result.launched
            ? "Local emulator launched."
            : "Using the browser device preview."),
      );
      if (!result.launched) setDevice("pixel");
    } catch (caught) {
      if (active.current) {
        setEmulatorError(true);
        setEmulatorNotice(
          caught instanceof Error
            ? caught.message
            : "Could not launch a local emulator. Try the browser device preview instead.",
        );
      }
    } finally {
      launchBusy.current = false;
      if (active.current) setLaunching(false);
    }
  }

  return (
    <section aria-label="Application preview and customization">
      <div className="coven-explorer-section-heading">
        <div>
          <h2>Make it feel like yours.</h2>
          <p>Try the application, then ask the agent for a specific change.</p>
        </div>
        <a
          className="coven-text-button"
          href={url}
          target="_blank"
          rel="noreferrer"
        >
          Open full preview <ExternalLink size={14} aria-hidden="true" />
        </a>
      </div>
      <div className="coven-preview-layout">
        <div className="coven-preview-window">
          <div className="coven-preview-toolbar">
            <div
              className="coven-device-controls"
              role="group"
              aria-label="Preview size"
            >
              {[
                { value: "desktop", label: "Desktop", Icon: Monitor },
                { value: "pixel", label: "Pixel 8", Icon: Smartphone },
                { value: "iphone", label: "iPhone 15", Icon: Smartphone },
              ].map(({ value, label, Icon }) => (
                <button
                  type="button"
                  key={value}
                  aria-pressed={device === value}
                  onClick={() => setDevice(value)}
                >
                  <Icon size={15} aria-hidden="true" />
                  {label}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="coven-text-button"
              aria-label="Reload application preview"
              onClick={() => setRefresh((value) => value + 1)}
            >
              <RefreshCw size={15} aria-hidden="true" />
            </button>
          </div>
          <div className="coven-preview-location">
            <span>
              <span
                className={`coven-preview-dot ${frameState === "ready" ? "ready" : ""}`}
              />
              {frameState === "ready"
                ? "Preview loaded"
                : frameState === "error"
                  ? "Preview unavailable"
                  : "Loading preview…"}
            </span>
            <span>
              Build #{buildId.slice(-8)}
              {revision > 0 ? ` · revision ${revision}` : ""}
            </span>
          </div>
          <div
            className={`coven-preview-stage ${device !== "desktop" ? "is-device" : ""}`}
          >
            {frameState === "error" ? (
              <div className="coven-preview-placeholder" role="alert">
                <CircleAlert size={25} aria-hidden="true" />
                <h3>The preview couldn’t open.</h3>
                <p>{frameError}</p>
                <button
                  className="coven-secondary-button"
                  type="button"
                  onClick={() => setRefresh((value) => value + 1)}
                >
                  Try preview again
                </button>
              </div>
            ) : (
              <>
                {(frameState === "checking" || frameState === "loading") && (
                  <div className="coven-preview-placeholder" role="status">
                    <LoaderCircle
                      size={25}
                      className="coven-spin"
                      aria-hidden="true"
                    />
                    <p>Opening your application…</p>
                  </div>
                )}
                {frameState !== "checking" && (
                  <iframe
                    key={url}
                    src={url}
                    title="Built application preview"
                    sandbox="allow-scripts allow-forms allow-modals allow-downloads"
                    className={`coven-preview-frame ${device !== "desktop" ? "is-device" : ""}`}
                    style={
                      device !== "desktop"
                        ? { width: device === "pixel" ? 412 : 393 }
                        : undefined
                    }
                    onLoad={() => setFrameState("ready")}
                    onError={() => {
                      setFrameError(
                        "The browser could not display this application. Retry or open the full preview.",
                      );
                      setFrameState("error");
                    }}
                  />
                )}
              </>
            )}
          </div>
          <div className="coven-preview-footnote">
            <p>
              {device === "desktop"
                ? "Browser preview"
                : `${device === "pixel" ? "412" : "393"} px target · fitted to the available space`}
              . Device sizing shows the web interface; native behavior needs a
              local emulator.
            </p>
            <button
              className="coven-text-button"
              type="button"
              disabled={launching}
              aria-busy={launching}
              onClick={() => void launch()}
            >
              {launching ? (
                <LoaderCircle
                  size={14}
                  className="coven-spin"
                  aria-hidden="true"
                />
              ) : (
                <Smartphone size={14} aria-hidden="true" />
              )}
              {launching ? "Launching…" : "Launch local emulator"}
            </button>
          </div>
          {info && (
            <p className="coven-emulator-info">
              {info.available_emulators.length
                ? `${info.available_emulators.length} local device(s) detected.`
                : "No local devices reported for this target."}
            </p>
          )}
          {infoError && (
            <p className="coven-emulator-info">
              {infoError}{" "}
              <button
                className="coven-text-button"
                type="button"
                onClick={() => setInfoAttempt((value) => value + 1)}
              >
                Check again
              </button>
            </p>
          )}
          {emulatorNotice && (
            <p
              className={`coven-emulator-notice ${emulatorError ? "has-error" : ""}`}
              role={emulatorError ? "alert" : "status"}
            >
              {emulatorNotice}
            </p>
          )}
        </div>
        <aside className="coven-customize" aria-labelledby="customize-title">
          <div className="coven-customize-heading">
            <Sparkles size={21} aria-hidden="true" />
            <div>
              <h3 id="customize-title">Customize with the agent</h3>
              <p>Describe one change at a time.</p>
            </div>
          </div>
          <div
            className="coven-customize-log"
            ref={log}
            onScroll={handleLogScroll}
            role="log"
            aria-label="Customization conversation"
            aria-live="polite"
            aria-relevant="additions text"
          >
            {!messages.length && (
              <div className="coven-customize-welcome">
                <p>A new color, a clearer title, a different layout.</p>
                <p>
                  Tell the agent what to adjust. Applied edits update the
                  preview and future workspace downloads.
                </p>
                <div className="coven-customize-suggestions">
                  {[
                    "Switch theme to emerald green",
                    "Add a search bar",
                    "Switch to light mode",
                  ].map((text) => (
                    <button
                      type="button"
                      key={text}
                      onClick={() => setInput(text)}
                    >
                      {text}
                    </button>
                  ))}
                </div>
                <small>
                  Suggestions fill your request. You review it before sending.
                </small>
              </div>
            )}
            {messages.map((message, index) => (
              <div className={`coven-chat-message ${message.role}`} key={index}>
                <strong>
                  {message.role === "user" ? "You" : "Reforge agent"}
                </strong>
                <p>{message.content}</p>
              </div>
            ))}
            <OperationStatus
              active={busy}
              compact
              phase={chatStatus.phase}
              elapsedLabel={chatStatus.elapsedLabel}
              isDelayed={chatStatus.isDelayed}
              isVeryDelayed={chatStatus.isVeryDelayed}
              onStopWaiting={stopWaiting}
            />
          </div>
          {hasUnreadReply && (
            <button
              type="button"
              className="coven-new-reply-btn"
              onClick={scrollLogToBottom}
            >
              <ArrowDown size={13} aria-hidden="true" />
              New reply
            </button>
          )}
          {chatError && (
            <p className="coven-chat-feedback has-error" role="alert">
              {chatError}
            </p>
          )}
          {chatNotice && (
            <p className="coven-chat-feedback" role="status">
              <Check size={14} aria-hidden="true" />
              {chatNotice}
            </p>
          )}
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void send();
            }}
            className="coven-customize-form"
          >
            <label htmlFor="preview-instruction">
              What would you like to change?
            </label>
            <textarea
              id="preview-instruction"
              rows={3}
              maxLength={MAX_CHAT_LENGTH}
              placeholder="e.g. Use a warmer color palette…"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              disabled={busy}
            />
            {input.length >= 1500 && (
              <p className="coven-inline-hint">
                {input.length.toLocaleString()} /{" "}
                {MAX_CHAT_LENGTH.toLocaleString()} characters
              </p>
            )}
            <div>
              <small>Conversation stays in this visit.</small>
              <button
                className="coven-button"
                type="submit"
                disabled={busy || !input.trim()}
                aria-busy={busy}
              >
                {busy ? (
                  <LoaderCircle
                    size={15}
                    className="coven-spin"
                    aria-hidden="true"
                  />
                ) : (
                  <Send size={15} aria-hidden="true" />
                )}
                {busy ? "Applying…" : "Apply change"}
              </button>
            </div>
            {!busy && !input.trim() && (
              <p className="coven-inline-hint">
                Describe a change above to enable Apply change.
              </p>
            )}
          </form>
        </aside>
      </div>
    </section>
  );
}
