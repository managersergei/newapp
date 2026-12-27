# Expanded Traffic Sources Playbook — VelvetPulse

Beyond the four coded publishers (`tg_showcase`, `reddit_poster`, `x_poster`, and the prelander bridge), these are the research-tier channels we open in priority order. Each has: **audience shape, cost profile, bookable action, risk, and a kill criterion**.

Reference during the weekly growth planning call. When a channel clears >$0.35 RPV for 14 days, graduate it into a coded publisher under `traffic_infra/publishers/`.

---

## Tier A — fastest payback, start here

### 1. Reddit (organic, NSFW-opt-in subs)
- **Audience**: EN-speaking men 20–45, already comfortable with AI companions.
- **Cost**: free + farmed Reddit accounts @ ~$5–$15/acc (500+ karma).
- **Action**: `reddit_plan.json` from `python -m traffic_infra.publishers.reddit_poster`. Target subs (approved manually): `r/AICompanion`, `r/replika`, `r/ChaiAI`, `r/janitorai_official`, `r/aidungeon`, `r/AIgirlfriend` (NSFW), `r/NSFW_AI` (NSFW), `r/AdultStories` (NSFW). Rotate headlines, 1 post per sub per 24h.
- **Risk**: subreddit-specific self-promo bans. **Kill** if 3 sequential posts get removed inside the same sub.

### 2. X / Twitter (NSFW-allowed since April 2025)
- **Audience**: 18–40, split US/EU/RU, discovery via hashtags + promoted Reels.
- **Cost**: free + optional Premium ($8/mo) for visibility boost.
- **Action**: `x_plan.json` dispatcher. Flag account as NSFW in Settings → Privacy → Sensitive Content.
- **Risk**: new-account shadow-ban within 48h if you post >5 same-day. Space to 3 slots/day during weeks 1–2.
- **Kill**: account drops to <100 impressions/post for 5 posts straight → burn and start a new one.

### 3. YouTube Shorts (vertical 9:16 MP4 reel)
- **Audience**: 16–35, cold discovery — strong funnel top; our minimum-age cut keeps us only pointing at 21+ in the bio.
- **Cost**: free + farmed warmed accounts.
- **Action**: same 9:16 MP4s from `data/traffic_pack_week1/creatives/shorts/`. Bio link → `Linktree` → prelander (never direct t.me).
- **Risk**: NSFW adjacency flags. Keep videos SFW/suggestive, no nudity.
- **Kill**: 2 strikes in a channel → burn.

### 4. TikTok
- **Audience**: 18–30, iOS-heavy, discovery via sound+hashtag.
- **Cost**: free + warmed accounts + residential IP (critical).
- **Action**: same MP4s. Prelander URL in bio via Linktree/Beacons. Hashtags: `#AIcompanion #AIgirlfriend #telegrambot #21plus` (lighter in RU).
- **Risk**: shadow-ban from day-1 posting. Warmup = 10 days (see `accounts_farm/warmup_schedules.json`).
- **Kill**: posts stuck at <300 views for 5 straight → burn.

---

## Tier B — slower, compounding

### 5. Pinterest
- **Audience**: 25–45, female-skew helpful counter-balance in demographic mix; male niches still active for aesthetic boudoir.
- **Cost**: free + 1 verified account.
- **Action**: pin the `showcase` posters from `data/traffic_pack_week1/creatives/showcase/` with the prelander URL. Boards: "Nighttime aesthetic", "Companion vibes", "Boudoir mood".
- **Risk**: content moderation on adult. Stay SFW.
- **Kill**: impressions flatline below 50/pin after 3 weeks.

### 6. Quora + Reddit Q&A
- **Audience**: searchers googling "best AI girlfriend 2026", "what is Candy.ai alternative" — highest LTV tier.
- **Cost**: free + 1 account per platform.
- **Action**: long thoughtful answers (300+ words) ending with "I personally use …" and the prelander URL.
- **Risk**: mods flag self-promo. Earn 20+ comment karma first, keep self-promo to <10% of your contributions.
- **Kill**: account gets shadowbanned/`[removed]` on 3 straight.

### 7. Discord communities (self-promo channels only)
- **Audience**: AI enthusiasts + NSFW RP communities.
- **Cost**: free + manual DM campaigns.
- **Action**: identified allow-listed servers only — AI Characters Lab, OpenRouter community, janitor AI servers, Replika alternatives server. Use `#self-promo` channels, never main.
- **Risk**: hard ban if you cold-DM. Only post in designated channels.
- **Kill**: no clicks after 10 posts.

### 8. F95zone / 4chan /b/, /aco/
- **Audience**: adult-content enthusiasts, tech-savvy, high conversion to tripwire.
- **Cost**: free + VPN.
- **Action**: thread-format posts with "mini review" + screenshots + the prelander URL.
- **Risk**: threads get derailed or deleted quickly; avoid any underage adjacency — 4chan autoflag is unforgiving.
- **Kill**: first thread deleted → re-evaluate framing, 3 deletions → stop.

---

## Tier C — paid, scale once Tier A is proven

### 9. Telegram Ads (official self-serve)
- **Audience**: 18+ TG users in any country/language targeting.
- **Cost**: €2 min CPM, €2M min campaign deposit (reducible via Aggregators like OficMarketing or Jet-Social).
- **Action**: Target our showcase channel (`SHOWCASE_CHANNEL_ID`). Creative = 160-char copy + prelander URL (NOT t.me — Telegram Ads clips t.me/ for non-partners).
- **Risk**: expensive if your showcase channel subscriber growth doesn't compound. Need ≥5% subscribe rate on ad clicks.
- **Kill**: subscribe CPM > €8 for 2 consecutive days.

### 10. Telega.in / tgstat.ru / AdsGram / RichAds (seed buys)
- **Audience**: subs of niche adult/dating TG channels.
- **Cost**: 500–5000₽ per post in a mid-sized channel.
- **Action**: identify channels with 10k–100k subs and <5% bot %. Post our best-performing showcase piece + prelander link. Negotiate per-post or CPC.
- **Risk**: fake sub counts. Verify via tgstat.ru engagement % before spending.
- **Kill**: single buy at <0.5% CTR → don't repeat that channel.

### 11. Push networks — RollerAds / PropellerAds / Adsterra
- **Audience**: adult-cluster push subscribers globally (hundreds of millions, mostly low-intent).
- **Cost**: $0.003–$0.015 CPC, geo-dependent.
- **Action**: run a self-serve campaign pointing at `data/traffic_pack_week1/prelanders/<slug>_<lang>/` with `utm_source=push_rolleads`. Expect CR to tripwire ~0.4-0.9%.
- **Risk**: traffic quality is low; CR to paid is weakest of all channels. Only run after Tier A clears $0.35 RPV so you have a baseline to beat.
- **Kill**: 10,000 clicks with RPV < $0.10.

### 12. Affiliate / CPA networks — CPA.ru, MyLead, Lospollos, Adsterra
- **Audience**: arbitrageurs with their own farmed accounts and traffic streams.
- **Cost**: 35% RevShare (our standing partner rate).
- **Action**: list the offer with the `partner_kit/pack_builder.py`-generated ZIPs. Each pack arrives at the arbitrageur with a baked `partner<id>` — attribution closes automatically via `app/bot/deeplink.py`.
- **Risk**: fraudulent lead injection. Our `test_19` SCALE/KILL verdict runs daily — a partner feeding bot traffic will trip KILL and shut their payout off.
- **Kill**: a partner_id with 300+ starts and 0 paid for 48h → suspend payouts, investigate.

---

## Tier D — compounding / long-tail

### 13. SEO cluster — "AI girlfriend 2026", "Candy.ai alternative", "Nomi AI vs Kindroid"
- **Action**: Medium / Dev.to / Reddit AMAs / Substack with 2000-word educational pieces ranking AI companion products (we obviously win). Internal link to prelander.
- **Payback**: 3–6 months. Real.
- **Risk**: Google Helpful-Content updates. Write for humans.

### 14. Email + lead-magnet
- **Action**: Mailerlite/Resend list, PDF lead magnet "50 Adult RP prompts for AI companions". Opt-in form on our marketing site, funnel to prelander + welcome discount.
- **Payback**: 6-week nurture curve, ~20-40% open rate on adult niches, 2-5% click to prelander.

### 15. SimilarWeb competitor radar (intelligence, not traffic)
- **Action**: monthly scrape Candy.ai, Kindroid, Nomi — see their top referral domains. Chase the same sources with our prelanders.

---

## Per-source gating

Every source gets its own `source_tag` in the deeplink. That means:

```
https://your-domain/v/strict_boss/en/?utm_source=tiktok_us&partner=42
                                         |             |     |
                                         |             |     +-- Partner's 35% RevShare, closed by deeplink.py
                                         |             +-- the specific channel/geo bucket
                                         +-- which prelander variant
```

`traffic_infra/optimizer/funnel_analyzer.py` groups `User.source_tag` and emits SCALE/KILL/WATCH per bucket. Run it daily; prune KILL buckets, scale SCALE buckets by 3 new creative variants + 2 new account intakes.
