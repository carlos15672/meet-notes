import { describeDeadline } from "./deadlines.js";

/** Local "YYYY-MM-DD", stable across time zones (unlike toISOString). */
export function dayKey(date) {
  return date.getFullYear() + "-" + String(date.getMonth() + 1).padStart(2, "0") + "-" + String(date.getDate()).padStart(2, "0");
}

export function addDays(date, days) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

/** Six weeks starting on Monday, as Spanish-speaking calendars show them. */
export function monthGrid(year, month) {
  const first = new Date(year, month, 1);
  const start = addDays(first, -((first.getDay() + 6) % 7));
  return Array.from({ length: 42 }, (_, index) => addDays(start, index));
}

/** Calendar colour of a task: overdue wins over its saved status. */
export function taskTone(task, deadline) {
  if (task.estado === "completado") return "done";
  if (deadline.status === "overdue") return "overdue";
  return task.estado === "en_curso" ? "progress" : "pending";
}

/**
 * Places every task on the day its spoken deadline refers to. Tasks whose
 * deadline cannot be turned into a date are kept apart, never guessed.
 */
export function groupTasksByDay(tasks, now = new Date()) {
  const byDay = new Map();
  const undated = [];
  for (const task of tasks) {
    const deadline = describeDeadline(task.fecha_limite, task.meeting_created_at, task.estado === "completado", now);
    const item = { ...task, deadline, tone: taskTone(task, deadline) };
    if (!deadline.date) { undated.push(item); continue; }
    const key = dayKey(deadline.date);
    byDay.set(key, [...(byDay.get(key) || []), item]);
  }
  const order = { overdue: 0, progress: 1, pending: 2, done: 3 };
  for (const items of byDay.values()) items.sort((a, b) => order[a.tone] - order[b.tone]);
  return { byDay, undated };
}

/** Counts for the summary above the calendar. */
export function calendarSummary(byDay, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const weekEnd = addDays(today, 7);
  let overdue = 0, todayCount = 0, week = 0;
  for (const items of byDay.values()) {
    for (const item of items) {
      if (item.tone === "done") continue;
      const date = item.deadline.date;
      if (item.tone === "overdue") overdue++;
      else if (date.getTime() === today.getTime()) todayCount++;
      else if (date > today && date < weekEnd) week++;
    }
  }
  return { overdue, today: todayCount, week };
}
