import { useEffect, useRef, useState } from "react";
import {
  AnimatePresence,
  MotionConfig,
  motion,
  useReducedMotion,
} from "motion/react";
import { Bookmark, Check, ChevronDown, Palette, X } from "lucide-react";
import { Demo, type BuildStatus } from "./context";
import { readLocation, screens, themes, type Screen, type Theme } from "./data";
import { Shell } from "./components/Shell";
import { Dashboard } from "./screens/Dashboard";
import { Auth } from "./screens/Auth";
import { Idea } from "./screens/Idea";
import { Blueprint } from "./screens/Blueprint";
import { Discovery } from "./screens/Discovery";
import { Build } from "./screens/Build";
import { Explorer } from "./screens/Explorer";
import { Preview } from "./screens/Preview";

export function App() {
  const [route, setRoute] = useState(readLocation);
  const [projectName, setProjectName] = useState("Team Messenger");
  const [idea, setIdea] = useState(
    "A team messaging app with secure sign-in, direct conversations, shared channels, and file attachments.",
  );
  const [approved, setApproved] = useState(false);
  const [buildStage, setBuildStage] = useState(10);
  const [buildStatus, setBuildStatus] = useState<BuildStatus>("paused");
  const [toast, setToast] = useState<{
    message: string;
    kind: "success" | "error";
  } | null>(null);
  const [shortlist, setShortlist] = useState<Theme | null>(() => {
    const value = localStorage.getItem("reforge-design-shortlist");
    return value && value in themes ? (value as Theme) : null;
  });
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const systemReducedMotion = useReducedMotion();
  const captureMode = new URLSearchParams(location.search).has("capture");
  const reduced = systemReducedMotion || captureMode;
  const { theme, screen } = route;
  useEffect(() => {
    const update = () => {
      setRoute(readLocation());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", update);
    return () => {
      window.removeEventListener("hashchange", update);
      clearTimeout(timer.current);
    };
  }, []);
  useEffect(() => {
    document.title = `Reforge · ${themes[theme].name} · ${screens.find((s) => s.id === screen)?.label}`;
  }, [theme, screen]);
  useEffect(() => {
    if (buildStatus !== "running") return;
    const interval = setInterval(
      () => setBuildStage((stage) => Math.min(stage + 1, 16)),
      1200,
    );
    return () => clearInterval(interval);
  }, [buildStatus]);
  useEffect(() => {
    if (buildStage === 16 && buildStatus === "running") {
      setBuildStatus("completed");
      notify("Demo build complete. Your preview and sample exports are ready.");
    }
  }, [buildStage, buildStatus]);
  function navigate(nextScreen: Screen, nextTheme = theme) {
    location.hash = `${nextTheme}/${nextScreen}`;
  }
  function notify(message: string, kind: "success" | "error" = "success") {
    clearTimeout(timer.current);
    setToast({ message, kind });
    timer.current = setTimeout(() => setToast(null), 5500);
  }
  function startBuild() {
    if (!approved) {
      notify(
        "Review and approve your blueprint before starting a demo build.",
        "error",
      );
      navigate("blueprint");
      return;
    }
    setBuildStage(0);
    setBuildStatus("running");
    navigate("build");
    notify("Demo build started. Follow each stage as it completes.");
  }
  function saveShortlist() {
    setShortlist(theme);
    localStorage.setItem("reforge-design-shortlist", theme);
    notify(
      `${themes[theme].name} shortlisted. This saves your preference only; the existing app is unchanged.`,
    );
  }
  const pages = {
    projects: <Dashboard />,
    idea: <Idea />,
    blueprint: <Blueprint />,
    discovery: <Discovery />,
    build: <Build />,
    explorer: <Explorer />,
    preview: <Preview />,
    login: <Auth />,
    register: <Auth register />,
  };
  return (
    <MotionConfig reducedMotion="user">
      <Demo.Provider
        value={{
          theme,
          screen,
          navigate,
          notify,
          projectName,
          setProjectName,
          idea,
          setIdea,
          approved,
          setApproved,
          buildStage,
          setBuildStage,
          buildStatus,
          setBuildStatus,
          startBuild,
        }}
      >
        <div data-theme={theme} className="design-app">
          <a
            className="skip-link"
            href="#main-content"
            onClick={(event) => {
              event.preventDefault();
              document.getElementById("main-content")?.focus();
            }}
          >
            Skip to content
          </a>
          <div className="study-toolbar">
            <div className="study-brand">
              <Palette size={19} />
              <span>
                Reforge <strong>Design studies</strong>
              </span>
            </div>
            <div
              className="concept-options"
              role="group"
              aria-label="Design theme"
            >
              {(Object.keys(themes) as Theme[]).map((id, index) => (
                <button
                  type="button"
                  aria-pressed={id === theme}
                  key={id}
                  className={id === theme ? "selected" : ""}
                  onClick={() => navigate(screen, id)}
                >
                  <span className={`concept-swatch swatch-${id}`} />
                  <span>
                    <span className="concept-number">{index + 1}.</span>{" "}
                    {themes[id].name}
                  </span>
                </button>
              ))}
            </div>
            <div className="study-controls">
              <label className="screen-select">
                <span className="sr-only">Preview screen</span>
                <select
                  value={screen}
                  onChange={(event) => navigate(event.target.value as Screen)}
                >
                  {screens.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
                <ChevronDown size={14} />
              </label>
              <button
                className="shortlist-button"
                type="button"
                onClick={saveShortlist}
                aria-pressed={shortlist === theme}
              >
                <Bookmark size={15} />
                <span>{shortlist === theme ? "Shortlisted" : "Shortlist"}</span>
              </button>
            </div>
          </div>
          <div className="prototype-note">
            <span>Interactive design preview</span>
            <span>
              All projects, builds, and results are illustrative. Your existing
              app is unchanged.
            </span>
          </div>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={`${theme}-${screen}`}
              initial={reduced ? false : { opacity: 0.85, y: 5 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduced ? undefined : { opacity: 0.9 }}
              transition={{
                duration: reduced ? 0 : 0.16,
                ease: [0.16, 1, 0.3, 1],
              }}
            >
              {screen === "login" || screen === "register" ? (
                pages[screen]
              ) : (
                <Shell>{pages[screen]}</Shell>
              )}
            </motion.div>
          </AnimatePresence>
          <AnimatePresence>
            {toast && (
              <motion.div
                className={`toast ${toast.kind}`}
                role={toast.kind === "error" ? "alert" : "status"}
                initial={{ y: reduced ? 0 : 15, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                exit={{ opacity: 0 }}
              >
                <span className="toast-icon">
                  {toast.kind === "success" ? (
                    <Check size={17} />
                  ) : (
                    <X size={17} />
                  )}
                </span>
                <p>{toast.message}</p>
                <button
                  type="button"
                  onClick={() => setToast(null)}
                  aria-label="Dismiss notification"
                >
                  <X size={16} />
                </button>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </Demo.Provider>
    </MotionConfig>
  );
}
