import type { AgentApi, StoryRef, StoryVersion } from "../../../entities/dialog";
import { type AuthApi, LOGIN_PATH, SESSION, checkSession, errorCode, refreshSession, type PasswordChange } from "../../../entities/session";
import { createStore } from "../../../shared/lib/store";
import { initialShelfState, reduceShelf } from "./state";

export function createShelf(api: AgentApi, auth: AuthApi, navigate: (url: string) => void) {
  const store = createStore(initialShelfState, reduceShelf);
  const { dispatch, getState } = store;
  const storyRequests = new Map<string, Promise<StoryVersion>>();
  let disposed = false;
  let loadRequest = 0;

  function destroy() {
    disposed = true;
  }

  function login() {
    if (disposed) return;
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
    if (disposed) return;
    const request = ++loadRequest;
    if (getState().status === "failed") dispatch({ type: "loading" });
    try {
      const stories = await withSession(() => api.listStories({ pinned: true }));
      if (!disposed && request === loadRequest) dispatch({ type: "loaded", stories });
    } catch {
      if (!disposed && request === loadRequest) dispatch({ type: "failed" });
    }
  }

  async function start() {
    const session = await checkSession(auth);
    if (disposed) return;
    if (session.status === SESSION.ANONYMOUS) return login();
    if (session.status === SESSION.UNAVAILABLE) {
      dispatch({ type: "failed" });
      notify("Не удалось подключиться. Попробуйте ещё раз", "error");
      return;
    }
    dispatch({ type: "session", user: session.user });
    await load();
  }

  function readStory(story: StoryRef) {
    const key = JSON.stringify([story.storyId, story.versionId]);
    const current = storyRequests.get(key);
    if (current) return current;
    const request = withSession(() => api.getStoryVersion(story.storyId, story.versionId))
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
    load,
    readStory,
    listVersions,
    pin,
    unpin,
    logout,
    isUnloading: () => disposed,
    changePassword: (values: PasswordChange) => withSession(() => auth.changePassword(values)),
  };
}
