import type { StoryRef } from "../../entities/dialog";

export interface ChatMessage {
  role: "assistant" | "user";
  content: string;
  complete: boolean;
  error?: boolean;
  id?: number;
  feedback?: number | null;
  report?: "reviewed" | "sent" | null;
  artifact?: StoryRef;
}

export interface MessageActions {
  rate(id: number, score: number | null): Promise<void>;
  report(id: number, reason: string, comment: string): Promise<void>;
  notify(text: string, kind?: "info" | "error"): void;
}
