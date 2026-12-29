import test from 'node:test';
import assert from 'node:assert/strict';
import {kelvinToRgb,hsvToRgb,rgbToHsv,colorName,cardBackground} from '../src/logic.js';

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
