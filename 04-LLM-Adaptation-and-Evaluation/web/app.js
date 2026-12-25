"use strict";
const $ = id => document.getElementById(id);
const names = {zero: "Zero-shot", few: "Two-shot", lora: "LoRA"};
const modes = Object.keys(names);
const subs = {zero: "Base model · instructions only", few: "Base model · two training examples", lora: "Adapted model · instructions only"};
const pct = n => (100*n).toFixed(2).replace(/\.?0+$/, "") + "%";
const points = n => (n>0 ? "+" : "") + Math.round(100*n) + " pp";
const ms = n => Math.round(n).toLocaleString("en-US") + " ms";
const fmt = n => n.toLocaleString("en-US");
const esc = s => String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
const tag = (text,style="") => '<span class="tag '+style+'">'+esc(text)+'</span>';
const stats = pairs => pairs.map(([label,value]) => "<div><small>"+label+"</small><strong>"+value+"</strong></div>").join("");
const table = (heads,rows) => "<table><thead><tr>"+heads.map(h=>"<th scope='col'>"+h+"</th>").join("")+"</tr></thead><tbody>"+
  rows.map(row=>"<tr>"+row.map(cell=>typeof cell==="object" ? '<td class="'+cell.css+'">'+cell.val+'</td>' : "<td>"+cell+"</td>").join("")+"</tr>").join("")+"</tbody></table>";
let run, report, splits, rows, selected=-1, page=0, busy=false;
const perPage=8;

function route() {
  const key = ["results","training"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "compare";
  for (const name of ["compare","training","results"]) $(name).hidden=name!==key;
  document.querySelectorAll("nav a").forEach(el => {
    if (el.hash==="#"+key) el.setAttribute("aria-current","page");
    else el.removeAttribute("aria-current");
  });
  window.scrollTo(0,0);
}
function outputs(record,live=false) {
  $("gold").innerHTML = record.gold ? "<b>Expected</b><code>"+esc(JSON.stringify(record.gold))+"</code>" :
    "<b>Live outputs</b> <span class='small'>Schema checks only · no reference labels</span>";
  $("outputs").innerHTML=modes.map(mode=>{
    const o=record.outputs[mode];
    const verdict = !o.valid ? tag("Invalid","bad") : o.exact===false ? tag("Mismatch","bad") : tag(o.exact ? "Exact" : "Valid JSON");
    const missed = o.fields ? Object.keys(o.fields).filter(k=>!o.fields[k]) : [];
    const detail = o.error || (missed.length ? "Missed "+missed.join(", ") : "Schema valid");
    return '<article class="card output '+mode+'"><div class="row"><h3>'+names[mode]+'</h3>'+verdict+'</div><div class="small">'+subs[mode]+
      '</div><pre>'+esc(o.valid ? JSON.stringify(o.value,null,2) : (o.raw || "(empty)"))+
      '</pre><div class="row bottom"><span>'+esc(detail)+'</span><span>'+ms(o.ms)+' · '+o.tokens+' tokens'+(o.stop==="limit"?" · cap":"")+'</span></div></article>';
  }).join("");
  $("source").textContent=live ? "Live · CPU" : "Saved · "+record.id;
}
function count(){ $("count").textContent=$("text").value.length+" / 360"; }
function choose(i,scroll=false) {
  if(busy || i<0) return;
  selected=i;
  $("text").value=rows[i].text;
  $("status").textContent="";
  count();
  outputs(rows[i]);
  if(scroll) $("text").scrollIntoView({block:"center"});
}
function cycle(test) {
  for(let step=1;step<=rows.length;step++){
    const i=(selected+step)%rows.length;
    if(test(rows[i])){choose(i);return;}
  }
}
function examples() {
  const intent=$("intent").value, filter=$("filter").value;
  const matches=rows.map((r,i)=>({r,i})).filter(({r})=> {
    const o=r.outputs;
    if(intent && r.gold.intent!==intent) return false;
    if(filter==="gain") return o.lora.exact && !o.zero.exact && !o.few.exact;
    if(filter==="miss") return !o.lora.exact;
    if(filter==="fail") return modes.some(m=>!o[m].valid);
    return true;
  });
  const start=page*perPage;
  const shown=matches.slice(start,start+perPage);
  $("examples").innerHTML=table(["Ticket","Expected",...Object.values(names)],shown.map(({r,i})=>[
    '<button data-index="'+i+'" title="'+esc(r.text)+'">'+esc(r.text)+'</button>', esc(r.gold.intent),
    ...modes.map(m=>r.outputs[m].exact ? tag("Exact") : r.outputs[m].valid ? tag("Mismatch","bad") : tag("Invalid","neutral"))
  ]));
  $("range").textContent=shown.length ? (start+1)+"–"+(start+shown.length)+" of "+matches.length : "No matching tickets";
  $("prevPage").disabled=page===0;
  $("nextPage").disabled=start+shown.length>=matches.length;
}
async function compare(){
  const text=$("text").value.trim();
  if(busy) return;
  if(!text){$("status").textContent="Enter a fictional ticket first.";return;}
  busy=true;
  ["text","run","next","miss","other"].forEach(k=>$(k).disabled=true);
  $("source").textContent="Running…";
  $("status").textContent="Generating three independent responses on this CPU…";
  $("outputs").replaceChildren(); $("gold").replaceChildren();
  try{
    const res=await fetch("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text})});
    const data=await res.json();
    if(!res.ok) throw new Error(typeof data.detail==="string" ? data.detail : "Check the ticket length and remove chat control tokens.");
    const saved=rows.find(r=>r.text===text);
    if(saved) {
      data.gold=saved.gold;
      for(const o of Object.values(data.outputs)){
        o.fields=Object.fromEntries(Object.keys(data.gold).map(f=>[f,o.valid&&o.value[f]===data.gold[f]]));
        o.exact=Object.values(o.fields).every(Boolean);
      }
    }
    outputs(data,true); $("status").textContent="";
  }catch(err){$("status").textContent=err.message;$("source").textContent="Run failed";}
  finally{
    busy=false;
    ["text","run","next","other"].forEach(k=>$(k).disabled=false);
    $("miss").disabled=!rows.some(r=>!r.outputs.lora.exact);
  }
}
function byClass(){
  const data=report.arms[$("arm").value];
  const labels=Object.keys(data.classes);
  $("classes").innerHTML=table(["Intent","N","Precision","Recall","F1"],labels.map(l=>{
    const c=data.classes[l];return [l,c.support,pct(c.precision),pct(c.recall),pct(c.f1)];
  }));
  $("matrix").innerHTML=table(["Gold",...labels,"invalid"],labels.map(l=>[l,...[...labels,"invalid"].map(k=>{
    const v=data.confusion[l][k];return {val:v,css:v ? l===k?"hit":"err":""};
  })]));
  $("abstain").innerHTML="<h3>Out-of-domain behavior</h3><p>Of "+data.classes.other.support+" unrelated tickets, "+data.confusion.other.other+
    " were explicitly assigned to <code>other</code>, "+data.ood_misroute+" reached an in-domain label and "+data.confusion.other.invalid+
    " failed validation. False abstention on in-domain tickets was "+pct(data.false_abstention)+".</p>";
}
function benchmark(){
  $("benchIntro").textContent=rows.length+" tickets · "+splits.test.families+" held-out issue families · "+(3*rows.length)+" timed generations";
  const metrics=[
    ["All fields exact",s=>pct(s.exact)],["Valid schema",s=>pct(s.schema)],["Intent macro F1",s=>pct(s.macro_f1)],
    ["Intent correct",s=>pct(s.fields.intent)],["Priority correct",s=>pct(s.fields.priority)],["Reference correct",s=>pct(s.fields.ref)],
    ["Reference present · copied",s=>pct(s.ref_present)],["Reference absent · null",s=>pct(s.ref_absent)],
    ["Out-of-domain recall",s=>pct(s.ood_recall)],["Median latency",s=>ms(s.median_ms)],["p95 latency",s=>ms(s.p95_ms)],
    ["Mean output tokens",s=>s.mean_tokens.toFixed(1)],["Hit generation cap",s=>s.truncated]
  ];
  $("metrics").innerHTML=table(["Metric",...Object.values(names)],metrics.map(([label,fn])=>[label,...modes.map(m=>fn(report.arms[m]))]));
  $("deltas").innerHTML=["zero","few"].map(m=>{
    const d=report.paired[m];return '<div class="card pad"><h3>LoRA vs. '+names[m]+'</h3><div class="big">'+points(d.delta)+
    '</div><p>Exact-match change · 95% interval '+points(d.lo)+' to '+points(d.hi)+'.</p><p class="small">'+d.wins+' improved · '+d.losses+' regressed · '+(rows.length-d.wins-d.losses)+' tied</p></div>';
  }).join("");
  $("arm").innerHTML=modes.map(m=>'<option value="'+m+'">'+names[m]+'</option>').join("");
  $("arm").value="lora";$("arm").onchange=byClass;byClass();
  $("protocol").innerHTML="<p>The same frozen base is used throughout. Zero-shot and LoRA share instructions. Two-shot adds two fixed training examples. Greedy decoding ends at EOS or "+
    report.max_tokens+" tokens. There is no grammar, JSON repair or rule-based fallback.</p><p>One JSON object must have exactly three valid fields. Invalid responses count as misses on every field and never count as abstentions. Macro F1 weights each of the five intents equally.</p><p>Timing covers one ticket at a time, including tokenization and decoding. Model loading and warm-up are excluded. Intervals use "+fmt(report.paired.zero.draws)+
    " paired bootstrap samples over complete families. These synthetic results do not establish real customer performance.</p><pre>"+esc(report.instruction)+"</pre>";
}
function training(){
  $("sizes").innerHTML=stats([["Trainable weights",fmt(run.trainable)],["Base weights",(run.base_parameters/1e6).toFixed(1)+"M"],["Adapter file",(run.adapter_bytes/1e6).toFixed(2)+" MB"],["Base file",(run.base_bytes/1e6).toFixed(1)+" MB"]]);
  const curve=run.curve.map(x=>x.loss);
  const top=Math.ceil(Math.max(...curve)*4)/4;
  const avg=curve.map((_,i)=>{const a=curve.slice(Math.max(0,i-9),i+1);return a.reduce((s,x)=>s+x,0)/a.length;});
  const line=arr=>arr.map((v,i)=>(52+i*902/(arr.length-1)).toFixed(2)+","+(222-v/top*196).toFixed(2)).join(" ");
  let guides="";
  for(let i=0;i<=4;i++){
    const y=222-49*i;
    guides+='<path d="M52 '+y+'H954" stroke="#d9e5dd"/><text x="2" y="'+(y+5)+'">'+(top*i/4).toFixed(2)+'</text><text x="'+(52+i*225.5)+'" y="248" text-anchor="middle">'+Math.round(run.steps*i/4)+'</text>';
  }
  $("chart").innerHTML='<svg viewBox="0 0 980 260" fill="#59716e" font-size="14" role="img" aria-label="Step loss curve and trailing ten-step mean">'+guides+
    '<polyline fill="none" stroke="#a8bec0" stroke-width="2" points="'+line(curve)+'"/><polyline fill="none" stroke="#137459" stroke-width="3" points="'+line(avg)+'"/></svg>';
  $("epochs").innerHTML=table(["Epoch","Step","Loss",""],[{epoch:0,step:0,loss:run.initial_nll},...run.validation].map(v=>[v.epoch,v.step,v.loss.toFixed(4),v.epoch===run.best_epoch?tag("Selected"):""]));
  $("config").innerHTML=[["Rank / alpha",run.rank+" / "+run.alpha],["Decoder blocks","Last "+run.depth],["Projections","Q, V, O, MLP down"],["Steps / batch",run.steps+" / "+run.batch],["Token cap",run.max_length],["Peak LR",run.lr],["Optimizer","AdamW"],["CPU threads",run.threads],["Elapsed",(run.seconds/60).toFixed(1)+" min"],["Seed",run.seed]].map(([k,v])=>"<dt>"+k+"</dt><dd>"+v+"</dd>").join("");
  $("split").innerHTML=table(["Split","Families","Tickets","Role"],Object.entries(splits).map(([s,v])=>[s,v.families,v.tickets,({train:"Gradient updates",validation:"Epoch selection",test:"Final score"})[s]]));
  $("hashes").innerHTML="<pre>"+esc([run.model,run.revision,"Base SHA-256  "+run.base_sha256,"LoRA SHA-256  "+run.adapter_sha256,"Test SHA-256  "+report.test_sha256].join("\n"))+"</pre>";
}
async function init(){
  const response=await fetch("/api/results");
  const payload=await response.json();
  if(!response.ok) throw new Error(payload.detail);
  ({run,report,splits}=payload);rows=report.rows;
  const a=report.arms.lora;
  $("summary").innerHTML=stats([["LoRA exact match",pct(a.exact)],["Valid schema",pct(a.schema)],["Intent macro F1",pct(a.macro_f1)],["Median latency",ms(a.median_ms)]]);
  for(const label of Object.keys(a.classes)) $("intent").add(new Option(label,label));
  $("text").oninput=()=>{
    count();$("source").textContent="Custom ticket";$("status").textContent="";
    $("gold").textContent="Run all three models to compare this ticket.";$("outputs").replaceChildren();
  };
  $("next").onclick=()=>cycle(()=>true);$("miss").onclick=()=>cycle(r=>!r.outputs.lora.exact);
  $("miss").disabled=!rows.some(r=>!r.outputs.lora.exact);
  $("other").onclick=()=>cycle(r=>r.gold.intent==="other");$("run").onclick=compare;
  $("intent").onchange=$("filter").onchange=()=>{page=0;examples();};
  $("examples").onclick=e=>{const button=e.target.closest("button");if(button)choose(Number(button.dataset.index),true);};
  $("prevPage").onclick=()=>{page--;examples();};$("nextPage").onclick=()=>{page++;examples();};
  examples();benchmark();training();choose(2);
  $("app").hidden=false;$("boot").hidden=true;window.addEventListener("hashchange",route);route();
}
init().catch(err=>{$("boot").textContent="Could not load the experiment. "+err.message;});
