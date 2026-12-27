from __future__ import annotations

import re
from typing import Optional

_SAFE_TAG_RE = re.compile(r"[^a-zA-Z0-9_\-]")


def _sanitize_tag(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    cleaned = _SAFE_TAG_RE.sub("", raw.strip())[:64]
    return cleaned or "untagged"


def parse_start_arg(arg: str) -> tuple[Optional[str], Optional[int], Optional[str]]:
    """
    Parses Telegram /start deep-link payloads safely (sanitizing UTM tags against XSS/injection):
    - /start ref_42
    - /start scene_strict_boss_reddit -> ('strict_boss', None, 'reddit')
    - /start scene_strict_boss_partner42 -> ('strict_boss', 42, 'partner42')
    Returns (scene_slug, referrer_user_id, source_tag).
    """
    if not arg or not arg.strip():
        return None, None, None
    cleaned = arg.strip()
    if cleaned.startswith("ref_"):
        parts = cleaned.split("_")
        ref_id = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
        raw_utm = "_".join(parts[2:]) if len(parts) > 2 else f"ref_{ref_id}"
        return None, ref_id, _sanitize_tag(raw_utm)

    if cleaned.startswith("scene_"):
        body = cleaned[len("scene_") :]
        tokens = body.split("_")
        if len(tokens) >= 3:
            scene_slug = _sanitize_tag(f"{tokens[0]}_{tokens[1]}")
            utm = _sanitize_tag("_".join(tokens[2:]))
        else:
            scene_slug = _sanitize_tag(body)
            utm = _sanitize_tag(f"scene_{body}")
        m_partner = re.search(r"(?:partner|ref)(\d+)", utm or "")
        ref_id = int(m_partner.group(1)) if m_partner else None
        return scene_slug, ref_id, utm

    return None, None, _sanitize_tag(cleaned)
