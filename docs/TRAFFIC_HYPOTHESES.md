# VelvetPulse Traffic Hypotheses — H-01 .. H-30

Каждая гипотеза — это пригодное к A/B-тесту утверждение с цифрами успеха и kill criterion. Каждая имеет соответствующую запись в `traffic_infra/experiments/registry.yaml`, которую можно запустить через `python -m traffic_infra.experiments.runner <hypothesis_id>`.

**Условные обозначения.**
- **RPV** (Revenue Per Visitor) = Net USD / Starts, measured per `source_tag`.
- **CR₁** = First Pay Rate = Paid users / Starts × 100%.
- **AT** = Activation Rate = (users with ≥3 messages) / Starts × 100%.
- Baseline (organic cold TikTok seed Dec 2026): Starts=100, CR₁=1.9%, RPV=$0.24.

---

## H-01 — SEO long-tail "Candy.ai alternative" cluster

| Поле | Значение |
|---|---|
| Канал | Google Search, Medium / Dev.to / Substack |
| Утверждение | 2000-word обзор "7 Candy.ai alternatives for Telegram 2026" с внутренней ссылкой на prelander вытянет ≥$0.80 RPV к D90 благодаря чистому high-intent трафику |
| Механика | 10 статей × 2 автора за месяц, каждая на целевой long-tail ключ из `research/seo_keywords.yaml` |
| Prelander | `data/traffic_pack_week1/prelanders/strict_boss_en/` (hook с максимальным "immersion" tone) |
| Success | ≥$0.80 RPV + ≥50 кликов/статья в месяц 2 |
| Kill | 6 месяцев без Top-20 Google по 3 основным ключам ИЛИ RPV < $0.20 после 500 visits |
| Длительность | 180 дней (SEO long-game) |
| Прогноз | CR₁ 3.5-5%, RPV $0.80-$1.50 (high-intent search) |

## H-02 — Google/Yandex Ads на soft keywords "AI companion app"

| Поле | Значение |
|---|---|
| Канал | Google Ads + Yandex Direct |
| Утверждение | Keywords со словом "companion" вместо "girlfriend" пройдут модерацию и дадут CPL < $3 |
| Механика | 2 кампании × 10 ad groups × 3 ad copies, dry-run keyword list в `research/google_keywords.yaml` |
| Prelander | `late_neighbor_en` (самый soft scene) |
| Success | CPL < $3 AND CR₁ ≥ 4% (search intent — higher than social baseline) |
| Kill | CPL > $5 после 500 кликов ИЛИ policy ban на любом ad group |
| Длительность | 30 дней |
| Прогноз | CPL $1.80-$3.50, CR₁ 4-6% |

## H-03 — Medium / Dev.to educational articles с embedded prelander

| Поле | Значение |
|---|---|
| Канал | Medium + Dev.to + Substack cross-posting |
| Утверждение | Длинные guide-style статьи "How Telegram AI Companions work under the hood" собирают compounding organic + Reddit shares |
| Механика | 1 статья/неделя × 8 недель × 3 платформы = 24 публикации |
| Prelander | Контекстная (разная ссылка в каждой статье → разный `source_tag`) |
| Success | ≥30 cross-platform referral clicks per article по месяцу 3 |
| Kill | 3 статьи подряд < 10 clicks/article |
| Длительность | 60 дней |

## H-04 — TikTok+Reels dual-channel farmed accounts

| Поле | Значение |
|---|---|
| Канал | TikTok + Instagram Reels |
| Утверждение | 2 аккаунта на архетип (3 архетипа × 2 = 6 акков), 2 видео/день/акк из `data/traffic_pack_week1/creatives/shorts/` — выйдем на ≥500 click/week к D30 с RPV ≥ $0.35 |
| Механика | 10-day warmup (`accounts_farm/warmup_schedules.json`) → steady posting |
| Prelander | Per-архетип, `strict_boss_en/ru`, `late_neighbor_en/ru`, `midnight_ex_en/ru` |
| Success | RPV ≥ $0.35 + ≥500 clicks/week to prelander |
| Kill | <300 views/post × 5 posts (shadow-ban signal) |
| Длительность | 45 дней (включая warmup) |

## H-05 — YouTube Shorts aesthetic boudoir+voice clips

| Поле | Значение |
|---|---|
| Канал | YouTube Shorts |
| Утверждение | 30-sec clips с voice-over (не NSFW visual, но emotional hook) пройдут модерацию и дадут compounding discovery |
| Механика | 2 Shorts/day × 2 accounts × 30 days |
| Prelander | `midnight_ex` (эмоциональный архетип) |
| Success | ≥1 Short crosses 10k views → compounding tail |
| Kill | 2 strikes в одном канале |
| Длительность | 30 дней |

## H-06 — X organic + X Ads NSFW-opt-in

| Поле | Значение |
|---|---|
| Канал | X (Twitter) |
| Утверждение | 9:16 MP4 + bold caption на NSFW-flagged акк даст ≥$0.45 RPV благодаря сильному post-April-2025 adult shift |
| Механика | organic 3 posts/day × 2 accounts + parallel X Ads campaign (NSFW opt-in) на best-performing creative |
| Prelander | `strict_boss_en` + `midnight_ex_en` |
| Success | Organic RPV ≥ $0.40 OR Ads CPL ≤ $2.80 |
| Kill | Account strikes >2 OR Ads CPL > $5 |
| Длительность | 21 день |

## H-07 — Threads cross-post of IG warmed accounts

| Поле | Значение |
|---|---|
| Канал | Threads |
| Утверждение | Теплый IG-parent акк публикующий 1 text post/day про AI companion тренд + Linktree в био вытянет 1-3% CTR на Linktree |
| Механика | 1 post/day × 3 accounts × 21 day |
| Prelander | Linktree → prelander route |
| Success | ≥50 Linktree clicks → ≥25 prelander entries/week |
| Kill | 0 clicks после 2 недель |
| Длительность | 30 дней |

## H-08 — Pinterest aesthetic boudoir boards

| Поле | Значение |
|---|---|
| Канал | Pinterest |
| Утверждение | SFW aesthetic posters из `data/promo/` на boards "Nighttime aesthetic" + "Companion vibes" compound в 60 дней |
| Механика | 5 pins/day × 1 verified account × 60 days |
| Prelander | Pin description → prelander link |
| Success | ≥100 impressions/pin + ≥0.8% click rate |
| Kill | <50 impressions/pin after 3 weeks |
| Длительность | 60 дней |

## H-09 — Reddit A/B first_person vs question_hook

| Поле | Значение |
|---|---|
| Канал | Reddit |
| Утверждение | `question_hook` стиль даёт ≥20% больше click-through, чем `first_person`, в sub-категориях `AICompanion`+`replika` |
| Механика | `reddit_poster.py` уже разделяет стили; posting через farmed accs 7 дней |
| Prelander | Контекстный per-scene |
| Success | p ≤ 0.05 (2-prop z-test) в пользу одного из стилей |
| Kill | Абсолютный CTR < 0.5% в обоих стилях → канал неработает в текущем формате |
| Длительность | 14 дней |

## H-10 — VK organic в nich adult-adjacent группах

| Поле | Значение |
|---|---|
| Канал | VK (VKontakte) |
| Утверждение | VK-посты с эстетичным boudoir + prelander link в комментариях доставят RU-трафик с RPV ≥ $0.30 (NET на СБП+Stars) |
| Механика | 2 постов/день × 3 группы × 2 недели |
| Prelander | `strict_boss_ru`, `late_neighbor_ru` |
| Success | RPV ≥ $0.30 + CR₁ ≥ 3% |
| Kill | 0 оплат после 300 стартов |
| Длительность | 21 день |

## H-11 — Dzen + Pikabu RU text virality

| Поле | Значение |
|---|---|
| Канал | Dzen (Yandex blog platform) + Pikabu |
| Утверждение | "Как я поговорил с AI-девушкой в Telegram" longread с 2-3 скриншотами собирает ≥5k Dzen reads за первый пост |
| Механика | 1 статья/неделя × 4 недели × 2 платформы |
| Prelander | Контекстный с UTM dzen/pikabu |
| Success | ≥3k reads/post + ≥2% click to prelander |
| Kill | 2 статьи подряд < 500 reads |
| Длительность | 30 дней |

## H-12 — Quora + Yandex Q&A long-form answers

| Поле | Значение |
|---|---|
| Канал | Quora + yandex.ru/q |
| Утверждение | Longer answer (500+ слов) с "I personally use …" tail даёт ≥3% CTR на последнюю ссылку |
| Механика | 2 ответа/день × 14 дней, вопросы из pool "best AI girlfriend 2026"-cluster |
| Prelander | Прямой |
| Success | ≥3% CTR + ≥10 clicks/answer к D14 |
| Kill | 3 straight answers removed |
| Длительность | 21 день |

## H-13 — Show HN / Product Hunt / DEV.to launch

| Поле | Значение |
|---|---|
| Канал | Hacker News + PH + DEV.to |
| Утверждение | "Show HN: I built a Telegram AI companion with persistent memory" может дать 5k-20k short burst | 
| Механика | One-shot launch, Tuesday 09:00 PT |
| Prelander | `strict_boss_en` |
| Success | Front page HN ≥4h + ≥100 click to prelander |
| Kill | Downvoted below 20 points |
| Длительность | 1 day burst + 30-day tail monitoring |

## H-14 — F95zone / 4chan /aco/ thread posting

| Поле | Значение |
|---|---|
| Канал | F95zone adult-AI forum + 4chan /aco/ |
| Утверждение | "Mini review" thread (с 3 скринами, prelander URL в конце) даёт ≥50 клика при TTL < 48h |
| Механика | 1 thread/неделя × 4 недели |
| Prelander | Прямой |
| Success | ≥50 unique clicks/thread |
| Kill | first thread deleted → re-frame, 3 deletions → stop |
| Длительность | 30 дней |

## H-15 — Fetlife community-respectful self-promo

| Поле | Значение |
|---|---|
| Канал | Fetlife |
| Утверждение | Community-first посты в event-группах (без прямой рекламы, с linkless bio) дают slow but high-LTV trickle |
| Механика | 1 post/week × 8 weeks, community-value-first |
| Prelander | Linkless bio → user searches us out |
| Success | ≥5 organic signups traceable via bio-mentioned slug |
| Kill | 2 strikes |
| Длительность | 60 дней |

## H-16 — Discord + Telegram chat seeding через warm acc

| Поле | Значение |
|---|---|
| Канал | Discord AI/RP/NSFW servers + Telegram group seeding |
| Утверждение | Warmed account posting value-first content в #self-promo (Discord) или in-topic (TG) дает CR ≥2% на prelander |
| Механика | 3 postings/week × 10 servers/groups × 2 accounts × 4 weeks |
| Prelander | Контекстный |
| Success | ≥2% CTR на prelander на каждом server/group |
| Kill | no clicks after 10 posts |
| Длительность | 30 дней |

## H-17 — Telegram Ads + Telega.in paid seeding

| Поле | Значение |
|---|---|
| Канал | Telegram Ads + Telega.in / AdsGram seed |
| Утверждение | Showcase channel как landing page для TG Ads + direct seeds в 10 middle-tier (10k-100k subs) каналах выйдет на RPV ≥ $0.50 за счёт TG-native intent |
| Механика | TG Ads €1500 budget + 10 seeds × 1500-5000₽ каждый |
| Prelander | Прямая ссылка на showcase, оттуда уже inline-кнопка на bot |
| Success | RPV ≥ $0.50 + Subscribe CPM ≤ €6 (на TG Ads) |
| Kill | Subscribe CPM > €8 два дня подряд |
| Длительность | 14 дней |

## H-18 — Push retargeting на prelander-visitor cluster

| Поле | Значение |
|---|---|
| Канал | RollerAds / PropellerAds retargeting pixel |
| Утверждение | Люди кликнувшие prelander но не ушедшие в Telegram = re-engageable через push с offer-hook; retarget CR ≥ 6% |
| Механика | Set retargeting pixel on prelander, 7-day window, push offer "Victoria ждёт — скидка 40% первая покупка" |
| Prelander | Нет — push уводит сразу в tg://resolve |
| Success | CR на push retarget ≥ 6% + RPV на retarget ≥ $0.60 |
| Kill | RPV < $0.10 на 10k retarget impressions |
| Длительность | 21 день |

## H-19 — Native ad on Outbrain/Taboola/MGID

| Поле | Значение |
|---|---|
| Канал | Outbrain + Taboola + MGID |
| Утверждение | Native ad card ("I never thought I'd fall for a chatbot") даёт приличный клик на tech-news reader audience |
| Механика | 3 networks × 3 creatives × $200 test budget each |
| Prelander | `midnight_ex_en` (emotional tone matches native reader psychology) |
| Success | CPL ≤ $2.50 + CR₁ ≥ 2% |
| Kill | CPL > $4 на 300+ кликов |
| Длительность | 14 дней |

## H-20 — Adult ad network direct buy

| Поле | Значение |
|---|---|
| Канал | TrafficJunky + ExoClick + JuicyAds |
| Утверждение | Direct NSFW banner / interstitial на adult tube traffic даёт RPV ≥ $0.25 благодаря mega-scale но low-intent |
| Механика | 3 networks × $300 test budget на best-performing creative |
| Prelander | `strict_boss_en` (highest hook value) |
| Success | RPV ≥ $0.25 at scale ≥ 10k visitors |
| Kill | Bot rate > 40% OR RPV < $0.08 |
| Длительность | 14 дней |

## H-21 — Partner pack seed to 20 arbitrageurs

| Поле | Значение |
|---|---|
| Канал | CPA.ru + MyLead + Lospollos + direct cold DM to adult arbitrageurs |
| Утверждение | 20 раздач готового `partner_<id>_pack.zip` c 35% RevShare приведут ≥3 партнёров, активно заливающих (≥100 стартов/нед) |
| Механика | `pack_builder.py --partner-id` for each cold prospect; outreach через LinkedIn/Telegram |
| Prelander | Partner-specific (их partner id зашит) |
| Success | ≥3 партнёра > 100 стартов/нед AND one of them SCALE verdict |
| Kill | 0 active partners after 3 weeks |
| Длительность | 30 дней |

## H-22 — Micro-influencer deals (5k-50k followers)

| Поле | Значение |
|---|---|
| Канал | TG + X + IG micro-influencers в AI/adult-adjacent nich |
| Утверждение | $50-200 per post на 10 micro-influencers даст CPL ≤ $1.50 |
| Механика | Outreach via `publishers/influencer_outreach.py` CSV list + template |
| Prelander | Контекстный |
| Success | CPL ≤ $1.50 across 10 deals |
| Kill | 3 consecutive no-response outreach rounds |
| Длительность | 30 дней |

## H-23 — Telegram Star Affiliates native activation

| Поле | Значение |
|---|---|
| Канал | Telegram Star Affiliates program (native TG) |
| Утверждение | Активация native TG-партнёрки приведёт ≥10 TG-канал-owners присоединяющихся на 35% RevShare за счёт frictionless onboarding |
| Механика | Activation script + partner-kit CTA |
| Prelander | Partner-specific |
| Success | ≥10 активных partners × ≥50 Starts/week |
| Kill | <3 active partners after 30 days |
| Длительность | 30 дней |

## H-24 — Email lead magnet drip "50 NSFW RP prompts PDF"

| Поле | Значение |
|---|---|
| Канал | Email list (Mailerlite/Resend) |
| Утверждение | Lead magnet PDF на opt-in form на marketing site → 7-touch drip даёт 15-25% drip-click-through и RPV ≥ $0.90 на subscriber |
| Механика | Opt-in landing → 7 emails (D0, D1, D3, D5, D7, D14, D21) с escalating hooks |
| Prelander | D0 email → prelander |
| Success | List CR ≥ 20% + RPV/subscriber ≥ $0.90 к D30 |
| Kill | Drip click-through < 5% на 3 подряд touches |
| Длительность | 30 дней |

## H-25 — Newsletter sponsorship (adult-friendly, 25-45 professional)

| Поле | Значение |
|---|---|
| Канал | Niche newsletter sponsorships |
| Утверждение | $500 slot в 15k-subscribers newsletter даст CPL ≤ $2 на target professional readers |
| Механика | 2 newsletter spots/month |
| Prelander | `strict_boss_en` |
| Success | CPL ≤ $2 + CR₁ ≥ 3% |
| Kill | Zero signups after 2 newsletter sponsorships |
| Длительность | 30 дней |

## H-26 — Podcast ads на adult-adjacent niche shows

| Поле | Значение |
|---|---|
| Канал | Podcast ad slots |
| Утверждение | 60-sec read-ad на 5 niche podcasts про dating/relationships даст CPL ≤ $3 |
| Механика | Podcast ad network (Podcorn / AdvertiseCast) 5 spots |
| Prelander | Custom vanity URL per podcast |
| Success | CPL ≤ $3 + CR₁ ≥ 2.5% |
| Kill | 0 attributable signups after 3 podcasts |
| Длительность | 30 дней |

## H-27 — PR drop: press release angle "Russian indie builds AI girlfriend ..."

| Поле | Значение |
|---|---|
| Канал | PR distribution (Prowly / PR Newswire) + tech journalist outreach |
| Утверждение | Press release с unique angle (speed-to-ship, bootstrapped indie) собирает ≥3 tech-media pickups |
| Механика | $500 release + 30 direct journalist DMs |
| Prelander | Главная marketing page с ambient reference to bot |
| Success | ≥3 pickups + ≥500 referral visits |
| Kill | 0 pickups after 14 days |
| Длительность | 21 день |

## H-28 — Welcome tripwire A/B: 99⭐ vs 49⭐ vs 149⭐

| Поле | Значение |
|---|---|
| Канал | In-app (не channel — product A/B) |
| Утверждение | Текущий 99⭐ tripwire — не оптимальный anchor. 49⭐ поднимет CR₁ достаточно чтобы перебить margin loss |
| Механика | Server-side flag rotating `welcome_tripwire_price_arm` per new user |
| Prelander | Нет |
| Success | Arm-winner с ≥10% lift в CR₁ (p<0.05) |
| Kill | Все arms равны (p>0.4) после 300 покупок на каждый arm |
| Длительность | 30 дней |

## H-29 — Dynamic Mood → chip-click conversion

| Поле | Значение |
|---|---|
| Канал | In-app |
| Утверждение | Отображение `mood` бейджа возле каждого ответа повышает chip-click-through на 15-25% (повышает immersion) |
| Механика | A/B: half of users получают mood badge, half нет |
| Prelander | Нет |
| Success | +15% chip-click + +5% turn 3-to-turn 8 retention |
| Kill | No lift after 500 users per arm |
| Длительность | 21 день |

## H-30 — Daily streak day-7 Tease bonus value

| Поле | Значение |
|---|---|
| Канал | In-app |
| Утверждение | Free Tease на D7 streak вдобавок к Energy повышает D7 retention на ≥10% |
| Механика | A/B: half get Tease bonus, half only Energy |
| Prelander | Нет |
| Success | +10% D7-return rate (p<0.05) |
| Kill | No lift after 200 users per arm reaching D7 |
| Длительность | 60 дней |

---

## Как запустить гипотезу

```bash
# 1. register & mint source_tags + per-arm deep links
python -m traffic_infra.experiments.runner start H-09

# 2. generate posting assets (prelanders already live, publishers generate per-arm copy)
python -m traffic_infra.experiments.runner assets H-09

# 3. (once data lands) harvest + significance
python -m traffic_infra.experiments.harvester H-09
```

Verdicts land in `data/experiments/<ID>/report.md` and the `/admin → Experiments` panel.
