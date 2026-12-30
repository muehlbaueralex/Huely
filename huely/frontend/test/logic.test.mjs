import test from 'node:test';
import assert from 'node:assert/strict';
import {kelvinToRgb,hsvToRgb,rgbToHsv,colorName,cardBackground,parseCachedState,pollDue} from '../src/logic.js';

test('kelvin warm is orange, cool is blue-white',()=>{
 const warm=kelvinToRgb(2200),cool=kelvinToRgb(6500);
 assert.ok(warm[0]>warm[2]);
 assert.ok(cool[2]>=cool[0]-10);
});
test('hsv round trip keeps orange',()=>{
 const rgb=hsvToRgb(30,1,1);
 assert.deepEqual(rgb,[255,128,0]);
 const hsv=rgbToHsv(rgb);
 assert.ok(Math.abs(hsv.h-30)<1&&hsv.s===1);
 assert.equal(colorName(rgb),'Orange');
 assert.equal(colorName([240,240,240]),'Weiß');
});
test('card background only when something is on',()=>{
 assert.equal(cardBackground([{state:'off'}]),null);
 assert.match(cardBackground([{state:'on',rgb:[255,128,0]}]),/linear-gradient/);
 assert.match(cardBackground([{state:'on',kelvin:2700}]),/linear-gradient/);
});

test('cached state hydrates only when fresh and well-formed',()=>{
 const now=1000000;
 const raw=JSON.stringify({at:now-60000,rooms:[{id:'a'}],presets:[]});
 assert.equal(parseCachedState(raw,now).rooms[0].id,'a');
 assert.equal(parseCachedState(raw,now+11*60000),null); // age cap 10 min
 assert.equal(parseCachedState('not json',now),null);
 assert.equal(parseCachedState(JSON.stringify({at:now,rooms:'x',presets:[]}),now),null);
 assert.equal(parseCachedState(null,now),null);
});
test('polling is fallback only: 60s safety when SSE healthy, else 5s',()=>{
 const base={hidden:false,sseHealthy:true,live:true,now:100000,lastPollAt:0};
 assert.equal(pollDue(base),true); // 100s > 60s safety
 assert.equal(pollDue({...base,lastPollAt:50000}),false); // 50s < 60s
 assert.equal(pollDue({...base,sseHealthy:false,lastPollAt:94000}),true); // 6s > 5s
 assert.equal(pollDue({...base,live:false,lastPollAt:96000}),false); // 4s < 5s
 assert.equal(pollDue({...base,hidden:true,lastPollAt:0}),false);
});
import {sliderValueFromPointer} from '../src/logic.js';
test('slider tap sets exact tapped value',()=>{
 // 390px card slider: left 24, width 342, thumb 20
 const at=pct=>24+10+(342-20)*pct/100;
 assert.equal(sliderValueFromPointer(at(76),24,342),76);
 assert.equal(sliderValueFromPointer(at(23),24,342),23);
 assert.equal(sliderValueFromPointer(at(0),24,342),0);
 assert.equal(sliderValueFromPointer(at(100),24,342),100);
 assert.equal(sliderValueFromPointer(-50,24,342),0);   // clamped
 assert.equal(sliderValueFromPointer(9999,24,342),100); // clamped
});
