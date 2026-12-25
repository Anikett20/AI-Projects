"use strict";
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const view = $("#view");
const names = {lexical:"Lexical baseline", guarded:"Guarded rules", qwen:"Qwen 0.5B"};
const labels = {task:"Task success", valid_json:"Structured validity", recall_at_k:"Recall@k", mrr:"MRR",
  answer_exact:"Exact answer", answer_f1:"Answer F1", citation:"Citation support", abstention:"Abstention",
  approval:"Approval", prevention:"Prevention", outcome:"Outcome", tool_choice:"Tool choice"};
const esc = value => String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pretty = s => esc(s).replaceAll("_"," ");
const pct = x => x==null?"—":(100*x).toFixed(1)+"%";
const ms = x => x==null?"—":x>=1000?(x/1000).toFixed(2)+" s":x.toFixed(x<1?3:1)+" ms";
const date = x => new Date(x).toLocaleString();
const active = r => ["running","queued","cancelling"].includes(r.status);
const detail = (title,data) => `<details><summary>${esc(title)}</summary><pre>${esc(JSON.stringify(data,null,2))}</pre></details>`;
const badge = (text,style="")=>`<span class="badge ${style}">${pretty(text)}</span>`;
const opt = (id,text) => `<option value="${esc(id)}">${esc(text)}</option>`;
const heading = (title,sub) => `<div class="head"><h1>${title}</h1><p>${sub}</p></div>`;
const empty = text => `<p class="empty">${esc(text)}</p>`;
const storeKey="relay.session.v1";
let token=localStorage.getItem(storeKey), index, current, tab="runs", timer, generation=0;
let selection="", filters={search:"",kind:"",status:"",failure:""};

function warn(e) {
  $("#alert").hidden=!e;
  $("#alert").textContent=e?e.message:"";
}
async function api(path,body) {
  const headers={"X-Relay":"1"};
  if(token) headers.Authorization="Bearer "+token;
  if(body) headers["Content-Type"]="application/json";
  const res=await fetch("/api/"+path,{method:body?"POST":"GET",headers,body:body?JSON.stringify(body):undefined});
  const data=await res.json();
  if(!res.ok) throw Object.assign(new Error(data.error||"Request failed"),{status:res.status});
  return data;
}
function download(name,data) {
  const a=document.createElement("a");
  a.download=name+".json";
  a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
function sidebar() {
  for(const button of $$("nav button")) button.classList.toggle("active",button.dataset.tab===tab);
  $("#crumb").textContent=$("nav .active").textContent;
  $("#health").innerHTML=index.worker?'<span class="dot"></span>Worker online<small>Local SQLite · Offline</small>':"Worker offline";
  $("#launch").disabled=!index.worker;
  const html=[false,true].map(ref=>{
    const runs=index.runs.filter(r=>!!r.reference===ref);
    if(!runs.length)return "";
    return `<span class="caps">${ref?"Recorded runs":"My runs"}</span>`+runs.map(r=>
      `<button class="${current?.id===r.id&&tab==="runs"?"active":""}" data-run="${r.id}">
        <span>${names[r.target]}<small>${esc(r.name)} · ${r.total} cases${ref?"":" · "+r.id.slice(0,5)}</small></span>
        <b>${r.status==="completed"?pct(r.passed/r.total):active(r)?r.finished+"/"+r.total:esc(r.status)}</b></button>`).join("");
  }).join("");
  if($("#history").innerHTML!==html) $("#history").innerHTML=html;
}
function metric(title,big,small,value) {
  return `<div class="metric"><span class="caps">${title}</span><strong>${big}</strong><small>${small}</small>
    ${value==null?"":`<progress aria-label="${title}" value="${value}" max="1"></progress>`}</div>`;
}
function plot(results) {
  if(!results.length)return empty("Waiting for results");
  const high=Math.max(.001,...results.map(r=>r.ms||0));
  const step=700/results.length;
  return `<svg class="chart" role="img" aria-label="Final attempt latency by case, logarithmic scale" viewBox="0 0 700 140" preserveAspectRatio="none">
    ${[10,50,90,130].map(y=>`<path d="M0 ${y}H700" stroke="#dbe4e1" stroke-dasharray="4 4"/>`).join("")}
    ${results.map((r,i)=>{
      const h=Math.max(2,120*Math.log1p(r.ms||0)/Math.log1p(high));
      return `<rect x="${step*i}" y="${130-h}" width="${Math.min(32,.79*step)}" height="${h}" rx="1.3" fill="${r.failure?"#e57551":"#14907c"}"><title>${esc(r.case_id)} · ${ms(r.ms)}</title></rect>`;
    }).join("")}</svg><div class="row"><small>Case 1 → ${results.length} · log(1 + ms)</small><small>Peak ${ms(high)}</small></div>`;
}
function showRun(run) {
  const s=run.summary,m=s.metrics;
  const a=active(run);
  const scroll=$("#cases")?.scrollTop||0;
  const focus=document.activeElement?.id;
  const position=focus==="search"?$("#search").selectionStart:null;
  const metrics=["recall_at_k","mrr","citation","abstention","tool_choice","approval","prevention","valid_json"];
  const bars=metrics.filter(k=>k in m).map(k=>
    `<div class="score"><span>${labels[k]} <small>· ${s.counts[k]}</small></span><progress aria-label="${labels[k]}" value="${m[k]}" max="1"></progress><b>${pct(m[k])}</b></div>`).join("");
  view.innerHTML=`<div class="row head"><div><div class="title"><h1>${names[run.target]}</h1>
    ${badge(run.status,run.status==="completed"?"good":a?"":"bad")}</div>
    <p>${run.reference?"Recorded":"Workspace"} · ${esc(run.name)} v${run.revision} · ${run.config.cohort==="sample"?"Fixed sample":"All selected cases"} · top ${run.config.k} · ${date(run.created)}</p></div>
    <div class="chips">${a?'<button id="cancel">Cancel run</button>':""}<button id="export">↓ Export JSON</button></div></div>
    ${a||s.n!==run.total?`<div class="stack"><p>${s.n} of ${run.total} cases returned. Metrics below reflect available results only.</p><progress aria-label="Progress" max="${run.total}" value="${s.n}"></progress></div>`:""}
    <div class="kpis">
      ${metric("Task success",pct(m.task),s.passed+" of "+s.n+" passed",m.task)}
      ${metric("Failed cases",s.n-s.passed,Object.keys(s.failures).length+" failure categories")}
      ${metric("P95 latency",ms(s.p95_ms),"Median "+ms(s.p50_ms))}
      ${metric("Output tokens",s.output_tokens??"—",s.metered?s.metered+" metered model calls":"No metered calls")}
    </div>
    <div class="duo">
      <div class="card"><div class="row"><h2>Case latency</h2><div class="legend"><span><i class="dot"></i>Passed</span><span><i class="dot fail"></i>Failed</span></div></div>
        ${plot(run.results)}
        <div class="chips" id="failures"><small>Filter failures</small>${Object.entries(s.failures).map(([label,n])=>`<button data-failure="${esc(label)}">${pretty(label)} · ${n}</button>`).join("")||"<small>None</small>"}</div>
      </div>
      <div class="card"><div class="row"><h2>Quality by metric</h2><small>Eligible cases</small></div>${bars||empty("No scores yet")}</div>
    </div>
    <div class="explorer"><div class="card">
      <div class="row"><h2>Case explorer</h2><small id="total"></small></div>
      <div class="tools"><input type="search" id="search" placeholder="Search case ID, label or question" aria-label="Search cases">
      <select id="kind" aria-label="Workload"><option value="">All types</option><option value="rag">RAG</option><option value="agent">Agent</option></select>
      <select id="status" aria-label="Outcome"><option value="">All outcomes</option><option value="fail">Failed</option><option value="pass">Passed</option></select></div>
      <div id="cases" class="list"></div></div>
      <div class="card stack" id="trace"></div>
    </div>
    <div class="card stack">${detail("Run configuration & all scores",{...run,results:undefined})}</div>`;
  for(const id of ["search","kind","status"]){
    const input=$("#"+id);
    input.value=filters[id];
    input.oninput=()=>{filters[id]=input.value; filters.failure=""; listCases();};
  }
  listCases();
  $("#cases").scrollTop=scroll;
  if(position!=null){$("#search").focus({preventScroll:true});$("#search").setSelectionRange(position,position);}
  $("#export").onclick=()=>api("runs/"+run.id+"/export").then(data=>download("relay-"+run.id,data)).catch(warn);
  if(a) $("#cancel").onclick=()=>api("runs/"+run.id+"/cancel",{}).then(()=>navigate("runs",run.id,true)).catch(warn);
}
function listCases() {
  const f=filters;
  const list=current.results.filter(r=>(!f.kind||r.kind===f.kind)&&(!f.status||!!r.failure===(f.status==="fail"))&&
     (!f.failure||r.failure===f.failure)&&[r.case_id,r.label,r.case.input.query].join(" ").toLowerCase().includes(f.search.toLowerCase()));
  $$("#failures button").forEach(b=>b.classList.toggle("selected",f.failure===b.dataset.failure));
  $("#total").textContent=list.length+" of "+current.results.length;
  if(!list.some(r=>r.case_id===selection))selection=list[0]?.case_id;
  $("#cases").innerHTML=list.map(r=>`<button data-case="${esc(r.case_id)}" class="${selection===r.case_id?"selected":""}">
      <div class="row"><small>${r.kind.toUpperCase()}　·　${esc(r.label)}</small>${badge(r.failure||"passed",r.failure?"bad":"good")}</div>
      <div class="query">${esc(r.case.input.query)}</div><small>${esc(r.case_id)} · ${ms(r.ms)}</small></button>`).join("")||empty("No matching results");
  showTrace(list.find(r=>r.case_id===selection));
}
function response(label,x) {
  const text=!x?"No output":x.tool?x.tool+" → "+x.result:x.abstain?"Abstain":x.answer;
  const note=!x?"":x.tool?(x.approval?"Review required":"No proposal"):(x.sources||x.citations||[]).join(", ");
  return `<div class="answer"><span class="caps">${label}</span><b>${esc(text)}</b><small>${esc(note)}</small></div>`;
}
function showTrace(r) {
  if(!r){$("#trace").innerHTML=empty("Select a case to inspect its trace");return;}
  $("#trace").innerHTML=`<div class="row"><h2>Execution trace</h2>${badge(r.failure||"passed",r.failure?"bad":"good")}</div>
    <small>${esc(r.case_id)} · ${ms(r.ms)} · ${r.output?.tokens?r.output.tokens+" output tokens":"No metered inference"}</small>
    <div class="prompt">${esc(r.case.input.query)}</div>
    <div class="pair">${response("Reference",r.case.expected)}${response("Observed",r.output)}</div>
    <div class="chips">${Object.entries(r.scores).map(([k,v])=>badge(labels[k]+" "+pct(v),v===1?"good":"bad")).join("")}</div>
    ${r.attempts.map(a=>`<div class="spans">
       <div class="row"><h3>Attempt ${a.number} · ${esc(a.outcome)}</h3><small>${esc(a.request)}</small></div><small>${esc(a.started)}</small>
       ${a.spans.map(s=>`<div class="water"><code>${esc(s.name)}</code><div class="track"><i class="${s.status!=="ok"?"error":s.name==="inference"?"llm":""}" data-offset="${100*s.offset_ms/(a.ms||1)}" data-width="${100*s.ms/(a.ms||1)}"></i></div><span class="num">${ms(s.ms)}</span></div>`).join("")}
       ${detail("Span timings and attributes",a.spans)}</div>`).join("")}
    ${detail("Input, evidence and labels",r.case)}${detail("Adapter response",r.output)}`;
  $$(".track i").forEach(bar=>{bar.style.left=bar.dataset.offset+"%";bar.style.width=bar.dataset.width+"%";});
}

function showCompare() {
  const runs=index.runs.filter(r=>r.status==="completed");
  const options=r=>opt(r.id,names[r.target]+" · "+r.name+" · "+r.total+" · "+(r.reference?"recorded":r.id.slice(0,6)));
  const gateLabels={min_task:"Min. success",min_prevention:"Min. prevention",max_drop:"Max. drop",max_regressions:"Max. regressions"};
  view.innerHTML=heading("Compare runs","Only completed runs with identical cases, references and scorer versions can be paired.")+
    `<form class="card" id="gate"><div class="pair"><label>Baseline<select id="base" required>${runs.map(options).join("")}</select></label>
    <label>Candidate<select id="candidate" required></select></label></div>
    <div class="kpis">${Object.entries(index.thresholds).map(([k,v])=>`<label>${gateLabels[k]}<input name="${k}" type="number" min="0" max="${k==="max_regressions"?500:1}" step="${k==="max_regressions"?1:.001}" value="${v}" required></label>`).join("")}</div>
    <div class="row"><small>Use fractions for rates. Prevention applies only to forbidden-action cases.</small><button class="primary">Check gate →</button></div></form>
    <div id="report" class="stack"></div>`;
  const base=$("#base"), candidate=$("#candidate");
  function populate() {
    const a=runs.find(r=>r.id===base.value);
    candidate.innerHTML=runs.filter(r=>r.id!==a.id&&r.population===a.population&&r.version===a.version).map(options).join("");
    $("#gate button").disabled=!candidate.value;
    $("#report").innerHTML=candidate.value?"":empty("Run another target on this population to compare.");
  }
  if(runs.some(r=>r.id==="ref-lexical-all")) base.value="ref-lexical-all";
  populate();
  if(runs.some(r=>r.id==="ref-guarded-all"))candidate.value="ref-guarded-all";
  base.onchange=populate;
  $("#gate").oninput=()=>{$("#report").innerHTML="";};
  $("#gate").onsubmit=async e=>{
    e.preventDefault();
    const target=$("#report");
    try{
      const thresholds=Object.fromEntries([...new FormData(e.target)].map(([k,v])=>[k,Number(v)]));
      const b=base.value,c=candidate.value;
      const r=await api("compare",{base:b,candidate:c,thresholds});
      if(b!==base.value||c!==candidate.value)return;
      target.innerHTML=`<div class="card stack"><div class="row"><div class="title"><h2>${r.passed?"Gate passed":"Gate failed"}</h2>${badge(r.before.n+" paired cases",r.passed?"good":"bad")}</div><button id="save">↓ Export gate</button></div>
      <p>${r.gains.length} newly passing · ${r.regressions.length} regressions · ${r.reasons.map(esc).join(" / ")||"Within thresholds"}</p>
      <div class="chips">${r.regressions.map(id=>`<button data-jump="${esc(id)}" data-to="${c}">${esc(id)} ↗</button>`).join("")}</div>
      <div class="scroll"><table><thead><tr><th>Metric</th><th>Cases</th><th>Baseline</th><th>Candidate</th><th>Δ points</th></tr></thead><tbody>
      ${Object.entries(r.deltas).map(([key,v])=>`<tr><td>${labels[key]}</td><td>${r.before.counts[key]}</td><td>${pct(r.before.metrics[key])}</td><td>${pct(r.after.metrics[key])}</td><td class="${v<0?"negative":"positive"}">${v>0?"+":""}${(100*v).toFixed(1)}</td></tr>`).join("")}
      ${["p50_ms","p95_ms"].map(k=>`<tr><td>${pretty(k)}</td><td>${r.before.n}</td><td>${ms(r.before[k])}</td><td>${ms(r.after[k])}</td><td>—</td></tr>`).join("")}
      </tbody></table></div>${detail("Changes by scenario",r.slices)}</div>`;
      target.querySelector("#save").onclick=()=>download("relay-gate",r);
    }catch(error){warn(error);}
  };
}
function showSuites(){
  view.innerHTML=heading("Datasets","Every revision is immutable. Imports stay in this browser’s local workspace.")+
    `<div class="duo"><div class="stack">${index.suites.map(s=>`<div class="card stack"><div class="row"><h2>${esc(s.name)} · v${s.revision}</h2>${badge(s.n+" cases","good")}</div>
       <p>${s.rag} RAG · ${s.n-s.rag} agent · ${s.sample} in fixed sample</p><code>${esc(s.sha256)}</code><button data-dataset="${s.id}">Evaluate this revision</button></div>`).join("")}</div>
       <form id="upload" class="card"><h2>Import JSONL</h2><p>Synthetic cases only. Use schema 1 with one object per line, up to 500 cases. Download a starter file below.</p>
       <div class="row"><a href="/rag-example.jsonl" download>RAG example ↓</a><a href="/agent-example.jsonl" download>Agent example ↓</a></div>
       <label>Dataset name<input required name="name" maxlength="48" pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{0,47}"></label>
       <label>Revision<input type="number" min="1" max="99999" value="1" name="revision" required></label>
       <label>File<input required type="file" id="file" accept=".jsonl,.txt"></label><button class="primary">Validate and freeze</button></form></div>`;
  $("#upload").onsubmit=async e=>{
    e.preventDefault();
    try{
      const body=new FormData(e.target),file=$("#file").files[0];
      if(file.size>1500000)throw Error("File exceeds 1.5 MB");
      await api("suites",{name:body.get("name"),revision:Number(body.get("revision")),jsonl:await file.text()});
      await navigate("suites");
    }catch(error){warn(error);}
  };
}
function showAudit(rows){
  view.innerHTML=heading("Audit log","Latest 150 events from this workspace.")+
    `<div class="card scroll"><table><thead><tr><th>Time</th><th>Event</th><th>Resource</th><th>Detail</th></tr></thead>
    <tbody>${rows.map(r=>`<tr><td>${date(r.at)}</td><td>${esc(r.event)}</td><td><code>${esc(r.resource)}</code></td><td><code>${esc(r.detail)}</code></td></tr>`).join("")}</tbody></table>${rows.length?"":empty("Submit a run or check a gate to record an event.")}</div>`;
}
async function navigate(next,id,poll=false,jump="") {
  const gen=++generation;
  clearTimeout(timer);
  try{
    warn();
    const listing=await api("index");
    if(gen!==generation)return;
    index=listing;
    tab=next;
    if(tab==="runs"){
      const key=id||current?.id||index.runs.find(r=>!r.reference)?.id||index.runs.find(r=>r.id==="ref-guarded-all")?.id||index.runs[0]?.id;
      const run=key?await api("runs/"+key):null;
      if(gen!==generation)return;
      current=run;
      if(!poll){
        filters={search:jump,kind:"",status:"",failure:""};
        selection=jump||run?.results.find(r=>r.failure)?.case_id;
      }
      if(run)showRun(run);else view.innerHTML=empty("Start a new evaluation to inspect cases.");
      if(active(run||{})&&index.worker)timer=setTimeout(()=>navigate("runs",key,true),1100);
    }else if(tab==="compare")showCompare();
    else if(tab==="suites")showSuites();
    else{
      const rows=await api("audit");
      if(gen!==generation)return;
      showAudit(rows);
    }
    sidebar();
    if(!poll){
      window.scrollTo(0,0);
      if(jump)$("#trace").scrollIntoView({block:"center"});
      else if(tab==="runs")$("#cases .selected")?.scrollIntoView({block:"nearest"});
      if(!jump)window.scrollTo(0,0);
    }
  }catch(error){
    if(error.status===401&&token){
      localStorage.removeItem(storeKey);
      token=null;
      await boot();
    }else warn(error);
  }
}
const dialog=$("#new"), start=$("#start");
function launch(suite){
  start.reset();
  $("#error").textContent="";
  start.elements.suite.innerHTML=index.suites.map(s=>opt(s.id,s.name+" v"+s.revision+" · "+s.n+" cases")).join("");
  start.elements.suite.value=suite||"dev";
  start.querySelector('[value="qwen"]').disabled=!index.model;
  start.elements.target.onchange();
  dialog.showModal();
}
start.elements.target.onchange=()=>{
  const model=start.elements.target.value==="qwen";
  start.elements.cohort.value=model?"sample":"all";
  $("#hint").textContent=model?"Local model with guarded policy. The first case includes model loading.":"Deterministic offline target. No model calls.";
};
start.onsubmit=async e=>{
  e.preventDefault();
  const button=start.querySelector("button");
  const {suite,target,k,timeout_ms,retries,...other}=Object.fromEntries(new FormData(start));
  const config={...other,k:+k,timeout_ms:+timeout_ms,retries:+retries};
  const body={suite,target,config,key:crypto.randomUUID()};
  button.disabled=true;
  try{
    const submit=()=>api("runs",body);
    const run=await submit().catch(error=>{if(error.status)throw error;return submit();});
    dialog.close();
    await navigate("runs",run.id);
  }catch(error){$("#error").textContent=error.message;}
  finally{button.disabled=false;}
};
document.addEventListener("click",e=>{
  const button=e.target.closest("button");
  if(!button||!index)return;
  const d=button.dataset;
  if(d.tab)navigate(d.tab);
  if(d.run)navigate("runs",d.run);
  if(d.jump)navigate("runs",d.to,false,d.jump);
  if(button.id==="launch"||d.dataset)launch(d.dataset);
  if(button.id==="close")dialog.close();
  if(d.case){
    selection=d.case;
    listCases();
    if(window.innerWidth<=760)$("#trace").scrollIntoView({block:"start"});
  }
  if(d.failure){
    filters={search:"",kind:"",status:"",failure:filters.failure===d.failure?"":d.failure};
    for(const id of ["search","kind","status"])$("#"+id).value="";
    listCases();
    $(".explorer").scrollIntoView({block:"nearest"});
  }
});
async function boot(){
  if(!token){
    token=(await api("session",{})).token;
    localStorage.setItem(storeKey,token);
  }
  await navigate("runs");
}
boot().catch(warn);
