// Contrôle manuel optionnel avec le même moteur que tests/weekly-browser.cjs.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");

async function check(browser, width) {
  const touch = width <= 768;
  const page = await browser.newPage({
    viewport: {width, height: touch ? (width===768 ? 1024 : 844) : 1060},
    hasTouch: touch, isMobile: touch, reducedMotion: "reduce"
  });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type()==="error") errors.push(m.text()); });
  await page.route(/^https?:/, route => {
    errors.push("Requête réseau");
    return route.abort();
  });
  page.setDefaultTimeout(3000);
  const click = selector => touch ? page.tap(selector) : page.click(selector);
  const close = () => page.keyboard.press("Escape");
  const fits = async () => assert.ok(await page.evaluate(() =>
    document.body.scrollWidth <= innerWidth &&
    [...document.querySelectorAll("dialog[open],.panel")].every(e=>e.scrollWidth<=e.clientWidth+1)
  ), "Débordement à "+width);
  const shot = async name => {
    if (process.env.OUT) await page.screenshot({path:path.join(process.env.OUT,name+".png")});
  };

  await page.goto(pathToFileURL(path.join(__dirname,"index.html")).href);
  await page.waitForSelector("#mark");
  assert.ok(await page.evaluate(()=>[...document.images].every(img=>img.naturalWidth)));
  assert.equal(await page.locator(".metric strong").nth(2).textContent(),"63,8 %");
  assert.equal(await page.evaluate(()=>document.getAnimations().length),0);
  await fits();
  await shot(width);

  for (const days of [7,90,30]) {
    await click(`[data-days="${days}"]`);
    await page.focus("#cursor");
    await page.keyboard.press("Home");
    assert.equal(await page.inputValue("#cursor"),"0");
    await page.keyboard.press("ArrowRight");
    assert.equal(await page.inputValue("#cursor"),"1");
    await page.keyboard.press("End");
    assert.equal(await page.inputValue("#cursor"),String(days-1));
    await click("#cursor");
    const n = Number(await page.inputValue("#cursor"));
    assert.ok(n>0 && n<days-1);
    await click('[data-open="releves"]');
    assert.equal(await page.locator("tbody tr").count(),days);
    await fits();
    await close();
  }
  await click('[data-open="rang"]');
  assert.equal(await page.locator("progress").getAttribute("value"),"340");
  await close();
  await click(".radar button:nth-of-type(2)");
  assert.match(await page.innerText(".mode-note"),/Prime.*60 %/);
  await page.focus(".radar button:nth-of-type(3)");
  await page.keyboard.press("Enter");
  assert.match(await page.innerText(".mode-note"),/Braquage.*80 %/);
  await click('.radar svg');
  await click('[data-open="modes-list"]');
  assert.equal(await page.locator("tbody tr").count(),5);
  await fits();
  await close();
  await click('[data-open="liste"]');
  await click('[data-sort="3"]');
  assert.match(await page.innerText("tbody tr:first-child"),/Léon/);
  await page.fill("dialog input","colt");
  assert.equal(await page.locator("tbody tr").count(),1);
  await fits();
  await click(".close");

  if (touch) {
    await click(".bottom a[href='#classe']");
    await page.waitForSelector(".bottom [aria-current][href='#classe']");
    await shot(width+"-classe");
    await click(".bottom button");
    await click("dialog a[href='#profil']");
  } else {
    await click(".rail a[href='#profil']");
  }
  await click('dialog [data-open="club"]');
  await fits();
  await click('[data-open="player-1"]');
  assert.match(await page.innerText("h1"),/Pixel/);
  await click('[data-open="bilan"]');
  assert.match(await page.innerText("dialog"),/Pixel/);
  await close();
  await page.keyboard.press("Control+k");
  await page.fill("dialog input","#2PG");
  await click('[data-open="player-0"]');
  assert.equal(await page.textContent(".identity strong"),"Nova");
  await click("#atelier summary");
  await click('[data-state="empty"]');
  await click('[data-state="error"]');
  await click(".example button");
  assert.equal(await page.locator(".skeleton").count(),2);
  await fits();
  await page.emulateMedia({reducedMotion:"no-preference"});
  await page.reload();
  await page.waitForFunction(()=>document.querySelector(".metric strong")?.textContent.replace(/\s/g,"")==="48256");
  assert.deepEqual(errors,[]);
  console.log(width+" px OK");
  await page.close();
}

(async()=>{
  const browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge"});
  try {
    for (const width of [320,390,768,1280,1920]) await check(browser,width);
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error); process.exitCode=1;});
