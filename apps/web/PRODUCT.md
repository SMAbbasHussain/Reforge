# Product

<!-- impeccable:product-schema 1 -->

## Platform

Web. React 19 and Next.js 15 frontend connected to the existing FastAPI backend.

## Users

First-time users and hackathon judges. The user confirmed guided steps, with technical details available on demand.

## Product Purpose

Reforge takes an application idea through planning, blueprint review, repository discovery, composition, validation, and inspection of the resulting application. Users keep explicit approval over building.

## Operating Context

Users sign in, create or resume a project, describe their idea, review the blueprint, approve work, follow build progress, and inspect the source and preview. The dashboard gets project names, descriptions, statuses, and update timestamps from the API.

## Capabilities and Constraints

- Preserve the existing API behavior and approval gates during the UI migration.
- Migrate one page at a time, beginning with the Projects dashboard. Unmigrated routes retain their existing layout.
- Use Lucide React icons and restrained React animation. Provide clear feedback for user actions, readable states, keyboard focus, and responsive layouts.
- Do not present fabricated projects, success metrics, activity events, or validation results as real data.
- Gemini and OpenRouter are the user's selected providers for future real AI configuration. Local development currently uses the fake provider and fixture repository/sandbox modes; no UI should imply a real generated result solely from the theme.

## Brand Commitments

The user selected Midnight Coven from three interactive proposals and then approved its revision using Ion-style horizontal top navigation. Keep the Coven visual identity and avoid an application sidebar. The experience should attract attention in a hackathon while staying professional and usable.

## Evidence on Hand

Approved runnable reference: `../../design-previews/`, Coven Projects screen. Screenshot: `../../data/design-previews/coven-top-navigation.jpg`. This reference contains illustrative data; the real application must show API data.
