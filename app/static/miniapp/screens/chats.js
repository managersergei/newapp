/* screens/chats.js — list of active conversations
 * ------------------------------------------------------- */

import { esc, h, store, timeAgo } from "../util.js";
import { navigate } from "../router.js";

const CHATS_KEY = "vp.chats";  // { slug: { lastLine, ts, unread } }

export function recordChat(slug, { lastLine, mine = false } = {}) {
  const all = store.get(CHATS_KEY, {}) || {};
  const entry = all[slug] || { unread: 0 };
  entry.lastLine = lastLine || entry.lastLine || "";
  entry.ts = Date.now();
  if (!mine) entry.unread = (entry.unread || 0) + (lastLine ? 1 : 0);
  all[slug] = entry;
  store.set(CHATS_KEY, all);
}

export function markRead(slug) {
  const all = store.get(CHATS_KEY, {}) || {};
  if (all[slug]) { all[slug].unread = 0; store.set(CHATS_KEY, all); }
}

export function renderChats(root, ctx) {
  const { t, isRu, personas } = ctx;
  const all = store.get(CHATS_KEY, {}) || {};
  const byId = Object.fromEntries(personas.map((p) => [p.slug, p]));
  const pName = (p) => (isRu ? p.name_ru : p.name_en) || "—";

  const entries = Object.entries(all)
    .filter(([slug]) => byId[slug])
    .sort((a, b) => (b[1].ts || 0) - (a[1].ts || 0));

  const rows = entries.length ? entries.map(([slug, meta]) => {
    const p = byId[slug];
    const initial = (pName(p) || "?").slice(0, 1).toUpperCase();
    return `
      <div class="chat-row" data-slug="${esc(slug)}" role="button" tabindex="0"
           aria-label="${esc(pName(p))}">
        <div class="chat-row__thumb">
          ${p.avatar_url ? `<img src="${esc(p.avatar_url)}" alt="" />` : esc(initial)}
        </div>
        <div class="chat-row__body">
          <div class="chat-row__name">
            <span>${esc(pName(p))}</span>
            <span class="chat-row__time">${esc(timeAgo(meta.ts, isRu))}</span>
          </div>
          <div class="chat-row__last">${esc(meta.lastLine || t.emptyChat)}</div>
        </div>
        ${meta.unread ? `<span class="chat-row__unread">${meta.unread}</span>` : `<span></span>`}
      </div>`;
  }).join("") : `
    <div class="empty">
      <span class="emoji">💌</span>
      <div class="title">${esc(t.chatsEmpty)}</div>
      <button class="btn mt-3" id="chats-browse">${esc(t.navGirls)}</button>
    </div>`;

  root.innerHTML = `
    <header class="scr-head">
      <div class="eyebrow">${esc(t.chatsEyebrow)}</div>
      <h1 class="title">${esc(t.chatsTitle)}</h1>
    </header>
    <section class="chats-list">${rows}</section>`;

  root.querySelectorAll("[data-slug]").forEach((el) => {
    const go = () => { h.light(); navigate(`/chat/${encodeURIComponent(el.dataset.slug)}`); };
    el.addEventListener("click", go);
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); go(); }
    });
  });
  root.querySelector("#chats-browse")?.addEventListener("click", () => {
    h.light(); navigate("/");
  });
}
