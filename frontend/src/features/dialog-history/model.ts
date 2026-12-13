import type { AgentApi, DialogSummary } from "../../entities/dialog";
import { errorCode, type User } from "../../entities/session";
import { readCachedDialogs, removeCachedTranscript, writeCachedDialogs } from "../../shared/lib/user-cache";

export interface DialogHistoryState {
  dialogs: DialogSummary[];
  history: "loading" | "loaded" | "failed";
  deletingId: string | null;
  notice: { text: string; kind: "info" | "error"; source?: "history" } | null;
}

export const initialHistory: DialogHistoryState = {
  dialogs: [],
  history: "loading",
  deletingId: null,
  notice: null,
};

export type DialogHistoryAction =
  | { type: "list"; dialogs: DialogSummary[] }
  | { type: "history"; value: DialogHistoryState["history"] }
  | { type: "deleting"; id: string }
  | { type: "delete-failed" }
  | { type: "removed"; id: string };

export function reduceHistory<T extends DialogHistoryState>(s: T, a: DialogHistoryAction): T {
  switch (a.type) {
    case "list": return { ...s, dialogs: a.dialogs, history: "loaded" };
    case "history": return { ...s, history: a.value };
    case "deleting": return { ...s, deletingId: a.id, notice: s.notice?.source === "history" ? null : s.notice };
    case "delete-failed": return {
      ...s, deletingId: null,
      notice: { text: "Не удалось удалить историю", kind: "error", source: "history" },
    };
    case "removed": return { ...s, deletingId: null, dialogs: s.dialogs.filter(d => d.dialogId !== a.id) };
  }
}

interface HistoryContext {
  api: Pick<AgentApi, "listDialogs" | "deleteDialog">;
  getState: () => DialogHistoryState & { user: User | null };
  dispatch: (action: DialogHistoryAction) => void;
  withSession: <T>(operation: () => Promise<T>) => Promise<T>;
  isDisposed: () => boolean;
}

export function createDialogHistory({ api, getState, dispatch, withSession, isDisposed }: HistoryContext) {
  let revision = 0;

  function hydrate(userId: string) {
    const cached = readCachedDialogs(userId);
    if (cached) dispatch({ type: "list", dialogs: cached });
  }

  async function list() {
    const { user, history } = getState();
    if (!user || isDisposed()) return;
    const request = ++revision;
    if (history === "failed") dispatch({ type: "history", value: "loading" });
    try {
      const dialogs = await withSession(() => api.listDialogs());
      if (isDisposed() || request !== revision) return;
      writeCachedDialogs(user.id, dialogs);
      dispatch({ type: "list", dialogs });
    } catch {
      if (!isDisposed() && request === revision && !getState().dialogs.length) {
        dispatch({ type: "history", value: "failed" });
      }
    }
  }

  async function remove(id: string) {
    const { user, deletingId } = getState();
    if (isDisposed() || !user || deletingId !== null) return false;
    dispatch({ type: "deleting", id });
    try {
      await withSession(() => api.deleteDialog(id));
    } catch (error) {
      if (isDisposed()) return false;
      if (errorCode(error) !== "not_found") {
        dispatch({ type: "delete-failed" });
        return false;
      }
    }
    if (isDisposed()) return false;
    // A list requested before deletion must not restore the removed row.
    ++revision;
    removeCachedTranscript(user.id, id);
    dispatch({ type: "removed", id });
    writeCachedDialogs(user.id, getState().dialogs);
    return true;
  }

  return { hydrate, list, remove };
}
