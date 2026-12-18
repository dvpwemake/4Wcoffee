/* node scripts/test_editorial_publish.js */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const api = require("./editorial-publish.js");

let n = 0;
function check(cond, msg) {
  assert.ok(cond, msg);
  n += 1;
}
const slim = (ed) => ({ publishDate: ed.publishDate, title: ed.title, paragraphs: ed.paragraphs });

const live = { publishDate: "2026-11-01", title: "Market Paradoxes", paragraphs: ["The morning essay."] };
const sameDay = { publishDate: "2026-11-01", title: "High Futures", paragraphs: ["The afternoon essay."] };
const nextDay = { publishDate: "2026-11-02", title: "A new day", paragraphs: ["Tuesday."] };
const older = { publishDate: "2026-10-29", title: "Older" };

// One date is one essay, as on CoC: a publish on that date replaces it and keeps older history.
const replaced = api.historyForPublish(live, [older], sameDay, slim);
check(Array.isArray(replaced), "the history rule returns the new history");
check(replaced.length === 1 && replaced[0].publishDate === "2026-10-29", "a same-date publish replaces that essay and keeps older history");
check(!replaced.some((h) => h.publishDate === "2026-11-01"), "the replaced date is not duplicated in history");

const moved = api.historyForPublish(live, [older], nextDay, slim);
check(moved[0].title === live.title, "a new date puts the essay leaving the homepage first");
check(moved[1].publishDate === "2026-10-29", "older history stays behind it");
check(api.historyForPublish(live, Array.from({ length: 80 }, (_, i) => ({ publishDate: "2025-01-" + i })), nextDay, slim).length === 60, "history keeps 60 essays");

// editorial.data.js is read from GitHub, in the format the editor and the Python generator write.
const onMain = api.parseEditorialData(fs.readFileSync(path.join(__dirname, "..", "editorial.data.js"), "utf8"));
check(/^\d{4}-\d{2}-\d{2}$/.test(onMain.live.publishDate), "editorial.data.js parses to the live essay");
check(Array.isArray(onMain.history) && onMain.history.length > 0, "editorial.data.js parses to its history");
let threw = false;
try { api.parseEditorialData("// empty"); } catch (e) { threw = true; }
check(threw, "a data file with no essay stops the publish instead of writing an empty history");

// The essay leaving the homepage joins the archive as it is on GitHub: a scan batch stays.
const archiveOnMain = { batches: [{ batchId: "auto_2026-12-01T16-20-00", items: [{ id: "scan" }] }] };
const arch = api.archiveWithEditorial(archiveOnMain, live);
check(arch.batches[0].batchId === "editorial_2026-11-01", "the previous essay is the first archive card");
check(arch.batches[1].batchId === "auto_2026-12-01T16-20-00", "the scan batch already on GitHub is kept");
check(api.archiveWithEditorial(arch, live).batches.length === 2, "archiving the same essay twice keeps one card");

const bare = '<script src="editorial.data.js"></script>';
const stamped = api.stampEditorialSrc(bare, "111");
check(stamped === '<script src="editorial.data.js?v=111"></script>', "bare script src gets one version");
check(api.stampEditorialSrc(stamped, "222") === '<script src="editorial.data.js?v=222"></script>', "a second stamp replaces the version");
check(api.stampEditorialSrc(bare, "???") === bare, "an unsafe token does not rewrite the page");
const labeled = '<button>Download editorial.data.js</button>\n<script src="editorial.data.js"></script>';
check(api.stampEditorialSrc(labeled, "111").indexOf(">Download editorial.data.js</button>") !== -1, "a button label is not a script src");

// The publish is ONE commit (one Pages build), every file built from main at that commit.
const root = path.join(__dirname, "..");
const editor = fs.readFileSync(path.join(root, "editor.js"), "utf8");
const client = fs.readFileSync(path.join(__dirname, "github-publish-client.js"), "utf8");
const html = fs.readFileSync(path.join(root, "editor.html"), "utf8");
const fn = editor.slice(editor.indexOf("async publishEditorial"), editor.indexOf("async armLinkedIn"));
check(/gh\.commitFiles\(/.test(fn) && !/putFile\(/.test(fn), "publish writes one commit, not one commit per file");
check(fn.indexOf('read("editorial.data.js")') !== -1 && fn.indexOf('read("data/archive.json")') !== -1, "publish reads the essay and the archive from main at that commit");
check(fn.indexOf("global.EDITORIAL_HISTORY,") === -1 && fn.indexOf("this.archive.") === -1, "publish never builds from what the page loaded");
const commitFn = client.slice(client.indexOf("async function commitFiles"), client.indexOf("async function dispatchWorkflow"));
check(/build\(\(path\) => readAt\(path, head\)\)/.test(commitFn), "files are built from the head the commit sits on");
check(/e\.status !== 422 && e\.status !== 409/.test(commitFn) && /for \(let i = 0; i < \(tries \|\| 3\)/.test(commitFn), "if main moved, the files are built again from the new main");
check(/vnd\.github\.raw\+json/.test(client), "files are read raw (no 1 MB JSON limit)");
check((client.match(/cache: 'no-store'/g) || []).length === 2, "every GitHub read skips the browser cache");
check(/const REPO = '4Wcoffee'/.test(client) && /const TOKEN_KEY = 'fw_gh_pat'/.test(client), "the client writes to 4Wcoffee with the editor's PAT");
check(/err\.status = res\.status/.test(client) && /e\.status === 401 \|\| e\.status === 403/.test(fn), "a rejected token is told by the HTTP status");
check(html.indexOf('src="scripts/github-publish-client.js') !== -1, "the editor loads the client");

// Latest Beat asks the server for the essay on every load, as CoC does (Pages lets Chrome keep the page 10 minutes).
const desk = fs.readFileSync(path.join(root, "desk.js"), "utf8");
const beat = fs.readFileSync(path.join(root, "latestbeat.html"), "utf8");
check(/fetch\(prefix\(\) \+ "editorial\.data\.js", \{ cache: "no-cache" \}\)/.test(desk) && /Desk\.fetchEditorial\(\);/.test(desk), "Latest Beat revalidates the editorial on every load");
check(/rules\.parseEditorialData\(text\)/.test(desk), "Latest Beat reads the file with the one shared parser");
check(beat.indexOf('src="scripts/editorial-publish.js') !== -1 && beat.indexOf('src="scripts/editorial-publish.js') < beat.indexOf('src="desk.js'), "Latest Beat loads the parser before desk.js");

// Outline checklist (owner 2026-12-01): short subtitle, no hero or "mark published" lines, in both generators.
const crawler = fs.readFileSync(path.join(__dirname, "crawl-signals.py"), "utf8");
[editor, crawler].forEach(function (src, i) {
  const who = i ? "daily scan" : "editor outline";
  check(src.indexOf("Draft original title + short subtitle within 10 words") !== -1, who + " asks for a short subtitle within 10 words");
  check(!/vary form|Select hero from selected|Mark published when ready/.test(src), who + " has no dek-form, hero or mark-published lines");
});

// Latest Beat cover locks only grow (owner 2026-12-18): 1dd3cde rebuilt the file from today's items and dropped older locks.
const locksOnMain = { "https://a.example/old": "https://img.example/old.jpg", "https://a.example/same": "https://img.example/before.jpg" };
const locks = api.coverLocks(locksOnMain, [
  { sourceUrl: "https://a.example/same", image: "https://img.example/after.jpg" },
  { sourceUrl: "https://a.example/new", image: "https://img.example/new.jpg" },
  { sourceUrl: "https://a.example/nocover", image: "" },
]);
check(locks["https://a.example/old"] === "https://img.example/old.jpg", "an older lock stays after a publish");
check(locks["https://a.example/same"] === "https://img.example/after.jpg", "today's cover replaces the lock for the same address");
check(locks["https://a.example/new"] === "https://img.example/new.jpg" && !("https://a.example/nocover" in locks), "new covers are added, empty ones are not");
check(Object.keys(api.coverLocks(null, [])).length === 0 && Object.keys(api.coverLocks([1, 2], [])).length === 0, "a missing or bad file gives no locks");
const editorSrc = fs.readFileSync(path.join(root, "editor.js"), "utf8");
const pub = editorSrc.slice(editorSrc.indexOf("async publishSignals()"), editorSrc.indexOf("toast(msg, kind)"));
check(/gh\.commitFiles\(/.test(pub) && /rules\.beatPublish\(/.test(pub), "Latest Beat publish is ONE commitFiles commit built by beatPublish");
check(!/putGithubFile\(/.test(pub), "Latest Beat publish no longer writes file by file");
check(/if \(stale\)/.test(pub) && /Nothing was published/.test(pub), "a stale page or a failed commit says nothing was published");

// beatPublish (owner 2026-12-18, Grok audit): built from main, never from the copy the page opened with.
const mainSide = {
  signals: { scannedAt: "2026-12-18T20:00:00Z", items: [], deleted: [{ url: "https://a.example/gone-main", title: "g1" }] },
  archive: { batches: [
    { batchId: "auto_2026-12-18T20-00-00", scannedAt: "2026-12-18T20:00:00Z", items: [
      { id: "a1", title: "scan title", sourceUrl: "https://a.example/one", image: "" },
      { id: "a2", title: "deleted by page", sourceUrl: "https://a.example/gone-page", image: "" },
      { id: "a3", title: "deleted on main", sourceUrl: "https://a.example/gone-main", image: "" }] },
    { batchId: "auto_2026-11-01T20-00-00", scannedAt: "2026-11-01T20:00:00Z", items: [{ id: "o1", title: "old", sourceUrl: "https://a.example/old" }] }] },
  locks: { "https://a.example/old": "https://img.example/old.jpg" },
};
const pageSide = {
  data: { scannedAt: "2026-12-18T20:00:00Z", items: [{ id: "a1", sourceUrl: "https://a.example/one", image: "https://img.example/one.jpg" }],
    byCategory: { industry: [{ id: "a1", sourceUrl: "https://a.example/one" }] }, deleted: [{ url: "https://a.example/gone-page", title: "g2" }], log: [1] },
  archive: { batches: [{ batchId: "auto_2026-12-18T20-00-00", items: [{ id: "a1", title: "admin title", sourceUrl: "https://a.example/one" }] }] },
};
const out = api.beatPublish(mainSide, pageSide);
const today = out.archive.batches[0].items;
check(!out.stale && out.signals.deleted.length === 2, "deletions from main and from the page are both kept");
check(today.length === 1 && today[0].title === "admin title", "admin edits stay, deleted stories leave the archive");
check(today[0].image === "https://img.example/one.jpg", "a cover lock is applied to the archive copy");
check(out.archive.batches.length === 2 && out.archive.batches[1].items[0].image === "https://img.example/old.jpg", "older history on main stays and keeps its lock");
check(out.locks["https://a.example/old"] && out.locks["https://a.example/one"], "locks only grow");
check(!("log" in out.signals), "the scan log is not copied into the board");
check(api.beatPublish(mainSide, { data: { scannedAt: "2026-12-18T16:00:00Z", items: [] }, archive: null }).stale === true, "a page opened before a newer scan is stopped");
const browserScan = api.beatPublish(mainSide, { data: { scannedAt: "2026-12-18T23:00:00Z", items: [{ id: "n1", sourceUrl: "https://a.example/new" }] }, archive: null });
check(browserScan.archive.batches[0].batchId === "auto_2026-12-18T23-00-00" && browserScan.archive.batches.length === 2, "a newer browser scan replaces that Pacific day's batch");
const twoDays = api.mergeScanBatch({ batches: [{ batchId: "auto_x", scannedAt: "2026-12-19T02:00:00Z", items: [] }] }, { scannedAt: "2026-12-19T09:00:00Z", items: [] });
check(twoDays.batches.length === 2, "18:00 and 01:00 Pacific are different days");
const samePacificDay = api.mergeScanBatch({ batches: [{ batchId: "auto_x", scannedAt: "2026-12-19T02:00:00Z", items: [] }] }, { scannedAt: "2026-12-19T06:00:00Z", items: [] });
check(samePacificDay.batches.length === 1, "18:00 and 22:00 Pacific are the same day");
const many = { batches: Array.from({ length: 60 }, (_, i) => ({ batchId: "b" + i, scannedAt: "2026-10-01T00:00:00Z", items: [] })) };
check(api.archiveWithEditorial(many, { publishDate: "2026-12-18", title: "t" }).batches.length === 61, "the archive keeps every batch (no 45 cut)");
check(api.mergeScanBatch(many, { scannedAt: "2026-12-18T20:00:00Z", items: [] }).batches.length === 62, "a scan keeps every older batch");

console.log("editorial-publish tests ok " + n);
