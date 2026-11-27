"""The whole web interface, served by FastAPI itself (no Node/npm needed)."""
PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>VTrace</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--b:#366092;--bg:#fff;--t:#1d2733;--m:#667;--l:#dde3ea;--s:#f4f7fa}
@media(prefers-color-scheme:dark){:root{--bg:#14181d;--t:#e6ebf0;--m:#9aa5b1;--l:#2c343d;--s:#1c2229}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 Georgia,serif;background:var(--bg);color:var(--t)}
header{padding:14px 24px;border-bottom:1px solid var(--l);display:flex;gap:16px;align-items:center;flex-wrap:wrap}
h1{margin:0;font-size:22px;color:var(--b)}main{max-width:980px;margin:0 auto;padding:20px}
input,select,button,textarea{font:inherit;padding:8px 10px;border:1px solid var(--l);border-radius:6px;background:var(--bg);color:var(--t)}
button{background:var(--b);color:#fff;border:0;cursor:pointer}button:disabled{opacity:.5}button.alt{background:var(--s);color:var(--t);border:1px solid var(--l)}
.row{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}.row input{flex:1;min-width:240px}
.tabs button{background:none;color:var(--m);border-radius:0;border-bottom:2px solid transparent}.tabs button.on{color:var(--b);border-color:var(--b)}
pre{white-space:pre-wrap;background:var(--s);border:1px solid var(--l);border-radius:6px;padding:12px;font:13px/1.5 ui-monospace,monospace}
.card{border:1px solid var(--l);border-radius:8px;padding:10px 12px;margin:8px 0}.m{color:var(--m);font-size:13px}.err{color:#b00020}
</style></head><body>
<header><h1>VTrace</h1><span class="m">Understand any GitHub repo and why it changed</span><span id="llm" class="m"></span></header>
<main>
<div class="row"><input id="url" placeholder="https://github.com/owner/repo"><button id="go" onclick="analyze()">Analyze repo</button></div>
<div id="msg" class="m"></div>
<div class="row"><select id="proj" onchange="pick()"></select><button class="alt" onclick="reindex()">Re-index</button></div>
<div class="tabs row"><button onclick="tab('overview')" id="t-overview">Overview</button><button onclick="tab('ask')" id="t-ask">Ask</button><button onclick="tab('commits')" id="t-commits">Commits &amp; why</button><button onclick="tab('files')" id="t-files">Files</button></div>
<section id="view"></section></main>
<script>
let P=null,T='overview';const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function api(path,opt){const r=await fetch(path,opt);let d={};try{d=await r.json()}catch(e){}
 if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));return d}
const post=(p,b)=>api(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});
async function init(){try{const s=await api('/api/llm/status');
 $('llm').textContent=s.configured?('AI: '+s.provider+' / '+s.model):'AI: not set (evidence-only mode) - edit .env'}catch(e){}
 await load();}
async function load(sel){const d=await api('/api/projects');const list=d.projects||d;
 $('proj').innerHTML=list.map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('');
 if(sel)$('proj').value=sel;P=$('proj').value||null;tab(T)}
function pick(){P=$('proj').value;tab(T)}
async function analyze(){const u=$('url').value.trim();if(!u)return;$('go').disabled=true;$('msg').className='m';
 $('msg').textContent='Cloning and indexing... large repos can take a minute.';
 try{const r=await post('/api/repositories/clone',{url:u});$('msg').textContent=r.repository.already_indexed?'Already analyzed - opened it.':'Done.';
  await load(r.repository.id)}catch(e){$('msg').className='err';$('msg').textContent=e.message}$('go').disabled=false}
async function reindex(){if(!P)return;$('msg').textContent='Re-indexing...';try{await post(`/api/projects/${P}/reindex`);$('msg').textContent='Re-indexed.'}catch(e){$('msg').textContent=e.message}}
function tab(t){T=t;['overview','ask','commits','files'].forEach(x=>$('t-'+x).classList.toggle('on',x===t));
 if(!P){$('view').innerHTML='<p class="m">Paste a GitHub URL above to begin.</p>';return}
 ({overview,ask,commits,files})[t]()}
async function overview(refresh){$('view').innerHTML='<p class="m">Analyzing...</p>';
 try{const d=await api(`/api/projects/${P}/insights/overview${refresh?'?refresh=true':''}`);
  $('view').innerHTML=`<div class="row"><span class="m">${d.mode==='ai'?'AI overview ('+esc(d.model)+')':'Basic overview'}</span><button class="alt" onclick="overview(true)">Regenerate</button></div><pre>${esc(d.overview)}</pre>`+(d.llm_error?`<p class="m">${esc(d.llm_error)}</p>`:'')}
 catch(e){$('view').innerHTML=`<p class="err">${esc(e.message)}</p>`}}
function ask(){$('view').innerHTML=`<div class="row"><input id="q" placeholder="e.g. Why was caching added? How does login work?" onkeydown="if(event.key==='Enter')send()"><button onclick="send()">Ask</button></div><div id="ans"></div>`}
async function send(){const q=$('q').value.trim();if(!q)return;$('ans').innerHTML='<p class="m">Thinking...</p>';
 try{const d=await post(`/api/projects/${P}/ask`,{question:q,limit:5});
  $('ans').innerHTML=`<pre>${esc(d.answer)}</pre>`+(d.llm_error?`<p class="m">${esc(d.llm_error)}</p>`:'')+'<p class="m">Sources</p>'+(d.sources||[]).map(s=>`<div class="card"><b>${esc(s.path)}</b> <span class="m">${esc(s.source_type||'')}</span><pre>${esc((s.snippet||'').slice(0,500))}</pre></div>`).join('')}
 catch(e){$('ans').innerHTML=`<p class="err">${esc(e.message)}</p>`}}
async function commits(){try{const d=await api(`/api/projects/${P}/commits?limit=50`);const list=d.commits||d;
 $('view').innerHTML=list.length?list.map(c=>`<div class="card"><b>${esc((c.message||'').split('\n')[0])}</b><div class="m">${esc(c.author_name)} · ${esc((c.timestamp||'').slice(0,10))} · ${esc((c.commit_hash||'').slice(0,8))} · +${c.additions||0}/-${c.deletions||0}</div><button class="alt" onclick="why('${c.commit_hash}',this)">Why was this changed?</button><div></div></div>`).join(''):'<p class="m">No commits indexed.</p>'}
 catch(e){$('view').innerHTML=`<p class="err">${esc(e.message)}</p>`}}
async function why(h,b){const box=b.nextElementSibling;box.innerHTML='<p class="m">Reading the diff...</p>';
 try{const d=await post(`/api/projects/${P}/commits/${h}/explain`);box.innerHTML=`<pre>${esc(d.explanation)}</pre>`}catch(e){box.innerHTML=`<p class="err">${esc(e.message)}</p>`}}
async function files(){try{const d=await api(`/api/projects/${P}/files?limit=300`);const list=d.files||d;
 $('view').innerHTML=list.map(f=>`<div class="card"><b>${esc(f.path)}</b> <span class="m">${esc(f.language||'')}</span></div>`).join('')}catch(e){$('view').innerHTML=`<p class="err">${esc(e.message)}</p>`}}
init();
</script></body></html>"""
