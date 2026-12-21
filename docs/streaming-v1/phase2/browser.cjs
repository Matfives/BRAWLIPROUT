// Réponses applicatives de test_stream_engine.test_live, sans API externe.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const out = process.env.STUDIO_PHASE2_OUT || path.join(__dirname,"captures");
const fixture = file=>fs.readFileSync(".pytest_cache/"+file,"utf8");
const live = JSON.parse(fixture("live.json"));
const studio = fixture("studio.html").replace(/data-config='[^']*'/,"data-config='"+JSON.stringify({...live.config,hours:"4"})+"'");
let finished=false, initial=true;
const errors=[];
async function run(browser) {
  const context = await browser.newContext({viewport:{width:1440,height:1080}});
  context.on("weberror",e=>errors.push(e.error().message));
  await context.route("**/*",route=>{
    const {hostname,pathname} = new URL(route.request().url());
    const file = path.basename(pathname);
    if (hostname==="cdn.brawlify.com" && ["Masters.png","28000014.png"].includes(file))
      return route.fulfill({path:"docs/ux-v2/assets/"+file});
    if (hostname!=="localhost") return route.abort();
    if (pathname.startsWith("/static/")) return route.fulfill({path:"app"+pathname});
    if (pathname==="/admin/streaming") return route.fulfill({contentType:"text/html",body:studio});
    if (pathname==="/admin/streaming/sessions")
      return route.fulfill({json:JSON.parse(fixture(finished?"finished.json":"sessions.json"))});
    if (pathname==="/overlay") return route.fulfill({path:".pytest_cache/source.html"});
    if (pathname==="/overlay/state")
      return route.fulfill({json:initial?{...live,seq:0,events:[],profile:{...live.profile,trophies:52000,wins:0}}:live});
    return route.abort();
  });
  const page=await context.newPage();
  await page.goto("http://localhost/admin/streaming");
  await page.waitForSelector(".running .live-report");
  assert.ok(await page.isDisabled("#stream-tag"));
  assert.equal((await page.innerText("[data-live=elo]")).replace(/\s/g,""),"9347");
  assert.ok(await page.isEnabled("[data-command=stop]"));
  for (const width of [320,390,768,1280,1440,1920]) {
    await page.setViewportSize({width,height:1080});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),width+"px");
    if ([390,1440].includes(width))
      await page.screenshot({path:path.join(out,"studio-"+width+".jpg"),fullPage:true,quality:90});
  }
  await page.click("[data-add='500']");
  assert.equal(await page.inputValue("[name=target]"),"52640");
  await page.click("[data-add='1000']");
  assert.equal(await page.inputValue("[name=target]"),"53140");
  finished=true;
  await page.reload();
  await page.click("#live-list summary");
  await page.locator(".live-history").screenshot({path:path.join(out,"bilan.png")});
  const obs=await context.newPage();
  await obs.goto("http://localhost/overlay#"+"a".repeat(43));
  await obs.waitForSelector(".ov-brand");
  await obs.evaluate(()=>{
    window.received=[];
    new MutationObserver(list=>{
      for(const row of list) for(const n of row.addedNodes)
        if(n.classList?.contains("ov-event")) received.push(n.innerText);
    }).observe(document.querySelector("#stream-overlay"),{childList:true});
  });
  initial=false;
  for (const [kind,label] of [["win","variation"],["celebrate","objectif"]]) {
    await obs.waitForSelector(".ov-event."+kind);
    await obs.waitForTimeout(700);
    await obs.locator("#stream-overlay").screenshot({path:path.join(out,label+".png"),omitBackground:true});
  }
  await obs.waitForTimeout(6000);
  assert.equal(await obs.evaluate(()=>received.length),4);
  assert.equal(await obs.locator(".ov-event").count(),0);
  await obs.locator("#stream-overlay").screenshot({path:path.join(out,"mixte.png"),omitBackground:true});
  await obs.reload();
  await obs.waitForSelector(".ov-brand");
  await obs.waitForTimeout(5300);
  assert.equal(await obs.locator(".ov-event").count(),0);
  assert.deepEqual(errors,[]);
  console.log("Studio actif, 6 largeurs, raccourcis, bilan et file OBS sans répétition OK");
}
(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({channel:"msedge"});
  try { await run(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
