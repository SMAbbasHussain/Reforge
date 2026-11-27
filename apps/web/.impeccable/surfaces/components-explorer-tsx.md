---
version: 1
slug: "components-explorer-tsx"
primary_target: "components/explorer.tsx"
related_targets: ["components/explorer/use-explorer.ts","components/explorer/preview-workspace.tsx","components/explorer/source-browser.tsx","components/explorer/build-reports.tsx","app/explorer.css"]
---

# Source explorer and customization

Mode: Operate. Scope: `/projects/[id]/explorer`. First-time users and hackathon judges inspect, customize, and export the latest completed build.

## Direction contract

THESIS: Give the finished application an understandable handoff: preview it, inspect its source and provenance, then take it with you.

OWN-WORLD: Extend the approved Midnight Coven system: plum surfaces, bone text, ember actions, serif display, Manrope controls and Lucide icons, with Ion-style top navigation.

STORY: Understand which completed build is open; preview and request an update; inspect the recorded source snapshot and review reports; download current workspace code or its runnable bundle.

FIRST VIEWPORT: Shared header and workflow; a compact display title with the source export action; three clear view controls for Preview, Source, and Reports. Preview pairs a browser frame with a customization conversation. Source pairs searchable files with a read-only code viewer. Reports use disclosures for provenance and review. Phone content stacks without page overflow.

FORM: seed: none (pinned). User chose “midnight coven” and “ion design of top navigation bar”, then authorized page-by-page implementation and now “the next screen”. Extend the approved Explorer and Preview runnable proposals, retaining the existing real preview/customization/export capabilities.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Interaction and truth

View switches use restrained reduced-motion-aware feedback. Controls report loading, success, errors and retry. Source listing and reports are build-time snapshots; customization modifies the preview workspace and downloads, not those immutable artifacts. Browser device sizing is a responsive preview, not a native emulator. Local emulator launch reports its actual backend result. No synthetic source, reports, validation success or agent responses. Preserve DESIGN.md and sidecar for this ordinary extension. No shipping rasters are required.
