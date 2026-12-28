# Traffic Master Playbook — VelvetPulse

Канонический справочник всех каналов, с которых мы можем вытащить целевой трафик. Каждый канал: аудитория, стоимость, действие (кодированное у нас / ручной плейбук / отложено), риск, kill criterion, ссылка на гипотезу в [`TRAFFIC_HYPOTHESES.md`](TRAFFIC_HYPOTHESES.md).

Группировка по 10 тирам — от самого близкого и дешёвого к самому дорогому/рискованному.

> **Правило 0.** Всё, что уходит в соцсеть мобильного формата (TikTok, Reels, Shorts), идёт через прелендер в `data/traffic_pack_week1/prelanders/`. Никаких `t.me/` в open text — всегда через prelander с `?utm_source=<канал>&partner=<id>`.

---

## Tier 1 — Прямой SEO / Search (высокий intent, компаундится)

| № | Канал | Аудитория | Стоимость | Статус в проекте | Риск | Kill criterion | Гипотеза |
|---|---|---|---|---|---|---|---|
| 1.1 | **Google Search (organic SEO)** | Люди гуглящие "AI girlfriend 2026", "Candy.ai alternative" — максимально горячие | Контентная работа ~$500-2000/статья | `traffic_infra/research/seo_keywords.yaml` + brief generator | Google Helpful-Content apdates | 6 месяцев без Top-20 по основному кластеру | H-01 |
| 1.2 | **Bing / Yandex** | 10–20% search share в US + 60%+ в RU | Общий с SEO | Включено в SEO keywords через `locale` поле | — | — | H-01 |
| 1.3 | **Google Ads — low-intent keywords** | Прямой поисковый трафик | $0.15-0.60 CPC в adult-adjacent кластере | `publishers/google_ads_planner.py` (dry-run кейворды + копи) | Policy ban для AI girlfriend | CPL > $3 после 500 кликов | H-02 |
| 1.4 | **Yandex Direct (RU)** | СНГ-рынок | ₽8-25 CPC | Keyword list в `research/yandex_keywords.yaml` | NSFW модерация | — | H-02 |
| 1.5 | **SEO long-tail blog posts (Medium / Dev.to / Substack)** | Люди ищущие сравнение, обзор, мнение | Время писателя | `publishers/seo_brief_generator.py` → 3k-word briefs | Account bans | — | H-03 |

## Tier 2 — Organic social (бесплатно, масштабируется прогревом аккаунтов)

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 2.1 | **TikTok** | 18-30 мобильный, cold discovery | Free + warmed account | `creative_engine/generator.py` рендерит 9:16; `accounts_farm/warmup_schedules.json` 10 дней | Shadow-ban с 1-го дня | <300 views после 5 постов | H-04 |
| 2.2 | **Instagram Reels** | 20-40 мобильный, сильный retarget pixel | Free | Same creatives | NSFW flagging | 2 strikes | H-04 |
| 2.3 | **YouTube Shorts** | 16-35, глобальный discovery | Free | `publishers/youtube_shorts_planner.py` | Adjacency flags | 2 strikes | H-05 |
| 2.4 | **X / Twitter** | 18-45, NSFW allowed с апр. 2025 | Free + optional $8 Premium | `publishers/x_poster.py` | Shadow-ban new acc | <100 impressions × 5 постов | H-06 |
| 2.5 | **Threads (Meta)** | IG migrants, text-first | Free | Manual playbook в `accounts_farm/warmup_schedules.json` | Soft NSFW policy | — | H-07 |
| 2.6 | **Pinterest** | 25-45, aesthetic/boudoir | Free | `publishers/pinterest_planner.py` | Adult content gate | <50 impressions/pin после 3 недель | H-08 |
| 2.7 | **Reddit** | 20-45 EN-speaking, AI-companion aware | Free + farmed acc $5-$15 | `publishers/reddit_poster.py` (36 headline variants) | Sub-specific self-promo ban | 3 посл. removals в сабе | H-09 |
| 2.8 | **VK (RU)** | 18-45 СНГ, text+image feed | Free + warm acc | `publishers/vk_poster.py` dry-run | NSFW модерация | — | H-10 |
| 2.9 | **Одноклассники (RU)** | 30-55 СНГ, более старая | Free | Manual playbook | — | — | H-10 |
| 2.10 | **Dzen (Yandex) — text/blog platform** | RU, cross-promo с Yandex Search | Free | `publishers/seo_brief_generator.py` с `locale=ru` | — | — | H-11 |
| 2.11 | **Pikabu (RU)** | 20-35, text + meme | Free + warm acc | Manual playbook | Self-promo ban | — | H-11 |
| 2.12 | **Mastodon / Bluesky** | Nerdy early-adopter 25-40 | Free | Manual, low-leverage | — | — | — |
| 2.13 | **Facebook organic** | 30-55, broad | Free | Low ROI для AI-companion, deferred | NSFW ban | — | — |

## Tier 3 — Comment-driven / Q&A (medium intent, компаундится)

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 3.1 | **Quora** | Searchers for "best AI girlfriend" | Free | Manual + playbook | Self-promo ban | <50 views on 3 answers | H-12 |
| 3.2 | **Yandex Q&A (yandex.ru/q)** | RU searchers | Free | Manual | — | — | H-12 |
| 3.3 | **Stack Exchange adjacent (Personal Finance SE on CRM?)** | Low fit | Free | Deferred | — | — | — |
| 3.4 | **Reddit Q&A (r/AskReddit tangent)** | Soft intent | Free | Manual | — | — | H-12 |
| 3.5 | **Hacker News / Product Hunt / DEV.to** | Tech early adopters | Free | Manual Show-HN / PH launch | Negative reception | downvoted below 20 points | H-13 |

## Tier 4 — Niche adult communities (high intent, strict ToS)

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 4.1 | **F95zone** | Adult game/AI RP enthusiasts | Free + VPN | Manual thread playbook | Thread deletion | first thread deleted → re-frame, 3 deletions → stop | H-14 |
| 4.2 | **4chan /b/ /aco/** | Adult, meme-driven | Free + VPN | Manual | Autoflag | — | H-14 |
| 4.3 | **Fetlife** | Kink community, 25-50 | Free | Manual, extremely careful self-promo (community only) | Account ban | 2 strikes | H-15 |
| 4.4 | **ATFBooru / E-Hentai forums** | Niche NSFW | Free | Deferred (anti-spam strong) | — | — | — |
| 4.5 | **OnlyFans / Fansly comment leeching** | Adult creators + followers | Free + risk of ban | Deferred (TOS violation) | — | — | — |
| 4.6 | **Reddit NSFW comment leeching** | Adult followers of top NSFW subs | Free | Manual + anti-ban | Ban | — | — |

## Tier 5 — Discord / Telegram / VK чаты (community)

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 5.1 | **Discord — AI + RP servers** | 16-35 global (18+ enforced on us) | Free + manual DM | `publishers/discord_outreach.py` + shortlist | Hard ban on cold DM | — | H-16 |
| 5.2 | **Telegram chats / groups (not just channels)** | 18-45 RU + global | Free + warm acc | Manual playbook + `accounts_farm/warmup_schedules.json` | Group ban | — | H-16 |
| 5.3 | **VK чаты / сообщества** | RU | Free + VK acc | `publishers/vk_poster.py` dry-run | — | — | H-10 |
| 5.4 | **Slack NSFW / dating communities** | Rare, low scale | Free | Deferred | — | — | — |

## Tier 6 — Paid social + paid search

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 6.1 | **Telegram Ads (официальный)** | 18+ TG users, любая гео | €2 CPM min, €2M мин. депо (через агрегаторы — от €200) | Creative = 160-char + prelander URL | Банит сам t.me/ без партнёрства | Subscribe CPM > €8 два дня | H-17 |
| 6.2 | **Google Ads (Search + Display)** | Searchers + display | $0.15-$3 CPC | `publishers/google_ads_planner.py` dry-run (keywords + ad copy) | Policy ban AI girlfriend | — | H-02 |
| 6.3 | **Yandex Direct (RU)** | СНГ | ₽8-25 CPC | Keyword list | — | — | H-02 |
| 6.4 | **Meta Ads (FB/IG)** | 18-45, strict NSFW ban | $5-20 CPM | Deferred — слишком высокий ban risk для AI girlfriend | High | — | — |
| 6.5 | **TikTok Ads** | 18-35 | $4-15 CPM | Deferred — не одобряют AI-companion | High | — | — |
| 6.6 | **X Ads (NSFW allowed с 2025)** | 18-45 | $3-12 CPM | `publishers/x_ads_planner.py` dry-run | — | — | H-06 |
| 6.7 | **Reddit Ads** | 18-45, niche-targeting | $4-10 CPM | Manual plan | NSFW policy | — | H-09 |
| 6.8 | **Pinterest Ads** | 25-45, aesthetic | $2-8 CPM | Deferred | — | — | — |
| 6.9 | **YouTube Ads (TrueView)** | 18-45 | $0.03-0.15 CPV | Deferred (dev cost) | — | — | — |
| 6.10 | **Microsoft Ads (Bing)** | 25-55 US/UK | $0.10-0.50 CPC | Deferred | — | — | — |

## Tier 7 — Push / Native / Pop ad networks

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 7.1 | **RollerAds (push)** | Global adult-cluster | $0.003-0.015 CPC | `publishers/push_ad_planner.py` | Low quality | 10k clicks × RPV < $0.10 | H-18 |
| 7.2 | **PropellerAds (push)** | Global broad | $0.002-0.012 CPC | Same planner | — | — | H-18 |
| 7.3 | **Adsterra (push + direct link)** | Global adult | $0.003-0.010 CPC | Same planner | — | — | H-18 |
| 7.4 | **PopAds / PopCash** | Pop-under adult | $0.0005-0.004 CPV | `publishers/push_ad_planner.py` with `kind=pop` | Lowest quality — RPV usually < $0.05 | — | H-18 |
| 7.5 | **Outbrain / Taboola (native)** | 25-55 content readers | $0.08-0.40 CPC | `publishers/native_ad_planner.py` dry-run | Approval needed | — | H-19 |
| 7.6 | **MGID (native)** | Global incl. Tier 2-3 | $0.03-0.20 CPC | Same planner | — | — | H-19 |
| 7.7 | **Revcontent (native)** | US-heavy | $0.10-0.50 CPC | Same planner | — | — | H-19 |

## Tier 8 — Adult ad networks (direct NSFW-allowed)

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 8.1 | **TrafficJunky** | Pornhub/Youporn audience | $0.30-1.50 CPM | `publishers/adult_ad_planner.py` dry-run | High bot % on some geos | — | H-20 |
| 8.2 | **ExoClick** | Global adult | $0.15-0.80 CPM | Same planner | — | — | H-20 |
| 8.3 | **EroAdvertising** | EU adult | $0.20-0.70 CPM | Same planner | — | — | H-20 |
| 8.4 | **JuicyAds** | Global adult | $0.10-0.60 CPM | Same planner | — | — | H-20 |
| 8.5 | **TrafficStars** | Global adult | $0.15-0.80 CPM | Same planner | — | — | H-20 |
| 8.6 | **AdXpansion** | Global adult | $0.10-0.50 CPM | Same planner | — | — | H-20 |
| 8.7 | **PlugRush** | Global adult | $0.10-0.40 CPM | Same planner | — | — | H-20 |

## Tier 9 — Affiliate / CPA / Influencer

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 9.1 | **CPA.ru / MyLead / Lospollos** | Arbitrageur partners | 35% RevShare | `partner_kit/pack_builder.py` + baked `partner<id>` | Fraud | KILL verdict in `optimizer/funnel_analyzer` | H-21 |
| 9.2 | **Crakrevenue / Adsterra Direct Link** | Global adult affiliates | 35% RevShare | Same pack_builder | — | — | H-21 |
| 9.3 | **Golden Goose / AdCombo** | Specialty adult networks | 35% RevShare | Same | — | — | H-21 |
| 9.4 | **Micro-influencer DMs (TG + X + IG)** | 5k-50k follower adult-adjacent creators | $50-500 per post OR 50% RevShare | `publishers/influencer_outreach.py` + CSV targets | No-response | >30 cold DMs no click | H-22 |
| 9.5 | **Mid-influencer ads (50k-500k)** | Bigger reach | $500-5000 per post | Manual deal flow | — | — | H-22 |
| 9.6 | **Telegram Star Affiliates (native)** | TG channel owners | % of Stars | Activation script + `partner_kit` | — | — | H-23 |

## Tier 10 — Long-game / brand / email

| № | Канал | Аудитория | Стоимость | Статус | Риск | Kill | Гипотеза |
|---|---|---|---|---|---|---|---|
| 10.1 | **Email list (lead magnet "50 NSFW RP prompts PDF")** | Opt-in list, high LTV | Mailerlite $9/mo + list building | `publishers/email_sequence_builder.py` — 7-touch drip | Compliance | <2% CTR drip | H-24 |
| 10.2 | **Newsletter sponsorships (Morning Brew-tier adult-friendly)** | 25-45 professionals | $500-5000 CPM | Manual outreach | — | — | H-25 |
| 10.3 | **Podcast ads (adult-adjacent)** | 25-45 commuter audience | $20-45 CPM | Manual | — | — | H-26 |
| 10.4 | **PR / press release channels (Prowly, PR Newswire)** | Tech+adult press | $200-800 per release | Manual | Low reply rate | — | H-27 |
| 10.5 | **SimilarWeb competitor radar** | Intelligence, not traffic | $249/mo+ | Manual monthly pass | — | — | — |
| 10.6 | **Retargeting (push retargeting on prelander visitors)** | Visited but didn't click | $0.005 CPC | `publishers/push_ad_planner.py` with `kind=retarget` | — | — | H-18 |
| 10.7 | **PWA/Webview install (future, if we ship a wrap)** | Mobile retention loop | Dev cost | Deferred post-v2.1 | — | — | — |

---

## Сводка: откуда реально ждать первые $10k

Из 50+ каналов в таблицах выше наш собственный research + reasonable math выделяет 7 связок, на которые идёт основной бюджет первого месяца:

1. **Reddit organic** (36 headlines × 9 subs × 7 дней) — H-09
2. **TikTok + IG Reels organic** (farmed акки, 2 поста/день, 2 аккаунта на архетип) — H-04
3. **Telegram seeding в 18+ каналах через Telega.in/AdsGram** — H-17
4. **Push retargeting на тех кто кликал prelander но не нажал CTA** — H-18
5. **Партнёр-кит для 20 первых арбитражников на 35% RevShare** — H-21
6. **X (ex-Twitter) organic + first X-Ads test на NSFW opt-in** — H-06
7. **SEO long-tail "Candy.ai alternative", "best Telegram AI girlfriend 2026"** — H-01

Все 7 — с готовой кодовой инфрой под `traffic_infra/experiments/` и собственным `source_tag`, чтобы `funnel_analyzer` чистил их автоматом.

---

## Как читать эту карту

- Пустой "Статус" = канал исследован, но у нас пока нет ни кода, ни готового manual playbook — смотри `TRAFFIC_HYPOTHESES.md` на предмет гипотезы под него.
- `publishers/<name>.py` = работающий dry-run/plan-builder — запускается `python -m traffic_infra.publishers.<name>`.
- Все publishers пробрасывают `partner_id` и `source_tag` в прелендер / deep link, так что атрибуция закрывается через `app.bot.deeplink.parse_start_arg`.
- Kill criterion = автоматическое правило SCALE/KILL в `optimizer/funnel_analyzer.py`, которое помечает `source_tag` после достаточной выборки.
