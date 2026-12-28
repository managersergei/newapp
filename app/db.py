from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

import aiosqlite

from app.config import settings


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA busy_timeout=15000;

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    source TEXT NOT NULL,
    external_id TEXT,
    city TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    venue TEXT,
    starts_at_text TEXT,
    price_text TEXT,
    image_url TEXT,
    event_url TEXT,
    organizer_name TEXT,
    organizer_contact TEXT,
    solo_match_count INTEGER NOT NULL DEFAULT 12,
    poster_path TEXT,
    qr_partner_path TEXT,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS intent_leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    source_url TEXT,
    city TEXT NOT NULL,
    author_handle TEXT NOT NULL,
    author_name TEXT,
    raw_text TEXT NOT NULL,
    matched_event_slug TEXT,
    matched_category TEXT,
    intent_score INTEGER NOT NULL,
    pain_type TEXT NOT NULL,
    draft_public_reply TEXT NOT NULL,
    draft_dm_invite TEXT NOT NULL,
    deep_link_url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS organizer_partners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    city TEXT NOT NULL,
    organizer_name TEXT NOT NULL,
    venue_type TEXT NOT NULL,
    contact_handle TEXT,
    event_slug TEXT,
    qr_poster_path TEXT,
    partner_link TEXT NOT NULL,
    b2b_pitch TEXT NOT NULL,
    est_solo_guests INTEGER NOT NULL DEFAULT 35,
    status TEXT NOT NULL DEFAULT 'new',
    created_at INTEGER NOT NULL,
    UNIQUE(city, organizer_name)
);

CREATE TABLE IF NOT EXISTS bought_account_packs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,
    city TEXT NOT NULL,
    persona_gender TEXT NOT NULL,
    event_slug TEXT,
    profile_bio TEXT NOT NULL,
    opener_script TEXT NOT NULL,
    handoff_script TEXT NOT NULL,
    phash_hex TEXT,
    creative_path TEXT,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS funnel_clicks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_slug TEXT NOT NULL,
    utm_source TEXT NOT NULL,
    gender_choice TEXT,
    goal_choice TEXT,
    redirected_to TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""


EXTRA_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS afisha_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    city TEXT NOT NULL,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run_at INTEGER,
    last_status TEXT,
    last_count INTEGER,
    last_detail TEXT,
    created_at INTEGER NOT NULL,
    UNIQUE(city, kind, target)
);

CREATE TABLE IF NOT EXISTS harvest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    city TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    finished_at INTEGER NOT NULL,
    total_events INTEGER NOT NULL DEFAULT 0,
    used_fallback INTEGER NOT NULL DEFAULT 0,
    report_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS page_view_counts (
    day TEXT NOT NULL,
    event_slug TEXT NOT NULL,
    utm_source TEXT NOT NULL,
    views INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, event_slug, utm_source)
);

CREATE TABLE IF NOT EXISTS room_visitors (
    event_slug TEXT NOT NULL,
    visitor_hash TEXT NOT NULL,
    click_id INTEGER,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (event_slug, visitor_hash)
);

CREATE TABLE IF NOT EXISTS conversions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    click_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(click_id, stage)
);

CREATE TABLE IF NOT EXISTS farm_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pack_id INTEGER,
    channel TEXT NOT NULL,
    action TEXT NOT NULL,
    city TEXT NOT NULL,
    event_slug TEXT,
    persona_gender TEXT,
    profile_hint TEXT,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    picked_by TEXT,
    picked_at INTEGER,
    finished_at INTEGER,
    result_json TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_farm_tasks_status ON farm_tasks(status, created_at);

CREATE TABLE IF NOT EXISTS autopilot_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subsystem TEXT NOT NULL,
    status TEXT NOT NULL,
    city TEXT,
    started_at INTEGER NOT NULL,
    finished_at INTEGER NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_autopilot_runs_subsystem ON autopilot_runs(subsystem, started_at);

CREATE TABLE IF NOT EXISTS autopilot_publications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    status TEXT NOT NULL,
    reference TEXT,
    created_at INTEGER NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


FARM_TASK_STATUSES = ("queued", "in_progress", "done", "failed", "cancelled")
FARM_TASK_ACTIONS = (
    "post_profile_bio",
    "post_story_creative",
    "send_opener",
    "handoff_to_telegram",
    "post_city_comment",
    "post_threads_chain",
)
AUTOPILOT_SUBSYSTEMS = (
    "harvest",
    "intent_radar",
    "creatives",
    "b2b_kits",
    "bought_packs",
    "publisher_tg",
    "notifier",
)

# Columns added after the first release: table -> {column: SQL type}.
EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "events": {
        "starts_at_ts": "INTEGER",
        "ends_at_ts": "INTEGER",
        "fingerprint": "TEXT",
        "status": "TEXT NOT NULL DEFAULT 'active'",
    },
    "organizer_partners": {
        "notes": "TEXT NOT NULL DEFAULT ''",
        "updated_at": "INTEGER",
    },
}

EXTRA_INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_events_city_status ON events(city, status, starts_at_ts);
CREATE INDEX IF NOT EXISTS idx_events_fingerprint ON events(fingerprint);
CREATE INDEX IF NOT EXISTS idx_funnel_clicks_slug ON funnel_clicks(event_slug);
CREATE INDEX IF NOT EXISTS idx_funnel_clicks_source ON funnel_clicks(utm_source);
"""

EVENT_STATUSES = ("active", "review", "hidden")
# Demo rooms the engine itself took off the shelf because the city got real rooms.
# Kept apart from "hidden" so that a room hidden by the operator is never brought back.
STANDBY_STATUS = "standby"
STORED_EVENT_STATUSES = EVENT_STATUSES + (STANDBY_STATUS,)
VENUE_PLACEHOLDER = "Площадка уточняется"
PRICE_PLACEHOLDER = "Цена уточняется"
# Distinct traffic labels counted per day before the rest is filed under one label.
MAX_UTM_LABELS_PER_DAY = 200
OVERFLOW_UTM_LABEL = "other"
PARTNER_STATUSES = ("new", "contacted", "replied", "agreed", "live", "declined")
CONVERSION_STAGES = ("registered", "matched", "attended")
DEMO_EVENT_SOURCE = "curated_demo"
# Rooms without a known start time stay public for this long after creation.
UNDATED_EVENT_TTL_SECONDS = 14 * 86400
# A dated room stays public for this long after its start when no end is known.
DEFAULT_EVENT_DURATION_SECONDS = 4 * 3600


async def _apply_migrations(db: aiosqlite.Connection) -> None:
    await db.executescript(EXTRA_SCHEMA_SQL)
    for table, columns in EXTRA_COLUMNS.items():
        cur = await db.execute(f"PRAGMA table_info({table})")
        existing = {row[1] for row in await cur.fetchall()}
        for column, sql_type in columns.items():
            if column not in existing:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
    await db.executescript(EXTRA_INDEXES_SQL)


async def init_db() -> None:
    db_path = Path(settings.DATABASE_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    Path(settings.STORAGE_DIR).mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(str(db_path), timeout=30) as db:
        await db.executescript(SCHEMA_SQL)
        await _apply_migrations(db)
        await db.commit()


def _int_or_none(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


async def upsert_event(ev: dict[str, Any]) -> dict[str, Any]:
    """Insert a room or refresh the one stored under the same slug.

    On a repeat sighting: details the new version does not know (an empty value
    or a "to be confirmed" placeholder) keep what is stored; fields missing from
    `ev` altogether are left alone; a new start replaces the end and the
    fingerprint together with it; the status and the counter never change here.
    """
    now = int(time.time())

    def update_value(key: str) -> Any:
        return ev.get(key) if key in ev else None

    params = {
        "slug": ev["slug"],
        "source": ev.get("source", "curated"),
        "external_id": ev.get("external_id", ""),
        "city": ev.get("city", settings.CONNECTICA_DEFAULT_CITY),
        "category": ev.get("category", "concert"),
        "title": ev["title"],
        "venue": ev.get("venue", ""),
        "starts_at_text": ev.get("starts_at_text", "В эти выходные"),
        "price_text": ev.get("price_text", "Вход свободный / по билетам"),
        "image_url": ev.get("image_url", ""),
        "event_url": ev.get("event_url", ""),
        "organizer_name": ev.get("organizer_name", ""),
        "organizer_contact": ev.get("organizer_contact", ""),
        "solo_match_count": int(ev.get("solo_match_count", 0)),
        "poster_path": ev.get("poster_path"),
        "qr_partner_path": ev.get("qr_partner_path"),
        "created_at": now,
        "starts_at_ts": _int_or_none(ev.get("starts_at_ts")),
        "ends_at_ts": _int_or_none(ev.get("ends_at_ts")),
        "fingerprint": ev.get("fingerprint"),
        "status": ev.get("status") if ev.get("status") in STORED_EVENT_STATUSES else "active",
        "u_category": update_value("category"),
        "u_venue": update_value("venue"),
        "u_starts_at_text": update_value("starts_at_text"),
        "u_price_text": update_value("price_text"),
        "u_image_url": update_value("image_url"),
        "u_event_url": update_value("event_url"),
        "u_organizer_name": update_value("organizer_name"),
        "u_organizer_contact": update_value("organizer_contact"),
        "venue_placeholder": VENUE_PLACEHOLDER,
        "price_placeholder": PRICE_PLACEHOLDER,
    }
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """
            INSERT INTO events (
                slug, source, external_id, city, category, title, venue,
                starts_at_text, price_text, image_url, event_url,
                organizer_name, organizer_contact, solo_match_count,
                poster_path, qr_partner_path, created_at,
                starts_at_ts, ends_at_ts, fingerprint, status
            ) VALUES (
                :slug, :source, :external_id, :city, :category, :title, :venue,
                :starts_at_text, :price_text, :image_url, :event_url,
                :organizer_name, :organizer_contact, :solo_match_count,
                :poster_path, :qr_partner_path, :created_at,
                :starts_at_ts, :ends_at_ts, :fingerprint, :status
            )
            ON CONFLICT(slug) DO UPDATE SET
                title = excluded.title,
                category = COALESCE(NULLIF(:u_category, ''), events.category),
                venue = CASE WHEN COALESCE(:u_venue, '') IN ('', :venue_placeholder)
                             THEN events.venue ELSE :u_venue END,
                starts_at_text = COALESCE(NULLIF(:u_starts_at_text, ''), events.starts_at_text),
                price_text = CASE WHEN COALESCE(:u_price_text, '') IN ('', :price_placeholder)
                                  THEN events.price_text ELSE :u_price_text END,
                image_url = COALESCE(NULLIF(:u_image_url, ''), events.image_url),
                event_url = COALESCE(NULLIF(:u_event_url, ''), events.event_url),
                organizer_name = COALESCE(NULLIF(:u_organizer_name, ''), events.organizer_name),
                organizer_contact = COALESCE(NULLIF(:u_organizer_contact, ''), events.organizer_contact),
                starts_at_ts = COALESCE(excluded.starts_at_ts, events.starts_at_ts),
                ends_at_ts = CASE WHEN excluded.starts_at_ts IS NOT NULL THEN excluded.ends_at_ts
                                  ELSE COALESCE(excluded.ends_at_ts, events.ends_at_ts) END,
                fingerprint = CASE WHEN excluded.starts_at_ts IS NOT NULL AND excluded.fingerprint IS NOT NULL
                                   THEN excluded.fingerprint
                                   ELSE COALESCE(events.fingerprint, excluded.fingerprint) END,
                poster_path = COALESCE(excluded.poster_path, events.poster_path),
                qr_partner_path = COALESCE(excluded.qr_partner_path, events.qr_partner_path)
            """,
            params,
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM events WHERE slug = ?", (ev["slug"],))
        row = await cur.fetchone()
        return dict(row)


async def list_events(city: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        if city:
            cur = await db.execute(
                "SELECT * FROM events WHERE city = ? ORDER BY id DESC LIMIT ?",
                (city, limit),
            )
        else:
            cur = await db.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in await cur.fetchall()]


async def get_event_by_slug(slug: str) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM events WHERE slug = ?", (slug,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def insert_intent_lead(lead: dict[str, Any]) -> int:
    now = int(time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            """
            INSERT INTO intent_leads (
                platform, source_url, city, author_handle, author_name,
                raw_text, matched_event_slug, matched_category, intent_score,
                pain_type, draft_public_reply, draft_dm_invite, deep_link_url,
                status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead["platform"],
                lead.get("source_url", ""),
                lead.get("city", settings.CONNECTICA_DEFAULT_CITY),
                lead["author_handle"],
                lead.get("author_name", ""),
                lead["raw_text"],
                lead.get("matched_event_slug"),
                lead.get("matched_category", "general"),
                int(lead["intent_score"]),
                lead.get("pain_type", "solo_event_goer"),
                lead["draft_public_reply"],
                lead["draft_dm_invite"],
                lead["deep_link_url"],
                lead.get("status", "new"),
                now,
            ),
        )
        await db.commit()
        return int(cur.lastrowid)


async def list_intent_leads(min_score: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM intent_leads WHERE intent_score >= ? ORDER BY intent_score DESC, id DESC LIMIT ?",
            (min_score, limit),
        )
        return [dict(r) for r in await cur.fetchall()]


async def upsert_organizer_partner(org: dict[str, Any]) -> int:
    now = int(time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            """
            INSERT INTO organizer_partners (
                city, organizer_name, venue_type, contact_handle, event_slug,
                qr_poster_path, partner_link, b2b_pitch, est_solo_guests, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(city, organizer_name) DO UPDATE SET
                contact_handle = COALESCE(excluded.contact_handle, organizer_partners.contact_handle),
                event_slug = COALESCE(excluded.event_slug, organizer_partners.event_slug),
                qr_poster_path = COALESCE(excluded.qr_poster_path, organizer_partners.qr_poster_path),
                partner_link = excluded.partner_link,
                b2b_pitch = excluded.b2b_pitch
            """,
            (
                org["city"],
                org["organizer_name"],
                org.get("venue_type", "event_space"),
                org.get("contact_handle", ""),
                org.get("event_slug"),
                org.get("qr_poster_path"),
                org["partner_link"],
                org["b2b_pitch"],
                int(org.get("est_solo_guests", 35)),
                org.get("status", "new"),
                now,
            ),
        )
        await db.commit()
        # `lastrowid` is 0 when the row already existed and was only refreshed.
        found = await (
            await db.execute(
                "SELECT id FROM organizer_partners WHERE city = ? AND organizer_name = ?",
                (org["city"], org["organizer_name"]),
            )
        ).fetchone()
        return int(found[0]) if found else int(cur.lastrowid or 0)


async def list_organizer_partners(city: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        if city:
            cur = await db.execute(
                "SELECT * FROM organizer_partners WHERE city = ? ORDER BY id DESC LIMIT ?",
                (city, limit),
            )
        else:
            cur = await db.execute("SELECT * FROM organizer_partners ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in await cur.fetchall()]


async def save_bought_account_pack(pack: dict[str, Any]) -> int:
    now = int(time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            """
            INSERT INTO bought_account_packs (
                channel, city, persona_gender, event_slug, profile_bio,
                opener_script, handoff_script, phash_hex, creative_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pack["channel"],
                pack["city"],
                pack["persona_gender"],
                pack.get("event_slug"),
                pack["profile_bio"],
                pack["opener_script"],
                pack["handoff_script"],
                pack.get("phash_hex", ""),
                pack.get("creative_path"),
                now,
            ),
        )
        await db.commit()
        return int(cur.lastrowid)


async def list_bought_account_packs(limit: int = 100) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM bought_account_packs ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in await cur.fetchall()]


async def record_funnel_click(
    event_slug: str,
    utm_source: str,
    gender_choice: str,
    goal_choice: str,
    redirected_to: str,
) -> int:
    now = int(time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            """
            INSERT INTO funnel_clicks (event_slug, utm_source, gender_choice, goal_choice, redirected_to, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (event_slug, utm_source, gender_choice, goal_choice, redirected_to, now),
        )
        await db.execute(
            "UPDATE events SET solo_match_count = solo_match_count + 1 WHERE slug = ?",
            (event_slug,),
        )
        await db.commit()
        return int(cur.lastrowid)


async def get_dashboard_stats() -> dict[str, Any]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        c_ev = await (await db.execute("SELECT COUNT(*) FROM events")).fetchone()
        c_ld = await (await db.execute("SELECT COUNT(*) FROM intent_leads")).fetchone()
        c_hot = await (await db.execute("SELECT COUNT(*) FROM intent_leads WHERE intent_score >= 75")).fetchone()
        c_org = await (await db.execute("SELECT COUNT(*) FROM organizer_partners")).fetchone()
        c_pk = await (await db.execute("SELECT COUNT(*) FROM bought_account_packs")).fetchone()
        c_cl = await (await db.execute("SELECT COUNT(*) FROM funnel_clicks")).fetchone()
        return {
            "events_rooms": int(c_ev[0]),
            "intent_leads_total": int(c_ld[0]),
            "intent_leads_hot": int(c_hot[0]),
            "b2b_organizers": int(c_org[0]),
            "account_packs": int(c_pk[0]),
            "funnel_conversions": int(c_cl[0]),
        }


def _public_events_where() -> str:
    """SQL predicate for rooms that are public and not over yet (bind: now, now, now)."""
    return (
        "status = 'active' AND ("
        "(starts_at_ts IS NULL AND ends_at_ts IS NULL AND created_at >= ? - "
        f"{UNDATED_EVENT_TTL_SECONDS}) "
        f"OR COALESCE(ends_at_ts, starts_at_ts + {DEFAULT_EVENT_DURATION_SECONDS}) >= ? "
        "OR (starts_at_ts IS NULL AND ends_at_ts >= ?))"
    )


def is_event_public(event: dict[str, Any], now_ts: Optional[int] = None) -> bool:
    """Python twin of `_public_events_where` for a single row."""
    now = int(now_ts if now_ts is not None else time.time())
    if (event.get("status") or "active") != "active":
        return False
    starts, ends = event.get("starts_at_ts"), event.get("ends_at_ts")
    if starts is None and ends is None:
        return int(event.get("created_at") or now) >= now - UNDATED_EVENT_TTL_SECONDS
    if ends is not None:
        return int(ends) >= now
    return int(starts) + DEFAULT_EVENT_DURATION_SECONDS >= now


async def list_public_events(
    city: Optional[str] = None, limit: int = 40, now_ts: Optional[int] = None
) -> list[dict[str, Any]]:
    """Active rooms that are not over yet, soonest first (undated rooms last)."""
    now = int(now_ts if now_ts is not None else time.time())
    where = _public_events_where()
    params: list[Any] = [now, now, now]
    if city:
        where += " AND city = ?"
        params.append(city)
    params.append(limit)
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            f"SELECT * FROM events WHERE {where} "
            "ORDER BY (starts_at_ts IS NULL), starts_at_ts ASC, id ASC LIMIT ?",
            params,
        )
        return [dict(r) for r in await cur.fetchall()]


async def count_public_real_events(city: str, now_ts: Optional[int] = None) -> int:
    """Public rooms of a city that come from real sources (demo rooms excluded)."""
    now = int(now_ts if now_ts is not None else time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            f"SELECT COUNT(*) FROM events WHERE {_public_events_where()} AND city = ? AND source != ?",
            (now, now, now, city, DEMO_EVENT_SOURCE),
        )
        row = await cur.fetchone()
        return int(row[0])


async def set_event_status(slug: str, status: str) -> bool:
    if status not in EVENT_STATUSES:
        raise ValueError(f"status must be one of {EVENT_STATUSES}")
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute("UPDATE events SET status = ? WHERE slug = ?", (status, slug))
        await db.commit()
        return cur.rowcount > 0


async def set_demo_events_status(city: str, status: str) -> int:
    """Take the demo rooms of a city off the shelf ("standby") or put them back ("active").

    Only rows the engine itself moved are touched: a demo room hidden by the
    operator stays hidden. "hidden" is accepted as an alias of "standby".
    """
    if status not in STORED_EVENT_STATUSES or status == "review":
        raise ValueError("status must be 'active' or 'standby'")
    target, current = ("active", STANDBY_STATUS) if status == "active" else (STANDBY_STATUS, "active")
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "UPDATE events SET status = ? WHERE city = ? AND source = ? AND status = ?",
            (target, city, DEMO_EVENT_SOURCE, current),
        )
        await db.commit()
        return int(cur.rowcount)


async def list_events_by_fingerprint(fingerprint: str) -> list[dict[str, Any]]:
    """Every room sharing a fingerprint (same city, title and day), oldest first."""
    if not fingerprint:
        return []
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM events WHERE fingerprint = ? ORDER BY id ASC LIMIT 50", (fingerprint,))
        return [dict(r) for r in await cur.fetchall()]


async def find_event_by_fingerprint(fingerprint: str) -> Optional[dict[str, Any]]:
    if not fingerprint:
        return None
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM events WHERE fingerprint = ? ORDER BY id ASC LIMIT 1", (fingerprint,)
        )
        row = await cur.fetchone()
        return dict(row) if row else None


# ----------------------------------------------------------------------------
# Afisha sources and harvest history
# ----------------------------------------------------------------------------

async def add_afisha_source(city: str, kind: str, target: str, label: str = "") -> dict[str, Any]:
    now = int(time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """
            INSERT INTO afisha_sources (city, kind, target, label, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            ON CONFLICT(city, kind, target) DO UPDATE SET
                label = CASE WHEN excluded.label != '' THEN excluded.label ELSE afisha_sources.label END,
                enabled = 1
            """,
            (city, kind, target, label, now),
        )
        await db.commit()
        cur = await db.execute(
            "SELECT * FROM afisha_sources WHERE city = ? AND kind = ? AND target = ?",
            (city, kind, target),
        )
        return dict(await cur.fetchone())


async def list_afisha_sources(city: Optional[str] = None, enabled_only: bool = False) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if city:
        clauses.append("city = ?")
        params.append(city)
    if enabled_only:
        clauses.append("enabled = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(f"SELECT * FROM afisha_sources {where} ORDER BY city, kind, id", params)
        return [dict(r) for r in await cur.fetchall()]


async def get_afisha_source(source_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM afisha_sources WHERE id = ?", (source_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def set_afisha_source_enabled(source_id: int, enabled: bool) -> bool:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "UPDATE afisha_sources SET enabled = ? WHERE id = ?", (1 if enabled else 0, source_id)
        )
        await db.commit()
        return cur.rowcount > 0


async def delete_afisha_source(source_id: int) -> bool:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute("DELETE FROM afisha_sources WHERE id = ?", (source_id,))
        await db.commit()
        return cur.rowcount > 0


async def record_afisha_source_run(source_id: int, status: str, count: int, detail: str) -> None:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        await db.execute(
            "UPDATE afisha_sources SET last_run_at = ?, last_status = ?, last_count = ?, last_detail = ? "
            "WHERE id = ?",
            (int(time.time()), status, int(count), detail[:500], source_id),
        )
        await db.commit()


async def save_harvest_run(
    city: str,
    started_at: int,
    finished_at: int,
    total_events: int,
    used_fallback: bool,
    report: list[dict[str, Any]],
) -> int:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "INSERT INTO harvest_runs (city, started_at, finished_at, total_events, used_fallback, report_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                city,
                int(started_at),
                int(finished_at),
                int(total_events),
                1 if used_fallback else 0,
                json.dumps(report, ensure_ascii=False),
            ),
        )
        # Keep the history bounded.
        await db.execute(
            "DELETE FROM harvest_runs WHERE id NOT IN (SELECT id FROM harvest_runs ORDER BY id DESC LIMIT 500)"
        )
        await db.commit()
        return int(cur.lastrowid)


async def list_harvest_runs(city: Optional[str] = None, limit: int = 20) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        if city:
            cur = await db.execute(
                "SELECT * FROM harvest_runs WHERE city = ? ORDER BY id DESC LIMIT ?", (city, limit)
            )
        else:
            cur = await db.execute("SELECT * FROM harvest_runs ORDER BY id DESC LIMIT ?", (limit,))
        rows = [dict(r) for r in await cur.fetchall()]
    for row in rows:
        row["report"] = json.loads(row.pop("report_json") or "[]")
        row["used_fallback"] = bool(row["used_fallback"])
    return rows


# ----------------------------------------------------------------------------
# Funnel integrity and analytics
# ----------------------------------------------------------------------------

async def record_page_view(event_slug: str, utm_source: str) -> None:
    """Count one prelanding view; stored as daily aggregates, no per-visitor rows."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        # The label comes from the address bar: anyone can invent thousands of them.
        known = await (
            await db.execute(
                "SELECT 1 FROM page_view_counts WHERE day = ? AND utm_source = ? LIMIT 1", (day, utm_source)
            )
        ).fetchone()
        if known is None:
            labels = await (
                await db.execute("SELECT COUNT(DISTINCT utm_source) FROM page_view_counts WHERE day = ?", (day,))
            ).fetchone()
            if int(labels[0]) >= MAX_UTM_LABELS_PER_DAY:
                utm_source = OVERFLOW_UTM_LABEL
        await db.execute(
            """
            INSERT INTO page_view_counts (day, event_slug, utm_source, views) VALUES (?, ?, ?, 1)
            ON CONFLICT(day, event_slug, utm_source) DO UPDATE SET views = views + 1
            """,
            (day, event_slug, utm_source),
        )
        await db.commit()


VISITOR_RETENTION_SECONDS = 90 * 86400


async def record_unique_join(
    event_slug: str,
    visitor_hash: str,
    utm_source: str,
    gender_choice: str,
    goal_choice: str,
    redirected_to: str,
) -> tuple[int, bool]:
    """Record a join once per visitor and room.

    Returns `(click_id, counted)`. A repeat join of the same visitor returns the
    first click id and does not touch the room counter, so the number shown to
    visitors cannot be inflated by pressing the button again.
    """
    now = int(time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute(
            "SELECT click_id FROM room_visitors WHERE event_slug = ? AND visitor_hash = ?",
            (event_slug, visitor_hash),
        )
        known = await cur.fetchone()
        if known is not None:
            await db.rollback()
            return int(known[0] or 0), False
        cur = await db.execute(
            """
            INSERT INTO funnel_clicks (event_slug, utm_source, gender_choice, goal_choice, redirected_to, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (event_slug, utm_source, gender_choice, goal_choice, redirected_to, now),
        )
        click_id = int(cur.lastrowid)
        await db.execute(
            "INSERT INTO room_visitors (event_slug, visitor_hash, click_id, created_at) VALUES (?, ?, ?, ?)",
            (event_slug, visitor_hash, click_id, now),
        )
        await db.execute(
            "UPDATE events SET solo_match_count = solo_match_count + 1 WHERE slug = ?",
            (event_slug,),
        )
        await db.commit()
        return click_id, True


async def set_click_redirect(click_id: int, redirected_to: str) -> None:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        await db.execute("UPDATE funnel_clicks SET redirected_to = ? WHERE id = ?", (redirected_to, click_id))
        await db.commit()


async def purge_expired_visitors(now_ts: Optional[int] = None) -> int:
    """Forget visitor hashes after the retention period."""
    now = int(now_ts if now_ts is not None else time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "DELETE FROM room_visitors WHERE created_at < ?", (now - VISITOR_RETENTION_SECONDS,)
        )
        await db.commit()
        return int(cur.rowcount)


async def get_funnel_click(click_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM funnel_clicks WHERE id = ?", (click_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def record_conversion(click_id: int, stage: str) -> bool:
    """Store a downstream conversion reported by the bot; False when it is a repeat."""
    if stage not in CONVERSION_STAGES:
        raise ValueError(f"stage must be one of {CONVERSION_STAGES}")
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "INSERT OR IGNORE INTO conversions (click_id, stage, created_at) VALUES (?, ?, ?)",
            (int(click_id), stage, int(time.time())),
        )
        await db.commit()
        return cur.rowcount > 0


async def update_organizer_partner(
    partner_id: int, status: Optional[str] = None, notes: Optional[str] = None
) -> Optional[dict[str, Any]]:
    """Move a partner through the outreach pipeline and keep operator notes."""
    if status is not None and status not in PARTNER_STATUSES:
        raise ValueError(f"status must be one of {PARTNER_STATUSES}")
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        if status is not None:
            await db.execute(
                "UPDATE organizer_partners SET status = ?, updated_at = ? WHERE id = ?",
                (status, int(time.time()), partner_id),
            )
        if notes is not None:
            await db.execute(
                "UPDATE organizer_partners SET notes = ?, updated_at = ? WHERE id = ?",
                (notes[:2000], int(time.time()), partner_id),
            )
        await db.commit()
        cur = await db.execute("SELECT * FROM organizer_partners WHERE id = ?", (partner_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def list_events_filtered(
    city: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    now_ts: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Operator view of rooms of any status.

    Rooms that are not over come first, soonest first; undated rooms follow;
    finished rooms close the list, the most recent first. Without that order a
    few weeks of history would push every upcoming room off the first page.
    The "hidden" filter also returns demo rooms on standby.
    """
    now = int(now_ts if now_ts is not None else time.time())
    clauses: list[str] = []
    params: list[Any] = []
    if city:
        clauses.append("city = ?")
        params.append(city)
    if status:
        if status not in EVENT_STATUSES:
            raise ValueError(f"status must be one of {EVENT_STATUSES}")
        if status == "hidden":
            clauses.append("status IN ('hidden', ?)")
            params.append(STANDBY_STATUS)
        else:
            clauses.append("status = ?")
            params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    over = f"(COALESCE(ends_at_ts, starts_at_ts + {DEFAULT_EVENT_DURATION_SECONDS}) < ?)"
    params += [now, now, max(1, int(limit)), max(0, int(offset))]
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            f"SELECT * FROM events {where} "
            f"ORDER BY COALESCE({over}, 0), (starts_at_ts IS NULL), "
            f"CASE WHEN COALESCE({over}, 0) THEN -starts_at_ts ELSE starts_at_ts END, id ASC LIMIT ? OFFSET ?",
            params,
        )
        return [dict(r) for r in await cur.fetchall()]


async def get_growth_stats(now_ts: Optional[int] = None) -> dict[str, Any]:
    """Headline numbers of the control panel."""
    now = int(now_ts if now_ts is not None else time.time())
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:

        async def scalar(sql: str, params: tuple = ()) -> int:
            row = await (await db.execute(sql, params)).fetchone()
            return int(row[0] or 0)

        public_where = _public_events_where()
        rooms_public = await scalar(f"SELECT COUNT(*) FROM events WHERE {public_where}", (now, now, now))
        rooms_real = await scalar(
            f"SELECT COUNT(*) FROM events WHERE {public_where} AND source != ?",
            (now, now, now, DEMO_EVENT_SOURCE),
        )
        views = await scalar("SELECT COALESCE(SUM(views), 0) FROM page_view_counts")
        joins = await scalar("SELECT COUNT(*) FROM funnel_clicks")
        return {
            "rooms_public": rooms_public,
            "rooms_real": rooms_real,
            "rooms_demo": rooms_public - rooms_real,
            "rooms_review": await scalar("SELECT COUNT(*) FROM events WHERE status = 'review'"),
            "sources_enabled": await scalar("SELECT COUNT(*) FROM afisha_sources WHERE enabled = 1"),
            "sources_failing": await scalar(
                "SELECT COUNT(*) FROM afisha_sources WHERE enabled = 1 AND last_status = 'failed'"
            ),
            "b2b_organizers": await scalar("SELECT COUNT(*) FROM organizer_partners"),
            "b2b_live": await scalar("SELECT COUNT(*) FROM organizer_partners WHERE status IN ('agreed', 'live')"),
            "views": views,
            "joins": joins,
            "cr": _rate(joins, views),
            "registered": await scalar(
                "SELECT COUNT(DISTINCT click_id) FROM conversions WHERE stage = 'registered'"
            ),
        }


def _rate(numerator: int, denominator: int) -> Optional[float]:
    return round(numerator / denominator, 4) if denominator else None


# ----------------------------------------------------------------------------
# Autopilot runs and farm task queue
# ----------------------------------------------------------------------------

async def record_autopilot_run(
    subsystem: str,
    status: str,
    started_at: int,
    finished_at: int,
    summary: str,
    detail: dict[str, Any] | None = None,
    city: Optional[str] = None,
) -> int:
    if subsystem not in AUTOPILOT_SUBSYSTEMS:
        raise ValueError(f"subsystem must be one of {AUTOPILOT_SUBSYSTEMS}")
    detail_json = json.dumps(detail or {}, ensure_ascii=False)[:40_000]
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "INSERT INTO autopilot_runs (subsystem, status, city, started_at, finished_at, summary, detail_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (subsystem, status, city, int(started_at), int(finished_at), summary[:500], detail_json),
        )
        # Keep per-subsystem history bounded so a failing run does not fill the disk.
        await db.execute(
            "DELETE FROM autopilot_runs WHERE id NOT IN (SELECT id FROM autopilot_runs ORDER BY id DESC LIMIT 2000)"
        )
        await db.commit()
        return int(cur.lastrowid)


async def list_autopilot_runs(subsystem: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        if subsystem:
            cur = await db.execute(
                "SELECT * FROM autopilot_runs WHERE subsystem = ? ORDER BY id DESC LIMIT ?",
                (subsystem, limit),
            )
        else:
            cur = await db.execute("SELECT * FROM autopilot_runs ORDER BY id DESC LIMIT ?", (limit,))
        rows = [dict(r) for r in await cur.fetchall()]
    for row in rows:
        row["detail"] = json.loads(row.pop("detail_json") or "{}")
    return rows


async def autopilot_last_run(subsystem: str) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM autopilot_runs WHERE subsystem = ? ORDER BY id DESC LIMIT 1",
            (subsystem,),
        )
        row = await cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        data["detail"] = json.loads(data.pop("detail_json") or "{}")
        return data


async def record_autopilot_publication(
    channel: str, kind: str, target: str, status: str, reference: str = "", detail: str = ""
) -> int:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "INSERT INTO autopilot_publications (channel, kind, target, status, reference, created_at, detail)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (channel, kind, target, status, reference, int(time.time()), detail[:500]),
        )
        await db.commit()
        return int(cur.lastrowid)


async def list_autopilot_publications(limit: int = 50) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM autopilot_publications ORDER BY id DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in await cur.fetchall()]


async def enqueue_farm_task(task: dict[str, Any]) -> int:
    if task["action"] not in FARM_TASK_ACTIONS:
        raise ValueError(f"action must be one of {FARM_TASK_ACTIONS}")
    now = int(time.time())
    payload_json = json.dumps(task.get("payload") or {}, ensure_ascii=False)[:40_000]
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            """
            INSERT INTO farm_tasks (
                pack_id, channel, action, city, event_slug, persona_gender,
                profile_hint, payload_json, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?)
            """,
            (
                task.get("pack_id"),
                task["channel"],
                task["action"],
                task.get("city") or settings.CONNECTICA_DEFAULT_CITY,
                task.get("event_slug"),
                task.get("persona_gender"),
                task.get("profile_hint"),
                payload_json,
                now,
            ),
        )
        await db.commit()
        return int(cur.lastrowid)


async def list_farm_tasks(
    status: Optional[str] = None, channel: Optional[str] = None, limit: int = 100
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        if status not in FARM_TASK_STATUSES:
            raise ValueError(f"status must be one of {FARM_TASK_STATUSES}")
        clauses.append("status = ?")
        params.append(status)
    if channel:
        clauses.append("channel = ?")
        params.append(channel)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            f"SELECT * FROM farm_tasks {where} ORDER BY id DESC LIMIT ?", params
        )
        rows = [dict(r) for r in await cur.fetchall()]
    for row in rows:
        row["payload"] = json.loads(row.pop("payload_json") or "{}")
        if row.get("result_json"):
            row["result"] = json.loads(row.pop("result_json") or "{}")
        else:
            row.pop("result_json", None)
            row["result"] = None
    return rows


async def pull_farm_tasks(
    picked_by: str, channel: Optional[str] = None, limit: int = 5
) -> list[dict[str, Any]]:
    """Reserve the oldest `queued` tasks for an external worker, atomically.

    Tasks are moved to `in_progress` and tagged with the worker id. Repeated
    pulls by the same worker always see fresh rows; if the worker dies the
    operator reassigns them from the control panel.
    """
    now = int(time.time())
    reserved: list[int] = []
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("BEGIN IMMEDIATE")
        if channel:
            cur = await db.execute(
                "SELECT id FROM farm_tasks WHERE status = 'queued' AND channel = ? "
                "ORDER BY id ASC LIMIT ?",
                (channel, max(1, min(limit, 50))),
            )
        else:
            cur = await db.execute(
                "SELECT id FROM farm_tasks WHERE status = 'queued' ORDER BY id ASC LIMIT ?",
                (max(1, min(limit, 50)),),
            )
        reserved = [int(row[0]) for row in await cur.fetchall()]
        for task_id in reserved:
            await db.execute(
                "UPDATE farm_tasks SET status = 'in_progress', picked_by = ?, picked_at = ?, "
                "attempts = attempts + 1 WHERE id = ?",
                (picked_by[:80], now, task_id),
            )
        await db.commit()
        if not reserved:
            return []
        placeholders = ",".join(["?"] * len(reserved))
        cur = await db.execute(
            f"SELECT * FROM farm_tasks WHERE id IN ({placeholders}) ORDER BY id ASC",
            reserved,
        )
        rows = [dict(r) for r in await cur.fetchall()]
    for row in rows:
        row["payload"] = json.loads(row.pop("payload_json") or "{}")
        row.pop("result_json", None)
        row["result"] = None
    return rows


async def complete_farm_task(
    task_id: int, status: str, result: dict[str, Any] | None = None, error: str = ""
) -> Optional[dict[str, Any]]:
    if status not in ("done", "failed", "cancelled"):
        raise ValueError("status must be 'done', 'failed' or 'cancelled'")
    now = int(time.time())
    result_json = json.dumps(result or {}, ensure_ascii=False)[:40_000]
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            "UPDATE farm_tasks SET status = ?, finished_at = ?, result_json = ?, last_error = ?"
            " WHERE id = ?",
            (status, now, result_json, error[:500], task_id),
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM farm_tasks WHERE id = ?", (task_id,))
        row = await cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        data["payload"] = json.loads(data.pop("payload_json") or "{}")
        data["result"] = json.loads(data.pop("result_json") or "{}")
        return data


async def farm_queue_stats() -> dict[str, int]:
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        stats: dict[str, int] = {status: 0 for status in FARM_TASK_STATUSES}
        cur = await db.execute("SELECT status, COUNT(*) FROM farm_tasks GROUP BY status")
        for status, count in await cur.fetchall():
            stats[status] = int(count)
        stats["total"] = sum(stats.values())
        return stats


async def reset_stale_farm_tasks(older_than_seconds: int = 1800) -> int:
    """Bring in-progress tasks older than N seconds back to `queued`.

    Workers (anti-detect browsers, scripts) crash; without reclaim a crashed
    pull would leave tasks stuck forever.
    """
    threshold = int(time.time()) - max(60, int(older_than_seconds))
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        cur = await db.execute(
            "UPDATE farm_tasks SET status = 'queued', picked_by = NULL, picked_at = NULL"
            " WHERE status = 'in_progress' AND picked_at IS NOT NULL AND picked_at < ?",
            (threshold,),
        )
        await db.commit()
        return int(cur.rowcount)


async def get_funnel_breakdown(limit: int = 30) -> dict[str, Any]:
    """Views, joins and downstream conversions by traffic source, room and goal."""
    async with aiosqlite.connect(settings.DATABASE_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row

        async def rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
            return [dict(r) for r in await (await db.execute(sql, params)).fetchall()]

        clicks_by_source = await rows(
            "SELECT utm_source, COUNT(*) AS clicks FROM funnel_clicks GROUP BY utm_source"
        )
        views_by_source = await rows(
            "SELECT utm_source, SUM(views) AS views FROM page_view_counts GROUP BY utm_source"
        )
        registered_by_source = await rows(
            "SELECT c.utm_source, COUNT(DISTINCT v.click_id) AS registered FROM conversions v "
            "JOIN funnel_clicks c ON c.id = v.click_id WHERE v.stage = 'registered' GROUP BY c.utm_source"
        )
        clicks_by_event = await rows(
            "SELECT c.event_slug, COALESCE(e.title, c.event_slug) AS title, COUNT(*) AS clicks "
            "FROM funnel_clicks c LEFT JOIN events e ON e.slug = c.event_slug GROUP BY c.event_slug"
        )
        views_by_event = await rows(
            "SELECT p.event_slug, COALESCE(e.title, p.event_slug) AS title, SUM(p.views) AS views "
            "FROM page_view_counts p LEFT JOIN events e ON e.slug = p.event_slug GROUP BY p.event_slug"
        )
        by_goal = await rows(
            "SELECT goal_choice, COUNT(*) AS clicks FROM funnel_clicks "
            "GROUP BY goal_choice ORDER BY clicks DESC, goal_choice ASC"
        )
        by_gender = await rows(
            "SELECT gender_choice, COUNT(*) AS clicks FROM funnel_clicks "
            "GROUP BY gender_choice ORDER BY clicks DESC, gender_choice ASC"
        )
        recent = await rows("SELECT * FROM funnel_clicks ORDER BY id DESC LIMIT ?", (limit,))
        totals_row = await (
            await db.execute(
                "SELECT (SELECT COALESCE(SUM(views), 0) FROM page_view_counts), "
                "(SELECT COUNT(*) FROM funnel_clicks), "
                "(SELECT COUNT(DISTINCT click_id) FROM conversions WHERE stage = 'registered'), "
                "(SELECT COUNT(DISTINCT click_id) FROM conversions WHERE stage = 'matched'), "
                "(SELECT COUNT(DISTINCT click_id) FROM conversions WHERE stage = 'attended')"
            )
        ).fetchone()

    sources: dict[str, dict[str, Any]] = {}
    for row in views_by_source:
        sources.setdefault(row["utm_source"], {})["views"] = int(row["views"] or 0)
    for row in clicks_by_source:
        sources.setdefault(row["utm_source"], {})["clicks"] = int(row["clicks"])
    for row in registered_by_source:
        sources.setdefault(row["utm_source"], {})["registered"] = int(row["registered"])
    by_source = [
        {
            "utm_source": name,
            "views": data.get("views", 0),
            "clicks": data.get("clicks", 0),
            "registered": data.get("registered", 0),
            "cr": _rate(data.get("clicks", 0), data.get("views", 0)),
        }
        for name, data in sources.items()
    ]
    by_source.sort(key=lambda item: (-item["clicks"], -item["views"], item["utm_source"]))

    events: dict[str, dict[str, Any]] = {}
    for row in views_by_event:
        events.setdefault(row["event_slug"], {"title": row["title"]})["views"] = int(row["views"] or 0)
    for row in clicks_by_event:
        entry = events.setdefault(row["event_slug"], {"title": row["title"]})
        entry["clicks"] = int(row["clicks"])
    by_event = [
        {
            "event_slug": slug,
            "title": data["title"],
            "views": data.get("views", 0),
            "clicks": data.get("clicks", 0),
            "cr": _rate(data.get("clicks", 0), data.get("views", 0)),
        }
        for slug, data in events.items()
    ]
    by_event.sort(key=lambda item: (-item["clicks"], -item["views"], item["event_slug"]))

    total_views, total_clicks, total_registered, total_matched, total_attended = (
        int(value) for value in totals_row
    )
    return {
        "totals": {
            "views": total_views,
            "clicks": total_clicks,
            "registered": total_registered,
            "matched": total_matched,
            "attended": total_attended,
            "cr": _rate(total_clicks, total_views),
        },
        "by_source": by_source,
        "by_event": by_event[:limit],
        "by_goal": by_goal,
        "by_gender": by_gender,
        "recent": recent,
    }
