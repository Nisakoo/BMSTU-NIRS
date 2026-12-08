import { readStoryRef, type AgentApi, type DialogEventType, type StoryRef, type StoryVersion } from "../../../entities/dialog";
import { type AuthApi, LOGIN_PATH, SESSION, checkSession, errorCode, refreshSession, type PasswordChange } from "../../../entities/session";
import { createStore } from "../../../shared/lib/store";
import {
  clearUserCache,
  ensureCacheOwner,
  readCachedDialogs,
  readCachedStories,
  readCachedStoryVersion,
  readCachedTranscript,
  removeCachedStoryVersions,
  removeCachedTranscript,
  updateCachedStoryPin,
  writeCachedDialogs,
  writeCachedStories,
  writeCachedStoryVersion,
  writeCachedTranscript,
} from "../../../shared/lib/user-cache";
import type { MessageActions } from "../../../widgets/chat-transcript";
import { readVoice, saveVoice } from "./options";
import { selectedDialog, rememberDialog, pendingTurn, clearTurn, writeTurn, PENDING_WINDOW_MS, type PendingTurn } from "./selection";
import { busy, initialState, reduceChat } from "./state";

const RUN_CHECK_MS = 3000;

export function createChat(api: AgentApi, auth: AuthApi, navigate: (url: string) => void) {
  const store = createStore({ ...initialState, voice: readVoice() }, reduceChat);
  const { dispatch, getState } = store;
  const storyRequests = new Map<string, Promise<StoryVersion>>();
  let disposed = false;
  let connection: ReturnType<AgentApi["connectEvents"]> | null = null;
  let generation = 0;
  let historyRequest = 0;
  let libraryRequest = 0;
  let reopened = false;
  let checking: ReturnType<AgentApi["connectEvents"]> | null = null;
  let retryTimer: number | undefined;
  let buffer: [DialogEventType, unknown][] = [];

  // On reload, subscribe before reading the committed transcript.
  interface Recovery {
    id: string;
    reading: boolean;
    revision: number;
    lastEnd?: number;
    loaded: boolean;
    pending: PendingTurn | null;
  }
  let recovery: Recovery | null = null;
  let localTurn: PendingTurn | null = null;
  let recoveryDeadline: number | undefined;
  let runTimer: number | undefined;
  let checkingRun: PendingTurn | null = null;
  let resumeCursor: string | undefined;
  let nextDelta = 1;

  function activeTurn() {
    return localTurn ?? recovery?.pending ?? null;
  }

  function finishTurn() {
    window.clearTimeout(recoveryDeadline);
    window.clearTimeout(runTimer);
    nextDelta = 1;
    const user = getState().user;
    if (user) clearTurn(user.id);
    if (recovery) recovery.pending = null;
    localTurn = null;
  }

  function remember(id: string | null) {
    const user = getState().user;
    if (user) {
      finishTurn();
      rememberDialog(user.id, id);
    }
  }

  function stopStream() {
    window.clearTimeout(recoveryDeadline);
    window.clearTimeout(runTimer);
    checkingRun = null;
    resumeCursor = undefined;
    nextDelta = 1;
    recovery = null;
    localTurn = null;
    generation++;
    connection?.close();
    connection = null;
    buffer = [];
    reopened = false;
  }

  function destroy() {
    if (disposed) return;
    const user = getState().user;
    // A locally submitted request is still known to be outstanding on unload.
    // Repeated reloads of a recovered request keep its previous deadline.
    if (localTurn) localTurn.expiresAt = Date.now() + PENDING_WINDOW_MS;
    const pending = localTurn ?? recovery?.pending;
    if (user && pending) writeTurn(user.id, pending);
    disposed = true;
    dispatch({ type: "closed" });
    window.clearTimeout(retryTimer);
    stopStream();
  }

  function login() {
    if (disposed) return;
    clearUserCache();
    remember(null);
    destroy();
    navigate(LOGIN_PATH);
  }

  function retry(action: () => Promise<void>) {
    window.clearTimeout(retryTimer);
    retryTimer = window.setTimeout(() => {
      if (disposed) return;
      // A history operation can still be in flight when a creation retry is due.
      if (busy(getState())) retry(action);
      else void action();
    }, 3000);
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

  async function list() {
    if (libraryRequest) void listStories();
    const request = ++historyRequest;
    if (getState().history === "failed") dispatch({ type: "history", value: "loading" });
    try {
      const dialogs = await withSession(() => api.listDialogs());
      if (!disposed && request === historyRequest) {
        const user = getState().user;
        if (user) writeCachedDialogs(user.id, dialogs);
        dispatch({ type: "list", dialogs });
      }
    } catch {
      if (!disposed && request === historyRequest && !getState().dialogs.length) {
        dispatch({ type: "history", value: "failed" });
      }
    }
  }

  async function listStories() {
    const user = getState().user;
    if (disposed || !user) return;
    if (getState().library.status === "loading" && !getState().library.stories.length) {
      const cached = readCachedStories(user.id);
      if (cached) dispatch({ type: "library", status: "loaded", stories: cached });
    }
    const request = ++libraryRequest;
    if (getState().library.status === "failed") dispatch({ type: "library", status: "loading" });
    try {
      const stories = await withSession(() => api.listStories());
      if (!disposed && request === libraryRequest) {
        writeCachedStories(user.id, stories);
        dispatch({ type: "library", status: "loaded", stories });
      }
    } catch {
      if (!disposed && request === libraryRequest && !getState().library.stories.length) {
        dispatch({ type: "library", status: "failed" });
      }
    }
  }

  function watchRun(turn: PendingTurn, delay = RUN_CHECK_MS) {
    window.clearTimeout(runTimer);
    if (!disposed && activeTurn() === turn) {
      runTimer = window.setTimeout(() => void checkRun(turn), delay);
    }
  }

  function showTranscript(story: Awaited<ReturnType<AgentApi["getMessages"]>>, pending?: PendingTurn) {
    let messages = story.messages;
    if (pending) {
      // A history read can see the commit before the run status does. Keep the
      // pre-submit history until the saved answer can be matched by run ID.
      messages = messages.filter(message => message.id <= (pending.lastAnswer ?? 0));
    } else {
      const user = getState().user;
      const dialogId = getState().dialogId;
      if (user && dialogId) writeCachedTranscript(user.id, dialogId, story);
    }
    dispatch({
      type: "snapshot", title: story.title,
      messages: [
        ...messages.map(message => ({ ...message, complete: true })),
        ...(pending ? getState().messages.filter(message => message.id === undefined) : []),
      ],
    });
  }

  function restoreRequest(turn: PendingTurn) {
    if (turn !== recovery?.pending) return;
    if (!turn.confirmed) {
      turn.confirmed = true;
      const user = getState().user;
      if (user) writeTurn(user.id, turn);
    }
    if (turn.request && !getState().messages.some(message => message.role === "user" && message.id === undefined)) {
      dispatch({ type: "accepted", text: turn.request });
    }
  }

  async function showOtherTurn(messageId: number) {
    const { dialogId, messages } = getState();
    if (!dialogId || messages.some(message => message.id === messageId)) return;
    const version = generation;
    try {
      const story = await withSession(() => api.getMessages(dialogId));
      if (disposed || generation !== version || activeTurn()) return;
      const lastId = story.messages.at(-1)?.id ?? 0;
      if (!story.messages.some(message => message.id === messageId)
        || getState().messages.some(message => (message.id ?? 0) > lastId)) return;
      if (recovery) {
        recovery.revision++;
        recovery.lastEnd = messageId;
        recovery.loaded = true;
      }
      showTranscript(story);
      void list();
    } catch { /* A subsequent history read can recover a committed answer. */ }
  }

  async function checkRun(turn: PendingTurn) {
    const runId = turn.runId;
    if (!runId || checkingRun === turn || disposed || getState().submitting || activeTurn() !== turn) return;
    window.clearTimeout(runTimer);
    checkingRun = turn;
    try {
      const run = await withSession(() => api.getRun(turn.dialogId, runId));
      if (activeTurn() !== turn) return;
      if (run.status === "queued" || run.status === "running") {
        turn.confirmed = true;
        turn.expiresAt = Date.now() + PENDING_WINDOW_MS;
        const user = getState().user;
        if (user) writeTurn(user.id, turn);
        restoreRequest(turn);
        return;
      }
      if (run.status === "completed") {
        const story = await withSession(() => api.getMessages(turn.dialogId));
        if (activeTurn() !== turn || !story.messages.some(m => m.id === run.messageId)) return;
        if (recovery) {
          recovery.revision++;
          recovery.lastEnd = run.messageId ?? undefined;
          recovery.loaded = true;
        }
        finishTurn();
        showTranscript(story);
        dispatch({ type: "hydrate", pending: false });
        dispatch({ type: "remote-run", active: false });
        void list();
      } else {
        finishTurn();
        dispatch({ type: "answer-error", text: run.status === "interrupted" ? "Генерация прервана. Отправьте запрос ещё раз." : "Не удалось получить ответ." });
      }
    } catch (error) {
      if (activeTurn() === turn && errorCode(error) === "not_found" && (turn.confirmed || Date.now() >= turn.expiresAt)) {
        finishTurn();
        dispatch({ type: "answer-error", text: "Не удалось восстановить запрос." });
      }
    } finally {
      if (checkingRun === turn) checkingRun = null;
      if (activeTurn() === turn) watchRun(turn);
    }
  }

  function watchDeadline(current: Recovery, expiresAt: number) {
    recoveryDeadline = window.setTimeout(() => {
      if (recovery !== current || !current.pending) return;
      // Recent stream activity extends the silence window. Only one timer is armed.
      if (current.pending.expiresAt > expiresAt && current.pending.expiresAt > Date.now()) {
        watchDeadline(current, current.pending.expiresAt);
        return;
      }
      finishTurn();
      dispatch({ type: "remote-run", active: false });
      void snapshot(current);
    }, Math.max(0, expiresAt - Date.now()));
  }

  async function restore(id: string) {
    const user = getState().user;
    if (disposed || !user) return;
    stopStream();
    const pending = pendingTurn(user.id, id);
    const current = { id, reading: false, revision: 0, loaded: false, pending };
    recovery = current;
    if (pending) {
      dispatch({ type: "remote-run", active: true });
      if (pending.runId) watchRun(pending, 0);
      else watchDeadline(current, pending.expiresAt);
    }
    dispatch({ type: "hydrate", pending: true });
    connect(id);
  }

  async function snapshot(current: Recovery) {
    if (current.reading || current !== recovery) return;
    current.reading = true;
    dispatch({ type: "hydrate", pending: true });
    try {
      let revision: number;
      let story: Awaited<ReturnType<AgentApi["getMessages"]>>;
      do {
        revision = current.revision;
        story = await withSession(() => api.getMessages(current.id));
        if (current !== recovery) return;
        // A commit observed during the GET is often already in its response.
        if (current.lastEnd && story.messages.some(m => m.id === current.lastEnd)) break;
      } while (current.revision !== revision);

      if (current.pending && !current.pending.runId) {
        const last = story.messages.filter(m => m.role === "assistant").at(-1);
        if (last && last.id !== current.pending.lastAnswer) {
          finishTurn();
          dispatch({ type: "remote-run", active: false });
        }
      }
      current.loaded = true;
      showTranscript(story, current.pending?.runId ? current.pending : undefined);
      dispatch({ type: "hydrate", pending: false });
    } catch (error) {
      if (current !== recovery) return;
      if (current.pending?.runId && errorCode(error) !== "not_found") {
        dispatch({ type: "hydrate", pending: false });
        return;
      }
      stopStream();
      dispatch({ type: "disconnected" });
      dispatch({ type: "hydrate", pending: false });
      dispatch({ type: "remote-run", active: false });
      if (errorCode(error) === "not_found") {
        remember(null);
        if (busy(getState())) retry(create);
        else await create();
      } else {
        notify("Не удалось загрузить историю. Скоро попробуем ещё раз", "error");
        retry(() => restore(current.id));
      }
    } finally {
      current.reading = false;
    }
  }

  function receive(type: DialogEventType, payload: unknown) {
    if (type === "ready") {
      const reconnecting = !getState().ready && getState().transcriptLoaded;
      reopened = false;
      dispatch({ type: "ready" });
      if (reconnecting && libraryRequest) void listStories();
      if (recovery && !localTurn) {
        // A run might have ended while this stream was disconnected.
        dispatch({ type: "remote-run", active: recovery.pending !== null });
        recovery.revision++;
        recovery.lastEnd = undefined;
        void snapshot(recovery);
      }
      const turn = activeTurn();
      if (turn?.runId) void checkRun(turn);
      return;
    }
    if (getState().submitting) {
      buffer.push([type, payload]);
      return;
    }
    const data = payload && typeof payload === "object" ? payload : {};
    const turn = activeTurn();
    if (type === "resync") {
      resumeCursor = undefined;
      if (turn?.runId) void checkRun(turn);
      return;
    }
    if ("run_id" in data && typeof data.run_id === "string") {
      if (turn?.runId === data.run_id) {
        switch (type) {
          case "message_start":
            restoreRequest(turn);
            dispatch({ type: "answer-start" });
            break;
          case "message_delta":
            if ("delta_index" in data && data.delta_index === nextDelta
              && "delta" in data && typeof data.delta === "string") {
              if (nextDelta === 1) restoreRequest(turn);
              nextDelta++;
              dispatch({ type: "delta", text: data.delta });
            }
            break;
          case "message_end":
          case "message_error":
            void checkRun(turn);
            break;
        }
        return;
      }
      if (!turn && type === "message_end" && "message_id" in data && typeof data.message_id === "number") {
        void showOtherTurn(data.message_id);
      }
      if (!turn || turn.runId) return;
    }
    if (recovery && !localTurn) {
      if (type === "message_start" || type === "message_delta") {
        if (recovery.pending) recovery.pending.expiresAt = Date.now() + PENDING_WINDOW_MS;
        dispatch({ type: "remote-run", active: true });
        return;
      }
      if (type === "message_end") {
        finishTurn();
        dispatch({ type: "remote-run", active: false });
        recovery.revision++;
        recovery.lastEnd = "message_id" in data && typeof data.message_id === "number" ? data.message_id : undefined;
        void snapshot(recovery);
        void list();
        return;
      }
    }
    switch (type) {
      case "message_start": dispatch({ type: "answer-start" }); break;
      case "message_delta":
        if ("delta" in data && typeof data.delta === "string") dispatch({ type: "delta", text: data.delta });
        else notify("некорректное событие от сервера", "error");
        break;
      case "message_end": {
        finishTurn();
        const artifact = "artifact" in data ? readStoryRef(data.artifact) : undefined;
        dispatch({
          type: "answer-end",
          id: "message_id" in data && typeof data.message_id === "number" && Number.isInteger(data.message_id) ? data.message_id : undefined,
          artifact,
          text: artifact && "message" in data && typeof data.message === "string" ? data.message : undefined,
        });
        void list();
        break;
      }
      case "message_error":
        finishTurn();
        dispatch({ type: "answer-error", text: "message" in data && typeof data.message === "string" ? data.message : "ошибка агента" });
        break;
    }
  }

  async function checkConnection(id: string) {
    const stream = connection;
    if (!stream || checking === stream || disposed) return;
    checking = stream;
    const session = await checkSession(auth);
    if (checking === stream) checking = null;
    if (disposed || connection !== stream) return;
    if (session.status === SESSION.ANONYMOUS) return login();
    if (session.status !== SESSION.USER) return;
    if (session.user.id !== getState().user?.id) return login();
    if (!stream.isClosed()) return;
    if (reopened) return notify("соединение потеряно; обновите страницу", "error");
    reopened = true;
    connect(id, true);
  }

  function connect(id: string, reconnect = false) {
    const version = ++generation;
    if (!reconnect) dispatch({ type: "connected", id });
    connection = api.connectEvents(id, {
      after: (reconnect ? resumeCursor : undefined) ?? (recovery?.pending?.runId ? "0-0" : undefined),
      onEvent: (type, data, eventId) => {
        if (version !== generation) return;
        if (eventId) resumeCursor = eventId;
        receive(type, data);
      },
      onInvalidEvent: () => { if (version === generation) notify("некорректное событие от сервера", "error"); },
      onConnectionError: () => {
        if (version !== generation) return;
        dispatch({ type: "disconnected" });
        // EventSource hides the HTTP status when a dialog is no longer available.
        if (recovery && !recovery.loaded) void snapshot(recovery);
        const turn = activeTurn();
        if (turn?.runId) void checkRun(turn);
        void checkConnection(id);
      },
    });
  }

  async function create() {
    if (disposed || !getState().user || busy(getState())) return;
    window.clearTimeout(retryTimer);
    stopStream();
    dispatch({ type: "story", id: null, title: null, messages: [] });
    dispatch({ type: "switch", pending: true });
    try {
      const id = await withSession(() => api.createDialog());
      if (!disposed) {
        remember(id);
        connect(id);
      }
    } catch {
      if (disposed) return;
      dispatch({ type: "switch", pending: false });
      notify("Не удалось подключиться. Скоро попробуем ещё раз", "error");
      retry(create);
    }
  }

  async function refreshOpenDialog(id: string) {
    const version = generation;
    try {
      const story = await withSession(() => api.getMessages(id));
      if (disposed || generation !== version || getState().dialogId !== id || activeTurn()) return;
      showTranscript(story);
    } catch (error) {
      if (disposed || generation !== version || getState().dialogId !== id) return;
      if (errorCode(error) === "not_found") {
        const user = getState().user;
        if (user) removeCachedTranscript(user.id, id);
        notify("история не найдена", "error");
        void list();
      }
    }
  }

  async function open(id: string) {
    if (disposed || busy(getState()) || getState().dialogId === id) return;
    const user = getState().user;
    const cached = user ? readCachedTranscript(user.id, id) : null;
    if (cached) {
      window.clearTimeout(retryTimer);
      stopStream();
      dispatch({ type: "story", id, title: cached.title, messages: cached.messages.map(m => ({ ...m, complete: true })) });
      remember(id);
      connect(id);
      void refreshOpenDialog(id);
      return;
    }
    dispatch({ type: "switch", pending: true });
    try {
      const story = await withSession(() => api.getMessages(id));
      if (disposed) return;
      window.clearTimeout(retryTimer);
      stopStream();
      if (user) writeCachedTranscript(user.id, id, story);
      dispatch({ type: "story", id, title: story.title, messages: story.messages.map(m => ({ ...m, complete: true })) });
      remember(id);
      connect(id);
    } catch (error) {
      if (disposed) return;
      dispatch({ type: "switch", pending: false });
      const missing = errorCode(error) === "not_found";
      notify(missing ? "история не найдена" : "не удалось открыть историю", "error");
      if (missing) void list();
    }
  }

  async function remove(id: string) {
    if (disposed || busy(getState())) return;
    dispatch({ type: "deleting", id });
    try {
      await withSession(() => api.deleteDialog(id));
    } catch (error) {
      if (disposed) return;
      if (errorCode(error) !== "not_found") {
        dispatch({ type: "deleting", id: null });
        return notify("Не удалось удалить историю", "error");
      }
    }
    if (disposed) return;
    ++historyRequest;
    const user = getState().user;
    if (user) removeCachedTranscript(user.id, id);
    dispatch({ type: "removed", id });
    if (user) writeCachedDialogs(user.id, getState().dialogs);
    if (getState().dialogId === id) {
      remember(null);
      await create();
    }
  }

  async function submit(draft: string, readingMinutes: number | null) {
    const request = draft.trim();
    const s = getState();
    const id = s.dialogId;
    if (!request || !id || !s.ready || busy(s) || disposed) return false;
    const lastAnswer = s.messages.filter(m => m.role === "assistant" && m.id !== undefined).at(-1)?.id ?? null;
    const turn: PendingTurn = {
      dialogId: id, lastAnswer, expiresAt: Date.now() + PENDING_WINDOW_MS, request,
      runId: globalThis.crypto?.randomUUID?.(),
    };
    localTurn = turn;
    nextDelta = 1;
    if (s.user) writeTurn(s.user.id, turn);
    dispatch({ type: "submitting" });
    buffer = [];
    try {
      const runId = await withSession(() => api.submitMessage(id, request, { readingMinutes, runId: turn.runId }));
      if (disposed) return false;
      turn.runId = runId ?? undefined;
      if (runId) turn.confirmed = true;
      if (s.user) writeTurn(s.user.id, turn);
      dispatch({ type: "accepted", text: request });
      const queued = buffer;
      buffer = [];
      for (const [type, data] of queued) receive(type, data);
      if (turn.runId) watchRun(turn);
      return true;
    } catch {
      buffer = [];
      localTurn = null;
      if (!disposed) {
        finishTurn();
        dispatch({ type: "rejected" });
      }
      return false;
    }
  }

  async function readNews() {
    try {
      const news = await withSession(() => api.getReportNews());
      if (!disposed) dispatch({ type: "news", news });
    } catch { /* A later visit fetches unacknowledged notices again. */ }
  }

  function dismissNews() {
    const ids = getState().news.map(item => item.reportId);
    dispatch({ type: "news", news: [] });
    void withSession(() => api.markReportNewsSeen(ids)).catch(() => {});
  }

  async function start({ openStories = false }: { openStories?: boolean } = {}): Promise<void> {
    const session = await checkSession(auth);
    if (disposed) return;
    if (session.status === SESSION.ANONYMOUS) return login();
    if (session.status === SESSION.UNAVAILABLE) {
      notify("Не удалось подключиться. Скоро попробуем ещё раз", "error");
      return retry(() => start({ openStories }));
    }
    ensureCacheOwner(session.user.id);
    dispatch({ type: "session", user: session.user });
    const cachedDialogs = readCachedDialogs(session.user.id);
    if (cachedDialogs) dispatch({ type: "list", dialogs: cachedDialogs });
    void list();
    if (openStories) void listStories();
    const saved = selectedDialog(session.user.id);
    if (saved) await restore(saved);
    else await create();
    if (!disposed) void readNews();
  }

  async function logout() {
    if (getState().loggingOut) return;
    dispatch({ type: "logout", pending: true });
    try {
      await auth.logout();
      clearUserCache();
      login();
    } catch {
      dispatch({ type: "logout", pending: false });
      notify("Не удалось выйти. Попробуйте ещё раз", "error");
    }
  }

  function actions(id: string): MessageActions {
    return {
      rate: (msg, score) => withSession(() => score === null ? api.clearFeedback(id, msg) : api.setFeedback(id, msg, score)),
      report: (msg, reason, comment) => withSession(() => api.reportMessage(id, msg, reason, comment)),
      startAudio: (msg, voice) => withSession(() => api.startAudio(id, msg, voice)),
      getAudio: (msg, voice) => withSession(() => api.getAudio(id, msg, voice)),
      downloadAudio: (msg, voice) => withSession(() => api.downloadAudio(id, msg, voice)),
      notify: (text, kind) => { if (getState().dialogId === id) notify(text, kind); },
    };
  }

  function chooseVoice(voice: string) {
    dispatch({ type: "voice", voice });
    saveVoice(voice);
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

  async function pinStory(story: StoryRef) {
    await withSession(() => api.pinStoryVersion(story.storyId, story.versionId));
    if (!disposed) {
      const pinnedAt = new Date().toISOString();
      const user = getState().user;
      if (user) updateCachedStoryPin(user.id, story.storyId, story, pinnedAt);
      dispatch({
        type: "story-pin-updated",
        storyId: story.storyId,
        pinned: story,
        pinnedAt,
      });
    }
  }

  async function unpinStory(storyId: string) {
    await withSession(() => api.unpinStory(storyId));
    if (!disposed) {
      const user = getState().user;
      if (user) updateCachedStoryPin(user.id, storyId, null, null);
      dispatch({ type: "story-pin-updated", storyId, pinned: null, pinnedAt: null });
    }
  }

  async function deleteStory(storyId: string) {
    if (disposed || getState().deletingStoryId !== null) return false;
    dispatch({ type: "story-deleting", id: storyId });
    try {
      await withSession(() => api.deleteStory(storyId));
    } catch (error) {
      if (disposed) return false;
      if (errorCode(error) !== "not_found") {
        dispatch({ type: "story-deleting", id: null });
        notify("Не удалось удалить сказку", "error");
        return false;
      }
    }
    if (disposed) return false;
    ++libraryRequest;
    const user = getState().user;
    if (user) removeCachedStoryVersions(user.id, storyId);
    dispatch({ type: "story-deleted", id: storyId });
    return true;
  }

  return { store, chooseVoice, start, destroy, list, listStories, open, create, remove, submit, logout, dismissNews, actions,
    isUnloading: () => disposed,
    readStory, listVersions, pinStory, unpinStory, deleteStory,
    changePassword: (values: PasswordChange) => withSession(() => auth.changePassword(values)) };
}
