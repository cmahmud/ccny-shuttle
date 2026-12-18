import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { evaluateFeed } from "../compact-core-v10.js";
import {
  POLL_MS,
  STALE_POLL_MS,
  nextPollDelayMs
} from "../compact-v22.js";

const read = (name) => readFileSync(new URL("../" + name, import.meta.url), "utf8");

// Build a minimal DOM + browser harness in Node so we can exercise the real
// compact-v22.js polling runtime (setTimeout chain and visibilitychange) inside
// `node --test` without extra packages.
function createFakeElement(tag, id = "") {
  const listeners = new Map();
  const attrs = new Map();
  const classes = new Set();
  const children = [];
  const el = {
    tagName: tag.toUpperCase(),
    id,
    className: "",
    textContent: "",
    hidden: false,
    disabled: false,
    href: "",
    title: "",
    dataset: {},
    children,
    classList: {
      toggle(name, force) {
        const add = force === undefined ? !classes.has(name) : Boolean(force);
        if (add) classes.add(name);
        else classes.delete(name);
        return add;
      },
      contains(name) { return classes.has(name); }
    },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatchEvent(event) {
      const list = listeners.get(event.type) || [];
      for (const fn of [...list]) fn(event);
    },
    append(...nodes) { children.push(...nodes); },
    appendChild(node) { children.push(node); return node; },
    replaceChildren(...nodes) { children.length = 0; children.push(...nodes); },
    focus() {},
    scrollIntoView() {}
  };
  return el;
}

function makeFreshPayload(nowMs) {
  return {
    source: "student_public",
    transportState: "healthy",
    sourceState: "live",
    generatedAt: new Date(nowMs - 2000).toISOString(),
    vehicles: [{
      vehicleId: "bus-42",
      busName: "42",
      locationKind: "third_party_observed",
      freshness: "fresh",
      latitude: 40.8195,
      longitude: -73.9498,
      observedAt: new Date(nowMs - 5000).toISOString(),
      reportedStatus: "moving",
      reportedDirection: "NB",
      headingDegrees: 25
    }]
  };
}

function makeStalePayload(nowMs) {
  return {
    source: "student_public",
    transportState: "healthy",
    sourceState: "stale",
    generatedAt: new Date(nowMs - 2000).toISOString(),
    vehicles: [{
      vehicleId: "bus-42",
      busName: "42",
      locationKind: "third_party_observed",
      freshness: "stale",
      latitude: 40.8195,
      longitude: -73.9498,
      observedAt: new Date(nowMs - 20 * 60 * 1000).toISOString()
    }]
  };
}

async function bootAppWithMocks({ fetchImpl }) {
  const ids = [
    "top-status", "top-status-label", "live-line", "live-message",
    "service-advisory", "service-advisory-title", "service-advisory-detail", "service-advisory-link",
    "stop-tabs", "map-card", "map", "map-buses", "map-buses-count",
    "map-history", "map-history-count", "map-reset", "map-update", "map-route-source",
    "stop-panel", "stop-name", "stop-location", "stop-warning", "stop-directions",
    "eta-status", "eta-hero", "eta-value", "eta-description",
    "arrival-panel", "arrival-rows", "arrival-more", "arrival-provenance",
    "vehicle-list"
  ];
  const elements = new Map(ids.map((id) => [id, createFakeElement("div", id)]));
  const stopTabs = ["125", "135", "marshak", "145", "nac"].map((stop) => {
    const tab = createFakeElement("button", "tab-" + stop);
    tab.dataset.stop = stop;
    elements.set(tab.id, tab);
    return tab;
  });
  const docListeners = new Map();
  const winListeners = new Map();
  const storage = new Map();
  const timers = new Map();
  let nextTimerId = 1;
  let hidden = false;

  const fakeDocument = {
    get hidden() { return hidden; },
    getElementById(id) { return elements.get(id) || null; },
    querySelectorAll(sel) {
      if (sel === "[data-stop]") return stopTabs;
      return [];
    },
    createElement(tag) { return createFakeElement(tag); },
    addEventListener(type, fn) {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(fn);
    },
    dispatchEvent(event) {
      for (const fn of [...(docListeners.get(event.type) || [])]) fn(event);
    }
  };

  const fakeWindow = {
    L: null,
    isSecureContext: false,
    matchMedia() { return { matches: true }; },
    addEventListener(type, fn) {
      if (!winListeners.has(type)) winListeners.set(type, []);
      winListeners.get(type).push(fn);
    }
  };

  const saved = {
    document: globalThis.document,
    window: globalThis.window,
    navigator: Object.getOwnPropertyDescriptor(globalThis, "navigator"),
    sessionStorage: globalThis.sessionStorage,
    fetch: globalThis.fetch,
    setTimeout: globalThis.setTimeout,
    clearTimeout: globalThis.clearTimeout
  };

  globalThis.document = fakeDocument;
  globalThis.window = fakeWindow;
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { onLine: true }
  });
  globalThis.sessionStorage = {
    getItem(k) { return storage.has(k) ? storage.get(k) : null; },
    setItem(k, v) { storage.set(k, String(v)); },
    removeItem(k) { storage.delete(k); }
  };
  globalThis.fetch = fetchImpl;
  globalThis.setTimeout = (fn, delay) => {
    const id = nextTimerId++;
    timers.set(id, { id, fn, delay });
    return id;
  };
  globalThis.clearTimeout = (id) => {
    timers.delete(id);
  };

  const cacheBust = `?test=${Date.now()}-${Math.random().toString(36).slice(2)}`;
  await import("../compact-v22.js" + cacheBust);
  // Flush microtasks from the initial poll().
  await Promise.resolve();
  await Promise.resolve();

  return {
    elements,
    timers,
    setHidden(value) {
      hidden = value;
      fakeDocument.dispatchEvent({ type: "visibilitychange" });
    },
    cleanup() {
      globalThis.document = saved.document;
      globalThis.window = saved.window;
      if (saved.navigator) Object.defineProperty(globalThis, "navigator", saved.navigator);
      globalThis.sessionStorage = saved.sessionStorage;
      globalThis.fetch = saved.fetch;
      globalThis.setTimeout = saved.setTimeout;
      globalThis.clearTimeout = saved.clearTimeout;
    }
  };
}

test("compact-v22.js uses setTimeout chain rather than setInterval", () => {
  const js = read("compact-v22.js");
  assert.doesNotMatch(js, /\bsetInterval\s*\(/);
  assert.match(js, /scheduleNextPoll/);
});

test("nextPollDelayMs reuses evaluateFeed freshness: 5s live, 30s stale or error", () => {
  const now = Date.parse("2026-11-18T15:00:00Z"); // Wed 10:00 AM ET
  const fresh = evaluateFeed(makeFreshPayload(now), now);
  assert.equal(fresh.state, "live");
  assert.equal(nextPollDelayMs(fresh, false), POLL_MS);
  assert.equal(POLL_MS, 5000);

  const stale = evaluateFeed(makeStalePayload(now), now);
  assert.notEqual(stale.state, "live");
  assert.equal(nextPollDelayMs(stale, false), STALE_POLL_MS);
  assert.equal(STALE_POLL_MS, 30000);

  const offline = evaluateFeed(null, now);
  assert.equal(nextPollDelayMs(offline, false), STALE_POLL_MS);
  assert.equal(nextPollDelayMs(fresh, true), STALE_POLL_MS);
});

test("poll delay switches between 5s (fresh) and 30s (stale/error) and polls immediately on visible", async () => {
  let mode = "fresh";
  let fetchCount = 0;
  const env = await bootAppWithMocks({
    fetchImpl: async () => {
      fetchCount += 1;
      const now = Date.now();
      if (mode === "error") throw new Error("network down");
      const payload = mode === "fresh" ? makeFreshPayload(now) : makeStalePayload(now);
      return { ok: true, json: async () => payload };
    }
  });
  try {
    // 1. Fresh response -> 5000 ms timer.
    assert.equal(fetchCount, 1);
    let scheduled = [...env.timers.values()];
    assert.equal(scheduled.length, 1);
    assert.equal(scheduled[0].delay, 5000);

    // 2. Next poll returns stale -> 30000 ms timer.
    mode = "stale";
    const t1 = scheduled[0];
    env.timers.delete(t1.id);
    t1.fn();
    await Promise.resolve();
    await Promise.resolve();
    assert.equal(fetchCount, 2);
    scheduled = [...env.timers.values()];
    assert.equal(scheduled.length, 1);
    assert.equal(scheduled[0].delay, 30000);

    // 3. Next poll throws -> 30000 ms timer.
    mode = "error";
    const t2 = scheduled[0];
    env.timers.delete(t2.id);
    t2.fn();
    await Promise.resolve();
    await Promise.resolve();
    assert.equal(fetchCount, 3);
    scheduled = [...env.timers.values()];
    assert.equal(scheduled.length, 1);
    assert.equal(scheduled[0].delay, 30000);

    // 4. Tab becomes hidden -> pending timer cleared, no background fetches.
    env.setHidden(true);
    assert.equal(env.timers.size, 0);

    // 5. Tab becomes visible again with fresh GPS -> immediate poll + 5000 ms next timer.
    mode = "fresh";
    env.setHidden(false);
    await Promise.resolve();
    await Promise.resolve();
    assert.equal(fetchCount, 4);
    scheduled = [...env.timers.values()];
    assert.equal(scheduled.length, 1);
    assert.equal(scheduled[0].delay, 5000);
  } finally {
    env.cleanup();
  }
});
