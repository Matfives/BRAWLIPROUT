// Lancer depuis la racine après la génération des pages avec render.py.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const out = process.env.UX_CAPTURES || ".pytest_cache";
const pages = ["rich","partial","empty","single","start","home"];

async function check(browser,width) {
  const mobile = width<=768;
  const page = await browser.newPage({
    viewport:{width,height:mobile ? 844 : 1140}, hasTouch:mobile, isMobile:mobile, reducedMotion:"reduce"
  });
  const errors = [];
  let requests = 0;
  page.setDefaultTimeout(5000);
  page.on("pageerror",error=>errors.push(error.message));
  page.on("console",message=>{if(message.type()==="error")errors.push(message.text());});
  await page.route("**/*",route=>{
    const {hostname,pathname} = new URL(route.request().url());
    requests++;
    if (hostname==="cdn.brawlify.com" && /^.*\/(28000014|8000000|Masters)\.png$/.test(pathname)) {
      return route.fulfill({path:"docs/ux-v2/assets/"+path.basename(pathname)});
    }
    if (hostname==="localhost" && pathname.startsWith("/static/")) return route.fulfill({path:"app"+pathname});
    if (hostname==="localhost" && pages.includes(pathname.slice(1))) {
      return route.fulfill({path:".pytest_cache/board-"+pathname.slice(1)+".html"});
    }
    return route.abort();
  });
  const click = selector => mobile ? page.tap(selector) : page.click(selector);
  const esc = () => page.keyboard.press("Escape");
  const fits = async () => assert.ok(await page.evaluate(()=>
    document.documentElement.scrollWidth <= innerWidth &&
    [...document.querySelectorAll("dialog[open],.db-panel,.ux-stat")].every(e=>e.scrollWidth<=e.clientWidth+1)
  ), "Débordement sur "+page.url()+" à "+width);
  async function shot(name) {
    await page.screenshot({path:path.join(out,name+width+".png")});
  }

  for (const name of pages) {
    await page.goto("http://localhost/"+name);
    await page.evaluate(async()=> {
      for (const img of document.images) img.loading="eager";
      await Promise.all([...document.images].map(img=>img.decode()));
    });
    await fits();
    assert.equal(await page.evaluate(()=>document.getAnimations().length),0);
    await shot(name);
    if (name==="home") {
      assert.equal(await page.locator('.welcome a[href="/inscription"]').count(),1);
      assert.equal(await page.locator('.welcome a[href="/clubs"]').count(),1);
      continue;
    }
    if (name==="start") {
      assert.equal(await page.locator(".db-plot").count(),0);
      continue;
    }
    if (name!=="rich") {
      assert.match(await page.innerText(".db-rank"),/ELO indisponible/);
      assert.match(await page.innerText(".db-identity"),/Sans club/);
      assert.equal(await page.locator(".db-poly").count(),0);
      if (name==="partial") {
        assert.match(await page.innerText(".db-wins"),/50 %/);
        assert.equal(await page.locator("#db-curve .db-trace").count(),1);
        await click('[data-days="7"]');
        assert.equal(await page.locator("#db-curve .db-trace").count(),0);
      } else {
        assert.equal(await page.locator(".db-plot").isVisible(),false);
        assert.match(await page.innerText("#db-no-curve"), name==="single" ? /Premier relevé/ : /Aucun relevé/);
        assert.equal(await page.locator(".db-spark path").count(),0);
      }
      continue;
    }

    const before = requests;
    assert.equal(await page.locator(".db-spark .db-trace").count(),4);
    assert.equal(await page.locator(".db-ring .game-icon.loaded").count(),1);
    assert.equal(await page.locator(".db-radar button").count(),5);
    for(const days of [7,90,30]){
      await click('[data-days="'+days+'"]');
      const cursor = page.locator(".db-plot input");
      await cursor.focus();
      await page.keyboard.press("Home");
      assert.equal(await cursor.inputValue(),"0");
      await page.keyboard.press("ArrowRight");
      assert.equal(await cursor.inputValue(),"1");
      await page.keyboard.press("End");
      const max = Number(await cursor.getAttribute("max"));
      assert.equal(await cursor.inputValue(),String(max));
      // render.py génère 89 points espacés de 24 h UTC, puis le total du profil.
      // Au passage à l’heure d’hiver, deux dates UTC peuvent partager une date à Paris.
      const series = await page.locator(".db-history").evaluate(el=>JSON.parse(el.dataset.charts));
      const first = series[90].points[0][0];
      const last = series[90].points.at(-1)[0];
      const dayInParis = new Intl.DateTimeFormat("fr-FR",{timeZone:"Europe/Paris"});
      const expected = new Map();
      const start = first + Math.max(0,89-days)*86400000;
      for(let t=start;t<=first+88*86400000;t+=86400000) expected.set(dayInParis.format(t),t);
      expected.set(dayInParis.format(last),last);
      const stamps = [...expected.values()];
      if(stamps[0]!==start) stamps.unshift(start);
      assert.deepEqual(series[days].points.map(row=>row[0]),stamps);
      assert.equal(max,stamps.length-1);
      await click(".db-plot input");
      const index = Number(await cursor.inputValue());
      assert.ok(index>0 && index<max);
      await click('[data-open="db-readings"]');
      await fits();
      assert.equal(await page.locator("#db-readings tbody tr").count(),max+1);
      await esc();
    }
    if(mobile) {
      await page.locator(".db-rank").evaluate(e=>e.scrollIntoView({block:"start"}));
      await shot("rank");
    }
    await click("#db-more");
    assert.equal(await page.locator(".weekly-gain-row:visible").count(),5);
    if (width <= 720) assert.ok(await page.evaluate(()=>
      [...document.querySelectorAll(".weekly-gain-row")].every(row=>
        row.querySelector(".weekly-gain-results").getBoundingClientRect().left >=
        row.querySelector(".brawler-portrait").getBoundingClientRect().right
      )), "Alignement du bilan sous le nom du brawler");
    await click("#db-more");
    for (const kind of ["classe","trophees"]) {
      await click('[data-kind="'+kind+'"]');
      for (const period of [30,7]) {
        await click('[data-period="'+period+'"]');
        const axis = page.locator(".db-radar button").nth(1);
        if (mobile && kind==="trophees" && period===7) {
          await page.locator(".db-modes").evaluate(e=>e.scrollIntoView({block:"start"}));
          await shot("radar");
        }
        await axis.focus();
        await page.keyboard.press("Enter");
        assert.ok(await page.locator(".db-mode-tip").isVisible());
        await esc();
        await click(".db-radar button");
        assert.match(await page.innerText(".db-mode-note"),/parties/);
        const link = await page.getAttribute(".db-mode-note a","href");
        assert.ok(link.includes(kind==="classe"?"/ranked":"/modes/") && link.includes("period="+period));
        await click('[data-open="db-mode-table"]');
        assert.ok(await page.locator('[data-group="'+kind+'-'+period+'"]').isVisible());
        await fits();
        await esc();
      }
    }
    assert.equal(requests,before,"Les interactions ne doivent déclencher aucune requête.");
    await page.locator(".db-week").evaluate(e=>e.scrollIntoView({block:"start"}));
    await shot("week");
    await page.evaluate(()=>scrollTo(0,document.documentElement.scrollHeight));
    if (mobile) assert.ok(await page.evaluate(()=>
      document.querySelector("footer").getBoundingClientRect().bottom<=document.querySelector(".ux-bottom").getBoundingClientRect().top));
  }
  await page.emulateMedia({reducedMotion:"no-preference"});
  await page.addInitScript(()=>{
    window.effects = new Set();
    document.addEventListener("animationstart",e=>window.effects.add(e.animationName));
  });
  await page.goto("http://localhost/rich");
  await page.waitForFunction(()=>document.querySelector(".ux-cup strong")?.textContent.replace(/\s/g,"")==="48535");
  await page.waitForFunction(()=>!document.getAnimations().length);
  assert.ok(await page.evaluate(()=>effects.has("db-arrive") && effects.has("db-line")));
  await fits();
  assert.deepEqual(errors,[]);
  console.log(width+" px OK");
  await page.close();
}

(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge"});
  try {
    for(const width of [1280,390,320,768,1024,1920]) await check(browser,width);
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
