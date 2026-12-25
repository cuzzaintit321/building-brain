'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)], esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let state={tab:'dashboard',property:null,properties:[],assets:[],orders:[],pm:[],docs:[],notes:[],knowledge:[],dashboard:null};
const tabNames={dashboard:'Overview',orders:'Work Orders',assets:'Equipment',pm:'Preventive Care',brain:'Ask Brain AI',knowledge:'Property Knowledge',documents:'Documents',notes:'Field Notes'};
async function api(path,opt={}){const r=await fetch('/api'+path,{credentials:'same-origin',...opt});let d;try{d=await r.json()}catch{d={detail:'Unexpected server response'}}if(!r.ok){if(r.status===401){showLogin()}throw Error(typeof d.detail==='string'?d.detail:'Request failed')}return d}
const json=(method,data)=>({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
function toast(s){$('#toast').textContent=s;$('#toast').classList.remove('hidden');setTimeout(()=>$('#toast').classList.add('hidden'),3000)}
function showLogin(){syncVersion=null;$('#login').classList.remove('hidden');$('#app').classList.add('hidden')}
let currentRole="";
function showApp(role){currentRole=role;$("#workforce-link").classList.toggle("hidden",!["admin","supervisor","technician"].includes(role));$("#team-link").classList.toggle("hidden",role!=="admin");syncVersion=null;$('#login').classList.add('hidden');$('#app').classList.remove('hidden')}
async function start(){try{let s=await api('/session');if(s.authenticated){showApp(s.role);await refresh();autoLocate()}else showLogin()}catch(e){showLogin()}}
$('#login-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('/login',json('POST',{username:$('#username').value,password:$('#password').value,code:$('#code').value}));$('#password').value='';$('#code').value='';$('#login-error').textContent='';showApp((await api('/session')).role);await refresh();autoLocate()}catch(err){$('#login-error').textContent=err.message}});
$('#logout').onclick=async()=>{await api('/logout',{method:'POST'});showLogin()};
$('#sync-workspace').onclick=async event=>{
  const button=event.currentTarget;
  button.disabled=true;
  try{await refresh();toast('Workspace refreshed');}
  catch(error){toast(error.message);}
  finally{button.disabled=false;}
};
async function refresh(){state.properties=await api('/properties');if(!state.properties.some(p=>p.id===state.property))state.property=state.properties[0]?.id||null;renderProperties();await loadData();render()}
function renderProperties(){const p=$('#property');p.replaceChildren(...state.properties.map(x=>new Option(x.name,String(x.id))));p.value=state.property;$('#property-label').textContent=state.properties.find(x=>x.id===state.property)?.name||'No property'}
$('#property').addEventListener('change',async e=>{state.property=Number(e.target.value);await loadData();render()});
async function loadData(){if(!state.property)return;const id=state.property;const [assets,orders,pm,docs,notes,dashboard,knowledge]=await Promise.all(['/assets','/orders','/pm','/documents','/notes','/dashboard','/knowledge'].map(p=>api(p+'?property_id='+id)));if(state.property===id)Object.assign(state,{assets,orders,pm,docs,notes,dashboard,knowledge})}
function nav(tab){state.tab=tab;$$('[data-tab]').forEach(x=>x.classList.toggle('active',x.dataset.tab===tab));render();window.scrollTo({top:0,behavior:'instant'})}
$$('[data-tab]').forEach(x=>x.addEventListener('click',()=>nav(x.dataset.tab)));
$('#mobile-more').onclick=()=>{modal('More tools',`<div class="row-list">${[['pm','Preventive Care'],['documents','Documents'],['notes','Field Notes'],['knowledge','Property Knowledge']].map(([t,n])=>`<button class="btn full" data-go="${t}">${n}</button>`).join('')}<button class="btn full" id="mobile-locate">◎ Detect property</button><button class="btn full" id="mobile-location-settings">Property GPS settings</button><button class="btn full" id="change-property">Change property</button>${["admin","supervisor","technician"].includes(currentRole)?'<a class="btn full" href="/static/workforce.html">Workforce tracking</a>':''}<button class="btn full" id="pair-mobile">Connect phone</button><button class="btn full" id="mobile-logout">Sign out</button></div>`);$$('[data-go]').forEach(b=>b.onclick=()=>{closeModal();nav(b.dataset.go)});$('#mobile-locate').onclick=()=>{closeModal();detectProperty()};$('#mobile-location-settings').onclick=()=>{closeModal();propertyLocation()};$('#pair-mobile').onclick=connectPhone;$('#mobile-logout').onclick=async()=>{closeModal();await api('/logout',{method:'POST'});showLogin()};$('#change-property').onclick=()=>{closeModal();modal('Select property',`<div class="row-list">${state.properties.map(p=>`<button class="btn" data-pid="${p.id}">${esc(p.name)}</button>`).join('')}<button class="btn primary" id="mobile-add-property">+ Add property</button></div>`);$$('[data-pid]').forEach(b=>b.onclick=async()=>{state.property=Number(b.dataset.pid);closeModal();renderProperties();await loadData();render()});$('#mobile-add-property').onclick=()=>{closeModal();newProperty()}};};
function render(){const title=tabNames[state.tab];$('#title').textContent=title;$('#crumb').textContent=title.toUpperCase();$('#content').innerHTML=state.property?views[state.tab]():`<section class="panel"><h3>Create your first property</h3><p>No property exists yet.</p><button class="btn primary" id="create-first">Add property</button></section>`;wire();}
const tag=s=>`<span class="tag ${esc(String(s).replaceAll(' ','-'))}">${esc(s)}</span>`;
const blank=(title,text)=>`<div class="empty"><strong>${esc(title)}</strong>${esc(text)}</div>`;
const short=s=>esc(String(s||'').slice(0,95));
function dashboard(){const d=state.dashboard||{open:0,urgent:0,assets:0,pm_due:0};return `<div class="section-heading"><div><h2>Good to have you here.</h2><p class="subtext">Your building operations, all in one place.</p></div><button class="btn primary" id="create-order">+ New work order</button></div><div class="stats">${[['Open work orders',d.open,'☷'],['Urgent issues',d.urgent,'!'],['Tracked assets',d.assets,'▤'],['PM due',d.pm_due,'◷']].map(([l,n,i],j)=>`<div class="stat ${j===1?'urgent':''}"><span class="label">${l}</span><span class="stat-icon">${i}</span><strong>${n}</strong><small>${j===2?'Equipment records':j===3?'Maintenance schedules':'Needs attention'}</small></div>`).join('')}</div><div class="grid-two"><section class="panel"><div class="section-heading"><h2>Recent work orders</h2><button class="btn" data-view="orders">View all</button></div><div class="row-list">${state.orders.slice(0,5).map(o=>`<div class="item-card"><div><h3>${esc(o.title)}</h3><p>#${o.id} · ${esc(o.asset_name||'No assigned asset')} · ${esc(o.assignee||'Unassigned')}</p></div><div class="item-right">${tag(o.priority)}<button class="icon-btn" data-order="${o.id}" aria-label="Edit order">›</button></div></div>`).join('')||blank('All caught up','No work orders yet.')}</div></section><section class="panel"><h3>Quick actions</h3><div class="quick-actions"><button id="quick-brain"><span>✧</span>Ask Building Brain</button><button id="quick-asset"><span>▤</span>Add equipment</button><button id="quick-pm"><span>◷</span>Schedule PM</button><button id="quick-doc"><span>▣</span>Upload manual</button></div><p class="hint">Demo records are examples only. Verify equipment details and safety procedures onsite.</p></section></div>`}
function orders(){return `<div class="section-heading"><div><h2>Work orders</h2><p class="subtext">Track maintenance requests through completion.</p></div><button class="btn primary" id="create-order">+ New order</button></div><section class="panel"><div class="row-list">${state.orders.map(o=>`<article class="item-card"><div><h3>${esc(o.title)}</h3><p>#${o.id} · ${esc(o.asset_name||'General')} · ${esc(o.assignee||'Unassigned')}${o.due_date?' · Due '+esc(o.due_date):''}</p><p>${short(o.description)}</p></div><div class="item-right">${tag(o.priority)}${tag(o.status)}<button class="icon-btn" data-order="${o.id}" aria-label="Edit order">›</button></div></article>`).join('')||blank('No work orders','Create a ticket to start tracking repairs.')}</div></section>`}
function assets(){return `<div class="section-heading"><div><h2>Equipment registry</h2><p class="subtext">One reliable record for every piece of equipment.</p></div><button class="btn primary" id="create-asset">+ Add asset</button></div><section class="panel"><div class="row-list">${state.assets.map(a=>`<article class="item-card"><div><h3>${esc(a.name)}</h3><p>${esc(a.category||'Uncategorized')} · ${esc(a.location||'Location not recorded')}</p><p>${esc([a.manufacturer,a.model].filter(Boolean).join(' · '))}</p></div><div class="item-right">${tag(a.status)}<button class="btn" data-teach-asset="${a.id}">Teach Brain</button><button class="icon-btn" data-asset="${a.id}" aria-label="Edit asset">›</button></div></article>`).join('')||blank('No equipment yet','Add an air handler, pump, panel, or any building asset.')}</div></section>`}
function pm(){return `<div class="section-heading"><div><h2>Preventive maintenance</h2><p class="subtext">Set recurring service intervals and record completion.</p></div><button class="btn primary" id="create-pm">+ Schedule task</button></div><section class="panel"><div class="row-list">${state.pm.map(x=>`<article class="item-card"><div><h3>${esc(x.title)}</h3><p>${esc(x.asset_name||'General')} · Every ${x.interval_days} days · Next due: ${esc(x.next_due||'Not scheduled')}</p><p>${short(x.checklist)}</p></div><div class="item-right">${x.next_due&&x.next_due<=new Date().toISOString().slice(0,10)?tag('Overdue'):''}<button class="btn" data-complete="${x.id}">Mark done</button></div></article>`).join('')||blank('Nothing scheduled','Create a recurring inspection or service checklist.')}</div></section>`}
function brain(){return `<div class="brain-hero"><h2>✧ Ask Building Brain</h2><p>Find answers in this property's uploaded manuals, approved brand/model knowledge, equipment records, and completed repairs. Every supported answer includes its sources.</p></div><section class="chat-box" id="chat"><div class="message bot">What can I help you find? Try asking about an asset's location, service history, or an uploaded manual. I won't invent missing details.</div></section><div class="panel brain-asset-picker"><label for="brain-asset">Equipment context (recommended for model-specific questions)</label><select id="brain-asset"><option value="">All property equipment</option>${state.assets.map(a=>`<option value="${a.id}">${esc([a.name,a.manufacturer,a.model].filter(Boolean).join(" · "))}</option>`).join("")}</select><button class="btn" data-view="knowledge">Teach Brain</button></div><form class="chat-send" id="chat-form"><input id="question" placeholder="Ask about equipment, manuals, or locations…" aria-label="Ask a question" required minlength="3"><button class="btn primary" type="submit">Ask →</button></form><p class="hint">AI answers require an API key. Without one, Building Brain returns relevant, attributed excerpts. For hazardous operations, always verify the latest plans and follow qualified safety procedures.</p>`}
function documents(){return `<div class="section-heading"><div><h2>Property documents</h2><p class="subtext">Upload searchable PDF, DOCX, TXT, or Markdown documents.</p></div><button class="btn primary" id="upload-doc">+ Upload document</button></div><section class="panel"><div class="row-list">${state.docs.map(d=>`<article class="item-card"><div><h3>▣ ${esc(d.name)}</h3><p>Indexed: ${d.text_length.toLocaleString()} characters · ${esc(d.uploaded_at)}</p></div><div class="item-right"><button class="btn" data-download="${d.id}">Open</button><button class="icon-btn" data-delete-doc="${d.id}" aria-label="Delete document">×</button></div></article>`).join('')||blank('No manuals uploaded','Add property plans, manuals, or procedures to power Building Brain.')}</div></section><p class="hint">Scanned PDFs must be OCR-processed first. Document text stays scoped to the selected property. Maximum file size: 10 MB.</p>`}
function notes(){return `<div class="section-heading"><div><h2>Field notes</h2><p class="subtext">Capture service observations and job photos.</p></div><button class="btn primary" id="create-note">+ Add note</button></div><section class="panel"><div class="row-list">${state.notes.map(n=>`<article class="item-card"><div><h3>Field entry #${n.id}</h3><p>${esc(n.created_at)}${n.asset_id?' · Asset #'+n.asset_id:''}${n.order_id?' · Order #'+n.order_id:''}</p><p>${esc(n.text)}</p>${n.filename?`<img class="photo-thumb" loading="lazy" src="/api/notes/${n.id}/photo" alt="Field note photo">`:''}</div></article>`).join('')||blank('No field notes','Record repairs, observations, and photos.')}</div></section>`}
const knowledgeKinds=['Manual reference','Error code','Troubleshooting','Parts','Maintenance','Property standard','Repair lesson'];
function knowledge(){
  const brands=new Map();
  for(const a of state.assets){const label=(a.manufacturer||'').trim();if(!label)continue;const key=label.toLowerCase();if(!brands.has(key))brands.set(key,{name:label,assets:0,models:new Set()});const v=brands.get(key);v.assets++;if(a.model.trim())v.models.add(a.model.trim())}
  for(const k of state.knowledge){const key=k.brand.toLowerCase();if(!brands.has(key))brands.set(key,{name:k.brand,assets:0,models:new Set()});if(k.model)brands.get(key).models.add(k.model)}
  return '<div class="section-heading"><div><h2>Train this property</h2><p class="subtext">Build a living knowledge base from verified manuals, brands, models and repair lessons.</p></div><button class="btn primary" id="add-knowledge">+ Teach Brain</button></div><div class="stats knowledge-stats">'+[['Brands',brands.size],['Approved lessons',state.knowledge.filter(k=>k.approved).length],['Drafts',state.knowledge.filter(k=>!k.approved).length],['Completed repairs',state.orders.filter(o=>o.status==='Completed'&&o.resolution.trim()).length]].map(([l,n])=>'<div class="stat"><span class="label">'+l+'</span><strong>'+n+'</strong></div>').join('')+'</div><section class="panel"><h3>Property brand registry</h3><p class="hint">Automatically assembled from this property’s equipment records and saved knowledge.</p><div class="row-list">'+([...brands.values()].sort((a,b)=>a.name.localeCompare(b.name)).map(v=>'<article class="item-card"><div><h3>'+esc(v.name)+'</h3><p>'+v.assets+' registered assets · '+v.models.size+' recorded models</p><p>'+esc([...v.models].join(' · ')||'No model numbers recorded')+'</p></div></article>').join('')||blank('No brands yet','Add equipment with manufacturer and model information.'))+'</div></section><section class="panel"><div class="section-heading"><h3>Knowledge library</h3><button class="btn" data-view="documents">Upload manuals</button></div><p class="hint">Only approved entries are included in AI retrieval. Verify model numbers and sources first. Drafts stay out of AI answers.</p><div class="row-list">'+(state.knowledge.map(k=>'<article class="item-card"><div><h3>'+esc(k.title)+'</h3><p>'+esc([k.brand,k.model||'Brand-level',k.category,k.kind].filter(Boolean).join(' · '))+'</p><p>'+short(k.content)+'</p><p>Source: '+esc(k.source||'Not recorded')+'</p></div><div class="item-right">'+tag(k.approved?'Approved':'Draft')+'<button class="btn" data-edit-knowledge="'+k.id+'">Edit</button><button class="icon-btn" aria-label="Delete entry" data-delete-knowledge="'+k.id+'">×</button></div></article>').join('')||blank('No lessons yet','Teach Brain a verified error code, part, maintenance procedure or repair lesson.'))+'</div></section><p class="hint">This is retrieval-based property memory, not model fine-tuning. Approved content is still subject to onsite verification and manufacturer instructions.</p>';
}
function editKnowledge(k,asset){
  const d=k||{},pid=state.property;
  const known=asset||{};
  form(k?'Edit knowledge':'Teach Building Brain',
    field('Manufacturer / brand','brand',d.brand||known.manufacturer||'')+
    field('Exact model (blank for brand-level)','model',d.model||known.model||'')+
    field('Equipment category','category',d.category||known.category||'')+
    choose('Knowledge type','kind',knowledgeKinds.map(x=>[x,x]),d.kind||'Repair lesson')+
    field('Lesson title','title',d.title||'','text',true)+
    field('Knowledge / observed repair / error code','content',d.content||'','textarea',true)+
    field('Source / manual / verification note','source',d.source||'','text',true)+
    choose('Review status','approved',[['false','Draft — not used by AI'],['true','Approved — source checked']],d.approved?'true':'false',true),
    async v=>api((k?'/knowledge/'+k.id:'/knowledge')+'?property_id='+pid,json(k?'PUT':'POST',{...v,approved:v.approved==='true'})));
}
const views={dashboard,orders,assets,pm,brain,knowledge,documents,notes};
function modal(title,html){$('#modal-title').textContent=title;$('#modal-body').innerHTML=html;$('#modal').classList.remove('hidden')}
function closeModal(){$('#modal').classList.add('hidden')};$('#close-modal').onclick=closeModal;$('#modal').onclick=e=>{if(e.target.id==='modal')closeModal()};document.addEventListener('keydown',e=>{if(e.key==='Escape')closeModal()});
const field=(label,name,value='',type='text',wide=false)=>`<div class="field ${wide?'wide':''}"><label for="f-${name}">${esc(label)}</label>${type==='textarea'?`<textarea id="f-${name}" name="${name}">${esc(value)}</textarea>`:`<input id="f-${name}" name="${name}" type="${type}" value="${esc(value)}">`}</div>`;
const choose=(label,name,values,current='',wide=false)=>`<div class="field ${wide?'wide':''}"><label for="f-${name}">${esc(label)}</label><select id="f-${name}" name="${name}">${values.map(v=>`<option value="${esc(v[0])}" ${String(v[0])===String(current)?'selected':''}>${esc(v[1])}</option>`).join('')}</select></div>`;
const assetChoices=(selected)=>choose('Equipment','asset_id',[['','No specific equipment'],...state.assets.map(a=>[a.id,a.name])],selected||'');
function form(title,content,onSubmit){modal(title,`<form id="edit-form"><div class="form-grid">${content}</div><div class="form-actions"><button type="button" class="btn" id="cancel">Cancel</button><button type="submit" class="btn primary">Save changes</button></div></form>`);$('#cancel').onclick=closeModal;$('#edit-form').onsubmit=async e=>{e.preventDefault();const b=$('#edit-form button[type=submit]');b.disabled=true;try{const values=Object.fromEntries(new FormData(e.currentTarget).entries());await onSubmit(values);closeModal();await loadData();render();toast('Saved successfully')}catch(err){toast(err.message);b.disabled=false}}}
function newProperty(){form('Add property',field('Property name','name')+field('Address','address','', 'text',true)+field('Notes','notes','','textarea',true),async v=>{const r=await api('/properties',json('POST',v));state.property=r.id;state.properties=await api('/properties');renderProperties()})}
$('#add-property').onclick=newProperty;

const gpsPreference='bb-auto-locate';
function autoEnabled(){try{return localStorage.getItem(gpsPreference)==='1'}catch{return false}}
function setAutoEnabled(on){try{localStorage.setItem(gpsPreference,on?'1':'0')}catch{toast('Could not save this browser preference')}}
function readGPS(){
  if(!window.isSecureContext||!navigator.geolocation)return Promise.reject(new Error('Location requires HTTPS and a supported browser.'));
  return new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(
    pos=>resolve(pos.coords),
    err=>reject(new Error(err.code===1?'Location permission was denied. Select your property manually.':err.code===3?'Location timed out. Try again outdoors.':'Location unavailable. Try again or select manually.')),
    {enableHighAccuracy:true,timeout:12000,maximumAge:0}
  ));
}
async function switchProperty(id){
  if(!state.properties.some(p=>p.id===id))return;
  state.property=id;renderProperties();await loadData();nav('dashboard');
}
let locating=false;
async function detectProperty(automatic=false){
  if(locating)return;
  if(!state.properties.some(p=>Number.isFinite(p.latitude)&&Number.isFinite(p.longitude))){
    if(!automatic)toast('Set GPS coordinates for at least one property first.');return;
  }
  locating=true;const original=state.property, tab=state.tab;
  try{
    const coords=await readGPS();
    if($('#app').classList.contains('hidden')||state.property!==original||state.tab!==tab||!$('#modal').classList.contains('hidden'))return;
    const result=BBLocation.rankProperties(state.properties,coords.latitude,coords.longitude,coords.accuracy);
    if(result.status==='inaccurate'){toast('GPS accuracy is too low. Try outdoors or select a property manually.');return}
    if(result.status==='outside'){toast('No registered property matches this location.');return}
    if(result.status==='confident'){
      await switchProperty(result.candidates[0].id);
      toast('Property detected: '+result.candidates[0].name);return;
    }
    modal('Confirm your property', '<p class="hint">GPS accuracy: '+Math.round(coords.accuracy)+' m. More than one property may match, or your location is near a boundary. Confirm before continuing.</p><div class="row-list">'+result.candidates.map(p=>'<button class="btn full" data-gps-property="'+p.id+'">'+esc(p.name)+' · '+Math.round(p.distance)+' m from center</button>').join('')+'</div>');
    $$('[data-gps-property]').forEach(b=>b.onclick=async()=>{closeModal();try{await switchProperty(Number(b.dataset.gpsProperty))}catch(e){toast(e.message)}});
  }catch(e){if(!automatic||!$('#app').classList.contains('hidden'))toast(e.message)}
  finally{locating=false}
}
function autoLocate(){if(autoEnabled())detectProperty(true)}
function propertyLocation(){
  const p=state.properties.find(x=>x.id===state.property);
  if(!p){toast('Create a property first.');return}
  modal('Property GPS settings','<p class="hint">Set a center point and radius for '+esc(p.name)+'. For large or irregular properties, use a representative center and confirm matches manually.</p><form id="gps-form"><div class="form-grid">'+field('Latitude','latitude',p.latitude??'','number')+field('Longitude','longitude',p.longitude??'','number')+field('Radius (meters, 25–2000)','geofence_radius',p.geofence_radius??100,'number',true)+'</div><button type="button" class="btn full" id="gps-here">◎ Use my current location as property center</button><p class="hint" id="gps-status">Technician location checks stay in this browser. Only saved property centers are stored on the server.</p><label><input type="checkbox" id="gps-auto" '+(autoEnabled()?'checked':'')+'> Automatically detect property when opening Building Brain on this device</label><div class="form-actions"><button type="button" class="btn" id="gps-clear">Clear coordinates</button><button class="btn primary" type="submit">Save GPS settings</button></div></form>');
  $('#f-latitude').step='any';$('#f-latitude').min='-90';$('#f-latitude').max='90';
  $('#f-longitude').step='any';$('#f-longitude').min='-180';$('#f-longitude').max='180';
  $('#f-geofence_radius').min='25';$('#f-geofence_radius').max='2000';$('#f-geofence_radius').required=true;
  $('#gps-auto').onchange=e=>setAutoEnabled(e.target.checked);
  $('#gps-clear').onclick=()=>{$('#f-latitude').value='';$('#f-longitude').value='';$('#gps-status').textContent='Save to remove this property from GPS matching.'};
  $('#gps-here').onclick=async()=>{const b=$('#gps-here');b.disabled=true;try{const c=await readGPS();if(!Number.isFinite(c.accuracy)||c.accuracy>100)throw Error('Location is too imprecise to save a property center. Try outdoors.');if(!b.isConnected)return;$('#f-latitude').value=c.latitude.toFixed(6);$('#f-longitude').value=c.longitude.toFixed(6);$('#gps-status').textContent='GPS accuracy: '+Math.round(c.accuracy)+' m. Verify this is a suitable property center.'}catch(e){if(b.isConnected)$('#gps-status').textContent=e.message}finally{b.disabled=false}};
  $('#gps-form').onsubmit=async e=>{e.preventDefault();const f=e.currentTarget,b=f.querySelector('button[type=submit]');b.disabled=true;const v=Object.fromEntries(new FormData(f));try{await api('/properties/'+p.id+'/location',json('PUT',{latitude:v.latitude===''?null:Number(v.latitude),longitude:v.longitude===''?null:Number(v.longitude),geofence_radius:Number(v.geofence_radius)}));state.properties=await api('/properties');renderProperties();if(f.isConnected)closeModal();toast('Property GPS settings saved')}catch(err){toast(err.message);b.disabled=false}};
}
$('#locate-property').onclick=()=>detectProperty();
$('#property-location').onclick=propertyLocation;
function editOrder(o){const data=o||{};form(o?'Edit work order':'New work order',field('Title','title',data.title)+assetChoices(data.asset_id)+choose('Priority','priority',['Low','Normal','High','Urgent'].map(x=>[x,x]),data.priority||'Normal')+choose('Status','status',['Open','In Progress','Completed'].map(x=>[x,x]),data.status||'Open')+field('Assigned to','assignee',data.assignee)+field('Due date','due_date',data.due_date,'date')+field('Description','description',data.description,'textarea',true)+field('Resolution / completion notes','resolution',data.resolution,'textarea',true),async v=>api(o?'/orders/'+o.id:'/orders',json(o?'PUT':'POST',{...v,previous_status:o?.status,property_id:state.property,asset_id:v.asset_id?Number(v.asset_id):null}))) }
function editAsset(a){const d=a||{};form(a?'Edit equipment':'Add equipment',field('Equipment name','name',d.name)+field('Category','category',d.category)+field('Location','location',d.location)+choose('Status','status',['Operational','Needs Service','Out of Service'].map(x=>[x,x]),d.status||'Operational')+field('Manufacturer / brand','manufacturer',d.manufacturer)+field('Model','model',d.model)+field('Serial number','serial',d.serial)+field('Warranty expiration','warranty_expires',d.warranty_expires,'date')+field('Notes','notes',d.notes,'textarea',true),async v=>api(a?'/assets/'+a.id:'/assets',json(a?'PUT':'POST',{...v,property_id:state.property}))) }
function newPM(){form('Schedule maintenance',field('Task name','title')+assetChoices()+field('Interval (days)','interval_days','30','number')+field('Next due','next_due',new Date().toISOString().slice(0,10),'date')+field('Checklist (one per line)','checklist','','textarea',true),async v=>api('/pm',json('POST',{...v,property_id:state.property,asset_id:v.asset_id?Number(v.asset_id):null,interval_days:Number(v.interval_days)})))}
function uploadDoc(){modal('Upload property document',`<form id="upload-form"><p class="hint">Files are indexed to this property only. Supported: PDF, DOCX, TXT, MD.</p><input class="file-input" type="file" name="file" accept=".pdf,.docx,.txt,.md" required><div class="form-actions"><button type="submit" class="btn primary">Upload and index</button></div></form>`);$('#upload-form').onsubmit=async e=>{e.preventDefault();const fd=new FormData(e.currentTarget);fd.append('property_id',state.property);const b=e.currentTarget.querySelector('button');b.disabled=true;try{await api('/documents',{method:'POST',body:fd});closeModal();await loadData();render();toast('Document indexed')}catch(err){toast(err.message);b.disabled=false}}}
function newNote(){modal('New field note',`<form id="note-form"><div class="form-grid">${assetChoices()}${choose('Work order','order_id',[['','None'],...state.orders.map(o=>[o.id,'#'+o.id+' '+o.title])])}${field('Note','text','','textarea',true)}<div class="field wide"><label>Photo (optional)</label><input class="file-input" type="file" name="photo" accept="image/jpeg,image/png,image/webp" capture="environment"></div></div><div class="form-actions"><button class="btn primary" type="submit">Save field note</button></div></form>`);$('#note-form').onsubmit=async e=>{e.preventDefault();const fd=new FormData(e.currentTarget);fd.append('property_id',state.property);if(!fd.get('photo')?.name)fd.delete('photo');if(!fd.get('asset_id'))fd.delete('asset_id');if(!fd.get('order_id'))fd.delete('order_id');const b=e.currentTarget.querySelector('button');b.disabled=true;try{await api('/notes',{method:'POST',body:fd});closeModal();await loadData();render();toast('Field note saved')}catch(err){toast(err.message);b.disabled=false}}}
function wire(){const on=(s,cb)=>{let e=$(s);if(e)e.onclick=cb};on('#add-knowledge',()=>editKnowledge());$$('[data-teach-asset]').forEach(b=>b.onclick=()=>editKnowledge(null,state.assets.find(a=>a.id===Number(b.dataset.teachAsset))));$$('[data-edit-knowledge]').forEach(b=>b.onclick=()=>editKnowledge(state.knowledge.find(k=>k.id===Number(b.dataset.editKnowledge))));$$('[data-delete-knowledge]').forEach(b=>b.onclick=async()=>{if(!confirm('Delete this knowledge entry?'))return;try{await api('/knowledge/'+b.dataset.deleteKnowledge+'?property_id='+state.property,{method:'DELETE'});await loadData();render();toast('Knowledge removed')}catch(e){toast(e.message)}});on('#create-first',newProperty);on('#create-order',()=>editOrder());on('#create-asset',()=>editAsset());on('#create-pm',newPM);on('#quick-brain',()=>nav('brain'));on('#quick-asset',()=>editAsset());on('#quick-pm',newPM);on('#quick-doc',uploadDoc);on('#upload-doc',uploadDoc);on('#create-note',newNote);$$('[data-view]').forEach(b=>b.onclick=()=>nav(b.dataset.view));$$('[data-order]').forEach(b=>b.onclick=()=>editOrder(state.orders.find(x=>x.id==b.dataset.order)));$$('[data-asset]').forEach(b=>b.onclick=()=>editAsset(state.assets.find(x=>x.id==b.dataset.asset)));$$('[data-complete]').forEach(b=>b.onclick=async()=>{if(!confirm('Mark this preventive maintenance task completed?'))return;try{await api('/pm/'+b.dataset.complete+'/complete',{method:'POST'});await loadData();render();toast('PM completed and rescheduled')}catch(e){toast(e.message)}});$$('[data-download]').forEach(b=>b.onclick=()=>{location.href='/api/documents/'+b.dataset.download+'/download'});$$('[data-delete-doc]').forEach(b=>b.onclick=async()=>{if(!confirm('Permanently delete this document?'))return;try{await api('/documents/'+b.dataset.deleteDoc,{method:'DELETE'});await loadData();render()}catch(e){toast(e.message)}});let chat=$('#chat-form');if(chat)chat.onsubmit=async e=>{e.preventDefault();let q=$('#question'),text=q.value.trim();if(!text)return;appendMessage(text,'user');q.value='';let b=chat.querySelector('button');b.disabled=true;try{const pid=state.property,assetId=Number($('#brain-asset')?.value)||null;let a=await api('/ask',json('POST',{property_id:pid,question:text,asset_id:assetId}));if(state.property!==pid||!chat.isConnected)return;appendMessage(a.answer,'bot',a.sources)}catch(err){if(chat.isConnected)appendMessage(err.message,'bot')}finally{b.disabled=false}}}
function appendMessage(message,kind,sources=[]){let n=document.createElement('div');n.className='message '+kind;n.append(document.createTextNode(String(message??'')));if(Array.isArray(sources)&&sources.length){const list=document.createElement('div');list.className='sources';sources.forEach((s,i)=>{const item=document.createElement('div');item.className='source';const strong=document.createElement('strong');strong.textContent=`[${i+1}] ${s.label} · ${s.type}`;const em=document.createElement('em');em.textContent=String(s.excerpt||'').slice(0,300);item.append(strong,em);list.append(item)});n.append(list)}$('#chat').append(n);n.scrollIntoView({block:'nearest',behavior:'smooth'})}
if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
let syncVersion=null, checking=false;
function connectPhone(){
  const address=location.origin;
  const hint=location.protocol==='https:'&&!['localhost','127.0.0.1','[::1]'].includes(location.hostname)
    ? 'Open Building Brain on your phone. Enter this server address and your workspace password, then choose the same property.'
    : 'First configure a trusted HTTPS address reachable from your phone. This local address cannot be used by the native client.';
  modal('Connect phone','<p>'+hint+'</p><p><code>'+esc(address)+'</code></p>'+
    '<p>Both devices check for changes every five seconds while active. No password is included in the address.</p>');
}
$('#connect-phone').onclick=connectPhone;
function canRender(){
  return $('#modal').classList.contains('hidden') && state.tab!=='brain' &&
    !$('#content').querySelector('input:focus,textarea:focus,select:focus');
}
async function syncWorkspace(){
  if(checking||document.hidden||$('#app').classList.contains('hidden'))return;
  checking=true;
  const status=$('#connection');
  try{
    const {revision}=await api('/sync',{cache:'no-store',signal:AbortSignal.timeout(12000)});
    if(!Number.isInteger(revision))throw Error('Invalid workspace revision');
    if(revision!==syncVersion){
      if(!canRender()){status.textContent='Update pending';return;}
      const tab=state.tab, property=state.property;
      const list=await api('/properties');
      if(tab!==state.tab||property!==state.property||!canRender())return;
      state.properties=list;
      if(!state.properties.some(p=>p.id===state.property))state.property=list[0]?.id||null;
      renderProperties();
      await loadData();
      if(!canRender()||state.tab!==tab||$('#app').classList.contains('hidden'))return;
      render();
      syncVersion=revision;
    }
    status.textContent='Connected';
  }catch{status.textContent='Reconnecting…';}
  finally{checking=false;}
}
setInterval(syncWorkspace,5000);
document.addEventListener('visibilitychange',syncWorkspace);
start().then(syncWorkspace);
