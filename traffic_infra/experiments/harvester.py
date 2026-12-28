"""Experiment harvester — pulls live DB funnel per arm and writes a verdict report.

  python -m traffic_infra.experiments.harvester H-09

Reads data/experiments/<id>/manifest.json for the arm → source_tag map, then joins User +
Transaction + Message to compute starts/activated/hooked/paid/revenue for each source_tag,
and runs the Wilson/z helpers from significance.py.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from sqlalchemy import func, select

from app.config import DATA_DIR
from app.db.models import Message, Relationship, Transaction, User
from app.db.session import AsyncSessionLocal
from traffic_infra.experiments.registry import load_registry
from traffic_infra.experiments.significance import (
    FunnelObservation,
    two_proportion_z_test,
    verdict_for_arm,
)

EXPERIMENTS_OUT_DIR = DATA_DIR / "experiments"


async def _observe_source_tag(source_tag: str) -> FunnelObservation:
    async with AsyncSessionLocal() as db:
        starts = int(
            (
                await db.execute(select(func.count(User.id)).where(User.source_tag == source_tag))
            ).scalar_one()
            or 0
        )

        msg_count_sub = (
            select(Relationship.user_id, func.count(Message.id).label("c"))
            .join(Message, Message.relationship_id == Relationship.id)
            .group_by(Relationship.user_id)
        ).subquery()

        activated = int(
            (
                await db.execute(
                    select(func.count(User.id))
                    .select_from(User)
                    .join(msg_count_sub, msg_count_sub.c.user_id == User.id)
                    .where(msg_count_sub.c.c >= 3, User.source_tag == source_tag)
                )
            ).scalar_one()
            or 0
        )
        hooked = int(
            (
                await db.execute(
                    select(func.count(User.id))
                    .select_from(User)
                    .join(msg_count_sub, msg_count_sub.c.user_id == User.id)
                    .where(msg_count_sub.c.c >= 8, User.source_tag == source_tag)
                )
            ).scalar_one()
            or 0
        )

        paid_users = int(
            (
                await db.execute(
                    select(func.count(func.distinct(Transaction.user_id)))
                    .select_from(Transaction)
                    .join(User, User.id == Transaction.user_id)
                    .where(Transaction.status == "paid", User.source_tag == source_tag)
                )
            ).scalar_one()
            or 0
        )
        net_usd = float(
            (
                await db.execute(
                    select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0))
                    .join(User, User.id == Transaction.user_id)
                    .where(Transaction.status == "paid", User.source_tag == source_tag)
                )
            ).scalar_one()
            or 0.0
        )
    return FunnelObservation(
        source_tag=source_tag,
        starts=starts,
        activated=activated,
        hooked=hooked,
        paid_users=paid_users,
        net_revenue_usd=net_usd,
    )


async def harvest_experiment(experiment_id: str) -> Dict:
    manifest_path = EXPERIMENTS_OUT_DIR / experiment_id / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"manifest for {experiment_id} not found — run `runner start {experiment_id}` first"
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    registry = load_registry()
    experiment = registry.get(experiment_id)
    if experiment is None:
        raise KeyError(f"{experiment_id} not in registry")

    arm_reports: List[Dict] = []
    for arm_meta in manifest["arms"]:
        obs = await _observe_source_tag(arm_meta["source_tag"])
        verdict = verdict_for_arm(
            obs,
            primary_metric=experiment.primary_metric,
            success_threshold=experiment.success_threshold,
            kill_threshold=experiment.kill_threshold,
            kill_min_samples=experiment.kill_min_samples,
        )
        arm_reports.append(
            {
                "arm_name": arm_meta["arm_name"],
                "observation": {
                    "source_tag": obs.source_tag,
                    "starts": obs.starts,
                    "activated": obs.activated,
                    "hooked": obs.hooked,
                    "paid_users": obs.paid_users,
                    "net_revenue_usd": round(obs.net_revenue_usd, 2),
                    "cr1_pct": round(obs.cr1_pct, 3),
                    "activation_pct": round(obs.activation_pct, 3),
                    "rpv_usd": round(obs.rpv_usd, 4),
                },
                "verdict": verdict.to_dict(),
            }
        )

    # Pairwise comparisons (only on paid/starts for now) — surfaces statistical winners.
    comparisons: List[Dict] = []
    for i, a in enumerate(arm_reports):
        for b in arm_reports[i + 1:]:
            z, p = two_proportion_z_test(
                successes_a=a["observation"]["paid_users"],
                trials_a=a["observation"]["starts"],
                successes_b=b["observation"]["paid_users"],
                trials_b=b["observation"]["starts"],
            )
            comparisons.append(
                {
                    "arm_a": a["arm_name"],
                    "arm_b": b["arm_name"],
                    "z": round(z, 3),
                    "p_value": round(p, 4),
                    "significant_05": bool(p < 0.05),
                }
            )

    report = {
        "experiment_id": experiment_id,
        "hypothesis": manifest["hypothesis"],
        "channel": manifest["channel"],
        "primary_metric": experiment.primary_metric,
        "started_at_utc": manifest["started_at_utc"],
        "harvested_at_utc": datetime.now(timezone.utc).isoformat(),
        "arms": arm_reports,
        "pairwise": comparisons,
    }

    out_dir = EXPERIMENTS_OUT_DIR / experiment_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "last_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md_report = _render_markdown_report(report)
    (out_dir / "last_report.md").write_text(md_report, encoding="utf-8")
    return report


def _render_markdown_report(report: Dict) -> str:
    lines: List[str] = []
    lines.append(f"# Experiment {report['experiment_id']} — harvest report")
    lines.append("")
    lines.append(f"_Hypothesis_: {report['hypothesis']}")
    lines.append(f"_Channel_: `{report['channel']}`")
    lines.append(f"_Primary metric_: `{report['primary_metric']}`")
    lines.append(f"_Started_: {report['started_at_utc']}")
    lines.append(f"_Harvested_: {report['harvested_at_utc']}")
    lines.append("")
    lines.append("## Arms")
    lines.append("")
    lines.append("| Arm | Starts | Act | Hook | Paid | CR1 % | RPV $ | Verdict | Note |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|---|")
    for a in report["arms"]:
        o = a["observation"]
        v = a["verdict"]
        lines.append(
            f"| {a['arm_name']} | {o['starts']} | {o['activated']} | {o['hooked']} | "
            f"{o['paid_users']} | {o['cr1_pct']} | {o['rpv_usd']} | **{v['verdict']}** | {v['note']} |"
        )
    if report["pairwise"]:
        lines.append("")
        lines.append("## Pairwise significance (2-prop z-test on paid/starts)")
        lines.append("")
        lines.append("| Arm A | Arm B | z | p | significant @0.05 |")
        lines.append("|---|---|---:|---:|:---:|")
        for c in report["pairwise"]:
            lines.append(
                f"| {c['arm_a']} | {c['arm_b']} | {c['z']} | {c['p_value']} | "
                f"{'✓' if c['significant_05'] else '·'} |"
            )
    return "\n".join(lines) + "\n"


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Harvest an experiment's live funnel and verdict.")
    parser.add_argument("experiment_id")
    args = parser.parse_args()
    report = asyncio.run(harvest_experiment(args.experiment_id))
    scale = [a for a in report["arms"] if a["verdict"]["verdict"] == "SCALE"]
    kill = [a for a in report["arms"] if a["verdict"]["verdict"] == "KILL"]
    print(f"{args.experiment_id}: {len(report['arms'])} arms · SCALE={len(scale)} · KILL={len(kill)}")
    print(f"  manifest+report in data/experiments/{args.experiment_id}/")


if __name__ == "__main__":
    _cli()
