#!/usr/bin/env python3
"""Crawl coffee RSS sources; pick 2 most recent items per category."""
from __future__ import annotations

import json
import sys
import time
import re
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SRC = json.loads((ROOT / "data" / "sources.json").read_text())
CTX = ssl.create_default_context()
UA = "FourthWaveCoffee/1.0 (+https://fourthwavecoffee.org/)"


def unpack(body: bytes, encoding: str) -> bytes:
    """Some sites (Barista Magazine) send gzip even when it was not asked for; read it as the page, not as noise."""
    import gzip
    import zlib
    enc = encoding.lower()
    if "gzip" in enc or body[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(body)
        except Exception:
            return body
    if "deflate" in enc:
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                return zlib.decompress(body, wbits)
            except Exception:
                pass
    return body


def fetch(url: str, timeout: int = 18, tries: int = 3) -> str:
    """Retry rate limits (429), server errors (5xx) and timeouts; other errors (403, 404) fail at once."""
    last = None
    for attempt in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*", "Accept-Encoding": "gzip, deflate"})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as res:
                return unpack(res.read(), res.headers.get("Content-Encoding") or "").decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 429 and e.code < 500:
                raise
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
        if attempt < tries - 1:
            time.sleep(3 * (attempt + 1))
    raise last


def strip_html(s: str) -> str:
    s = unescape(re.sub(r"(?is)<script.*?>.*?</script>", " ", s or ""))
    s = re.sub(r"(?is)<style.*?>.*?</style>", " ", s)
    s = re.sub(r"(?is)<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# Do not use ads? — that matches the letters "ad" inside "uploads".
AD_OR_CHROME_RE = re.compile(
    r"adserver|adservice|/ads/|advert|banner|sponsor|doubleclick|googlesyndication|"
    r"adnxs|taboola|outbrain|criteo|1x1|spacer|sprite|favicon|"
    r"logo[-_/]|[-_/]logo|icon[-_/]|[-_/]icon|avatar|emoji|sharethis|addthis|"
    r"badge|widget|promo|newsletter|popup|cookie|consent|facebook\.com/tr|"
    r"analytics|scorecard|blank\.gif|spacer\.gif|pixel\.gif|data:image/gif",
    re.I,
)


def is_ad_or_chrome(url: str, extra: str = "") -> bool:
    blob = f"{url} {extra}".lower()
    if AD_OR_CHROME_RE.search(blob):
        return True
    if re.search(r"[?&](w|width|h|height)=(1|[1-9]|[1-9][0-9]|1[0-1][0-9])(?:\D|$)", blob):
        return True
    return False


def abs_url(src: str, base: str) -> str:
    src = unescape((src or "").strip())
    if not src or src.startswith("data:"):
        return ""
    if src.startswith("//"):
        return "https:" + src
    if src.startswith("http"):
        return src
    if not base:
        return ""
    try:
        from urllib.parse import urljoin
        return urljoin(base, src)
    except Exception:
        return ""


def img_from(xml: str, desc: str) -> str:
    for pat in (
        r'<media:content[^>]+url=["\']([^"\']+)',
        r'<enclosure[^>]+url=["\']([^"\']+)',
        r'<img[^>]+src=["\']([^"\']+)',
    ):
        for m in re.finditer(pat, xml + " " + (desc or ""), re.I):
            url = unescape(m.group(1).strip())
            if url and not is_ad_or_chrome(url, m.group(0)):
                return url
    return ""


OG_PATTERNS = [
    re.compile(r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)["\']', re.I),
    re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image(?::secure_url)?["\']', re.I),
    re.compile(r'<meta[^>]+name=["\']twitter:image(?::src)?["\'][^>]+content=["\']([^"\']+)["\']', re.I),
]


def og_image(html: str) -> str:
    for pat in OG_PATTERNS:
        m = pat.search(html or "")
        if m:
            url = unescape(m.group(1)).strip()
            if url and not is_ad_or_chrome(url):
                return url
    return ""


def content_images(html: str, page_url: str) -> list[str]:
    """Article-body images only. Skip ads, logos, banners, pixels."""
    body = html or ""
    body = re.sub(r"(?is)<script.*?>.*?</script>", " ", body)
    body = re.sub(r"(?is)<style.*?>.*?</style>", " ", body)
    body = re.sub(r"(?is)<(header|nav|footer|aside|form)[^>]*>.*?</\1>", " ", body)
    chunks = []
    for pat in (
        r"(?is)<article\b[^>]*>.*?</article>",
        r"(?is)<main\b[^>]*>.*?</main>",
        r'(?is)<div[^>]+class=["\'][^"\']*(?:entry-content|post-content|article-body|post-body|td-post-content|entry__content)[^"\']*["\'][^>]*>.*?</div>',
    ):
        chunks.extend(re.findall(pat, body))
    hay = "\n".join(chunks) if chunks else body
    out = []
    seen = set()
    for m in re.finditer(
        r'<img\b([^>]*)>',
        hay,
        re.I,
    ):
        tag = m.group(0)
        src = ""
        sm = re.search(r'(?:src|data-src|data-lazy-src)=["\']([^"\']+)["\']', tag, re.I)
        if sm:
            src = abs_url(sm.group(1), page_url)
        if (not src or src.startswith("data:")) and "srcset" in tag.lower():
            ss = re.search(r'srcset=["\']([^"\']+)["\']', tag, re.I)
            if ss:
                first = ss.group(1).split(",")[0].strip().split()[0]
                src = abs_url(first, page_url)
        if not src or is_ad_or_chrome(src, tag):
            continue
        cls = (re.search(r'class=["\']([^"\']+)', tag, re.I) or [None, ""])[1]
        alt = (re.search(r'alt=["\']([^"\']*)', tag, re.I) or [None, ""])[1]
        if is_ad_or_chrome(cls + " " + alt):
            continue
        key = src.split("?")[0].lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(src)
    return out


OVERRIDE_PATH = ROOT / "data" / "image-overrides.json"


def load_image_overrides() -> dict:
    if not OVERRIDE_PATH.exists():
        return {}
    try:
        data = json.loads(OVERRIDE_PATH.read_text())
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def norm_title(title: str) -> str:
    return re.sub(r"\s+", " ", (title or "").strip().lower())[:80]


def norm_url(url: str) -> str:
    return (url or "").split("?")[0].rstrip("/")


def index_locked_covers(prev_items: list, overrides: dict) -> dict:
    """Map an admin cover by article URL and by headline.

    A later scan often gets a new Google News URL for the same story.
    The headline still finds the cover the admin set.
    """
    by_url = {}
    by_title = {}
    for url, img in (overrides or {}).items():
        if isinstance(img, str) and img:
            by_url[url] = img
            by_url[norm_url(url)] = img
    for it in prev_items or []:
        url = it.get("sourceUrl") or ""
        key = norm_url(url)
        img = ""
        if it.get("imageLocked") and it.get("image"):
            img = it["image"]
        elif url in by_url:
            img = by_url[url]
        elif key in by_url:
            img = by_url[key]
        if not img:
            continue
        if url:
            by_url[url] = img
        if key:
            by_url[key] = img
        title = norm_title(it.get("title") or "")
        if title:
            by_title[title] = img
    return {"by_url": by_url, "by_title": by_title}


def locked_cover(item: dict, locked: dict) -> str:
    if not item or not locked:
        return ""
    url = item.get("sourceUrl") or ""
    key = norm_url(url)
    title = norm_title(item.get("title") or "")
    by_url = locked.get("by_url") or {}
    by_title = locked.get("by_title") or {}
    return by_url.get(url) or by_url.get(key) or by_title.get(title) or ""


def apply_image_overrides(items: list, locked: dict | None = None) -> None:
    """Admin-designated covers always win over the crawl."""
    ov = load_image_overrides()
    if locked is None:
        locked = index_locked_covers([], ov)
    if not ov and not (locked.get("by_url") or locked.get("by_title")):
        return
    for it in items:
        img = locked_cover(it, locked)
        if not img:
            url = it.get("sourceUrl") or ""
            img = ov.get(url) or ov.get(norm_url(url)) or ""
        if img:
            it["image"] = img
            it["imageLocked"] = True
            print("  admin cover", (it.get("title") or "")[:40])


def is_site_stock(url: str) -> bool:
    u = (url or "").lower()
    return "image/carosal" in u or "fourthwavecoffee.org/image/" in u or "encrypted-tbn" in u


# A cover is used only when the image itself was fetched this run: an image, at least COVER_MIN_W x COVER_MIN_H,
# not a logo, ad or placeholder, and not the site's own stock photos (owner 2026-12-03: no stock library).
COVER_MIN_W, COVER_MIN_H = 400, 200
PLACEHOLDER_RE = re.compile(r"lh3\.googleusercontent\.com|gstatic\.com|news\.google\.com|bing\.com/th", re.I)
_cover_cache: dict = {}


def image_size(head: bytes):
    """Width and height from the first bytes of a PNG, GIF, JPEG or WebP; None when unknown."""
    import struct
    if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
        return struct.unpack(">II", head[16:24])
    if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
        return struct.unpack("<HH", head[6:10])
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP" and len(head) >= 30:
        kind = head[12:16]
        if kind == b"VP8X":
            return (int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1)
        if kind == b"VP8 ":
            w, h = struct.unpack("<HH", head[26:30])
            return (w & 0x3FFF, h & 0x3FFF)
        if kind == b"VP8L":
            bits = int.from_bytes(head[21:25], "little")
            return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    if head[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(head):
            if head[i] != 0xFF:
                i += 1
                continue
            marker = head[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack(">H", head[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", head[i + 5:i + 9])
                return (w, h)
            i += 2 + seg
    return None


def tidy_cover(url: str) -> str:
    """https, and the large size of a publisher thumbnail (Springer Nature w215h120 -> lw1200)."""
    url = unescape((url or "").strip())
    if url.startswith("//"):
        url = "https:" + url
    if url.startswith("http://"):
        url = "https://" + url[7:]
    return re.sub(r"(media\.springernature\.com)/(?:w\d+h\d+|lw\d+|m\d+)/", r"\1/lw1200/", url)


def fetch_image_head(url: str, limit: int = 65536):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/avif,image/webp,image/*,*/*;q=0.5"})
    with urllib.request.urlopen(req, timeout=12, context=CTX) as res:
        return res.status, (res.headers.get("Content-Type") or "").lower(), res.read(limit)


def check_cover(url: str) -> tuple[str, str]:
    """(usable url, "") or ("", why not)."""
    url = tidy_cover(url)
    if not url.startswith("https://"):
        return "", "no link"
    if url in _cover_cache:
        return _cover_cache[url]
    out = ("", "")
    if is_site_stock(url):
        out = ("", "site stock")
    elif PLACEHOLDER_RE.search(url):
        out = ("", "placeholder")
    elif is_ad_or_chrome(url):
        out = ("", "logo or ad")
    else:
        try:
            status, ctype, head = fetch_image_head(url)
            size = image_size(head)
            if status != 200 or not ctype.startswith("image/"):
                out = ("", f"not an image ({status} {ctype[:20]})")
            elif ctype.startswith("image/svg") or ctype.startswith("image/x-icon"):
                out = ("", "icon")
            elif size and (size[0] < COVER_MIN_W or size[1] < COVER_MIN_H):
                out = ("", f"too small {size[0]}x{size[1]}")
            elif not size and len(head) < 15000:
                out = ("", "too small")
            else:
                out = (url, "")
        except urllib.error.HTTPError as e:
            out = ("", f"publisher refused ({e.code})")
        except Exception as e:
            out = ("", "did not load: " + str(e)[:60])
    _cover_cache[url] = out
    return out


def cover_candidates(html: str, page_url: str, rss_img: str = "") -> list[str]:
    out = []
    for u in [rss_img, og_image(html)] + content_images(html, page_url)[:6]:
        if u and u not in out:
            out.append(u)
    return out


def norm_words(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", unescape(t or "").lower()).strip()


def same_story(a: str, b: str) -> bool:
    a, b = norm_words(a), norm_words(b)
    if not a or not b:
        return False
    if a == b or a.startswith(b[:60]) or b.startswith(a[:60]):
        return True
    wa, wb = set(a.split()), set(b.split())
    return len(wa) >= 4 and len(wb) >= 4 and len(wa & wb) / min(len(wa), len(wb)) >= 0.8


_feed_cache: dict = {}


def feed_items(url: str) -> list:
    if url not in _feed_cache:
        try:
            _feed_cache[url] = parse_feed(fetch(url), "")
        except Exception as e:
            print("  resolve feed fail", url, str(e)[:80])
            _feed_cache[url] = []
    return _feed_cache[url]


SCIENCE_X = ("phys.org", "medicalxpress.com", "techxplore.com")


def squash(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def publisher_hint(item: dict) -> None:
    """Stored items carry only Google's publisher name ("Comunicaffe International", "Science Daily").
    Find that source in sources.json and fill in its site and its own feeds."""
    if item.get("publisherUrl"):
        return
    name = squash(item.get("source"))
    for cat in SRC["categories"].values():
        for f in cat["feeds"]:
            site = f.get("gnews") or ""
            m = re.search(r"site:(\S+)", f.get("gnewsQuery") or "")
            site = site or (m.group(1) if m else "") or host_of(f.get("url") or "")
            fname = squash(f["name"])
            if name and fname and (name.startswith(fname) or fname.startswith(name) or name == squash(site.split(".")[0])):
                item["publisherUrl"] = "https://" + site if site else ""
                item.setdefault("resolveFeeds", f.get("resolveFeeds") or ([f["url"]] if f.get("url") else []))
                return


def resolve_gnews(item: dict) -> bool:
    """Swap a Google News link for the publisher's own article link, found on the publisher's side:
    its own feeds, its WordPress search, or Crossref for journal articles. Google's own page only ever
    carries the Google News logo, so an item that stays on news.google.com never gets a cover."""
    from urllib.parse import quote, urlparse
    title = item.get("title") or ""
    publisher_hint(item)
    for u in item.get("resolveFeeds") or []:
        for f in feed_items(u):
            if same_story(f["title"], title):
                item["sourceUrl"], item["feedImage"] = f["sourceUrl"], f.get("image") or ""
                return True
    host = urlparse(item.get("publisherUrl") or "").hostname or ""
    bare = host.replace("www.", "", 1)
    searches = []
    if bare in SCIENCE_X:
        searches.append(f"https://{bare}/rss-feed/search/?search={quote(title[:90])}")
    if host:
        searches.append(f"https://{host}/?s={quote(title[:90])}&feed=rss2")  # WordPress search feed
    for u in searches:
        for f in feed_items(u):
            if same_story(f["title"], title):
                item["sourceUrl"], item["feedImage"] = f["sourceUrl"], f.get("image") or ""
                return True
    if host:
        try:
            got = json.loads(fetch(f"https://{host}/wp-json/wp/v2/posts?search={quote(title[:90])}&per_page=5&_fields=link,title,jetpack_featured_media_url", tries=1))
            for x in got if isinstance(got, list) else []:
                if same_story((x.get("title") or {}).get("rendered") or "", title) and str(x.get("link", "")).startswith("http"):
                    item["sourceUrl"], item["feedImage"] = x["link"], x.get("jetpack_featured_media_url") or ""
                    return True
        except Exception:
            pass
    if host.endswith(("nature.com", "springer.com", "biomedcentral.com")):
        try:
            got = json.loads(fetch("https://api.crossref.org/works?rows=5&select=DOI,title&query.bibliographic=" + quote(title[:200]), tries=1))
            for x in got["message"]["items"]:
                if same_story((x.get("title") or [""])[0], title):
                    item["sourceUrl"] = "https://doi.org/" + x["DOI"]
                    return True
        except Exception:
            pass
    return False


def enrich_image(item: dict, locked: dict | None = None) -> dict:
    """Admin cover first. Otherwise the first image from the article itself that passes check_cover; "" if none."""
    url = item.get("sourceUrl") or ""
    admin = locked_cover(item, locked or {})
    if not admin:
        ov = load_image_overrides()
        admin = ov.get(url) or ov.get(norm_url(url)) or ""
    if admin:
        item["image"] = admin
        item["imageLocked"] = True
        return item
    title = (item.get("title") or "")[:48]
    if "news.google.com" in url:
        if not resolve_gnews(item):
            item["image"] = ""
            item["coverNote"] = "Google News link; the publisher's own page was not found"
            print("  cover none (unresolved Google News)", title)
            return item
        url = item["sourceUrl"]
        item.pop("viaGoogleNews", None)
        print("  resolved", title, "->", url[:70])
    first = [item.pop("feedImage", "") or "", item.get("image") or ""]
    why = []
    for cand in [u for u in first if u]:
        ok, reason = check_cover(cand)
        if ok:
            item["image"] = ok
            item.pop("coverNote", None)
            return item
        why.append(reason)
    html = ""
    if url.startswith("http"):
        try:
            html = fetch(url, timeout=12, tries=2)
        except Exception as e:
            why.append("article did not load: " + str(e)[:60])
    for cand in cover_candidates(html, url):
        ok, reason = check_cover(abs_url(cand, url))
        if ok:
            item["image"] = ok
            item.pop("coverNote", None)
            print("  cover", title)
            return item
        why.append(reason)
    item["image"] = ""
    item["coverNote"] = "; ".join(dict.fromkeys(w for w in why if w))[:200] or "no image on the article"
    print("  cover none", title, "|", item["coverNote"])
    return item


INTERNAL_KEYS = ("resolveFeeds", "publisherUrl", "feedImage", "_ts")


def has_cover(item: dict) -> bool:
    return bool(item.get("image"))


def parse_date(raw: str) -> datetime:
    raw = (raw or "").strip()
    if not raw:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


def local(tag: str) -> str:
    return tag.split("}", 1)[-1].lower()


def text(el) -> str:
    if el is None:
        return ""
    return "".join(el.itertext()).strip()


def parse_feed(xml: str, source: str) -> list[dict]:
    items = []
    xml = xml.lstrip("\ufeff \t\r\n")  # some feeds put whitespace before the XML declaration
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return items
    nodes = list(root.iter())
    entries = [n for n in nodes if local(n.tag) in {"item", "entry"}]
    for node in entries:
        title = link = desc = date_raw = enc = ""
        for child in list(node):
            t = local(child.tag)
            if t == "title" and not title:
                title = text(child)
            elif t == "link":
                href = child.attrib.get("href") or text(child)
                if href and not link:
                    link = href
            elif t in {"description", "summary", "content"} and not desc:
                desc = text(child)
            elif t in {"pubdate", "published", "updated", "date"} and not date_raw:
                date_raw = text(child)
            elif t in {"encoded"} and not desc:
                desc = text(child)
        raw = ET.tostring(node, encoding="unicode")
        image = img_from(raw, desc)
        title = strip_html(title)
        summary = strip_html(desc)[:280]
        if not title or not link:
            continue
        if not link.startswith("http"):
            continue
        items.append(
            {
                "title": title,
                "source": source,
                "sourceUrl": link.split("?")[0],
                "summary": summary,
                "image": image,
                "publishedAt": parse_date(date_raw).isoformat(),
                "_ts": parse_date(date_raw).timestamp(),
            }
        )
    return items


def gnews_url(query: str) -> str:
    from urllib.parse import quote_plus
    return "https://news.google.com/rss/search?q=" + quote_plus(query) + "&hl=en-US&gl=US&ceid=US:en"


def fetch_gnews(query: str, fallback_source: str) -> list[dict]:
    """Headlines from a Google News search. The publisher comes from the item's <source> tag. No summary or image."""
    try:
        root = ET.fromstring(fetch(gnews_url(query)).lstrip("\ufeff \t\r\n"))
    except ET.ParseError:
        return []
    out = []
    for node in root.iter("item"):
        title = link = date_raw = pub = pub_url = ""
        for child in list(node):
            t = local(child.tag)
            if t == "title" and not title:
                title = text(child)
            elif t == "link" and not link:
                link = text(child)
            elif t == "pubdate" and not date_raw:
                date_raw = text(child)
            elif t == "source" and not pub:
                pub = text(child)
                pub_url = child.attrib.get("url") or ""
        pub = pub or fallback_source
        if pub and title.endswith(" - " + pub):
            title = title[: -len(pub) - 3]
        title = strip_html(title)
        if not title or title.startswith("- ") or title == "-" or not link.startswith("http"):
            continue  # Google sometimes returns an empty or "- Publisher" headline
        out.append(
            {
                "title": title,
                "source": pub,
                "sourceUrl": link.split("?")[0],
                "summary": "",
                "image": "",
                "publishedAt": parse_date(date_raw).isoformat(),
                "_ts": parse_date(date_raw).timestamp(),
                "viaGoogleNews": True,
                "publisherUrl": pub_url,
            }
        )
    return out


def load_deleted(path: Path) -> list:
    if not path.exists():
        return []
    try:
        prev = json.loads(path.read_text())
        return prev.get("deleted") or []
    except Exception:
        return []


def host_of(url: str) -> str:
    from urllib.parse import urlparse
    try:
        return (urlparse(url).hostname or "").lower().replace("www.", "", 1)
    except Exception:
        return ""


def is_blacklisted(item: dict, blacklist: list) -> bool:
    host = host_of(item.get("sourceUrl") or "")
    blocked = {(h or "").lower().replace("www.", "", 1) for h in (blacklist or []) if h}
    return bool(host and host in blocked)


def is_blocked(item: dict, deleted: list) -> bool:
    url = str(item.get("sourceUrl") or "").split("?")[0].rstrip("/").lower()
    title = str(item.get("title") or "").lower()[:80]
    for d in deleted:
        du = str((d or {}).get("url") or (d or {}).get("sourceUrl") or "").split("?")[0].rstrip("/").lower()
        dt = str((d or {}).get("title") or "").lower()[:80]
        if url and du and url == du:
            return True
        if title and dt and title == dt:
            return True
    return False


def url_key(url: str) -> str:
    return str(url or "").split("?")[0].rstrip("/").lower()


def known_archive_urls() -> set[str]:
    path = ROOT / "data" / "archive.json"
    out: set[str] = set()
    if not path.exists():
        return out
    try:
        prev = json.loads(path.read_text())
    except Exception:
        return out
    for batch in prev.get("batches") or []:
        for it in batch.get("items") or []:
            k = url_key(it.get("sourceUrl") or "")
            if k:
                out.add(k)
    return out


def paged_url(url: str, page: int) -> str:
    if page <= 1:
        return url
    low = url.lower()
    if "paged=" in low or "/page/" in low:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}paged={page}"


def fetch_feed_pages(url: str, name: str, pages: int = 3) -> list[dict]:
    """Page 1 is the live feed. Extra pages pull unused older items from the same source."""
    out: list[dict] = []
    seen: set[str] = set()
    for page in range(1, max(1, pages) + 1):
        u = paged_url(url, page)
        try:
            got = parse_feed(fetch(u), name)
        except Exception:
            if page == 1:
                raise
            break
        added = 0
        for it in got:
            k = url_key(it.get("sourceUrl") or "")
            if not k or k in seen:
                continue
            seen.add(k)
            out.append(it)
            added += 1
        if page == 1:
            print(f"OK {name:24} {len(got):3}  {url}")
        elif added:
            print(f"OK {name:24} +{added:<2} older p{page}")
        if not got or (page > 1 and added == 0):
            break
    return out


def load_prev_signal_items() -> list:
    path = ROOT / "data" / "signals.json"
    if not path.exists():
        return []
    try:
        prev = json.loads(path.read_text())
    except Exception:
        return []
    items = prev.get("items") if isinstance(prev, dict) else None
    return items if isinstance(items, list) else []


def crawl(deleted: list | None = None) -> dict:
    deleted = deleted or []
    blacklist = SRC.get("blacklist") or []
    known = known_archive_urls()
    locked = index_locked_covers(load_prev_signal_items(), load_image_overrides())
    extra_pages = int(SRC.get("olderPages", 3) or 3)
    picked = {}
    spare = []
    log = []
    for cat_id, cat in SRC["categories"].items():
        pool = []
        for feed in cat["feeds"]:
            url = feed.get("url") or "google-news"
            name = feed["name"]
            if feed.get("disabled"):
                log.append({"ok": False, "source": name, "error": "disabled: " + str(feed.get("disabled")), "url": url})
                print(f"SKIP {name:22} disabled  {url}")
                continue
            if host_of(url) and host_of(url) in {
                (h or "").lower().replace("www.", "", 1) for h in blacklist if h
            }:
                log.append({"ok": False, "source": name, "error": "blacklist", "url": url})
                print(f"SKIP {name:22} blacklist  {url}")
                continue
            try:
                if feed.get("gnewsQuery"):
                    got = fetch_gnews(feed["gnewsQuery"], name)
                    for g in got:
                        g["resolveFeeds"] = feed.get("resolveFeeds") or []
                    log.append({"ok": True, "source": name, "n": len(got), "url": "google-news", "via": "google-news"})
                    print(f"GNEWS {name:21} {len(got):3}")
                else:
                    got = fetch_feed_pages(url, name, extra_pages)
                    log.append({"ok": True, "source": name, "n": len(got), "url": url})
                words = [w.lower() for w in (feed.get("keywords") or [])]
                if words:
                    got = [g for g in got if any(w in (g["title"] + " " + g.get("summary", "")).lower() for w in words)]
                bad = [w.lower() for w in (feed.get("exclude") or [])]
                if bad:
                    got = [g for g in got if not any(w in g["title"].lower() for w in bad)]
                pool.extend(got)
            except Exception as e:
                err = str(e)[:160]
                # Some sites refuse GitHub's cloud addresses. Fall back to Google News headlines for that site.
                site = feed.get("gnews")
                if site:
                    try:
                        got = fetch_gnews("site:" + site + " when:7d", name)
                        for g in got:
                            g["source"] = name
                            g["resolveFeeds"] = [url] + (feed.get("resolveFeeds") or [])
                        pool.extend(got)
                        log.append({"ok": True, "source": name, "n": len(got), "url": url, "via": "google-news", "directError": err})
                        print(f"GNEWS {name:21} {len(got):3}  (direct failed: {err})")
                        continue
                    except Exception as e2:
                        err += " | google news: " + str(e2)[:80]
                log.append({"ok": False, "source": name, "error": err, "url": url})
                print(f"FAIL {name:22} {err}")
        pool.sort(key=lambda x: x["_ts"], reverse=True)
        seen = set()
        unused = []
        skip = ("shipping update", "check your email", "sponsored")
        pick_n = SRC.get("pickCount", 2)
        # Nothing older than maxAgeDays is shown: better fewer cards than stale ones.
        max_age = float(SRC.get("maxAgeDays", 21)) * 86400
        now_ts = time.time()
        for it in pool:
            if now_ts - it["_ts"] > max_age:
                continue
            key = it["title"].lower()[:80]
            if key in seen:
                continue
            if any(s in key for s in skip):
                continue
            if is_blocked(it, deleted):
                continue
            if is_blacklisted(it, blacklist):
                continue
            if url_key(it.get("sourceUrl") or "") in known:
                continue
            seen.add(key)
            item = {k: v for k, v in it.items() if k != "_ts"}
            item["category"] = cat_id
            item["categoryLabel"] = cat["label"]
            item["_ts"] = it["_ts"]
            unused.append(item)
            if len(unused) >= pick_n + 10:
                break
        top = []
        rest = []
        for item in unused:
            if len(top) >= pick_n:
                rest.append(item)
                continue
            enrich_image(item, locked)
            if not has_cover(item):
                continue  # better the next story with its own photo than a card without one
            item.pop("_ts", None)
            item["id"] = f"{cat_id}-{len(top)+1}"
            top.append(item)
        picked[cat_id] = top
        spare.extend(rest)
    # A category with too few fresh articles hands its empty slots to the freshest spare articles from any category,
    # so the day still has up to pickCount x categories cards, none older than maxAgeDays.
    want = pick_n * len(SRC["categories"]) - sum(len(v) for v in picked.values())
    spare.sort(key=lambda x: x["_ts"], reverse=True)
    per_source = {}
    for lst in picked.values():
        for it in lst:
            per_source[it.get("source")] = per_source.get(it.get("source"), 0) + 1
    chosen = []
    for item in spare:
        if len(chosen) >= max(0, want):
            break
        if per_source.get(item.get("source"), 0) >= pick_n:  # one outlet never fills the whole day
            continue
        enrich_image(item, locked)
        if not has_cover(item):
            continue
        per_source[item.get("source")] = per_source.get(item.get("source"), 0) + 1
        chosen.append(item)
    for item in chosen:
        item.pop("_ts", None)
        cat_id = item["category"]
        item["id"] = f"{cat_id}-{len(picked[cat_id]) + 1}"
        picked[cat_id].append(item)
    items = [
        dict({k: v for k, v in it.items() if k not in INTERNAL_KEYS}, rank=i)
        for i, it in enumerate(
            (it for cat in SRC["categories"] for it in picked.get(cat, [])),
            start=1,
        )
    ]
    apply_image_overrides(items, locked)
    by = {cat: [] for cat in SRC["categories"]}
    for it in items:
        by.setdefault(it.get("category") or "industry", []).append(it)
    batch = {
        "scannedAt": datetime.now(timezone.utc).isoformat(),
        "categories": {k: v["label"] for k, v in SRC["categories"].items()},
        "items": items,
        "byCategory": by,
        "deleted": deleted,
        "log": log,
    }
    return batch


def pacific_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Los_Angeles"))
    except Exception:
        return datetime.now(timezone.utc)


def pacific_day(raw) -> str:
    """YYYY-MM-DD of an ISO time in America/Los_Angeles; '' when it does not parse."""
    try:
        dt = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    except Exception:
        return ""


def scanned_pacific_date(path: Path):
    """Pacific calendar date of the batch in data/signals.json, or None."""
    if not path.exists():
        return None
    try:
        prev = json.loads(path.read_text())
        raw = prev.get("scannedAt") or ""
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("America/Los_Angeles")).date()
    except Exception:
        return None


CAT_LABEL = {
    "industry": "Industry",
    "science": "Science",
    "reviews": "Reviews",
    "origin": "Origin",
    "editorial": "Editorial",
}


def key_points(summary: str, max_points: int = 4) -> list[str]:
    text = strip_html(summary or "")
    if not text:
        return []
    skip = re.compile(r"subscribe|sign up|click here|read more|the post .+ appeared first", re.I)
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 25]
    out = [p for p in parts if not skip.search(p)][:max_points]
    if out:
        return out
    if skip.search(text) and len(text) < 120:
        return []
    return [text[:160] + ("…" if len(text) > 160 else "")]


def build_editorial_draft(batch: dict) -> dict:
    """CoC-shaped outline brief. Not live. Scan never writes editorial.data.js."""
    day = pacific_now()
    date_str = day.strftime("%Y-%m-%d")
    items = batch.get("items") or []
    headlines = []
    lines = [
        "EDITORIAL BRIEF (outline only — not for publication as-is)",
        "Publish date: " + date_str,
        "Instruction: Use the titles and key points below to write the final ~300-word Fourth Wave editorial. Replace this entire brief with your finished prose before publishing.",
        "",
        "— Selected articles of the day (" + str(len(items)) + ") —",
        "",
    ]
    if not items:
        lines.append("(No articles available. Run Scan feeds first, then re-run Editorial Draft.)")
        lines.append("")
    for i, it in enumerate(items, 1):
        cat = CAT_LABEL.get(it.get("category") or "", it.get("categoryLabel") or "General")
        title = str(it.get("title") or "").strip()
        source = str(it.get("source") or "").strip()
        url = str(it.get("sourceUrl") or "").strip()
        summary = str(it.get("summary") or "")
        kps = key_points(summary)
        headlines.append(
            {
                "title": title,
                "source": source,
                "category": it.get("category") or "",
                "sourceUrl": url,
                "summary": strip_html(summary)[:280],
                "image": it.get("image") or "",
                "keyPoints": kps,
            }
        )
        lines.append(f"{i}. [{cat}] {title}")
        if source:
            lines.append("   Source: " + source)
        if url:
            lines.append("   URL: " + url)
        lines.append("   Key points:")
        if kps:
            for kp in kps:
                lines.append("   • " + kp)
        else:
            lines.append("   • (No summary on file — open URL and note 2–3 facts before writing.)")
        lines.append("")
    cats = []
    for h in headlines:
        lb = CAT_LABEL.get(h["category"], h["category"] or "General")
        if lb not in cats:
            cats.append(lb)
    if cats:
        lines.append("— Categories present —")
        lines.append(" · ".join(cats))
        lines.append("")
    lines.append("— Admin checklist —")
    lines.append("• Draft original title + short subtitle within 10 words")
    lines.append("• Write body (~280–320 words) in Fourth Wave voice")
    body = "\n".join(lines)
    paras = [p.strip() for p in re.split(r"\n\n+", body) if p.strip()]
    first_img = next((h for h in headlines if h.get("image")), {})
    return {
        "id": "ed_" + date_str,
        "publishDate": date_str,
        "status": "draft",
        "draftKind": "outline",
        "formId": "outline_brief",
        "themeId": "outline",
        "title": "Editorial brief — " + date_str,
        "dek": "Outline of selected article titles and key points for admin to write the final editorial.",
        "heroImage": first_img.get("image") or "",
        "heroCredit": first_img.get("source") or "",
        "heroSource": first_img.get("source") or "",
        "heroSourceUrl": first_img.get("sourceUrl") or "",
        "authorName": "Dr. Wallace Lynch",
        "authorTitle": "Editor in Chief",
        "paragraphs": paras,
        "body": body,
        "wordCount": len(body.split()),
        "headlines": headlines,
        "fromScan": batch.get("scannedAt"),
    }




def merge_archive(batch: dict) -> None:
    """Append today's live batch to data/archive.json. Scan never writes editorial.data.js."""
    path = ROOT / "data" / "archive.json"
    prev = {"batches": []}
    if path.exists():
        try:
            prev = json.loads(path.read_text())
        except Exception:
            prev = {"batches": []}
    slim = []
    for it in batch.get("items") or []:
        slim.append(
            {
                "id": it.get("id"),
                "title": it.get("title"),
                "source": it.get("source"),
                "sourceUrl": it.get("sourceUrl"),
                "summary": it.get("summary"),
                "image": it.get("image") or "",
                "imageLocked": bool(it.get("imageLocked")),
                "publishedAt": it.get("publishedAt"),
                "category": it.get("category"),
                "categoryLabel": it.get("categoryLabel"),
            }
        )
    scanned = batch.get("scannedAt") or ""
    batch_id = "auto_" + scanned.replace(":", "-")[:19]
    entry = {"batchId": batch_id, "scannedAt": scanned, "items": slim}
    # CoC scan-crawler.js rule: replace only today's auto_* scan batch; keep every older batch and every
    # editorial_* batch. Fourth Wave's day is the Pacific day (the same day the editorial draft uses).
    today = pacific_day(scanned)
    batches = [
        b
        for b in (prev.get("batches") or [])
        if not (pacific_day(b.get("scannedAt")) == today and str(b.get("batchId") or "").startswith("auto_"))
    ]
    batches.insert(0, entry)
    # No cutoff: full history, as CoC saveArchive keeps it.
    path.write_text(json.dumps({"batches": batches}, indent=2, ensure_ascii=False) + "\n")


def load_js_object(path: Path, marker: str) -> dict:
    if not path.exists():
        return {}
    text = path.read_text()
    i = text.find(marker)
    if i < 0:
        return {}
    i = text.find("{", i)
    if i < 0:
        return {}
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[i:])
    except Exception:
        return {}
    return obj if isinstance(obj, dict) else {}


def keep_admin_hero(draft: dict) -> dict:
    """Do not put the scan's first-article image back over a hero the admin set."""
    date = draft.get("publishDate") or ""
    prev = {}
    path = ROOT / "data" / "editorial-draft.json"
    if path.exists():
        try:
            loaded = json.loads(path.read_text())
            if isinstance(loaded, dict):
                prev = loaded
        except Exception:
            prev = {}
    published = load_js_object(ROOT / "editorial.data.js", "window.EDITORIAL =")
    source = None
    if prev.get("publishDate") == date and prev.get("heroLocked") and prev.get("heroImage"):
        source = prev
    elif published.get("publishDate") == date and published.get("heroImage"):
        source = published
    if not source:
        return draft
    draft["heroImage"] = source.get("heroImage") or ""
    draft["heroCredit"] = source.get("heroCredit") or draft.get("heroCredit") or ""
    draft["heroSource"] = source.get("heroSource") or draft.get("heroSource") or ""
    draft["heroSourceUrl"] = source.get("heroSourceUrl") or draft.get("heroSourceUrl") or ""
    draft["heroLocked"] = True
    return draft


def write_editorial_draft(draft: dict) -> None:
    path = ROOT / "data" / "editorial-draft.json"
    path.write_text(json.dumps(draft, indent=2, ensure_ascii=False) + "\n")
    js = (
        "window.EDITORIAL_DRAFT = "
        + json.dumps(draft, ensure_ascii=False)
        + ";\n"
    )
    (ROOT / "editorial.draft.js").write_text(js)


def is_own_editorial(item: dict) -> bool:
    return item.get("category") == "editorial" or "Fourth Wave Coffee" in str(item.get("source") or "")


def repair_covers(items: list) -> dict:
    """Re-check every stored cover; a failing one is replaced from the article itself or cleared.
    Admin-locked covers and our own editorials are left as they are."""
    n = {"kept": 0, "fixed": 0, "none": 0, "admin": 0}
    for it in items:
        if it.get("imageLocked") or is_own_editorial(it):
            n["admin"] += 1
            continue
        ok, _ = check_cover(it.get("image") or "") if it.get("image") else ("", "")
        if ok and "news.google.com" not in (it.get("sourceUrl") or ""):
            it["image"] = ok
            it.pop("coverNote", None)
            n["kept"] += 1
            continue
        it["image"] = ""
        enrich_image(it)
        for k in INTERNAL_KEYS:
            it.pop(k, None)
        n["fixed" if it.get("image") else "none"] += 1
    return n


def repair_stored_covers() -> None:
    sig_path, arc_path = ROOT / "data" / "signals.json", ROOT / "data" / "archive.json"
    sig = json.loads(sig_path.read_text())
    arc = json.loads(arc_path.read_text())
    print("signals:", repair_covers(sig.get("items") or []))
    for lst in (sig.get("byCategory") or {}).values():
        by_id = {it.get("id"): it for it in sig.get("items") or []}
        lst[:] = [by_id.get(it.get("id"), it) for it in lst]
    print("archive:", repair_covers([it for b in arc.get("batches") or [] for it in b.get("items") or []]))
    sig_path.write_text(json.dumps(sig, indent=2, ensure_ascii=False) + "\n")
    (ROOT / "signals.data.js").write_text("window.SIGNALS = " + json.dumps(sig, ensure_ascii=False) + ";\n")
    arc_path.write_text(json.dumps(arc, indent=2, ensure_ascii=False) + "\n")


def draft_if_due() -> dict | None:
    """Daily Editorial Draft job (CoC editorial-draft.yml pattern). The scan never writes the draft.
    Writes today's Pacific outline once, from a batch scanned today; never replaces an existing draft for today."""
    today = pacific_now().date()
    sig = ROOT / "data" / "signals.json"
    if scanned_pacific_date(sig) != today:
        print("Skip draft: no scan yet for", today.isoformat(), "(America/Los_Angeles)")
        return None
    prev = ROOT / "data" / "editorial-draft.json"
    if prev.exists():
        try:
            if json.loads(prev.read_text()).get("publishDate") == today.isoformat():
                print("Draft already exists for", today.isoformat())
                return None
        except Exception:
            pass
    batch = json.loads(sig.read_text())
    draft = keep_admin_hero(build_editorial_draft(batch))
    write_editorial_draft(draft)
    print("draft", draft["id"], "from", len(batch.get("items") or []), "items")
    return draft


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft", action="store_true", help="Daily Editorial Draft job: write today's outline if due")
    ap.add_argument("--repair-covers", action="store_true", help="Re-check stored covers in signals and archive")
    args = ap.parse_args()
    if args.repair_covers:
        repair_stored_covers()
        return
    if args.draft:
        draft_if_due()
        return
    # Auto-Scan News job (CoC scan.yml + scan-crawler.js pattern): every run scans,
    # replaces today's batch, keeps history, and never writes the editorial draft.
    out_json = ROOT / "data" / "signals.json"
    batch = crawl(load_deleted(out_json))
    if not batch.get("items"):
        print("No articles found from any feed.", file=sys.stderr)
        sys.exit(1)
    (ROOT / "data").mkdir(exist_ok=True)
    out_json.write_text(json.dumps(batch, indent=2, ensure_ascii=False) + "\n")
    js = "window.SIGNALS = " + json.dumps(batch, ensure_ascii=False) + ";\n"
    (ROOT / "signals.data.js").write_text(js)
    merge_archive(batch)
    print("wrote", len(batch["items"]), "items")


if __name__ == "__main__":
    main()
