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

// The publish is CoC's: Contents API, one PUT per file with that file's sha, reads not cached.
const root = path.join(__dirname, "..");
const editor = fs.readFileSync(path.join(root, "editor.js"), "utf8");
const client = fs.readFileSync(path.join(__dirname, "github-publish-client.js"), "utf8");
const html = fs.readFileSync(path.join(root, "editor.html"), "utf8");
const fn = editor.slice(editor.indexOf("async publishEditorial"), editor.indexOf("async armLinkedIn"));
check(editor.indexOf("putGithubCommit") === -1 && editor.indexOf("/git/refs/heads/main") === -1, "no one-commit writer that needs main unchanged");
check(fn.indexOf("gh.getFile(\"editorial.data.js\")") !== -1 && fn.indexOf("gh.putFile(\"editorial.data.js\"") !== -1, "publish reads and writes the data file through the CoC client");
check(fn.indexOf("global.EDITORIAL_HISTORY,") === -1 && fn.indexOf("this.archive.") === -1, "publish never builds from what the page loaded");
check(/edFile\.sha/.test(fn) && /archFile\.sha/.test(fn), "each PUT carries that file's own sha");
check(/cache: 'no-store'/.test(client), "GitHub reads skip the browser cache");
check(/const REPO = '4Wcoffee'/.test(client) && /const TOKEN_KEY = 'fw_gh_pat'/.test(client), "the client writes to 4Wcoffee with the editor's PAT");
check(/err\.status = res\.status/.test(client) && /e\.status === 401 \|\| e\.status === 403/.test(fn) && !/401\|403/.test(fn), "a rejected token is told by the HTTP status, not by digits in the message");
check(html.indexOf('src="scripts/github-publish-client.js') !== -1, "the editor loads the client");

console.log("editorial-publish tests ok " + n);
