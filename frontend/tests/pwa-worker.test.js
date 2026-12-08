import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { describe, expect, it, vi } from "vitest";

const origin = "https://smeshariki.flamimi.ru";
const source = readFileSync(new URL("../src/app/pwa/service-worker.js", import.meta.url), "utf8");
const offlinePage = readFileSync(new URL("../src/app/pwa/offline.html", import.meta.url), "utf8");

function prepareWorker({ cacheName = "smeshariki-static-abc123", withCaches = true } = {}) {
  const fetch = vi.fn();
  const listeners = new Map();
  const store = new Map();
  const caches = withCaches
    ? {
        keys: vi.fn(async () => Array.from(store.keys())),
        delete: vi.fn(async (key) => store.delete(key)),
        open: vi.fn(async (name) => {
          if (!store.has(name)) store.set(name, new Map());
          const entries = store.get(name);
          return {
            match: vi.fn(async (req) => entries.get(req.url)),
            put: vi.fn(async (req, res) => { entries.set(req.url, res); }),
          };
        }),
      }
    : undefined;
  const self = {
    location: { origin },
    clients: { claim: vi.fn(async () => {}) },
    addEventListener: (type, listener) => listeners.set(type, listener),
  };

  runInNewContext(source, {
    fetch,
    cacheName,
    offlinePage,
    caches,
    Response,
    URL,
    self,
  });

  return {
    fetch,
    caches,
    store,
    self,
    async activate() {
      let waitPromise;
      listeners.get("activate")({ waitUntil: (promise) => { waitPromise = promise; } });
      await waitPromise;
    },
    request(path, options = {}) {
      const request = { url: new URL(path, origin).href, mode: "navigate", method: "GET", ...options };
      const respondWith = vi.fn();
      listeners.get("fetch")({ request, respondWith });
      return respondWith.mock.calls[0]?.[0];
    },
  };
}

describe("PWA service worker", () => {
  it("serves the offline page when navigation cannot reach the server", async () => {
    const worker = prepareWorker();
    worker.fetch.mockRejectedValue(new TypeError("Offline"));

    const response = await worker.request("/login/");

    expect(response.status).toBe(503);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    expect(await response.text()).toContain("Проверьте ваше подключение к Интернету");
  });

  it.each([200, 404, 503])("passes through a server response with status %i", async (status) => {
    const worker = prepareWorker();
    const response = new Response("Online", { status });
    worker.fetch.mockResolvedValue(response);

    expect(await worker.request("/")).toBe(response);
  });

  it("caches static assets cache-first and cleans old static caches on activate", async () => {
    const worker = prepareWorker({ cacheName: "smeshariki-static-new" });
    worker.store.set("smeshariki-static-old", new Map());
    worker.store.set("unrelated-cache", new Map());

    await worker.activate();
    expect(worker.store.has("smeshariki-static-old")).toBe(false);
    expect(worker.store.has("unrelated-cache")).toBe(true);
    expect(worker.self.clients.claim).toHaveBeenCalled();

    const asset = new Response("console.log(1)", { status: 200 });
    worker.fetch.mockResolvedValue(asset);

    const first = await worker.request("/assets/main.js", { mode: "cors" });
    expect(first).toBe(asset);
    expect(worker.fetch).toHaveBeenCalledTimes(1);

    const second = await worker.request("/assets/main.js", { mode: "cors" });
    expect(await second.text()).toBe("console.log(1)");
    expect(worker.fetch).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["/api", {}],
    ["/api/v1/users/me", {}],
    ["/api/v1/dialogs/one/events", { mode: "cors" }],
    ["/login/", { method: "POST" }],
    ["https://example.test/", {}],
  ])("leaves %s to the browser", (url, options) => {
    const worker = prepareWorker();

    expect(worker.request(url, options)).toBeUndefined();
    expect(worker.fetch).not.toHaveBeenCalled();
  });
});
