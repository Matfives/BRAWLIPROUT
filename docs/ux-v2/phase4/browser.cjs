// À lancer depuis la racine après capture.py, avec Edge et playwright-core.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = ".pytest_cache/screens";
const out = process.env.UX_CAPTURES || root;
const pages = fs.readdirSync(root).filter(n=>n.endsWith(".html")).sort().reverse();
const errors = [];

async function inspect(browser,width) {
  const mobile = width<=768;
  const page = await browser.newPage({viewport:{width,height:mobile?844:1080},hasTouch:mobile,
                                      isMobile:mobile,reducedMotion:"reduce"});
  page.setDefaultTimeout(4500);
  page.on("pageerror",e=>errors.push([page.url(),e.message]));
  page.on("console",m=>{if(m.type()==="error") errors.push([page.url(),m.text()]);});
  await page.route("**/*",route=>{
    const {hostname,pathname} = new URL(route.request().url());
    const base=path.basename(pathname);
    if(hostname==="cdn.brawlify.com" && ["Masters.png","8000000.png","28000014.png"].includes(base))
      return route.fulfill({path:"docs/ux-v2/assets/"+base,headers:{"access-control-allow-origin":"*"}});
    if(hostname==="localhost") {
      if(!pathname.startsWith("/static/") && (pages.includes(base)||/^\d+\.webp$/.test(base))) return route.fulfill({path:path.join(root,base)});
      if(pathname.startsWith("/static/")) return route.fulfill({path:"app"+pathname});
    }
    return route.abort();
  });
  const click=selector=>mobile?page.tap(selector):page.click(selector);
  for(const name of pages) {
    try {
      await page.goto("http://localhost/"+name);
      await page.evaluate(async()=>{
        const visible=[...document.images].filter(el=>el.getBoundingClientRect().top<innerHeight+30);
        await Promise.all(visible.map(img=>{img.loading="eager";return img.decode();}));
      });
      const hasCard=await page.locator("canvas").count();
      if(hasCard) await page.waitForSelector("#wk-download:enabled",{state:"attached"});
      const check=await page.evaluate(()=>{
        const nodes=[...document.querySelectorAll("main *")];
        const issues=[];
        if(document.documentElement.scrollWidth>innerWidth) issues.push("overflow "+document.documentElement.scrollWidth);
        if(!document.querySelector("h1")) issues.push("titre");
        for(const node of nodes) {
          if(node.matches('a[href^="#"]')&&node.hash&&!document.getElementById(node.hash.slice(1))) issues.push(node.hash);
          if(node.matches("a,button:not([hidden])")&&node.getClientRects().length&&!node.textContent.trim()&&!node.getAttribute("aria-label")&&!node.querySelector("[alt]")) issues.push("nom "+node.outerHTML.slice(0,70));
          if(node.matches(".ux-stat,.roster-card,.mode-index-link,.settings-card,.skin-card,.profile-card,.week-nav,.admin-metrics,.gear-list")&&node.scrollWidth>node.clientWidth+2) issues.push(node.className);
        }
        if(document.getAnimations().length) issues.push("animation");
        return issues;
      });
      if(check.length) errors.push([width,name,...new Set(check)]);
      const shot=async label=>page.screenshot({path:path.join(out,label+"-"+width+".jpg"),quality:90});
      if([1280,390].includes(width) && (name.startsWith("rich-") || ["empty-trophies.html","partial-profile.html","empty-club.html"].includes(name))) await shot(name.replace(".html",""));
      if(await page.locator(".trophy-chart").count()) {
        const input=page.locator(".explore input");
        await input.focus();
        await page.keyboard.press("Home");
        assert.equal(await input.inputValue(),"0");
        await page.keyboard.press("End");
        assert.equal(await input.inputValue(),await input.getAttribute("max"));
        assert.ok(await input.getAttribute("aria-valuetext"));
        await click(".explore input");
        assert.equal(await page.locator(".chart-point.selected").count(),1);
        await click(".trophy-reports summary");
        assert.ok(await page.locator(".trophy-reports-table").first().isVisible());
        if(name==="rich-ranked.html"&&[1280,390].includes(width)){
          await page.locator(".chart-panel").first().evaluate(e=>e.scrollIntoView());
          await shot("elo");
        }
      }
      if(name==="rich-dashboard.html") assert.equal(await page.locator(".db-spark .db-trace").count(),4);
      if(name==="rich-club.html") {
        await page.fill("#club-filter","Orion");
        assert.equal(await page.locator("tr[data-member]:visible").count(),1);
        assert.equal(await page.getAttribute("tr[data-member]:visible a","href"),"/joueurs/2ABC123");
        await page.fill("#club-filter","");
      }
      if(["rich-club.html","rich-ranked.html","rich-map.html"].includes(name)) {
        const sort=page.locator("button[data-sort-type]:visible").first();
        if(await sort.count()) {
          await sort.focus();
          await page.keyboard.press("Enter");
          assert.ok(await sort.evaluate(e=>e.parentElement.closest("th").hasAttribute("aria-sort")));
        }
      }
      if (process.env.UX_PHASE5) await require("../phase5/interactions.cjs")({name,page,width,shot,click});
      if(name==="rich-roster.html") {
        await page.fill("#brawler-search","Colt");
        await page.selectOption("select[name=sort]","prestige");
        assert.equal(await page.locator(".roster-card-link").count(),80);
      }
      if(name==="rich-mode.html") assert.ok((await page.getAttribute(".mode-map-link","href")).includes("/modes/showdown/carte"));
      if(name==="rich-profile.html") {
        assert.equal(await page.getAttribute(".player-club","href"),"/clubs/ABC");
        assert.ok(await page.locator(".player-week .db-spark").count()===4);
      }
      if(name==="rich-visitor.html"){
        assert.match(await page.innerText(".profile-card"),/LECTURE SEULE/);
        assert.equal(await page.getAttribute(".profile-rank","href"),"/joueurs/8VEGA/ranked");
      }
      if(name==="rich-detail.html") assert.ok(await page.locator(".detail-identity").evaluate(n=>n.offsetHeight<240));
      if(name==="rich-filtered.html") assert.ok(await page.locator("#ranked-cartes").count());
      if(name==="rich-ranked.html") assert.equal(await page.locator("#ranked-cartes").count(),0);
      if(name==="rich-recap.html") {
        assert.match(await page.getAttribute(".week-nav a","href"),/type_bilan=trophees/);
        await page.selectOption(".weekly [name=type_bilan]","classe");
        await page.selectOption(".weekly [name=type_bilan]","trophees");
      }
      if(hasCard) {
        if(width===390) {
          await page.locator("#wk-preview").evaluate(e=>e.scrollIntoView());
          await shot("png-"+name.replace(".html",""));
        }
        if([390,1280].includes(width)) {
          const [download]=await Promise.all([page.waitForEvent("download"),click("#wk-download")]);
          const png=fs.readFileSync(await download.path());
          assert.equal(png.readUInt32BE(16),1080);
          assert.equal(png.readUInt32BE(20),1080);
          assert.equal(png.toString("base64"),await page.locator("canvas").evaluate(e=>e.toDataURL().split(",")[1]));
        }
      }
    } catch(e) {console.log(width,name,e.message.slice(0,130));errors.push([width,name,e.message.slice(0,210)]);}
  }
  await page.emulateMedia({reducedMotion:"no-preference"});
  await page.goto("http://localhost/rich-ranked.html");
  await page.waitForFunction(()=>!document.getAnimations().length);
  assert.ok(await page.locator(".chart-line").count());
  console.log(width,pages.length,"pages",errors.length,"anomalies cumulées");
  await page.close();
}

(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({channel:"msedge"});
  try {
    for(const width of [1280,390,320,768,1024,1920]) await inspect(browser,width);
  } finally {await browser.close();}
  if(errors.length){console.log(JSON.stringify(errors));process.exitCode=1;}
})().catch(err=>{console.error(err);process.exitCode=1;});
