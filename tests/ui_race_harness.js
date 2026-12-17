// Regression harness for UI races in static/index.html, run by
// tests/test_ui_races.py when Node.js is available. It loads the page's
// inline script with stubbed DOM/fetch and drives deferred responses:
//  A. a search response arriving after a project switch must be discarded
//  B. a search superseded by a newer search must be discarded
//  C. a search whose query changed in flight must be discarded
//  D. a failed episode delete must restore the canceled autosave
//  E. a successful delete still discards that episode's pending autosave
"use strict";
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync(process.argv[2], "utf8");
const script = html.match(/<script>([\s\S]*)<\/script>/)[1];

function makeEl() {
  return {
    value: "", textContent: "", className: "", title: "", style: {},
    children: [],
    classList: { toggle() {} },
    append(...c) { this.children.push(...c); },
    replaceChildren() { this.children = []; },
    addEventListener() {}, setAttribute() {}, click() {},
  };
}
const els = {};
const documentStub = {
  getElementById(id) { return (els[id] ||= makeEl()); },
  createElement() { return makeEl(); },
};

// Controllable fetch routing
let handler = null;
const calls = [];
async function fetchStub(path, opts = {}) {
  calls.push({ path, method: opts.method || "GET", body: opts.body });
  return handler(path, opts);
}
const ok = (data) => ({ ok: true, status: 200, json: async () => data, text: async () => "" });
const fail = (msg) => ({ ok: false, status: 500, json: async () => ({}), text: async () => JSON.stringify({ detail: msg }) });

const projects = [
  { id: 1, title: "P1", genre: "g", target_chars: 5500 },
  { id: 2, title: "P2", genre: "g", target_chars: 5500 },
];
const eps = {
  1: [{ id: 10, number: 1, title: "p1ep", content: "c1" }],
  2: [{ id: 20, number: 1, title: "p2ep", content: "c2" }],
};
function baseHandler(path, opts = {}) {
  if (path === "/api/projects") return ok(projects);
  let m = path.match(/^\/api\/projects\/(\d+)\/episodes$/);
  if (m) return ok(eps[m[1]]);
  if (/^\/api\/projects\/\d+\/lore$/.test(path)) return ok([]);
  if (path === "/api/analyze") return ok({ chars_with_spaces: 0, chars_without_spaces: 0, target_progress: 0, paragraphs: 0, dialogue_ratio: 0 });
  m = path.match(/^\/api\/episodes\/(\d+)$/);
  if (m && (!opts.method || opts.method === "GET")) return ok([...eps[1], ...eps[2]].find(e => e.id == m[1]));
  if (m && opts.method === "PUT") return ok({ id: Number(m[1]), number: 1, title: JSON.parse(opts.body).title, content: JSON.parse(opts.body).content });
  throw new Error("unrouted " + path + " " + (opts.method || "GET"));
}
handler = baseHandler;

const ctx = {
  document: documentStub, fetch: fetchStub, console, setTimeout, clearTimeout,
  localStorage: { getItem: () => null, setItem() {} },
  confirm: () => true, prompt: () => null, alert() {},
  window: { addEventListener() {}, open() {} },
};
ctx.globalThis = ctx;
vm.createContext(ctx);
const expose = `
;globalThis.__x = {
  get currentProjectId() { return currentProjectId; },
  get currentEpisodeId() { return currentEpisodeId; },
  get visibleEpisodes() { return visibleEpisodes; },
  get pendingSave() { return pendingSave; },
  selectProject, runEpisodeSearch, deleteEpisode, scheduleSave, flushSave,
};`;
vm.runInContext(script + expose, ctx);
const x = ctx.__x;
const tick = () => new Promise(r => setTimeout(r, 10));
let failures = 0;
function check(name, cond, extra = "") {
  console.log((cond ? "PASS " : "FAIL ") + name + (extra ? " " + extra : ""));
  if (!cond) failures++;
}
function deferred() { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; }

(async () => {
  for (let i = 0; i < 50 && x.currentEpisodeId !== 10; i++) await tick();
  check("init project1 ep10", x.currentProjectId === 1 && x.currentEpisodeId === 10);

  // A: stale search after project switch
  const dA = deferred();
  handler = (path, opts) => path.includes("/search") ? dA.promise.then(() => ok([{ id: 99, number: 9, title: "stale", content: "" }])) : baseHandler(path, opts);
  els.episodeSearch.value = "stale-query";
  const searchA = x.runEpisodeSearch();
  await x.selectProject(2);
  check("switched to project2", x.currentProjectId === 2 && x.visibleEpisodes.map(e => e.id).join() === "20");
  dA.resolve();
  await searchA; await tick();
  check("A stale search discarded after project switch", x.visibleEpisodes.map(e => e.id).join() === "20",
    "visible=" + x.visibleEpisodes.map(e => e.id).join());

  // B: superseded search (newer resolves first, older later)
  const d1 = deferred(), d2 = deferred();
  let searchCount = 0;
  handler = (path, opts) => {
    if (path.includes("/search")) {
      searchCount++;
      return searchCount === 1
        ? d1.promise.then(() => ok([{ id: 91, number: 1, title: "old", content: "" }]))
        : d2.promise.then(() => ok([{ id: 20, number: 1, title: "p2ep", content: "c2" }]));
    }
    return baseHandler(path, opts);
  };
  els.episodeSearch.value = "a";
  const s1 = x.runEpisodeSearch();
  els.episodeSearch.value = "ab";
  const s2 = x.runEpisodeSearch();
  d2.resolve(); await s2;
  d1.resolve(); await s1; await tick();
  check("B superseded search discarded", x.visibleEpisodes.map(e => e.id).join() === "20",
    "visible=" + x.visibleEpisodes.map(e => e.id).join());

  // C: query cleared/changed while search in flight (debounce not yet fired)
  const dC = deferred();
  handler = (path, opts) => path.includes("/search")
    ? dC.promise.then(() => ok([{ id: 92, number: 1, title: "oldq", content: "" }]))
    : baseHandler(path, opts);
  els.episodeSearch.value = "abc";
  const sC = x.runEpisodeSearch();
  els.episodeSearch.value = ""; // user cleared; new search not yet run
  dC.resolve(); await sC; await tick();
  check("C search discarded after query change", !x.visibleEpisodes.some(e => e.id === 92),
    "visible=" + x.visibleEpisodes.map(e => e.id).join());
  els.episodeSearch.value = "";
  handler = baseHandler;
  await x.runEpisodeSearch(); // restore full list
  check("C2 empty query restores list", x.visibleEpisodes.map(e => e.id).join() === "20");

  // D: autosave lost on delete failure
  els.epTitle.value = "p2ep";
  els.epContent.value = "unsaved edit";
  x.scheduleSave();
  check("D pendingSave scheduled", !!x.pendingSave && x.pendingSave.content === "unsaved edit");
  handler = (path, opts) => (opts && opts.method === "DELETE") ? fail("boom") : baseHandler(path, opts);
  let threw = null;
  try { await x.deleteEpisode({ id: 20, number: 1, title: "p2ep" }); } catch (e) { threw = e; }
  check("D delete failure handled (no unhandled throw)", !threw, threw ? String(threw) : "");
  check("D pendingSave restored after delete failure",
    !!x.pendingSave && x.pendingSave.id === 20 && x.pendingSave.content === "unsaved edit",
    "pendingSave=" + JSON.stringify(x.pendingSave));
  // restored save must actually flush
  handler = baseHandler;
  const before = calls.filter(c => c.method === "PUT").length;
  await x.flushSave();
  const puts = calls.filter(c => c.method === "PUT");
  check("D restored autosave flushes via PUT", puts.length === before + 1 && JSON.parse(puts[puts.length - 1].body).content === "unsaved edit");

  // E: successful delete still discards pending save for that episode
  els.epContent.value = "edit before successful delete";
  x.scheduleSave();
  handler = (path, opts) => (opts && opts.method === "DELETE") ? ok({}) : baseHandler(path, opts);
  try { await x.deleteEpisode({ id: 20, number: 1, title: "p2ep" }); } catch (e) { check("E delete success no throw", false, String(e)); }
  check("E pendingSave discarded after successful delete", !x.pendingSave);
  check("E episode removed from list", !x.visibleEpisodes.some(e => e.id === 20));

  console.log(failures === 0 ? "ALL PASS" : failures + " FAILURES");
  process.exit(failures === 0 ? 0 : 1);
})().catch(e => { console.error("HARNESS ERROR", e); process.exit(2); });
