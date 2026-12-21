// Captures isolées produites avec les réponses TestClient de test_stream_multi.py.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const out = process.env.STUDIO_PHASE3_OUT || path.join(__dirname,"captures");
async function run(browser) {
  fs.mkdirSync(out,{recursive:true});
  const page = await browser.newPage({reducedMotion:"reduce"});
  const errors = [];
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",route=>{
    const {hostname,pathname} = new URL(route.request().url());
    const file = path.basename(pathname);
    if (hostname==="cdn.brawlify.com" && ["Masters.png","28000014.png"].includes(file))
      return route.fulfill({path:"docs/ux-v2/assets/"+file});
    if (hostname!=="localhost") return route.abort();
    if (pathname.startsWith("/static/")) return route.fulfill({path:"app"+pathname});
    if (pathname==="/streaming/sessions") return route.fulfill({path:".pytest_cache/multi.json"});
    if (pathname==="/streaming") return route.fulfill({path:".pytest_cache/multi-user.html"});
    if (pathname==="/admin/streaming/pilotage") return route.fulfill({path:".pytest_cache/multi-admin.html"});
    return route.abort();
  });
  for (const [view,url] of [["user","/streaming"],["admin","/admin/streaming/pilotage"]]) {
    await page.goto("http://localhost"+url);
    if(view==="user"){
      await page.waitForSelector("#live-quota strong");
      assert.match(await page.locator("#quota-note").textContent(),/Places disponibles · 5 \/ 10/);
      assert.equal(await page.locator("#stream-tag").count(),0);
      assert.equal(await page.locator(".ov-brand").textContent(),"BRAWLIPROUT.FR");
      assert.equal(await page.locator("a[href^='/admin']").count(),0);
    }else{
      assert.equal(await page.locator("input[value=stop]").count(),5);
      assert.equal(await page.locator(".stream-admin form:valid").count(),0);
    }
    for (const width of [320,390,768,1280,1440,1920]) {
      await page.setViewportSize({width,height:960});
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),view+" "+width);
      if ([390,1440].includes(width))
        await page.screenshot({path:path.join(out,view+"-"+width+".jpg"),fullPage:true,quality:90});
    }
    if (view==="user") {
      const current = JSON.parse(fs.readFileSync(".pytest_cache/multi.json","utf8"));
      const previous = {...current.rows[0],id:1,reason:"stop",ended_at:current.now};
      await page.route("**/streaming/sessions?*",route=>{
        const cursor = new URL(route.request().url()).searchParams.get("before");
        return route.fulfill({json:cursor ? {rows:[previous],before:null} :
          {...current,rows:[{...previous,id:2}],before:2}});
      });
      await page.reload();
      await page.click("#older-lives");
      await page.waitForSelector("#live-list details:nth-child(2)");
      assert.equal(await page.locator("#older-lives").isVisible(),false);
    }
    console.log(view,"OK");
  }
  assert.deepEqual(errors,[]);
}
(async()=>{
  const browser=await chromium.launch({channel:"msedge"});
  try { await run(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
