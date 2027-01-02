// Playwright sur les réponses de qualification.py. Tout le trafic est intercepté.
const { chromium } = require("playwright");
const path = require("node:path");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const out = path.join(__dirname, "captures");
fs.mkdirSync(out, {recursive:true});
(async () => {
  const browser = await chromium.launch({channel:process.env.RANKED_BROWSER || undefined});
  try {
    const page = await browser.newPage({hasTouch:true, reducedMotion:"reduce", timezoneId:"Europe/Paris"});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin !== "https://ranked.test") return route.abort();
      if (url.pathname.startsWith("/static/")) return route.fulfill({path:path.join("app",url.pathname)});
      let view = url.pathname.slice(1);
      if (url.pathname === "/local/ranked") {
        view = url.searchParams.get("tab");
        if (url.searchParams.get("opponent") === "16000003") view = "filtered";
      }
      return route.fulfill({path:path.join(".pytest_cache/ranked-v3",view+".html")});
    });
    for (const width of [390,1440,360,768,1024,1920]) {
      await page.setViewportSize({width,height:width<500 ? 844 : 1000});
      for (const tab of ["overview","performance","matchups","teams","history","sparse","empty"]) {
        await page.goto("https://ranked.test/"+tab);
        await page.evaluate(()=>document.fonts.ready);
        const check = async () => {
          const overflow = await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
          assert(overflow<=0, tab+" "+width+" débordement "+overflow);
        };
        await check();
        const filters = page.locator(".rv-filters summary");
        await filters.focus();
        await page.keyboard.press("Enter");
        assert(await page.locator(".rv-filters select").first().isVisible());
        await check();
        await page.keyboard.press("Enter");
        if (tab==="history") {
          await page.locator(".rv-log summary").first().press("Space");
          assert(await page.locator(".rv-rounds").first().isVisible());
        }
        if (tab==="overview") {
          const slider = page.getByRole("slider");
          await slider.press("ArrowLeft");
          assert((await slider.getAttribute("aria-valuetext")).includes("ELO"));
        }
        await page.evaluate(()=>{ document.activeElement.blur(); window.scrollTo(0,0); });
        if ([390,1440].includes(width)) {
          if (tab==="history") {
            await page.locator("#analyse").evaluate(el=>window.scrollTo(0,el.getBoundingClientRect().top + scrollY - 12));
          } else if (width<500) {
            await page.setViewportSize({width,height:await page.evaluate(()=>document.documentElement.scrollHeight)});
          }
          await page.evaluate(async () => {
            const portraits = Array.from(document.querySelectorAll(".rv img.brawler-portrait"));
            await Promise.all(portraits.map(img => { img.loading="eager"; return img.decode(); }));
          });
          await page.mouse.move(0,0);
          await page.screenshot({path:path.join(out,tab+"-"+width+".jpg"),quality:88,
            fullPage:tab!=="history",animations:"disabled"});
          await page.setViewportSize({width,height:width<500 ? 844 : 1000});
        }
      }
      await page.goto("https://ranked.test/overview");
      await page.locator(".rv-tabs a").nth(2).tap();
      await page.locator(".rv-filters summary").tap();
      for (const [name,value] of Object.entries({mode:"gemGrab", map:"Hard Rock Mine",
             brawler:"16000000",opponent:"16000003"})) {
        await page.locator(".rv select[name="+name+"]").selectOption(value);
      }
      await page.locator(".rv-filters button").tap();
      await page.waitForURL(/opponent=16000003/);
      assert.equal(new URL(page.url()).searchParams.get("map"), "Hard Rock Mine");
      assert.equal(await page.locator(".rv-list:visible .rv-line").count(), 1);
      assert((await page.locator(".rv-filters summary").innerText()).includes("Hard Rock Mine"));
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      console.log(width,"OK");
    }
    assert.deepEqual(errors,[]);
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
