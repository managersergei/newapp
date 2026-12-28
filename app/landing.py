"""Server-rendered public pages: event room prelanding and city afisha.

All dynamic values are HTML-escaped. The room counter only shows real joins.
"""
from __future__ import annotations

import json
from html import escape
from typing import Any

from app.collectors.afisha_harvester import DEMO_SOURCE, SOURCE_LABELS
from app.common import (
    CATEGORY_LABELS,
    bot_username,
    build_start_param,
    bot_web_link,
    city_name,
    city_page_url,
    people_count_text,
    plural_ru,
    public_base_url,
    room_url,
    sanitize_token,
)
from app.config import settings


GENDER_CHOICES: tuple[tuple[str, str], ...] = (
    ("f", "Девушка"),
    ("m", "Парень"),
    ("x", "Не важно"),
)
GOAL_CHOICES: tuple[tuple[str, str, str], ...] = (
    ("pair", "Пару 1-на-1", "Пойти вдвоём"),
    ("group", "Компанию 3-4 чел.", "Собраться небольшой группой"),
)
SHARE_UTM = "share"

_BASE_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html{-webkit-text-size-adjust:100%}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;
background:#0b0a16;color:#fff;min-height:100vh;line-height:1.4;
background-image:radial-gradient(circle at 90% 0%,rgba(124,108,255,.38),transparent 46%),
radial-gradient(circle at 0% 60%,rgba(255,92,122,.20),transparent 42%)}
a{color:inherit}
.wrap{max-width:520px;margin:0 auto;padding:20px 18px 40px}
.brand{font-weight:800;letter-spacing:.32em;font-size:13px;display:flex;justify-content:space-between;
align-items:center;margin-bottom:22px}
.tag{display:inline-block;letter-spacing:.04em;font-size:12px;font-weight:700;padding:6px 12px;
border-radius:999px;border:1px solid #7c6cff;background:#1b1838;text-transform:uppercase}
h1{font-size:28px;line-height:1.15;margin:14px 0 14px;overflow-wrap:anywhere}
.meta{list-style:none;color:#c4c6dc;font-size:15px;margin-bottom:16px}
.meta li{padding:3px 0;overflow-wrap:anywhere}
.meta b{color:#fff;font-weight:600}
.counter{background:#1b1838;border:1px solid #3a3470;border-radius:16px;padding:14px 16px;
font-weight:700;font-size:16px;margin-bottom:20px}
.counter span{color:#ff5c7a}
.note{color:#a9abc6;font-size:13px;margin-bottom:18px}
.step{margin-bottom:18px}
.step h2{font-size:14px;text-transform:uppercase;letter-spacing:.08em;color:#a9abc6;margin-bottom:10px}
.choices{display:grid;gap:10px}
.choices.three{grid-template-columns:repeat(3,1fr)}
.choices input{position:absolute;opacity:0;pointer-events:none}
.choices label{display:block;cursor:pointer;border:2px solid #3a3470;border-radius:16px;
padding:14px 12px;text-align:center;font-weight:700;font-size:16px;background:#151330;
transition:border-color .15s,background .15s;min-height:54px}
.choices label small{display:block;font-weight:400;color:#a9abc6;font-size:13px;margin-top:2px}
.choices input:checked+label{border-color:#ff5c7a;background:#2a1c3c}
.choices input:focus-visible+label{outline:3px solid #7c6cff;outline-offset:2px}
.btn{display:block;width:100%;border:0;border-radius:16px;padding:17px 16px;font-size:17px;
font-weight:800;color:#fff;background:#ff5c7a;cursor:pointer;text-align:center;text-decoration:none}
.btn.secondary{background:#1b1838;border:2px solid #7c6cff;margin-top:10px}
.btn[disabled]{opacity:.6;cursor:wait}
.panel{display:none;background:#151330;border:1px solid #3a3470;border-radius:18px;padding:18px;margin-top:18px}
.panel.on{display:block}
.panel p{margin-bottom:12px;color:#c4c6dc;font-size:15px}
.err{color:#ffb0bd;font-size:14px;margin-top:10px;min-height:20px}
.foot{margin-top:26px;color:#8587a6;font-size:12px}
.foot a{color:#c4c6dc}
.rooms{display:grid;gap:12px;margin-top:6px}
.room{display:block;text-decoration:none;background:#151330;border:1px solid #3a3470;border-radius:18px;
padding:16px}
.room h3{font-size:18px;margin:10px 0 6px;overflow-wrap:anywhere}
.room p{color:#c4c6dc;font-size:14px;overflow-wrap:anywhere}
.room .status{color:#ff5c7a;font-weight:700;font-size:14px;margin-top:8px}
.share{background:none;border:0;color:#c4c6dc;font-size:14px;text-decoration:underline;cursor:pointer;
padding:10px 0;margin-top:8px;font-family:inherit}
.privacy{color:#8587a6;font-size:12px;margin-top:12px}
.privacy a{color:#c4c6dc}
"""


def counter_text(count: int) -> str:
    """Honest counter line: only real joins are ever reported."""
    count = int(count or 0)
    if count <= 0:
        return "Комната только открылась: будь первым, кто ищет компанию на этот ивент"
    verb = plural_ru(count, "ищет", "ищут", "ищут")
    return f"Уже {people_count_text(count)} {verb} компанию на этот ивент"


def _page(
    title: str,
    body: str,
    script: str = "",
    *,
    description: str = "",
    canonical: str = "",
    image: str = "",
    noindex: bool = False,
) -> str:
    script_tag = f"<script>{script}</script>" if script else ""
    head = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">',
        '<meta name="theme-color" content="#0b0a16">',
        f"<title>{escape(title)}</title>",
        f'<meta property="og:title" content="{escape(title, quote=True)}">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Connectica">',
    ]
    if description:
        head.append(f'<meta name="description" content="{escape(description, quote=True)}">')
        head.append(f'<meta property="og:description" content="{escape(description, quote=True)}">')
    if canonical:
        head.append(f'<link rel="canonical" href="{escape(canonical, quote=True)}">')
        head.append(f'<meta property="og:url" content="{escape(canonical, quote=True)}">')
    if image:
        head.append(f'<meta property="og:image" content="{escape(image, quote=True)}">')
        head.append('<meta property="og:image:width" content="1200">')
        head.append('<meta property="og:image:height" content="630">')
        head.append('<meta name="twitter:card" content="summary_large_image">')
    if noindex:
        head.append('<meta name="robots" content="noindex">')
    return (
        "<!doctype html>"
        f'<html lang="ru"><head>{"".join(head)}'
        f"<style>{_BASE_CSS}</style></head>"
        f'<body><main class="wrap">{body}</main>{script_tag}</body></html>'
    )


def _privacy_html() -> str:
    text = (
        "Кнопка ведёт в Telegram-бота Connectica. Здесь мы сохраняем только выбранные варианты "
        "и источник перехода, без имени и контактов."
    )
    link = (settings.PRIVACY_URL or "").strip()
    if link.startswith(("https://", "http://")):
        text += f' <a href="{escape(link, quote=True)}" rel="noopener">Политика конфиденциальности</a>'
    return f'<p class="privacy">{text}</p>'


_JOIN_SCRIPT = """
(function(){
  var form=document.getElementById('join');
  if(!form||!window.fetch){return;}
  var btn=document.getElementById('go');
  var err=document.getElementById('err');
  var panel=document.getElementById('open');
  var appLink=document.getElementById('open-app');
  var webLink=document.getElementById('open-web');
  var counter=document.getElementById('counter');
  var busy=false;
  function picked(name){var el=form.querySelector('input[name="'+name+'"]:checked');return el?el.value:'';}
  function androidIntent(deep,web){
    var rest=deep.replace(/^tg:\\/\\//,'');
    return 'intent://'+rest+'#Intent;scheme=tg;package=org.telegram.messenger;'+
      'S.browser_fallback_url='+encodeURIComponent(web)+';end';
  }
  function openTelegram(data){
    var isAndroid=/Android/i.test(navigator.userAgent);
    var appUrl=isAndroid?androidIntent(data.tg_deep_link,data.redirect_url):data.tg_deep_link;
    appLink.setAttribute('href',appUrl);
    webLink.setAttribute('href',data.redirect_url);
    if(counter&&data.counter_text){counter.textContent=data.counter_text;}
    panel.className='panel on';
    panel.scrollIntoView({behavior:'smooth',block:'center'});
    var left=false;
    document.addEventListener('visibilitychange',function(){if(document.hidden){left=true;}});
    window.addEventListener('pagehide',function(){left=true;});
    window.location.href=appUrl;
    setTimeout(function(){if(!left&&!document.hidden){window.location.href=data.redirect_url;}},1600);
  }
  function submit(){
    if(busy){return;}
    var gender=picked('gender'),goal=picked('goal');
    if(!gender||!goal){err.textContent='Выбери оба пункта: кто ты и кого ищешь';return;}
    busy=true;btn.disabled=true;err.textContent='';
    fetch(form.getAttribute('action'),{
      method:'POST',
      headers:{'Content-Type':'application/json','Accept':'application/json'},
      body:JSON.stringify({gender:gender,goal:goal,utm:form.elements.utm.value})
    }).then(function(r){
        if(r.status===429||r.status===410){var e=new Error('http '+r.status);e.keep=r.status;throw e;}
        if(!r.ok){throw new Error('http '+r.status);}
        return r.json();
      })
      .then(openTelegram)
      .catch(function(e){
        busy=false;btn.disabled=false;
        if(e&&e.keep===429){err.textContent='Слишком много попыток. Попробуй ещё раз через минуту';return;}
        if(e&&e.keep===410){err.textContent='Это событие уже прошло. Посмотри другие комнаты города';return;}
        form.removeEventListener('submit',onSubmit);form.submit();
      });
  }
  function onSubmit(e){e.preventDefault();submit();}
  form.addEventListener('submit',onSubmit);
  var goals=form.querySelectorAll('input[name="goal"]');
  for(var i=0;i<goals.length;i++){
    goals[i].addEventListener('change',function(){if(picked('gender')){submit();}});
  }
})();
(function(){
  var share=document.getElementById('share');
  if(!share){return;}
  var url=share.getAttribute('data-url'),title=share.getAttribute('data-title');
  share.addEventListener('click',function(){
    if(navigator.share){navigator.share({title:title,url:url}).catch(function(){});return;}
    if(navigator.clipboard&&navigator.clipboard.writeText){
      navigator.clipboard.writeText(url).then(function(){share.textContent='Ссылка скопирована';});
      return;
    }
    window.prompt('Ссылка на комнату',url);
  });
})();
"""


def _meta_html(event: dict[str, Any]) -> str:
    rows = [
        ("Когда", event.get("starts_at_text")),
        ("Где", event.get("venue")),
        ("Вход", event.get("price_text")),
    ]
    return "".join(f"<li><b>{escape(label)}:</b> {escape(str(value))}</li>" for label, value in rows if value)


def _source_link(event: dict[str, Any]) -> str:
    """Link back to the place the event facts were taken from."""
    event_url = str(event.get("event_url") or "")
    if not event_url.startswith(("https://", "http://")):
        return ""
    source = str(event.get("source") or "")
    label = SOURCE_LABELS.get(source) if source not in (DEMO_SOURCE, "manual") else None
    text = f"Источник: {label}" if label else "Подробнее о событии"
    return f'<a href="{escape(event_url, quote=True)}" rel="noopener nofollow">{escape(text)}</a>'


def _room_description(event: dict[str, Any]) -> str:
    parts = [str(event.get("starts_at_text") or ""), str(event.get("venue") or "")]
    facts = ", ".join(part for part in parts if part)
    return f"{facts}. Найди пару или компанию на этот ивент и приходите вместе.".lstrip(". ")


def render_event_page(event: dict[str, Any], utm: str = "direct") -> str:
    """Mobile prelanding of one event room with the two-tap choice form."""
    slug = str(event["slug"])
    utm = sanitize_token(utm)
    title = str(event.get("title") or "Ивент")
    category = CATEGORY_LABELS.get(str(event.get("category") or ""), "Ивент")
    city = str(event.get("city") or "")
    try:
        city_label = city_name(city)
    except ValueError:
        city_label = ""
    genders_html = "".join(
        f'<div><input type="radio" id="g-{code}" name="gender" value="{code}" required>'
        f'<label for="g-{code}">{escape(label)}</label></div>'
        for code, label in GENDER_CHOICES
    )
    goals_html = "".join(
        f'<div><input type="radio" id="t-{code}" name="goal" value="{code}" required>'
        f'<label for="t-{code}">{escape(label)}<small>{escape(hint)}</small></label></div>'
        for code, label, hint in GOAL_CHOICES
    )
    is_demo = event.get("source") == DEMO_SOURCE
    notes: list[str] = []
    if is_demo:
        notes.append("Это примерный формат выходных: точную площадку и время подтвердим в боте.")
    foot_parts = [part for part in (_source_link(event),) if part]
    foot_parts.append(
        f'Бот: <a href="{escape(_fallback_bot_link(slug, utm), quote=True)}">@{escape(bot_username())}</a>'
    )
    if city_label:
        foot_parts.append(f'<a href="/c/{escape(city, quote=True)}?utm={escape(utm, quote=True)}">Все комнаты города</a>')
    notes_html = "".join(f'<p class="note">{escape(note)}</p>' for note in notes)
    share_url = room_url(slug, SHARE_UTM)
    body = (
        f'<div class="brand"><span>CONNECTICA</span><span class="tag">{escape(category)}</span></div>'
        + (f'<p class="note">{escape(city_label)}</p>' if city_label else "")
        + f"<h1>{escape(title)}</h1>"
        f'<ul class="meta">{_meta_html(event)}</ul>'
        f'<div class="counter"><span id="counter">{escape(counter_text(event.get("solo_match_count") or 0))}</span></div>'
        f"{notes_html}"
        f'<form id="join" method="post" action="/e/{escape(slug, quote=True)}/join">'
        f'<input type="hidden" name="utm" value="{escape(utm, quote=True)}">'
        '<section class="step"><h2>1. Кто ты</h2>'
        f'<div class="choices three">{genders_html}</div></section>'
        '<section class="step"><h2>2. Кого ищешь</h2>'
        f'<div class="choices">{goals_html}</div></section>'
        '<button class="btn" id="go" type="submit">Найти компанию в Telegram</button>'
        '<p class="err" id="err" role="alert"></p>'
        "</form>"
        '<section class="panel" id="open" aria-live="polite">'
        "<p>Открываем Telegram. Если приложение не открылось само, нажми кнопку ниже.</p>"
        '<a class="btn" id="open-app" href="#">Открыть в приложении Telegram</a>'
        '<a class="btn secondary" id="open-web" href="#">Открыть через браузер</a>'
        "</section>"
        f'<button class="share" id="share" type="button" data-url="{escape(share_url, quote=True)}" '
        f'data-title="{escape(title, quote=True)}">Позвать друга в эту комнату</button>'
        f"{_privacy_html()}"
        f'<p class="foot">{" | ".join(foot_parts)}</p>'
    )
    return _page(
        f"{title} | Connectica",
        body,
        _JOIN_SCRIPT,
        description=_room_description(event),
        canonical=f"{public_base_url()}/e/{slug}",
        image=f"{public_base_url()}/e/{slug}/og.png",
        noindex=is_demo,
    )


def _fallback_bot_link(slug: str, utm: str) -> str:
    """Plain link to the bot for the footer; a long traffic label is dropped rather than breaking the page."""
    for parts in ((utm,), ()):
        try:
            return bot_web_link(build_start_param(slug, *parts))
        except ValueError:
            continue
    return f"https://t.me/{bot_username()}"


def render_room_closed(event: dict[str, Any]) -> str:
    """Page of a room whose event is over: no join form, a way to the city's open rooms."""
    title = str(event.get("title") or "Ивент")
    city = str(event.get("city") or "")
    try:
        city_link = f'<a class="btn" href="/c/{escape(city, quote=True)}">Открытые комнаты: {escape(city_name(city))}</a>'
    except ValueError:
        city_link = ""
    body = (
        '<div class="brand"><span>CONNECTICA</span></div>'
        f"<h1>{escape(title)}</h1>"
        f'<ul class="meta">{_meta_html(event)}</ul>'
        '<p class="note">Это событие уже прошло, комната закрыта. Посмотри, куда можно пойти в ближайшие дни.</p>'
        f"{city_link}"
        f'<a class="btn secondary" href="{escape(bot_web_link("start"), quote=True)}">Открыть бота в Telegram</a>'
    )
    return _page(f"{title} | Connectica", body, noindex=True)


def render_city_page(city: str, events: list[dict[str, Any]], utm: str = "direct") -> str:
    """Public list of open event rooms of a city, soonest first."""
    utm = sanitize_token(utm)
    label = city_name(city)
    cards: list[str] = []
    for event in events:
        count = int(event.get("solo_match_count") or 0)
        status = counter_text(count) if count > 0 else "Комната открыта"
        category = CATEGORY_LABELS.get(str(event.get("category") or ""), "Ивент")
        meta = " | ".join(
            str(part) for part in (event.get("starts_at_text"), event.get("venue")) if part
        )
        cards.append(
            f'<a class="room" href="/e/{escape(str(event["slug"]), quote=True)}?utm={escape(utm, quote=True)}">'
            f'<span class="tag">{escape(category)}</span>'
            f"<h3>{escape(str(event.get('title') or 'Ивент'))}</h3>"
            f"<p>{escape(meta)}</p>"
            f'<p class="status">{escape(status)}</p></a>'
        )
    rooms_html = "".join(cards) or '<p class="note">Комнаты на ближайшие дни скоро появятся.</p>'
    all_demo = bool(events) and all(ev.get("source") == DEMO_SOURCE for ev in events)
    demo_note = (
        '<p class="note">Пока это примерные форматы выходных: точные площадки и время подтвердим в боте.</p>'
        if all_demo else ""
    )
    body = (
        f'<div class="brand"><span>CONNECTICA</span><span class="tag">{escape(label)}</span></div>'
        "<h1>Куда не надо идти одному в ближайшие дни</h1>"
        '<p class="note">Выбери ивент, найди пару или компанию и приходите вместе.</p>'
        f"{demo_note}"
        f'<div class="rooms">{rooms_html}</div>'
        f'<p class="foot">Бот: @{escape(bot_username())}</p>'
    )
    return _page(
        f"{label}: куда сходить и с кем | Connectica",
        body,
        description=f"{label}: открытые комнаты ивентов. Найди пару или компанию и приходите вместе.",
        canonical=city_page_url(city, "direct").split("?")[0],
        noindex=all_demo or not events,
    )


def render_not_found() -> str:
    body = (
        '<div class="brand"><span>CONNECTICA</span></div>'
        "<h1>Такой комнаты нет</h1>"
        '<p class="note">Возможно, ивент уже прошёл или ссылка устарела.</p>'
        f'<a class="btn" href="{escape(bot_web_link("start"), quote=True)}">Открыть бота в Telegram</a>'
    )
    return _page("Комната не найдена | Connectica", body, noindex=True)
