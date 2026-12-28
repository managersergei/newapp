"""cheapllm-router adapter — invokes the owner's free LLM router via subprocess.

Why subprocess instead of HTTP: the cloud worker (cheapllm.bigdrive.workers.dev) isn't on
this environment's allowed-hosts list. The Python CLI `cheapllm.py ask` goes direct to the
provider endpoints that ARE allowed (api.kilo.ai, api.groq.com, api.cohere.ai, etc.) and
auto-picks a free provider with live quota.

Task classes exposed by the router (from `providers.toml`):
  general, summary, translate, classify, review, code-edit, tests
We pass task="general" for roleplay replies — kilo nemotron handles it fine.

Config via env (set in .env, read by app.config.settings):
  CHEAPLLM_ROUTER_PATH  — absolute path to cheapllm.py (e.g. /home/user/cheapllm-router/cheapllm.py)
  CHEAPLLM_ROUTER_TIMEOUT_MS  — per-call timeout in ms (default 25000)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

logger = logging.getLogger(__name__)


@dataclass
class CheapLLMResult:
    content: str
    provider: str  # kilo/nemotron, groq/gpt-oss-120b, ...
    tokens_used: int
    ok: bool


def _router_path() -> Optional[Path]:
    """Return the cheapllm router entrypoint only if explicitly enabled via env.

    Returns None when CHEAPLLM_ROUTER_PATH is not set — so pytest and local dev stay on
    the deterministic in-character simulator (no subprocess overhead, hermetic tests).
    """
    raw = os.environ.get("CHEAPLLM_ROUTER_PATH")
    if not raw:
        return None
    path = Path(raw)
    return path if path.exists() else None


async def call_cheapllm_chat(messages: Sequence[dict], task: str = "general", timeout_ms: int = 25000) -> CheapLLMResult:
    """Fire one cheapllm.py ask invocation with a serialized system+turns prompt.

    Returns CheapLLMResult(ok=False) on timeout / missing router / empty response.
    Never raises — caller falls back to the local simulator on ok=False.
    """
    router = _router_path()
    if router is None:
        return CheapLLMResult(content="", provider="none", tokens_used=0, ok=False)

    # Compose a single-prompt payload: cheapllm CLI reads one file and returns one text block.
    # We flatten system+user turns into "SYSTEM: ...\n\nUSER: ...\nASSISTANT: ..." style, which
    # the free NVIDIA/kilo models handle cleanly.
    lines: List[str] = []
    for m in messages:
        role = m.get("role", "user").upper()
        content = str(m.get("content", "")).strip()
        if not content:
            continue
        lines.append(f"{role}: {content}")
    lines.append("ASSISTANT:")
    composed_prompt = "\n\n".join(lines)

    try:
        proc = await asyncio.create_subprocess_exec(
            "python3", "-I", str(router), "ask", "--task", task, "--json",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(input=composed_prompt.encode("utf-8")),
            timeout=timeout_ms / 1000.0,
        )
    except asyncio.TimeoutError:
        logger.warning("cheapllm timeout after %dms", timeout_ms)
        return CheapLLMResult(content="", provider="timeout", tokens_used=0, ok=False)
    except Exception as exc:
        logger.warning("cheapllm subprocess failed: %s", exc)
        return CheapLLMResult(content="", provider="error", tokens_used=0, ok=False)

    if proc.returncode != 0:
        logger.warning("cheapllm exit %d: %s", proc.returncode, (stderr or b"")[:200].decode("utf-8", errors="replace"))
        return CheapLLMResult(content="", provider="nonzero_exit", tokens_used=0, ok=False)

    raw = (stdout or b"").decode("utf-8", errors="replace").strip()
    # --json mode returns {"text": "...", "provider": "...", "model": "..."}
    try:
        parsed = json.loads(raw)
        text = str(parsed.get("text") or "").strip()
        provider = f"{parsed.get('provider', '?')}/{parsed.get('model', '?')}"
        in_tok = int(parsed.get("in_tokens", 0) or 0)
        out_tok = int(parsed.get("out_tokens", 0) or 0)
        total_tok = in_tok + out_tok
    except Exception:
        # Fall back to the non-json format: "[cheapllm provider/model in=X out=Y Zms tried=N]\n<text>"
        tag_match = re.match(r"^\[cheapllm\s+([^\s\]]+)[^\]]*\]\s*", raw)
        if tag_match:
            provider = tag_match.group(1)
            text = raw[tag_match.end():].strip()
        else:
            provider = "cheapllm_raw"
            text = raw
        total_tok = 0

    if not text:
        return CheapLLMResult(content="", provider=provider, tokens_used=0, ok=False)

    return CheapLLMResult(content=text, provider=provider, tokens_used=total_tok, ok=True)


async def call_cheapllm_image(prompt: str, out_path: Path, ref_path: Optional[Path] = None, timeout_ms: int = 60000) -> bool:
    """Request one image from cheapllm image providers (agnes-img / pollinations-img / cloudflare-img)."""
    router = _router_path()
    if router is None:
        return False
    args = ["python3", "-I", str(router), "image", prompt, "-o", str(out_path)]
    if ref_path and ref_path.exists():
        args.extend(["--ref", str(ref_path)])
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=timeout_ms / 1000.0)
    except (asyncio.TimeoutError, Exception) as exc:
        logger.warning("cheapllm image failed: %s", exc)
        return False
    return proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 1024
