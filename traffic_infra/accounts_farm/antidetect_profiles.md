# Antidetect profile cheat-sheet (Dolphin{anty} / AdsPower / Multilogin / GoLogin)

Goal: every farmed account looks and smells like a single real person on a single real device, so Meta/TikTok/Reddit anti-bot never clusters them with your other accounts.

## Mandatory per-account settings

| Setting | Rule |
|---|---|
| User-Agent | Match the device fingerprint. iOS accounts get iOS Safari; Android get the current Chrome Android. Never desktop UA on mobile-only platforms (TikTok/IG). |
| Timezone | Match the proxy's region. US-residential proxy → `America/New_York` or `America/Los_Angeles`. Never leave as the operator's timezone. |
| Screen resolution | iPhone 15 Pro (393×852), Pixel 8 (412×915), or iPad 11 (820×1180). Pick one per account and keep it stable. |
| WebGL / Canvas | Enable randomized noise but pin the seed inside the profile so it's the SAME noise every session for that account. |
| Fonts | Match platform — iOS: SF Pro, Avenir, Georgia; Android: Roboto, Noto Sans. Never leave Windows fonts on mobile profiles. |
| Languages | `Accept-Language` matches account region, e.g. `en-US,en;q=0.9` for US. Never leave your native locale on a different-region account. |
| WebRTC | **Disabled** (do NOT leak the real IP). |
| Geolocation | Match proxy's region. If permission is prompted, set a lat/lng inside the proxy city with a small random jitter. |
| Battery | Spoofed — never show 100% constantly. |
| Audio context | Randomized noise, pinned per account. |
| Hardware concurrency | 4 or 8 — never 16 (operator machine). |

## Account → proxy → device binding (1:1:1)

- Every account owns exactly one proxy and one antidetect profile. If an account is banned, burn its proxy and its profile together.
- Never log into account A and then account B from the same profile, even "just once". Re-binding kills every account you ever opened in that session.
- Operator machine never logs into any farmed account directly. Only through the antidetect browser.

## Device-fingerprint minefield (common dumb mistakes)

1. **Pasting** anything into mobile-platform logins — IG/TikTok fingerprint paste vs native typing. Type slowly, with pauses.
2. Same screen resolution across 20 accounts — means they're all Dolphin profiles with default params. Randomize at intake.
3. Browser extension list leaking the same ad-blocker across accounts. Antidetect browsers hide this but not all of them do; verify with `https://browserleaks.com/` inside the profile before you post.
4. Running two accounts on the same antidetect at the same moment — shared peer-ID in WebSockets. Space account sessions by ≥3 minutes.

## Verification before you fire the account for real

Open these inside the antidetect profile and confirm the leak surface is clean:

- `https://browserleaks.com/webrtc` — must not show the real IP.
- `https://browserleaks.com/canvas` — hash should match a region-typical cluster, not a Dolphin default.
- `https://ipleak.net` — IP+timezone+geo must all match the account's region.
- `https://amiunique.org/fingerprint` — should NOT say "unique in our dataset" (that's a red flag); you want to be unremarkable.
