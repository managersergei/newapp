import React, { useEffect, useRef, useState } from "react";
import { useParams, useNavigate } from "../lib/router.jsx";
import { apiFetch, h, moodClass } from "../lib/api.js";

export function Chat({ ctx }) {
  const { boot, t, isRu } = ctx;
  const { slug } = useParams();
  const navigate = useNavigate();
  const persona = boot.personas.find((p) => p.slug === slug) || boot.personas[0];
  const pName = (p) => (isRu ? p.name_ru : p.name_en) || "—";

  const [log, setLog] = useState(() => {
    try { return JSON.parse(localStorage.getItem("vp.log." + slug) || "[]"); } catch { return []; }
  });
  const [typing, setTyping] = useState(false);
  const [input, setInput] = useState("");
  const [mood, setMood] = useState(() => log.filter(m => m.role==="assistant").pop()?.mood || "");
  const streamRef = useRef(null);

  useEffect(() => {
    try { localStorage.setItem("vp.log." + slug, JSON.stringify(log.slice(-50))); } catch {}
    if (streamRef.current) streamRef.current.scrollTop = streamRef.current.scrollHeight;
  }, [log, typing, slug]);

  useEffect(() => {
    (async () => {
      try {
        const res = await apiFetch("/api/tma/select-persona", {
          method: "POST",
          body: JSON.stringify({ slug: persona.slug, scene_slug: "default" }),
        });
        if (res.opening_hook && log.length === 0) {
          setLog([{ role: "assistant", text: res.opening_hook, mood: res.mood }]);
          setMood(res.mood || "");
        }
      } catch {}
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [persona?.slug]);

  if (!persona) return null;

  async function send(text) {
    text = text.trim();
    if (!text) return;
    const now = new Date().toTimeString().slice(0, 5);
    setLog((L) => [...L, { role: "user", text, time: now }]);
    setTyping(true);
    try {
      const res = await apiFetch("/api/tma/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      setLog((L) => [...L, {
        role: "assistant",
        text: res.reply,
        mood: res.mood,
        msg_id: res.assistant_message_id,
        choices: res.suggested_choices,
        thought: res.inner_thought,
        has_thought: !!res.has_hidden_thought,
        thought_revealed: !!res.thought_revealed,
        thought_cost: res.thought_cost_energy ?? 1,
        time: new Date().toTimeString().slice(0, 5),
      }]);
      setMood(res.mood || mood);
      ctx.refresh?.();
    } catch (e) { h.err(); ctx.setToast?.({ msg: e.message, kind: "err" }); }
    finally { setTyping(false); }
  }

  const moodCls = moodClass(mood);

  return (
    <div className="chat-screen">
      <header className={`chat-head ${moodCls}`}>
        <button className="chat-head__back" aria-label={t.chatBack}
                onClick={() => { h.light(); navigate("/chats"); }}>←</button>
        <div className="chat-head__title">
          <span className="chat-head__name">{pName(persona)}, {persona.age}</span>
          <span className="chat-head__meta">
            <span className="mood-dot" aria-hidden="true"></span>
            <span>{t.moodLabel}: {(mood || "—").toUpperCase()}</span>
          </span>
        </div>
        <span className="mood-pill">{persona.archetype}</span>
      </header>
      <div className="chat-stream" ref={streamRef} aria-live="polite">
        {log.length ? log.map((m, i) => (
          <React.Fragment key={i}>
            {m.role === "assistant" && m.mood &&
              <span className={`mood-pill bubble-mood ${moodClass(m.mood)}`}>
                <span className="mood-dot" aria-hidden="true"></span>{String(m.mood).toUpperCase()}
              </span>}
            <div className={`bubble bubble--${m.role === "user" ? "him" : "her"}`}>
              {m.text}
              {m.thought_revealed && m.thought && <div className="thought-reveal">{m.thought}</div>}
              <time className="bubble__time">{m.time || ""}</time>
            </div>
          </React.Fragment>
        )) : (
          <div className="empty"><span className="emoji">✨</span>
            <div className="title">{t.emptyChat}</div>
          </div>
        )}
        {typing && (
          <div className="typing">
            <span className="typing__dot"></span>
            <span className="typing__dot"></span>
            <span className="typing__dot"></span>
          </div>
        )}
      </div>
      <form className="chat-input-bar" onSubmit={(e) => {
        e.preventDefault();
        const v = input; setInput("");
        send(v);
      }}>
        <input className="input" value={input} onChange={(e) => setInput(e.target.value)}
               placeholder={`${t.chatInput} ${pName(persona)}…`} aria-label={t.chatInput} />
        <button className="btn" type="submit" aria-label={t.send}>{t.send}</button>
      </form>
    </div>
  );
}
