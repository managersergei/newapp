"""Persona voice layer.

Loads data/branding/personas/*.yml (speaking style, taboos, signature phrases,
favorite scenes) and composes a tight voice-card block that is injected into
the system prompt by llm_router.build_system_prompt — so every /start girl
talks like herself, not like a bland AI.

The YAML is treated as the source of truth; missing files are tolerated so
custom personas (slug="custom_<uid>_<rand>") keep working with their
builder-generated system_prompt_ru/en.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from app.config import DATA_DIR

logger = logging.getLogger(__name__)

PERSONAS_DIR = DATA_DIR / "branding" / "personas"


@dataclass(frozen=True)
class PersonaVoice:
    slug: str
    archetype: str
    speaking_style_ru: str
    speaking_style_en: str
    taboos: List[str] = field(default_factory=list)
    signature_phrases_ru: List[str] = field(default_factory=list)
    signature_phrases_en: List[str] = field(default_factory=list)
    favorite_scenes: List[Dict[str, str]] = field(default_factory=list)

    def compose_block(self, lang: str) -> str:
        is_ru = lang.startswith("ru")
        style = self.speaking_style_ru if is_ru else self.speaking_style_en
        phrases = self.signature_phrases_ru if is_ru else self.signature_phrases_en
        parts: List[str] = []
        if style:
            label = "[ТВОЯ МАНЕРА ГОВОРИТЬ]" if is_ru else "[HOW YOU SPEAK]"
            parts.append(f"{label}:\n{style.strip()}")
        if phrases:
            label = "[ТВОИ ФИРМЕННЫЕ ФРАЗЫ — вплетай их естественно]" if is_ru \
                else "[YOUR SIGNATURE LINES — drop them in naturally]"
            bullets = "\n".join(f'  • "{p}"' for p in phrases)
            parts.append(f"{label}:\n{bullets}")
        if self.taboos:
            label = "[ЧЕГО ТЫ НИКОГДА НЕ ДЕЛАЕШЬ]" if is_ru else "[THINGS YOU NEVER DO]"
            bullets = "\n".join(f"  • {t}" for t in self.taboos)
            parts.append(f"{label}:\n{bullets}")
        if self.favorite_scenes:
            label = "[ТВОИ ЛЮБИМЫЕ СЦЕНЫ — выбирай как якорь обстановки]" if is_ru \
                else "[YOUR FAVOURITE SCENES — anchor the setting there]"
            lines: List[str] = []
            for sc in self.favorite_scenes:
                name = sc.get("name", "?")
                desc = sc.get("description_ru" if is_ru else "description_en") or sc.get("description_en") or ""
                if desc:
                    lines.append(f"  • {name}: {desc}")
            if lines:
                parts.append(f"{label}:\n" + "\n".join(lines))
        return "\n\n".join(parts)


_CACHE: Dict[str, Optional[PersonaVoice]] = {}
_LOCK = threading.Lock()


def _load_from_yaml(path: Path) -> Optional[PersonaVoice]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # pragma: no cover
        logger.warning("Failed to load persona yaml %s: %s", path, exc)
        return None
    try:
        return PersonaVoice(
            slug=str(raw.get("slug") or path.stem),
            archetype=str(raw.get("archetype") or "default"),
            speaking_style_ru=str(raw.get("speaking_style_ru") or "").strip(),
            speaking_style_en=str(raw.get("speaking_style_en") or "").strip(),
            taboos=[str(t) for t in (raw.get("taboos") or [])],
            signature_phrases_ru=[str(p) for p in (raw.get("signature_phrases_ru") or [])],
            signature_phrases_en=[str(p) for p in (raw.get("signature_phrases_en") or [])],
            favorite_scenes=[dict(s) for s in (raw.get("favorite_scenes") or [])],
        )
    except Exception as exc:  # pragma: no cover
        logger.warning("Malformed persona yaml %s: %s", path, exc)
        return None


def get_persona_voice(slug: str) -> Optional[PersonaVoice]:
    """Return cached PersonaVoice for the given slug or None if no file / unreadable.

    Thread-safe. Custom personas (slug starts with 'custom_') always resolve to None
    — they rely on the Persona.system_prompt_ru/en the builder wrote for them.
    """
    if not slug or slug.startswith("custom_"):
        return None
    with _LOCK:
        if slug in _CACHE:
            return _CACHE[slug]
        path = PERSONAS_DIR / f"{slug}.yml"
        voice = _load_from_yaml(path) if path.exists() else None
        _CACHE[slug] = voice
        return voice


def reload_cache() -> int:
    """Flush cache. Returns the number of entries dropped (useful for tests / admin)."""
    with _LOCK:
        n = len(_CACHE)
        _CACHE.clear()
        return n
