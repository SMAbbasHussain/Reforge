# Reforge design studies

Three independent, interactive React proposals. These files do not replace or import the existing Next.js application.

## Open the previews

Run `npm ci` and `npm run dev` from this folder. The local preview listens at `http://127.0.0.1:4175`.

- Midnight Coven: `/#coven/projects`
- Ion: `/#ion/projects`
- Atelier: `/#atelier/projects`

The theme selector preserves the screen being compared. The screen selector reaches all nine views: sign-in, registration, projects, idea intake, blueprint, discovery, build, source/export, and app preview. Desktop and mobile app previews are inside the preview screen.

## Scope and behavior

- React, TypeScript, Lucide React, Motion, and locally bundled fonts.
- Shared workflow components and semantic theme tokens, with distinct shells and dashboard compositions.
- Local prototype behavior: filters, form feedback, blueprint approval, staged build progress, pause/resume/cancel, failure/retry, file inspection, source ZIP/manifest samples, and agent-edit demonstrations.
- Preview edit commands: `mint`, `green`, `search`, and `reset`. Unsupported requests explain the prototype's limits.
- No real login, provider calls, repository search, code execution, messages, or production exports.
- Shortlisting stores only a local preference. It does not approve production changes.

## Verification

`npm run build` runs TypeScript checks and creates the production bundle. Visual review captures and viewport checks live outside this app under `../.impeccable/review/design-previews/`.

## Implementation boundaries

`src/screens/` contains the nine views. `src/components/` contains shared controls, shell variations, and geometric brand artwork. `src/context.tsx` defines the local workflow interface, `src/data.ts` owns illustrative content, and `src/styles.css` owns the three visual systems and responsive layouts.

No design is the production authority until the user selects a direction.
