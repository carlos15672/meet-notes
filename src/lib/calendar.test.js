import assert from "node:assert/strict";
import test from "node:test";
import { calendarSummary, dayKey, groupTasksByDay, monthGrid } from "./calendar.js";

const meeting = new Date(2026, 11, 7, 18, 0).toISOString(); // lunes 7 de diciembre
const task = (id, fecha_limite, estado = "pendiente") => ({ id, fecha_limite, estado, meeting_created_at: meeting, meeting_id: "m1" });

test("la cuadrícula empieza en lunes y cubre seis semanas", () => {
  const days = monthGrid(2026, 11);
  assert.equal(days.length, 42);
  assert.equal(dayKey(days[0]), "2026-11-30");
  assert.equal(days[0].getDay(), 1);
  assert.equal(dayKey(days[1]), "2026-12-01");
  assert.equal(dayKey(days[41]), "2027-01-10");
  assert.equal(dayKey(monthGrid(2026, 1)[0]), "2026-01-26"); // 1 de febrero de 2026 es domingo
});

test("cada tarea va al día que se dijo y las vagas quedan aparte", () => {
  const now = new Date(2026, 11, 10, 9);
  const { byDay, undated } = groupTasksByDay([
    task("a", "para el viernes"), task("b", "el viernes", "completado"), task("c", "el miércoles"),
    task("d", "la otra semana"), task("e", null), task("f", "el viernes", "en_curso"),
  ], now);
  assert.deepEqual(byDay.get("2026-12-11").map(item => item.id), ["f", "a", "b"]);
  assert.deepEqual(byDay.get("2026-12-09").map(item => [item.id, item.tone]), [["c", "overdue"]]);
  assert.deepEqual(undated.map(item => item.id), ["d", "e"]);
});

test("resume vencidas, de hoy y de los próximos siete días", () => {
  const now = new Date(2026, 11, 9, 9);
  const { byDay } = groupTasksByDay([
    task("a", "mañana"), task("b", "el miércoles"), task("c", "el viernes"),
    task("d", "el viernes", "completado"), task("e", "el 30"),
  ], now);
  assert.deepEqual(calendarSummary(byDay, now), { overdue: 1, today: 1, week: 1 });
});
