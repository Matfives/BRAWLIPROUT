const assert = require("node:assert/strict");

module.exports = async ({name,page,width,shot,click}) => {
  const capture = [1280,390].includes(width);
  if (name==="rich-roster.html") {
    const grid = page.locator(".roster-grid");
    const columns = await grid.evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(" ").length);
    if(width>=1280) assert.equal(columns,4);
    const cards = page.locator(".roster-card:visible");
    assert.equal(await cards.count(),80);
    const compact = await cards.first().evaluate(el=>el.offsetHeight);
    await click('[data-density="detail"][type=button]');
    await page.reload();
    assert.equal(await grid.getAttribute("data-density"),"detail");
    const detail = await cards.first().evaluate(el=>el.offsetHeight);
    assert.ok(detail>compact);
    if(capture) await shot("detail-gallery");
    await click('[data-density="compact"][type=button]');
    await page.selectOption(".gallery-tools select","Rare");
    assert.ok(await cards.count()<80 && await cards.count()>0);
    await page.selectOption(".gallery-tools select","");
    const timings = await page.evaluate(()=>{
      const search = document.querySelector("#brawler-search");
      return Array.from({length:20},(_,i)=>{
        const start = performance.now();
        search.value = i%2 ? "" : "leon";
        search.dispatchEvent(new Event("input"));
        void document.querySelector(".roster-grid").offsetHeight;
        return performance.now()-start;
      }).sort((a,b)=>a-b);
    });
    console.log("gallery",width,columns,compact,detail,"ms",timings[10],timings[18]);
    await page.fill("#brawler-search","leon");
    assert.equal(await cards.count(),1);
    await page.fill("#brawler-search","<img src=x>");
    assert.equal(await cards.count(),0);
    await page.fill("#brawler-search","");
    assert.equal(await cards.count(),80);
    await cards.first().locator("img").evaluate(el=>el.dispatchEvent(new Event("error")));
    assert.equal(await cards.first().locator(".brawler-portrait-missing").count(),1);
  }
  if(name==="rich-maps.html") {
    assert.ok(await page.locator(".map-thumb img").count());
    assert.match(await page.getAttribute(".trophy-map-table a","href"),/#comparaison-carte/);
    const image = page.locator(".map-thumb img").first();
    const before = await page.locator(".map-thumb img").count();
    await image.evaluate(el=>el.dispatchEvent(new Event("error")));
    assert.equal(await page.locator(".map-thumb img").count(),before-1);
  }
  if(name==="rich-club.html") {
    assert.equal(await page.getByText("Récap du club",{exact:true}).count(),1);
    assert.equal(await page.locator(".club-coverage small").count(),3);
  }
  if(name==="rich-visitor.html" || name==="rich-login.html") {
    const trigger = page.locator(".ux-find");
    for (const key of ["Control+k","Meta+k"]) {
      await trigger.focus();
      await page.keyboard.press(key);
      assert.ok(await page.isVisible("#ux-search[open]"));
      await page.fill("#ux-search [name=tag]","<script>");
      await page.keyboard.press("Enter");
      assert.match(await page.innerText("#ux-search [role=status]"),/invalide/);
      await page.keyboard.press("Escape");
      assert.ok(await trigger.evaluate(n=>document.activeElement===n));
    }
    if(width<=1090) {
      assert.ok(await page.locator(".ux-bottom>*").count()<=5);
      await click("[data-ux-menu]");
      assert.ok(await page.isVisible("#ux-menu[open]"));
      await click("#ux-menu [data-close]");
      assert.ok(await page.locator("[data-ux-menu]").evaluate(el=>document.activeElement===el));
      await page.evaluate(()=>window.scrollTo(0,document.documentElement.scrollHeight));
      assert.ok(await page.evaluate(()=>document.querySelector("footer").getBoundingClientRect().bottom<=
        document.querySelector(".ux-bottom").getBoundingClientRect().top+1));
    } else {
      await page.setViewportSize({width,height:420});
      assert.ok(await page.evaluate(()=>{
        const menu=document.querySelector(".ux-rail");
        menu.scrollTop=80;
        return menu.scrollTop>0 && window.scrollY===0;
      }));
      await page.setViewportSize({width,height:1080});
    }
  }
  if(name==="rich-trophies.html") {
    for (const key of ["Home","End"]) {
      await page.focus(".explore input");
      await page.keyboard.press(key);
      assert.ok(await page.evaluate(()=>{
        const tip = document.querySelector(".explore output").getBoundingClientRect();
        const plot = document.querySelector(".explore").getBoundingClientRect();
        return tip.left>=plot.left-1 && tip.right<=plot.right+1 && tip.top>=plot.top-1 && tip.bottom<=plot.bottom+1;
      }));
    }
    const info = await page.evaluate(()=>{
      const el=document.querySelector(".explore svg");
      return [el.querySelectorAll("*").length,el.outerHTML.length];
    });
    console.log("svg trophées",width,...info);
  }
};
