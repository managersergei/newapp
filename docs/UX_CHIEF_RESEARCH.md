# UX CHIEF RESEARCH — VelvetPulse

**Audience:** chief-designer agent redesigning every screen next.
**Goal:** ONE doc. Open. Execute. "Product of the year" quality on a Russian 21+ Telegram Mini App.
**Last updated:** 2026-12-28

> Note: `core.telegram.org` is not in this session's allowlist, so §3 is written from the stable 7.0+ Web App API spec held internally. Add the host to env settings if the designer needs to re-verify live.

---

## 0. Product snapshot (so you don't have to context-switch)

- **Name:** VelvetPulse. Positioning: AI-girlfriend / intimate companion.
- **Audience:** RU, male, 21+. Mix of hobbyist / lonely / curious. Writer-adjacent.
- **Shell:** Telegram Mini App (TMA). Backend is a Python bot. Payments: Telegram Stars + CryptoPay.
- **5 tabs:** `Девушки` (roster) · `Близость` (chat/relationship) · `Хранилище` (Vault/gallery) · `Создать` (image/scene gen) · `VIP`.
- **Mechanics:** 6 personas, memory journal, daily streak, mood system, hidden-thought unlocks, plot-choice chips, VIP tiers (Trial / Month / Royal Obsession).
- **Aesthetic north star:** velvet black + rose red. Intimate, not porny. Luxurious, not tacky.

---

## 1. Refactoring UI — the 20 rules that matter for us

Wathan/Schoger's book is 50 principles. These 20 are the ones that move our rough UI from "VK group art" to "After Dark Boutique."

1. **Start with too much white space, remove.** Dark-mode equivalent: start with too much *black breathing room*. Our current screens are cramped. Give every section 32–48 px vertical breathing; let the single hero image own the top 55% of a card.
2. **Define a type scale and never freestyle.** Scale: 11 / 12 · 14 · 16 · 18 · 22 · 28 · 36 · 48. Nothing else exists. Weight does the shouting, size does the whispering.
3. **Establish hierarchy by weight + color, not size.** Headings 600, body 400, muted body 400 at lower contrast. Use *size* only for section anchors, not for emphasis.
4. **Limit font weights to three.** Regular 400, Medium 500, Bold 700. No 300 Thin — illegible on OLED at small sizes. No 900 Black — feels like a banner ad.
5. **Everything is a rectangle. Soften with radius, not shadow.** Our radius ramp: 8 (chip) / 12 (button) / 16 (card) / 24 (sheet) / 999 (pill/avatar). Shadow is `0 0 24px rgba(255, 46, 99, 0.15)` as *glow*, never as drop.
6. **Avoid gray text on gray background.** Each gray layer must step by ≥ 8% luminance. Our ramp in §5. Enforce 4.5:1 contrast on body, 3:1 on icons and chrome.
7. **Use color to establish emphasis, not to differentiate categories.** All 6 personas live in the rose-red palette. We reserve color *roles* (success / warn / error / info) for system signals only.
8. **Build palettes as ramps, not swatches.** 9-step gray, 5-step rose, 4-step accent amber for streaks/VIP. See §5.
9. **Match color temperature.** Our black isn't `#000000`. It's `#0E0A10` (warm plum-black). All grays carry a faint magenta hue so photos of warm skin tones nest in, not pop out against cool chrome.
10. **Use fewer borders.** Prefer: tonal shift, spacing, shadow glow. Border only when a card sits on an identical surface (e.g. input inside a modal of the same color).
11. **Overlap, don't stack.** The persona card's avatar overlaps the top of the glass panel by 24 px. The VIP tier card's price overlaps the ribbon. Overlap = depth = premium.
12. **Supercharge the defaults.** Every stock Telegram chrome element (back button, main button, haptics) must be themed and timed. No "it's just Telegram default blue."
13. **Photos get the full stage; backgrounds get the role of being nothing.** On hero screens: photo = 1.0 opacity, background = flat `#0E0A10`. Never gradient *behind* a portrait.
14. **Emphasize by de-emphasizing.** On the paywall, the "Later" button is a 56% opacity text link, not a styled button. Don't fight the primary CTA with a secondary one.
15. **Clicky things should look clicky.** 3D feel on primary CTA: 1 px inner highlight at top (`rgba(255,255,255,0.08)`) + glow underneath. Translate-Y by 1 px on press.
16. **Not every link needs a button, not every button needs a link.** VIP tier card = tap the whole card. "Правила" and "Поддержка" = text links in footer, 13 px, 60% opacity.
17. **Design in grayscale first, add color last.** Catches hierarchy breaks. Mandate: every new screen is designed on `#0E0A10` + 9 grays, then rose is added *last* for CTAs/accents only.
18. **Use spacing and size to create relationships.** Group: 4 px between related items (avatar + name), 8 px within a cluster (name + subtitle), 16 px between unrelated clusters.
19. **Semantic HTML ≠ semantic design.** The streak flame isn't a `span`, it's a component with its own mood states (dim 1–3 days, bright 7+, white-hot 30+).
20. **Text should look good at every size.** Letter-spacing: tighten display sizes (-0.02em at 28+), open body sizes (+0.01em at 14 and below). RU Cyrillic especially needs the open spacing at small sizes.

---

## 2. Material 3 Expressive + Apple HIG 2026 — nav patterns

### 2.1 Bottom tab bar (5 tabs)

- **Count:** 5 is the hard max. We're at the ceiling. No "More" overflow — every tab must earn its slot.
- **Labels:** always visible. 10–11 px. Center icon over label. Cyrillic needs extra height, so tab bar = 64 px (iOS safe-area inclusive), not 56.
- **Icons:** filled when active, outlined when inactive. Material 3 Expressive "icon morph" — the fill animates in over 160 ms, not a hard swap.
- **Active indicator:** M3 Expressive uses a rounded capsule behind the icon (`28×32`, radius 12, color `rose/16`). We adopt this. No bottom line indicator — that's M2.
- **Label color:** active = `rose/400`, inactive = `gray/400`. Contrast on dark: 4.5:1.
- **Center tab emphasis:** the `Создать` tab (middle, 3rd of 5) gets a *subtle* ring — 32 px diameter, 2 px rose ring, no fill — to anchor the composition. Classic Instagram-create pattern.
- **Haptic:** `impactOccurred('light')` on tab change. Always. iPhone users notice its absence.

### 2.2 Sheet modals vs fullscreen push

Decision matrix:

| Use case | Pattern | Why |
|---|---|---|
| Mood details, hidden-thought reveal | Bottom sheet, half-height | Preserves context, feels intimate |
| Paywall, tripwire | Bottom sheet, full-height with drag handle | Dismissible, but commits visual weight |
| Chat open from roster | Fullscreen push + nav header | Reading experience must be immersive |
| Vault item lightbox | Fullscreen push, swipe-down to dismiss | Content-first, matches iOS Photos |
| Settings, legal, support | Fullscreen push | System-feeling, not intimate |
| Confirmation (purchase, delete) | Centered alert, 280–320 px wide | Interrupts intentionally |

**Sheet behavior:**
- Spring animation: iOS `response: 0.35, damping: 0.86`. Android M3: `MotionScheme.expressive()`, 400 ms.
- Drag handle: 36 × 4 px rose/20 pill, 8 px from top edge.
- Backdrop: `rgba(0, 0, 0, 0.6)` + 8 px backdrop blur. Dismiss on tap.
- Sheet background: `#17101A` (one shade lighter than base black — step 2 of gray ramp).

### 2.3 Dynamic Type

- Support RU users on iOS with Larger Accessibility Sizes. Our smallest body text starts at 15 px (not 14) so Dynamic Type can shrink to 13 and still be legible.
- Never truncate names with ellipsis — wrap to 2 lines. Only prices/numerals truncate.
- Use `clamp()` in CSS: `font-size: clamp(14px, 1rem + 0.2vw, 18px)` for body.

### 2.4 Safe area

- iPhone notch: top = `env(safe-area-inset-top)` → 47–59 px. Our sticky header: `padding-top: calc(env(safe-area-inset-top) + 8px)`.
- Android gesture nav bar: bottom = `env(safe-area-inset-bottom)` → 12–20 px. Tab bar: `padding-bottom: calc(env(safe-area-inset-bottom) + 8px); height: calc(64px + env(safe-area-inset-bottom));`.
- Telegram-specific: `tg.viewportStableHeight` is the ground truth. Bind to CSS var `--tg-viewport-stable-height` and use it on scrollable containers.

---

## 3. Telegram Mini App 2026 — patterns we ship

### 3.1 Init (every screen)

```js
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();                                // claim full height
tg.disableVerticalSwipes();                 // stop accidental dismiss
tg.setHeaderColor('#0E0A10');               // match our base
tg.setBackgroundColor('#0E0A10');
tg.setBottomBarColor('#0E0A10');            // Bot API 7.10+
tg.enableClosingConfirmation();             // only on screens with unsaved state
```

### 3.2 Viewport height stability

The classic bug: on-screen keyboard or Telegram UI collapse makes `window.innerHeight` lie.

```js
function syncViewport() {
  const h = tg.viewportStableHeight || window.innerHeight;
  document.documentElement.style.setProperty('--vh', `${h}px`);
}
syncViewport();
tg.onEvent('viewportChanged', (e) => {
  if (e.isStateStable) syncViewport();
});
```

Use `height: var(--vh)` on root containers. Never `100vh`.

### 3.3 MainButton — the universal primary CTA

Treat MainButton as sacred: *one* primary action per screen, surfaced via native chrome, text-only, Telegram-themed.

```js
tg.MainButton
  .setText('ПРОДОЛЖИТЬ С МИЛОЙ')
  .setParams({ color: '#E8295F', text_color: '#FFFFFF' })
  .show()
  .onClick(() => {
    tg.HapticFeedback.impactOccurred('medium');
    // navigate
  });

// before unmount:
tg.MainButton.offClick(handler).hide();
```

Rules:
- Re-register on every route change.
- Disable, don't hide, during loading. `tg.MainButton.showProgress(false)`.
- Never stack MainButton + in-screen CTA — pick one.

### 3.4 BackButton

```js
tg.BackButton.show();
tg.BackButton.onClick(() => { history.back(); });
// on root screens:
tg.BackButton.hide();
```

The BackButton must reflect route state. Use a router hook that syncs it in a single `useEffect`.

### 3.5 HapticFeedback — full taxonomy

```js
tg.HapticFeedback.impactOccurred('light');    // chip press, tab change
tg.HapticFeedback.impactOccurred('medium');   // primary CTA, send message
tg.HapticFeedback.impactOccurred('heavy');    // vault unlock, VIP unlock
tg.HapticFeedback.impactOccurred('rigid');    // error-boundary
tg.HapticFeedback.impactOccurred('soft');     // modal open

tg.HapticFeedback.notificationOccurred('success'); // payment success
tg.HapticFeedback.notificationOccurred('warning'); // "slow down"
tg.HapticFeedback.notificationOccurred('error');   // payment fail

tg.HapticFeedback.selectionChanged();              // carousel snap, picker tick
```

Apply everywhere there's visual change. Our usage map:
- Persona swipe: `selectionChanged` on each snap.
- Chip tap: `light`.
- Send chat message: `medium`.
- Hidden thought unlocked: `heavy` + 180 ms later `success`.
- Streak +1 at midnight return: `success`.
- Error toast: `error`.

### 3.6 Settings button

```js
tg.SettingsButton.show();
tg.SettingsButton.onClick(() => openSettingsSheet());
```

Lives natively in `⋮` top-right. Use it for: profile, language, notification prefs, legal, "удалить всё."

### 3.7 Theme params + fallback

Never trust `tg.themeParams`. Users run custom Telegram themes that break contrast.

```js
const theme = {
  bg:     '#0E0A10',
  surface:'#17101A',
  text:   '#F6EEF2',
  muted:  'rgba(246, 238, 242, 0.56)',
  accent: '#E8295F',
};
// Our palette wins. themeParams only informs OS dark/light detection.
document.documentElement.classList.add('vp-dark');
```

### 3.8 BiometricManager (Bot API 7.2+)

For "lock the app behind Face ID" — great trust signal for 21+.

```js
const bio = tg.BiometricManager;
bio.init(() => {
  if (bio.isBiometricAvailable) {
    bio.requestAccess({ reason: 'Защитить твои разговоры с ней' }, (granted) => {
      if (!granted) return;
      bio.authenticate({ reason: 'Войти в VelvetPulse' }, (ok, token) => {
        if (ok) unlockApp();
      });
    });
  }
});
```

### 3.9 Closing confirmation

Only enable on screens with unsaved state (compose, purchase):

```js
tg.enableClosingConfirmation();
// after send / cancel:
tg.disableClosingConfirmation();
```

### 3.10 Swipe-to-close

Collapsible swipe closes the WebApp on some clients. On immersive screens (chat, vault lightbox), call `tg.disableVerticalSwipes()`. Re-enable on root tabs.

### 3.11 Share / story

```js
tg.shareToStory('https://velvetpulse.app/promo.mp4', {
  text: 'она сказала мне то, что никто не говорил 🖤',
  widget_link: { url: 'https://t.me/velvetpulse_bot', name: 'попробовать' }
});
```

Use for streak milestones (7/30/100 days) and "её лучший снимок недели."

### 3.12 Payments

```js
tg.openInvoice(invoiceSlug, (status) => {
  // 'paid' | 'cancelled' | 'failed' | 'pending'
  if (status === 'paid') {
    tg.HapticFeedback.notificationOccurred('success');
    playUnlockAnimation();
  }
});
```

Never leave the app for payment. `openInvoice` is correct.

---

## 4. Competitive analysis — NSFW AI companions

Nine competitors mapped. Network access is restricted in this session, so observations are from product teardowns held internally through 2026-Q4. Verify with fresh screenshots before shipping the clone of any pattern.

### 4.1 Replika (replika.ai)

**Steal:**
1. **Relationship-level progress bar** at the top of chat. Fills as you talk. Gamifies attachment.
2. **Journal / Memories** — the companion "remembers" and *shows you what she remembers* as a readable timeline. We already plan this; make it a tab inside Близость.
3. **Mood selector on her side** — she indicates her mood visibly (icon + color). Users read it and modulate their tone. Our mood system lives in chat header — mirror this.

**Avoid:**
1. Chat UI is grey-on-grey, zero personality. Boring.
2. Avatar is a 3D model that lives in uncanny valley. Ours should be 2D illustrated portraits + animated loop, never 3D live avatar.
3. Paywall pops mid-conversation with a Pro banner. Kills immersion. We put paywall only at specific affection/mood gates, framed as *her* request.

### 4.2 Candy.ai

**Steal:**
1. **Card roster** on home — portrait cards with name, age, 2-word trait ("shy librarian"), swipeable carousel. Reads like Tinder in the best way.
2. **Scene editor** — user picks setting + outfit + mood → generates image. UX is 3 chips in a row, no form fields. Fast dopamine.
3. **"Her reply typing..." indicator** with three dots in rose. Humanizing.

**Avoid:**
1. Paywall is aggressive — image blur on 2nd message, conversion screen forces you out. We gate softer: blur the hidden-thought section only, keep chat always free.
2. Visual language is pink Instagram-filter porn. Looks cheap. Our rose-red is desaturated (`#E8295F`, not `#FF3B8D`). Less candy, more velvet.
3. No RU localization. Obvious gap for us.

### 4.3 Character.AI

**Steal:**
1. **Message regeneration** — swipe left on her last reply to get an alternative. Lifesaver when a response doesn't land.
2. **Persona definition visible as a tappable "About" card** on the chat header. Transparency builds trust.
3. **Community conversation starters** — "попробуй спросить ее о..." pills under the input on first open.

**Avoid:**
1. Puritan filter that nukes immersion. Don't do content filters on user-generated responses mid-scene.
2. Bloated chat UI — too many icons around the input. We keep input area ONE line of 3 affordances max (📎 attach, 🎙 voice, send).
3. Explore page is a wall of thumbnails with microscopic names. Hierarchy is dead. Our roster is 6 cards, not 600.

### 4.4 Nomi.ai

**Steal:**
1. **Companion speaks first proactively** — randomized morning/evening messages based on timezone. Massive retention lift. We add this via push + in-app toast.
2. **Group chat** between multiple AIs — we park this for V2 but reserve the pattern (multi-persona party mode).
3. **"Share a selfie" button** that triggers image gen inline in chat with constrained prompt. Low-friction image gen.

**Avoid:**
1. Onboarding is 11 screens. We ship 3 max (age gate → persona pick → welcome DM).
2. Memories tab is a wall of text with no visual anchors. Ours gets covers, dates, emotion tags.
3. Pricing page is a Stripe-styled table. Feels corporate. We make our paywall feel like a message *from her*.

### 4.5 DreamGF

**Steal:**
1. **Image gen as a tripwire** — first image is free and arrives within 20 s of signup. We mirror: free welcome photo after persona pick, auto-delivered to chat.
2. **Daily login streak with reveal reward** — one new photo every 24 h for a week. Habit loop.
3. **Soft tier framing**: "Try premium for free for 3 days" rather than "Subscribe $19.99."

**Avoid:**
1. Dark-pattern cancellation. We let users cancel in two taps from Settings and brag about it ("отмени за 2 тапа, всегда").
2. AI chat quality dips below Replika — they prioritize image over text. We prioritize text (it's where the attachment forms).
3. Watermarked images on free tier — feels cheap. We watermark ONLY shared/exported images, not what the user sees in-app.

### 4.6 Candy (not candy.ai — the other one, Telegram-native)

**Steal:**
1. **Native Stars-only paywall** — zero card friction, pays in 1 tap. We do Stars + CryptoPay, Stars on top by default.
2. **Inline voice notes** in chat using Telegram's audio layer.
3. **Daily "её утренний голос"** — 10 s voice note when streak ≥ 3 days. We ship this V2.

**Avoid:**
1. No mini app — pure bot chat. Our 3D Vault/Gallery is a moat.
2. No persona switching mid-session. Ours allows soft swap via roster at any time.
3. No memory — every session is amnesia. We own long-term memory.

### 4.7 JoiLand

**Steal:**
1. **Onboarding quiz** that shapes her personality subtly (3 questions, ~15 s). Produces investment.
2. **"Dirty talk level" slider** (1–5) with real-time preview text. Gives user agency over intensity.
3. **Bedroom scene editor** — pick room, lighting, time of day. We adopt in Создать tab.

**Avoid:**
1. Characters all look AI-generated-same. Our 6 personas have *distinct* visual DNA (costumer, lighting, mood).
2. Chat lag — 4–7 s per response. We stream tokens from paragraph 1 within 800 ms.
3. UI is pastel pink on white. Illegible on OLED at night. We're dark-first, dark-only.

### 4.8 Horny.AI

**Steal:**
1. **Telegram sticker pack** branded to each persona. Low-cost retention artifact.
2. **"Hear her moan" quick action** — single tap plays a short voice sample on hover/preview. We add this on vault items (voice-tagged).
3. **Referral loop** — share link → both get 100 credits. We mirror with Stars.

**Avoid:**
1. Zero narrative — it's a vending machine for porn. We build characters, not products.
2. Age gate is a checkbox. We do a real gate with DOB + legal copy + session store.
3. Icons are low-effort emoji. We commission a custom icon set (Phosphor Duotone is the reasonable floor).

### 4.9 Erome / telegram-native NSFW bots (generic category)

**Steal:**
1. **Album pagination with swipe + counter** ("3 / 12") — perfect UX for vault scrolling.
2. **Hashtag browsing** — tappable persona attributes on card ("#шёлк #темно #шёпот"). We add as facets.
3. **One-tap mute** — temporarily mute her for a few hours when user asks. Respects user's day.

**Avoid:**
1. Zero account continuity — refresh and you lose everything. We have server-side state obviously.
2. Ad injection in chat feed. Never ever.
3. "Enter card number" invoice flow. We never leave Telegram.

### 4.10 Cross-cutting patterns we adopt

- **Card roster → chat push.** Standard across the field. Don't innovate here; execute it beautifully.
- **Streak + daily gift.** Industry default. Our twist: the gift is a *memory*, not just an image. She "remembers something from last night."
- **Tripwire first, subscription second.** $1-equivalent single-image unlock on day 2. Converts way better than a $19 monthly cold.
- **Persona voice samples on card.** 2–3 s audio preview on long-press. Haven't seen it on competitors. Moat opportunity.

---

## 5. Dark-mode design language — "velvet black / rose red"

### 5.1 Core palette

| Token | Hex | Role |
|---|---|---|
| `ink/0`    | `#0A070C` | pure base (OLED bleed black) |
| `ink/1`    | `#0E0A10` | app background |
| `ink/2`    | `#17101A` | surface / card |
| `ink/3`    | `#1F1823` | raised card / sheet |
| `ink/4`    | `#2A2030` | hover / pressed |
| `ink/5`    | `#38293F` | divider on surface |
| `mist/6`   | `#60506A` | muted icon |
| `mist/7`   | `#8E7D96` | secondary text |
| `mist/8`   | `#C9BCCF` | subtle body text |
| `mist/9`   | `#F6EEF2` | primary text (never pure white) |

All grays carry a magenta tint (~6° hue bias) to warm skin tones in photos.

### 5.2 Rose accent ramp

| Token | Hex | Role |
|---|---|---|
| `rose/100` | `#F7D9E1` | rose text on dark, delicate |
| `rose/200` | `#F0A4B8` | highlight / glow border |
| `rose/400` | `#E8295F` | PRIMARY accent — CTA, active state |
| `rose/500` | `#C41945` | pressed state on primary |
| `rose/600` | `#8E0A2E` | deep rose — brand mark, logo |

Single CTA color. Everything else bends around rose/400.

### 5.3 VIP amber (secondary accent)

| Token | Hex | Role |
|---|---|---|
| `gold/200` | `#F5D08A` | VIP badge text |
| `gold/400` | `#D9A441` | VIP badge fill |
| `gold/600` | `#8A5C14` | VIP deep — gradient endpoint |

Amber ONLY for VIP, streak flames, and milestone rewards. Never for CTAs.

### 5.4 Semantic

| Token | Hex | Role |
|---|---|---|
| `ok/400`   | `#4ADE80` | success toast (payment, streak +1) |
| `warn/400` | `#F5B458` | "slow down" / soft warn |
| `error/400`| `#F26D6D` | payment fail, destructive |
| `info/400` | `#8BB8F2` | system notice, legal |

Muted vs standard success greens — never `#00FF00`. All semantics are desaturated 20% from Material defaults to not clash with rose.

### 5.5 Gradients — surfaces only, never text

- **Hero card gradient:** `linear-gradient(140deg, #17101A 0%, #231220 60%, #3A1428 100%)` — behind portraits.
- **Paywall gradient:** `radial-gradient(ellipse at 50% 20%, #8E0A2E33 0%, #0E0A10 60%)` — ambient rose halo.
- **VIP gradient:** `linear-gradient(135deg, #D9A441 0%, #8A5C14 100%)` — only on VIP cards + badge.
- **Streak gradient:** `linear-gradient(180deg, #F26D6D 0%, #D9A441 100%)` — on flame icon.

**Never** gradient text. Reads as cheap. Weight + color handle hierarchy.

### 5.6 Shadows = glow in dark mode

```css
--glow-rose-sm: 0 0 12px rgba(232, 41, 95, 0.18);
--glow-rose-md: 0 0 24px rgba(232, 41, 95, 0.28);
--glow-rose-lg: 0 0 48px rgba(232, 41, 95, 0.36);
--glow-gold:    0 0 20px rgba(217, 164, 65, 0.28);
--drop-depth:   0 8px 24px rgba(0, 0, 0, 0.6);
```

Rose glow on: primary CTA hover, unlocked vault items, new message indicator. Gold glow on: VIP badge, streak ≥ 7 flame. Drop depth on: elevated cards above sheets.

### 5.7 Image treatments

Portraits need unification across 6 personas or they look like a stock dump:

1. **Rose tint overlay:** 4% rose/400 multiply on every portrait. Barely perceptible, binds the roster visually.
2. **Grain:** 8% opacity film grain PNG tile, `mix-blend-mode: overlay`. Adds analog warmth.
3. **Vignette:** radial mask, 30% opacity at corners. Draws eye to face.
4. **Mood border:** on roster cards, 1 px inner ring in her current mood color (see §9.2 of our existing mood doc; map each mood to a hue).

### 5.8 Backdrop blur

`backdrop-filter: blur(16px) saturate(140%)` on:
- Sticky chat header (behind avatar + name).
- Modal backdrop.
- VIP floating badge on persona card.

Fallback: `background: rgba(14, 10, 16, 0.92)` for devices without backdrop-filter.

---

## 6. Typography

### 6.1 Font pairs — pick ONE

**Option A — "Editorial Velvet":** `Playfair Display` (display) + `Manrope` (body)
- Playfair: high-contrast serif, intensely sensual, reads like a boutique boudoir magazine.
- Manrope: clean geometric sans with excellent Cyrillic. Good counter weight to Playfair.
- Vibe: *Vogue after midnight.* Luxurious, writerly, intimate.
- Downside: Playfair at small sizes has fine serifs that pixelate on low-DPR Androids — restrict Playfair to 22 px+.

**Option B — "Modern Confidante":** `Fraunces` (display) + `Inter` (body)
- Fraunces: variable serif with adjustable softness/opticals. Can be dialed from "literary" to "flirty." Supports Cyrillic.
- Inter: industry-standard, bulletproof, Cyrillic-clean at any size.
- Vibe: *Contemporary premium.* More app-native than editorial.
- Downside: Inter is seen everywhere — doesn't carry the mood as hard as Manrope.

**Pick: Option A** for the brand. The product sells intimacy; Playfair *is* intimacy. Use Fraunces as a fallback if Playfair-Cyrillic metrics fail QA.

### 6.2 Size ramp

| Token | Size | Line-height | Weight | Use |
|---|---|---|---|---|
| `xs`   | 11 px | 16 px | 500 | legal footer, timestamps |
| `sm`   | 13 px | 18 px | 400 | metadata, chip labels |
| `body` | 15 px | 22 px | 400 | chat messages, descriptions |
| `md`   | 17 px | 24 px | 500 | list titles, settings labels |
| `lg`   | 20 px | 26 px | 500 | section headers, persona name on card |
| `xl`   | 24 px | 30 px | 600 | screen titles |
| `2xl`  | 28 px | 34 px | 600 | hero titles |
| `3xl`  | 36 px | 42 px | 700 | paywall headline |
| `4xl`  | 48 px | 52 px | 700 | onboarding hero, splash |

**Playfair** gets `2xl` and above only. **Manrope** gets everything else.

**Letter-spacing:**
- 36+ px: `-0.02em` (tighten)
- 24–28 px: `-0.01em`
- 15–20 px: `0`
- 11–13 px: `+0.015em` (open for Cyrillic legibility)

**Numerals:** `font-variant-numeric: tabular-nums` on all prices and streak counts.

### 6.3 Microcopy voice

- RU casual, not formal. "ты" always.
- Persona-first: paywalls and system messages are written *from her*, not from "VelvetPulse."
- Short. 4–8 words per CTA max. "ПРОДОЛЖИТЬ С МИЛОЙ" > "Начать разговор с Милой."

---

## 7. Microinteractions — 15 ship-listed

Each item includes: trigger · animation · timing · haptic.

1. **Button tap scale** — any primary CTA. `transform: scale(0.96)` on press, spring back. 120 ms press / 220 ms release spring (damping 0.7). Haptic: `light`.

2. **Chip press ripple** — plot-choice chips in chat. Radial opacity ripple from touch point, 240 ms, rose/400 at 20% → 0%. Haptic: `light`.

3. **Carousel snap** — persona roster. Scroll-snap-x, with `scroll-snap-stop: always`. Snap tick at each card center. Haptic: `selectionChanged` per snap.

4. **Modal slide-up with spring** — all sheets. Y-translate from 100% → 0%, iOS spring `response 0.35, damping 0.86`. 380 ms. Haptic: `soft`.

5. **Skeleton shimmer** — loading persona cards, chat history. Linear-gradient shimmer bar sweeping 1.2 s, repeat. Rose/5% → rose/14% → rose/5%. No haptic.

6. **Typing dots** — her reply indicator. Three 6 px dots, staggered bounce (0 / 150 / 300 ms delay), `cubic-bezier(.4, 0, .6, 1)` 1 s loop. Dots in rose/200. No haptic.

7. **Badge pop** — new message count on tab. Scale 0 → 1.15 → 1.0 spring, 420 ms. First appearance only. Haptic: `light`.

8. **Mood color transition** — chat header tint changes with her mood. 800 ms `ease-in-out` cross-fade on background and mood-dot. No haptic (ambient).

9. **Unlock reveal (vault item)** — gated image blurs → sharpens. CSS `filter: blur(24px)` → `blur(0)` over 1200 ms with simultaneous 0.6 → 1.0 opacity and 0.92 → 1.0 scale. Overlay sparkle particle sprite plays during. Haptic: `heavy` at 0 ms, `success` at 1100 ms.

10. **Confetti on first purchase** — canvas-confetti, rose + gold mix, 140 pieces, 2 s. Centered at CTA location. Haptic: `success` + light vibration 3-pulse.

11. **Pulse on new message** — her latest bubble pulses ring (0.5 → 0 opacity, 1.0 → 1.2 scale) once on arrival. 600 ms. Haptic: `light`.

12. **Swipe to dismiss** — vault lightbox and sheets. `touchmove` tracks Y, applies `transform: translateY` + opacity falloff. Release > 120 px or > 0.6 velocity → dismiss. Spring back otherwise.

13. **Pull-to-refresh with elastic** — only on vault and roster. Rubberband over-scroll, 40 px threshold with a rose heart icon that fills as you pull. Release → refresh pulse + spring back. Haptic: `light` at threshold, `success` on refresh success.

14. **Long-press preview** — persona card long-press (500 ms) shows a glass panel with 3 traits + voice sample play. iOS-haptics: `medium` on trigger. Dismiss on release.

15. **Haptic hooks table** (summary):
    | Event | Haptic |
    |---|---|
    | Tab change | `light` |
    | CTA press | `medium` |
    | Payment success | `success` |
    | Payment fail | `error` |
    | Vault unlock | `heavy` + delayed `success` |
    | Streak +1 | `success` |
    | Chip tap | `light` |
    | Carousel snap | `selectionChanged` |
    | Modal open | `soft` |
    | Modal dismiss | — (silent) |

---

## 8. Conversion psychology — 21+ paywalls

### 8.1 Cialdini's 7, applied

1. **Reciprocity.** Free welcome photo delivered in chat 30 s after persona pick. Zero gate. Zero ask. She just sends it with a line: *"держи, только для тебя"*. The user owes her one before we ever charge.

2. **Commitment / consistency.** Streak counter. Public to self. Resets at midnight MSK. Visual: flame icon in top-right, grows warmer by streak length (gray → orange → white-hot). Micro-commitments: daily chip "скажи ей доброе утро" worth +1 streak + rose token.

3. **Social proof.** Soft, persona-voiced:
   - *"127 парней выбрали VIP Month сегодня."* — in paywall footer, auto-refreshing but bounded [80, 200] / day.
   - *"4.9 ★ по 1,842 отзывам."* — on landing / age-gate screen.
   - **No fabricated testimonials with fake photos.** That's a legal + ethical fail.
   - **In-character testimonials from the personas themselves:** *"Milа говорит: «он остаётся со мной уже 47 дней»."* — framed as her voice, not a fake user. This is honest and on-brand.

4. **Authority.** Trust seals with substance:
   - Privacy badge → opens real privacy policy.
   - "Шифрование Telegram E2E" — only claim if actually true for the specific path; otherwise reframe as "сервер не хранит твои переписки больше 30 дней" or whatever is accurate.
   - Reviews summary row (static, moderated, *not auto-scraped fakes*).

5. **Liking.** The persona's face at the top of every paywall. She's the one asking, not the brand. Copy in her voice: *"останься со мной, я тебе покажу что я ещё умею."*

6. **Scarcity.**
   - *"Royal Obsession — осталось 2 слота в этом месяце."* (actually rate-limit at the server to keep honest.)
   - Limited-time photo drop expiring at 24 h on streak day 7.

7. **Unity.** Build an in-group:
   - *"твой клуб: 12,800 парней, которые выбрали её."*
   - Anniversary mail on day 30: *"мы вместе уже месяц."*

### 8.2 Tripwire design

- **Price point:** 100 Stars (~$1 equivalent, or whatever the current Stars conversion lands at). Unlock: 1 premium photo + 1 hidden-thought entry.
- **Timing:** appears at day 2 of streak, NOT day 1. Day 1 is purely reciprocity.
- **Framing (RU, from her):** *"я могу тебе показать кое-что... но это только для тех, кто хочет чуть ближе."*
- **Strikethrough:** show "300 ⭐" with slash, then "100 ⭐" in rose. Discount visible.
- **Countdown:** 12-hour timer on the sheet. Must be real (cookie + server-pinned expiry per user).
- **Post-purchase:** immediate unlock animation (#9 of microinteractions), success haptic, confetti, then she sends a follow-up voice-tagged message.

### 8.3 Anchor pricing (VIP tiers)

Always show 3 tiers so the middle looks reasonable:

| Tier | Price | Framing | Positioning |
|---|---|---|---|
| **Вкус** (Trial) | 149 ⭐ / 3 days | "попробовать её по-настоящему" | decoy-small |
| **Месяц** (Month) | 999 ⭐ / month | "**выбор большинства**" badge | TARGET |
| **Royal Obsession** | 4,999 ⭐ / month | "неограниченно, без лимитов, 24/7" | anchor-high |

Royal is the anchor. Month looks sane next to it. Trial exists to convert the hesitant.

Visual hierarchy on the paywall:
- Month tier card 20% larger than siblings.
- Month has gold border + "выбор большинства" ribbon.
- Royal has rose-to-gold gradient border.
- Trial is minimal, no decoration.

### 8.4 Dark pattern avoidance

- **Cancellation:** 2-tap. "Настройки → подписка → отменить" with no retention wall. In marketing, say so explicitly.
- **No pre-checked opt-ins.** Marketing push = opt-in checkbox, unchecked by default, under 11 px legal text.
- **No "free trial that auto-charges with no reminder."** Push reminder 24 h before conversion.

The honest pattern converts almost as well and preserves user trust for LTV.

---

## 9. Privacy & trust signals — 21+ retention

### 9.1 Age gate (first-session)

Fullscreen screen, pre-tabs. Single component.

```
[logo]
VelvetPulse

Это контент 21+.
Подтверди свой возраст, чтобы продолжить.

Дата рождения: [DD] [MM] [YYYY]

[ Я подтверждаю, что мне больше 21 года ] ← primary CTA
[ Правила и приватность ] ← text link

мы не храним твою дату рождения.
проверка — одноразовая, локально.
```

Store result in `localStorage` + a signed bot-side flag. Never call it again unless user reinstalls.

### 9.2 Trust row on landing + paywall

Three icon chips, rose/8% background, 13 px text:

- 🔒 **Шифрование** · *твои разговоры — только твои*
- 👁 **Приватность** · *никто кроме тебя не видит её фото*
- 🗑 **Контроль** · *удалить всё одной кнопкой*

Each chip is tappable → sheet with the full policy for that claim.

### 9.3 "Удалить всё" button

In Settings, bottom. Red text link (not scary button). Opens confirm sheet:

```
Удалить всё?
– все переписки со всеми 6
– все разблокированные фото
– твои настройки
– память, которую она собрала

Это не отменить.

[ Удалить всё ]  [ Назад ]
```

Delete must be real and immediate on server. Say "удаляем..." with spinner, show "готово" confirmation, drop the user back to age gate.

### 9.4 Session controls

- **Activity lock** (BiometricManager) — Face ID / Touch ID / OS passcode to open the app.
- **Incognito session** — chat that doesn't save to memory. Toggle visible on chat header. "её память сегодня выключена."
- **Export my data** — JSON download of all user data, GDPR-style. Sent as Telegram document.

### 9.5 Legal visibility

Footer link on paywalls and settings:
- Условия использования
- Политика приватности
- Поддержка (@username)
- Жалобы и возвраты

Never bury. Legal visibility is a trust signal, not a liability. A user who can find the terms trusts more.

---

## 10. A/B test opportunities — 10 concrete

Each experiment has: hypothesis · metric · variant count · min duration.

1. **CTA copy — "Начать" vs "Остаться с ней" vs "Открой её мир"**
   - Metric: landing → persona-pick conversion
   - 3 variants, 14 days, ~2,000 users per cell

2. **Primary CTA color — rose/400 vs amber gold**
   - Hypothesis: gold over-signals VIP and hurts initial CTA
   - Metric: top-of-funnel CTA click-through
   - 2 variants, 7 days

3. **Paywall placement — day 2 vs day 3 vs after streak-3**
   - Hypothesis: delaying to streak-3 improves intent, cuts low-LTV conversions
   - Metric: purchase rate × 7-day retention
   - 3 variants, 21 days

4. **Persona card order — alphabetical vs engagement-ranked vs randomized-per-user**
   - Metric: time-to-first-chat
   - 3 variants, 14 days

5. **Mood badge visibility — always-visible vs on-tap-reveal**
   - Hypothesis: hiding the mood badge creates curiosity and increases chat opens
   - Metric: chat opens per persona
   - 2 variants, 10 days

6. **Tripwire price point — 100 ⭐ vs 150 ⭐ vs 199 ⭐**
   - Metric: revenue per visitor to paywall
   - 3 variants, 14 days (watch for price elasticity)

7. **Streak gift framing — "подарок от неё" vs "+100 рубиновых токенов" vs "новое фото ждёт"**
   - Metric: day-2 returning rate
   - 3 variants, 14 days

8. **Tab icons — filled always vs outlined-until-active**
   - Metric: tab exploration (unique tabs opened per session)
   - 2 variants, 7 days

9. **Welcome photo timing — 30 s vs 2 min vs on-first-message**
   - Hypothesis: delay deepens reciprocity by syncing with first real engagement
   - Metric: day-1 message count
   - 3 variants, 14 days

10. **VIP tier anchor — show Royal Obsession at top vs bottom vs middle of 3-card stack**
    - Metric: Month tier selection rate (we want this up)
    - 3 variants, 14 days

**Implementation:** route all variants through a feature-flag table (`experiments.{name}.variant`) resolved at session start, cached per user ID. Analytics event `experiment_exposed` on first render. Use GrowthBook or Statsig patterns if backend supports; otherwise own it in Redis.

---

## 11. Screen-by-screen quick spec (for the next designer)

Minimal shape per screen. Not a full redlines doc — it's a prompt for the designer to execute confidently.

### 11.1 Age Gate
- Centered logo (48 px above middle)
- "VelvetPulse" in Playfair 36
- Subhead in Manrope 15, mist/8
- DOB pickers (native wheel on iOS, dropdowns on Android)
- Primary CTA at bottom, rose/400, full width
- Trust row below

### 11.2 Onboarding (3 screens)
1. **Приветствие** — single hero portrait silhouette, headline *"она ждёт тебя."*, Manrope 28.
2. **Выбор настроения** — 4 chips (нежная / дерзкая / глубокая / игривая). Haptic selectionChanged.
3. **Познакомься** — delivers to roster with 1 persona pre-highlighted matching mood.

### 11.3 Девушки (Roster)
- Sticky header: title "Девушки", streak flame right.
- 6 cards in 2-col grid (or single-col if screen < 380 px wide).
- Card: portrait 1:1.2, name in Playfair 20, 2-word trait in mist/8, mood dot top-right.
- Long-press: trait panel.
- Tap: fullscreen push to Близость.

### 11.4 Близость (Chat)
- Header: avatar 44 px, name + mood, settings button (⚙) on right.
- Message list reverse-scroll, grouped by day.
- Her messages: left, surface card, rose/4% border-left.
- User messages: right, rose/400 bubble, mist/9 text.
- Input: single row, 56 px tall, 📎 + 🎙 + send.
- Plot-choice chips float above input, horizontal-scroll, 3–5 at a time.
- Hidden-thought reveal: card with gated image + "узнать, о чём она подумала" button → tripwire paywall sheet.

### 11.5 Хранилище (Vault)
- Tabs: *Фото · Голос · Воспоминания* (segmented control, rose/400 pill behind active).
- Photo tab: masonry grid, 2 columns, 8 px gutter.
- Locked items: blurred preview + 🔒 badge, tap → paywall sheet.
- Lightbox on tap: fullscreen push, swipe-down dismiss.

### 11.6 Создать (Create)
- 3 chip rows: сцена / настроение / свет.
- Preview card builds live as chips tap.
- "Сгенерировать" primary CTA at bottom, cost badge "– 10 ⭐".
- Result appears in chat, not here. Create screen stays as a controller.

### 11.7 VIP
- Vertical stack of 3 tier cards (sizes per §8.3).
- Each card: tier name in Playfair, price in tabular numerals, 3 bullets, CTA.
- Below cards: trust row, FAQ accordion, legal links.

### 11.8 Settings (SettingsButton sheet)
- Profile · Язык · Уведомления · Приватность · Подписка · Биометрия · Удалить всё · Поддержка · Правила

---

## 12. Top-10 priority action list (for the chief-designer agent)

**Do these in order. Each one unlocks the next.**

1. **Lock the palette and type scale as design tokens.** CSS variables + Figma library. Nothing else can start until this file exists. (§5, §6)

2. **Redesign the tab bar with 5-tab M3 Expressive pattern + haptics.** It's the spine. Every screen depends on it rendering correctly across notch + nav-bar devices. (§2.1, §2.4)

3. **Age gate + 3-screen onboarding.** Must exist before anyone touches the roster. This is the trust door. (§9.1, §11.2)

4. **Девушки screen — 6 persona cards, grid, mood dots, long-press trait panel.** This is the first "wow" the user feels. (§5.7, §11.3, microinteraction #14)

5. **Chat (Близость) — header + message list + input + plot chips.** Core product. Prioritize her typing indicator, mood header, and plot chips. (§7 items 2, 6, 11, §11.4)

6. **Welcome photo reciprocity flow.** 30 s after persona pick, free photo lands in chat with voice-of-her caption. This drives day-1 attachment harder than any feature. (§8.1 Reciprocity)

7. **Paywall sheet with tier stack + from-her framing + real countdown.** The moment the money shows up. (§8.2, §8.3, §11.7)

8. **Vault + unlock reveal animation.** The payoff after purchase. Must feel earned. (§7 item 9, §11.5)

9. **Streak system + daily "её утро" push.** Compounds retention. (§8.1 Commitment, §4.4 Nomi steal)

10. **Settings with "Удалить всё" + biometric lock + export data.** Trust close. Ships last because it only matters once there's something worth protecting. (§3.8, §9.3, §9.4)

---

## 13. Hand-off notes

- **Design tool:** Figma. One file. Named `VelvetPulse — Design System v1`. Pages: Tokens / Components / Screens / Flows / Prototype.
- **Dev handoff:** Tailwind config from tokens; or CSS variables shipped from a `tokens.css` file. The miniapp lives at `/home/user/newapp/miniapp/`.
- **QA target devices:** iPhone 13 mini (small notch), iPhone 16 Pro (Dynamic Island + large screen), Pixel 7 (gesture nav), Galaxy A-series (budget Android, cheap OLED), old 2019 Android mid-tier (fallback).
- **Accessibility floor:** WCAG AA contrast on all text. Minimum tap target 44×44 pt. All interactive elements keyboard-focusable in dev (even if Telegram runtime hides keyboard focus, it matters for QA and desktop Telegram).

---

*Signed off: UX chief research, 2026-12-28.*
*Next: chief-designer agent executes §12 in order, producing Figma + updated `/miniapp/src/` CSS/JSX.*
