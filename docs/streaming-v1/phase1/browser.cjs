// Rendus TestClient isolés. Le transport des sources OBS est simulé.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const out = process.env.STUDIO_OUT || path.join(__dirname,"captures");
const frames = ".pytest_cache/studio-frames";
fs.mkdirSync(frames,{recursive:true});
fs.mkdirSync(out,{recursive:true});
const errors = [];
let config, profile, failure=0, polls=0, broken=false;
const mock = "a".repeat(43);

async function connect(page) {
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(7500);
  await page.route("**/*",route=>{
    const req = route.request();
    const {hostname,pathname} = new URL(req.url());
    if (hostname==="cdn.brawlify.com" && ["Masters.png","28000014.png"].includes(path.basename(pathname))) {
      if (broken) return route.abort();
      return route.fulfill({path:"docs/ux-v2/assets/"+path.basename(pathname)});
    }
    if (hostname!=="localhost") return route.abort();
    if (pathname.startsWith("/static/")) return route.fulfill({path:"app"+pathname});
    if (pathname==="/admin/streaming/sessions") return route.fulfill({json:{rows:[],now:1800000000}});
    if (pathname==="/admin/streaming" && req.method()==="POST") {
      const form = new URLSearchParams(req.postData());
      config = JSON.parse(form.get("config"));
      return route.fulfill({json:{token:form.get("action")==="issue" ? mock : null}});
    }
    if (pathname==="/overlay/state") {
      assert.equal(req.headers().authorization,"Bearer "+mock);
      assert.ok(!req.headers().cookie);
      polls++;
      return route.fulfill({status:failure||200,json:failure ? {} : {config,profile}});
    }
    if (pathname==="/admin/streaming" || pathname==="/overlay")
      return route.fulfill({path:".pytest_cache/"+(pathname==="/overlay"?"source":"studio")+".html"});
    return route.abort();
  });
}

async function test(browser) {
  const page = await browser.newPage({reducedMotion:"reduce"});
  await connect(page);
  await page.goto("http://localhost/admin/streaming");
  await page.waitForSelector(".ov-brand");
  const frame=page.locator("#stream-frame");
  const select=(key,val)=>page.selectOption("#studio-config [name="+key+"]",val);
  const input=(key,val)=>page.fill("#studio-config [name="+key+"]",String(val));
  const model=key=>page.check("[name=model][value="+key+"]");
  const shot=async label=>frame.screenshot({path:path.join(out,label+".png")});
  const apply=async()=>{
    const sent=page.waitForResponse(r=>r.request().method()==="POST");
    await page.click("#apply-overlay");
    await sent;
  };
  profile=await page.locator("#stream-overlay").evaluate(e=>JSON.parse(e.dataset.profile));
  for (const width of [320,390,768,1024,1280,1920]) {
    await page.setViewportSize({width,height:width<800 ? 844 : 1080});
    for (const type of ["trophies","ranked","goal","mixed"]) {
      await model(type);
      for (const layout of ["banner","card","panel","minimal"]) {
        await select("layout",layout);
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
          document.querySelector(".ov-brand").textContent==="BRAWLIPROUT.FR"),width+" "+type+" "+layout);
      }
    }
    await model("trophies");
    await select("layout","card");
    await page.evaluate(()=>window.scrollTo(0,0));
    if ([390,1280].includes(width)) await page.screenshot({path:path.join(out,"studio-"+width+".jpg"),quality:90,fullPage:true});
    console.log("Studio",width,"OK");
  }
  await shot("trophees");
  await page.click("#issue-link");
  await page.waitForSelector("#secret-link:not([hidden])");
  assert.equal(await page.inputValue("#secret-link input"),"http://localhost/overlay#"+mock);
  await model("ranked");
  await select("layout","panel");
  await shot("classe");
  await model("mixed");
  await select("layout","minimal");
  await shot("mixte");
  await model("goal");
  await select("layout","card");
  await input("caption","ROAD TO 54K");
  await input("start",45000);
  await input("target",54000);
  for (const bar of ["dynamic","neon","gold","rainbow","custom"]) {
    await select("bar",bar);
    await shot("objectif-"+bar);
  }
  await select("bar","dynamic");
  for (const [percent,color] of [[-1,"#ff535e"],[0,"#ff535e"],[25,"#ff963d"],[50,"#ffdf42"],[75,"#60ed99"],[100,"#ffd258"],[120,"#ffd258"]]) {
    await input("start",52140-percent);
    await input("target",52240-percent);
    assert.equal(await page.locator(".ov-fill").evaluate(e=>e.style.getPropertyValue("--progress")),color);
    assert.equal(await page.innerText(".ov-line:first-child b"),percent+" %");
  }
  await input("target",52020);
  assert.equal(await page.locator(".ov-fill").count(),0);
  await input("target",51000);
  assert.equal(await page.locator(".ov-fill").count(),0);
  await input("start",45000);
  await input("target",54000);
  await select("metric","wins");
  assert.equal(await page.innerText(".ov-line:first-child b"),"—");
  await select("metric","trophies");
  await select("motion","dynamic");
  await page.click("#demo-events button:last-child");
  assert.equal(await page.locator(".ov-event i").count(),0);
  assert.equal(await page.evaluate(()=>document.getAnimations().length),0);
  await page.emulateMedia({reducedMotion:"no-preference"});
  await select("motion","off");
  await page.click("#demo-events button:last-child");
  assert.equal(await page.locator(".ov-event i").count(),0);
  assert.equal(await page.evaluate(()=>document.getAnimations().length),0);
  await select("motion","dynamic");
  await page.locator("#demo-events button").nth(2).click();
  await page.waitForSelector(".ov-event span:text-is('12')");
  assert.equal(await page.evaluate(()=>{
    const brand = document.querySelector(".ov-brand");
    const box = brand.getBoundingClientRect();
    return document.elementFromPoint(box.right-40,box.top+box.height/2)===brand;
  }),true);
  for(const button of await page.locator("#demo-events button").all()) {
    await button.click();
    assert.match(await page.innerText(".ov-event"),/DÉMO/);
  }
  assert.equal(await page.locator(".ov-event i").count(),30);
  await frame.evaluate(el=>el.scrollIntoView({block:"center"}));
  for (let i=0;i<24;i++) {
    if (i===0) await page.locator("#demo-events button").nth(2).click();
    if (i===9) await page.click("#demo-events button:last-child");
    await frame.screenshot({path:frames+"/"+String(i).padStart(2,"0")+".png"});
  }
  await page.waitForSelector(".ov-event",{state:"detached"});
  await apply();
  const obs=await browser.newPage({viewport:{width:1920,height:1080}});
  await connect(obs);
  await obs.goto("http://localhost/overlay#"+mock);
  await obs.waitForSelector(".ov-goal");
  assert.equal(await obs.evaluate(()=>getComputedStyle(document.body).backgroundColor),"rgba(0, 0, 0, 0)");
  await obs.addStyleTag({content:`
    body { background:radial-gradient(ellipse at 70% 80%,#474792,transparent 58%),linear-gradient(130deg,#081829,#0f4858); min-height:100vh }
    body::before { content:""; position:fixed; inset:0; background:repeating-linear-gradient(45deg,#ffffff06 0 2px,transparent 2px 75px),repeating-linear-gradient(-45deg,#ffffff06 0 2px,transparent 2px 75px) }
    body::after { content:"DÉMO   /   COMPOSITION SIMULÉE"; position:fixed; bottom:5%; left:6%; font:700 22px system-ui; color:#fff9; letter-spacing:4px }
    #stream-overlay { left:6%; top:6vh }
  `});
  const waitPoll=async()=>{
    const before=polls;
    for(let i=0;i<65 && before===polls;i++) await page.waitForTimeout(100);
    assert.ok(polls>before);
    await obs.waitForTimeout(200);
  };
  failure=503;
  await waitPoll();
  assert.ok(await obs.isVisible(".ov-goal"));
  failure=0;
  await model("mixed");
  await select("layout","banner");
  await apply();
  await obs.waitForSelector(".ov-identity img");
  await obs.screenshot({path:path.join(out,"horizontal.jpg"),quality:92});
  await obs.setViewportSize({width:1080,height:1920});
  await model("ranked");
  await select("layout","panel");
  await input("size",150);
  await apply();
  await obs.waitForSelector("[data-layout=panel] img");
  await obs.screenshot({path:path.join(out,"vertical.jpg"),quality:92});
  broken=true;
  await obs.reload();
  await obs.waitForSelector(".ov-icon");
  assert.equal(await obs.locator(".ov-icon img").count(),0);
  failure=404;
  await obs.waitForSelector(".ov-brand",{state:"detached"});
  assert.deepEqual(errors,[]);
  console.log("Options, animations, perte réseau, reprise, images, révocation OK");
}

(async()=>{
  const browser=await chromium.launch({channel:"msedge"});
  try { await test(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
