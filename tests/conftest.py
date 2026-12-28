"""Test bootstrap: isolate storage before any `app` module reads the settings."""
from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

_SESSION_DIR = Path(tempfile.mkdtemp(prefix="connectica-tests-"))
os.environ["DATABASE_PATH"] = str(_SESSION_DIR / "bootstrap.db")
os.environ["STORAGE_DIR"] = str(_SESSION_DIR / "creatives")
os.environ["PUBLIC_BASE_URL"] = "http://127.0.0.1:8099"
os.environ["CONNECTICA_TG_BOT"] = "ConnecticaBot"
os.environ["ADMIN_API_KEY"] = "connectica_admin_secret_change_me"
os.environ["TIMEPAD_API_TOKEN"] = ""
os.environ["KUDAGO_API_ENABLED"] = "false"
os.environ["SCRAPER_PROXY_URL"] = ""
os.environ["VK_ACCESS_TOKEN"] = ""
os.environ["IG_GRAPH_ACCESS_TOKEN"] = ""
os.environ["IG_BUSINESS_ACCOUNT_ID"] = ""
os.environ["IG_GRAPH_API_VERSION"] = ""
os.environ["ENV"] = "development"
os.environ["HARVEST_WINDOW_DAYS"] = "14"
os.environ["HARVEST_INTERVAL_MINUTES"] = "0"
os.environ["HARVEST_CITIES"] = ""
os.environ["JOIN_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["JOIN_COUNTED_PER_ADDRESS"] = "0"
os.environ["TRUST_PROXY_HEADERS"] = "false"
os.environ["START_PARAM_CLICK_ID"] = "false"
os.environ["BOT_CALLBACK_SECRET"] = ""
os.environ["PRIVACY_URL"] = ""
# Autopilot is turned off in tests so background tasks never race with asserts.
os.environ["AUTOPILOT_ENABLED"] = "false"
os.environ["BRAND_TG_BOT_TOKEN"] = ""
os.environ["BRAND_TG_CHANNEL"] = ""
os.environ["OWNER_TG_CHAT_ID"] = ""
os.environ["FARM_WORKER_TOKEN"] = ""

import pytest  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import init_db  # noqa: E402


def run(coro):
    """Run a coroutine to completion from a synchronous test."""
    return asyncio.run(coro)


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """Point the engine at an empty database for a single test."""
    db_path = tmp_path / "connectica_test.db"
    monkeypatch.setattr(settings, "DATABASE_PATH", str(db_path))
    run(init_db())
    return db_path


@pytest.fixture(autouse=True)
def offline_dns(monkeypatch):
    """Source hosts used in tests are fictional: resolve all of them to one public address."""
    from app.collectors import sources

    async def fake_resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(sources, "_resolve_host", fake_resolve)
    sources.robots_gate.clear()


@pytest.fixture()
def client(fresh_db):
    from fastapi.testclient import TestClient

    from app.main import app, counted_joins, join_limiter

    join_limiter.reset()
    counted_joins.reset()
    with TestClient(app) as test_client:
        yield test_client


def as_new_visitor(test_client) -> None:
    """Make the next requests of the test client look like another browser."""
    import secrets

    test_client.cookies.clear()
    test_client.cookies.set("cx_vid", secrets.token_urlsafe(24))
