// Gujarati admin workspace for cancellation review and manual refund records.
(function(){
var API=(window.HELLOBUS_API||'http://localhost:8000').replace(/\/$/,'');
var app=document.getElementById('app');
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function money(n){return '₹'+Number(n||0).toLocaleString('en-IN')}
function dt(s){if(!s)return '—';var d=new Date(s);return d.toLocaleDateString('gu-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Kolkata'})+' · '+d.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})}
function ls(k){try{return localStorage.getItem(k)||''}catch(e){return ''}}
function save(k,v){try{localStorage.setItem(k,v)}catch(e){}}
var S={key:ls('hb_admin_key'),authed:false,tab:'requests',requests:[],refunds:[],msg:'',kind:'',busy:false};
function call(path,opt){opt=opt||{};opt.headers=Object.assign({'X-Api-Key':S.key},opt.headers||{});return fetch(API+path,opt).then(function(r){return r.json().catch(function(){return {}}).then(function(d){if(!r.ok){var e=new Error(d.detail||'Request failed');e.status=r.status;throw e}return d})})}
function message(m,k){S.msg=m;S.kind=k||'good';render()}
function load(){
 S.busy=true;render();
 return Promise.all([call('/admin/customer-cancellations?status=pending_review'),call('/admin/customer-refunds?status=pending_manual')])
 .then(function(r){S.requests=r[0];S.refunds=r[1];S.authed=true;S.busy=false;save('hb_admin_key',S.key);S.msg='';render()})
 .catch(function(e){S.busy=false;S.authed=false;S.msg=e.status===401?'API કી સાચી નથી.':'સર્વર સાથે જોડાણ થયું નથી અથવા API ઉપલબ્ધ નથી.';S.kind='err';render()});
}
function login(){
 app.innerHTML='<header class="top"><h1>હેલો બસ · એડમિન</h1><a href="admin.html">મુખ્ય એડમિન</a></header><section class="panel login"><h2>એડમિન લૉગિન</h2><div class="field"><label for="key">એડમિન API કી</label><input id="key" type="password" autocomplete="current-password" value="'+esc(S.key)+'"></div><div class="actions"><button class="btn" data-act="login">લૉગિન</button></div>'+(S.msg?'<p class="msg err">'+esc(S.msg)+'</p>':'')+'</section>';
}
function nav(){return '<div class="row"><div class="tabs"><button class="tab" data-act="tab" data-v="requests" aria-selected="'+(S.tab==='requests')+'">રદ કરવાની વિનંતી ('+S.requests.length+')</button><button class="tab" data-act="tab" data-v="refunds" aria-selected="'+(S.tab==='refunds')+'">રિફંડ બાકી ('+S.refunds.length+')</button></div><div class="actions"><button class="ghost" data-act="refresh">તાજું કરો</button><button class="ghost" data-act="logout">બહાર નીકળો</button></div></div>'}
function requestsView(){
 if(!S.requests.length)return '<div class="empty">હાલમાં રદ કરવાની કોઈ પેન્ડિંગ વિનંતી નથી.</div>';
 return S.requests.map(function(x){return '<article class="card"><div class="row"><b>PNR: '+esc(x.pnr||'હજુ નથી')+'</b><span class="pill">મંજૂરી બાકી</span></div><div class="grid"><div><span class="muted">મુસાફર</span><br><b>'+esc(x.passenger_name)+'</b></div><div><span class="muted">મોબાઇલ</span><br>'+esc(x.customer_phone)+'</div><div><span class="muted">રૂટ</span><br>'+esc(x.from_city_gu)+' → '+esc(x.to_city_gu)+'</div><div><span class="muted">પ્રસ્થાન</span><br>'+dt(x.departs_at)+'</div><div><span class="muted">સીટ</span><br>'+esc((x.seat_nos||[]).join(', '))+'</div><div><span class="muted">બુકિંગ રકમ</span><br><b>'+money(x.amount)+'</b></div><div><span class="muted">વિનંતી સમય</span><br>'+dt(x.requested_at)+'</div></div><div><span class="muted">કારણ:</span> '+esc(x.reason||'કારણ આપ્યું નથી')+'</div><div class="actions"><button class="btn" data-act="approve" data-id="'+esc(x.request_id)+'">મંજૂર કરો અને ટિકિટ રદ કરો</button><button class="ghost danger" data-act="reject" data-id="'+esc(x.request_id)+'">નામંજૂર કરો</button></div></article>'}).join('');
}
function refundsView(){
 if(!S.refunds.length)return '<div class="empty">હાલમાં કોઈ રિફંડ બાકી નથી.</div>';
 return S.refunds.map(function(x){return '<article class="card"><div class="row"><b>PNR: '+esc(x.pnr||'—')+'</b><span class="pill">મેન્યુઅલ રિફંડ બાકી</span></div><div class="grid"><div><span class="muted">ગ્રાહક મોબાઇલ</span><br>'+esc(x.customer_phone)+'</div><div><span class="muted">રિફંડ રકમ</span><br><b>'+money(x.amount)+'</b></div><div><span class="muted">બનાવ્યું</span><br>'+dt(x.created_at)+'</div></div><div class="grid"><div class="field"><label for="ref'+esc(x.refund_id)+'">બેંક/UPI રિફંડ રેફરન્સ</label><input id="ref'+esc(x.refund_id)+'" maxlength="100" placeholder="UTR / Transaction ID"></div><div class="field"><label for="note'+esc(x.refund_id)+'">નોંધ (વૈકલ્પિક)</label><input id="note'+esc(x.refund_id)+'" maxlength="500" placeholder="રિફંડ અંગે નોંધ"></div></div><div class="actions"><button class="btn" data-act="mark" data-id="'+esc(x.refund_id)+'">રિફંડ થઈ ગયું નોંધો</button></div></article>'}).join('');
}
function render(){
 document.documentElement.lang='gu';if(!S.authed){login();return}
 app.innerHTML='<header class="top"><div><h1>હેલો બસ · રદ અને રિફંડ</h1><span class="muted">Admin Control · માત્ર અધિકૃત ઉપયોગ</span></div><a href="admin.html">મુખ્ય એડમિન પેજ</a></header>'+nav()+'<section class="panel">'+(S.tab==='requests'?requestsView():refundsView())+'</section>'+(S.msg?'<p class="msg '+(S.kind==='err'?'err':'')+'" role="status">'+esc(S.msg)+'</p>':'')+'<p class="note">મંજૂરી પછી ટિકિટ રદ થશે અને સીટ ફરી ઉપલબ્ધ થશે. આ પેજ પૈસા ટ્રાન્સફર કરતું નથી. ગ્રાહકને બહારથી રિફંડ મોકલ્યા પછી જ રેફરન્સ નોંધો.</p>';
}
app.addEventListener('click',function(e){
 var t=e.target.closest('[data-act]');if(!t)return;var a=t.dataset.act,id=t.dataset.id;
 if(a==='login'){S.key=(document.getElementById('key')||{}).value||'';load()}
 else if(a==='logout'){S.key='';S.authed=false;save('hb_admin_key','');S.msg='';render()}
 else if(a==='refresh')load()
 else if(a==='tab'){S.tab=t.dataset.v;S.msg='';render()}
 else if(a==='approve'||a==='reject'){
  var note=window.prompt(a==='approve'?'મંજૂરી અંગે નોંધ (વૈકલ્પિક):':'નામંજૂરીનું કારણ લખો:','')||'';
  if(a==='reject'&&!note.trim()){message('નામંજૂરીનું કારણ લખવું જરૂરી છે.','err');return}
  if(!window.confirm(a==='approve'?'આ વિનંતી મંજૂર કરશો? ટિકિટ રદ થશે અને સીટ ફરી ઉપલબ્ધ થશે.':'આ વિનંતી નામંજૂર કરશો? ટિકિટ યથાવત રહેશે.'))return;
  t.disabled=true;call('/admin/customer-cancellations/'+encodeURIComponent(id)+'/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note:note})})
   .then(function(r){message(a==='approve'?'ટિકિટ રદ થઈ. રિફંડ બાકી: '+money(r.refund_amount):'વિનંતી નામંજૂર થઈ.');return load()})
   .catch(function(err){message(err.message||'વિનંતી પૂર્ણ થઈ નથી.','err')});
 }
 else if(a==='mark'){
  var ref=(document.getElementById('ref'+id)||{}).value||'',note=(document.getElementById('note'+id)||{}).value||'';
  if(ref.trim().length<4){message('રિફંડનો સાચો રેફરન્સ નંબર લખો.','err');return}
  if(!window.confirm('શું આ રિફંડ ખરેખર બેંક/UPI દ્વારા મોકલી દીધું છે?'))return;
  call('/admin/customer-refunds/'+encodeURIComponent(id)+'/mark-refunded',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({payment_reference:ref.trim(),note:note.trim()})})
   .then(function(){message('રિફંડની નોંધ અપડેટ થઈ.');return load()})
   .catch(function(err){message(err.message||'રિફંડ નોંધાયું નથી.','err')});
 }
});
render();if(S.key)load();
})();