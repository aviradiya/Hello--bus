// Hello Bus customer site. Talks to the Hello Bus API (see config.js).
(function(){
var API=(window.HELLOBUS_API||'http://localhost:8000').replace(/\/$/,'');
var app=document.getElementById('app');
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function api(path,opt){
  opt=opt||{};opt.headers=Object.assign({},opt.headers||{});
  if(S.bookingToken)opt.headers['X-Booking-Token']=S.bookingToken;
  return fetch(API+path,opt).then(function(r){
    return r.json().catch(function(){return {}}).then(function(d){
      if(!r.ok){var e=new Error(typeof d.detail==='string'?d.detail:'error');e.status=r.status;throw e}
      return d;
    });
  });
}
var TYPE={ac_sleeper:['AC સ્લીપર','AC Sleeper'],nonac_sleeper:['નોન-AC સ્લીપર','Non-AC Sleeper'],ac_seater:['AC સીટર','AC Seater']};
function iso(d){var x=new Date(d);x.setMinutes(x.getMinutes()-x.getTimezoneOffset());return x.toISOString().slice(0,10)}
function addDays(n){var d=new Date();d.setDate(d.getDate()+n);return iso(d)}
var S={lang:'gu',dir:'out',city:'rajkot',date:addDays(1),cities:[],trips:[],loading:true,err:'',ftype:'all',sort:'time',
  view:'results',trip:null,seatList:[],points:[],picked:[],boardId:0,dropId:0,name:'',phone:'',formErr:'',ticket:null,busy:false,scroll:false,pay:null,utr:'',payErr:'',bookingId:'',bookingToken:'',mode:'city',vf:null,vt:null,vq:{f:'',t:''},vs:{f:[],t:[]}};
var token=0;
var BOOKING_SESSION_KEY='hello_bus_booking_v1';
function saveBookingSession(){
  if(!S.bookingId||!S.bookingToken)return;
  try{
    sessionStorage.setItem(BOOKING_SESSION_KEY,JSON.stringify({
      bookingId:S.bookingId,bookingToken:S.bookingToken,trip:S.trip,date:S.date,picked:S.picked,
      name:S.name,phone:S.phone,mode:S.mode,city:S.city,dir:S.dir,vf:S.vf,vt:S.vt,
      boardId:S.boardId,dropId:S.dropId,demo:!!window.HELLOBUS_DEMO
    }));
  }catch(e){}
}
function clearBookingSession(){try{sessionStorage.removeItem(BOOKING_SESSION_KEY)}catch(e){}}
function restoreBookingSession(){
  try{
    var raw=sessionStorage.getItem(BOOKING_SESSION_KEY);if(!raw)return false;
    var x=JSON.parse(raw);
    if(!x||typeof x.bookingId!=='string'||typeof x.bookingToken!=='string'||x.bookingToken.length<40||!x.trip)return false;
    S.bookingId=x.bookingId;S.bookingToken=x.bookingToken;S.trip=x.trip;S.date=x.date||S.date;
    S.picked=Array.isArray(x.picked)?x.picked:[];S.name=x.name||'';S.phone=x.phone||'';
    S.mode=x.mode==='village'?'village':'city';S.city=x.city||S.city;S.dir=x.dir==='back'?'back':'out';
    S.vf=x.vf||null;S.vt=x.vt||null;S.boardId=x.boardId||0;S.dropId=x.dropId||0;
    S.demo=!!x.demo;return true;
  }catch(e){clearBookingSession();return false}
}
function recoverBookingSession(){
  if(!S.bookingId||!S.bookingToken)return false;
  S.loading=true;S.err='';S.scroll=true;
  api('/bookings/'+S.bookingId+'/status').then(function(b){
    if(b.status==='confirmed'){
      S.ticket={pnr:b.pnr,amount:b.amount,seats:b.seat_nos,demo:!!S.demo};
      S.view='done';S.loading=false;render();
    }else if(b.status==='payment_submitted'){
      S.view='wait';S.loading=false;render();pollTimer=setTimeout(checkStatus,1000);
    }else if(b.status==='pending'){
      api('/bookings/'+S.bookingId+'/pay-info').then(function(p){
        S.pay=p;S.view='pay';S.loading=false;render();
      }).catch(function(){clearBookingSession();resetPick();S.view='results';S.loading=false;S.err=L('બુકિંગ ફરી મેળવી શકાયું નથી. કૃપા કરીને નવી બુકિંગ કરો.','Could not restore this booking. Please start a new booking.');render()});
    }else{
      clearBookingSession();resetPick();S.view='results';S.loading=false;
      S.err=L('આ બુકિંગની સમયમર્યાદા પૂરી થઈ ગઈ છે. નવી બુકિંગ કરો.','This booking has expired. Please start a new booking.');render();
    }
  }).catch(function(e){
    S.loading=false;S.view='results';
    if(e&&(e.status===401||e.status===403||e.status===404)){
      resetPick();
      S.err=L('બુકિંગ સત્ર અમાન્ય અથવા ઉપલબ્ધ નથી. કૃપા કરીને નવી બુકિંગ કરો.','This booking session is invalid or unavailable. Please start a new booking.');
    }else{
      S.err=L('બુકિંગ પાછું મેળવવા ઇન્ટરનેટ તપાસીને ફરી પેજ ખોલો.','Check your internet and reload to restore this booking.');
    }
    render();
  });
  return true;
}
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
function resetPick(){clearBookingSession();S.trip=null;S.seatList=[];S.points=[];S.picked=[];S.formErr='';S.ticket=null;S.busy=false;S.pay=null;S.utr='';S.payErr='';S.bookingId='';S.bookingToken='';stopPoll()}

function header(){
  return '<header class="top"><div class="brand">'+
  '<svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true"><rect width="40" height="40" rx="10" fill="var(--accent)"/><rect x="9" y="9" width="22" height="19" rx="4" fill="var(--accent-ink)"/><rect x="12" y="12" width="16" height="7" rx="2" fill="var(--accent)"/><circle cx="14" cy="23" r="1.8" fill="var(--accent)"/><circle cx="26" cy="23" r="1.8" fill="var(--accent)"/><rect x="11" y="29" width="5" height="4" rx="1.5" fill="var(--accent-ink)"/><rect x="24" y="29" width="5" height="4" rx="1.5" fill="var(--accent-ink)"/></svg>'+
  '<div><b>'+L('હેલો બસ','Hello Bus')+'</b><small>'+L('Hello Bus','હેલો બસ')+'</small></div></div>'+
  '<div class="lang" role="group" aria-label="Language"><button data-act="lang" data-v="gu" aria-pressed="'+(S.lang==='gu')+'">ગુજરાતી</button><button data-act="lang" data-v="en" aria-pressed="'+(S.lang==='en')+'">English</button></div></header>';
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
  '<button class="book" data-act="book"'+(S.busy?' disabled':'')+'>'+(S.busy?L('રાહ જુઓ…','Please wait…'):L('ટિકિટ બુક કરો','Book ticket'))+'</button></section></div>';
}
function doneView(){
  if(!S.ticket||!S.trip){S.view='results';return results()}
  var t=S.trip,bp=boardPts().filter(function(p){return p.id===+S.boardId})[0],dp=dropPts().filter(function(p){return p.id===+S.dropId})[0];
  var boarding=S.mode==='village'?pn(S.vf):(bp?ptName(bp):'');
  var dropping=S.mode==='village'?pn(S.vt):(dp?ptName(dp):'');
  return '<article class="ticket"><div class="tmain"><span class="ok">'+(S.ticket.demo?L('બુકિંગ થઈ ગયું (ડેમો)','Booked (demo)'):L('બુકિંગ કન્ફર્મ','Booking confirmed'))+'</span>'+
  '<h2>'+esc(routeText())+'</h2><dl class="kv">'+
  '<dt>'+L('તારીખ','Date')+'</dt><dd>'+esc(fmtDate(S.date))+'</dd>'+
  '<dt>'+L('સમય','Time')+'</dt><dd>'+fmtTime(t.departs_at)+' → '+fmtTime(t.arrives_at)+'</dd>'+
  '<dt>'+L('બસ','Bus')+'</dt><dd>'+esc(opName(t))+', '+esc(typeName(t.bus_type))+'</dd>'+
  '<dt>'+L('મુસાફર','Passenger')+'</dt><dd>'+esc(S.name)+' · '+esc(S.phone)+'</dd>'+
  '<dt>'+L('સીટ','Seats')+'</dt><dd>'+esc(S.ticket.seats.join(', '))+'</dd>'+
  '<dt>'+L('ચડવાનું','Boarding')+'</dt><dd>'+esc(boarding)+'</dd>'+
  '<dt>'+L('ઉતરવાનું','Dropping')+'</dt><dd>'+esc(dropping)+'</dd></dl>'+
  (S.ticket.demo?'<p class="meta">'+L('આ ડેમો બુકિંગ છે. કોઈ ચુકવણી કે સાચી ટિકિટ બની નથી.','This is a demo booking. No payment was taken and no real ticket was issued.')+'</p>':'<p class="meta">'+L('બસમાં ચડતી વખતે આ ટિકિટ નંબર બતાવો.','Show this ticket number when you board.')+'</p>')+
  '<button class="pick" data-act="again" style="justify-self:start">'+L('નવી બુકિંગ','New booking')+'</button></div>'+
  '<div class="tstub"><small class="meta">'+L('ટિકિટ નં.','Ticket no.')+'</small><b>'+esc(S.ticket.pnr)+'</b><small class="meta">'+L('કુલ','Total')+'</small><b>'+money(S.ticket.amount)+'</b></div></article>';
}
var pollTimer=null;
function stopPoll(){if(pollTimer){clearTimeout(pollTimer);pollTimer=null}}
function payView(){
  if(!S.pay){S.view='results';return results()}
  var p=S.pay;
  return '<div class="rh"><h2>'+L('ચુકવણી કરો','Pay for your ticket')+'</h2><span>'+esc(routeText())+' · '+esc(S.picked.join(', '))+'</span></div>'+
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
  return '<section class="panel" style="max-width:560px"><h2>'+L('ચુકવણી ચકાસણી ચાલુ છે','We are checking your payment')+'</h2>'+
  '<p>'+L('ચકાસણીમાં થોડી મિનિટ લાગી શકે. આ પેજ ખુલ્લું રાખો, ટિકિટ કન્ફર્મ થતા અહીં જ દેખાશે.','This can take a few minutes. Keep this page open. Your ticket will appear here once it is confirmed.')+'</p>'+
  '<p class="status" role="status">'+L('સ્થિતિ: ચકાસણી બાકી','Status: waiting for verification')+'</p>'+
  '<button class="pick" data-act="checkstatus" style="justify-self:start">'+L('સ્થિતિ તપાસો','Check status')+'</button></section>';
}
function checkStatus(){
  stopPoll();
  if(!S.bookingId||S.view!=='wait')return;
  api('/bookings/'+S.bookingId+'/status').then(function(b){
    if(S.view!=='wait')return;
    if(b.status==='confirmed'){S.ticket={pnr:b.pnr,amount:b.amount,seats:b.seat_nos,demo:false};S.view='done';S.scroll=true;render()}
    else if(b.status==='expired'||b.status==='cancelled'){resetPick();S.view='results';S.loading=false;S.err=L('ચુકવણી ચકાસાઈ નહીં કે સમય પૂરો થયો. રકમ કપાઈ ગઈ હોય તો હેલો બસનો સંપર્ક કરો.','We could not verify the payment, or the hold expired. If money was deducted, please contact Hello Bus.');render()}
    else{pollTimer=setTimeout(checkStatus,8000)}
  }).catch(function(){pollTimer=setTimeout(checkStatus,8000)});
}
function submitUtr(){
  if(!/^\d{12}$/.test(S.utr)){S.payErr=L('12 અંકનો UTR નંબર લખો.','Enter the 12-digit UTR number.');render();return}
  S.busy=true;S.payErr='';render();
  api('/bookings/'+S.bookingId+'/submit-utr',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({utr:S.utr})}).then(function(){
    S.busy=false;S.view='wait';S.scroll=true;saveBookingSession();render();pollTimer=setTimeout(checkStatus,6000);
  }).catch(function(e){
    S.busy=false;
    S.payErr=e.status===409?L('આ UTR પહેલેથી વપરાયેલો છે કે સીટનો સમય પૂરો થયો.','This UTR was already used, or the seat hold expired.'):
      e.status===429?L('તમારી ઘણી ચુકવણી ચકાસણી માટે બાકી છે. થોડી રાહ જુઓ.','You have too many payments waiting. Please wait.'):netErr(e);
    render();
  });
}
function render(){
  var v=S.view==='seats'?seatsView():S.view==='pay'?payView():S.view==='wait'?waitView():S.view==='done'?doneView():results();
  app.innerHTML=header()+searchBox()+'<div id="view">'+v+'</div>';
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
  S.busy=true;render();
  var post=function(path,body){return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})};
  post('/bookings/lock',{trip_id:S.trip.trip_id,seat_nos:S.picked,passenger_name:S.name.trim(),passenger_phone:ph,board_point_id:S.mode==='village'?null:+S.boardId,drop_point_id:S.mode==='village'?null:+S.dropId,from_place_id:S.mode==='village'?S.vf.id:null,to_place_id:S.mode==='village'?S.vt.id:null})
  .then(function(lk){
    S.bookingId=lk.booking_id;S.bookingToken=lk.booking_token;saveBookingSession();
    if(window.HELLOBUS_DEMO){
      // Testing only: the server must run with DEMO_MODE=1.
      return post('/bookings/'+lk.booking_id+'/demo-confirm').then(function(c){
        S.ticket={pnr:c.pnr,amount:c.amount,seats:c.seats,demo:true};S.view='done';S.busy=false;S.scroll=true;render();
      });
    }
    return api('/bookings/'+lk.booking_id+'/pay-info').then(function(p){
      S.pay=p;S.utr='';S.payErr='';S.view='pay';S.busy=false;S.scroll=true;render();
    });
  }).catch(function(e){
    S.busy=false;
    if(e.status===409){
      S.formErr=L('આ સીટ હમણાં જ બુક થઈ ગઈ કે સમય પૂરો થયો. ફરી સીટ પસંદ કરો.','Those seats were just taken or the hold expired. Please choose seats again.');S.picked=[];
      loadSeats(S.trip.trip_id).then(render).catch(render);
    }else{S.formErr=netErr(e)}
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
  if(a==='lang'){S.lang=t.dataset.v;render();return}
  if(a==='mode'){S.mode=t.dataset.v;S.view='results';resetPick();S.trips=[];S.err='';S.loading=false;if(S.mode==='city')search();else render();return}
  if(a==='vpick'){var k=t.dataset.k,p=S.vs[k].filter(function(x){return x.id===+t.dataset.id})[0];if(p){if(k==='f')S.vf=p;else S.vt=p;S.vs[k]=[]}render();return}
  if(a==='swap'){S.dir=S.dir==='out'?'back':'out';search();return}
  if(a==='chip'){S.date=addDays(+t.dataset.n);search();return}
  if(a==='search'){S.scroll=true;search();return}
  if(a==='pick'){pick(+t.dataset.id);return}
  if(a==='back'||a==='again'){S.view='results';resetPick();S.scroll=true;search();return}
  if(a==='book'){book();return}
  if(a==='submitutr'){submitUtr();return}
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
});

var hasRecoveredBooking=restoreBookingSession();
render();
// Restore an existing booking independently of the optional city-list request.
if(hasRecoveredBooking){recoverBookingSession();render()}
api('/cities').then(function(c){
  S.cities=c;
  if(!c.some(function(x){return x.slug===S.city&&x.slug!=='surat'})){var f=c.filter(function(x){return x.slug!=='surat'})[0];if(f)S.city=f.slug}
  if(!hasRecoveredBooking)search();
}).catch(function(e){
  // A city-list failure must not hide a booking recovery already in progress.
  if(!hasRecoveredBooking){S.loading=false;S.err=netErr(e);render()}
});
})();
