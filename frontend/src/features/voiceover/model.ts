import { readVoice, saveVoice } from "./options";
import { invalidateCachedStoryVersion } from "../../shared/lib/user-cache";
import type { AgentApi, StoryRef } from "../../entities/dialog";
import { createStore } from "../../shared/lib/store";

interface VoiceState {
  voice: string;
  generated: Record<string, Blob>;
  generating: boolean;
  downloading: boolean;
  notice: string;
}

type Action =
  | { type: "select"; voice: string }
  | { type: "generate" | "download" | "downloaded" }
  | { type: "ready"; voice: string; blob: Blob }
  | { type: "generationFailed" | "downloadFailed"; notice: string };

function reduce(state: VoiceState, action: Action): VoiceState {
  switch (action.type) {
    case "select": return { ...state, voice: action.voice, generating: false, downloading: false, notice: "" };
    case "generate": return { ...state, generating: true, notice: "Готовим озвучку…" };
    case "ready": return { ...state, generating: false, generated: { ...state.generated, [action.voice]: action.blob }, notice: "" };
    case "generationFailed": return { ...state, generating: false, notice: action.notice };
    case "download": return { ...state, downloading: true, notice: "Скачиваем…" };
    case "downloaded": return { ...state, downloading: false, notice: state.generating ? "Готовим озвучку…" : "" };
    case "downloadFailed": return { ...state, downloading: false, notice: action.notice };
  }
}

export type VoiceRequests = Pick<AgentApi, "startAudio" | "getAudio" | "downloadAudio">;

export function createVoiceRequests(
  api: AgentApi,
  withSession: <T>(operation: () => Promise<T>) => Promise<T>,
  ownerId: () => string | undefined,
): VoiceRequests {
  return {
    startAudio: (story, voice) => {
      // Synthesis can finish after the reader closes. Refresh availability on reopen.
      const owner = ownerId();
      if (owner) invalidateCachedStoryVersion(owner, story);
      return withSession(() => api.startAudio(story, voice));
    },
    getAudio: (story, voice) => withSession(() => api.getAudio(story, voice)),
    downloadAudio: (story, voice) => withSession(() => api.downloadAudio(story, voice)),
  };
}

function errorMessage(error: unknown, fallback: string) {
  return error !== null && typeof error === "object" && "code" in error && error.code === "audio_unavailable"
    ? "Озвучка недоступна" : fallback;
}

export function createVoiceover(story: StoryRef, api: VoiceRequests) {
  const store = createStore<VoiceState, Action>({ voice: readVoice(), generated: {}, generating: false, downloading: false, notice: "" }, reduce);
  let disposed = false;
  let revision = 0;
  let timer: number | undefined;

  function select(voice: string) {
    if (disposed || voice === store.getState().voice) return;
    revision++;
    window.clearTimeout(timer);
    saveVoice(voice);
    store.dispatch({ type: "select", voice });
  }

  function poll(voice: string) {
    timer = window.setTimeout(() => void load(voice), 1000);
  }

  async function load(voice: string) {
    const current = revision;
    try {
      const result = await api.getAudio(story, voice);
      if (disposed || current !== revision) return;
      if (result.status === "pending") poll(voice);
      else store.dispatch({ type: "ready", voice, blob: result.blob });
    } catch (error) {
      if (!disposed && current === revision) store.dispatch({ type: "generationFailed", notice: errorMessage(error, "Не удалось озвучить") });
    }
  }

  async function generate(voice: string) {
    if (disposed || store.getState().generating) return;
    store.dispatch({ type: "generate" });
    const current = revision;
    try {
      const status = await api.startAudio(story, voice);
      if (disposed || current !== revision) return;
      if (status === "ready") await load(voice);
      else poll(voice);
    } catch (error) {
      if (!disposed && current === revision) store.dispatch({ type: "generationFailed", notice: errorMessage(error, "Не удалось озвучить") });
    }
  }

  async function download(voice: string, save: (blob: Blob) => boolean) {
    const state = store.getState();
    if (disposed || state.downloading) return;
    store.dispatch({ type: "download" });
    const current = revision;
    try {
      const blob = state.generated[voice] ?? await api.downloadAudio(story, voice);
      if (disposed || current !== revision) return;
      store.dispatch(save(blob) ? { type: "downloaded" } : { type: "downloadFailed", notice: "Скачивание недоступно" });
    } catch (error) {
      if (!disposed && current === revision) store.dispatch({ type: "downloadFailed", notice: errorMessage(error, "Не удалось скачать") });
    }
  }

  return {
    subscribe: store.subscribe, select, generate, download,
    dispose() {
      disposed = true;
      window.clearTimeout(timer);
    },
  };
}
