const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const code = fs.readFileSync("app/static/daily.js", "utf8");

function visit(query, zone, midnight) {
  const links = ["?period=today", "?days=yesterday", "?days=1", "https://other.invalid/?period=today"]
    .map(path => ({href:new URL(path, "https://localhost/").href}));
  const state = {zone, links, now:Date.parse("2026-03-29T21:59:59Z"), reloads:0};
  const document = {currentScript:{dataset:{midnight}}, hidden:false,
    querySelectorAll: selector => selector.includes("a[href") ? links : [],
    addEventListener(name, callback) {state[name] = callback;}};
  vm.runInNewContext(code, {
    document, URL,
    location:{origin:"https://localhost",href:"https://localhost/trophees?" + query,
      reload() { state.reloads++; }, replace(url) { state.replaced = url.href; }},
    window:{setInterval(fn) {state.tick=fn;}, addEventListener(name, callback) {state[name]=callback;}},
    Date:{parse:Date.parse,now:() => state.now},
    Intl:{DateTimeFormat:() => ({resolvedOptions:() => ({timeZone:state.zone})})}
  });
  return state;
}

test("Le fuseau est réservé aux filtres journaliers du site", () => {
  const {links} = visit("", "Asia/Tokyo");
  assert.deepEqual(links.map(l => new URL(l.href).searchParams.get("tz")), ["Asia/Tokyo","Asia/Tokyo",null,null]);
});

test("Minuit local, sortie de veille et changement de fuseau", () => {
  const midnight = "2026-03-29T22:00:00Z";
  const page = visit("period=today", "Europe/Paris", midnight);
  page.tick();
  assert.equal(page.reloads, 0);
  page.now += 1000;
  page.visibilitychange();
  assert.equal(page.reloads, 1);
  const moved = visit("days=yesterday&tz=Europe%2FParis", "Europe/Paris", midnight);
  moved.zone = "America/Montreal";
  moved.pageshow();
  assert.equal(new URL(moved.replaced).searchParams.get("tz"), moved.zone);
  const direct = visit("period=today", "Asia/Tokyo", midnight);
  assert.equal(new URL(direct.replaced).searchParams.get("tz"), direct.zone);
});
