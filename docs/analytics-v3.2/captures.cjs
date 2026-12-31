// Recette hors ligne des vues générées par tests/test_daily_rush.py.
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
        if (pathname.endsWith(".html")) return route.fulfill({path:path.join(process.env.RUSH_OUT,path.basename(pathname))});
        return route.abort();
      });
      for (const name of ["bord","club","classe","compte","brawler","cartes","modes","public"]) {
        await page.goto("http://localhost/" + name + ".html");
        await page.evaluate(() => document.fonts.ready);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), width + " " + name);
        if (name === "bord") {
          assert.match(await page.locator(".rush-picker a").first().getAttribute("href"), /tz=Europe%2FParis/);
        }
        if (name === "classe") {
          const zone = await page.locator(".ranked-filters").evaluate(f => new FormData(f).get("tz"));
          assert.equal(zone,"Europe/Paris");
        }
        if (width === 375 && ["bord","club"].includes(name)) {
          // Vue longue pour laisser la barre de navigation fixe au pied du contenu.
          const height = name === "bord" ? await page.evaluate(() => document.documentElement.scrollHeight) : 1340;
          await page.setViewportSize({width,height});
        }
        if (name === "club") await page.locator("#rush").evaluate(el => window.scrollTo(0,el.offsetTop - 14));
        if (["bord","club"].includes(name)) await page.screenshot({
          path:path.join(__dirname,name+"-"+width+".png"), animations:"disabled", fullPage:name==="bord"
        });
        if (width === 375) await page.setViewportSize({width,height:812});
        console.log(width,name);
      }
      assert.deepEqual(errors,[]);
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
