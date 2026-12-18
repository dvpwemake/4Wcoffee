"""Auto-Scan News and Daily Editorial Draft follow the CoC pattern (owner 2026-12-18).

Fails if the old shape returns: a once-a-day scan, a push step that hides a refused push,
a scan that writes the editorial draft, or an archive that keeps several scan batches per day.
"""
import importlib.util
import json
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("crawl_signals", ROOT / "scripts" / "crawl-signals.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
WF = ROOT / ".github" / "workflows"


def with_root(fn):
    def run():
        old = mod.ROOT
        with tempfile.TemporaryDirectory() as tmp:
            mod.ROOT = Path(tmp)
            (mod.ROOT / "data").mkdir()
            try:
                fn(mod.ROOT)
            finally:
                mod.ROOT = old
    run.__name__ = fn.__name__
    return run


def batch_at(iso, url="https://pub.example/a"):
    return {"scannedAt": iso, "items": [{"id": "x", "title": "t", "sourceUrl": url, "category": "industry"}]}


@with_root
def test_archive_replaces_only_todays_pacific_scan_batch_and_keeps_all(root):
    arc = root / "data" / "archive.json"
    old = [{"batchId": "auto_old%d" % i, "scannedAt": "2026-10-01T20:00:00+00:00", "items": [{}]} for i in range(60)]
    arc.write_text(json.dumps({"batches": [
        {"batchId": "editorial_2026-12-17", "scannedAt": "2026-12-19T01:00:00Z", "kind": "editorial_archive", "items": [{}]},
        {"batchId": "auto_2026-12-19T02-00-00", "scannedAt": "2026-12-19T02:00:00+00:00", "items": [{}]},
        {"batchId": "auto_2026-12-18T07-00-00", "scannedAt": "2026-12-18T07:00:00+00:00", "items": [{}]},
    ] + old}))
    # 2026-12-19T06:00Z is 22:00 Pacific on 12-18: it replaces the 18:00 Pacific batch, not the 12-17 23:00 one.
    mod.merge_archive(batch_at("2026-12-19T06:00:00+00:00"))
    ids = [b["batchId"] for b in json.loads(arc.read_text())["batches"]]
    assert ids[:3] == ["auto_2026-12-19T06-00-00", "editorial_2026-12-17", "auto_2026-12-18T07-00-00"], ids[:3]
    assert len(ids) == 63, "history was cut: %d" % len(ids)


@with_root
def test_scan_never_writes_the_draft(root):
    old_crawl = mod.crawl
    mod.crawl = lambda deleted=None: dict(batch_at(datetime.now(timezone.utc).isoformat()), deleted=deleted or [])
    old_argv = sys.argv
    sys.argv = ["crawl-signals.py"]
    try:
        mod.main()
    finally:
        mod.crawl, sys.argv = old_crawl, old_argv
    assert (root / "data" / "signals.json").exists() and (root / "signals.data.js").exists()
    assert (root / "data" / "archive.json").exists()
    assert not (root / "data" / "editorial-draft.json").exists() and not (root / "editorial.draft.js").exists()


@with_root
def test_scan_with_no_items_fails_the_run(root):
    old_crawl = mod.crawl
    mod.crawl = lambda deleted=None: {"scannedAt": "2026-12-18T08:00:00Z", "items": []}
    old_argv = sys.argv
    sys.argv = ["crawl-signals.py"]
    try:
        try:
            mod.main()
            raise AssertionError("an empty scan must exit non-zero")
        except SystemExit as e:
            assert e.code == 1
    finally:
        mod.crawl, sys.argv = old_crawl, old_argv
    assert not (root / "data" / "signals.json").exists()


@with_root
def test_draft_waits_for_todays_scan_then_writes_once(root):
    sig = root / "data" / "signals.json"
    yesterday = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    sig.write_text(json.dumps(batch_at(yesterday)))
    assert mod.draft_if_due() is None and not (root / "data" / "editorial-draft.json").exists()
    sig.write_text(json.dumps(batch_at(datetime.now(timezone.utc).isoformat())))
    first = mod.draft_if_due()
    today = mod.pacific_now().strftime("%Y-%m-%d")
    assert first and first["publishDate"] == today
    saved = json.loads((root / "data" / "editorial-draft.json").read_text())
    saved["title"] = "admin work"
    (root / "data" / "editorial-draft.json").write_text(json.dumps(saved))
    assert mod.draft_if_due() is None
    assert json.loads((root / "data" / "editorial-draft.json").read_text())["title"] == "admin work"


def test_workflows_follow_coc():
    names = {p.name for p in WF.glob("*.yml")}
    assert "daily-signal.yml" not in names, "the once-a-day scan workflow is back"
    scan = (WF / "scan.yml").read_text()
    draft = (WF / "editorial-draft.yml").read_text()
    deploy = (WF / "deploy-pages.yml").read_text()
    for name, text in (("scan.yml", scan), ("editorial-draft.yml", draft)):
        assert "|| true" not in text, name + " hides a failed command"
        assert "pull --rebase" not in text, name + " rebases instead of failing a refused push"
        assert re.search(r"^\s+git push\s*$", text, re.M), name + " has no plain git push"
    assert "cron: '0 */4 * * *'" in scan
    assert "--once-a-day" not in scan and "--draft" not in scan
    assert "data/editorial-draft.json" not in scan and "editorial.draft.js" not in scan
    assert "python3 scripts/crawl-signals.py --draft" in draft
    wf_names = [re.search(r"^name:\s*(.+)$", (WF / n).read_text(), re.M).group(1).strip() for n in ("scan.yml", "editorial-draft.yml")]
    for n in wf_names:
        assert "      - " + n + "\n" in deploy, "deploy-pages does not follow " + n
    assert "actions/deploy-pages@v4" in deploy and "deployment2" in deploy
    assert (ROOT / ".nojekyll").exists()
    crawler = (ROOT / "scripts" / "crawl-signals.py").read_text()
    assert "once_a_day" not in crawler and "already_scanned_today" not in crawler
    assert "ARCHIVE_MAX" not in crawler and "[:45]" not in crawler, "the archive is cut again"


if __name__ == "__main__":
    for t in (
        test_archive_replaces_only_todays_pacific_scan_batch_and_keeps_all,
        test_scan_never_writes_the_draft,
        test_scan_with_no_items_fails_the_run,
        test_draft_waits_for_todays_scan_then_writes_once,
        test_workflows_follow_coc,
    ):
        t()
        print("ok", t.__name__)
    print("scan coc tests passed")
