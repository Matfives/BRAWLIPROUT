const {chromium} = require("playwright-core");
const fs = require("node:fs");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({channel: process.env.BROWSER_CHANNEL || "msedge"});
  const out = process.env.WEEKLY_OUTPUT || ".pytest_cache";
  try {
    for (const width of [1280,390,320,768,1024,1920]) {
      const page = await browser.newPage({viewport:{width,height:840},isMobile:width<500,hasTouch:width<500});
      page.setDefaultTimeout(5000);
      await page.route("**/*", route => {
        const {pathname,hostname} = new URL(route.request().url());
        if (hostname !== "localhost") return route.abort();
        if (pathname.startsWith("/static/")) return route.fulfill({path:"app"+pathname});
        if (/^\/(classe|club|trophees)$/.test(pathname)) return route.fulfill({path:".pytest_cache"+pathname+".html"});
        return route.abort();
      });
      for (const kind of ["trophees","classe","club"]) {
        await page.goto("http://localhost/"+kind);
        await page.waitForSelector("#wk-download:enabled");
        assert.ok(await page.evaluate(()=>document.body.scrollWidth <= innerWidth));
        await page.screenshot({path:out+"/"+kind+width+".png",fullPage:true});
        const waiting = page.waitForEvent("download");
        await page.click("#wk-download");
        const download = await waiting;
        assert.equal(download.suggestedFilename(), await page.locator(".weekly canvas").evaluate(
          ({dataset:d}) => "bstracker-"+d.kind+"-"+d.tag.slice(1)+"-"+d.date+".png"));
        const png = fs.readFileSync(await download.path());
        assert.equal(png.toString("ascii",1,4),"PNG");
        assert.equal(png.readUInt32BE(16),1080);
        assert.equal(png.readUInt32BE(20),1080);
        assert.ok(png.length>30000);
        const exported = await page.evaluate(async base64 => {
          const image = new Image();
          image.src = "data:image/png;base64," + base64;
          await image.decode();
          const canvas = document.querySelector(".weekly canvas");
          const copy = document.createElement("canvas");
          copy.width = copy.height = 1080;
          copy.getContext("2d").drawImage(image, 0, 0);
          return copy.toDataURL() === canvas.toDataURL();
        }, png.toString("base64"));
        assert.ok(exported, "Le PNG décodé doit reproduire l’aperçu");
        if (width===1280) await download.saveAs(out+"/"+kind+".png");
        console.log(width,kind,png.length,await page.evaluate(()=>document.body.scrollWidth));

        await page.evaluate(()=>Object.defineProperty(navigator,"clipboard",{
          configurable:true, value:{writeText: async value=>window.copied=value}
        }));
        await page.click("#wk-copy");
        await page.evaluate(()=>Object.defineProperty(navigator,"share",{
          configurable:true, value:async data=>window.shared=data
        }));
        await page.click("#wk-share");
        const shared = await page.evaluate(()=>window.shared);
        assert.ok(shared.title.startsWith("BSTracker · ") && shared.text.includes("BSTracker"));
        assert.equal(shared.url,await page.evaluate(()=>window.copied));
        await page.evaluate(()=>{
          Object.defineProperty(navigator,"share",{value:undefined,configurable:true});
          Object.defineProperty(navigator,"clipboard",{value:undefined});
        });
        await page.click("#wk-share");
        const canonical = await page.inputValue("#wk-link");
        assert.equal(await page.evaluate(()=>window.copied),canonical);
        assert.equal(canonical,"http://localhost/recaps?tag="+(kind==="club"?"BPP":"2ABC123")+"&type_bilan="+kind+"&semaine=2025-12-29");
        await page.evaluate(()=>Object.defineProperty(navigator,"share",{value:async data=>window.shared=data.url}));
        await page.click("#wk-share");
        assert.equal(await page.evaluate(()=>window.shared),canonical);
      }
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
