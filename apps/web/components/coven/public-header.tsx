import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { CovenLogo } from "./coven-logo";

export function PublicHeader() {
  return (
    <header className="coven-public-header">
      <CovenLogo />
      <nav aria-label="Main navigation">
        <Link href="/">
          <ArrowLeft size={15} aria-hidden="true" />
          Back to workspace
        </Link>
      </nav>
    </header>
  );
}
