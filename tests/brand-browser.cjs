// Exécuter avec les fixtures STUDIO_CAPTURE et WEEKLY_PREVIEW (voir docs/rebranding/phase1).
// Les deux origines HTTPS sont interceptées intégralement, sans DNS ni VPS.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const state = JSON.parse(fs.readFileSync(".pytest_cache/live.json", "utf8"));
const token = "A".repeat(43);

async function check(browser, host) {
  const origin = "https://" + host;
  const context = await browser.newContext({serviceWorkers:"block"});
  const errors = [];
  let reads = 0;
  try {
    await context.addCookies([{name:"session_test", value:"private", url:origin}]);
    await context.route("**/*", async route => {
      const request = route.request();
      const url = new URL(request.url());
      const headers = await request.allHeaders();
      if (request.url().includes(token) || (headers.referer || "").includes(token)) errors.push("fragment");
      if (headers.authorization && (url.origin !== origin || url.pathname !== "/overlay/state"))
        errors.push("authorization");
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/overlay/state") {
        reads++;
        if (headers.cookie || headers.authorization !== "Bearer " + token) errors.push("credentials");
        return route.fulfill({json:state});
      }
      if (url.pathname === "/overlay") return route.fulfill({path:".pytest_cache/source.html"});
      if (url.pathname === "/recaps") return route.fulfill({path:".pytest_cache/trophees.html"});
      // Sans logo, le texte du PNG doit rester présent et son export doit fonctionner.
      if (url.pathname.startsWith("/static/brand/logo-")) return route.abort();
      if (url.pathname.startsWith("/static/")) return route.fulfill({path:"app"+url.pathname});
      return route.abort();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(7500);
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(origin+"/overlay#"+token);
    await page.waitForSelector(".ov-brand");
    assert.ok((await page.textContent(".ov-brand")).includes("BSTRACKER"));
    assert.ok(reads > 0);
    await page.addInitScript(() => {
      window.labels = [];
      const draw = CanvasRenderingContext2D.prototype.fillText;
      CanvasRenderingContext2D.prototype.fillText = function(...args) {
        window.labels.push(args[0]);
        return draw.apply(this, args);
      };
    });
    await page.goto(origin+"/recaps");
    await page.waitForSelector("#wk-download:enabled");
    assert.ok(await page.evaluate(()=>labels.includes("BS") && labels.includes("BSTracker")));
    await page.evaluate(()=>Object.defineProperty(navigator,"clipboard",{
      value:{writeText: async value=>window.link=value}
    }));
    await page.click("#wk-copy");
    const link = new URL(await page.evaluate(()=>window.link));
    assert.equal(link.origin, origin);
    assert.equal(link.pathname, "/recaps");
    assert.equal(link.hash, "");
    assert.deepEqual(errors, []);
    console.log(host, "OK");
  } finally { await context.close(); }
}

(async () => {
  const browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge"});
  try {
    for (const host of ["brawliprout.fr","bstracker.fr"]) await check(browser,host);
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
