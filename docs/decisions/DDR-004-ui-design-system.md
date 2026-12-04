# DDR-004 — UI design: a "launch poll" verdict card

**Status:** Accepted (27 Nov 2026)

**Context.** The verdict card (U6) must show verdict, gates, six scores with evidence links, weights, confidence and stability without overwhelming a student. "Go / No-Go" comes from launch control, where each station is polled before launch.

**Decision.** The card is a poll board: four gates ("holds") on top, then six stations, each a 0–5 track. Bar opacity follows confidence, a dashed tick marks the floor (red only when breached), and the weight sits next to the score. INSUFFICIENT EVIDENCE is hatched, never just grey, so it never reads as a low score. Cool instrument-paper palette (`#EEF1F4`), slate ink, one signal blue, four verdict colours that always come with a word; Bricolage Grotesque for headings and numbers, Public Sans for UI, both self-hosted (works offline in the cluster).

**Why.** Each visual device carries data (confidence, floor, weight), so the card explains the verdict instead of decorating it. It meets WCAG AA contrast, works by keyboard, respects reduced motion, and reflows to mobile.

**Cost.** Custom components instead of a component kit; covered by component tests.

**AI use.** Design plan and components drafted with an AI assistant; reviewed with screenshots and adjusted by me.

**Update (28 Nov 2026) — "decision IDE" redesign.** I wanted the product to feel like a developer tool. The card keeps
its structure (gates, six tracks with confidence opacity and floor tick, hatched INSUFFICIENT EVIDENCE, words beside every
colour) but the shell became an editor: activity rail, file tabs (`validate.idea`, `ops.metrics`…), a status bar, a
Ctrl/⌘+K command palette, and the live run as a terminal log. Fonts: JetBrains Mono (interface, numbers, logs) and IBM
Plex Sans (reading text). Palette: midnight indigo `#0F1320` by default (not black, easier for long sessions) with a light
"daylight" theme; one violet caret accent `#A78BFA`/`#6D4AE0`; chart series colours checked with a colour-blindness
validator in both themes. Motion (the `motion` library) only where something changed, disabled for reduced-motion users.
Bricolage Grotesque and Public Sans were removed.
