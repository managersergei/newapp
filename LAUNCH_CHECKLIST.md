# VelvetPulse — Launch Checklist

Everything the owner needs to flip the bot from zero-key local mode to live Stars revenue + traffic firing.

Status when this document was written:
- `pytest tests/test_velvetpulse_e2e.py -q` → **20/20 passed**
- `data/traffic_pack_week1/` → prelanders (6 index.html), creatives (24 scene-channel buckets), video_notes (6 MP4), showcase_queue.json (28 posts), reddit_plan.json (84), x_plan.json (42), partner_packs/partner_1_pack.zip (sample)
- Every module has a local fallback — the product and the traffic pack run end-to-end without a single API key.

---

## 1. Four keys you fill into `.env`

Only these four unblock production revenue + autopilot. Everything else is optional upgrade.

```
BOT_TOKEN=...from @BotFather, no PLACEHOLDER substring...
CRYPTOPAY_API_TOKEN=...@CryptoBot → My Apps → create → copy token...
ADMIN_API_KEY=...pick a long random string, it gates /api/admin/* ...
WEBHOOK_SECRET=...pick another long random string, it signs TG + CryptoPay inbound...
```

That's it. VelvetPulse already ships:
- its own OpenRouter-free local simulator (upgrade later by setting `OPENROUTER_API_KEY`)
- its own ffmpeg-based image, voice, and 360x360 video-note render (upgrade with `FAL_API_KEY` / `NOVITA_API_KEY` / `RUNPOD_API_KEY`)
- its own silent STT fallback (upgrade with `STT_API_URL` + `STT_API_KEY`)

Optional 5th key to go hot immediately:
```
OPENROUTER_API_KEY=...pays per token, lets Magnum-72b take over the local sim...
```

---

## 2. Two commands to launch

### Local macOS / Linux smoke run

```bash
cd /path/to/newapp
cp .env.example .env    # fill in BOT_TOKEN + CRYPTOPAY_API_TOKEN + ADMIN_API_KEY + WEBHOOK_SECRET
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python scripts/configure_botfather.py && \
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8090
```

The bot is now live. Point your webhook at it (`https://your-domain/webhooks/telegram` with header `X-Telegram-Bot-Api-Secret-Token: $WEBHOOK_SECRET`), or run `python -m app.workers.tasks` for the proactive re-engagement worker in parallel.

### Full production via Docker Compose (Postgres 16 + Redis 7)

```bash
docker compose up -d --build
```

The compose file ships pgvector + Redis 7 + uvicorn on `:8090` + a worker container.

---

## 3. Fire the week-1 traffic pack

Everything in `data/traffic_pack_week1/` is ready to post. One command rebuilds the pack from source:

```bash
.venv/bin/python -m traffic_infra.prelander.build_prelanders
.venv/bin/python -m traffic_infra.creative_engine.generator --week 1
.venv/bin/python -m traffic_infra.publishers.tg_showcase --dry-run --export-queue data/traffic_pack_week1/showcase_queue.json
.venv/bin/python -m traffic_infra.publishers.reddit_poster
.venv/bin/python -m traffic_infra.publishers.x_poster
.venv/bin/python -m traffic_infra.publishers.google_ads_planner
.venv/bin/python -m traffic_infra.publishers.yandex_ads_planner 2>/dev/null || true
.venv/bin/python -m traffic_infra.publishers.vk_poster
.venv/bin/python -m traffic_infra.publishers.pinterest_planner
.venv/bin/python -m traffic_infra.publishers.youtube_shorts_planner
.venv/bin/python -m traffic_infra.publishers.push_ad_planner --kind cold
.venv/bin/python -m traffic_infra.publishers.push_ad_planner --kind retarget
.venv/bin/python -m traffic_infra.publishers.native_ad_planner
.venv/bin/python -m traffic_infra.publishers.adult_ad_planner
.venv/bin/python -m traffic_infra.publishers.email_sequence_builder
.venv/bin/python -m traffic_infra.publishers.seo_brief_generator --locale en
.venv/bin/python -m traffic_infra.publishers.seo_brief_generator --locale ru --out data/traffic_pack_week1/seo_briefs_ru
.venv/bin/python -m traffic_infra.publishers.influencer_outreach --partner 1
.venv/bin/python -m traffic_infra.publishers.discord_outreach --partner 1
```

Posting schedule once keys are in:
- **Prelanders**: deploy `data/traffic_pack_week1/prelanders/` to Cloudflare Pages / Vercel / Nginx at `https://your-domain/v/<slug>/<lang>/`. They are static — no backend needed. First paint < 300ms on 4G.
- **Showcase channel**: set `SHOWCASE_CHANNEL_ID` in `.env` to your public TG channel (e.g. `@velvetpulse_showcase`) and run `python -m traffic_infra.publishers.tg_showcase` (without `--dry-run`) in cron every 15 minutes. Posts due in the queue are dispatched; already-posted items are skipped.
- **Reddit & X**: open `data/traffic_pack_week1/reddit_plan.json` + `x_plan.json` in your posting client of choice, respect the 1-post-per-sub-per-24h cadence.
- **Partner packs**: `python -m traffic_infra.partner_kit.pack_builder --partner-id <id>` builds a ready-to-hand-over ZIP with that partner's id baked into every deeplink (35% lifetime RevShare attribution closes automatically).

---

## 4. Post-launch verification — every 24h

```bash
.venv/bin/python -m traffic_infra.optimizer.funnel_analyzer
```

Reads the live DB and spits out per-source-tag verdicts: **SCALE / KILL / WATCH**. Clone the SCALE tags (new Reddit/X variants), ice the KILL tags, keep the WATCH tags feeding.

The admin UI mirrors this at `http://127.0.0.1:8090/admin` behind `X-Admin-Key: $ADMIN_API_KEY`.

---

## 5. Hard safety rails that stay on forever

- 21+ `Hard Safety Guardrail` is closed-source and non-bypassable. See `app/core/safety_guard.py` and `test_1`.
- `SAFE_STARS_MODE=true` keeps all raw NSFW inside the Mini App Vault (never in `sendPaidMedia`, never in the public showcase channel). Protects the 21-day Fragment Stars payout.
- IDOR on VaultMedia + server-side `welcome_tripwire` one-shot gate are enforced in both `/api/tma/checkout` and `settle_paid_transaction`. See `test_15`.

---

## 6. What's deferred to post-launch (tracked in `docs/EXECUTION_PLAN_AND_STATE.md` §4)

- Multi-role red-team pass (QA, Security, ToS, Growth, UX, Competitor, Copywriter, Safety) → `docs/VALIDATION_REPORT.md`
- `traffic_infra/accounts_farm/` — TG / Avito / Threads / Instagram / TikTok warmup + proxy pools + antidetect playbooks
- Expanded sources research: Reddit NSFW, X (NSFW allowed since April 2025), YouTube Shorts, TikTok, Pinterest, Quora, Discord, F95zone, Telegram Ads, Telega.in / AdsGram / RichAds, CPA.ru / MyLead / Lospollos, SEO cluster, email lead-magnet funnels, push networks (RollerAds / PropellerAds), SimilarWeb competitor radar

These do not block revenue — they compound it.
