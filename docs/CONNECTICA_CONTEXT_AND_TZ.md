# Connectica — Продуктовый контекст и полное ТЗ на доработку Traffic & Growth Engine

## 1. Контекст самого продукта Connectica (из материалов фаундера)

- **Суть Connectica**: дейтинг-сервис нового поколения — **мэтчинг не по сухим анкетам и бесконечным свайпам, а через реальные локальные ивенты и совместные активности** (кино, стендапы, концерты, выставки, беговые/теннисные клубы, настолки, лекции, фестивали, гастро-ужины).
- **Текущая воронка продукта**: быстрый вход через Telegram-бота с анкетой/мэтчингом по выбранному мероприятию (`https://t.me/<CONNECTICA_TG_BOT>?start=ev_<slug>_<utm>`).
- **Главная проблема роста, которую решает этот проект**:
  В классическом холодном таргете на дейтинг высокий CAC и пустая матрица локальной ликвидности («зашёл в приложение, а на субботний концерт в моём городе никого нет»).
  **Connectica Traffic Engine** переворачивает воронку: мы берём **реальную афишу города на ближайшие 3–7 дней** и собираем людей, которые **УЖЕ хотят пойти на эти события, но им не с кем пойти**, из 4 самых быстрых и дешёвых каналов.

---

## 2. Текущее состояние кодовой базы (Что УЖЕ написано и менять не нужно)

В проекте уже реализован фундамент:
1. `app/config.py` (`Settings` на `pydantic-settings`):
   - Порт по умолчанию `8099`, `CONNECTICA_TG_BOT`, `CONNECTICA_DEFAULT_CITY="msk"`, `DATABASE_PATH`, `STORAGE_DIR`, опциональные `LLM_API_KEY / LLM_BASE_URL / LLM_MODEL` (`OpenAI`-совместимый API с обязательным `$0` офлайн-фоллбэком, если ключ пуст), `TIMEPAD_API_TOKEN`, `VK_ACCESS_TOKEN`, `SCRAPER_PROXY_URL`, `IG_SESSION_COOKIE`.
2. `app/db.py` (`aiosqlite` в режиме `WAL`):
   - Полная схема из 5 таблиц (`events`, `intent_leads`, `organizer_partners`, `bought_account_packs`, `funnel_clicks`).
   - Готовые асинхронные функции:
     - `init_db()`
     - `upsert_event(ev: dict) -> dict`
     - `list_events(city: str | None = None, limit: int = 50) -> list[dict]`
     - `get_event_by_slug(slug: str) -> dict | None`
     - `insert_intent_lead(lead: dict) -> int`
     - `list_intent_leads(min_score: int = 0, limit: int = 100) -> list[dict]`
     - `upsert_organizer_partner(org: dict) -> int`
     - `list_organizer_partners(city: str | None = None, limit: int = 100) -> list[dict]`
     - `save_bought_account_pack(pack: dict) -> int`
     - `list_bought_account_packs(limit: int = 100) -> list[dict]`
     - `record_funnel_click(event_slug, utm_source, gender_choice, goal_choice, redirected_to) -> int`
     - `get_dashboard_stats() -> dict`

---

## 3. Что нужно дописать и покрыть тестами (6 модулей)

### Модуль 1. `app/collectors/afisha_harvester.py` — Парсер живой городской афиши в комнаты мэтчинга
- Реализовать `async def harvest_city_events(city: str = "msk", limit: int = 12, allow_network: bool = True) -> list[dict]`:
  - Поддержка городов: `msk` (Москва), `spb` (Санкт-Петербург), `ala` (Алматы), `kzn` (Казань), `ekb` (Екатеринбург).
  - При `allow_network=True`: реальный HTTP-запрос к публичному API **KudaGo v1.4** (`https://kudago.com/public-api/v1.4/events/?location={loc}&actual_since={now_ts}&fields=id,title,place,dates,price,images,categories,site_url&expand=place&text_format=plain&page_size={limit}`, не требует ключа!) + опциональный коннектор к **Timepad API v1** (`https://api.timepad.ru/v1/events.json`, если задан `TIMEPAD_API_TOKEN`).
  - Обязательный бесшовный фоллбэк (для `ala` Алматы или при работе без сети / таймауте API): генерация реалистичной кураторской подборки ближайшего уикенда по категориям `standup`, `concert`, `cinema`, `sport`, `art`, `boardgames`, `gastro`, `party` с реальными типами площадок города, временем, ценой, контактом организатора и стартовым `solo_match_count` (`12..36`).
  - Каждое событие получает чистый URL-безопасный `slug` и сохраняется через `await upsert_event(...)`.

### Модуль 2. `app/collectors/intent_radar.py` — Радар горячего спроса «Не с кем пойти / Ищу компанию»
- Реализовать двухконтурный скоринг `score_companion_intent(text: str, city: str = "msk") -> dict`:
  - **Stage 1 (`$0`, `<1 ms` анти-спам фильтр)**: мгновенно отсекает (`intent_score = 0`) перекупов билетов, промоутеров, кассы, розыгрыши и коммерческий спам (*«продам 2 билета», «промокод на скидку», «официальная касса», «заказ столов»*).
  - **Stage 2 (Интент-скоринг `0..100` + опциональный LLM JSON-уточнитель при наличии `LLM_API_KEY`)**: ловит живые боли:
    - `solo_ticket_holder` (*«купил билет, а друг слился», «есть второй билет за компанию», «кто идёт в субботу на...»*) — `85..98` баллов.
    - `weekend_company_seeker` (*«не с кем пойти в кино / на стендап / в бар сегодня», «ищу компанию на вечер»*) — `75..90` баллов.
    - `new_in_city` (*«недавно переехал в Москву/Алматы, где тут знакомиться кроме тиндера?»*) — `70..85` баллов.
    - `activity_partner` (*«ищу партнёра на пробежку / теннис / настолки / выставку»*) — `65..82` балла.
  - Определяет `matched_category` (`concert`, `standup`, `cinema`, `sport`, `art`, `boardgames`, `party`).
- Реализовать `async def process_raw_social_signals(signals: list[dict], city: str = "msk") -> list[dict]`:
  - Привязывает пойманный сигнал к наиболее подходящему событию города из `list_events(city=city)` (если таблица пуста — вызывает `harvest_city_events(city, allow_network=False)`).
  - Генерирует два готовых текста без спам-триггеров:
    1. `draft_public_reply` — живой человеческий комментарий в ветку (без сырых `http`-ссылок для строгих площадок, с нативным упоминанием комнаты события в Connectica).
    2. `draft_dm_invite` + `deep_link_url` (`{PUBLIC_BASE_URL}/e/{slug}?utm={platform}` и прямой диплинк `https://t.me/{CONNECTICA_TG_BOT}?start=ev_{slug}_{platform}`).
  - Сохраняет лиды с `intent_score >= 55` через `insert_intent_lead`.
- Реализовать коннекторы сбора `async def scan_sources(city: str = "msk", mode: str = "demo_or_live") -> list[dict]`:
  - Поддержка парсинга публичных веток `Bluesky Jetstream / Search API`, `Reddit JSON`, стен/комментариев `VK API` (`wall.getComments` / `newsfeed.search`), комментариев под постами клубов/афиш в `Instagram` (`curl_cffi` с `impersonate="safari17_2_ios"`), плюс встроенный демо-пакет из 10 реалистичных сигналов (8 целевых + 2 спам-билетчика для проверки фильтра) при запуске без ключей.

### Модуль 3. `app/collectors/organizer_b2b.py` — B2B-движок бесплатного трафика через организаторов ивентов
- Организаторы стендапов, квизов, киноклубов, маркетов, беговых клубов и вечеринок теряют 25–35% продаж билетов, потому что одиночки стесняются приходить одни.
- Реализовать `render_organizer_qr_poster(event: dict, partner_url: str, out_path: Path) -> str`:
  - Через `Pillow` + `qrcode` рендерит стильный постер `1080x1350` (для Stories организатора и для печати тейбл-тента в баре/клубе): название события, крупный заголовок *«ИДЕШЬ БЕЗ КОМПАНИИ? НАЙДИ ПАРУ НА ЭТОТ ИВЕНТ ЗА 2 МИНУТЫ»*, контрастный QR-код на `partner_url`, подпись `CONNECTICA • МЭТЧИНГ ПО МЕРОПРИЯТИЯМ`. Без EXIF и без эмодзи.
- Реализовать `async def generate_b2b_organizer_kits(city: str = "msk", limit: int = 6) -> list[dict]`:
  - Генерирует постеры + готовые B2B-питчи организаторам с расчётом прироста проданных билетов (`est_solo_guests`) и сохраняет в `upsert_organizer_partner`.

### Модуль 4. `app/funnels/creative_studio.py` — Фабрика полиморфных Stories/Reels афиш `1080x1920`
- Реализовать `compute_dhash_hex(img: Image.Image) -> str` и `hamming_distance_hex(h1: str, h2: str) -> int`.
- Реализовать `render_weekend_digest_story(city: str, events: list[dict], out_path: Path, variant_seed: int = 0) -> dict`:
  - Рендерит вертикальный креатив `1080x1920` (*«КУДА НЕ НАДО ИДТИ ОДНОМУ В ЭТИ ВЫХОДНЫЕ — [ГОРОД]»*) со списком 3–4 реальных ивентов, бейджами *«N чел. уже ищут компанию»*, QR-кодом и ником бота `@ConnecticaBot`.
  - За счёт `variant_seed` меняет акценты свечения, кроп/отступы и цветовую схему, чтобы при массовом постинге через сетку покупных аккаунтов (`Stories / TikTok / Pinterest / Threads`) каждая картинка имела уникальный перцептивный хэш (`dHash`) и чистый JPEG без EXIF.

### Модуль 5. `app/funnels/bought_accounts_packs.py` — Нативные паки под покупные/прогретые аккаунты
- Реализовать `async def generate_bought_account_traffic_packs(city: str = "msk", count: int = 8) -> list[dict]`:
  - Генерирует готовые к заливу комплекты (`profile_bio`, `opener_script`, `handoff_script` БЕЗ прямых `http`-ссылок, уникальная `1080x1920` картинка) под 4 канала быстрого трафика с покупных аккаунтов:
    1. `dating_apps` (`Twinby`, `Pure`, `Tinder`, `Badoo`, `Mamba`, `Дайвинчик`): женские и мужские анкеты с заходом через конкретный реальный ивент этой пятницы/субботы (*«вместо скучных переписок — иду в субботу на [Ивент] в [Площадка], собираем мэтч в Connectica, пойдёшь?»*).
    2. `avito_leisure` (`Авито Досуг / Теннис / Настолки / Компания на концерт`): текст объявления + безопасный скрипт автоответа в чате Авито с переводом в `@ConnecticaBot` по нику.
    3. `tg_city_comments` (комментинг с прогретых аккаунтов под постами городских афиш и пабликов).
    4. `threads_shorts_storytelling` (готовые виральные треды/скрипты для `Threads` и `Shorts/TikTok`).
  - Сохраняет паки через `save_bought_account_pack`.

### Модуль 6. `app/main.py` + `app/static/index.html` — Вирусный преленд ивента + Веб-пульт управления
1. **Публичный преленд комнаты мероприятия `GET /e/{slug}` + `POST /e/{slug}/join`**:
   - Мобильная страница конкретного события: название, место, время, живой счётчик *«Уже {solo_match_count} человек ищут пару на этот ивент»*, быстрый выбор в 2 нажатия (`Кто ты` и `Кого ищешь: пару 1-на-1 / компанию 3–4 чел.`).
   - При нажатии логирует клик в `record_funnel_click(...)` и переводит пользователя в `https://t.me/{CONNECTICA_TG_BOT}?start=ev_{slug}_{gender}_{goal}` (с поддержкой пробоя in-app браузера Instagram/TikTok через нативную кнопку открытия `tg://resolve?domain=...` + веб-фоллбэк!).
2. **Пульт управления `GET /` (`app/static/index.html`) + REST API**:
   - `GET /api/stats`
   - `GET /api/events` и `POST /api/events/harvest`
   - `GET /api/leads` и `POST /api/leads/scan` (пакетный скан + форма ручной проверки любого текста комментария)
   - `GET /api/organizers` и `POST /api/organizers/generate`
   - `GET /api/packs` и `POST /api/packs/generate`
   - Раздача сгенерированных постеров через `StaticFiles` на `/creatives_static`.

---

## 4. Технические требования и критерии приёмки

1. **Никаких эмодзи**: ни в Python-коде, ни в HTML-интерфейсе, ни на рендерах `Pillow` (использовать чистую геометрию, бейджи и типографику; системные кириллические шрифты macOS `/System/Library/Fonts/Supplemental/Arial Bold.ttf`, `HelveticaNeue.ttc` и Linux `/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf`).
2. **Полная автономность (`$0` старт)**: все модули обязаны отрабатывать из коробки даже с пустым `.env` без внешних платных ключей, а при добавлении `LLM_API_KEY` / `SCRAPER_PROXY_URL` / `VK_ACCESS_TOKEN` автоматически включать боевые внешние интеграции.
3. **Автотесты (`pytest`)**:
   - `tests/test_collectors.py` — проверка парсинга/сидинга афиши, фильтрации билетных спамеров (`score == 0`) против живых одиночек (`score >= 70`), сохранения лидов и генерации B2B QR-постеров `1080x1350`.
   - `tests/test_funnels_and_api.py` — проверка рендера `1080x1920` афиш с разными `dHash`, отсутствия сырых `http://` ссылок в `handoff_script` для дейтингов/Авито, работы преленда `GET /e/{slug}` -> `POST /e/{slug}/join` (запись в `funnel_clicks` и редирект в ТГ-бота) и всех эндпоинтов `/api/*`.
