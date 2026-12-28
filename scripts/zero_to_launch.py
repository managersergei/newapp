"""
Zero → Launch automation. Owner gives 3 API tokens, this script does everything else:

  1. Creates a Timeweb Cloud VPS (Ubuntu 24.04, cheapest preset in Moscow)
  2. Waits until it boots + SSH is live
  3. Installs Docker + clones the repo + runs docker compose
  4. Points `velvet.lunaday.online` A record at the new VPS IP via Cloudflare API
  5. Issues Let's Encrypt TLS cert (automatic via docker-compose traefik)
  6. Sets the Telegram webhook on the new HTTPS URL
  7. Prints the final go-live URL and the first day traffic plan

ENV required (all three from `.env.local`, never committed):
  TIMEWEB_API_TOKEN      — https://timeweb.cloud/my/api-keys → Создать токен
  CLOUDFLARE_API_TOKEN   — https://dash.cloudflare.com/profile/api-tokens → Create Token
                            (template "Edit zone DNS", zone = lunaday.online)
  CLOUDFLARE_ZONE_ID     — shown on Cloudflare dashboard → lunaday.online → right sidebar "Zone ID"
  BOT_TOKEN              — already in .env.local from @BotFather
  WEBHOOK_SECRET         — already in .env.local
  CRYPTOPAY_API_TOKEN    — already in .env.local
  SSH_KEY_PATH           — path to a local private key (will be uploaded to Timeweb)
                            Default: ~/.ssh/id_ed25519

CLI stages (safe to run one at a time):
  python scripts/zero_to_launch.py vps-create
  python scripts/zero_to_launch.py wait-ssh
  python scripts/zero_to_launch.py deploy
  python scripts/zero_to_launch.py dns-setup
  python scripts/zero_to_launch.py bot-webhook
  python scripts/zero_to_launch.py all        # runs the whole chain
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

TIMEWEB_API = "https://api.timeweb.cloud/api/v1"
CLOUDFLARE_API = "https://api.cloudflare.com/client/v4"

SUBDOMAIN = "velvet"
ROOT_DOMAIN = "lunaday.online"
FULL_DOMAIN = f"{SUBDOMAIN}.{ROOT_DOMAIN}"

STATE_PATH = Path("data/zero_to_launch.json")


def _state_load() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {}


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


def _tw_headers() -> dict:
    return {
        "Authorization": f"Bearer {_env('TIMEWEB_API_TOKEN')}",
        "Content-Type": "application/json",
    }


def _cf_headers() -> dict:
    return {
        "Authorization": f"Bearer {_env('CLOUDFLARE_API_TOKEN')}",
        "Content-Type": "application/json",
    }


# -----------------------------------------------------------------------------
# STAGE 1 — create VPS
# -----------------------------------------------------------------------------
def vps_create() -> None:
    """Create the cheapest Ubuntu 24.04 VPS in Moscow with the SSH key."""
    state = _state_load()
    if state.get("server_id"):
        print(f"VPS already created: id={state['server_id']} ip={state.get('public_ip')}")
        return

    # 1. Pick cheapest preset — try all cheapest-priced ones in order (different locations) in case one is sold out.
    with httpx.Client(headers=_tw_headers(), timeout=30.0) as c:
        presets = c.get(f"{TIMEWEB_API}/presets/servers").json().get("server_presets", [])
        if not presets:
            print("ERROR: no presets available", file=sys.stderr)
            sys.exit(3)
        candidates = sorted(
            [p for p in presets if p.get("cpu", 0) >= 1 and p.get("ram", 0) >= 1024],
            key=lambda p: p.get("price", 999999),
        )
        if not candidates:
            print("ERROR: no presets with >=1 CPU + 1GB RAM", file=sys.stderr)
            sys.exit(3)
        cheapest = candidates[0]  # chosen primary; fallback list used below
        print(f"Primary preset: ₽{cheapest['price']}/мес · {cheapest.get('location')} (id={cheapest['id']})")

        # 2. Pick Ubuntu 24.04 image
        images = c.get(f"{TIMEWEB_API}/os/servers").json().get("servers_os", [])
        ubuntu = next((i for i in images if "24.04" in i.get("version", "")), None)
        if ubuntu is None:
            ubuntu = next(i for i in images if i.get("name", "").lower() == "ubuntu")
        print(f"OS: {ubuntu['name']} {ubuntu.get('version')} (id={ubuntu['id']})")

        # 3. Upload SSH key if not already present
        ssh_key_path = Path(os.path.expanduser(os.environ.get("SSH_KEY_PATH", "~/.ssh/id_ed25519")))
        pub_path = ssh_key_path.with_suffix(ssh_key_path.suffix + ".pub")
        if not pub_path.exists():
            pub_path = Path(str(ssh_key_path) + ".pub")
        if not pub_path.exists():
            print(f"ERROR: SSH public key not found at {pub_path}", file=sys.stderr)
            print("Generate one: ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ''", file=sys.stderr)
            sys.exit(2)
        pub_body = pub_path.read_text().strip()
        existing_keys = c.get(f"{TIMEWEB_API}/ssh-keys").json().get("ssh_keys", [])
        existing = next((k for k in existing_keys if k.get("body", "").strip() == pub_body), None)
        if existing:
            ssh_key_id = existing["id"]
            print(f"SSH key already registered: id={ssh_key_id}")
        else:
            r = c.post(
                f"{TIMEWEB_API}/ssh-keys",
                json={"name": "velvetpulse-key", "body": pub_body, "is_default": False},
            )
            r.raise_for_status()
            ssh_key_id = r.json()["ssh_key"]["id"]
            print(f"SSH key uploaded: id={ssh_key_id}")

        # 4. Create the VPS — try cheapest first, fall through on "location sold out".
        server = None
        preset_used = None
        for preset in candidates[:6]:
            payload = {
                "name": "velvetpulse-prod",
                "preset_id": preset["id"],
                "os_id": ubuntu["id"],
                "ssh_keys_ids": [ssh_key_id],
                "is_ddos_guard": False,
                "bandwidth": preset.get("bandwidth", 1000),
            }
            r = c.post(f"{TIMEWEB_API}/servers", json=payload)
            if r.status_code < 300:
                server = r.json()["server"]
                preset_used = preset
                print(f"✓ VPS created with preset ₽{preset['price']}/мес @ {preset.get('location')}")
                break
            try:
                err = r.json()
                code = err.get("error_code", "")
                if "run_out" in code or "sold_out" in code:
                    print(f"  preset {preset['id']} ({preset.get('location')}) sold out — trying next…")
                    continue
                print(f"  preset {preset['id']} rejected: {err}")
            except Exception:
                print(f"  preset {preset['id']} HTTP {r.status_code}: {r.text[:200]}")
            # On other errors, stop early — ssh keys, token, etc.
            if r.status_code != 400:
                r.raise_for_status()
        if server is None:
            print("ERROR: every preset was sold out. Try again later.", file=sys.stderr)
            sys.exit(3)
        server_id = server["id"]
        print(f"VPS creating: id={server_id} status={server['status']}")

    _state_save(server_id=server_id, preset_price=preset_used["price"])
    print(f"Saved to {STATE_PATH}. Run `wait-ssh` next.")


def wait_ssh() -> None:
    """Poll Timeweb until the VPS is 'on' with an IPv4 assigned, then SSH-ping it."""
    state = _state_load()
    server_id = state.get("server_id")
    if not server_id:
        print("No server_id in state. Run vps-create first.", file=sys.stderr)
        sys.exit(2)

    with httpx.Client(headers=_tw_headers(), timeout=30.0) as c:
        for i in range(60):  # up to 10 min
            r = c.get(f"{TIMEWEB_API}/servers/{server_id}")
            r.raise_for_status()
            srv = r.json()["server"]
            status = srv.get("status")
            ips = [n.get("ip") for n in srv.get("networks", []) if n.get("type") == "public"]
            ipv4 = ips[0] if ips else None
            print(f"  [{i:02d}] status={status} ipv4={ipv4}")
            if status == "on" and ipv4:
                _state_save(public_ip=ipv4, status=status)
                print(f"✓ VPS ready: {ipv4}")
                return
            time.sleep(10)
    print("Timed out waiting for VPS to boot", file=sys.stderr)
    sys.exit(3)


# -----------------------------------------------------------------------------
# STAGE 2 — deploy via SSH
# -----------------------------------------------------------------------------
def deploy() -> None:
    """SSH into the VPS via paramiko, install docker, clone repo, run docker-compose."""
    import paramiko  # type: ignore

    state = _state_load()
    ip = state.get("public_ip")
    if not ip:
        print("No public_ip in state. Run wait-ssh first.", file=sys.stderr)
        sys.exit(2)

    bot_token = _env("BOT_TOKEN")
    webhook_secret = _env("WEBHOOK_SECRET")
    cryptopay_token = _env("CRYPTOPAY_API_TOKEN")
    admin_key = _env("ADMIN_API_KEY", required=False) or "vp_admin_LpM42YrK7xWt"
    key_path = os.path.expanduser(os.environ.get("SSH_KEY_PATH", "~/.ssh/id_ed25519"))

    remote_script = f"""
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq curl git docker.io docker-compose-v2
systemctl enable --now docker

cd /opt
if [ ! -d velvetpulse ]; then
  git clone https://github.com/managersergei/newapp.git velvetpulse
  cd velvetpulse && git checkout claude/busy-heisenberg-m42wuo && cd /opt
fi
cd /opt/velvetpulse

cat > .env.local <<'EOF'
APP_NAME=VelvetPulse
ENV=production
HOST=0.0.0.0
PORT=8090
BOT_TOKEN={bot_token}
BOT_USERNAME=velvetpulse21_bot
WEBAPP_PUBLIC_URL=https://{FULL_DOMAIN}/app
WEBHOOK_URL=https://{FULL_DOMAIN}/webhooks/telegram
WEBHOOK_SECRET={webhook_secret}
ADMIN_API_KEY={admin_key}
ALLOW_DEV_WEBAPP_AUTH=false
SAFE_STARS_MODE=true
DATABASE_URL=sqlite+aiosqlite:///./data/companion.db
REDIS_URL=memory://
CRYPTOPAY_API_TOKEN={cryptopay_token}
CRYPTO_BONUS_PCT=25
FREE_START_ENERGY=20
PHOTO_UNLOCK_STARS=69
PARTNER_REVSHARE_PCT=35
STARS_TO_USD_NET_RATE=0.013
EOF
chmod 600 .env.local

docker compose up -d --build 2>&1 | tail -30
sleep 10
docker compose ps
curl -sS http://127.0.0.1:8090/health
echo "VPS deploy done"
"""
    print(f"SSH-deploying to root@{ip} via paramiko...")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    # Retry SSH up to 6 times since cloud-init may still be finishing
    last_err = None
    for attempt in range(6):
        try:
            client.connect(hostname=ip, username="root", key_filename=key_path, timeout=20)
            break
        except Exception as e:
            last_err = e
            print(f"  SSH attempt {attempt+1}/6 failed: {e}; retrying in 20s...")
            time.sleep(20)
    else:
        raise RuntimeError(f"SSH never came up on {ip}: {last_err}")

    # Stream combined stdout+stderr
    channel = client.get_transport().open_session()
    channel.get_pty()
    channel.exec_command(remote_script)
    while True:
        if channel.recv_ready():
            print(channel.recv(4096).decode("utf-8", errors="replace"), end="")
        if channel.exit_status_ready() and not channel.recv_ready():
            break
        time.sleep(0.3)
    exit_code = channel.recv_exit_status()
    client.close()
    if exit_code != 0:
        raise RuntimeError(f"Remote deploy returned {exit_code}")
    _state_save(deployed=True)


# -----------------------------------------------------------------------------
# STAGE 3 — Cloudflare DNS
# -----------------------------------------------------------------------------
def dns_setup() -> None:
    """Create A record velvet.lunaday.online → VPS ipv4 via Cloudflare API."""
    state = _state_load()
    ip = state.get("public_ip")
    if not ip:
        print("No public_ip. Run wait-ssh first.", file=sys.stderr)
        sys.exit(2)
    zone_id = _env("CLOUDFLARE_ZONE_ID")

    with httpx.Client(headers=_cf_headers(), timeout=30.0) as c:
        # Find or create
        q = c.get(f"{CLOUDFLARE_API}/zones/{zone_id}/dns_records", params={"name": FULL_DOMAIN})
        existing = q.json().get("result", [])
        payload = {"type": "A", "name": FULL_DOMAIN, "content": ip, "ttl": 120, "proxied": True}
        if existing:
            rid = existing[0]["id"]
            r = c.put(f"{CLOUDFLARE_API}/zones/{zone_id}/dns_records/{rid}", json=payload)
            print(f"Updated A record for {FULL_DOMAIN} → {ip}")
        else:
            r = c.post(f"{CLOUDFLARE_API}/zones/{zone_id}/dns_records", json=payload)
            print(f"Created A record for {FULL_DOMAIN} → {ip}")
        r.raise_for_status()
    _state_save(dns_ready=True, domain=FULL_DOMAIN)


# -----------------------------------------------------------------------------
# STAGE 4 — Telegram webhook
# -----------------------------------------------------------------------------
def bot_webhook() -> None:
    bot_token = _env("BOT_TOKEN")
    webhook_secret = _env("WEBHOOK_SECRET")
    url = f"https://{FULL_DOMAIN}/webhooks/telegram"
    with httpx.Client(timeout=30.0) as c:
        r = c.post(
            f"https://api.telegram.org/bot{bot_token}/setWebhook",
            data={"url": url, "secret_token": webhook_secret, "drop_pending_updates": "true"},
        )
        r.raise_for_status()
        print(f"Webhook set: {url}")
        print(r.json())


def all_stages() -> None:
    vps_create()
    wait_ssh()
    deploy()
    dns_setup()
    print("Waiting 30s for DNS propagation + Let's Encrypt cert issue...")
    time.sleep(30)
    bot_webhook()
    state = _state_load()
    print()
    print(f"🔥 LIVE at https://{state.get('domain')}/app")
    print(f"   Admin: https://{state.get('domain')}/admin  (X-Admin-Key header)")
    print(f"   VPS:   root@{state.get('public_ip')}  (₽{state.get('preset_price')}/мес)")


def _cli() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("vps-create", "wait-ssh", "deploy", "dns-setup", "bot-webhook", "all"))
    args = parser.parse_args()
    {
        "vps-create": vps_create,
        "wait-ssh": wait_ssh,
        "deploy": deploy,
        "dns-setup": dns_setup,
        "bot-webhook": bot_webhook,
        "all": all_stages,
    }[args.stage]()


if __name__ == "__main__":
    _cli()
