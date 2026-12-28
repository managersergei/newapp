import React from "react";
import { useNavigate } from "../lib/router.jsx";
import { h } from "../lib/api.js";

export function Girls({ ctx }) {
  const { boot, t, isRu } = ctx;
  const navigate = useNavigate();
  const personas = boot?.personas || [];
  const pName = (p) => (isRu ? p.name_ru : p.name_en) || "—";
  const pTag  = (p) => (isRu ? p.tagline_ru : p.tagline_en) || "";
  const pBio  = (p) => (isRu ? p.bio_ru : p.bio_en) || "";
  const activeId = boot.user?.active_persona_id;

  return (
    <>
      <header className="scr-head">
        <div className="eyebrow">{t.girlsEyebrow}</div>
        <h1 className="title">{t.girlsTitle}</h1>
        <p className="sub">{t.girlsSub}</p>
      </header>
      <section className="girls-carousel">
        {personas.map((p) => (
          <article key={p.id} className="girl-card"
                   onClick={() => { h.medium(); navigate(`/chat/${encodeURIComponent(p.slug)}`); }}>
            <img className="girl-card__img" src={p.avatar_url || ""} alt={pName(p)} />
            <div className="girl-card__grad" />
            <div className="girl-card__corner">
              <span className="girl-card__pill girl-card__energy">⚡ 1 / msg</span>
              {p.is_custom && <span className="girl-card__pill">Custom</span>}
            </div>
            <div className="girl-card__body">
              <div className="girl-card__tag">{pTag(p) || p.archetype}</div>
              <h3 className="girl-card__name">{pName(p)}, {p.age}</h3>
              <p className="girl-card__bio">{pBio(p)}</p>
              {p.scenes?.length > 0 && (
                <div className="girl-card__scenes">
                  {p.scenes.slice(0, 3).map((s) =>
                    <span key={s} className="girl-card__scene">{t.scene}: {s}</span>
                  )}
                </div>
              )}
              <button className="btn girl-card__cta">
                {p.id === activeId ? t.continueChat : t.startChat}
              </button>
            </div>
          </article>
        ))}
      </section>
    </>
  );
}
