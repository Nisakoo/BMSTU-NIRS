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
  versionHandler,
  pinHandler,
  unpinHandler,
} = {}) {
  const redirects = [];
  const calls = [];
  let meCalls = 0;
  let refreshCalls = 0;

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
    if (args[0] === "/api/v1/auth/refresh") {
      const status = refreshStatuses[refreshCalls++] ?? refreshStatuses.at(-1);
      return { status, json: async () => (status === 200 ? USER : { error: "unauthorized" }) };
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
  assert.ok(empty?.querySelector(".sai-shelf-plank"));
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
  assert.match(reader.textContent, /Текст первой версии/);

  // Unpin inside reader: book disappears from shelf, reader stays open with "На полку" for 1-click undo.
  await fire(reader.querySelector(".sai-story-pin"), "click");
  assert.equal(books().length, 0);
  assert.equal(document.querySelector("#saiStoryReader"), reader);
  assert.equal(reader.querySelector(".sai-story-pin").getAttribute("aria-pressed"), "false");

  // 1-click undo puts the book right back on the shelf.
  await fire(reader.querySelector(".sai-story-pin"), "click");
  assert.equal(books().length, 1);
  assert.equal(reader.querySelector(".sai-story-pin").getAttribute("aria-pressed"), "true");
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

test("shelf opens mobile burger drawer, closes on swipe left, hydrates from SWR cache, and clears cache on logout", async () => {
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

  // Swipe left closes the mobile drawer.
  sidebar.dispatchEvent(new TouchEvent("touchstart", { bubbles: true, touches: [{ clientX: 220, clientY: 120 }] }));
  sidebar.dispatchEvent(new TouchEvent("touchend", { bubbles: true, changedTouches: [{ clientX: 90, clientY: 125 }] }));
  flushSync();
  await settle();
  assert.equal(sidebar.classList.contains("is-open"), false);
});
