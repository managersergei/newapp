# VelvetPulse — Quickstart (локальный тест за 60 секунд, без ключей)

Цель: поднять продукт на своей машине и пощупать Mini App + админку, **без** `BOT_TOKEN`, **без** `CRYPTOPAY_API_TOKEN`, **без** `OPENROUTER_API_KEY`. Все платные фичи работают через локальные фоллбэки (LLM simulator, ffmpeg render, dry-mode Telegram client).

---

## Шаг 1 — установить и запустить

```bash
cd /path/to/newapp
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
ADMIN_API_KEY=test_admin_123 \
WEBHOOK_SECRET=test_webhook_123 \
ALLOW_DEV_WEBAPP_AUTH=true \
ENV=development \
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8090
```

Готово. Три URL:

- **Mini App** — <http://127.0.0.1:8090/app?dev_tg_id=777001>  
  (параметр `dev_tg_id` работает только пока `ENV != production` и `ALLOW_DEV_WEBAPP_AUTH=true` — именно поэтому мы передали их в env)
- **Админка** — <http://127.0.0.1:8090/admin>  
  В поле `X-Admin-Key` вставить `test_admin_123`
- **Healthcheck** — <http://127.0.0.1:8090/health>

---

## Шаг 2 — прогуляться по Mini App

На `/app` ты увидишь:
- 5 вкладок: **Девушки / Близость / 18+ Vault / Создать / VIP**
- Переключатель RU/EN в topbar
- Energy badge (стартовые 20)

Что проверить сразу:
1. **Выбрать героиню** — tap на Victoria/Alina/Yumi → активируется, hook приходит в чат
2. **Чат** — написать "привет" → приходит ответ с `mood` badge и 3 chips под пузырём (Plot-Choice Chips)
3. **"🫦 Прочитать её мысли"** — tap → списывает 1 Energy, раскрывает скрытый thought
4. **Близость** — проверить Daily Streak + Memory Journal (pin/delete)
5. **18+ Vault** → *Pose & Wardrobe Director* → выбрать позу+наряд → "Запросить новое приватное селфи"
6. **Создать героиню** — custom persona с appearance+personality
7. **VIP** — три SKU-карточки: 99-Star tripwire, 1750-Star vip_month с бейджем MOST POPULAR, 3500-Star royal_obsession с бейджем ANCHOR

---

## Шаг 3 — проверить админку

На `/admin` после ввода ключа:
- **KPIs** — ARPU, ARPPU, gross profit after partners+AI, net revenue
- **Revenue by rail** — Stars vs CryptoPay vs SBP
- **UTM Cohorts** — даже с тестовыми прогонами
- **Cohort LTV (D30/D60/D90)** — ARPU + revenue per source_tag
- **Active Experiments** — все 12 из `traffic_infra/experiments/registry.yaml` с SCALE/KILL/CONTINUE бейджами

---

## Шаг 4 — curl-тест воронки

Полный прогон за 3 команды — создать юзера, купить фотку, разблокировать:

```bash
# Активировать персонаж + чат
curl -sS "http://127.0.0.1:8090/api/tma/bootstrap?dev_tg_id=42" | head -c 800
```

```bash
# Прочитать daily streak
curl -sS "http://127.0.0.1:8090/api/tma/daily?dev_tg_id=42"
```

```bash
# Чат-turn (получишь reply + mood + suggested_choices + has_hidden_thought)
curl -sS -X POST "http://127.0.0.1:8090/api/tma/chat?dev_tg_id=42" \
  -H "Content-Type: application/json" \
  -d '{"message":"скинь фото в чём ты"}'
```

Проверка админ-API:

```bash
curl -sS "http://127.0.0.1:8090/api/admin/metrics" -H "X-Admin-Key: test_admin_123" | head -c 500
```

---

## Шаг 5 — прогнать E2E и проверить traffic infra

```bash
.venv/bin/pytest tests/ -q
```

```bash
# Прелендеры → data/traffic_pack_week1/prelanders/
.venv/bin/python -m traffic_infra.prelander.build_prelanders
```

```bash
# Список экспериментов
.venv/bin/python -m traffic_infra.experiments.runner list
```

```bash
# Стартуем гипотезу H-09 на партнёре 42, пишется manifest.json
.venv/bin/python -m traffic_infra.experiments.runner start H-09 --partner 42
```

Все 10 новых публикаторов (`google_ads_planner`, `vk_poster`, `pinterest_planner`, `youtube_shorts_planner`, `push_ad_planner`, `native_ad_planner`, `adult_ad_planner`, `email_sequence_builder`, `seo_brief_generator`, `influencer_outreach`, `discord_outreach`) запускаются без ключей и генерят JSON-планы в `data/traffic_pack_week1/`.

---

## Шаг 6 — попробовать Telegram-полуживой режим

Если хочешь увидеть НЕ Mini App, а живые TG-сообщения — нужен настоящий `BOT_TOKEN` от @BotFather и webhook:

```bash
BOT_TOKEN=<from @BotFather> \
ADMIN_API_KEY=test_admin_123 \
WEBHOOK_SECRET=test_webhook_123 \
ENV=development \
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8090
```

Потом на [ngrok](https://ngrok.com/) (или через Cloudflare Tunnel) пробросить публичный URL и:

```bash
curl -X POST "https://api.telegram.org/bot<BOT_TOKEN>/setWebhook" \
  -d "url=https://<your-ngrok>.ngrok-free.app/webhooks/telegram&secret_token=test_webhook_123"
```

И конфигуратор @BotFather одной командой:

```bash
BOT_TOKEN=<token> .venv/bin/python scripts/configure_botfather.py
```

Команды бота, меню и кнопка Mini App выставятся автоматом.

---

## Траблшутинг

| Ошибка | Решение |
|---|---|
| `ModuleNotFoundError: No module named 'app'` | Запускай из корня репы, pytest-ini / conftest.py кладут корень в PATH |
| `401 Missing X-Telegram-Init-Data` на `/app` | Нет `dev_tg_id=X` в URL или `ALLOW_DEV_WEBAPP_AUTH=false` |
| `httpx.ProxyError 403` на `/webhooks/telegram` в тестах | Не прописан `BOT_TOKEN`, `has_real_bot_token` = false, dry-mode не триггерит исходящие HTTP — ожидаемое поведение |
| `sqlite3.IntegrityError UNIQUE constraint failed` при повторном запуске тестов | Удалить `data/companion.db*` и перезапустить |
| `No such table` при первом старте | `app/db/session.init_db()` вызывается на startup; если крашится — `rm data/companion.db*` и перезапустить |

Если что-то совсем не идёт — скажи, какой экран и какая ошибка, разберёмся.
