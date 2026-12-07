import assert from "node:assert/strict";
import test from "node:test";
import { appendDictation, createPhraseChunker, createResampler, dictationStore, toPcm16 } from "./dictation.js";

const rate = 16000;
const tone = seconds => Float32Array.from({ length: Math.round(rate * seconds) }, (_, i) => 0.2 * Math.sin(i / 8));
const silence = seconds => new Float32Array(Math.round(rate * seconds));

test("corta una frase al detectar una pausa y conserva el inicio de la voz", () => {
  const chunker = createPhraseChunker();
  assert.equal(chunker.push(silence(1)).length, 0);
  assert.equal(chunker.push(tone(1)).length, 0);
  const ready = chunker.push(silence(1));
  assert.equal(ready.length, 1);
  // One second of speech, plus the pre-roll before it and the pause after it.
  assert.ok(ready[0].length > rate * 1.2 && ready[0].length < rate * 2.2);
  assert.equal(chunker.flush(), null);
});

test("no envía ruido breve ni silencio", () => {
  const chunker = createPhraseChunker();
  assert.equal(chunker.push(silence(0.5)).length, 0);
  assert.equal(chunker.push(tone(0.1)).length, 0);
  assert.equal(chunker.push(silence(1.5)).length, 0);
  assert.equal(chunker.flush(), null);
});

test("divide una frase muy larga y entrega lo pendiente al terminar", () => {
  const chunker = createPhraseChunker({ maxMs: 2000 });
  const ready = chunker.push(tone(3));
  assert.equal(ready.length, 1);
  assert.ok(chunker.flush().length >= rate * 0.9);
});

test("convierte a PCM de 16 bits sin desbordarse", () => {
  const view = new DataView(toPcm16(Float32Array.from([0, 1, -1, 2])));
  assert.equal(view.getInt16(0, true), 0);
  assert.equal(view.getInt16(2, true), 32767);
  assert.equal(view.getInt16(4, true), -32768);
  assert.equal(view.getInt16(6, true), 32767);
});

test("agrega lo dictado a la nota existente", () => {
  assert.equal(appendDictation("", "  llevar el reporte "), "llevar el reporte");
  assert.equal(appendDictation("Revisar tablas", "llevar el reporte"), "Revisar tablas. Llevar el reporte");
  assert.equal(appendDictation("Revisar tablas. ", "Llevar el reporte"), "Revisar tablas. Llevar el reporte");
  assert.equal(appendDictation("Nota", "   "), "Nota");
});

test("solo una nota usa el micrófono a la vez", () => {
  let calls = 0;
  const stop = dictationStore.subscribe(() => calls++);
  dictationStore.set("tarea-1");
  assert.equal(dictationStore.get(), "tarea-1");
  dictationStore.set(null);
  stop();
  dictationStore.set("tarea-2");
  assert.equal(calls, 2);
  dictationStore.set(null);
});

test("remuestrea a 16 kHz conservando la duración entre bloques", () => {
  const resample = createResampler(48000);
  let total = 0;
  for (let block = 0; block < 10; block++) total += resample(new Float32Array(4800).fill(0.5)).length;
  assert.ok(Math.abs(total - 16000) <= 2, String(total));
  const ramp = createResampler(32000)(Float32Array.from([0, 1, 2, 3, 4, 5]));
  assert.deepEqual([...ramp], [0, 2, 4]);
  const same = Float32Array.from([1, 2]);
  assert.equal(createResampler(16000)(same), same);
});
