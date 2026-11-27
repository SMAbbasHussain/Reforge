---
version: 1
slug: "components-planning-workspace-tsx"
primary_target: "components/planning-workspace.tsx"
related_targets: ["components/planning/idea-intake.tsx","components/planning/blueprint-review.tsx","components/planning/candidate-discovery.tsx","components/planning/approval-panel.tsx","app/planning.css"]
---

# Planning workspace

Mode: Operate. Scope: `/projects/[id]` idea intake, blueprint review, and the existing discovery/approval controls. Audience: first-time users and hackathon judges.

## Direction contract

THESIS: Turn an idea into a plan the user can understand and explicitly approve. Break the existing long technical page into navigable work areas while preserving its actions.

OWN-WORLD: Inherit the approved Midnight Coven plum, bone, ember, serif display, Manrope controls, Lucide icons, and horizontal header from the dashboard. Reuse the existing tokens.

STORY: Describe the idea, review real requirements and modules, inspect technical details on demand, approve the exact version, discover components, then choose to build.

FIRST VIEWPORT: Horizontal navigation, project context, five-step workflow, compact display title, and a large idea form beside a plain-language guide. Put the primary generation action at the form's end. Blueprint review uses content tabs with the decision panel alongside on desktop and below on phones.

FORM: seed: none (pinned). User: “i like the midnight coven theme” and “i like the ion design of top navigation bar ... while keeping the theme as we already have of midnight coven”; user then approved and requested page-by-page implementation. The approved runnable prototype contains the idea and blueprint compositions.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Behavior and verification

Use actual API data and approval records. No pretend provider, platform, or license controls. Keep generation, JSON versioning, approval/rejection, discovery evidence, approval history, additional gates, and build handoff. URL views support direct entry. Preserve typed edits during refresh and failed requests. Disable duplicate submissions and show pending, success, error, and retry feedback. Browser checks use the local fake provider and fixture repositories; those are backend test data, not live AI results.

## System inheritance

The existing `apps/web/DESIGN.md` and its sidecar remain the visual authority. This is an extension of the approved system, not a new identity. No production raster assets were added.
