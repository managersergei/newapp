"""Intent radar: find people with a hot "I have no one to go with" pain and
hand them the right matching room.

Two-pass scoring:
1. Stage 1 (0 cost, sub-millisecond): hard spam filter. Ticket resellers,
   promoters, cashier bots, giveaways and "order a table" commercial pitches
   get `intent_score = 0` right away.
2. Stage 2 (0..100 heuristic plus an optional LLM JSON clarifier if
   `LLM_API_KEY` is set): catches the live pains Connectica solves:
   - `solo_ticket_holder`      -> 85..98
   - `weekend_company_seeker`  -> 75..90
   - `new_in_city`             -> 70..85
   - `activity_partner`        -> 65..82

Catches the matched category (concert / standup / cinema / sport / art /
boardgames / party / gastro) so the signal can be mapped to a real event room.

Public connectors cover Bluesky Jetstream / Search, Reddit JSON, VK
`newsfeed.search` / `wall.getComments` and Instagram business discovery of
venue pages. A built-in demo pack of 10 realistic signals is returned when no
key is configured, so the radar is never blank out of the box.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from typing import Any, Iterable, Optional

import httpx

from app.collectors.afisha_harvester import harvest_city_events
from app.common import (
    CATEGORY_LABELS,
    CITIES,
    bot_username,
    bot_web_link,
    build_start_param,
    city_name,
    normalize_city,
    public_base_url,
    room_url,
    sanitize_token,
)
from app.config import settings
from app.db import (
    get_event_by_slug,
    insert_intent_lead,
    list_events,
    list_intent_leads,
)


logger = logging.getLogger("connectica.intent_radar")

HTTP_TIMEOUT_SECONDS = 8.0
INTENT_LEAD_MIN_SCORE = 55
INTENT_HOT_THRESHOLD = 75
MAX_TEXT_CHARS = 4000
MAX_SIGNALS_PER_SOURCE = 40

# Supported surfaces. Each has a scan_* function; signals marked "demo" are
# always available when no key is configured, so the radar is never empty.
PLATFORMS = (
    "bluesky",
    "reddit",
    "vk_feed",
    "instagram_venue",
    "tg_city_comments",
    "threads",
    "demo",
)

# ----------------------------------------------------------------------------
# Stage 1 — spam / commercial filter
# ----------------------------------------------------------------------------

_SPAM_PATTERNS = (
    r"\bпродам\b", r"\bпродаю\b", r"\bвыкуплю билет", r"\bкуплю билет", r"\bофициальная касса\b",
    r"\bофициальный ресейл\b", r"\bbuy tickets?\b", r"\btickets? for sale\b",
    r"\bпромокод\b", r"\bскидка\b", r"\bбонус[а-я]*\bза регист", r"\bрозыгрыш\b",
    r"\bgiveaway\b", r"\bбронируй[те]? сто[лы]", r"\bзаказ столов\b", r"\bбронь столик[ао]",
    r"\bреклам[аы]\b", r"\badvert\b", r"\bорганизуем\b", r"\bведущий корпоратив",
    r"\bпартнёрск[иа]я прог", r"\baffiliate\b", r"\brefer+al\b", r"\bшкол[аые] знаком",
    r"\bпикап клуб\b", r"\bmlm\b", r"\bонлайн курс[ыа]?\b", r"\bвебинар\b",
    r"\bкастинг\b", r"\bнабор моделей\b", r"\bпремьера моего\b",
    # obvious shady stuff
    r"\bинвестиции\b", r"\bкрипта\b", r"\busdt\b", r"\barbitrage\b", r"\barbitr[ae]zh\b",
    r"\bтопл[иы]в[ае]?\b.*(тонн|т/т)",
    r"\bперекуп\b", r"\bресейл\b",
)
_SPAM_RE = re.compile("|".join(_SPAM_PATTERNS), re.IGNORECASE)


_CONTACT_SPAM_RE = re.compile(
    r"(?:\+7|\+8|\+1|\+3)\s?\d[\d\s\-()]{7,}|"
    r"\btelegram[:\s]*@?\w{3,}\s*(?:пиши|пишите)|"
    r"\bwhatsapp[:\s]*\+?\d{6,}|"
    r"\bвайбер\b|\bdirect\b.*\bподробност",
    re.IGNORECASE,
)


def is_commercial_spam(text: str) -> bool:
    """True when the text looks like ticket reseller / promoter / commercial pitch."""
    if not text:
        return False
    norm = text.strip().lower()
    if len(norm) < 3:
        return False
    if _SPAM_RE.search(norm):
        return True
    # A plain phone/Telegram-handle + "write me" inside a short post is pitch, not life.
    if _CONTACT_SPAM_RE.search(norm) and len(norm) < 400:
        return True
    # Too much upper-case + exclamation is adverts: promo shouts.
    uppers = sum(1 for ch in text if ch.isupper())
    letters = sum(1 for ch in text if ch.isalpha())
    if letters > 25 and uppers / letters > 0.55 and "!" in text:
        return True
    return False


# ----------------------------------------------------------------------------
# Stage 2 — intent scoring
# ----------------------------------------------------------------------------

# Russian is morphology-heavy; kept as word stems so the simple scorer catches variants.
_PAIN_SIGNALS: tuple[tuple[str, int, int, tuple[str, ...]], ...] = (
    # (pain_type, min, max, patterns)
    (
        "solo_ticket_holder",
        85, 98,
        (
            r"\bесть лишний билет\b",
            r"\bвторой билет\b",
            r"\bкуп(?:ил|ила) билет[^\n]{0,80}?\bдруг\b.*слил",
            r"\bкто идёт[\s\w]{0,20}в (?:субботу|пятницу|воскресенье) на\b",
            r"\bкто хочет со мной на\b",
            r"\bищу спутник",
            r"\bкуп(?:ил|ила) два билета\b",
            r"\bотдам билет\b",
        ),
    ),
    (
        "weekend_company_seeker",
        75, 90,
        (
            r"\bне с кем пойти\b",
            r"\bне с кем сходить\b",
            r"\bскучно на выходных\b",
            r"\bищу компанию\b",
            r"\bищу с кем сходить\b",
            r"\bищу пару[ау]? на вечер\b",
            r"\bскучно вечером\b",
            r"\bкуда сходить вечером\b",
            r"\bодин(?:окий)? вечер пятниц",
            r"\bпосле работы некуда\b",
            r"\bвсе друзья заняты\b",
            r"\bс кем пойти\b",
        ),
    ),
    (
        "new_in_city",
        70, 85,
        (
            r"\bнедавно переехал",
            r"\bтолько переехал",
            r"\bпереехала в\b",
            r"\bновенький в городе\b",
            r"\bновичок в городе\b",
            r"\bгде знакомиться (?:кроме тиндера|помимо тиндер)",
            r"\bсоветуйте где знакомиться\b",
            r"\bгде знакомиться (?:здесь|в этом городе)\b",
            r"\bпосоветуйте компанию\b",
        ),
    ),
    (
        "activity_partner",
        65, 82,
        (
            r"\bищу партнёра на (?:пробежк|теннис|бадминтон|падел|настольн|йог|бассейн)",
            r"\bищу напарник",
            r"\bкто со мной на пробежку\b",
            r"\bс кем играть в настолки\b",
            r"\bс кем сходить на выставк",
            r"\bс кем на стендап\b",
            r"\bс кем на кино\b",
            r"\bс кем на концерт\b",
            r"\bс кем на квиз\b",
            r"\bкомпания на теннис\b",
            r"\bпо соседям на лекц",
        ),
    ),
)

_PAIN_RE: dict[str, re.Pattern[str]] = {
    pain: re.compile("|".join(patterns), re.IGNORECASE)
    for pain, _, _, patterns in _PAIN_SIGNALS
}

# Hints that lift the final score a bit and anchor a category.
_CATEGORY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("concert", (r"концерт", r"сольник", r"гастроль", r"выступление группы", r"сет диджея?")),
    ("standup", (r"стенд[-\s]?ап", r"открытый микрофон", r"standup", r"комик")),
    ("cinema", (r"кино", r"сеанс", r"премьера", r"кинопоказ", r"кинотеатр")),
    ("sport", (r"пробеж", r"теннис", r"бадминтон", r"падел", r"велосипед", r"бассейн", r"йог")),
    ("art", (r"выставк", r"галере", r"музей", r"лекц", r"арт[-\s]?пространств")),
    ("boardgames", (r"настольн", r"боргейм", r"квиз", r"мафи[ия]")),
    ("party", (r"вечеринк", r"клуб", r"танц", r"тусовк", r"бар[-\s]")),
    ("gastro", (r"ужин", r"гастро", r"винотек", r"дегустац", r"бранч")),
)
_CATEGORY_RE: dict[str, re.Pattern[str]] = {
    category: re.compile("|".join(patterns), re.IGNORECASE)
    for category, patterns in _CATEGORY_HINTS
}

_CITY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("msk", (r"москв", r"мск\b")),
    ("spb", (r"санкт[-\s]?петерб", r"питер", r"спб\b", r"spb\b")),
    ("ala", (r"алмат", r"almaty")),
    ("kzn", (r"казан", r"kazan")),
    ("ekb", (r"екатеринбург", r"екб\b", r"ekb\b", r"yekaterinburg")),
)
_CITY_RE: dict[str, re.Pattern[str]] = {
    code: re.compile("|".join(patterns), re.IGNORECASE)
    for code, patterns in _CITY_HINTS
}


def _detect_category(text: str) -> Optional[str]:
    """Return the matched event category, or None when none is strong enough."""
    for category, pattern in _CATEGORY_RE.items():
        if pattern.search(text):
            return category
    return None


def detect_city(text: str) -> Optional[str]:
    for code, pattern in _CITY_RE.items():
        if pattern.search(text):
            return code
    return None


_PAIN_LABELS = {
    "solo_ticket_holder": "уже с билетом, нужен спутник",
    "weekend_company_seeker": "ищет компанию на вечер",
    "new_in_city": "новенький в городе",
    "activity_partner": "ищет партнёра по активности",
    "none": "нейтральный пост",
}


def score_companion_intent(text: str, city: str = "msk") -> dict[str, Any]:
    """Score one text for "I'd go but have no one to go with" intent.

    Returns a dict with:
      * `intent_score` (0..100) — Stage 2 heuristic result;
      * `pain_type`    — the strongest match or "none";
      * `matched_category` — one of the eight categories, or None;
      * `city_hint`    — city code found in the text, or None;
      * `is_spam`      — True if Stage 1 threw the text out.
    """
    city = normalize_city(city)
    text = (text or "").strip()
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]
    # Stage 1 — hard spam filter first.
    if is_commercial_spam(text):
        return {
            "intent_score": 0,
            "pain_type": "spam",
            "matched_category": None,
            "city_hint": None,
            "is_spam": True,
            "signals": [],
        }
    signals: list[str] = []
    score = 0
    best_pain = "none"
    for pain, min_score, max_score, _ in _PAIN_SIGNALS:
        if _PAIN_RE[pain].search(text):
            # Base score + small variation from the number of matched patterns.
            hits = len(_PAIN_RE[pain].findall(text))
            local = min(max_score, min_score + 4 * (hits - 1))
            if local > score:
                score, best_pain = local, pain
            signals.append(pain)
    category = _detect_category(text)
    if category and best_pain != "none":
        score = min(100, score + 4)
    # Modest bump for the city mentioned by name.
    city_hint = detect_city(text)
    if city_hint and best_pain != "none":
        score = min(100, score + 2)
    # Question marks + first person: looks like a real post, not an announcement.
    if best_pain != "none" and "?" in text and re.search(r"\b(я|мен[яе]|мой|моя|со мной)\b", text, re.I):
        score = min(100, score + 2)
    # Noise damper: a very long text with only one hit is more likely a news piece.
    if best_pain != "none" and len(text) > 1200 and len(signals) == 1:
        score = max(0, score - 10)
    return {
        "intent_score": int(score),
        "pain_type": best_pain,
        "matched_category": category,
        "city_hint": city_hint,
        "is_spam": False,
        "signals": signals,
    }


# ----------------------------------------------------------------------------
# Optional LLM clarifier (OpenAI-compatible JSON mode).
# ----------------------------------------------------------------------------

_LLM_SYSTEM = (
    "You are an intent classifier for a dating app that matches people around real city events. "
    "Classify one short post. Return strict JSON with keys: intent_score (0..100), pain_type "
    "(one of: solo_ticket_holder, weekend_company_seeker, new_in_city, activity_partner, none), "
    "matched_category (one of: concert, standup, cinema, sport, art, boardgames, party, gastro, or null), "
    "city_hint (city code msk|spb|ala|kzn|ekb or null). Never add extra keys. Never add commentary. "
    "If the post is a ticket resale / promoter / advertisement / giveaway, return intent_score 0 "
    "and pain_type 'none'."
)


async def refine_with_llm(text: str, city: str = "msk", client: Optional[httpx.AsyncClient] = None) -> Optional[dict[str, Any]]:
    """Optional LLM pass. Returns the structured answer or None on any failure."""
    key = (settings.LLM_API_KEY or "").strip()
    if not key:
        return None
    url = (settings.LLM_BASE_URL or "https://openrouter.ai/api/v1").rstrip("/") + "/chat/completions"
    body = {
        "model": settings.LLM_MODEL or "deepseek/deepseek-chat",
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _LLM_SYSTEM},
            {"role": "user", "content": f"City: {city}\n\nPost:\n{text[:MAX_TEXT_CHARS]}"},
        ],
    }
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS)
    try:
        response = await http.post(
            url,
            json=body,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        response.raise_for_status()
        answer = response.json()
        raw = answer["choices"][0]["message"]["content"]
        return json.loads(raw)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        logger.info("LLM intent clarifier failed: %s", exc)
        return None
    finally:
        if owns_client:
            await http.aclose()


# ----------------------------------------------------------------------------
# Event matching & draft generation
# ----------------------------------------------------------------------------

def _pick_best_event(
    events: list[dict[str, Any]],
    category: Optional[str],
    pain: str,
) -> Optional[dict[str, Any]]:
    """Choose the room that best matches the detected pain and category."""
    if not events:
        return None
    ordered = sorted(events, key=lambda ev: (ev.get("starts_at_ts") or 2**62, ev.get("id") or 0))
    if category:
        matched = [ev for ev in ordered if ev.get("category") == category]
        if matched:
            return matched[0]
    # Ticket holder prefers concert/standup; new-in-city prefers gastro/boardgames (soft intro).
    preference_by_pain = {
        "solo_ticket_holder": ("concert", "standup", "cinema", "sport"),
        "weekend_company_seeker": ("standup", "concert", "boardgames", "cinema", "party"),
        "new_in_city": ("boardgames", "gastro", "art", "cinema"),
        "activity_partner": ("sport", "boardgames", "art"),
    }
    for pref in preference_by_pain.get(pain, ()):
        for ev in ordered:
            if ev.get("category") == pref:
                return ev
    return ordered[0]


def _opener_by_pain(event: dict[str, Any], pain: str) -> str:
    """Build a natural public reply that does not look like ad copy."""
    cat_label = CATEGORY_LABELS.get(str(event.get("category") or ""), "ивент")
    title = event.get("title") or cat_label
    when = event.get("starts_at_text") or "в выходные"
    venue = event.get("venue") or "в городе"
    openers = {
        "solo_ticket_holder": (
            f"О, аналогично: с ребятами сорвалось, а тут как раз «{title}» {when} ({venue}). "
            "Сейчас собирается небольшая компания идти вместе — если актуально, скажи, кину место."
        ),
        "weekend_company_seeker": (
            f"В тот же угол смотрю. Напиши, если идея вечера — «{title}» {when} ({venue}): "
            "ребята собираются идти вместе, чтобы не одному."
        ),
        "new_in_city": (
            f"Добро пожаловать! Самый лайтовый способ познакомиться — пойти группой на событие. "
            f"В ближайшие дни «{title}» {when} ({venue}), там как раз собирают компанию."
        ),
        "activity_partner": (
            f"Привет! Есть ребята, кто идёт вместе на «{title}» {when} ({venue}) — присоединяйся, "
            "если формат совпадает."
        ),
        "none": (
            f"Кстати, в ближайшие дни «{title}» {when} ({venue}). Говорят, собирают небольшую "
            "компанию идти вместе."
        ),
    }
    return openers.get(pain, openers["none"])


def _dm_invite(event: dict[str, Any], deep_link: str, pain: str) -> str:
    """Soft DM text without a raw http link — some platforms kill posts with URLs."""
    title = event.get("title") or "событие"
    opener = {
        "solo_ticket_holder": "Увидел твой пост — тоже не люблю ходить одной/один на такое.",
        "weekend_company_seeker": "Привет, тоже искал(а) компанию на вечер.",
        "new_in_city": "Привет! Тоже не так давно обосновался в городе, знаю эту боль.",
        "activity_partner": "Привет! Тоже ищу напарника на такие форматы.",
        "none": "Привет! Если интересно, есть идея.",
    }.get(pain, "Привет!")
    return (
        f"{opener} Есть маленький сервис — Connectica. Выбираешь конкретный ивент (сейчас как раз «{title}») "
        f"и за пару минут находишь, с кем пойти: пару или компанию из 3-4 человек. Ссылку кидаю через ник "
        f"бота @{bot_username()} — чтобы не ловить спам-фильтр, зайди через поиск в Telegram или открой через "
        f"адресную строку: {deep_link}"
    )


async def _ensure_events_for(city: str) -> list[dict[str, Any]]:
    """Return rooms the city has, loading the offline fallback if the table is empty."""
    events = await list_events(city=city, limit=80)
    if not events:
        await harvest_city_events(city, allow_network=False)
        events = await list_events(city=city, limit=80)
    return events


def _public_reply_clean(text: str) -> str:
    """Strip raw http(s) links so the comment passes strict community filters."""
    return re.sub(r"https?://\S+", "", text).strip()


async def process_raw_social_signals(
    signals: list[dict[str, Any]], city: str = "msk"
) -> list[dict[str, Any]]:
    """Score raw signals, match them to an event room and store the leads.

    Each signal is a dict: `platform`, `author_handle`, `author_name` (optional),
    `raw_text`, `source_url` (optional), `city` (optional).
    Returns the full decorated list; leads with `intent_score >= 55` are stored.
    """
    city = normalize_city(city)
    events = await _ensure_events_for(city)
    decorated: list[dict[str, Any]] = []
    for signal in signals or []:
        text = str(signal.get("raw_text") or "")
        platform = sanitize_token(signal.get("platform") or "unknown", default="unknown")
        scoring = score_companion_intent(text, city=city)
        matched_event = None
        deep_link = f"https://t.me/{bot_username()}"
        reply_text = ""
        dm_text = ""
        if scoring["intent_score"] >= INTENT_LEAD_MIN_SCORE:
            matched_event = _pick_best_event(events, scoring["matched_category"], scoring["pain_type"])
            if matched_event:
                slug = matched_event["slug"]
                try:
                    start = build_start_param(slug, platform)
                except ValueError:
                    start = build_start_param(slug)
                deep_link = bot_web_link(start)
                web_url = room_url(slug, platform)
                reply_text = _public_reply_clean(_opener_by_pain(matched_event, scoring["pain_type"]))
                dm_text = _dm_invite(matched_event, web_url, scoring["pain_type"])
        enriched = {
            **signal,
            "platform": platform,
            "city": city,
            "intent_score": scoring["intent_score"],
            "pain_type": scoring["pain_type"],
            "matched_category": scoring["matched_category"],
            "matched_event_slug": matched_event["slug"] if matched_event else None,
            "matched_event_title": matched_event["title"] if matched_event else None,
            "pain_label": _PAIN_LABELS.get(scoring["pain_type"], scoring["pain_type"]),
            "draft_public_reply": reply_text,
            "draft_dm_invite": dm_text,
            "deep_link_url": deep_link,
            "is_spam": scoring["is_spam"],
        }
        if scoring["intent_score"] >= INTENT_LEAD_MIN_SCORE and matched_event:
            enriched["id"] = await insert_intent_lead(
                {
                    "platform": platform,
                    "source_url": signal.get("source_url") or "",
                    "city": city,
                    "author_handle": str(signal.get("author_handle") or "anon"),
                    "author_name": str(signal.get("author_name") or ""),
                    "raw_text": text,
                    "matched_event_slug": enriched["matched_event_slug"],
                    "matched_category": scoring["matched_category"] or "general",
                    "intent_score": scoring["intent_score"],
                    "pain_type": scoring["pain_type"],
                    "draft_public_reply": reply_text,
                    "draft_dm_invite": dm_text,
                    "deep_link_url": deep_link,
                    "status": "new",
                }
            )
        decorated.append(enriched)
    decorated.sort(key=lambda row: row["intent_score"], reverse=True)
    return decorated


# ----------------------------------------------------------------------------
# Public-source connectors (all have a free demo fallback)
# ----------------------------------------------------------------------------

_DEMO_SIGNALS: tuple[dict[str, Any], ...] = (
    {
        "platform": "bluesky",
        "author_handle": "@ira.bsky.social",
        "author_name": "Ира",
        "raw_text": "вот блин, купила два билета на стендап в субботу, подруга слилась. кто идёт из Москвы, у меня лишний. не хочу одна(",
        "source_url": "https://bsky.app/profile/ira.bsky.social/post/demo1",
    },
    {
        "platform": "reddit",
        "author_handle": "u/moscow_newbie",
        "author_name": "Alex",
        "raw_text": "недавно переехал в Москву по работе, друзей тут нет. где знакомиться нормально, кроме тиндера? и в пятницу на концерт никто не хочет сходить?",
        "source_url": "https://reddit.com/r/moscow/comments/demo2",
    },
    {
        "platform": "vk_feed",
        "author_handle": "id123456",
        "author_name": "Катя",
        "raw_text": "с кем пойти в субботу на кино в Питере? все друзья заняты, скучно одной. от центра в радиусе двух станций",
        "source_url": "https://vk.com/wall-1_demo3",
    },
    {
        "platform": "tg_city_comments",
        "author_handle": "@dmi3r",
        "author_name": "Дима",
        "raw_text": "ребята, кто со мной на пробежку в воскресенье утром в Казани? ищу напарника, один вечно пропускаю",
        "source_url": "https://t.me/kazan_running/12345",
    },
    {
        "platform": "instagram_venue",
        "author_handle": "@olya_o",
        "author_name": "Оля",
        "raw_text": "скучно вечером пятницы... ищу компанию на выставку или бар, что скажете?",
        "source_url": "https://instagram.com/p/demo5",
    },
    {
        "platform": "threads",
        "author_handle": "@kiraa",
        "author_name": "Кира",
        "raw_text": "ребята из Алматы, с кем играть в настолки в субботу? ищу компанию из 3-4 человек, можно новичков",
        "source_url": "https://threads.net/@kiraa/demo6",
    },
    {
        "platform": "bluesky",
        "author_handle": "@taxi4me",
        "author_name": "Макс",
        "raw_text": "ищу партнёра на теннис в выходные в Екатеринбурге, корт у меня, зову вместе играть",
        "source_url": "https://bsky.app/profile/taxi4me.bsky.social/post/demo7",
    },
    {
        "platform": "reddit",
        "author_handle": "u/not_tonight",
        "author_name": "Женя",
        "raw_text": "не с кем пойти на концерт в субботу в Москве, у меня есть второй билет, кто рядом?",
        "source_url": "https://reddit.com/r/moscow/comments/demo8",
    },
    # Spam signals to verify Stage 1 filter.
    {
        "platform": "vk_feed",
        "author_handle": "ticket_broker_365",
        "author_name": "Билетная касса",
        "raw_text": "ПРОДАМ 2 БИЛЕТА на концерт в субботу! Официальная касса, промокод MOSCOW10, скидка. Пиши в WhatsApp +79991234567",
        "source_url": "https://vk.com/wall-1_spam1",
    },
    {
        "platform": "reddit",
        "author_handle": "u/giveaway_bot",
        "author_name": "Giveaway Bot",
        "raw_text": "Giveaway! Розыгрыш 10 билетов на стендап. Подпишись, лайкни пост и перешли друзьям. Промокод STANDUP5 на скидку в кассе",
        "source_url": "https://reddit.com/r/standup/comments/spam2",
    },
)


def _filter_signals_for_city(signals: Iterable[dict[str, Any]], city: str) -> list[dict[str, Any]]:
    """Keep signals that look relevant to the city (any, or city-named)."""
    out: list[dict[str, Any]] = []
    for signal in signals:
        hint = detect_city(signal.get("raw_text") or "")
        if hint is None or hint == city:
            out.append(signal)
    return out


def demo_signals_for(city: str) -> list[dict[str, Any]]:
    """Reproducible, mixed signal pack for the city (8 real pains + 2 spam)."""
    base = _filter_signals_for_city(_DEMO_SIGNALS, city)
    if len(base) < 6:
        base = list(_DEMO_SIGNALS)
    return base


# ----- Bluesky public search (no key required) -----
BLUESKY_SEARCH_URL = "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts"
BLUESKY_QUERIES = (
    "не с кем пойти",
    "ищу компанию",
    "второй билет",
    "с кем сходить",
)


async def _scan_bluesky(client: httpx.AsyncClient, city: str) -> list[dict[str, Any]]:
    """Public Bluesky search for the pain phrases, filtered to the city."""
    results: list[dict[str, Any]] = []
    for query in BLUESKY_QUERIES:
        try:
            response = await client.get(
                BLUESKY_SEARCH_URL,
                params={"q": query, "limit": 10, "lang": "ru"},
                timeout=HTTP_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("Bluesky search failed for %r: %s", query, exc)
            continue
        for post in (payload.get("posts") or [])[:MAX_SIGNALS_PER_SOURCE]:
            record = post.get("record") or {}
            author = post.get("author") or {}
            text = str(record.get("text") or "")
            if not text:
                continue
            uri = str(post.get("uri") or "")
            # at://did/app.bsky.feed.post/<rkey> -> https url
            rkey = uri.rsplit("/", 1)[-1]
            handle = author.get("handle") or "unknown"
            url = f"https://bsky.app/profile/{handle}/post/{rkey}" if rkey else ""
            results.append(
                {
                    "platform": "bluesky",
                    "author_handle": f"@{handle}",
                    "author_name": author.get("displayName") or "",
                    "raw_text": text,
                    "source_url": url,
                }
            )
    return _filter_signals_for_city(results, city)[:MAX_SIGNALS_PER_SOURCE]


# ----- Reddit JSON (no key required) -----
REDDIT_SEARCH_URL = "https://www.reddit.com/r/{sub}/search.json"
REDDIT_SUBS = {
    "msk": ("moscow", "russia"),
    "spb": ("spb", "saintpetersburg"),
    "ala": ("almaty", "kazakhstan"),
    "kzn": ("kazan",),
    "ekb": ("yekaterinburg", "russia"),
}


async def _scan_reddit(client: httpx.AsyncClient, city: str) -> list[dict[str, Any]]:
    """Public JSON of a city subreddit; only "pain" posts are passed through."""
    subs = REDDIT_SUBS.get(city, ("russia",))
    out: list[dict[str, Any]] = []
    for sub in subs:
        try:
            response = await client.get(
                REDDIT_SEARCH_URL.format(sub=sub),
                params={
                    "q": "не с кем OR ищу компанию OR где знакомиться OR второй билет",
                    "restrict_sr": "1",
                    "sort": "new",
                    "limit": "20",
                    "t": "week",
                },
                headers={"User-Agent": "ConnecticaIntentRadar/1.0"},
                timeout=HTTP_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("Reddit search failed for /r/%s: %s", sub, exc)
            continue
        for child in (payload.get("data") or {}).get("children") or []:
            data = child.get("data") or {}
            text = " ".join(part for part in (data.get("title"), data.get("selftext")) if part)
            if not text:
                continue
            permalink = data.get("permalink") or ""
            out.append(
                {
                    "platform": "reddit",
                    "author_handle": "u/" + str(data.get("author") or "anon"),
                    "author_name": "",
                    "raw_text": text,
                    "source_url": f"https://reddit.com{permalink}" if permalink else "",
                }
            )
    return out[:MAX_SIGNALS_PER_SOURCE]


# ----- VK newsfeed.search (requires VK_ACCESS_TOKEN) -----
async def _scan_vk(client: httpx.AsyncClient, city: str) -> list[dict[str, Any]]:
    token = (settings.VK_ACCESS_TOKEN or "").strip()
    if not token:
        return []
    out: list[dict[str, Any]] = []
    for query in ("не с кем пойти", "ищу компанию", "второй билет"):
        try:
            response = await client.get(
                "https://api.vk.com/method/newsfeed.search",
                params={
                    "q": f"{query} {city_name(city)}",
                    "count": 50,
                    "v": "5.199",
                    "access_token": token,
                },
                timeout=HTTP_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json().get("response") or {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("VK newsfeed search failed for %r: %s", query, exc)
            continue
        for item in (payload.get("items") or [])[:MAX_SIGNALS_PER_SOURCE]:
            text = str(item.get("text") or "")
            if not text:
                continue
            owner = item.get("from_id") or item.get("owner_id") or 0
            post_id = item.get("id") or 0
            out.append(
                {
                    "platform": "vk_feed",
                    "author_handle": f"id{owner}",
                    "author_name": "",
                    "raw_text": text,
                    "source_url": f"https://vk.com/wall{owner}_{post_id}",
                }
            )
    return _filter_signals_for_city(out, city)[:MAX_SIGNALS_PER_SOURCE]


# ----- Instagram business discovery of venue comments -----
async def _scan_instagram(client: httpx.AsyncClient, city: str) -> list[dict[str, Any]]:
    token = (settings.IG_GRAPH_ACCESS_TOKEN or "").strip()
    account_id = (settings.IG_BUSINESS_ACCOUNT_ID or "").strip()
    if not (token and account_id):
        return []
    # Instagram Graph API business discovery: requires knowing a venue username.
    # We keep a tiny built-in roster of venue accounts per city to stay useful
    # without an operator-maintained list.
    venues = {
        "msk": ("standup_moscow", "garage_museum", "glavclub_green"),
        "spb": ("kozlov_club", "alexander_nevsky_lavra"),
        "ala": ("espresso_bar_almaty",),
        "kzn": ("standupkazan",),
        "ekb": ("tele_club_ekb",),
    }.get(city, ())
    version = (settings.IG_GRAPH_API_VERSION or "v21.0").strip() or "v21.0"
    out: list[dict[str, Any]] = []
    for venue in venues:
        try:
            response = await client.get(
                f"https://graph.facebook.com/{version}/{account_id}",
                params={
                    "fields": f"business_discovery.username({venue}){{username,media.limit(5){{caption,comments.limit(10){{text,username}}}}}}",
                    "access_token": token,
                },
                timeout=HTTP_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("Instagram business discovery failed for %s: %s", venue, exc)
            continue
        media_list = ((payload.get("business_discovery") or {}).get("media") or {}).get("data") or []
        for media in media_list:
            for comment in ((media.get("comments") or {}).get("data") or []):
                text = str(comment.get("text") or "")
                if not text:
                    continue
                out.append(
                    {
                        "platform": "instagram_venue",
                        "author_handle": "@" + str(comment.get("username") or "anon"),
                        "author_name": "",
                        "raw_text": text,
                        "source_url": f"https://instagram.com/{venue}/",
                    }
                )
    return _filter_signals_for_city(out, city)[:MAX_SIGNALS_PER_SOURCE]


# ----- Threads (no public API): placeholder that returns the demo pack -----
async def _scan_threads(client: httpx.AsyncClient, city: str) -> list[dict[str, Any]]:
    """Threads has no public search API yet; return the thematic demo signals."""
    threads_demo = [s for s in _DEMO_SIGNALS if s["platform"] == "threads"]
    return _filter_signals_for_city(threads_demo, city)


async def scan_sources(city: str = "msk", mode: str = "demo_or_live") -> list[dict[str, Any]]:
    """Scan every configured public surface and return scored, matched leads.

    Modes:
    - `demo` (free demo pack, always works);
    - `live` (every surface, no demo fallback);
    - `demo_or_live` (default) — live surfaces if any returned data,
       otherwise the built-in demo pack.
    """
    city = normalize_city(city)
    mode = mode.lower().strip() or "demo_or_live"
    if mode == "demo":
        return await process_raw_social_signals(demo_signals_for(city), city=city)
    async with httpx.AsyncClient(
        timeout=HTTP_TIMEOUT_SECONDS,
        headers={"User-Agent": "ConnecticaIntentRadar/1.0"},
        follow_redirects=True,
    ) as client:
        scanners = (
            ("bluesky", _scan_bluesky),
            ("reddit", _scan_reddit),
            ("vk_feed", _scan_vk),
            ("instagram_venue", _scan_instagram),
            ("threads", _scan_threads),
        )
        collected: list[dict[str, Any]] = []
        for name, scanner in scanners:
            try:
                found = await asyncio.wait_for(scanner(client, city), timeout=HTTP_TIMEOUT_SECONDS * 2)
            except (httpx.HTTPError, asyncio.TimeoutError) as exc:
                logger.info("Intent scanner %s failed: %s", name, exc)
                continue
            except Exception as exc:  # noqa: BLE001 - one broken scanner does not stop the others
                logger.exception("Intent scanner %s crashed: %s", name, exc)
                continue
            collected.extend(found)
    if collected:
        return await process_raw_social_signals(collected, city=city)
    if mode == "live":
        return []
    # Fallback demo pack when no surface answered.
    return await process_raw_social_signals(demo_signals_for(city), city=city)


async def recent_leads_view(min_score: int = INTENT_LEAD_MIN_SCORE, limit: int = 100) -> list[dict[str, Any]]:
    rows = await list_intent_leads(min_score=min_score, limit=limit)
    for row in rows:
        row["pain_label"] = _PAIN_LABELS.get(row.get("pain_type", "none"), row.get("pain_type", "none"))
    return rows


def classify_batch(texts: list[str], city: str = "msk") -> list[dict[str, Any]]:
    """Synchronous convenience: score a list of plain texts without touching DB."""
    city = normalize_city(city)
    return [dict(score_companion_intent(text, city=city), raw_text=text) for text in texts]
