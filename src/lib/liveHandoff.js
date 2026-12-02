const activeStatuses = new Set(["capturando", "pausada", "finalizando"]);
const savedStatuses = new Set(["analizando", "lista"]);

export function liveHandoff(items, trackedId) {
  const id = trackedId || items.find(item => activeStatuses.has(item.status))?.id || null;
  const current = items.find(item => item.id === id);
  return { trackedId: id,
    meetingId: current?.meeting_id && savedStatuses.has(current.status) ? current.meeting_id : null };
}
