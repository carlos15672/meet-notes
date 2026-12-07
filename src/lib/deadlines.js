/**
 * Turns a deadline as it was said ("para el viernes", "mañana", "el 15") into a
 * calendar day, counted from the day of the meeting, not from today. The spoken
 * text stays authoritative; this only adds a concrete date next to it.
 * Vague phrases ("la otra semana", "a fin de mes") return null on purpose.
 */
const WEEKDAYS = { domingo: 0, lunes: 1, martes: 2, miercoles: 3, jueves: 4, viernes: 5, sabado: 6 };
const MONTHS = { enero: 0, febrero: 1, marzo: 2, abril: 3, mayo: 4, junio: 5, julio: 6, agosto: 7,
  septiembre: 8, setiembre: 8, octubre: 9, noviembre: 10, diciembre: 11 };
const DAY = 24 * 60 * 60 * 1000;

function fold(text) {
  return text.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}
function startOfDay(date) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}
function addDays(date, days) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}
function validDate(year, month, day) {
  const date = new Date(year, month, day);
  return date.getFullYear() === year && date.getMonth() === month && date.getDate() === day ? date : null;
}

export function resolveDeadline(spoken, meetingDate) {
  if (!spoken || !meetingDate) return null;
  const base = startOfDay(new Date(meetingDate));
  if (Number.isNaN(base.getTime())) return null;
  // "en la mañana" is a time of day, not tomorrow.
  const text = fold(spoken).replace(/\b(?:en|por|de|a)\s+la\s+manana\b/g, " ");
  if (/\b(?:semana|mes|quincena)\b/.test(text)) return null;

  const numeric = /\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b/.exec(text);
  if (numeric) {
    const [, day, month, rawYear] = numeric;
    const year = rawYear ? Number(rawYear.length === 2 ? "20" + rawYear : rawYear) : base.getFullYear();
    let date = validDate(year, Number(month) - 1, Number(day));
    if (date && !rawYear && date < base) date = validDate(year + 1, Number(month) - 1, Number(day));
    return date;
  }
  const named = new RegExp(`\\b(\\d{1,2})\\s+de\\s+(${Object.keys(MONTHS).join("|")})(?:\\s+(?:de|del)\\s+(\\d{4}))?\\b`).exec(text);
  if (named) {
    const [, day, month, rawYear] = named;
    const year = rawYear ? Number(rawYear) : base.getFullYear();
    let date = validDate(year, MONTHS[month], Number(day));
    if (date && !rawYear && date < base) date = validDate(year + 1, MONTHS[month], Number(day));
    return date;
  }
  const weekday = /\b(este|esta|proximo|siguiente)?\s*(domingo|lunes|martes|miercoles|jueves|viernes|sabado)\b/.exec(text);
  if (weekday) {
    const difference = (WEEKDAYS[weekday[2]] - base.getDay() + 7) % 7;
    // Said on that same weekday, "el viernes" means next week's; "este viernes" means today.
    return addDays(base, difference || (weekday[1] === "este" || weekday[1] === "esta" ? 0 : 7));
  }
  const dayOnly = /\b(?:el|del|para el|antes del|hasta el)\s+(\d{1,2})\b(?!\s*(?:de la|horas|hrs|:))/.exec(text);
  if (dayOnly) {
    const day = Number(dayOnly[1]);
    if (day < 1 || day > 31) return null;
    let date = validDate(base.getFullYear(), base.getMonth(), day);
    if (!date || date < base) date = validDate(base.getFullYear(), base.getMonth() + 1, day)
      ?? (base.getMonth() === 11 ? validDate(base.getFullYear() + 1, 0, day) : null);
    return date;
  }
  if (/\bpasado manana\b/.test(text)) return addDays(base, 2);
  if (/\bmanana\b/.test(text)) return addDays(base, 1);
  if (/\bhoy\b/.test(text)) return base;
  return null;
}

/** "vie 11 dic", adding the year only when it is not the current one. */
export function formatDeadline(date, now = new Date()) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("es-MX", { weekday: "short", day: "numeric", month: "short", year: "numeric" })
    .formatToParts(date).map(part => [part.type, part.value.replace(".", "")]));
  const text = `${parts.weekday} ${parts.day} ${parts.month}`;
  return date.getFullYear() === now.getFullYear() ? text : `${text} ${parts.year}`;
}

/** Spoken words, calculated date and urgency, ready for a task card. */
export function describeDeadline(spoken, meetingDate, done, now = new Date()) {
  const date = resolveDeadline(spoken, meetingDate);
  if (!date) return { date: null, label: "", status: "none" };
  const days = Math.round((date - startOfDay(now)) / DAY);
  const status = done ? "done" : days < 0 ? "overdue" : days === 0 ? "today" : days === 1 ? "tomorrow" : "upcoming";
  const label = { overdue: "Vencida", today: "Hoy", tomorrow: "Mañana" }[status] || "";
  return { date, label, status };
}
