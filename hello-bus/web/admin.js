// Hello Bus admin: check UPI payments against the bank / UPI statement, then confirm or reject.
(function(){
var API=(window.HELLOBUS_API||'http://localhost:8000').replace(/\/$/,'');
var app=document.getElementById('app');
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function ls(k){try{return localStorage.getItem(k)||''}catch(e){return ''}}
function lsSet(k,v){try{localStorage.setItem(k,v)}catch(e){}}
function money(n){return '₹'+Math.round(n).toLocaleString('en-IN')}
var S={tab:'pay',ops:[],places:[],newKey:null,key:ls('hb_admin_key'),list:[],cities:[],authed:false,loading:false,msg:'',kind:''};
function call(path,opt){
  opt=opt||{};opt.headers=Object.assign({'X-Api-Key':S.key},opt.headers||{});
  return fetch(API+path,opt).then(function(r){
    return r.json().catch(function(){return {}}).then(function(d){
      if(!r.ok){var e=new Error('error');e.status=r.status;e.detail=d.detail;throw e}
      return d;
    });
  });
}
function errText(e){
  if(!e.status)return 'સર્વર સાથે જોડાણ થયું નહીં. ઇન્ટરનેટ તપાસીને ફરી પ્રયાસ કરો.';
  if(e.status===401)return 'API કી સાચી નથી.';
  if(e.status===409)return 'સીટનો સમય પૂરો થઈ ગયો છે. ગ્રાહકને રકમ પરત કરો, પછી આ ચુકવણી નામંજૂર કરો.';
  if(e.status===404)return 'આ ચુકવણી હવે બાકી નથી.';
  return 'કંઈક ભૂલ થઈ. ફરી પ્રયાસ કરો.';
}
function cityName(slug){var c=S.cities.filter(function(x){return x.slug===slug})[0];return c?c.name_gu:slug}
function fmtDT(i){var d=new Date(i);return d.toLocaleDateString('gu-IN',{day:'numeric',month:'short',timeZone:'Asia/Kolkata'})+' · '+d.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})}
function load(){
  S.loading=true;render();
  return Promise.all([call('/admin/payments/pending'),fetch(API+'/cities').then(function(r){return r.json()}),call('/admin/operators'),call('/admin/places/pending')]).then(function(r){
    S.list=r[0];S.cities=r[1];S.ops=r[2];S.places=r[3];S.authed=true;S.loading=false;lsSet('hb_admin_key',S.key);render();
  }).catch(function(e){S.loading=false;S.authed=false;S.msg=errText(e);S.kind='err';render()});
}
function render(){
  document.documentElement.lang='gu';
  if(!S.authed){
    app.innerHTML='<header class="top"><h1>હેલો બસ એડમિન</h1><small>લૉગિન</small><a href="admin-cancellations.html">રદ અને રિફંડ</a></header>'+
    '<section class="panel"><h2>એડમિન લૉગિન</h2><form class="form" onsubmit="return false"><div class="field"><label for="k">એડમિન API કી</label><input id="k" type="password" autocomplete="current-password" value="'+esc(S.key)+'"></div>'+
    '<button class="btn" data-act="login" type="button">'+(S.loading?'રાહ જુઓ…':'લૉગિન')+'</button></form>'+
    (S.msg?'<p class="msg '+S.kind+'" role="alert">'+esc(S.msg)+'</p>':'')+'</section>';
    return;
  }
  var tabs=[['pay','ચુકવણી ('+S.list.length+')'],['ops','ઓપરેટર'],['places','નવા સ્થળ ('+S.places.length+')']].map(function(x){
    return '<button class="chip" data-act="tab" data-v="'+x[0]+'" aria-pressed="'+(S.tab===x[0])+'">'+x[1]+'</button>'}).join('');
  var msg=S.msg?'<p class="msg '+S.kind+'" role="status">'+esc(S.msg)+'</p>':'';
  var bar='<div class="row" style="margin-bottom:12px"><button class="ghost" data-act="refresh">તાજું કરો</button><button class="ghost" data-act="logout">બહાર નીકળો</button></div>';
  var inner=S.tab==='ops'?opsView():S.tab==='places'?placesView():payView();
  app.innerHTML='<header class="top"><h1>હેલો બસ એડમિન</h1><small>'+S.list.length+' ચુકવણી બાકી</small><a href="admin-cancellations.html">રદ અને રિફંડ</a></header>'+
  '<section class="panel">'+bar+'<div class="filters">'+tabs+'</div>'+inner+msg+'</section>';
}
function payView(){
  var rows=S.list.map(function(p){
    return '<tr><td>'+esc(fmtDT(p.created_at))+'</td><td><b>'+esc(p.utr)+'</b></td><td class="num">'+money(p.amount)+'</td>'+
    '<td>'+esc(p.passenger_name)+'<span class="sub">'+esc(p.passenger_phone)+'</span></td>'+
    '<td>'+esc(cityName(p.from_slug)+' → '+cityName(p.to_slug))+'<span class="sub">'+esc(fmtDT(p.departs_at))+'</span></td>'+
    '<td>'+esc(p.seat_nos.join(', '))+'</td>'+
    '<td><div class="row"><button class="ghost good" data-act="verify" data-id="'+esc(p.id)+'">મંજૂર કરો</button><button class="ghost danger" data-act="reject" data-id="'+esc(p.id)+'">નામંજૂર</button></div></td></tr>'}).join('');
  return (S.list.length?'<div class="scroll"><table><thead><tr><th>સમય</th><th>UTR</th><th class="num">રકમ</th><th>મુસાફર</th><th>રૂટ</th><th>સીટ</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>':'<p class="empty">કોઈ ચુકવણી બાકી નથી.</p>')+
  '<p class="note">બેંક કે UPI સ્ટેટમેન્ટમાં UTR અને રકમ બંને મેળવ્યા પછી જ મંજૂર કરો. મંજૂર કરતા ટિકિટ કન્ફર્મ થાય છે.</p>';
}
function opsView(){
  var rows=S.ops.map(function(o){
    return '<tr><td>'+esc(o.name_gu)+'<span class="sub">ID '+o.id+' · કમિશન '+o.commission_pct+'%</span></td><td class="num">'+money(o.sales)+'</td><td class="num">'+money(o.commission)+'</td><td class="num">'+money(o.paid)+'</td><td class="num"><b>'+money(o.due)+'</b></td>'+
    '<td><div class="row"><input class="fare" id="pay'+o.id+'" inputmode="numeric" placeholder="રકમ" aria-label="ચુકવણીની રકમ"><button class="ghost" data-act="payout" data-id="'+o.id+'">ચૂકવ્યા</button><button class="ghost" data-act="rotate" data-id="'+o.id+'">નવી કી</button></div></td></tr>'}).join('');
  var key=S.newKey?'<p class="msg good" role="status">ઓપરેટર ID <b>'+S.newKey.operator_id+'</b> · કી: <b>'+esc(S.newKey.api_key)+'</b><br>આ કી ફરી બતાવાશે નહીં. હમણાં જ ઓપરેટરને આપો.</p>':'';
  return '<div class="scroll"><table><thead><tr><th>ઓપરેટર</th><th class="num">વેચાણ</th><th class="num">કમિશન</th><th class="num">ચૂકવ્યા</th><th class="num">બાકી લેવા</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>'+key+
  '<h2 style="margin-top:20px">નવો ઓપરેટર</h2><form class="form" onsubmit="return false"><div class="field"><label for="ng">નામ (ગુજરાતી)</label><input id="ng"></div><div class="field"><label for="ne">નામ (English)</label><input id="ne"></div>'+
  '<div class="field"><label for="np">મોબાઇલ</label><input id="np" inputmode="numeric" maxlength="10"></div><div class="field"><label for="nc">કમિશન %</label><input id="nc" inputmode="decimal" value="10"></div>'+
  '<button class="btn" data-act="newop" type="button">ઓપરેટર ઉમેરો</button></form>'+
  '<p class="note" style="margin-top:12px">બાકી લેવા = કન્ફર્મ વેચાણ − કમિશન − ચૂકવેલી રકમ. રકમ તમે બેંકમાંથી જાતે ચૂકવો, પછી અહીં નોંધ કરો.</p>';
}
function placesView(){
  if(!S.places.length)return '<p class="empty">મંજૂરી માટે કોઈ નવું સ્થળ નથી.</p>';
  return '<div class="scroll"><table><thead><tr><th>સ્થળ</th><th>તાલુકા, જિલ્લો</th><th>ઓપરેટર</th><th></th></tr></thead><tbody>'+S.places.map(function(p){
    return '<tr><td>'+esc(p.name_gu)+'<span class="sub">'+esc(p.name_en)+'</span></td><td>'+esc(p.taluka_gu+', '+p.district_gu)+'</td><td>'+esc(p.operator_gu||'–')+'</td>'+
    '<td><div class="row"><button class="ghost good" data-act="place" data-d="approve" data-id="'+p.id+'">મંજૂર</button><button class="ghost danger" data-act="place" data-d="reject" data-id="'+p.id+'">નામંજૂર</button></div></td></tr>'}).join('')+'</tbody></table></div>';
}
app.addEventListener('click',function(e){
  var t=e.target.closest('[data-act]');if(!t)return;
  var a=t.dataset.act;
  if(a==='login'){S.key=(document.getElementById('k')||{}).value||'';S.msg='';load()}
  else if(a==='logout'){S.authed=false;S.key='';lsSet('hb_admin_key','');S.msg='';render()}
  else if(a==='refresh'){S.msg='';load()}
  else if(a==='tab'){S.tab=t.dataset.v;S.msg='';S.newKey=null;render()}
  else if(a==='newop'){
    var g=function(i){return (document.getElementById(i)||{}).value||''};
    var body={name_gu:g('ng').trim(),name_en:g('ne').trim(),commission_pct:parseFloat(g('nc'))};if(g('np'))body.phone=g('np');
    call('/admin/operators',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(r){
      return load().then(function(){S.newKey=r;S.msg='';render()});
    }).catch(function(err){S.msg=err.status===422?'નામ, મોબાઇલ (10 અંક) અને કમિશન તપાસો.':errText(err);S.kind='err';render()});
  }
  else if(a==='rotate'){
    call('/admin/operators/'+t.dataset.id+'/rotate-key',{method:'POST'}).then(function(r){S.newKey=r;S.msg='';render()})
    .catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
  else if(a==='payout'){
    var amt=parseInt((document.getElementById('pay'+t.dataset.id)||{}).value,10);
    if(!(amt>0)){S.msg='સાચી રકમ લખો.';S.kind='err';render();return}
    call('/admin/operators/'+t.dataset.id+'/payouts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({amount:amt})}).then(function(){
      S.msg='ચુકવણી નોંધાઈ.';S.kind='good';return load();
    }).catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
  else if(a==='place'){
    call('/admin/places/'+t.dataset.id+'/'+t.dataset.d,{method:'POST'}).then(function(){
      S.msg=t.dataset.d==='approve'?'સ્થળ મંજૂર થયું.':'સ્થળ નામંજૂર થયું.';S.kind='good';return load();
    }).catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
  else if(a==='verify'||a==='reject'){
    call('/admin/payments/'+t.dataset.id+'/'+a,{method:'POST'}).then(function(r){
      S.msg=a==='verify'?'ટિકિટ કન્ફર્મ થઈ: '+r.pnr:'ચુકવણી નામંજૂર થઈ. સીટ ફરી ખાલી થઈ.';S.kind='good';return load();
    }).catch(function(err){S.msg=errText(err);S.kind='err';if(err.status===401)S.authed=false;render()});
  }
});
render();
if(S.key)load();
})();
