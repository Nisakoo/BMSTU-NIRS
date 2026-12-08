// @vitest-environment jsdom
import assert from "node:assert/strict";
import { afterEach, test } from "vitest";
import {
  clearUserCache,
  ensureCacheOwner,
  readCachedDialogs,
  readCachedShelf,
  readCachedStories,
  readCachedStoryVersion,
  readCachedTranscript,
  removeCachedStoryVersions,
  removeCachedTranscript,
  updateCachedStoryPin,
  writeCachedDialogs,
  writeCachedShelf,
  writeCachedStories,
  writeCachedStoryVersion,
  writeCachedTranscript,
} from "../src/shared/lib/user-cache";

afterEach(() => {
  localStorage.clear();
});

test("isolates cache by user owner and clears on switch or explicit clear", () => {
  ensureCacheOwner("user-1");
  writeCachedDialogs("user-1", [{ dialogId: "d-1", title: "История", updatedAt: "2026-12-08T10:00:00Z" }]);
  assert.equal(readCachedDialogs("user-1")?.length, 1);

  ensureCacheOwner("user-2");
  assert.equal(readCachedDialogs("user-1"), null);

  writeCachedDialogs("user-2", [{ dialogId: "d-2", title: "Другая", updatedAt: "2026-12-08T11:00:00Z" }]);
  clearUserCache();
  assert.equal(readCachedDialogs("user-2"), null);
});

test("enforces LRU caps for transcripts and story versions", () => {
  ensureCacheOwner("user-1");
  for (let i = 1; i <= 14; i++) {
    writeCachedTranscript("user-1", `d-${i}`, { title: `D${i}`, messages: [] });
  }
  assert.equal(readCachedTranscript("user-1", "d-1"), null);
  assert.equal(readCachedTranscript("user-1", "d-2"), null);
  assert.equal(readCachedTranscript("user-1", "d-14")?.title, "D14");

  removeCachedTranscript("user-1", "d-14");
  assert.equal(readCachedTranscript("user-1", "d-14"), null);

  for (let i = 1; i <= 22; i++) {
    writeCachedStoryVersion("user-1", {
      storyId: "s-1",
      versionId: `v-${i}`,
      number: i,
      title: `V${i}`,
      text: `Text ${i}`,
      format: "markdown",
      pinnedVersionId: null,
    });
  }
  assert.equal(readCachedStoryVersion("user-1", "s-1", "v-1"), null);
  assert.equal(readCachedStoryVersion("user-1", "s-1", "v-2"), null);
  assert.equal(readCachedStoryVersion("user-1", "s-1", "v-22")?.title, "V22");
});

test("synchronizes pin updates and story deletion across cached lists and versions", () => {
  ensureCacheOwner("user-1");
  const ref = { storyId: "s-1", versionId: "v-1", number: 1, title: "Сказка" };
  const summary = {
    latest: ref,
    updatedAt: "2026-12-08T10:00:00Z",
    pinnedVersionId: null,
    pinned: null,
    pinnedAt: null,
  };
  writeCachedStories("user-1", [summary]);
  writeCachedShelf("user-1", []);
  writeCachedStoryVersion("user-1", {
    ...ref,
    text: "Текст",
    format: "plain_text",
    pinnedVersionId: null,
  });

  updateCachedStoryPin("user-1", "s-1", ref, "2026-12-08T12:00:00Z");
  assert.equal(readCachedStories("user-1")?.[0].pinnedVersionId, "v-1");
  assert.equal(readCachedStoryVersion("user-1", "s-1", "v-1")?.pinnedVersionId, "v-1");

  writeCachedShelf("user-1", [{ ...summary, pinnedVersionId: "v-1", pinned: ref, pinnedAt: "2026-12-08T12:00:00Z" }]);
  updateCachedStoryPin("user-1", "s-1", null, null);
  assert.equal(readCachedShelf("user-1")?.length, 0);
  assert.equal(readCachedStories("user-1")?.[0].pinnedVersionId, null);

  removeCachedStoryVersions("user-1", "s-1");
  assert.equal(readCachedStoryVersion("user-1", "s-1", "v-1"), null);
  assert.equal(readCachedStories("user-1")?.length, 0);
});
