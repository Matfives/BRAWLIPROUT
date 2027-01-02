// Recette sans réseau externe sur les vues TestClient de qualification.py.
const { chromium } = require("playwright");
const path = require("node:path");
const assert = require("node:assert/strict");
const out = process.env.META_OUT;
(async () => {
  const browser = await chromium.launch({ channel: process.env.META_BROWSER || undefined });
  try {
    const page = await browser.newPage({ reducedMotion: "reduce", timezoneId: "Europe/Paris" });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin !== "https://meta.test") return route.abort();
      if (url.pathname.startsWith("/static/")) {
        return route.fulfill({ path: path.join("app", url.pathname) });
      }
      if (/^\/cartes\/apercu\/\d+.webp$/.test(url.pathname)) {
        return route.fulfill({ path: path.join(out, path.basename(url.pathname)) });
      }
      if (/^\/(stats|center|visitor|empty|detail|fallback)$/.test(url.pathname)) {
        return route.fulfill({ path: path.join(out, url.pathname.slice(1) + ".html") });
      }
      if (url.pathname === "/community-meta" && url.searchParams.get("map") === "15000007") {
        return route.fulfill({ path: path.join(out, "detail.html") });
      }
      return route.abort();
    });
    for (const view of ["stats", "center", "detail", "fallback", "visitor", "empty"]) {
      for (const width of [320, 390, 430, 768, 1024, 1440, 1920]) {
        await page.setViewportSize({ width, height: width < 500 ? 940 : 1080 });
        await page.goto("https://meta.test/" + view);
        if (view !== "center") {
          assert.equal(await page.locator("#cm-filters").isVisible(), width >= 1200);
          if (width < 1200) await page.locator(".cm-filters-panel summary").click();
          assert.equal(await page.locator("#cm-filters").isVisible(), true);
        }
        const overflow = await page.evaluate(() => [document.documentElement, ...document.querySelectorAll(
          ".mc, .roster-panel, .cm-advice, .meta-frame, .meta-picks li, .cm-choice, #cm-filters"
        )].filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className || el.tagName));
        if (overflow.length) errors.push([view, width, ...overflow]);
        if (view !== "center" && width < 1200) await page.locator(".cm-filters-panel summary").click();
        if (["stats", "center", "detail", "fallback"].includes(view) && [390, 1440].includes(width)) {
          await page.screenshot({path: path.join(out, view + "-" + width + ".png")});
          if (view === "detail") {
            assert.ok(await page.locator(".cm-choice").count());
            await page.evaluate(() => {
              const top = document.querySelector(".cm-advice").getBoundingClientRect().top + scrollY;
              window.scrollTo({top: top - 92, behavior: "instant"});
            });
            await page.screenshot({ path: path.join(out, "personal-" + width + ".png") });
          }
        }
      }
      if (view === "stats" || view === "center") {
        assert.equal(await page.locator(".meta-picks").count(), 4);
        await page.locator(view === "center" ? ".meta-link" : ".cm-card").first().click();
        await page.waitForURL(/community-meta\?mode=gemGrab/);
        assert.equal(await page.locator("h1").textContent(), "Hard Rock Mine");
      }
      if (view === "detail") {
        assert.equal(await page.locator(".mc-picture img").evaluate(img => img.naturalWidth > 0), true);
        const heading = page.locator("thead th").nth(1);
        for (const order of ["ascending", "descending"]) {
          await heading.locator("button").click();
          assert.equal(await heading.getAttribute("aria-sort"), order);
        }
      }
    }
    await page.clock.install();
    await page.goto("https://meta.test/stats");
    await page.clock.fastForward(901000);
    assert.equal(await page.locator(".cm-card:visible").count(), 0);
    assert.equal(await page.locator("[data-meta-count]").textContent(), "0");
    assert.equal(await page.locator("[data-meta-reload]").isVisible(), true);
    assert.deepEqual(errors, []);
    console.log("42 rendus, deux accès à la fiche, filtres, expiration, aperçu et tri vérifiés.");
  } finally {
    await browser.close();
  }
})();
