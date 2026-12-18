// Hello Bus customer site. Talks to the Hello Bus API (see config.js).
(function(){
var API=(window.HELLOBUS_API||'http://localhost:8000').replace(/\/$/,'');
var app=document.getElementById('app');
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function api(path,opt){
  return fetch(API+path,opt).then(function(r){
    return r.json().catch(function(){return {}}).then(function(d){
      if(!r.ok){var e=new Error(typeof d.detail==='string'?d.detail:'error');e.status=r.status;throw e}
      return d;
    });
  });
}
function lsGet(k,d){try{var v=localStorage.getItem(k);return v===null?d:JSON.parse(v)}catch(e){return d}}
function lsPut(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}
// Bookings made on this phone, so a ticket is never lost when the page is closed: [{id, at}]
function saved(){var l=lsGet('hb_bookings',[]);return Array.isArray(l)?l:[]}
function saveBooking(id){var l=saved().filter(function(x){return x.id!==id});l.unshift({id:id,at:Date.now()});lsPut('hb_bookings',l.slice(0,20))}
function forgetBooking(id){lsPut('hb_bookings',saved().filter(function(x){return x.id!==id}))}
var SUPPORT=window.HELLOBUS_SUPPORT_PHONE||'';
// Customer login after an OTP check: {token, phone}. Lets the customer see and cancel all tickets on that mobile.
function custGet(){var c=lsGet('hb_cust',null);return c&&c.token&&c.phone?c:null}
function custHdr(h){h=h||{};if(S.cust)h['X-Customer-Token']=S.cust.token;return h}
function custOut(){if(S.cust)api('/auth/logout',{method:'POST',headers:custHdr()}).catch(function(){});S.cust=null;lsPut('hb_cust',null)}
function jpost(path,body,h){return api(path,{method:'POST',headers:custHdr(Object.assign({'Content-Type':'application/json'},h||{})),body:body?JSON.stringify(body):undefined})}
var TYPE={ac_sleeper:['AC સ્લીપર','AC Sleeper'],nonac_sleeper:['નોન-AC સ્લીપર','Non-AC Sleeper'],ac_seater:['AC સીટર','AC Seater']};
function iso(d){var x=new Date(d);x.setMinutes(x.getMinutes()-x.getTimezoneOffset());return x.toISOString().slice(0,10)}
function addDays(n){var d=new Date();d.setDate(d.getDate()+n);return iso(d)}
var S={cfg:{},cust:custGet(),otp:{phone:'',code:'',sent:false,busy:false,err:'',dev:''},needOtp:false,gw:false,lang:lsGet('hb_lang','gu')==='en'?'en':'gu',mine:[],mineBusy:false,mineErr:'',lk:{pnr:'',phone:''},payRoute:'',pollN:0,dir:'out',city:'rajkot',date:addDays(1),cities:[],trips:[],loading:true,err:'',ftype:'all',sort:'time',
  view:'results',trip:null,seatList:[],points:[],picked:[],boardId:0,dropId:0,name:'',phone:'',formErr:'',ticket:null,busy:false,scroll:false,pay:null,utr:'',payErr:'',bookingId:'',mode:'city',vf:null,vt:null,vq:{f:'',t:''},vs:{f:[],t:[]}};
var token=0;
function L(g,e){return S.lang==='gu'?g:e}
function netErr(e){return e&&e.status?L('કંઈક ભૂલ થઈ. ફરી પ્રયાસ કરો.','Something went wrong. Please try again.'):L('સર્વર સાથે જોડાણ થયું નહીં. ઇન્ટરનેટ તપાસીને ફરી પ્રયાસ કરો.','Could not reach the server. Check your internet and try again.')}
function money(n){return '₹'+Math.round(n).toLocaleString('en-IN')}
function cityName(slug){var c=S.cities.filter(function(x){return x.slug===slug})[0];return c?(S.lang==='gu'?c.name_gu:c.name_en):slug}
function opName(t){return S.lang==='gu'?t.operator_gu:t.operator_en}
function typeName(bt){return (TYPE[bt]||[bt,bt])[S.lang==='gu'?0:1]}
function fmtTime(isoStr){return new Date(isoStr).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})}
function ymd(isoStr){return new Date(isoStr).toLocaleDateString('en-CA',{timeZone:'Asia/Kolkata'})}
function fmtDate(d){try{return new Date(d+'T00:00:00').toLocaleDateString(S.lang==='gu'?'gu-IN':'en-IN',{weekday:'short',day:'numeric',month:'short'})}catch(e){return d}}
function durTxt(a,b){var m=Math.round((new Date(b)-new Date(a))/60000),h=Math.floor(m/60),mm=m%60;return S.lang==='gu'?h+' કલાક'+(mm?' '+mm+' મિનિટ':''):h+'h'+(mm?' '+mm+'m':'')}
function fromSlug(){return S.dir==='out'?'surat':S.city}
function toSlug(){return S.dir==='out'?S.city:'surat'}
function pn(p){return p?(S.lang==='gu'?p.name_gu:p.name_en):''}
function routeText(){return S.mode==='village'?pn(S.vf)+' → '+pn(S.vt):cityName(fromSlug())+' → '+cityName(toSlug())}
function boardPts(){return S.points.filter(function(p){return p.city===fromSlug()})}
function dropPts(){return S.points.filter(function(p){return p.city===toSlug()})}
function ptName(p){return S.lang==='gu'?p.name_gu:p.name_en}
function resetPick(){S.trip=null;S.seatList=[];S.points=[];S.picked=[];S.formErr='';S.ticket=null;S.busy=false;S.pay=null;S.utr='';S.payErr='';S.bookingId='';S.payRoute='';S.needOtp=false;S.gw=false;stopPoll()}

function header(){
  return '<header class="top"><div class="brand">'+
  '<svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true"><rect width="40" height="40" rx="10" fill="var(--accent)"/><rect x="9" y="9" width="22" height="19" rx="4" fill="var(--accent-ink)"/><rect x="12" y="12" width="16" height="7" rx="2" fill="var(--accent)"/><circle cx="14" cy="23" r="1.8" fill="var(--accent)"/><circle cx="26" cy="23" r="1.8" fill="var(--accent)"/><rect x="11" y="29" width="5" height="4" rx="1.5" fill="var(--accent-ink)"/><rect x="24" y="29" width="5" height="4" rx="1.5" fill="var(--accent-ink)"/></svg>'+
  '<div><b>'+L('હેલો બસ','Hello Bus')+'</b><small>'+L('Hello Bus','હેલો બસ')+'</small></div></div>'+
  '<div class="hbtns"><button class="mybtn" data-act="mine" aria-pressed="'+(S.view==='mine')+'">'+L('મારી ટિકિટ','My tickets')+'</button>'+
  '<div class="lang" role="group" aria-label="Language"><button data-act="lang" data-v="gu" aria-pressed="'+(S.lang==='gu')+'">ગુજરાતી</button><button data-act="lang" data-v="en" aria-pressed="'+(S.lang==='en')+'">English</button></div></div></header>';
}
function vfield(k,label){
  var sel=k==='f'?S.vf:S.vt,list=S.vs[k]||[];
  var opts=list.map(function(p){return '<button type="button" class="sug" data-act="vpick" data-k="'+k+'" data-id="'+p.id+'">'+esc(pn(p))+' <small>'+esc(S.lang==='gu'?(p.taluka_gu+', '+p.district_gu):'')+'</small></button>'}).join('');
  return '<div class="field"><label for="v'+k+'">'+label+'</label><input id="v'+k+'" data-bind="vq" data-k="'+k+'" autocomplete="off" placeholder="'+L('ગામ કે શહેર લખો','Type a village or city')+'" value="'+esc(sel?pn(sel):S.vq[k])+'">'+(opts?'<div class="sugs">'+opts+'</div>':'')+'</div>';
}
function modeTabs(){
  return '<div class="chips" role="group"><button class="chip" data-act="mode" data-v="city" aria-pressed="'+(S.mode==='city')+'">'+L('શહેર મુજબ','By city')+'</button>'+
  '<button class="chip" data-act="mode" data-v="village" aria-pressed="'+(S.mode==='village')+'">'+L('ગામ મુજબ','By village')+'</button></div>';
}
function searchBox(){
  if(S.mode==='village'){
    return '<section class="hero"><h1>'+L('તમારા ગામથી, તમારા ગામ સુધી','From your village to yours')+'</h1></section>'+
    '<form class="search" onsubmit="return false">'+modeTabs()+'<div class="fields">'+vfield('f',L('ક્યાંથી','From'))+vfield('t',L('ક્યાં સુધી','To'))+
    '<div class="field"><label for="date">'+L('તારીખ','Date')+'</label><input id="date" type="date" data-bind="date" min="'+addDays(0)+'" value="'+S.date+'"></div>'+
    '<button class="go" data-act="search" type="button">'+L('બસ શોધો','Search buses')+'</button></div></form>';
  }
  return searchBoxCity();
}
function searchBoxCity(){
  var opts=S.cities.filter(function(c){return c.slug!=='surat'}).map(function(c){return '<option value="'+esc(c.slug)+'"'+(c.slug===S.city?' selected':'')+'>'+esc(S.lang==='gu'?c.name_gu:c.name_en)+'</option>'}).join('');
  var sel=function(id,label){return '<div class="field"><label for="'+id+'">'+label+'</label><select id="'+id+'" data-bind="city">'+opts+'</select></div>'};
  var fixed=function(label){return '<div class="field"><span class="lab">'+label+'</span><div class="fixed">'+esc(cityName('surat'))+'</div></div>'};
  var from=S.dir==='out'?fixed(L('ક્યાંથી','From')):sel('fromsel',L('ક્યાંથી','From'));
  var to=S.dir==='out'?sel('tosel',L('ક્યાં સુધી','To')):fixed(L('ક્યાં સુધી','To'));
  var chips=[[0,L('આજે','Today')],[1,L('કાલે','Tomorrow')],[2,L('પરમદિવસે','Day after')]].map(function(c){
    return '<button class="chip" data-act="chip" data-n="'+c[0]+'" aria-pressed="'+(S.date===addDays(c[0]))+'">'+c[1]+'</button>'}).join('');
  return '<section class="hero"><h1>'+L('સુરતથી સૌરાષ્ટ્ર, સીધી બસ','Surat to Saurashtra, direct by bus')+'</h1>'+
  '<p>'+L('સુરતથી અમરેલી, ભાવનગર, રાજકોટ, જૂનાગઢ, જામનગર, પોરબંદર અને દેવભૂમિ દ્વારકા માટે ટિકિટ બુક કરો.','Book tickets from Surat to Amreli, Bhavnagar, Rajkot, Junagadh, Jamnagar, Porbandar and Devbhoomi Dwarka.')+'</p></section>'+
  '<form class="search" onsubmit="return false">'+modeTabs()+'<div class="fields">'+from+
  '<button type="button" class="swap" data-act="swap" aria-label="'+L('દિશા બદલો','Swap direction')+'">⇄</button>'+to+
  '<div class="field"><label for="date">'+L('તારીખ','Date')+'</label><input id="date" type="date" data-bind="date" min="'+addDays(0)+'" value="'+S.date+'"></div>'+
  '<button class="go" data-act="search" type="button">'+L('બસ શોધો','Search buses')+'</button></div>'+
  '<div class="chips">'+chips+'</div></form>';
}
function filters(){
  var ts=[['all',L('બધી','All')],['ac_sleeper',typeName('ac_sleeper')],['nonac_sleeper',typeName('nonac_sleeper')],['ac_seater',typeName('ac_seater')]];
  var ss=[['time',L('સમય મુજબ','By time')],['fare',L('ભાડા મુજબ','By fare')]];
  var c1=ts.map(function(x){return '<button class="chip" data-act="ftype" data-v="'+x[0]+'" aria-pressed="'+(S.ftype===x[0])+'">'+x[1]+'</button>'}).join('');
  var c2=ss.map(function(x){return '<button class="chip" data-act="sort" data-v="'+x[0]+'" aria-pressed="'+(S.sort===x[0])+'">'+x[1]+'</button>'}).join('');
  return '<div class="filters">'+c1+'</div><div class="filters">'+c2+'</div>';
}
function results(){
  if(S.loading)return '<p class="status" role="status">'+L('બસ શોધી રહ્યા છીએ…','Searching for buses…')+'</p>';
  if(S.err)return '<p class="status err" role="alert">'+esc(S.err)+'</p><button class="pick" data-act="search">'+L('ફરી પ્રયાસ કરો','Try again')+'</button>';
  var bs=S.trips.filter(function(b){return S.ftype==='all'||b.bus_type===S.ftype}).slice();
  bs.sort(function(a,b){return S.sort==='fare'?a.base_fare-b.base_fare:new Date(a.departs_at)-new Date(b.departs_at)});
  var cards=bs.map(function(b){
    var nextDay=ymd(b.arrives_at)!==ymd(b.departs_at)?L('બીજા દિવસે','next day'):'';
    return '<article class="bus"><div class="bus-head"><div><h3>'+esc(opName(b))+'</h3><p class="meta">'+esc(typeName(b.bus_type))+'</p></div>'+
    '<div class="fare"><b>'+money(b.base_fare)+'</b><small>'+L('પ્રતિ સીટ','per seat')+'</small></div></div>'+
    '<div class="trip"><div><b>'+fmtTime(b.departs_at)+'</b><small>'+esc(S.mode==='village'?pn(S.vf):cityName(fromSlug()))+'</small></div>'+
    '<div class="line">'+durTxt(b.departs_at,b.arrives_at)+'</div>'+
    '<div class="r"><b>'+fmtTime(b.arrives_at)+'</b><small>'+esc(S.mode==='village'?pn(S.vt):cityName(toSlug()))+(nextDay?' · '+nextDay:'')+'</small></div></div>'+
    '<div class="bus-foot"><span class="left'+(b.seats_left<8?' low':'')+'">'+b.seats_left+' '+L('સીટ ખાલી','seats left')+'</span>'+
    '<button class="pick" data-act="pick" data-id="'+b.trip_id+'">'+L('સીટ પસંદ કરો','Select seats')+'</button></div></article>';
  }).join('');
  return '<div class="rh"><h2>'+esc(routeText())+'</h2><span>'+esc(fmtDate(S.date))+' · '+bs.length+' '+L('બસ મળી','buses found')+'</span></div>'+filters()+
    '<div class="list">'+(cards||'<p class="meta">'+L('આ તારીખે કોઈ બસ મળી નથી. બીજી તારીખ અજમાવો.','No buses found for this date. Try another date.')+'</p>')+'</div>';
}
function seatMap(){
  var layout=S.trip.layout==='sleeper'?'sl':'st';
  var cols=layout==='sl'?['A','B','C']:['A','B','C','D'],by={},rows=0;
  S.seatList.forEach(function(s){by[s.seat_no]=s;var n=parseInt(s.seat_no,10);if(n>rows)rows=n});
  var html='';
  for(var r=1;r<=rows;r++){
    cols.forEach(function(c,ci){
      var l=r+c,s=by[l],aisle=ci===2?'<span class="aisle"></span>':'';
      if(!s){html+=aisle+'<span></span>';return}
      var off=s.status!=='available',sel=S.picked.indexOf(l)>-1;
      html+=aisle+'<button type="button" class="seat '+layout+(off?' booked':'')+(sel?' sel':'')+'" data-act="seat" data-l="'+l+'"'+(off?' disabled':'')+' aria-pressed="'+sel+'" aria-label="'+l+'">'+l+'</button>';
    });
  }
  return '<div class="deck"><div class="drv"><span>'+L('ડ્રાઇવર','Driver')+'</span><span class="wheel"></span></div><div class="map '+layout+'">'+html+'</div></div>';
}
function seatsView(){
  if(!S.trip){S.view='results';return results()}
  var t=S.trip;
  var head='<button class="back" data-act="back">← '+L('બસની યાદી','Back to buses')+'</button>'+
    '<div class="rh"><h2>'+esc(opName(t))+'</h2><span>'+esc(routeText())+' · '+esc(fmtDate(S.date))+' · '+fmtTime(t.departs_at)+'</span></div>';
  if(S.busy&&!S.seatList.length)return head+'<p class="status" role="status">'+L('સીટ લોડ થઈ રહી છે…','Loading seats…')+'</p>';
  var price={};S.seatList.forEach(function(s){price[s.seat_no]=s.price});
  var total=S.mode==='village'?S.picked.length*t.base_fare:S.picked.reduce(function(sum,l){return sum+(price[l]||0)},0);
  var bo=boardPts().map(function(p){return '<option value="'+p.id+'"'+(p.id===+S.boardId?' selected':'')+'>'+esc(ptName(p))+'</option>'}).join('');
  var dr=dropPts().map(function(p){return '<option value="'+p.id+'"'+(p.id===+S.dropId?' selected':'')+'>'+esc(ptName(p))+'</option>'}).join('');
  return head+'<div class="cols"><section class="panel"><h3>'+L('સીટ પસંદ કરો','Choose seats')+' <span class="meta">('+esc(typeName(t.bus_type))+')</span></h3>'+
  '<div class="legend"><span><i></i>'+L('ખાલી','Available')+'</span><span><i class="b"></i>'+L('બુક થયેલી','Booked')+'</span><span><i class="s"></i>'+L('પસંદ કરેલી','Selected')+'</span></div>'+seatMap()+'</section>'+
  '<section class="panel"><h3>'+L('મુસાફરીની વિગત','Trip details')+'</h3>'+
  (S.mode==='village'?'<p class="meta">'+esc(routeText())+' · '+money(t.base_fare)+' '+L('પ્રતિ સીટ','per seat')+'</p>':
  '<div class="field"><label for="board">'+L('ચડવાનું સ્થળ','Boarding point')+'</label><select id="board" data-bind="board">'+bo+'</select></div>'+
  '<div class="field"><label for="drop">'+L('ઉતરવાનું સ્થળ','Dropping point')+'</label><select id="drop" data-bind="drop">'+dr+'</select></div>')+
  '<div class="field"><label for="pname">'+L('મુસાફરનું નામ','Passenger name')+'</label><input id="pname" data-bind="name" autocomplete="name" value="'+esc(S.name)+'"></div>'+
  '<div class="field"><label for="pphone">'+L('મોબાઇલ નંબર','Mobile number')+'</label><input id="pphone" data-bind="phone" inputmode="numeric" maxlength="10" autocomplete="tel" value="'+esc(S.phone)+'"></div>'+
  '<div class="sum"><div><span>'+L('પસંદ કરેલી સીટ','Seats')+'</span><span>'+(S.picked.length?esc(S.picked.join(', ')):'–')+'</span></div>'+
  '<div class="tot"><span>'+L('કુલ ભાડું','Total')+'</span><span>'+money(total)+'</span></div></div>'+
  (S.formErr?'<p class="err" role="alert">'+esc(S.formErr)+'</p>':'')+
  (S.needOtp?otpBox(L('મોબાઇલ નંબર ચકાસો','Verify your mobile number'),L('ટિકિટ આ નંબર પર '+(viaWA()?'WhatsApp':'SMS')+' થી આવશે. કોડ ચકાસ્યા પછી બુકિંગ આગળ વધશે.','The ticket will be sent to this number by '+(viaWA()?'WhatsApp':'SMS')+'. Booking continues after the code is checked.')):
  '<button class="book" data-act="book"'+(S.busy?' disabled':'')+'>'+(S.busy?L('રાહ જુઓ…','Please wait…'):L('ટિકિટ બુક કરો','Book ticket'))+'</button>')+'</section></div>';
}
function tkRoute(tk){return L(tk.from_gu,tk.from_en)+' → '+L(tk.to_gu,tk.to_en)}
function tkText(tk){
  return L('હેલો બસ ટિકિટ','Hello Bus ticket')+' '+tk.pnr+'\n'+tkRoute(tk)+'\n'+fmtDate(ymd(tk.departs_at))+' '+fmtTime(tk.departs_at)+'\n'+
    L('સીટ','Seats')+': '+tk.seat_nos.join(', ')+'\n'+L('ચડવાનું','Boarding')+': '+L(tk.board_gu||'',tk.board_en||'')+'\n'+
    L('મુસાફર','Passenger')+': '+tk.passenger_name+'\n'+L('કુલ','Total')+': '+money(tk.amount);
}
function statusText(tk){
  if(tk.status==='confirmed')return tk.demo?L('બુકિંગ થઈ ગયું (ડેમો)','Booked (demo)'):L('બુકિંગ કન્ફર્મ','Booking confirmed');
  if(tk.status==='cancelled')return L('રદ થયેલી','Cancelled');
  if(tk.status==='payment_submitted')return L('ચુકવણી ચકાસણી બાકી','Payment being checked');
  if(tk.status==='pending')return L('ચુકવણી બાકી','Payment not done');
  return L('સમય પૂરો થયો','Expired');
}
function ticketCard(tk,inList,canCancel){
  var ok=tk.status==='confirmed';
  var refund=tk.status==='cancelled'&&tk.refund_amount?'<p class="meta">'+L('રિફંડ ','Refund ')+money(tk.refund_amount)+' · '+
    (tk.refund_status==='paid'?L('પરત ચૂકવાઈ ગયું','paid back'):L('થોડા દિવસમાં તમારા UPI ખાતામાં પરત આવશે','will be sent back to your UPI account in a few days'))+'</p>':'';
  var btns=ok?'<button class="pick" data-act="share" data-id="'+esc(tk.id)+'">'+L('શેર કરો','Share')+'</button>'+
    '<button class="pick" data-act="print">'+L('પ્રિન્ટ','Print')+'</button>':'';
  if(canCancel)btns+='<button class="pick danger" data-act="cancelmine" data-id="'+esc(tk.id)+'">'+L('રદ કરો','Cancel')+
    (tk.refund_if_cancelled!=null?' ('+L('પરત ','refund ')+money(tk.refund_if_cancelled)+')':'')+'</button>';
  if(!inList)btns+='<button class="pick" data-act="again">'+L('નવી બુકિંગ','New booking')+'</button>';
  return '<article class="ticket'+(ok?'':' off')+'"><div class="tmain"><span class="ok'+(ok?'':' no')+'">'+esc(statusText(tk))+'</span>'+
  '<h2>'+esc(tkRoute(tk))+'</h2><dl class="kv">'+
  '<dt>'+L('તારીખ','Date')+'</dt><dd>'+esc(fmtDate(ymd(tk.departs_at)))+'</dd>'+
  '<dt>'+L('સમય','Time')+'</dt><dd>'+fmtTime(tk.departs_at)+' → '+fmtTime(tk.arrives_at)+'</dd>'+
  '<dt>'+L('બસ','Bus')+'</dt><dd>'+esc(L(tk.operator_gu,tk.operator_en))+', '+esc(typeName(tk.bus_type))+'</dd>'+
  '<dt>'+L('મુસાફર','Passenger')+'</dt><dd>'+esc(tk.passenger_name)+'</dd>'+
  '<dt>'+L('સીટ','Seats')+'</dt><dd>'+esc(tk.seat_nos.join(', '))+'</dd>'+
  '<dt>'+L('ચડવાનું','Boarding')+'</dt><dd>'+esc(L(tk.board_gu||'–',tk.board_en||'–'))+'</dd>'+
  '<dt>'+L('ઉતરવાનું','Dropping')+'</dt><dd>'+esc(L(tk.drop_gu||'–',tk.drop_en||'–'))+'</dd></dl>'+refund+
  (tk.demo?'<p class="meta">'+L('આ ડેમો બુકિંગ છે. કોઈ ચુકવણી કે સાચી ટિકિટ બની નથી.','This is a demo booking. No payment was taken and no real ticket was issued.')+'</p>':
   ok?'<p class="meta">'+L('બસમાં ચડતી વખતે આ ટિકિટ નંબર બતાવો. આ ટિકિટ "મારી ટિકિટ" માં સચવાયેલી છે.','Show this ticket number when you board. It is saved under "My tickets".')+'</p>':'')+
  (btns?'<div class="row">'+btns+'</div>':'')+'</div>'+
  '<div class="tstub"><small class="meta">'+L('ટિકિટ નં.','Ticket no.')+'</small><b>'+esc(tk.pnr||'–')+'</b><small class="meta">'+L('કુલ','Total')+'</small><b>'+money(tk.amount)+'</b></div></article>';
}
function doneView(){
  if(!S.ticket){S.view='results';return results()}
  return ticketCard(S.ticket,false);
}
function supportLine(){
  if(S.cust)return '<p class="note">'+L('ટિકિટ રદ કરવા તેની નીચે "રદ કરો" દબાવો. ','To cancel, press "Cancel" under the ticket. ')+
    L('રિફંડ: 24 કલાકથી વધુ પહેલાં 90%, 12-24 કલાક 70%, 4-12 કલાક 50%, 4 કલાકથી ઓછા 0%. PhonePe થી ચૂકવેલી રકમ આપમેળે પરત જાય છે.','Refund: more than 24h before 90%, 12-24h 70%, 4-12h 50%, under 4h 0%. Money paid through PhonePe goes back automatically.')+'</p>';
  return '<p class="note">'+L('ટિકિટ રદ કરવા','To cancel a ticket')+(SUPPORT?L(' હેલો બસને ',', call Hello Bus on ')+'<a href="tel:'+esc(SUPPORT)+'">'+esc(SUPPORT)+'</a>'+L(' પર ફોન કરો.','.'):L(' હેલો બસ અથવા બસ ઓપરેટરનો સંપર્ક કરો.',', contact Hello Bus or the bus operator.'))+
  ' '+L('રિફંડ: 24 કલાકથી વધુ પહેલાં 90%, 12-24 કલાક 70%, 4-12 કલાક 50%, 4 કલાકથી ઓછા 0%.','Refund: more than 24h before 90%, 12-24h 70%, 4-12h 50%, under 4h 0%.')+'</p>';
}
function viaWA(){return S.cfg.channel==='whatsapp'}
function otpBox(title,why){
  var o=S.otp;
  var body=!o.sent?
    '<div class="field"><label for="ophone">'+L('મોબાઇલ નંબર','Mobile number')+'</label><input id="ophone" data-bind="ophone" inputmode="numeric" maxlength="10" autocomplete="tel" value="'+esc(o.phone)+'"></div>'+
    '<button class="go" data-act="otpsend" type="button"'+(o.busy?' disabled':'')+'>'+(o.busy?L('રાહ જુઓ…','Please wait…'):L('કોડ મોકલો','Send code'))+'</button>':
    '<p class="meta">'+(viaWA()?L('6 અંકનો કોડ '+esc(o.phone)+' ના WhatsApp પર મોકલ્યો છે.','A 6-digit code was sent on WhatsApp to '+esc(o.phone)+'.'):L('6 અંકનો કોડ '+esc(o.phone)+' પર SMS થી મોકલ્યો છે.','A 6-digit code was sent by SMS to '+esc(o.phone)+'.'))+'</p>'+
    (o.dev?'<p class="meta">'+L('ટેસ્ટ માટેનો કોડ: ','Test code: ')+'<b>'+esc(o.dev)+'</b></p>':'')+
    '<div class="field"><label for="ocode">'+L('કોડ','Code')+'</label><input id="ocode" data-bind="ocode" inputmode="numeric" maxlength="6" autocomplete="one-time-code" value="'+esc(o.code)+'"></div>'+
    '<div class="row"><button class="go" data-act="otpverify" type="button"'+(o.busy?' disabled':'')+'>'+(o.busy?L('રાહ જુઓ…','Please wait…'):L('ચકાસો','Verify'))+'</button>'+
    '<button class="pick" data-act="otpagain" type="button">'+L('નંબર બદલો / ફરી મોકલો','Change number / resend')+'</button></div>';
  return '<div class="otp"><h3>'+title+'</h3>'+(why?'<p class="note">'+why+'</p>':'')+'<form class="form" onsubmit="return false">'+body+'</form>'+
    (o.err?'<p class="err" role="alert">'+esc(o.err)+'</p>':'')+'</div>';
}
function otpErr(e){
  return e.status===429?L('ઘણા કોડ મોકલ્યા. થોડી વાર પછી ફરી પ્રયાસ કરો.','Too many codes sent. Please try again a little later.'):
    e.status===400?L('કોડ ખોટો છે કે તેનો સમય પૂરો થયો.','The code is wrong or has expired.'):
    e.status===502?L('કોડ મોકલી શકાયો નહીં. ફરી પ્રયાસ કરો.','Could not send the code. Please try again.'):netErr(e);
}
function otpSend(){
  var o=S.otp;
  if(!/^[6-9]\d{9}$/.test(o.phone)){o.err=L('10 અંકનો સાચો મોબાઇલ નંબર લખો.','Enter a valid 10-digit mobile number.');render();return}
  o.busy=true;o.err='';render();
  jpost('/auth/otp/send',{phone:o.phone}).then(function(r){o.busy=false;o.sent=true;o.code='';o.dev=r.dev_code||'';render();
    var c=document.getElementById('ocode');if(c)c.focus()})
  .catch(function(e){o.busy=false;o.err=otpErr(e);render()});
}
function otpVerify(){
  var o=S.otp;
  if(!/^\d{6}$/.test(o.code)){o.err=L('6 અંકનો કોડ લખો.','Enter the 6-digit code.');render();return}
  o.busy=true;o.err='';render();
  jpost('/auth/otp/verify',{phone:o.phone,code:o.code}).then(function(r){
    S.cust={token:r.token,phone:r.phone};lsPut('hb_cust',S.cust);
    S.otp={phone:'',code:'',sent:false,busy:false,err:'',dev:''};
    if(S.needOtp){S.needOtp=false;book()}else{S.mineErr='';loadMine()}
  }).catch(function(e){o.busy=false;o.err=otpErr(e);render()});
}
function cancelMine(id){
  var tk=S.mine.filter(function(x){return x.id===id})[0];if(!tk)return;
  var r=tk.refund_if_cancelled||0;
  if(!window.confirm(L('ટિકિટ '+tk.pnr+' રદ કરવી છે?\nપરત મળશે: '+money(r)+' (ભાડું '+money(tk.amount)+')\nરદ કર્યા પછી પાછી ચાલુ નહીં થાય.',
     'Cancel ticket '+tk.pnr+'?\nRefund: '+money(r)+' (fare '+money(tk.amount)+')\nThis cannot be undone.')))return;
  S.mineBusy=true;render();
  jpost('/me/bookings/'+id+'/cancel').then(function(res){
    S.mineErr='';
    alert(L('ટિકિટ રદ થઈ. ','Ticket cancelled. ')+(res.refund_amount?L('પરત મળશે: ','Refund: ')+money(res.refund_amount)+
      (res.refund_status==='paid'?L(' (PhonePe દ્વારા પરત મોકલ્યું)',' (sent back through PhonePe)'):L(' (થોડા દિવસમાં)',' (within a few days)')):L('આ સમયે કોઈ રિફંડ નથી.','No refund at this time.')));
    return loadMine();
  }).catch(function(e){
    S.mineBusy=false;
    if(e.status===401){custOut();S.mineErr=L('ફરી મોબાઇલ નંબર ચકાસો.','Please verify your mobile number again.')}
    else S.mineErr=e.status===409?L('આ ટિકિટ હવે રદ થઈ શકે નહીં (બસ ઉપડી ગઈ કે પહેલેથી રદ છે).','This ticket can no longer be cancelled (the bus has left or it is already cancelled).'):netErr(e);
    render();
  });
}
function mineView(){
  var form='<section class="panel"><h2>'+L('ટિકિટ શોધો','Find a ticket')+'</h2><form class="form lookup" onsubmit="return false">'+
    '<div class="field"><label for="lpnr">'+L('ટિકિટ નંબર','Ticket number')+'</label><input id="lpnr" data-bind="lpnr" placeholder="HB100001" autocapitalize="characters" value="'+esc(S.lk.pnr)+'"></div>'+
    '<div class="field"><label for="lphone">'+L('મોબાઇલ નંબર','Mobile number')+'</label><input id="lphone" data-bind="lphone" inputmode="numeric" maxlength="10" value="'+esc(S.lk.phone)+'"></div>'+
    '<button class="go" data-act="lookup" type="button">'+L('શોધો','Find')+'</button></form>'+
    (S.mineErr?'<p class="err" role="alert">'+esc(S.mineErr)+'</p>':'')+supportLine()+'</section>';
  form=(S.cust?'<section class="panel"><div class="row spread"><span>'+L('લૉગિન: ','Signed in: ')+'<b>'+esc(S.cust.phone)+'</b>'+
      L(' · આ નંબરની બધી ટિકિટ નીચે છે. અહીંથી જ રદ કરી શકો.',' · All tickets on this number are below. You can cancel them here.')+'</span>'+
      '<button class="pick" data-act="custout">'+L('લૉગઆઉટ','Sign out')+'</button></div></section>':
    '<section class="panel">'+otpBox(L('મોબાઇલ નંબરથી લૉગિન','Sign in with your mobile'),L((viaWA()?'WhatsApp':'SMS')+' કોડથી ચકાસો અને આ નંબરની બધી ટિકિટ જુઓ, તેમજ જાતે રદ કરો.','Verify with a '+(viaWA()?'WhatsApp':'SMS')+' code to see every ticket on this number and cancel tickets yourself.'))+'</section>')+form;
  if(S.mineBusy&&!S.mine.length)return form+'<p class="status" role="status">'+L('લોડ થઈ રહ્યું છે…','Loading…')+'</p>';
  if(!S.mine.length)return form+'<p class="meta">'+L('આ ફોન પર હજી કોઈ બુકિંગ નથી.','No bookings on this phone yet.')+'</p>';
  return form+'<div class="list">'+S.mine.map(function(tk){
    if(tk.status==='confirmed'||tk.status==='cancelled')return ticketCard(tk,true,tk.mine&&tk.status==='confirmed'&&new Date(tk.departs_at)>new Date());
    var act=tk.status==='pending'?'<button class="pick" data-act="resume" data-id="'+esc(tk.id)+'">'+L('ચુકવણી પૂરી કરો','Finish payment')+'</button>':
      tk.status==='payment_submitted'?'<button class="pick" data-act="waitfor" data-id="'+esc(tk.id)+'">'+L('સ્થિતિ જુઓ','See status')+'</button>':
      '<button class="pick" data-act="forget" data-id="'+esc(tk.id)+'">'+L('યાદીમાંથી કાઢો','Remove')+'</button>';
    var note=tk.status==='expired'?'<p class="meta">'+L('સીટનો સમય પૂરો થયો. રકમ કપાઈ ગઈ હોય તો હેલો બસનો સંપર્ક કરો.','The seat hold ran out. If money was deducted, please contact Hello Bus.')+'</p>':'';
    return '<article class="bus"><div class="bus-head"><div><h3>'+esc(tkRoute(tk))+'</h3><p class="meta">'+esc(fmtDate(ymd(tk.departs_at)))+' · '+fmtTime(tk.departs_at)+' · '+esc(tk.seat_nos.join(', '))+'</p></div>'+
    '<div class="fare"><b>'+money(tk.amount)+'</b><small>'+esc(statusText(tk))+'</small></div></div>'+note+'<div class="bus-foot"><span></span>'+act+'</div></article>';
  }).join('')+'</div>';
}
function loadMine(){
  var ids=saved();S.mineBusy=true;render();
  var mine=S.cust?api('/me/bookings',{headers:custHdr()}).catch(function(e){if(e.status===401)custOut();return []}):Promise.resolve([]);
  return Promise.all([mine].concat(ids.map(function(x){
    return api('/bookings/'+x.id+'/status').catch(function(e){if(e.status===404)forgetBooking(x.id);return null});
  }))).then(function(r){
    var own=r[0].map(function(tk){tk.mine=true;return tk}),seen={};
    own.forEach(function(tk){seen[tk.id]=1});
    S.mine=own.concat(r.slice(1).filter(function(tk){return tk&&!seen[tk.id]}));
    S.mine.sort(function(a,b){return new Date(b.created_at||0)-new Date(a.created_at||0)});
    S.mineBusy=false;if(S.view==='mine')render();return S.mine;
  });
}
function lookup(){
  var pnr=S.lk.pnr.trim().toUpperCase(),ph=S.lk.phone;
  if(!/^HB\d+$/.test(pnr)||!/^[6-9]\d{9}$/.test(ph)){S.mineErr=L('સાચો ટિકિટ નંબર (HB…) અને 10 અંકનો મોબાઇલ નંબર લખો.','Enter the ticket number (HB…) and the 10-digit mobile number.');render();return}
  S.mineErr='';S.mineBusy=true;render();
  api('/tickets/'+encodeURIComponent(pnr)+'?phone='+ph).then(function(tk){
    saveBooking(tk.id);S.lk={pnr:'',phone:''};return loadMine();
  }).catch(function(e){S.mineBusy=false;S.mineErr=e.status===404?L('આ નંબર અને મોબાઇલની કોઈ ટિકિટ મળી નથી.','No ticket found for that number and mobile.'):netErr(e);render()});
}
function resume(id){
  var tk=S.mine.filter(function(x){return x.id===id})[0];if(!tk)return;
  api('/bookings/'+id+'/pay-info').then(function(p){
    resetPick();S.bookingId=id;S.pay=p;S.picked=tk.seat_nos.slice();S.payRoute=tkRoute(tk);S.view='pay';S.scroll=true;render();
  }).catch(function(e){S.mineErr=e.status===409?L('સીટનો સમય પૂરો થયો. ફરી બુક કરો.','The seat hold ran out. Please book again.'):netErr(e);loadMine()});
}
function shareTicket(id){
  var tk=(S.ticket&&S.ticket.id===id)?S.ticket:S.mine.filter(function(x){return x.id===id})[0];if(!tk)return;
  var text=tkText(tk);
  if(navigator.share){navigator.share({title:L('હેલો બસ ટિકિટ','Hello Bus ticket'),text:text}).catch(function(){});return}
  if(navigator.clipboard){navigator.clipboard.writeText(text).then(function(){alert(L('ટિકિટની વિગત કૉપિ થઈ ગઈ. WhatsApp માં પેસ્ટ કરો.','Ticket details copied. Paste them in WhatsApp.'))}).catch(function(){});return}
  window.prompt(L('ટિકિટની વિગત','Ticket details'),text);
}
var pollTimer=null;
function stopPoll(){if(pollTimer){clearTimeout(pollTimer);pollTimer=null}}
// Every 8 seconds for the first 5 minutes, then every 30 seconds.
function pollLater(){S.pollN++;pollTimer=setTimeout(checkStatus,S.gw&&S.pollN<15?4000:S.pollN<40?8000:30000)}
function payView(){
  if(!S.pay){S.view='results';return results()}
  var p=S.pay;
  var head='<div class="rh"><h2>'+L('ચુકવણી કરો','Pay for your ticket')+'</h2><span>'+esc(S.payRoute||routeText())+' · '+esc(S.picked.join(', '))+'</span></div>';
  var online=p.gateway==='phonepe'?'<section class="panel"><h3>'+L('ઓનલાઇન ચૂકવો','Pay online')+'</h3>'+
    '<div class="sum"><div class="tot"><span>'+L('કુલ રકમ','Amount')+'</span><span>'+money(p.amount)+'</span></div></div>'+
    '<button class="book" data-act="phonepe"'+(S.busy?' disabled':'')+'>'+(S.busy?L('રાહ જુઓ…','Please wait…'):L('PhonePe થી ચૂકવો','Pay with PhonePe'))+'</button>'+
    '<p class="note">'+L('UPI (GPay, PhonePe, Paytm), ડેબિટ/ક્રેડિટ કાર્ડ કે નેટબેન્કિંગથી ચૂકવી શકો. ચુકવણી થતાં જ ટિકિટ કન્ફર્મ થશે અને '+(viaWA()?'WhatsApp પર':'SMS થી')+' આવશે.','Pay by UPI (GPay, PhonePe, Paytm), debit/credit card or net banking. The ticket is confirmed as soon as you pay, and it is sent to you on '+(viaWA()?'WhatsApp':'SMS')+'.')+'</p>'+
    '<p class="note">'+L('તમારી સીટ ','Your seats are held until ')+fmtTime(p.hold_until)+L(' સુધી રોકેલી છે.','.')+'</p>'+
    (S.payErr&&!p.upi_link?'<p class="err" role="alert">'+esc(S.payErr)+'</p>':'')+'</section>':'';
  if(!p.upi_link)return head+'<div class="cols">'+online+'</div>';
  return head+(online?'<div class="cols">'+online+'</div><p class="meta">'+L('અથવા UPI ID પર સીધા ચૂકવો:','Or pay the UPI ID directly:')+'</p>':'')+
  '<div class="cols"><section class="panel"><h3>'+L('પગલું 1: UPI એપથી ચૂકવો','Step 1: Pay with a UPI app')+'</h3>'+
  '<div class="sum"><div class="tot"><span>'+L('કુલ રકમ','Amount')+'</span><span>'+money(p.amount)+'</span></div>'+
  '<div><span>UPI ID</span><span>'+esc(p.upi_id)+'</span></div>'+
  '<div><span>'+L('નોંધ','Note')+'</span><span>'+esc(p.reference)+'</span></div></div>'+
  '<a class="book paylink" href="'+esc(p.upi_link)+'">'+L('GPay / PhonePe થી ચૂકવો','Pay with GPay / PhonePe')+'</a>'+
  '<p class="note">'+L('મોબાઇલ પર બટન દબાવતા UPI એપ ખુલશે. કમ્પ્યુટર પર ઉપરના UPI ID પર ફોનથી ચૂકવો.','On a phone the button opens your UPI app. On a computer, pay the UPI ID above from your phone.')+'</p>'+
  '<p class="note">'+L('તમારી સીટ ','Your seats are held until ')+fmtTime(p.hold_until)+L(' સુધી રોકેલી છે.','.')+'</p></section>'+
  '<section class="panel"><h3>'+L('પગલું 2: UTR નંબર લખો','Step 2: Enter the UTR number')+'</h3>'+
  '<div class="field"><label for="utr">'+L('UPI રેફરન્સ નંબર (UTR), 12 અંક','UPI reference number (UTR), 12 digits')+'</label><input id="utr" data-bind="utr" inputmode="numeric" maxlength="12" value="'+esc(S.utr)+'"></div>'+
  '<p class="note">'+L('ચુકવણી પછી GPay કે PhonePe ના ઇતિહાસમાં આ નંબર દેખાય છે.','After paying, this number appears in your GPay or PhonePe payment details.')+'</p>'+
  (S.payErr?'<p class="err" role="alert">'+esc(S.payErr)+'</p>':'')+
  '<button class="book" data-act="submitutr"'+(S.busy?' disabled':'')+'>'+(S.busy?L('રાહ જુઓ…','Please wait…'):L('ચુકવણી કરી દીધી','I have paid'))+'</button></section></div>';
}
function waitView(){
  if(S.gw)return '<section class="panel" style="max-width:560px"><h2>'+L('ચુકવણી તપાસી રહ્યા છીએ','Checking your payment')+'</h2>'+
    '<p>'+L('PhonePe પાસેથી ચુકવણીની સ્થિતિ મેળવી રહ્યા છીએ. આ પેજ બંધ ન કરો.','Getting the payment status from PhonePe. Please keep this page open.')+'</p>'+
    '<p class="status" role="status">'+L('રાહ જુઓ…','Please wait…')+'</p>'+
    '<button class="pick" data-act="checkstatus" style="justify-self:start">'+L('સ્થિતિ તપાસો','Check status')+'</button></section>';
  return '<section class="panel" style="max-width:560px"><h2>'+L('ચુકવણી ચકાસણી ચાલુ છે','We are checking your payment')+'</h2>'+
  '<p>'+L('ચકાસણીમાં થોડી મિનિટ લાગી શકે. ટિકિટ કન્ફર્મ થતા અહીં જ દેખાશે. પેજ બંધ થઈ જાય તો પણ ચિંતા નહીં: ફરી ખોલીને "મારી ટિકિટ" જુઓ.','This can take a few minutes. Your ticket will appear here once it is confirmed. If you close the page, open it again and look under "My tickets".')+'</p>'+
  '<p class="status" role="status">'+L('સ્થિતિ: ચકાસણી બાકી','Status: waiting for verification')+'</p>'+
  '<button class="pick" data-act="checkstatus" style="justify-self:start">'+L('સ્થિતિ તપાસો','Check status')+'</button></section>';
}
function checkStatus(){
  stopPoll();
  if(!S.bookingId||S.view!=='wait')return;
  var id=S.bookingId,gw=S.gw;
  (gw?jpost('/bookings/'+id+'/phonepe/check'):Promise.resolve(null)).then(function(c){
    return api('/bookings/'+id+'/status').then(function(b){b.payment_pending=c?c.payment_pending:true;return b});
  }).then(function(b){
    if(S.view!=='wait'||S.bookingId!==id)return;
    if(b.status==='confirmed'){S.gw=false;S.ticket=b;S.view='done';S.scroll=true;render()}
    else if(gw&&b.status==='pending'&&!b.payment_pending){
      resetPick();S.view='mine';S.mineErr=L('ચુકવણી પૂરી થઈ નહીં. "ચુકવણી પૂરી કરો" દબાવીને ફરી પ્રયાસ કરો.','The payment did not go through. Press "Finish payment" to try again.');S.scroll=true;loadMine();
    }
    else if(b.status==='expired'||b.status==='cancelled'){resetPick();S.view='results';S.loading=false;S.err=L('ચુકવણી ચકાસાઈ નહીં કે સમય પૂરો થયો. રકમ કપાઈ ગઈ હોય તો હેલો બસનો સંપર્ક કરો.','We could not verify the payment, or the hold expired. If money was deducted, please contact Hello Bus.');render()}
    else{pollLater()}
  }).catch(pollLater);
}
function payPhonePe(){
  S.busy=true;S.payErr='';render();
  jpost('/bookings/'+S.bookingId+'/phonepe/start').then(function(r){
    window.location.href=r.redirect_url;
  }).catch(function(e){
    S.busy=false;
    S.payErr=e.status===409?L('સીટનો સમય પૂરો થયો કે બસનું બુકિંગ બંધ થયું. ફરી બુક કરો.','The seat hold ran out or this bus stopped taking bookings. Please book again.'):
      e.status===502||e.status===503?L('PhonePe સાથે જોડાણ થયું નહીં. થોડી વાર પછી ફરી પ્રયાસ કરો.','Could not reach PhonePe. Please try again in a moment.'):netErr(e);
    render();
  });
}
// Back from the PhonePe page: index.html?paid=<booking id>
function paidReturn(){
  var m=/[?&]paid=([0-9a-fA-F-]{36})/.exec(location.search);if(!m)return false;
  try{history.replaceState(null,'',location.pathname)}catch(e){}
  saveBooking(m[1]);resetPick();S.bookingId=m[1];S.gw=true;S.view='wait';S.pollN=0;render();checkStatus();
  return true;
}
function submitUtr(){
  if(!/^\d{12}$/.test(S.utr)){S.payErr=L('12 અંકનો UTR નંબર લખો.','Enter the 12-digit UTR number.');render();return}
  S.busy=true;S.payErr='';render();
  api('/bookings/'+S.bookingId+'/submit-utr',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({utr:S.utr})}).then(function(){
    S.busy=false;S.view='wait';S.scroll=true;S.pollN=0;render();pollTimer=setTimeout(checkStatus,6000);
  }).catch(function(e){
    S.busy=false;
    S.payErr=e.status===409?L('આ UTR પહેલેથી વપરાયેલો છે કે સીટનો સમય પૂરો થયો.','This UTR was already used, or the seat hold expired.'):
      e.status===429?L('તમારી ઘણી ચુકવણી ચકાસણી માટે બાકી છે. થોડી રાહ જુઓ.','You have too many payments waiting. Please wait.'):netErr(e);
    if(e.status===409){S.utr=''}
    render();
  });
}
function render(){
  var v=S.view==='seats'?seatsView():S.view==='pay'?payView():S.view==='wait'?waitView():S.view==='done'?doneView():S.view==='mine'?mineView():results();
  app.innerHTML=header()+(S.view==='mine'?'':searchBox())+'<div id="view">'+v+'</div>';
  document.documentElement.lang=S.lang==='gu'?'gu':'en';
  if(S.scroll){S.scroll=false;try{document.getElementById('view').scrollIntoView({block:'start'})}catch(e){}}
}

function search(){
  var my=++token;S.loading=true;S.err='';S.view='results';resetPick();
  if(S.mode==='village'){
    if(!S.vf||!S.vt){S.loading=false;S.trips=[];S.err=L('ક્યાંથી અને ક્યાં સુધી બંને સૂચનોમાંથી પસંદ કરો.','Pick both places from the suggestions.');render();return}
    render();
    api('/search/stops?from_place='+S.vf.id+'&to_place='+S.vt.id+'&on='+S.date).then(function(r){
      if(my!==token)return;
      S.trips=r.map(function(x){x.departs_at=x.boards_at;x.base_fare=x.fare;return x});S.loading=false;render();
    }).catch(function(e){if(my!==token)return;S.trips=[];S.loading=false;S.err=netErr(e);render()});
    return;
  }
  render();
  api('/search?from_city='+encodeURIComponent(fromSlug())+'&to_city='+encodeURIComponent(toSlug())+'&on='+S.date).then(function(r){
    if(my!==token)return;S.trips=r;S.loading=false;render();
  }).catch(function(e){
    if(my!==token)return;S.trips=[];S.loading=false;S.err=netErr(e);render();
  });
}
function loadSeats(id){
  return api('/trips/'+id+'/seats').then(function(r){
    S.seatList=r.seats;S.points=r.points;
    var bp=boardPts(),dp=dropPts();
    if(!bp.some(function(p){return p.id===+S.boardId}))S.boardId=bp.length?bp[0].id:0;
    if(!dp.some(function(p){return p.id===+S.dropId}))S.dropId=dp.length?dp[0].id:0;
  });
}
function pick(id){
  var tr=S.trips.filter(function(x){return x.trip_id===id})[0];if(!tr)return;
  S.trip=tr;S.view='seats';S.picked=[];S.formErr='';S.seatList=[];S.busy=true;S.scroll=true;render();
  loadSeats(id).then(function(){S.busy=false;render()}).catch(function(e){S.busy=false;S.view='results';S.err=netErr(e);render()});
}
function book(){
  var ph=S.phone;
  if(!S.picked.length)S.formErr=L('ઓછામાં ઓછી એક સીટ પસંદ કરો.','Select at least one seat.');
  else if(S.name.trim().length<2)S.formErr=L('મુસાફરનું નામ લખો.','Enter the passenger name.');
  else if(!/^[6-9]\d{9}$/.test(ph))S.formErr=L('10 અંકનો સાચો મોબાઇલ નંબર લખો.','Enter a valid 10-digit mobile number.');
  else if(S.mode!=='village'&&(!S.boardId||!S.dropId))S.formErr=L('ચડવાનું અને ઉતરવાનું સ્થળ પસંદ કરો.','Choose boarding and dropping points.');
  else S.formErr='';
  if(S.formErr){render();return}
  if(S.cfg.otp_required&&!(S.cust&&S.cust.phone===ph)){
    if(!S.needOtp||S.otp.phone!==ph)S.otp={phone:ph,code:'',sent:false,busy:false,err:'',dev:''};
    S.needOtp=true;render();if(!S.otp.sent)otpSend();return;
  }
  S.needOtp=false;S.busy=true;render();
  var post=jpost;
  post('/bookings/lock',{trip_id:S.trip.trip_id,seat_nos:S.picked,passenger_name:S.name.trim(),passenger_phone:ph,board_point_id:S.mode==='village'?null:+S.boardId,drop_point_id:S.mode==='village'?null:+S.dropId,from_place_id:S.mode==='village'?S.vf.id:null,to_place_id:S.mode==='village'?S.vt.id:null})
  .then(function(lk){
    S.bookingId=lk.booking_id;saveBooking(lk.booking_id);S.payRoute=routeText();
    if(window.HELLOBUS_DEMO){
      // Testing only: the server must run with DEMO_MODE=1.
      return post('/bookings/'+lk.booking_id+'/demo-confirm').then(function(){return api('/bookings/'+lk.booking_id+'/status')}).then(function(tk){
        tk.demo=true;S.ticket=tk;S.view='done';S.busy=false;S.scroll=true;render();
      });
    }
    return api('/bookings/'+lk.booking_id+'/pay-info').then(function(p){
      S.pay=p;S.utr='';S.payErr='';S.view='pay';S.busy=false;S.scroll=true;render();
    });
  }).catch(function(e){
    S.busy=false;
    if(e.status===409){
      S.formErr=L('આ સીટ હમણાં જ બુક થઈ ગઈ, અથવા આ બસનું બુકિંગ બંધ થયું. ફરી પસંદ કરો.','Those seats were just taken, or this bus stopped taking bookings. Please choose again.');S.picked=[];
      loadSeats(S.trip.trip_id).then(render).catch(render);
    }else if(e.status===401){custOut();S.needOtp=true;S.otp={phone:ph,code:'',sent:false,busy:false,err:'',dev:''}}
    else if(e.status===429){S.formErr=L('આ મોબાઇલ નંબર પર ઘણી સીટ રોકેલી છે. થોડી મિનિટ પછી ફરી પ્રયાસ કરો.','Too many seat holds on this mobile number. Try again in a few minutes.')}
    else{S.formErr=netErr(e)}
    render();
  });
}

var sugTimer={};
function suggest(k,v){
  S.vq[k]=v;if(k==='f')S.vf=null;else S.vt=null;
  clearTimeout(sugTimer[k]);
  if(v.trim().length<2){S.vs[k]=[];renderSugs(k);return}
  sugTimer[k]=setTimeout(function(){
    api('/places/suggest?q='+encodeURIComponent(v.trim())).then(function(r){if(S.vq[k]===v){S.vs[k]=r;renderSugs(k)}}).catch(function(){});
  },250);
}
function renderSugs(k){
  // Redraw only the suggestion list so the text box keeps focus while typing.
  var inp=document.getElementById('v'+k);if(!inp)return;
  var box=inp.parentNode.querySelector('.sugs');if(box)box.remove();
  var list=S.vs[k]||[];if(!list.length)return;
  var d=document.createElement('div');d.className='sugs';
  d.innerHTML=list.map(function(p){return '<button type="button" class="sug" data-act="vpick" data-k="'+k+'" data-id="'+p.id+'">'+esc(pn(p))+' <small>'+esc(S.lang==='gu'?(p.taluka_gu+', '+p.district_gu):'')+'</small></button>'}).join('');
  inp.parentNode.appendChild(d);
}
app.addEventListener('click',function(e){
  var t=e.target.closest('[data-act]');if(!t||t.disabled)return;
  var a=t.dataset.act;
  if(a==='lang'){S.lang=t.dataset.v;lsPut('hb_lang',S.lang);render();return}
  if(a==='mine'){token++;resetPick();S.view='mine';S.mineErr='';S.scroll=true;loadMine();return}
  if(a==='lookup'){lookup();return}
  if(a==='resume'){resume(t.dataset.id);return}
  if(a==='waitfor'){resetPick();S.bookingId=t.dataset.id;S.view='wait';S.pollN=0;S.scroll=true;render();checkStatus();return}
  if(a==='forget'){forgetBooking(t.dataset.id);S.mine=S.mine.filter(function(x){return x.id!==t.dataset.id});render();return}
  if(a==='share'){shareTicket(t.dataset.id);return}
  if(a==='print'){window.print();return}
  if(a==='mode'){S.mode=t.dataset.v;S.view='results';resetPick();S.trips=[];S.err='';S.loading=false;if(S.mode==='city')search();else render();return}
  if(a==='vpick'){var k=t.dataset.k,p=S.vs[k].filter(function(x){return x.id===+t.dataset.id})[0];if(p){if(k==='f')S.vf=p;else S.vt=p;S.vs[k]=[]}render();return}
  if(a==='swap'){S.dir=S.dir==='out'?'back':'out';search();return}
  if(a==='chip'){S.date=addDays(+t.dataset.n);search();return}
  if(a==='search'){S.scroll=true;search();return}
  if(a==='pick'){pick(+t.dataset.id);return}
  if(a==='back'||a==='again'){S.view='results';resetPick();S.scroll=true;search();return}
  if(a==='book'){book();return}
  if(a==='submitutr'){submitUtr();return}
  if(a==='phonepe'){payPhonePe();return}
  if(a==='otpsend'){otpSend();return}
  if(a==='otpverify'){otpVerify();return}
  if(a==='otpagain'){S.otp.sent=false;S.otp.code='';S.otp.err='';S.otp.dev='';render();return}
  if(a==='custout'){custOut();S.mine=S.mine.filter(function(x){return !x.mine});loadMine();return}
  if(a==='cancelmine'){cancelMine(t.dataset.id);return}
  if(a==='checkstatus'){checkStatus();return}
  if(a==='ftype'){S.ftype=t.dataset.v}
  else if(a==='sort'){S.sort=t.dataset.v}
  else if(a==='seat'){
    var l=t.dataset.l,i=S.picked.indexOf(l);
    if(i>-1){S.picked.splice(i,1);S.formErr=''}
    else if(S.picked.length<6)S.picked.push(l);
    else S.formErr=L('એક વખતમાં વધુમાં વધુ 6 સીટ પસંદ કરી શકાય.','You can select up to 6 seats at a time.');
  }
  render();
});
app.addEventListener('change',function(e){
  var k=e.target.dataset.bind;if(!k)return;
  if(k==='city'){S.city=e.target.value;search()}
  else if(k==='date'){if(e.target.value){S.date=e.target.value;search()}}
  else if(k==='board'){S.boardId=+e.target.value}
  else if(k==='drop'){S.dropId=+e.target.value}
});
app.addEventListener('input',function(e){
  var k=e.target.dataset.bind;
  if(k==='vq'){suggest(e.target.dataset.k,e.target.value);return}
  if(k==='name')S.name=e.target.value;
  else if(k==='phone'){var v=e.target.value.replace(/\D/g,'').slice(0,10);if(v!==e.target.value)e.target.value=v;S.phone=v}
  else if(k==='utr'){var u=e.target.value.replace(/\D/g,'').slice(0,12);if(u!==e.target.value)e.target.value=u;S.utr=u}
  else if(k==='lpnr')S.lk.pnr=e.target.value;
  else if(k==='ophone'){var op=e.target.value.replace(/\D/g,'').slice(0,10);if(op!==e.target.value)e.target.value=op;S.otp.phone=op}
  else if(k==='ocode'){var oc=e.target.value.replace(/\D/g,'').slice(0,6);if(oc!==e.target.value)e.target.value=oc;S.otp.code=oc}
  else if(k==='lphone'){var lp=e.target.value.replace(/\D/g,'').slice(0,10);if(lp!==e.target.value)e.target.value=lp;S.lk.phone=lp}
});

render();
api('/config').then(function(c){S.cfg=c||{}}).catch(function(){});
var returned=paidReturn();
api('/cities').then(function(c){
  S.cities=c;
  if(!c.some(function(x){return x.slug===S.city&&x.slug!=='surat'})){var f=c.filter(function(x){return x.slug!=='surat'})[0];if(f)S.city=f.slug}
  if(returned){S.loading=false}else search();
  // A booking from the last 3 hours that is still waiting for payment or verification: open My tickets.
  if(saved().some(function(x){return Date.now()-x.at<3*3600*1000})){
    loadMine().then(function(l){
      if(!returned&&S.view==='results'&&l.some(function(tk){return tk.status==='pending'||tk.status==='payment_submitted'})){token++;S.view='mine';render()}
    });
  }
}).catch(function(e){S.loading=false;S.err=netErr(e);render()});
})();
