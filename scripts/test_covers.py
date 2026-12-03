"""A Latest Beat cover is a real, loading photo from the article itself (owner 2026-12-03).

Fails if a Google News logo, a logo file, a tiny thumbnail, an image the publisher refuses, or the site's own
stock photos can become a cover, or if a Google News link is kept instead of the publisher's own link.
No network: the fetchers are replaced.
"""
import importlib.util
import struct
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("crawl_signals", ROOT / "scripts" / "crawl-signals.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def png(w, h):
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", w, h) + b"\x00" * 64


def jpeg(w, h):
    sof = b"\xff\xc0" + struct.pack(">HBHH", 17, 8, h, w) + b"\x03" + b"\x00" * 9
    return b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9 + sof + b"\x00" * 64


IMAGES = {
    "https://pub.example/big.jpg": (200, "image/jpeg", jpeg(1200, 675)),
    "https://pub.example/tiny.png": (200, "image/png", png(215, 120)),
    "https://pub.example/page.jpg": (200, "text/html", b"<html>"),
    "https://media.springernature.com/lw1200/x/fig.png": (200, "image/png", png(1200, 700)),
    "https://pub.example/plain.jpg": (200, "image/jpeg", jpeg(800, 500)),
}


def fake_head(url, limit=65536):
    if url == "https://blocked.example/photo.jpg":
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
    if url not in IMAGES:
        raise AssertionError("unexpected image fetch " + url)
    return IMAGES[url]


def setup_function(_):
    mod._cover_cache.clear()
    mod._feed_cache.clear()
    mod.fetch_image_head = fake_head


def test_image_size_reads_png_and_jpeg():
    assert mod.image_size(png(640, 360)) == (640, 360)
    assert mod.image_size(jpeg(1200, 675)) == (1200, 675)


def test_bad_covers_are_refused():
    assert mod.check_cover("https://lh3.googleusercontent.com/J6_coFbogxhRI9iM864NL")[1] == "placeholder"
    assert mod.check_cover("https://fourthwavecoffee.org/image/carosal/cafe-scene-6887.jpg")[1] == "site stock"
    assert mod.check_cover("image/carosal/cafe-scene-6887.jpg")[0] == ""
    assert mod.check_cover("https://www.comunicaffe.com/wp-content/uploads/2024/04/WithMe_Logo_RGB.jpg")[1] == "logo or ad"
    assert mod.check_cover("https://pub.example/tiny.png")[1].startswith("too small")
    assert mod.check_cover("https://pub.example/page.jpg")[1].startswith("not an image")
    assert mod.check_cover("https://blocked.example/photo.jpg")[1] == "publisher refused (403)"


def test_good_cover_is_kept_tidied():
    assert mod.check_cover("https://pub.example/big.jpg") == ("https://pub.example/big.jpg", "")
    assert mod.check_cover("http://pub.example/plain.jpg")[0] == "https://pub.example/plain.jpg"
    assert mod.check_cover("https://media.springernature.com/w215h120/x/fig.png")[0] == "https://media.springernature.com/lw1200/x/fig.png"


def test_google_news_item_takes_the_publishers_link_and_photo():
    feed = "https://pub.example/feed"
    mod._feed_cache[feed] = [{"title": "Climate change could make your cup of coffee taste less good", "sourceUrl": "https://pub.example/news/coffee", "image": "https://pub.example/big.jpg"}]
    item = {"title": "Climate change could make your cup of coffee taste less good", "sourceUrl": "https://news.google.com/rss/articles/CBMiX0FV", "image": "", "viaGoogleNews": True, "resolveFeeds": [feed], "publisherUrl": ""}
    mod.enrich_image(item, {})
    assert item["sourceUrl"] == "https://pub.example/news/coffee"
    assert item["image"] == "https://pub.example/big.jpg"
    assert "viaGoogleNews" not in item


def test_unresolved_google_news_item_has_no_cover(monkeypatch=None):
    item = {"title": "A story the publisher does not list", "sourceUrl": "https://news.google.com/rss/articles/CBMiX0FV", "image": "https://lh3.googleusercontent.com/logo", "resolveFeeds": [], "publisherUrl": ""}
    mod.enrich_image(item, {})
    assert item["image"] == ""
    assert "Google News" in item["coverNote"]


def test_failing_feed_photo_falls_back_to_the_article_page():
    pages = {"https://pub.example/a": '<meta property="og:image" content="https://pub.example/big.jpg">'}
    old = mod.fetch
    mod.fetch = lambda url, timeout=18, tries=3: pages[url]
    try:
        item = {"title": "x", "sourceUrl": "https://pub.example/a", "image": "https://pub.example/tiny.png"}
        mod.enrich_image(item, {})
        assert item["image"] == "https://pub.example/big.jpg"
    finally:
        mod.fetch = old


def test_admin_cover_is_never_rechecked():
    item = {"title": "t", "sourceUrl": "https://pub.example/a", "image": "https://admin.example/a.jpg", "imageLocked": True}
    n = mod.repair_covers([item])
    assert n["admin"] == 1 and item["image"] == "https://admin.example/a.jpg"


def test_no_stock_photo_fallback_anywhere():
    crawler = (ROOT / "scripts" / "crawl-signals.py").read_text()
    assert "STOCK_POOL" not in crawler and "assign_stock_if_empty" not in crawler
    for name in ("desk.js", "editor.js"):
        assert "takeLocal" not in (ROOT / name).read_text(), name + " still fills article covers from the stock photos"


def test_gzip_page_is_read_as_text():
    import gzip
    assert mod.unpack(gzip.compress(b"<html>ok</html>"), "") == b"<html>ok</html>"
    assert mod.unpack(b"<html>plain</html>", "") == b"<html>plain</html>"
