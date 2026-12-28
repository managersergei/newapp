# Bot Setup Guide — BotFather + ngrok за 15 минут

Пошаговая инструкция с готовыми вариантами имён, описаний и аватарок — всё что нужно отдать @BotFather.

---

## 0. Что такое ngrok и зачем он нужен

**ngrok** — бесплатный туннель, который прокидывает публичный HTTPS-URL на твой локальный порт `127.0.0.1:8090`. Нужен для одной штуки: Telegram не может достучаться до твоего локального uvicorn напрямую (у тебя же нет публичного IP), поэтому ngrok даёт **публичный URL** типа `https://xxxxx.ngrok-free.app`, который Telegram вебхук будет дёргать.

**Где брать:** https://ngrok.com/download — бесплатный плен даёт 1 случайный subdomain, обновляющийся при каждом перезапуске. Регистрация — email + пароль, 2 минуты.

**Альтернативы:**
- **Cloudflare Tunnel** — бесплатно + стабильный URL на своём домене. Больше настройки (~15 мин), но результат надёжнее. [инструкция](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/)
- **Serveo.net** (`ssh -R 80:localhost:8090 serveo.net`) — без регистрации, менее стабильный
- **localhost.run** (`ssh -R 80:localhost:8090 localhost.run`) — похоже на serveo

Запуск ngrok после установки:
```bash
ngrok http 8090
```
Он покажет `Forwarding https://xxxxx.ngrok-free.app → http://localhost:8090`. Этот `https://xxxxx.ngrok-free.app` — публичный URL твоего бота.

---

## 1. @BotFather — создание бота

Открываешь [@BotFather](https://t.me/BotFather) в Telegram → `/newbot` → он спросит:

### Display name (как показывается в чате, можно менять в любой момент)

Варианты, от нейтрального к прямому:

1. **VelvetPulse — Night Companion 21+** (brand-forward, самый безопасный)
2. **VelvetPulse — твой ночной собеседник (21+)**
3. **Виктория · AI Companion 21+** (персонифицировано, работает хуже на cold traffic потому что одна героиня, но зато эмоционально)
4. **VelvetPulse · AI Girlfriend 21+**
5. **Velvet Nights — AI 21+ Companion**

**Мой выбор:** `VelvetPulse — Night Companion 21+` — не триггерит TG-модерацию, но моментально понятно о чём это.

### Username (неизменяемый, должен заканчиваться на `bot`)

Варианты, от короткого к понятному:

| Username | Длина | Доступность в TG нужно проверить вручную |
|---|---:|---|
| `velvetpulse_bot` | 14 | скорее всего занят, проверь |
| `velvetpulse21_bot` | 16 | скорее всего свободен |
| `velvet_pulse_bot` | 16 | скорее всего свободен |
| `velvet_night_bot` | 15 | хорошая запасная |
| `velvetnights_bot` | 15 | fallback если основной занят |
| `vp_companion_bot` | 15 | очень нейтрально, хуже CTR |
| `velvet_vibe_bot` | 14 | brand-safe fallback |

**Мой выбор:** `velvetpulse21_bot` (если свободен), fallback → `velvet_pulse_bot`.

### Описание (max 512 символов, видно в поиске и до старта)

**RU — рекомендую:**
> Твой AI-собеседник в Telegram с настоящей памятью · 21+
>
> ✦ Виктория, Алина, Юми — три живые героини с характером  
> ✦ Запоминает тебя между сессиями: имя, работу, предпочтения  
> ✦ Голосовые с дыханием + видео-кружочки + Private Vault  
> ✦ Старт бесплатный, первый пакет 99 Stars (разово)
>
> Жми Start, выбирай спутницу на сегодняшнюю ночь.

**EN:**
> Your Telegram-native AI companion with real memory · 21+
>
> ✦ Three personas — strict, playful, emotional — all live  
> ✦ Remembers you between sessions: name, job, preferences  
> ✦ Breathy voice notes + round video messages + Private Vault  
> ✦ Free start, 99-Star welcome pack (one-time only)
>
> Press Start and pick who meets you tonight.

### Short description / "About" (max 120 символов, видно в header чата)

Один из:
- `AI-компаньон в Telegram с настоящей памятью · 21+`
- `Three live personas · persistent memory · 21+`
- `Твой ночной собеседник 21+ · бесплатный старт`

Я бы на старт поставил первый.

### Аватарка (512×512 PNG, max 512KB)

В `data/branding/avatars/` лежат 4 варианта, свежие:

| Файл | Эстетика | Для чего |
|---|---|---|
| `avatar_1_velvet_mark.png` | V-монограмма на crimson→violet gradient + "21+" badge | **Main — рекомендую**. Универсально, читается даже на 32×32 |
| `avatar_2_strict_office.png` | VP на тёмном navy + warm window glow | Если делаешь упор на strict_boss архетип |
| `avatar_3_neon_night.png` | V с неон-рингом, cyan+magenta | Если целишь более модную/моложе аудиторию |
| `avatar_4_midnight_blush.png` | Blush heart + VELVETPULSE wordmark | Самый эмоциональный, но проигрывает первому в разборчивости на мелком масштабе |

Скачиваешь любую → В BotFather: `/mybots` → выбираешь бота → `Edit Bot` → `Edit Botpic` → загружаешь.

---

## 2. BotFather commands (быстрые кнопки)

В @BotFather: `/setcommands` → выбираешь бота → вставляешь:

```
start - Начать знакомство
girls - Выбрать героиню
daily - Забрать ежедневную награду
vip - VIP и энергия
gifts - Подарить ей что-то
partner - Партнёрка 35% RevShare
lang - Переключить RU/EN
status - Energy / VIP статус
```

Или одной командой из репы:
```bash
BOT_TOKEN=<ваш_токен> .venv/bin/python scripts/configure_botfather.py
```
Этот скрипт выставит команды, описания, короткую about-строку и Mini App кнопку автоматически.

---

## 3. Привязка Mini App кнопки

В @BotFather: `/newapp` → выбираешь бота → загружаешь иконку (**ту же avatar_1**) → вводишь:
- **Title**: `VelvetPulse`
- **Short description**: `AI-компаньон с настоящей памятью · 21+`
- **URL**: `https://xxxxx.ngrok-free.app/app` (твой ngrok URL + `/app`)
- **Menu button**: ✓ attach

---

## 4. Настройка webhook'а на ngrok URL

После того как ngrok запущен и показывает URL:

```bash
curl -X POST "https://api.telegram.org/bot<BOT_TOKEN>/setWebhook" \
  -d "url=https://xxxxx.ngrok-free.app/webhooks/telegram&secret_token=test_webhook_123"
```

Проверить:
```bash
curl "https://api.telegram.org/bot<BOT_TOKEN>/getWebhookInfo"
```
Должно показывать `"url":"https://xxxxx.ngrok-free.app/webhooks/telegram"` и `pending_update_count: 0`.

Запуск бота:
```bash
BOT_TOKEN=<token> \
CRYPTOPAY_API_TOKEN=<optional> \
ADMIN_API_KEY=admin_YOUR_RANDOM_STRING \
WEBHOOK_SECRET=test_webhook_123 \
BOT_USERNAME=velvetpulse21_bot \
WEBAPP_PUBLIC_URL=https://xxxxx.ngrok-free.app/app \
ENV=development \
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8090
```

Пишешь `/start` своему боту в Telegram → если всё правильно, бот отвечает и показывает героинь.

---

## 5. Траблшутинг

| Проблема | Решение |
|---|---|
| @BotFather: username taken | Попробуй другой из списка выше, или добавь `_live`, `_app`, `_io` |
| Webhook не ловит апдейты (`pending_update_count` растёт) | Проверь `WEBHOOK_SECRET` совпадает в env и в `setWebhook` + ngrok жив |
| Mini App кнопка не открывается | URL должен быть `https://` (ngrok даёт), **не `http://`** |
| Бот не отправляет фото/голос | Проверь `BOT_TOKEN` без подстрок `PLACEHOLDER`/`REPLACE` — иначе dry_mode |
| Платежи Stars не проходят | На тесте проверь `pre_checkout_query` в `/webhooks/telegram` логах — ответ `ok: true` |

---

## 6. Чеклист «бот живой»

- [ ] `/start` отвечает приветствием
- [ ] Героини отображаются каруселью
- [ ] `/daily` даёт +5 Energy
- [ ] Mini App открывается по кнопке
- [ ] В Mini App чат отправляет сообщения и возвращает reply + mood + chips
- [ ] «🫦 Прочитать её мысли» списывает 1 Energy и показывает thought
- [ ] 99-Star welcome tripwire на `/vip` показывается с бейджем "ТОЛЬКО 1 РАЗ"
- [ ] `/partner` показывает твой реф-линк с 35%
- [ ] `/admin` в браузере показывает панель

После этого бота можно смело показать 5–10 знакомым и собрать первый фидбэк перед трафиком.
