import { useEffect, useRef, useState } from "react";
import { AudioLines, ArrowUpRight, CircleDot, Mic2, MonitorSpeaker, Play, RefreshCw, Trash2 } from "lucide-react";
import { PageHeading } from "../components/UI.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import { liveHandoff } from "../lib/liveHandoff.js";
import { formatClock } from "../lib/time.js";
import { discardLiveSession, listLiveSessions, openFloatingWindow, retryLiveSession } from "../services/api.js";

const labels = { capturando: "Grabando", pausada: "En pausa", finalizando: "Transcribiendo",
  analizando: "Analizando", lista: "Lista", interrumpida: "Interrumpida", error: "Requiere atención" };
const details = {
  capturando: "La grabación sigue en la ventana flotante. Al terminar, los resultados se abrirán aquí.",
  pausada: "La grabación está en pausa en la ventana flotante. Puedes reanudarla o terminarla desde ahí.",
  finalizando: "Estamos convirtiendo el audio en texto (paso 1 de 2). Los resultados se abrirán aquí.",
  analizando: "Estamos preparando el resumen y tus pendientes (paso 2 de 2).",
};

export default function LiveMeeting() {
  const [sessions, setSessions] = useState([]);
  const [busyAction, setBusyAction] = useState("");
  const [error, setError] = useState("");
  const [connectionError, setConnectionError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmDiscard, setConfirmDiscard] = useState(null);
  const trackedSession = useRef(null);
  useEffect(() => {
    let mounted = true;
    let timer;
    const refresh = async () => {
      try {
        const result = await listLiveSessions();
        if (mounted) {
          setSessions(result.items);
          setConnectionError("");
          const handoff = liveHandoff(result.items, trackedSession.current);
          trackedSession.current = handoff.trackedId;
          if (handoff.meetingId) {
            window.location.hash = "/resultados/" + handoff.meetingId;
            return;
          }
        }
      } catch (failure) {
        if (mounted) setConnectionError(failure.message + " Seguiremos intentando.");
      }
      if (mounted) timer = window.setTimeout(refresh, 3000);
    };
    void refresh();
    return () => { mounted = false; window.clearTimeout(timer); };
  }, []);
  async function run(name, callback) {
    setBusyAction(name); setError(""); setNotice("");
    try { await callback(); return true; }
    catch (failure) { setError(failure.message); return false; }
    finally { setBusyAction(""); }
  }
  function launch() {
    return run("open", async () => {
      const result = await openFloatingWindow();
      setNotice(result.ya_estaba_abierta ? "La ventana flotante ya está abierta. Búscala sobre tus otras ventanas o en la barra de tareas."
        : "Ventana flotante abierta. Puedes moverla sobre tu reunión. Al terminar, esta página abrirá los resultados automáticamente.");
    });
  }
  async function discard() {
    const sessionId = confirmDiscard.id;
    const done = await run("discard", async () => {
      await discardLiveSession(sessionId);
      if (trackedSession.current === sessionId) trackedSession.current = null;
      const result = await listLiveSessions();
      setSessions(result.items);
      setNotice("Grabación descartada. Ya puedes iniciar una reunión nueva.");
    });
    if (done) setConfirmDiscard(null);
  }
  function retry(sessionId) {
    return run("retry", async () => {
      await retryLiveSession(sessionId);
      trackedSession.current = sessionId;
      setNotice("Volviendo a procesar la grabación guardada. Los resultados se abrirán aquí al terminar.");
    });
  }
  const latest = sessions[0];
  const failed = latest && !latest.meeting_id && ["interrumpida", "error"].includes(latest.status);
  return <>
    <PageHeading eyebrow="GRABACIÓN EN VIVO" title="Graba una reunión desde tu computadora">
      Abre una ventana flotante para grabar el sonido de la reunión y tu micrófono mientras usas Zoom, Meet o Teams.
    </PageHeading>
    <div className="live-grid">
      <section className="card live-main" aria-labelledby="live-title">
        <span className="icon-tile"><AudioLines size={28} aria-hidden="true" /></span>
        <h2 id="live-title">Ventana flotante</h2>
        <ol className="live-steps">
          <li>Pulsa <strong>Abrir ventana flotante</strong>.</li>
          <li>Escribe tu nombre, elige el audio de la reunión y tu micrófono, y pulsa <strong>Iniciar grabación</strong>.</li>
          <li>Durante la reunión puedes <strong>Pausar</strong> o <strong>Marcar momento</strong> para encontrarlo después.</li>
          <li>Pulsa <strong>Terminar y resumir</strong>. Los resultados se abrirán en esta página.</li>
        </ol>
        <button className="button primary" type="button" onClick={launch} disabled={Boolean(busyAction)}>
          <Play size={18} aria-hidden="true" />{busyAction === "open" ? "Abriendo…" : "Abrir ventana flotante"}
        </button>
        {notice && <p role="status" className="success-notice">{notice}</p>}
        {error && <p role="alert" className="error-message">{error}</p>}
        {connectionError && <p role="alert" className="error-message">{connectionError}</p>}
      </section>
      <aside className="card live-guide" aria-label="Cómo se graba el audio">
        <div><MonitorSpeaker size={22} aria-hidden="true" /><div><h2>Audio de la reunión</h2><p className="help">Se toma de la salida de sonido de Windows, incluso cuando usas audífonos.</p></div></div>
        <div><Mic2 size={22} aria-hidden="true" /><div><h2>Tu micrófono</h2><p className="help">Se guarda en una pista separada para reconocer cuándo hablas tú.</p></div></div>
        <p className="help">La grabación incluye otros sonidos de esta computadora y dura hasta 45 minutos. El audio se borra al terminar la transcripción. Los nombres de las otras voces se confirman en Resultados.</p>
      </aside>
    </div>
    {latest && <section className="card live-recent" aria-labelledby="live-recent-title">
      <div><h2 id="live-recent-title">Última grabación en vivo</h2><span className="badge"><CircleDot size={14} aria-hidden="true" />{labels[latest.status] || latest.status}</span></div>
      <p className="file-name">{latest.title}</p>
      <p className="help">Duración {formatClock(latest.duration)} · {latest.marcas.length} {latest.marcas.length === 1 ? "momento marcado" : "momentos marcados"} · {latest.segmentos.length} {latest.segmentos.length === 1 ? "fragmento" : "fragmentos"} de texto</p>
      {details[latest.status] && <p className="help" role="status">{details[latest.status]}</p>}
      {failed && latest.error && <p className="error-message">{latest.error}</p>}
      {latest.meeting_id && <a className="button secondary" href={"#/resultados/" + latest.meeting_id}>Abrir resultados<ArrowUpRight size={17} aria-hidden="true" /></a>}
      {failed && <div className="live-recent-actions">
        <button className="button secondary" type="button" disabled={Boolean(busyAction)} onClick={() => retry(latest.id)}>
          <RefreshCw size={18} aria-hidden="true" />{busyAction === "retry" ? "Reintentando…" : "Reintentar procesamiento"}
        </button>
        <button className="button delete-history-button" type="button" disabled={Boolean(busyAction)} onClick={() => { setError(""); setConfirmDiscard(latest); }}>
          <Trash2 size={18} aria-hidden="true" />Descartar grabación
        </button>
      </div>}
    </section>}
    {confirmDiscard && <ConfirmDialog title="¿Descartar esta grabación?" subject={confirmDiscard.title} icon={Trash2}
      confirmLabel="Descartar grabación" busyLabel="Descartando…" busy={busyAction === "discard"} error={error}
      onCancel={() => { if (busyAction !== "discard") { setConfirmDiscard(null); setError(""); } }} onConfirm={discard}>
      Se borrará el audio guardado y no se podrá generar su resumen. Esta acción no se puede deshacer.
    </ConfirmDialog>}
  </>;
}
