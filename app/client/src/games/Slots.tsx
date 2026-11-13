import { useState, useEffect, useRef } from "react";
import { api } from "../api";

interface SlotsProps {
  balance: number;
  onBalance: (b: number) => void;
  onBack: () => void;
}

/** shape of the response from api.slotsSpin */
interface SlotsResponse {
  reels: string[];
  symbols: string[];
  multiplier: number;
  bet: number;
  payout: number;
  serverSeedHash: string;
  serverSeed: string;
  balance: number;
}

/** emojis that can appear on the reels – used for the spin animation */
const EMOJIS = ["🍒", "🍋", "🔔", "⭐", "💎", "7️⃣"] as const;

export default function Slots(props: SlotsProps) {
  const { balance, onBalance, onBack } = props;

  const [bet, setBet] = useState<number>(1);
  const [spinning, setSpinning] = useState<boolean>(false);
  const [reels, setReels] = useState<string[]>(["❔", "❔", "❔"]);
  const [result, setResult] = useState<SlotsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const intervalRef = useRef<number | null>(null);

  /** start/stop animation of random emojis */
  const startAnimation = () => {
    intervalRef.current = window.setInterval(() => {
      setReels([
        EMOJIS[Math.floor(Math.random() * EMOJIS.length)],
        EMOJIS[Math.floor(Math.random() * EMOJIS.length)],
        EMOJIS[Math.floor(Math.random() * EMOJIS.length)],
      ]);
    }, 80);
  };

  const stopAnimation = () => {
    if (intervalRef.current !== null) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
  };

  /** cleanup on unmount */
  useEffect(() => {
    return () => stopAnimation();
  }, []);

  const handleSpin = async () => {
    if (spinning) return;
    if (bet <= 0 || bet > balance) {
      setError("Ставка должна быть > 0 и ≤ текущего баланса");
      return;
    }

    setError(null);
    setSpinning(true);
    setResult(null);
    startAnimation();

    try {
      const resp = (await api.slotsSpin(bet)) as SlotsResponse;
      stopAnimation();
      setReels(resp.symbols);
      setResult(resp);
      onBalance(resp.balance);
    } catch (e) {
      stopAnimation();
      setError((e as Error).message ?? "Ошибка сервера");
    } finally {
      setSpinning(false);
    }
  };

  const canSpin = !spinning && bet > 0 && bet <= balance;

  return (
    <div className="slots-game">
      {/* Controls */}
      <div className="slots-controls">
        <label>
          Ставка:
          <input
            type="number"
            min={1}
            max={balance}
            value={bet}
            disabled={spinning}
            onChange={(e) => setBet(Number(e.target.value))}
          />
        </label>
        <button
          className="spin-btn"
          onClick={handleSpin}
          disabled={!canSpin}
        >
          Spin
        </button>
        <button className="back" onClick={onBack}>
          ← Лобби
        </button>
      </div>

      {/* Reels */}
      <div className="reels">
        {reels.map((sym, idx) => (
          <div key={idx} className="reel">
            {sym}
          </div>
        ))}
      </div>

      {/* Result */}
      {result && (
        <div
          className="result"
          style={
            result.multiplier > 0
              ? { boxShadow: "var(--win-glow)" }
              : { opacity: 0.6 }
          }
        >
          {result.multiplier > 0
            ? `×${result.multiplier} · +${result.payout} 🪙`
            : "мимо"}
        </div>
      )}

      {/* Verification */}
      {result && (
        <div className="verification">
          <div>Hash: {result.serverSeedHash}</div>
          <div>Seed: {result.serverSeed}</div>
        </div>
      )}

      {/* Error */}
      {error && <div className="error">{error}</div>}

      {/* Paytable */}
      <div className="paytable">
        🍒×8&nbsp;&nbsp;🍋×12&nbsp;&nbsp;🔔×24&nbsp;&nbsp;⭐×60&nbsp;&nbsp;💎×150&nbsp;&nbsp;7️⃣×450
      </div>
    </div>
  );
}
