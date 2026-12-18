// Hello Bus operator panel. Talks to the Hello Bus API (see config.js).
(function(){
var API=(window.HELLOBUS_API||'http://localhost:8000').replace(/\/$/,'');
var app=document.getElementById('app');
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function ls(k){try{return localStorage.getItem(k)||''}catch(e){return ''}}
function lsSet(k,v){try{localStorage.setItem(k,v)}catch(e){}}
// The secret key is kept only for this browser tab (sessionStorage), never on the phone after it closes.
function ssGet(k){try{return sessionStorage.getItem(k)||''}catch(e){return ''}}
function ssSet(k,v){try{if(v)sessionStorage.setItem(k,v);else sessionStorage.removeItem(k)}catch(e){}}
try{localStorage.removeItem('hb_key')}catch(e){}
function iso(d){var x=new Date(d);x.setMinutes(x.getMinutes()-x.getTimezoneOffset());return x.toISOString().slice(0,10)}
function day(n){var d=new Date();d.setDate(d.getDate()+n);return iso(d)}
function money(n){return '₹'+Math.round(n).toLocaleString('en-IN')}
var TYPE={ac_sleeper:['AC સ્લીપર',27],nonac_sleeper:['નોન-AC સ્લીપર',27],ac_seater:['AC સીટર',40]};
var S={op:ls('hb_op'),key:ssGet('hb_key'),tab:'trips',filter:'all',me:null,buses:[],trips:[],bookings:[],cities:[],msg:'',kind:'',loading:false,authed:false};

function call(path,opt){
  opt=opt||{};opt.headers=Object.assign({'X-Api-Key':S.key},opt.headers||{});
  if(opt.body)opt.headers['Content-Type']='application/json';
  return fetch(API+path,opt).then(function(r){
    return r.json().catch(function(){return {}}).then(function(d){
      if(!r.ok){var e=new Error(typeof d.detail==='string'?d.detail:'error');e.status=r.status;e.detail=d.detail;throw e}
      return d;
    });
  });
}
function errText(e){
  if(!e.status)return 'સર્વર સાથે જોડાણ થયું નહીં. ઇન્ટરનેટ તપાસીને ફરી પ્રયાસ કરો.';
  var map={'this bus already has a trip at that date and time':'આ બસની આ તારીખ અને સમયે ટ્રીપ પહેલેથી છે.',
    'this registration number is already added':'આ નંબર પ્લેટ પહેલેથી ઉમેરેલી છે.',
    'departure must be in the future':'ઉપડવાનો સમય ભવિષ્યનો હોવો જોઈએ.',
    'cancel the confirmed bookings (with refunds) before stopping this trip':'આ ટ્રીપમાં કન્ફર્મ બુકિંગ છે. પહેલા તેમને રદ કરો, પછી ટ્રીપ બંધ કરો.',
    'a payment for this trip is waiting for verification':'આ ટ્રીપની એક ચુકવણી ચકાસણી માટે બાકી છે. હેલો બસ ચકાસે પછી ફરી પ્રયાસ કરો.',
    'only confirmed bookings can be cancelled':'આ બુકિંગ પહેલેથી રદ થયેલું છે.',
    'invalid api key':'API કી સાચી નથી.'};
  return map[e.detail]||'કંઈક ભૂલ થઈ. ફરી પ્રયાસ કરો.';
}
function say(m,k){S.msg=m;S.kind=k}
function cityName(slug){var c=S.cities.filter(function(x){return x.slug===slug})[0];return c?c.name_gu:slug}
function fmtDT(isoStr){var d=new Date(isoStr);return d.toLocaleDateString('gu-IN',{weekday:'short',day:'numeric',month:'short',timeZone:'Asia/Kolkata'})+' · '+d.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})}
function routeText(f,t){return cityName(f)+' → '+cityName(t)}

function load(){
  S.loading=true;render();
  var base='/operator/'+encodeURIComponent(S.op);
  return Promise.all([call(base+'/me'),call(base+'/buses'),call(base+'/trips'),call(base+'/bookings'),fetch(API+'/cities').then(function(r){return r.json()})])
  .then(function(r){S.me=r[0];S.buses=r[1];S.trips=r[2];S.bookings=r[3];S.cities=r[4];S.authed=true;S.loading=false;lsSet('hb_op',S.op);ssSet('hb_key',S.key);render()})
  .catch(function(e){S.loading=false;S.authed=false;say(errText(e),'err');render()});
}
function reloadData(){
  var base='/operator/'+encodeURIComponent(S.op);
  return Promise.all([call(base+'/buses'),call(base+'/trips'),call(base+'/bookings'),call(base+'/me')]).then(function(r){S.buses=r[0];S.trips=r[1];S.bookings=r[2];S.me=r[3]});
}
function loginView(){
  return '<header class="top"><div class="who"><div><h1>હેલો બસ ઓપરેટર પેનલ</h1><small>લૉગિન</small></div></div></header>'+
  '<section class="panel"><h2>ઓપરેટર લૉગિન</h2><form class="form" onsubmit="return false">'+
  '<div class="field"><label for="l-op">ઓપરેટર ID</label><input id="l-op" inputmode="numeric" value="'+esc(S.op)+'"></div>'+
  '<div class="field"><label for="l-key">API કી</label><input id="l-key" type="password" autocomplete="current-password" value="'+esc(S.key)+'"></div>'+
  '<button class="btn" data-act="login" type="button">'+(S.loading?'રાહ જુઓ…':'લૉગિન')+'</button></form>'+
  (S.msg?'<p class="msg '+S.kind+'" role="alert">'+esc(S.msg)+'</p>':'')+
  '<p class="note">ઓપરેટર ID અને API કી હેલો બસ તરફથી મળશે.</p></section>';
}
function header(){
  return '<header class="top"><div class="who"><div class="logo"><svg viewBox="0 0 40 40" width="26" height="26" aria-hidden="true"><rect x="7" y="7" width="26" height="22" rx="5" fill="var(--accent-ink)"/><rect x="11" y="11" width="18" height="8" rx="2" fill="var(--accent)"/><rect x="10" y="31" width="6" height="4" rx="1.5" fill="var(--accent-ink)"/><rect x="24" y="31" width="6" height="4" rx="1.5" fill="var(--accent-ink)"/></svg></div>'+
  '<div><h1>હેલો બસ ઓપરેટર પેનલ</h1><small>'+esc(S.me?S.me.name_gu:'')+'</small></div></div><button class="ghost" data-act="logout">બહાર નીકળો</button></header>'+
  '<nav class="tabs" role="tablist">'+[['trips','ટ્રીપ'],['buses','બસ'],['bookings','બુકિંગ અને કમાણી']].map(function(t){
    return '<button class="tab" role="tab" data-act="tab" data-v="'+t[0]+'" aria-selected="'+(S.tab===t[0])+'">'+t[1]+'</button>'}).join('')+'</nav>';
}
function conf(){return S.bookings.filter(function(b){return b.status==='confirmed'})}
function stats(){
  var c=conf(),gross=S.me?S.me.sales:0;
  var active=S.trips.filter(function(t){return t.status==='scheduled'}).length;
  var seats=c.reduce(function(s,b){return s+b.seat_nos.length},0);
  return '<div class="stats"><div class="stat"><small>ચાલુ ટ્રીપ</small><b>'+active+'</b></div><div class="stat"><small>કન્ફર્મ બુકિંગ</small><b>'+c.length+'</b></div><div class="stat"><small>વેચાયેલી સીટ</small><b>'+seats+'</b></div><div class="stat"><small>કુલ આવક</small><b>'+money(gross)+'</b></div></div>';
}
function msgHTML(){return S.msg?'<p class="msg '+S.kind+'" role="status">'+esc(S.msg)+'</p>':''}
function tripsTab(){
  var rows=S.trips.map(function(t){
    var pct=t.total_seats?Math.round(t.booked_seats/t.total_seats*100):0,on=t.status==='scheduled',ty=TYPE[t.bus_type]||[t.bus_type,0];
    return '<tr><td>'+esc(routeText(t.from_slug,t.to_slug))+'<span class="sub">'+esc(fmtDT(t.departs_at))+'</span></td>'+
    '<td>'+esc(ty[0])+'<span class="sub">'+esc(t.reg_no)+'</span></td>'+
    '<td>'+t.booked_seats+' / '+t.total_seats+'<div class="bar" aria-hidden="true"><i style="width:'+pct+'%"></i></div></td>'+
    '<td class="num"><input class="fare" type="number" min="1" step="10" value="'+t.base_fare+'" data-bind="fare" data-id="'+t.id+'" aria-label="ભાડું"></td>'+
    '<td><span class="pill '+(on?'ok':'bad')+'">'+(on?'ચાલુ':'બંધ')+'</span></td>'+
    '<td><button class="ghost'+(on?' danger':'')+'" data-act="toggle" data-id="'+t.id+'" data-to="'+(on?'cancelled':'scheduled')+'">'+(on?'બંધ કરો':'ફરી ચાલુ કરો')+'</button></td></tr>'}).join('');
  var cityOpts=S.cities.filter(function(c){return c.slug!=='surat'}).map(function(c){return '<option value="'+esc(c.slug)+'">'+esc(c.name_gu)+'</option>'}).join('');
  var busOpts=S.buses.map(function(b){return '<option value="'+b.id+'">'+esc((TYPE[b.bus_type]||[b.bus_type])[0])+' · '+esc(b.reg_no)+'</option>'}).join('');
  return '<section class="panel"><h2>આવનારી ટ્રીપ</h2><div class="scroll"><table><thead><tr><th>રૂટ</th><th>બસ</th><th>બુક થયેલી સીટ</th><th class="num">ભાડું (₹)</th><th>સ્થિતિ</th><th></th></tr></thead><tbody>'+
  (rows||'<tr><td colspan="6">હજી કોઈ ટ્રીપ નથી.</td></tr>')+'</tbody></table></div>'+
  '<p class="note" style="margin-top:10px">ભાડું બદલવા માટે બોક્સમાં નવો આંકડો લખો. ફેરફાર ફક્ત હજી બુક ન થયેલી સીટ પર લાગુ થશે.</p></section>'+
  '<section class="panel"><h2>નવી ટ્રીપ ઉમેરો</h2><form class="form" onsubmit="return false">'+
  '<div class="field"><label for="f-dir">દિશા</label><select id="f-dir"><option value="out">સુરતથી</option><option value="back">સુરત તરફ</option></select></div>'+
  '<div class="field"><label for="f-city">શહેર</label><select id="f-city">'+cityOpts+'</select></div>'+
  '<div class="field"><label for="f-date">તારીખ</label><input id="f-date" type="date" min="'+day(0)+'" value="'+day(1)+'"></div>'+
  '<div class="field"><label for="f-time">ઉપડવાનો સમય</label><input id="f-time" type="time" value="20:00"></div>'+
  '<div class="field"><label for="f-bus">બસ</label><select id="f-bus">'+busOpts+'</select></div>'+
  '<div class="field"><label for="f-fare">ભાડું પ્રતિ સીટ (₹)</label><input id="f-fare" type="number" min="1" step="10" value="600"></div>'+
  '<button class="btn" data-act="addtrip" type="button">ટ્રીપ ઉમેરો</button></form>'+msgHTML()+'</section>';
}
function busesTab(){
  var rows=S.buses.map(function(b){var ty=TYPE[b.bus_type]||[b.bus_type,0];return '<tr><td>'+esc(b.reg_no)+'</td><td>'+esc(ty[0])+'</td><td class="num">'+ty[1]+'</td><td class="num">'+b.trips+'</td></tr>'}).join('');
  var typeOpts=Object.keys(TYPE).map(function(k){return '<option value="'+k+'">'+TYPE[k][0]+' ('+TYPE[k][1]+' સીટ)</option>'}).join('');
  return '<section class="panel"><h2>તમારી બસ</h2><div class="scroll"><table><thead><tr><th>નંબર પ્લેટ</th><th>પ્રકાર</th><th class="num">સીટ</th><th class="num">ટ્રીપ</th></tr></thead><tbody>'+(rows||'<tr><td colspan="4">હજી કોઈ બસ નથી.</td></tr>')+'</tbody></table></div></section>'+
  '<section class="panel"><h2>નવી બસ ઉમેરો</h2><form class="form" onsubmit="return false">'+
  '<div class="field"><label for="b-reg">નંબર પ્લેટ</label><input id="b-reg" placeholder="GJ05 AB 1234" autocapitalize="characters"></div>'+
  '<div class="field"><label for="b-type">પ્રકાર</label><select id="b-type">'+typeOpts+'</select></div>'+
  '<button class="btn" data-act="addbus" type="button">બસ ઉમેરો</button></form>'+msgHTML()+'</section>';
}
function bookingsTab(){
  var f=S.filter,list=S.bookings.filter(function(b){return f==='all'||b.status===f});
  var rows=list.map(function(b){
    return '<tr><td>'+esc(b.pnr||'–')+'<span class="sub">'+esc(fmtDT(b.departs_at))+'</span></td><td>'+esc(b.passenger_name)+'<span class="sub">'+esc(b.passenger_phone)+'</span></td>'+
    '<td>'+esc(routeText(b.from_slug,b.to_slug))+'</td><td>'+esc(b.seat_nos.join(', '))+'</td><td class="num">'+money(b.amount)+'</td>'+
    '<td><span class="pill '+(b.status==='confirmed'?'ok':'bad')+'">'+(b.status==='confirmed'?'કન્ફર્મ':'રદ')+'</span>'+
    (b.status==='cancelled'&&b.refund_amount!=null?'<span class="sub">રિફંડ '+money(b.refund_amount)+(b.refund_status==='due'?' (બાકી)':b.refund_status==='paid'?' (ચૂકવ્યું)':'')+'</span>':'')+'</td>'+
    '<td>'+(b.status==='confirmed'?'<button class="ghost danger" data-act="cancel" data-id="'+esc(b.id)+'">રદ કરો</button>':'')+'</td></tr>'}).join('');
  var m=S.me||{sales:0,commission:0,paid:0,due:0,commission_pct:0};
  var chips=[['all','બધી'],['confirmed','કન્ફર્મ'],['cancelled','રદ']].map(function(x){return '<button class="chip" data-act="filter" data-v="'+x[0]+'" aria-pressed="'+(f===x[0])+'">'+x[1]+'</button>'}).join('');
  return '<section class="panel"><h2>બુકિંગ</h2><div class="filters">'+chips+'</div><div class="scroll"><table><thead><tr><th>PNR</th><th>મુસાફર</th><th>રૂટ</th><th>સીટ</th><th class="num">રકમ</th><th>સ્થિતિ</th><th></th></tr></thead><tbody>'+
  (rows||'<tr><td colspan="7">કોઈ બુકિંગ નથી.</td></tr>')+'</tbody></table></div>'+msgHTML()+'</section>'+
  '<section class="panel"><h2>કમાણી</h2><div class="pay"><div><span>કુલ વેચાણ</span><span>'+money(m.sales)+'</span></div>'+
  '<div><span>હેલો બસ કમિશન ('+(+m.commission_pct)+'%)</span><span>− '+money(m.commission)+'</span></div>'+
  '<div><span>હેલો બસે ચૂકવી દીધેલા</span><span>− '+money(m.paid)+'</span></div>'+
  '<div class="tot"><span>હજી લેવાના બાકી</span><span>'+money(m.due)+'</span></div></div>'+
  '<p class="note" style="margin-top:10px">વેચાણ = કન્ફર્મ બુકિંગ + રદ થયેલી ટિકિટમાંથી મુસાફરને પરત ન કરેલી રકમ (કેન્સલેશન ચાર્જ).</p></section>';
}
function render(){
  document.documentElement.lang='gu';
  if(!S.authed){app.innerHTML=loginView();return}
  app.innerHTML=header()+stats()+(S.tab==='trips'?tripsTab():S.tab==='buses'?busesTab():bookingsTab());
}
function val(id){var e=document.getElementById(id);return e?e.value:''}
function done(msg){return reloadData().then(function(){say(msg,'good');render()})}
function fail(e){if(e.status===401){S.authed=false}say(errText(e),'err');render()}

app.addEventListener('click',function(e){
  var t=e.target.closest('[data-act]');if(!t)return;
  var a=t.dataset.act,base='/operator/'+encodeURIComponent(S.op);
  if(a==='login'){S.op=val('l-op').trim();S.key=val('l-key');S.msg='';load();return}
  if(a==='logout'){S.authed=false;S.key='';ssSet('hb_key','');S.msg='';render();return}
  if(a==='tab'){S.tab=t.dataset.v;S.msg=''}
  else if(a==='filter'){S.filter=t.dataset.v}
  else if(a==='toggle'){if(t.dataset.to==='cancelled'&&!confirm('આ ટ્રીપ બંધ કરવી છે? ગ્રાહકો તેમાં બુકિંગ કરી શકશે નહીં.'))return;call(base+'/trips/'+t.dataset.id+'/status',{method:'POST',body:JSON.stringify({status:t.dataset.to})}).then(function(){return done('ટ્રીપની સ્થિતિ બદલાઈ.')}).catch(fail);return}
  else if(a==='cancel'){
    if(!confirm('આ બુકિંગ રદ કરવું છે? સીટ ખાલી થશે અને નિયમ મુજબ રિફંડ ગણાશે. આ પાછું ફેરવી શકાશે નહીં.'))return;
    call('/bookings/'+t.dataset.id+'/cancel',{method:'POST'}).then(function(r){return done('બુકિંગ રદ થયું. મુસાફરને રિફંડ: '+money(r.refund_amount)+'. હેલો બસ મુસાફરને રકમ પરત કરશે.')}).catch(fail);return}
  else if(a==='addtrip'){
    var fare=+val('f-fare');
    if(!val('f-date')||!val('f-time')){say('તારીખ અને સમય લખો.','err')}
    else if(!(fare>0)){say('ભાડું 0 થી વધારે લખો.','err')}
    else if(!val('f-bus')){say('પહેલા બસ ઉમેરો.','err')}
    else{call(base+'/trips',{method:'POST',body:JSON.stringify({direction:val('f-dir'),city:val('f-city'),date:val('f-date'),time:val('f-time'),bus_id:+val('f-bus'),fare:fare})}).then(function(){return done('ટ્રીપ ઉમેરાઈ ગઈ.')}).catch(fail);return}
  }
  else if(a==='addbus'){
    var reg=val('b-reg').trim();
    if(reg.length<6){say('સાચો નંબર પ્લેટ લખો.','err')}
    else{call(base+'/buses',{method:'POST',body:JSON.stringify({reg_no:reg,bus_type:val('b-type')})}).then(function(){return done('બસ ઉમેરાઈ ગઈ.')}).catch(fail);return}
  }
  render();
});
app.addEventListener('change',function(e){
  if(e.target.dataset.bind==='fare'){
    var v=+e.target.value;
    if(!(v>0)){say('ભાડું 0 થી વધારે લખો.','err');render();return}
    call('/operator/'+encodeURIComponent(S.op)+'/trips/'+e.target.dataset.id+'/fare',{method:'PATCH',body:JSON.stringify({fare:v})}).then(function(){return done('ભાડું અપડેટ થયું.')}).catch(fail);
  }
});
render();
if(S.op&&S.key)load();
})();
