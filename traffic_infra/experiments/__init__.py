"""Experiment runner infra — register hypotheses, mint per-arm attribution, harvest verdicts.

Workflow:
  1. Author a hypothesis in `docs/TRAFFIC_HYPOTHESES.md`
  2. Mirror it as a YAML row in `registry.yaml`
  3. `runner start <id>` mints per-arm source_tags + prelander URLs + partner-bakeable deep links
  4. `runner assets <id>` writes per-arm posting content (publisher-ready JSON)
  5. (once data lands) `harvester <id>` reads the DB and assigns a verdict
"""
from traffic_infra.experiments.registry import Experiment, Arm, load_registry
from traffic_infra.experiments.significance import (
    wilson_ci,
    two_proportion_z_test,
    verdict_for_arm,
    FunnelObservation,
)
from traffic_infra.experiments.utm_builder import build_arm_links, utm_source_tag

__all__ = [
    "Experiment",
    "Arm",
    "load_registry",
    "wilson_ci",
    "two_proportion_z_test",
    "verdict_for_arm",
    "FunnelObservation",
    "build_arm_links",
    "utm_source_tag",
]
