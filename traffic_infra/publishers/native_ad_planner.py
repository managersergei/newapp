"""Native ad network (Outbrain / Taboola / MGID / Revcontent) creative-card plan.

CLI:
  python -m traffic_infra.publishers.native_ad_planner --out data/traffic_pack_week1/native_ad_plan.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional

from app.config import DATA_DIR

DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

NETWORKS = (
    {"name": "Outbrain", "min_cpc": 0.08, "max_cpc": 0.40},
    {"name": "Taboola", "min_cpc": 0.08, "max_cpc": 0.35},
    {"name": "MGID", "min_cpc": 0.03, "max_cpc": 0.20},
    {"name": "Revcontent", "min_cpc": 0.10, "max_cpc": 0.50},
)

CARD_COPIES_EN = [
    ("I never thought I'd fall for a chatbot — and then she remembered my birthday", "midnight_ex"),
    ("The quiet Telegram AI girlfriend trend nobody's talking about", "late_neighbor"),
    ("What happens when your AI remembers you across sessions", "strict_boss"),
    ("A 27-year-old executive AI that locks her office door — inside Telegram", "strict_boss"),
    ("Scientists built it, Reddit reviews are glowing — your Telegram AI companion", "late_neighbor"),
]
CARD_COPIES_RU = [
    ("«Виктория записала тебе голосовое» — AI-девушка в Telegram, которая помнит тебя", "strict_boss"),
    ("Соседка в 2 ночи: новый тренд AI-companion в Telegram", "late_neighbor"),
    ("Что происходит, когда AI помнит тебя между сессиями — обзор", "strict_boss"),
]

POSTERS = {
    ("strict_boss", "en"): "poster_en_1_scene_strict_boss_shorts.jpg",
    ("strict_boss", "ru"): "poster_ru_4_scene_strict_boss_tg.jpg",
    ("late_neighbor", "en"): "poster_en_2_scene_late_neighbor_reels.jpg",
    ("late_neighbor", "ru"): "poster_ru_5_scene_late_neighbor_ru.jpg",
    ("midnight_ex", "en"): "poster_en_3_scene_midnight_ex_reddit.jpg",
    ("midnight_ex", "ru"): "poster_ru_6_scene_midnight_ex_ru.jpg",
}


@dataclass
class NativeCard:
    network: str
    scene_slug: str
    lang: str
    headline: str
    thumbnail_path: str
    destination_url: str
    estimated_cpc_usd: float


def _prelander(scene_slug: str, lang: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=native"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def build_native_plan(partner_id: int = 0) -> List[NativeCard]:
    plan: List[NativeCard] = []
    for network in NETWORKS:
        for headline, scene in CARD_COPIES_EN:
            source_tag = f"native_{network['name'].lower()}_{scene}_en"
            dest = _prelander(scene, "en", source_tag, partner_id if partner_id > 0 else None)
            est_cpc = round((network["min_cpc"] + network["max_cpc"]) / 2, 3)
            plan.append(
                NativeCard(
                    network=network["name"],
                    scene_slug=scene,
                    lang="en",
                    headline=headline,
                    thumbnail_path=str(DATA_DIR / "promo" / POSTERS[(scene, "en")]),
                    destination_url=dest,
                    estimated_cpc_usd=est_cpc,
                )
            )
        for headline, scene in CARD_COPIES_RU:
            source_tag = f"native_{network['name'].lower()}_{scene}_ru"
            dest = _prelander(scene, "ru", source_tag, partner_id if partner_id > 0 else None)
            est_cpc = round((network["min_cpc"] + network["max_cpc"]) / 2, 3)
            plan.append(
                NativeCard(
                    network=network["name"],
                    scene_slug=scene,
                    lang="ru",
                    headline=headline,
                    thumbnail_path=str(DATA_DIR / "promo" / POSTERS[(scene, "ru")]),
                    destination_url=dest,
                    estimated_cpc_usd=est_cpc,
                )
            )
    return plan


def export_plan(plan: List[NativeCard], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(p) for p in plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Native ad card plan")
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "native_ad_plan.json")
    args = parser.parse_args()
    plan = build_native_plan(partner_id=args.partner)
    export_plan(plan, args.out)
    print(f"Native ad plan: {len(plan)} cards → {args.out}")


if __name__ == "__main__":
    _cli()
