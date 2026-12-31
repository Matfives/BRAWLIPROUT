// Recette hors ligne des vues générées par tests/test_club_history.py.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");

(async () => {
  const browser = await chromium.launch({channel: "msedge", headless:true, args:["--disable-background-networking"]});
  try {
    for (const width of [375, 1366]) {
      const page = await browser.newPage({viewport:{width,height:width === 375 ? 812 : 900},
        timezoneId:"Europe/Paris", reducedMotion:"reduce", serviceWorkers:"block"});
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      await page.route("**/*", route => {
        const {hostname,pathname} = new URL(route.request().url());
        if (hostname !== "localhost") return route.abort();
        if (pathname.startsWith("/static/")) return route.fulfill({path:path.join("app",pathname)});
        if (pathname.endsWith(".html")) return route.fulfill({path:path.join(process.env.CLUB_OUT,path.basename(pathname))});
        return route.abort();
      });
      for (const [name,selector] of [["classe",".club-intro"],["absent",".club-intro"],
          ["historique","#historique"],["membres","#mouvements"]]) {
        await page.goto("http://localhost/" + (name === "absent" ? name : "classe") + ".html");
        await page.evaluate(() => document.fonts.ready);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), width + " " + name);
        const box = await page.locator(selector).boundingBox();
        await page.setViewportSize({width,height:Math.max(900,Math.ceil(box.height)+135)});
        await page.locator(selector).evaluate(el => window.scrollTo(0,el.getBoundingClientRect().top + scrollY - 24));
        await page.screenshot({path:path.join(__dirname,name+"-"+width+".png"),animations:"disabled"});
        console.log(width,name);
      }
      assert.deepEqual(errors,[]);
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
