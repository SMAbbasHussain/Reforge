import { useState } from "react";
import {
  ArrowRight,
  Check,
  CheckCheck,
  ChevronDown,
  Circle,
  CircleAlert,
  Clock3,
  Code2,
  LoaderCircle,
  Pause,
  Play,
  RotateCcw,
  ShieldCheck,
  Square,
} from "lucide-react";
import { useDemo } from "../context";
import { buildStages } from "../data";
import {
  Badge,
  Button,
  ConfirmDialog,
  PageTitle,
  ProgressSteps,
} from "../components/ui";

export function Build() {
  const {
    navigate,
    projectName,
    buildStatus: status,
    setBuildStatus,
    buildStage,
    setBuildStage,
    notify,
    setApproved,
  } = useDemo();
  const [showLog, setShowLog] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [selectedStage, setSelectedStage] = useState<number | null>(null);
  const current = Math.min(buildStage, 15);
  const done = status === "completed";
  const failed = status === "failed";
  const title = done
    ? "A little idea. A working beginning."
    : failed
      ? "A small pause. A clear next step."
      : "Watch your idea take shape.";
  function resume() {
    setApproved(true);
    setBuildStatus("running");
    notify("Demo build resumed from its saved stage.");
  }
  return (
    <>
      <ProgressSteps
        current={3}
        onStep={(step) =>
          navigate(
            (["idea", "blueprint", "discovery", "build", "explorer"] as const)[
              step
            ],
          )
        }
      />
      <PageTitle
        title={title}
        description={`${projectName} · Blueprint v3 · Illustrative build #004`}
      >
        <Badge
          kind={
            done
              ? "success"
              : failed
                ? "error"
                : status === "paused"
                  ? "warning"
                  : "accent"
          }
        >
          {done
            ? "Build complete"
            : failed
              ? "Needs attention"
              : status === "running"
                ? "Build in progress"
                : status === "cancelled"
                  ? "Cancelled"
                  : `Paused at stage ${current + 1}`}
        </Badge>
      </PageTitle>
      <section
        className={`build-status-panel ${failed ? "failure" : ""}`}
        aria-live="polite"
      >
        <div className="build-status-icon">
          {done ? (
            <CheckCheck size={28} />
          ) : failed ? (
            <CircleAlert size={28} />
          ) : status === "running" ? (
            <LoaderCircle size={28} className="spin" />
          ) : (
            <Pause size={28} />
          )}
        </div>
        <div className="build-status-copy">
          <h2>
            {done
              ? "Your sample application is ready to explore."
              : failed
                ? "Integration tests found an interface mismatch."
                : status === "running"
                  ? buildStages[current]
                  : status === "cancelled"
                    ? "This demo build has been cancelled."
                    : "Your progress is saved. Continue when you’re ready."}
          </h2>
          <p>
            {done
              ? "Review the source, open the preview, or download a sample artifact."
              : failed
                ? "The messaging module expects a different user identifier. Retry this stage to see the repair flow."
                : "Each stage leaves a clear trail. You can pause safely and pick up where you left off."}
          </p>
          <div
            className="build-progress-track"
            role="progressbar"
            aria-label="Demo build progress"
            aria-valuemin={0}
            aria-valuemax={16}
            aria-valuenow={buildStage}
          >
            <div style={{ width: `${(buildStage / 16) * 100}%` }} />
          </div>
          <span className="build-progress-label">
            {buildStage} of 16 stages complete{" "}
            <span>{Math.round((buildStage / 16) * 100)}%</span>
          </span>
        </div>
        <div className="build-actions">
          {done ? (
            <>
              <Button icon={ArrowRight} onClick={() => navigate("preview")}>
                Explore your app
              </Button>
              <Button
                variant="secondary"
                icon={Code2}
                onClick={() => navigate("explorer")}
              >
                Inspect source
              </Button>
            </>
          ) : status === "running" ? (
            <>
              <Button
                variant="secondary"
                icon={Pause}
                onClick={() => {
                  setBuildStatus("paused");
                  notify(
                    "Demo build paused. Your completed stages are preserved.",
                  );
                }}
              >
                Pause build
              </Button>
              <Button
                variant="quiet"
                icon={Square}
                onClick={() => setCancelOpen(true)}
              >
                Cancel
              </Button>
            </>
          ) : status === "cancelled" ? (
            <Button
              icon={RotateCcw}
              onClick={() => {
                setApproved(true);
                setBuildStage(0);
                setBuildStatus("running");
                notify("A new demo build has started.");
              }}
            >
              Start again
            </Button>
          ) : (
            <>
              <Button icon={failed ? RotateCcw : Play} onClick={resume}>
                {failed ? "Retry failed stage" : "Resume demo build"}
              </Button>
              <Button
                variant="quiet"
                icon={Square}
                onClick={() => setCancelOpen(true)}
              >
                Cancel build
              </Button>
            </>
          )}
        </div>
      </section>
      <div className="build-layout">
        <section className="stage-section">
          <div className="section-title">
            <h2>The build, step by step.</h2>
            <span className="muted">16 stages · Changes saved</span>
          </div>
          <div className="stage-list">
            {buildStages.map((stage, i) => {
              const completed = i < buildStage || done;
              const active = i === current && !done;
              return (
                <button
                  type="button"
                  key={stage}
                  className={`stage-row ${completed ? "complete" : ""} ${active ? (failed ? "stage-failed" : "stage-active") : ""} ${selectedStage === i ? "stage-inspected" : ""}`}
                  onClick={() => {
                    setSelectedStage(i);
                    setShowLog(true);
                  }}
                >
                  <span className="stage-status-icon">
                    {completed ? (
                      <Check size={14} />
                    ) : active && failed ? (
                      <CircleAlert size={15} />
                    ) : active && status === "running" ? (
                      <LoaderCircle size={15} className="spin" />
                    ) : (
                      <Circle size={13} />
                    )}
                  </span>
                  <span className="stage-index">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <strong>{stage}</strong>
                  <span className="stage-state">
                    {completed
                      ? "Complete"
                      : active
                        ? failed
                          ? "Failed · retry available"
                          : status === "running"
                            ? "In progress"
                            : "Paused"
                        : "Waiting"}
                  </span>
                  {completed && <small>{((i % 4) + 1) * 0.4}s</small>}
                </button>
              );
            })}
          </div>
        </section>
        <aside className="build-insights">
          <section className="panel">
            <div className="section-title">
              <h2>What's happening</h2>
              <span className="live-label">
                <span />
                {status === "running" ? "Live demo" : "Saved state"}
              </span>
            </div>
            <div className="event-line">
              <span className="event-dot" />
              <div>
                <strong>
                  {done
                    ? "Artifacts packaged"
                    : failed
                      ? "A repair is available"
                      : buildStages[current]}
                </strong>
                <p>
                  {done
                    ? "Sample source and attribution are ready."
                    : failed
                      ? "Retry continues from this stage, preserving earlier work."
                      : "Shared contracts keep the modules connected."}
                </p>
                <small>Sample build event</small>
              </div>
            </div>
            <div className="event-line">
              <span className="event-dot" />
              <div>
                <strong>Source attribution recorded</strong>
                <p>Every reused file keeps its origin and license.</p>
                <small>Earlier in this sample build</small>
              </div>
            </div>
            <Button
              variant="quiet"
              icon={Code2}
              onClick={() => setShowLog(!showLog)}
            >
              {showLog ? "Hide stage output" : "View stage output"}
              <ChevronDown size={14} />
            </Button>
            {showLog && (
              <pre className="build-log">{`[demo] ${buildStages[selectedStage ?? current]}\n${failed ? "[error] User identifier differs: uid → id\n[repair] Canonical adapter available\n[action] Retry failed stage to continue" : "[ok] Approved blueprint loaded\n[ok] Canonical contracts available\n[info] Illustrative output; no commands executed"}`}</pre>
            )}
          </section>
          <div className="safety-note">
            <ShieldCheck size={20} />
            <h3>Built with boundaries.</h3>
            <p>
              Real Reforge builds isolate dependency fetching and execution.
              This preview simulates those stages.
            </p>
          </div>
          <details className="feedback-states">
            <summary>
              Try the feedback states <ChevronDown size={14} />
            </summary>
            <p>Explore recovery and completion in this prototype.</p>
            <Button
              variant="secondary"
              icon={CircleAlert}
              onClick={() => {
                setBuildStage(12);
                setBuildStatus("failed");
                notify(
                  "Showing a sample integration failure. Retry is available.",
                  "error",
                );
              }}
            >
              Show a failed stage
            </Button>
            <Button
              variant="secondary"
              icon={Check}
              onClick={() => {
                setBuildStage(16);
                setBuildStatus("completed");
                notify("Showing the completed build state.");
              }}
            >
              Show completion
            </Button>
            <Button
              variant="quiet"
              icon={Clock3}
              onClick={() => {
                setApproved(true);
                setBuildStage(0);
                setBuildStatus("running");
                notify("Demo build restarted from the beginning.");
              }}
            >
              Replay from the beginning
            </Button>
          </details>
        </aside>
      </div>
      <ConfirmDialog
        open={cancelOpen}
        title="Cancel this demo build?"
        onClose={() => setCancelOpen(false)}
        onConfirm={() => {
          setBuildStatus("cancelled");
          notify("Demo build cancelled. You can start again at any time.");
        }}
        confirmLabel="Cancel demo build"
      >
        <p>
          Completed stages remain visible. This affects only the illustrative
          build in this design preview.
        </p>
      </ConfirmDialog>
    </>
  );
}
