---
version: 1
slug: "components-login-form-tsx"
primary_target: "components/login-form.tsx"
related_targets: ["components/auth/account-form.tsx","components/coven/public-header.tsx","app/auth.css","app/not-found.tsx"]
---

# Sign-in, registration, and missing-page recovery

Mode: Operate. Scope: `/login`, `/login?mode=register`, and the application's 404 page. Audience: first-time users and returning users opening their project workspace.

## Direction contract

THESIS: Make entering Reforge clear and welcoming, with direct recovery from input errors and missing addresses.

OWN-WORLD: Inherit Midnight Coven's plum, bone, and ember palette, existing moon/ghost brand art, serif headings, Manrope controls, and Lucide icon language. No sidebar.

STORY: Understand that Reforge turns ideas into reviewed builds; sign in or create an account; receive accurate validation and submission feedback; arrive at projects. Missing-page visitors get a direct route back.

FIRST VIEWPORT: A slim horizontal public header, with a brand story and existing arch artwork opposite a focused form. Labels precede fields, password visibility stays beside its field, the primary action spans the form, and mode switching sits below. On phones the form comes first and decorative art recedes. The 404 is a compact centered recovery surface in the same shell.

FORM: seed: none (pinned). User chose “midnight coven” and the “ion design of top navigation bar”, approved page-by-page implementation, and now requested “the next remaining screens”. Extend the approved runnable Auth proposal and existing system; no new identity or concept tournament.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Truth and behavior

Use existing login/register/session endpoints. Registration name remains optional; passwords require 10–200 characters per the API. Do not invent password reset or social sign-in capabilities. Associate inline validation with fields, announce/focus server errors, prevent duplicate submissions, keep busy feedback through navigation, and allow password reveal without submitting. Mode URLs are shareable. Preserve DESIGN.md/sidecar. Reuse existing reduced-motion-aware brand art; no new shipping rasters. Remove the obsolete legacy frame once all routes own their Coven shell.
