'use strict';
const $=id=>document.getElementById(id);
let shift=null, timer=null, busy=false, stopping=false, lastSent=0, role='', policy=null, pollBusy=false, historyVersion=0;
const noticeText=(days)=>'Your current GPS location, accuracy and update time are visible to workspace administrators and assigned supervisors while sharing. '+(days?'Location history is kept for up to '+days+' day(s).':'No location history is stored.')+' Stop sharing whenever you finish work. Sharing expires after 12 hours or three minutes without a fix.';
function message(text){$('message').textContent=text;}
async function api(path,method='GET',data,keepalive=false){
  const r=await fetch('/api/workforce/'+path,{method,credentials:'same-origin',cache:'no-store',keepalive,...(keepalive?{}:{signal:AbortSignal.timeout(12000)}),
    headers:{'Content-Type':'application/json','X-Workspace-Action':'workforce'},
    body:data===undefined?undefined:JSON.stringify(data)});
  let result;try{result=await r.json()}catch{result={}}
  if(!r.ok){const e=Error(typeof result.detail==='string'?result.detail:'Request failed ('+r.status+')');e.status=r.status;throw e;}
  return result;
}
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function showSharing(text){
  $('start').hidden=!!shift||!policy?.enabled;
  $('start').disabled=busy||stopping;
  $('stop').hidden=!shift;
  $('ack-label').hidden=!!shift||!policy?.enabled;
  $('sharing').textContent=text;
}
function clearTimer(){if(timer!==null){clearInterval(timer);timer=null;}}
function readFix(){return new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,maximumAge:0,timeout:15000}));}
async function start(){
  if(busy||shift||document.hidden)return;
  if(!$('ack').checked){message('Read and acknowledge the notice first.');return;}
  if(!window.isSecureContext||!navigator.geolocation){message('HTTPS and device location permission are required.');return;}
  busy=true;showSharing('Requesting location permission…');
  try{
    const fix=await readFix();
    if(document.hidden)throw Error('Return to this page before starting.');
    const s=await api('start','POST',{acknowledged:true,notice_version:policy.notice_version,retention_days:policy.retention_days});
    shift=s.shift_id;lastSent=0;
    showSharing('Sharing is on. Keep this page visible.');
    await sendFix(fix);
    if(shift)timer=setInterval(tick,20000);
  }catch(e){message(e.message||'Location unavailable or denied.');if(shift)await stop();}
  finally{busy=false;showSharing(shift?'Sharing is on. Keep this page visible.':'Not sharing.');}
}
async function sendFix(fix){
  const id=shift;
  if(!id||document.hidden||Date.now()-lastSent<11000)return;
  const {latitude,longitude,accuracy}=fix.coords;
  try{
    await api('fix','POST',{shift_id:id,latitude,longitude,accuracy,captured_at:fix.timestamp/1000});
    if(id===shift){lastSent=Date.now();$('sharing').textContent='Sharing · last update '+new Date().toLocaleTimeString()+' · accuracy ±'+Math.round(accuracy)+' m';}
  }catch(e){
    if([401,403,409].includes(e.status)){clearTimer();shift=null;showSharing('Sharing ended. Start again when ready.');}
    else if(e.status!==429)$('sharing').textContent='Location not updated: '+e.message;
  }
}
async function tick(){
  if(!shift||document.hidden||busy||stopping)return;
  busy=true;
  try{await sendFix(await readFix());}catch{$('sharing').textContent='GPS unavailable. Your last location will become stale.';}
  finally{busy=false;}
}
async function stop(keepalive=false){
  const id=shift;if(!id)return;
  clearTimer();shift=null;stopping=true;$('ack').checked=false;showSharing('Location collection stopped.');
  try{await api('stop','POST',{shift_id:id},keepalive);message('Sharing stopped.');}
  catch{message('Collection stopped on this device; server could not confirm. Any remaining live fix expires automatically.');}
  finally{stopping=false;showSharing('Not sharing.');}
}
$('start').onclick=start;$('stop').onclick=()=>stop();
document.addEventListener('visibilitychange',()=>{if(document.hidden&&shift)void stop(true);else if(!document.hidden&&role==='technician')void refreshStatus();else if(!document.hidden&&role)void poll();});
window.addEventListener('pagehide',()=>{if(shift)void stop(true);$('map').replaceChildren();$('workers').replaceChildren();$('history').replaceChildren();});
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload();});
async function refreshStatus(){
  if(busy||stopping)return;
  try{
    const p=await api('status');if(policy&&p.retention_days!==policy.retention_days)$('ack').checked=false;policy=p;
    if(busy||stopping)return;
    if(shift&&shift!==p.shift_id){clearTimer();shift=null;}
    $('notice').textContent=p.enabled?noticeText(p.retention_days):'Location sharing is disabled by your administrator.';
    if(!shift&&p.shift_id){
      // A reload never resumes location collection without an explicit new acknowledgement.
      shift=p.shift_id;await stop();
    }
    if(!shift&&!busy)showSharing('Not sharing.');
  }catch(e){message(e.message);}
}
const labels={awaiting_fix:'Waiting for GPS',stale:'Location stale',on_site:'On site',uncertain:'Boundary uncertain',inaccurate:'Low GPS accuracy',outside:'Outside configured sites'};
function metric(label,value){const n=el('div',undefined,'metric');n.append(el('span',label,'muted'),el('strong',String(value)));return n;}
const NS='http://www.w3.org/2000/svg';
function svg(tag,attrs={},text){const n=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;}
function plot(workers,properties){
  const root=$('map');root.replaceChildren();
  const fixes=workers.filter(w=>Number.isFinite(w.latitude)&&Number.isFinite(w.longitude));
  if(!fixes.length){root.append(svg('text',{x:400,y:220,fill:'#a5b9cd','text-anchor':'middle','font-size':20},'No fresh shared locations'));return;}
  const origin=fixes[0];const cos=Math.max(.01,Math.cos(origin.latitude*Math.PI/180));
  const project=p=>({x:(((p.longitude-origin.longitude+540)%360)-180)*111195*cos,y:-(p.latitude-origin.latitude)*111195});
  const w=fixes.map(p=>({...p,...project(p)}));
  const xs=w.map(p=>p.x),ys=w.map(p=>p.y);let minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
  const margin=Math.max(250,(maxX-minX)*.15,(maxY-minY)*.15);
  const sites=properties.map(p=>({...p,...project(p)})).filter(p=>p.x>=minX-margin&&p.x<=maxX+margin&&p.y>=minY-margin&&p.y<=maxY+margin);
  for(const p of sites){minX=Math.min(minX,p.x-p.geofence_radius);maxX=Math.max(maxX,p.x+p.geofence_radius);minY=Math.min(minY,p.y-p.geofence_radius);maxY=Math.max(maxY,p.y+p.geofence_radius);}
  const scale=Math.min(680/Math.max(300,maxX-minX),320/Math.max(300,maxY-minY));
  const sx=x=>400+(x-(minX+maxX)/2)*scale,sy=y=>220+(y-(minY+maxY)/2)*scale;
  for(let x=40;x<800;x+=80)root.append(svg('line',{x1:x,x2:x,y1:0,y2:440,stroke:'#1d364b'}));
  for(let y=40;y<440;y+=80)root.append(svg('line',{x1:0,x2:800,y1:y,y2:y,stroke:'#1d364b'}));
  for(const p of sites){const x=sx(p.x),y=sy(p.y);root.append(svg('circle',{cx:x,cy:y,r:p.geofence_radius*scale,fill:'#78a9ff22',stroke:'#78a9ff','stroke-dasharray':'5 4'}),svg('circle',{cx:x,cy:y,r:5,fill:'#78a9ff'}),svg('text',{x:x+9,y:y-10,fill:'#a8c8ff','font-size':13},p.name.slice(0,35)));}
  for(const p of w){const x=sx(p.x),y=sy(p.y);root.append(svg('circle',{cx:x,cy:y,r:Math.min(380,p.accuracy*scale),fill:'#56e6be18',stroke:'#56e6be55'}),svg('circle',{cx:x,cy:y,r:7,fill:'#56e6be',stroke:'#08121f','stroke-width':2}),svg('text',{x:x+12,y:y+16,fill:'#f7ffff','font-size':14,'font-weight':700},p.username));}
  const meters=100/scale;root.append(svg('line',{x1:24,x2:124,y1:414,y2:414,stroke:'#e7f1ff','stroke-width':2}),svg('text',{x:24,y:405,fill:'#e7f1ff','font-size':13},meters>=1000?(meters/1000).toFixed(1)+' km':Math.round(meters)+' m'),svg('text',{x:760,y:34,fill:'#e7f1ff','font-size':20},'↑ N'));
}
function options(node,values){const old=node.value;node.replaceChildren(...values.map(n=>{const o=el('option',n);o.value=n;return o;}));if(values.includes(old))node.value=old;}
function renderLive(d){
  $('metrics').replaceChildren(metric('Sharing sessions',d.workers.length),metric('Fresh fixes',d.workers.filter(w=>w.latitude!==undefined).length),metric('On site',d.workers.filter(w=>w.status==='on_site').length));
  $('updated').textContent='Updated '+new Date(d.server_time*1000).toLocaleTimeString();
  plot(d.workers,d.properties);
  const list=$('workers');list.replaceChildren();
  for(const w of d.workers){
    const card=el('article',undefined,'worker-card');card.append(el('strong',w.username),el('p',labels[w.status]||w.status));
    const p=d.properties.find(p=>p.id===w.property_id);if(p)card.append(el('p',p.name));
    if(w.received_at)card.append(el('p','Last fix '+new Date(w.received_at*1000).toLocaleTimeString()));
    if(w.latitude!==undefined){
      card.append(el('p',w.latitude.toFixed(5)+', '+w.longitude.toFixed(5)+' · ±'+Math.round(w.accuracy)+' m'));
      const a=el('a','Open in OpenStreetMap (shares coordinates externally)');a.href='https://www.openstreetmap.org/?mlat='+w.latitude+'&mlon='+w.longitude+'#map=17/'+w.latitude+'/'+w.longitude;a.target='_blank';a.rel='noopener noreferrer';card.append(a);
    }
    for(const o of w.orders)card.append(el('p','In progress #'+o.id+' · '+o.title));
    list.append(card);
  }
  if(!d.workers.length)list.append(el('p',d.enabled?'No assigned technicians are currently sharing.':'Location sharing is disabled.'));
  const historyAllowed=d.enabled&&d.retention_days>0;
  $('history-panel').hidden=!historyAllowed;
  const old=$('history-worker').value;
  options($('history-worker'),d.roster);
  if(!historyAllowed||!d.roster.includes(old)){historyVersion++;$('history').replaceChildren();}
}
async function poll(){
  if(pollBusy||document.hidden)return;
  pollBusy=true;
  try{renderLive(await api('live'));message('Connected');}
  catch(e){$('workers').replaceChildren();$('metrics').replaceChildren();$('map').replaceChildren();$('history').replaceChildren();message('Live locations unavailable: '+e.message);}
  finally{pollBusy=false;}
}
async function readAssignments(){
  const d=await api('assignments');options($('supervisors'),d.supervisors);options($('technicians'),d.technicians);
  $('assignments').replaceChildren(...d.assignments.map(p=>{const n=el('div',undefined,'pair');const b=el('button','Remove','secondary');b.onclick=()=>run(async()=>{await api('assignments/'+encodeURIComponent(p.supervisor)+'/'+encodeURIComponent(p.technician),'DELETE');await readAssignments();await poll();});n.append(el('span',p.supervisor+' → '+p.technician),b);return n;}));
  $('assign').querySelector('button').disabled=!d.supervisors.length||!d.technicians.length;
}
async function run(action){try{await action();}catch(e){message(e.message);}}
$('policy').onsubmit=e=>{e.preventDefault();void run(async()=>{await api('policy','PUT',{enabled:$('enabled').checked,retention_days:Number($('retention').value)});await poll();message('Policy saved. Changed policies end existing sharing sessions.');});};
$('assign').onsubmit=e=>{e.preventDefault();void run(async()=>{await api('assignments','POST',{supervisor:$('supervisors').value,technician:$('technicians').value});await readAssignments();await poll();});};
$('history-worker').onchange=()=>{historyVersion++;$('history').replaceChildren();};
$('history-clear').onclick=()=>{historyVersion++;$('history').replaceChildren();};
$('history-load').onclick=()=>void run(async()=>{
  const name=$('history-worker').value;if(!name)return;const version=++historyVersion;
  const rows=await api('history/'+encodeURIComponent(name));if(version!==historyVersion)return;
  if(!rows.length){$('history').replaceChildren(el('p','No retained fixes.'));return;}
  const table=el('table'),thead=el('thead'),head=el('tr');for(const h of ['Recorded','Latitude','Longitude','Accuracy'])head.append(el('th',h));thead.append(head);table.append(thead);
  const body=el('tbody');for(const r of rows){const tr=el('tr');for(const v of [new Date(r.captured_at*1000).toLocaleString(),r.latitude.toFixed(5),r.longitude.toFixed(5),'±'+Math.round(r.accuracy)+' m'])tr.append(el('td',v));body.append(tr);}table.append(body);$('history').replaceChildren(table);
});
(async()=>{
  try{
    policy=await api('status');role=policy.role;$('identity').textContent=policy.username+' · '+role;
    if(role==='technician'){$('worker').hidden=false;await refreshStatus();message('Connected');setInterval(refreshStatus,15000);}
    else{$('manager').hidden=false;await poll();setInterval(poll,5000);
      if(role==='admin'){$('settings').hidden=false;$('enabled').checked=!!policy.enabled;$('retention').value=String(policy.retention_days);await readAssignments();}
    }
  }catch(e){message(e.message+' Return to Building Brain to sign in with an authorized account.');}
})();
