"""Shared helpers: supported cities, slugs, Russian plurals and funnel links."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.config import settings


CITIES: dict[str, dict[str, Any]] = {
    "msk": {
        "name": "Москва",
        "name_prep": "Москве",
        "kudago": "msk",
        "timepad": "Москва",
        "utc_offset": 3,
        "currency": "руб.",
        "price_factor": 1.0,
    },
    "spb": {
        "name": "Санкт-Петербург",
        "name_prep": "Санкт-Петербурге",
        "kudago": "spb",
        "timepad": "Санкт-Петербург",
        "utc_offset": 3,
        "currency": "руб.",
        "price_factor": 0.9,
    },
    "ala": {
        "name": "Алматы",
        "name_prep": "Алматы",
        "kudago": None,
        "timepad": "Алматы",
        "utc_offset": 5,
        "currency": "тг",
        "price_factor": 5.0,
    },
    "kzn": {
        "name": "Казань",
        "name_prep": "Казани",
        "kudago": "kzn",
        "timepad": "Казань",
        "utc_offset": 3,
        "currency": "руб.",
        "price_factor": 0.7,
    },
    "ekb": {
        "name": "Екатеринбург",
        "name_prep": "Екатеринбурге",
        "kudago": "ekb",
        "timepad": "Екатеринбург",
        "utc_offset": 5,
        "currency": "руб.",
        "price_factor": 0.7,
    },
}

CATEGORIES: tuple[str, ...] = (
    "standup",
    "concert",
    "cinema",
    "sport",
    "art",
    "boardgames",
    "gastro",
    "party",
)

CATEGORY_LABELS: dict[str, str] = {
    "standup": "Стендап",
    "concert": "Концерт",
    "cinema": "Кино",
    "sport": "Спорт",
    "art": "Выставка",
    "boardgames": "Игры и квизы",
    "gastro": "Гастро",
    "party": "Вечеринка",
}

SLUG_MAX_LEN = 40
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
START_PARAM_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "",
    "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ә": "a", "ғ": "g", "қ": "k", "ң": "n", "ө": "o", "ұ": "u", "ү": "u",
    "һ": "h", "і": "i",
}


def normalize_city(city: str | None) -> str:
    """Return a supported city code or raise ValueError."""
    code = (city or settings.CONNECTICA_DEFAULT_CITY or "msk").strip().lower()
    if code not in CITIES:
        raise ValueError(
            f"Unsupported city '{city}'. Supported: {', '.join(sorted(CITIES))}"
        )
    return code


def city_name(city: str) -> str:
    return CITIES[normalize_city(city)]["name"]


def transliterate(text: str) -> str:
    out: list[str] = []
    for ch in text.lower():
        out.append(_TRANSLIT.get(ch, ch))
    return "".join(out)


def slugify(text: str, max_len: int = SLUG_MAX_LEN) -> str:
    """URL-safe ascii slug: lowercase latin letters, digits and single hyphens."""
    ascii_text = transliterate(text)
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "event"


def make_event_slug(city: str, title: str, suffix: str) -> str:
    """Build a unique room slug `<city>-<title>-<suffix>` capped at SLUG_MAX_LEN."""
    suffix_slug = slugify(str(suffix), max_len=16)
    budget = SLUG_MAX_LEN - len(city) - len(suffix_slug) - 2
    title_slug = slugify(title, max_len=max(budget, 4))
    return f"{city}-{title_slug}-{suffix_slug}"


def plural_ru(n: int, one: str, few: str, many: str) -> str:
    """Russian plural form: 1 человек, 2 человека, 5 человек."""
    n_abs = abs(int(n))
    if n_abs % 10 == 1 and n_abs % 100 != 11:
        return one
    if 2 <= n_abs % 10 <= 4 and not 12 <= n_abs % 100 <= 14:
        return few
    return many


def people_count_text(n: int) -> str:
    return f"{int(n)} {plural_ru(n, 'человек', 'человека', 'человек')}"


def bot_username() -> str:
    return (settings.CONNECTICA_TG_BOT or "ConnecticaBot").strip().lstrip("@")


def sanitize_token(value: str | None, default: str = "direct", max_len: int = 24) -> str:
    """Keep only characters that are safe inside a Telegram start parameter."""
    cleaned = re.sub(r"[^a-z0-9-]+", "-", (value or "").strip().lower()).strip("-")
    return cleaned[:max_len].strip("-") or default


def build_start_param(slug: str, *parts: str) -> str:
    """`ev_<slug>_<part>_<part>`; Telegram allows [A-Za-z0-9_-], 64 chars max."""
    tokens = ["ev", slug] + [sanitize_token(p, default="x") for p in parts if p]
    param = "_".join(tokens)
    if not START_PARAM_RE.match(param):
        raise ValueError(f"Start parameter is not Telegram-safe: {param!r}")
    return param


def bot_web_link(start_param: str) -> str:
    return f"https://t.me/{bot_username()}?start={start_param}"


def bot_deep_link(start_param: str) -> str:
    return f"tg://resolve?domain={bot_username()}&start={start_param}"


def public_base_url() -> str:
    return (settings.PUBLIC_BASE_URL or "http://127.0.0.1:8099").rstrip("/")


def room_url(slug: str, utm: str = "direct") -> str:
    return f"{public_base_url()}/e/{slug}?utm={sanitize_token(utm)}"


def city_page_url(city: str, utm: str = "direct") -> str:
    return f"{public_base_url()}/c/{normalize_city(city)}?utm={sanitize_token(utm)}"


def storage_dir() -> Path:
    path = Path(settings.STORAGE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def storage_url(file_path: str | Path | None) -> str:
    """Public URL of a generated file served from /creatives_static."""
    if not file_path:
        return ""
    path = Path(file_path)
    try:
        rel = path.resolve().relative_to(Path(settings.STORAGE_DIR).resolve())
    except ValueError:
        return ""
    return "/creatives_static/" + rel.as_posix()
