import { Trash2 } from "lucide-react";
import ConfirmDialog from "./ConfirmDialog.jsx";

export default function DeleteMeetingDialog({ meeting, busy, error, onCancel, onConfirm }) {
  return <ConfirmDialog title="¿Eliminar esta reunión?" subject={meeting.title} icon={Trash2}
    confirmLabel="Eliminar reunión" busyLabel="Eliminando…" busy={busy} error={error}
    fallbackFocusId="history-search" onCancel={onCancel} onConfirm={onConfirm}>
    Se eliminarán su transcripción, resumen, tareas y notas. Esta acción no se puede deshacer.
  </ConfirmDialog>;
}
