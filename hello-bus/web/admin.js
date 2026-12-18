// Hello Bus admin: check UPI payments against the bank / UPI statement, then confirm or reject.
(function(){
var API=(window.HELLOBUS_API||'http://localhost:8000').replace(/\/$/,'');
var app=document.getElementById('app');
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
// The admin key is kept only for this browser tab (sessionStorage), never on the device after it closes.
function ss(k){try{return sessionStorage.getItem(k)||''}catch(e){return ''}}
function ssSet(k,v){try{if(v)sessionStorage.setItem(k,v);else sessionStorage.removeItem(k)}catch(e){}}
try{localStorage.removeItem('hb_admin_key')}catch(e){}
function money(n){return '₹'+Math.round(n).toLocaleString('en-IN')}
var S={user:'',me:null,admins:[],audit:[],auditF:'',useKey:false,tab:'pay',ops:[],places:[],refunds:[],found:null,newKey:null,key:ss('hb_admin_key'),list:[],cities:[],authed:false,loading:false,msg:'',kind:''};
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
  if(e.status===401)return S.authed?'લૉગિનનો સમય પૂરો થયો. ફરી લૉગિન કરો.':'યુઝરનેમ / પાસવર્ડ કે કી સાચી નથી.';
  if(e.status===403)return 'આ કામ ફક્ત માલિક (owner) કરી શકે.';
  if(e.status===429)return 'ઘણી વાર ખોટો પાસવર્ડ. 15 મિનિટ પછી ફરી પ્રયાસ કરો.';
  if(e.detail==='that username is taken')return 'આ યુઝરનેમ પહેલેથી છે.';
  if(e.detail==='keep at least one active owner')return 'ઓછામાં ઓછો એક ચાલુ માલિક (owner) રાખવો જરૂરી છે.';
  if(e.detail==='current password is wrong')return 'હાલનો પાસવર્ડ ખોટો છે.';
  if(e.status===409&&/left or was stopped/.test(e.detail||''))return 'બસ ઉપડી ગઈ કે ટ્રીપ બંધ થઈ. રકમ મળી હોય તો ગ્રાહકને પરત કરો, પછી "રકમ પરત કરી" દબાવો.';
  if(e.status===409&&/seats were sold/.test(e.detail||''))return 'સમય પૂરો થયો અને એ સીટ બીજાએ લઈ લીધી. રકમ મળી હોય તો ગ્રાહકને પરત કરો, પછી "રકમ પરત કરી" દબાવો.';
  if(e.status===409&&/only confirmed/.test(e.detail||''))return 'આ ટિકિટ પહેલેથી રદ થયેલી છે.';
  if(e.status===409)return 'આ કામ હમણાં થઈ શકે એમ નથી. યાદી તાજી કરીને ફરી જુઓ.';
  if(e.status===404)return 'આ વસ્તુ મળી નથી, અથવા હવે બાકી નથી.';
  return 'કંઈક ભૂલ થઈ. ફરી પ્રયાસ કરો.';
}
function cityName(slug){var c=S.cities.filter(function(x){return x.slug===slug})[0];return c?c.name_gu:slug}
function fmtDT(i){var d=new Date(i);return d.toLocaleDateString('gu-IN',{day:'numeric',month:'short',timeZone:'Asia/Kolkata'})+' · '+d.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})}
function owner(){return S.me&&S.me.role==='owner'}
function load(){
  S.loading=true;render();
  return call('/admin/me').then(function(me){
    S.me=me;
    return Promise.all([call('/admin/payments/pending'),fetch(API+'/cities').then(function(r){return r.json()}),call('/admin/operators'),call('/admin/places/pending'),call('/admin/refunds'),
      owner()?call('/admin/admins'):[],owner()?call('/admin/audit?limit=200'+(S.auditF?'&action='+encodeURIComponent(S.auditF):'')):[]]);
  }).then(function(r){
    S.list=r[0];S.cities=r[1];S.ops=r[2];S.places=r[3];S.refunds=r[4];S.admins=r[5];S.audit=r[6];S.authed=true;S.loading=false;ssSet('hb_admin_key',S.key);
    if(!owner()&&(S.tab==='team'||S.tab==='audit'))S.tab='pay';
    render();
  }).catch(function(e){S.loading=false;if(e.status===401){S.authed=false;S.key='';ssSet('hb_admin_key','')}S.msg=errText(e);S.kind='err';render()});
}
function login(){
  var g=function(i){return (document.getElementById(i)||{}).value||''};
  S.msg='';
  if(S.useKey){S.key=g('k');load();return}
  var u=g('u').trim(),pw=g('pw');S.user=u;
  if(!u||!pw){S.msg='યુઝરનેમ અને પાસવર્ડ લખો.';S.kind='err';render();return}
  S.loading=true;render();
  fetch(API+'/admin/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:u,password:pw})}).then(function(r){
    return r.json().catch(function(){return {}}).then(function(d){if(!r.ok){var e=new Error('error');e.status=r.status;e.detail=d.detail;throw e}return d});
  }).then(function(d){S.key=d.token;return load()}).catch(function(e){S.loading=false;S.msg=errText(e);S.kind='err';render()});
}
var ACTIONS={'admin.login':'લૉગિન','admin.login_failed':'ખોટો પાસવર્ડ','admin.create':'નવો એડમિન','admin.change':'એડમિન બદલ્યો','admin.password':'પાસવર્ડ બદલ્યો',
  'payment.verify':'ચુકવણી મંજૂર','payment.reject':'ચુકવણી નામંજૂર','payment.refunded':'રકમ પરત (ચુકવણી)','booking.cancel':'ટિકિટ રદ','refund.paid':'રિફંડ ચૂકવ્યું',
  'operator.create':'નવો ઓપરેટર','operator.rotate_key':'ઓપરેટરની નવી કી','payout.record':'ઓપરેટરને ચુકવણી','place.propose':'નવું સ્થળ સૂચવ્યું','place.approve':'સ્થળ મંજૂર','place.reject':'સ્થળ નામંજૂર',
  'bus.add':'બસ ઉમેરી','trip.create':'ટ્રીપ ઉમેરી','trip.fare':'ભાડું બદલ્યું','trip.status':'ટ્રીપ ચાલુ/બંધ','trip.stops':'સ્ટોપ બદલ્યા',
  'payment.late':'મોડી ચુકવણી (PhonePe)','refund.sent':'ઓનલાઇન રિફંડ મોકલ્યું','refund.failed':'ઓનલાઇન રિફંડ નિષ્ફળ','refund.completed':'રિફંડ પૂરું (PhonePe)','refund.accepted':'રિફંડ સ્વીકાર્યું (PhonePe)'};
function teamView(){
  var rows=S.admins.map(function(a){
    return '<tr><td>'+esc(a.name)+'<span class="sub">'+esc(a.username)+'</span></td><td>'+(a.role==='owner'?'માલિક':'સ્ટાફ')+'</td>'+
    '<td><span class="pill '+(a.active?'ok':'bad')+'">'+(a.active?'ચાલુ':'બંધ')+'</span></td>'+
    '<td><div class="row"><button class="ghost" data-act="adm" data-id="'+a.id+'" data-f="role" data-v="'+(a.role==='owner'?'staff':'owner')+'">'+(a.role==='owner'?'સ્ટાફ બનાવો':'માલિક બનાવો')+'</button>'+
    '<button class="ghost'+(a.active?' danger':'')+'" data-act="adm" data-id="'+a.id+'" data-f="active" data-v="'+(a.active?'0':'1')+'">'+(a.active?'બંધ કરો':'ચાલુ કરો')+'</button>'+
    '<button class="ghost" data-act="adm" data-id="'+a.id+'" data-f="password">નવો પાસવર્ડ</button></div></td></tr>'}).join('');
  return '<div class="scroll"><table><thead><tr><th>નામ</th><th>ભૂમિકા</th><th>સ્થિતિ</th><th></th></tr></thead><tbody>'+(rows||'<tr><td colspan="4">હજી કોઈ એડમિન નથી.</td></tr>')+'</tbody></table></div>'+
  '<p class="note">માલિક: બધું કરી શકે (ઓપરેટર, ચુકવણી, ટીમ, ઇતિહાસ). સ્ટાફ: ચુકવણી ચકાસે, ટિકિટ રદ કરે, રિફંડ નોંધે, સ્થળ મંજૂર કરે.</p>'+
  '<h2 style="margin-top:20px">નવો એડમિન</h2><form class="form" onsubmit="return false">'+
  '<div class="field"><label for="au">યુઝરનેમ</label><input id="au" autocapitalize="none" placeholder="ravi"></div>'+
  '<div class="field"><label for="an">નામ</label><input id="an"></div>'+
  '<div class="field"><label for="ar">ભૂમિકા</label><select id="ar"><option value="staff">સ્ટાફ</option><option value="owner">માલિક</option></select></div>'+
  '<div class="field"><label for="ap">પાસવર્ડ (ઓછામાં ઓછા 10 અક્ષર)</label><input id="ap" type="password" autocomplete="new-password"></div>'+
  '<button class="btn" data-act="newadmin" type="button">ઉમેરો</button></form>';
}
function auditView(){
  var rows=S.audit.map(function(x){
    var d=x.details&&Object.keys(x.details).length?Object.keys(x.details).filter(function(k){return x.details[k]!==null&&x.details[k]!==undefined}).map(function(k){return k+': '+JSON.stringify(x.details[k])}).join(', '):'';
    return '<tr><td>'+esc(fmtDT(x.at))+'</td><td>'+esc(x.actor_name||x.actor_type)+'<span class="sub">'+esc(x.actor_type)+'</span></td>'+
    '<td>'+esc(ACTIONS[x.action]||x.action)+'<span class="sub">'+esc(x.action)+'</span></td><td>'+esc(x.target||'')+(d?'<span class="sub">'+esc(d)+'</span>':'')+'</td></tr>'}).join('');
  var f=[['','બધું'],['payment','ચુકવણી'],['booking','ટિકિટ'],['refund','રિફંડ'],['admin','એડમિન'],['operator','ઓપરેટર'],['trip','ટ્રીપ']].map(function(x){
    return '<button class="chip" data-act="auditf" data-v="'+x[0]+'" aria-pressed="'+(S.auditF===x[0])+'">'+x[1]+'</button>'}).join('');
  return '<div class="filters">'+f+'</div><div class="scroll"><table><thead><tr><th>સમય</th><th>કોણે</th><th>શું</th><th>વિગત</th></tr></thead><tbody>'+
  (rows||'<tr><td colspan="4">કોઈ નોંધ નથી.</td></tr>')+'</tbody></table></div><p class="note">છેલ્લી 200 નોંધ. પૈસા અને ટિકિટ સંબંધિત દરેક કામની નોંધ અહીં રહે છે, બદલી શકાતી નથી.</p>';
}
function accountView(){
  var m=S.me||{};
  if(m.type!=='admin')return '<p>તમે માસ્ટર કી (ADMIN_API_KEY) થી લૉગિન છો. રોજિંદા કામ માટે "ટીમ" ટેબમાં પોતાનું યુઝરનેમ બનાવો અને તેનાથી લૉગિન કરો, જેથી ઇતિહાસમાં નામ દેખાય.</p>';
  return '<p>'+esc(m.name)+' ('+esc(m.username)+') · '+(m.role==='owner'?'માલિક':'સ્ટાફ')+'</p>'+
  '<h2 style="margin-top:16px">પાસવર્ડ બદલો</h2><form class="form" onsubmit="return false">'+
  '<div class="field"><label for="po">હાલનો પાસવર્ડ</label><input id="po" type="password" autocomplete="current-password"></div>'+
  '<div class="field"><label for="pn">નવો પાસવર્ડ (ઓછામાં ઓછા 10 અક્ષર)</label><input id="pn" type="password" autocomplete="new-password"></div>'+
  '<button class="btn" data-act="mypw" type="button">બદલો</button></form>';
}
function render(){
  document.documentElement.lang='gu';
  if(!S.authed){
    app.innerHTML='<header class="top"><h1>હેલો બસ એડમિન</h1><small>લૉગિન</small></header>'+
    '<section class="panel"><h2>એડમિન લૉગિન</h2><form class="form" onsubmit="return false">'+
    (S.useKey?'<div class="field"><label for="k">માસ્ટર કી (ADMIN_API_KEY)</label><input id="k" type="password" autocomplete="current-password"></div>':
    '<div class="field"><label for="u">યુઝરનેમ</label><input id="u" autocapitalize="none" autocomplete="username" value="'+esc(S.user)+'"></div>'+
    '<div class="field"><label for="pw">પાસવર્ડ</label><input id="pw" type="password" autocomplete="current-password"></div>')+
    '<button class="btn" data-act="login" type="button">'+(S.loading?'રાહ જુઓ…':'લૉગિન')+'</button></form>'+
    (S.msg?'<p class="msg '+S.kind+'" role="alert">'+esc(S.msg)+'</p>':'')+
    '<p class="note"><button class="ghost" data-act="usekey" type="button">'+(S.useKey?'યુઝરનેમ-પાસવર્ડથી લૉગિન':'માસ્ટર કી થી લૉગિન')+'</button> '+
    (S.useKey?'માસ્ટર કી ફક્ત પહેલો માલિક બનાવવા કે કટોકટી માટે વાપરો.':'')+'</p></section>';
    return;
  }
  var tl=[['pay','ચુકવણી ('+S.list.length+')'],['refunds','રિફંડ અને ટિકિટ ('+S.refunds.length+')'],['ops','ઓપરેટર'],['places','નવા સ્થળ ('+S.places.length+')']];
  if(owner())tl.push(['team','ટીમ'],['audit','ઇતિહાસ']);
  tl.push(['account','મારું ખાતું']);
  var tabs=tl.map(function(x){
    return '<button class="chip" data-act="tab" data-v="'+x[0]+'" aria-pressed="'+(S.tab===x[0])+'">'+x[1]+'</button>'}).join('');
  var msg=S.msg?'<p class="msg '+S.kind+'" role="status">'+esc(S.msg)+'</p>':'';
  var bar='<div class="row" style="margin-bottom:12px"><button class="ghost" data-act="refresh">તાજું કરો</button><button class="ghost" data-act="logout">બહાર નીકળો</button></div>';
  var inner=S.tab==='team'?teamView():S.tab==='audit'?auditView():S.tab==='account'?accountView():S.tab==='ops'?opsView():S.tab==='places'?placesView():S.tab==='refunds'?refundsView():payView();
  app.innerHTML='<header class="top"><h1>હેલો બસ એડમિન</h1><small>'+esc(S.me?S.me.name+' · '+(S.me.role==='owner'?'માલિક':'સ્ટાફ'):'')+' · '+S.list.length+' ચુકવણી બાકી</small></header>'+
  '<section class="panel">'+bar+'<div class="filters">'+tabs+'</div>'+inner+msg+'</section>';
}
function payView(){
  var rows=S.list.map(function(p){
    return '<tr><td>'+esc(fmtDT(p.created_at))+'</td><td><b>'+esc(p.utr)+'</b></td><td class="num">'+money(p.amount)+'</td>'+
    '<td>'+esc(p.passenger_name)+'<span class="sub">'+esc(p.passenger_phone)+'</span></td>'+
    '<td>'+esc(cityName(p.from_slug)+' → '+cityName(p.to_slug))+'<span class="sub">'+esc(fmtDT(p.departs_at))+'</span></td>'+
    '<td>'+esc(p.seat_nos.join(', '))+(p.hold_expired?'<span class="sub" style="color:var(--warn)">સીટનો સમય પૂરો</span>':'')+'</td>'+
    '<td><div class="row"><button class="ghost good" data-act="verify" data-id="'+esc(p.id)+'">મંજૂર કરો</button><button class="ghost danger" data-act="reject" data-id="'+esc(p.id)+'">રકમ મળી નથી</button>'+
    '<button class="ghost" data-act="refunded" data-id="'+esc(p.id)+'">રકમ પરત કરી</button></div></td></tr>'}).join('');
  return (S.list.length?'<div class="scroll"><table><thead><tr><th>સમય</th><th>UTR</th><th class="num">રકમ</th><th>મુસાફર</th><th>રૂટ</th><th>સીટ</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>':'<p class="empty">કોઈ ચુકવણી બાકી નથી.</p>')+
  '<p class="note">બેંક કે UPI સ્ટેટમેન્ટમાં UTR અને રકમ બંને મેળવ્યા પછી જ મંજૂર કરો. મંજૂર કરતા ટિકિટ કન્ફર્મ થાય છે. '+
  '"સીટનો સમય પૂરો" હોય તો પણ મંજૂર કરી જુઓ: સીટ હજી ખાલી હશે તો ટિકિટ બનશે. ન બને તો ગ્રાહકને રકમ પરત કરીને "રકમ પરત કરી" દબાવો.</p>';
}
function refundsView(){
  var rows=S.refunds.map(function(r){
    return '<tr><td><b>'+esc(r.pnr||'–')+'</b><span class="sub">'+esc(r.cancelled_at?fmtDT(r.cancelled_at):'')+'</span></td><td>'+esc(r.passenger_name)+'<span class="sub">'+esc(r.passenger_phone)+'</span></td>'+
    '<td>'+(r.method==='phonepe'?'PhonePe <span class="sub">ઓટો રિફંડ નિષ્ફળ: PhonePe ડેશબોર્ડથી પરત કરો</span>':esc(r.utr||'–'))+'</td><td class="num">'+money(r.amount)+'</td><td class="num"><b>'+money(r.refund_amount)+'</b></td>'+
    '<td><button class="ghost good" data-act="refundpaid" data-id="'+esc(r.id)+'">પરત ચૂકવ્યા</button></td></tr>'}).join('');
  var f=S.found,found='';
  if(f){
    found='<div class="pay" style="margin-top:12px"><div><span>ટિકિટ</span><span><b>'+esc(f.pnr)+'</b> · '+esc(f.status==='confirmed'?'કન્ફર્મ':f.status==='cancelled'?'રદ':f.status)+'</span></div>'+
    '<div><span>મુસાફર</span><span>'+esc(f.passenger_name)+' · '+esc(f.passenger_phone)+'</span></div>'+
    '<div><span>રૂટ</span><span>'+esc(f.from_gu+' → '+f.to_gu)+' · '+esc(fmtDT(f.departs_at))+'</span></div>'+
    '<div><span>સીટ · રકમ</span><span>'+esc(f.seat_nos.join(', '))+' · '+money(f.amount)+'</span></div></div>'+
    (f.status==='confirmed'?'<button class="ghost danger" data-act="cancelticket" data-id="'+esc(f.id)+'" style="margin-top:8px">ટિકિટ રદ કરો</button>':'');
  }
  return '<h2>રિફંડ બાકી</h2>'+(S.refunds.length?'<div class="scroll"><table><thead><tr><th>ટિકિટ</th><th>મુસાફર</th><th>UTR / રીત</th><th class="num">ભાડું</th><th class="num">પરત કરવાના</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>':'<p class="empty">કોઈ રિફંડ બાકી નથી.</p>')+
  '<p class="note">મુસાફરના UPI પર રકમ મોકલ્યા પછી જ "પરત ચૂકવ્યા" દબાવો.</p>'+
  '<h2 style="margin-top:20px">ટિકિટ શોધો / રદ કરો</h2><form class="form" onsubmit="return false"><div class="field"><label for="fp">ટિકિટ નંબર</label><input id="fp" placeholder="HB100001" autocapitalize="characters"></div>'+
  '<button class="btn" data-act="findticket" type="button">શોધો</button></form>'+found;
}
function opsView(){
  var rows=S.ops.map(function(o){
    return '<tr><td>'+esc(o.name_gu)+'<span class="sub">ID '+o.id+' · કમિશન '+o.commission_pct+'%</span></td><td class="num">'+money(o.sales)+'</td><td class="num">'+money(o.commission)+'</td><td class="num">'+money(o.paid)+'</td><td class="num"><b>'+money(o.due)+'</b></td>'+
    '<td>'+(!owner()?'':'<div class="row"><input class="fare" id="pay'+o.id+'" inputmode="numeric" placeholder="રકમ" aria-label="ચુકવણીની રકમ"><button class="ghost" data-act="payout" data-id="'+o.id+'">ચૂકવ્યા</button><button class="ghost" data-act="rotate" data-id="'+o.id+'">નવી કી</button></div>')+'</td></tr>'}).join('');
  var key=S.newKey?'<p class="msg good" role="status">ઓપરેટર ID <b>'+S.newKey.operator_id+'</b> · કી: <b>'+esc(S.newKey.api_key)+'</b><br>આ કી ફરી બતાવાશે નહીં. હમણાં જ ઓપરેટરને આપો.</p>':'';
  var form=!owner()?'<p class="note" style="margin-top:12px">ઓપરેટર ઉમેરવા, કી બદલવા અને ચુકવણી નોંધવાનું કામ ફક્ત માલિક કરી શકે.</p>':
  '<h2 style="margin-top:20px">નવો ઓપરેટર</h2><form class="form" onsubmit="return false"><div class="field"><label for="ng">નામ (ગુજરાતી)</label><input id="ng"></div><div class="field"><label for="ne">નામ (English)</label><input id="ne"></div>'+
  '<div class="field"><label for="np">મોબાઇલ</label><input id="np" inputmode="numeric" maxlength="10"></div><div class="field"><label for="nc">કમિશન %</label><input id="nc" inputmode="decimal" value="10"></div>'+
  '<button class="btn" data-act="newop" type="button">ઓપરેટર ઉમેરો</button></form>';
  return '<div class="scroll"><table><thead><tr><th>ઓપરેટર</th><th class="num">વેચાણ</th><th class="num">કમિશન</th><th class="num">ચૂકવ્યા</th><th class="num">બાકી લેવા</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>'+key+form+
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
  if(a==='login'){login()}
  else if(a==='usekey'){S.useKey=!S.useKey;S.msg='';render()}
  else if(a==='logout'){if(S.me&&S.me.type==='admin')call('/admin/logout',{method:'POST'}).catch(function(){});S.authed=false;S.me=null;S.key='';ssSet('hb_admin_key','');S.msg='';render()}
  else if(a==='auditf'){S.auditF=t.dataset.v;call('/admin/audit?limit=200'+(S.auditF?'&action='+encodeURIComponent(S.auditF):'')).then(function(r){S.audit=r;render()}).catch(function(err){S.msg=errText(err);S.kind='err';render()})}
  else if(a==='newadmin'){
    var gv=function(i){return (document.getElementById(i)||{}).value||''};
    var nb={username:gv('au').trim(),name:gv('an').trim(),role:gv('ar'),password:gv('ap')};
    if(!/^[a-zA-Z0-9._-]{3,40}$/.test(nb.username)){S.msg='યુઝરનેમ 3-40 અક્ષર: a-z, 0-9, . _ -';S.kind='err';render();return}
    if(nb.name.length<2){S.msg='નામ લખો.';S.kind='err';render();return}
    if(nb.password.length<10){S.msg='પાસવર્ડ ઓછામાં ઓછા 10 અક્ષરનો રાખો.';S.kind='err';render();return}
    call('/admin/admins',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(nb)}).then(function(){
      S.msg='એડમિન "'+nb.username+'" ઉમેરાયો. યુઝરનેમ અને પાસવર્ડ તેમને રૂબરૂ કે ફોન પર આપો.';S.kind='good';return load();
    }).catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
  else if(a==='adm'){
    var f=t.dataset.f,body={};
    if(f==='password'){var np=prompt('નવો પાસવર્ડ (ઓછામાં ઓછા 10 અક્ષર):');if(np===null)return;if(np.length<10){S.msg='પાસવર્ડ ઓછામાં ઓછા 10 અક્ષરનો રાખો.';S.kind='err';render();return}body.password=np}
    else if(f==='active'){if(t.dataset.v==='0'&&!confirm('આ એડમિનને બંધ કરવો છે? તેઓ તરત લૉગઆઉટ થશે.'))return;body.active=t.dataset.v==='1'}
    else body.role=t.dataset.v;
    call('/admin/admins/'+t.dataset.id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(){
      S.msg='ફેરફાર થયો.';S.kind='good';return load();
    }).catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
  else if(a==='mypw'){
    var po=(document.getElementById('po')||{}).value||'',pn=(document.getElementById('pn')||{}).value||'';
    if(pn.length<10){S.msg='નવો પાસવર્ડ ઓછામાં ઓછા 10 અક્ષરનો રાખો.';S.kind='err';render();return}
    call('/admin/me/password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({old:po,new:pn})}).then(function(){
      S.msg='પાસવર્ડ બદલાયો.';S.kind='good';render();
    }).catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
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
  else if(a==='refundpaid'){
    if(!confirm('મુસાફરને રકમ પરત મોકલી દીધી છે?'))return;
    call('/admin/refunds/'+t.dataset.id+'/paid',{method:'POST'}).then(function(){S.msg='રિફંડ નોંધાયું.';S.kind='good';return load()})
    .catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
  else if(a==='findticket'){
    var pnr=((document.getElementById('fp')||{}).value||'').trim().toUpperCase();
    if(!pnr){S.msg='ટિકિટ નંબર લખો.';S.kind='err';render();return}
    call('/admin/tickets/'+encodeURIComponent(pnr)).then(function(r){S.found=r;S.msg='';render()})
    .catch(function(err){S.found=null;S.msg=err.status===404?'આ નંબરની ટિકિટ મળી નથી.':errText(err);S.kind='err';render()});
  }
  else if(a==='cancelticket'){
    if(!confirm('આ ટિકિટ રદ કરવી છે? સીટ ખાલી થશે અને નિયમ મુજબ રિફંડ ગણાશે.'))return;
    call('/bookings/'+t.dataset.id+'/cancel',{method:'POST'}).then(function(r){
      S.found=null;S.msg='ટિકિટ રદ થઈ. પરત કરવાના: '+money(r.refund_amount)+(r.refund_amount?' (રિફંડ યાદીમાં ઉમેરાયું)':'');S.kind='good';return load();
    }).catch(function(err){S.msg=errText(err);S.kind='err';render()});
  }
  else if(a==='verify'||a==='reject'||a==='refunded'){
    if(a==='reject'&&!confirm('બેંક સ્ટેટમેન્ટમાં આ રકમ આવી નથી? ચુકવણી નામંજૂર થશે અને સીટ ખાલી થશે.'))return;
    if(a==='refunded'&&!confirm('ગ્રાહકને રકમ પરત મોકલી દીધી છે? ચુકવણી બંધ થશે અને સીટ ખાલી થશે.'))return;
    var path=a==='refunded'?'reject?refunded=true':a;
    call('/admin/payments/'+t.dataset.id+'/'+path,{method:'POST'}).then(function(r){
      S.msg=a==='verify'?'ટિકિટ કન્ફર્મ થઈ: '+r.pnr:a==='refunded'?'રકમ પરત કર્યાની નોંધ થઈ.':'ચુકવણી નામંજૂર થઈ. સીટ ફરી ખાલી થઈ.';S.kind='good';return load();
    }).catch(function(err){S.msg=errText(err);S.kind='err';if(err.status===401)S.authed=false;render()});
  }
});
render();
if(S.key)load();
})();
