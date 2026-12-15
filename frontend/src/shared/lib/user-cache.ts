import type { DialogMessage, DialogSummary, StoryRef, StorySummary, StoryVersion } from "../../entities/dialog";

const PREFIX = "smeshariki.cache.v1.";
const OWNER_KEY = `${PREFIX}owner`;
const MAX_TRANSCRIPTS = 12;
const MAX_VERSIONS = 20;

interface CachedTranscript {
  title: string | null;
  messages: DialogMessage[];
}

function readJson<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

function writeJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota or private browsing errors.
  }
}

function removeKey(key: string): void {
  try {
    localStorage.removeItem(key);
  } catch {
    // Ignore storage errors.
  }
}

export function clearUserCache(): void {
  try {
    const keys: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key?.startsWith(PREFIX)) keys.push(key);
    }
    for (const key of keys) localStorage.removeItem(key);
  } catch {
    // Ignore storage errors.
  }
}

export function ensureCacheOwner(userId: string): void {
  try {
    const current = localStorage.getItem(OWNER_KEY);
    if (current && current !== userId) clearUserCache();
    localStorage.setItem(OWNER_KEY, userId);
  } catch {
    // Ignore storage errors.
  }
}

function dialogsKey(userId: string) {
  return `${PREFIX}dialogs.${userId}`;
}

function storiesKey(userId: string) {
  return `${PREFIX}stories.${userId}`;
}

function shelfKey(userId: string) {
  return `${PREFIX}shelf.${userId}`;
}

function transcriptIndexKey(userId: string) {
  return `${PREFIX}transcripts.${userId}`;
}

function transcriptKey(userId: string, dialogId: string) {
  return `${PREFIX}transcript.${userId}.${dialogId}`;
}

function versionIndexKey(userId: string) {
  return `${PREFIX}versions.${userId}`;
}

function versionKey(userId: string, storyId: string, versionId: string) {
  return `${PREFIX}version.${userId}.${storyId}.${versionId}`;
}

function touchLru(indexKey: string, itemKey: string, limit: number): void {
  const existing = readJson<unknown>(indexKey);
  const list = Array.isArray(existing)
    ? existing.filter((value): value is string => typeof value === "string" && value !== itemKey)
    : [];
  const next = [itemKey, ...list];
  while (next.length > limit) {
    const evicted = next.pop();
    if (evicted) removeKey(evicted);
  }
  writeJson(indexKey, next);
}

function isStoryRef(value: unknown): value is StoryRef {
  return !!value && typeof value === "object"
    && typeof (value as StoryRef).storyId === "string"
    && typeof (value as StoryRef).versionId === "string"
    && typeof (value as StoryRef).number === "number"
    && typeof (value as StoryRef).title === "string";
}

function isStorySummary(value: unknown): value is StorySummary {
  return !!value && typeof value === "object"
    && isStoryRef((value as StorySummary).latest)
    && typeof (value as StorySummary).updatedAt === "string";
}

export function readCachedDialogs(userId: string): DialogSummary[] | null {
  const data = readJson<unknown>(dialogsKey(userId));
  if (!Array.isArray(data)) return null;
  return data.every(item => item && typeof item === "object" && typeof (item as DialogSummary).dialogId === "string")
    ? (data as DialogSummary[])
    : null;
}

export function writeCachedDialogs(userId: string, dialogs: DialogSummary[]): void {
  writeJson(dialogsKey(userId), dialogs);
}

export function readCachedTranscript(userId: string, dialogId: string): CachedTranscript | null {
  const data = readJson<unknown>(transcriptKey(userId, dialogId));
  if (!data || typeof data !== "object" || !Array.isArray((data as CachedTranscript).messages)) {
    return null;
  }
  return data as CachedTranscript;
}

export function writeCachedTranscript(userId: string, dialogId: string, data: CachedTranscript): void {
  const key = transcriptKey(userId, dialogId);
  writeJson(key, data);
  touchLru(transcriptIndexKey(userId), key, MAX_TRANSCRIPTS);
}

export function removeCachedTranscript(userId: string, dialogId: string): void {
  const key = transcriptKey(userId, dialogId);
  removeKey(key);
  const existing = readJson<unknown>(transcriptIndexKey(userId));
  if (Array.isArray(existing)) {
    writeJson(
      transcriptIndexKey(userId),
      existing.filter((value): value is string => typeof value === "string" && value !== key),
    );
  }
}

export function readCachedStories(userId: string): StorySummary[] | null {
  const data = readJson<unknown>(storiesKey(userId));
  return Array.isArray(data) && data.every(isStorySummary) ? (data as StorySummary[]) : null;
}

export function writeCachedStories(userId: string, stories: StorySummary[]): void {
  writeJson(storiesKey(userId), stories);
}

export function readCachedShelf(userId: string): StorySummary[] | null {
  const data = readJson<unknown>(shelfKey(userId));
  return Array.isArray(data) && data.every(isStorySummary) ? (data as StorySummary[]) : null;
}

export function writeCachedShelf(userId: string, stories: StorySummary[]): void {
  writeJson(shelfKey(userId), stories);
}

export function readCachedStoryVersion(userId: string, storyId: string, versionId: string): StoryVersion | null {
  const data = readJson<unknown>(versionKey(userId, storyId, versionId));
  if (!data || typeof data !== "object" || typeof (data as StoryVersion).text !== "string") {
    return null;
  }
  return data as StoryVersion;
}

export function invalidateCachedStoryVersion(userId: string, story: Pick<StoryRef, "storyId" | "versionId">): void {
  removeKey(versionKey(userId, story.storyId, story.versionId));
}

export function writeCachedStoryVersion(userId: string, version: StoryVersion): void {
  const key = versionKey(userId, version.storyId, version.versionId);
  writeJson(key, version);
  touchLru(versionIndexKey(userId), key, MAX_VERSIONS);
}

export function updateCachedStoryPin(
  userId: string,
  storyId: string,
  pinned: StoryRef | null,
  pinnedAt: string | null,
): void {
  const pinnedVersionId = pinned?.versionId ?? null;
  const stories = readCachedStories(userId);
  if (stories) {
    writeCachedStories(
      userId,
      stories.map(item => (item.latest.storyId === storyId
        ? { ...item, pinnedVersionId, pinned, pinnedAt }
        : item)),
    );
  }
  const shelf = readCachedShelf(userId);
  if (shelf) {
    if (pinnedVersionId === null) {
      writeCachedShelf(userId, shelf.filter(item => item.latest.storyId !== storyId));
    } else {
      const existing = shelf.find(item => item.latest.storyId === storyId);
      if (existing) {
        const updated = { ...existing, pinnedVersionId, pinned, pinnedAt };
        writeCachedShelf(userId, [updated, ...shelf.filter(item => item.latest.storyId !== storyId)]);
      }
    }
  }
  const versions = readJson<unknown>(versionIndexKey(userId));
  if (Array.isArray(versions)) {
    const prefix = `${PREFIX}version.${userId}.${storyId}.`;
    for (const key of versions) {
      if (typeof key === "string" && key.startsWith(prefix)) {
        const cached = readJson<StoryVersion>(key);
        if (cached) writeJson(key, { ...cached, pinnedVersionId });
      }
    }
  }
}

export function removeCachedStoryVersions(userId: string, storyId: string): void {
  const stories = readCachedStories(userId);
  if (stories) {
    writeCachedStories(userId, stories.filter(item => item.latest.storyId !== storyId));
  }
  const shelf = readCachedShelf(userId);
  if (shelf) {
    writeCachedShelf(userId, shelf.filter(item => item.latest.storyId !== storyId));
  }
  const versions = readJson<unknown>(versionIndexKey(userId));
  if (Array.isArray(versions)) {
    const prefix = `${PREFIX}version.${userId}.${storyId}.`;
    const kept: string[] = [];
    for (const key of versions) {
      if (typeof key === "string") {
        if (key.startsWith(prefix)) removeKey(key);
        else kept.push(key);
      }
    }
    writeJson(versionIndexKey(userId), kept);
  }
}
