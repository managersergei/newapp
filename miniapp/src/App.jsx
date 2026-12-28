/* VelvetPulse — React mirror of the vanilla Mini App.
 * The design tokens + app.css are shared with the production build
 * at /app/static/miniapp. This mirror exists so Vite-based dev work
 * stays in sync. Business logic matches the vanilla modules 1-for-1.
 * ---------------------------------------------------------------- */

import React, { useEffect, useState, useCallback } from "react";
import { HashRouter, Routes, Route, useNavigate, useLocation } from "./lib/router.jsx";
import { Girls } from "./components/Girls.jsx";
import { Chats } from "./components/Chats.jsx";
import { Chat } from "./components/Chat.jsx";
import { Vault } from "./components/Vault.jsx";
import { Create } from "./components/Create.jsx";
import { Store } from "./components/Store.jsx";
import { Memory } from "./components/Memory.jsx";
import { Streak } from "./components/Streak.jsx";
import { Paywall } from "./components/Paywall.jsx";
import { AgeGate } from "./components/AgeGate.jsx";
import { apiFetch } from "./lib/api.js";
import { getT } from "./lib/i18n.js";

const tg = typeof window !== "undefined" ? window.Telegram?.WebApp : null;

export default function App() {
  tg?.ready?.();
  tg?.expand?.();

  const [boot, setBoot] = useState(null);
  const [vault, setVault] = useState([]);
  const [memories, setMemories] = useState([]);
  const [streak, setStreak] = useState(null);
  const [poseCatalog, setPoseCatalog] = useState({ poses: [], outfits: [] });
  const [toast, setToast] = useState(null);
  const [showStreak, setShowStreak] = useState(false);
  const [showPaywall, setShowPaywall] = useState(false);

  const t = getT(boot?.user?.lang);
  const isRu = (boot?.user?.lang || "ru").startsWith("ru");

  const refresh = useCallback(async () => {
    try {
      const [b, v, m, d, p] = await Promise.all([
        apiFetch("/api/tma/bootstrap"),
        apiFetch("/api/tma/vault").catch(() => ({ items: [] })),
        apiFetch("/api/tma/memories").catch(() => ({ memories: [] })),
        apiFetch("/api/tma/daily").catch(() => null),
        apiFetch("/api/tma/vault/pose-catalog").catch(() => ({ poses: [], outfits: [] })),
      ]);
      setBoot(b);
      setVault(v.items || []);
      setMemories(m.memories || []);
      setStreak(d);
      setPoseCatalog(p);
    } catch (e) {
      setToast({ msg: e.message, kind: "err" });
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  if (!boot) {
    return (
      <div className="app-shell">
        <div className="skel" style={{ height: 56, marginBottom: 16 }} />
        <div className="skel" style={{ height: 360, marginBottom: 16 }} />
        <div className="skel" style={{ height: 120 }} />
      </div>
    );
  }

  const ctx = { boot, t, isRu, vault, memories, streak, poseCatalog, setToast, refresh };

  return (
    <HashRouter>
      <AgeGate t={t} />
      <div className="app-shell">
        <Topbar
          boot={boot}
          t={t}
          isRu={isRu}
          onLangFlip={async () => {
            const next = isRu ? "en" : "ru";
            await apiFetch("/api/tma/lang", {
              method: "POST",
              body: JSON.stringify({ lang: next }),
            });
            refresh();
          }}
          onEnergyTap={() => {
            if ((boot.user.energy_balance ?? 0) <= 0) setShowPaywall(true);
            else setShowStreak(true);
          }}
        />
        <main id="screen">
          <Routes>
            <Route path="/" element={<Girls ctx={ctx} />} />
            <Route path="/chats" element={<Chats ctx={ctx} />} />
            <Route path="/chat/:slug" element={<Chat ctx={ctx} />} />
            <Route path="/vault" element={<Vault ctx={ctx} />} />
            <Route path="/create" element={<Create ctx={ctx} />} />
            <Route path="/store" element={<Store ctx={ctx} />} />
            <Route path="/memory" element={<Memory ctx={ctx} />} />
          </Routes>
        </main>
        <BottomNav t={t} />
      </div>
      {showStreak && <Streak ctx={ctx} onClose={() => setShowStreak(false)} />}
      {showPaywall && <Paywall ctx={ctx} onClose={() => setShowPaywall(false)} />}
      {toast && <Toast {...toast} onDone={() => setToast(null)} />}
    </HashRouter>
  );
}

function Topbar({ boot, t, isRu, onLangFlip, onEnergyTap }) {
  const u = boot.user;
  return (
    <header className="topbar" role="banner">
      <div className="brand-row">
        <span className="brand-title">VelvetPulse</span>
        <span className="badge-21">21+</span>
      </div>
      <div className="status-pills">
        <button className="pill pill-lang" onClick={onLangFlip} aria-label="language">
          {isRu ? "RU" : "EN"}
        </button>
        <button className="pill pill-energy" onClick={onEnergyTap} aria-label={t.energy}>
          ⚡ {u.energy_balance}
        </button>
        {u.is_vip && <span className="pill pill-vip">{t.vip}</span>}
      </div>
    </header>
  );
}

function BottomNav({ t }) {
  const loc = useLocation();
  const navigate = useNavigate();
  const items = [
    { key: "girls",  label: t.navGirls,  ico: "💋", target: "/" },
    { key: "chats",  label: t.navChats,  ico: "💬", target: "/chats" },
    { key: "vault",  label: t.navVault,  ico: "🔒", target: "/vault" },
    { key: "create", label: t.navCreate, ico: "🎨", target: "/create" },
    { key: "store",  label: t.navStore,  ico: "👑", target: "/store" },
  ];
  const active = (target) => target === "/" ? loc.pathname === "/"
    : loc.pathname === target
    || (target === "/chats" && loc.pathname.startsWith("/chat/"));
  return (
    <nav className="bottom-nav" role="navigation">
      {items.map((it) => (
        <button key={it.key}
          className={"nav-btn" + (active(it.target) ? " is-active" : "")}
          onClick={() => navigate(it.target)}
          aria-label={it.label}>
          <span className="nav-ico" aria-hidden="true">{it.ico}</span>
          <span>{it.label}</span>
        </button>
      ))}
    </nav>
  );
}

function Toast({ msg, kind, onDone }) {
  useEffect(() => {
    const id = setTimeout(onDone, 2800);
    return () => clearTimeout(id);
  }, [onDone]);
  return (
    <div className={"toast " + (kind === "err" ? "toast--err" : kind === "ok" ? "toast--ok" : "")}>
      {msg}
    </div>
  );
}
