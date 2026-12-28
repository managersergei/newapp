const tg = window.Telegram?.WebApp;
tg?.ready?.();
tg?.expand?.();

const I18N = {
  ru: {
    galleryTitle: "Выбери спутницу на эту ночь",
    gallerySub: "Без корпоративной цензуры, с долговременной памятью, голосовыми с дыханием и единым лицом на всех селфи.",
    onlineWith: "На связи",
    emptyChat: "Напиши прямо здесь или в основном чате бота для голосовых с дыханием.",
    send: "Отправить",
    writeTo: "Написать",
    scene: "Сцена",
    activeChat: "Активный диалог",
    startChat: "Начать чат с",
    readMind: "🫦 Прочитать её мысли",
    thoughtCost: "(1 Energy)",
    thoughtFree: "(бесплатно)",
    moodLabel: "Настроение:",
    intiTitle: "Шкала близости и Память",
    intiSub: "Трёхуровневая память синхронизирует факты о тебе, локацию сцены и одежду героини.",
    locLabel: "Локация сцены",
    outfitLabel: "Одежда сейчас",
    dossierLabel: "Досье о тебе",
    giftBtn: "Подарить за",
    streakTitle: "Ежедневная серия",
    streakDays: "дн.",
    streakBest: "Лучшая",
    streakClaim: "Забрать награду",
    streakClaimed: "Уже забрал сегодня",
    streakNext: "Завтра:",
    streakDay7: "+ бесплатный Tease!",
    memoryTitle: "Дневник памяти",
    memorySub: "Что она помнит о тебе. Закреплённые факты всегда попадают в ответы.",
    memoryAdd: "Добавить факт",
    memoryPin: "Закрепить",
    memoryPinned: "📌",
    memoryDelete: "✕",
    memoryEmpty: "Пока ничего не сохранено. Поболтай с ней или добавь факт вручную.",
    memoryPlaceholder: "например: «я живу в Берлине и работаю архитектором»",
    vaultTitle: "18+ Private Photo Vault",
    vaultSub: "Двухконтурный сейф: защищает платежи Stars и хранит полные 18+ оригиналы без цензуры App Store.",
    reqSelfie: "Запросить новое приватное селфи",
    directorTitle: "Режиссёр ракурсов и образов",
    poseLabel: "Поза",
    outfitSelLabel: "Наряд",
    unlocked: "Открыто",
    unlockBtn: "Открыть",
    collectionLabel: "Коллекция",
    customTitle: "Конструктор своей девушки (21+)",
    customSub: "Задай внешность, характер и сценарий первой встречи (строго взрослые образы 21+).",
    createBtn: "Создать героиню (VIP / 15 Energy)",
    storeTitle: "VIP Безлимит и Партнёрка",
    storeSub: "Оплата в 1 клик через Stars, USDT/TON с бонусом энергии или СБП.",
    navGirls: "Девушки",
    navInti: "Близость",
    navVault: "18+ Vault",
    navCustom: "Создать",
    navStore: "VIP / 35%",
  },
  en: {
    galleryTitle: "Choose Your Companion Tonight",
    gallerySub: "Zero corporate censorship, persistent 3-layer memory, breathy voice notes, and consistent face selfies.",
    onlineWith: "Connected",
    emptyChat: "Message her right here or in the main Telegram bot chat for breathy voice notes.",
    send: "Send",
    writeTo: "Message",
    scene: "Scene",
    activeChat: "Active Session",
    startChat: "Start Chat with",
    readMind: "🫦 Read her mind",
    thoughtCost: "(1 Energy)",
    thoughtFree: "(free)",
    moodLabel: "Mood:",
    intiTitle: "Intimacy Engine & Memory",
    intiSub: "3-layer memory synchronizes your personal dossier, current scene location, and her outfit.",
    locLabel: "Scene Location",
    outfitLabel: "Current Outfit",
    dossierLabel: "What She Remembers",
    giftBtn: "Send Gift for",
    streakTitle: "Daily Check-In Streak",
    streakDays: "days",
    streakBest: "Best",
    streakClaim: "Claim reward",
    streakClaimed: "Already claimed today",
    streakNext: "Tomorrow:",
    streakDay7: "+ free Tease!",
    memoryTitle: "Memory Journal",
    memorySub: "What she remembers about you. Pinned facts always enter her replies.",
    memoryAdd: "Add fact",
    memoryPin: "Pin",
    memoryPinned: "📌",
    memoryDelete: "✕",
    memoryEmpty: "Nothing saved yet. Chat with her or add a fact manually.",
    memoryPlaceholder: "e.g. 'I live in Berlin and work as an architect'",
    vaultTitle: "18+ Private Photo Vault",
    vaultSub: "Two-Tier Vault Shield: protects Stars billing while serving uncensored 18+ originals inside WebView.",
    reqSelfie: "Request Fresh Private Selfie",
    directorTitle: "Pose & Wardrobe Director",
    poseLabel: "Pose",
    outfitSelLabel: "Outfit",
    unlocked: "Unlocked",
    unlockBtn: "Unlock",
    collectionLabel: "Collection",
    customTitle: "Custom Companion Builder (21+)",
    customSub: "Design appearance, personality, kinks, and opening scenario (strictly 21+ adult personas).",
    createBtn: "Create Companion (VIP / 15 Energy)",
    storeTitle: "VIP Unlimited & Affiliate",
    storeSub: "1-tap Telegram Stars checkout or CryptoPay USDT/TON with bonus energy.",
    navGirls: "Discover",
    navInti: "Intimacy",
    navVault: "18+ Vault",
    navCustom: "Builder",
    navStore: "VIP / 35%",
  },
};

const POSE_LABELS = {
  mirror_selfie: { ru: "Зеркальное селфи", en: "Mirror selfie" },
  bed_pov: { ru: "POV с кровати", en: "Bed POV" },
  steamy_shower: { ru: "Запотевший душ", en: "Steamy shower" },
  night_window: { ru: "Панорамное окно ночью", en: "Night window" },
  backseat_night: { ru: "Заднее сиденье ночью", en: "Backseat night" },
};
const OUTFIT_LABELS = {
  current: { ru: "Текущая одежда", en: "Current outfit" },
  black_sheer_lace: { ru: "Чёрное кружево", en: "Black sheer lace" },
  oversized_shirt: { ru: "Расстёгнутая рубашка", en: "Oversized shirt" },
  bath_towel: { ru: "Полотенце", en: "Bath towel" },
  silk_robe: { ru: "Шёлковый халат", en: "Silk robe" },
  evening_dress: { ru: "Вечернее платье", en: "Evening dress" },
};

const state = {
  tab: new URLSearchParams(window.location.search).get("tab") || "gallery",
  boot: null,
  vault: [],
  collection: null,
  poseCatalog: null,
  streak: null,
  memories: [],
  chatLog: [],
  pose: "",
  outfit: "",
  toast: "",
};

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg) {
  state.toast = msg;
  render();
  setTimeout(() => {
    state.toast = "";
    render();
  }, 3000);
}

async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (tg?.initData) headers["X-Telegram-Init-Data"] = tg.initData;
  const r = await fetch(path, { ...opts, headers });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `Error ${r.status}`);
  return data;
}

async function loadAll() {
  try {
    const [boot, vaultRes, daily, memories, poseCatalog] = await Promise.all([
      api("/api/tma/bootstrap"),
      api("/api/tma/vault"),
      api("/api/tma/daily").catch(() => null),
      api("/api/tma/memories").catch(() => ({ memories: [] })),
      api("/api/tma/vault/pose-catalog").catch(() => ({ poses: [], outfits: [] })),
    ]);
    state.boot = boot;
    state.vault = vaultRes.items || [];
    state.streak = daily;
    state.memories = memories.memories || [];
    state.poseCatalog = poseCatalog;
    render();
  } catch (e) {
    showToast(e.message);
  }
}

window.switchTab = (t) => {
  state.tab = t;
  render();
};

window.toggleLang = async () => {
  if (!state.boot) return;
  const next = state.boot.user.lang.startsWith("ru") ? "en" : "ru";
  try {
    await api("/api/tma/lang", { method: "POST", body: JSON.stringify({ lang: next }) });
    await loadAll();
  } catch (e) {
    showToast(e.message);
  }
};

window.selectPersona = async (slug, scene = "default") => {
  try {
    const res = await api("/api/tma/select-persona", {
      method: "POST",
      body: JSON.stringify({ slug, scene_slug: scene }),
    });
    if (res.opening_hook) state.chatLog = [{ role: "assistant", text: res.opening_hook }];
    await loadAll();
    showToast("OK");
  } catch (e) {
    showToast(e.message);
  }
};

function _applyAssistantResponse(res) {
  // Store the full assistant metadata so the chips + "read her mind" row render per bubble.
  state.chatLog.push({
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
  });
}

window.sendChat = async (ev) => {
  if (ev && ev.preventDefault) ev.preventDefault();
  const inp = document.getElementById("chat-input");
  const text = (inp?.value || "").trim();
  if (!text) return;
  inp.value = "";
  state.chatLog.push({ role: "user", text });
  render();
  try {
    const res = await api("/api/tma/chat", { method: "POST", body: JSON.stringify({ message: text }) });
    _applyAssistantResponse(res);
    await loadAll();
  } catch (e) {
    showToast(e.message);
  }
};

window.actChoice = async (choiceText) => {
  state.chatLog.push({ role: "user", text: choiceText });
  render();
  try {
    const res = await api("/api/tma/chat", { method: "POST", body: JSON.stringify({ message: choiceText }) });
    _applyAssistantResponse(res);
    await loadAll();
  } catch (e) {
    showToast(e.message);
  }
};

window.revealThought = async (msgId) => {
  try {
    const res = await api("/api/tma/reveal-thought", {
      method: "POST",
      body: JSON.stringify({ message_id: msgId }),
    });
    const target = state.chatLog.find((m) => m.msg_id === msgId);
    if (target) {
      target.thought = res.inner_thought;
      target.thought_revealed = true;
    }
    if (state.boot?.user) state.boot.user.energy_balance = res.energy_balance;
    render();
  } catch (e) {
    showToast(e.message);
  }
};

window.claimStreak = async () => {
  try {
    const res = await api("/api/tma/daily", { method: "POST" });
    if (res.claimed) {
      showToast(`+${res.reward_energy} Energy · ${res.streak_days} day streak`);
    } else {
      showToast("Already claimed today");
    }
    await loadAll();
  } catch (e) {
    showToast(e.message);
  }
};

window.addMemory = async (ev) => {
  if (ev && ev.preventDefault) ev.preventDefault();
  const form = ev?.target;
  const inp = form?.querySelector('[name="fact_text"]');
  const pinChk = form?.querySelector('[name="pin"]');
  const text = (inp?.value || "").trim();
  if (!text) return;
  try {
    await api("/api/tma/memories", {
      method: "POST",
      body: JSON.stringify({ fact_text: text, pin: !!pinChk?.checked }),
    });
    inp.value = "";
    if (pinChk) pinChk.checked = false;
    await loadAll();
    showToast("Added");
  } catch (e) {
    showToast(e.message);
  }
};

window.deleteMemory = async (id) => {
  try {
    await api(`/api/tma/memories/${id}`, { method: "DELETE" });
    await loadAll();
  } catch (e) {
    showToast(e.message);
  }
};

window.setPose = (pose) => {
  state.pose = state.pose === pose ? "" : pose;
  render();
};
window.setOutfit = (outfit) => {
  state.outfit = state.outfit === outfit ? "" : outfit;
  render();
};

window.requestVaultPhoto = async () => {
  try {
    const body = JSON.stringify({ pose: state.pose || null, outfit: state.outfit || null });
    const res = await api("/api/tma/vault/generate-preview", { method: "POST", body });
    state.collection = res.collection || null;
    await loadAll();
    const lang = state.boot?.user?.lang || "ru";
    const t = lang.startsWith("ru") ? I18N.ru : I18N.en;
    showToast(
      `${t.unlocked ? t.unlocked : "Added"} · ${t.collectionLabel}: ${res.collection?.unlocked || 0}/${res.collection?.total || 0}`
    );
  } catch (e) {
    showToast(e.message);
  }
};

window.startCheckout = async (code, provider = "tg_stars", vaultId = null) => {
  try {
    const res = await api("/api/tma/checkout", {
      method: "POST",
      body: JSON.stringify({ product_code: code, provider, vault_media_id: vaultId }),
    });
    const url = res.invoice_url || res.pay_url;
    if (provider === "tg_stars" && tg?.openInvoice && url?.startsWith("https://t.me/$")) {
      tg.openInvoice(url, (st) => {
        if (st === "paid") {
          showToast("Payment confirmed!");
          loadAll();
        }
      });
    } else if (url) {
      window.open(url, "_blank");
    }
  } catch (e) {
    showToast(e.message);
  }
};

window.submitCustom = async (ev) => {
  ev.preventDefault();
  const fd = new FormData(ev.target);
  try {
    await api("/api/tma/custom-persona", {
      method: "POST",
      body: JSON.stringify({
        name: fd.get("name"),
        age: Number(fd.get("age")),
        appearance: fd.get("appearance"),
        personality: fd.get("personality"),
        opening_hook: fd.get("opening_hook"),
      }),
    });
    state.tab = "gallery";
    await loadAll();
  } catch (e) {
    showToast(e.message);
  }
};

function _renderAssistantBubble(m, t) {
  const thoughtLine = m.thought_revealed && m.thought
    ? `<div class="thought-reveal"><em>${esc(m.thought)}</em></div>`
    : "";
  const moodBadge = m.mood ? `<span class="mood-badge">${esc(t.moodLabel)} ${esc(m.mood)}</span>` : "";
  const readMindBtn = m.has_thought && !m.thought_revealed && m.msg_id
    ? `<button class="chip chip-thought" onclick="revealThought(${m.msg_id})">${esc(t.readMind)} ${esc(m.thought_cost === 0 ? t.thoughtFree : t.thoughtCost)}</button>`
    : "";
  const chipsRow = (m.choices && m.choices.length)
    ? `<div class="chips-row">${m.choices.map((c) => `<button class="chip" onclick="actChoice(${JSON.stringify(c).replace(/"/g, '&quot;')})">${esc(c)}</button>`).join("")}</div>`
    : "";
  const photoCard = m.photo
    ? `<div class="chat-photo-card"><img src="${esc(m.photo.image_url)}" alt="${esc(m.photo.caption)}" />${m.photo.is_unlocked ? "" : `<button class="btn" style="margin-top:8px;padding:8px;font-size:12px" onclick="startCheckout('photo_unlock','tg_stars',${m.photo.id})">${esc(t.unlockBtn)} (${m.photo.star_price} Stars)</button>`}</div>`
    : "";
  return `
    <div class="bubble bubble-her">
      ${esc(m.text)}
      ${moodBadge}
      ${thoughtLine}
    </div>
    ${photoCard}
    ${(chipsRow || readMindBtn) ? `<div class="assistant-tools">${chipsRow}${readMindBtn}</div>` : ""}
  `;
}

function render() {
  const root = document.getElementById("root");
  if (!state.boot) {
    root.innerHTML = `<div class="app-shell"><div class="card-panel">Loading VelvetPulse 21+...</div></div>`;
    return;
  }
  const { user, relationship, personas, catalog } = state.boot;
  const isRu = user.lang.startsWith("ru");
  const t = isRu ? I18N.ru : I18N.en;
  const active = personas.find((p) => p.id === user.active_persona_id) || personas[0];
  const pName = (p) => (isRu ? p.name_ru : p.name_en);
  const pTag = (p) => (isRu ? p.tagline_ru : p.tagline_en);
  const pBio = (p) => (isRu ? p.bio_ru : p.bio_en);

  const inti = relationship.intimacy;
  const scene = relationship.scene_state || {};
  const dossier = relationship.dossier || {};

  let bodyHtml = "";
  if (state.tab === "gallery") {
    const bubbles =
      state.chatLog.length === 0
        ? `<div class="bubble bubble-her">${esc(t.emptyChat)}</div>`
        : state.chatLog
            .map((m) => {
              if (m.role === "user") return `<div class="bubble bubble-him">${esc(m.text)}</div>`;
              return _renderAssistantBubble(m, t);
            })
            .join("");

    bodyHtml = `
      <h2 class="section-title">${esc(t.galleryTitle)}</h2>
      <p class="section-sub">${esc(t.gallerySub)}</p>
      ${
        active
          ? `<div class="card-panel">
              <div class="persona-header">
                <strong>${esc(t.onlineWith)}: ${esc(pName(active))}, ${active.age}</strong>
                <span class="persona-archetype">Level ${inti.level}/5</span>
              </div>
              <div class="chat-box">${bubbles}</div>
              <form class="chat-input-row" onsubmit="sendChat(event)">
                <input id="chat-input" class="input" placeholder="${esc(t.writeTo)} ${esc(pName(active))}..." />
                <button class="btn" style="width:110px">${esc(t.send)}</button>
              </form>
            </div>`
          : ""
      }
      <div class="persona-grid">
        ${personas
          .map(
            (p) => `
          <div class="persona-card ${p.id === user.active_persona_id ? "active" : ""}">
            <div class="persona-header">
              <span class="persona-name">${esc(pName(p))}, ${p.age}</span>
              <span class="persona-archetype">${esc(p.is_custom ? "Custom 21+" : p.archetype)}</span>
            </div>
            <div class="persona-tagline">${esc(pTag(p))}</div>
            <div class="persona-bio">${esc(pBio(p))}</div>
            <div class="scene-chips">
              ${(p.scenes || ["default"])
                .map(
                  (sc) =>
                    `<button class="scene-chip" onclick="selectPersona('${esc(p.slug)}','${esc(sc)}')">${esc(t.scene)}: ${esc(sc)}</button>`
                )
                .join("")}
            </div>
            <button class="btn ${p.id === user.active_persona_id ? "btn-secondary" : ""}" onclick="selectPersona('${esc(p.slug)}','default')">
              ${p.id === user.active_persona_id ? esc(t.activeChat) : `${esc(t.startChat)} ${esc(pName(p))}`}
            </button>
          </div>`
          )
          .join("")}
      </div>`;
  } else if (state.tab === "intimacy") {
    const stageTitle = isRu ? inti.stage_title_ru : inti.stage_title_en;
    const s = state.streak;
    const streakWidget = s
      ? `<div class="card-panel">
          <div class="persona-header"><strong>${esc(t.streakTitle)}</strong><span class="persona-archetype">${s.streak_days} ${esc(t.streakDays)} · ${esc(t.streakBest)} ${s.streak_best}</span></div>
          <p class="persona-bio">${esc(t.streakNext)} +${s.next_reward_energy} Energy ${s.next_reward_is_day7_tease ? esc(t.streakDay7) : ""}</p>
          <button class="btn ${s.can_claim_today ? "" : "btn-secondary"}" ${s.can_claim_today ? 'onclick="claimStreak()"' : "disabled"}>${esc(s.can_claim_today ? t.streakClaim : t.streakClaimed)}</button>
        </div>`
      : "";

    const memoryRows = (state.memories || []).length
      ? state.memories.map((m) => `
          <div class="memory-row">
            <span class="memory-pin">${m.is_pinned ? t.memoryPinned : ""}</span>
            <span class="memory-text">${esc(m.fact_text)}</span>
            <button class="memory-del" onclick="deleteMemory(${m.id})" title="${esc(t.memoryDelete)}">${esc(t.memoryDelete)}</button>
          </div>`).join("")
      : `<p class="persona-bio">${esc(t.memoryEmpty)}</p>`;

    bodyHtml = `
      <h2 class="section-title">${esc(t.intiTitle)}</h2>
      <p class="section-sub">${esc(t.intiSub)}</p>
      <div class="card-panel">
        <div class="persona-header"><strong>${esc(stageTitle)}</strong><span>${inti.xp} / ${inti.next_xp} XP</span></div>
        <div class="xp-bar-track"><div class="xp-bar-fill" style="width:${inti.pct}%"></div></div>
        <div class="kv-row"><span>${esc(t.locLabel)}</span><strong>${esc(scene.location || "Bedroom, warm lamp")}</strong></div>
        <div class="kv-row"><span>${esc(t.outfitLabel)}</span><strong>${esc(scene.outfit || "Silk loungewear")}</strong></div>
        <div class="kv-row"><span>${esc(t.dossierLabel)}</span><strong>${esc(dossier.name ? `${dossier.name} (${dossier.occupation || "saved"})` : "Building in chat")}</strong></div>
      </div>
      ${streakWidget}
      <div class="card-panel">
        <div class="persona-header"><strong>${esc(t.memoryTitle)}</strong></div>
        <p class="persona-bio">${esc(t.memorySub)}</p>
        <form class="memory-form" onsubmit="addMemory(event)">
          <input class="input" name="fact_text" placeholder="${esc(t.memoryPlaceholder)}" maxlength="400" />
          <label class="memory-pin-toggle"><input type="checkbox" name="pin" /> ${esc(t.memoryPin)}</label>
          <button class="btn" type="submit" style="width:auto;padding:10px 16px">${esc(t.memoryAdd)}</button>
        </form>
        <div class="memory-list">${memoryRows}</div>
      </div>
      ${catalog.gifts
        .map(
          (g) => `
        <div class="card-panel">
          <div class="persona-header"><strong>${esc(isRu ? g.title_ru : g.title_en)}</strong><span class="persona-archetype">+${g.xp_grant} XP</span></div>
          <p class="persona-bio">${esc(isRu ? g.desc_ru : g.desc_en)}</p>
          <button class="btn" onclick="startCheckout('${esc(g.code)}','tg_stars')">${esc(t.giftBtn)} ${g.stars_price} Stars</button>
        </div>`
        )
        .join("")}`;
  } else if (state.tab === "vault") {
    const poses = state.poseCatalog?.poses || [];
    const outfits = state.poseCatalog?.outfits || [];
    const directorPanel = (poses.length || outfits.length)
      ? `<div class="card-panel">
          <div class="persona-header"><strong>${esc(t.directorTitle)}</strong>${state.collection ? `<span class="persona-archetype">${esc(t.collectionLabel)}: ${state.collection.unlocked}/${state.collection.total}</span>` : ""}</div>
          <div class="director-row">
            <span class="director-label">${esc(t.poseLabel)}:</span>
            ${poses.map((p) => `<button class="chip ${state.pose === p ? "chip-active" : ""}" onclick="setPose('${esc(p)}')">${esc((POSE_LABELS[p] || {})[isRu ? "ru" : "en"] || p)}</button>`).join("")}
          </div>
          <div class="director-row">
            <span class="director-label">${esc(t.outfitSelLabel)}:</span>
            ${outfits.map((o) => `<button class="chip ${state.outfit === o ? "chip-active" : ""}" onclick="setOutfit('${esc(o)}')">${esc((OUTFIT_LABELS[o] || {})[isRu ? "ru" : "en"] || o)}</button>`).join("")}
          </div>
          <button class="btn" onclick="requestVaultPhoto()">${esc(t.reqSelfie)}</button>
        </div>`
      : `<button class="btn" onclick="requestVaultPhoto()">${esc(t.reqSelfie)}</button>`;

    bodyHtml = `
      <h2 class="section-title">${esc(t.vaultTitle)}</h2>
      <p class="section-sub">${esc(t.vaultSub)}</p>
      ${directorPanel}
      <div class="vault-grid">
        ${state.vault
          .map(
            (v) => `
          <div class="vault-card">
            <img src="${esc(v.image_url)}" alt="${esc(v.caption)}" />
            <div class="vault-overlay">
              <div style="display:flex;justify-content:space-between;margin-bottom:8px">
                <span class="vault-tag">${esc(v.rating)}</span>
                <span style="font-size:11px;color:#a39bb8">${v.is_unlocked ? esc(t.unlocked) : `${v.star_price} Stars`}</span>
              </div>
              ${
                !v.is_unlocked
                  ? `<button class="btn" style="padding:8px;font-size:12px" onclick="startCheckout('photo_unlock','tg_stars',${v.id})">${esc(t.unlockBtn)} (${v.star_price} Stars)</button>`
                  : ""
              }
            </div>
          </div>`
          )
          .join("")}
      </div>`;
  } else if (state.tab === "custom") {
    bodyHtml = `
      <h2 class="section-title">${esc(t.customTitle)}</h2>
      <p class="section-sub">${esc(t.customSub)}</p>
      <form class="card-panel" onsubmit="submitCustom(event)">
        <div class="form-group"><label class="form-label">Name</label><input name="name" class="input" required placeholder="Margot" /></div>
        <div class="form-group"><label class="form-label">Age (21–45)</label><input name="age" type="number" min="21" max="45" value="24" class="input" required /></div>
        <div class="form-group"><label class="form-label">Appearance (Visual DNA)</label><textarea name="appearance" class="textarea" required placeholder="Emerald eyes, dark waves, black silk slip dress..."></textarea></div>
        <div class="form-group"><label class="form-label">Personality & Vibe</label><textarea name="personality" class="textarea" required placeholder="Confident, teasing, loves late-night tension..."></textarea></div>
        <div class="form-group"><label class="form-label">First Opening Line</label><input name="opening_hook" class="input" required placeholder="*meets your gaze over her wine glass* glad you came alone..." /></div>
        <button class="btn" type="submit">${esc(t.createBtn)}</button>
      </form>`;
  } else {
    bodyHtml = `
      <h2 class="section-title">${esc(t.storeTitle)} ${user.partner.revshare_pct}%</h2>
      <p class="section-sub">${esc(t.storeSub)}</p>
      ${catalog.products
        .map(
          (pr) => `
        <div class="card-panel ${pr.badge === "most_popular" ? "card-popular" : pr.badge === "one_time_only" ? "card-tripwire" : pr.badge === "anchor" ? "card-anchor" : ""}">
          <div class="persona-header">
            <strong>${esc(isRu ? pr.title_ru : pr.title_en)} ${pr.badge === "most_popular" ? `<span class="badge-pop">${isRu ? "ХИТ" : "MOST POPULAR"}</span>` : pr.badge === "one_time_only" ? `<span class="badge-trip">${isRu ? "ТОЛЬКО 1 РАЗ" : "ONE-TIME ONLY"}</span>` : ""}</strong>
            <span class="persona-archetype">${pr.strikethrough_stars ? `<s class="muted">${pr.strikethrough_stars}★</s> ` : ""}$${pr.usd_price}</span>
          </div>
          <p class="persona-bio">${esc(isRu ? pr.desc_ru : pr.desc_en)}</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn" style="flex:1" onclick="startCheckout('${esc(pr.code)}','tg_stars')">${pr.stars_price} Stars</button>
            <button class="btn btn-crypto" style="flex:1" onclick="startCheckout('${esc(pr.code)}','cryptopay')">USDT +${catalog.crypto_bonus_pct}%</button>
            ${
              isRu
                ? `<button class="btn btn-secondary" style="width:100%;margin-top:4px" onclick="startCheckout('${esc(pr.code)}','sbp')">СБП / Карта РФ — ${pr.rub_price} RUB</button>`
                : ""
            }
          </div>
        </div>`
        )
        .join("")}
      <div class="card-panel">
        <div class="persona-header"><strong>Affiliate ${user.partner.revshare_pct}% Lifetime</strong><span class="persona-archetype">$${user.partner.balance_usd} USDT</span></div>
        <p class="persona-bio">Invited: ${user.partner.invited_count} | Total Earned: $${user.partner.total_earned_usd}</p>
        <input class="input" readonly value="${esc(user.partner.ref_link)}" />
      </div>`;
  }

  root.innerHTML = `
    <div class="app-shell">
      ${state.toast ? `<div class="toast">${esc(state.toast)}</div>` : ""}
      <header class="topbar">
        <div><span class="brand-title">VelvetPulse</span><span class="badge-21">21+</span></div>
        <div class="status-pills">
          <button class="pill" style="cursor:pointer;color:#fff" onclick="toggleLang()">${isRu ? "RU" : "EN"}</button>
          <span class="pill">${user.energy_balance} Energy</span>
          ${user.is_vip ? `<span class="pill pill-vip">VIP</span>` : ""}
        </div>
      </header>
      ${bodyHtml}
      <nav class="bottom-nav">
        <button class="nav-btn ${state.tab === "gallery" ? "active" : ""}" onclick="switchTab('gallery')">${esc(t.navGirls)}</button>
        <button class="nav-btn ${state.tab === "intimacy" ? "active" : ""}" onclick="switchTab('intimacy')">${esc(t.navInti)}</button>
        <button class="nav-btn ${state.tab === "vault" ? "active" : ""}" onclick="switchTab('vault')">${esc(t.navVault)}</button>
        <button class="nav-btn ${state.tab === "custom" ? "active" : ""}" onclick="switchTab('custom')">${esc(t.navCustom)}</button>
        <button class="nav-btn ${state.tab === "store" ? "active" : ""}" onclick="switchTab('store')">${esc(t.navStore)}</button>
      </nav>
    </div>`;
}

loadAll();
