import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { describe, expect, it, vi } from "vitest";

const origin = "https://smeshariki.flamimi.ru";
const source = readFileSync(new URL("../src/app/pwa/service-worker.js", import.meta.url), "utf8");
const offlinePage = readFileSync(new URL("../src/app/pwa/offline.html", import.meta.url), "utf8");

function prepareWorker() {
  const fetch = vi.fn();
  const listeners = new Map();
  runInNewContext(source, {
    fetch,
    offlinePage,
    Response,
    URL,
    self: {
      location: { origin },
      addEventListener: (type, listener) => listeners.set(type, listener),
    },
  });
  return {
    fetch,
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

  it.each([
    ["/api", {}],
    ["/api/v1/users/me", {}],
    ["/api/v1/dialogs/one/events", { mode: "cors" }],
    ["/assets/main.js", { mode: "cors" }],
    ["/login/", { method: "POST" }],
    ["https://example.test/", {}],
  ])("leaves %s to the browser", (url, options) => {
    const worker = prepareWorker();

    expect(worker.request(url, options)).toBeUndefined();
    expect(worker.fetch).not.toHaveBeenCalled();
  });
});
