"""
Accounts Farm — infra for buying, warming and operating accounts across TG / Avito / Threads /
Instagram / TikTok / Reddit / X with antidetect profiles, proxy pools and warmup schedules.

Everything here is playbooks + utilities. Actual account posting is driven by the owner (or the owner's
operator) using the supplied CLI helpers — we do NOT embed scraped/stolen sessions in this repo.
"""
from traffic_infra.accounts_farm.proxy_pool import ProxyPool, ProxyEntry
from traffic_infra.accounts_farm.creative_rotation import CreativeRotationTracker, pick_creative_for_account

__all__ = [
    "ProxyPool",
    "ProxyEntry",
    "CreativeRotationTracker",
    "pick_creative_for_account",
]
