from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from app.config import BASE_DIR

REGISTRY_PATH = BASE_DIR / "traffic_infra" / "experiments" / "registry.yaml"


@dataclass(frozen=True)
class Arm:
    """One arm of an experiment — prelander, creative pool, copy variants."""

    name: str
    prelander_slug: str = ""  # e.g. "strict_boss_en" — matches data/traffic_pack_week1/prelanders/<slug>/
    creative_dir: str = ""  # e.g. "data/traffic_pack_week1/creatives/shorts/strict_boss_en"
    copy_variants: List[str] = field(default_factory=list)
    notes: str = ""


@dataclass(frozen=True)
class Experiment:
    id: str  # Hypothesis id, e.g. "H-04"
    hypothesis: str
    channel: str  # e.g. "tiktok+reels"
    primary_metric: str  # "rpv_usd" | "cr1_pct" | "ctr_pct" | "subscribe_cpm"
    success_threshold: float
    kill_threshold: float
    kill_min_samples: int
    duration_days: int
    arms: List[Arm]
    related_publisher: Optional[str] = None  # e.g. "traffic_infra.publishers.tiktok_planner"
    notes: str = ""

    def source_tag_prefix(self) -> str:
        return _slugify(f"{self.id}_{self.channel}")


_SOURCE_TAG_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _slugify(raw: str) -> str:
    cleaned = _SOURCE_TAG_RE.sub("_", raw.strip().lower()).strip("_")
    return cleaned[:48] or "experiment"


def _parse_arm(raw: Dict[str, Any]) -> Arm:
    return Arm(
        name=str(raw["name"]),
        prelander_slug=str(raw.get("prelander_slug", "")),
        creative_dir=str(raw.get("creative_dir", "")),
        copy_variants=[str(x) for x in raw.get("copy_variants") or []],
        notes=str(raw.get("notes", "")),
    )


def _parse_experiment(raw: Dict[str, Any]) -> Experiment:
    arms = [_parse_arm(a) for a in raw.get("arms") or []]
    if not arms:
        raise ValueError(f"experiment {raw.get('id')} has zero arms")
    return Experiment(
        id=str(raw["id"]),
        hypothesis=str(raw.get("hypothesis", "")),
        channel=str(raw.get("channel", "")),
        primary_metric=str(raw.get("primary_metric", "rpv_usd")),
        success_threshold=float(raw.get("success_threshold", 0.0)),
        kill_threshold=float(raw.get("kill_threshold", 0.0)),
        kill_min_samples=int(raw.get("kill_min_samples", 150)),
        duration_days=int(raw.get("duration_days", 14)),
        arms=arms,
        related_publisher=raw.get("related_publisher"),
        notes=str(raw.get("notes", "")),
    )


def load_registry(path: Path = REGISTRY_PATH) -> Dict[str, Experiment]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: Dict[str, Experiment] = {}
    for row in data.get("experiments") or []:
        exp = _parse_experiment(row)
        out[exp.id] = exp
    return out


def get_experiment(experiment_id: str, path: Path = REGISTRY_PATH) -> Experiment:
    registry = load_registry(path)
    if experiment_id not in registry:
        raise KeyError(f"experiment {experiment_id} not in registry")
    return registry[experiment_id]
