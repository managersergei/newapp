"""Google Ads plan builder — keyword clusters + ad group skeletons + 3-copy sets.

Reads `traffic_infra/research/google_keywords.yaml` for the candidate cluster.
Outputs a CSV-ready JSON spec: ad group × keywords (phrase/broad) × headline variants.

Why plan JSON instead of a live uploader: Google Ads policy on "AI girlfriend" shifts
monthly, so plans are drafted here then imported manually via Google Ads Editor once a
human confirms the keyword cluster isn't temporarily flagged.

CLI:
  python -m traffic_infra.publishers.google_ads_planner --out data/traffic_pack_week1/google_ads_plan.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from app.config import BASE_DIR, DATA_DIR, settings

KEYWORDS_PATH = BASE_DIR / "traffic_infra" / "research" / "google_keywords.yaml"
DEFAULT_OUT = DATA_DIR / "traffic_pack_week1" / "google_ads_plan.json"
DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"


@dataclass
class AdCopy:
    headline_1: str
    headline_2: str
    headline_3: str
    description_1: str
    description_2: str
    final_url: str
    path1: str = "chat"
    path2: str = "21plus"


@dataclass
class AdGroup:
    name: str
    scene_slug: str
    lang: str
    keywords_phrase: List[str]
    keywords_broad_modified: List[str]
    negative_keywords: List[str]
    copies: List[AdCopy]


def _prelander_url(scene_slug: str, lang: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=cpc"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


_DEFAULT_NEGATIVE = [
    "teen", "teenage", "teenager", "child", "kid", "kids", "underage", "minor",
    "young", "school", "schoolgirl", "highschool", "collegegirl", "16", "17",
    "free", "торрент", "бесплатно", "школьница", "малолетка",
]


def build_plan(partner_id: int = 0) -> List[AdGroup]:
    if not KEYWORDS_PATH.exists():
        raise FileNotFoundError(KEYWORDS_PATH)
    data = yaml.safe_load(KEYWORDS_PATH.read_text(encoding="utf-8")) or {}
    groups: List[AdGroup] = []
    for cluster in data.get("clusters") or []:
        name = str(cluster["name"])
        scene = str(cluster.get("scene_slug", "strict_boss"))
        lang = str(cluster.get("lang", "en"))
        phrase_kw = [str(k) for k in cluster.get("keywords_phrase") or []]
        broad_kw = [str(k) for k in cluster.get("keywords_broad_modified") or []]
        source_tag = f"gads_{name.lower().replace(' ', '_')[:38]}"
        final_url = _prelander_url(scene, lang, source_tag, partner_id)
        copies = []
        for h_set in cluster.get("ad_copy_sets") or []:
            copies.append(
                AdCopy(
                    headline_1=str(h_set.get("headline_1", "")),
                    headline_2=str(h_set.get("headline_2", "")),
                    headline_3=str(h_set.get("headline_3", "")),
                    description_1=str(h_set.get("description_1", "")),
                    description_2=str(h_set.get("description_2", "")),
                    final_url=final_url,
                )
            )
        groups.append(
            AdGroup(
                name=name,
                scene_slug=scene,
                lang=lang,
                keywords_phrase=phrase_kw,
                keywords_broad_modified=broad_kw,
                negative_keywords=list(_DEFAULT_NEGATIVE),
                copies=copies,
            )
        )
    return groups


def export_plan(plan: List[AdGroup], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(g) for g in plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Google Ads plan builder (dry-run / export)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--partner", type=int, default=0)
    args = parser.parse_args()
    plan = build_plan(partner_id=args.partner if args.partner > 0 else 0)
    export_plan(plan, args.out)
    total_kw = sum(len(g.keywords_phrase) + len(g.keywords_broad_modified) for g in plan)
    print(f"Google Ads plan: {len(plan)} ad groups · {total_kw} keywords → {args.out}")


if __name__ == "__main__":
    _cli()
