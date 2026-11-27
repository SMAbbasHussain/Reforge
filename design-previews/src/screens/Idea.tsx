import { useState, type FormEvent } from "react";
import {
  ArrowRight,
  Check,
  ChevronDown,
  FileText,
  Lightbulb,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useDemo } from "../context";
import { Button, PageTitle, ProgressSteps } from "../components/ui";

const examples = [
  [
    "Team messenger",
    "A team messaging app with secure sign-in, direct conversations, shared channels, and file attachments.",
  ],
  [
    "Habit tracker",
    "A personal habit tracker with daily check-ins, weekly reflections, and a simple progress view.",
  ],
  [
    "File workspace",
    "A shared file workspace with sign-in, organized folders, uploads, and search.",
  ],
];
export function Idea() {
  const {
    projectName,
    setProjectName,
    idea,
    setIdea,
    navigate,
    setApproved,
    notify,
    theme,
  } = useDemo();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    if (idea.trim().length < 20) {
      setError(
        "Tell us a little more—at least 20 characters helps shape a useful plan.",
      );
      return;
    }
    setError("");
    setBusy(true);
    setTimeout(() => {
      setApproved(false);
      setBusy(false);
      navigate("blueprint");
      notify(
        "Your sample blueprint is ready to review. No code has been executed.",
      );
    }, 850);
  }
  return (
    <>
      <ProgressSteps
        current={0}
        onStep={(step) =>
          navigate(
            (["idea", "blueprint", "discovery", "build", "explorer"] as const)[
              step
            ],
          )
        }
      />
      <PageTitle
        title={
          theme === "coven"
            ? "What shall we bring to life?"
            : theme === "atelier"
              ? "Every good thing starts with an idea."
              : "Start with a spark."
        }
        description="You bring the idea. We'll help you find its shape."
      />
      <div className="idea-layout">
        <form onSubmit={submit} className="idea-form panel">
          <label>
            Give your project a name
            <input
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              placeholder="Team Messenger"
              required
              maxLength={80}
            />
          </label>
          <label>
            What would you like to make?
            <textarea
              value={idea}
              onChange={(e) => setIdea(e.target.value)}
              placeholder="An app that helps people…"
              rows={6}
              maxLength={2000}
              aria-describedby="idea-helper"
            />
          </label>
          <div className="textarea-footer">
            <span id="idea-helper">
              Who is it for? What should they be able to do?
            </span>
            <span>{idea.length}/2000</span>
          </div>
          <div className="idea-examples">
            <span>Or start with a little inspiration</span>
            <div>
              {examples.map(([name, description]) => (
                <button
                  type="button"
                  key={name}
                  onClick={() => {
                    setIdea(description);
                    setProjectName(name);
                  }}
                >
                  <Sparkles size={13} />
                  {name}
                </button>
              ))}
            </div>
          </div>
          <details className="constraints">
            <summary>
              Project preferences <ChevronDown size={15} />
            </summary>
            <div className="form-grid">
              <label>
                Primary platform
                <select defaultValue="web">
                  <option value="web">Responsive web application</option>
                  <option value="mobile">Mobile web experience</option>
                </select>
              </label>
              <label>
                Target license
                <select defaultValue="proprietary">
                  <option value="proprietary">Proprietary</option>
                  <option value="mit">MIT</option>
                  <option value="apache">Apache-2.0</option>
                </select>
              </label>
            </div>
            <p>
              These selections illustrate the planning controls; they do not
              configure a real build.
            </p>
          </details>
          {error && (
            <p className="inline-error" role="alert">
              {error}
            </p>
          )}
          <div className="form-submit">
            <span>
              <ShieldCheck size={15} />
              Planning only. Nothing runs yet.
            </span>
            <Button type="submit" icon={Sparkles} busy={busy}>
              {busy ? "Shaping your blueprint…" : "Shape my blueprint"}
              <ArrowRight size={16} />
            </Button>
          </div>
        </form>
        <aside className="idea-guide">
          <div className="guide-heading">
            <Lightbulb size={23} />
            <h2>A thought, not a technical spec.</h2>
          </div>
          <p>
            You don't need to know which framework, library, or database to use.
            Start with the people and the problem.
          </p>
          <div className="guide-step">
            <span>1</span>
            <div>
              <h3>Tell us what matters</h3>
              <p>Describe your must-have features and who they're for.</p>
            </div>
          </div>
          <div className="guide-step">
            <span>2</span>
            <div>
              <h3>Make the plan yours</h3>
              <p>Review the modules, ask questions, and adjust the scope.</p>
            </div>
          </div>
          <div className="guide-step">
            <span>3</span>
            <div>
              <h3>Give it the green light</h3>
              <p>Approve your blueprint before any build begins.</p>
            </div>
          </div>
          <div className="guide-note">
            <FileText size={17} />
            <p>
              Your next step is a clear, editable blueprint.
              <br />
              <strong>You have the final say.</strong>
            </p>
            <Check size={16} />
          </div>
        </aside>
      </div>
    </>
  );
}
