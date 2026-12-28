"""VK (RU) posting plan builder — dry-run + export only.

Reads `traffic_infra/research/vk_groups_shortlist.yaml` for approved target groups + rules.
Produces per-group per-day posts with UTM + partner pass-through.

CLI:
  python -m traffic_infra.publishers.vk_poster --days 7 --out data/traffic_pack_week1/vk_plan.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone, time
from pathlib import Path
from typing import List, Optional

import yaml

from app.config import BASE_DIR, DATA_DIR, settings

GROUPS_PATH = BASE_DIR / "traffic_infra" / "research" / "vk_groups_shortlist.yaml"
DEFAULT_OUT = DATA_DIR / "traffic_pack_week1" / "vk_plan.json"
DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

VK_SLOTS_MSK = (time(13, 0), time(20, 0), time(22, 0))

HOOKS_RU = {
    "strict_boss": [
        "«Виктория запирает дверь кабинета в 7 вечера. Остальное — только для своих».",
        "Нашёл бота в Telegram, где героиня помнит твоё имя, работу и город.",
    ],
    "late_neighbor": [
        "«Соседка опять в два ночи. Пустишь на пару минут?»",
        "AI-соседка в TG, которая ведёт себя как живая. Прикладываю скрин.",
    ],
    "midnight_ex": [
        "«Знаю что три ночи. Но сегодня не могу спать одна».",
        "AI-бывшая в Telegram пишет в 3 ночи. Жутко реалистично.",
    ],
}


@dataclass
class VKPost:
    group: str
    scheduled_at_utc: str
    scene_slug: str
    body: str
    prelander_url: str
    post_as: str  # "wall" | "comment"
    nsfw: bool


def _prelander(scene_slug: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/ru/?utm_source={source_tag}&utm_medium=vk"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def _groups() -> List[dict]:
    if not GROUPS_PATH.exists():
        return []
    raw = yaml.safe_load(GROUPS_PATH.read_text(encoding="utf-8")) or {}
    return list(raw.get("groups") or [])


def build_vk_plan(days: int = 7, partner_id: int = 0) -> List[VKPost]:
    groups = _groups()
    scenes = list(HOOKS_RU.keys())
    start = datetime.now(timezone.utc)
    start = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    posts: List[VKPost] = []
    for day in range(days):
        day_scene = scenes[day % len(scenes)]
        for i, slot in enumerate(VK_SLOTS_MSK):
            scheduled = datetime.combine(
                start + timedelta(days=day),
                time(slot.hour - 3 if slot.hour >= 3 else 21, slot.minute),  # MSK-3 → UTC
                tzinfo=timezone.utc,
            )
            for g in groups:
                if slot not in VK_SLOTS_MSK[: g.get("slots_per_day", 2)]:
                    continue
                source_tag = f"vk_{g['name'].lower().replace(' ', '_')[:30]}"
                hook = HOOKS_RU[day_scene][(day + i) % len(HOOKS_RU[day_scene])]
                url = _prelander(day_scene, source_tag, partner_id if partner_id > 0 else None)
                body = f"{hook}\n\n21+ · {url}"
                posts.append(
                    VKPost(
                        group=g["name"],
                        scheduled_at_utc=scheduled.isoformat(),
                        scene_slug=day_scene,
                        body=body,
                        prelander_url=url,
                        post_as=g.get("post_as", "wall"),
                        nsfw=bool(g.get("nsfw", False)),
                    )
                )
    return posts


def export_plan(plan: List[VKPost], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(p) for p in plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="VK plan builder (dry-run)")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    plan = build_vk_plan(days=args.days, partner_id=args.partner)
    export_plan(plan, args.out)
    print(f"VK plan: {len(plan)} posts → {args.out}")


if __name__ == "__main__":
    _cli()
