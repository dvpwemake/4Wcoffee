"""Editor delete test (owner 2026-12-19): deleting a story that is not last must remove only that story.

The bug: renderNewsDesk copied the old rows back onto the list by position after the delete, so each later story
took the title, category and cover of the one above it, and the deleted story stayed on the board.
Runs the real editor.html in Chrome against a mocked api.github.com. Needs playwright.
"""
import functools
import http.server
import json
import os
import threading

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def story(i, cat):
    return {
        "id": "%s-%d" % (cat, i),
        "title": "Story %s %d" % (cat, i),
        "source": "Example",
        "sourceUrl": "https://example.com/%s-%d" % (cat, i),
        "summary": "",
        "image": "https://example.com/%s-%d.jpg" % (cat, i),
        "imageLocked": False,
        "publishedAt": "2026-12-19T00:00:00Z",
        "category": cat,
    }


SIGNALS = {
    "scannedAt": "2026-12-19T16:17:23+00:00",
    "categories": {},
    "items": [story(1, "industry"), story(2, "industry"), story(1, "science"), story(2, "science"), story(1, "origin"), story(2, "origin")],
    "deleted": [],
}


def run_delete(page_url, target_id):
    trees = []

    def gh(route, req):
        u, m = req.url, req.method
        if "/git/ref/heads/main" in u:
            return route.fulfill(json={"object": {"sha": "HEAD1"}})
        if "/git/commits/HEAD1" in u:
            return route.fulfill(json={"tree": {"sha": "T0"}})
        if "/contents/" in u and m == "GET":
            path = u.split("/contents/")[1].split("?")[0]
            if path == "data/signals.json":
                return route.fulfill(body=json.dumps(SIGNALS))
            if path == "data/archive.json":
                return route.fulfill(body=json.dumps({"batches": []}))
            return route.fulfill(status=404, body="{}")
        if "/git/trees" in u:
            trees.append(json.loads(req.post_data))
            return route.fulfill(json={"sha": "T1"})
        if u.endswith("/git/commits") and m == "POST":
            return route.fulfill(json={"sha": "C1"})
        if "/git/refs/heads/main" in u and m == "PATCH":
            return route.fulfill(json={"object": {"sha": "C1"}})
        return route.fulfill(status=404, body="{}")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        ctx = browser.new_context()
        ctx.route("https://api.github.com/**", gh)
        ctx.route("**/cloudflareinsights.com/**", lambda r, q: r.abort())
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("dialog", lambda d: d.accept())
        pg.add_init_script("sessionStorage.setItem('fw_gh_pat','test-not-a-real-token')")
        pg.goto(page_url, wait_until="networkidle")
        pg.wait_for_timeout(1500)
        pg.evaluate("s => { window.SIGNALS = s; renderNewsDesk(); }", SIGNALS)
        pg.locator('#signalList .img-adj-row[data-id="%s"] [data-act="delete"]' % target_id).dispatch_event("click")
        pg.wait_for_timeout(3000)
        browser.close()
    assert not errors, errors
    assert len(trees) == 1, "one commit per delete, got %d" % len(trees)
    files = {x["path"]: x["content"] for x in trees[0]["tree"]}
    return json.loads(files["data/signals.json"])


def main():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = functools.partial(Quiet, directory=ROOT)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/editor.html" % srv.server_address[1]
    before = {x["id"]: x for x in SIGNALS["items"]}
    try:
        for target in ("science-1", "industry-1", "origin-2"):
            out = run_delete(url, target)
            ids = [x["id"] for x in out["items"]]
            assert target not in ids, "%s still on the board" % target
            assert ids == [i for i in before if i != target], ids
            for x in out["items"]:
                want = before[x["id"]]
                for k in ("title", "sourceUrl", "category", "image"):
                    assert x[k] == want[k], "%s.%s changed to %r after deleting %s" % (x["id"], k, x[k], target)
            assert out["deleted"][-1]["url"] == before[target]["sourceUrl"]
            print("ok delete", target)
    finally:
        srv.shutdown()
    print("editor delete tests ok")


if __name__ == "__main__":
    main()
