import assert from "node:assert/strict";
import test from "node:test";
import { liveHandoff } from "./liveHandoff.js";

test("abre resultados cuando la captura seguida termina de guardar la transcripción", () => {
  const active = liveHandoff([{ id: "nueva", status: "capturando" }], null);
  assert.equal(active.trackedId, "nueva");
  assert.equal(active.meetingId, null);
  const saved = liveHandoff([{ id: "nueva", status: "analizando", meeting_id: "reunion" }], active.trackedId);
  assert.equal(saved.meetingId, "reunion");
});

test("no redirige por una captura antigua ni por otra sesión", () => {
  assert.equal(liveHandoff([{ id: "vieja", status: "lista", meeting_id: "otra" }], null).meetingId, null);
  assert.equal(liveHandoff([{ id: "otra", status: "lista", meeting_id: "otra" }], "actual").meetingId, null);
});

test("sigue la nueva captura cuando la anterior se descartó", () => {
  const next = liveHandoff([{ id: "nueva", status: "capturando" }], "descartada");
  assert.equal(next.trackedId, "nueva");
  const saved = liveHandoff([{ id: "nueva", status: "lista", meeting_id: "reunion" }], next.trackedId);
  assert.equal(saved.meetingId, "reunion");
});
