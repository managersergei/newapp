import React, { useState } from "react";

const KEY = "vp.age21";
export function AgeGate({ t }) {
  const [passed, setPassed] = useState(() => {
    try { return localStorage.getItem(KEY) === "true"; } catch { return false; }
  });
  if (passed) return null;
  return (
    <div className="gate-backdrop" role="dialog" aria-modal="true">
      <div className="gate-card">
        <div className="seal" aria-hidden="true">21+</div>
        <h1>{t.gateTitle}</h1>
        <p>{t.gateSub}</p>
        <div className="gate-actions">
          <button className="btn btn--ghost"
                  onClick={() => { try { window.Telegram?.WebApp?.close?.(); } catch {} }}>
            {t.gateNo}
          </button>
          <button className="btn"
                  onClick={() => { try { localStorage.setItem(KEY, "true"); } catch {} setPassed(true); }}>
            {t.gateYes}
          </button>
        </div>
      </div>
    </div>
  );
}
