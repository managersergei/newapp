# VelvetPulse AI — Autonomous Dual-Market (EN + RU) 21+ AI Companion Bot & Mini App

Полностью автономный коммерческий продукт в Telegram (`Python 3.12` + `FastAPI` + встроенный `NativeTelegramDispatcher` / `aiogram 3` + `Telegram Mini App` + визуальная админка `/admin`), готовый одновременно под **Tier-1 Global (`EN`: Reddit, X, Shorts -> Stars + USDT/TON)** и **СНГ (`RU`: Reels, TG-каналы -> Stars + СБП + Крипта)**.

## Принятые продуктовые и архитектурные решения

1. **Бренд и Dual-Market воронка (`VelvetPulse 21+`)**:
   - Автоопределение языка юзера при старте (`ru/uk/be/kk` -> Русский + СБП/Stars/USDT; остальные локали -> Английский + Stars/USDT) с мгновенным переключателем `RU / EN` в шапке Mini App и по команде `/lang`.
   - Авто-конфигуратор профиля `@BotFather` (`scripts/configure_botfather.py`) одной командой выставляет двуязычные меню команд, продающие App-Store-safe описания и кнопку запуска Mini App.
2. **Двухконтурная защита кассы (`Two-Tier Vault Shield`, `SAFE_STARS_MODE=true`)**:
   - Исключает iOS-блокировки бота и заморозку 21-дневного вывода Stars на Fragment: в самом чате через `sendPaidMedia` продаются App-Store-safe `Tease`-превью, а полные `18+` оригиналы без цензуры автоматически открываются внутри `Private Photo Vault` в Mini App (проверка подписи `WebAppData HMAC-SHA256`).
3. **Многоуровневый GPU-конвейер удержания одного лица (`Face Consistency`)**:
   - **Витрина `Tease / SFW`**: `fal-ai/flux-pulid` (`$0.03/кадр`, удержание лица с одного референса).
   - **Day-1 Serverless `18+ NSFW Vault` (без девопса)**: прямой коннектор к `Novita AI v3 Async` (`lustifySDXLNSFW` / `JuggernautXL` + `LoRA`, `$0.015/кадр`).
   - **High-Scale `18+ NSFW Vault`**: встроенный драйвер `RunPod Serverless ComfyUI` + готовый граф [comfyui_sdxl_faceid_workflow.json](deploy/comfyui_sdxl_faceid_workflow.json) (`SDXL + IPAdapterFaceIDPlusV2 + зашитый 21+ Negative Prompt`).
4. **3-Layer Hybrid Memory + `Scene State Continuity` + `Anti-Slop`**:
   - Досье юзера + живой трекер одежды и локации героини (`scene_state_json`) + косинусный поиск воспоминаний + бан повторяющихся фраз + нарезка ответов на живые короткие бабблы и голосовые `.ogg Opus`.
5. **Нулевая зависимость от внешних пакетов при локальном старте**:
   - Работает и поверх `aiogram 3.x`, и поверх встроенного `NativeTelegramDispatcher` (`httpx` Bot API 7.11+ с полной поддержкой `sendPaidMedia`, `createInvoiceLink`, `getUpdates` и вебхуков).

## Мгновенный запуск на macOS

```bash
cd /Users/sergei/Downloads/shaggyfarm_export/ai-companion-bot
cp .env.example .env

# 1. Автонастройка команд и описания бота в @BotFather (после вставки BOT_TOKEN в .env)
../.venv/bin/python scripts/configure_botfather.py

# 2. Генерация 6 вертикальных 9:16 MP4 видео-креативов и постеров (3 EN + 3 RU)
../.venv/bin/python scripts/promo_factory.py --lang all --count 3

# 3. Запуск продукта (Telegram Bot + Mini App + Billing Webhooks + Visual Admin UI)
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8090
```

Точки входа после старта:
- **Telegram Mini App (`5` вкладок, `RU/EN`)**: `http://127.0.0.1:8090/app`
- **Визуальная админ-панель когорт, ARPU и управления**: `http://127.0.0.1:8090/admin`
- **Healthcheck**: `http://127.0.0.1:8090/health`

## Боевой деплой в продакшен (`Postgres 16 + pgvector + Redis 7`)

```bash
docker compose up -d --build
```
