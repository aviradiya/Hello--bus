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
var S={op:ls('hb_op'),key:ssGet('hb_key'),tab:'trips',filter:'all',me:null,buses:[],trips:[],bookings:[],cities:[],msg:'',kind:'',loading:false,authed:false,st:null,talukas:[]};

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
    'this trip already has bookings':'આ ટ્રીપમાં બુકિંગ થઈ ગયું છે, એટલે સ્ટોપ બદલી શકાય નહીં.',
    'fares must start at 0 and rise at every stop; times must not go back':'પહેલા સ્ટોપનું ભાડું 0 અને પછી દરેક સ્ટોપ પર વધતું હોવું જોઈએ; સમય પાછળ ન જવો જોઈએ.',
    'a place can appear only once':'એક સ્થળ એક જ વાર આવી શકે.',
    'every stop must be an approved place':'દરેક સ્ટોપ મંજૂર થયેલું સ્થળ હોવું જોઈએ.',
    'this place already exists in that taluka':'આ તાલુકામાં આ નામનું સ્થળ પહેલેથી છે.',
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
    '<td><div class="acts"><button class="ghost" data-act="stops" data-id="'+t.id+'">સ્ટોપ</button><button class="ghost'+(on?' danger':'')+'" data-act="toggle" data-id="'+t.id+'" data-to="'+(on?'cancelled':'scheduled')+'">'+(on?'બંધ કરો':'ફરી ચાલુ કરો')+'</button></div></td></tr>'}).join('');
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
// ---------- stops editor: villages on the way, minutes after departure, fare from the first stop ----------
function hm(min){min=+min||0;return Math.floor(min/60)+':'+('0'+(min%60)).slice(-2)}
function parseHM(v){var m=/^(\d{1,2})(?::(\d{1,2}))?$/.exec(String(v).trim());if(!m)return null;var mm=+(m[2]||0);return mm>59?null:(+m[1])*60+mm}
function openStops(id){
  S.st={id:id,busy:true,list:[],err:'',q:'',sugs:[],same:[],all:false,locked:false,trip:null,prop:false};render();
  call('/operator/'+encodeURIComponent(S.op)+'/trips/'+id+'/stops').then(function(r){
    if(!S.st||S.st.id!==id)return;
    S.st.trip=r.trip;S.st.locked=r.locked;S.st.same=r.same_route_trips;S.st.busy=false;
    S.st.list=r.stops.map(function(x){return {place_id:x.place_id,name:x.name_gu,taluka:x.taluka_gu,off:x.offset_min,fare:x.fare_from_start,b:x.can_board,d:x.can_drop}});
    render();
  }).catch(function(e){if(S.st)S.st.busy=false;fail(e)});
}
function stopsCheck(l){
  if(l.length<2)return 'ઓછામાં ઓછા 2 સ્ટોપ જોઈએ.';
  if(+l[0].fare!==0)return 'પહેલા સ્ટોપનું ભાડું 0 હોવું જોઈએ.';
  for(var i=1;i<l.length;i++){
    if(!(+l[i].fare>+l[i-1].fare))return (i+1)+'મા સ્ટોપ ('+l[i].name+') નું ભાડું આગળના સ્ટોપ કરતાં વધારે હોવું જોઈએ.';
    if(+l[i].off<+l[i-1].off)return (i+1)+'મા સ્ટોપ ('+l[i].name+') નો સમય આગળના સ્ટોપ કરતાં પહેલાં ન હોઈ શકે.';
  }
  if(!l[0].b)return 'પહેલા સ્ટોપ પર ચડવાનું ચાલુ રાખો.';
  if(!l[l.length-1].d)return 'છેલ્લા સ્ટોપ પર ઉતરવાનું ચાલુ રાખો.';
  return '';
}
function stopsView(){
  var st=S.st,t=st.trip;
  var head='<section class="panel"><div class="row spread"><h2 style="margin:0">ટ્રીપના સ્ટોપ'+(t?' · '+esc(routeText(t.from_slug,t.to_slug))+'<span class="sub">'+esc(fmtDT(t.departs_at))+'</span>':'')+'</h2>'+
    '<button class="ghost" data-act="stclose">← ટ્રીપ યાદી</button></div>';
  if(st.busy&&!t)return head+'<p class="note">લોડ થઈ રહ્યું છે…</p></section>';
  var lock=st.locked;
  var rows=st.list.map(function(x,i){
    var last=i===st.list.length-1;
    return '<tr><td class="num">'+(i+1)+'</td><td>'+esc(x.name)+'<span class="sub">'+esc(x.taluka||'')+'</span></td>'+
    '<td><input class="fare" data-bind="soff" data-i="'+i+'" value="'+hm(x.off)+'" inputmode="numeric" aria-label="ઉપડ્યા પછીનો સમય (કલાક:મિનિટ)"'+(lock?' disabled':'')+'></td>'+
    '<td><input class="fare" type="number" min="0" step="5" data-bind="sfare" data-i="'+i+'" value="'+x.fare+'" aria-label="શરૂઆતથી ભાડું"'+(lock||i===0?' disabled':'')+'></td>'+
    '<td><input type="checkbox" data-bind="sb" data-i="'+i+'"'+(x.b?' checked':'')+(lock||last?' disabled':'')+' aria-label="ચડી શકાય"></td>'+
    '<td><input type="checkbox" data-bind="sd" data-i="'+i+'"'+(x.d?' checked':'')+(lock||i===0?' disabled':'')+' aria-label="ઉતરી શકાય"></td>'+
    '<td>'+(lock?'':'<div class="acts"><button class="ghost" data-act="sup" data-i="'+i+'"'+(i===0?' disabled':'')+' aria-label="ઉપર">↑</button>'+
      '<button class="ghost" data-act="sdown" data-i="'+i+'"'+(last?' disabled':'')+' aria-label="નીચે">↓</button>'+
      '<button class="ghost danger" data-act="sdel" data-i="'+i+'" aria-label="કાઢો">✕</button></div>')+'</td></tr>'}).join('');
  var sugs=st.sugs.map(function(p){return '<button type="button" class="ghost" data-act="sadd" data-id="'+p.id+'">'+esc(p.name_gu)+' <small>'+esc(p.taluka_gu+', '+p.district_gu)+'</small></button>'}).join('');
  var tk=S.talukas.map(function(x){return '<option value="'+x.id+'">'+esc(x.name_gu+' ('+x.district_gu+')')+'</option>'}).join('');
  return head+(lock?'<p class="msg err">આ ટ્રીપમાં બુકિંગ થઈ ગયું છે, એટલે સ્ટોપ બદલી શકાય નહીં. ફક્ત જોઈ શકાય છે.</p>':'')+
  '<div class="scroll"><table><thead><tr><th class="num">#</th><th>સ્થળ</th><th>ઉપડ્યા પછી (ક:મિ)</th><th>શરૂઆતથી ભાડું (₹)</th><th>ચડી શકાય</th><th>ઉતરી શકાય</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
  '<p class="note" style="margin-top:10px">બે સ્ટોપ વચ્ચેનું ભાડું = બંનેના "શરૂઆતથી ભાડા" નો તફાવત. ઉદાહરણ: A=0, B=120, C=300 હોય તો B થી C નું ભાડું ₹180.</p>'+
  (lock?'':
  '<form class="form" onsubmit="return false"><div class="field"><label for="s-q">વચ્ચેનું ગામ ઉમેરો</label><input id="s-q" data-bind="sq" autocomplete="off" placeholder="ગામનું નામ લખો" value="'+esc(st.q)+'"></div></form>'+
  '<div class="acts" id="s-sugs">'+sugs+'</div>'+
  '<p class="note">નવું સ્ટોપ છેલ્લા સ્ટોપની પહેલાં ઉમેરાશે. ↑ ↓ થી ક્રમ ગોઠવો.</p>'+
  (st.same.length?'<label class="check"><input type="checkbox" data-bind="sall"'+(st.all?' checked':'')+'> આ રૂટની બીજી '+st.same.length+' આવનારી ટ્રીપમાં પણ આ જ સ્ટોપ લગાવો (જેમાં બુકિંગ નથી)</label>':'')+
  '<div class="row"><button class="btn" data-act="ssave"'+(st.busy?' disabled':'')+'>'+(st.busy?'રાહ જુઓ…':'સ્ટોપ સેવ કરો')+'</button></div>')+
  (st.err?'<p class="msg err" role="alert">'+esc(st.err)+'</p>':'')+msgHTML()+'</section>'+
  (lock?'':'<section class="panel"><h2>યાદીમાં ગામ નથી?</h2>'+(st.prop?
    '<form class="form" onsubmit="return false"><div class="field"><label for="p-tk">તાલુકો</label><select id="p-tk">'+tk+'</select></div>'+
    '<div class="field"><label for="p-gu">નામ (ગુજરાતી)</label><input id="p-gu"></div>'+
    '<div class="field"><label for="p-en">નામ (English)</label><input id="p-en"></div>'+
    '<button class="btn" data-act="propose" type="button">મંજૂરી માટે મોકલો</button></form>':
    '<p class="note">નવું ગામ કે સ્ટોપ હેલો બસને મંજૂરી માટે મોકલો. મંજૂર થયા પછી અહીં શોધમાં દેખાશે.</p><button class="ghost" data-act="propopen">નવું ગામ સૂચવો</button>')+'</section>');
}
function stSugs(){var b=document.getElementById('s-sugs');if(!b)return;b.innerHTML=S.st.sugs.map(function(p){return '<button type="button" class="ghost" data-act="sadd" data-id="'+p.id+'">'+esc(p.name_gu)+' <small>'+esc(p.taluka_gu+', '+p.district_gu)+'</small></button>'}).join('')}
var sqTimer=null;
function stSuggest(v){
  var st=S.st;st.q=v;clearTimeout(sqTimer);
  if(v.trim().length<2){st.sugs=[];stSugs();return}
  sqTimer=setTimeout(function(){
    fetch(API+'/places/suggest?q='+encodeURIComponent(v.trim())).then(function(r){return r.json()}).then(function(r){
      if(S.st===st&&st.q===v){var have={};st.list.forEach(function(x){have[x.place_id]=1});st.sugs=r.filter(function(p){return !have[p.id]});stSugs()}
    }).catch(function(){});
  },250);
}
function stSave(){
  var st=S.st,l=st.list,bad=stopsCheck(l);
  if(bad){st.err=bad;render();return}
  st.err='';st.busy=true;S.msg='';render();
  var body=JSON.stringify({stops:l.map(function(x){return {place_id:x.place_id,offset_min:+x.off,fare_from_start:+x.fare,can_board:!!x.b,can_drop:!!x.d}})});
  var base='/operator/'+encodeURIComponent(S.op)+'/trips/';
  var ids=[st.id].concat(st.all?st.same:[]),ok=0,skipped=0;
  // One trip at a time; trips that already have bookings are skipped.
  ids.reduce(function(pr,id){return pr.then(function(){
    return call(base+id+'/stops',{method:'PUT',body:body}).then(function(){ok++}).catch(function(e){if(e.status===409&&id!==st.id){skipped++;return}throw e});
  })},Promise.resolve()).then(function(){
    st.busy=false;say('સ્ટોપ સેવ થયા'+(ids.length>1?': '+ok+' ટ્રીપમાં'+(skipped?', '+skipped+' ટ્રીપમાં બુકિંગ હોવાથી બાકી રાખ્યા':''):'')+'.','good');render();
  }).catch(function(e){st.busy=false;st.err=errText(e);render()});
}
function render(){
  document.documentElement.lang='gu';
  if(!S.authed){app.innerHTML=loginView();return}
  app.innerHTML=header()+stats()+(S.tab==='trips'&&S.st?stopsView():S.tab==='trips'?tripsTab():S.tab==='buses'?busesTab():bookingsTab());
}
function val(id){var e=document.getElementById(id);return e?e.value:''}
function done(msg){return reloadData().then(function(){say(msg,'good');render()})}
function fail(e){if(e.status===401){S.authed=false}say(errText(e),'err');render()}

app.addEventListener('click',function(e){
  var t=e.target.closest('[data-act]');if(!t)return;
  var a=t.dataset.act,base='/operator/'+encodeURIComponent(S.op);
  if(a==='login'){S.op=val('l-op').trim();S.key=val('l-key');S.msg='';load();return}
  if(a==='logout'){S.authed=false;S.key='';ssSet('hb_key','');S.msg='';render();return}
  if(a==='tab'){S.tab=t.dataset.v;S.msg='';S.st=null}
  else if(a==='stops'){S.msg='';openStops(+t.dataset.id);return}
  else if(a==='stclose'){S.st=null;S.msg=''}
  else if(S.st&&/^s(up|down|del|add)$/.test(a)){
    var l=S.st.list,i=+t.dataset.i;S.st.err='';
    if(a==='sup'&&i>0){l.splice(i-1,0,l.splice(i,1)[0])}
    else if(a==='sdown'&&i<l.length-1){l.splice(i+1,0,l.splice(i,1)[0])}
    else if(a==='sdel'){if(l.length<=2){S.st.err='ઓછામાં ઓછા 2 સ્ટોપ જોઈએ.'}else l.splice(i,1)}
    else if(a==='sadd'){
      var p=S.st.sugs.filter(function(x){return x.id===+t.dataset.id})[0];
      if(p){var at=Math.max(1,l.length-1),prev=l[at-1]||{off:0,fare:0},next=l[at]||prev;
        l.splice(at,0,{place_id:p.id,name:p.name_gu,taluka:p.taluka_gu,off:Math.round((+prev.off+ +next.off)/2),fare:Math.round((+prev.fare+ +next.fare)/2),b:true,d:true});
        S.st.q='';S.st.sugs=[]}
    }
    if(l.length){l[0].fare=0;l[0].b=true;l[l.length-1].d=true}
  }
  else if(a==='ssave'){stSave();return}
  else if(a==='propopen'){
    S.st.prop=true;
    if(!S.talukas.length){fetch(API+'/talukas').then(function(r){return r.json()}).then(function(r){S.talukas=r;render()}).catch(function(){})}
  }
  else if(a==='propose'){
    var gu=val('p-gu').trim(),en=val('p-en').trim();
    if(gu.length<2||en.length<2){say('ગુજરાતી અને English બંને નામ લખો.','err')}
    else{call('/operator/places',{method:'POST',body:JSON.stringify({taluka_id:+val('p-tk'),name_gu:gu,name_en:en})}).then(function(){
      S.st.prop=false;say('"'+gu+'" મંજૂરી માટે મોકલ્યું. હેલો બસ મંજૂર કરે પછી ઉમેરી શકશો.','good');render()}).catch(fail);return}
  }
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
app.addEventListener('input',function(e){
  var k=e.target.dataset.bind;if(!k||!S.st)return;
  if(k==='sq')stSuggest(e.target.value);
});
app.addEventListener('change',function(e){
  var k=e.target.dataset.bind;
  if(S.st&&k&&k.charAt(0)==='s'){
    var x=S.st.list[+e.target.dataset.i];S.st.err='';
    if(k==='soff'){var m=parseHM(e.target.value);if(m===null){S.st.err='સમય કલાક:મિનિટ માં લખો, જેમ કે 2:30.'}else x.off=m}
    else if(k==='sfare'){x.fare=Math.max(0,Math.round(+e.target.value||0))}
    else if(k==='sb'){x.b=e.target.checked}
    else if(k==='sd'){x.d=e.target.checked}
    else if(k==='sall'){S.st.all=e.target.checked;return}
    else return;
    render();return;
  }
  if(e.target.dataset.bind==='fare'){
    var v=+e.target.value;
    if(!(v>0)){say('ભાડું 0 થી વધારે લખો.','err');render();return}
    call('/operator/'+encodeURIComponent(S.op)+'/trips/'+e.target.dataset.id+'/fare',{method:'PATCH',body:JSON.stringify({fare:v})}).then(function(){return done('ભાડું અપડેટ થયું.')}).catch(fail);
  }
});
render();
if(S.op&&S.key)load();
})();
