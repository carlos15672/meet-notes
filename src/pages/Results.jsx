import { useEffect, useId, useRef, useState } from "react";
import { Bookmark, Copy, FileText, ListTodo, RefreshCw, Sparkles } from "lucide-react";
import { EmptyState, PageHeading } from "../components/UI.jsx";
import { markedMoments, segmentStartingNear } from "../lib/markedMoments.js";
import { formatClock as timestamp } from "../lib/time.js";
import { describeDeadline } from "../lib/deadlines.js";
import ProposalCard from "../components/ProposalCard.jsx";
import TaskCard from "../components/TaskCard.jsx";
import { nameSpeaker } from "../services/api.js";

const sections = [
  { id: "summary", label: "Resumen", icon: Sparkles },
  { id: "tasks", label: "Mis pendientes", icon: ListTodo },
  { id: "transcript", label: "Transcripción", icon: FileText },
];
export default function Results({ meeting, loading, loadError, onRefresh, onRetry, noteDrafts, onNoteChange, onSaveTask, saveStates = {}, onResolve, onCancel }) {
  const [active, setActive] = useState(0);
  const [copyMessage, setCopyMessage] = useState("");
  const [retrying, setRetrying] = useState(false);
  const [actionError, setActionError] = useState("");
  const [speakerNames, setSpeakerNames] = useState({});
  const [savingSpeaker, setSavingSpeaker] = useState("");
  const [speakerNotice, setSpeakerNotice] = useState("");
  const [taskNotice, setTaskNotice] = useState("");
  const touched = useRef(false);
  const tabs = useRef([]);
  const textRef = useRef(null);
  const segmentsDetails = useRef(null);
  const segmentItems = useRef([]);
  const taskNoticeRef = useRef(null);
  const prefix = useId();
  const ready = meeting?.analysis_status === "listo";
  const analyzing = meeting?.analysis_status === "procesando";
  const moments = markedMoments(meeting?.marcas, meeting?.segmentos);
  const speakers = meeting?.hablantes || [];
  const overdue = (meeting?.pendientes || []).filter(task =>
    describeDeadline(task.fecha_limite, meeting.created_at, task.estado === "completado").status === "overdue").length;
  function speakerLabel(id) {
    if (!id) return "Voz sin identificar";
    const speaker = speakers.find(item => item.id === id);
    return speaker?.nombre || (id === "microfono" ? "Tu micrófono" : `Hablante ${id.split("-")[1]}`);
  }
  async function saveSpeaker(speaker) {
    const nombre = (speakerNames[speaker.id] ?? speaker.nombre ?? "").trim();
    if (!nombre) { setActionError("Escribe el nombre del hablante antes de guardar."); return; }
    setSavingSpeaker(speaker.id); setActionError(""); setSpeakerNotice("");
    try {
      await nameSpeaker(meeting.id, speaker.id, nombre); await onRefresh();
      setSpeakerNotice(`Nombre guardado: ${nombre}. La transcripción ya lo muestra.`);
    }
    catch (error) { setActionError(error.message); }
    finally { setSavingSpeaker(""); }
  }
  useEffect(() => {
    if (!touched.current) setActive(ready ? 0 : 2);
    setCopyMessage("");
  }, [meeting?.id, ready]);
  function choose(index) { touched.current = true; setActive(index); }
  async function resolveProposal(proposal, data) {
    setTaskNotice("");
    await onResolve(proposal, data);
    setTaskNotice(data.decision === "confirmar" ? `Se agregó «${proposal.descripcion}» a tus pendientes.` : "Propuesta descartada. Ya no aparecerá en esta lista.");
    // The resolved card disappears; keep keyboard focus on its outcome.
    requestAnimationFrame(() => taskNoticeRef.current?.focus());
  }
  function showInTranscript(second) {
    const index = segmentStartingNear(meeting.segmentos, second);
    choose(2);
    jumpToSegment(index);
  }
  function jumpToSegment(index) {
    if (index < 0 || !segmentsDetails.current) return;
    segmentsDetails.current.open = true;
    requestAnimationFrame(() => {
      segmentItems.current[index]?.scrollIntoView({ behavior: "smooth", block: "center" });
      segmentItems.current[index]?.focus({ preventScroll: true });
    });
  }
  function handleKey(event, index) {
    let next;
    if (event.key === "ArrowRight") next = (index + 1) % sections.length;
    else if (event.key === "ArrowLeft") next = (index - 1 + sections.length) % sections.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = sections.length - 1;
    else return;
    event.preventDefault(); choose(next); tabs.current[next]?.focus();
  }
  async function copyText() {
    try { await navigator.clipboard.writeText(meeting.texto); setCopyMessage("Transcripción copiada."); }
    catch {
      textRef.current?.focus(); textRef.current?.select();
      setCopyMessage("Texto seleccionado. Haz clic derecho y elige Copiar.");
    }
  }
  async function action(callback) {
    if (retrying) return;
    setRetrying(true); setActionError("");
    try { await callback(); } catch (error) { setActionError(error.message); }
    finally { setRetrying(false); }
  }
  if (!meeting) return <>
    <PageHeading eyebrow="RESULTADOS" title="No hay una reunión abierta">Elige una reunión del historial o sube una grabación.</PageHeading>
    {loading ? <p role="status" className="integration-notice">Recuperando tu reunión…</p>
      : loadError ? <div className="error-message" role="alert"><p>{loadError}</p><button className="button secondary" disabled={retrying} onClick={() => action(onRefresh)}>Reintentar</button><a className="button secondary" href="#/historial">Abrir historial</a></div>
      : <div className="card"><EmptyState icon={FileText} title="Aún no hay una reunión seleccionada" action={<a href="#/nueva" className="button primary">Subir una reunión</a>}><p>Procesa una grabación o abre una reunión desde el historial.</p></EmptyState></div>}
    {actionError && <p className="error-message" role="alert">{actionError}</p>}
  </>;

  return <>
    <PageHeading eyebrow="RESULTADOS DE LA REUNIÓN" title={meeting.title}>
      {new Date(meeting.created_at).toLocaleDateString("es-MX", { day: "numeric", month: "long", year: "numeric" })}
      {" · "}{Math.ceil(meeting.duracion_segundos / 60)} min{" · Pendientes para "}{meeting.userName}
    </PageHeading>
    <div className="meeting-saved">
      <span className="saved-label"><span aria-hidden="true" />Guardada en el historial</span>
      <span className="help file-name">{meeting.fileName}</span>
      <a className="text-link" href="#/historial">Ver historial</a>
    </div>
    {moments.length > 0 && <div className="marks-notice"><Bookmark size={18} aria-hidden="true" />
      <span>{moments.length} {moments.length === 1 ? "momento marcado" : "momentos marcados"} durante la captura.</span>
      <button type="button" className="text-link" onClick={() => { choose(2); tabs.current[2]?.focus(); }}>Ver en la transcripción</button>
    </div>}
    {(loadError || actionError) && <div className="error-message" role="alert"><p>{loadError || actionError}</p><button className="button secondary" disabled={retrying} onClick={() => action(onRefresh)}>Reintentar</button></div>}
    {analyzing && <div className="analysis-progress" role="status">
      <Sparkles size={20} aria-hidden="true" /><div><p>Analizando la conversación…</p>
        <p className="help">Estamos preparando el resumen y tus tareas. Puedes consultar la transcripción mientras tanto.</p>
        <progress value={meeting.progress} max={100} aria-label="Avance del análisis" /><button className="button secondary" disabled={retrying} onClick={() => action(() => onCancel(meeting.id))}>Cancelar análisis</button></div>
    </div>}
    {!ready && !analyzing && <div className={meeting.analysis_status === "error" ? "error-message analysis-retry" : "analysis-retry card"}>
      <p>{meeting.analysis_error || "La transcripción está lista. Falta generar el resumen y tus tareas."}</p>
      <button className="button secondary" disabled={retrying} onClick={() => action(() => onRetry(meeting.id))}>
        <RefreshCw size={18} aria-hidden="true" />{retrying ? "Preparando…" : meeting.analysis_status === "error" ? "Reintentar análisis" : "Generar resumen y pendientes"}</button>
    </div>}
    <section className="card results-card" aria-label="Resultados de la reunión">
      <div className="tabs" role="tablist" aria-label="Secciones de resultados">
        {sections.map(({ id, label, icon: Icon }, index) => <button key={id} ref={element => { tabs.current[index] = element; }}
          id={prefix + "-tab-" + id} type="button" role="tab" tabIndex={active === index ? 0 : -1}
          aria-selected={active === index} aria-controls={prefix + "-panel-" + id}
          onClick={() => choose(index)} onKeyDown={event => handleKey(event, index)}>
          <Icon size={19} aria-hidden="true" /><span>{id === "tasks" && ready ? `${label} (${meeting.pendientes.length})` : label}</span></button>)}
      </div>
      {sections.map(({ id, icon }, index) => <div key={id} id={prefix + "-panel-" + id} role="tabpanel"
        aria-labelledby={prefix + "-tab-" + id} hidden={active !== index} tabIndex={0} className="result-panel">
        {id === "transcript" ? <div className="transcript-content">
          <div className="transcript-heading"><div><h2>Transcripción completa</h2><p className="help file-name">Duración: {timestamp(meeting.duracion_segundos)}</p></div>
            <div className="transcript-actions">
            <button type="button" className="button secondary" onClick={copyText}><Copy size={18} aria-hidden="true" />Copiar texto</button></div></div>
          {meeting.estado_hablantes && <section className="speaker-review" aria-label="Identificación de hablantes">
            <h3>Hablantes</h3>
            <p className="help">Tu micrófono se identifica por su pista. Confirma un nombre remoto solo si reconoces quién habló; el audio temporal no se conserva.</p>
            {meeting.estado_hablantes === "modelo_no_instalado" && <p className="help">Falta instalar el modelo local para distinguir voces remotas.</p>}
            {meeting.estado_hablantes === "error" && <p className="help">No se pudieron distinguir las voces remotas en esta captura.</p>}
            {speakerNotice && <p className="success-notice" role="status">{speakerNotice}</p>}
            <div className="speaker-list">{speakers.map(speaker => <div className="speaker-row" key={speaker.id}>
              <span>{speakerLabel(speaker.id)}{speaker.origen === "microfono" ? " · micrófono" : " · audio de la reunión"}</span>
              {speaker.origen === "sistema" && <form onSubmit={event => { event.preventDefault(); saveSpeaker(speaker); }}>
                <label className="sr-only" htmlFor={prefix + speaker.id}>Nombre de {speakerLabel(speaker.id)}</label>
                <input id={prefix + speaker.id} value={speakerNames[speaker.id] ?? speaker.nombre ?? ""}
                  onChange={event => setSpeakerNames(previous => ({ ...previous, [speaker.id]: event.target.value }))}
                  placeholder="Nombre confirmado" maxLength={80} />
                <button className="button secondary" type="submit" disabled={savingSpeaker === speaker.id}>{savingSpeaker === speaker.id ? "Guardando…" : "Guardar nombre"}</button>
              </form>}
            </div>)}</div>
          </section>}
          {moments.length > 0 && <section className="marked-moments" aria-label="Momentos marcados">
            <h3>Momentos marcados</h3>
            <ol>{moments.map((moment, i) => <li key={moment.id}>
              <span className="mark-time"><Bookmark size={16} aria-hidden="true" />{timestamp(moment.second)}</span>
              <span>{moment.segmentIndex >= 0 ? meeting.segmentos[moment.segmentIndex].texto : "Sin voz transcrita cerca de esta marca."}</span>
              {moment.segmentIndex >= 0 && <button type="button" className="text-link" onClick={() => jumpToSegment(moment.segmentIndex)}
                aria-label={`Ver fragmento del momento ${i + 1}, minuto ${timestamp(moment.second)}`}>Ver fragmento</button>}
            </li>)}</ol>
          </section>}
          <label htmlFor={prefix + "-text"} className="sr-only">Texto completo de la transcripción</label>
          <textarea id={prefix + "-text"} className="transcript-text" ref={textRef} value={meeting.texto} readOnly rows={8} />
          <p className="help" role="status" aria-live="polite">{copyMessage}</p>
          {meeting.segmentos.length > 0 && <details ref={segmentsDetails} className="transcript-segments"><summary>Ver fragmentos con su hora</summary>
            <ol>{meeting.segmentos.map((segment, i) => <li key={i} ref={element => { segmentItems.current[i] = element; }} tabIndex={-1}><span className="segment-time">{timestamp(segment.inicio)} - {timestamp(segment.fin)}</span>{meeting.estado_hablantes && <strong className="segment-speaker">{speakerLabel(segment.hablante_id)}</strong>}<p>{segment.texto}</p></li>)}</ol>
          </details>}
        </div> : !ready ? <EmptyState icon={icon} title={analyzing ? "Estamos analizando tu reunión" : "El análisis todavía no está listo"}><p>{analyzing ? "El resultado aparecerá aquí cuando termine. Mientras tanto puedes consultar la transcripción." : "Usa el botón de análisis que aparece arriba para continuar."}</p></EmptyState>
        : id === "summary" ? <div className="summary-content">
          <section className="summary-section"><h2>Resumen general</h2><p className="overview-text">{meeting.resumen_general || (meeting.resumen_general === "" ? "No se encontraron frases con suficiente contexto para un resumen general. Revisa la transcripción y tus pendientes." : "Esta reunión se procesó con una versión anterior. Sus temas y acuerdos están disponibles abajo.")}</p></section>
          {meeting.proximas_reuniones?.length > 0 && <section className="summary-section"><h2>Próxima reunión</h2><ul>{meeting.proximas_reuniones.map((text, i) => <li key={i}>{text}</li>)}</ul></section>}
          {[["temas", "Temas tratados"], ["acuerdos", "Acuerdos"]].map(([key, label]) => <section key={key} className="summary-section"><h2>{label}</h2>
            {meeting.resumen[key].length ? <ul>{meeting.resumen[key].map((text, i) => <li key={i}>{text}
              {meeting.evidencias_resumen?.[key]?.[i] && meeting.evidencias_resumen[key][i] !== text &&
                <details className="task-evidence"><summary>Ver evidencia</summary><blockquote>{meeting.evidencias_resumen[key][i]}</blockquote></details>}
            </li>)}</ul> : <p className="muted">{({ temas: "No se pudieron identificar los temas de esta reunión.", acuerdos: "No se encontraron acuerdos explícitos." })[key]}</p>}
          </section>)}
        </div> : <div className="tasks-content">
          <div className="transcript-heading"><div><h2>Mis pendientes</h2><p className="help">Para {meeting.userName}{meeting.pendientes.length > 0 && <> · {meeting.pendientes.filter(task => task.estado === "completado").length} de {meeting.pendientes.length} tareas completadas</>}
            {overdue > 0 && <strong className="overdue-count"> · {overdue} {overdue === 1 ? "vencida" : "vencidas"}</strong>}</p></div></div>
          {meeting.advertencias.map((warning, i) => <p className="help" key={i}>{warning}</p>)}
          {taskNotice && <p className="success-notice" role="status" tabIndex={-1} ref={taskNoticeRef}>{taskNotice}</p>}
          {meeting.pendientes.length ? meeting.pendientes.map(task => <TaskCard key={task.id} task={task} meetingDate={meeting.created_at} draft={noteDrafts[task.id]} saveState={saveStates[task.id]} onChange={onNoteChange} onSave={onSaveTask}
            onShowInTranscript={meeting.segmentos.length ? showInTranscript : undefined} />)
            : <EmptyState icon={ListTodo} title={"No hay tareas para " + meeting.userName}><p>No encontramos tareas asignadas a ese nombre. Revisa que coincida con el que se usa en el audio.</p></EmptyState>}
          {meeting.por_confirmar?.length > 0 && <section className="proposals-section" aria-labelledby={prefix + "-review"}>
            <h2 id={prefix + "-review"}>Por confirmar ({meeting.por_confirmar.length})</h2><p className="help">Estas propuestas todavía no cuentan como tus tareas. Revisa la cita antes de confirmarlas.</p>
            {meeting.por_confirmar.map(proposal => <ProposalCard key={proposal.id} proposal={proposal} onResolve={resolveProposal} />)}
          </section>}
        </div>}
      </div>)}
    </section>
  </>;
}
