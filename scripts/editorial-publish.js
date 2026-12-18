/* Pure rules for one editorial publish. No network. */
(function (root) {
  function dayOf(ed) {
    return String((ed && ed.publishDate) || "").slice(0, 10);
  }

  function hasProse(ed) {
    if (!ed) return false;
    if (ed.paragraphs && ed.paragraphs.length) return true;
    return !!String(ed.body || "").trim();
  }

  /* History after a publish, as on CoC: one date is one essay. A publish on a date that already
     has an essay replaces it (the replaced text stays in git history). The essay that leaves the
     homepage goes to the front of the history. */
  function historyForPublish(live, history, next, slim) {
    var nextDay = dayOf(next);
    var hist = (history || []).slice();
    var liveDay = dayOf(live);
    if (hasProse(live) && liveDay && liveDay !== nextDay) {
      hist = hist.filter(function (h) {
        return dayOf(h) !== liveDay;
      });
      hist.unshift(typeof slim === "function" ? slim(live) : live);
    }
    hist = hist.filter(function (h) {
      return dayOf(h) !== nextDay;
    });
    return hist.slice(0, 60);
  }

  /* Reads editorial.data.js as it is on main (never the copy this page loaded, which can be
     an older version from the Pages cache). Lines are written by the editor and by
     scripts/generate-editorial-pages.py: "window.EDITORIAL = {...};" and
     "window.EDITORIAL_HISTORY = [...];". */
  function parseEditorialData(text) {
    var src = String(text || "");
    var live = src.match(/^window\.EDITORIAL = (\{.*\});\s*$/m);
    var hist = src.match(/^window\.EDITORIAL_HISTORY = (\[.*\]);\s*$/m);
    if (!live) throw new Error("editorial.data.js on main has no window.EDITORIAL line");
    return { live: JSON.parse(live[1]), history: hist ? JSON.parse(hist[1]) : [] };
  }

  /* The essay that leaves the homepage becomes one Editorial card in data/archive.json.
     Works on the archive as it is on main, so a batch the daily scan added is kept. */
  function archiveWithEditorial(archive, prev) {
    var out = archive && Array.isArray(archive.batches) ? archive : { batches: [] };
    if (!prev || !prev.publishDate || !prev.title) return out;
    var id = "editorial_" + prev.publishDate;
    var card = {
      id: id,
      rank: 0,
      title: prev.title,
      category: "editorial",
      categoryLabel: "Editorial",
      summary: prev.dek || "",
      image: prev.heroImage || "",
      source: "Fourth Wave Coffee · Editorial",
      sourceUrl: "https://fourthwavecoffee.org/e/" + prev.publishDate + ".html",
      isEditorialArchive: true,
      publishDate: prev.publishDate,
    };
    var batches = out.batches.filter(function (b) {
      return b.batchId !== id;
    });
    batches.unshift({
      batchId: id,
      scannedAt: new Date().toISOString(),
      kind: "editorial_archive",
      items: [card],
    });
    out.batches = batches; /* full history, as CoC keeps it */
    return out;
  }

  function stampEditorialSrc(html, token) {
    var safe = String(token || "").replace(/[^0-9A-Za-z]/g, "");
    if (!safe) return String(html || "");
    return String(html || "").replace(
      /(<script\b[^>]*\ssrc=["'])editorial\.data\.js(?:\?v=[^"']*)?(["'])/g,
      "$1editorial.data.js?v=" + safe + "$2"
    );
  }

  function stampToken(now) {
    return String(now == null ? Date.now() : now);
  }

  /* Latest Beat publish (owner 2026-12-18): admin cover locks only grow. The file on main is kept and
     today's covers are added or replace the same address; a publish never drops an older lock. */
  function coverLocks(onMain, items) {
    var out = {};
    if (onMain && typeof onMain === "object" && !Array.isArray(onMain)) {
      Object.keys(onMain).forEach(function (k) {
        if (k && typeof onMain[k] === "string" && onMain[k]) out[k] = onMain[k];
      });
    }
    (items || []).forEach(function (it) {
      if (it && it.sourceUrl && it.image) out[it.sourceUrl] = it.image;
    });
    return out;
  }

  /* The Pacific calendar day (YYYY-MM-DD) of an ISO time; "" when it does not parse. */
  function pacificDay(iso) {
    var d = new Date(iso || "");
    if (isNaN(d.getTime())) return "";
    return d.toLocaleDateString("en-CA", { timeZone: "America/Los_Angeles" });
  }

  function urlKey(url) {
    return String(url || "").split("?")[0].replace(/\/+$/, "").toLowerCase();
  }

  function slimBeat(it) {
    return {
      id: it.id,
      title: it.title,
      source: it.source,
      sourceUrl: it.sourceUrl,
      summary: it.summary,
      image: it.image || "",
      imageLocked: !!it.imageLocked,
      publishedAt: it.publishedAt,
      category: it.category,
      categoryLabel: it.categoryLabel,
    };
  }

  /* A scan batch goes into the archive the CoC way: it replaces that Pacific day's auto_* batch, every other batch stays. */
  function mergeScanBatch(archive, batch) {
    var out = archive && Array.isArray(archive.batches) ? archive : { batches: [] };
    var scanned = (batch && batch.scannedAt) || new Date().toISOString();
    var day = pacificDay(scanned);
    var batches = out.batches.filter(function (b) {
      return !(String(b.batchId || "").indexOf("auto_") === 0 && pacificDay(b.scannedAt) === day);
    });
    batches.unshift({
      batchId: "auto_" + scanned.replace(/:/g, "-").slice(0, 19),
      scannedAt: scanned,
      items: ((batch && batch.items) || []).map(slimBeat),
    });
    out.batches = batches;
    return out;
  }

  /* Latest Beat publish (owner 2026-12-18): the files are built from main at the commit, never from the copy the page
     opened with. onMain = { signals, archive, locks } read from main; page = { data, archive } from the editor.
     Stale (main has a newer scan than the page) -> { stale: true }, nothing is written. */
  function beatPublish(onMain, page) {
    var mainSig = (onMain && onMain.signals) || {};
    var data = JSON.parse(JSON.stringify((page && page.data) || { items: [] }));
    var mainAt = new Date(mainSig.scannedAt || 0).getTime() || 0;
    var pageAt = new Date(data.scannedAt || 0).getTime() || 0;
    if (pageAt < mainAt) return { stale: true };
    var deleted = [];
    var seen = {};
    (mainSig.deleted || []).concat(data.deleted || []).forEach(function (d) {
      var k = urlKey(d && d.url) || "t:" + String((d && d.title) || "").toLowerCase();
      if (!d || seen[k]) return;
      seen[k] = true;
      deleted.push(d);
    });
    var gone = {};
    deleted.forEach(function (d) {
      if (d.url) gone[urlKey(d.url)] = true;
    });
    data.deleted = deleted;
    delete data.log;
    var keep = function (it) {
      return !gone[urlKey(it && it.sourceUrl)];
    };
    data.items = (data.items || []).filter(keep);
    Object.keys(data.byCategory || {}).forEach(function (c) {
      data.byCategory[c] = (data.byCategory[c] || []).filter(keep);
    });
    var locks = coverLocks(onMain && onMain.locks, data.items);
    var edited = {};
    (((page && page.archive) || {}).batches || []).forEach(function (b) {
      (b.items || []).forEach(function (it) {
        edited[b.batchId + "\u0000" + it.id] = it;
      });
    });
    var base = JSON.parse(JSON.stringify((onMain && onMain.archive) || { batches: [] }));
    if (!Array.isArray(base.batches)) base.batches = [];
    if (pageAt > mainAt) base = mergeScanBatch(base, data);
    base.batches.forEach(function (b) {
      b.items = (b.items || [])
        .map(function (it) {
          var mine = edited[b.batchId + "\u0000" + it.id];
          return mine ? JSON.parse(JSON.stringify(mine)) : it;
        })
        .filter(function (it) {
          return !gone[urlKey(it.sourceUrl)];
        });
      b.items.forEach(function (it) {
        if (it.sourceUrl && locks[it.sourceUrl]) it.image = locks[it.sourceUrl];
      });
    });
    return { stale: false, signals: data, archive: base, locks: locks };
  }

  var api = {
    historyForPublish: historyForPublish,
    parseEditorialData: parseEditorialData,
    archiveWithEditorial: archiveWithEditorial,
    stampEditorialSrc: stampEditorialSrc,
    stampToken: stampToken,
    coverLocks: coverLocks,
    pacificDay: pacificDay,
    mergeScanBatch: mergeScanBatch,
    beatPublish: beatPublish,
  };
  if (root) root.EditorialPublish = api;
  if (typeof module === "object" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : typeof globalThis !== "undefined" ? globalThis : null);
