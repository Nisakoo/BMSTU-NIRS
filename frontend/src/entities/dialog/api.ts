import type { DialogSummary, DialogMessage, DialogEventType, DialogRun, DialogRunStatus, ReportNewsItem, StoryRef, StorySummary, StoryVersion } from "./model";

const EVENT_SOURCE_CLOSED = 2;

const EVENT_TYPES: DialogEventType[] = [
  "ready",
  "message_start",
  "message_delta",
  "message_end",
  "message_error",
  "resync",
];

function isRunStatus(value: unknown): value is DialogRunStatus {
  return value === "queued" || value === "running" || value === "completed"
    || value === "failed" || value === "interrupted";
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isScore(value: unknown): value is number {
  return isInteger(value) && value >= 1 && value <= 5;
}

function isTitle(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function isReport(value: unknown): value is DialogMessage["report"] | undefined {
  return value === undefined || value === null || value === "sent" || value === "reviewed";
}

function isVoiceList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(voice => typeof voice === "string");
}

export function readStoryRef(value: unknown): StoryRef | undefined {
  if (!isObject(value) || typeof value.story_id !== "string" || !value.story_id
    || typeof value.version_id !== "string" || !value.version_id
    || !isInteger(value.number) || value.number < 1 || typeof value.title !== "string" || !value.title.trim()) {
    return undefined;
  }
  return { storyId: value.story_id, versionId: value.version_id, number: value.number, title: value.title };
}

export function audioUrl(dialogId: string, messageId: number | string, voice: string | null = null) {
  const base = `/api/v1/dialogs/${encodeURIComponent(dialogId)}/messages/${encodeURIComponent(messageId)}/audio`;
  return voice === null ? base : `${base}?voice=${encodeURIComponent(voice)}`;
}

export class AgentApiError extends Error {
  readonly code: string;

  constructor(code: string) {
    super(code);
    this.name = "AgentApiError";
    this.code = code;
  }
}

export class AgentApi {
  private readonly fetchImpl: typeof fetch;
  private readonly EventSourceImpl: typeof EventSource;

  constructor({
    fetchImpl = globalThis.fetch,
    EventSourceImpl = globalThis.EventSource,
  } = {}) {
    if (typeof fetchImpl !== "function") {
      throw new TypeError("fetchImpl must be a function");
    }
    if (typeof EventSourceImpl !== "function") {
      throw new TypeError("EventSourceImpl must be a constructor");
    }
    this.fetchImpl = fetchImpl.bind(globalThis);
    this.EventSourceImpl = EventSourceImpl;
  }

  async createDialog(): Promise<string> {
    let response;
    try {
      response = await this.fetchImpl("/api/v1/dialogs", { method: "POST" });
    } catch {
      throw new AgentApiError("create_failed");
    }
    if (response.status === 401) {
      throw new AgentApiError("unauthorized");
    }
    if (response.status !== 201) {
      throw new AgentApiError("create_failed");
    }

    let body: unknown;
    try {
      body = await response.json();
    } catch {
      throw new AgentApiError("invalid_dialog");
    }
    if (!isObject(body) || typeof body.dialog_id !== "string" || !body.dialog_id) {
      throw new AgentApiError("invalid_dialog");
    }
    return body.dialog_id;
  }

  async submitMessage(dialogId: string, request: string, { readingMinutes = null, runId }: {
    readingMinutes?: number | null;
    runId?: string;
  } = {}): Promise<string | null> {
    const body = readingMinutes === null
      ? { request }
      : { request, reading_minutes: readingMinutes };
    let response;
    try {
      response = await this.fetchImpl(
        `/api/v1/dialogs/${encodeURIComponent(dialogId)}/messages`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json", ...(runId ? { "X-Run-ID": runId } : {}) },
          body: JSON.stringify(body),
        },
      );
    } catch {
      throw new AgentApiError("submit_failed");
    }
    if (response.status === 401) {
      throw new AgentApiError("unauthorized");
    }
    if (response.status !== 202) {
      throw new AgentApiError("submit_failed");
    }
    return response.headers?.get("X-Run-ID") ?? null;
  }

  async getRun(dialogId: string, runId: string): Promise<DialogRun> {
    const body = await this.#readJson(
      `/api/v1/dialogs/${encodeURIComponent(dialogId)}/runs/${encodeURIComponent(runId)}`,
      { notFound: true },
    );
    if (!isObject(body) || body.run_id !== runId || !isRunStatus(body.status)) {
      throw new AgentApiError("invalid_response");
    }
    const messageId = body.message_id;
    if ((messageId !== null && !isInteger(messageId)) || (body.status === "completed") !== (messageId !== null)) {
      throw new AgentApiError("invalid_response");
    }
    return { runId, status: body.status, messageId };
  }

  async listDialogs(): Promise<DialogSummary[]> {
    const body = await this.#readJson("/api/v1/dialogs", { notFound: false });
    if (!isObject(body) || !Array.isArray(body.dialogs)) throw new AgentApiError("invalid_response");
    return body.dialogs.map((item: unknown) => {
      if (!isObject(item) || typeof item.dialog_id !== "string" || !item.dialog_id
        || !isTitle(item.title) || typeof item.updated_at !== "string") {
        throw new AgentApiError("invalid_response");
      }
      return { dialogId: item.dialog_id, title: item.title, updatedAt: item.updated_at };
    });
  }

  async getMessages(dialogId: string): Promise<{ title: string | null; messages: DialogMessage[] }> {
    const body = await this.#readJson(
      `/api/v1/dialogs/${encodeURIComponent(dialogId)}/messages`,
      { notFound: true },
    );
    if (!isObject(body) || !isTitle(body.title) || !Array.isArray(body.messages)) {
      throw new AgentApiError("invalid_response");
    }
    return {
      title: body.title,
      messages: body.messages.map((item: unknown) => {
        if (!isObject(item) || !isInteger(item.id) || (item.role !== "user" && item.role !== "assistant")
          || typeof item.content !== "string"
          || !(item.feedback === null || isScore(item.feedback))
          || !(item.reported === undefined || typeof item.reported === "boolean")
          || !isReport(item.report)
          || !(item.audio_voices === undefined || isVoiceList(item.audio_voices))) {
          throw new AgentApiError("invalid_response");
        }
        const artifact = item.role === "assistant" ? readStoryRef(item.artifact) : undefined;
        return {
          id: item.id,
          role: item.role,
          content: item.content,
          feedback: item.feedback,
          report: item.report ?? (item.reported === true ? "sent" : null),
          audioVoices: item.audio_voices ?? [],
          ...(artifact ? { artifact } : {}),
        };
      }),
    };
  }

  async listStories({ pinned = false }: { pinned?: boolean } = {}): Promise<StorySummary[]> {
    const body = await this.#readJson(pinned ? "/api/v1/stories?pinned=true" : "/api/v1/stories", { notFound: false });
    if (!Array.isArray(body)) throw new AgentApiError("invalid_response");
    return body.map((item: unknown) => {
      if (!isObject(item) || typeof item.updated_at !== "string") {
        throw new AgentApiError("invalid_response");
      }
      const latest = readStoryRef(item.latest);
      if (!latest) throw new AgentApiError("invalid_response");
      if (item.pinned_version_id !== null && typeof item.pinned_version_id !== "string") {
        throw new AgentApiError("invalid_response");
      }
      let pinnedRef: StoryRef | null = null;
      if (item.pinned !== null && item.pinned !== undefined) {
        const parsed = readStoryRef(item.pinned);
        if (!parsed) throw new AgentApiError("invalid_response");
        pinnedRef = parsed;
      }
      if (item.pinned_at !== undefined && item.pinned_at !== null && typeof item.pinned_at !== "string") {
        throw new AgentApiError("invalid_response");
      }
      return {
        latest,
        updatedAt: item.updated_at,
        pinnedVersionId: item.pinned_version_id,
        pinned: pinnedRef,
        pinnedAt: item.pinned_at ?? null,
      };
    });
  }

  async getStoryVersions(storyId: string): Promise<StoryRef[]> {
    const body = await this.#readJson(
      `/api/v1/stories/${encodeURIComponent(storyId)}/versions`,
      { notFound: true },
    );
    if (!Array.isArray(body)) throw new AgentApiError("invalid_response");
    return body.map((item: unknown) => {
      const ref = readStoryRef(item);
      if (!ref) throw new AgentApiError("invalid_response");
      return ref;
    });
  }

  async getStoryVersion(storyId: string, versionId: string): Promise<StoryVersion> {
    const body = await this.#readJson(
      `/api/v1/stories/${encodeURIComponent(storyId)}/versions/${encodeURIComponent(versionId)}`,
      { notFound: true },
    );
    const ref = readStoryRef(body);
    if (!isObject(body) || !ref || ref.storyId !== storyId || ref.versionId !== versionId
      || typeof body.text !== "string" || (body.format !== "plain_text" && body.format !== "markdown")
      || (body.pinned_version_id !== undefined && body.pinned_version_id !== null && typeof body.pinned_version_id !== "string")) {
      throw new AgentApiError("invalid_response");
    }
    return { ...ref, text: body.text, format: body.format, pinnedVersionId: body.pinned_version_id ?? null };
  }

  async pinStoryVersion(storyId: string, versionId: string) {
    await this.#sendNoContent(
      `/api/v1/stories/${encodeURIComponent(storyId)}/versions/${encodeURIComponent(versionId)}/pin`,
      "PUT",
      "pin_failed",
    );
  }

  async unpinStory(storyId: string) {
    await this.#sendNoContent(
      `/api/v1/stories/${encodeURIComponent(storyId)}/pin`,
      "DELETE",
      "unpin_failed",
    );
  }

  async deleteStory(storyId: string) {
    await this.#sendNoContent(
      `/api/v1/stories/${encodeURIComponent(storyId)}`,
      "DELETE",
      "delete_failed",
    );
  }

  async deleteDialog(dialogId: string) {
    await this.#sendNoContent(
      `/api/v1/dialogs/${encodeURIComponent(dialogId)}`,
      "DELETE",
      "delete_failed",
    );
  }

  async #sendNoContent(url: string, method: string, errorCode: string) {
    let response;
    try {
      response = await this.fetchImpl(url, { method });
    } catch {
      throw new AgentApiError(errorCode);
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (response.status === 404) throw new AgentApiError("not_found");
    if (response.status !== 204) throw new AgentApiError(errorCode);
  }

  async setFeedback(dialogId: string, messageId: number, score: number) {
    await this.#sendFeedback(dialogId, messageId, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ score }),
    });
  }

  async clearFeedback(dialogId: string, messageId: number) {
    await this.#sendFeedback(dialogId, messageId, { method: "DELETE" });
  }

  async getReportNews(): Promise<ReportNewsItem[]> {
    const body = await this.#readJson("/api/v1/reports/news", { notFound: false });
    if (!isObject(body) || !Array.isArray(body.news)) throw new AgentApiError("invalid_response");
    return body.news.map((item: unknown) => {
      if (!isObject(item) || !isInteger(item.report_id)
        || !(item.dialog_id === null || typeof item.dialog_id === "string")
        || !isTitle(item.dialog_title)) {
        throw new AgentApiError("invalid_response");
      }
      return { reportId: item.report_id, dialogId: item.dialog_id, dialogTitle: item.dialog_title };
    });
  }

  async startAudio(dialogId: string, messageId: number | string, voice: string | null = null) {
    const init = voice === null
      ? { method: "POST" }
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ voice }),
        };
    let response;
    try {
      response = await this.fetchImpl(audioUrl(dialogId, messageId), init);
    } catch {
      throw new AgentApiError("audio_failed");
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (response.status === 404) throw new AgentApiError("not_found");
    if (response.status === 422) throw new AgentApiError("invalid_voice");
    if (response.status === 503) throw new AgentApiError("audio_unavailable");
    if (response.status !== 200 && response.status !== 202) {
      throw new AgentApiError("audio_failed");
    }
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      throw new AgentApiError("invalid_response");
    }
    if (!isObject(body) || (body.status !== "pending" && body.status !== "ready")) {
      throw new AgentApiError("invalid_response");
    }
    return body.status;
  }

  async getAudio(dialogId: string, messageId: number | string, voice: string | null = null): Promise<{ status: "pending" } | { status: "ready"; blob: Blob }> {
    let response;
    try {
      response = await this.fetchImpl(audioUrl(dialogId, messageId, voice));
    } catch {
      throw new AgentApiError("audio_failed");
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (response.status === 404) throw new AgentApiError("not_found");
    if (response.status === 422) throw new AgentApiError("invalid_voice");
    if (response.status === 503) throw new AgentApiError("audio_unavailable");
    if (response.status === 202) return { status: "pending" };
    if (response.status !== 200 || typeof response.blob !== "function") {
      throw new AgentApiError("audio_failed");
    }
    try {
      return { status: "ready", blob: await response.blob() };
    } catch {
      throw new AgentApiError("invalid_response");
    }
  }

  async downloadAudio(dialogId: string, messageId: number | string, voice: string | null = null) {
    const url = audioUrl(dialogId, messageId, voice);
    const separator = voice === null ? "?" : "&";
    let response;
    try {
      response = await this.fetchImpl(`${url}${separator}download=1`);
    } catch {
      throw new AgentApiError("audio_failed");
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (response.status === 404) throw new AgentApiError("not_found");
    if (response.status === 422) throw new AgentApiError("invalid_voice");
    if (response.status === 503) throw new AgentApiError("audio_unavailable");
    if (response.status !== 200 || typeof response.blob !== "function") {
      throw new AgentApiError("audio_failed");
    }
    try {
      return await response.blob();
    } catch {
      throw new AgentApiError("invalid_response");
    }
  }

  async markReportNewsSeen(reportIds: number[]) {
    let response;
    try {
      response = await this.fetchImpl("/api/v1/reports/news/seen", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ report_ids: reportIds }),
      });
    } catch {
      throw new AgentApiError("news_failed");
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (response.status !== 204) throw new AgentApiError("news_failed");
  }

  // An answer reported before (409) is just as reported: the first report stays.
  async reportMessage(dialogId: string, messageId: number, reason: string, comment: string) {
    const body = comment ? { reason, comment } : { reason };
    let response;
    try {
      response = await this.fetchImpl(
        `/api/v1/dialogs/${encodeURIComponent(dialogId)}/messages/${encodeURIComponent(messageId)}/report`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      );
    } catch {
      throw new AgentApiError("report_failed");
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (response.status === 404) throw new AgentApiError("not_found");
    if (response.status !== 201 && response.status !== 409) throw new AgentApiError("report_failed");
  }

  async #sendFeedback(dialogId: string, messageId: number, init: RequestInit) {
    let response;
    try {
      response = await this.fetchImpl(
        `/api/v1/dialogs/${encodeURIComponent(dialogId)}/messages/${encodeURIComponent(messageId)}/feedback`,
        init,
      );
    } catch {
      throw new AgentApiError("feedback_failed");
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (response.status === 404) throw new AgentApiError("not_found");
    if (response.status !== 204) throw new AgentApiError("feedback_failed");
  }

  async #readJson(url: string, { notFound }: { notFound: boolean }): Promise<unknown> {
    let response;
    try {
      response = await this.fetchImpl(url);
    } catch {
      throw new AgentApiError("load_failed");
    }
    if (response.status === 401) throw new AgentApiError("unauthorized");
    if (notFound && response.status === 404) throw new AgentApiError("not_found");
    if (response.status !== 200) throw new AgentApiError("load_failed");
    try {
      return await response.json();
    } catch {
      throw new AgentApiError("invalid_response");
    }
  }

  connectEvents(
    dialogId: string,
    { after, onEvent, onInvalidEvent, onConnectionError }: {
      after?: string;
      onEvent?: (type: DialogEventType, data: unknown, eventId?: string) => void;
      onInvalidEvent?: (type: DialogEventType) => void;
      onConnectionError?: () => void;
    } = {},
  ) {
    const url = `/api/v1/dialogs/${encodeURIComponent(dialogId)}/events`;
    const source = new this.EventSourceImpl(after ? `${url}?after=${encodeURIComponent(after)}` : url);

    for (const type of EVENT_TYPES) {
      source.addEventListener(type, (event: MessageEvent<string>) => {
        let data;
        try {
          data = JSON.parse(event.data);
        } catch {
          onInvalidEvent?.(type);
          return;
        }
        onEvent?.(type, data, event.lastEventId || undefined);
      });
    }
    source.onerror = () => onConnectionError?.();

    return {
      close() {
        source.close();
      },
      // A closed source will not reconnect by itself, e.g. after a 401.
      isClosed() {
        return source.readyState === EVENT_SOURCE_CLOSED;
      },
    };
  }
}
