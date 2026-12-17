import assert from "node:assert/strict";
import test from "node:test";
import {maxCalls, percentage, textDiff} from "../lib/display.ts";

test("default budget estimates all normal evaluation and generator calls", () => {
  assert.equal(maxCalls(2, 2), 104);
});
test("unavailable strict rate is distinct from zero percent", () => {
  assert.equal(percentage(null), "—");
  assert.equal(percentage(0), "0%");
  assert.equal(percentage(1 / 6), "16.7%");
});
test("prompt diff preserves common context and both sides of a replacement", () => {
  assert.deepEqual(textDiff("Same\nBefore", "Same\nAfter"), [
    {kind: "same", text: "Same"}, {kind: "removed", text: "Before"}, {kind: "added", text: "After"},
  ]);
});
