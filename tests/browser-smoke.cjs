// Optional browser smoke test: Node + Playwright, with a prepared runtime.
// BROWSER_EXECUTABLE_PATH can point to an installed Chromium.
const {chromium}=require("playwright");
const http=require("node:http"), fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const root=path.resolve(process.env.PLAYGROUND_ROOT || path.join(__dirname,".."));
const base=process.env.PLAYGROUND_PATH || "/playground/";
const CSP="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self'; img-src 'self' data:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'";
const server=http.createServer((req,res)=>{
 let url=new URL(req.url,"http://localhost").pathname;
 let file=path.resolve(root,"."+url);
 if(url.endsWith("/"))file=path.join(file,"index.html");
 if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);res.end();return;}
 const mime={".html":"text/html",".js":"application/javascript",".css":"text/css",".py":"text/plain",".wasm":"application/wasm",".json":"application/json"}[path.extname(file)]||"application/octet-stream";
 res.writeHead(200,{"Content-Type":mime,"Content-Security-Policy":CSP});res.end(fs.readFileSync(file));
});
(async()=>{
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 let browser;
 try{
  browser=await chromium.launch({executablePath:process.env.BROWSER_EXECUTABLE_PATH||undefined,args:["--no-sandbox","--disable-dev-shm-usage"],headless:true});
  for(const width of [1366,375]){
   const page=await browser.newPage({viewport:{width,height:900},acceptDownloads:true});
   const errors=[], failed=[];page.on("pageerror",e=>errors.push(String(e)));page.on("requestfailed",r=>failed.push(r.url()));
   const get=id=>page.locator("#"+id);
   const wait=async(id,text)=>page.waitForFunction(({id,text})=>document.getElementById(id).textContent.includes(text),{id,text},{timeout:45000});
   await page.goto("http://127.0.0.1:"+server.address().port+base);
   await wait("runtime","Python ready");
   assert.equal(await get("run").isDisabled(),true);
   await get("original").click();await wait("scorecards","PASS · 7/7");
   assert.match(await get("scorecards").innerText(),/FAIL · 5\/7/);
   assert.equal(await get("result-rows").locator("tr").count(),7);
   await page.locator("#observe-form button").click();await wait("observed-outputs","ineligible");
   assert.match(await get("observed-outputs").innerText(),/eligible · 60d/);
   await get("decision").selectOption("eligible");await get("gold-window").fill("60");
   await page.locator("#review-form button").click();await wait("error","does not match");
   assert.equal(await get("run").isDisabled(),true);
   await get("decision").selectOption("ineligible");await get("gold-window").fill("30");
   await page.locator("#review-form button").click();await wait("review-status","Approved:");
   await get("run").click();await wait("scorecards","PASS · 8/8");
   assert.match(await get("scorecards").innerText(),/FAIL · 5\/8/);
   const downloadPromise=page.waitForEvent("download");await get("export").click();
   const downloaded=JSON.parse(fs.readFileSync(await (await downloadPromise).path(),"utf8"));
   assert.equal(downloaded.count,8);assert.equal(downloaded.original_count,7);
   assert.notEqual(downloaded.original_hash,downloaded.snapshot);
   for(const result of Object.values(downloaded.results))assert.equal(result.snapshot,downloaded.snapshot);
   assert.equal(downloaded.results.baseline.critical_failures,1);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   if(process.env.SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.SCREENSHOT_DIR,"regression-"+width+".png"),fullPage:true});
   await get("day").fill("29");assert.equal(await get("run").isDisabled(),true);
   await page.locator("#observe-form button").click();await get("observation").waitFor({state:"visible"});
   // The actual output does not include elapsed days; ensure both now use 30 days.
   assert.equal((await get("observed-outputs").innerText()).match(/eligible · 30d/g).length,2);
   await get("race-tab").click();await page.locator("#race-form button").click();await wait("race-note","False pass");
   assert.match(await get("race-cards").innerText(),/Broken rule\s+PASS/);
   await get("assertion").selectOption("immediate");await page.locator("#race-form button").click();await get("race-results").waitFor({state:"visible"});await wait("race-note","Caught");
   assert.match(await get("race-cards").innerText(),/Broken rule\s+FAIL/);
   await get("arrival").selectOption("no-duplicate");await get("assertion").selectOption("final");
   await page.locator("#race-form button").click();await get("race-results").waitFor({state:"visible"});await wait("race-note","Caught");
   assert.equal(await get("race-rows").locator("tr").count(),4);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   if(process.env.SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.SCREENSHOT_DIR,"race-"+width+".png"),fullPage:true});
   assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);
   console.log("PASS: "+width+"px — original, review rejection, accepted regression, frozen run export, changed inputs, stale-worker assertions; no page errors or failed requests");
   await page.close();
  }
 } finally {if(browser)await browser.close();server.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
