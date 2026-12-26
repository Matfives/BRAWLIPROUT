// Aucun paquet réseau n'est autorisé. Les origines sont simulées.
const {chromium} = require("playwright-core");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const pages = JSON.parse(fs.readFileSync(".pytest_cache/legal-preview.json", "utf8"));

(async () => {
  const browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge"});
  try {
    const page = await browser.newPage({serviceWorkers:"block"});
    const network = [], errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.route("**/*", route => {
      const {origin, pathname} = new URL(route.request().url());
      if (origin === "http://localhost" && pathname !== "/static/analytics.js") {
        if (Object.hasOwn(pages, pathname)) {
          return route.fulfill({contentType:"text/html; charset=utf-8", body:pages[pathname]});
        }
        if (pathname.startsWith("/static/") && fs.existsSync("app"+pathname)) {
          return route.fulfill({path:"app"+pathname});
        }
      }
      network.push([origin,pathname]);
      return route.abort();
    });
    for (const width of [320,390,1280]) {
      await page.setViewportSize({width,height:820});
      for (const path of Object.keys(pages)) {
        await page.goto("http://localhost"+path);
        await page.evaluate(() => document.fonts.ready);
        assert.equal(await page.locator("footer .legal-links a").count(), path === "/overlay" ? 0 : 2);
        if (["/mentions-legales","/confidentialite","/inscription","/"].includes(path)) {
          assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), path+" "+width);
        }
        if (path === "/inscription") {
          const box = page.locator("[name=age_15]");
          assert.equal(await box.evaluate(e=>e.validity.valueMissing),true);
          await box.check();
          assert.equal(await box.isChecked(),true);
        }
      }
    }
    assert.deepEqual(network,[]);
    assert.deepEqual(errors,[]);
    console.log(Object.keys(pages).length+" pages x 3 largeurs, aucune requête externe ni mesure.");
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
