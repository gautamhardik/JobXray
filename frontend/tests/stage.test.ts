import assert from "node:assert/strict";
import { test } from "node:test";

import { toneOf } from "../lib/stage.ts";

test("each answer has its own light, and anything else keeps the scanner's", () => {
  assert.equal(toneOf("STOP"), "stop");
  assert.equal(toneOf("VERIFY FIRST"), "verify");
  assert.equal(toneOf("PROCEED"), "proceed");
  assert.equal(toneOf(undefined), "scan");
});
