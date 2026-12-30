import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';
import {clamp,kelvinCss,rgbCss,hsvToRgb,rgbToHsv,colorName,cardBackground,fmtKelvin,parseCachedState,pollDue,haptic,sliderValueFromPointer} from './logic.js';
const greeting=()=>{const h=new Date().getHours();return h<5?'Gute Nacht':h<11?'Guten Morgen':h<18?'Guten Tag':'Guten Abend'};
async function api(path,opts){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opts});if(!r.ok)throw new Error(await r.text());return r.json()}
const post=(path,body)=>api(path,{method:'POST',body:JSON.stringify(body||{})});

const paths={
 bulb:'M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.8.7 1 1.5 1 2.5h6c0-1 .2-1.8 1-2.5A6 6 0 0 0 12 3z',
 sofa:'M5 11V8a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v3M3 13a2 2 0 0 1 4 0v1h10v-1a2 2 0 0 1 4 0v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-3z',
 tv:'M3 5h18v12H3zM9 21h6',power:'M12 3v8M6.3 6.5a8 8 0 1 0 11.4 0',
 back:'M15 5l-7 7 7 7',chevD:'M6 9l6 6 6-6',chevR:'M9 6l6 6-6 6',
 gear:'M4 7h9M17 7h3M4 17h3M11 17h9',x:'M6 6l12 12M18 6L6 18',
 pencil:'M17 3a2.8 2.8 0 1 1 4 4L8 20l-5 1 1-5L17 3z',
 retry:'M20 12a8 8 0 1 1-2.34-5.66M20 4v5h-5'};
const Icon=({name,size=19})=><svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]}/>{name==='gear'&&<><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/></>}</svg>;
const roomIcon=name=>/wohn|sofa/i.test(name)?'sofa':'bulb';
const fixtureIcon=name=>/tv/i.test(name)?'tv':/sofa/i.test(name)?'sofa':'bulb';

function Toggle({on,disabled,small,label,onChange}){
 return <button type="button" role="switch" aria-checked={!!on} aria-label={label} disabled={disabled}
  className={`toggle${small?' sm':''}${on?' on':''}`}
  onClick={e=>{e.stopPropagation();onChange(!on)}}/>;
}
function Slider({value,disabled,label,onCommit,temp}){
 const [local,setLocal]=useState(null);
 const lastSent=useRef(0),lastValue=useRef(null),dragging=useRef(false);
 const shown=local??value??0;
 // Live feedback while dragging: commit throttled to ~5/s, trailing
 // value always sent on release. Local thumb never waits for network.
 // Pointer position is computed here, not by the native range input:
 // WKWebView animates a track tap stepwise through intermediate
 // values, so label, thumb and lamp diverged. A tap now sets the
 // exact tapped value in one commit; drag uses pointer capture.
 const commit=(v,force)=>{
  const now=Date.now();
  if(!force&&(now-lastSent.current<200||v===lastValue.current))return;
  lastSent.current=now;lastValue.current=v;onCommit(v)};
 const fromEvent=e=>{const r=e.currentTarget.getBoundingClientRect();
  return sliderValueFromPointer(e.clientX,r.left,r.width,temp?22:20)};
 return <input type="range" min="0" max="100" step="1" value={shown} disabled={disabled}
  aria-label={label} className={`${temp?'range tempRange':'range'}${shown<=0?' zero':''}`}
  style={{'--fill':`${shown}%`}}
  onClick={e=>e.stopPropagation()}
  onPointerDown={e=>{if(disabled)return;e.preventDefault();e.stopPropagation();
   dragging.current=true;e.currentTarget.setPointerCapture(e.pointerId);
   const v=fromEvent(e);setLocal(v);commit(v,true)}}
  onPointerMove={e=>{if(!dragging.current)return;const v=fromEvent(e);
   setLocal(v);commit(v)}}
  onPointerUp={e=>{if(!dragging.current)return;dragging.current=false;
   const v=fromEvent(e);setLocal(null);commit(v,true)}}
  onPointerCancel={()=>{dragging.current=false;setLocal(null)}}
  onChange={e=>{if(dragging.current)return; // keyboard only
   setLocal(null);commit(Number(e.target.value),true)}}/>;
}
const unavailable=light=>light.state==='unavailable'||light.state==='unknown';
const unavailLabel=light=>light.state==='unknown'?'Status unbekannt':'Nicht verfügbar';

function ColorDot({light,small,onOpen}){
 if(!light.color_supported)return null;
 const bg=light.rgb?rgbCss(light.rgb):'conic-gradient(#f00,#ff0,#0f0,#0ff,#00f,#f0f,#f00)';
 return <button type="button" className={`cdot${small?' sm':''}`} style={{background:bg}}
  aria-label={`Farbe für ${light.name} öffnen`} disabled={unavailable(light)}
  onClick={e=>{e.stopPropagation();onOpen(light)}}/>;
}

function Overview({rooms,error,loaded,onOpen,onSettings,act,toastHint}){
 const onRooms=rooms.filter(r=>r.any_on).length;
 const onLamps=rooms.reduce((n,r)=>n+r.on_count,0);
 return <main className="app">
  <header className="topHead"><div><h1 className="greet">{greeting()}</h1>
   <p className="sub">{onRooms} {onRooms===1?'Raum':'Räume'} an · {onLamps} {onLamps===1?'Lampe':'Lampen'}</p></div>
   <button type="button" className="glass" aria-label="Einstellungen öffnen" onClick={onSettings}><Icon name="gear"/></button></header>
  {error&&<p className="error" role="alert"><span>{error}</span>
   <button type="button" className="retryBtn" aria-label="Erneut versuchen" onClick={()=>act('reload')}><Icon name="retry" size={18}/></button></p>}
  <div className="actions">
   <button type="button" className="action" onClick={()=>act('all-off')} disabled={!onLamps}>
    <span className="ic"><Icon name="power"/></span><span><b>Alles aus</b><span>Ganzes Zuhause</span></span></button>
  </div>
  <p className="sec">Räume</p>
  <section className="rooms" aria-label="Räume">
   {rooms.map(room=>{
    const bg=cardBackground(room.fixtures);
    const status=room.any_on
      ?`${room.on_count} von ${room.total} an · ${room.brightness_pct??0} %`
      :room.total?'Aus':'Nicht verfügbar';
    return <div key={room.id} className={`card${room.any_on?' on':' off'}`}
      style={bg?{background:bg}:undefined} role="button" tabIndex={0}
      aria-label={`${room.name} öffnen, ${status}`}
      onClick={()=>onOpen(room.id)}
      onKeyDown={e=>{if((e.key==='Enter'||e.key===' ')&&e.target===e.currentTarget){e.preventDefault();onOpen(room.id)}}}>
     <div className="row"><span className="ic"><Icon name={roomIcon(room.name)}/></span>
      <div className="grow"><div className="name">{room.name}</div><div className="status">{status}
       </div></div>
      <Toggle on={room.any_on} disabled={!room.total} label={`${room.name} ${room.any_on?'aus':'an'}schalten`}
       onChange={on=>act('room-toggle',room,on)}/></div>
     <Slider value={room.brightness_pct??0} disabled={!room.total}
      label={`Helligkeit ${room.name}`}
      onCommit={v=>act('room-brightness',room,v)}/>
    </div>})}
  </section>
  {!loaded&&<p className="loading">Räume werden geladen …</p>}
  {loaded&&!rooms.length&&!error&&<p className="loading">Keine Lampen gefunden. Prüfe, ob Licht-Entitäten in Home Assistant einer Area zugeordnet sind.</p>}
  {toastHint}
 </main>;
}

function FixtureRow({fixture,expanded,onExpand,act,onColor,showHint}){
 const un=unavailable(fixture);
 const bg=cardBackground([fixture,...fixture.members]);
 const status=un?unavailLabel(fixture)
  :fixture.state==='on'?`${fixture.brightness_pct??0} %${fixture.rgb?' · Farbe':fixture.kelvin?` · ${fmtKelvin(fixture.kelvin)}`:''}`
  :'Aus';
 return <section className={`lamp${fixture.state==='on'?' on':''}${un?' unavail':''}${expanded?' exp':''}`}
   style={bg&&fixture.state==='on'?{background:bg}:undefined}
   onClick={()=>{if(un)showHint(`${fixture.name} nicht erreichbar, Wandschalter prüfen`)}}>
  <div className="row"><span className="ic"><Icon name={fixtureIcon(fixture.name)}/></span>
   <div className="grow"><div className="name">{fixture.name}</div>
    <div className="status">{fixture.members.length?`${fixture.members.length} Birnen · `:''}{status}
     {fixture.unavailable_members>0&&!un?` · ${fixture.unavailable_members} von ${fixture.members.length} Birnen nicht verfügbar`:''}</div></div>
   <ColorDot light={fixture} onOpen={onColor}/>
   {fixture.members.length>1&&<button type="button" className="chevBtn"
     aria-label={`${fixture.name} ${expanded?'einklappen':'Einzelbirnen anzeigen'}`} aria-expanded={expanded}
     onClick={e=>{e.stopPropagation();onExpand()}}><Icon name={expanded?'chevD':'chevR'} size={17}/></button>}
   <Toggle on={fixture.state==='on'} disabled={un} label={`${fixture.name} schalten`}
    onChange={on=>act('light-toggle',fixture,on)}/></div>
  <Slider value={fixture.brightness_pct??0} disabled={un} label={`Helligkeit ${fixture.name}`}
   onCommit={v=>act('light-brightness',fixture,v)}/>
  {expanded&&fixture.members.length>1&&<div className="subs">
   {fixture.members.map(bulb=>{const bun=unavailable(bulb);return <div className={`sub-row${bun?' unavail':''}`} key={bulb.entity_id}
     onClick={e=>{if(bun){e.stopPropagation();showHint(`${bulb.name} nicht erreichbar, Wandschalter prüfen`)}}}>
    <div className="name grow">{bulb.name}</div>
    <ColorDot light={bulb} small onOpen={onColor}/>
    <div className="subSlider"><Slider value={bulb.brightness_pct??0} disabled={bun}
     label={`Helligkeit ${bulb.name}`} onCommit={v=>act('light-brightness',bulb,v)}/></div>
    <Toggle small on={bulb.state==='on'} disabled={bun} label={`${bulb.name} schalten`}
     onChange={on=>act('light-toggle',bulb,on)}/></div>})}
  </div>}
 </section>;
}

function RoomDetail({room,presets,onBack,act,onColor,showHint,toastHint}){
 const [expanded,setExpanded]=useState(null);
 const bg=cardBackground(room.fixtures);
 return <main className="app">
  <header className="head">
   <button type="button" className="glass" aria-label="Zurück zur Übersicht" onClick={onBack}><Icon name="back" size={18}/></button>
   <h1 className="title">{room.name}</h1>
   <Toggle on={room.any_on} disabled={!room.total} label={`${room.name} schalten`}
    onChange={on=>act('room-toggle',room,on)}/></header>
  <section className="big" style={bg?{background:bg}:undefined}>
   <div className="row spread"><span className="pct">{room.brightness_pct??0} %</span>
    <span className="lbl">{room.on_count} von {room.total} Lampen an</span></div>
   <p className="lbl">Raum-Helligkeit · skaliert alle Lampen proportional</p>
   <Slider value={room.brightness_pct??0} disabled={!room.total} label={`Helligkeit ${room.name}`}
    onCommit={v=>act('room-brightness',room,v)}/>
  </section>
  <section className="presets" aria-label="Szenen">
   {presets.map(preset=><button key={preset.id} type="button"
     className={`preset${room.active_preset===preset.id?' act':''}`}
     aria-pressed={room.active_preset===preset.id}
     onClick={()=>act('preset',room,preset)}>
    <span className="dot" style={{background:kelvinCss(preset.kelvin)}}/>
    <b>{preset.name}</b><span>{fmtKelvin(preset.kelvin)}<br/>{preset.brightness_pct} % Helligkeit</span>
   </button>)}
  </section>
  <p className="sec">Lampen</p>
  <section className="lamps" aria-label="Lampen">
   {room.fixtures.map(fixture=><FixtureRow key={fixture.entity_id} fixture={fixture}
     expanded={expanded===fixture.entity_id}
     onExpand={()=>setExpanded(expanded===fixture.entity_id?null:fixture.entity_id)}
     act={act} onColor={onColor} showHint={showHint}/>)}
  </section>
  {toastHint}
 </main>;
}

const SWATCHES=[[255,128,0],[255,180,90],[255,220,120],[120,230,140],[110,200,255],[190,130,255]];
function ColorScreen({light,parentName,onBack,act,toastHint}){
 const initial=light.rgb?rgbToHsv(light.rgb):{h:30,s:1,v:1};
 const [hsv,setHsv]=useState(initial);
 const [kelvin,setKelvin]=useState(light.kelvin||2700);
 // White is a mode, not a colour on the wheel: without it the screen
 // kept showing the last colour after "Auf Weiß stellen" even though
 // the lamp had switched, so the button looked broken.
 const [white,setWhite]=useState(!light.rgb&&!!light.kelvin);
 const wheelRef=useRef(null),localActionRef=useRef(0);
 const markLocal=()=>{localActionRef.current=Date.now()};
 // External changes (Hue app, wall switch, reconcile) sync the
 // screen; our own optimistic patch within 1.5 s must not fight the
 // wheel handle or flip the mode back.
 const rgbKey=light.rgb?light.rgb.join():'';
 useEffect(()=>{
  if(Date.now()-localActionRef.current<1500)return;
  if(light.rgb){setHsv(rgbToHsv(light.rgb));setWhite(false)}
  else if(light.kelvin){setKelvin(light.kelvin);setWhite(true)}
  // eslint-disable-next-line react-hooks/exhaustive-deps
 },[light.entity_id,rgbKey,light.kelvin]);
 const rgb=hsvToRgb(hsv.h,hsv.s,1);
 const pick=e=>{
  const r=wheelRef.current.getBoundingClientRect();
  const x=(e.clientX-r.left)/r.width*2-1,y=(e.clientY-r.top)/r.height*2-1;
  const dist=Math.min(1,Math.hypot(x,y));
  let h=Math.atan2(y,x)*180/Math.PI+90;if(h<0)h+=360;
  const next={h,s:dist,v:1};setHsv(next);setWhite(false);markLocal();
  return hsvToRgb(next.h,next.s,1);
 };
 const handleAngle=(hsv.h-90)*Math.PI/180;
 const hx=white?0:Math.cos(handleAngle)*hsv.s*46,hy=white?0:Math.sin(handleAngle)*hsv.s*46;
 return <main className="app">
  <header className="head">
   <button type="button" className="glass" aria-label="Zurück zum Raum" onClick={onBack}><Icon name="back" size={18}/></button>
   <div className="grow"><h1 className="title">{light.name}</h1>
    <p className="status">{light.members?.length>1?`Gruppe · ${light.members.length} Birnen`:`Einzelbirne${parentName?` · ${parentName}`:''}`}</p></div>
   <Toggle on={light.state==='on'} disabled={unavailable(light)} label={`${light.name} schalten`}
    onChange={on=>act('light-toggle',light,on)}/></header>
  <div className="wheel-wrap"><div ref={wheelRef} className="wheel" role="slider"
    aria-label={`Farbe für ${light.name}`} aria-valuetext={white?'Weiß':colorName(rgb)} tabIndex={0}
    onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);pick(e)}}
    onPointerMove={e=>{if(e.buttons){const rgbNow=pick(e);const now=Date.now();if(now-(wheelRef.current._sent||0)>250){wheelRef.current._sent=now;act('light-color',light,rgbNow)}}}}
    onPointerUp={e=>act('light-color',light,pick(e))}>
   <span className="handle" style={{transform:`translate(-50%,-50%) translate(${hx}cqw,${hy}cqw)`,background:white?kelvinCss(kelvin):rgbCss(rgb)}}/>
  </div></div>
  <p className="color-name">{white?'Weiß':colorName(rgb)}</p>
  <p className="color-sub">{light.members?.length>1?'Gilt für die ganze Gruppe':'Nur diese Birne'}</p>
  <div className="swatches">{SWATCHES.map(swatch=><button key={swatch.join()} type="button"
    className={`swatch${!white&&rgb.join()===swatch.join()?' act':''}`} style={{background:rgbCss(swatch)}}
    aria-label={`Farbe ${colorName(swatch)}`} onClick={()=>{setHsv(rgbToHsv(swatch));setWhite(false);markLocal();act('light-color',light,swatch)}}/>)}</div>
  <section className="bright-card">
   <div className="set-row"><span className="lbl">Helligkeit</span><span className="val">{light.brightness_pct??0} %</span></div>
   <Slider value={light.brightness_pct??0} disabled={unavailable(light)} label={`Helligkeit ${light.name}`}
    onCommit={v=>act('light-brightness',light,v)}/>
   {light.temp_supported&&<><div className="set-row"><span className="lbl">Farbtemperatur</span>
    <span className="val">{fmtKelvin(kelvin)}</span></div>
   <Slider temp value={clamp((kelvin-2000)/4500*100,0,100)} disabled={unavailable(light)}
    label={`Farbtemperatur ${light.name}`}
    onCommit={v=>{const k=Math.round((2000+v/100*4500)/50)*50;setKelvin(k);setWhite(true);markLocal();act('light-white',light,k)}}/>
   <div className="temp-ends"><span>Warm</span><span>Kalt</span></div></>}
  </section>
  <button type="button" className="white-btn" disabled={unavailable(light)}
   onClick={()=>{setWhite(true);markLocal();act('light-white',light,kelvin)}}>Auf Weiß stellen</button>
  {toastHint}
 </main>;
}

function Settings({presets,onClose,onSave,toastHint}){
 const [draft,setDraft]=useState(presets);
 const timers=useRef({});
 const update=(i,patch)=>{
  const next=draft.map((p,j)=>j===i?{...p,...patch}:p);setDraft(next);
  clearTimeout(timers.current[i]);
  timers.current[i]=setTimeout(()=>onSave(next),500);
 };
 return <main className="app">
  <header className="head"><h1 className="title">Einstellungen</h1>
   <button type="button" className="glass spacer" aria-label="Einstellungen schließen" onClick={onClose}>
    <Icon name="x" size={17}/></button></header>
  <p className="sub">Szenen gelten für alle Räume. Name antippen zum Umbenennen.</p>
  <div className="settings">
  {draft.map((preset,i)=><section className="set-card" key={preset.id}>
   <div className="row"><label className="name-input">
     <input value={preset.name} maxLength={32} aria-label={`Name Szene ${i+1}`}
      onChange={e=>update(i,{name:e.target.value})}/>
     <span className="pencil"><Icon name="pencil" size={16}/></span></label>
    <span className="badge">{fmtKelvin(preset.kelvin)} · {preset.brightness_pct} %</span></div>
   <div className="preview" style={{background:kelvinCss(preset.kelvin)}}/>
   <div className="set-row"><span className="lbl">Farbtemperatur</span>
    <span className="val">{fmtKelvin(preset.kelvin)}</span></div>
   <Slider temp value={clamp((preset.kelvin-2000)/4500*100,0,100)}
    label={`Farbtemperatur ${preset.name}`}
    onCommit={v=>update(i,{kelvin:Math.round((2000+v/100*4500)/50)*50})}/>
   <div className="temp-ends"><span>Warm</span><span>Kalt</span></div>
   <div className="set-row"><span className="lbl">Helligkeit</span>
    <span className="val">{preset.brightness_pct} %</span></div>
   <Slider value={preset.brightness_pct} label={`Helligkeit ${preset.name}`}
    onCommit={v=>update(i,{brightness_pct:Math.max(1,v)})}/>
  </section>)}
  </div>
  <p className="set-note">Änderungen werden automatisch gespeichert. Lampen ohne Farbtemperatur übernehmen nur die Helligkeit.</p>
  {toastHint}
 </main>;
}

const CACHE_KEY='huely-state-v1';
function readCache(){
 try{return parseCachedState(sessionStorage.getItem(CACHE_KEY))}catch{return null}
}
function App(){
 const [cached]=useState(readCache);
 const [rooms,setRooms]=useState(cached?.rooms||[]),[presets,setPresets]=useState(cached?.presets||[]);
 const [selected,setSelected]=useState(null),[settingsOpen,setSettingsOpen]=useState(false);
 const [colorTarget,setColorTarget]=useState(null);
 const [error,setError]=useState(''),[loaded,setLoaded]=useState(!!cached),[toast,setToast]=useState('');
 const toastTimer=useRef(null),failCount=useRef(0),lastActionRef=useRef(0),scheduleRefreshRef=useRef(null);
 const lastBrightnessRef=useRef({}); // restore level across off/on, like the backend snapshot
 const sseHealthyRef=useRef(false),liveRef=useRef(true),lastPollRef=useRef(0);
 const showToast=msg=>{setToast(msg);clearTimeout(toastTimer.current);
  toastTimer.current=setTimeout(()=>setToast(''),3200)};
 // Live push first: the backend streams derived state over SSE
 // (external changes land in ~a debounce). Polling is the fallback --
 // 5 s while SSE or the HA websocket is unhealthy, 60 s safety
 // revalidation when healthy, immediate reload on visibility/focus/
 // online. Silent retries with backoff, last data stays, error
 // banner only after 3 consecutive failed loads (like Climara).
 const applyState=d=>{
  if(!d||!Array.isArray(d.rooms))return false;
  if(Date.now()-lastActionRef.current<600){scheduleRefreshRef.current?.();return false}
  liveRef.current=d.live!==false;
  setRooms(d.rooms);setPresets(d.presets||[]);
  failCount.current=0;setError('');setLoaded(true);
  try{sessionStorage.setItem(CACHE_KEY,
   JSON.stringify({at:Date.now(),rooms:d.rooms,presets:d.presets||[]}))}catch{}
  return true};
 const applyStateRef=useRef(applyState);applyStateRef.current=applyState;
 const load=async()=>{
  lastPollRef.current=Date.now();
  for(let attempt=0;attempt<3;attempt++){
   try{const d=await api('api/state');applyState(d);return}
   catch{if(attempt<2)await new Promise(r=>setTimeout(r,1000*(attempt+1)))}}
  failCount.current+=1;
  if(failCount.current>=3)setError('Verbindung zum Licht fehlgeschlagen');
  setLoaded(true)};
 const loadRef=useRef(load);loadRef.current=load;
 useEffect(()=>{
  loadRef.current();
  let events=null;
  try{
   events=new EventSource('api/events');
   events.addEventListener('state',e=>{
    sseHealthyRef.current=true;
    try{applyStateRef.current(JSON.parse(e.data))}catch{}});
   events.addEventListener('health',e=>{
    try{liveRef.current=JSON.parse(e.data).live!==false}catch{}});
   events.onopen=()=>{sseHealthyRef.current=true};
   events.onerror=()=>{sseHealthyRef.current=false};
  }catch{sseHealthyRef.current=false}
  const t=setInterval(()=>{
   if(pollDue({hidden:document.hidden,sseHealthy:sseHealthyRef.current,
     live:liveRef.current,now:Date.now(),lastPollAt:lastPollRef.current}))
    loadRef.current()},1000);
  const wake=()=>{if(!document.hidden)loadRef.current()};
  document.addEventListener('visibilitychange',wake);
  window.addEventListener('focus',wake);window.addEventListener('online',wake);
  return()=>{clearInterval(t);events?.close();
   document.removeEventListener('visibilitychange',wake);
   window.removeEventListener('focus',wake);window.removeEventListener('online',wake)}},[]);
 const room=useMemo(()=>rooms.find(r=>r.id===selected),[rooms,selected]);
 const liveColorTarget=useMemo(()=>{
  if(!colorTarget||!room)return colorTarget;
  for(const fixture of room.fixtures){
   if(fixture.entity_id===colorTarget.entity_id)return fixture;
   const bulb=fixture.members.find(b=>b.entity_id===colorTarget.entity_id);
   if(bulb)return {...bulb,parentName:fixture.name};
  }
  return colorTarget;
 },[colorTarget,room]);
 const refreshTimer=useRef(null);
 const scheduleRefresh=()=>{clearTimeout(refreshTimer.current);
  refreshTimer.current=setTimeout(load,900)};scheduleRefreshRef.current=scheduleRefresh;
 // Optimistic UI: the tap paints immediately (<1 frame), network and
 // the confirming state fetch happen behind it. A scheduled refresh
 // reconciles with HA truth ~0.9 s later; polling covers the rest.
 const patchLight=(light,patch)=>unavailable(light)?light:{...light,...patch,
   members:light.members?.map(m=>unavailable(m)?m:{...m,...patch})};
 const recompute=room=>{
   const reach=room.fixtures.filter(f=>!unavailable(f));
   const on=reach.filter(f=>f.state==='on');
   const pcts=on.map(f=>f.brightness_pct).filter(v=>v!=null);
   return {...room,any_on:on.length>0,on_count:on.length,total:reach.length,
     brightness_pct:pcts.length?Math.round(pcts.reduce((a,b)=>a+b,0)/pcts.length):null}};
 const optimistic=(kind,target,value)=>{
  lastActionRef.current=Date.now();
  setRooms(prev=>prev.map(room=>{
   if(kind==='all-off')return recompute({...room,active_preset:null,
     fixtures:room.fixtures.map(f=>patchLight(f,{state:'off',brightness_pct:null}))});
   if(kind.startsWith('room-')||kind==='preset'){
     if(room.id!==target.id)return room;
     if(kind==='room-toggle')return recompute({...room,active_preset:null,
       fixtures:room.fixtures.map(f=>{
         if(!value&&f.brightness_pct)lastBrightnessRef.current[f.entity_id]=f.brightness_pct;
         return patchLight(f,value
          ?{state:'on',brightness_pct:f.brightness_pct??lastBrightnessRef.current[f.entity_id]??70}
          :{state:'off',brightness_pct:null})})});
     if(kind==='preset')return recompute({...room,active_preset:value.id,
       fixtures:room.fixtures.map(f=>patchLight(f,{state:'on',
         brightness_pct:value.brightness_pct,kelvin:value.kelvin,rgb:null}))});
     // room-brightness: proportional, like the backend plan
     const on=room.fixtures.filter(f=>f.state==='on'&&f.brightness_pct);
     const avg=on.length?on.reduce((a,f)=>a+f.brightness_pct,0)/on.length:0;
     const factor=avg?value/avg:1;
     return recompute({...room,active_preset:null,fixtures:room.fixtures.map(f=>{
       if(unavailable(f))return f;
       if(value<=0)return patchLight(f,{state:'off',brightness_pct:null});
       if(!on.length)return patchLight(f,{state:'on',brightness_pct:value});
       if(f.state!=='on')return f;
       return patchLight(f,{brightness_pct:Math.max(1,Math.min(100,Math.round(f.brightness_pct*factor)))})})});
   }
   // single light / bulb
   let touched=false;
   const fixtures=room.fixtures.map(f=>{
     const apply=light=>{
       if(light.entity_id!==target.entity_id)return light;
       touched=true;
       if(kind==='light-toggle'){
         if(!value&&light.brightness_pct)lastBrightnessRef.current[light.entity_id]=light.brightness_pct;
         // Colour/Kelvin stay in the patch: off/on restores them.
         return patchLight(light,value
          ?{state:'on',brightness_pct:light.brightness_pct??lastBrightnessRef.current[light.entity_id]??70}
          :{state:'off',brightness_pct:null})}
       if(kind==='light-brightness')return patchLight(light,value<=0
         ?{state:'off',brightness_pct:null}:{state:'on',brightness_pct:value});
       if(kind==='light-color')return patchLight(light,{state:'on',rgb:value,kelvin:null});
       if(kind==='light-white')return patchLight(light,{state:'on',kelvin:value,rgb:null});
       return light};
     const next=apply(f);
     if(next!==f)return next;
     if(f.members?.some(m=>m.entity_id===target.entity_id))
       return {...f,members:f.members.map(apply)};
     return f});
   return touched?recompute({...room,active_preset:null,fixtures}):room;
  }))};
 const act=async(kind,target,value)=>{
  if(kind==='all-off'||kind==='preset'||kind.endsWith('-toggle'))haptic();
  if(kind!=='reload')optimistic(kind,target,value);
  try{
   if(kind==='reload'){failCount.current=0;await load();return}
   if(kind==='all-off'){await post('api/all-off');showToast('Alles aus')}
   else if(kind==='room-toggle')await post(`api/rooms/${target.id}/toggle`,{on:value});
   else if(kind==='room-brightness')await post(`api/rooms/${target.id}/brightness`,{brightness_pct:value});
   else if(kind==='preset'){
    const d=await post(`api/rooms/${target.id}/preset`,{preset_id:value.id});
    showToast(d.skipped?.length
      ?`${d.preset} angewendet · ${d.skipped.join(', ')} nicht erreichbar`
      :`${d.preset} angewendet`)}
   else if(kind==='light-toggle')await post(`api/lights/${target.entity_id}/toggle`,{on:value});
   else if(kind==='light-brightness')await post(`api/lights/${target.entity_id}/brightness`,{brightness_pct:value});
   else if(kind==='light-color')await post(`api/lights/${target.entity_id}/color`,{rgb:value});
   else if(kind==='light-white')await post(`api/lights/${target.entity_id}/white`,{kelvin:value});
   scheduleRefresh();
  }catch{showToast('Aktion fehlgeschlagen');scheduleRefresh()}
 };
 const savePresets=async next=>{
  try{const d=await api('api/presets',{method:'PUT',body:JSON.stringify({presets:next})});
   setPresets(d.presets)}catch{showToast('Szenen konnten nicht gespeichert werden')}
 };
 const toastHint=toast?<div className="toast" role="status" aria-live="polite">{toast}</div>:null;
 if(settingsOpen)return <Settings presets={presets} onClose={()=>setSettingsOpen(false)}
   onSave={savePresets} toastHint={toastHint}/>;
 if(room&&liveColorTarget)return <ColorScreen light={liveColorTarget}
   parentName={liveColorTarget.parentName} onBack={()=>setColorTarget(null)}
   act={act} toastHint={toastHint}/>;
 if(room)return <RoomDetail room={room} presets={presets} onBack={()=>setSelected(null)}
   act={act} onColor={setColorTarget} showHint={showToast} toastHint={toastHint}/>;
 return <Overview rooms={rooms} error={error} loaded={loaded} act={act} toastHint={toastHint}
   onOpen={setSelected} onSettings={()=>setSettingsOpen(true)}/>;
}
createRoot(document.getElementById('root')).render(<App/>);
