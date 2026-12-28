"""
VelvetPulse Copy Deck — single source of truth for every user-facing string.

Loads YAML files lazily and caches them. Falls back cleanly if PyYAML isn't
installed: we ship a tiny homegrown reader good enough for our flat YAML.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict

_COPY_DIR = Path(__file__).resolve().parent
_CACHE: Dict[str, Dict[str, Any]] = {}


def _try_pyyaml(text: str) -> Dict[str, Any] | None:
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text) or {}
    except Exception:
        return None


def _mini_yaml(text: str) -> Dict[str, Any]:
    """
    Minimal flat/nested-dict YAML parser for our copy files. Supports:
      key: scalar
      key: |   (literal block scalar)
          multiple lines
    Two-space indentation for nested maps. No lists needed here.
    """
    root: Dict[str, Any] = {}
    stack: list[tuple[int, Dict[str, Any]]] = [(0, root)]
    lines = text.splitlines()
    i = 0

    def _unquote(v: str) -> str:
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            return v[1:-1]
        return v

    while i < len(lines):
        raw = lines[i]
        stripped = raw.lstrip(" ")
        indent = len(raw) - len(stripped)
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        while stack and indent < stack[-1][0]:
            stack.pop()
        if indent > stack[-1][0] and isinstance(stack[-1][1], dict):
            # nested — should have been opened by previous "key:"
            pass

        parent = stack[-1][1]
        m = re.match(r"([A-Za-z0-9_\-]+)\s*:\s*(.*)$", stripped)
        if not m:
            i += 1
            continue
        key = m.group(1)
        value = m.group(2)

        if value == "|":
            # literal block scalar
            i += 1
            block_lines: list[str] = []
            block_indent = None
            while i < len(lines):
                line = lines[i]
                if not line.strip():
                    block_lines.append("")
                    i += 1
                    continue
                cur_indent = len(line) - len(line.lstrip(" "))
                if block_indent is None:
                    if cur_indent <= indent:
                        break
                    block_indent = cur_indent
                if cur_indent < block_indent:
                    break
                block_lines.append(line[block_indent:])
                i += 1
            parent[key] = "\n".join(block_lines).rstrip() + "\n"
            continue

        if value == "":
            new_map: Dict[str, Any] = {}
            parent[key] = new_map
            stack.append((indent + 2, new_map))
            i += 1
            continue

        parent[key] = _unquote(value)
        i += 1

    return root


def _load(lang: str) -> Dict[str, Any]:
    key = "ru" if lang.startswith("ru") else "en"
    if key in _CACHE:
        return _CACHE[key]
    path = _COPY_DIR / f"{key}.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        _CACHE[key] = {}
        return _CACHE[key]
    data = _try_pyyaml(text)
    if data is None:
        data = _mini_yaml(text)
    _CACHE[key] = data
    return data


def t(path: str, lang: str = "ru", /, **kwargs: Any) -> str:
    """Fetch a copy string by dot-path, formatted with kwargs. Falls back to the key if missing."""
    data: Any = _load(lang)
    for part in path.split("."):
        if isinstance(data, dict) and part in data:
            data = data[part]
        else:
            return path
    if not isinstance(data, str):
        return path
    if not kwargs:
        return data
    try:
        return data.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return data


def all_strings(lang: str = "ru") -> Dict[str, Any]:
    return _load(lang)


__all__ = ["t", "all_strings"]
