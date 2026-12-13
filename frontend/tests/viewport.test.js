// @vitest-environment jsdom
import assert from "node:assert/strict";
import { afterEach, test, vi } from "vitest";
import { syncViewportHeight } from "../src/shared/lib/viewport";

const override = () => document.documentElement.style.getPropertyValue("--app-height");
let stop;
afterEach(() => {
  stop?.();
  vi.unstubAllGlobals();
});

function setup(scale = 1) {
  vi.stubGlobal("innerHeight", 900);
  const viewport = Object.assign(new EventTarget(), { scale, height: 900 / scale });
  vi.stubGlobal("visualViewport", viewport);
  stop = syncViewportHeight();
  return (height, scale, type = "resize") => {
    Object.assign(viewport, { height, scale });
    viewport.dispatchEvent(new Event(type));
  };
}

test("pinching and panning do not resize the workspace, even if mounted at a non-unit scale", () => {
  const change = setup(1.5);
  assert.equal(override(), "");
  change(900, 1);
  change(514, 1.75);
  change(514, 1.75, "scroll");
  assert.equal(override(), "");
  change(900, 1);
  assert.equal(override(), "");
});

test("the keyboard still resizes the workspace at normal zoom and teardown removes listeners", () => {
  const change = setup();
  change(542.6, 1);
  assert.equal(override(), "543px");
  change(300, 1.81);
  change(300, 1.81, "scroll");
  assert.equal(override(), "543px");
  change(900, 1);
  assert.equal(override(), "");
  change(510, 1, "scroll");
  assert.equal(override(), "510px");
  stop();
  change(456, 1);
  change(456, 1, "scroll");
  assert.equal(override(), "");
});
