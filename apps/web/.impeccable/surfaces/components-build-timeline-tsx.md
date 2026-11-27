---
version: 1
slug: "components-build-timeline-tsx"
primary_target: "components/build-timeline.tsx"
related_targets: ["components/build/build-summary.tsx","components/build/build-stage-list.tsx","components/build/build-evidence.tsx","components/build/use-build-timeline.ts","app/build.css"]
---

# Build timeline

Mode: Operate. Scope: `/projects/[id]/build`. Audience: first-time users and hackathon judges monitoring and controlling an approved build.

## Direction contract

THESIS: Make the build understandable: its recorded progress, what needs attention, and what the user can do next.

OWN-WORLD: Extend Midnight Coven with plum surfaces, bone text, ember actions, Cormorant display headings, Manrope controls, Lucide icons, and the shared horizontal project navigation.

STORY: Select a build; understand its state and real stage progress; inspect stages, validation, and artifacts; pause, resume, retry, or cancel deliberately; explore the completed result.

FIRST VIEWPORT: Shared header, project context, workflow strip, compact display heading, connection status, build selector, and a prominent progress/control panel. Below it, the sixteen-stage list sits beside validation/artifact/activity panels. On phones these stack without horizontal page overflow.

FORM: seed: none (pinned). The user chose “midnight coven” with “ion design of top navigation bar” and authorized page-by-page implementation. This screen extends the approved runnable Coven Build proposal using real API data.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Interaction constraints

Compute progress from recorded completed stages. Show actual validation values, not assumptions based on overall build status. Selected build controls artifacts, manifest, stage details, direct preview, and download URLs. Project activity is explicitly project-wide because replay events do not carry build IDs. Source customization currently opens the latest completed build; historical builds retain their own direct preview and downloads. Pending controls report requests and wait for observed state changes. Cancellation uses a confirmation dialog. EventSource has a polling fallback. Never fake a running or failure state for a screenshot.

## System inheritance

Preserve existing DESIGN.md and its sidecar. Reuse header, focus, color, typography, button, and responsive rules. The authored motion is the real completion bar, with reduced-motion support. No shipping raster assets added.
