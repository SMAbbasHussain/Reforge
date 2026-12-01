"use client";

import Link from "next/link";
import { useEffect, useRef, type ReactNode } from "react";
import {
  ChevronDown,
  CircleHelp,
  FolderKanban,
  KeyRound,
  LoaderCircle,
  LogOut,
  Plus,
  ShieldCheck,
} from "lucide-react";
import type { User } from "@/lib/api";
import { HapticsPreference } from "@/components/feedback/haptics-preference";
import { CovenLogo } from "./coven-logo";

type CovenHeaderProps = {
  user: User | null;
  onCreate?: () => void;
  createOpen?: boolean;
  navigation?: ReactNode;
  onSignOut: () => void;
  signingOut: boolean;
};

export function CovenHeader({
  user,
  onCreate,
  createOpen,
  onSignOut,
  signingOut,
  navigation,
}: CovenHeaderProps) {
  const tools = useRef<HTMLDivElement>(null);
  const mainNavigation = useRef<HTMLElement>(null);
  useEffect(() => {
    const nav = mainNavigation.current;
    const activeLink = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    if (nav && activeLink) {
      const linkBounds = activeLink.getBoundingClientRect();
      const navBounds = nav.getBoundingClientRect();
      if (
        linkBounds.left < navBounds.left ||
        linkBounds.right > navBounds.right
      ) {
        nav.scrollLeft += linkBounds.left - navBounds.left - 12;
      }
    }
  }, [navigation]);
  useEffect(() => {
    function dismiss(event: PointerEvent | KeyboardEvent) {
      const opened =
        tools.current?.querySelector<HTMLDetailsElement>("details[open]");
      if (!opened) return;
      if (event instanceof KeyboardEvent && event.key === "Escape") {
        opened.open = false;
        opened.querySelector("summary")?.focus();
      } else if (
        event instanceof PointerEvent &&
        !tools.current?.contains(event.target as Node)
      ) {
        opened.open = false;
      }
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", dismiss);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", dismiss);
    };
  }, []);
  const name = user?.display_name || user?.email || "Your account";
  const initials = name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
  return (
    <header className="coven-header">
      <div className="coven-header-inner">
        <CovenLogo />
        <nav
          className="coven-navigation"
          aria-label="Main navigation"
          ref={mainNavigation}
        >
          {navigation ?? (
            <>
              <Link href="/" aria-current="page" className="is-current">
                <FolderKanban size={17} aria-hidden="true" />
                Projects
              </Link>
              <button
                type="button"
                onClick={onCreate}
                aria-expanded={createOpen}
                aria-controls="new-project"
              >
                <Plus size={17} aria-hidden="true" />
                New project
              </button>
            </>
          )}
        </nav>
        <div className="coven-header-tools" ref={tools}>
          <details className="coven-help" name="workspace-menu">
            <summary aria-label="How Reforge works" title="How Reforge works">
              <CircleHelp size={20} aria-hidden="true" />
            </summary>
            <div className="coven-popover">
              <h2>A clear path from idea to app.</h2>
              <ol>
                <li>Describe your idea.</li>
                <li>Review and approve the blueprint.</li>
                <li>Follow discovery and the build.</li>
                <li>Inspect, customize, and download.</li>
              </ol>
              <p>
                <ShieldCheck size={15} aria-hidden="true" />
                Every build starts with your approval.
              </p>
            </div>
          </details>
          {user && (
            <details className="coven-account" name="workspace-menu">
              <summary aria-label={`Account: ${name}`}>
                <span className="coven-avatar">{initials}</span>
                <span className="coven-account-name">{name}</span>
                <ChevronDown size={13} aria-hidden="true" />
              </summary>
              <div className="coven-popover">
                <strong>{name}</strong>
                <p className="coven-account-email">{user.email}</p>
                <Link href="/settings/providers" className="coven-account-key-link">
                  <KeyRound size={16} aria-hidden="true" />
                  Provider keys
                </Link>
                <HapticsPreference />
                <button
                  type="button"
                  onClick={onSignOut}
                  disabled={signingOut}
                  aria-busy={signingOut}
                >
                  {signingOut ? (
                    <LoaderCircle
                      size={16}
                      className="coven-spin"
                      aria-hidden="true"
                    />
                  ) : (
                    <LogOut size={16} aria-hidden="true" />
                  )}
                  {signingOut ? "Signing out…" : "Sign out"}
                </button>
              </div>
            </details>
          )}
        </div>
      </div>
    </header>
  );
}
