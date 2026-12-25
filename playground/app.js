"use strict";
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const e=document.createElement(tag); if(text!==undefined)e.textContent=text; if(cls)e.className=cls; return e; };
let worker, sequence=0, pending=new Map(), observed, approved, latest, raceLatest, loaded=false, busy=false;
const runtime=$("runtime");
function error(message){$("error").textContent=message;$("error").hidden=!message;if(message)$("error").scrollIntoView({block:"nearest"});}
function enable(){document.querySelectorAll("[data-runtime]").forEach(b=>b.disabled=!loaded||busy);$("review-fields").disabled=!observed||busy;$("run").disabled=!loaded||busy||!approved;}
function status(text){runtime.textContent=text;}
function fail(message){loaded=false;status("Python runtime unavailable");error(message);enable();for(const {reject} of pending.values())reject(new Error(message));pending.clear();}
try {
  worker=new Worker("worker.js");
  const timeout=setTimeout(()=>{worker.terminate();fail("Python did not load within 90 seconds. Refresh to retry.");},90000);
  worker.onmessage=({data})=>{
    if(data.type==="ready"){clearTimeout(timeout);loaded=true;status("Python ready · live browser execution");enable();return;}
    if(data.type==="fatal"){clearTimeout(timeout);fail(data.error);return;}
    const item=pending.get(data.id);if(!item)return;pending.delete(data.id);
    data.error?item.reject(new Error(data.error)):item.resolve(data.result);
  };
  worker.onerror=e=>{clearTimeout(timeout);fail(e.message||"Unable to start Python worker.");};
} catch(e){fail(e.message);}
function execute(action,args={}){return new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});worker.postMessage({id,action,args});});}
async function task(fn){if(!loaded||busy)return;busy=true;enable();error("");try{await fn();}catch(e){error(e.message);}finally{busy=false;enable();}}
function card(title,strong,detail,cls){const c=el("div",undefined,"card");c.append(el("h3",title),el("strong",strong,cls),el("p",detail));return c;}
function format(output){return output.decision+" · "+(output.window_days??"unknown")+"d · settled: "+(output.refunded?"yes":"no");}
function invalidate(){observed=undefined;approved=undefined;latest=undefined;$("observation").hidden=true;$("results").hidden=true;$("snapshot").textContent="Input changed. Run step 1 again.";$("review-status").className="notice";$("review-status").textContent="Run step 1 first. A draft cannot enter the regression dataset.";$("decision").value="";$("gold-window").value="";$("gold-refunded").value="false";enable();}
for(const id of ["day","window","receipt","missing"]){$(id).addEventListener("input",()=>{$("window").disabled=$("missing").checked;invalidate();});}
$("observe-form").addEventListener("submit",event=>{event.preventDefault();task(async()=>{
  const inputs=[Number($("day").value),$("missing").checked?null:Number($("window").value),$("receipt").value||null];
  invalidate();
  const result=await execute("observe",{day:inputs[0],window:inputs[1],receipt:inputs[2]});
  if(Number($("day").value)!==inputs[0]||($("missing").checked?null:Number($("window").value))!==inputs[1]||($("receipt").value||null)!==inputs[2])return;
  observed=result;
  $("source").textContent=observed.source;
  $("observed-outputs").replaceChildren(...["baseline","candidate"].map(v=>card(v,observed.outputs[v].decision,format(observed.outputs[v]))));
  $("observation").hidden=false;$("review-status").textContent="Draft captured. Choose the expected result from the source above.";
});});
$("review-form").addEventListener("submit",ev=>{ev.preventDefault();if(!observed)return;task(async()=>{
  const observation=observed, label={decision:$("decision").value,window_days:$("gold-window").value===""?null:Number($("gold-window").value),refunded:$("gold-refunded").value==="true"};
  const result=await execute("approve",{case:observation.case,label});
  if(observed!==observation)return;
  approved=result;latest=undefined;$("results").hidden=true;$("snapshot").textContent="Reviewed case ready to freeze.";
  $("review-status").textContent="Approved: "+approved.id+" · "+format(approved.gold);$("review-status").className="notice good";
});});
for(const id of ["decision","gold-window","gold-refunded"]){$(id).addEventListener("input",()=>{if(approved){approved=undefined;latest=undefined;$("results").hidden=true;$("review-status").textContent="Label changed. Review again before running the new case.";$("review-status").className="notice";$("snapshot").textContent="Label changed; no current run.";}});}
function showRun(result){
  latest=result;
  $("snapshot").textContent="Frozen snapshot "+result.snapshot+" · "+result.count+" cases · Original "+result.original_hash.slice(0,12)+" ("+result.original_count+" cases)";
  const cards=["baseline","candidate"].map(v=>{const x=result.results[v];return card(v,x.verdict+" · "+x.passed+"/"+x.total,x.critical_failures+" reviewed regression failure(s)",x.verdict==="PASS"?"good":"bad");});
  $("scorecards").replaceChildren(...cards);
  const table=$("result-rows");table.replaceChildren();
  result.results.baseline.rows.forEach((row,i)=>{
    const tr=el("tr");const name=el("td",row.id);name.dataset.label="Case";name.append(el("small",row.input.day+" days · policy "+(row.fixture.policy_days??"missing")));
    const expectedCell=el("td",format(row.expected));expectedCell.dataset.label="Expected";tr.append(name,expectedCell);
    for(const [label,output] of [["Baseline",row],["Candidate",result.results.candidate.rows[i]]]){const cell=el("td",output.pass?"PASS":"FAIL",output.pass?"good":"bad");cell.dataset.label=label;cell.append(el("small",format(output.actual)));tr.append(cell);}
    table.append(tr);
  });
  $("results").hidden=false;
}
$("run").addEventListener("click",()=>task(async()=>{if(!approved){error("Review and approve the new case first, or run the original seven cases.");return;}const runApproved=approved;const result=await execute("run",{approved:runApproved});if(approved===runApproved)showRun(result);}));
$("original").addEventListener("click",()=>task(async()=>showRun(await execute("run",{}))));
function showRace(result){
  raceLatest=result;$("race-cards").replaceChildren(card("Broken rule",result.broken_test,"Test verdict at selected assertion point",result.broken_test==="PASS"?"good":"bad"),card("Correct rule",result.fixed_test,"State remains tied to current revision","good"));
  const rows=$("race-rows");rows.replaceChildren();
  const fmt=x=>x?("Revision "+x[0]+" · "+x[1]):"Pending";
  for(const row of result.timeline){const tr=el("tr",undefined,row.same?"":"mismatch");const cells=[el("td",row.event),el("td",fmt(row.broken),row.same?"":"bad"),el("td",fmt(row.fixed))];cells.forEach((cell,i)=>cell.dataset.label=["Event","Broken rule","Correct rule"][i]);tr.append(...cells);rows.append(tr);}
  $("race-note").textContent=result.transient_mismatch&&result.broken_test==="PASS"?"False pass: a transient wrong state occurred, but the final-only assertion missed it.":result.broken_test==="FAIL"?"Caught: the broken rule exposed the wrong revision at the assertion point.":"No mismatch was detected at this assertion point.";
  $("race-results").hidden=false;
}
$("race-form").addEventListener("submit",ev=>{ev.preventDefault();task(async()=>{const a=$("arrival").value,b=$("assertion").value;const result=await execute("race",{order:a,assertion:b});if(a===$("arrival").value&&b===$("assertion").value)showRace(result);});});
for(const id of ["arrival","assertion"]){$(id).addEventListener("change",()=>{raceLatest=undefined;$("race-results").hidden=true;});}
function download(data,name){if(!data)return;const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));const a=el("a");a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$("export").addEventListener("click",()=>download(latest,"eval-run.json"));
$("race-export").addEventListener("click",()=>download(raceLatest,"race-run.json"));
function select(which){const refund=which==="refund";$("refund-lab").hidden=!refund;$("race-lab").hidden=refund;$("refund-tab").setAttribute("aria-pressed",refund);$("race-tab").setAttribute("aria-pressed",!refund);error("");}
$("refund-tab").addEventListener("click",()=>select("refund"));$("race-tab").addEventListener("click",()=>select("race"));
