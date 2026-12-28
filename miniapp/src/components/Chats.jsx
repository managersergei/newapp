import React from "react";
import { useNavigate } from "../lib/router.jsx";

export function Chats({ ctx }) {
  const { boot, t, isRu } = ctx;
  const navigate = useNavigate();
  const personas = boot?.personas || [];
  const pName = (p) => (isRu ? p.name_ru : p.name_en) || "—";

  let saved = {};
  try { saved = JSON.parse(localStorage.getItem("vp.chats") || "{}"); } catch {}
  const entries = Object.entries(saved)
    .map(([slug, meta]) => [personas.find((p) => p.slug === slug), meta])
    .filter(([p]) => p)
    .sort((a, b) => (b[1].ts || 0) - (a[1].ts || 0));

  return (
    <>
      <header className="scr-head">
        <div className="eyebrow">{t.chatsEyebrow}</div>
        <h1 className="title">{t.chatsTitle}</h1>
      </header>
      {entries.length ? (
        <section className="chats-list">
          {entries.map(([p, meta]) => (
            <div key={p.slug} className="chat-row"
                 onClick={() => navigate(`/chat/${encodeURIComponent(p.slug)}`)}>
              <div className="chat-row__thumb">
                {p.avatar_url
                  ? <img src={p.avatar_url} alt="" />
                  : pName(p).slice(0, 1).toUpperCase()}
              </div>
              <div className="chat-row__body">
                <div className="chat-row__name">
                  <span>{pName(p)}</span>
                  <span className="chat-row__time">
                    {Math.floor(((Date.now() - (meta.ts || 0)) / 60000))}м
                  </span>
                </div>
                <div className="chat-row__last">{meta.lastLine || t.emptyChat}</div>
              </div>
              {meta.unread ? <span className="chat-row__unread">{meta.unread}</span> : <span />}
            </div>
          ))}
        </section>
      ) : (
        <div className="empty">
          <span className="emoji">💌</span>
          <div className="title">{t.chatsEmpty}</div>
          <button className="btn mt-3" onClick={() => navigate("/")}>{t.navGirls}</button>
        </div>
      )}
    </>
  );
}
