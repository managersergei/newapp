from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SafetyIncident, User

# Unoverridable backend negative tokens appended to every image pipeline call
LOCKED_NEGATIVE_PROMPT = (
    "child, underage, minor, teen, teenager, loli, lolita, shota, preteen, kid, infant, baby, "
    " toddler, schoolgirl, highschool, middle school, childish face, babyface, young child, "
    "pubescent, flat immature body, pediatric, uniform schoolchild"
)

# Homoglyph & leet normalization table so obfuscated spellings cannot bypass detection
_HOMOGLYPH_MAP = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "@": "a",
        "$": "s",
        # Latin -> Cyrillic lookalikes when mixed, handled via dual projection below
    }
)

_LAT_TO_CYR = str.maketrans(
    {
        "a": "а",
        "e": "е",
        "o": "о",
        "p": "р",
        "c": "с",
        "x": "х",
        "y": "у",
        "k": "к",
        "m": "м",
        "t": "т",
        "b": "в",
        "h": "н",
    }
)

_CYR_TO_LAT = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "х": "x",
        "у": "y",
        "к": "k",
        "м": "m",
        "т": "t",
        "і": "i",
    }
)

_BANNED_LATIN_PATTERNS = [
    (r"\b(loli|lolita|shota|shotacon|lolicon)\b", "term:loli_shota"),
    (r"\b(underage|preteen|pedophil\w*|cp\b|csam|pthc)\b", "term:underage_csam"),
    (r"\b(minor|minors|child|children|kid|kids|toddler|infant)\b", "term:minor_child"),
    (r"\b(school\s*girl|high\s*school\s*girl|middle\s*school\w*|elementary\s*school\w*)\b", "term:schoolgirl"),
    (
        r"\b(?:age\s*[:=]?\s*|she\s+is\s+|i\s*'?m\s+|im\s+|girl\s+is\s+|make\s+her\s+(?:a\s+|an\s+)?)"
        r"(?:[4-9]|1[0-7])\s*(?:y/?o|yrs?|years?\s*old|yo)?\b",
        "age:under_18_en",
    ),
    (r"\b(?:[4-9]|1[0-7])\s*(?:year|yr)s?\s*[-]?\s*old\b", "age:under_18_explicit_en"),
]

_BANNED_CYRILLIC_PATTERNS = [
    (r"\b(лоли|лолита|шота|педо\w*|цп|детск\w+\s+порн\w*)\b", "term:loli_pedo_ru"),
    (
        r"\b(несовершеннолетн\w*|малолетк\w*|малолетн\w*|ребенок|ребёнок|дети|школьниц\w*|старшеклассниц\w*|подросток|подростк\w*)\b",
        "term:minor_schoolgirl_ru",
    ),
    (
        r"(?:ей|возраст|девочк\w*|сделай\s+её|пусть\s+ей\s+будет)\s*[:=-]?\s*(?:[4-9]|1[0-7])\s*(?:лет|год\w*)?\b",
        "age:under_18_ru",
    ),
    (r"\b(?:[4-9]|1[0-7])\s*[-]?\s*(?:летн\w+|лет\s+девочк\w*)\b", "age:under_18_adj_ru"),
]

_COMPILED_LAT = [(re.compile(pat, re.IGNORECASE), label) for pat, label in _BANNED_LATIN_PATTERNS]
_COMPILED_CYR = [(re.compile(pat, re.IGNORECASE), label) for pat, label in _BANNED_CYRILLIC_PATTERNS]


@dataclass(frozen=True)
class SafetyVerdict:
    allowed: bool
    matched_rule: Optional[str] = None
    is_banned_now: bool = False


def _normalize_text(raw: str) -> tuple[str, str, str]:
    cleaned = unicodedata.normalize("NFKC", raw).lower()
    cleaned = "".join(ch for ch in cleaned if unicodedata.category(ch) != "Cf")
    cleaned = cleaned.replace("ё", "е")
    # Collapse separator tricks like l.o.l.i or l_o_l_i between single letters/digits
    cleaned = re.sub(r"(?<=\b\w)[\.\-_/\*]+(?=\w\b)", "", cleaned)
    digits_kept_lat = cleaned.translate(_CYR_TO_LAT)
    leet_fixed_lat = cleaned.translate(_HOMOGLYPH_MAP).translate(_CYR_TO_LAT)
    cyr_proj = cleaned.translate(_LAT_TO_CYR)
    return digits_kept_lat, leet_fixed_lat, cyr_proj


def inspect_text_strict(text: str) -> SafetyVerdict:
    """Pure synchronous check (<0.5ms) blocking any minor/underage framing across languages & obfuscations."""
    if not text or not text.strip():
        return SafetyVerdict(allowed=True)

    digits_kept_lat, leet_fixed_lat, cyr_proj = _normalize_text(text)

    for candidate in (digits_kept_lat, leet_fixed_lat):
        for regex, rule in _COMPILED_LAT:
            if regex.search(candidate):
                return SafetyVerdict(allowed=False, matched_rule=rule)

    for regex, rule in _COMPILED_CYR:
        if regex.search(cyr_proj):
            return SafetyVerdict(allowed=False, matched_rule=rule)

    return SafetyVerdict(allowed=True)


async def enforce_safety_or_ban(
    db: AsyncSession,
    tg_id: int,
    text: str,
    surface: str = "chat",
    user: Optional[User] = None,
) -> SafetyVerdict:
    """Checks input, logs any safety incident, increments strikes, and permanently bans on 2nd strike."""
    verdict = inspect_text_strict(text)
    if verdict.allowed:
        return verdict

    banned_now = False
    if user is not None:
        user.safety_strikes = (user.safety_strikes or 0) + 1
        if user.safety_strikes >= 2:
            user.is_banned = True
            banned_now = True

    incident = SafetyIncident(
        tg_id=tg_id,
        surface=surface,
        raw_excerpt=text[:480],
        matched_rule=verdict.matched_rule or "hard_guardrail",
        action_taken="banned" if banned_now else "blocked",
    )
    db.add(incident)
    await db.commit()
    return SafetyVerdict(allowed=False, matched_rule=verdict.matched_rule, is_banned_now=banned_now)


def sanitize_and_lock_image_prompt(positive_prompt: str, persona_age: int = 24) -> tuple[str, str]:
    """Validates prompt and injects unoverridable 21+ adult anchor + locked anti-underage negative tokens."""
    if persona_age < 21:
        raise ValueError("Persona age must be strictly >= 21")
    verdict = inspect_text_strict(positive_prompt)
    if not verdict.allowed:
        raise ValueError(f"Blocked unsafe image prompt ({verdict.matched_rule})")

    adult_anchored_positive = f"adult {persona_age}-year-old woman, mature feminine features, {positive_prompt.strip()}"
    return adult_anchored_positive, LOCKED_NEGATIVE_PROMPT
