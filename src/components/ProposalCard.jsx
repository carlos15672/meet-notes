import { useEffect, useId, useRef, useState } from "react";

export default function ProposalCard({ proposal, onResolve }) {
  const id = useId();
  const [owner, setOwner] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmingDiscard, setConfirmingDiscard] = useState(false);
  const discardConfirm = useRef(null);
  const discardButton = useRef(null);
  const opened = useRef(false);
  useEffect(() => {
    if (confirmingDiscard) { discardConfirm.current?.focus(); opened.current = true; }
    else if (opened.current) discardButton.current?.focus();
  }, [confirmingDiscard]);
  async function resolve(decision) {
    setBusy(true); setError("");
    try { await onResolve(proposal, { decision, responsable: owner || undefined }); }
    catch (error) { setError(error.message); }
    finally { setBusy(false); }
  }
  return <article className="task-card proposal-card">
    <span className="badge">Por confirmar</span><h3>{proposal.descripcion}</h3><p className="help">{proposal.motivo}</p>
    <blockquote>{proposal.evidencia}</blockquote>
    {proposal.opciones.length > 0 && <div className="field"><label htmlFor={id}>¿Cuál es tu nombre? <span className="optional-label">Necesario para confirmarla</span></label>
      <select id={id} value={owner} onChange={e => setOwner(e.target.value)} disabled={busy}>
        <option value="">Elige tu nombre</option>{proposal.opciones.map(name => <option key={name}>{name}</option>)}
      </select></div>}
    {!confirmingDiscard ? <div className="proposal-actions"><button className="button primary" disabled={busy || (proposal.opciones.length > 0 && !owner)} onClick={() => resolve("confirmar")}>{busy ? "Guardando…" : "Es mi tarea"}</button>
      <button ref={discardButton} className="button secondary" disabled={busy} onClick={() => setConfirmingDiscard(true)}>No me corresponde</button></div>
      : <div className="inline-confirm" role="group" aria-labelledby={id + "-discard"}>
        <p id={id + "-discard"}>¿Descartar esta propuesta? Dejará de aparecer y no se podrá recuperar.</p>
        <div className="proposal-actions"><button className="button danger" disabled={busy} onClick={() => resolve("descartar")} ref={discardConfirm}>{busy ? "Descartando…" : "Sí, descartar"}</button>
          <button className="button secondary" disabled={busy} onClick={() => setConfirmingDiscard(false)}>Volver</button></div>
      </div>}
    {error && <p className="error-message" role="alert">{error}</p>}
  </article>;
}
