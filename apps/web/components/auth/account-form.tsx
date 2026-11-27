"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  ArrowRight,
  CircleAlert,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";

type Field = "email" | "password" | "display_name";
type Errors = Partial<Record<Field, string>>;

export function AccountForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const register = mode === "register";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [success, setSuccess] = useState(false);
  const feedback = useRef<HTMLDivElement>(null);
  const locked = useRef(false);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  useEffect(() => {
    if (error) feedback.current?.focus();
  }, [error]);
  function clear(field: Field) {
    setErrors((previous) => ({ ...previous, [field]: undefined }));
    setError("");
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (locked.current) return;
    const form = event.currentTarget;
    const nextErrors: Errors = {};
    const emailInput = form.elements.namedItem("email") as HTMLInputElement;
    if (!email.trim()) nextErrors.email = "Enter your email address.";
    else if (!emailInput.validity.valid)
      nextErrors.email =
        "Enter a valid email address, such as you@example.com.";
    if (!password) nextErrors.password = "Enter your password.";
    else if (register && password.length < 10)
      nextErrors.password = "Use at least 10 characters for your password.";
    else if (register && password.length > 200)
      nextErrors.password =
        "Use no more than 200 characters for your password.";
    if (register && displayName.length > 200)
      nextErrors.display_name =
        "Use no more than 200 characters for your name.";
    setErrors(nextErrors);
    setError("");
    const invalid = (Object.keys(nextErrors) as Field[])[0];
    if (invalid) {
      (form.elements.namedItem(invalid) as HTMLInputElement)?.focus();
      return;
    }
    locked.current = true;
    setBusy(true);
    try {
      if (register)
        await api.register(email.trim(), password, displayName.trim());
      else await api.login(email.trim(), password);
      if (!active.current) return;
      setSuccess(true);
      router.replace("/");
      router.refresh();
    } catch (caught) {
      if (!active.current) return;
      setError(
        caught instanceof ApiError
          ? caught.status === 401 &&
            caught.message === "invalid email or password"
            ? "That email and password don’t match. Check your details and try again."
            : caught.status === 409 && register
              ? "An account with this email already exists. Sign in to your workspace instead."
              : caught.message ||
                "Reforge couldn’t complete your request. Please try again."
          : "Could not reach Reforge. Check your connection and try again.",
      );
      locked.current = false;
      setBusy(false);
    }
  }
  return (
    <div className="coven-account-form">
      <span className="coven-auth-lock">
        <LockKeyhole size={21} aria-hidden="true" />
      </span>
      <h1>{register ? "Your next chapter starts here." : "Welcome back."}</h1>
      <p className="coven-auth-intro">
        {register
          ? "Make a little space for your big ideas."
          : "Your ideas are right where you left them."}
      </p>
      <form
        noValidate
        onSubmit={(event) => void submit(event)}
        aria-busy={busy}
      >
        {register && (
          <div className="coven-auth-field">
            <label htmlFor="display_name">
              Your name <span>(optional)</span>
            </label>
            <input
              id="display_name"
              name="display_name"
              autoComplete="name"
              maxLength={200}
              placeholder="How should we call you?"
              value={displayName}
              onChange={(event) => {
                setDisplayName(event.target.value);
                clear("display_name");
              }}
              disabled={busy}
              aria-invalid={!!errors.display_name}
              aria-describedby={errors.display_name ? "name-error" : undefined}
            />
            {errors.display_name && (
              <p
                className="coven-auth-field-error"
                id="name-error"
                role="alert"
              >
                {errors.display_name}
              </p>
            )}
          </div>
        )}
        <div className="coven-auth-field">
          <label htmlFor="email">Email address</label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete={register ? "email" : "username"}
            autoCapitalize="none"
            spellCheck={false}
            placeholder="you@example.com"
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              clear("email");
            }}
            disabled={busy}
            required
            aria-invalid={!!errors.email}
            aria-describedby={errors.email ? "email-error" : undefined}
          />
          {errors.email && (
            <p className="coven-auth-field-error" id="email-error" role="alert">
              {errors.email}
            </p>
          )}
        </div>
        <div className="coven-auth-field">
          <label htmlFor="password">Password</label>
          <div className="coven-auth-password">
            <input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete={register ? "new-password" : "current-password"}
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
                clear("password");
              }}
              onKeyUp={(event) =>
                setCapsLock(event.getModifierState("CapsLock"))
              }
              onKeyDown={(event) =>
                setCapsLock(event.getModifierState("CapsLock"))
              }
              onBlur={() => setCapsLock(false)}
              disabled={busy}
              required
              minLength={register ? 10 : undefined}
              maxLength={register ? 200 : undefined}
              aria-invalid={!!errors.password}
              aria-describedby={
                [
                  register ? "password-note" : "",
                  errors.password ? "password-error" : "",
                  capsLock ? "caps-lock-note" : "",
                ]
                  .filter(Boolean)
                  .join(" ") || undefined
              }
            />
            <button
              type="button"
              disabled={busy}
              aria-label={showPassword ? "Hide password" : "Show password"}
              aria-pressed={showPassword}
              onClick={() => setShowPassword((value) => !value)}
            >
              {showPassword ? (
                <EyeOff size={18} aria-hidden="true" />
              ) : (
                <Eye size={18} aria-hidden="true" />
              )}
            </button>
          </div>
          {register && (
            <p id="password-note" className="coven-auth-field-note">
              Use 10–200 characters. Spaces and passphrases are welcome.
            </p>
          )}
          {capsLock && (
            <p
              id="caps-lock-note"
              className="coven-auth-field-note"
              role="status"
            >
              Caps Lock is on.
            </p>
          )}
          {errors.password && (
            <p
              className="coven-auth-field-error"
              id="password-error"
              role="alert"
            >
              {errors.password}
            </p>
          )}
        </div>
        {error && (
          <div
            className="coven-auth-error"
            role="alert"
            tabIndex={-1}
            ref={feedback}
          >
            <CircleAlert size={18} aria-hidden="true" />
            <p>{error}</p>
          </div>
        )}
        <button
          type="submit"
          className="coven-button coven-auth-submit"
          disabled={busy}
        >
          {busy ? (
            <LoaderCircle size={17} className="coven-spin" aria-hidden="true" />
          ) : null}
          {busy
            ? success
              ? "Opening your projects…"
              : register
                ? "Creating your account…"
                : "Signing you in…"
            : register
              ? "Create your account"
              : "Sign in to your workspace"}
          {!busy && <ArrowRight size={16} aria-hidden="true" />}
        </button>
        <p role="status" className="coven-auth-submit-status">
          {busy
            ? success
              ? register
                ? "Account created. Opening your projects."
                : "Signed in. Opening your projects."
              : register
                ? "Creating your account. Please wait."
                : "Checking your details. Please wait."
            : ""}
        </p>
      </form>
      <p className="coven-auth-switch">
        {register ? "Already have an account?" : "New to Reforge?"}{" "}
        <Link
          href={register ? "/login" : "/login?mode=register"}
          aria-disabled={busy}
          tabIndex={busy ? -1 : undefined}
          onClick={(event) => {
            if (locked.current) event.preventDefault();
          }}
        >
          {register ? "Sign in" : "Create an account"}
          <ArrowRight size={13} aria-hidden="true" />
        </Link>
      </p>
      <p className="coven-auth-account-note">
        Projects, approvals, and build history stay with your account.
      </p>
    </div>
  );
}
