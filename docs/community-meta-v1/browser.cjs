// Rendu hors réseau des pages de qualification.py avec Playwright.
const { chromium } = require("playwright");
const path = require("node:path");
const assert = require("node:assert/strict");
const out = process.env.META_OUT;
(async () => {
  const browser = await chromium.launch({ channel: process.env.META_BROWSER || undefined });
  try {
    const page = await browser.newPage({ reducedMotion: "reduce" });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin !== "https://meta.test") return route.abort();
      if (url.pathname.startsWith("/static/")) {
        return route.fulfill({ path: path.join("app", url.pathname) });
      }
      if (/^\/(stats|visitor|empty)$/.test(url.pathname)) {
        return route.fulfill({ path: path.join(out, url.pathname.slice(1) + ".html") });
      }
      return route.abort();
    });
    for (const view of ["stats", "visitor", "empty"]) {
      await page.goto("https://meta.test/" + view);
      for (const width of [320, 390, 768, 1024, 1280, 1920]) {
        await page.setViewportSize({ width, height: 900 });
        const overflow = await page.evaluate(() => [document.documentElement, ...document.querySelectorAll(
          ".cm, .roster-panel, .cm-advice, .cm-track a, .cm-choices article, #cm-filters"
        )].filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className || el.tagName));
        assert.deepEqual(overflow, [], view + " at " + width + "px: " + overflow);
        if (view === "stats" && [390, 1280].includes(width)) {
          await page.screenshot({path: path.join(out, "stats-" + width + ".png")});
          await page.locator("#cm-board").scrollIntoViewIfNeeded();
          await page.evaluate(() => document.getElementById("cm-board").scrollIntoView());
          await page.screenshot({path: path.join(out, "table-" + width + ".png")});
          await page.evaluate(() => window.scrollTo(0, 0));
        }
      }
      if (view === "stats") {
        const heading = page.locator("thead th").nth(1);
        for (const order of ["ascending", "descending"]) {
          await heading.locator("button").click();
          assert.equal(await heading.getAttribute("aria-sort"), order);
        }
      }
    }
    assert.deepEqual(errors, []);
    console.log("18 rendus sans débordement, tri dans les deux sens.");
  } finally {
    await browser.close();
  }
})();
