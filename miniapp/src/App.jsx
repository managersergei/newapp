import React, { useEffect, useState } from "react";

const tg = typeof window !== "undefined" ? window.Telegram?.WebApp : null;

async function apiFetch(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (tg?.initData) {
    headers["X-Telegram-Init-Data"] = tg.initData;
  }
  const resp = await fetch(path, { ...options, headers });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `HTTP ${resp.status}`);
  }
  return data;
}

const POSE_LABELS_RU = {
  mirror_selfie: "Зеркальное селфи",
  bed_pov: "POV с кровати",
  steamy_shower: "Запотевший душ",
  night_window: "Панорамное окно ночью",
  backseat_night: "Заднее сиденье ночью",
};
const OUTFIT_LABELS_RU = {
  current: "Текущая одежда",
  black_sheer_lace: "Чёрное кружево",
  oversized_shirt: "Расстёгнутая рубашка",
  bath_towel: "Полотенце",
  silk_robe: "Шёлковый халат",
  evening_dress: "Вечернее платье",
};

export default function App() {
  const initialTab = new URLSearchParams(window.location.search).get("tab") || "gallery";
  const [tab, setTab] = useState(initialTab);
  const [boot, setBoot] = useState(null);
  const [vaultItems, setVaultItems] = useState([]);
  const [chatLog, setChatLog] = useState([]);
  const [chatInput, setChatInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");

  const [streak, setStreak] = useState(null);
  const [memories, setMemories] = useState([]);
  const [newMemoryText, setNewMemoryText] = useState("");
  const [pinNewMemory, setPinNewMemory] = useState(false);
  const [poseCatalog, setPoseCatalog] = useState({ poses: [], outfits: [] });
  const [selectedPose, setSelectedPose] = useState("");
  const [selectedOutfit, setSelectedOutfit] = useState("");
  const [collection, setCollection] = useState(null);

  const [customForm, setCustomForm] = useState({
    name: "",
    age: 24,
    appearance: "",
    personality: "",
    opening_hook: "",
  });

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(""), 3200);
  };

  const refreshBootstrap = async () => {
    try {
      const data = await apiFetch("/api/tma/bootstrap");
      setBoot(data);
    } catch (err) {
      showToast(err.message);
    }
  };

  const refreshVault = async () => {
    try {
      const data = await apiFetch("/api/tma/vault");
      setVaultItems(data.items || []);
    } catch (err) {
      showToast(err.message);
    }
  };

  const refreshStreak = async () => {
    try {
      setStreak(await apiFetch("/api/tma/daily"));
    } catch (err) {
      // soft-fail: streak is a nice-to-have, not a blocker
    }
  };

  const refreshMemories = async () => {
    try {
      const data = await apiFetch("/api/tma/memories");
      setMemories(data.memories || []);
    } catch (err) {
      // soft-fail
    }
  };

  const refreshPoseCatalog = async () => {
    try {
      const data = await apiFetch("/api/tma/vault/pose-catalog");
      setPoseCatalog({ poses: data.poses || [], outfits: data.outfits || [] });
    } catch (err) {
      // soft-fail
    }
  };

  useEffect(() => {
    tg?.ready?.();
    tg?.expand?.();
    refreshBootstrap();
    refreshVault();
    refreshStreak();
    refreshMemories();
    refreshPoseCatalog();
  }, []);

  const handleSelectPersona = async (slug, sceneSlug = "default") => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/tma/select-persona", {
        method: "POST",
        body: JSON.stringify({ slug, scene_slug: sceneSlug }),
      });
      if (res.opening_hook) {
        setChatLog([{ role: "assistant", text: res.opening_hook }]);
      }
      await refreshBootstrap();
      showToast("Персонаж активирован");
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const applyAssistantMessage = (res) => {
    setChatLog((prev) => [
      ...prev,
      {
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
      },
    ]);
  };

  const postChatMessage = async (text) => {
    if (!text.trim() || busy) return;
    setChatLog((prev) => [...prev, { role: "user", text }]);
    setBusy(true);
    try {
      const res = await apiFetch("/api/tma/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      applyAssistantMessage(res);
      await Promise.all([refreshBootstrap(), refreshVault(), refreshStreak(), refreshMemories()]);
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSendChat = async (e) => {
    e.preventDefault();
    const text = chatInput.trim();
    if (!text) return;
    setChatInput("");
    await postChatMessage(text);
  };

  const handleActChoice = (choiceText) => postChatMessage(choiceText);

  const handleRevealThought = async (msgId) => {
    if (!msgId || busy) return;
    setBusy(true);
    try {
      const res = await apiFetch("/api/tma/reveal-thought", {
        method: "POST",
        body: JSON.stringify({ message_id: msgId }),
      });
      setChatLog((prev) =>
        prev.map((m) =>
          m.msg_id === msgId ? { ...m, thought: res.inner_thought, thought_revealed: true } : m
        )
      );
      setBoot((prev) => (prev ? { ...prev, user: { ...prev.user, energy_balance: res.energy_balance } } : prev));
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleClaimStreak = async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/tma/daily", { method: "POST" });
      if (res.claimed) {
        showToast(`+${res.reward_energy} Energy · ${res.streak_days} день серии`);
      } else {
        showToast("Уже забрал сегодня");
      }
      await Promise.all([refreshStreak(), refreshBootstrap()]);
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleAddMemory = async (e) => {
    e.preventDefault();
    const text = newMemoryText.trim();
    if (!text) return;
    setBusy(true);
    try {
      await apiFetch("/api/tma/memories", {
        method: "POST",
        body: JSON.stringify({ fact_text: text, pin: pinNewMemory }),
      });
      setNewMemoryText("");
      setPinNewMemory(false);
      await refreshMemories();
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteMemory = async (id) => {
    setBusy(true);
    try {
      await apiFetch(`/api/tma/memories/${id}`, { method: "DELETE" });
      await refreshMemories();
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleCheckout = async (productCode, provider = "tg_stars", vaultMediaId = null) => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/tma/checkout", {
        method: "POST",
        body: JSON.stringify({
          product_code: productCode,
          provider,
          vault_media_id: vaultMediaId,
        }),
      });
      if (provider === "tg_stars" && res.invoice_url) {
        if (tg?.openInvoice && res.invoice_url.startsWith("https://t.me/$")) {
          tg.openInvoice(res.invoice_url, async (status) => {
            if (status === "paid") {
              showToast("Оплата в Stars успешно завершена!");
              await refreshBootstrap();
              await refreshVault();
            }
          });
        } else {
          window.open(res.invoice_url, "_blank");
        }
      } else if (res.pay_url) {
        if (tg?.openTelegramLink && res.pay_url.includes("t.me/")) {
          tg.openTelegramLink(res.pay_url);
        } else {
          window.open(res.pay_url, "_blank");
        }
      }
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRequestVaultPhoto = async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/tma/vault/generate-preview", {
        method: "POST",
        body: JSON.stringify({ pose: selectedPose || null, outfit: selectedOutfit || null }),
      });
      setCollection(res.collection || null);
      await refreshVault();
      showToast(
        `Добавлено в Vault · Коллекция ${res.collection?.unlocked || 0}/${res.collection?.total || 0}`
      );
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateCustom = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await apiFetch("/api/tma/custom-persona", {
        method: "POST",
        body: JSON.stringify({
          ...customForm,
          age: Number(customForm.age),
        }),
      });
      showToast("Твоя кастомная героиня создана!");
      setCustomForm({ name: "", age: 24, appearance: "", personality: "", opening_hook: "" });
      await refreshBootstrap();
      setTab("gallery");
    } catch (err) {
      showToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (!boot) {
    return (
      <div className="app-shell">
        <div className="card-panel">Загрузка VelvetPulse...</div>
      </div>
    );
  }

  const activePersona = boot.personas.find((p) => p.id === boot.user.active_persona_id) || boot.personas[0];
  const intimacy = boot.relationship?.intimacy || { level: 1, xp: 0, next_xp: 60, pct: 0 };
  const sceneState = boot.relationship?.scene_state || {};
  const dossier = boot.relationship?.dossier || {};

  return (
    <div className="app-shell">
      {toast && <div className="toast">{toast}</div>}

      <header className="topbar">
        <div>
          <span className="brand-title">VelvetPulse</span>
          <span className="badge-21">21+</span>
        </div>
        <div className="status-pills">
          <span className="pill">{boot.user.energy_balance} Energy</span>
          {boot.user.is_vip && <span className="pill pill-vip">VIP</span>}
        </div>
      </header>

      {tab === "gallery" && (
        <section>
          <h2 className="section-title">Выбери спутницу на эту ночь</h2>
          <p className="section-sub">
            Живая память без корпоративных фильтров, голосовые с дыханием и консистентные личные селфи по сюжету.
          </p>

          {activePersona && (
            <div className="card-panel">
              <div className="persona-header">
                <strong>Сейчас на связи: {activePersona.name_ru}, {activePersona.age}</strong>
                <span className="persona-archetype">Level {intimacy.level}/5</span>
              </div>
              <div className="chat-box">
                {chatLog.length === 0 ? (
                  <div className="bubble bubble-her">
                    Напиши ей прямо здесь или перейди в основной чат Telegram для голосовых с дыханием.
                  </div>
                ) : (
                  chatLog.map((m, idx) => {
                    if (m.role === "user") {
                      return (
                        <div key={idx} className="bubble bubble-him">
                          {m.text}
                        </div>
                      );
                    }
                    return (
                      <React.Fragment key={idx}>
                        <div className="bubble bubble-her">
                          {m.text}
                          {m.mood && <span className="mood-badge">Настроение: {m.mood}</span>}
                          {m.thought_revealed && m.thought && (
                            <div className="thought-reveal"><em>{m.thought}</em></div>
                          )}
                        </div>
                        {m.photo && (
                          <div className="chat-photo-card">
                            <img src={m.photo.image_url} alt={m.photo.caption} />
                            {!m.photo.is_unlocked && (
                              <button
                                className="btn"
                                style={{ marginTop: "8px", padding: "8px", fontSize: "12px" }}
                                onClick={() => handleCheckout("photo_unlock", "tg_stars", m.photo.id)}
                              >
                                Открыть ({m.photo.star_price} Stars)
                              </button>
                            )}
                          </div>
                        )}
                        {(m.choices?.length > 0 || (m.has_thought && !m.thought_revealed)) && (
                          <div className="assistant-tools">
                            {m.choices?.length > 0 && (
                              <div className="chips-row">
                                {m.choices.map((c, i) => (
                                  <button key={i} type="button" className="chip" onClick={() => handleActChoice(c)}>
                                    {c}
                                  </button>
                                ))}
                              </div>
                            )}
                            {m.has_thought && !m.thought_revealed && m.msg_id && (
                              <button
                                type="button"
                                className="chip chip-thought"
                                onClick={() => handleRevealThought(m.msg_id)}
                              >
                                🫦 Прочитать её мысли {m.thought_cost === 0 ? "(бесплатно)" : "(1 Energy)"}
                              </button>
                            )}
                          </div>
                        )}
                      </React.Fragment>
                    );
                  })
                )}
              </div>
              <form className="chat-input-row" onSubmit={handleSendChat}>
                <input
                  className="input"
                  placeholder={`Написать ${activePersona.name_ru}...`}
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                />
                <button className="btn" style={{ width: "110px" }} disabled={busy}>
                  Отправить
                </button>
              </form>
            </div>
          )}

          <div className="persona-grid">
            {boot.personas.map((p) => {
              const isCurrent = p.id === boot.user.active_persona_id;
              return (
                <div key={p.id} className={`persona-card ${isCurrent ? "active" : ""}`}>
                  <div className="persona-header">
                    <span className="persona-name">
                      {p.name_ru}, {p.age}
                    </span>
                    <span className="persona-archetype">{p.is_custom ? "Custom 21+" : p.archetype}</span>
                  </div>
                  <div className="persona-tagline">{p.tagline_ru}</div>
                  <div className="persona-bio">{p.bio_ru}</div>
                  <div className="scene-chips">
                    {(p.scenes || ["default"]).map((sc) => (
                      <button
                        key={sc}
                        type="button"
                        className="scene-chip"
                        onClick={() => handleSelectPersona(p.slug, sc)}
                      >
                        Сцена: {sc}
                      </button>
                    ))}
                  </div>
                  <button
                    className={`btn ${isCurrent ? "btn-secondary" : ""}`}
                    disabled={busy}
                    onClick={() => handleSelectPersona(p.slug, "default")}
                  >
                    {isCurrent ? "Активный диалог" : `Начать чат с ${p.name_ru}`}
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {tab === "intimacy" && (
        <section>
          <h2 className="section-title">Шкала близости и Память</h2>
          <p className="section-sub">
            С каждым уровнем она снимает границы, запоминает факты о тебе и открывает откровенные 18+ ракурсы.
          </p>

          <div className="card-panel">
            <div className="persona-header">
              <strong>{intimacy.stage_title_ru}</strong>
              <span>
                {intimacy.xp} / {intimacy.next_xp} XP
              </span>
            </div>
            <div className="xp-bar-track">
              <div className="xp-bar-fill" style={{ width: `${intimacy.pct}%` }} />
            </div>
            <div className="kv-row">
              <span>Текущая локация сцены</span>
              <strong>{sceneState.location || "Спальня, тёплый полумрак"}</strong>
            </div>
            <div className="kv-row">
              <span>На ней сейчас</span>
              <strong>{sceneState.outfit || "Шёлковая рубашка"}</strong>
            </div>
            <div className="kv-row">
              <span>Что она помнит о тебе</span>
              <strong>{dossier.name ? `${dossier.name} (${dossier.occupation || "в досье"})` : "Формируется в чате"}</strong>
            </div>
          </div>

          {streak && (
            <div className="card-panel" style={{ marginTop: "14px" }}>
              <div className="persona-header">
                <strong>Ежедневная серия</strong>
                <span className="persona-archetype">
                  {streak.streak_days} дн. · Лучшая {streak.streak_best}
                </span>
              </div>
              <p className="persona-bio" style={{ marginBottom: "10px" }}>
                Завтра: +{streak.next_reward_energy} Energy
                {streak.next_reward_is_day7_tease ? " + бесплатный Tease!" : ""}
              </p>
              <button
                className={`btn ${streak.can_claim_today ? "" : "btn-secondary"}`}
                disabled={busy || !streak.can_claim_today}
                onClick={handleClaimStreak}
              >
                {streak.can_claim_today ? "Забрать награду" : "Уже забрал сегодня"}
              </button>
            </div>
          )}

          <div className="card-panel" style={{ marginTop: "14px" }}>
            <div className="persona-header">
              <strong>Дневник памяти</strong>
            </div>
            <p className="persona-bio">
              Что она помнит о тебе. Закреплённые факты всегда попадают в её ответы.
            </p>
            <form className="memory-form" onSubmit={handleAddMemory}>
              <input
                className="input"
                placeholder="например: «я живу в Берлине и работаю архитектором»"
                value={newMemoryText}
                maxLength={400}
                onChange={(e) => setNewMemoryText(e.target.value)}
              />
              <label className="memory-pin-toggle">
                <input
                  type="checkbox"
                  checked={pinNewMemory}
                  onChange={(e) => setPinNewMemory(e.target.checked)}
                />
                Закрепить
              </label>
              <button className="btn" type="submit" disabled={busy} style={{ width: "auto", padding: "10px 16px" }}>
                Добавить факт
              </button>
            </form>
            <div className="memory-list">
              {memories.length === 0 ? (
                <p className="persona-bio">Пока ничего не сохранено. Поболтай с ней или добавь факт вручную.</p>
              ) : (
                memories.map((m) => (
                  <div key={m.id} className="memory-row">
                    <span className="memory-pin">{m.is_pinned ? "📌" : ""}</span>
                    <span className="memory-text">{m.fact_text}</span>
                    <button className="memory-del" onClick={() => handleDeleteMemory(m.id)}>
                      ✕
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>

          <h3 className="section-title" style={{ fontSize: "16px", marginTop: "18px" }}>
            Виртуальные подарки (Мгновенный буст XP + сцена)
          </h3>
          {boot.catalog.gifts.map((g) => (
            <div key={g.code} className="card-panel" style={{ marginTop: "10px" }}>
              <div className="persona-header">
                <strong>{g.title_ru}</strong>
                <span className="persona-archetype">+{g.xp_grant} XP</span>
              </div>
              <p className="persona-bio" style={{ marginBottom: "10px" }}>
                {g.desc_ru}
              </p>
              <button className="btn" disabled={busy} onClick={() => handleCheckout(g.code, "tg_stars")}>
                Подарить за {g.stars_price} Stars
              </button>
            </div>
          ))}
        </section>
      )}

      {tab === "vault" && (
        <section>
          <h2 className="section-title">18+ Private Photo Vault</h2>
          <p className="section-sub">
            Защищённый приватный сейф: здесь хранятся все разблокированные фото без цензуры App Store с сохранением лица героини.
          </p>

          {(poseCatalog.poses.length > 0 || poseCatalog.outfits.length > 0) && (
            <div className="card-panel">
              <div className="persona-header">
                <strong>Режиссёр ракурсов и образов</strong>
                {collection && (
                  <span className="persona-archetype">
                    Коллекция: {collection.unlocked}/{collection.total}
                  </span>
                )}
              </div>
              <div className="director-row">
                <span className="director-label">Поза:</span>
                {poseCatalog.poses.map((p) => (
                  <button
                    key={p}
                    type="button"
                    className={`chip ${selectedPose === p ? "chip-active" : ""}`}
                    onClick={() => setSelectedPose(selectedPose === p ? "" : p)}
                  >
                    {POSE_LABELS_RU[p] || p}
                  </button>
                ))}
              </div>
              <div className="director-row">
                <span className="director-label">Наряд:</span>
                {poseCatalog.outfits.map((o) => (
                  <button
                    key={o}
                    type="button"
                    className={`chip ${selectedOutfit === o ? "chip-active" : ""}`}
                    onClick={() => setSelectedOutfit(selectedOutfit === o ? "" : o)}
                  >
                    {OUTFIT_LABELS_RU[o] || o}
                  </button>
                ))}
              </div>
              <button className="btn" disabled={busy} onClick={handleRequestVaultPhoto}>
                Запросить новое приватное селфи сейчас
              </button>
            </div>
          )}
          {poseCatalog.poses.length === 0 && (
            <button className="btn" disabled={busy} onClick={handleRequestVaultPhoto}>
              Запросить новое приватное селфи сейчас
            </button>
          )}

          <div className="vault-grid">
            {vaultItems.map((item) => (
              <div key={item.id} className="vault-card">
                <img src={item.image_url} alt={item.caption} />
                <div className="vault-overlay">
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "8px" }}>
                    <span className="vault-tag">{item.rating}</span>
                    <span style={{ fontSize: "11px", color: "#a39bb8" }}>
                      {item.is_unlocked ? "Открыто" : `${item.star_price} Stars`}
                    </span>
                  </div>
                  {!item.is_unlocked && (
                    <button
                      className="btn"
                      style={{ padding: "8px 10px", fontSize: "12px" }}
                      disabled={busy}
                      onClick={() => handleCheckout("photo_unlock", "tg_stars", item.id)}
                    >
                      Открыть ({item.star_price} Stars)
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {tab === "custom" && (
        <section>
          <h2 className="section-title">Конструктор идеальной девушки (21+)</h2>
          <p className="section-sub">
            Задай внешность, характер, фетиш-вайб и первую сцену знакомства. Строго совершеннолетние образы (21+).
          </p>

          <form className="card-panel" onSubmit={handleCreateCustom}>
            <div className="form-group">
              <label className="form-label">Имя героини</label>
              <input
                className="input"
                required
                placeholder="Например: Марго"
                value={customForm.name}
                onChange={(e) => setCustomForm({ ...customForm, name: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Возраст (строго 21–45): {customForm.age}</label>
              <input
                type="range"
                min="21"
                max="45"
                style={{ width: "100%" }}
                value={customForm.age}
                onChange={(e) => setCustomForm({ ...customForm, age: Number(e.target.value) })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Внешность и стиль (Visual DNA)</label>
              <textarea
                className="textarea"
                required
                placeholder="Рыжие волосы до плеч, зелёные глаза, чёрное шёлковое платье, полумрак бара..."
                value={customForm.appearance}
                onChange={(e) => setCustomForm({ ...customForm, appearance: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Характер, манера общения и желания</label>
              <textarea
                className="textarea"
                required
                placeholder="Уверенная, инициативная, любит тонкую доминацию и долгие ночные разговоры..."
                value={customForm.personality}
                onChange={(e) => setCustomForm({ ...customForm, personality: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Первая фраза при встрече</label>
              <input
                className="input"
                required
                placeholder="*подсаживается к тебе за стойку* угостишь или сразу поедем ко мне?"
                value={customForm.opening_hook}
                onChange={(e) => setCustomForm({ ...customForm, opening_hook: e.target.value })}
              />
            </div>
            <button className="btn" type="submit" disabled={busy}>
              Создать героиню (VIP / 15 Energy)
            </button>
          </form>
        </section>
      )}

      {tab === "store" && (
        <section>
          <h2 className="section-title">VIP Безлимит и Партнёрка 35%</h2>
          <p className="section-sub">
            Мгновенная оплата в Telegram Stars или через @CryptoBot (USDT / TON) с повышенным бонусом +{boot.catalog.crypto_bonus_pct}% энергии.
          </p>

          {boot.catalog.products.map((prod) => (
            <div key={prod.code} className="card-panel">
              <div className="persona-header">
                <strong>{prod.title_ru}</strong>
                <span className="persona-archetype">${prod.usd_price}</span>
              </div>
              <p className="persona-bio">{prod.desc_ru}</p>
              <div style={{ display: "flex", gap: "8px" }}>
                <button className="btn" disabled={busy} onClick={() => handleCheckout(prod.code, "tg_stars")}>
                  {prod.stars_price} Stars
                </button>
                <button
                  className="btn btn-crypto"
                  disabled={busy}
                  onClick={() => handleCheckout(prod.code, "cryptopay")}
                >
                  USDT +{boot.catalog.crypto_bonus_pct}%
                </button>
              </div>
            </div>
          ))}

          <div className="card-panel" style={{ marginTop: "18px" }}>
            <div className="persona-header">
              <strong>Партнёрский кабинет ({boot.user.partner.revshare_pct}% Lifetime)</strong>
              <span className="persona-archetype">${boot.user.partner.balance_usd} USDT</span>
            </div>
            <p className="persona-bio">
              Приглашено: {boot.user.partner.invited_count} | Всего начислено: ${boot.user.partner.total_earned_usd}
            </p>
            <input className="input" readOnly value={boot.user.partner.ref_link} style={{ marginBottom: "8px" }} />
            {boot.user.partner.story_links.map((sl, i) => (
              <div key={i} style={{ marginTop: "6px" }}>
                <span className="form-label">{sl.label} (x2.8 CR):</span>
                <input className="input" readOnly value={sl.url} />
              </div>
            ))}
          </div>
        </section>
      )}

      <nav className="bottom-nav">
        <button className={`nav-btn ${tab === "gallery" ? "active" : ""}`} onClick={() => setTab("gallery")}>
          <span>Девушки</span>
        </button>
        <button className={`nav-btn ${tab === "intimacy" ? "active" : ""}`} onClick={() => setTab("intimacy")}>
          <span>Близость</span>
        </button>
        <button className={`nav-btn ${tab === "vault" ? "active" : ""}`} onClick={() => setTab("vault")}>
          <span>18+ Vault</span>
        </button>
        <button className={`nav-btn ${tab === "custom" ? "active" : ""}`} onClick={() => setTab("custom")}>
          <span>Создать</span>
        </button>
        <button className={`nav-btn ${tab === "store" ? "active" : ""}`} onClick={() => setTab("store")}>
          <span>VIP / 35%</span>
        </button>
      </nav>
    </div>
  );
}
