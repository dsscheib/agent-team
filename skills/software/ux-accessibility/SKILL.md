---
name: ux-accessibility
description: >-
  Review and implementation checklist for user flows, semantic HTML/ARIA, keyboard
  navigation, responsive layouts, and UI error/empty states. Use when building or
  reviewing frontend components and user journeys.
---

# UX & Accessibility

## Steps
1. Check existing project design guidelines, tokens, and component conventions before adding styles or UI patterns.
2. Verify end-to-end interaction flows, including empty, loading, validation-error, and recovery states.
3. Enforce semantic markup, label/heading hierarchy, visible focus indicators, and full keyboard operability (Tab order, Enter/Space/Escape handling).
4. Check responsive behavior across mobile and desktop viewports without horizontal overflow or clipped controls.
5. Keep user-facing wording concise, consistent, and free of internal implementation jargon.

## Verification
- Run available UI/accessibility/browser tests across key viewports and keyboard flows, reporting untested viewports or browser states explicitly.
