"""Pinterest pin plan builder — SFW aesthetic pins per board × day.

CLI:
  python -m traffic_infra.publishers.pinterest_planner --days 14 --out data/traffic_pack_week1/pinterest_plan.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from app.config import DATA_DIR

PROMO_DIR = DATA_DIR / "promo"
DEFAULT_OUT = DATA_DIR / "traffic_pack_week1" / "pinterest_plan.json"
DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

BOARDS = (
    {"name": "Nighttime Aesthetic", "lang": "en"},
    {"name": "Companion Vibes", "lang": "en"},
    {"name": "Boudoir Mood", "lang": "en"},
    {"name": "Ночная эстетика", "lang": "ru"},
)

SCENES = (
    ("strict_boss", "poster_en_1_scene_strict_boss_shorts.jpg", "poster_ru_4_scene_strict_boss_tg.jpg"),
    ("late_neighbor", "poster_en_2_scene_late_neighbor_reels.jpg", "poster_ru_5_scene_late_neighbor_ru.jpg"),
    ("midnight_ex", "poster_en_3_scene_midnight_ex_reddit.jpg", "poster_ru_6_scene_midnight_ex_ru.jpg"),
)

DESCRIPTIONS = {
    ("strict_boss", "en"): "Late office. Locked door. 21+ aesthetic.",
    ("strict_boss", "ru"): "Поздний офис. Запертая дверь. 21+ эстетика.",
    ("late_neighbor", "en"): "2 a.m. hallway light. 21+ aesthetic.",
    ("late_neighbor", "en"): "2 a.m. hallway light. 21+ aesthetic.",
    ("late_neighbor", "ru"): "Свет в коридоре в 2 ночи. 21+ эстетика.",
    ("midnight_ex", "en"): "Night city window. Phone face-down. 21+.",
    ("midnight_ex", "ru"): "Окно ночного города. Телефон экраном вниз. 21+.",
}


@dataclass
class PinPost:
    board: str
    scheduled_at_utc: str
    scene_slug: str
    image_path: str
    description: str
    destination_url: str


def _prelander(scene_slug: str, lang: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=pinterest"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def build_pin_plan(days: int = 14, pins_per_day: int = 5, partner_id: int = 0) -> List[PinPost]:
    start = datetime.now(timezone.utc)
    start = datetime(start.year, start.month, start.day, 14, 0, tzinfo=timezone.utc)
    plan: List[PinPost] = []
    for day in range(days):
        for pin_idx in range(pins_per_day):
            scene, en_file, ru_file = SCENES[(day + pin_idx) % len(SCENES)]
            board = BOARDS[(day + pin_idx) % len(BOARDS)]
            img_file = ru_file if board["lang"] == "ru" else en_file
            source_tag = f"pinterest_{board['name'].lower().replace(' ', '_')[:30]}"
            dest = _prelander(scene, board["lang"], source_tag, partner_id if partner_id > 0 else None)
            desc = DESCRIPTIONS.get((scene, board["lang"]), "21+ aesthetic companion vibes.")
            scheduled = start + timedelta(days=day, hours=pin_idx * 2)
            plan.append(
                PinPost(
                    board=board["name"],
                    scheduled_at_utc=scheduled.isoformat(),
                    scene_slug=scene,
                    image_path=str(PROMO_DIR / img_file),
                    description=desc,
                    destination_url=dest,
                )
            )
    return plan


def export_plan(plan: List[PinPost], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(p) for p in plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Pinterest pin plan")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--pins-per-day", type=int, default=5)
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    plan = build_pin_plan(days=args.days, pins_per_day=args.pins_per_day, partner_id=args.partner)
    export_plan(plan, args.out)
    print(f"Pinterest plan: {len(plan)} pins → {args.out}")


if __name__ == "__main__":
    _cli()
