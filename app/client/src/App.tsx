import { useEffect, useState } from 'react';
import { api, initTelegram } from './api';
import type { LevelInfo, LbPlayer } from './api';
import Mines from './games/Mines';
import Crash from './games/Crash';
import ChickenRoad from './games/ChickenRoad';
import Slots from './games/Slots';
import Stats from './games/Stats';
import Signals from './games/Signals';
import './App.css';

type GameKey = 'mines' | 'crash' | 'chicken' | 'slots';

const GAMES: { key: GameKey; title: string; emoji: string; desc: string }[] = [
  { key: 'mines', title: 'Mines', emoji: '💣', desc: 'Открывай клетки — множитель растёт. Забери до мины.' },
  { key: 'crash', title: 'Crash', emoji: '🚀', desc: 'Множитель летит вверх. Успей забрать до краха.' },
  { key: 'chicken', title: 'Chicken Road', emoji: '🐔', desc: 'Переходи дорогу шаг за шагом. Забери до провала.' },
  { key: 'slots', title: 'Slots', emoji: '🎰', desc: 'Крути барабаны. Три одинаковых — выигрыш.' },
];

export default function App() {
  const [balance, setBalance] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [active, setActive] = useState<GameKey | null>(null);
  const [bonusClaimable, setBonusClaimable] = useState(false);
  const [level, setLevel] = useState<LevelInfo | null>(null);
  const [boardOpen, setBoardOpen] = useState(false);
  const [board, setBoard] = useState<LbPlayer[] | null>(null);
  const [statsOpen, setStatsOpen] = useState(false);
  const [signalsOpen, setSignalsOpen] = useState(false);

  const openBoard = () => {
    setBoardOpen(true);
    api.leaderboard()
      .then((r) => setBoard(r.players))
      .catch((e) => setErr(String(e?.message || e)));
  };

  const loadSession = () => {
    api.session()
      .then((s) => {
        setBalance(s.balance);
        setBonusClaimable(!!s.bonus?.claimable);
        setLevel(s.level ?? null);
      })
      .catch((e) => setErr(String(e?.message || e)));
  };

  useEffect(() => {
    initTelegram();
    loadSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // обновлять баланс/уровень при возврате в лобби
  useEffect(() => {
    if (active === null) loadSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  const claimBonus = () => {
    api.claimBonus()
      .then((r) => {
        if (r.claimed) {
          setBalance(r.balance);
          setBonusClaimable(false);
        }
      })
      .catch((e) => setErr(String(e?.message || e)));
  };

  return (
    <div className="app">
      <header className="topbar">
        <span className="logo">🎲 SpinNest</span>
        <span className="topbar-right">
          {level && (
            <span className="level-badge" title={`XP ${level.xp} · ещё ${level.xpForNext - level.xpInLevel} до ур. ${level.level + 1}`}>
              Lv {level.level}
              <span className="xp-bar">
                <span className="xp-fill" style={{ width: `${Math.round((level.xpInLevel / level.xpForNext) * 100)}%` }} />
              </span>
            </span>
          )}
          <span className="balance" title="Виртуальные монеты">
            {balance === null ? '…' : `${balance}`} <b>🪙</b>
          </span>
        </span>
      </header>

      {err && <div className="error">Ошибка связи: {err}</div>}

      {signalsOpen ? (
        <Signals onBack={() => setSignalsOpen(false)} />
      ) : statsOpen ? (
        <Stats onBack={() => setStatsOpen(false)} />
      ) : active === null ? (
        <main className="lobby">
          <section className="offer">
            <h2 className="offer-title">Честные игры. Настоящие шансы.</h2>
            <p className="offer-text">
              Бесплатные монеты на старт · <b>provably-fair</b> — каждую ставку можно проверить ·
              ежедневный бонус · уровни и лидерборд. Без вложений, без обмана.
            </p>
          </section>
          {bonusClaimable && (
            <button className="bonus-banner" onClick={claimBonus}>
              🎁 Забрать ежедневный бонус <b>+500 🪙</b>
            </button>
          )}
          <div className="lobby-head">
            <h1 className="lobby-title">Игры</h1>
            <span className="lobby-actions">
              <button className="lb-open" onClick={() => setSignalsOpen(true)}>📡 Сигналы</button>
              <button className="lb-open" onClick={openBoard}>🏆 Топ</button>
              <button className="lb-open" onClick={() => setStatsOpen(true)}>📊 Стата</button>
            </span>
          </div>
          {boardOpen && (
            <div className="leaderboard">
              <button className="back" onClick={() => setBoardOpen(false)}>← Закрыть</button>
              <h2 className="lb-title">🏆 Лидерборд</h2>
              {board === null ? (
                <p className="muted">Загрузка…</p>
              ) : (
                board.map((p, i) => (
                  <div key={p.id} className="lb-row">
                    <span className="lb-rank">#{i + 1}</span>
                    <span className="lb-name">{p.id.slice(0, 12)}</span>
                    <span className="lb-lvl">Lv {p.level}</span>
                    <span className="lb-bal">{p.balance} 🪙</span>
                  </div>
                ))
              )}
            </div>
          )}
          <div className="cards">
            {GAMES.map((g) => (
              <button key={g.key} className="card" onClick={() => setActive(g.key)}>
                <span className="card-emoji">{g.emoji}</span>
                <span className="card-body">
                  <span className="card-title">{g.title}</span>
                  <span className="card-desc">{g.desc}</span>
                </span>
              </button>
            ))}
          </div>
        </main>
      ) : active === 'mines' ? (
        <Mines balance={balance ?? 0} onBalance={(b) => setBalance(b)} onBack={() => setActive(null)} />
      ) : active === 'crash' ? (
        <Crash balance={balance ?? 0} onBalance={(b) => setBalance(b)} onBack={() => setActive(null)} />
      ) : active === 'chicken' ? (
        <ChickenRoad balance={balance ?? 0} onBalance={(b) => setBalance(b)} onBack={() => setActive(null)} />
      ) : (
        <Slots balance={balance ?? 0} onBalance={(b) => setBalance(b)} onBack={() => setActive(null)} />
      )}

      <footer className="foot">Виртуальные монеты. Честная математика, provably-fair.</footer>
    </div>
  );
}
