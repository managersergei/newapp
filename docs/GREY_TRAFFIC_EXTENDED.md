# Grey Traffic Playbook — Extended (20+ дополнительных связок)

Дополняет `docs/GREY_TRAFFIC_PLAYBOOK.md`. Та версия — минимальный старт на $300–500. Эта — исчерпывающий расклад всех связок которые реально работают в 2024–2026 на AI-companion / adult-adjacent нишу.

Группировка: откуда приходит аудитория × уровень riska (🟢 low · 🟡 medium · 🔴 high).

---

## A. Telegram-native связки (самые эффективные под наш продукт)

### A1. Scrape → DM в чатах (базовый, `tg_dm_blaster.py` уже в репе) 🟡
Выше в GREY_TRAFFIC_PLAYBOOK.md разобрано.

### A2. Comment-reply в публичных каналах 🟡
Фармовый TG-акк подписан на 50–100 тематических каналов → каждый пост от канала получает твой коммент «ща проверил эту тему в @VelvetPulseBot — зашло». Один коммент за пост, в прайм. Скоринг каналов — по ER (engagement rate ≥5% считаем живым).

### A3. Reaction-reply на посты с @ на AI-инфлюенсеров 🟢
Когда известный AI-инфлюенсер в TG постит про Candy/Kindroid — быстро реплай «нашёл альтернативу в TG с настоящей памятью» + ссылка на prelander. 10–50 reach от органического reply engagement. Работает если ты первый и живой.

### A4. Join-leave farming в Telegram каталогах (tgstat/tiara.rs/catalog.live) 🟢
Регистрируешь бота в TG каталогах с категориями **"AI", "Chatbots", "21+"**:
- [tgstat.ru](https://tgstat.ru) — ~$10 за попадание в top-rated (не обязательно платить, free listing работает)
- [tlgrm.ru](https://tlgrm.ru/channels/@nameofbot) — автоиндексация
- [combot.org](https://combot.org) — топы бот-рейтинги
- [botlab.com.ua](https://botlab.com.ua) — ботовый каталог
- [storebot.me](https://storebot.me) — крупный глобальный

Ожидание: 50–300 холодных стартов в месяц от каталогов, RPV обычно $0.15–0.30 (low intent).

### A5. Comment-leech под крупными adult TG-каналами 🟡
10–50k subscriber adult-TG channels разрешают комменты. Твой фарм-акк пишет тематический коммент под каждым постом → 5–20 кликов на профиль → автобио с @velvetpulse21_bot.

### A6. Inline-share дружеский форвард из «Избранное» 🟢
Создаёшь в `Saved Messages` красивый тизерный пост о боте → форвардишь его в чаты где общаешься сам (не фарм-акки, твой личный) каждый раз когда уместно. 100% organic, 0 банов.

### A7. Создание своей ниши-группы и invite 🟡
Через `traffic_infra.userbot.tg_group_inviter` фарм-акки массово инвайтят юзеров в твою группу «AI Nights 21+». В закрепе — пост со ссылкой на бота. 200 инвайтов/день × 15% accept = 30 новых подписчиков группы × 3–5% кликают в бота = 1–5 старта/день.

### A8. Ответы в чатах крупных ботов 🟡
Люди пишут в @ChatGPT-альтернативы-боты/@AI_RoleplayBot и уходят недовольными («мало памяти, цензура»). Твой фарм-акк в этих же чатах/публичных ответах говорит «попробуй @velvetpulse21_bot — там память не теряется».

---

## B. Instagram / Threads (visual-first, работает только через ферму)

### B1. Comment-seeding под большие SFW-adjacent аккаунты (`ig_comment_bot.py` уже готов) 🟡
См. базовый плейбук. Основной IG-канал.

### B2. Reels с hook-only каруселями 🟡
Фарм-акк постит короткий Reel без линка, но с текстом в видео «Я познакомился с ней в Telegram». Bio → Linktree → prelander. Reel `virality rate` 0.3–0.8% на холодный подъёмный аккаунт.

### B3. Stories с swipe-up-like CTA 🟢
Stories дают клик в bio. 1 Story в день, soft-hook. 10 акков × 500 views/story × 2% click = 100 click/день → 70% start → 70 start/день от 10 акков.

### B4. DM-reply на reaction к Stories 🟡
Акк публикует Story-poll или open-ended текст-Stories → юзеры, кто реагируют (emoji reply) — попадают в DM-очередь. На каждого — короткий persona-DM с prelander. Работает высоко, но deliverability только 60–70% (IG душит DM с fresh аккаунтов).

### B5. Threads text posts + reply-trains 🟢
Threads менее агрессивна к self-promo чем IG. 1 текст-post в день про AI-companion тренд + link в bio. Bot-level banning низкий.

### B6. Pinterest pins (в прошлом плейбуке уже разобраны) 🟢
Самый безопасный и compounding IG-adjacent.

---

## C. Reddit + форумы (compounding, долгосрочно)

### C1. Reddit organic posts (`reddit_poster.py` уже в репе, 36 копи-вариантов) 🟡

### C2. Reddit comment-farming 🟢
Не post, а comment под трендовые посты в r/AICompanion, r/replika. Короткий ответ-мнение + bio link (если в bio разрешён self-promo для этого sub). 10 комментов/день/акк.

### C3. Reddit crosspost в nich-adjacent сабы 🟡
Твой пост в r/AICompanion кроспостишь в r/ChatGPT через 24h с другой подачей. Чуть риск repost-detect, но работает.

### C4. F95zone — thread-постинг 🟡
Разбирай: 3 скрина Mini App + review-like описание + prelander. Trust-level account ≥ user нужен 2 недели active.

### C5. 4chan /b/ /aco/ /g/ 🔴
Короткий thread в стиле «anyone tried this telegram AI». Выдерживает 1–3h до bump, но живые пользователи читают первые 20 минут.

### C6. Niche community форумы 🟡
- `aiwaifu.app` сообщество
- `KoboldAI Discord` + их форум
- `SillyTavern Discord`
- `bitchute` AI-video communities
- Deviantart AI-art groups (у каждого в профиле Linktree → bot)

---

## D. TikTok + YouTube Shorts + Reels (short-form video)

### D1. Reels с voice-over + внешний link в bio 🟡
10-дневный прогрев → 1–2 Reels/день. Voice-over пересказывает «моя AI-девушка мне ночью написала…».

### D2. YouTube Shorts с AI-art + hook 🟢
Безопаснее IG/TikTok для adult-adjacent. Shorts не банят за tease, если не NSFW visual.

### D3. TikTok dupe/duet-trains 🟢
Делаешь duet со стрижем-креатором в AI-роли. Низкий шанс бана, высокий reach.

### D4. Bytedance CapCut templates 🟢
Выпускаешь CapCut template "AI girlfriend makeover" — виральный пассивный канал. Прямой клик 1%, но reach 100k+.

### D5. Snapchat Spotlight (US-centric) 🟢
Snapchat платит creators за engaging contents. Не шли там прямую рекламу, веди через прокачанного инфлюенсера.

### D6. Kuaishou / Likee / Bigo Live (Asia + LATAM) 🟡
Для масштабирования в Tier 2–3 гео. Контент перестраивается — там заходит более casual romantic storytelling.

### D7. Hyperbeam / YouTube Live reactions 🟢
Стримишь свой скринкаст бота с реакциями («смотрите что она мне написала») и льёшь в Twitch adult-adjacent или YouTube Live.

---

## E. Dating / Dvach дайвинчик / Mamba связки

### E1. Дайвинчик @leomatchbot (RU core) 🟡
Twin profile strategy — 5 профилей × 5 сцен = 25 комб. Bio с @velvetpulse21_bot. `divinchik_profile.py` готов в репе.

### E2. Mamba / Dating.ru profile 🟡
Платно верифицированные акки ($5–10 если покупаешь). Ежедневный swipe + универсальный хук.

### E3. Tinder US/EU (если VPN американский) 🔴
Самый жёсткий ban-режим. Профиль живёт 3–7 дней. Используй фарм-акки с AI-сгенерёнными фото через наш pipeline.

### E4. Pure / Feeld (специфичные dating apps) 🟡
Меньше модерации, выше CTR на bio-link для целевой аудитории.

### E5. Grindr (гей-dating, если делаешь гей-версию персон) 🟡
Самый loose модерацией из dating. Стабильный поток.

### E6. Hinge / Bumble 🔴
Очень активная ban-зона. Только с carefully-aged фото + 2 недели soft-use до линка в bio.

### E7. Russian Cupid / International Cupid 🟢
Legacy sites, низкая модерация, стабильный трафик старше 35 лет.

---

## F. Эмуляция affiliate-арбитража (без бюджета)

### F1. Кросс-посты в арбитражные Telegram-чаты 🟢
Чаты типа @cpa_club_chat, @arbitrage_live, @arbitrazh_help — там люди охотно берут белые паки с 35% RevShare. Твой пост + ZIP от `partner_kit/pack_builder.py` → партнёры отработают сами.

### F2. Листинг на CPA.ru / MyLead / Lospollos 🟢
Заводишь offer, они его размещают, получаешь free affiliate traffic. Нулевой бюджет, оплата только за реальные платежи.

### F3. Публикация на HackerOne-style community 🟢
Хотя адалтный продукт, bootstrap-story оценивают высоко. IndieHackers.com + MicroConf.com + BeyondAI Substack. Пишешь честный «launched my AI girlfriend bot, here's the stack» — читают 5–20k.

---

## G. SEO + контент-маркетинг

### G1. Medium publications 🟢
Большие публикации типа «Towards AI», «UX Collective», «The Startup» — пишешь гостевой пост с ссылкой. Долгий цикл но compounding.

### G2. Dev.to + Hashnode 🟢
Техническая аудитория, вытягивай под угол «как я построил AI-companion на FastAPI + OpenRouter». Natural DEV virality 1–3k views.

### G3. Substack newsletter (своя рассылка) 🟢
Собираешь аудиторию через лид-магнит «50 NSFW RP prompts PDF» (у нас уже в `email_sequence_builder.py` 7-touch drip готов). Открываемость 25–45% на adult-ниши.

### G4. Yandex Dzen (RU, free virality) 🟢
Longreads «Как я поговорил с AI-девушкой в 3 ночи» собирают 2–10k reads бесплатно.

### G5. Pikabu / VC.ru longreads 🟡
VC.ru охотно публикует honest startup stories. Подача «я бустрапнул AI-companion, вот метрики» заходит.

### G6. Авторская colonne в adult-focused медиа 🟡
MrQ.site, WirePod, ThotHub — каждый готов взять authored colonne с мягкой ссылкой в подписи.

---

## H. Воркающие trial ad credits (где брать, сколько стоят)

### H1. Google Ads $500 match 🟢 легально
Открываешь ads.google.com, вводишь карту (можно виртуальную Wise $5/мес), оплачиваешь $500 → получаешь $500 кредит на следующие 60 дней. **Факт: $1000 за $500 из кармана.** Код обычно виден в билинге автоматом, иначе он называется "Google Ads Promotional Code" и его можно получить через:
- Shopify Partners ($100 Google Ads credit)
- WordPress.com Pro ($100 Google Ads voucher)
- Bluehost хостинг покупка ($100 voucher)
- Ionos/1&1 hosting ($100 voucher)
- GoDaddy первичная покупка домена ($100 Google Ads bonus)

### H2. Microsoft Ads (Bing) $125 welcome credit 🟢 легально
Открываешь ads.microsoft.com, пополняешь $25, получаешь $125 credit. **Факт: $150 за $25 из кармана.**

### H3. Yandex Direct (RU) ₽3000–₽10 000 promo code 🟢 легально
Доступно через любой из:
- Собственный кабинет «Я новичок» (₽3000)
- Промокоды на блогах [cossa.ru](https://www.cossa.ru/sandbox/vision/325194/), SearchEngines.ru (₽5000–10 000)
- Регистрация через партнёра (Яндекс.Практикум, Netpeak) — ₽6000–15000
- Яндекс Директ Education certification — ₽5000 за прохождение

### H4. TikTok Ads $100–$300 welcome credit 🟡
Через TikTok Business Center консультанта (ищется на LinkedIn / в TikTok Partner Academy). Обычно требует $50 start spend.

### H5. Reddit Ads $100 credit 🟢
Reddit напрямую раздаёт первым рекламодателям через email кампаний. Иногда через [Reddit Ads Credits Promo Code](https://ads.reddit.com) — публикуются в их блоге.

### H6. Twitter/X Ads $500 welcome match 🟢
Пополняешь $500, X добавляет $500 (возможно до $1000 на некоторых акках). Актуально после April 2025 NSFW-opt-in open.

### H7. Pinterest Ads $100–$150 code 🟢
Через Shopify Partner, Printify, Printful (они раздают клиентам при первой покупке).

### H8. Meta / Facebook Ads $100 code 🔴
Исчезает если аккаунт flagged for adult. Для AI girlfriend не рекомендую вообще.

### H9. Snapchat Ads $25–$100 🟡
Через Snap Business community invite.

### H10. Quora Ads $100 code 🟢
Легко получить через Quora Ads Starter Bonus.

**Сводный максимум бесплатных кредитов на одну identity:** ~$1300 кредитов + $500–$1000 match money → **~$1500–$2000 of effective ad spend из $500–$700 реальных**. Это неплохой buffer на первый месяц.

Как собирать массово:
- 1 identity = 1 антидетект-профиль = 1 email = 1 карта (виртуальная Wise/Paysend) = 1 домен
- Платежи с разных кошельков/карт (НЕ с одной связки)
- IP через residential (а не датацентр)

---

## I. Где покупают TG + IG + VK + прокси (2026)

### Telegram-акки
| Магазин | Цена/акк | Что продают | Risk |
|---|---:|---|---|
| **tgitems.com** | $4–8 | Новорегистрированные, с номером | Низкий, но быстро горит |
| **account-shop.ru** | $5–10 | Warmed 7d, с TDATA | Средний |
| **xOS Market** (DM в TG) | $6–12 | Premium warmed 14d | Низкий |
| **ApiTG.com / Socmarket.net** | $7–15 | Virgin + agency | Низкий |
| **Darkweb forums** | $2–4 | Сомнительные источники | 🔴 Avoid |

**Обычная комплектация:** TDATA папка + SIM-recovery инструкция + session_string для Pyrogram/Telethon.

### Instagram-акки
| Магазин | Цена/акк | Что продают |
|---|---:|---|
| **account-shop.ru IG** | $5–15 | Fresh / aged |
| **Buyaccs.com** | $4–20 | Aged 1+ year — дороже но стабильнее |
| **Darkbuy / AccFarm** | $10–25 | С фото-контентом |
| **На Reddit r/accountcentral** (manual match) | $15–30 | Качественные, premium |

### VK-акки
| Магазин | Цена/акк |
|---|---:|
| **buyaccs.com VK** | $2–5 |
| **account-shop.ru VK** | $3–8 |

### Residential прокси (SOCKS5)
| Провайдер | $/GB или $/мес |
|---|---:|
| **ASocks** | $3/GB (нет лимитов по акку) |
| **Oxylabs** | $8/GB (premium) |
| **BrightData** | $15/GB (топ, но дорого) |
| **IPRoyal** | $4/GB (средний) |
| **ProxyEmpire** | $5/GB |

Для 20 акков хватит **10 GB/мес ≈ $30–50**.

### Антидетект-браузеры
- **Dolphin{anty}** — $89/мес (топ, Multi-PC), free tier 10 профилей
- **AdsPower** — $0 free tier 5 профилей, затем $9/мес
- **GoLogin** — $49/мес, free trial 7 дней
- **Multilogin** — $99/мес, топ но дорого
- **Incogniton** — $29/мес, бюджетный

### Виртуальные SIM для верификации
- **OnlineSim.io** — $0.50–3/SIM
- **5sim.net** — $0.50–2/SIM
- **SMSPVA** — $0.30–1/SIM
- **Telegram-боты "SIM Activator"** — часто дешевле

---

## J. Стратегия на $300–500 с обновлёнными цифрами

| Инвестиция | Кол-во | Стоимость |
|---|---:|---:|
| Telegram акки warmed 7d (account-shop.ru) | 15 | $120 |
| Instagram акки warmed (buyaccs aged 6mo) | 8 | $120 |
| VK акки | 10 | $40 |
| Residential прокси (ASocks 10GB) | — | $30 |
| AdsPower free tier | — | $0 |
| Домен (Namecheap / Spaceship .app) | 1 | $12/год |
| SIM для верификаций | 20 | $20 |
| VPS Timeweb первый месяц | — | ₽400 (~$4) |
| **Итого** | | **~$346** |

Остаток $154 на буфер + ngrok Pro ($10/мес стабильный subdomain) + мелкие контент-эксперименты.

---

## Risk Legend

🟢 **Low** — грей но управляемый. Бан-рейт <10%, акки живут недели. Можно скейлить.  
🟡 **Medium** — требует антидетект, прогрев, careful cadence. Бан-рейт 20–40%, акки живут 1–3 недели. Нужно reserve акков.  
🔴 **High** — не рекомендую без хорошего опыта. Бан-рейт 60%+, акки горят за дни. Почти всегда есть safer alternative.
