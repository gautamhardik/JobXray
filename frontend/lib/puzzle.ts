// The small puzzle that shows a person's browser is asking, not a script (backend/app/botcheck.py).

export type Puzzle = { salt: string; bits: number; expires: number; signature: string };
export type Proof = Puzzle & { answer: number };

const TOGETHER = 400;

export async function solve(puzzle: Puzzle): Promise<Proof> {
  if (puzzle.bits <= 0) return { ...puzzle, answer: 0 };
  if (!globalThis.crypto?.subtle) throw new Error("Open JobXray over https to start a check.");
  if (puzzle.bits > 30) throw new Error("The server asked for a check this browser cannot do. Try again later.");
  const encoder = new TextEncoder();
  for (let start = 0; ; start += TOGETHER) {
    if (Date.now() / 1000 > puzzle.expires) throw new Error("That took too long. Press Investigate again.");
    const hashes = await Promise.all(
      Array.from({ length: TOGETHER }, (_, i) => crypto.subtle.digest("SHA-256", encoder.encode(`${puzzle.salt}:${start + i}`))),
    );
    const found = hashes.findIndex((hash) => new DataView(hash).getUint32(0) >>> (32 - puzzle.bits) === 0);
    if (found >= 0) return { ...puzzle, answer: start + found };
  }
}
