// @vitest-environment jsdom
import assert from "node:assert/strict";
import { afterEach, test, vi } from "vitest";
import { flushSync, mount, unmount } from "svelte";
import { ShelfPage, createShelf } from "../src/pages/shelf";
import { AgentApi } from "../src/entities/dialog";
import { AuthApi } from "../src/entities/session";

let mounted;
afterEach(async () => {
  if (mounted) await unmount(mounted);
  mounted = undefined;
  localStorage.clear();
  sessionStorage.clear();
  document.body.replaceChildren();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function settle() {
  for (let i = 0; i < 6; i += 1) await new Promise(resolve => setImmediate(resolve));
}

async function fire(target, type) {
  if (type === "click") target.click();
  else target.dispatchEvent(new Event(type, { bubbles: true, cancelable: true }));
  flushSync();
  await settle();
}

const USER = { id: "user-1", login: "krosh", role: "user" };

function setupShelf({
  meStatuses = [200],
  refreshStatuses = [401],
  shelfHandler,
  historyHandler,
  deleteDialogHandler,
  versionHandler,
  pinHandler,
  unpinHandler,
} = {}) {
  const redirects = [];
  const calls = [];
  let meCalls = 0;
  let refreshCalls = 0;

  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
  vi.stubGlobal("HTMLDialogElement", window.HTMLDialogElement);
  Object.defineProperty(HTMLDialogElement.prototype, "show", {
    configurable: true, writable: true, value() { this.open = true; },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
    configurable: true, writable: true, value() { this.open = true; },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", {
    configurable: true, writable: true, value() { this.open = false; },
  });
  vi.stubGlobal("EventSource", class {});
  vi.stubGlobal("fetch", async (...args) => {
    calls.push([args[1]?.method ?? "GET", args[0]]);
    if (args[0] === "/api/v1/users/me") {
      const status = meStatuses[meCalls++] ?? meStatuses.at(-1);
      return { status, json: async () => (status === 200 ? USER : { error: "unauthorized" }) };
    }
    if (args[0] === "/api/v1/auth/logout") return { status: 204 };
    if (args[0] === "/api/v1/auth/refresh") {
      const status = refreshStatuses[refreshCalls++] ?? refreshStatuses.at(-1);
      return { status, json: async () => (status === 200 ? USER : { error: "unauthorized" }) };
    }
    if (args[0] === "/api/v1/dialogs") {
      return historyHandler ? historyHandler() : { status: 200, json: async () => ({ dialogs: [] }) };
    }
    if (args[0].startsWith("/api/v1/dialogs/") && args[1]?.method === "DELETE") {
      return deleteDialogHandler ? deleteDialogHandler(args[0]) : { status: 204 };
    }
    if (args[0] === "/api/v1/stories?pinned=true") {
      return shelfHandler ? shelfHandler() : { status: 200, json: async () => [] };
    }
    if (args[0].endsWith("/pin")) {
      if (args[1]?.method === "PUT") return pinHandler ? pinHandler(args[0]) : { status: 204 };
      if (args[1]?.method === "DELETE") return unpinHandler ? unpinHandler(args[0]) : { status: 204 };
    }
    if (args[0].startsWith("/api/v1/stories/")) {
      return versionHandler ? versionHandler(args[0]) : { status: 404 };
    }
    return { status: 404 };
  });

  const model = createShelf(new AgentApi(), new AuthApi(), url => redirects.push(url));
  mounted = mount(ShelfPage, { target: document.body, props: { model } });
  flushSync();
  return { redirects, calls };
}

const firstDialog = "aaaa0000-bbbb-4444-aaaa-0123456789ab";
const secondDialog = "cccc0000-dddd-4444-bbbb-0123456789ab";
const selectedKey = "smeshariki.dialog.user-1";
const dialogs = [
  { dialog_id: firstDialog, title: "Лунная ночь", updated_at: "2026-12-10T12:00:00Z" },
  { dialog_id: secondDialog, title: null, updated_at: "2026-12-09T12:00:00Z" },
];
const historyResponse = () => ({ status: 200, json: async () => ({ dialogs }) });
const historyItems = () => [...document.querySelectorAll("#saiHistory .sai-history-item")];

test("shelf shares history with chat, highlights the tab selection and opens the requested conversation", async () => {
  sessionStorage.setItem(selectedKey, secondDialog);
  const ui = setupShelf({ historyHandler: historyResponse });
  await settle();
  assert.deepEqual(historyItems().map(el => el.textContent), ["Лунная ночь", "Без названия"]);
  assert.equal(historyItems()[1].getAttribute("aria-current"), "true");
  assert.equal(document.querySelector("#saiRecent").hidden, false);
  await fire(document.querySelector(".sai-history-title button"), "click");
  assert.equal(document.querySelector("#saiRecent").hidden, true);
  await fire(document.querySelector(".sai-history-title button"), "click");
  await fire(document.querySelector(".sai-skip"), "click");
  assert.equal(document.activeElement, document.querySelector(".sai-shelf-empty a"));
  await fire(historyItems()[0], "click");
  assert.deepEqual(ui.redirects, ["/"]);
  assert.equal(sessionStorage.getItem(selectedKey), firstDialog);
  assert.deepEqual(ui.calls.filter(([, path]) => path.includes("/dialogs")), [["GET", "/api/v1/dialogs"]]);
});

test("starting a new story from the shelf clears only this user's tab selection and leaves creation to chat", async () => {
  sessionStorage.setItem(selectedKey, firstDialog);
  sessionStorage.setItem("smeshariki.dialog.previous", secondDialog);
  const ui = setupShelf({ historyHandler: historyResponse });
  await settle();
  await fire(document.querySelector("#saiNewStory"), "click");
  assert.deepEqual(ui.redirects, ["/"]);
  assert.equal(sessionStorage.getItem(selectedKey), null);
  assert.equal(sessionStorage.getItem("smeshariki.dialog.previous"), secondDialog);
  assert.equal(ui.calls.some(([method]) => method === "POST"), false);
});

test("a failed history request on the shelf is retried independently of books and a failed deletion can be retried", async () => {
  let lists = 0;
  let deletes = 0;
  sessionStorage.setItem(selectedKey, firstDialog);
  const ui = setupShelf({
    historyHandler: () => ++lists === 1 ? { status: 503 } : historyResponse(),
    deleteDialogHandler: () => ++deletes === 1 ? { status: 503 } : { status: 404 },
  });
  await settle();
  assert.equal(document.querySelector("#saiHistoryRetry").hidden, false);
  assert.ok(document.querySelector(".sai-shelf-empty"));
  await fire(document.querySelector("#saiHistoryRetry"), "click");
  assert.equal(historyItems().length, 2);
  const removeFirst = async () => {
    await fire(document.querySelector(".sai-history-delete"), "click");
    await fire(document.querySelector(".sai-history-confirm-delete"), "click");
  };
  await removeFirst();
  assert.equal(historyItems().length, 2);
  assert.match(document.querySelector(".sai-notice").textContent, /Не удалось удалить историю/);
  assert.equal(sessionStorage.getItem(selectedKey), firstDialog);
  await removeFirst();
  assert.equal(historyItems().length, 1);
  assert.equal(document.activeElement, historyItems()[0]);
  assert.equal(document.querySelector(".sai-notice").textContent, "");
  assert.equal(sessionStorage.getItem(selectedKey), null);
  assert.equal(ui.calls.filter(([, path]) => path.startsWith("/api/v1/stories")).length, 1);
  assert.deepEqual(ui.redirects, []);
});

test("deleting a cached conversation on the shelf wins over a late history response", async () => {
  localStorage.setItem("smeshariki.cache.v1.owner", USER.id);
  const cacheKey = "smeshariki.cache.v1.dialogs.user-1";
  const transcript = "smeshariki.cache.v1.transcript.user-1." + firstDialog;
  localStorage.setItem(cacheKey, JSON.stringify([{ dialogId: firstDialog, title: "Первая история" }]));
  localStorage.setItem(transcript, JSON.stringify({ title: null, messages: [] }));
  let resolveList;
  const pending = new Promise(resolve => { resolveList = resolve; });
  const ui = setupShelf({ historyHandler: () => pending });
  await settle();
  assert.equal(historyItems().length, 1);
  await fire(document.querySelector(".sai-history-delete"), "click");
  await fire(document.querySelector(".sai-history-confirm-delete"), "click");
  resolveList(historyResponse());
  await settle();
  assert.equal(historyItems().length, 0);
  assert.equal(document.activeElement, document.querySelector("#saiNewStory"));
  assert.deepEqual(JSON.parse(localStorage.getItem(cacheKey)), []);
  assert.equal(localStorage.getItem(transcript), null);
  assert.ok(ui.calls.some(([method, url]) => method === "DELETE" && url === "/api/v1/dialogs/" + firstDialog));
});

test("an unavailable session can be retried from history without accessing either list before sign-in", async () => {
  const ui = setupShelf({ meStatuses: [503, 200], historyHandler: historyResponse });
  await settle();
  assert.deepEqual(ui.calls, [["GET", "/api/v1/users/me"]]);
  assert.equal(document.querySelector("#saiHistoryRetry").hidden, false);
  await fire(document.querySelector("#saiHistoryRetry"), "click");
  assert.equal(historyItems().length, 2);
  assert.ok(document.querySelector(".sai-shelf-empty"));
  assert.deepEqual(ui.redirects, []);
});

test("a history response arriving after a shelf logout cannot repopulate the user cache", async () => {
  let resolveList;
  const pending = new Promise(resolve => { resolveList = resolve; });
  sessionStorage.setItem(selectedKey, firstDialog);
  const ui = setupShelf({ historyHandler: () => pending });
  await settle();
  await fire(document.querySelector("#saiAccountTrigger"), "click");
  await fire(document.querySelector("#saiLogout"), "click");
  resolveList(historyResponse());
  await settle();
  assert.deepEqual(ui.redirects, ["/login/"]);
  assert.equal(localStorage.getItem("smeshariki.cache.v1.dialogs.user-1"), null);
  assert.equal(sessionStorage.getItem(selectedKey), null);
  assert.equal(historyItems().length, 0);
});

test("shelf redirects anonymous users to login and retries on 401 refresh", async () => {
  const anon = setupShelf({ meStatuses: [401], refreshStatuses: [401] });
  await settle();
  assert.deepEqual(anon.redirects, ["/login/"]);

  await unmount(mounted);
  mounted = undefined;
  document.body.replaceChildren();

  let shelfTries = 0;
  const refreshed = setupShelf({
    meStatuses: [200, 401],
    refreshStatuses: [200],
    shelfHandler: () => {
      shelfTries += 1;
      return shelfTries === 1
        ? { status: 401 }
        : { status: 200, json: async () => [] };
    },
  });
  await settle();
  assert.deepEqual(refreshed.redirects, []);
  assert.equal(shelfTries, 2);
  const empty = document.querySelector(".sai-shelf-empty");
  assert.match(empty.textContent, /На полку/);
  assert.match(empty.textContent, /Полка пока пуста/);
  assert.equal(empty.querySelector("a")?.getAttribute("href"), "/?view=stories");
  assert.equal(empty.querySelector("a")?.textContent, "К сказкам");
});

test("shelf renders standing books on wooden planks, opens reader, and unpins from book or reader", async () => {
  const v1 = { story_id: "story-1", version_id: "v-1", number: 1, title: "Старое название" };
  const v2 = { story_id: "story-1", version_id: "v-2", number: 2, title: "Новое название" };
  const other = { story_id: "story-2", version_id: "v-9", number: 1, title: "Пирог для Лосяша" };

  let items = [
    {
      latest: v2,
      updated_at: "2026-12-08T12:00:00Z",
      pinned_version_id: "v-1",
      pinned: v1,
      pinned_at: "2026-12-08T11:30:00Z",
    },
    {
      latest: other,
      updated_at: "2026-12-08T10:00:00Z",
      pinned_version_id: "v-9",
      pinned: other,
      pinned_at: "2026-12-08T10:00:00Z",
    },
  ];

  const ui = setupShelf({
    shelfHandler: () => ({ status: 200, json: async () => items }),
    versionHandler: () => ({
      status: 200,
      json: async () => ({
        ...v1,
        format: "markdown",
        text: "Текст первой версии",
        audio_voices: ["aidar"],
        pinned_version_id: items.find(i => i.latest.story_id === "story-1")?.pinned_version_id ?? null,
      }),
    }),
    pinHandler: () => {
      const restored = {
        latest: v2,
        updated_at: "2026-12-08T12:00:00Z",
        pinned_version_id: "v-1",
        pinned: v1,
        pinned_at: "2026-12-08T13:00:00Z",
      };
      items = items.some(item => item.latest.story_id === "story-1")
        ? items.map(item => item.latest.story_id === "story-1" ? restored : item)
        : [restored, ...items];
      return { status: 204 };
    },
    unpinHandler: path => {
      const id = path.split("/")[4];
      items = items.filter(item => item.latest.story_id !== id);
      return { status: 204 };
    },
  });
  await settle();

  const books = () => [...document.querySelectorAll(".sai-book")];
  assert.equal(document.querySelectorAll(".sai-shelf-row").length, 1);
  assert.equal(document.querySelectorAll(".sai-shelf-plank").length, 1);
  assert.equal(books().length, 2);
  assert.equal(books()[0].textContent.trim(), "Старое название");
  assert.equal(document.querySelector("#saiShelfNav")?.getAttribute("aria-current"), "page");
  assert.ok(document.querySelector("#saiShelf .sai-shelf-scene img"));

  // Quick unpin from second book removes only the pin, not the story.
  await fire(document.querySelectorAll(".sai-book-unpin")[1], "click");
  assert.equal(books().length, 1);
  assert.ok(ui.calls.some(([method, url]) => method === "DELETE" && url === "/api/v1/stories/story-2/pin"));
  assert.equal(ui.calls.some(([method, url]) => method === "DELETE" && url === "/api/v1/stories/story-2"), false);

  // Open pinned v1 in StoryReader.
  await fire(books()[0], "click");
  const reader = document.querySelector("#saiStoryReader");
  assert.equal(reader.open, true);
  assert.equal(reader.getAttribute("aria-modal"), "true");
  await fire(reader.querySelector('[aria-label="Увеличить шрифт"]'), "click");
  assert.equal(reader.querySelector(".sai-story-size").textContent, "22");
  await fire(reader.querySelector(".sai-story-size"), "click");
  assert.match(reader.textContent, /Текст первой версии/);
  assert.equal(reader.querySelector("audio").getAttribute("src"), "/api/v1/stories/story-1/versions/v-1/audio?voice=aidar");

  // Unpin inside reader: book disappears from shelf, reader stays open with "На полку" for 1-click undo.
  await fire(reader.querySelector(".sai-story-pin"), "click");
  assert.equal(books().length, 0);
  assert.equal(document.querySelector("#saiStoryReader"), reader);
  assert.equal(reader.querySelector(".sai-story-pin").getAttribute("aria-pressed"), "false");

  // 1-click undo puts the book right back on the shelf.
  await fire(reader.querySelector(".sai-story-pin"), "click");
  assert.equal(books().length, 1);
  assert.equal(reader.querySelector(".sai-story-pin").getAttribute("aria-pressed"), "true");

  // The original opener was removed. Focus the replacement, then the empty shelf link.
  await fire(reader.querySelector(".sai-story-close"), "click");
  assert.equal(document.activeElement, books()[0]);
  await fire(books()[0], "click");
  await fire(document.querySelector(".sai-story-pin"), "click");
  await fire(document.querySelector(".sai-story-close"), "click");
  assert.equal(document.activeElement, document.querySelector("#saiShelf .sai-library-action"));
});

test("shelf shows error state and allows retry", async () => {
  let attempt = 0;
  setupShelf({
    shelfHandler: () => ++attempt === 1 ? { status: 503 } : { status: 200, json: async () => [] },
  });
  await settle();
  assert.match(document.querySelector("#saiShelf [role=alert]").textContent, /Не удалось/);
  await fire(document.querySelector("#saiShelf button.sai-library-action"), "click");
  assert.equal(attempt, 2);
  assert.match(document.querySelector("#saiShelf").textContent, /Полка пока пуста/);
});

test("shelf restores cached books and dismisses the mobile menu on a swipe but not a pinch", async () => {
  vi.stubGlobal("matchMedia", query => ({
    matches: query === "(width < 821px)",
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  const cachedBook = { storyId: "s-cached", versionId: "v-cached", number: 1, title: "Кэшированная сказка" };
  localStorage.setItem("smeshariki.cache.v1.owner", "user-1");
  localStorage.setItem("smeshariki.cache.v1.shelf.user-1", JSON.stringify([{
    latest: cachedBook,
    updatedAt: "2026-12-08T10:00:00Z",
    pinnedVersionId: "v-cached",
    pinned: cachedBook,
    pinnedAt: "2026-12-08T10:00:00Z",
  }]));

  let resolveFetch;
  const pendingFetch = new Promise(resolve => { resolveFetch = resolve; });
  setupShelf({
    shelfHandler: () => pendingFetch,
  });
  await settle();
  // Hydrated immediately from SWR cache before network resolves.
  assert.equal(document.querySelectorAll(".sai-book").length, 1);
  assert.equal(document.querySelector(".sai-book").textContent.trim(), "Кэшированная сказка");

  resolveFetch({ status: 200, json: async () => [] });
  await settle();
  assert.equal(document.querySelectorAll(".sai-book").length, 0);

  const burger = document.querySelector("#saiMenuButton");
  const sidebar = document.querySelector("#saiSidebar");
  assert.equal(burger.getAttribute("aria-expanded"), "false");
  await fire(burger, "click");
  assert.equal(sidebar.classList.contains("is-open"), true);
  assert.equal(burger.getAttribute("aria-expanded"), "true");

  // A pinch can start with one finger moving left. It must not dismiss the menu.
  const firstTouch = { clientX: 220, clientY: 120 };
  const otherTouch = { clientX: 260, clientY: 100 };
  sidebar.dispatchEvent(new TouchEvent("touchstart", { bubbles: true, touches: [firstTouch] }));
  sidebar.dispatchEvent(new TouchEvent("touchstart", { bubbles: true, touches: [firstTouch, otherTouch] }));
  sidebar.dispatchEvent(new TouchEvent("touchend", { bubbles: true, touches: [otherTouch], changedTouches: [{ clientX: 90, clientY: 120 }] }));
  sidebar.dispatchEvent(new TouchEvent("touchend", { bubbles: true, changedTouches: [otherTouch] }));
  flushSync();
  await settle();
  assert.equal(burger.getAttribute("aria-expanded"), "true");

  // Swipe left closes the mobile drawer.
  sidebar.dispatchEvent(new TouchEvent("touchstart", { bubbles: true, touches: [{ clientX: 220, clientY: 120 }] }));
  sidebar.dispatchEvent(new TouchEvent("touchend", { bubbles: true, changedTouches: [{ clientX: 90, clientY: 125 }] }));
  flushSync();
  await settle();
  assert.equal(sidebar.classList.contains("is-open"), false);
});
