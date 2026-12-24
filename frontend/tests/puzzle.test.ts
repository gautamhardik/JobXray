import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { test } from "node:test";

import { solve } from "../lib/puzzle.ts";

test("the answer gives a hash with enough leading zero bits", async () => {
  const later = Math.floor(Date.now() / 1000) + 600;
  const proof = await solve({ salt: "abc", bits: 12, expires: later, signature: "s" });
  const hash = createHash("sha256").update(`abc:${proof.answer}`).digest();
  assert.equal(hash.readUInt32BE(0) >>> 20, 0);
  assert.equal(proof.signature, "s");
});

test("a puzzle that has run out is not worked on", async () => {
  await assert.rejects(solve({ salt: "abc", bits: 12, expires: 1, signature: "s" }), /too long/);
});
