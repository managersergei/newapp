"""YouTube Shorts upload plan builder (dry-run).

CLI:
  python -m traffic_infra.publishers.youtube_shorts_planner --days 14 --out data/traffic_pack_week1/youtube_shorts_plan.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone, time
from pathlib import Path
from typing import List, Optional

from app.config import DATA_DIR

DEFAULT_OUT = DATA_DIR / "traffic_pack_week1" / "youtube_shorts_plan.json"
DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

SHORTS_SLOTS_UTC = (time(17, 30), time(21, 0))
SCENES = (
    ("strict_boss", "en", "promo_en_1_scene_strict_boss_shorts.mp4"),
    ("late_neighbor", "en", "promo_en_2_scene_late_neighbor_reels.mp4"),
    ("midnight_ex", "en", "promo_en_3_scene_midnight_ex_reddit.mp4"),
    ("strict_boss", "ru", "promo_ru_4_scene_strict_boss_tg.mp4"),
    ("late_neighbor", "ru", "promo_ru_5_scene_late_neighbor_ru.mp4"),
    ("midnight_ex", "ru", "promo_ru_6_scene_midnight_ex_ru.mp4"),
)

TITLES_EN = {
    "strict_boss": [
        "She locked the office door #AI #telegrambot",
        "POV: the boss stays after 6 pm #shorts",
    ],
    "late_neighbor": [
        "2 a.m. — the neighbor rings #shorts #AIcompanion",
        "POV: she only has one favor #telegram #21plus",
    ],
    "midnight_ex": [
        "The 3 a.m. phone call #AIshortstory",
        "A short thread about my ex #shorts",
    ],
}
TITLES_RU = {
    "strict_boss": [
        "Строгая начальница запирает кабинет #shorts",
        "POV: она остаётся после шести #AIкомпаньон",
    ],
    "late_neighbor": [
        "Соседка в два ночи #shorts #AIдевушка",
        "POV: у меня в коридоре звонят #telegram",
    ],
    "midnight_ex": [
        "Звонок в 3 ночи #shorts",
        "Моя бывшая AI написала в 3 утра #shorts",
    ],
}


@dataclass
class ShortPost:
    scheduled_at_utc: str
    scene_slug: str
    lang: str
    title: str
    video_path: str
    description: str
    destination_url: str


def _prelander(scene_slug: str, lang: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=youtube"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def build_shorts_plan(days: int = 14, partner_id: int = 0) -> List[ShortPost]:
    start = datetime.now(timezone.utc)
    start = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    plan: List[ShortPost] = []
    for day in range(days):
        for i, slot in enumerate(SHORTS_SLOTS_UTC):
            scene, lang, mp4 = SCENES[(day * len(SHORTS_SLOTS_UTC) + i) % len(SCENES)]
            titles = TITLES_RU[scene] if lang == "ru" else TITLES_EN[scene]
            title = titles[day % len(titles)]
            source_tag = f"yt_shorts_{scene}_{lang}"
            dest = _prelander(scene, lang, source_tag, partner_id if partner_id > 0 else None)
            desc = (f"21+ · Подробнее: {dest}" if lang == "ru" else f"21+ · More: {dest}")
            scheduled = datetime.combine(start + timedelta(days=day), slot, tzinfo=timezone.utc)
            plan.append(
                ShortPost(
                    scheduled_at_utc=scheduled.isoformat(),
                    scene_slug=scene,
                    lang=lang,
                    title=title,
                    video_path=str(DATA_DIR / "promo" / mp4),
                    description=desc,
                    destination_url=dest,
                )
            )
    return plan


def export_plan(plan: List[ShortPost], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(p) for p in plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="YouTube Shorts plan")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    plan = build_shorts_plan(days=args.days, partner_id=args.partner)
    export_plan(plan, args.out)
    print(f"YouTube Shorts plan: {len(plan)} videos → {args.out}")


if __name__ == "__main__":
    _cli()
