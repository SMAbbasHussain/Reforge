import Link from "next/link";
import { Ghost } from "lucide-react";

export function CovenLogo() {
  return (
    <Link href="/" className="coven-logo" aria-label="Reforge projects">
      <span className="coven-logo-mark">
        <Ghost size={24} strokeWidth={1.8} aria-hidden="true" />
      </span>
      <span>
        reforge<span className="coven-logo-period">.</span>
      </span>
    </Link>
  );
}
