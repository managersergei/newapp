import { useState } from "react";
import { api } from "../api";

interface MinesProps {
  balance: number;
  onBalance: (b: number) => void;
  onBack: () => void;
}

/* ---------- API response types ---------- */
type StartResponse = {
  gameId: string;
  tiles: number;
  mineCount: number;
  bet: number;
  serverSeedHash: string;
  clientSeed: string;
  balance: number;
};

type RevealSafe = {
  result: "safe";
  tile: number;
  multiplier: number;
  revealedCount: number;
  potential: number;
};

type RevealBust = {
  result: "bust";
  tile: number;
  payout: 0;
  mines: number[];
  serverSeed: string;
  balance: number;
};

type RevealCleared = {
  result: "cleared";
  tile: number;
  multiplier: number;
  payout: number;
  revealed: number[];
  mines: number[];
  serverSeed: string;
  balance: number;
};

type RevealResponse = RevealSafe | RevealBust | RevealCleared;

type CashoutResponse = {
  result: "cashout";
  multiplier: number;
  payout: number;
  revealed: number[];
  mines: number[];
  serverSeed: string;
  balance: number;
};

/* ---------- Component ---------- */
export default function Mines(props: MinesProps) {
  const [gameState, setGameState] = useState<"idle" | "playing" | "ended">(
    "idle"
  );
  const [bet, setBet] = useState<number>(0);
  const [mineCount, setMineCount] = useState<number>(3);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [gameId, setGameId] = useState<string>("");
  const [tiles, setTiles] = useState<
    { revealed: boolean; type?: "safe" | "bomb" }[]
  >(
    Array.from({ length: 25 }, () => ({
      revealed: false,
    }))
  );

  const [multiplier, setMultiplier] = useState<number>(0);
  const [potential, setPotential] = useState<number>(0);
  const [result, setResult] = useState<"bust" | "cleared" | "cashout" | null>(
    null
  );
  const [payout, setPayout] = useState<number>(0);
  const [serverSeedHash, setServerSeedHash] = useState<string>("");
  const [serverSeed, setServerSeed] = useState<string>("");

  /* ---------- Helpers ---------- */
  const resetAll = () => {
    setGameState("idle");
    setBet(0);
    setMineCount(3);
    setLoading(false);
    setError(null);
    setGameId("");
    setTiles(
      Array.from({ length: 25 }, () => ({
        revealed: false,
      }))
    );
    setMultiplier(0);
    setPotential(0);
    setResult(null);
    setPayout(0);
    setServerSeedHash("");
    setServerSeed("");
  };

  const updateTile = (
    index: number,
    data: { revealed: boolean; type?: "safe" | "bomb" }
  ) => {
    setTiles((prev) => {
      const copy = [...prev];
      copy[index] = { ...copy[index], ...data };
      return copy;
    });
  };

  /* ---------- Handlers ---------- */
  const handleStart = async () => {
    if (bet <= 0 || bet > props.balance) {
      setError("Ставка должна быть > 0 и ≤ текущего баланса");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const resp = (await api.minesStart(bet, mineCount)) as StartResponse;
      setGameId(resp.gameId);
      setServerSeedHash(resp.serverSeedHash);
      props.onBalance(resp.balance);
      setGameState("playing");
      setTiles(
        Array.from({ length: 25 }, () => ({
          revealed: false,
        }))
      );
      setMultiplier(0);
      setPotential(0);
      setResult(null);
      setPayout(0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Ошибка");
    } finally {
      setLoading(false);
    }
  };

  const handleTileClick = async (i: number) => {
    if (loading) return;
    if (tiles[i].revealed) return;
    setLoading(true);
    setError(null);
    try {
      const resp = (await api.minesReveal(gameId, i)) as RevealResponse;
      if (resp.result === "safe") {
        updateTile(i, { revealed: true, type: "safe" });
        setMultiplier(resp.multiplier);
        setPotential(resp.potential);
      } else if (resp.result === "bust") {
        updateTile(i, { revealed: true, type: "bomb" });
        resp.mines.forEach((m) => updateTile(m, { revealed: true, type: "bomb" }));
        setResult("bust");
        setPayout(0);
        setServerSeed(resp.serverSeed);
        props.onBalance(resp.balance);
        setGameState("ended");
      } else if (resp.result === "cleared") {
        // reveal all safe tiles
        const minesSet = new Set(resp.mines);
        for (let idx = 0; idx < 25; idx++) {
          if (minesSet.has(idx)) {
            updateTile(idx, { revealed: true, type: "bomb" });
          } else {
            updateTile(idx, { revealed: true, type: "safe" });
          }
        }
        setResult("cleared");
        setMultiplier(resp.multiplier);
        setPayout(resp.payout);
        setServerSeed(resp.serverSeed);
        props.onBalance(resp.balance);
        setGameState("ended");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Ошибка");
    } finally {
      setLoading(false);
    }
  };

  const handleCashout = async () => {
    if (loading) return;
    setLoading(true);
    setError(null);
    try {
      const resp = (await api.minesCashout(gameId)) as CashoutResponse;
      setResult("cashout");
      setMultiplier(resp.multiplier);
      setPayout(resp.payout);
      setServerSeed(resp.serverSeed);
      // reveal safe tiles that were already opened
      resp.revealed.forEach((idx) =>
        updateTile(idx, { revealed: true, type: "safe" })
      );
      // reveal mines
      resp.mines.forEach((idx) =>
        updateTile(idx, { revealed: true, type: "bomb" })
      );
      props.onBalance(resp.balance);
      setGameState("ended");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Ошибка");
    } finally {
      setLoading(false);
    }
  };

  const handleAgain = () => {
    resetAll();
  };

  /* ---------- Render ---------- */
  return (
    <div className="mines-game">
      {/* Back button */}
      <button onClick={props.onBack} disabled={loading}>
        ← Лобби
      </button>

      {/* Global error */}
      {error && <div className="error">{error}</div>}

      {/* Idle state */}
      {gameState === "idle" && (
        <div className="setup">
          <div>
            <label>
              Ставка:
              <input
                type="number"
                min={1}
                max={props.balance}
                value={bet === 0 ? "" : bet}
                onChange={(e) => setBet(Number(e.target.value))}
                disabled={loading}
              />
            </label>
          </div>
          <div>
            Мин:
            {[...Array(24)].map((_, idx) => {
              const count = idx + 1;
              return (
                <button
                  key={count}
                  onClick={() => setMineCount(count)}
                  disabled={loading}
                  className={mineCount === count ? "selected" : ""}
                >
                  {count}
                </button>
              );
            })}
          </div>
          <button onClick={handleStart} disabled={loading}>
            Играть
          </button>
        </div>
      )}

      {/* Playing state */}
      {gameState === "playing" && (
        <div className="playing">
          <div className="info">
            <div>Множитель: {multiplier.toFixed(2)}×</div>
            <div>Потенциальный выигрыш: {potential.toFixed(2)}</div>
            {multiplier > 0 && (
              <button onClick={handleCashout} disabled={loading}>
                Забрать
              </button>
            )}
          </div>
          <div className="mines-grid">
            {tiles.map((t, idx) => (
              <div
                key={idx}
                className={`tile ${
                  t.revealed
                    ? t.type === "safe"
                      ? "safe"
                      : "bomb"
                    : "hidden"
                }`}
                onClick={() => handleTileClick(idx)}
              >
                {t.revealed ? (t.type === "safe" ? "💎" : "💣") : ""}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Ended state */}
      {gameState === "ended" && (
        <div className="ended">
          {result === "bust" && <div className="status">Проигрыш</div>}
          {(result === "cleared" || result === "cashout") && (
            <div className="status">
              Выигрыш: {payout.toFixed(2)} ({multiplier.toFixed(2)}×)
            </div>
          )}
          <div className="verification">
            <div>Server seed hash: {serverSeedHash}</div>
            <div>Server seed: {serverSeed}</div>
          </div>
          <button onClick={handleAgain} disabled={loading}>
            Ещё раз
          </button>
        </div>
      )}
    </div>
  );
}
