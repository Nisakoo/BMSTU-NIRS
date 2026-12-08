import type { StorySummary } from "../../../entities/dialog";
import type { User } from "../../../entities/session";

export interface ShelfState {
  user: User | null;
  loggingOut: boolean;
  status: "loading" | "loaded" | "failed";
  stories: StorySummary[];
  unpinningId: string | null;
  notice: { text: string; kind: "info" | "error" } | null;
}

export const initialShelfState: ShelfState = {
  user: null,
  loggingOut: false,
  status: "loading",
  stories: [],
  unpinningId: null,
  notice: null,
};

type Action =
  | { type: "session"; user: User }
  | { type: "logout"; pending: boolean }
  | { type: "notice"; text: string; kind: "info" | "error" }
  | { type: "loading" }
  | { type: "loaded"; stories: StorySummary[] }
  | { type: "failed" }
  | { type: "unpinning"; id: string | null }
  | { type: "unpinned"; id: string };

export function reduceShelf(s: ShelfState, a: Action): ShelfState {
  switch (a.type) {
    case "session": return { ...s, user: a.user };
    case "logout": return { ...s, loggingOut: a.pending };
    case "notice": return { ...s, notice: { text: a.text, kind: a.kind } };
    case "loading": return { ...s, status: "loading", notice: null };
    case "loaded": return { ...s, status: "loaded", stories: a.stories };
    case "failed": return { ...s, status: "failed" };
    case "unpinning": return { ...s, unpinningId: a.id };
    case "unpinned": return {
      ...s,
      unpinningId: null,
      stories: s.stories.filter(item => item.latest.storyId !== a.id),
    };
  }
}
