const test = require('node:test');
const assert = require('node:assert/strict');
const {groupPins,layout,vector,dot} = require('../static/globe.js');

test('nearby and coincident servers retain their slots throughout rotation',()=>{
  const pins=[[39,-77],[37,-122],[39,-77],[34,-118]].map(([lat,lon])=>({pos:vector(lat,lon)}));
  const groups=groupPins(pins);
  assert.equal(groups.length,2);
  for (const [w,h] of [[390,350],[540,610]]) {
    let previous=new Map();
    for (let lon=-260;lon<=100;lon+=.5) {
      const center=vector(0,lon), east=vector(0,lon+90);
      const r=Math.min(w,h,490)*.399;
      const project=p=>[dot(p,east)*r,-p[1]*r];
      const items=layout(groups,project,center,w,h,42);
      const current=new Map(items.map(item=>[item.pin,item]));
      for (const {pin,x,y} of items) {
        const last=previous.get(pin);
        if (last) assert.ok(Math.hypot(x-last.x,y-last.y)<2);
      }
      for (const i of [0,1]) {
        const a=current.get(pins[i]), b=current.get(pins[i+2]);
        if (a && b) assert.ok(b.y-a.y>90);
      }
      previous=current;
    }
  }
});
