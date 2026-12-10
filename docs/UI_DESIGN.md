# UI Design — Review Console

High-level design for the React web UI at `/ui`. It was produced by applying two external skill references:

- **UI/UX Pro Max** (`nextlevelbuilder/ui-ux-pro-max-skill`, MIT): product-type reasoning, palette, typography, UX rules and pre-delivery checklist. Used as reference data only; its `search.py` generator was not run.
- **GSAP skills** (`greensock/gsap-skills`, MIT): React (`useGSAP`), timeline, performance and reduced-motion guidance.

Status: implemented in `frontend/` (see "Implementation map"). Decisions are recorded as DEC-015.

## 1. Design brief

| Question | Answer |
|---|---|
| Product type | Developer tool + AI agent + automation run monitor (skill rows "Developer Tool / IDE", "AI/Chatbot Platform", "RPA / Automation Dashboard") |
| Users | One developer reviewing an agent's work, often for long sessions |
| Primary job | Decide, with evidence, whether to approve a patch |
| Tone | Calm, precise, trustworthy. The UI must never make a proposal look like a verified fix |
| Density | High (dial 7–8 of 10): logs, diffs and test output are the content |
| Motion | Low–standard (dial 3–4 of 10): motion explains state changes, never decorates |

## 2. Visual direction

**Style:** Dark Mode (OLED-inspired, not pure black) + Minimalism & Swiss Style, with Flat Design for status chrome. Rejected: glassmorphism, neumorphism, bento grids, gradients, AI purple/pink gradients (low contrast, decorative, or unsuited to dense real-time content).

**Palette** (skill row "Developer Tool / IDE", dark), exposed as semantic CSS tokens — components never use raw hex:

| Token | Dark | Light | Use |
|---|---|---|---|
| `--bg` | `#0F172A` | `#F8FAFC` | Page |
| `--surface` | `#1B2336` | `#FFFFFF` | Cards |
| `--surface-2` | `#272F42` | `#EEF2F7` | Insets, code headers |
| `--border` | `#334155` | `#E2E8F0` | Dividers |
| `--text` | `#F8FAFC` | `#0F172A` | Body |
| `--text-muted` | `#94A3B8` | `#475569` | Secondary text |
| `--accent` | `#3B82F6` | `#2563EB` | Primary action, focus ("Blue focus") |
| `--ok` | `#22C55E` | `#15803D` | Passed / applied / running |
| `--warn` | `#F59E0B` | `#B45309` | Proposed, not applied / hypothesis |
| `--bad` | `#EF4444` | `#B91C1C` | Failed / stale / invalid |

Dark is the default (the skill lists light-by-default as an anti-pattern for developer tools); light follows `prefers-color-scheme: light`. Status colors always come with a text label or icon, never color alone.

**Typography:** "Developer Mono" pairing — IBM Plex Sans for UI text, JetBrains Mono for code, paths, hashes, IDs and the agent log. Fonts are referenced by name with system fallbacks (Segoe UI / system-ui, Cascadia Code / Consolas); no font CDN is called, so the local tool makes no third-party requests. Code keeps ligatures off so `->` shows as typed. Numbers in stats and test counts use tabular figures.

**Icons:** one inline SVG set (Lucide-style, 1.75 stroke) in `components/Icon.tsx`; no emoji as icons, no icon dependency. Decorative icons are `aria-hidden`.

## 3. Information architecture

The product loop (upload → task → progress → report → patch → tests) becomes a single-page **review console**:

```
┌────────────────────────────────────────────────────────────────┐
│ ◆ AI Software Engineer        workspace 1a2b…   ● running      │  top bar: identity + live run status
├──────────────┬─────────────────────────────────────────────────┤
│ WORKFLOW     │  ① Repository   [drop/choose ZIP]  [Upload]     │
│ ① Repository │  ② Task         [textarea] [x] propose fix      │
│ ② Task       │                 [Start] [Cancel]                │
│ ③ Progress   │  ③ Progress     live agent log (terminal pane)  │
│ ④ Report     │  ④ Report       summary · findings · stats      │
│ ⑤ Patch      │  ⑤ Patch        banner · files · diff · tests   │
│              │                 · approve/reject · apply · audit│
│ RUN HISTORY  │                                                 │
│ · run …      │                                                 │
└──────────────┴─────────────────────────────────────────────────┘
```

- **Sidebar (≥1024px):** a stepper showing each stage as done / current / locked, with anchor links, plus run history. Below 1024px it collapses above the content (no horizontal scroll at 375px).
- **Cards:** each stage is a numbered card. Locked stages stay visible but dimmed, so the whole loop is legible from the start.
- **One primary action per view:** Upload, then Start, then Approve, then Apply. Reject and Cancel are secondary; Apply is visually separated.

## 4. Key components

| Component | Design |
|---|---|
| Status pill | Running = blue + subtle pulse; completed = green; failed = red; cancelled/queued = muted. Always labeled. |
| Agent log | Terminal-style mono pane; each line has an icon, a text tag (`call`, `ok`, `fail`, `error`…) and a tone color; auto-scrolls. Not an `aria-live` region, so screen readers are not flooded line by line; the run status pill carries the outcome. |
| Findings | Card with left rule colored by status, `verified` / `hypothesis` badge, `path:line` in mono with `overflow-wrap: anywhere`. |
| Patch banner | Full-width, tone-colored, icon + uppercase status text. "PROPOSED — NOT APPLIED" stays amber until applied: proposals never look green. |
| Diff | GitHub-like table, line numbers, add/remove tints with +/− signs (not color-only), sticky file header. |
| Tests | Before/after rows with outcome badge and tabular counts; output in collapsible mono pane. |
| Audit trail | Collapsible timeline. |

## 5. Motion (GSAP)

Libraries: `gsap` + `@gsap/react` (GSAP and its plugins are free under the current GreenSock license; no plugins are used). Rules taken from the GSAP skills:

- All animation goes through `useGSAP` with a `scope` ref, so selectors stay inside the component and everything is reverted on unmount.
- Only `transform` (`x`, `y`, `scale`) and `autoAlpha` are animated; no layout properties. No `will-change` blanket.
- Sequences use timelines with `defaults` and position parameters, not chained `delay`.
- Every animation is set up inside `gsap.matchMedia()` with the `(prefers-reduced-motion: no-preference)` condition; with reduced motion nothing animates and content is shown in its final state immediately.
- Animations never gate state: React renders the final state; GSAP only animates *from* an offset (`gsap.from`), so an interrupted or skipped animation leaves correct UI.

| Moment | Animation | Timing |
|---|---|---|
| Page load | Header, sidebar and cards rise 12px and fade in, staggered | 0.45s, stagger 0.06s, `power2.out` |
| New card unlocked (report, patch) | Card rises 16px and fades in | 0.4s |
| New agent log line | Line slides in 8px from the left | 0.25s |
| Patch status change | Banner scales from 0.98 and fades in | 0.3s |
| Running status | CSS pulse on the status dot only (disabled under reduced motion) | 1.6s loop |

## 6. Accessibility and UX rules (pre-delivery checklist)

- Text contrast ≥ 4.5:1 in both themes (dark body text ≈ 15:1, muted ≈ 6.9:1).
- Visible `:focus-visible` ring (2px accent + offset) on every control; never removed.
- Pointer targets ≥ 32px high; `cursor: pointer` on clickable elements; disabled controls look disabled.
- Status never conveyed by color alone (labels, icons, +/− signs).
- Skip link to main content; landmarks (`header`, `nav`, `main`); visible labels, not placeholder-only.
- Long paths, hashes and IDs wrap (`overflow-wrap: anywhere`).
- `prefers-reduced-motion` disables GSAP and CSS animations.
- Responsive at 375 / 768 / 1024 / 1440 px.
- Security invariant unchanged: all repository and model text renders as React text nodes, never HTML.

## 7. Implementation map

| File | Role |
|---|---|
| `frontend/src/styles.css` | Tokens (dark + light), layout shell, components |
| `frontend/src/motion.ts` | GSAP registration, `useGSAP` re-export, reduced-motion `matchMedia` helper |
| `frontend/src/components/Icon.tsx` | Inline SVG icon set |
| `frontend/src/App.tsx` | Shell: top bar, sidebar stepper + history, stage cards, page-load timeline |
| `frontend/src/components/EventLog.tsx` | Terminal log with typed lines and slide-in |
| `frontend/src/components/ReportView.tsx` | Findings cards and stats |
| `frontend/src/components/PatchReview.tsx` | Banner animation, grouped actions |
| `frontend/src/components/TestResults.tsx` | Before/after rows |

## 8. Out of scope / later

- Command palette and keyboard shortcuts (recommended by the skill for developer tools).
- Syntax highlighting inside diffs (needs a highlighter dependency; deferred).
- Deep links per run/patch (needs routing).
- Virtualizing very long agent logs (current runs are bounded by iteration limits).
