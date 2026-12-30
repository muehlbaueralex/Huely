// Pure helpers, unit-tested in test/logic.test.mjs.
export const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
export function kelvinToRgb(k){
 const t=k/100;let r,g,b;
 r=t<=66?255:329.698727446*Math.pow(t-60,-0.1332047592);
 g=t<=66?99.4708025861*Math.log(t)-161.1195681661:288.1221695283*Math.pow(t-60,-0.0755148492);
 b=t>=66?255:t<=19?0:138.5177312231*Math.log(t-10)-305.0447927307;
 return [r,g,b].map(v=>Math.round(clamp(v,0,255)));
}
export const rgbCss=rgb=>rgb?`rgb(${rgb[0]},${rgb[1]},${rgb[2]})`:null;
export function kelvinCss(k){return rgbCss(kelvinToRgb(k))}
export function hsvToRgb(h,s,v){
 const c=v*s,x=c*(1-Math.abs(((h/60)%2)-1)),m=v-c;let r=0,g=0,b=0;
 if(h<60){r=c;g=x}else if(h<120){r=x;g=c}else if(h<180){g=c;b=x}
 else if(h<240){g=x;b=c}else if(h<300){r=x;b=c}else{r=c;b=x}
 return [r,g,b].map(n=>Math.round((n+m)*255));
}
export function rgbToHsv([r,g,b]){
 r/=255;g/=255;b/=255;const max=Math.max(r,g,b),min=Math.min(r,g,b),d=max-min;
 let h=0;
 if(d){if(max===r)h=60*(((g-b)/d)%6);else if(max===g)h=60*((b-r)/d+2);else h=60*((r-g)/d+4)}
 if(h<0)h+=360;
 return {h,s:max?d/max:0,v:max};
}
const COLOR_NAMES=[[15,'Rot'],[45,'Orange'],[70,'Gelb'],[150,'Grün'],[200,'Türkis'],[260,'Blau'],[320,'Lila'],[361,'Rot']];
export function colorName(rgb){
 if(!rgb)return 'Weiß';
 const {h,s}=rgbToHsv(rgb);
 if(s<0.12)return 'Weiß';
 return COLOR_NAMES.find(([limit])=>h<limit)?.[1]||'Farbe';
}
// Card gradient from the dominant on-lamp colour of a room/fixture.
export function cardBackground(items){
 const on=items.filter(i=>i.state==='on');
 if(!on.length)return null;
 const colored=on.find(i=>i.rgb);
 const rgb=colored?colored.rgb:kelvinToRgb(on.find(i=>i.kelvin)?.kelvin||2700);
 const [r,g,b]=rgb;
 const dark=f=>`rgb(${Math.round(r*f)},${Math.round(g*f)},${Math.round(b*f)})`;
 return `linear-gradient(145deg,${dark(.55)},${dark(.38)} 60%,${dark(.26)})`;
}
export const fmtKelvin=k=>`${Number(k).toLocaleString('de-DE')} K`;

// Session-storage SWR hydration: paint last known rooms instantly on
// repeat open, then revalidate immediately. Age-capped so a stale
// snapshot never masquerades as current for long.
export function parseCachedState(raw,now=Date.now(),maxAgeMs=600000){
 try{const d=JSON.parse(raw);
  if(!d||!Array.isArray(d.rooms)||!Array.isArray(d.presets)||typeof d.at!=='number')return null;
  if(now-d.at<0||now-d.at>maxAgeMs)return null;
  return d}catch{return null}
}
// Polling is only the fallback: SSE healthy + HA websocket live means
// a 60 s safety revalidation, anything else polls every 5 s.
export function pollDue({hidden,sseHealthy,live,now,lastPollAt}){
 if(hidden)return false;
 const interval=sseHealthy&&live!==false?60000:5000;
 return now-lastPollAt>=interval;
}
export function haptic(){
 try{if(typeof navigator!=='undefined')navigator.vibrate?.(8)}catch{}
}

// Exact slider value for a pointer position. Native range inputs in
// WKWebView animate a track tap stepwise through intermediate values
// (and fire change for each), which fed wrong targets into the
// proportional room scaling; Huely computes the tapped value itself.
export function sliderValueFromPointer(clientX,left,width,thumb=20){
 const usable=Math.max(1,width-thumb);
 return Math.round(clamp((clientX-left-thumb/2)/usable,0,1)*100);
}
