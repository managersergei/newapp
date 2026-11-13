// Mines — честная математика множителя.
// mult(k) = edge · C(tiles,k) / C(tiles-mines,k)
//   k      — сколько безопасных клеток вскрыто
//   mines  — число мин
//   edge   — 0.99 (домашнее преимущество 1%)
// Проверки: tiles=25. m=1,k=1 → 0.99·25/24 = 1.0312;  m=24,k=1 → 0.99·25 = 24.75.

export const TILES = 25;
export const HOUSE_EDGE = 0.99;

function comb(n, k) {
  if (k < 0 || k > n) return 0;
  k = Math.min(k, n - k);
  let r = 1;
  for (let i = 0; i < k; i += 1) r = (r * (n - i)) / (i + 1);
  return r;
}

export function minesMultiplier(safeRevealed, mineCount, tiles = TILES, edge = HOUSE_EDGE) {
  if (safeRevealed <= 0) return 1;
  const safe = tiles - mineCount;
  if (safeRevealed > safe) return 0;
  const m = edge * (comb(tiles, safeRevealed) / comb(safe, safeRevealed));
  return Math.round(m * 10000) / 10000;
}

// Полная таблица множителей для данного числа мин (k = 1..safe).
export function minesMultiplierTable(mineCount, tiles = TILES, edge = HOUSE_EDGE) {
  const safe = tiles - mineCount;
  const t = [];
  for (let k = 1; k <= safe; k += 1) t.push(minesMultiplier(k, mineCount, tiles, edge));
  return t;
}

export function maxSafeTiles(mineCount, tiles = TILES) {
  return tiles - mineCount;
}
