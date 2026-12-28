"""Adult ad network (TrafficJunky / ExoClick / JuicyAds / TrafficStars / EroAdvertising / AdXpansion /
PlugRush) banner & interstitial plan.

CLI:
  python -m traffic_infra.publishers.adult_ad_planner --out data/traffic_pack_week1/adult_ad_plan.json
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
    {"name": "TrafficJunky", "min_cpm": 0.30, "max_cpm": 1.50, "formats": ("banner_300x250", "interstitial_mobile")},
    {"name": "ExoClick", "min_cpm": 0.15, "max_cpm": 0.80, "formats": ("banner_300x250", "video_preroll")},
    {"name": "JuicyAds", "min_cpm": 0.10, "max_cpm": 0.60, "formats": ("banner_300x250", "popunder")},
    {"name": "TrafficStars", "min_cpm": 0.15, "max_cpm": 0.80, "formats": ("banner_300x250", "video_preroll")},
    {"name": "EroAdvertising", "min_cpm": 0.20, "max_cpm": 0.70, "formats": ("banner_300x250",)},
    {"name": "AdXpansion", "min_cpm": 0.10, "max_cpm": 0.50, "formats": ("banner_300x250", "popunder")},
    {"name": "PlugRush", "min_cpm": 0.10, "max_cpm": 0.40, "formats": ("banner_300x250",)},
)

BANNER_COPIES_EN = {
    "strict_boss": [
        "She locked the office door — 21+ chat →",
        "Victoria, 27. Private. Telegram. 21+ →",
    ],
    "late_neighbor": [
        "Your neighbor is at the door — 2 a.m. →",
        "Open the door in Telegram · 21+ →",
    ],
    "midnight_ex": [
        "She called at 3 a.m. — reply → 21+",
        "Private AI chat · Telegram · 21+ →",
    ],
}
BANNER_COPIES_RU = {
    "strict_boss": ["Виктория запирает кабинет · 21+", "Ночной офис · только для своих · 21+"],
    "late_neighbor": ["Соседка в 2 ночи · открой дверь в Telegram", "«Пустишь на пару минут?» · 21+"],
    "midnight_ex": ["Звонок в 3 ночи от бывшей · ответить · 21+", "«Я не могу спать одна» · 21+"],
}


@dataclass
class AdultBanner:
    network: str
    format: str
    scene_slug: str
    lang: str
    copy: str
    destination_url: str
    estimated_cpm_usd: float


def _prelander(scene_slug: str, lang: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=adult_net"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def build_adult_plan(partner_id: int = 0) -> List[AdultBanner]:
    plan: List[AdultBanner] = []
    for network in NETWORKS:
        est_cpm = round((network["min_cpm"] + network["max_cpm"]) / 2, 3)
        for scene, copies in BANNER_COPIES_EN.items():
            for fmt in network["formats"]:
                for copy in copies:
                    source_tag = f"adult_{network['name'].lower()}_{scene}_en_{fmt}"[:48]
                    dest = _prelander(scene, "en", source_tag, partner_id if partner_id > 0 else None)
                    plan.append(
                        AdultBanner(
                            network=network["name"],
                            format=fmt,
                            scene_slug=scene,
                            lang="en",
                            copy=copy,
                            destination_url=dest,
                            estimated_cpm_usd=est_cpm,
                        )
                    )
        for scene, copies in BANNER_COPIES_RU.items():
            fmt = network["formats"][0]
            for copy in copies:
                source_tag = f"adult_{network['name'].lower()}_{scene}_ru"[:48]
                dest = _prelander(scene, "ru", source_tag, partner_id if partner_id > 0 else None)
                plan.append(
                    AdultBanner(
                        network=network["name"],
                        format=fmt,
                        scene_slug=scene,
                        lang="ru",
                        copy=copy,
                        destination_url=dest,
                        estimated_cpm_usd=est_cpm,
                    )
                )
    return plan


def export_plan(plan: List[AdultBanner], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(p) for p in plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Adult ad network banner plan")
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "adult_ad_plan.json")
    args = parser.parse_args()
    plan = build_adult_plan(partner_id=args.partner)
    export_plan(plan, args.out)
    print(f"Adult ad plan: {len(plan)} banners → {args.out}")


if __name__ == "__main__":
    _cli()
