import assert from "node:assert/strict";
import test from "node:test";
import { markedMoments } from "./markedMoments.js";

test("vincula cada marca al fragmento que contiene su segundo", () => {
  const segments = [{ inicio: 2, fin: 5 }, { inicio: 11, fin: 14 }];
  const moments = markedMoments([{ id: "a", second: 3 }, { id: "b", second: 12 }], segments);
  assert.deepEqual(moments.map(item => item.segmentIndex), [0, 1]);
});

test("muestra una marca en silencio sin atribuirle texto lejano", () => {
  const moments = markedMoments([{ second: 30 }], [{ inicio: 1, fin: 4 }]);
  assert.equal(moments[0].segmentIndex, -1);
  assert.equal(markedMoments([{ second: 7 }], [{ inicio: 1, fin: 4 }])[0].segmentIndex, 0);
});
