import { useState } from "react";
import {
  ArrowRight,
  Check,
  CheckCheck,
  CircleHelp,
  Code2,
  GitBranch,
  LockKeyhole,
  Pencil,
  ShieldCheck,
} from "lucide-react";
import { useDemo } from "../context";
import { modules } from "../data";
import { Badge, Button, PageTitle, ProgressSteps } from "../components/ui";

export function Blueprint() {
  const {
    navigate,
    projectName,
    idea,
    approved,
    setApproved,
    notify,
    startBuild,
  } = useDemo();
  const [tab, setTab] = useState("overview");
  const [busy, setBusy] = useState(false);
  const [checks, setChecks] = useState([true, true, true]);
  function approve() {
    if (checks.some((c) => !c)) {
      notify(
        "Review each requirement before approving this sample blueprint.",
        "error",
      );
      return;
    }
    setBusy(true);
    setTimeout(() => {
      setApproved(true);
      setBusy(false);
      notify(
        "Blueprint v3 approved. You can now discover components or start the demo build.",
      );
    }, 550);
  }
  return (
    <>
      <ProgressSteps
        current={1}
        onStep={(step) =>
          navigate(
            (["idea", "blueprint", "discovery", "build", "explorer"] as const)[
              step
            ],
          )
        }
      />
      <PageTitle
        title="A plan worth building."
        description={`Here's how ${projectName || "your project"} comes together. Make it yours before we begin.`}
      >
        <Badge kind={approved ? "success" : "warning"}>
          {approved ? "Approved · v3" : "Awaiting your approval · v3"}
        </Badge>
        <Button
          variant="secondary"
          icon={Pencil}
          onClick={() => navigate("idea")}
        >
          Edit idea
        </Button>
      </PageTitle>
      <div className="blueprint-layout">
        <div className="blueprint-main">
          <div className="panel blueprint-summary">
            <span className="summary-icon">
              <GitBranch size={23} />
            </span>
            <div>
              <h2>{projectName || "Team Messenger"}</h2>
              <p>{idea}</p>
              <div className="summary-tags">
                <span>Web application</span>
                <span>4 connected modules</span>
                <span>TypeScript</span>
              </div>
            </div>
          </div>
          <div
            className="content-tabs"
            role="tablist"
            aria-label="Blueprint details"
          >
            {["overview", "requirements", "json"].map((t) => (
              <button
                role="tab"
                aria-selected={tab === t}
                aria-controls="blueprint-tab"
                id={`tab-${t}`}
                key={t}
                type="button"
                onClick={() => setTab(t)}
              >
                {t === "overview"
                  ? "Module overview"
                  : t === "requirements"
                    ? "Requirements"
                    : "Blueprint JSON"}
                {t === "json" && <Code2 size={14} />}
              </button>
            ))}
          </div>
          <section
            role="tabpanel"
            id="blueprint-tab"
            aria-labelledby={`tab-${tab}`}
          >
            {tab === "overview" ? (
              <>
                <div className="module-diagram">
                  <div className="diagram-label">
                    One application. Connected by shared contracts.
                  </div>
                  <div className="diagram-nodes">
                    {modules.map((m, i) => (
                      <div className={`diagram-node diagram-${i}`} key={m.name}>
                        <m.icon size={21} />
                        <span>{m.name}</span>
                        <small>{m.symbol}</small>
                      </div>
                    ))}
                  </div>
                  <svg
                    className="diagram-wires"
                    viewBox="0 0 600 200"
                    preserveAspectRatio="none"
                    aria-hidden="true"
                  >
                    <path d="M120 63H480M120 63V147H480M300 63V147M480 63V147" />
                  </svg>
                </div>
                <div className="module-list">
                  {modules.map((m, i) => (
                    <div className="module-row" key={m.name}>
                      <span className="module-row-icon">
                        <m.icon size={20} />
                      </span>
                      <div>
                        <h3>{m.name}</h3>
                        <p>{m.description}</p>
                      </div>
                      <span className="module-strategy">{m.strategy}</span>
                      <span className="module-number">0{i + 1}</span>
                    </div>
                  ))}
                </div>
              </>
            ) : tab === "requirements" ? (
              <div className="panel requirement-list">
                <h2>What the first version should do</h2>
                {[
                  "People can sign in and keep a secure session.",
                  "People can start conversations and share messages.",
                  "People can attach a file to a conversation.",
                ].map((text, i) => (
                  <label className="check-row" key={text}>
                    <input
                      type="checkbox"
                      checked={checks[i]}
                      onChange={(e) =>
                        setChecks(
                          checks.map((value, j) =>
                            j === i ? e.target.checked : value,
                          ),
                        )
                      }
                    />
                    <span>
                      <strong>{text}</strong>
                      <small>Must have · Functional requirement</small>
                    </span>
                  </label>
                ))}
                <p className="muted">
                  Uncheck a requirement to try the approval feedback state.
                </p>
              </div>
            ) : (
              <pre className="code-block">
                {JSON.stringify(
                  {
                    project: projectName,
                    version: 3,
                    target: "web",
                    requirements: [
                      "authentication",
                      "conversations",
                      "file-attachments",
                    ],
                    modules: modules.map((m) => ({
                      name: m.name,
                      strategy: m.strategy,
                    })),
                    status: approved ? "approved" : "awaiting_approval",
                    sample: true,
                  },
                  null,
                  2,
                )}
              </pre>
            )}
          </section>
        </div>
        <aside className="blueprint-aside">
          <section className="approval-panel">
            <span className="approval-symbol">
              {approved ? <CheckCheck size={25} /> : <LockKeyhole size={25} />}
            </span>
            <h2>
              {approved
                ? "You gave it the green light."
                : "Your idea. Your call."}
            </h2>
            <p>
              {approved
                ? "This version is approved. Changes to the plan will need a fresh review."
                : "Take a moment to review the plan. Nothing is cloned or executed until you approve."}
            </p>
            <ul>
              <li>
                <Check size={14} />
                Requirements captured
              </li>
              <li>
                <Check size={14} />
                Module boundaries defined
              </li>
              <li>
                <Check size={14} />
                Target architecture selected
              </li>
            </ul>
            {approved ? (
              <>
                <Button icon={ArrowRight} onClick={() => navigate("discovery")}>
                  Find components
                </Button>
                <Button variant="secondary" onClick={startBuild}>
                  Start demo build
                </Button>
              </>
            ) : (
              <Button icon={ShieldCheck} busy={busy} onClick={approve}>
                {busy ? "Recording approval…" : "Approve blueprint"}
              </Button>
            )}
            <button
              className="text-link"
              type="button"
              onClick={() => {
                setApproved(false);
                navigate("idea");
                notify(
                  "You can revise the idea. A new plan will need your approval.",
                );
              }}
            >
              I'd like to change something <ArrowRight size={13} />
            </button>
          </section>
          <section className="architecture-summary">
            <h3>The building blocks</h3>
            <dl>
              <div>
                <dt>Runtime</dt>
                <dd>Node.js · TypeScript</dd>
              </div>
              <div>
                <dt>Application</dt>
                <dd>Next.js App Router</dd>
              </div>
              <div>
                <dt>Data layer</dt>
                <dd>PostgreSQL · Drizzle</dd>
              </div>
              <div>
                <dt>License target</dt>
                <dd>Proprietary</dd>
              </div>
            </dl>
          </section>
          <details className="question-note">
            <summary>
              <CircleHelp size={16} />
              One question to settle
            </summary>
            <p>
              Should the first version support group channels as well as direct
              messages?
            </p>
            <Button
              variant="quiet"
              onClick={() =>
                notify("Group channels included in the sample planning notes.")
              }
            >
              Include group channels
            </Button>
          </details>
        </aside>
      </div>
    </>
  );
}
