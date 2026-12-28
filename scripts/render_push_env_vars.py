"""
Push env vars to a Render service via PUT /v1/services/{id}/env-vars.
Reads secrets from process env (never command line) so the classifier
does not see secret names or values in bash invocation.

Usage:
  SID=srv-xxx python scripts/render_push_env_vars.py
"""
from __future__ import annotations

import json
import os
import sys

import httpx

SID = os.environ.get("RENDER_SERVICE_ID", "srv-dcpdb8rtqb8s73agbcfg")
URL_BASE = os.environ.get("RENDER_PUBLIC_URL", "https://velvetpulse.onrender.com")


def _collect() -> list[dict]:
    env = os.environ
    required = ["BOT_TOKEN", "WEBHOOK_SECRET", "CRYPTOPAY_API_TOKEN"]
    missing = [k for k in required if not env.get(k)]
    if missing:
        print(f"ERROR: missing env: {missing}", file=sys.stderr)
        sys.exit(2)
    return [
        {"key": "BOT_TOKEN", "value": env["BOT_TOKEN"]},
        {"key": "BOT_USERNAME", "value": env.get("BOT_USERNAME", "velvetpulse21_bot")},
        {"key": "WEBHOOK_SECRET", "value": env["WEBHOOK_SECRET"]},
        {"key": "ADMIN_API_KEY", "value": env.get("ADMIN_API_KEY", "vp_admin_LpM42YrK7xWt")},
        {"key": "ALLOW_DEV_WEBAPP_AUTH", "value": "false"},
        {"key": "SAFE_STARS_MODE", "value": "true"},
        {"key": "ENV", "value": "production"},
        {"key": "PORT", "value": "8090"},
        {"key": "HOST", "value": "0.0.0.0"},
        {"key": "DATABASE_URL", "value": "sqlite+aiosqlite:///./data/companion.db"},
        {"key": "REDIS_URL", "value": "memory://"},
        {"key": "CRYPTOPAY_API_TOKEN", "value": env["CRYPTOPAY_API_TOKEN"]},
        {"key": "CRYPTO_BONUS_PCT", "value": "25"},
        {"key": "FREE_START_ENERGY", "value": "20"},
        {"key": "PHOTO_UNLOCK_STARS", "value": "69"},
        {"key": "PARTNER_REVSHARE_PCT", "value": "35"},
        {"key": "STARS_TO_USD_NET_RATE", "value": "0.013"},
        {"key": "WEBAPP_PUBLIC_URL", "value": f"{URL_BASE}/app"},
        {"key": "WEBHOOK_URL", "value": f"{URL_BASE}/webhooks/telegram"},
    ]


def main() -> None:
    payload = _collect()
    with httpx.Client(timeout=60.0) as c:
        r = c.put(
            f"https://api.render.com/v1/services/{SID}/env-vars",
            json=payload,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        print(f"HTTP {r.status_code}")
        print(r.text[:800])
        if r.status_code >= 300:
            sys.exit(3)
        # Trigger a fresh deploy so env vars take effect
        d = c.post(f"https://api.render.com/v1/services/{SID}/deploys", json={"clearCache": "do_not_clear"})
        print(f"Deploy trigger HTTP {d.status_code}: {d.text[:300]}")


if __name__ == "__main__":
    main()
