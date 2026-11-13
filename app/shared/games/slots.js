// Slots — честный слот (3 барабана, одна линия), provably-fair.
// Каждый барабан независимо тянет символ по весам. Выплата — за 3 одинаковых.
// Веса и paytable подобраны под RTP ≈ 0.97 (в коридоре 0.93..0.99).
import { floatStream } from '../provablyFair.js';

// weight — вес на барабане; pay3 — множитель ставки за три одинаковых.
export const SYMBOLS = [
  { key: 'cherry', emoji: '🍒', weight: 40, pay3: 8 },
  { key: 'lemon', emoji: '🍋', weight: 30, pay3: 12 },
  { key: 'bell', emoji: '🔔', weight: 15, pay3: 24 },
  { key: 'star', emoji: '⭐', weight: 8, pay3: 60 },
  { key: 'diamond', emoji: '💎', weight: 5, pay3: 150 },
  { key: 'seven', emoji: '7️⃣', weight: 2, pay3: 450 },
];

const TOTAL_WEIGHT = SYMBOLS.reduce((s, x) => s + x.weight, 0);

function pickSymbol(f) {
  let t = f * TOTAL_WEIGHT;
  for (const s of SYMBOLS) {
    if (t < s.weight) return s;
    t -= s.weight;
  }
  return SYMBOLS[SYMBOLS.length - 1];
}

// Один спин: 3 барабана. Возвращает символы и множитель выплаты.
export function spin(serverSeed, clientSeed, nonce) {
  const f = floatStream(serverSeed, clientSeed, nonce, 3);
  const reels = [pickSymbol(f[0]), pickSymbol(f[1]), pickSymbol(f[2])];
  const allSame = reels[0].key === reels[1].key && reels[1].key === reels[2].key;
  const multiplier = allSame ? reels[0].pay3 : 0;
  return {
    reels: reels.map((r) => r.key),
    symbols: reels.map((r) => r.emoji),
    multiplier,
  };
}

// Теоретический RTP (для справки/тестов): Σ p^3 · pay3.
export function theoreticalRTP() {
  return SYMBOLS.reduce((acc, s) => {
    const p = s.weight / TOTAL_WEIGHT;
    return acc + p * p * p * s.pay3;
  }, 0);
}
