import assert from "node:assert/strict";
import test from "node:test";
import { describeDeadline, formatDeadline, resolveDeadline } from "./deadlines.js";

const monday = new Date(2026, 11, 7, 18, 30); // lunes 7 de diciembre de 2026, por la tarde
const friday = new Date(2026, 11, 11, 10, 0);
const day = (year, month, date) => new Date(year, month, date).getTime();
const resolve = (text, base = monday) => resolveDeadline(text, base)?.getTime() ?? null;

test("los días de la semana se cuentan desde el día de la reunión", () => {
  assert.equal(resolve("para el viernes"), day(2026, 11, 11));
  assert.equal(resolve("el miércoles"), day(2026, 11, 9));
  assert.equal(resolve("el próximo jueves"), day(2026, 11, 10));
  assert.equal(resolve("el viernes que viene"), day(2026, 11, 11));
  assert.equal(resolve("antes del domingo"), day(2026, 11, 13));
});

test("el mismo día de la semana pasa a la siguiente, salvo con «este»", () => {
  assert.equal(resolve("el viernes", friday), day(2026, 11, 18));
  assert.equal(resolve("este viernes", friday), day(2026, 11, 11));
  assert.equal(resolve("el lunes"), day(2026, 11, 14));
});

test("hoy, mañana y pasado mañana; «en la mañana» no es mañana", () => {
  assert.equal(resolve("hoy"), day(2026, 11, 7));
  assert.equal(resolve("para mañana"), day(2026, 11, 8));
  assert.equal(resolve("manana"), day(2026, 11, 8));
  assert.equal(resolve("pasado mañana"), day(2026, 11, 9));
  assert.equal(resolve("el viernes en la mañana"), day(2026, 11, 11));
  assert.equal(resolve("en la mañana"), null);
});

test("fechas con número de día y mes", () => {
  assert.equal(resolve("para el 15"), day(2026, 11, 15));
  assert.equal(resolve("el 3"), day(2027, 0, 3));
  assert.equal(resolve("el 15 de diciembre"), day(2026, 11, 15));
  assert.equal(resolve("el 2 de febrero"), day(2027, 1, 2));
  assert.equal(resolve("el 2 de febrero de 2026"), day(2026, 1, 2));
  assert.equal(resolve("20/12"), day(2026, 11, 20));
  assert.equal(resolve("5/1/27"), day(2027, 0, 5));
  assert.equal(resolve("el 31 de febrero"), null);
  // Noviembre no tiene 31: se toma el 31 del mes siguiente.
  assert.equal(resolve("el 31", new Date(2026, 10, 20)), day(2026, 11, 31));
});

test("frases vagas o solo horas no inventan una fecha", () => {
  for (const text of ["la otra semana", "a fin de mes", "la semana que viene", "a las 5", "pronto", "", null]) {
    assert.equal(resolve(text), null, String(text));
  }
  assert.equal(resolveDeadline("el viernes", "fecha inválida"), null);
});

test("indica si la tarea vence hoy, mañana o ya venció", () => {
  const now = new Date(2026, 11, 11, 9, 0);
  assert.equal(describeDeadline("para el viernes", monday, false, now).status, "today");
  assert.equal(describeDeadline("el jueves", monday, false, now).label, "Vencida");
  assert.equal(describeDeadline("el jueves", monday, true, now).status, "done");
  assert.equal(describeDeadline("el sábado", monday, false, now).label, "Mañana");
  assert.equal(describeDeadline("el 20", monday, false, now).status, "upcoming");
  assert.equal(describeDeadline("pronto", monday, false, now).status, "none");
});

test("formato corto, con año solo si no es el actual", () => {
  const now = new Date(2026, 5, 1);
  assert.equal(formatDeadline(new Date(2026, 11, 11), now), "vie 11 dic");
  assert.equal(formatDeadline(new Date(2027, 0, 5), now), "mar 5 ene 2027");
});
