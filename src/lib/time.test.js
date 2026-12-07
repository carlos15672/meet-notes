import assert from "node:assert/strict";
import test from "node:test";
import { formatClock } from "./time.js";

test("muestra los segundos como minutos y segundos", () => {
  assert.equal(formatClock(0), "00:00");
  assert.equal(formatClock(125.9), "02:05");
  assert.equal(formatClock(2700), "45:00");
});

test("tolera valores ausentes o inválidos", () => {
  assert.equal(formatClock(undefined), "00:00");
  assert.equal(formatClock(-4), "00:00");
  assert.equal(formatClock("abc"), "00:00");
});
