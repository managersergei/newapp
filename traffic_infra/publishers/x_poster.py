"""
X (Twitter) poster — dry-run + export-queue only in this build.

X now allows NSFW advertising (since April 2025 opt-in), but you still want residential-IP warm accounts.
Produces a 7-day posting plan of short bold copy + video_9x16.mp4 attachments pointing at the prelander.

CLI:
  python -m traffic_infra.publishers.x_poster --out data/traffic_pack_week1/x_plan.json
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from app.config import DATA_DIR

DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"
X_PEAK_SLOTS_UTC = (time(13, 30), time(19, 0), time(22, 30))

COPY_VARIANTS_RU = [
    "Поймал вайб: AI-девушка в Telegram, которая помнит каждую твою фразу. 21+",
    "Ночной чат 1-на-1 с AI, которая пишет голосовые сама 🔞",
    "Нашёл бота, где девушка запоминает твоё имя, работу и фетиши. 21+",
]
COPY_VARIANTS_EN = [
    "Found an AI girl in Telegram who remembers every word. 21+",
    "Late-night 1-on-1 chat with an AI that sends voice notes. 🔞",
    "Telegram AI companion that remembers your name, job, kinks. 21+",
]


@dataclass
class XPost:
    text: str
    media_path: str
    prelander_url: str
    scheduled_at_utc: str
    lang: str
    scene_slug: str


def _video_path(scene_slug: str, lang: str) -> str:
    index = {
        ("strict_boss", "ru"): "promo_ru_4_scene_strict_boss_tg.mp4",
        ("strict_boss", "en"): "promo_en_1_scene_strict_boss_shorts.mp4",
        ("late_neighbor", "ru"): "promo_ru_5_scene_late_neighbor_ru.mp4",
        ("late_neighbor", "en"): "promo_en_2_scene_late_neighbor_reels.mp4",
        ("midnight_ex", "ru"): "promo_ru_6_scene_midnight_ex_ru.mp4",
        ("midnight_ex", "en"): "promo_en_3_scene_midnight_ex_reddit.mp4",
    }
    return str(DATA_DIR / "promo" / index[(scene_slug, lang)])


def build_x_plan(days: int = 7, partner_id: Optional[int] = None, langs: tuple = ("ru", "en")) -> List[XPost]:
    random.seed(2026)
    scenes = ["strict_boss", "late_neighbor", "midnight_ex"]
    plan: List[XPost] = []
    start = datetime.now(timezone.utc)
    start = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    for day in range(days):
        for slot in X_PEAK_SLOTS_UTC:
            scene = scenes[(day + hash(slot)) % 3]
            for lang in langs:
                copy = random.choice(COPY_VARIANTS_RU if lang == "ru" else COPY_VARIANTS_EN)
                base_url = f"{DEFAULT_PRELANDER_BASE}/{scene}/{lang}/?utm_source=x"
                if partner_id and partner_id > 0:
                    base_url += f"&partner={partner_id}"
                scheduled = datetime.combine(start + timedelta(days=day), slot, tzinfo=timezone.utc)
                plan.append(
                    XPost(
                        text=f"{copy}\n{base_url}",
                        media_path=_video_path(scene, lang),
                        prelander_url=base_url,
                        scheduled_at_utc=scheduled.isoformat(),
                        lang=lang,
                        scene_slug=scene,
                    )
                )
    return plan


def export_plan(plan: List[XPost], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = [
        {
            "text": p.text,
            "media_path": p.media_path,
            "prelander_url": p.prelander_url,
            "scheduled_at_utc": p.scheduled_at_utc,
            "lang": p.lang,
            "scene_slug": p.scene_slug,
        }
        for p in plan
    ]
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def _cli() -> None:
    p = argparse.ArgumentParser(description="X posting plan builder (dry-run only)")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--partner", type=int, default=0)
    p.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "x_plan.json")
    args = p.parse_args()
    plan = build_x_plan(days=args.days, partner_id=args.partner if args.partner > 0 else None)
    export_plan(plan, args.out)
    print(f"X plan: {len(plan)} posts → {args.out}")


if __name__ == "__main__":
    _cli()
