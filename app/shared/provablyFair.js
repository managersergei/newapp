// Общий provably-fair движок (HMAC-SHA256, commit-reveal).
// Исходы детерминированы: serverSeed + clientSeed + nonce. serverSeedHash
// показывается игроку ДО ставки; serverSeed раскрывается после окончания —
// игрок может проверить, что расклад не подкручивали.
import crypto from 'node:crypto';

export function genServerSeed() {
  return crypto.randomBytes(32).toString('hex');
}

export function hashServerSeed(serverSeed) {
  return crypto.createHash('sha256').update(serverSeed).digest('hex');
}

// Поток float-ов в [0,1) из HMAC(serverSeed, `${clientSeed}:${nonce}:${round}`).
// Каждый раунд даёт 32 байта = 8 uint32 = 8 float-ов.
export function floatStream(serverSeed, clientSeed, nonce, count) {
  const out = [];
  let round = 0;
  while (out.length < count) {
    const mac = crypto
      .createHmac('sha256', serverSeed)
      .update(`${clientSeed}:${nonce}:${round}`)
      .digest();
    for (let i = 0; i + 4 <= mac.length && out.length < count; i += 4) {
      out.push(mac.readUInt32BE(i) / 0x100000000); // [0,1)
    }
    round += 1;
  }
  return out;
}

// Честная перестановка 0..tiles-1 (Fisher-Yates на pf-флоатах).
export function shuffledPositions(serverSeed, clientSeed, nonce, tiles = 25) {
  const floats = floatStream(serverSeed, clientSeed, nonce, tiles);
  const arr = Array.from({ length: tiles }, (_, i) => i);
  for (let i = tiles - 1; i >= 1; i -= 1) {
    const j = Math.floor(floats[i] * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

// Мины = первые mineCount позиций перестановки.
export function minePositions(serverSeed, clientSeed, nonce, mineCount, tiles = 25) {
  const perm = shuffledPositions(serverSeed, clientSeed, nonce, tiles);
  return new Set(perm.slice(0, mineCount));
}
