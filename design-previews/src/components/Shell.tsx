import { useEffect, useRef, type ReactNode } from "react";
import { Blocks, Ghost, HelpCircle } from "lucide-react";
import { screens, themes, type Screen } from "../data";
import { useDemo } from "../context";
import { IconButton } from "./ui";

export function Logo() {
  const { theme, navigate } = useDemo();
  const Mark = theme === "coven" ? Ghost : Blocks;
  return (
    <button
      type="button"
      className="logo"
      onClick={() => navigate("projects")}
      aria-label="Reforge projects"
    >
      <span className="logo-mark">
        <Mark size={25} strokeWidth={1.8} />
      </span>
      <span>
        reforge<span className="logo-period">.</span>
      </span>
    </button>
  );
}
function NavLink({ id, label }: { id: Screen; label?: string }) {
  const { theme, screen, navigate } = useDemo();
  const item = screens.find((s) => s.id === id)!;
  const Icon = item.icon;
  const link = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (screen !== id || !link.current) return;
    const navigation = link.current.closest<HTMLElement>(".top-navigation");
    if (!navigation || navigation.scrollWidth <= navigation.clientWidth) return;
    const itemBounds = link.current.getBoundingClientRect();
    const navigationBounds = navigation.getBoundingClientRect();
    if (
      itemBounds.left < navigationBounds.left ||
      itemBounds.right > navigationBounds.right
    ) {
      navigation.scrollLeft +=
        itemBounds.left -
        navigationBounds.left -
        (navigation.clientWidth - itemBounds.width) / 2;
    }
  }, [id, screen]);
  return (
    <a
      ref={link}
      href={`#${theme}/${id}`}
      className={`nav-item ${screen === id ? "active" : ""}`}
      aria-current={screen === id ? "page" : undefined}
      onClick={(event) => {
        event.preventDefault();
        navigate(id);
      }}
    >
      <Icon size={18} strokeWidth={1.7} aria-hidden="true" />
      <span>{label || item.label}</span>
    </a>
  );
}
export function Shell({ children }: { children: ReactNode }) {
  const { theme, navigate, notify } = useDemo();
  return (
    <div className={`app-shell shell-${theme}`}>
      <div className="app-column">
        <header
          className={`app-topbar ${theme !== "atelier" ? "horizontal-header" : ""}`}
        >
          <Logo />
          {theme !== "atelier" && (
            <nav className="top-navigation" aria-label="Main navigation">
              {theme === "coven" ? (
                screens
                  .slice(0, 7)
                  .map((item) => <NavLink key={item.id} id={item.id} />)
              ) : (
                <>
                  <NavLink id="projects" />
                  <NavLink id="idea" label="Create" />
                  <NavLink id="build" />
                  <NavLink id="explorer" label="Explore" />
                </>
              )}
            </nav>
          )}
          {theme === "atelier" && (
            <div className="studio-label">
              Your workspace, thoughtfully composed.
            </div>
          )}
          <div className="topbar-tools">
            <span className="sample-label">
              <span />
              Sample workspace
            </span>
            <IconButton
              icon={HelpCircle}
              label="Prototype guide"
              onClick={() =>
                notify(
                  "Choose a theme above, then explore every screen. All actions use sample data.",
                )
              }
            />
            <button
              type="button"
              className="avatar"
              aria-label="Preview account sign-in"
              onClick={() => navigate("login")}
            >
              AH
            </button>
          </div>
        </header>
        {theme === "atelier" && (
          <nav className="atelier-tabs" aria-label="Main navigation">
            <NavLink id="projects" />
            <NavLink id="idea" label="Create an idea" />
            <NavLink id="blueprint" />
            <NavLink id="discovery" />
            <NavLink id="build" />
            <NavLink id="explorer" />
            <NavLink id="preview" />
          </nav>
        )}
        <main className="main-content" id="main-content" tabIndex={-1}>
          {children}
        </main>
        <footer className="app-footer">
          <span>Made of good ideas. Built with Reforge.</span>
          <span>
            {themes[theme].name} concept <span className="footer-dot">·</span>{" "}
            Illustrative data
          </span>
        </footer>
      </div>
    </div>
  );
}
