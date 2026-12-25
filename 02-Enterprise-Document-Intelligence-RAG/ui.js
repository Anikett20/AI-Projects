const el=id=>document.getElementById(id);
function add(parent,tag,text=''){
 const node=document.createElement(tag);node.textContent=text;parent.append(node);return node
}
async function api(path,body,headers={}){
 el('error').textContent='';
 const r=await fetch(path,{method:body===undefined?'GET':'POST',body,headers:{'X-Folio':'1',...headers}});
 const data=await r.json();
 if(!r.ok) throw Error(typeof data.detail==='string'?data.detail:'Check the request');
 return data
}
window.onunhandledrejection=e=>el('error').textContent=e.reason.message;
function display(result){
 const out=el('output');out.replaceChildren();
 const card=add(out,'article');card.id='answer';
 add(card,'small',result.method+' · '+result.mode+' · '+result.ms+' ms');
 if(result.focus){add(card,'h2',result.focus);add(card,'small','SOURCE SENTENCE'+(result.output_tokens?' / '+result.output_tokens+' generated tokens':''))}
 add(card,'p',result.answer);
 if(result.citation){
 const h=result.hits[0];add(card,'b',h.name+' · p. '+h.page+' · #'+h.id)
 }
 if(result.warning)add(card,'div',result.warning);

 add(out,'h2','Evidence inspector');
 result.hits.forEach((h,i)=>{
 const d=add(out,'details');d.open=i===0;
 add(d,'summary',(i+1)+' / '+h.name+' · page '+h.page+' · #'+h.id);
 add(d,'small','BM25 '+h.bm25+'  /  cosine '+(h.cosine??'—')+'  /  coverage '+Math.round(h.coverage*100)+'%  /  search score '+h.score);
 const pos=h.body.indexOf(h.quote);const p=add(d,'p',h.body.slice(0,pos));add(p,'mark',h.quote);p.append(h.body.slice(pos+h.quote.length))
 })
}
async function refresh(){
 const data=await api('/library');
 el('run').textContent=data.qwen?'Ask Qwen →':'Search →'; el('who').textContent=data.user;el('login').hidden=true;el('workspace').hidden=el('exit').hidden=false;
 if(!data.dense)el('mode').value='bm25';
 el('docs').replaceChildren();el('recent').replaceChildren();
 data.docs.forEach(d=>{
 const row=add(el('docs'),'div'),link=add(row,d.owner==='*'?'a':'b',d.name);
 if(d.owner==='*'){link.href='/sample/'+encodeURIComponent(d.name);link.target='_blank'}
 add(row,'br');add(row,'small',d.pages+' pp · '+d.chunks+' chunks · '+(d.owner==='*'?'shared':'private'))
 });
 data.history.forEach(h=>add(el('recent'),'button',h.question).onclick=()=>{el('q').value=h.question;display(h.result)})
}
el('login').onsubmit=async e=>{e.preventDefault();await api('/login','',{'X-Code':el('code').value.trim()});el('code').value='';await refresh()};
el('exit').onclick=async()=>{await api('/logout','');location.reload()};
el('file').onchange=async e=>{const f=e.target.files[0];if(f){e.target.value='';await api('/upload?name='+encodeURIComponent(f.name),f);await refresh()}};
el('search').onsubmit=async e=>{
 e.preventDefault();el('run').disabled=true;el('output').textContent='Searching…';
 try{display(await api('/ask',JSON.stringify({question:el('q').value,mode:el('mode').value}),{'Content-Type':'application/json'}));await refresh()}
 catch(err){el('output').replaceChildren();throw err}
 finally{el('run').disabled=false}
};
['What is backup retention?','How much is the learning budget?','What is the pet allowance?'].forEach(s=>add(el('examples'),'button',s).onclick=()=>{el('q').value=s;el('search').requestSubmit()});
refresh().catch(()=>{});

