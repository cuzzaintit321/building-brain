import React, {useEffect, useRef, useState} from 'react';
import {
  ActivityIndicator, Alert, AppState, KeyboardAvoidingView, Platform, Pressable, RefreshControl,
  ScrollView, StatusBar, StyleSheet, Text, TextInput, View,
} from 'react-native';
import * as Location from 'expo-location';
import {SafeAreaProvider, SafeAreaView} from 'react-native-safe-area-context';

type Property = {id:number; name:string; address:string};
type Item = {
  id:number; title?:string; name?:string; text?:string; status?:string; description?:string;
  location?:string; model?:string; manufacturer?:string; asset_name?:string; priority?:string;
  next_due?:string; checklist?:string; due_date?:string; assignee?:string; created_at?:string;
};
type Tab = 'orders'|'assets'|'pm'|'notes';
const tabs:Record<Tab,string> = {orders:'Work orders',assets:'Equipment',pm:'Scheduled',notes:'Notes'};
const paths = Object.keys(tabs) as Tab[];
const empty = ():Record<Tab,Item[]> => ({orders:[],assets:[],pm:[],notes:[]});

class Expired extends Error {}
class RequestError extends Error { constructor(readonly status:number,message:string){super(message);} }
async function request<T>(server:string, path:string, method='GET', data?:unknown):Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(()=>controller.abort(), 25000);
  try {
    const response = await fetch(server+'/api/'+path, {
      method, credentials:'include', signal:controller.signal,
      headers: data instanceof FormData ? {} : {'Content-Type':'application/json',...(path.startsWith('workforce/')?{'X-Workspace-Action':'workforce'}:{})},
      body: data instanceof FormData ? data : JSON.stringify(data),
    });
    if (response.status===401) throw new Expired(path==='login'?'Check your credentials and authenticator code.':'Sign in again.');
    if (response.status===409 && !path.startsWith('workforce/')) throw Error('The order changed on another device. Refresh and try again.');
    if (!response.ok) { const result=await response.json().catch(()=>({})); throw new RequestError(response.status,typeof result.detail==='string'?result.detail:'Request failed ('+response.status+'). Refresh before retrying.'); }
    return await response.json();
  } finally {clearTimeout(timeout);}
}

export default function App(){
  return <SafeAreaProvider><SafeAreaView style={s.fill}><StatusBar barStyle="light-content"/>
    <KeyboardAvoidingView style={s.fill} behavior={Platform.OS==='ios'?'padding':undefined}>
      <Workspace/>
    </KeyboardAvoidingView></SafeAreaView></SafeAreaProvider>;
}

function Workspace(){
  const [code,setCode]=useState('');
  const [url,setUrl]=useState(''), [username,setUsername]=useState(''), [password,setPassword]=useState('');
  const [role,setRole]=useState('');
  const [server,setServer]=useState(''), [properties,setProperties]=useState<Property[]>([]);
  const [site,setSite]=useState<Property|null>(null), [tab,setTab]=useState<Tab>('orders');
  const [records,setRecords]=useState(empty), [draft,setDraft]=useState('');
  const [query,setQuery]=useState(''), [busy,setBusy]=useState(false);
  const lock=useRef(false);
  const [connection,setConnection]=useState('Connecting…');
  const version=useRef<number|null>(null);
  useEffect(()=>{
    if(!server)return;
    let alive=true, checking=false;
    async function sync(){
      if(!alive||checking||lock.current||AppState.currentState!=='active')return;
      checking=true;
      try{
        const {revision}=await request<{revision:number}>(server,'sync');
        if(!alive||lock.current)return;
        if(!Number.isInteger(revision))throw Error('Invalid revision');
        if(version.current!==revision){
          const list=await request<Property[]>(server,'properties');
          const current=list.find(p=>p.id===site?.id);
          const data=current?await readRecords(current):empty();
          if(!alive||lock.current)return;
          setProperties(list);
          setSite(current||null);
          setRecords(data);
          version.current=revision;
        }
        setConnection('Connected');
      }catch(error){
        if(!alive)return;
        if(error instanceof Expired){clear();Alert.alert('Building Brain','Sign in again.');}
        else setConnection('Reconnecting…');
      }finally{checking=false;}
    }
    sync();
    const timer=setInterval(sync,5000);
    const listener=AppState.addEventListener('change',state=>{if(state==='active')sync();});
    return ()=>{alive=false;clearInterval(timer);listener.remove();};
  },[server,site?.id,busy]);
  function clear(){
    version.current=null;setConnection('Connecting…');
    setServer('');setRole('');setSite(null);setProperties([]);setRecords(empty());setDraft('');
    setPassword('');setCode('');setQuery('');setTab('orders');
  }
  async function run(fn:()=>Promise<void>){
    if(lock.current)return;
    lock.current=true;setBusy(true);
    try {await fn();}
    catch(error){
      if(error instanceof Expired)clear();
      Alert.alert('Building Brain',error instanceof Error?error.message:'Check your connection.');
    } finally {lock.current=false;setBusy(false);}
  }
  async function login(){
    const origin=url.trim().replace(/\/+$/,'');
    if(!/^https:\/\/[a-z0-9.-]+(:[0-9]{1,5})?$/i.test(origin)||!password)
      throw Error('Enter your trusted HTTPS server address without a path, and your workspace password.');
    await request(origin,'login','POST',{username,password,code});
    setPassword('');setCode('');
    const list=await request<Property[]>(origin,'properties');
    const session=await request<{role:string}>(origin,'session');
    setRole(session.role);setServer(origin);setProperties(list);
  }
  async function readRecords(p:Property){
    const results=await Promise.all(paths.map(k=>request<Item[]>(server,k+'?property_id='+p.id)));
    return {orders:results[0],assets:results[1],pm:results[2],notes:results[3]};
  }
  async function load(p:Property){
    setRecords(await readRecords(p));
    setSite(p);
  }
  async function refresh(){
    if(site)await load(site);
    else setProperties(await request<Property[]>(server,'properties'));
  }
  async function create(){
    if(!site||!draft.trim())return;
    if(tab==='orders')await request(server,'orders','POST',{property_id:site.id,title:draft.trim()});
    else {
      const form=new FormData();
      form.append('property_id',String(site.id));form.append('text',draft.trim());
      await request(server,'notes','POST',form);
    }
    setDraft('');setQuery('');await load(site);
  }
  function progress(item:Item){
    if(!site)return;
    const selected=site;
    const pm=tab==='pm';
    const next=item.status==='Open'?'In Progress':'Completed';
    const label=pm?'Complete maintenance':next==='Completed'?'Complete order':'Start order';
    Alert.alert(label,item.title,[
      {text:'Cancel',style:'cancel'},
      {text:label,onPress:()=>run(async()=>{
        if(pm)await request(server,'pm/'+item.id+'/complete','POST');
        else await request(server,'orders/'+item.id+'/status','PATCH',
          {property_id:selected.id,previous:item.status,status:next});
        await load(selected);
      })},
    ]);
  }
  function button(label:string,action:()=>void,primary=false){
    return <Pressable accessibilityRole="button" disabled={busy} onPress={action}
      style={({pressed})=>[s.button,primary&&s.primary,(pressed||busy)&&s.dim]}>
      <Text style={primary?s.dark:s.accent}>{label}</Text></Pressable>;
  }
  const visible=records[tab].filter(item=>Object.values(item).join(' ').toLowerCase()
    .includes(query.trim().toLowerCase()));
  return <View style={s.fill}>
    <View style={[s.line,s.header]}><Text style={s.brand}>Building Brain<Text style={s.accent}>.</Text></Text>
      {busy?<ActivityIndicator color="#56e6be"/>:server?button('Sign out',()=>run(async()=>{
        try{await request(server,'logout','POST');}finally{clear();}
      })):null}</View>
    {!!server&&<Text style={s.connection} numberOfLines={1}>{connection} · {server}</Text>}
    {!!server&&role==='technician'&&<WorkforceSharing server={server}/>}
    {!server?<ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={s.body}>
      <Text style={s.kicker}>FIELD OPERATIONS</Text><Text style={s.title}>Connect to your workspace</Text>
      <Text style={s.muted}>Use the same trusted HTTPS address and password as the web app.</Text>
      <Text style={s.label}>Server address</Text>
      <TextInput style={s.input} autoCapitalize="none" autoCorrect={false} keyboardType="url"
        placeholder="https://your-server.example" placeholderTextColor="#90a6be" value={url}
        editable={!busy} onChangeText={setUrl}/>
      <Text style={s.label}>Username</Text>
      <TextInput style={s.input} autoCapitalize="none" autoCorrect={false} placeholder="admin"
        value={username} editable={!busy} onChangeText={setUsername}/>
      <Text style={s.label}>Workspace password</Text>
      <TextInput style={s.input} secureTextEntry autoCapitalize="none" value={password}
        editable={!busy} onChangeText={setPassword} onSubmitEditing={()=>run(login)}/>
      <Text style={s.label}>Authenticator code (if enabled)</Text>
      <TextInput style={s.input} accessibilityLabel="Authenticator code" keyboardType="number-pad"
        autoComplete="one-time-code" maxLength={6} value={code} editable={!busy} onChangeText={setCode}/>
      {button('Sign in',()=>run(login),true)}
    </ScrollView>:<ScrollView key={String(site?.id)+tab} keyboardShouldPersistTaps="handled"
        contentContainerStyle={s.body} refreshControl={<RefreshControl refreshing={busy}
         tintColor="#56e6be" onRefresh={()=>run(refresh)}/>}>
      {!site?<><Text style={s.title}>Choose a property</Text>
        {!properties.length&&<Text style={s.muted}>Create a property on the web, then pull to refresh.</Text>}
        {properties.map(p=><Pressable accessibilityRole="button" key={p.id} style={s.card} disabled={busy}
          onPress={()=>run(()=>load(p))}><Text style={s.label}>{p.name}</Text>
          {!!p.address&&<Text style={s.muted}>{p.address}</Text>}</Pressable>)}</>:
        <><View style={s.line}><Text style={s.kicker}>PROPERTY</Text>
          {button('Switch',()=>{setSite(null);setQuery('');setDraft('');setTab('orders');})}</View>
          <Text style={s.title}>{site.name}</Text>
          <View style={s.wrap}>{paths.map(k=><Pressable key={k} disabled={busy}
            accessibilityRole="tab" accessibilityState={{selected:k===tab}}
            style={[s.chip,tab===k&&s.primary]} onPress={()=>{setTab(k);setQuery('');setDraft('');}}>
            <Text style={tab===k?s.dark:s.label}>{tabs[k]} · {records[k].length}</Text></Pressable>)}</View>
          {(tab==='orders'||tab==='notes')&&<View style={s.line}>
            <TextInput style={[s.input,s.grow]} value={draft} editable={!busy}
              placeholder={tab==='orders'?'New work order':'New field note'} placeholderTextColor="#90a6be"
              maxLength={tab==='orders'?180:2000} onChangeText={setDraft}/>
            {button('Add',()=>run(create),true)}</View>}
          <TextInput style={s.input} value={query} placeholder={'Search '+tabs[tab].toLowerCase()}
            placeholderTextColor="#90a6be" onChangeText={setQuery}/>
          {!visible.length&&<Text style={s.muted}>No matching records. Pull down to refresh.</Text>}
          {visible.map(item=><View key={item.id} style={s.card}>
            <Text style={s.kicker}>{[item.priority,item.status,item.next_due&&'Due '+item.next_due,
              item.due_date&&'Due '+item.due_date,tab==='notes'&&item.created_at].filter(Boolean).join(' · ')}</Text>
            <Text style={s.label}>{item.title||item.name||item.text}</Text>
            {[item.asset_name,item.location,[item.manufacturer,item.model].filter(Boolean).join(' '),
              item.assignee,item.description,item.checklist].map((v,i)=>v?<Text key={i} style={s.muted}>{v}</Text>:null)}
            {tab==='orders'&&['Open','In Progress'].includes(item.status||'')&&
              button(item.status==='Open'?'Start order':'Complete order',()=>progress(item))}
            {tab==='pm'&&button('Mark done',()=>progress(item))}
          </View>)}
        </>}
    </ScrollView>}
  </View>;
}
type TrackingPolicy={enabled:boolean;retention_days:number;notice_version:number;shift_id:string|null};
function WorkforceSharing({server}:{server:string}){
  const [policy,setPolicy]=useState<TrackingPolicy|null>(null);
  const [sharing,setSharing]=useState(false),[busy,setBusy]=useState(false);
  const [status,setStatus]=useState('Checking location sharing…');
  const shift=useRef<string|null>(null), mounted=useRef(false), pending=useRef(false);
  const interval=useRef<ReturnType<typeof setInterval>|null>(null);
  const last=useRef(0), sending=useRef(false);
  function clearTimer(){if(interval.current)clearInterval(interval.current);interval.current=null;}
  async function stop(message='Not sharing.'){
    const id=shift.current;shift.current=null;clearTimer();
    if(mounted.current){setSharing(false);setStatus(message);}
    if(id)try{await request(server,'workforce/stop','POST',{shift_id:id});}
    catch{if(mounted.current)setStatus('Collection stopped; server confirmation unavailable. Last fix expires automatically.');}
  }
  async function refreshPolicy(){
    if(pending.current)return;
    try{
      const p=await request<TrackingPolicy>(server,'workforce/status');
      if(!mounted.current||pending.current)return;
      setPolicy(p);
      if(shift.current&&p.shift_id!==shift.current)await stop('Sharing ended. Start again when ready.');
      else if(!shift.current&&p.shift_id&&!pending.current){shift.current=p.shift_id;await stop();}
      else if(!shift.current&&!pending.current)setStatus(p.enabled?'Not sharing.':'Sharing is disabled by your administrator.');
    }catch{if(mounted.current&&!shift.current)setStatus('Location sharing unavailable.');}
  }
  async function send(){
    const id=shift.current;
    if(!id||sending.current||AppState.currentState!=='active'||Date.now()-last.current<11000)return;
    sending.current=true;
    try{
      const fix=await Location.getCurrentPositionAsync({accuracy:Location.Accuracy.High});
      if(!mounted.current||shift.current!==id||AppState.currentState!=='active')return;
      const {latitude,longitude,accuracy}=fix.coords;
      if(accuracy===null)throw Error('GPS accuracy unavailable.');
      await request(server,'workforce/fix','POST',{shift_id:id,latitude,longitude,accuracy,captured_at:fix.timestamp/1000});
      if(shift.current===id&&mounted.current){last.current=Date.now();setStatus('Sharing · ±'+Math.round(accuracy)+' m · '+new Date().toLocaleTimeString());}
    }catch(error){
      if(error instanceof Expired||(error instanceof RequestError&&[403,409].includes(error.status)))await stop('Sharing ended. Start again when ready.');
      else if(mounted.current&&shift.current===id)setStatus('GPS or network unavailable. Last fix will become stale.');
    }finally{sending.current=false;}
  }
  async function begin(p:TrackingPolicy){
    if(pending.current||shift.current||!mounted.current||AppState.currentState!=='active')return;
    pending.current=true;setBusy(true);setStatus('Requesting location permission…');
    try{
      const permission=await Location.requestForegroundPermissionsAsync();
      if(!permission.granted)throw Error('Location permission not granted.');
      if(!mounted.current||AppState.currentState!=='active')return;
      const result=await request<{shift_id:string}>(server,'workforce/start','POST',{acknowledged:true,notice_version:p.notice_version,retention_days:p.retention_days});
      shift.current=result.shift_id;last.current=0;
      if(!mounted.current||AppState.currentState!=='active'){await stop();return;}
      setSharing(true);setStatus('Sharing · obtaining GPS fix…');
      interval.current=setInterval(()=>void send(),20000);
      void send();
    }catch(error){if(mounted.current)setStatus(error instanceof Error?error.message:'Cannot start location sharing.');}
    finally{pending.current=false;if(mounted.current)setBusy(false);}
  }
  useEffect(()=>{
    mounted.current=true;void refreshPolicy();
    const poll=setInterval(()=>{if(AppState.currentState==='active')void refreshPolicy();},15000);
    const listener=AppState.addEventListener('change',state=>{
      if(state!=='active')void stop('Sharing paused: app is not active. Start again when ready.');
      else void refreshPolicy();
    });
    return ()=>{mounted.current=false;clearInterval(poll);listener.remove();void stop();};
  },[server]);
  function consent(){
    if(!policy?.enabled)return;
    const retention=policy.retention_days?'History is kept for up to '+policy.retention_days+' day(s).':'No location history is stored.';
    Alert.alert('Share location while on duty?',
      'Administrators and assigned supervisors can see your GPS position, accuracy and update time. '+retention+' Sharing stops when you leave the app, stop sharing, sign out, or the session expires. Keep the app open during your shift. GPS is not proof of attendance.',
      [{text:'Cancel',style:'cancel'},{text:'I understand — start',onPress:()=>void begin(policy)}]);
  }
  return <View style={s.tracking}>
    <Text style={s.kicker}>ON-DUTY LOCATION</Text>
    <Text accessibilityLiveRegion="polite" style={s.muted}>{status}</Text>
    {(policy?.enabled||sharing)&&<Pressable accessibilityRole="button" disabled={busy} style={[s.button,sharing?s.chip:s.primary,busy&&s.dim]}
      onPress={sharing?()=>void stop():consent}><Text style={sharing?s.accent:s.dark}>{sharing?'Stop sharing / clock out':'Start location sharing'}</Text></Pressable>}
  </View>;
}
const s=StyleSheet.create({
  tracking:{marginHorizontal:18,marginTop:8,padding:10,backgroundColor:'#102338',borderRadius:12,gap:6},
  connection:{color:"#9edecd",paddingHorizontal:18,paddingTop:8,fontSize:13},
  fill:{flex:1,backgroundColor:'#08121f'},grow:{flex:1},
  header:{paddingHorizontal:18,minHeight:68,borderBottomColor:'#233b51',borderBottomWidth:1},
  body:{padding:18,gap:14,paddingBottom:60},line:{flexDirection:'row',alignItems:'center',justifyContent:'space-between',gap:10},
  wrap:{flexDirection:'row',flexWrap:'wrap',gap:8},brand:{fontSize:22,fontWeight:'800',color:'white'},
  title:{fontSize:27,color:'white',fontWeight:'700'},label:{color:'#f0f6ff',fontSize:17,fontWeight:'600'},
  kicker:{fontWeight:'700',color:'#56e6be',letterSpacing:1,fontSize:12},
  muted:{color:'#adc0d5',fontSize:15,lineHeight:22},card:{padding:16,backgroundColor:'#102338',borderRadius:16,gap:8},
  input:{borderColor:'#38516a',borderWidth:1,borderRadius:10,color:'white',paddingHorizontal:12,minHeight:48,fontSize:16},
  button:{minHeight:46,paddingHorizontal:15,justifyContent:'center',alignItems:'center',backgroundColor:'#193249',borderRadius:10},
  chip:{padding:11,backgroundColor:'#193249',borderRadius:10},primary:{backgroundColor:'#56e6be'},
  accent:{color:'#56e6be',fontWeight:'700'},dark:{color:'#08121f',fontWeight:'700'},dim:{opacity:.6},
});
