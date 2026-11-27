import { useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Eye,
  EyeOff,
  LockKeyhole,
  ShieldCheck,
} from "lucide-react";
import { useDemo } from "../context";
import { Logo } from "../components/Shell";
import { BrandArt } from "../components/BrandArt";
import { Button } from "../components/ui";

export function Auth({ register = false }: { register?: boolean }) {
  const { theme, navigate, notify } = useDemo();
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (String(form.get("password")).length < 10) {
      setError("Use at least 10 characters for your password, then try again.");
      return;
    }
    setError("");
    setBusy(true);
    setTimeout(() => {
      setBusy(false);
      notify(
        register
          ? "Registration preview complete. No real account was created."
          : "Sign-in preview complete. Welcome to the sample workspace.",
      );
      navigate("projects");
    }, 650);
  }
  return (
    <main className={`auth-page auth-${theme}`} id="main-content" tabIndex={-1}>
      <div className="auth-top">
        <Logo />
        <button
          className="text-link"
          type="button"
          onClick={() => navigate("projects")}
        >
          <ArrowLeft size={15} />
          Back to workspace
        </button>
      </div>
      <div className="auth-layout">
        <section className="auth-story">
          <BrandArt theme={theme} />
          <h1>
            {theme === "coven" ? (
              <>
                Good ideas
                <br />
                have a little <em>magic.</em>
              </>
            ) : theme === "ion" ? (
              <>
                Your spark.
                <br />
                <span>Our starting point.</span>
              </>
            ) : (
              <>
                Something good
                <br />
                starts <em>with you.</em>
              </>
            )}
          </h1>
          <p>
            Turn a thought into a blueprint.
            <br />A blueprint into something you can build on.
          </p>
          <div className="auth-proof">
            <span>
              <Check size={15} />
              Review before you build
            </span>
            <span>
              <Check size={15} />
              Know where your code comes from
            </span>
          </div>
        </section>
        <section className="auth-form-panel">
          <div className="auth-form-inner">
            <span className="auth-welcome-icon">
              <LockKeyhole size={22} />
            </span>
            <h2>
              {register ? "Your next chapter starts here." : "Welcome back."}
            </h2>
            <p>
              {register
                ? "Make a little space for your big ideas."
                : "Your ideas are right where you left them."}
            </p>
            <form onSubmit={submit} className="auth-form">
              {register && (
                <label>
                  Your name
                  <input
                    name="name"
                    autoComplete="name"
                    placeholder="Alex Harper"
                    required
                  />
                </label>
              )}
              <label>
                Email address
                <input
                  type="email"
                  name="email"
                  autoComplete="email"
                  placeholder="you@example.com"
                  required
                />
              </label>
              <label>
                Password
                <span className="password-field">
                  <input
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete={
                      register ? "new-password" : "current-password"
                    }
                    placeholder="At least 10 characters"
                    required
                    aria-describedby={error ? "auth-error" : "password-note"}
                  />
                  <button
                    type="button"
                    aria-label={
                      showPassword ? "Hide password" : "Show password"
                    }
                    onClick={() => setShowPassword(!showPassword)}
                  >
                    {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </span>
              </label>
              <small id="password-note">
                Design preview only. Please use made-up credentials.
              </small>
              {!register && (
                <button
                  className="text-link forgot-password"
                  type="button"
                  onClick={() =>
                    notify(
                      "Password recovery preview: a reset link would be sent to your email.",
                    )
                  }
                >
                  Forgot your password?
                </button>
              )}
              {error && (
                <p className="inline-error" role="alert" id="auth-error">
                  {error}
                </p>
              )}
              <Button type="submit" busy={busy}>
                {busy
                  ? "Opening your workspace…"
                  : register
                    ? "Create your account"
                    : "Sign in to your workspace"}
                <ArrowRight size={16} />
              </Button>
            </form>
            <p className="auth-switch">
              {register ? "Already have a workspace?" : "New around here?"}{" "}
              <button
                className="text-link"
                type="button"
                onClick={() => navigate(register ? "login" : "register")}
              >
                {register ? "Sign in" : "Create an account"}
              </button>
            </p>
            <div className="auth-safety">
              <ShieldCheck size={15} />
              Your projects. Your decisions. Your code.
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
