# VelvetPulse — Design System

> The written contract. Any change to look-and-feel starts here, then flows
> into `app/static/miniapp/design-tokens.css`. React mirror in
> `miniapp/src/` consumes the same tokens via its own CSS @import.

## 1. Foundations

### Color

**Surface ramp** — velvet black, 5 steps plus pure obsidian.

| Token | Hex | Use |
|-------|-----|-----|
| `--sf-obsidian` | `#050309` | Deepest, behind safe area |
| `--sf-0` | `#0A0710` | App background |
| `--sf-1` | `#110B19` | Card default |
| `--sf-2` | `#1A1322` | Card hover / pressed |
| `--sf-3` | `#251A30` | Elevated (modals, sheets) |
| `--sf-4` | `#30223F` | Pill, chip-active bg |

**Rose-red accent** — one accent, four shades.

| Token | Hex | Use |
|-------|-----|-----|
| `--rose-primary` | `#FF1E56` | Primary CTA, active state |
| `--rose-hover`   | `#FF4D7A` | Hover tint |
| `--rose-muted`   | `#E8486C` | Secondary emphasis |
| `--rose-deep`    | `#B83050` | Button bottom (gradient) |

**Neutral ramp** — 9 steps for text, border, divider. Full list in tokens file.

**Semantic** — `--success #22C55E`, `--warn #F59E0B`, `--error #EF4444`, `--gold #FFD24A`.

**Mood palette** — color-coded dot in chat header + bubble label.
  `playful`, `tender`, `tease`, `dom`, `sub`, `dark` → six class suffixes.

### Typography

- **Body / UI** — Manrope (self-hosted, 400 / 600 / 700 WOFF2) with a system
  fallback stack. Line-height `--lh-normal` (1.5) default.
- **Hero** — Playfair Display SemiBold 600 for screen titles and plan titles.
- **Mono** — JetBrains Mono for the ref link input.
- **Scale** — 10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 26, 30, 36 (variable
  tokens `--fs-N`). 14 is the base.

### Spacing

8-pt scale: `4 8 12 16 20 24 32 48 64`. Tokens `--sp-1 … --sp-16`.

### Radii

`8 12 16 20 999`. Pill for 999, large for cards, medium for buttons, small for
chips and tags.

### Shadows

Dark-mode avoids black drop shadows (they read as muddy). We use:
- **Glow** — 1px outline + 12% rose glow for elevated surfaces.
- **Rise** — thin rise for cards and bars (`--shadow-rise`).
- **Sheet** — upward shadow for bottom sheets.
- **Focus** — 2px rose with 2px offset from background.

### Motion

- `--ease-out` for state changes (180 ms).
- `--ease-spring (cubic-bezier 0.34, 1.56, 0.64, 1)` for sheets and modals
  (320 ms).
- `--dur-xslow` (600 ms) for unlock reveal (blur 20 → 0).
- `prefers-reduced-motion` blanket-disables all motion.

## 2. Components

| Component | Class | Notes |
|-----------|-------|-------|
| Card | `.card` | Default container: sf-1 bg, hair border, 16 radius, 16 padding. |
| Plan card | `.plan-card`, variants `.card--pop` `.card--royal` `.card--anchor` | 20 radius, 20 padding; ribbons use `.ribbon`. |
| Button | `.btn`, variants `.btn--ghost` `.btn--crypto` `.btn--gold` `.btn--sm` `.btn--icon` | Min height 48; scale(0.96) on press. |
| Chip | `.chip`, variants `.chip--mind` `.chip--filter` + `.is-active` | Min height 34. Pill shape. |
| Input / Textarea | `.input`, `.textarea` | 48 min height; rose focus border. |
| Girl card | `.girl-card` | 88% width snap card, 72% viewport height; dark-to-top gradient. |
| Chat row | `.chat-row` | Thumb + name/time + last line + unread. |
| Bubble | `.bubble--her` / `.bubble--him` | 18 radius with 6 tail. Timestamp on hover. |
| Typing | `.typing` + `.typing__dot` | Three dots, staggered. |
| Mood pill | `.mood-pill` + mood class | Sits in corner of head/bubble, not inside. |
| Vault item | `.vault-item` + `.is-locked` / `.is-revealed` | 20 blur → 0 on unlock. |
| Sheet | `.sheet` + `.sheet-backdrop` | Spring up from bottom; swipe-down to dismiss. |
| Age gate | `.gate-card` | Rose seal emblem, Yes/No actions. |
| Streak | `.streak-calendar` | 7-cell grid, lit/today states + confetti. |
| Bottom nav | `.bottom-nav` + `.nav-btn.is-active` | 5 tabs; active has top rose cap + rose text. |

## 3. Routing & screens

Hash router under `#/`. All routes except the five tab roots are pushed with
BackButton bound to history back.

| Route | Screen | Module |
|-------|--------|--------|
| `/` | Girls carousel | `screens/girls.js` |
| `/chats` | Chats list | `screens/chats.js` |
| `/chat/:slug` | Single conversation | `screens/chat.js` |
| `/vault` | 18+ masonry + director | `screens/vault.js` |
| `/create` | Scene studio | `screens/create.js` |
| `/store` | VIP + partner | `screens/store.js` |
| `/memory` | Memory journal | `screens/memory.js` |

Scroll position is saved per route key to `sessionStorage` under `vp.scroll`.

## 4. Microinteractions

- **Button press** — scale 0.96 + `h.light()` haptic.
- **Chip press** — scale 0.96 + `h.light()`.
- **Carousel snap** — native `scroll-snap-type: x mandatory`; dots update by
  horizontal scroll listener.
- **Sheet** — slide-up via spring curve; swipe-down > 90 px closes.
- **Typing dots** — three dots with 0.15 s staggered keyframe.
- **Mood transition** — background color of `.mood-dot` transitions over 320
  ms when the mood class on the header changes.
- **Unlock reveal** — `.vault-item.is-revealed img { filter: blur(0); }` with
  600 ms ease-out and `h.ok()` haptic.
- **Streak claim** — confetti span burst (40 particles) + `h.ok()`.
- **Haptic hooks** — exported from `util.js` as `h.{tap,light,medium,heavy,ok,warn,err}`.

## 5. Accessibility

- Every interactive element is ≥ 44 × 44 pt.
- All icon-only buttons carry `aria-label`.
- `*:focus-visible` paints a 2 px rose outline with 2 px offset.
- Text contrast on `--sf-1` is ≥ 4.5:1 for `--text-main`, ≥ 7:1 for `--text-hi`.
- `prefers-reduced-motion` blanket-disables animations.
- `role` + `aria-modal` on gate, viewer, sheets; `aria-live="polite"` on
  chat stream for screen readers.

## 6. File layout

```
app/static/miniapp/
├── index.html                 # loads tokens + app.css + app.js (module)
├── design-tokens.css          # single source of truth
├── app.css                    # everything else
├── app.js                     # bootstrap + router wiring
├── util.js                    # esc / haptics / api / timeAgo / store / moodClass
├── i18n.js                    # bilingual strings
├── router.js                  # hash router
└── screens/
    ├── gate.js                # 21+ age modal
    ├── girls.js               # carousel
    ├── chats.js               # chats list
    ├── chat.js                # full-screen conversation
    ├── vault.js               # masonry + director + viewer
    ├── create.js              # studio
    ├── store.js               # plans + affiliate
    ├── memory.js              # journal
    ├── streak.js              # daily modal
    └── paywall.js             # energy=0 sheet
```

Every JS module is ES, importable, tree-shakable, and stays under 10 KB.

## 7. Maintenance rules

1. Any new color goes into `design-tokens.css` first. Never hard-code a hex
   value inside `app.css` or a screen module.
2. Spacing and radii are tokens only — no magic numbers.
3. All user-provided text goes through `esc()` before being inserted into HTML.
4. Keep each screen module under 10 KB; split rather than exceed.
5. When adding a route, register with `defineRoute()` in `app.js` and extend
   the bottom nav / BackButton logic in `router.js` if it's a new tab root.
6. Run `pytest tests/` before every commit; the test suite covers the
   bootstrap endpoint and HMAC flow that the Mini App depends on.
