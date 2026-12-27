from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from typing import Any, Dict, List, Sequence

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import MemoryFact, Relationship

EMBED_DIM = 256


def compute_local_semantic_embedding(text: str, dim: int = EMBED_DIM) -> List[float]:
    """
    Fast multilingual L2-normalized feature-hashing vector (word stems + char 3/4-grams).
    Delivers reliable RU/EN cosine recall without external embedding API latency or cost.
    """
    vec = [0.0] * dim
    normalized = re.sub(r"[^\w\sа-яА-ЯёЁ]", " ", text.lower()).strip()
    if not normalized:
        return vec

    tokens = [t for t in normalized.split() if len(t) >= 2]
    features: List[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        if len(tok) >= 5:
            features.append((f"stem:{tok[:5]}", 1.6))
        padded = f"<{tok}>"
        for n in (3, 4):
            for idx in range(max(0, len(padded) - n + 1)):
                features.append((padded[idx : idx + n], 0.7))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h_int = int.from_bytes(digest, "little")
        bucket = h_int % dim
        sign = 1.0 if ((h_int >> 32) & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 1e-9:
        vec = [round(v / norm, 5) for v in vec]
    return vec


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


async def store_episodic_fact(
    db: AsyncSession,
    relationship_id: int,
    fact_text: str,
    category: str = "episodic",
    importance: float = 1.0,
) -> MemoryFact:
    """Insert (or re-use) an episodic fact. Dedupes exact text matches within the same relationship.

    If the same fact already exists and the incoming importance is higher (e.g. user Pin raises it to 2.0),
    the stored row is upgraded in place rather than duplicated.
    """
    clean = fact_text.strip()
    existing = (
        await db.execute(
            select(MemoryFact).where(
                MemoryFact.relationship_id == relationship_id,
                MemoryFact.fact_text == clean,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if importance > existing.importance:
            existing.importance = importance
            await db.commit()
            await db.refresh(existing)
        return existing

    emb = compute_local_semantic_embedding(clean)
    fact = MemoryFact(
        relationship_id=relationship_id,
        category=category,
        fact_text=clean,
        importance=importance,
        embedding_json=emb,
    )
    db.add(fact)
    await db.commit()
    await db.refresh(fact)
    return fact


async def recall_relevant_facts(
    db: AsyncSession,
    relationship_id: int,
    query_text: str,
    top_k: int = 3,
    min_score: float = 0.14,
) -> List[str]:
    stmt = (
        select(MemoryFact)
        .where(MemoryFact.relationship_id == relationship_id)
        .order_by(MemoryFact.created_at.desc())
        .limit(150)
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return []

    q_vec = compute_local_semantic_embedding(query_text)
    scored: List[tuple[float, str]] = []
    seen = set()
    for row in rows:
        key = row.fact_text.lower()
        if key in seen:
            continue
        seen.add(key)
        sim = cosine_similarity(q_vec, row.embedding_json or [])
        score = sim * (0.85 + 0.15 * min(2.0, row.importance))
        if score >= min_score:
            scored.append((score, row.fact_text))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [text for _, text in scored[:top_k]]


def detect_overused_phrases(recent_assistant_messages: Sequence[str]) -> List[str]:
    """Anti-Slop Loop Breaker: catches repetitive 3-word clichés across recent bot messages."""
    trigram_counts: Counter[str] = Counter()
    for msg in recent_assistant_messages[-6:]:
        words = re.findall(r"[a-zA-Zа-яА-ЯёЁ]{3,}", msg.lower())
        seen_in_msg = set()
        for i in range(max(0, len(words) - 2)):
            tri = " ".join(words[i : i + 3])
            seen_in_msg.add(tri)
        for tri in seen_in_msg:
            trigram_counts[tri] += 1
    return [phrase for phrase, cnt in trigram_counts.most_common(5) if cnt >= 2]


def split_into_human_bubbles(raw_reply: str, max_bubbles: int = 2) -> List[str]:
    """Splits long LLM prose into 1-2 natural Telegram chat bubbles like a real girl texting."""
    cleaned = raw_reply.strip()
    if not cleaned:
        return ["..."]
    if max_bubbles <= 1:
        return [cleaned]

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    if len(paragraphs) >= 2:
        first = paragraphs[0]
        rest = "\n\n".join(paragraphs[1:])
        return [first, rest][:max_bubbles]

    if len(cleaned) <= 190:
        return [cleaned]

    # Split at a natural sentence boundary near the middle if single block is long
    sentences = re.split(r"(?<=[.!?…])\s+", cleaned)
    if len(sentences) >= 2:
        mid = max(1, len(sentences) // 2)
        b1 = " ".join(sentences[:mid]).strip()
        b2 = " ".join(sentences[mid:]).strip()
        if b1 and b2:
            return [b1, b2]
    return [cleaned]


def _heuristic_extract_facts_and_scene(
    turns: Sequence[Dict[str, str]],
    existing_dossier: Dict[str, Any],
    existing_scene: Dict[str, Any],
) -> tuple[Dict[str, Any], Dict[str, Any], List[str]]:
    dossier = dict(existing_dossier or {})
    scene = dict(
        existing_scene
        or {
            "location": "cozy bedroom with warm lamp light",
            "outfit": "oversized silk shirt",
            "mood": "playful",
        }
    )
    new_facts: List[str] = []

    user_texts = [t["content"] for t in turns if t.get("role") == "user"]
    all_joined = " \n ".join(t.get("content", "") for t in turns[-6:])

    for txt in user_texts:
        # Name extraction RU/EN
        m_name = re.search(
            r"(?:меня\s+зовут|я\s+—?\s*|зови\s+меня|my\s+name\s+is|call\s+me)\s+([А-ЯЁA-Z][а-яёa-zA-Z]{2,18})",
            txt,
        )
        if m_name:
            cand = m_name.group(1)
            if cand.lower() not in {"хочу", "тебя", "сейчас", "просто", "очень", "тут", "здесь"}:
                dossier["name"] = cand
                new_facts.append(f"Его зовут {cand}.")

        m_job = re.search(
            r"(?:работаю|я\s+по\s+профессии|занимаюсь|i\s+work\s+as\s+(?:a\s+)?)\s*([а-яёa-zA-Z\s\-]{3,35})",
            txt,
            re.IGNORECASE,
        )
        if m_job:
            job = m_job.group(1).strip(" .,!?")
            dossier["occupation"] = job
            new_facts.append(f"Работа / занятие: {job}.")

        m_city = re.search(
            r"(?:живу\s+в|я\s+из|сейчас\s+в\s+городе|i\s+live\s+in|i'?m\s+from)\s+([А-ЯЁA-Z][а-яёa-zA-Z\-]{2,24})",
            txt,
        )
        if m_city:
            city = m_city.group(1).strip()
            dossier["city"] = city
            new_facts.append(f"Город пользователя: {city}.")

        if any(k in txt.lower() for k in ("встреч", "экзамен", "дедлайн", "проект", "тренировк", "meeting", "deadline")):
            open_loops = list(dossier.get("open_loops", []))
            snippet = txt.strip()[:140]
            if snippet not in open_loops:
                open_loops.append(snippet)
                dossier["open_loops"] = open_loops[-4:]
                new_facts.append(f"Важное событие из жизни: {snippet}")

    # Scene state continuity detection (location & outfit)
    low_all = all_joined.lower()
    location_rules = [
        (("душ", "ванн", "shower", "bath"), "steamy glass bathroom shower"),
        (("отел", "пентхаус", "номер", "hotel", "penthouse"), "luxury dimly lit hotel suite overlooking city lights"),
        (("машин", "заднем сиденье", "авто", "backseat", "car"), "leather backseat of a parked car at night"),
        (("кабинет", "офис", "стол", "office", "desk"), "private executive office late at night"),
        (("зал", "фитнес", "трениров", "gym", "locker"), "empty private fitness studio mirror"),
        (("кухн", "вино", "бокал", "kitchen", "wine"), "modern kitchen counter with two glasses of red wine"),
        (("кроват", "спальн", "простын", "bed", "bedroom"), "messy king-size bed with warm ambient neon/lamp glow"),
    ]
    for keywords, loc_desc in location_rules:
        if any(k in low_all for k in keywords):
            scene["location"] = loc_desc
            break

    outfit_rules = [
        (("кружев", "белье", "бельё", "lingerie", "lace"), "black sheer lace lingerie set"),
        (("полотенц", "towel"), "wrapped only in a white bath towel"),
        (("халат", "шелков", "шёлков", "robe", "silk"), "unbuttoned black silk robe"),
        (("плать", "вечерн", "dress"), "form-fitting backless evening dress"),
        (("топ", "леггинс", "спортив", "sport", "gym"), "tight athletic crop top and gym shorts"),
        (("сняла", "без одежды", "разделась", "naked", "undressed", "bare shoulders"), "bare shoulders under a soft sheet, intimate framing"),
    ]
    for keywords, outfit_desc in outfit_rules:
        if any(k in low_all for k in keywords):
            scene["outfit"] = outfit_desc
            break

    return dossier, scene, new_facts


async def update_relationship_memory_and_scene(
    db: AsyncSession,
    relationship: Relationship,
    recent_turns: Sequence[Dict[str, str]],
) -> None:
    """Updates Structured User Dossier, Scene State Continuity, and Episodic Vector Facts."""
    dossier, scene, heuristic_facts = _heuristic_extract_facts_and_scene(
        recent_turns,
        relationship.user_dossier_json or {},
        relationship.scene_state_json or {},
    )

    # If OpenRouter key is configured, enrich via lightweight JSON extraction call every 6 turns
    if settings.openrouter_api_key and relationship.turns_count % 6 == 0 and len(recent_turns) >= 4:
        prompt = (
            "Extract updated user facts and current roleplay scene state from this chat snippet. "
            "Return STRICT JSON with keys: "
            '{"name": str|null, "occupation": str|null, "preferences": [str], "open_loops": [str], '
            '"scene_location": str, "scene_outfit": str, "notable_fact": str|null}.\n\n'
            + "\n".join(f"{t['role']}: {t['content']}" for t in recent_turns[-8:])
        )
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    f"{settings.openrouter_base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
                    json={
                        "model": settings.extract_model,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                    },
                )
                if resp.status_code == 200:
                    raw_content = resp.json()["choices"][0]["message"]["content"]
                    parsed = json.loads(raw_content)
                    for k in ("name", "occupation"):
                        if parsed.get(k):
                            dossier[k] = parsed[k]
                    if parsed.get("preferences"):
                        prefs = list(set((dossier.get("preferences") or []) + list(parsed["preferences"])))
                        dossier["preferences"] = prefs[-8:]
                    if parsed.get("open_loops"):
                        loops = list(set((dossier.get("open_loops") or []) + list(parsed["open_loops"])))
                        dossier["open_loops"] = loops[-5:]
                    if parsed.get("scene_location"):
                        scene["location"] = parsed["scene_location"]
                    if parsed.get("scene_outfit"):
                        scene["outfit"] = parsed["scene_outfit"]
                    if parsed.get("notable_fact"):
                        heuristic_facts.append(str(parsed["notable_fact"]))
        except Exception:
            pass

    relationship.user_dossier_json = dossier
    relationship.scene_state_json = scene
    await db.commit()

    for fact_str in heuristic_facts[:3]:
        await store_episodic_fact(db, relationship.id, fact_str, category="dossier_extract", importance=1.3)
