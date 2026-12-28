"""Unhandled-exception capture with Telegram DM alerts to the operator.

No external SaaS — we write JSONL lines to ``data/errors.jsonl`` and (best-effort)
POST a short summary to the owner's Telegram chat (``OWNER_TG_CHAT_ID`` in env).

Two ways to use it:

1. Decorate an aiogram handler::

        @router.message(Command("start"))
        @track_errors("cmd_start")
        async def cmd_start(message, ...): ...

2. Register it on a FastAPI app to catch everything that leaks through::

        install_fastapi_exception_handler(app)

A simple rate limiter prevents the same signature being DM'd more than 6 times
per hour — a loop bug would otherwise fill the owner's chat.
"""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import logging
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional, TypeVar

import httpx

from app.config import DATA_DIR, settings

logger = logging.getLogger(__name__)

ERRORS_PATH: Path = DATA_DIR / "errors.jsonl"

_F = TypeVar("_F", bound=Callable[..., Awaitable[Any]])
_notify_lock = asyncio.Lock()
_notify_counts: Dict[str, list[float]] = {}  # signature -> list of unix timestamps
_RATE_LIMIT_PER_HOUR = 6
_RATE_WINDOW_SEC = 3600


def _utcnow_iso() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def _signature(exc: BaseException, handler: str) -> str:
    """Stable hash of handler + exception class + top-of-stack file:line.

    Used so repeat alerts on the same bug collapse into a rate-limited channel
    instead of flooding the owner's DMs.
    """
    tb = exc.__traceback__
    tip = ""
    while tb is not None:
        tip = f"{tb.tb_frame.f_code.co_filename}:{tb.tb_lineno}"
        tb = tb.tb_next
    raw = f"{handler}|{type(exc).__name__}|{tip}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _write_jsonl(record: Dict[str, Any]) -> None:
    ERRORS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with ERRORS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        f.write("\n")


def _owner_chat_id() -> Optional[int]:
    """Env-driven to avoid baking an extra Settings field. Reads OWNER_TG_CHAT_ID."""
    raw = os.environ.get("OWNER_TG_CHAT_ID", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


async def _dm_owner(text: str) -> None:
    """Best-effort DM to the operator. Silently swallows anything that goes wrong."""
    owner_chat = _owner_chat_id()
    if not owner_chat or not settings.has_real_bot_token:
        return
    url = f"https://api.telegram.org/bot{settings.bot_token}/sendMessage"
    body = {
        "chat_id": owner_chat,
        "text": text[:3900],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            await client.post(url, json=body)
    except Exception as exc:
        logger.debug("owner DM failed: %s", exc)


async def _should_notify(signature: str) -> bool:
    """Rate limiter: ``_RATE_LIMIT_PER_HOUR`` DMs per unique signature per hour."""
    now = datetime.now(timezone.utc).timestamp()
    async with _notify_lock:
        hits = _notify_counts.setdefault(signature, [])
        hits[:] = [t for t in hits if (now - t) < _RATE_WINDOW_SEC]
        if len(hits) >= _RATE_LIMIT_PER_HOUR:
            return False
        hits.append(now)
        return True


async def capture_exception(
    exc: BaseException,
    *,
    handler: str,
    user_id: Optional[int] = None,
    args_preview: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> str:
    """Record an exception to ``errors.jsonl`` + optionally DM the owner.

    Returns the short signature hash (same one used for DM rate-limiting).
    """
    signature = _signature(exc, handler)
    tb_str = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    record = {
        "ts": _utcnow_iso(),
        "signature": signature,
        "handler": handler,
        "user_id": user_id,
        "exc_class": type(exc).__name__,
        "exc_msg": str(exc)[:500],
        "args_preview": (args_preview or "")[:500],
        "extra": extra or {},
        "traceback": tb_str[-2400:],  # last 2.4KB of stack keeps the record readable in jq
    }
    try:
        await asyncio.to_thread(_write_jsonl, record)
    except Exception as write_exc:
        logger.warning("errors._write_jsonl failed: %s", write_exc)

    try:
        from app.core.analytics import log_event

        await log_event(
            "error",
            user_id=user_id,
            handler=handler,
            exc_class=type(exc).__name__,
            signature=signature,
        )
    except Exception:
        pass

    if await _should_notify(signature):
        preview_html = (
            f"<b>[{settings.app_name}] exception</b>\n"
            f"<code>{handler}</code> sig=<code>{signature}</code>\n"
            f"user_id=<code>{user_id or 'n/a'}</code>\n"
            f"<code>{type(exc).__name__}: {str(exc)[:200]}</code>\n\n"
            f"<pre>{tb_str[-900:]}</pre>"
        )
        asyncio.create_task(_dm_owner(preview_html))

    return signature


def track_errors(handler_name: str) -> Callable[[_F], _F]:
    """Wrap an aiogram handler so uncaught exceptions get captured + rethrown.

    We rethrow so aiogram's middleware chain still sees the failure (dispatcher
    may need to roll back DB state). Our job is just to witness.
    """

    def decorator(fn: _F) -> _F:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return await fn(*args, **kwargs)
            except Exception as exc:
                user_id = None
                try:
                    from aiogram.types import CallbackQuery, Message

                    for a in args:
                        if isinstance(a, (Message, CallbackQuery)) and getattr(a, "from_user", None):
                            user_id = a.from_user.id
                            break
                except Exception:
                    pass
                db_user = kwargs.get("db_user")
                if db_user is not None and getattr(db_user, "tg_id", None):
                    user_id = db_user.tg_id
                await capture_exception(
                    exc,
                    handler=handler_name,
                    user_id=user_id,
                    args_preview=repr(args)[:300],
                )
                raise

        return wrapper  # type: ignore[return-value]

    return decorator


def install_fastapi_exception_handler(app: Any) -> None:
    """Bolt a catch-all exception handler onto a FastAPI app."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):  # type: ignore[no-untyped-def]
        try:
            await capture_exception(
                exc,
                handler=f"http:{request.method}:{request.url.path}",
                extra={"query": str(request.url.query)[:200]},
            )
        except Exception:
            pass
        return JSONResponse(
            status_code=500,
            content={"detail": "internal_error", "support": "the operator has been pinged"},
        )


def read_recent(limit: int = 100) -> list[Dict[str, Any]]:
    """Return the latest ``limit`` error records (newest-first)."""
    if not ERRORS_PATH.exists():
        return []
    size = ERRORS_PATH.stat().st_size
    buf = bytearray()
    with ERRORS_PATH.open("rb") as f:
        pos = size
        while pos > 0 and buf.count(b"\n") < limit + 4:
            step = min(65_536, pos)
            pos -= step
            f.seek(pos)
            buf[:0] = f.read(step)
    out: list[Dict[str, Any]] = []
    for raw in reversed(buf.splitlines()):
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            continue
        out.append(rec)
        if len(out) >= limit:
            break
    return out


__all__ = [
    "ERRORS_PATH",
    "capture_exception",
    "track_errors",
    "install_fastapi_exception_handler",
    "read_recent",
]
