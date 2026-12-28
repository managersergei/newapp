import React, { useState } from "react";
import { apiFetch, h } from "../lib/api.js";

export function Vault({ ctx }) {
  const { t, vault, poseCatalog } = ctx;
  const [pose, setPose] = useState("");
  const [outfit, setOutfit] = useState("");
  const [open, setOpen] = useState(false);
  const [viewUrl, setViewUrl] = useState(null);

  return (
    <>
      <header className="scr-head">
        <div className="eyebrow">{t.vaultEyebrow}</div>
        <h1 className="title">{t.vaultTitle}</h1>
        <p className="sub">{t.vaultSub}</p>
      </header>

      <section className="director-strip">
        <div className="director-strip__current">
          <div><strong>{t.poseLabel}:</strong> {pose || "—"}</div>
          <div><strong>{t.outfitLabel}:</strong> {outfit || "—"}</div>
        </div>
        <button className="btn btn--ghost btn--sm" onClick={() => { h.light(); setOpen((o) => !o); }}>
          {t.changeDirector}
        </button>
      </section>

      {open && (
        <section className="card">
          <div className="row" style={{ flexWrap: "wrap", gap: 6, marginBottom: 12 }}>
            <span className="muted" style={{ width: "100%", fontSize: 12 }}>{t.poseLabel}</span>
            {(poseCatalog?.poses || []).map((p) => (
              <button key={p} className={"chip " + (pose === p ? "is-active" : "")}
                      onClick={() => { h.light(); setPose(pose === p ? "" : p); }}>
                {p}
              </button>
            ))}
          </div>
          <div className="row" style={{ flexWrap: "wrap", gap: 6, marginBottom: 12 }}>
            <span className="muted" style={{ width: "100%", fontSize: 12 }}>{t.outfitLabel}</span>
            {(poseCatalog?.outfits || []).map((o) => (
              <button key={o} className={"chip " + (outfit === o ? "is-active" : "")}
                      onClick={() => { h.light(); setOutfit(outfit === o ? "" : o); }}>
                {o}
              </button>
            ))}
          </div>
          <button className="btn" onClick={async () => {
            try {
              h.medium();
              await apiFetch("/api/tma/vault/generate-preview", {
                method: "POST",
                body: JSON.stringify({ pose: pose || null, outfit: outfit || null }),
              });
              h.ok();
              ctx.refresh();
            } catch (e) { h.err(); ctx.setToast?.({ msg: e.message, kind: "err" }); }
          }}>{t.generatePhoto}</button>
        </section>
      )}

      <section className="vault-grid">
        {vault.map((v) => (
          <figure key={v.id} className={"vault-item " + (v.is_unlocked ? "is-revealed" : "is-locked")}
                  onClick={() => v.is_unlocked && setViewUrl(v.image_url)}>
            <img src={v.image_url} alt={v.caption || ""} loading="lazy" />
            <span className="vault-item__tag">{v.rating || "18+"}</span>
            {!v.is_unlocked && (
              <div className="vault-item__lock">
                <div>
                  <div className="ico">🔒</div>
                  <div style={{ fontSize: 12, opacity: 0.85 }}>{t.locked}</div>
                  <button className="btn btn--sm vault-item__price" onClick={async (ev) => {
                    ev.stopPropagation();
                    try {
                      const res = await apiFetch("/api/tma/checkout", {
                        method: "POST",
                        body: JSON.stringify({
                          product_code: "photo_unlock", provider: "tg_stars", vault_media_id: v.id,
                        }),
                      });
                      const url = res.invoice_url || res.pay_url;
                      if (url && window.Telegram?.WebApp?.openInvoice) {
                        window.Telegram.WebApp.openInvoice(url, (st) => {
                          if (st === "paid") { h.ok(); ctx.refresh(); }
                        });
                      }
                    } catch (e) { h.err(); ctx.setToast?.({ msg: e.message, kind: "err" }); }
                  }}>
                    {t.unlockBtn} · {v.star_price} ⭐
                  </button>
                </div>
              </div>
            )}
          </figure>
        ))}
      </section>

      {viewUrl && (
        <div className="viewer" onClick={() => setViewUrl(null)}>
          <button className="viewer__close">✕</button>
          <img src={viewUrl} alt="" />
        </div>
      )}
    </>
  );
}
