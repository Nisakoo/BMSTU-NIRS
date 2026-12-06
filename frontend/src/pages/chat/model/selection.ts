// Only the backend checks ownership. This tab-local pointer is a navigation hint.
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

function key(userId: string) {
  return `smeshariki.dialog.${userId}`;
}

export function selectedDialog(userId: string): string | null {
  try {
    const id = sessionStorage.getItem(key(userId));
    if (id && uuid.test(id)) return id;
    if (id !== null) sessionStorage.removeItem(key(userId));
  } catch { /* Storage may be unavailable in private browsing. */ }
  return null;
}

export function rememberDialog(userId: string, id: string | null) {
  try {
    if (id && uuid.test(id)) sessionStorage.setItem(key(userId), id);
    else sessionStorage.removeItem(key(userId));
  } catch { /* The current page can still use the dialog in memory. */ }
}

// Bound recovery when the POST has not been acknowledged or the server uses
// the legacy SSE contract. An acknowledged run can be looked up by its ID.
export const PENDING_WINDOW_MS = 120_000;

export interface PendingTurn {
  dialogId: string;
  lastAnswer: number | null;
  expiresAt: number;
  runId?: string;
  confirmed?: boolean;
  request?: string;
}

export function writeTurn(userId: string, turn: PendingTurn) {
  if (!uuid.test(turn.dialogId)) return;
  try {
    const entry = { ...turn, request: turn.runId ? turn.request : undefined };
    sessionStorage.setItem(`smeshariki.turn.${userId}`, JSON.stringify(entry));
  } catch { /* The live page still tracks its own request. */ }
}

export function clearTurn(userId: string) {
  try {
    sessionStorage.removeItem(`smeshariki.turn.${userId}`);
  } catch { /* Storage is optional. */ }
}

export function pendingTurn(userId: string, id: string): PendingTurn | null {
  try {
    const raw = sessionStorage.getItem(`smeshariki.turn.${userId}`);
    if (!raw) return null;
    const value: unknown = JSON.parse(raw);
    const now = Date.now();
    if (value && typeof value === 'object' && 'dialogId' in value && value.dialogId === id
      && 'lastAnswer' in value && (value.lastAnswer === null || (typeof value.lastAnswer === 'number' && Number.isSafeInteger(value.lastAnswer)))
      && (!('runId' in value) || (typeof value.runId === 'string' && uuid.test(value.runId)))
      && (!('confirmed' in value) || typeof value.confirmed === 'boolean')
      && 'expiresAt' in value && typeof value.expiresAt === 'number' && Number.isFinite(value.expiresAt)
      && ((('confirmed' in value && value.confirmed === true) && 'runId' in value)
        || (value.expiresAt > now && value.expiresAt <= now + PENDING_WINDOW_MS))) {
      return {
        dialogId: id, lastAnswer: value.lastAnswer, expiresAt: value.expiresAt,
        runId: 'runId' in value && typeof value.runId === 'string' ? value.runId : undefined,
        confirmed: 'confirmed' in value && value.confirmed === true,
        request: 'request' in value && typeof value.request === 'string' ? value.request : undefined,
      };
    }
  } catch { /* Ignore damaged entries and blocked storage. */ }
  clearTurn(userId);
  return null;
}
