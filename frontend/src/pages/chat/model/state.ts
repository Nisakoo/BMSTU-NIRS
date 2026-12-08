import type { User } from "../../../entities/session";
import type { AgentApi, StoryRef, StorySummary } from "../../../entities/dialog";
import type { ChatMessage } from "../../../widgets/chat-transcript";

type Dialogs = Awaited<ReturnType<AgentApi["listDialogs"]>>;
type News = Awaited<ReturnType<AgentApi["getReportNews"]>>;
type NoticeKind = "info" | "error";

export interface ChatState {
  voice: string;
  user: User | null;
  loggingOut: boolean;
  dialogId: string | null;
  title: string;
  messages: ChatMessage[];
  greeting: boolean;
  ready: boolean;
  submitting: boolean;
  processing: boolean;
  switching: boolean;
  hydrating: boolean;
  transcriptLoaded: boolean;
  scrollSignal: number;
  notice: { text: string; kind: NoticeKind } | null;
  dialogs: Dialogs;
  history: "loading" | "loaded" | "failed";
  library: { status: "loading" | "loaded" | "failed"; stories: StorySummary[] };
  deletingId: string | null;
  deletingStoryId: string | null;
  news: News;
}

export const initialState: ChatState = {
  voice: "aidar", user: null, loggingOut: false, dialogId: null, title: "Новая история",
  messages: [], greeting: false, ready: false, submitting: false, processing: false,
  hydrating: false, transcriptLoaded: false, scrollSignal: 0, switching: false, notice: null,
  dialogs: [], history: "loading", library: { status: "loading", stories: [] }, deletingId: null, deletingStoryId: null, news: [],
};

export function busy(state: ChatState) {
  return state.hydrating || state.processing || state.submitting || state.switching || state.deletingId !== null;
}

type Action =
  | { type: "session"; user: NonNullable<ChatState["user"]> }
  | { type: "voice"; voice: string }
  | { type: "logout"; pending: boolean }
  | { type: "notice"; text: string; kind: NoticeKind }
  | { type: "list"; dialogs: Dialogs }
  | { type: "history"; value: ChatState["history"] }
  | { type: "library"; status: ChatState["library"]["status"]; stories?: StorySummary[] }
  | { type: "story-deleting"; id: string | null }
  | { type: "story-deleted"; id: string }
  | { type: "story-pin-updated"; storyId: string; pinned: StoryRef | null; pinnedAt: string | null }
  | { type: "news"; news: News }
  | { type: "deleting"; id: string | null }
  | { type: "removed"; id: string }
  | { type: "switch"; pending: boolean }
  | { type: "story"; id: string | null; title: string | null; messages: ChatMessage[] }
  | { type: "hydrate"; pending: boolean }
  | { type: "remote-run"; active: boolean }
  | { type: "snapshot"; title: string | null; messages: ChatMessage[] }
  | { type: "connected"; id: string }
  | { type: "ready" | "disconnected" | "submitting" | "rejected" | "answer-start" | "closed" }
  | { type: "accepted" | "delta" | "answer-error"; text: string }
  | { type: "answer-end"; id?: number; artifact?: StoryRef; text?: string };

function answer(messages: ChatMessage[], update: (message: ChatMessage) => ChatMessage) {
  const last = messages.at(-1);
  if (last?.role === "assistant" && !last.complete && !last.error) {
    return [...messages.slice(0, -1), update(last)];
  }
  return [...messages, update({ role: "assistant", complete: false, content: "" })];
}

export function reduceChat(s: ChatState, a: Action): ChatState {
  switch (a.type) {
    case "session": return { ...s, user: a.user };
    case "voice": return { ...s, voice: a.voice };
    case "logout": return { ...s, loggingOut: a.pending };
    case "notice": return { ...s, notice: { text: a.text, kind: a.kind } };
    case "closed": return { ...s, ready: false, processing: false, submitting: false, notice: null };
    case "list": return { ...s, dialogs: a.dialogs, history: "loaded" };
    case "history": return { ...s, history: a.value };
    case "library": return { ...s, library: { status: a.status, stories: a.stories ?? s.library.stories } };
    case "story-deleting": return { ...s, deletingStoryId: a.id };
    case "story-deleted": return {
      ...s, deletingStoryId: null,
      library: { ...s.library, stories: s.library.stories.filter(item => item.latest.storyId !== a.id) },
    };
    case "story-pin-updated": return {
      ...s,
      library: {
        ...s.library,
        stories: s.library.stories.map(item => item.latest.storyId === a.storyId
          ? { ...item, pinnedVersionId: a.pinned?.versionId ?? null, pinned: a.pinned, pinnedAt: a.pinnedAt }
          : item),
      },
    };
    case "news": return { ...s, news: a.news };
    case "deleting": return { ...s, deletingId: a.id };
    case "removed": return { ...s, deletingId: null, dialogs: s.dialogs.filter(d => d.dialogId !== a.id) };
    case "switch": return { ...s, switching: a.pending };
    case "hydrate": return { ...s, hydrating: a.pending };
    case "remote-run": return { ...s, processing: a.active };
    case "snapshot": return {
      ...s, transcriptLoaded: true, title: a.title ?? "Новая история", messages: a.messages, greeting: a.messages.length === 0,
    };
    case "story": return {
      ...s, transcriptLoaded: a.id !== null, dialogId: a.id, title: a.title ?? "Новая история", messages: a.messages,
      greeting: a.messages.length === 0, scrollSignal: 0, hydrating: false, ready: false, processing: false, submitting: false,
    };
    case "connected": return { ...s, dialogId: a.id, switching: false, notice: null };
    case "ready": return { ...s, ready: true, notice: null };
    case "disconnected": return { ...s, ready: false, notice: { text: "Соединение прервалось. Пробуем снова…", kind: "info" } };
    case "submitting": return { ...s, submitting: true, notice: null };
    case "rejected": return { ...s, submitting: false, notice: { text: "Не удалось отправить сообщение. Попробуйте ещё раз", kind: "error" } };
    case "accepted": return {
      ...s, submitting: false, processing: true, greeting: false,
      scrollSignal: s.scrollSignal + 1,
      messages: [...s.messages, { role: "user", content: a.text, complete: true }],
      notice: s.ready ? null : s.notice,
    };
    case "answer-start": return { ...s, processing: true, greeting: false, messages: answer(s.messages, m => m) };
    case "delta": return { ...s, processing: true, greeting: false, messages: answer(s.messages, m => ({ ...m, content: m.content + a.text })) };
    case "answer-end": {
      if (a.artifact && a.id !== undefined && s.messages.some(message => message.id === a.id)) {
        return { ...s, processing: false };
      }
      const last = s.messages.at(-1);
      const messages = a.artifact || (last?.role === "assistant" && !last.complete && !last.error)
        ? answer(s.messages, m => ({
          ...m, complete: true, id: a.id, content: a.text ?? m.content,
          ...(a.artifact ? { artifact: a.artifact } : {}),
        })) : s.messages;
      return { ...s, processing: false, messages };
    }
    case "answer-error": return { ...s, processing: false, greeting: false,
      messages: answer(s.messages, m => ({ ...m, error: true, content: (m.content ? m.content + "\n" : "") + "Ошибка ответа" })),
      notice: { text: a.text, kind: "error" } };
  }
}
