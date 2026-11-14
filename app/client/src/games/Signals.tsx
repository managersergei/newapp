import { useEffect, useState } from 'react';
import { api } from '../api';
import type { Signal } from '../api';

interface SignalsProps {
  onBack: () => void;
}

/* ---------- helpers ---------- */
function formatRelative(createdAt: number): string {
  const diff = Date.now() - createdAt;
  const sec = Math.floor(diff / 1000);
  const min = Math.floor(sec / 60);
  const hour = Math.floor(min / 60);
  const day = Math.floor(hour / 24);

  if (day > 0) return `${day} дн назад`;
  if (hour > 0) return `${hour} час${hour > 1 ? 'а' : ''} назад`;
  if (min > 0) return `${min} мин назад`;
  return `только что`;
}

/* ---------- component ---------- */
export default function Signals({ onBack }: SignalsProps) {
  const [signals, setSignals] = useState<Signal[]>([]);
  const [game, setGame] = useState('');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [error, setError] = useState('');

  /* load list on mount */
  useEffect(() => {
    (async () => {
      try {
        const resp = (await api.signals()) as unknown as { signals: Signal[] };
        setSignals(resp.signals);
      } catch (_) {
        // silently ignore – UI will just stay empty
      }
    })();
  }, []);

  /* add new signal */
  const handleAdd = async () => {
    setError('');
    try {
      const resp = (await api.signalAdd(game, title, body)) as unknown as {
        ok: boolean;
        signal?: Signal;
      };
      if (resp.ok && resp.signal) {
        setSignals((prev) => [resp.signal!, ...prev]);
        setGame('');
        setTitle('');
        setBody('');
      } else {
        setError('нет прав');
      }
    } catch (_) {
      setError('нет прав');
    }
  };

  /* remove signal */
  const handleRemove = async (id: string) => {
    try {
      const resp = (await api.signalRemove(id)) as unknown as { ok: boolean };
      if (resp.ok) {
        setSignals((prev) => prev.filter((s) => s.id !== id));
      }
    } catch (_) {
      // silently ignore – could be 403
    }
  };

  return (
    <div className="signals-screen">
      {/* back button */}
      <button className="back" onClick={onBack}>
        ← Назад
      </button>

      {/* signals list */}
      {signals.length === 0 ? (
        <p>Сигналов пока нет</p>
      ) : (
        <div>
          {signals.map((s) => (
            <div key={s.id} className="signal-card">
              <span className="signal-game">{s.game}</span>
              <h3 className="signal-title">{s.title}</h3>
              <p className="signal-body">{s.body}</p>
              <small className="signal-time">{formatRelative(s.createdAt)}</small>
              <button
                className="signal-remove"
                onClick={() => handleRemove(s.id)}
                aria-label="Удалить сигнал"
              >
                ✕
              </button>
            </div>
          ))}
        </div>
      )}

      {/* admin form */}
      <div className="admin-form">
        <input
          className="admin-form input"
          type="text"
          placeholder="Игра"
          value={game}
          onChange={(e) => setGame(e.target.value)}
        />
        <input
          className="admin-form input"
          type="text"
          placeholder="Заголовок"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
        <textarea
          className="admin-form textarea"
          placeholder="Текст"
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
        <button className="add-btn" onClick={handleAdd}>
          Добавить
        </button>
        {error && <div className="error">{error}</div>}
      </div>
    </div>
  );
}
