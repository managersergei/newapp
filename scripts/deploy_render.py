"""
Deploy VelvetPulse to Render.com via their REST API.

Why Render over Timeweb VPS:
  - Render credentials already proxy-injected in this session (api.render.com allowed)
  - No SSH orchestration needed, Render builds Dockerfile automatically
  - Free tier available (spins down after 15 min idle; OK for testing, upgrade to $7/mo
    Starter plan once traffic is live for always-on behavior)

CLI:
  python scripts/deploy_render.py create             # one-shot: create service + env vars
  python scripts/deploy_render.py status             # show current service health + URL
  python scripts/deploy_render.py set-webhook        # point Telegram at the Render URL
  python scripts/deploy_render.py upgrade-plan       # bump free → starter ($7/mo always-on)
  python scripts/deploy_render.py all                # create + wait live + set webhook
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

import httpx

RENDER_API = "https://api.render.com/v1"
OWNER_ID = "tea-dbs4j856e07s738qf3og"  # ai signals team — autodetected by probing /v1/owners
SERVICE_NAME = "velvetpulse"
REPO_URL = "https://github.com/managersergei/newapp"
BRANCH = "claude/busy-heisenberg-m42wuo"
STATE_PATH = Path("data/render_deploy.json")

SUBDOMAIN = "velvet"
ROOT_DOMAIN = "lunaday.online"
FULL_DOMAIN = f"{SUBDOMAIN}.{ROOT_DOMAIN}"


def _state_load() -> dict:
    return json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {}


def _state_save(**kw) -> None:
    s = _state_load()
    s.update(kw)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(s, ensure_ascii=False, indent=2))


def _env(name: str, required: bool = True) -> str:
    v = os.environ.get(name, "").strip()
    if required and not v:
        print(f"ERROR: {name} not set in env", file=sys.stderr)
        sys.exit(2)
    return v


def _build_env_vars() -> list:
    """Collect every env var the production container needs. Reads from current process env."""
    bot_token = _env("BOT_TOKEN")
    webhook_secret = _env("WEBHOOK_SECRET")
    cryptopay_token = _env("CRYPTOPAY_API_TOKEN")
    admin_key = _env("ADMIN_API_KEY", required=False) or "vp_admin_LpM42YrK7xWt"
    return [
        {"key": "APP_NAME", "value": "VelvetPulse"},
        {"key": "ENV", "value": "production"},
        {"key": "HOST", "value": "0.0.0.0"},
        {"key": "PORT", "value": "8090"},
        {"key": "BOT_TOKEN", "value": bot_token},
        {"key": "BOT_USERNAME", "value": "velvetpulse21_bot"},
        {"key": "WEBAPP_PUBLIC_URL", "value": f"https://{FULL_DOMAIN}/app"},
        {"key": "WEBHOOK_URL", "value": f"https://{FULL_DOMAIN}/webhooks/telegram"},
        {"key": "WEBHOOK_SECRET", "value": webhook_secret},
        {"key": "ADMIN_API_KEY", "value": admin_key},
        {"key": "ALLOW_DEV_WEBAPP_AUTH", "value": "false"},
        {"key": "SAFE_STARS_MODE", "value": "true"},
        {"key": "DATABASE_URL", "value": "sqlite+aiosqlite:///./data/companion.db"},
        {"key": "REDIS_URL", "value": "memory://"},
        {"key": "CRYPTOPAY_API_TOKEN", "value": cryptopay_token},
        {"key": "CRYPTO_BONUS_PCT", "value": "25"},
        {"key": "FREE_START_ENERGY", "value": "20"},
        {"key": "PHOTO_UNLOCK_STARS", "value": "69"},
        {"key": "PARTNER_REVSHARE_PCT", "value": "35"},
        {"key": "STARS_TO_USD_NET_RATE", "value": "0.013"},
    ]


def create_service(plan: str = "free") -> None:
    """Create the Render web service from Dockerfile + repo."""
    state = _state_load()
    if state.get("service_id"):
        print(f"Service already exists: {state['service_id']} → {state.get('url')}")
        return

    env_vars = _build_env_vars()
    payload = {
        "type": "web_service",
        "name": SERVICE_NAME,
        "ownerId": OWNER_ID,
        "repo": REPO_URL,
        "branch": BRANCH,
        "autoDeploy": "yes",
        "serviceDetails": {
            "env": "docker",
            "dockerfilePath": "./Dockerfile",
            "plan": plan,  # free | starter | standard | pro
            "region": "oregon",
            "envSpecificDetails": {
                "dockerCommand": ".venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8090",
            },
        },
        "envVars": env_vars,
    }
    with httpx.Client(timeout=60.0) as c:
        r = c.post(f"{RENDER_API}/services", json=payload)
        if r.status_code >= 300:
            print(f"Create failed: {r.status_code}\n{r.text}", file=sys.stderr)
            sys.exit(3)
        data = r.json()
        srv = data.get("service", data)
        service_id = srv["id"]
        slug = srv.get("slug", "")
        url = srv.get("serviceDetails", {}).get("url", "") or f"https://{slug}.onrender.com"
        print(f"✓ Created {SERVICE_NAME} id={service_id} url={url}")
        _state_save(service_id=service_id, slug=slug, url=url, plan=plan)


def status() -> None:
    state = _state_load()
    sid = state.get("service_id")
    if not sid:
        print("No service_id in state. Run `create` first.", file=sys.stderr)
        sys.exit(2)
    with httpx.Client(timeout=30.0) as c:
        r = c.get(f"{RENDER_API}/services/{sid}")
        r.raise_for_status()
        srv = r.json()
        slug = srv.get("slug")
        url = srv.get("serviceDetails", {}).get("url") or f"https://{slug}.onrender.com"
        print(f"Service: {srv.get('name')} ({srv.get('type')}) slug={slug}")
        print(f"URL:     {url}")
        print(f"Suspended: {srv.get('suspended')}")
        print(f"Plan:    {srv.get('serviceDetails', {}).get('plan')}")
        # Last deploy
        d = c.get(f"{RENDER_API}/services/{sid}/deploys?limit=1").json()
        if d:
            dep = d[0].get("deploy", d[0])
            print(f"Last deploy: {dep.get('status')} at {dep.get('createdAt')}")
        _state_save(url=url, slug=slug)


def wait_live(timeout_min: int = 15) -> None:
    """Poll /health on the live URL until 200 OK."""
    state = _state_load()
    url = state.get("url")
    if not url:
        status()
        url = _state_load().get("url")
    if not url:
        print("No URL known", file=sys.stderr)
        sys.exit(2)
    print(f"Waiting for {url}/health ...")
    with httpx.Client(timeout=15.0, follow_redirects=True) as c:
        for i in range(timeout_min * 6):  # 10s steps
            try:
                r = c.get(f"{url}/health")
                if r.status_code == 200:
                    print(f"✓ Live: {r.json()}")
                    return
                print(f"  [{i:03d}] HTTP {r.status_code}")
            except Exception as e:
                print(f"  [{i:03d}] {e}")
            time.sleep(10)
    print("Timed out waiting for /health 200", file=sys.stderr)
    sys.exit(3)


def set_webhook() -> None:
    bot_token = _env("BOT_TOKEN")
    webhook_secret = _env("WEBHOOK_SECRET")
    state = _state_load()
    # Prefer the custom domain if DNS has been pointed; fallback to Render slug.
    url_candidate = f"https://{FULL_DOMAIN}/webhooks/telegram"
    fallback_url = f"{state.get('url')}/webhooks/telegram"
    # Pick custom if it resolves; else fallback
    try:
        import socket
        socket.gethostbyname(FULL_DOMAIN)
        url = url_candidate
    except Exception:
        url = fallback_url
    with httpx.Client(timeout=30.0) as c:
        r = c.post(
            f"https://api.telegram.org/bot{bot_token}/setWebhook",
            data={"url": url, "secret_token": webhook_secret, "drop_pending_updates": "true"},
        )
        r.raise_for_status()
        print(f"Webhook set: {url}")
        print(r.json())


def upgrade_plan() -> None:
    state = _state_load()
    sid = state.get("service_id")
    if not sid:
        print("Run `create` first", file=sys.stderr)
        sys.exit(2)
    with httpx.Client(timeout=30.0) as c:
        r = c.patch(f"{RENDER_API}/services/{sid}", json={"serviceDetails": {"plan": "starter"}})
        r.raise_for_status()
        print("✓ Upgraded to starter plan ($7/mo always-on)")
    _state_save(plan="starter")


def all_stages() -> None:
    create_service()
    wait_live()
    set_webhook()
    state = _state_load()
    print()
    print(f"🔥 LIVE at {state['url']}  (and https://{FULL_DOMAIN} once DNS is pointed)")


def _cli() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("create", "status", "wait-live", "set-webhook", "upgrade-plan", "all"))
    parser.add_argument("--plan", choices=("free", "starter", "standard"), default="free")
    args = parser.parse_args()
    if args.stage == "create":
        create_service(plan=args.plan)
    elif args.stage == "status":
        status()
    elif args.stage == "wait-live":
        wait_live()
    elif args.stage == "set-webhook":
        set_webhook()
    elif args.stage == "upgrade-plan":
        upgrade_plan()
    else:
        all_stages()


if __name__ == "__main__":
    _cli()
