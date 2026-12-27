"""End-to-end funnel analyzer: Starts -> L3 -> L8 -> Paywall -> First Pay -> RPV, with SCALE/KILL verdicts."""
from traffic_infra.optimizer.funnel_analyzer import analyze_funnel_by_source, mark_scale_kill_verdicts

__all__ = ["analyze_funnel_by_source", "mark_scale_kill_verdicts"]
