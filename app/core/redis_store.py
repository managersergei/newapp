from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Deque, Dict, List

from app.config import settings


class StateStore:
    """Unified Redis + zero-dependency in-memory fallback for context windows, rate limits, and locks."""

    def __init__(self, redis_url: str) -> None:
        self.redis_url = redis_url
        self._redis = None
        self._mem_windows: Dict[str, Deque[str]] = defaultdict(lambda: deque(maxlen=32))
        self._mem_kv: Dict[str, tuple[str, float]] = {}
        self._mem_locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def connect(self) -> None:
        if self.redis_url.startswith("memory://") or not self.redis_url:
            self._redis = None
            return
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(self.redis_url, decode_responses=True)
            await client.ping()
            self._redis = client
        except Exception:
            self._redis = None

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None

    def _window_key(self, relationship_id: int) -> str:
        return f"velvet:ctx:{relationship_id}"

    async def append_turn(self, relationship_id: int, role: str, content: str, max_items: int = 24) -> None:
        payload = json.dumps({"role": role, "content": content}, ensure_ascii=False)
        key = self._window_key(relationship_id)
        if self._redis is not None:
            pipe = self._redis.pipeline()
            pipe.rpush(key, payload)
            pipe.ltrim(key, -max_items, -1)
            pipe.expire(key, 86400 * 14)
            await pipe.execute()
            return
        dq = self._mem_windows[key]
        dq.append(payload)
        while len(dq) > max_items:
            dq.popleft()

    async def get_recent_turns(self, relationship_id: int, limit: int = 24) -> List[Dict[str, str]]:
        key = self._window_key(relationship_id)
        if self._redis is not None:
            raw_items = await self._redis.lrange(key, -limit, -1)
        else:
            raw_items = list(self._mem_windows[key])[-limit:]
        out: List[Dict[str, str]] = []
        for raw in raw_items:
            try:
                out.append(json.loads(raw))
            except Exception:
                continue
        return out

    async def clear_window(self, relationship_id: int) -> None:
        key = self._window_key(relationship_id)
        if self._redis is not None:
            await self._redis.delete(key)
        else:
            self._mem_windows.pop(key, None)

    async def check_rate_limit(
        self,
        tg_id: int,
        max_per_minute: int = 20,
        scope: str = "default",
    ) -> bool:
        """Returns True if allowed, False if throttled.

        `scope` separates counters — e.g. "tma_chat" vs "tma_reveal_thought" each get their own
        per-minute window, so one hot endpoint doesn't starve a cold one.
        """
        now_bucket = int(time.time() // 60)
        key = f"velvet:rl:{scope}:{tg_id}:{now_bucket}"
        if self._redis is not None:
            count = await self._redis.incr(key)
            if count == 1:
                await self._redis.expire(key, 65)
            return int(count) <= max_per_minute
        val_str, exp = self._mem_kv.get(key, ("0", time.time() + 65))
        if time.time() > exp:
            val_str = "0"
            exp = time.time() + 65
        count = int(val_str) + 1
        self._mem_kv[key] = (str(count), exp)
        return count <= max_per_minute

    @asynccontextmanager
    async def user_lock(self, tg_id: int) -> AsyncIterator[None]:
        lock_name = f"velvet:lock:{tg_id}"
        local_lock = self._mem_locks[lock_name]
        async with local_lock:
            yield


state_store = StateStore(settings.redis_url)
