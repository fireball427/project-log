// Runs the script of page.html as it is, against just enough of a DOM to draw the side panel.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const PAGE = readFileSync(new URL("../src/project_log/page.html", import.meta.url), "utf8");
const SCRIPT = PAGE.split("<script>")[1].split("</script>")[0];

class Element {
  constructor(tag) {
    Object.assign(this, { tag, children: [], attributes: {}, listeners: {}, className: "" });
    this.style = { setProperty() {} };
    this.classList = { toggle() {} };
  }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  addEventListener(type, listener) { this.listeners[type] = listener; }
  get textContent() { return this.children.map(child => child.textContent ?? child).join(""); }
  set textContent(text) { this.children = [text]; }
  contains() { return false; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  getContext() { return {}; }
  *all() {
    yield this;
    for (const child of this.children) if (child instanceof Element) yield* child.all();
  }
}

// One load of the page. `stored` is the browser's storage, which outlives a load.
function open(data, stored) {
  const ids = {};
  const byId = id => (ids[id] ??= new Element("div"));
  runInNewContext(SCRIPT.replace("/*DATA*/null", () => JSON.stringify(data)), {
    document: {
      getElementById: byId,
      createElement: tag => new Element(tag),
      createElementNS: (_, tag) => new Element(tag),
      querySelectorAll: () => [],
      body: new Element("body"),
    },
    localStorage: {
      getItem: key => stored.get(key) ?? null,
      setItem: (key, value) => stored.set(key, value),
    },
    addEventListener() {},
    innerWidth: 1200,
    innerHeight: 800,
    devicePixelRatio: 1,
  });
  const panel = () => [...byId("panel").all()];
  const texts = matches => panel().filter(matches).map(node => node.textContent);
  return {
    // The lines under "Loose ends" and the picks under "Start here", without their buttons.
    items: () => texts(node => node.className === "item").map(text => text.replace(/(Hide|Show again)$/, "")),
    summary: () => texts(node => node.tag === "summary"),
    click(label) {
      const button = panel().find(node => node.attributes["aria-label"] === label);
      assert.ok(button, `no button "${label}"`);
      button.listeners.click({});
    },
  };
}

function data(nextKey = "next|1") {
  const branch = (name, commits) => ({
    key: `branch|${name}`, repo: "shop", name, day: "2026-12-20", touched: "2026-12-20",
    commits, unpushed: 0, includes: [],
  });
  const pick = name => ({ key: `branch|${name}`, project: "shop", text: name, note: "waiting", day: "" });
  const project = {
    id: "shop", name: "shop", first: "2026-12-20", last: "2026-12-20", latest: "", quiet: false,
    days: {}, branches: [], unpushed: [], dirty: [], noRemote: [], cleanup: [], open: null,
    next: { day: "2026-12-20", items: [{ key: nextKey, text: "add a basket" }] },
  };
  project.branches.push(branch("big", 9), branch("small", 2));
  return {
    today: "2026-12-25", builtAt: "09:00", days: 90, quietAfter: 14, problems: [],
    projects: [project],
    start: { Protect: [], Finish: [pick("big"), pick("small")], Continue: [] },
  };
}

test("a hidden loose end goes, is counted, and comes back with Show again", () => {
  const stored = new Map();
  const page = open(data(), stored);
  assert.ok(page.items().includes("add a basket"));
  page.click("Hide next");
  assert.ok(!page.items().includes("add a basket"));
  assert.ok(page.summary().includes("1 hidden item"));
  // The browser remembers it for the next load.
  const again = open(data(), stored);
  assert.ok(!again.items().includes("add a basket"));
  again.click("Show shop: add a basket again");
  assert.ok(again.items().includes("add a basket"));
  assert.ok(!again.summary().includes("1 hidden item"));
});

test("a hidden item returns when its key changes", () => {
  const stored = new Map();
  open(data(), stored).click("Hide next");
  assert.ok(!open(data(), stored).items().includes("add a basket"));
  const changed = open(data("next|2"), stored);
  assert.ok(changed.items().includes("add a basket"));
  assert.ok(!changed.summary().includes("1 hidden item"));
});

test("hiding a suggestion moves its slot on to the next one", () => {
  const page = open(data(), new Map());
  const suggested = () => page.items().filter(item => item.endsWith("waiting"));
  assert.deepEqual(suggested(), ["big waiting"]);
  page.click("Hide the Finish suggestion");
  assert.deepEqual(suggested(), ["small waiting"]);
});
