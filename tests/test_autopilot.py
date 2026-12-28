"""Autopilot, farm task queue and SEO endpoints."""
from __future__ import annotations

import time

import pytest

from app.autopilot import AutopilotConfig, run_once
from app.autopilot.account_farm import (
    enqueue_tasks_for_pack,
    enqueue_tasks_for_packs,
)
from app.autopilot.notifier import send_daily_owner_digest
from app.autopilot.publisher_tg import publish_weekly_digest
from app.autopilot.scheduler import autopilot_status
from app.config import settings
from app.db import (
    AUTOPILOT_SUBSYSTEMS,
    FARM_TASK_STATUSES,
    autopilot_last_run,
    complete_farm_task,
    farm_queue_stats,
    list_autopilot_publications,
    list_autopilot_runs,
    list_farm_tasks,
    pull_farm_tasks,
)
from app.funnels.bought_accounts_packs import generate_bought_account_traffic_packs
from tests.conftest import run


def _run_configs() -> AutopilotConfig:
    return AutopilotConfig(cities=["msk"])


def _seed(client, city="msk"):
    response = client.post("/api/events/harvest", json={"city": city, "allow_network": False})
    assert response.status_code == 200
    return response.json()["events"]


# ----------------------------------------------------------------------------
# Scheduler: run_once produces a persisted run record per subsystem.
# ----------------------------------------------------------------------------

@pytest.mark.parametrize(
    "subsystem",
    ["harvest", "intent_radar", "creatives", "b2b_kits", "bought_packs", "publisher_tg", "notifier"],
)
def test_run_once_persists_an_autopilot_run_record(fresh_db, subsystem):
    before = run(list_autopilot_runs(subsystem=subsystem))
    result = run(run_once(subsystem, _run_configs()))
    assert result["status"] in ("ok", "failed")
    after = run(list_autopilot_runs(subsystem=subsystem))
    assert len(after) == len(before) + 1
    last = run(autopilot_last_run(subsystem))
    assert last is not None
    assert last["subsystem"] == subsystem
    assert last["summary"]


def test_run_once_rejects_unknown_subsystem(fresh_db):
    with pytest.raises(ValueError):
        run(run_once("nonsense", _run_configs()))


def test_autopilot_status_lists_every_subsystem(fresh_db):
    snapshot = run(autopilot_status(_run_configs()))
    subsystems = {entry["subsystem"] for entry in snapshot["subsystems"]}
    assert subsystems == set(AUTOPILOT_SUBSYSTEMS)
    assert snapshot["farm_queue"]["total"] == 0


# ----------------------------------------------------------------------------
# Farm task queue
# ----------------------------------------------------------------------------

def test_packs_fan_out_into_farm_tasks(fresh_db):
    async def _pipeline():
        packs = await generate_bought_account_traffic_packs("msk", count=4)
        created = await enqueue_tasks_for_packs(packs)
        return packs, created

    packs, created = run(_pipeline())
    assert packs and created > 0
    tasks = run(list_farm_tasks(limit=200))
    # Each pack produces at least two tasks (bio/opener/handoff) — most four.
    assert len(tasks) == created
    channels = {task["channel"] for task in tasks}
    expected_channels = {pack["channel"] for pack in packs}
    assert channels == expected_channels
    # Every task carries a self-contained payload: creative url, text, bot handle.
    for task in tasks:
        payload = task["payload"]
        assert payload["bot_handle"]
        assert payload.get("creative_url")
        assert task["status"] == "queued"


def test_farm_pull_moves_tasks_in_progress_atomically(fresh_db):
    async def _pipeline():
        packs = await generate_bought_account_traffic_packs("msk", count=2)
        await enqueue_tasks_for_packs(packs)
        pulled = await pull_farm_tasks("worker-A", limit=3)
        return pulled

    pulled = run(_pipeline())
    assert pulled
    stats = run(farm_queue_stats())
    assert stats["in_progress"] == len(pulled)
    # A second worker pulling at the same time sees different rows.
    other = run(pull_farm_tasks("worker-B", limit=10))
    ids_a = {task["id"] for task in pulled}
    ids_b = {task["id"] for task in other}
    assert ids_a.isdisjoint(ids_b)


def test_farm_complete_finalises_and_echoes_result(fresh_db):
    async def _pipeline():
        packs = await generate_bought_account_traffic_packs("msk", count=1)
        await enqueue_tasks_for_packs(packs)
        pulled = await pull_farm_tasks("worker-X", limit=1)
        return pulled[0]

    task = run(_pipeline())
    finalised = run(complete_farm_task(task["id"], "done", {"posted_at": 123}))
    assert finalised["status"] == "done"
    assert finalised["result"] == {"posted_at": 123}
    assert finalised["finished_at"] >= task["created_at"]


# ----------------------------------------------------------------------------
# Publisher dry-run behaviour
# ----------------------------------------------------------------------------

def test_publisher_runs_dry_without_tokens(client):
    _seed(client)
    outcome = run(publish_weekly_digest())
    assert "dry-run" in outcome["summary"] or "пропущено" in outcome["summary"]
    # The dry-run was recorded in autopilot_publications for the audit trail
    # only if there were real rooms to publish; otherwise it is skipped.
    pubs = run(list_autopilot_publications())
    statuses = {pub["status"] for pub in pubs}
    assert statuses <= {"dry_run", "skipped"}


def test_notifier_runs_dry_without_owner_chat(client):
    _seed(client)
    outcome = run(send_daily_owner_digest())
    assert outcome["status"] == "dry_run"
    assert "утренний дайджест" in outcome["text"]


# ----------------------------------------------------------------------------
# Autopilot HTTP API
# ----------------------------------------------------------------------------

def test_api_autopilot_status_and_trigger(client):
    _seed(client)
    status = client.get("/api/autopilot/status").json()
    assert {entry["subsystem"] for entry in status["subsystems"]} == set(AUTOPILOT_SUBSYSTEMS)
    trigger = client.post("/api/autopilot/trigger", json={"subsystem": "harvest"})
    assert trigger.status_code == 200
    body = trigger.json()
    assert body["subsystem"] == "harvest"
    assert body["status"] == "ok"
    runs = client.get("/api/autopilot/runs", params={"subsystem": "harvest"}).json()
    assert runs["count"] >= 1
    assert runs["runs"][0]["subsystem"] == "harvest"


def test_api_autopilot_trigger_rejects_unknown_subsystem(client):
    assert client.post("/api/autopilot/trigger", json={"subsystem": "ghost"}).status_code == 422


def test_api_autopilot_meta_announces_autopilot(client):
    meta = client.get("/api/meta").json()
    # The autopilot block was wired into /api/meta in the next iteration.
    assert "intent_radar" in meta
    assert "bought_packs" in meta


# ----------------------------------------------------------------------------
# Farm HTTP endpoints (worker-scoped token)
# ----------------------------------------------------------------------------

def test_farm_pull_needs_worker_token(client, monkeypatch):
    _seed(client)
    client.post("/api/autopilot/trigger", json={"subsystem": "bought_packs"})
    resp = client.post("/api/farm/pull", json={"picked_by": "w1", "limit": 3})
    assert resp.status_code == 503  # token not configured -> queue is read-only
    monkeypatch.setattr(settings, "FARM_WORKER_TOKEN", "workme-123")
    bad = client.post("/api/farm/pull", json={"picked_by": "w1", "limit": 3},
                      headers={"X-Farm-Token": "wrong"})
    assert bad.status_code == 401
    good = client.post("/api/farm/pull", json={"picked_by": "w1", "limit": 3},
                       headers={"X-Farm-Token": "workme-123"})
    assert good.status_code == 200
    data = good.json()
    assert data["count"] >= 1
    task_id = data["tasks"][0]["id"]
    done = client.post(
        f"/api/farm/tasks/{task_id}/done",
        json={"status": "done", "result": {"posted_at": 1}},
        headers={"X-Farm-Token": "workme-123"},
    )
    assert done.status_code == 200
    assert done.json()["task"]["status"] == "done"


def test_api_farm_tasks_lists_queue_with_stats(client, monkeypatch):
    _seed(client)
    client.post("/api/autopilot/trigger", json={"subsystem": "bought_packs"})
    listing = client.get("/api/farm/tasks").json()
    assert listing["count"] >= 1
    assert set(listing["stats"].keys()) >= set(FARM_TASK_STATUSES)
    assert listing["actions"]


# ----------------------------------------------------------------------------
# SEO: sitemap + city feed
# ----------------------------------------------------------------------------

def test_sitemap_lists_every_public_city_and_room(client):
    _seed(client)
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert "application/xml" in response.headers.get("content-type", "")
    body = response.text
    for code in ("msk", "spb", "ala", "kzn", "ekb"):
        assert f"/c/{code}" in body
    # At least one room url from the Moscow seed must be present.
    assert "/e/msk-" in body


def test_city_rss_feed_renders_rss_2_0(client):
    _seed(client)
    response = client.get("/c/msk/feed.rss")
    assert response.status_code == 200
    assert "rss+xml" in response.headers.get("content-type", "")
    body = response.text
    assert "<rss version=\"2.0\">" in body
    assert "Connectica" in body
    assert "<item>" in body


def test_rss_404_on_unknown_city(client):
    assert client.get("/c/zzz/feed.rss").status_code == 404


def test_robots_txt_advertises_sitemap(client):
    body = client.get("/robots.txt").text
    assert "Sitemap: " in body
    assert "/sitemap.xml" in body
