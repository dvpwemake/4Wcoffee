/* node scripts/test_bagged_coffee.js — Rescan shops keeps only bagged coffee (owner 2026-12-01).
   The fixture is the vendors' real shop data of 2026-12-01 (scripts/fixtures/shops-2026-12-01.json);
   every keep below was read by hand, every other SKU there is a mug, gear, apparel, tea, pod,
   instant, concentrate, subscription, sample box, bundle, gift card, course or a bag over 1 lb. */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const B = require("./bagged-coffee.js");
const F = require("./fixtures/shops-2026-12-01.json");

let n = 0;
function check(cond, msg) {
  assert.ok(cond, msg);
  n += 1;
}
const KEEP = {
 "portrait": [
  "COLOMBIA, ANDRES' BLACKBERRY HONEY",
  "COLOMBIA, BAYRON'S BLACK HONEY",
  "KINDRED, a Holiday Coffee",
  "ETHIOPIA METU ILLUBABOR",
  "ETHIOPIA YABITU KOBA NATURAL",
  "ATLiens Coffee",
  "Ethiopia Genji Challa",
  "Stankonia Coffee",
  "TRIPLE DOUBLE",
  "COLOMBIA SUGARCANE DECAF",
  "DOUBLE DOUBLE",
  "DARKER THE CHERRY",
  "BARRY",
  "STACEY",
  "TONI",
  "FOUNDERS"
 ],
 "june": [
  "Ethiopia Gedicho",
  "Jairo Arcila Red Fruits",
  "Brazil Frutado",
  "Ethiopia Habtamu Gato",
  "Kenya Riakiberu AA",
  "ECHO Blend",
  "Colombia Atunkaa Sugarcane Decaf"
 ],
 "haraz": [
  "Harazi Blend Yemeni Style",
  "Haraz Khaleeji Specialty Blend",
  "Haraz Jubani Specialty Blend",
  "Haraz Turkish Specialty Blend",
  "Dark Roasted Coffee",
  "Medium Roasted Coffee"
 ],
 "polite": [
  "SWEATER WEATHER | SEASONAL BLEND",
  "LA BELLA ESTATE | GUATEMALA",
  "KARAMO | ETHIOPIA",
  "VILLA LUNA | COLOMBIA",
  "EL ESPEJO #2 | COLOMBIA",
  "EL ESPEJO #1 | COLOMBIA",
  "EL DIAMANTE | COLOMBIA",
  "OJO DE AGUA | GUATEMALA",
  "FINCA FATIMA | MEXICO",
  "EL JARDIN GESHA | HONDURAS",
  "BOMBE ABORE | ETHIOPIA",
  "HUEHUETENANGO | GUATEMALA",
  "AGA GORO | ETHIOPIA",
  "WUSH WUSH | ETHIOPIA",
  "ATUNKA DECAF | COLOMBIA",
  "FRIENDS & FAMILY BLEND",
  "Dark Night Brew",
  "BROWNIE POINTS BLEND",
  "Roaster's Choice",
  "CORNER BOOTH BLEND"
 ],
 "palace": [
  "Holiday Blend",
  "HIGHWAYMAN",
  "The Charmer Blend | The Toadies x Palace Coffee",
  "LALA",
  "EMPRESS",
  "QUEEN",
  "DUCHESS",
  "DUKE",
  "JESTER",
  "MONARCH",
  "GOODNIGHT"
 ],
 "habitat": [
  "Probando Ideas, Honduras",
  "Development Lot",
  "Veracruz, Mexico",
  "Decaf Ethiopia, Oromia",
  "RWACOF, Rwanda",
  "Luya, Peru",
  "Ruvuma, Tanzania Peaberry",
  "The Diner",
  "The House"
 ],
 "coffeecol": [
  "Kenya - Africa Limited Edition",
  "COLOMBIA - MI TIERRA Filandia",
  "YIRGACHEFFE - Ethiopia Natural",
  "MAMBO ITALIANO ~ Espresso Blend",
  "CORTADITO CUBANO ~ Espresso Blend",
  "CAFE GOURMET -Breakfast Drip",
  "LAS REINAS DEL SUR - Drip Blend",
  "DECAF Colombia - Sugar Cane Process",
  "Honduras - GEA La Esperanza",
  "NAVY BLUE COLD BREW SERIES",
  "UGANDA - Bulambuli Natural"
 ]
};

for (const vid of Object.keys(F.shopify)) {
  const got = F.shopify[vid].filter((p) => B.classify(B.fromShopify(p)).ok).map((p) => p.title);
  check(JSON.stringify(got) === JSON.stringify(KEEP[vid]), vid + ": exactly the bagged coffees are kept; got " + JSON.stringify(got));
}
const hab = F.squarespace.habitat.filter((it) => B.classify(B.fromSquarespace(it)).ok).map((it) => it.title);
check(JSON.stringify(hab) === JSON.stringify(KEEP.habitat), "habitat: every 12 oz bag is kept");
const col = F.html.coffeecol.filter((t) => !B.titleProblem(t, "")).map((t) => t.replace(/ Price.*/, ""));
check(JSON.stringify(col) === JSON.stringify(KEEP.coffeecol), "coffeecol: bags kept, K-Cups, kit, extract, subscription, 2.5 lb and Quick View dropped");

// The bag that is listed is the largest one of 16 oz or less.
const shop = (title, options, variants, type) => ({ title, type: type || "", options: options || [], variants: variants || [] });
const r1 = B.classify(shop("Ethiopia Gedicho", [{ name: "Size", values: ["5lbs", "10oz"] }], [{ title: "5lbs" }, { title: "10oz" }]));
check(r1.ok && r1.variant === 1, "a 5 lb first variant is skipped for the 10 oz bag");
const r2 = B.classify(shop("Highwayman", [{ name: "Size", values: ["12 oz", "5 lb", "100 grams (sample before you commit)"] }], [{ title: "12 oz" }, { title: "5 lb" }, { title: "100 grams (sample before you commit)" }]));
check(r2.ok && r2.variant === 0, "the 12 oz bag is listed, not the 100 g sample");
check(!B.classify(shop("Big Bag Blend", [{ name: "Size", values: ["2 lb", "5 lb"] }], [{ title: "2 lb" }, { title: "5 lb" }])).ok, "a coffee sold only over 1 lb is dropped");
check(B.titleProblem("Dark Roast Beans - 15 LB", "") === "bag over 1 lb", "a bulk sack named by weight is dropped");

// Coffee names that look like merch words stay.
["Sunset Blend", "Peacemaker Espresso", "Swiss Water Decaf Colombia", "The Match, World Cup Edition", "Finca to Filter", "Wildcard Natural", "Hatillo, Puerto Rico"].forEach((t) => {
  check(!B.titleProblem(t, ""), "a coffee named " + t + " is not taken for merch");
});
["Coffee Mug", "V60 Paper Filters", "Polite Tote Bag", "Gift Card", "K Cups 12 count", "Cold Brew Concentrate", "Instant Coffee", "Single Origin Subscription", "Coffee Sample Box", "Qishr Coffee Husks, 16 oz", "Japanese Matcha", "Latte Art", "Espresso Extract"].forEach((t) => {
  check(!!B.titleProblem(t, ""), t + " is dropped");
});
check(!!B.titleProblem("Espresso Series 1", "Espresso Machines"), "a machine is dropped by its product type");

// The editor uses this rule for every shop and for our own catalog rows.
const editor = fs.readFileSync(path.join(__dirname, "..", "editor.js"), "utf8");
const html = fs.readFileSync(path.join(__dirname, "..", "editor.html"), "utf8");
check(!/isCoffee|COFFEE_KEYS|MERCH|OVERSIZE/.test(editor), "the old keyword filter is gone");
check(/Bag\.classify\(Bag\.fromShopify\(p\)\)/.test(editor) && /Bag\.classify\(Bag\.fromSquarespace\(it\)\)/.test(editor) && /Bag\.titleProblem\(text, ""\)/.test(editor), "Shopify, Squarespace and HTML shops all use the rule");
check(/Bag\.titleProblem\(p\.name, p\.specs && p\.specs\.type\)/.test(editor), "a catalog row that is not bagged coffee is flagged even when its shop does not answer");
check(/run\(answered\)/.test(editor) && !/this\.liveByVendor\[v\.id\] = \[\];/.test(editor), "a shop that fails to load is skipped, not taken as empty");
check(html.indexOf('src="scripts/bagged-coffee.js') !== -1 && html.indexOf('src="scripts/bagged-coffee.js') < html.indexOf('src="editor.js'), "the editor loads the rule before editor.js");

console.log("bagged-coffee tests ok " + n);
