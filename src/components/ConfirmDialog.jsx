import { useEffect, useId, useRef } from "react";
import { TriangleAlert } from "lucide-react";

/**
 * Modal confirmation for actions that are hard to undo. Focus starts on the
 * safe option, Escape cancels, and focus returns to the control that opened it.
 */
export default function ConfirmDialog({ title, subject, children, confirmLabel, busyLabel, cancelLabel = "Cancelar",
  tone = "danger", icon: Icon = TriangleAlert, busy = false, error = "", fallbackFocusId, onCancel, onConfirm }) {
  const id = useId();
  const dialog = useRef(null);
  const cancel = useRef(null);
  useEffect(() => {
    const previous = document.activeElement;
    const element = dialog.current;
    element.showModal(); cancel.current?.focus();
    return () => {
      element.close();
      if (previous?.isConnected) previous.focus();
      else if (fallbackFocusId) document.getElementById(fallbackFocusId)?.focus();
    };
  }, []);
  return <dialog ref={dialog} className="confirm-dialog" role="alertdialog" aria-labelledby={id + "-title"} aria-describedby={id + "-description"}
    onCancel={event => { event.preventDefault(); if (!busy) onCancel(); }}>
    <span className={"confirm-dialog-icon tone-" + tone} aria-hidden="true"><Icon size={24} /></span>
    <h2 id={id + "-title"}>{title}</h2>
    {subject && <p className="confirm-subject">{subject}</p>}
    <p id={id + "-description"}>{children}</p>
    {error && <p className="error-message" role="alert">{error}</p>}
    <p className="sr-only" role="status">{busy ? busyLabel : ""}</p>
    <div className="confirm-dialog-actions">
      <button ref={cancel} type="button" className="button secondary" disabled={busy} onClick={onCancel}>{cancelLabel}</button>
      <button type="button" className={"button " + tone} disabled={busy} onClick={onConfirm}>{busy ? busyLabel : confirmLabel}</button>
    </div>
  </dialog>;
}
