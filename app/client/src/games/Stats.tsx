import { useState, useEffect } from "react";
import { api } from "../api";

interface StatsProps {
  onBack: () => void;
}

/* Types that match the shape returned by api.stats() */
interface Summary {
  totalUsers: number;
  active24h: number;
  active7d: number;
  totalGames: number;
  byGame: {
    mines: number;
    crash: number;
    chicken: number;
    slots: number;
  };
}

interface User {
  id: string;
  balance: number;
  level: number;
  lastSeen: string | number;
  gamesPlayed: number;
  bonusesClaimed: number;
}

interface StatsResponse {
  summary: Summary;
  users: User[];
}

/* ------------------------------------------------------------------ */
/*                     Stats component implementation                  */
/* ------------------------------------------------------------------ */
export default function Stats({ onBack }: StatsProps) {
  const [data, setData] = useState<StatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  /* ------------------------------------------------------------------ */
  /*                     Load stats on mount                              */
  /* ------------------------------------------------------------------ */
  useEffect(() => {
    let cancelled = false;

    (async () => {
      try {
        const raw = await api.stats();               // returns unknown
        const result = raw as StatsResponse;         // cast to our type
        if (!cancelled) {
          setData(result);
        }
      } catch (e) {
        if (!cancelled) {
          const msg =
            e instanceof Error ? e.message : String(e);
          setError(msg);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  /* ------------------------------------------------------------------ */
  /*                     CSV export handler                               */
  /* ------------------------------------------------------------------ */
  const exportCsv = () => {
    if (!data) return;

    const header = [
      "id",
      "balance",
      "level",
      "gamesPlayed",
      "bonusesClaimed",
      "lastSeen",
    ];
    const rows = data.users.map((u) => [
      u.id,
      u.balance,
      u.level,
      u.gamesPlayed,
      u.bonusesClaimed,
      new Date(u.lastSeen).toISOString(),
    ]);

    const csvContent =
      [header, ...rows]
        .map((r) =>
          r
            .map((v) => {
              const s = String(v).replace(/"/g, '""');
              return `"${s}"`;
            })
            .join(",")
        )
        .join("\r\n") + "\r\n";

    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "spinnest-users.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  /* ------------------------------------------------------------------ */
  /*                     Render                                            */
  /* ------------------------------------------------------------------ */
  return (
    <div className="stats-screen">
      <button className="back" onClick={onBack}>
        ← Назад
      </button>

      {loading && <p>Загрузка…</p>}

      {error && <p className="error">{error}</p>}

      {data && (
        <>
          {/* Summary cards */}
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-num">{data.summary.totalUsers}</div>
              <div className="stat-label">Всего юзеров</div>
            </div>
            <div className="stat-card">
              <div className="stat-num">{data.summary.active24h}</div>
              <div className="stat-label">Актив 24ч</div>
            </div>
            <div className="stat-card">
              <div className="stat-num">{data.summary.active7d}</div>
              <div className="stat-label">Актив 7д</div>
            </div>
            <div className="stat-card">
              <div className="stat-num">{data.summary.totalGames}</div>
              <div className="stat-label">Всего игр</div>
            </div>

            {/* byGame breakdown */}
            <div className="stat-card">
              <div className="stat-num">{data.summary.byGame.mines}</div>
              <div className="stat-label">Mines</div>
            </div>
            <div className="stat-card">
              <div className="stat-num">{data.summary.byGame.crash}</div>
              <div className="stat-label">Crash</div>
            </div>
            <div className="stat-card">
              <div className="stat-num">{data.summary.byGame.chicken}</div>
              <div className="stat-label">Chicken</div>
            </div>
            <div className="stat-card">
              <div className="stat-num">{data.summary.byGame.slots}</div>
              <div className="stat-label">Slots</div>
            </div>
          </div>

          {/* Export button */}
          <button className="export-btn" onClick={exportCsv}>
            Экспорт CSV
          </button>

          {/* Users table */}
          <table className="stats-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Ур.</th>
                <th>Баланс</th>
                <th>Игр</th>
                <th>Бонусов</th>
                <th>Последний визит</th>
              </tr>
            </thead>
            <tbody>
              {data.users.map((u) => (
                <tr key={u.id} className="stats-row">
                  <td>{u.id.slice(0, 12)}</td>
                  <td>{u.level}</td>
                  <td>{u.balance}</td>
                  <td>{u.gamesPlayed}</td>
                  <td>{u.bonusesClaimed}</td>
                  <td>{new Date(u.lastSeen).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
