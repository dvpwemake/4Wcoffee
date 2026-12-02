/* Which shop SKUs are bagged coffee (owner 2026-12-01): the Buy Coffee catalog lists only bags of
   roasted coffee, 16 oz / 1 lb or smaller. Mugs, cups, gear, filters, apparel, tea, pods, instant,
   concentrate, subscriptions, sample boxes, bundles, gift cards and courses are filtered out.
   Pure rules, no network. Used by editor.js (Rescan shops) and scripts/test_bagged_coffee.js. */
(function (root) {
  var MAX_BAG_GRAMS = 454; // 16 oz / 1 lb

  /* A title naming one of these is not a bag of coffee. Word boundaries keep coffee names safe
     ("Sunset" is not "set", "Peacemaker" is not "maker", "Swiss Water" is not listed). */
  var NOT_IN_TITLE = new RegExp(
    "\\b(" +
      [
        "mugs?", "cold cup", "tumblers?", "tumblr", "glass(es)?", "bottles?", "thermos", "flasks?",
        "carafes?", "decanters?", "servers?", "coffee pots?", "pots?", "canisters?", "kettles?",
        "grinders?", "machines?", "makers?", "brewers?", "drippers?", "drip assist", "scales?",
        "press", "aeropress", "filters", "paper filters?", "filter papers?", "tampers?", "puqpress",
        "kits?", "sets?", "bundles?", "sample box", "coffee box", "gift box", "box set", "boxed",
        "samplers?", "samples?", "subscriptions?", "club", "vip", "gift ?cards?", "cards?",
        "courses?", "class(es)?", "training", "workshops?", "latte art", "brewing", "extraction",
        "sauces?", "syrups?", "pumps?", "teas?", "tea bags?", "matcha", "tisane", "saffron", "qishr",
        "husks?", "cascara", "k[- ]?cups?", "pods?", "capsules?", "instant", "concentrate",
        "ready to drink", "rtd", "cans", "water minerals", "minerals", "jute", "used", "merch",
        "apparel", "clothing", "shirts?", "t-shirts?", "tees?", "crewnecks?", "sweatshirts?",
        "hoodies?", "hats?", "caps?", "beanies?", "bandanas?", "socks?", "totes?", "aprons?",
        "stickers?", "patch(es)?", "pins?", "posters?", "prints?", "candles?", "soap", "tattoo",
        "family bag", "first sip", "coffee explorer", "monthly", "extracts?", "quick view",
      ].join("|") +
      ")\\b|\\b\\d+\\s*[x×]\\s*\\d+\\b",
    "i"
  );

  /* A shop product type naming one of these is not a bag of coffee. */
  var NOT_IN_TYPE = /\b(gear|wares|accessor(y|ies)|merch|merchandise|clothing|apparel|cups?|mugs?|drinkware|drippers?|pour over|french press(es)?|aeropress(es)?|storage|scales?|digital scales?|kettles?|grinders?|brewers?|servers?|machines?|espresso machines?|equipment|brew sets?|filters?|coffee filters?|water minerals|coffee decanters?|gift cards?|subscriptions?|sample box(es)?|coffee bundles?|bundles?|wholesale|food items?|courses?|classes|teas?|matcha|saffron|switch)\b/i;

  /* Evidence that a product is a bag of coffee. */
  var GRIND_OPTION = /grind|ground|format|style|brew|preparation/i;
  var GRIND_VALUE = /whole ?bean|ground|espresso|drip|french press|filter|pour ?over|chemex|v60|aeropress|cold brew|moka|turkish|percolator/i;
  var BEAN_TYPE = /\b(beans?|whole ?bean|retail coffee|coffee|single origin|blends?|espresso|decaf|roasted coffee)\b/i;
  var COFFEE_WORDS = /\b(coffee|roast|roasted|blend|beans?|espresso|decaf|arabica|gesha|geisha|bourbon|peaberry|natural|washed|honey|anaerobic|single origin|ethiopia|kenya|colombia|guatemala|honduras|peru|brazil|rwanda|burundi|uganda|mexico|yemen|yemeni|tanzania|costa rica|el salvador|nicaragua|panama|sumatra|indonesia|java|papua|ecuador|bolivia|congo|india|yunnan|thailand|vietnam|haiti|jamaica|kona|hawaii|puerto rico|dominican)\b/i;

  /* Grams in text such as "12oz", "310 g", "2 lb", "5lbs", "1 kg"; null when there is no weight. */
  function gramsIn(text) {
    var m = String(text || "").match(/(\d+(?:\.\d+)?)\s*(oz|ounces?|lbs?|pounds?|kg|kilos?|g|grams?)\b/i);
    if (!m) return null;
    var n = parseFloat(m[1]);
    var unit = m[2].toLowerCase();
    if (unit.indexOf("oz") === 0 || unit.indexOf("ounce") === 0) return n * 28.3495;
    if (unit.indexOf("lb") === 0 || unit.indexOf("pound") === 0) return n * 453.592;
    if (unit.indexOf("k") === 0) return n * 1000;
    return n;
  }

  function titleProblem(title, type) {
    var t = String(title || "");
    var m = t.match(NOT_IN_TITLE);
    if (m) return "not bagged coffee (" + m[0].toLowerCase() + ")";
    var ty = String(type || "");
    var mt = ty.match(NOT_IN_TYPE);
    if (mt) return "not bagged coffee (type " + ty + ")";
    var g = gramsIn(t);
    if (g != null && g > MAX_BAG_GRAMS + 1) return "bag over 1 lb";
    return "";
  }

  /* One shop product: { title, type, tags, options: [{ name, values }], variants: [{ title, price }] }.
     Returns { ok, reason, variant } where variant is the index of the bag to list (the largest bag
     of 16 oz or less, or the first variant when the shop gives no weights). */
  function classify(p) {
    var problem = titleProblem(p.title, p.type);
    if (problem) return { ok: false, reason: problem, variant: -1 };
    var options = p.options || [];
    var variants = p.variants && p.variants.length ? p.variants : [{ title: "" }];
    var grind = options.some(function (o) {
      return GRIND_OPTION.test(o.name || "") && (o.values || []).some(function (v) {
        return GRIND_VALUE.test(v);
      });
    });
    var weights = variants.map(function (v) {
      return gramsIn(v.title);
    });
    var weighed = weights.some(function (g) {
      return g != null;
    });
    var evidence = grind || weighed || BEAN_TYPE.test(p.type || "") || COFFEE_WORDS.test(p.title || "");
    if (!evidence) return { ok: false, reason: "not bagged coffee (no grind, size or coffee word)", variant: -1 };
    if (!weighed) return { ok: true, reason: "", variant: 0 };
    var best = -1;
    weights.forEach(function (g, i) {
      if (g != null && g <= MAX_BAG_GRAMS + 1 && (best === -1 || g > weights[best])) best = i;
    });
    if (best === -1) return { ok: false, reason: "bag over 1 lb", variant: -1 };
    return { ok: true, reason: "", variant: best };
  }

  /* A Shopify products.json product. */
  function fromShopify(p) {
    return {
      title: p.title || "",
      type: p.product_type || "",
      options: (p.options || []).map(function (o) {
        return { name: o.name || "", values: o.values || [] };
      }),
      variants: (p.variants || []).map(function (v) {
        return { title: v.title || "", price: v.price };
      }),
    };
  }

  /* A Squarespace ?format=json item (variants carry attributes such as Size and Grind). */
  function fromSquarespace(it) {
    var sc = it.structuredContent || {};
    var vs = sc.variants || [];
    var names = {};
    vs.forEach(function (v) {
      Object.keys(v.attributes || {}).forEach(function (k) {
        (names[k] = names[k] || []).push(String(v.attributes[k]));
      });
    });
    return {
      title: it.title || it.name || "",
      type: "",
      options: Object.keys(names).map(function (k) {
        return { name: k, values: names[k] };
      }),
      variants: vs.map(function (v) {
        var a = v.attributes || {};
        return {
          title: Object.keys(a).map(function (k) { return a[k]; }).join(" / "),
          price: typeof v.price === "number" ? v.price / 100 : v.price,
        };
      }),
    };
  }

  var api = {
    MAX_BAG_GRAMS: MAX_BAG_GRAMS,
    gramsIn: gramsIn,
    titleProblem: titleProblem,
    classify: classify,
    fromShopify: fromShopify,
    fromSquarespace: fromSquarespace,
  };
  if (root) root.BaggedCoffee = api;
  if (typeof module === "object" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : typeof globalThis !== "undefined" ? globalThis : null);
