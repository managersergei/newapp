"""Spaceship API — check availability + price of candidate domains, optionally register.

Spaceship API (https://docs.spaceship.dev/) auth:
  - X-API-Key header
  - X-API-Secret header
Both are generated together in Spaceship dashboard → API → Create API key.

ENV variables this script reads (never from CLI args, never committed):
  SPACESHIP_API_KEY      — required
  SPACESHIP_API_SECRET   — required
  SPACESHIP_CONTACT_JSON — required for actual --register (JSON string with registrant/admin/tech contact)

CLI:
  python scripts/register_domain_via_spaceship.py check
  python scripts/register_domain_via_spaceship.py check --domains velvetpulse.app velvetpulse.fun
  python scripts/register_domain_via_spaceship.py register --domain velvetpulse.fun
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional

import httpx

BASE_URL = "https://spaceship.dev/api/v1"

DEFAULT_CANDIDATES = [
    # Prioritized by cost + brand fit
    "velvetpulse.fun",
    "velvetpulse.xyz",
    "velvetpulse.site",
    "velvetpulse.online",
    "velvetpulse.app",
    "velvetpulse.io",
    "velvetpulse.ai",
    "velvetpulseai.com",
    "velvet-pulse.app",
    "velvetnights.app",
    "velvetnights.fun",
    "velvetnights.xyz",
]


def _headers() -> dict:
    api_key = os.environ.get("SPACESHIP_API_KEY", "").strip()
    api_secret = os.environ.get("SPACESHIP_API_SECRET", "").strip()
    if not api_key:
        print("ERROR: SPACESHIP_API_KEY not set in env", file=sys.stderr)
        sys.exit(2)
    headers = {
        "X-API-Key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if api_secret:
        headers["X-API-Secret"] = api_secret
    return headers


def check_domains(domains: List[str]) -> None:
    """GET /domains/registry/domains?name=X → availability + price."""
    headers = _headers()
    with httpx.Client(timeout=15.0, verify=False) as client:
        for d in domains:
            try:
                resp = client.get(
                    f"{BASE_URL}/domains/registry/domains",
                    params={"name": d, "takePremium": "true"},
                    headers=headers,
                )
                if resp.status_code == 401:
                    print(f"  {d}: AUTH FAILED ({resp.status_code}) — нужен SPACESHIP_API_SECRET тоже")
                    return
                if resp.status_code == 404:
                    print(f"  {d}: TLD not supported by Spaceship")
                    continue
                if resp.status_code >= 400:
                    print(f"  {d}: HTTP {resp.status_code} · {resp.text[:140]}")
                    continue
                data = resp.json()
                available = data.get("isAvailable") if isinstance(data, dict) else None
                price = None
                try:
                    pricing = data.get("pricing") or {}
                    price = pricing.get("registration") or pricing.get("price")
                except Exception:
                    pass
                flag = "✓ FREE" if available else ("✗ TAKEN" if available is False else "? UNKNOWN")
                price_str = f" · ${price}/year" if price else ""
                print(f"  {d:36} {flag}{price_str}")
            except Exception as exc:
                print(f"  {d}: ERROR {exc}")


def register_domain(domain: str, years: int = 1) -> None:
    """POST /domains — registers a domain. Requires SPACESHIP_API_SECRET + SPACESHIP_CONTACT_JSON."""
    headers = _headers()
    if "X-API-Secret" not in headers:
        print("ERROR: SPACESHIP_API_SECRET is required for registration", file=sys.stderr)
        sys.exit(2)
    contact_raw = os.environ.get("SPACESHIP_CONTACT_JSON", "").strip()
    if not contact_raw:
        print(
            "ERROR: SPACESHIP_CONTACT_JSON env var is required for registration.\n"
            "Expected JSON:\n"
            '{"firstName":"X","lastName":"Y","email":"a@b.com","phone":"+123456789",'
            '"addressLine1":"Addr","city":"City","state":"State","postalCode":"00000","countryCode":"US","organization":""}',
            file=sys.stderr,
        )
        sys.exit(2)
    try:
        contact = json.loads(contact_raw)
    except json.JSONDecodeError as exc:
        print(f"ERROR: SPACESHIP_CONTACT_JSON parse error: {exc}", file=sys.stderr)
        sys.exit(2)

    payload = {
        "domainName": domain,
        "period": years,
        "autoRenew": False,
        "privacy": True,
        "registrantContact": contact,
        "adminContact": contact,
        "techContact": contact,
        "billingContact": contact,
    }
    with httpx.Client(timeout=30.0, verify=False) as client:
        resp = client.post(f"{BASE_URL}/domains", json=payload, headers=headers)
        if resp.status_code >= 400:
            print(f"Registration failed: HTTP {resp.status_code}\n{resp.text}", file=sys.stderr)
            sys.exit(3)
        data = resp.json()
        print(f"REGISTERED: {domain}")
        print(json.dumps(data, indent=2, ensure_ascii=False))


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Spaceship domain CLI")
    parser.add_argument("action", choices=("check", "register"))
    parser.add_argument("--domains", nargs="+", default=None, help="only for check")
    parser.add_argument("--domain", type=str, default=None, help="for register")
    parser.add_argument("--years", type=int, default=1)
    args = parser.parse_args()

    if args.action == "check":
        domains = args.domains or DEFAULT_CANDIDATES
        print(f"Checking {len(domains)} domains via Spaceship API...")
        check_domains(domains)
    else:
        if not args.domain:
            parser.error("--domain is required for register")
        register_domain(args.domain, years=args.years)


if __name__ == "__main__":
    _cli()
