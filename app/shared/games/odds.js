// Честный инфо-слой: НАСТОЯЩИЕ шансы наших игр — точная математика, не «прогноз».
// Исход provably-fair непредсказуем; тут мы показываем правдивые вероятности,
// множители и ожидание, а НЕ предсказание конкретного результата.
import { minesMultiplier, TILES } from './mines.js';
import { difficulty, chickenMultiplier } from './chickenroad.js';
import { SYMBOLS, theoreticalRTP } from './slots.js';

function round4(n) { return Math.round(n * 10000) / 10000; }

// Mines: шанс, что следующая клетка безопасна, множители и EV «открыть ещё одну».
export function minesOdds(mineCount, revealed = 0, tiles = TILES) {
  const remaining = tiles - revealed;
  const safeRemaining = tiles - mineCount - revealed;
  const nextSafeProb = remaining > 0 ? Math.max(0, safeRemaining) / remaining : 0;
  const currentMult = minesMultiplier(revealed, mineCount, tiles);
  const nextMult = minesMultiplier(revealed + 1, mineCount, tiles);
  return {
    nextSafeProb: round4(nextSafeProb),
    nextSafePct: round4(nextSafeProb * 100),
    currentMult,
    nextMult,
    evContinue: round4(nextSafeProb * nextMult), // ожидание: открыть ещё 1 и забрать
    safeLeft: Math.max(0, safeRemaining),
  };
}

// Crash: честная оценка шанса дожить до множителя x при эдже 1% (≈ 0.99/x).
export function crashReachProb(x) {
  if (x <= 1) return 1;
  return Math.min(1, round4(0.99 / x));
}
export function crashOdds(targets = [1.5, 2, 5, 10, 50]) {
  return targets.map((x) => ({ x, prob: crashReachProb(x), pct: round4(crashReachProb(x) * 100) }));
}

// Chicken Road: шанс пройти один шаг (q) и дожить до шага (q^k).
export function chickenOdds(name, step = 0) {
  const { q, lanes } = difficulty(name);
  return {
    stepSurviveProb: round4(q),
    stepSurvivePct: round4(q * 100),
    nextMult: chickenMultiplier(step + 1, name),
    reachNextProb: round4(Math.pow(q, step + 1)),
    lanes,
  };
}

// Slots: RTP и шанс каждой комбинации «три одинаковых».
export function slotsOdds() {
  const total = SYMBOLS.reduce((s, x) => s + x.weight, 0);
  const combos = SYMBOLS.map((s) => {
    const p = s.weight / total;
    return { symbol: s.emoji, prob3: round4(p * p * p), pct: round4(p * p * p * 100), pay: s.pay3 };
  });
  return { rtp: round4(theoreticalRTP()), rtpPct: round4(theoreticalRTP() * 100), combos };
}
