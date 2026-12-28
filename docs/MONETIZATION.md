# VelvetPulse — Monetization Map

Все revenue-хуки, которые уже зашиты в коде. Раскрытие экономики на 1000 холодных стартов — чтобы было понятно откуда берётся $$ и где самый большой рычаг.

---

## 1. Три платёжных рельсы

Все три работают из коробки, роутятся через `app/billing/`:

| Рельса | Код | Куда идёт | Процент провайдера |
|---|---|---|---|
| Telegram Stars (XTR) | `app/billing/stars.py` + `handlers_billing.py` | Fragment → TON → USDT | Apple Pay/GPay 30% внутри Stars + ~2% Fragment на вывод |
| CryptoPay (@CryptoBot) | `app/billing/cryptopay.py` | USDT / TON сразу на кошелёк | 0% фактически — поэтому `CRYPTO_BONUS_PCT=25` для юзера |
| СБП (RU-рынок) | `app/billing/sbp_gateway.py` | Карты + СБП РФ | 1–2% банк |

**Net rate**: `STARS_TO_USD_NET_RATE = 0.013` — реальный net после всех удержаний Fragment. То есть **100 Stars ≈ $1.30 на руки**.

---

## 2. Полный SKU каталог (`app/billing/catalog.py`)

### Платные продукты (PRODUCTS)

| SKU | Stars | USD | RUB | Что внутри | Психология |
|---|---:|---:|---:|---|---|
| `welcome_tripwire` | **99** (от 250) | $1.99 | ₽179 | +110 Energy, +60 XP · one-time | 60% скидка, Apple-Pay-cliff crusher |
| `photo_unlock` | 69 | $1.39 | ₽129 | 1 приватное фото + unlock 18+ в Vault | per-unit upsell |
| `starter_pack` | 250 | $4.99 | ₽449 | 160 Energy + 30 XP | entry pack |
| `plus_pack` | 600 | $11.99 | ₽1090 | 450 Energy + 80 XP | middle pack |
| `vip_week` | 750 | $9.99 | ₽890 | 7d VIP unlimited + 120 Energy | first VIP taste |
| `vip_month` | **1750** | $19.99 | ₽1890 | **30d VIP unlimited** + 400 Energy · `MOST POPULAR` | main revenue carrier |
| `royal_obsession` | 3500 | $44.99 | ₽4290 | **90d VIP** + 1200 Energy + priority GPU queue + exclusive scenes · `ANCHOR` | whale anchor + decoy |

### Виртуальные подарки (GIFTS) — мгновенный XP-буст + сцена

| SKU | Stars | USD | XP | Сцена-эффект |
|---|---:|---:|---:|---|
| `gift_wine` | 120 | $2.40 | +55 | Подсвечник + вино, мягкий флирт |
| `gift_lingerie` | 350 | $6.99 | +130 | Чёрное кружево, героиня примеряет live + VaultMedia |
| `gift_hotel` | 650 | $12.99 | +260 | Сцена переезжает в пентхаус |
| `gift_obsession` | 1000 | $19.99 | +450 | Максимальный скачок intimacy + exclusive 18+ |

### CryptoPay бонус

`CRYPTO_BONUS_PCT = 25` — +25% Energy сверху при оплате USDT/TON. Делает crypto rail выгоднее Stars для whales + уменьшает Apple-cut.

---

## 3. Free → Paid механика

```
Cold start (Deep-link или /start) 
    ↓
20 Energy free (settings.FREE_START_ENERGY)
+ 1 free voice note
+ Welcome Tripwire 99 Stars unlock OR Daily Streak claim
    ↓
Интимность растёт (Levels 1→5), unlock NSFW tier в Vault
    ↓
Три forcing-функции:
    A. Photo unlock (69 Stars) — каждая NSFW-фотка стоит
    B. Daily Energy экономия → Starter Pack (250 Stars)
    C. VIP unlimited (1750 Stars/мес) — главный pot
    ↓
Repeat purchase loop:
    - Gifts (120–1000 Stars) под каждую intimacy-механику
    - Royal Obsession (3500 Stars) для китов
    - CryptoPay +25% bonus для low-friction top-ups
```

Key gated metrics:

| Gate | Где | Эффект на LTV |
|---|---|---|
| Free start 20 Energy | `config.free_start_energy` | Шанс дойти до Turn 3 ≈ 55–65% (benchmark) |
| 1 free voice note | `User.free_voice_used` | Эмоциональный hook, поднимает CR1 на ~15% |
| Photo = 69 Stars unlock | `settings.photo_unlock_stars` | Per-item impulse purchase |
| VIP daily cap 30/30 photos/voices | `User.daily_vip_photos_used` | Защита маржи на VIP-китов |

---

## 4. Партнёрка / Affiliate

**35% lifetime RevShare**, настроено в `settings.partner_revshare_pct = 35`.

Attribution:
- `/start scene_<slug>_partner<id>` → `app/bot/deeplink.parse_start_arg` → `User.referrer_user_id`
- При любой `settle_paid_transaction` реферера автоматически дёргает `partner_commission_usd` в `app/billing/ledger.py:137–146`

Пути выплат:
- @CryptoBot USDT/TON (default, 0% комиссия)
- Внутри бота: `/partner` показывает Deep-Link `ref_<id>` + `partner_balance_usd`

Партнёр-пак: `python -m traffic_infra.partner_kit.pack_builder --partner-id 42` → ZIP с 24 creative-buckets (4.4MB), все deep-links уже вшиты.

---

## 5. Экономика на 1000 холодных стартов (benchmark RPV ≈ $0.35)

| Воронка | Коэффициент | Юзеров | Выручка |
|---|---:|---:|---:|
| Starts | 100% | 1000 | — |
| Activated (≥3 msg) | 55% | 550 | — |
| Hooked (≥8 msg) | 28% | 280 | — |
| Welcome Tripwire (99 Stars = $1.30 net) | 3.2% | 32 | $41.60 |
| Starter Pack (250 Stars = $3.25 net) | 1.1% | 11 | $35.75 |
| VIP month (1750 Stars = $22.75 net) | 0.9% | 9 | $204.75 |
| Gift chain (среднее $4 на платящего) | 15% from paying | ~8 | $32.00 |
| Crypto whale (Royal Obsession or anchor) | 0.15% | 1–2 | $44.99–$89.98 |

**Итого на 1000 стартов ≈ $350–$400 net** → RPV = **$0.35–$0.40**. 

Основной рычаг — percent доходящих до VIP month (`vip_month`), потому что это ~60% всей выручки на cohort.

---

## 6. Маржинальность по SKU (все `>85%` — ТЗ требование)

| SKU | Net $ на продажу | AI/GPU cost | Margin |
|---|---:|---:|---:|
| `welcome_tripwire` | $1.30 | $0.02 (fallback) / $0.08 (с LLM) | **94–98%** |
| `photo_unlock` | $0.90 | $0.03 (fal PuLID) / $0.015 (Novita) | **96–98%** |
| `starter_pack` | $3.25 | $0.20 (LLM+images+voice) | **94%** |
| `vip_week` | $9.74 | $0.30 (с лимитом 30/30/day) | **96%** |
| `vip_month` | $22.75 | $0.90 (месяц cap) | **96%** |
| `royal_obsession` | $45.49 | $2.70 (90d × priority) | **94%** |

При переходе на боевой LLM (OpenRouter Magnum-72b) margins остаются выше 90% за счёт energy-ограничений.

---

## 7. Серверные защиты монетизации

Уже в коде, не обойти:
- `assert_welcome_tripwire_eligible` (`app/billing/ledger.py`) — refuse на любые повторные попытки 99-Star tripwire после первой оплаты
- IDOR на `VaultMedia.user_id == user.id` в `/api/tma/checkout` и в `settle_paid_transaction`
- `Transaction.external_tx_id UNIQUE` — webhook retries идемпотентны
- `-40%` win-back скидка только если `rel.proactive_pings_sent >= 2` (`app/workers/tasks.py`)
- Daily VIP quota 30/30 фото+воисов с UTC-rollover (`User.touch_activity`)

---

## 8. Что MONEY-leak НЕ закрывает (and why)

- Juser самостоятельно даёт свой deep-link кому-то → partner_id = 0 → мы не теряем, просто upside уходит
- Отказ от Stars через Apple Pay refund (TG не возвращает commission) — риск <1% на объёме
- Chargeback на CryptoPay невозможен (crypto final)

Короче, revenue surface **чистый, маржа ≥90%**, главный рычаг — объём воронки до `vip_month` и % доходящих до `royal_obsession`.
