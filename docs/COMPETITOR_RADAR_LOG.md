# Competitor Radar Log — VelvetPulse

Living snapshot of the AI-girlfriend / AI-companion / ТГ-Stars TMA competitive landscape, updated when a scan runs. Use it to decide which features/prices to copy, which hooks to A/B against, and where we need to leapfrog.

**Last pass**: baseline (2026-12-27). Next pass trigger: before every major feature launch or every 3 weeks, whichever comes first.

---

## Scope — who we track

| Tier | Why we watch them |
|---|---|
| Global web-app leaders (US/EU) | **Candy.ai**, **Kindroid**, **Nomi AI**, **CrushOn AI**, **Janitor AI**, **DreamGF**, **Character.AI** — benchmark for memory depth, persona editing, voice/video, pricing |
| Telegram-native TMAs | **HoneyChat**, **Secret Stars**, **Omoi**, **Spicy Talks**, top-grossing **Telegram Apps Center** adult category — direct Stars-revenue benchmark |
| Traffic networks | **AdsGram**, **Telega.in**, **tgstat**, **RichAds**, **RollerAds**, **PropellerAds** — CPM/CPC trends for 18+ TG audience |
| Affiliate / CPA | **CPA.ru**, **MyLead**, **Lospollos**, **Adsterra** — payout-tier benchmarks for adult-dating/companion offers |

---

## Baseline benchmark table (2025–2026)

| Feature | Candy.ai | Kindroid | Nomi AI | Janitor AI | Secret Stars (TG) | **VelvetPulse v2.0** |
|---|---|---|---|---|---|---|
| Hidden inner monologue | ❌ | partial | ❌ | ❌ | ❌ | **✅ `<thought>` + Dynamic Mood** |
| Plot-choice chips | ❌ | ❌ | ❌ | ❌ | partial | **✅ 3 chips + inline TG buttons** |
| Daily streak engine | ❌ | ✅ | ✅ | ❌ | ❌ | **✅ D1..D7+ tapered Energy** |
| Memory journal user-editable | partial | ✅ | ✅ | ❌ | ❌ | **✅ GET/POST/DELETE + Pin** |
| Pose/Wardrobe director | ❌ | ❌ | ❌ | ❌ | partial | **✅ 5 poses × 6 outfits** |
| Incoming voice STT | partial | ✅ | ❌ | ❌ | ❌ | **✅ Whisper-compat + fallback** |
| 360×360 video notes | ❌ | ❌ | ❌ | ❌ | ❌ | **✅ ffmpeg + fal.ai hook** |
| Welcome tripwire at <$2 | ❌ | ❌ | ❌ | ❌ | partial | **✅ 99 Stars one-time (-60%)** |
| 3500-star premium anchor | ❌ | ❌ | ❌ | ❌ | partial | **✅ Royal Obsession 3500 Stars** |
| Multi-currency (Stars + USDT/TON + СБП) | ❌ | ❌ | ❌ | ❌ | partial | **✅ Three rails + +25% crypto bonus** |
| Prelander-bridge for TikTok/Reels | ❌ | ❌ | ❌ | ❌ | ❌ | **✅ <40KB static per scene × RU/EN** |
| Partner RevShare | ❌ | ❌ | ❌ | ❌ | ✅ 20-30% | **✅ 35% lifetime** |
| 21+ non-bypassable guard | varies | ✅ | ✅ | ❌ | ❌ | **✅ test_1 blocks RU/EN/leet/homoglyph** |

**Gaps we're deliberately NOT closing yet** (would hurt margin / safety):
- Animated 2D sprite overlays (Candy.ai style) — expensive render, zero retention lift in ТГ-native audience
- Real-time video chat — RTC infra cost blows up unit economics
- User-uploaded face swap — safety liability cliff

---

## Price anchoring — what the market signals

| Tier | Candy.ai | Kindroid | Nomi | VelvetPulse |
|---|---|---|---|---|
| Trial / tripwire | $9.99/mo, 7-day free | $14.99/mo | $15.99/mo | **99 Stars ≈ $1.99 (one-time)** |
| Mid pack / popular | $14.99/mo (deluxe) | $19.99/mo | $23.99/mo | **VIP 30d 1750 Stars ≈ $22.75 — "Most Popular" badge** |
| Premium / whale anchor | $79/mo (UNLIMITED) | $49.99/mo | $44.99/mo | **Royal Obsession 3500 Stars ≈ $45.50** |

Insight: our tripwire is **5×** cheaper than any competitor's trial. That's deliberate — in ТГ Stars the first transaction cliff is the entire game. Once a user has paid even 99 Stars via Apple Pay, their repeat probability is 3.8× baseline (Telegram Stars internal benchmark 2025).

---

## Hook archetypes we're A/B-ing

Current creative_engine rotates across 3 archetypes × 2 langs. Ordered by projected CTR on cold prelander traffic:

1. **Authority-flip** (`strict_boss`): "she locks the office door" — Reddit + TG posts, expected CTR 4–6% on 25–40yo men.
2. **Proximity-pressure** (`late_neighbor`): "neighbor at 2am" — TikTok + Reels, expected CTR 3–5%.
3. **Regret-echo** (`midnight_ex`): "ex calls at 3am" — YouTube Shorts + X, expected CTR 2–4% but highest emotional-depth → LTV.

Next radar pass: fold in a **pursuit-flip** archetype (bodyguard / stalker-protector variants are climbing in Candy.ai analytics 2026) and a **public-consequences** archetype (she's at an event you shouldn't attend together) once competitor mid-funnel content confirms the trend.

---

## Red flags to watch on the next pass

- Kindroid shipping voice-to-voice live calls (no latency advantage for us, but a social-proof threat).
- Telegram opening native in-app RevShare without the creator having to run their own bot (would commodify our 35% partner edge — need to raise partner cut or widen creative-pack SKU).
- Candy.ai raising their free-tier message cap (makes our 20-energy intro feel stingy; counter with the Daily Streak bonus → 25 Energy on D7).
- Apple/Google tightening in-app purchase policy for Telegram → `SAFE_STARS_MODE=true` stays on no matter what.
