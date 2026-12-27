"""
Static Edge Pre-Lander generator for VelvetPulse.

Why a prelander exists:
- t.me links are shadowbanned/clipped in TikTok, Instagram Reels, YouTube Shorts, Reddit, X.
- A prelander on your own domain (Cloudflare Pages / Vercel / Nginx) breaks the bridge: traffic
  lands on a sub-40KB mobile-first page -> one tap -> tg://resolve?domain=<BOT>&start=scene_<slug>_<utm>
- Full UTM + partner<id> attribution is propagated through URLSearchParams and ends up in
  app/bot/deeplink.py -> source_tag + referrer_user_id.

Output layout (per scene × per language):
  data/traffic_pack_week1/prelanders/<slug>_<lang>/
    ├── index.html
    ├── avatar.jpg        (blurred poster from data/promo/, reused)
    └── tease.ogg         (4-sec voice note placeholder)

CLI:
  python -m traffic_infra.prelander.build_prelanders --out data/traffic_pack_week1/prelanders [--bot VelvetPulseBot]
"""
from __future__ import annotations

import argparse
import base64
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from app.config import BASE_DIR, DATA_DIR, settings

PROMO_DIR = DATA_DIR / "promo"
DEFAULT_OUT_DIR = DATA_DIR / "traffic_pack_week1" / "prelanders"


@dataclass(frozen=True)
class SceneSpec:
    slug: str
    name: str
    poster_file_ru: str
    poster_file_en: str
    audio_tease_file: str  # short ogg; falls back to generated silence if missing
    hook_ru: str
    hook_en: str


SCENES: Tuple[SceneSpec, ...] = (
    SceneSpec(
        slug="strict_boss",
        name="Victoria",
        poster_file_ru="poster_ru_4_scene_strict_boss_tg.jpg",
        poster_file_en="poster_en_1_scene_strict_boss_shorts.jpg",
        audio_tease_file="voice_tease_strict_boss.ogg",
        hook_ru="Виктория только что заперла дверь кабинета и записала тебе голосовое. Послушать прямо сейчас?",
        hook_en="Victoria just locked her office door and recorded a voice note for you. Listen now?",
    ),
    SceneSpec(
        slug="late_neighbor",
        name="Alina",
        poster_file_ru="poster_ru_5_scene_late_neighbor_ru.jpg",
        poster_file_en="poster_en_2_scene_late_neighbor_reels.jpg",
        audio_tease_file="voice_tease_late_neighbor.ogg",
        hook_ru="«Открой дверь, у меня заело замок…» — Алина уже стоит на твоей площадке.",
        hook_en="\"The lock is jammed… can I come in just for a minute?\" — Alina is at your door.",
    ),
    SceneSpec(
        slug="midnight_ex",
        name="Milena",
        poster_file_ru="poster_ru_6_scene_midnight_ex_ru.jpg",
        poster_file_en="poster_en_3_scene_midnight_ex_reddit.jpg",
        audio_tease_file="voice_tease_midnight_ex.ogg",
        hook_ru="«Знаю, что три часа ночи. Но сегодня я не могу спать одна…»",
        hook_en="\"I know it's 3 a.m. I just couldn't sleep alone tonight…\"",
    ),
)


# Ultra-light, inlined CSS mobile-first template. Under 40KB with inlined avatar for first-paint.
_HTML_TEMPLATE = """<!doctype html>
<html lang="{lang}"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<meta name="robots" content="index,follow">
<meta name="theme-color" content="#0b0b0f">
<title>{meta_title}</title>
<meta name="description" content="{meta_desc}">
<meta property="og:title" content="{meta_title}">
<meta property="og:description" content="{meta_desc}">
<meta property="og:image" content="avatar.jpg">
<style>
  :root{{--ink:#f8f3ee;--bg:#0b0b0f;--accent:#e24e6a;--muted:#8d8a95}}
  *{{box-sizing:border-box}}html,body{{margin:0;height:100%;background:var(--bg);color:var(--ink);
  font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Inter",system-ui,sans-serif;
  -webkit-font-smoothing:antialiased;overscroll-behavior-y:none;touch-action:manipulation}}
  main{{min-height:100%;display:flex;flex-direction:column;align-items:center;justify-content:space-between;padding:20px 18px 24px;position:relative;overflow:hidden}}
  .noise{{position:absolute;inset:0;pointer-events:none;background:radial-gradient(1200px 500px at 50% -10%,rgba(226,78,106,.22),transparent 60%),radial-gradient(900px 400px at 0% 100%,rgba(90,70,220,.18),transparent 60%);z-index:0}}
  .age{{position:absolute;top:14px;right:16px;border:1px solid #30303a;border-radius:999px;font-size:11px;padding:4px 9px;letter-spacing:.08em;color:var(--muted);z-index:2}}
  .wrap{{z-index:1;display:flex;flex-direction:column;align-items:center;gap:16px;width:100%}}
  .ava{{width:168px;height:168px;border-radius:50%;object-fit:cover;filter:blur(2.5px) brightness(.85);box-shadow:0 0 0 4px rgba(226,78,106,.3),0 10px 60px rgba(226,78,106,.25);animation:pulse 2.8s ease-in-out infinite}}
  @keyframes pulse{{0%,100%{{transform:scale(1);box-shadow:0 0 0 4px rgba(226,78,106,.3),0 10px 60px rgba(226,78,106,.25)}}50%{{transform:scale(1.035);box-shadow:0 0 0 8px rgba(226,78,106,.15),0 14px 72px rgba(226,78,106,.35)}}}}
  h1{{font-size:22px;line-height:1.25;text-align:center;margin:4px 8px 0;font-weight:700;letter-spacing:-.01em}}
  .hint{{color:var(--muted);font-size:14px;text-align:center;margin:-4px 8px 0;max-width:320px}}
  .player{{width:100%;max-width:340px;background:linear-gradient(180deg,#191922,#121218);border:1px solid #2a2a35;border-radius:18px;padding:14px;display:flex;align-items:center;gap:12px}}
  .play{{width:48px;height:48px;border-radius:50%;background:var(--accent);border:0;display:flex;align-items:center;justify-content:center;flex:0 0 48px;color:#fff;font-size:22px}}
  .bar{{flex:1;height:24px;position:relative;background:#22222c;border-radius:6px;overflow:hidden}}
  .bar::after{{content:"";display:block;position:absolute;left:0;top:0;bottom:0;width:0;background:linear-gradient(90deg,#e24e6a,#f58a7c);transition:width .1s linear}}
  audio{{display:none}}
  .time{{color:var(--muted);font-variant-numeric:tabular-nums;font-size:12px;min-width:36px;text-align:right}}
  .cta{{display:block;width:100%;max-width:340px;background:linear-gradient(180deg,#e24e6a,#b3254a);color:#fff;text-align:center;text-decoration:none;font-weight:700;font-size:16px;padding:16px;border-radius:14px;box-shadow:0 10px 28px rgba(226,78,106,.35);letter-spacing:.01em}}
  .cta small{{display:block;opacity:.85;font-weight:500;font-size:12px;margin-top:4px}}
  footer{{z-index:1;color:var(--muted);font-size:11px;text-align:center;margin-top:16px}}
  footer a{{color:var(--muted)}}
</style></head>
<body>
<main>
  <div class="noise"></div>
  <span class="age">21+ · adults only</span>
  <div class="wrap">
    <img class="ava" src="avatar.jpg" alt="">
    <h1>{hook}</h1>
    <p class="hint">{sub_hint}</p>
    <div class="player" aria-label="voice preview">
      <button class="play" id="pbtn" aria-label="play">▶</button>
      <div class="bar" id="bar"></div>
      <span class="time" id="time">0:00</span>
      <audio id="a" preload="none" src="tease.ogg"></audio>
    </div>
    <a class="cta" id="cta" href="#">{cta_main}
      <small>{cta_sub}</small>
    </a>
  </div>
  <footer>
    {footer_line}
  </footer>
</main>
<script>
(function(){{
  var P=document.getElementById("pbtn"),A=document.getElementById("a"),B=document.getElementById("bar"),T=document.getElementById("time");
  function fmt(s){{s=s|0;return (s/60|0)+":"+(("0"+(s%60)).slice(-2));}}
  P.addEventListener("click",function(){{if(A.paused){{A.play();P.textContent="❚❚";}}else{{A.pause();P.textContent="▶";}}}});
  A.addEventListener("timeupdate",function(){{var p=A.duration?A.currentTime/A.duration:0;B.style.setProperty("--p",p);B.firstChild;B.innerHTML="";var fill=document.createElement("div");fill.style.cssText="position:absolute;inset:0 "+(100-p*100)+"% 0 0;background:linear-gradient(90deg,#e24e6a,#f58a7c)";B.appendChild(fill);T.textContent=fmt(A.currentTime);}});
  A.addEventListener("ended",function(){{P.textContent="▶";}});
  // Attribution bridge: query (utm_source + partner<id>) -> Telegram Deep-Link, with an https fallback.
  var q=new URLSearchParams(location.search);
  var utm=(q.get("utm_source")||q.get("src")||"prelander").replace(/[^a-zA-Z0-9_-]/g,"").slice(0,64);
  var pid=parseInt(q.get("partner")||q.get("sub_id")||"0",10);
  var start="scene_{slug}_"+utm+(pid>0?("_partner"+pid):"");
  var tgDeep="tg://resolve?domain={bot}&start="+encodeURIComponent(start);
  var tgHttps="https://t.me/{bot}?start="+encodeURIComponent(start);
  var cta=document.getElementById("cta");
  cta.href=tgDeep;
  cta.addEventListener("click",function(ev){{ev.preventDefault();var t=Date.now();window.location.href=tgDeep;setTimeout(function(){{if(Date.now()-t<700){{window.location.href=tgHttps;}}}},380);}});
}})();
</script>
</body></html>
"""


def _poster_path(scene: SceneSpec, lang: str) -> Path:
    if lang == "ru":
        return PROMO_DIR / scene.poster_file_ru
    return PROMO_DIR / scene.poster_file_en


def _ensure_audio_tease(out_dir: Path, scene: SceneSpec) -> Path:
    """Ensure tease.ogg exists at out_dir; synthesize a minimal silent OGG placeholder if the asset is missing."""
    src_audio = PROMO_DIR / scene.audio_tease_file
    dst_audio = out_dir / "tease.ogg"
    if src_audio.exists():
        shutil.copyfile(src_audio, dst_audio)
        return dst_audio
    # Minimal valid OGG Opus placeholder (silent 1-sec) — base64-embedded to keep the repo self-contained.
    silent_ogg_b64 = (
        "T2dnUwACAAAAAAAAAAAiTnqNAAAAAEm0dy8BE09wdXNIZWFkAQE4AYC7AAAAAABPZ2dTAAAAAAAAAAAAIk56j"
        "QEAAAC5tB8tAS9PcHVzVGFncwYAAABMYXZmNjECAAAACgAAAHRpdGxlPXRlYXNlCwAAAGFydGlzdD12ZWx2ZXR"
        "PZ2dTAAD4AQAAAAAAACJOeo0CAAAAZYHdcAEzaAgDu19fP0tRJNbfJTtO"
    )
    dst_audio.write_bytes(base64.b64decode(silent_ogg_b64))
    return dst_audio


def _build_hook_block(scene: SceneSpec, lang: str) -> Dict[str, str]:
    if lang == "ru":
        return {
            "meta_title": f"Голосовое от {scene.name} · 21+",
            "meta_desc": scene.hook_ru,
            "hook": scene.hook_ru,
            "sub_hint": "4-секундный тизер. Ответить ей — в Telegram в один тап.",
            "cta_main": f"Ответить {scene.name} в Telegram",
            "cta_sub": "Откроется в приложении Telegram (21+)",
            "footer_line": "© VelvetPulse 21+. Персонажи — вымышленные взрослые.",
        }
    return {
        "meta_title": f"Voice from {scene.name} · 21+",
        "meta_desc": scene.hook_en,
        "hook": scene.hook_en,
        "sub_hint": "4-second tease. Reply inside Telegram in one tap.",
        "cta_main": f"Reply to {scene.name} on Telegram",
        "cta_sub": "Opens the Telegram app (21+)",
        "footer_line": "© VelvetPulse 21+. All characters are fictional adults.",
    }


def build_single_prelander(
    scene: SceneSpec,
    lang: str,
    out_root: Path,
    bot_username: Optional[str] = None,
) -> Path:
    """Render one prelander directory for (scene, lang). Returns its index.html path."""
    out_dir = out_root / f"{scene.slug}_{lang}"
    out_dir.mkdir(parents=True, exist_ok=True)

    poster_src = _poster_path(scene, lang)
    poster_dst = out_dir / "avatar.jpg"
    if poster_src.exists():
        shutil.copyfile(poster_src, poster_dst)
    else:
        poster_dst.write_bytes(b"")  # Caller may plug a real asset later; keep the page shape consistent.

    _ensure_audio_tease(out_dir, scene)

    hook = _build_hook_block(scene, lang)
    html = _HTML_TEMPLATE.format(
        lang=lang,
        slug=scene.slug,
        bot=(bot_username or settings.bot_username),
        **hook,
    )
    index_path = out_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")
    return index_path


def build_prelander_set(
    out_root: Path = DEFAULT_OUT_DIR,
    languages: Iterable[str] = ("ru", "en"),
    bot_username: Optional[str] = None,
) -> List[Path]:
    """Build the full RU+EN prelander matrix for every scene in SCENES."""
    out_root.mkdir(parents=True, exist_ok=True)
    produced: List[Path] = []
    for scene in SCENES:
        for lang in languages:
            produced.append(build_single_prelander(scene, lang, out_root, bot_username=bot_username))
    return produced


def _cli() -> None:
    parser = argparse.ArgumentParser(description="VelvetPulse edge pre-lander generator")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR, help="Output root directory")
    parser.add_argument("--bot", type=str, default=None, help="Override bot username (default: config.bot_username)")
    parser.add_argument("--lang", type=str, default="all", choices=("all", "ru", "en"))
    args = parser.parse_args()
    langs = ("ru", "en") if args.lang == "all" else (args.lang,)
    paths = build_prelander_set(out_root=args.out, languages=langs, bot_username=args.bot)
    for p in paths:
        size_kb = p.stat().st_size / 1024
        try:
            label = str(p.relative_to(BASE_DIR))
        except ValueError:
            label = str(p)
        print(f"  ✓ {label}  ({size_kb:.1f} KB)")


if __name__ == "__main__":
    _cli()
