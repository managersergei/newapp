"""
Submit VelvetPulse URLs to Bing + Yandex + Seznam via IndexNow protocol.
No auth required — just a key file served from our domain.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path

import httpx

DOMAIN = "velvetpulse.onrender.com"
HOST = f"https://{DOMAIN}"
URLS = [
    f"{HOST}/",
    f"{HOST}/app",
    f"{HOST}/privacy",
    f"{HOST}/terms",
    f"{HOST}/2257",
]
KEY_FILE = Path("app/static/indexnow_key.txt")


def main() -> None:
    # Reuse key if it exists so the .txt file keeps matching
    if KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    else:
        key = secrets.token_hex(16)
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_text(key)
        print(f"generated new IndexNow key → {KEY_FILE}")

    payload = {
        "host": DOMAIN,
        "key": key,
        "keyLocation": f"{HOST}/{KEY_FILE.name}",
        "urlList": URLS,
    }

    with httpx.Client(timeout=30.0) as c:
        r = c.post("https://api.indexnow.org/IndexNow", json=payload,
                   headers={"Content-Type": "application/json; charset=utf-8"})
        print(f"IndexNow (Bing+Yandex+Seznam): HTTP {r.status_code}")
        print(f"body: {r.text[:300]}")


if __name__ == "__main__":
    main()
