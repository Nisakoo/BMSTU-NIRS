import { createVoiceRequests } from "../../../features/voiceover";
import type { AgentApi, StoryRef, StoryVersion } from "../../../entities/dialog";
import { type AuthApi, CHAT_PATH, LOGIN_PATH, SESSION, checkSession, errorCode, refreshSession, type PasswordChange } from "../../../entities/session";
import { clearTurn, createDialogHistory, rememberDialog, selectedDialog } from "../../../features/dialog-history";
import { createStore } from "../../../shared/lib/store";
import {
  clearUserCache,
  ensureCacheOwner,
  readCachedShelf,
  readCachedStoryVersion,
  updateCachedStoryPin,
  writeCachedShelf,
  writeCachedStoryVersion,
} from "../../../shared/lib/user-cache";
import { initialShelfState, reduceShelf } from "./state";

export function createShelf(api: AgentApi, auth: AuthApi, navigate: (url: string) => void) {
  const store = createStore(initialShelfState, reduceShelf);
  const { dispatch, getState } = store;
  const storyRequests = new Map<string, Promise<StoryVersion>>();
  let disposed = false;
  let loadRequest = 0;
  const history = createDialogHistory({ api, dispatch, getState, withSession, isDisposed: () => disposed });

  function destroy() {
    disposed = true;
  }

  function login() {
    if (disposed) return;
    clearUserCache();
    const user = getState().user;
    if (user) {
      rememberDialog(user.id, null);
      clearTurn(user.id);
    }
    destroy();
    navigate(LOGIN_PATH);
  }

  function notify(text: string, kind: "info" | "error" = "info") {
    if (!disposed) dispatch({ type: "notice", text, kind });
  }

  async function withSession<T>(operation: () => Promise<T>): Promise<T> {
    try {
      return await operation();
    } catch (error) {
      if (errorCode(error) !== "unauthorized" || disposed) throw error;
    }
    const result = await refreshSession(auth);
    if (result.status === SESSION.ANONYMOUS) login();
    if (result.status === SESSION.USER && result.user.id !== getState().user?.id) login();
    if (result.status !== SESSION.USER || disposed) throw new Error("session unavailable");
    try {
      return await operation();
    } catch (error) {
      if (errorCode(error) === "unauthorized") login();
      throw error;
    }
  }

  async function load() {
    const user = getState().user;
    if (disposed || !user) return;
    const request = ++loadRequest;
    if (getState().status === "failed") dispatch({ type: "loading" });
    try {
      const stories = await withSession(() => api.listStories({ pinned: true }));
      if (!disposed && request === loadRequest) {
        writeCachedShelf(user.id, stories);
        dispatch({ type: "loaded", stories });
      }
    } catch {
      if (!disposed && request === loadRequest && !getState().stories.length) {
        dispatch({ type: "failed" });
      }
    }
  }

  async function start() {
    if (disposed) return;
    if (getState().status === "failed") {
      dispatch({ type: "loading" });
      dispatch({ type: "history", value: "loading" });
    }
    const session = await checkSession(auth);
    if (disposed) return;
    if (session.status === SESSION.ANONYMOUS) return login();
    if (session.status === SESSION.UNAVAILABLE) {
      dispatch({ type: "failed" });
      dispatch({ type: "history", value: "failed" });
      notify("Не удалось подключиться. Попробуйте ещё раз", "error");
      return;
    }
    ensureCacheOwner(session.user.id);
    dispatch({ type: "session", user: session.user, dialogId: selectedDialog(session.user.id) });
    history.hydrate(session.user.id);
    void history.list();
    const cached = readCachedShelf(session.user.id);
    if (cached) dispatch({ type: "loaded", stories: cached });
    await load();
  }

  function openDialog(id: string | null) {
    const { user, deletingId, loggingOut } = getState();
    if (disposed || !user || deletingId !== null || loggingOut) return;
    // Let the chat entry restore the chosen conversation or start a new one.
    rememberDialog(user.id, id);
    if (selectedDialog(user.id) !== id) {
      notify("Не удалось открыть историю. Выберите её на главной", "error");
      return;
    }
    navigate(CHAT_PATH);
  }

  async function removeDialog(id: string) {
    if (getState().loggingOut) return;
    const { user, dialogId } = getState();
    if (await history.remove(id) && !disposed && user && dialogId === id) {
      rememberDialog(user.id, null);
      clearTurn(user.id);
    }
  }

  function readStory(story: StoryRef) {
    const user = getState().user;
    const cached = user ? readCachedStoryVersion(user.id, story.storyId, story.versionId) : null;
    if (cached) return Promise.resolve(cached);
    const key = JSON.stringify([story.storyId, story.versionId]);
    const current = storyRequests.get(key);
    if (current) return current;
    const request = withSession(() => api.getStoryVersion(story.storyId, story.versionId))
      .then(version => {
        const owner = getState().user;
        if (owner) writeCachedStoryVersion(owner.id, version);
        return version;
      })
      .finally(() => storyRequests.delete(key));
    storyRequests.set(key, request);
    return request;
  }

  function listVersions(storyId: string) {
    return withSession(() => api.getStoryVersions(storyId));
  }

  async function pin(story: StoryRef) {
    await withSession(() => api.pinStoryVersion(story.storyId, story.versionId));
    if (!disposed) {
      const user = getState().user;
      if (user) updateCachedStoryPin(user.id, story.storyId, story, new Date().toISOString());
      try {
        await load();
      } catch { /* Preserve optimistic reader state if list reload fails transiently. */ }
    }
  }

  async function unpin(storyId: string) {
    if (disposed || getState().unpinningId !== null) return;
    dispatch({ type: "unpinning", id: storyId });
    try {
      await withSession(() => api.unpinStory(storyId));
    } catch (error) {
      if (disposed) return;
      if (errorCode(error) !== "not_found") {
        dispatch({ type: "unpinning", id: null });
        notify("Не удалось убрать сказку с полки", "error");
        throw error;
      }
    }
    if (disposed) return;
    ++loadRequest;
    const user = getState().user;
    if (user) updateCachedStoryPin(user.id, storyId, null, null);
    dispatch({ type: "unpinned", id: storyId });
  }

  async function logout() {
    if (getState().loggingOut) return;
    dispatch({ type: "logout", pending: true });
    try {
      await auth.logout();
      login();
    } catch {
      dispatch({ type: "logout", pending: false });
      notify("Не удалось выйти. Попробуйте ещё раз", "error");
    }
  }

  return {
    store,
    start,
    destroy,
    load: () => getState().user ? load() : start(),
    openDialog,
    removeDialog,
    listDialogs: () => getState().user ? history.list() : start(),
    audio: createVoiceRequests(api, withSession, () => getState().user?.id),
    readStory,
    listVersions,
    pin,
    unpin,
    logout,
    isUnloading: () => disposed,
    changePassword: (values: PasswordChange) => withSession(() => auth.changePassword(values)),
  };
}
