// app/client/src/games/Crash.tsx
import { useState, useEffect, useRef } from "react";
import type { ChangeEvent, MouseEvent } from "react";
import { api } from "../api";

/* ---------- Types from API (casted) ---------- */
interface StartResp {
  gameId: string;
  bet: number;
  serverSeedHash: string;
  clientSeed: string;
  balance: number;
}
interface StateResp {
  status: "active" | "bust" | "won";
  multiplier: number;
  crashPoint?: number;
  serverSeed?: string;
}
interface CashoutSuccess {
  result: "cashout";
  multiplier: number;
  payout: number;
  crashPoint: number;
  serverSeed: string;
  balance: number;
}
interface CashoutBust {
  result: "bust";
  crashPoint: number;
  serverSeed: string;
  payout: 0;
  balance: number;
}
type CashoutResp = CashoutSuccess | CashoutBust;

/* ---------- Props ---------- */
interface CrashProps {
  balance: number;
  onBalance: (b: number) => void;
  onBack: () => void;
}

/* ---------- Component ---------- */
export default function Crash({ balance, onBalance, onBack }: CrashProps) {
  /* ----- UI state ----- */
  const [bet, setBet] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [gameId, setGameId] = useState<string | null>(null);
  const [multiplier, setMultiplier] = useState<number>(1);
  const [status, setStatus] = useState<"idle" | "playing" | "ended">("idle");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    type: "cashout" | "bust";
    multiplier: number;
    payout: number;
    crashPoint: number;
    serverSeed: string;
    serverSeedHash: string;
  } | null>(null);
  const [history, setHistory] = useState<number[]>([]);

  /* ----- refs for cleanup ----- */
  const intervalRef = useRef<number | null>(null);
  const isMounted = useRef(true);
  useEffect(() => {
    return () => {
      isMounted.current = false;
      if (intervalRef.current) clearInterval(intervalRef.current);
    };
  }, []);

  /* ----- Helpers ----- */
  const getMultiplierColor = (m: number) => {
    if (m < 2) return "#00e701"; // green
    if (m <= 5) return "#f5c518"; // amber
    return "#ed4163"; // red
  };

  const startPolling = (id: string) => {
    intervalRef.current = window.setInterval(async () => {
      try {
        const r = (await api.crashState(id)) as StateResp;
        if (!isMounted.current) return;
        setMultiplier(r.multiplier);
        if (r.status === "bust") {
          // crash without cashout
          const crashResult: CashoutBust = {
            result: "bust",
            crashPoint: r.crashPoint ?? 0,
            serverSeed: r.serverSeed ?? "",
            payout: 0,
            balance,
          };
          handleCashoutResponse(crashResult);
        }
        // status 'won' is not used – cashout ends the game
      } catch (e: any) {
        if (!isMounted.current) return;
        setError(e?.message ?? "Ошибка получения состояния");
      }
    }, 120);
  };

  const stopPolling = () => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
  };

  const handleCashoutResponse = (resp: CashoutResp) => {
    stopPolling();
    const startHash = startHashRef.current;
    if (resp.result === "cashout") {
      setResult({
        type: "cashout",
        multiplier: resp.multiplier,
        payout: resp.payout,
        crashPoint: resp.crashPoint,
        serverSeed: resp.serverSeed,
        serverSeedHash: startHash,
      });
    } else {
      setResult({
        type: "bust",
        multiplier: resp.crashPoint,
        payout: 0,
        crashPoint: resp.crashPoint,
        serverSeed: resp.serverSeed,
        serverSeedHash: startHash,
      });
    }
    onBalance(resp.balance);
    setHistory((h) => {
      const newHist = [resp.crashPoint, ...h];
      return newHist.slice(0, 10);
    });
    setStatus("ended");
  };

  const startHashRef = useRef<string>(""); // keep hash for verification

  /* ----- Handlers ----- */
  const onBetChange = (e: ChangeEvent<HTMLInputElement>) => {
    setBet(e.target.value);
    setError(null);
  };

  const onPlay = async (e: MouseEvent) => {
    e.preventDefault();
    if (loading) return;
    const betNum = Number(bet);
    if (!betNum || betNum <= 0 || betNum > balance) {
      setError("Ставка должна быть >0 и ≤ текущего баланса");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const r = (await api.crashStart(betNum)) as StartResp;
      if (!isMounted.current) return;
      startHashRef.current = r.serverSeedHash;
      setGameId(r.gameId);
      setMultiplier(1);
      setStatus("playing");
      onBalance(r.balance);
      startPolling(r.gameId);
    } catch (e: any) {
      setError(e?.message ?? "Не удалось начать игру");
    } finally {
      if (isMounted.current) setLoading(false);
    }
  };

  const onCashout = async (e: MouseEvent) => {
    e.preventDefault();
    if (loading || !gameId) return;
    setLoading(true);
    setError(null);
    try {
      const r = (await api.crashCashout(gameId)) as CashoutResp;
      if (!isMounted.current) return;
      handleCashoutResponse(r);
    } catch (e: any) {
      setError(e?.message ?? "Ошибка при выводе");
    } finally {
      if (isMounted.current) setLoading(false);
    }
  };

  const onAgain = () => {
    setBet("");
    setResult(null);
    setGameId(null);
    setMultiplier(1);
    setStatus("idle");
    setError(null);
  };

  /* ----- Render ----- */
  return (
    <div className="crash-game">
      {/* Back button – always visible */}
      <button className="back" onClick={onBack}>
        ← Лобби
      </button>

      {/* Error line */}
      {error && <div className="error">{error}</div>}

      {/* Idle – bet panel */}
      {status === "idle" && (
        <div className="bet-panel">
          <input
            type="number"
            placeholder="Ставка"
            value={bet}
            onChange={onBetChange}
            min={1}
            max={balance}
            disabled={loading}
          />
          <button
            className="play-btn"
            onClick={onPlay}
            disabled={loading}
          >
            {loading ? "Запуск..." : "Играть"}
          </button>
        </div>
      )}

      {/* Playing – multiplier & cashout */}
      {status === "playing" && (
        <div
          className="crash-screen"
          style={{
            boxShadow: "var(--win-glow)",
            textAlign: "center",
          }}
        >
          <div
            className="multiplier-big"
            style={{
              color: getMultiplierColor(multiplier),
              fontSize: "3rem",
              fontFamily: "tabular-nums",
            }}
          >
            ×{multiplier.toFixed(2)}
          </div>
          <button
            className="cashout-btn"
            onClick={onCashout}
            disabled={loading}
          >
            {loading ? "Вывод..." : `Забрать ×${multiplier.toFixed(2)}`}
          </button>
        </div>
      )}

      {/* Ended – result & verification */}
      {status === "ended" && result && (
        <div className="crash-screen">
          <div
            className="multiplier-big"
            style={{
              color:
                result.type === "bust"
                  ? "#ed4163"
                  : getMultiplierColor(result.multiplier),
              fontSize: "3rem",
              fontFamily: "tabular-nums",
              boxShadow:
                result.type === "bust"
                  ? "var(--crash-glow)"
                  : "var(--win-glow)",
            }}
          >
            {result.type === "bust"
              ? `CRASHED @ ×${result.crashPoint.toFixed(2)}`
              : `WIN ×${result.multiplier.toFixed(2)}`}
          </div>
          {result.type === "cashout" && (
            <div>
              Выигрыш: {result.payout} (×{result.multiplier.toFixed(2)})
            </div>
          )}
          <div className="verification">
            <div>Hash: {result.serverSeedHash}</div>
            <div>Seed: {result.serverSeed}</div>
          </div>
          <button className="play-btn" onClick={onAgain}>
            Ещё раз
          </button>
        </div>
      )}

      {/* History pills */}
      {history.length > 0 && (
        <div className="crash-history">
          {history.map((point, idx) => (
            <span
              key={idx}
              className="result-pill"
              style={{
                backgroundColor: point >= 2 ? "#00e701" : "#ed4163",
                color: "#000",
                padding: "0.2rem 0.5rem",
                borderRadius: "0.5rem",
                margin: "0.2rem",
                display: "inline-block",
                fontSize: "0.9rem",
              }}
            >
              ×{point.toFixed(2)}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
