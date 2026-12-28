"""Native traffic-pack generator for warmed/bought accounts.

For each real upcoming event room the engine builds a ready-to-paste pack for
four fast traffic surfaces:
    1. dating_apps         — Twinby, Pure, Tinder, Badoo, Mamba, Dyivinchik.
    2. avito_leisure       — Avito "Dosug / Tennis / Boardgames / Concerts".
    3. tg_city_comments    — comments under city afisha posts.
    4. threads_shorts_storytelling — viral Threads / Shorts / TikTok scripts.

Each pack contains:
    - `profile_bio`      — the account bio, no raw http links.
    - `opener_script`    — first message using a real event of the week.
    - `handoff_script`   — safe handoff to Telegram via @bot_username, no raw http.
    - `creative_path`    — unique 1080x1920 story for the pack, with a `dHash`
                           distinct from previously generated ones.
    - `phash_hex`        — the dHash of that creative.
"""
from __future__ import annotations

import asyncio
import hashlib
import random
from pathlib import Path
from typing import Any, Iterable, Optional

from PIL import Image, ImageDraw

from app.collectors.afisha_harvester import harvest_city_events
from app.common import (
    CATEGORY_LABELS,
    bot_username,
    city_name,
    normalize_city,
    storage_dir,
    storage_url,
)
from app.db import list_public_events, save_bought_account_pack
from app.funnels.creative_studio import compute_dhash_hex, hamming_distance_hex
from app.rendering import (
    draw_badge,
    draw_lines,
    draw_tracked_text,
    fit_text,
    gradient_canvas,
    line_height,
    load_font,
    save_clean,
    wrap_text,
)


CREATIVE_SIZE = (1080, 1920)
CREATIVE_MARGIN = 72

# How far two creatives must be apart on dHash to count as "visually distinct".
# At the output size of 1080x1920 even small text/color changes lift the
# distance well over 8 bits, so the regeneration loop almost always converges
# on the first attempt.
MIN_UNIQUE_HAMMING = 6

CHANNELS = (
    "dating_apps",
    "avito_leisure",
    "tg_city_comments",
    "threads_shorts_storytelling",
)
CHANNEL_LABELS = {
    "dating_apps": "Дейтинги (Twinby, Pure, Tinder, Badoo, Мамба, Дайвинчик)",
    "avito_leisure": "Авито Досуг / Теннис / Настолки / Концерты",
    "tg_city_comments": "Комментарии под городскими афишами в Telegram",
    "threads_shorts_storytelling": "Threads / Shorts / TikTok сторителлинг",
}

GENDER_FEMALE = "f"
GENDER_MALE = "m"
GENDERS = (GENDER_FEMALE, GENDER_MALE)


# ----------------------------------------------------------------------------
# Persona lexicon (city-neutral text; no raw URLs in any handoff).
# ----------------------------------------------------------------------------

_FEMALE_PERSONAS = (
    {"name": "Лиза", "vibe": "книжки и латте, стендап по пятницам", "age": 26},
    {"name": "Катя", "vibe": "диджей-сеты, галереи, бег по утрам", "age": 24},
    {"name": "Марина", "vibe": "гастро, винотеки, артхаус", "age": 29},
    {"name": "Полина", "vibe": "спорт, настолки, лёгкие вечеринки", "age": 25},
    {"name": "Яна", "vibe": "выставки, лекции, тихие бары", "age": 27},
)
_MALE_PERSONAS = (
    {"name": "Макс", "vibe": "теннис, инди-рок, фотография", "age": 28},
    {"name": "Дима", "vibe": "настолки, квизы, бары-крафт", "age": 26},
    {"name": "Саня", "vibe": "диджей-сеты, стритфуд, байк", "age": 29},
    {"name": "Коля", "vibe": "кино, кофе, пробежки по набережной", "age": 30},
    {"name": "Женя", "vibe": "галереи, винотеки, джаз", "age": 32},
)


def _persona(gender: str, seed: int) -> dict[str, Any]:
    pool = _FEMALE_PERSONAS if gender == GENDER_FEMALE else _MALE_PERSONAS
    return pool[seed % len(pool)]


# ----------------------------------------------------------------------------
# Channel-specific text builders
# ----------------------------------------------------------------------------

def _soft_bot_handoff(event_title: str) -> str:
    """Handoff line that passes anti-link filters. No raw http(s) ever."""
    return (
        f"кидаю через ник бота @{bot_username()} (Telegram -> поиск @{bot_username()}), "
        f"выбирай комнату «{event_title[:40]}» — увидимся там"
    )


def _dating_bio(persona: dict[str, Any], city: str, event: dict[str, Any]) -> str:
    return (
        f"{persona['name']}, {persona['age']}, {city_name(city)}. "
        f"{persona['vibe'].capitalize()}. "
        f"В эти выходные иду на «{event.get('title')}». "
        "Ищу не чат ради чата, а живую встречу: пойдём вместе или соберём компанию."
    )


def _dating_opener(persona: dict[str, Any], event: dict[str, Any], gender: str) -> str:
    cat_label = CATEGORY_LABELS.get(str(event.get("category") or ""), "ивент").lower()
    when = event.get("starts_at_text") or "в выходные"
    venue = event.get("venue") or "в городе"
    ask = "присоединишься?" if gender == GENDER_FEMALE else "как смотришь?"
    return (
        f"Привет! Вместо скучных переписок иду в {cat_label}: «{event.get('title')}» "
        f"({when}, {venue}). Сейчас собирается небольшая компания идти вместе, {ask}"
    )


def _dating_handoff(event: dict[str, Any]) -> str:
    return (
        "Если хочешь без пинг-понга здесь — есть маленькая комната мэтчинга на этот ивент в Telegram, "
        + _soft_bot_handoff(event.get("title") or "ивент")
        + ". Там видно, кто идёт, и можно списаться парой слов."
    )


def _avito_bio(city: str, event: dict[str, Any], gender: str) -> str:
    title = event.get("title") or "ивент"
    cat = CATEGORY_LABELS.get(str(event.get("category") or ""), "мероприятие").lower()
    return (
        f"{city_name(city)}. Собираю небольшую компанию на {cat}: «{title}». "
        "Не билетный ресейл, не промо, просто ищем, с кем прийти вместе. "
        + ("Я — девушка, подойдёт пара или компания." if gender == GENDER_FEMALE else "Я — парень, подойдёт пара или компания.")
    )


def _avito_opener(event: dict[str, Any]) -> str:
    return (
        f"Привет! Иду на «{event.get('title')}» ({event.get('starts_at_text') or 'в выходные'}). "
        "Хочу найти, с кем пойти: пару или компанию 3-4 человека. Чат на Авито только для знакомства, "
        "дальше можем перейти в удобное место."
    )


def _avito_handoff(event: dict[str, Any]) -> str:
    return (
        "Проще списаться в Telegram: там как раз собирается комната этого ивента, "
        + _soft_bot_handoff(event.get("title") or "ивент")
        + ". Это вместо того, чтобы каждого знакомить через Авито-чат отдельно."
    )


def _tg_city_bio(city: str) -> str:
    return (
        f"Житель {city_name(city)}. Пишу, когда иду куда-то интересно: кино, стендап, выставки, "
        "иногда собираю небольшую компанию."
    )


def _tg_city_opener(event: dict[str, Any]) -> str:
    return (
        f"Ребята, кто идёт в субботу на «{event.get('title')}»? "
        f"Собираемся компанией, чтобы не одному. "
        f"Если актуально, напишите в комменты или в ЛС — скажу, где координируемся."
    )


def _tg_city_handoff(event: dict[str, Any]) -> str:
    return (
        "Координируемся тут: "
        + _soft_bot_handoff(event.get("title") or "ивент")
        + " (комната конкретно под этот ивент, без общего чата)."
    )


def _threads_bio(persona: dict[str, Any], city: str) -> str:
    return (
        f"{persona['name']}, {persona['age']}, {city_name(city)}. "
        "Пишу про вечер, который можно спасти, если найти, с кем пойти."
    )


def _threads_opener(event: dict[str, Any]) -> str:
    return (
        f"Пост #1 (hook): В {city_name(event.get('city') or 'городе')} билет на «{event.get('title')}» стоит "
        "дешевле ужина, а всё равно половина народа сидит дома. Вопрос — почему?\n\n"
        "Пост #2 (развитие): Угадайте, что чаще всего тормозит: не с кем пойти. Друзья заняты, пара "
        "«не её / его формат», одному скучно. Тупик 2 из 3.\n\n"
        "Пост #3 (решение): Самый быстрый выход — комнаты знакомств по конкретным ивентам. Выбираешь "
        "именно это событие, видишь, кто ещё идёт один, созваниваешься парой строк.\n\n"
        "Пост #4 (CTA): Сам сделал такую штуку. " + _soft_bot_handoff(event.get("title") or "ивент") + "."
    )


def _threads_handoff(event: dict[str, Any]) -> str:
    return (
        "Если понравилось — репост и в комменты пиши, в какой город собрать комнаты следующей "
        "неделей. Переходы здесь: "
        + _soft_bot_handoff(event.get("title") or "ивент")
    )


# ----------------------------------------------------------------------------
# Unique 1080x1920 creative per pack
# ----------------------------------------------------------------------------

_CHANNEL_PALETTES = {
    "dating_apps": {
        "bg_top": (22, 14, 48),
        "bg_bottom": (8, 8, 20),
        "accent": (255, 92, 122),
        "glow": (124, 108, 255),
    },
    "avito_leisure": {
        "bg_top": (10, 26, 46),
        "bg_bottom": (4, 10, 20),
        "accent": (64, 214, 190),
        "glow": (56, 132, 255),
    },
    "tg_city_comments": {
        "bg_top": (30, 16, 42),
        "bg_bottom": (10, 8, 18),
        "accent": (255, 176, 64),
        "glow": (124, 108, 255),
    },
    "threads_shorts_storytelling": {
        "bg_top": (14, 36, 32),
        "bg_bottom": (6, 10, 12),
        "accent": (196, 240, 96),
        "glow": (56, 180, 132),
    },
}

_TEXT = (255, 255, 255)
_TEXT_MUTED = (190, 194, 214)


def _render_pack_creative(
    event: dict[str, Any],
    channel: str,
    persona: dict[str, Any],
    gender: str,
    out_path: Path,
    seed: int,
) -> tuple[str, str]:
    """Render the 1080x1920 story for one pack. Returns `(path, dhash_hex)`."""
    width, height = CREATIVE_SIZE
    margin = CREATIVE_MARGIN
    palette = _CHANNEL_PALETTES[channel]
    accent = palette["accent"]

    glow_x = width * (0.68 + ((seed * 7) % 30) / 100.0)
    glow_y = height * (0.04 + ((seed * 11) % 20) / 100.0)
    glow_r = 560 + (seed * 29) % 220
    bar_shift = (seed * 13) % 40
    card_radius = 24 + (seed * 3) % 18

    image = gradient_canvas(
        width, height,
        palette["bg_top"], palette["bg_bottom"],
        glows=(
            (glow_x, glow_y, glow_r, palette["glow"], 0.55),
            (width * 0.06, height * 0.56, 480 + (seed * 17) % 180, accent, 0.20),
        ),
    )
    draw = ImageDraw.Draw(image)
    brand_font = load_font(34, bold=True)
    draw_tracked_text(draw, (margin, 220 + bar_shift), "CONNECTICA", brand_font, _TEXT, tracking=8)

    tag_font = load_font(24, bold=True)
    tag_label = CHANNEL_LABELS[channel].split(" ")[0].upper()
    tag_width = int(draw.textlength(tag_label, font=tag_font)) + 44
    draw_badge(
        draw,
        (width - margin - tag_width, 212),
        tag_label,
        tag_font,
        fill=(34, 30, 64),
        text_fill=_TEXT,
        outline=accent,
    )

    headline_text = f"{persona['name'].upper()} ИДЁТ НА"
    hl_font, hl_lines = fit_text(draw, headline_text, width - margin * 2, 1, start_size=78, min_size=48)
    y = 310 + bar_shift
    y = draw_lines(draw, (margin, y), hl_lines, hl_font, _TEXT, spacing=4)

    title_font, title_lines = fit_text(
        draw, str(event.get("title") or "ивент"),
        width - margin * 2, max_lines=3, start_size=104 - (seed % 4) * 4, min_size=64,
    )
    draw.rounded_rectangle(
        (margin, y + 8, margin + 180, y + 20), radius=card_radius // 2, fill=accent,
    )
    y = draw_lines(draw, (margin, y + 36), title_lines, title_font, accent, spacing=8)

    meta_font = load_font(34, bold=False)
    meta_text = "  |  ".join(
        part for part in (str(event.get("starts_at_text") or ""), str(event.get("venue") or "")) if part
    )
    meta_lines = wrap_text(draw, meta_text, meta_font, width - margin * 2, max_lines=2)
    y = draw_lines(draw, (margin, y + 20), meta_lines, meta_font, _TEXT_MUTED, spacing=6)

    cta_font = load_font(42, bold=True)
    cta_line = "Ищу, с кем пойти. Пойдём?"
    cta_lines = wrap_text(draw, cta_line, cta_font, width - margin * 2, max_lines=2)
    draw_lines(draw, (margin, y + 60), cta_lines, cta_font, _TEXT, spacing=8)

    handle_font = load_font(44, bold=True)
    handle = f"@{bot_username()}"
    draw_lines(draw, (margin, height - 240), [handle], handle_font, accent)
    note_font = load_font(26, bold=False)
    note_lines = wrap_text(
        draw,
        "Найди меня в Telegram через поиск по нику бота. В боте комната этого ивента.",
        note_font, width - margin * 2, 3,
    )
    draw_lines(draw, (margin, height - 240 + line_height(handle_font) + 10), note_lines, note_font, _TEXT_MUTED)

    dhash = compute_dhash_hex(image)
    saved_path = save_clean(image, Path(out_path))
    return saved_path, dhash


def _unique_creative(
    event: dict[str, Any],
    channel: str,
    persona: dict[str, Any],
    gender: str,
    out_dir: Path,
    base_seed: int,
    seen_hashes: list[str],
) -> tuple[str, str]:
    """Render, and retry with a fresh seed if the hash collides with an older one.

    On every attempt the previous near-duplicate is deleted before the next
    render so the storage does not accumulate throw-away files. If no fully
    distinct hash emerges within the budget, the final rendering stays on disk
    and its path is returned.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    seed = base_seed
    saved: Optional[str] = None
    dhash = ""
    for attempt in range(8):
        name = f"{channel}-{event['slug'][:28]}-{gender}-{seed}.jpg"
        path = out_dir / name
        new_saved, new_dhash = _render_pack_creative(event, channel, persona, gender, path, seed=seed)
        close = any(hamming_distance_hex(new_dhash, existing) < MIN_UNIQUE_HAMMING for existing in seen_hashes)
        if not close:
            # Remove the stale draft from the previous attempt, if any.
            if saved is not None and saved != new_saved:
                Path(saved).unlink(missing_ok=True)
            return new_saved, new_dhash
        # Swap: drop the previous near-dup, keep the latest on disk in case the loop ends.
        if saved is not None and saved != new_saved:
            Path(saved).unlink(missing_ok=True)
        saved, dhash = new_saved, new_dhash
        seed = (seed * 1103515245 + 12345) & 0xFFFFFFFF
    return saved or "", dhash


# ----------------------------------------------------------------------------
# Pack assembly
# ----------------------------------------------------------------------------

def _pack_for_channel(
    channel: str,
    event: dict[str, Any],
    gender: str,
    persona: dict[str, Any],
) -> tuple[str, str, str]:
    """Return `(profile_bio, opener_script, handoff_script)` for a channel."""
    city = str(event.get("city") or "msk")
    if channel == "dating_apps":
        return (
            _dating_bio(persona, city, event),
            _dating_opener(persona, event, gender),
            _dating_handoff(event),
        )
    if channel == "avito_leisure":
        return (
            _avito_bio(city, event, gender),
            _avito_opener(event),
            _avito_handoff(event),
        )
    if channel == "tg_city_comments":
        return (
            _tg_city_bio(city),
            _tg_city_opener(event),
            _tg_city_handoff(event),
        )
    if channel == "threads_shorts_storytelling":
        return (
            _threads_bio(persona, city),
            _threads_opener(event),
            _threads_handoff(event),
        )
    raise ValueError(f"Unknown channel: {channel!r}")


def _is_clean_of_raw_links(text: str) -> bool:
    """True when the text has no raw http:// or https:// link.

    Keeping handoff scripts link-free is a hard requirement for dating apps and
    Avito: raw URLs auto-ban prepared accounts.
    """
    lower = text.lower()
    return "http://" not in lower and "https://" not in lower


async def _events_for_city(city: str) -> list[dict[str, Any]]:
    events = await list_public_events(city=city, limit=50)
    if not events:
        await harvest_city_events(city, allow_network=False)
        events = await list_public_events(city=city, limit=50)
    return events


async def generate_bought_account_traffic_packs(
    city: str = "msk", count: int = 8
) -> list[dict[str, Any]]:
    """Generate ready-to-paste traffic packs for 4 channels, up to `count` in total.

    Rotates (channel, gender, event) across available rooms, so an 8-pack covers
    four surfaces in both genders.
    """
    city = normalize_city(city)
    count = max(1, min(int(count), 40))
    events = await _events_for_city(city)
    if not events:
        return []
    out_dir = storage_dir() / "bought_packs"
    seen_hashes: list[str] = []
    packs: list[dict[str, Any]] = []
    rotation: list[tuple[str, str]] = []
    for channel in CHANNELS:
        for gender in GENDERS:
            rotation.append((channel, gender))
    rng = random.Random(len(events) + 1)
    for index in range(count):
        channel, gender = rotation[index % len(rotation)]
        event = events[index % len(events)]
        persona = _persona(gender, index + rng.randint(0, 7))
        bio, opener, handoff = _pack_for_channel(channel, event, gender, persona)
        if channel in ("dating_apps", "avito_leisure") and not _is_clean_of_raw_links(handoff):
            # Hard invariant: these two channels never accept raw URLs.
            raise RuntimeError(f"Handoff script for {channel} must not contain raw http(s) links")
        creative_seed = (index * 9301 + 49297) & 0xFFFFFFFF
        creative_path, dhash = await asyncio.to_thread(
            _unique_creative, event, channel, persona, gender, out_dir, creative_seed, list(seen_hashes),
        )
        seen_hashes.append(dhash)
        pack = {
            "channel": channel,
            "city": city,
            "persona_gender": gender,
            "event_slug": event["slug"],
            "profile_bio": bio,
            "opener_script": opener,
            "handoff_script": handoff,
            "phash_hex": dhash,
            "creative_path": creative_path,
        }
        pack_id = await save_bought_account_pack(pack)
        packs.append(
            {
                **pack,
                "id": pack_id,
                "channel_label": CHANNEL_LABELS[channel],
                "event_title": event["title"],
                "persona_name": persona["name"],
                "creative_url": storage_url(creative_path),
            }
        )
    return packs


def validate_pack_safety(pack: dict[str, Any]) -> list[str]:
    """Return human-readable warnings for a pack (safe-link rule, min length)."""
    warnings: list[str] = []
    if pack["channel"] in ("dating_apps", "avito_leisure") and not _is_clean_of_raw_links(
        pack.get("handoff_script", "")
    ):
        warnings.append("handoff_script содержит сырую http-ссылку — для дейтингов и Авито это бан")
    for field in ("profile_bio", "opener_script", "handoff_script"):
        if len(pack.get(field, "")) < 30:
            warnings.append(f"{field} слишком короткий, не похоже на живого человека")
    return warnings
