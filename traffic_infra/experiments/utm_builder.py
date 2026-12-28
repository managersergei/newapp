"""UTM + deep link builder for experiment arms.

Every arm gets:
  - a unique `source_tag` (≤48 chars, parses safely in `app.bot.deeplink.parse_start_arg`)
  - a Telegram deep link `https://t.me/<BOT>?start=scene_<slug>_<source_tag>[_partner<id>]`
  - a prelander URL `https://<domain>/v/<prelander_slug>/?utm_source=<source_tag>[&partner=<id>]`
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from app.config import settings
from traffic_infra.experiments.registry import Arm, Experiment

DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"
_SAFE_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def utm_source_tag(experiment: Experiment, arm: Arm) -> str:
    """Build a stable source_tag like "h04_tiktok_reels_arm_boss_pov"."""
    prefix = experiment.source_tag_prefix()
    arm_part = _SAFE_RE.sub("_", arm.name.lower()).strip("_") or "arm"
    tag = f"{prefix}_{arm_part}"
    return tag[:48]


@dataclass(frozen=True)
class ArmLinks:
    source_tag: str
    deep_link: str  # Telegram tg://resolve / https://t.me
    prelander_url: str


def build_arm_links(
    experiment: Experiment,
    arm: Arm,
    partner_id: Optional[int] = None,
    scene_slug_override: Optional[str] = None,
    prelander_base: str = DEFAULT_PRELANDER_BASE,
    bot_username: Optional[str] = None,
) -> ArmLinks:
    source_tag = utm_source_tag(experiment, arm)
    # scene slug derivation: use arm.prelander_slug prefix (e.g. "strict_boss_en" -> "strict_boss")
    if scene_slug_override:
        scene_slug = scene_slug_override
    elif arm.prelander_slug:
        parts = arm.prelander_slug.rsplit("_", 1)
        scene_slug = parts[0] if len(parts) == 2 and parts[1] in {"en", "ru"} else arm.prelander_slug
    else:
        scene_slug = "default"

    start_arg = f"scene_{scene_slug}_{source_tag}"
    if partner_id and partner_id > 0:
        start_arg = f"{start_arg}_partner{partner_id}"
    bot = bot_username or settings.bot_username
    deep_link = f"https://t.me/{bot}?start={start_arg}"

    if arm.prelander_slug:
        prelander_slug, lang = (
            arm.prelander_slug.rsplit("_", 1)
            if arm.prelander_slug.endswith(("_en", "_ru"))
            else (arm.prelander_slug, "en")
        )
        url = f"{prelander_base}/{prelander_slug}/{lang}/?utm_source={source_tag}"
    else:
        url = f"{prelander_base}/default/?utm_source={source_tag}"
    if partner_id and partner_id > 0:
        url = f"{url}&partner={partner_id}"
    return ArmLinks(source_tag=source_tag, deep_link=deep_link, prelander_url=url)
