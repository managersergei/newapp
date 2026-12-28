"""Experiment runner CLI.

  python -m traffic_infra.experiments.runner start H-09 [--partner 42]
  python -m traffic_infra.experiments.runner assets H-09 [--partner 42]
  python -m traffic_infra.experiments.runner list
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from app.config import DATA_DIR
from traffic_infra.experiments.registry import Experiment, load_registry
from traffic_infra.experiments.utm_builder import ArmLinks, build_arm_links

EXPERIMENTS_OUT_DIR = DATA_DIR / "experiments"


def _ensure_experiment_dir(experiment_id: str) -> Path:
    out = EXPERIMENTS_OUT_DIR / experiment_id
    out.mkdir(parents=True, exist_ok=True)
    return out


def start_experiment(experiment: Experiment, partner_id: int = 0) -> Path:
    """Write the initial manifest.json — fixes per-arm attribution for the whole run."""
    out_dir = _ensure_experiment_dir(experiment.id)
    arms_payload: List[dict] = []
    for arm in experiment.arms:
        links = build_arm_links(experiment, arm, partner_id=partner_id or None)
        arms_payload.append(
            {
                "arm_name": arm.name,
                "source_tag": links.source_tag,
                "deep_link": links.deep_link,
                "prelander_url": links.prelander_url,
                "prelander_slug": arm.prelander_slug,
                "creative_dir": arm.creative_dir,
                "notes": arm.notes,
            }
        )
    manifest = {
        "id": experiment.id,
        "hypothesis": experiment.hypothesis,
        "channel": experiment.channel,
        "primary_metric": experiment.primary_metric,
        "success_threshold": experiment.success_threshold,
        "kill_threshold": experiment.kill_threshold,
        "kill_min_samples": experiment.kill_min_samples,
        "duration_days": experiment.duration_days,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "partner_id": partner_id or None,
        "related_publisher": experiment.related_publisher,
        "arms": arms_payload,
    }
    path = out_dir / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def generate_assets_plan(experiment: Experiment, partner_id: int = 0) -> Path:
    """Write per-arm posting content pack: creative paths + copy variants + attribution links."""
    out_dir = _ensure_experiment_dir(experiment.id)
    posting_rows = []
    for arm in experiment.arms:
        links = build_arm_links(experiment, arm, partner_id=partner_id or None)
        for copy_text in (arm.copy_variants or [""]):
            posting_rows.append(
                {
                    "arm": arm.name,
                    "source_tag": links.source_tag,
                    "copy": copy_text,
                    "deep_link": links.deep_link,
                    "prelander_url": links.prelander_url,
                    "creative_dir": arm.creative_dir,
                    "prelander_slug": arm.prelander_slug,
                }
            )
    path = out_dir / "posting_plan.json"
    path.write_text(json.dumps(posting_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def list_experiments() -> None:
    registry = load_registry()
    if not registry:
        print("Registry is empty.")
        return
    print(f"{'ID':8}  {'CHANNEL':24}  {'METRIC':14}  SUCCESS   KILL     ARMS")
    for exp in sorted(registry.values(), key=lambda e: e.id):
        print(
            f"{exp.id:8}  {exp.channel:24.24}  {exp.primary_metric:14}"
            f"  {exp.success_threshold:<8g} {exp.kill_threshold:<8g} {len(exp.arms)}"
        )


def _cli() -> None:
    parser = argparse.ArgumentParser(description="VelvetPulse experiment runner")
    parser.add_argument("action", choices=("start", "assets", "list"))
    parser.add_argument("experiment_id", nargs="?")
    parser.add_argument("--partner", type=int, default=0)
    args = parser.parse_args()

    if args.action == "list":
        list_experiments()
        return

    if not args.experiment_id:
        parser.error("experiment_id is required for start/assets")

    registry = load_registry()
    if args.experiment_id not in registry:
        parser.error(f"unknown experiment_id: {args.experiment_id}")

    exp = registry[args.experiment_id]
    if args.action == "start":
        path = start_experiment(exp, partner_id=args.partner)
        print(f"Experiment {exp.id} manifest → {path}")
    elif args.action == "assets":
        path = generate_assets_plan(exp, partner_id=args.partner)
        print(f"Experiment {exp.id} posting plan → {path}")


if __name__ == "__main__":
    _cli()
