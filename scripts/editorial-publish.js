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
  function archiveWithEditorial(archive, prev, max) {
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
    out.batches = batches.slice(0, max || 45);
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

  var api = {
    historyForPublish: historyForPublish,
    parseEditorialData: parseEditorialData,
    archiveWithEditorial: archiveWithEditorial,
    stampEditorialSrc: stampEditorialSrc,
    stampToken: stampToken,
    coverLocks: coverLocks,
  };
  if (root) root.EditorialPublish = api;
  if (typeof module === "object" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : typeof globalThis !== "undefined" ? globalThis : null);
