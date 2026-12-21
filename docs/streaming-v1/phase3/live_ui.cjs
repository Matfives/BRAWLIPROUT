// Depuis la racine du dépôt sous Windows avec Edge et playwright-core.
// Les seules requêtes transmises à TestClient sont celles du Studio et de la source.
const {chromium}=require("playwright-core");
const {spawn}=require("child_process"), assert=require("node:assert/strict");
const bridge=spawn(".venv/Scripts/python.exe",["-X","utf8","docs/streaming-v1/phase2/live_bridge.py"],{env:{...process.env,STUDIO_MULTI:"1",PYTHONPATH:process.cwd()},windowsHide:true});
bridge.stderr.pipe(process.stderr);
let id=0, calls=0;
const routes=new Map();
require("readline").createInterface({input:bridge.stdout}).on("line",line=>{
  const data=JSON.parse(line);
  calls=data.calls;
  const r=routes.get(data.id);
  routes.delete(data.id);
  if(data.status>=400 && data.status!==404) console.log(r.request().method(),new URL(r.request().url()).pathname,data.status);
  r.fulfill({status:data.status,contentType:data.contentType,body:data.body});
});
(async()=>{
 const browser=await chromium.launch({channel:"msedge"});
 try{
 const ctx=await browser.newContext();
 ctx.setDefaultTimeout(20000);
 await ctx.route("**/*",route=>{
  const req=route.request(),u=new URL(req.url());
  if(u.hostname!=="localhost")return route.abort();
  if(u.pathname.startsWith("/static/"))return route.fulfill({path:"app"+u.pathname});
  if(!/^\/(admin\/streaming|streaming|overlay)/.test(u.pathname))return route.abort();
  const headers={};
  for(const key of ["authorization","content-type"]) if(req.headers()[key]) headers[key]=req.headers()[key];
  routes.set(++id,route);
  bridge.stdin.write(JSON.stringify({id,method:req.method(),headers,path:u.pathname+u.search,body:req.postData()})+"\n");
 });
 const page=await ctx.newPage();
 page.on('dialog',d=>d.accept());
 const member = await ctx.newPage();
 const panel = "http://localhost/admin/streaming/pilotage";
 console.log("Mode initial");
 await page.goto(panel);
 await member.goto("http://localhost/streaming");
 await member.waitForSelector("text=accès limité");
 assert.equal(await member.locator("#studio-config").count(),0);
 async function submit(form){
   await form.locator("[name=confirm]").check();
   await Promise.all([page.waitForNavigation(),form.locator("button").click()]);
 }
 await page.selectOption("[name=mode]","verified");
 await submit(page.locator("form").filter({has:page.locator("[name=mode]")}));
 console.log("Ouverture");
 await member.reload();
 await member.click("#issue-link");
 await member.waitForSelector("#secret-link input");
 const obs = await ctx.newPage();
 await obs.goto(await member.inputValue("#secret-link input"));
 await obs.waitForSelector(".ov-brand");
 assert.equal(calls,0);
 console.log("Départ");
 await member.click("[data-command=start]");
 await obs.waitForSelector(".ov-identity strong:text-is('Orion')");
 assert.equal(calls,2);
 console.log("Supervision");
 await page.reload();
 await page.waitForSelector(".studio-player:has-text('Nova')");
 console.log("Arrêt");
 await submit(page.locator("form.emergency"));
 await member.waitForSelector("text=temporairement désactivé");
 await obs.waitForSelector(".ov-brand",{state:"detached"});
 assert.equal(calls,2);
 console.log("OK — ouverture administrateur, compte vérifié, démarrage, supervision et coupure générale");
 }finally{await browser.close();bridge.stdin.end();}
})().catch(err=>{console.error(err.message.split("Call log")[0]);process.exitCode=1;});
