---
name: Reforge — Midnight Coven
description: Warm ember, midnight plum, and clear steps from idea to application.
colors:
  midnight: "#17131d"
  header: "#120f17"
  surface: "#211b28"
  raised: "#28212f"
  input: "#19141f"
  bone: "#f0e8dc"
  muted: "#bab0c3"
  ember: "#ffb07c"
  ember-ink: "#2b180c"
  line: "#3c3244"
  success: "#a5d4b1"
  success-bg: "#23372b"
  warning: "#f6c789"
  warning-bg: "#3b2e21"
  error: "#ffb5b2"
  error-bg: "#3e232a"
typography:
  display:
    fontFamily: '"Cormorant Garamond", serif'
    fontSize: "clamp(48px, 5.3vw, 74px)"
    fontWeight: 600
    lineHeight: 0.99
    letterSpacing: "-1.6px"
  body:
    fontFamily: '"Manrope Variable", sans-serif'
    fontSize: "14px"
    lineHeight: 1.65
  headline:
    fontFamily: '"Manrope Variable", sans-serif'
    fontSize: "21px"
    fontWeight: 650
    lineHeight: 1.3
  logo:
    fontFamily: '"Outfit Variable", sans-serif'
    fontSize: "28px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-1.2px"
rounded:
  control: "7px"
  button: "8px"
  card: "11px"
  form: "12px"
spacing:
  small: "8px"
  medium: "16px"
  large: "24px"
  section: "35px"
components:
  button-primary:
    backgroundColor: "{colors.ember}"
    textColor: "{colors.ember-ink}"
    rounded: "{rounded.button}"
    padding: "11px 18px"
  field:
    backgroundColor: "{colors.input}"
    textColor: "{colors.bone}"
    rounded: "{rounded.control}"
    padding: "11px 13px"
  project-card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.bone}"
    rounded: "{rounded.card}"
---

# Design System: Reforge

## Overview

**Creative North Star: "Midnight Coven"**

The user approved Midnight Coven with Ion-style horizontal top navigation. Its warm, nocturnal identity combines restrained Halloween character with a professional working interface. Bone text and ember actions sit on plum surfaces; the moon arch and ghost mark supply personality.

This system currently applies to the Projects dashboard. Other routes retain their original styling during the page-by-page migration. The implementation in `app/coven.css` is scoped to the Coven workspace; extend the shared components as subsequent pages migrate.

**Key Characteristics:**

- Warm contrast on dark plum surfaces.
- Expressive serif headings and precise sans-serif controls.
- Horizontal navigation with visible location and clear next actions.
- Subtle motion that respects reduced-motion preferences.

## Colors

Ember identifies primary actions and selected controls. Bone carries content; muted plum-tinted text carries supporting information. Separate surface and raised tones create hierarchy, with fine strokes between regions.

Success, warning, and error colors accompany textual status labels. Project cover colors are decorative and do not encode status.

**The Status Clarity Rule.** Communicate status through words as well as color.

## Typography

Cormorant Garamond supplies display headings at semibold weight, with italic ember emphasis. Manrope Variable supplies body text, controls, and section headings. Outfit Variable is the logo voice. All fonts are self-hosted through Fontsource.

Desktop display sizing is fluid; phone headings use `clamp(44px, 10.5vw, 65px)`. Section headings are compact (21px desktop, 20px phone). Project titles use 15–16px, supporting copy 12px, and compact metadata 10–11px. Keep essential instructions and form errors readable; do not promote metadata sizing to body content.

## Layout

The desktop header spans the viewport. Main content is centered within a 1400px container with 48px horizontal padding. The dashboard uses a project collection and a narrower updates/guide column; this composition belongs to the dashboard rather than every future page.

At 1150px the project toolbar stacks. At 950px the guide moves below the project collection and padding becomes 30px. At 650px navigation occupies its own header row, cards become one column, form fields stack, and padding becomes 22px. The application has no sidebar.

## Elevation & Depth

Surface colors and single-pixel borders establish depth. Cards stay flat at rest and lift slightly on hover. Floating help/account panels use a soft offset shadow (`0 16px 50px #0006`). Avoid extending that floating-panel shadow to every container.

## Shapes

Controls have gently curved corners; cards and creation panels use broader curves. Status chips are small rounded rectangles. Circular avatars and the tall moon arch provide distinct identity shapes without changing control affordances.

## Components

Primary buttons pair ember fill with dark ink, a minimum 44px height, and Lucide icons. Hover lightens the fill and lifts by 1px. Text actions retain ember color. Disabled actions show pending state and prevent duplicate submission.

Fields use dark inset surfaces, visible labels, and a distinct border. Validation pairs an error-colored boundary with an explanatory alert. Preserve typed values after a failed request. Keyboard focus uses an ember outline (2px, offset 5px).

Project cards combine decorative covers, real project details, a textual status, a timestamp, and the next action. Grid and list modes share the same data and destination. Loading, filtered-empty, first-project, retry, and stale-data states have distinct explanations.

Top navigation uses an ember underline and text for the active location. Help/account disclosures close with Escape or an outside press; Escape restores trigger focus. Phone layouts keep navigation visible in a second row.

The geometric moon arch contains a slow orbit (70 seconds, linear). Creation panels use a short entrance (0.2 seconds). Reduced-motion preferences disable orbit, transitions, and animated scrolling. Success feedback uses live status text; failures use alerts.

## Do's and Don'ts

- **Do** reuse the shared Coven header, project card, and presentation helpers.
- **Do** use real API status and timestamps, with text explaining the next action.
- **Do** retain visible focus, form labels, reduced-motion behavior, and recovery feedback.
- **Don't** add an application sidebar; the user selected horizontal navigation.
- **Don't** infer success or progress from decorative project covers.
- **Don't** migrate untouched routes through unscoped global style changes.
