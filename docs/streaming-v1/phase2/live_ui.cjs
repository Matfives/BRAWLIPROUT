// Depuis la racine du dépôt sous Windows avec Edge et playwright-core.
// Les seules requêtes transmises à TestClient sont celles du Studio et de la source.
const {chromium}=require("playwright-core");
const {spawn}=require("child_process"), assert=require("node:assert/strict");
const bridge=spawn(".venv/Scripts/python.exe",["-X","utf8","docs/streaming-v1/phase2/live_bridge.py"],{env:{...process.env,PYTHONPATH:process.cwd()},windowsHide:true});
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
 ctx.setDefaultTimeout(13000);
 await ctx.route("**/*",route=>{
  const req=route.request(),u=new URL(req.url());
  if(u.hostname!=="localhost")return route.abort();
  if(u.pathname.startsWith("/static/"))return route.fulfill({path:"app"+u.pathname});
  if(!/^\/(admin\/streaming|overlay)/.test(u.pathname))return route.abort();
  const headers={};
  for(const key of ["authorization","content-type"]) if(req.headers()[key]) headers[key]=req.headers()[key];
  routes.set(++id,route);
  bridge.stdin.write(JSON.stringify({id,method:req.method(),headers,path:u.pathname+u.search,body:req.postData()})+"\n");
 });
 const page=await ctx.newPage();
 page.on('dialog',d=>d.accept());
 await page.goto("http://localhost/admin/streaming?tag=2ABC123");
 await page.click("#issue-link");
 await page.waitForSelector("#secret-link input");
 const url=await page.inputValue("#secret-link input");
 const obs=await ctx.newPage();
 await obs.goto(url);
 await obs.waitForSelector(".ov-brand");
 assert.equal(calls,0);
 const command=async action=>{
   const done=page.waitForResponse(r=>r.request().method()==="POST");
   await page.click("[data-command="+action+"]");
   assert.equal((await done).status(),200);
   await page.waitForSelector("#apply-overlay:enabled");
 };
 await command("start");
 await obs.waitForSelector(".ov-identity strong:text-is('Orion')");
 assert.equal(calls,2);
 await command("extend");
 await page.check("[name=model][value=goal]");
 await page.click("[data-add='500']");
 await page.click("#apply-overlay");
 await obs.waitForSelector(".ov-goal");
 assert.equal(calls,2);
 await command("reset");
 await command("stop");
 await page.waitForSelector("#live-list details:nth-child(2)");
 await page.click("#revoke-link");
 await obs.waitForSelector(".ov-brand",{state:"detached"});
 console.log("OK — création, lecture, démarrage automatique, prolongation, objectif, reset, arrêt, 2 bilans, révocation");
 }finally{await browser.close();bridge.stdin.end();}
})().catch(err=>{console.error(err.message.split("Call log")[0]);process.exitCode=1;});
