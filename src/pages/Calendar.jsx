import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowUpRight, CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { EmptyState, PageHeading } from "../components/UI.jsx";
import { addDays, calendarSummary, dayKey, groupTasksByDay, monthGrid } from "../lib/calendar.js";
import { listTasks } from "../services/api.js";

const WEEKDAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const WEEKDAY_NAMES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"];
const TONES = { overdue: "Vencida", progress: "En curso", pending: "Pendiente", done: "Completada" };

function longDate(date) {
  return date.toLocaleDateString("es-MX", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}
function plural(count, one, many) { return count + " " + (count === 1 ? one : many); }

function CalendarTask({ item }) {
  return <li className={"calendar-task tone-" + item.tone}>
    <div className="calendar-task-heading"><h4>{item.descripcion}</h4><span className={"badge tone-badge-" + item.tone}>{TONES[item.tone]}</span></div>
    <p className="help">Reunión: {item.meeting_title} · Se dijo: «{item.fecha_limite || "sin fecha"}»</p>
    <a className="text-link" href={"#/resultados/" + item.meeting_id} aria-label={`Abrir la reunión ${item.meeting_title} para ver «${item.descripcion}»`}>
      Abrir en la reunión<ArrowUpRight size={15} aria-hidden="true" /></a>
  </li>;
}

export default function Calendar({ version }) {
  const today = useMemo(() => { const now = new Date(); return new Date(now.getFullYear(), now.getMonth(), now.getDate()); }, []);
  const [month, setMonth] = useState({ year: today.getFullYear(), month: today.getMonth() });
  const [selected, setSelected] = useState(today);
  const [hideDone, setHideDone] = useState(false);
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const dayButtons = useRef(new Map());
  const focusAfterRender = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    listTasks(controller.signal).then(result => setTasks(result.items))
      .catch(failure => { if (failure.name !== "AbortError") setError(failure.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [version, refresh]);
  useEffect(() => {
    if (!focusAfterRender.current) return;
    focusAfterRender.current = false;
    dayButtons.current.get(dayKey(selected))?.focus();
  });

  const visible = hideDone ? tasks.filter(task => task.estado !== "completado") : tasks;
  const { byDay, undated } = useMemo(() => groupTasksByDay(visible), [tasks, hideDone]);
  const summary = useMemo(() => calendarSummary(groupTasksByDay(tasks).byDay), [tasks]);
  const days = monthGrid(month.year, month.month);
  const title = new Date(month.year, month.month, 1).toLocaleDateString("es-MX", { month: "long", year: "numeric" });
  const selectedItems = byDay.get(dayKey(selected)) || [];

  function select(date, focus = false) {
    setSelected(date);
    if (date.getMonth() !== month.month || date.getFullYear() !== month.year) setMonth({ year: date.getFullYear(), month: date.getMonth() });
    focusAfterRender.current = focus;
  }
  function changeMonth(step) {
    const first = new Date(month.year, month.month + step, 1);
    setMonth({ year: first.getFullYear(), month: first.getMonth() });
    // Keep the same day number when possible, so the selection stays visible.
    const last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    setSelected(new Date(first.getFullYear(), first.getMonth(), Math.min(selected.getDate(), last)));
  }
  function handleKey(event) {
    const moves = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    let next;
    if (moves[event.key]) next = addDays(selected, moves[event.key]);
    else if (event.key === "Home") next = addDays(selected, -((selected.getDay() + 6) % 7));
    else if (event.key === "End") next = addDays(selected, 6 - ((selected.getDay() + 6) % 7));
    else if (event.key === "PageUp") next = new Date(selected.getFullYear(), selected.getMonth() - 1, Math.min(selected.getDate(), 28));
    else if (event.key === "PageDown") next = new Date(selected.getFullYear(), selected.getMonth() + 1, Math.min(selected.getDate(), 28));
    else return;
    event.preventDefault();
    select(next, true);
  }

  return <>
    <PageHeading eyebrow="CALENDARIO" title="Tus pendientes por fecha">
      Cada tarea aparece el día que se mencionó en su reunión. La fecha se calcula desde el día en que se grabó.
    </PageHeading>
    {!loading && !error && tasks.length > 0 && <ul className="calendar-summary" aria-label="Resumen de pendientes">
      <li className={summary.overdue ? "tone-badge-overdue" : ""}><strong>{summary.overdue}</strong> {summary.overdue === 1 ? "vencida" : "vencidas"}</li>
      <li className={summary.today ? "tone-badge-today" : ""}><strong>{summary.today}</strong> para hoy</li>
      <li><strong>{summary.week}</strong> en los próximos 7 días</li>
    </ul>}
    {error && <div className="error-message" role="alert"><p>No se pudieron cargar tus pendientes. {error}</p>
      <button className="button secondary" onClick={() => setRefresh(value => value + 1)}>Reintentar</button></div>}
    {loading && <p className="help" role="status">Cargando pendientes…</p>}
    {!loading && !error && !tasks.length && <div className="card"><EmptyState icon={CalendarDays} title="Todavía no hay pendientes"
      action={<a className="button primary" href="#/nueva">Subir una reunión</a>}>
      <p>Cuando una reunión tenga tareas asignadas a tu nombre, aparecerán aquí en el día que se mencionó.</p></EmptyState></div>}
    {!loading && !error && tasks.length > 0 && <div className="calendar-layout">
      <section className="card calendar-card" aria-labelledby="calendar-title">
        <div className="calendar-toolbar">
          <button type="button" className="icon-button" onClick={() => changeMonth(-1)} aria-label="Mes anterior"><ChevronLeft size={20} aria-hidden="true" /></button>
          <h2 id="calendar-title" aria-live="polite">{title}</h2>
          <button type="button" className="icon-button" onClick={() => changeMonth(1)} aria-label="Mes siguiente"><ChevronRight size={20} aria-hidden="true" /></button>
          <button type="button" className="button secondary calendar-today" onClick={() => select(today, true)}>Hoy</button>
          <label className="calendar-filter"><input type="checkbox" checked={hideDone} onChange={event => setHideDone(event.target.checked)} />Ocultar completadas</label>
        </div>
        <ul className="calendar-legend" aria-label="Significado de los colores">
          {Object.entries(TONES).map(([tone, label]) => <li key={tone}><span className={"calendar-dot tone-" + tone} aria-hidden="true" />{label}</li>)}
        </ul>
        <p id="calendar-keys" className="sr-only">Usa las flechas para cambiar de día, Inicio y Fin para la semana, y Re Pág o Av Pág para el mes.</p>
        <div className="calendar-grid" role="group" aria-label={"Días de " + title} aria-describedby="calendar-keys" onKeyDown={handleKey}>
          {WEEKDAYS.map(name => <span key={name} className="calendar-weekday" aria-hidden="true">{name}</span>)}
          {days.map(date => {
            const key = dayKey(date);
            const items = byDay.get(key) || [];
            const outside = date.getMonth() !== month.month;
            const isToday = date.getTime() === today.getTime();
            const isSelected = key === dayKey(selected);
            const overdue = items.filter(item => item.tone === "overdue").length;
            const label = `${WEEKDAY_NAMES[(date.getDay() + 6) % 7]} ${date.getDate()} de ${date.toLocaleDateString("es-MX", { month: "long" })}`
              + (isToday ? ", hoy" : "") + ", " + (items.length ? plural(items.length, "tarea", "tareas") : "sin tareas")
              + (overdue ? ", " + plural(overdue, "vencida", "vencidas") : "");
            return <button key={key} type="button" ref={element => { if (element) dayButtons.current.set(key, element); else dayButtons.current.delete(key); }}
              className={"calendar-day" + (outside ? " outside" : "") + (isToday ? " today" : "") + (items.length ? " has-tasks" : "")}
              aria-pressed={isSelected} aria-label={label} tabIndex={isSelected ? 0 : -1} onClick={() => select(date)}>
              <span className="calendar-day-number" aria-hidden="true">{date.getDate()}</span>
              {items.length > 0 && <span className="calendar-day-tasks" aria-hidden="true">
                {items.slice(0, 2).map(item => <span key={item.id} className={"calendar-chip tone-" + item.tone}>{item.descripcion}</span>)}
                {items.length > 2 && <span className="calendar-more">+{items.length - 2} más</span>}
                <span className="calendar-dots">{items.slice(0, 4).map(item => <span key={item.id} className={"calendar-dot tone-" + item.tone} />)}</span>
              </span>}
            </button>;
          })}
        </div>
      </section>
      <section className="card calendar-day-panel" aria-labelledby="calendar-day-title" aria-live="polite">
        <h2 id="calendar-day-title">{selected.getTime() === today.getTime() ? "Hoy, " : ""}{longDate(selected)}</h2>
        <p className="help">{selectedItems.length ? plural(selectedItems.length, "tarea", "tareas") + " para este día" : "No hay tareas para este día."}</p>
        {selectedItems.length > 0 && <ul className="calendar-task-list">{selectedItems.map(item => <CalendarTask key={item.id} item={item} />)}</ul>}
      </section>
    </div>}
    {!loading && !error && undated.length > 0 && <details className="card calendar-undated">
      <summary>Tareas sin una fecha concreta ({undated.length})</summary>
      <p className="help">No se mencionó un día o se dijo de forma general («la otra semana», «pronto»). Por eso no se colocan en el calendario.</p>
      <ul className="calendar-task-list">{undated.map(item => <CalendarTask key={item.id} item={item} />)}</ul>
    </details>}
  </>;
}
