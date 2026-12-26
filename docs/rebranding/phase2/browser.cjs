// Mesures locales à froid, sans compression HTTP ni trafic sortant.
const {chromium} = require("playwright-core");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const pages = JSON.parse(fs.readFileSync(".pytest_cache/seo-public.json", "utf8"));

(async () => {
  const browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge"});
  try {
    const page = await browser.newPage({reducedMotion:"reduce", serviceWorkers:"block"});
    const errors = [], bytes = new Map();
    page.on("pageerror", err => errors.push(err.message));
    await page.addInitScript(() => {
      window.shifts = 0;
      new PerformanceObserver(list => {
        for (const entry of list.getEntries()) if (!entry.hadRecentInput) window.shifts += entry.value;
      }).observe({type:"layout-shift", buffered:true});
    });
    await page.route("**/*", route => {
      const {origin, pathname} = new URL(route.request().url());
      if (origin === "http://localhost") {
        if (Object.hasOwn(pages, pathname)) {
          bytes.set(pathname, Buffer.byteLength(pages[pathname]));
          return route.fulfill({contentType:"text/html; charset=utf-8", body:pages[pathname]});
        }
        if (pathname.startsWith("/static/") && fs.existsSync("app"+pathname)) {
          bytes.set(pathname, fs.statSync("app"+pathname).size);
          return route.fulfill({path:"app"+pathname});
        }
      }
      errors.push(pathname);
      return route.abort();
    });
    let count = 0, maxShifts = 0;
    for (const width of [1280,320,390,768,1024,1920]) {
      await page.setViewportSize({width,height:840});
      for (const path of Object.keys(pages)) {
        bytes.clear();
        await page.goto("http://localhost"+path);
        await page.evaluate(()=>document.fonts.ready);
        await page.waitForTimeout(100);
        const info = await page.evaluate(()=>({
          width:document.documentElement.scrollWidth,
          headings:document.querySelectorAll("main h1").length,
          missingAlt:document.querySelectorAll("img:not([alt])").length,
          words:document.querySelector("main").innerText.split(/\s+/).length,
          shifts:window.shifts
        }));
        assert.ok(info.width <= width && info.headings === 1 && !info.missingAlt, path+" "+width);
        maxShifts = Math.max(maxShifts, info.shifts);
        if (width === 1280)
          console.log(path, bytes.size, Array.from(bytes.values()).reduce((a,b)=>a+b), info.words);
        if (width === 390 && path === "/clubs")
          await page.screenshot({path:".pytest_cache/seo-clubs.png"});
        if (width === 1280 && path === "/guides/trophees")
          await page.screenshot({path:".pytest_cache/seo-guide.png"});
        await page.keyboard.press("Tab");
        assert.ok(await page.locator(".skip-link").evaluate(e=>e===document.activeElement));
        await page.keyboard.press("Control+k");
        assert.ok(await page.locator("#ux-search").isVisible());
        await page.keyboard.press("Escape");
        assert.ok(!await page.locator("#ux-search").isVisible());
        count++;
      }
    }
    console.log({count,maxShifts});
    assert.ok(maxShifts < 0.1);
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
