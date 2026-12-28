const fs=require('fs'),path=require('path'),{chromium}=require('playwright-core'),root=process.env.V3_OUT;
(async()=>{
const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking']});
try {
const pages=['liste','choix','duel','bord','classe','detail'];
async function start(width){
const page=await browser.newPage({viewport:{width,height:width<=768?844:950},isMobile:width<=768,hasTouch:width<=768,reducedMotion:'reduce',serviceWorkers:'block'});
page.setDefaultTimeout(4000);
page.on('pageerror',e=>console.log(page.url(),e.message));
await page.route('**/*',route=>{
const {hostname,pathname}=new URL(route.request().url()),base=path.basename(pathname);
if(hostname==='cdn.brawlify.com'&&['Masters.png','8000000.png','28000014.png'].includes(base))return route.fulfill({path:path.join('docs/ux-v2/assets/',base),headers:{'access-control-allow-origin':'*'}});
if(hostname==='localhost'){
 if(pathname.startsWith('/static/'))return route.fulfill({path:path.join('app',pathname)});
 if(fs.existsSync(path.join(root,base))&&base)return route.fulfill({path:path.join(root,base)});
}
return route.abort();
});
return page;
}
const go=async(p,n)=>{await p.goto('http://localhost/'+n+'.html');await p.evaluate(()=>document.fonts.ready)};
const assert=require("node:assert/strict");
for(const w of [320,390,430,768,1280,1920]){
 const p=await start(w);
 let current, refused=false, downloads=0;
 const profiles=[];
 p.on("request",r=>{if(r.url().endsWith("/resume"))profiles.push(r.headers()["x-bst-profile"])});
 p.on("download",()=>downloads++);
 await p.route("**/sessions-jeu/*/resume",r=>refused ? r.fulfill({status:403}) : r.fulfill({path:path.join(root,current+".json"),contentType:"application/json"}));
 const errors=[];
 p.on('pageerror',err=>errors.push(err.message));
 for(const name of pages){
   current=name;
   await go(p,name);
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),w+" overflow "+name);
   if(name==="bord")assert(await p.locator('.db-shortcuts a[href="/sessions-jeu"]').isVisible());
   if(name==="choix")assert(await p.locator('a[href*="?compare="]').count());
   if(name==="detail"||name==="classe"){
     if(w===390){
       const source=await p.locator('#ps-export').getAttribute('data-source');
       assert.match(source,/^\/sessions-jeu\/\d{8}T\d{12}Z\/resume$/);
       const waiting=p.waitForEvent('download');
       await p.locator('#ps-export').click();
       const download=await waiting;
       const file=path.join(root,name+".png");await download.saveAs(file);
       const bytes=fs.readFileSync(file);
       assert.equal(bytes.readUInt32BE(16),1080);assert.equal(bytes.readUInt32BE(20),1080);
       refused=true;
       const count=downloads;
       await p.locator('#ps-export').click();
       await p.getByText('Export indisponible.',{exact:false}).waitFor();
       assert.equal(downloads,count);
       assert.deepEqual(profiles.splice(0),["#MATHIS","#MATHIS"]);
       refused=false;
       await go(p,name);
     }
   }
   if(name==="liste"){
      await p.locator('select[name="kind"]').selectOption("rank");
      await p.locator('select[name="kind"]').selectOption("");
   }
   if(name==="liste" && w<=430){
      await p.locator('[data-ux-menu]').click();
      assert(await p.locator('#ux-menu a[href="/sessions-jeu"]').isVisible());
      await p.locator('#ux-menu [data-close]').click();
   }
   if(name==="detail"){
      assert.equal(await p.locator(".ps-chart").count(),2);
      await p.locator("summary").filter({hasText:"Coéquipiers"}).click();
      assert(await p.locator("th").filter({hasText:"Jade"}).isVisible());
      await go(p,name);
   }
   if(name==="classe")assert.equal(await p.locator(".ps-chart").count(),1);
   if([390,1280].includes(w))await p.screenshot({path:path.join(root,name+w+".jpg"),quality:90,fullPage:name==="detail"});
 }
 console.log(w,pages.length,errors);
 assert.equal(errors.length,0);await p.close();
}
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
