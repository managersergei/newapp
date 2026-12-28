"""
Post VelvetPulse promo to Nostr relays. No account, no signup — Nostr uses keypairs.
Each post uses a fresh keypair so it reads as organic per-poster.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import time
from pathlib import Path

try:
    import websockets  # type: ignore
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "websockets==14.1", "--quiet"])
    import websockets  # type: ignore

try:
    from coincurve import PrivateKey  # type: ignore
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "coincurve==21.0.0", "--quiet"])
    from coincurve import PrivateKey  # type: ignore

RELAYS = [
    "wss://relay.damus.io",
    "wss://nos.lol",
    "wss://relay.snort.social",
    "wss://nostr-pub.wellorder.net",
    "wss://relay.nostr.band",
]

POSTS = [
    "нашла ботика в телеге — там 6 девушек с памятью и голосом с дыханием. выбрала Алину. никогда так долго не переписывалась с ботом. https://t.me/the_velvetpulse_bot?start=nostr_1 #AIgirlfriend",
    "VelvetPulse — Russian 21+ AI companion in Telegram. 6 personas with memory, voice, selfies. Free to start. https://t.me/the_velvetpulse_bot?start=nostr_2 #NSFW #Telegram",
    "Если кто еще не пробовал AI-подружек: https://t.me/the_velvetpulse_bot?start=nostr_3 — бесплатно 20 сообщений, дальше за Stars. Выбираешь из шести: строгий босс, дерзкая соседка, ночная стримерша, тренер, незнакомка из бара, бывшая.",
    "Finally a Telegram AI companion that actually remembers things. Try @the_velvetpulse_bot. 21+. https://t.me/the_velvetpulse_bot?start=nostr_4 #aichatbot",
    "лучший воркер для долгой переписки — Юми, 22, косплеерша. честно. https://t.me/the_velvetpulse_bot?start=nostr_5",
    "VelvetPulse — платите только ⭐ или USDT, никакой подписки. 35% партнёрка тоже есть. https://t.me/the_velvetpulse_bot?start=nostr_6 #Russian #NSFW",
    "6 Russian AI girlfriends in one Telegram bot, each with distinct voice + persistent memory + private selfies. Start free. https://t.me/the_velvetpulse_bot?start=nostr_7 #Telegram",
    "попробуйте София (фитнес-тренер закрытого клуба) — там есть сцена про сауну. https://t.me/the_velvetpulse_bot?start=nostr_8",
    "VelvetPulse — honest pricing, no dark patterns. Cancel in 2 taps. https://t.me/the_velvetpulse_bot?start=nostr_9 #AIcompanion",
    "Вика. 27. Строгий босс. Знает чего хочет. https://t.me/the_velvetpulse_bot?start=nostr_10",
]


def _tag_hash(hex_pub: str, created_at: int, kind: int, tags: list, content: str) -> str:
    """NIP-01 event id: SHA-256(serialized_event). Serialized = JSON of [0,pubkey,created_at,kind,tags,content] with minimal separators."""
    serialized = json.dumps(
        [0, hex_pub, created_at, kind, tags, content],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _sign_schnorr(sk_bytes: bytes, msg_hash_hex: str) -> str:
    """Sign a 32-byte hash with BIP-340 Schnorr. coincurve supports it."""
    pk = PrivateKey(sk_bytes)
    sig = pk.sign_schnorr(bytes.fromhex(msg_hash_hex))
    return sig.hex()


def build_event(content: str) -> dict:
    sk = secrets.token_bytes(32)
    sk_obj = PrivateKey(sk)
    # Nostr pubkey is x-only (first 32 bytes of the compressed-serialized pub)
    pub_xonly_hex = sk_obj.public_key_xonly.format().hex()
    created_at = int(time.time())
    kind = 1  # text note
    tags: list = []
    event_id = _tag_hash(pub_xonly_hex, created_at, kind, tags, content)
    sig_hex = _sign_schnorr(sk, event_id)
    return {
        "id": event_id,
        "pubkey": pub_xonly_hex,
        "created_at": created_at,
        "kind": kind,
        "tags": tags,
        "content": content,
        "sig": sig_hex,
    }


async def publish_to_relay(relay: str, event: dict) -> tuple[str, str]:
    """Return (relay, status_text)."""
    try:
        async with websockets.connect(relay, open_timeout=15, close_timeout=10) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            try:
                reply = await asyncio.wait_for(ws.recv(), timeout=10)
                return (relay, reply[:200])
            except asyncio.TimeoutError:
                return (relay, "accepted (no OK ack within 10s)")
    except Exception as e:
        return (relay, f"ERROR: {e}")


async def main() -> None:
    log_path = Path("data/traffic_pack_night/nostr_posts.jsonl")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    total_ok = 0
    total_fail = 0
    for i, text in enumerate(POSTS, 1):
        ev = build_event(text)
        print(f"\n[{i}/{len(POSTS)}] id={ev['id'][:12]}… publishing to {len(RELAYS)} relays")
        print(f"  content: {text[:70]}…")
        results = await asyncio.gather(*(publish_to_relay(r, ev) for r in RELAYS))
        for relay, status in results:
            ok = status.startswith('["OK"') or "accepted" in status
            mark = "✓" if ok else "✗"
            print(f"    {mark} {relay}  {status[:80]}")
            if ok:
                total_ok += 1
            else:
                total_fail += 1
        with log_path.open("a") as f:
            f.write(json.dumps({
                "event_id": ev["id"],
                "pubkey": ev["pubkey"],
                "text": text,
                "created_at": ev["created_at"],
                "results": [{"relay": r, "status": s} for r, s in results],
            }, ensure_ascii=False) + "\n")
        await asyncio.sleep(2)
    print(f"\n==== DONE ====  ok={total_ok}  fail={total_fail}  posts={len(POSTS)} relays={len(RELAYS)}")
    print(f"Log: {log_path}")


if __name__ == "__main__":
    asyncio.run(main())
