"""Connectica Growth OS: event-room prelanding, REST API and the control panel."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.collectors import sources as source_kit
from app.collectors.afisha_harvester import (
    DEMO_SOURCE,
    HARVEST_LIMIT_MAX,
    HARVEST_WINDOW_DAYS,
    SOURCE_LABELS,
    add_manual_event_with_outcome,
    harvest_cities,
    harvest_city_events_with_report,
    import_events_csv,
    live_sources_status,
    preview_source,
)
from app.autopilot import AutopilotScheduler, build_default_config, run_once
from app.autopilot.account_farm import (
    complete_task as farm_complete_task,
    enqueue_tasks_for_pack as farm_enqueue_for_pack,
    list_tasks as farm_list_tasks,
    pull_farm_tasks,
    queue_stats as farm_queue_stats_view,
)
from app.autopilot.scheduler import autopilot_status
from app.collectors.intent_radar import (
    INTENT_HOT_THRESHOLD,
    INTENT_LEAD_MIN_SCORE,
    classify_batch,
    process_raw_social_signals,
    recent_leads_view,
    scan_sources,
    score_companion_intent,
)
from app.collectors.organizer_b2b import generate_b2b_organizer_kits
from app.common import (
    CATEGORIES,
    CATEGORY_LABELS,
    CITIES,
    bot_deep_link,
    bot_username,
    bot_web_link,
    build_start_param,
    normalize_city,
    public_base_url,
    room_url,
    sanitize_token,
    storage_dir,
    storage_url,
)
from app.config import settings
from app.db import (
    AUTOPILOT_SUBSYSTEMS,
    CONVERSION_STAGES,
    EVENT_STATUSES,
    FARM_TASK_ACTIONS,
    FARM_TASK_STATUSES,
    PARTNER_STATUSES,
    add_afisha_source,
    delete_afisha_source,
    get_afisha_source,
    get_dashboard_stats,
    get_event_by_slug,
    get_funnel_breakdown,
    get_funnel_click,
    get_growth_stats,
    init_db,
    is_event_public,
    list_afisha_sources,
    list_events_filtered,
    list_harvest_runs,
    list_organizer_partners,
    list_public_events,
    purge_expired_visitors,
    record_conversion,
    record_page_view,
    record_unique_join,
    set_afisha_source_enabled,
    set_click_redirect,
    set_event_status,
    update_organizer_partner,
)
from app.funnels.bought_accounts_packs import (
    CHANNELS as BOUGHT_PACK_CHANNELS,
    CHANNEL_LABELS as BOUGHT_PACK_CHANNEL_LABELS,
    generate_bought_account_traffic_packs,
)
from app.funnels.content_kit import build_channel_digest, build_partner_post
from app.funnels.creative_studio import (
    THEMES,
    ensure_room_og_image,
    generate_weekend_digest_stories,
    list_rendered_stories,
)
from app.db import list_autopilot_publications, list_autopilot_runs, list_bought_account_packs
from app.seo import build_city_rss, build_sitemap_xml
from app.landing import (
    GENDER_CHOICES,
    GOAL_CHOICES,
    counter_text,
    render_city_page,
    render_event_page,
    render_not_found,
    render_room_closed,
)
from app.rendering import has_cyrillic_font


logger = logging.getLogger("connectica.app")

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_ADMIN_KEY = "connectica_admin_secret_change_me"
VALID_GENDERS = {code for code, _ in GENDER_CHOICES}
VALID_GOALS = {code for code, _, _ in GOAL_CHOICES}
VISITOR_COOKIE = "cx_vid"
VISITOR_COOKIE_MAX_AGE = 180 * 86400
_VISITOR_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_BOT_UA_RE = re.compile(r"bot\b|crawl|spider|preview|facebookexternalhit|slurp|monitor|curl/|python-|httpx", re.I)
# Used only for visitors without a cookie; regenerated on restart so the hashes are not linkable.
_FALLBACK_SALT = secrets.token_hex(16)
PUBLIC_CSP = (
    "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'self' https://t.me"
)

_harvest_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def admin_auth_enabled() -> bool:
    key = (settings.ADMIN_API_KEY or "").strip()
    return bool(key) and key != DEFAULT_ADMIN_KEY


def is_production() -> bool:
    return (settings.ENV or "").strip().lower() in ("production", "prod")


class RateLimiter:
    """Sliding one-minute window per key, kept in memory."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}

    def reset(self) -> None:
        self._hits.clear()

    def allow(self, key: str, per_minute: int, now: Optional[float] = None) -> bool:
        if per_minute <= 0:
            return True
        now = now if now is not None else time.monotonic()
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] > 60.0:
            hits.popleft()
        if len(hits) >= per_minute:
            return False
        hits.append(now)
        if len(self._hits) > 20_000:
            for stale in [k for k, v in self._hits.items() if not v or now - v[-1] > 60.0]:
                del self._hits[stale]
        return True


join_limiter = RateLimiter()


class CountedJoinCap:
    """How many joins from one address may raise the public counter of one room per day.

    The visitor cookie is issued to anyone who opens the page, so on its own it
    cannot stop a script from inflating "already N people". Joins over the cap
    still lead to the bot; they are just not counted.
    """

    WINDOW_SECONDS = 86400.0

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], tuple[float, int]] = {}

    def reset(self) -> None:
        self._seen.clear()

    def has_room(self, slug: str, address: str, cap: int, now: Optional[float] = None) -> bool:
        if cap <= 0:
            return True
        now = now if now is not None else time.monotonic()
        started, count = self._seen.get((slug, address), (now, 0))
        if now - started > self.WINDOW_SECONDS:
            return True
        return count < cap

    def add(self, slug: str, address: str, now: Optional[float] = None) -> None:
        now = now if now is not None else time.monotonic()
        started, count = self._seen.get((slug, address), (now, 0))
        if now - started > self.WINDOW_SECONDS:
            started, count = now, 0
        self._seen[(slug, address)] = (started, count + 1)
        if len(self._seen) > 50_000:
            for key in [k for k, (ts, _) in self._seen.items() if now - ts > self.WINDOW_SECONDS]:
                del self._seen[key]


counted_joins = CountedJoinCap()
JOIN_BODY_MAX_BYTES = 8192


async def run_harvest(city: str, limit: int = 30, allow_network: bool = True) -> dict[str, Any]:
    """One harvest per city at a time, whether started by an operator or the schedule."""
    async with _harvest_locks[city]:
        return await harvest_city_events_with_report(city, limit=limit, allow_network=allow_network)


async def _harvest_schedule(interval_minutes: int) -> None:
    await asyncio.sleep(5)
    while True:
        for city in harvest_cities():
            try:
                result = await run_harvest(city, limit=HARVEST_LIMIT_MAX)
                logger.info(
                    "Scheduled harvest %s: %s rooms, fallback=%s", city, len(result["events"]), result["used_fallback"]
                )
            except Exception:  # noqa: BLE001 - the schedule must survive any single failure
                logger.exception("Scheduled harvest failed for %s", city)
        await asyncio.sleep(max(5, interval_minutes) * 60)


HOUSEKEEPING_INTERVAL_SECONDS = 6 * 3600


async def _housekeeping() -> None:
    """Retention runs on its own clock: it must not depend on the harvest schedule being enabled."""
    while True:
        try:
            removed = await purge_expired_visitors()
            if removed:
                logger.info("Retention cleanup removed %s expired visitor records", removed)
        except Exception:  # noqa: BLE001 - cleanup is retried on the next round
            logger.exception("Visitor retention cleanup failed")
        await asyncio.sleep(HOUSEKEEPING_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    if not admin_auth_enabled():
        if is_production():
            logger.error(
                "ADMIN_API_KEY is empty or default while ENV=production: the control panel API is locked "
                "until a private key is set."
            )
        else:
            logger.warning(
                "ADMIN_API_KEY is empty or default: the control panel API is open. "
                "Set a private key before exposing the server."
            )
    background = [asyncio.create_task(_housekeeping())]
    if settings.HARVEST_INTERVAL_MINUTES > 0:
        background.append(asyncio.create_task(_harvest_schedule(settings.HARVEST_INTERVAL_MINUTES)))
    autopilot: Optional[AutopilotScheduler] = None
    if getattr(settings, "AUTOPILOT_ENABLED", True):
        autopilot = AutopilotScheduler()
        autopilot.start()
    try:
        yield
    finally:
        if autopilot is not None:
            await autopilot.stop()
        for task in background:
            task.cancel()
        for task in background:
            with suppress(asyncio.CancelledError):
                await task


# Interactive API docs describe the admin API: they are served only on an open local setup.
_DOCS_ENABLED = not is_production() and not admin_auth_enabled()
app = FastAPI(
    title="Connectica Growth OS",
    version="2.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _DOCS_ENABLED else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _DOCS_ENABLED else None,
)
app.mount("/creatives_static", StaticFiles(directory=str(storage_dir())), name="creatives_static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    path = request.url.path
    if path == "/" or path.startswith("/api/"):
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cache-Control", "no-store")
    if path == "/" or path.startswith(("/e/", "/c/")):
        response.headers.setdefault("Content-Security-Policy", PUBLIC_CSP)
    return response


async def require_admin(x_admin_key: Optional[str] = Header(default=None)) -> None:
    """Protect the control panel API.

    Development: open until a private ADMIN_API_KEY is configured.
    Production: locked until a private ADMIN_API_KEY is configured.
    """
    if not admin_auth_enabled():
        if is_production():
            raise HTTPException(
                status_code=503,
                detail="ADMIN_API_KEY is not configured: set a private key to use the control panel",
            )
        return
    expected = settings.ADMIN_API_KEY.strip().encode("utf-8")
    provided = (x_admin_key or "").encode("utf-8")
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Admin key required (X-Admin-Key header)")


def _city_or_400(city: Optional[str]) -> str:
    try:
        return normalize_city(city)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


_SERVER_PATH_FIELDS = frozenset({"path", "poster_path", "qr_partner_path", "qr_poster_path"})


def _without_server_paths(row: dict[str, Any]) -> dict[str, Any]:
    """API answers carry public URLs only: where files sit on the server is nobody's business."""
    return {key: value for key, value in row.items() if key not in _SERVER_PATH_FIELDS}


def _event_view(event: dict[str, Any]) -> dict[str, Any]:
    source = str(event.get("source") or "")
    return {
        **_without_server_paths(event),
        "category_label": CATEGORY_LABELS.get(str(event.get("category") or ""), "Ивент"),
        "source_label": SOURCE_LABELS.get(source, source),
        "is_demo": source == DEMO_SOURCE,
        "is_public": is_event_public(event),
        "room_url": room_url(event["slug"], "direct"),
        "room_path": f"/e/{event['slug']}",
        "counter_text": counter_text(event.get("solo_match_count") or 0),
        "qr_poster_url": storage_url(event.get("qr_partner_path")),
    }


def _partner_view(partner: dict[str, Any]) -> dict[str, Any]:
    return {**_without_server_paths(partner), "poster_url": storage_url(partner.get("qr_poster_path"))}


def _source_view(row: dict[str, Any]) -> dict[str, Any]:
    kind = row["kind"]
    return {
        **row,
        "enabled": bool(row["enabled"]),
        "kind_label": source_kit.SOURCE_KINDS.get(kind, {}).get("label", kind),
        "city_name": CITIES.get(row["city"], {}).get("name", row["city"]),
        "missing_requirement": source_kit.source_requirement_missing(kind),
    }


def _report_view(report: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {**item, "source_label": SOURCE_LABELS.get(item["source"], item["source"])} for item in report
    ]


def client_ip(request: Request) -> str:
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            # The last entry is the one our own reverse proxy appended; anything
            # to the left of it was sent by the client and can be made up.
            return forwarded.split(",")[-1].strip()[:64]
    return request.client.host if request.client else "unknown"


def _visitor_token(request: Request) -> str:
    token = request.cookies.get(VISITOR_COOKIE, "")
    return token if _VISITOR_TOKEN_RE.match(token) else ""


def _visitor_hash(request: Request, slug: str) -> str:
    """Opaque per-room visitor key: the cookie token, or a restart-scoped hash of the address."""
    token = _visitor_token(request)
    if token:
        material = f"cookie|{token}"
    else:
        material = f"fallback|{_FALLBACK_SALT}|{client_ip(request)}"
    return hashlib.sha256(f"{slug}|{material}".encode("utf-8")).hexdigest()


def _set_visitor_cookie(response: HTMLResponse) -> None:
    response.set_cookie(
        VISITOR_COOKIE,
        secrets.token_urlsafe(24),
        max_age=VISITOR_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=public_base_url().startswith("https://"),
        path="/",
    )


# ----------------------------------------------------------------------------
# Public pages
# ----------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
async def control_panel() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt() -> PlainTextResponse:
    base = public_base_url().rstrip("/")
    return PlainTextResponse(
        "User-agent: *\n"
        "Disallow: /api/\n"
        "Disallow: /creatives_static/\n"
        "Allow: /\n"
        "Allow: /e/\n"
        "Allow: /c/\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml() -> PlainTextResponse:
    body = await build_sitemap_xml()
    return PlainTextResponse(
        body, media_type="application/xml",
        headers={"Cache-Control": "public, max-age=600"},
    )


@app.get("/c/{city}/feed.rss", include_in_schema=False)
async def city_feed_rss(city: str) -> PlainTextResponse:
    try:
        code = normalize_city(city)
    except ValueError:
        raise HTTPException(status_code=404, detail="Unknown city")
    body = await build_city_rss(code)
    return PlainTextResponse(
        body, media_type="application/rss+xml; charset=utf-8",
        headers={"Cache-Control": "public, max-age=300"},
    )


@app.get("/e/{slug}", response_class=HTMLResponse)
async def event_room(slug: str, request: Request, utm: str = Query(default="direct")) -> HTMLResponse:
    event = await get_event_by_slug(slug)
    if not event or event.get("status") != "active":
        return HTMLResponse(render_not_found(), status_code=404)
    if not is_event_public(event):
        return HTMLResponse(render_room_closed(event), status_code=410)
    response = HTMLResponse(render_event_page(event, utm))
    if not _BOT_UA_RE.search(request.headers.get("user-agent", "")):
        await record_page_view(slug, sanitize_token(utm))
    if not _visitor_token(request):
        _set_visitor_cookie(response)
    return response


@app.get("/e/{slug}/og.png", include_in_schema=False)
async def event_room_preview(slug: str) -> FileResponse:
    event = await get_event_by_slug(slug)
    if not event or event.get("status") != "active":
        raise HTTPException(status_code=404, detail="Event room not found")
    path = await ensure_room_og_image(event)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "public, max-age=600"})


async def _read_limited_body(request: Request, limit: int = JOIN_BODY_MAX_BYTES) -> bytes:
    """Body of a public request; anything larger than a filled-in form is refused."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail="Request body is too large")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail="Request body is too large")
        chunks.append(chunk)
    return b"".join(chunks)


async def _read_join_payload(request: Request) -> dict[str, Any]:
    body = await _read_limited_body(request)
    if "application/json" in request.headers.get("content-type", ""):
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            raise HTTPException(status_code=422, detail="Malformed JSON body") from exc
        if not isinstance(data, dict):
            raise HTTPException(status_code=422, detail="JSON object expected")
        return data
    try:
        fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=20)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Malformed form body") from exc
    return {key: values[0] for key, values in fields.items() if values}


@app.post("/e/{slug}/join")
async def join_event_room(slug: str, request: Request, utm: Optional[str] = Query(default=None)):
    """Record the conversion once per visitor and send them to the Telegram bot room."""
    if not join_limiter.allow(client_ip(request), settings.JOIN_RATE_LIMIT_PER_MINUTE):
        raise HTTPException(status_code=429, detail="Too many join attempts, retry in a minute")
    event = await get_event_by_slug(slug)
    if not event or event.get("status") != "active":
        raise HTTPException(status_code=404, detail="Event room not found")
    if not is_event_public(event):
        raise HTTPException(status_code=410, detail="The event is over, the room is closed")
    payload = await _read_join_payload(request)
    gender = str(payload.get("gender") or "").strip().lower()
    goal = str(payload.get("goal") or "").strip().lower()
    if gender not in VALID_GENDERS:
        raise HTTPException(status_code=422, detail=f"gender must be one of {sorted(VALID_GENDERS)}")
    if goal not in VALID_GOALS:
        raise HTTPException(status_code=422, detail=f"goal must be one of {sorted(VALID_GOALS)}")
    utm_source = sanitize_token(str(payload.get("utm") or utm or ""))
    start_param = build_start_param(slug, gender, goal)
    redirect_url = bot_web_link(start_param)
    address = client_ip(request)
    click_id, counted = 0, False
    if counted_joins.has_room(slug, address, settings.JOIN_COUNTED_PER_ADDRESS):
        click_id, counted = await record_unique_join(
            slug, _visitor_hash(request, slug), utm_source, gender, goal, redirect_url
        )
        if counted:
            counted_joins.add(slug, address)
    if settings.START_PARAM_CLICK_ID and click_id:
        # Lets the bot report registrations back for end-to-end attribution.
        try:
            start_param = build_start_param(slug, gender, goal, f"c{click_id}")
        except ValueError:
            logger.warning("Start parameter with click id is too long for %s", slug)
        else:
            redirect_url = bot_web_link(start_param)
            if counted:
                await set_click_redirect(click_id, redirect_url)
    wants_json = "application/json" in request.headers.get("accept", "") or "application/json" in (
        request.headers.get("content-type", "")
    )
    if not wants_json:
        return RedirectResponse(redirect_url, status_code=303)
    solo_count = int(event.get("solo_match_count") or 0) + (1 if counted else 0)
    return JSONResponse(
        {
            "ok": True,
            "click_id": click_id,
            "counted": counted,
            "event_slug": slug,
            "utm_source": utm_source,
            "start_param": start_param,
            "redirect_url": redirect_url,
            "tg_deep_link": bot_deep_link(start_param),
            "solo_match_count": solo_count,
            "counter_text": counter_text(solo_count),
        }
    )


@app.get("/c/{city}", response_class=HTMLResponse)
async def city_rooms(city: str, utm: str = Query(default="direct")) -> HTMLResponse:
    try:
        code = normalize_city(city)
    except ValueError:
        return HTMLResponse(render_not_found(), status_code=404)
    events = await list_public_events(city=code, limit=60)
    return HTMLResponse(render_city_page(code, events, utm))


# ----------------------------------------------------------------------------
# Bot callback: downstream conversions
# ----------------------------------------------------------------------------

class ConversionReport(BaseModel):
    click_id: int = Field(ge=1)
    stage: str = "registered"


@app.post("/api/conversions")
async def api_conversions(payload: ConversionReport, x_bot_secret: Optional[str] = Header(default=None)) -> dict[str, Any]:
    """The Telegram bot reports that a click turned into a registration, a match or a visit."""
    secret = (settings.BOT_CALLBACK_SECRET or "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="BOT_CALLBACK_SECRET is not configured")
    if not hmac.compare_digest((x_bot_secret or "").encode("utf-8"), secret.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Bot secret required (X-Bot-Secret header)")
    if payload.stage not in CONVERSION_STAGES:
        raise HTTPException(status_code=422, detail=f"stage must be one of {list(CONVERSION_STAGES)}")
    if not await get_funnel_click(payload.click_id):
        raise HTTPException(status_code=404, detail="Unknown click_id")
    recorded = await record_conversion(payload.click_id, payload.stage)
    return {"ok": True, "recorded": recorded}


# ----------------------------------------------------------------------------
# Control panel API
# ----------------------------------------------------------------------------

class HarvestRequest(BaseModel):
    city: Optional[str] = None
    limit: int = Field(default=30, ge=1, le=HARVEST_LIMIT_MAX)
    allow_network: bool = True


class OrganizerKitsRequest(BaseModel):
    city: Optional[str] = None
    limit: int = Field(default=6, ge=1, le=30)


class CreativesRequest(BaseModel):
    city: Optional[str] = None
    variants: int = Field(default=1, ge=1, le=len(THEMES))


class SourceRequest(BaseModel):
    city: Optional[str] = None
    kind: str
    target: str = Field(min_length=1, max_length=500)
    label: str = Field(default="", max_length=120)


class SourcePatch(BaseModel):
    enabled: bool


class IntentRadarRequest(BaseModel):
    city: Optional[str] = None
    mode: str = Field(default="demo_or_live", pattern=r"^(demo|live|demo_or_live)$")


class IntentClassifyRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    city: Optional[str] = None


class IntentManualSignal(BaseModel):
    platform: str = Field(default="manual", min_length=1, max_length=40)
    author_handle: str = Field(default="anon", min_length=1, max_length=120)
    author_name: str = Field(default="", max_length=120)
    raw_text: str = Field(min_length=1, max_length=4000)
    source_url: str = Field(default="", max_length=500)


class IntentManualRequest(BaseModel):
    city: Optional[str] = None
    signals: list[IntentManualSignal] = Field(default_factory=list, max_length=100)


class BoughtPacksRequest(BaseModel):
    city: Optional[str] = None
    count: int = Field(default=8, ge=1, le=40)


class AutopilotTriggerRequest(BaseModel):
    subsystem: str


class FarmPullRequest(BaseModel):
    picked_by: str = Field(min_length=1, max_length=80)
    channel: Optional[str] = None
    limit: int = Field(default=5, ge=1, le=50)


class FarmCompleteRequest(BaseModel):
    status: str = Field(pattern=r"^(done|failed|cancelled)$")
    result: dict[str, Any] = Field(default_factory=dict)
    error: str = Field(default="", max_length=500)


class ManualEventRequest(BaseModel):
    city: Optional[str] = None
    title: str = Field(min_length=3, max_length=200)
    date: str = Field(min_length=6, max_length=10)
    time: str = Field(default="", max_length=5)
    venue: str = Field(default="", max_length=200)
    price_text: str = Field(default="", max_length=80)
    event_url: str = Field(default="", max_length=500)
    category: str = Field(default="", max_length=20)
    organizer_name: str = Field(default="", max_length=120)
    organizer_contact: str = Field(default="", max_length=160)


class ImportRequest(BaseModel):
    city: Optional[str] = None
    csv: str = Field(min_length=1, max_length=400_000)


class EventPatch(BaseModel):
    status: str


class PartnerPatch(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


@app.get("/api/meta")
async def api_meta() -> dict[str, Any]:
    return {
        "app": "Connectica Growth OS",
        "default_city": settings.CONNECTICA_DEFAULT_CITY,
        "cities": [{"code": code, "name": cfg["name"]} for code, cfg in CITIES.items()],
        "bot": bot_username(),
        "public_base_url": public_base_url(),
        "admin_auth_required": admin_auth_enabled() or is_production(),
        "admin_key_configured": admin_auth_enabled(),
        "cyrillic_font_available": has_cyrillic_font(),
        "live_sources": live_sources_status(),
        "source_kinds": [
            {
                "kind": kind,
                "label": meta["label"],
                "hint": meta["hint"],
                "requires": meta["requires"],
                "missing_requirement": source_kit.source_requirement_missing(kind),
            }
            for kind, meta in source_kit.SOURCE_KINDS.items()
        ],
        "categories": [{"code": code, "label": CATEGORY_LABELS[code]} for code in CATEGORIES],
        "event_statuses": list(EVENT_STATUSES),
        "partner_statuses": list(PARTNER_STATUSES),
        "story_themes": [theme["name"] for theme in THEMES],
        "harvest": {
            "window_days": HARVEST_WINDOW_DAYS,
            "interval_minutes": settings.HARVEST_INTERVAL_MINUTES,
            "cities": harvest_cities() if settings.HARVEST_INTERVAL_MINUTES > 0 else [],
        },
        "intent_radar": {
            "lead_min_score": INTENT_LEAD_MIN_SCORE,
            "hot_threshold": INTENT_HOT_THRESHOLD,
            "scan_modes": ["demo", "demo_or_live", "live"],
        },
        "bought_packs": {
            "channels": [
                {"code": code, "label": BOUGHT_PACK_CHANNEL_LABELS[code]} for code in BOUGHT_PACK_CHANNELS
            ],
        },
    }


api = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])


@api.get("/stats")
async def api_stats() -> dict[str, Any]:
    return {**await get_dashboard_stats(), **await get_growth_stats()}


@api.get("/funnel")
async def api_funnel(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
    return await get_funnel_breakdown(limit=limit)


@api.get("/events")
async def api_events(
    city: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = Query(default=200, ge=1, le=300),
    offset: int = Query(default=0, ge=0, le=100_000),
) -> dict[str, Any]:
    """Rooms for the operator: upcoming first, finished ones at the end; `offset` pages through them."""
    code = _city_or_400(city) if city else None
    if status and status not in EVENT_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {list(EVENT_STATUSES)}")
    events = await list_events_filtered(city=code, status=status, limit=limit, offset=offset)
    return {"count": len(events), "offset": offset, "events": [_event_view(ev) for ev in events]}


@api.post("/events/harvest")
async def api_events_harvest(payload: Optional[HarvestRequest] = None) -> dict[str, Any]:
    payload = payload or HarvestRequest()
    code = _city_or_400(payload.city)
    result = await run_harvest(code, limit=payload.limit, allow_network=payload.allow_network)
    events = result["events"]
    return {
        "city": code,
        "count": len(events),
        "sources": sorted({str(ev.get("source")) for ev in events}),
        "live": not result["used_fallback"],
        "stats": result["stats"],
        "source_report": _report_view(result["source_report"]),
        "events": [_event_view(ev) for ev in events],
    }


@api.post("/events/manual")
async def api_events_manual(payload: ManualEventRequest) -> dict[str, Any]:
    code = _city_or_400(payload.city)
    try:
        event, outcome = await add_manual_event_with_outcome(code, payload.model_dump(exclude={"city"}))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # "exists": the event is already published as a room collected from a source.
    return {"event": _event_view(event), "outcome": outcome}


@api.post("/events/import")
async def api_events_import(payload: ImportRequest) -> dict[str, Any]:
    code = _city_or_400(payload.city)
    result = await import_events_csv(code, payload.csv)
    return {
        "city": code,
        "count": len(result["events"]),
        "stats": result["stats"],
        "errors": result["errors"],
        "events": [_event_view(ev) for ev in result["events"]],
    }


@api.patch("/events/{slug}")
async def api_event_patch(slug: str, payload: EventPatch) -> dict[str, Any]:
    if payload.status not in EVENT_STATUSES:
        raise HTTPException(status_code=422, detail=f"status must be one of {list(EVENT_STATUSES)}")
    if not await set_event_status(slug, payload.status):
        raise HTTPException(status_code=404, detail="Event room not found")
    return {"event": _event_view(await get_event_by_slug(slug))}


@api.get("/sources")
async def api_sources(city: Optional[str] = None) -> dict[str, Any]:
    code = _city_or_400(city) if city else None
    rows = await list_afisha_sources(code)
    return {"count": len(rows), "sources": [_source_view(row) for row in rows]}


@api.post("/sources")
async def api_sources_add(payload: SourceRequest) -> dict[str, Any]:
    code = _city_or_400(payload.city)
    try:
        target = source_kit.normalize_source_target(payload.kind, payload.target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row = await add_afisha_source(code, payload.kind, target, source_kit.clean_line(payload.label, 120))
    return {"source": _source_view(row)}


@api.post("/sources/preview")
async def api_sources_preview(payload: SourceRequest) -> dict[str, Any]:
    """Dry run: fetch the source once and show what it would produce, without storing anything."""
    code = _city_or_400(payload.city)
    try:
        result = await preview_source(code, payload.kind, payload.target, payload.label)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "city": code,
        "report": _report_view([result["report"]])[0],
        "count": len(result["events"]),
        "events": [
            {
                **event,
                "category_label": CATEGORY_LABELS.get(event["category"], "Ивент"),
            }
            for event in result["events"]
        ],
    }


@api.patch("/sources/{source_id}")
async def api_sources_patch(source_id: int, payload: SourcePatch) -> dict[str, Any]:
    if not await set_afisha_source_enabled(source_id, payload.enabled):
        raise HTTPException(status_code=404, detail="Source not found")
    return {"source": _source_view(await get_afisha_source(source_id))}


@api.delete("/sources/{source_id}")
async def api_sources_delete(source_id: int) -> dict[str, Any]:
    if not await delete_afisha_source(source_id):
        raise HTTPException(status_code=404, detail="Source not found")
    return {"ok": True}


@api.get("/harvest/runs")
async def api_harvest_runs(city: Optional[str] = None, limit: int = Query(default=15, ge=1, le=100)) -> dict[str, Any]:
    code = _city_or_400(city) if city else None
    runs = await list_harvest_runs(code, limit=limit)
    for run in runs:
        run["report"] = _report_view(run["report"])
    return {"count": len(runs), "runs": runs}


@api.get("/organizers")
async def api_organizers(city: Optional[str] = None, limit: int = Query(default=100, ge=1, le=300)) -> dict[str, Any]:
    code = _city_or_400(city) if city else None
    partners = await list_organizer_partners(city=code, limit=limit)
    return {"count": len(partners), "organizers": [_partner_view(p) for p in partners]}


@api.post("/organizers/generate")
async def api_organizers_generate(payload: Optional[OrganizerKitsRequest] = None) -> dict[str, Any]:
    payload = payload or OrganizerKitsRequest()
    code = _city_or_400(payload.city)
    kits = await generate_b2b_organizer_kits(code, limit=payload.limit)
    return {"city": code, "count": len(kits), "kits": [_without_server_paths(kit) for kit in kits]}


@api.patch("/organizers/{partner_id}")
async def api_organizers_patch(partner_id: int, payload: PartnerPatch) -> dict[str, Any]:
    if payload.status is not None and payload.status not in PARTNER_STATUSES:
        raise HTTPException(status_code=422, detail=f"status must be one of {list(PARTNER_STATUSES)}")
    partner = await update_organizer_partner(partner_id, status=payload.status, notes=payload.notes)
    if not partner:
        raise HTTPException(status_code=404, detail="Organizer not found")
    return {"organizer": _partner_view(partner)}


@api.get("/creatives")
async def api_creatives(city: Optional[str] = None) -> dict[str, Any]:
    code = _city_or_400(city) if city else None
    stories = [_without_server_paths(story) for story in list_rendered_stories(code)]
    return {"count": len(stories), "stories": stories}


@api.post("/creatives/generate")
async def api_creatives_generate(payload: Optional[CreativesRequest] = None) -> dict[str, Any]:
    payload = payload or CreativesRequest()
    code = _city_or_400(payload.city)
    stories = await generate_weekend_digest_stories(code, variants=payload.variants)
    return {"city": code, "count": len(stories), "stories": [_without_server_paths(story) for story in stories]}


@api.get("/content/digest")
async def api_content_digest(city: Optional[str] = None) -> dict[str, Any]:
    """Texts for Connectica's own channels: a digest post and one post per room."""
    code = _city_or_400(city)
    events = await list_public_events(city=code, limit=20)
    digest = build_channel_digest(code, events)
    digest["partner_posts"] = [
        {"slug": ev["slug"], "title": ev["title"], "text": build_partner_post(ev)}
        for ev in events[:8]
        if ev.get("source") != DEMO_SOURCE
    ]
    return digest


# ----------------------------------------------------------------------------
# Intent radar endpoints
# ----------------------------------------------------------------------------

@api.get("/leads")
async def api_leads(
    min_score: int = Query(default=INTENT_LEAD_MIN_SCORE, ge=0, le=100),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    leads = await recent_leads_view(min_score=min_score, limit=limit)
    return {
        "count": len(leads),
        "hot_threshold": INTENT_HOT_THRESHOLD,
        "min_score": min_score,
        "leads": leads,
    }


@api.post("/leads/classify")
async def api_leads_classify(payload: IntentClassifyRequest) -> dict[str, Any]:
    """Score one comment text against the intent model without touching DB."""
    city = _city_or_400(payload.city)
    return {"city": city, **score_companion_intent(payload.text, city=city)}


@api.post("/leads/scan")
async def api_leads_scan(payload: Optional[IntentRadarRequest] = None) -> dict[str, Any]:
    """Scan every public surface (or built-in demo pack) and store hot leads."""
    payload = payload or IntentRadarRequest()
    city = _city_or_400(payload.city)
    leads = await scan_sources(city, mode=payload.mode)
    hot = [lead for lead in leads if lead["intent_score"] >= INTENT_HOT_THRESHOLD]
    return {
        "city": city,
        "count": len(leads),
        "hot": len(hot),
        "hot_threshold": INTENT_HOT_THRESHOLD,
        "mode": payload.mode,
        "leads": leads,
    }


@api.post("/leads/manual")
async def api_leads_manual(payload: IntentManualRequest) -> dict[str, Any]:
    """Score a hand-pasted batch of signals, store the hot ones."""
    city = _city_or_400(payload.city)
    signals = [item.model_dump() for item in payload.signals]
    decorated = await process_raw_social_signals(signals, city=city)
    return {
        "city": city,
        "count": len(decorated),
        "hot_threshold": INTENT_HOT_THRESHOLD,
        "leads": decorated,
    }


# ----------------------------------------------------------------------------
# Bought-account packs endpoints
# ----------------------------------------------------------------------------

def _pack_view(row: dict[str, Any]) -> dict[str, Any]:
    channel = row.get("channel", "")
    return {
        **_without_server_paths(row),
        "channel_label": BOUGHT_PACK_CHANNEL_LABELS.get(channel, channel),
        "creative_url": storage_url(row.get("creative_path")),
    }


@api.get("/packs")
async def api_packs(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    rows = await list_bought_account_packs(limit=limit)
    return {"count": len(rows), "packs": [_pack_view(row) for row in rows]}


@api.post("/packs/generate")
async def api_packs_generate(payload: Optional[BoughtPacksRequest] = None) -> dict[str, Any]:
    payload = payload or BoughtPacksRequest()
    city = _city_or_400(payload.city)
    packs = await generate_bought_account_traffic_packs(city, count=payload.count)
    return {
        "city": city,
        "count": len(packs),
        "channels": list(BOUGHT_PACK_CHANNELS),
        "packs": [_pack_view(pack) for pack in packs],
    }


# ----------------------------------------------------------------------------
# Autopilot control (admin-protected)
# ----------------------------------------------------------------------------

@api.get("/autopilot/status")
async def api_autopilot_status() -> dict[str, Any]:
    return await autopilot_status()


@api.get("/autopilot/runs")
async def api_autopilot_runs(
    subsystem: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    if subsystem and subsystem not in AUTOPILOT_SUBSYSTEMS:
        raise HTTPException(status_code=422, detail=f"subsystem must be one of {list(AUTOPILOT_SUBSYSTEMS)}")
    runs = await list_autopilot_runs(subsystem=subsystem, limit=limit)
    return {"count": len(runs), "runs": runs}


@api.post("/autopilot/trigger")
async def api_autopilot_trigger(payload: AutopilotTriggerRequest) -> dict[str, Any]:
    if payload.subsystem not in AUTOPILOT_SUBSYSTEMS:
        raise HTTPException(status_code=422, detail=f"subsystem must be one of {list(AUTOPILOT_SUBSYSTEMS)}")
    return await run_once(payload.subsystem)


@api.get("/autopilot/publications")
async def api_autopilot_publications(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    rows = await list_autopilot_publications(limit=limit)
    return {"count": len(rows), "publications": rows}


# ----------------------------------------------------------------------------
# Farm task queue — ADMIN scope for reads and enqueue.
# The /api/farm/pull and /api/farm/done endpoints use a separate
# FARM_WORKER_TOKEN so external anti-detect browsers never see the admin key.
# ----------------------------------------------------------------------------

@api.get("/farm/tasks")
async def api_farm_tasks(
    status: Optional[str] = None,
    channel: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    if status and status not in FARM_TASK_STATUSES:
        raise HTTPException(status_code=422, detail=f"status must be one of {list(FARM_TASK_STATUSES)}")
    rows = await farm_list_tasks(status=status, channel=channel, limit=limit)
    return {
        "count": len(rows),
        "stats": await farm_queue_stats_view(),
        "actions": list(FARM_TASK_ACTIONS),
        "tasks": rows,
    }


app.include_router(api)


async def _require_farm_worker(x_farm_token: Optional[str] = Header(default=None)) -> None:
    """Separate low-trust gate used only by the public farm pull/done endpoints."""
    expected = (settings.FARM_WORKER_TOKEN or "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="FARM_WORKER_TOKEN is not configured: the farm queue is read-only",
        )
    if not hmac.compare_digest((x_farm_token or "").encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Farm worker token required (X-Farm-Token header)")


farm_router = APIRouter(prefix="/api/farm", dependencies=[Depends(_require_farm_worker)])


@farm_router.post("/pull")
async def api_farm_pull(payload: FarmPullRequest) -> dict[str, Any]:
    """Reserve a batch of queued tasks for one worker."""
    tasks = await pull_farm_tasks(payload.picked_by, channel=payload.channel, limit=payload.limit)
    return {"count": len(tasks), "tasks": tasks}


@farm_router.post("/tasks/{task_id}/done")
async def api_farm_done(task_id: int, payload: FarmCompleteRequest) -> dict[str, Any]:
    """Worker reports the outcome of a task (done / failed / cancelled)."""
    row = await farm_complete_task(task_id, payload.status, result=payload.result, error=payload.error)
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task": row}


app.include_router(farm_router)


def run() -> None:
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=False,
        proxy_headers=bool(settings.TRUST_PROXY_HEADERS),
    )


if __name__ == "__main__":
    run()
