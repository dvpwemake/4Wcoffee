/* commitFiles makes no commit when the files are already on main (owner 2026-12-19: two clicks, two commits). */
const path = require("path");
let posts = [];
global.sessionStorage = { getItem: () => "test-not-a-real-token", setItem() {}, removeItem() {} };
global.localStorage = global.sessionStorage;
global.fetch = async (url, opts) => {
  const m = (opts && opts.method) || "GET";
  const body = (o) => ({ ok: true, status: 200, json: async () => o, text: async () => JSON.stringify(o) });
  if (m !== "GET") posts.push(m + " " + url.replace("https://api.github.com", ""));
  if (url.includes("/git/ref/heads/main")) return body({ object: { sha: "HEAD1" } });
  if (url.includes("/git/commits/HEAD1")) return body({ tree: { sha: "T0" } });
  if (url.includes("/git/trees")) return body({ sha: global.__treeSha });
  if (url.endsWith("/git/commits")) return body({ sha: "C1" });
  if (url.includes("/git/refs/heads/main")) return body({ object: { sha: "C1" } });
  return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" };
};
require(path.join(__dirname, "github-publish-client.js"));
const gh = global.FwGitHubPublish;
let fails = 0;
const check = (c, msg) => { if (!c) { fails++; console.log("FAIL " + msg); } };
(async () => {
  global.__treeSha = "T0";
  const same = await gh.commitFiles(async () => ({ "a.json": "{}" }), "m");
  check(same === "HEAD1", "unchanged files return the current head");
  check(!posts.some((p) => p.startsWith("POST /repos/dvpwemake/4Wcoffee/git/commits") || p.startsWith("PATCH")), "unchanged files make no commit: " + posts.join(", "));
  posts = [];
  global.__treeSha = "T1";
  const made = await gh.commitFiles(async () => ({ "a.json": "{}" }), "m");
  check(made === "C1" && posts.some((p) => p.startsWith("PATCH")), "changed files make one commit");
  if (fails) process.exit(1);
  console.log("publish client tests ok");
})();
