import { useState } from "react";
import type { FC, ChangeEvent, MouseEvent } from "react";
import { api } from "../api";

interface ChickenProps {
  balance: number;
  onBalance: (b: number) => void;
  onBack: () => void;
}

/* ---------- API response types ---------- */
type StartRes = {
  gameId: string;
  bet: number;
  difficulty: string;
  lanes: number;
  serverSeedHash: string;
  clientSeed: string;
  balance: number;
};

type StepSafe = {
  result: "safe";
  step: number;
  multiplier: number;
  potential: number;
};

type StepBust = {
  result: "bust";
  step: number;
  payout: 0;
  dangers: number[];
  serverSeed: string;
  balance: number;
};

type StepCleared = {
  result: "cleared";
  step: number;
  multiplier: number;
  payout: number;
  dangers: number[];
  serverSeed: string;
  balance: number;
};

type StepRes = StepSafe | StepBust | StepCleared;

type CashoutRes = {
  result: "cashout";
  step: number;
  multiplier: number;
  payout: number;
  dangers: number[];
  serverSeed: string;
  balance: number;
};

/* ---------- Helper ---------- */
const qMap: Record<string, number> = {
  easy: 0.95,
  medium: 0.86,
  hard: 0.75,
  hardcore: 0.6,
};

function mult(step: number, difficulty: string): number {
  const q = qMap[difficulty] ?? 0.95;
  return Number((0.99 / Math.pow(q, step)).toFixed(2));
}

/* ---------- Component ---------- */
const ChickenRoad: FC<ChickenProps> = ({ balance, onBalance, onBack }) => {
  const [phase, setPhase] = useState<"idle" | "playing" | "ended">("idle");
  const [bet, setBet] = useState<number>(0);
  const [difficulty, setDifficulty] = useState<string>("easy");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // game data
  const [gameId, setGameId] = useState<string>("");
  const [lanes, setLanes] = useState<number>(0);
  const [serverSeedHash, setServerSeedHash] = useState<string>("");
  const [, setClientSeed] = useState<string>("");

  // step data
  const [step, setStep] = useState<number>(0);
  const [currentMultiplier, setCurrentMultiplier] = useState<number>(0);
  const [potential, setPotential] = useState<number>(0);
  const [payout, setPayout] = useState<number>(0);
  // dangers: пишутся из ответов, визуальный показ опасных шагов на bust — TODO-полировка
  const [, setDangers] = useState<number[]>([]);
  const [serverSeed, setServerSeed] = useState<string>("");
  const [finalResult, setFinalResult] = useState<string>("");

  /* ---------- Handlers ---------- */
  const handleBetChange = (e: ChangeEvent<HTMLInputElement>) => {
    setBet(Number(e.target.value));
  };

  const handleDifficulty = (diff: string) => () => {
    setDifficulty(diff);
  };

  const startGame = async (e: MouseEvent) => {
    e.preventDefault();
    if (bet <= 0 || bet > balance) {
      setError("Invalid bet amount");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = (await api.chickenStart(bet, difficulty)) as StartRes;
      setGameId(res.gameId);
      setLanes(res.lanes);
      setServerSeedHash(res.serverSeedHash);
      setClientSeed(res.clientSeed);
      setStep(0);
      setCurrentMultiplier(0);
      setPotential(0);
      setPayout(0);
      setDangers([]);
      setServerSeed("");
      setFinalResult("");
      onBalance(res.balance);
      setPhase("playing");
    } catch (err: any) {
      setError(err?.message ?? "Failed to start game");
    } finally {
      setLoading(false);
    }
  };

  const makeStep = async (e: MouseEvent) => {
    e.preventDefault();
    if (!gameId) return;
    setLoading(true);
    setError(null);
    try {
      const res = (await api.chickenStep(gameId)) as StepRes;
      if (res.result === "safe") {
        setStep(res.step);
        setCurrentMultiplier(res.multiplier);
        setPotential(res.potential);
      } else if (res.result === "bust") {
        setStep(res.step);
        setPayout(0);
        setDangers(res.dangers);
        setServerSeed(res.serverSeed);
        setFinalResult("bust");
        onBalance(res.balance);
        setPhase("ended");
      } else if (res.result === "cleared") {
        setStep(res.step);
        setCurrentMultiplier(res.multiplier);
        setPayout(res.payout);
        setDangers(res.dangers);
        setServerSeed(res.serverSeed);
        setFinalResult("cleared");
        onBalance(res.balance);
        setPhase("ended");
      }
    } catch (err: any) {
      setError(err?.message ?? "Step request failed");
    } finally {
      setLoading(false);
    }
  };

  const cashout = async (e: MouseEvent) => {
    e.preventDefault();
    if (!gameId) return;
    setLoading(true);
    setError(null);
    try {
      const res = (await api.chickenCashout(gameId)) as CashoutRes;
      setStep(res.step);
      setCurrentMultiplier(res.multiplier);
      setPayout(res.payout);
      setDangers(res.dangers);
      setServerSeed(res.serverSeed);
      setFinalResult("cashout");
      onBalance(res.balance);
      setPhase("ended");
    } catch (err: any) {
      setError(err?.message ?? "Cashout failed");
    } finally {
      setLoading(false);
    }
  };

  const resetGame = () => {
    setPhase("idle");
    setBet(0);
    setDifficulty("easy");
    setError(null);
    setGameId("");
    setLanes(0);
    setServerSeedHash("");
    setClientSeed("");
    setStep(0);
    setCurrentMultiplier(0);
    setPotential(0);
    setPayout(0);
    setDangers([]);
    setServerSeed("");
    setFinalResult("");
  };

  /* ---------- Render ---------- */
  return (
    <div className="chicken-game">
      {/* Back button */}
      <button className="back" onClick={onBack} disabled={loading}>
        ← Лобби
      </button>

      {/* Error line */}
      {error && <div className="error">{error}</div>}

      {/* Idle – setup */}
      {phase === "idle" && (
        <div className="chicken-setup">
          <label>
            Ставка:
            <input
              type="number"
              min={1}
              max={balance}
              value={bet || ""}
              onChange={handleBetChange}
              disabled={loading}
            />
          </label>

          <div>
            Сложность:
            {["easy", "medium", "hard", "hardcore"].map((d) => (
              <button
                key={d}
                className={`diff-btn${difficulty === d ? " selected" : ""}`}
                onClick={handleDifficulty(d)}
                disabled={loading}
              >
                {d}
              </button>
            ))}
          </div>

          <button
            className="step-btn"
            onClick={startGame}
            disabled={loading || bet <= 0 || bet > balance}
          >
            Старт
          </button>
        </div>
      )}

      {/* Playing – road */}
      {phase === "playing" && (
        <>
          <div className="chicken-road">
            {Array.from({ length: lanes }).map((_v, i) => {
              const isPassed = i < step;
              const isCurrent = i === step;
              const multiplier = mult(i, difficulty);
              const stepClass = [
                "road-step",
                isPassed ? "passed" : "",
                isCurrent ? "current" : "",
              ]
                .join(" ")
                .trim();

              return (
                <div key={i} className={stepClass}>
                  <span className="step-mult">{multiplier}×</span>
                </div>
              );
            })}
          </div>

          <div className="chicken-controls">
            <button
              className="step-btn"
              onClick={makeStep}
              disabled={loading}
            >
              Шаг →
            </button>

            <button
              className="cashout-btn"
              onClick={cashout}
              disabled={loading || step === 0}
            >
              Забрать ×{currentMultiplier || 1}
            </button>
          </div>

          {/* Current info */}
          {currentMultiplier > 0 && (
            <div>
              Множитель: {currentMultiplier}× – Потенциал: {potential}
            </div>
          )}
        </>
      )}

      {/* Ended – result */}
      {phase === "ended" && (
        <div className="ended">
          {finalResult === "bust" && <div>Провал! Вы проиграли.</div>}
          {finalResult === "cleared" && (
            <div>Пройдено! Вы выиграли {payout}₽.</div>
          )}
          {finalResult === "cashout" && (
            <div>Вы забрали {payout}₽ (×{currentMultiplier}).</div>
          )}

          <div className="verification">
            Проверка честности: {serverSeedHash} → {serverSeed}
          </div>

          <button className="step-btn" onClick={resetGame} disabled={loading}>
            Ещё раз
          </button>
        </div>
      )}
    </div>
  );
};

export default ChickenRoad;
