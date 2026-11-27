"use client";

import { useSearchParams } from "next/navigation";
import { Check, ShieldCheck } from "lucide-react";
import { CovenArt } from "@/components/coven/coven-art";
import { PublicHeader } from "@/components/coven/public-header";
import { AccountForm } from "@/components/auth/account-form";

export function LoginForm() {
  const params = useSearchParams();
  const mode = params.get("mode") === "register" ? "register" : "login";
  return (
    <div className="coven-workspace coven-auth">
      <a href="#account-main" className="coven-skip-link">
        Skip to account form
      </a>
      <PublicHeader />
      <main id="account-main" className="coven-auth-layout">
        <section
          className="coven-auth-story"
          aria-labelledby="auth-story-title"
        >
          <CovenArt />
          <h2 id="auth-story-title">
            Good ideas have a little <em>magic.</em>
          </h2>
          <p>
            Turn a spark into a blueprint.
            <br />A blueprint into something you can build on.
          </p>
          <ul>
            <li>
              <Check size={16} aria-hidden="true" />
              Review before you build
            </li>
            <li>
              <Check size={16} aria-hidden="true" />
              Know where your code comes from
            </li>
          </ul>
        </section>
        <section
          className="coven-auth-form-panel"
          aria-label={mode === "register" ? "Create an account" : "Sign in"}
        >
          <AccountForm key={mode} mode={mode} />
        </section>
      </main>
      <footer className="coven-auth-footer">
        <ShieldCheck size={15} aria-hidden="true" />
        Your projects. Your decisions. Your code.
      </footer>
    </div>
  );
}
