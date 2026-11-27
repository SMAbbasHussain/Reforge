import Link from "next/link";
import { ArrowRight, Ghost } from "lucide-react";
import { PublicHeader } from "@/components/coven/public-header";

export default function NotFound() {
  return (
    <div className="coven-workspace coven-auth">
      <a href="#missing-main" className="coven-skip-link">
        Skip to page recovery
      </a>
      <PublicHeader />
      <main id="missing-main" className="coven-missing">
        <Ghost size={42} strokeWidth={1.3} aria-hidden="true" />
        <h1>This page slipped into the shadows.</h1>
        <p>
          The address may have changed, or the page may no longer exist. Head
          back to your projects to find your way.
        </p>
        <Link className="coven-button" href="/">
          Back to projects
          <ArrowRight size={16} aria-hidden="true" />
        </Link>
        <Link className="coven-text-button" href="/login">
          Sign in to your workspace
        </Link>
        <small>Error 404 · Page not found</small>
      </main>
    </div>
  );
}
