# Changelog

All notable changes to VelvetPulse are tracked here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [1.3.0] — 2026-12-28

### Added
- **Analytics instrumentation** (`app/core/analytics.py`) — append-only JSONL
  event log at `data/analytics.jsonl`, with 20 canonical events wired into
  start / girl pick / message turn / paywall / invoice / settlement / VIP /
  vault unlock / promo / moderation / feedback. Tail viewer at
  `/api/admin/events`.
- **Error tracking** (`app/core/errors.py`) — unhandled-exception capture into
  `data/errors.jsonl` with signature-keyed rate-limited Telegram DMs to
  `OWNER_TG_CHAT_ID`. FastAPI handler installed in main.
- **Daily digest** (`scripts/daily_digest.py`) — one-screen markdown summary of
  the trailing 24h, dispatched to the owner via DM. Runs daily at 09:00 UTC
  from the in-process scheduler; also runnable as CLI.
- **Feature flags** (`app/core/flags.py`) — env > disk > default resolution
  with stable per-user bucketing. Admin UI at `/api/admin/flags`.
- **Promo codes** (`app/billing/promo.py` + `/api/admin/promo`) — operator-
  created codes for energy / VIP days / percent discount. User redeems via
  `/promo <CODE>` in the bot.
- **Referral landing** `/go/<code>` — short link that fires a
  `partner_shared` analytics event and bounces to the bot with
  `start=ref_<code>`.
- **Content moderation queue** (`app/core/moderation.py`) — soft-blocked AI
  replies logged to `data/moderation_queue.jsonl`, replaced with an
  in-character safe pivot line. Admin review at `/api/admin/moderation`.
- **Backup** (`scripts/backup_db.sh`) — SQLite `.backup` + JSONL snapshot
  into `data/backups/YYYY-MM-DD.tar.gz`, rotation keeps last 14. Scheduled
  daily from the in-process scheduler.
- **Health watchdog** (`scripts/watchdog.py`) — polls `/health`, alerts the
  owner after 3 consecutive failures. Can run as sidecar or cron.
- **Legal / trust pages** — `/privacy`, `/terms`, `/2257` (US age-verification
  non-applicability statement for AI-generated imagery). Also `/robots.txt`
  and `/sitemap.xml`.
- **Prometheus-style metrics** — `/metrics` exposes net revenue, user counts,
  messages, vault photos, safety-filter triggers, and the 24h event mix.
- **Graceful shutdown** — `@app.on_event("shutdown")` cancels the scheduler
  task and disposes the DB engine before uvicorn closes.
- **In-bot `/feedback`** — single-message capture into `data/feedback.jsonl`
  with owner review at `/api/admin/feedback`.
- **CHANGELOG.md + VERSION** — stamps the current release.

### Changed
- Settlement path in `app/billing/ledger.py` now fires `payment_settled`,
  `vip_activated`, and `vault_unlocked` analytics events on every successful
  settlement.
- `app/bot/setup.py` includes the new `handlers_ops` router.

## [1.2.0] — prior to this release
- Autonomous Telegram AI companion with persona memory, voice notes, paid
  media vault, Stars + CryptoPay + SBP billing, intimacy XP, partner revshare,
  proactive re-engagement sweeps.
