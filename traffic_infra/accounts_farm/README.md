# traffic_infra/accounts_farm/

Playbooks + utilities for buying, warming and operating accounts across the channels VelvetPulse monetizes.

## What's in this folder

- `proxy_pool.py` — stateful ProxyPool abstraction. Load SOCKS5/residential proxies, bind 1:1 to an account_tag, track `clean → warming → active` promotion, auto-burn after 5 consecutive failures. Persists to `data/accounts_farm/proxies.json`.
- `creative_rotation.py` — rotation tracker so a single creative never gets posted by more than 3 accounts per channel inside a 24h window. Persists to `data/accounts_farm/creative_rotation.json`.
- `warmup_schedules.json` — day-by-day warmup plans per channel (TG, IG, TikTok, Threads, Reddit, X, Avito).
- `posting_slots.json` — prime-time posting slots per channel × audience region (US / EU / RU).
- `antidetect_profiles.md` — hardened settings cheat-sheet for Dolphin{anty} / AdsPower / Multilogin / GoLogin.
- `README.md` — this file.

## The 10 commandments of the farm

1. **1:1:1 binding** — one account, one proxy, one antidetect profile. Burn all three together when any is lost.
2. **Residential > Datacenter** for mobile-first platforms (IG, TikTok). Datacenter is OK for TG, Reddit, X.
3. **Never paste `t.me/` directly on IG, TikTok, Reels** — always route through `data/traffic_pack_week1/prelanders/` deployed to Cloudflare Pages or Vercel.
4. **Warm before you post.** TikTok wants 10 days of passive browsing. IG wants 7. Jump in on day 1 = immediate shadow-ban.
5. **One creative, max 3 accounts, same 24h window, same channel.** Enforced by `creative_rotation.py`.
6. **UTM + partner id propagate from prelander → bot** automatically via `app/bot/deeplink.parse_start_arg`. Don't rewrite the deeplink format in the farm.
7. **Never run two accounts on the same antidetect profile in parallel.** Space sessions ≥3 min apart.
8. **Never use the operator machine's real browser to login to any farmed account.** Ever.
9. **Verify leak surface before posting** (see `antidetect_profiles.md` — WebRTC, canvas, IP, timezone).
10. **Per-channel ToS** — Reddit opt-in NSFW on account settings; X post NSFW only after flagging account as adult; TikTok keeps zero NSFW ever (hints only, link in bio).

## Hooking the proxy pool into the publishers

Future wire: `traffic_infra/publishers/tg_showcase.py` and the Reddit/X posters already accept a `--dry-run` + `--export-queue` flow. To actually post live from a farmed account, wrap the dispatch step with:

```python
from traffic_infra.accounts_farm import ProxyPool, CreativeRotationTracker, pick_creative_for_account

pool = ProxyPool()
rotation = CreativeRotationTracker()

proxy = pool.pick(channel="x")
assert proxy, "no eligible X proxy"
chosen = pick_creative_for_account(candidate_paths, channel="x", account_tag=proxy.account_tag, tracker=rotation)
# ... use `proxy.url` as the HTTPX proxy for the posting client; rotation.record_use(chosen, "x", proxy.account_tag) + rotation.save()
```

## Where account purchases plug in

Account intake schema (what you ask the vendor for):

- **Telegram**: TDATA folder or Pyrogram/Telethon session_string. 7+ days old. SMS/call accepted.
- **Instagram**: username+password+2FA-off, warmed for 7 days (operator provides the warmup, not the vendor).
- **TikTok**: iOS-account history 30+ days, warmed US/EU residential.
- **X**: 90-day-old account, residual IP, 2FA-off.
- **Reddit**: 500+ karma, NSFW opt-in enabled.
- **Avito**: verified RU phone, clean account, no prior listings.
- **Threads**: fresh if tied to an already-warm IG parent; don't buy standalone.

Store all account secrets **outside this repo** in an encrypted vault (age / sops / Vault) — the farm tooling only reads a filesystem mount like `/secrets/accounts_farm/` at runtime.
