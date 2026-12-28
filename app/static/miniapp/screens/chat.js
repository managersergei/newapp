/* screens/chat.js — single conversation, full-screen route
 * --------------------------------------------------------- */

import { api, esc, h, moodClass, store } from "../util.js";
import { back, navigate } from "../router.js";
import { markRead, recordChat } from "./chats.js";
import { openPaywall } from "./paywall.js";

const LOG_PREFIX = "vp.log.";

function logKey(slug) { return LOG_PREFIX + slug; }
function loadLog(slug) { return store.get(logKey(slug), []) || []; }
function saveLog(slug, log) { store.set(logKey(slug), log.slice(-50)); }

export async function renderChat(root, ctx, slug) {
  const { t, isRu, personas, user, refreshBoot, setMood } = ctx;
  const persona = personas.find((p) => p.slug === slug) || personas[0];
  if (!persona) { navigate("/", { replace: true }); return; }

  const pName = (p) => (isRu ? p.name_ru : p.name_en) || "—";
  markRead(slug);

  // local chat log (survives route changes)
  let log = loadLog(slug);
  let typing = false;
  let currentMood = log.filter((m) => m.role === "assistant").pop()?.mood || "";
  setMood?.(currentMood);

  // persona activation on the server — fire once, don't block render
  (async () => {
    try {
      const res = await api("/api/tma/select-persona", {
        method: "POST",
        body: JSON.stringify({ slug: persona.slug, scene_slug: "default" }),
      });
      if (res.opening_hook && log.length === 0) {
        log = [{ role: "assistant", text: res.opening_hook, mood: res.mood || currentMood }];
        saveLog(slug, log);
        currentMood = res.mood || currentMood;
        setMood?.(currentMood);
        recordChat(slug, { lastLine: res.opening_hook, mine: false });
        paintStream();
      }
      await refreshBoot?.();
    } catch (e) { /* noop */ }
  })();

  function paintHeader() {
    const level = user?.intimacy_level ?? ctx.boot?.relationship?.intimacy?.level ?? 1;
    const moodKey = currentMood ? moodClass(currentMood) : "";
    const moodLabel = currentMood ? esc(String(currentMood).toUpperCase()) : "—";
    root.querySelector("#chat-head").outerHTML = `
      <header class="chat-head ${moodKey}" id="chat-head">
        <button class="chat-head__back" aria-label="${esc(t.chatBack)}" id="chat-back">←</button>
        <div class="chat-head__title">
          <span class="chat-head__name">${esc(pName(persona))}, ${esc(persona.age)}</span>
          <span class="chat-head__meta">
            <span class="mood-dot" aria-hidden="true"></span>
            <span>${esc(t.moodLabel)}: ${moodLabel} · Lv ${esc(level)}</span>
          </span>
        </div>
        <span class="mood-pill">${esc(persona.archetype || "")}</span>
      </header>`;
    root.querySelector("#chat-back").addEventListener("click", () => { h.light(); back(); });
  }

  function bubble(m) {
    if (m.role === "user") {
      return `<div class="bubble bubble--him" aria-label="${esc(t.chatInput)}">
        ${esc(m.text)}
        <time class="bubble__time">${esc(m.time || "")}</time>
      </div>`;
    }
    const mood = m.mood ? `<span class="mood-pill bubble-mood ${moodClass(m.mood)}">
        <span class="mood-dot" aria-hidden="true"></span>${esc(String(m.mood).toUpperCase())}
      </span>` : "";
    const thought = m.thought_revealed && m.thought
      ? `<div class="thought-reveal">${esc(m.thought)}</div>` : "";
    const chips = (m.choices && m.choices.length) ? `
      <div class="chips-row chips-row--stream">
        ${m.choices.map((c, i) => `<button class="chip" data-choice="${i}">${esc(c)}</button>`).join("")}
      </div>` : "";
    const mind = m.has_thought && !m.thought_revealed && m.msg_id ? `
      <div class="chips-row chips-row--stream">
        <button class="chip chip--mind" data-reveal="${esc(m.msg_id)}">
          🫦 ${esc(t.readMind)} (${m.thought_cost === 0 ? esc(t.free) : (m.thought_cost || 1) + esc(t.energyCost)})
        </button>
      </div>` : "";
    const photo = m.photo ? `
      <figure class="chat-photo">
        <img src="${esc(m.photo.image_url)}" alt="${esc(m.photo.caption || "")}" />
        ${m.photo.is_unlocked ? "" : `<button class="btn btn--sm mt-2" data-unlock="${esc(m.photo.id)}" data-price="${esc(m.photo.star_price)}">${esc(t.unlockBtn)} (${esc(m.photo.star_price)} ⭐)</button>`}
      </figure>` : "";
    return `
      ${mood}
      <div class="bubble bubble--her">
        ${esc(m.text)}
        ${thought}
        <time class="bubble__time">${esc(m.time || "")}</time>
      </div>
      ${photo}
      ${chips}${mind}`;
  }

  function paintStream() {
    const stream = root.querySelector("#chat-stream");
    if (!stream) return;
    const emptyHtml = `<div class="empty"><span class="emoji">✨</span><div class="title">${esc(t.emptyChat)}</div></div>`;
    stream.innerHTML = (log.length ? log.map(bubble).join("") : emptyHtml)
      + (typing ? `<div class="typing"><span class="typing__dot"></span><span class="typing__dot"></span><span class="typing__dot"></span></div>` : "");
    stream.scrollTop = stream.scrollHeight;
    wire();
  }

  function wire() {
    root.querySelectorAll("[data-choice]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const lastAsst = [...log].reverse().find((m) => m.role === "assistant");
        const text = lastAsst?.choices?.[Number(btn.dataset.choice)];
        if (text) { send(text); h.light(); }
      });
    });
    root.querySelectorAll("[data-reveal]").forEach((btn) => {
      btn.addEventListener("click", () => reveal(Number(btn.dataset.reveal)));
    });
    root.querySelectorAll("[data-unlock]").forEach((btn) => {
      btn.addEventListener("click", () => startStarsCheckout("photo_unlock", Number(btn.dataset.unlock)));
    });
  }

  async function reveal(msgId) {
    try {
      h.light();
      const res = await api("/api/tma/reveal-thought", {
        method: "POST",
        body: JSON.stringify({ message_id: msgId }),
      });
      const target = log.find((m) => m.msg_id === msgId);
      if (target) { target.thought = res.inner_thought; target.thought_revealed = true; }
      saveLog(slug, log); paintStream();
      await refreshBoot?.();
      h.ok();
    } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
  }

  async function startStarsCheckout(code, vaultId) {
    try {
      const res = await api("/api/tma/checkout", {
        method: "POST",
        body: JSON.stringify({ product_code: code, provider: "tg_stars", vault_media_id: vaultId }),
      });
      const url = res.invoice_url || res.pay_url;
      if (url && window.Telegram?.WebApp?.openInvoice) {
        window.Telegram.WebApp.openInvoice(url, (st) => {
          if (st === "paid") { h.ok(); window.vpToast?.(t.ok, "ok"); refreshBoot?.(); }
        });
      } else if (url) window.open(url, "_blank");
    } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
  }

  async function send(text) {
    text = String(text || "").trim();
    if (!text) return;
    // energy=0 → paywall before send
    const bal = ctx.boot?.user?.energy_balance ?? 0;
    if (bal <= 0) { h.warn(); openPaywall(ctx); return; }

    const now = new Date();
    const hhmm = now.toTimeString().slice(0, 5);
    log.push({ role: "user", text, time: hhmm });
    saveLog(slug, log);
    typing = true;
    paintStream();
    recordChat(slug, { lastLine: text, mine: true });

    try {
      const res = await api("/api/tma/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      typing = false;
      log.push({
        role: "assistant",
        text: res.reply,
        msg_id: res.assistant_message_id,
        mood: res.mood,
        choices: res.suggested_choices || [],
        thought: res.inner_thought || null,
        has_thought: !!res.has_hidden_thought,
        thought_revealed: !!res.thought_revealed,
        thought_cost: res.thought_cost_energy ?? 1,
        photo: res.photo || null,
        time: new Date().toTimeString().slice(0, 5),
      });
      currentMood = res.mood || currentMood;
      setMood?.(currentMood);
      saveLog(slug, log);
      recordChat(slug, { lastLine: res.reply, mine: false });
      paintStream();
      paintHeader();
      await refreshBoot?.();
    } catch (e) {
      typing = false;
      paintStream();
      h.err();
      window.vpToast?.(e.message, "err");
    }
  }

  // layout
  root.innerHTML = `
    <div class="chat-screen">
      <header class="chat-head ${moodClass(currentMood)}" id="chat-head">
        <button class="chat-head__back" aria-label="${esc(t.chatBack)}" id="chat-back">←</button>
        <div class="chat-head__title">
          <span class="chat-head__name">${esc(pName(persona))}, ${esc(persona.age)}</span>
          <span class="chat-head__meta">
            <span class="mood-dot" aria-hidden="true"></span>
            <span>${esc(t.moodLabel)}: ${esc((currentMood || "—").toUpperCase())}</span>
          </span>
        </div>
        <span class="mood-pill">${esc(persona.archetype || "")}</span>
      </header>
      <div class="chat-stream" id="chat-stream" aria-live="polite"></div>
      <form class="chat-input-bar" id="chat-form">
        <input class="input" id="chat-input" autocomplete="off"
               placeholder="${esc(t.chatInput)} ${esc(pName(persona))}…"
               aria-label="${esc(t.chatInput)}" />
        <button class="btn" type="submit" aria-label="${esc(t.send)}">${esc(t.send)}</button>
      </form>
    </div>`;

  paintHeader();
  paintStream();

  root.querySelector("#chat-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const input = root.querySelector("#chat-input");
    const text = input.value.trim();
    input.value = "";
    send(text);
  });
}
