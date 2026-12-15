const assert = require('node:assert/strict');
const desk = require('./flow-desk');
const flow = require('./money-flow');
const data = require('./tests/fixtures/money-flow.json');
for (let i=0;i<data.heatmap.periods.length;i++) {
  const {groups} = desk.streams(data.heatmap,i,false);
  const expanded = desk.streams(data.heatmap,i,true).groups;
  assert.ok(groups.flat().length<=6);
  for (const k of [0,1]) {
    const total = rows=>rows.reduce((a,b)=>a+b.value,0);
    assert.equal(total(groups[k]),total(expanded[k]));
    assert.ok(groups[k].every(r=>k?r.value<0:r.value>0));
  }
}
const raw = [{fii:2,dii:1},{fii:null,dii:0},{fii:5,dii:3}];
assert.equal(flow.cashWindow(raw,2)[1].fii_cum,null);
assert.equal(flow.cashWindow(raw,2)[1].dii_cum,3);
assert.equal(flow.cashWindow(raw,1)[0].fii_cum,5);
assert.doesNotMatch(desk.cashSummary({market:{days:raw}},2),/Net selling/);
assert.match(desk.cashSummary({market:{days:raw}},2),/Incomplete/);
const held = desk.exposure(data,[{symbol:'ITE1.NS',qty:1},{symbol:'ITE1',qty:3},{symbol:'NOPE',qty:1}]);
assert.equal(held[0].value,4*data.insights.universe.ITE1[1]);
assert.equal(held[1].value,null);
assert.equal(held[0].flow,data.sectors[0].fpi.latest_cr);
assert.equal(desk.signal(data,data.sectors[0]),'Leadership');
assert.equal(desk.signal(data,{...data.sectors[0],fpi:{period_end:'old',latest_cr:-100}}),'Inconclusive');
assert.equal(desk.matches(data,{},held).length,0);
assert.ok(desk.matches(data,{flip:true},held).some(x=>/FMCG/.test(x)));
assert.equal(desk.matches(data,{cross:true},held).length,0);
const changed=structuredClone(data);
changed.insights.leaders[0].previous=75;
assert.equal(desk.matches(changed,{cross:true},held).length,1);
assert.equal(desk.matches(changed,{cross:true,sector:'wrong'},held).length,0);
for(const study of ['fii','dii','fpi']){
  assert.match(desk.study(data,{study}),/Inspect entry dates/);
}
assert.doesNotMatch(desk.study({},{study:'fii'}),/NaN|Infinity/);
// Archive study fallback renders real events when live-verified studies are empty.
const archiveOnly=structuredClone(data);
archiveOnly.insights.studies=[];
assert.match(desk.study(archiveOnly,{study:'fpi'}),/Archive study/);
assert.match(desk.study(archiveOnly,{study:'fpi'}),/Inspect entry dates/);
// Daily sector flow matrix & verdict command center render cleanly without NaN.
const dmHtml=desk.dailyMatrix(data,{dailyWin:'5d',dailyFilter:'all',dailySort:'score'});
assert.match(dmHtml,/Daily sector money flow/);
assert.match(dmHtml,/Confirmed Inflow/);
assert.doesNotMatch(dmHtml,/NaN|undefined|Infinity/);
const vHtml=desk.verdictCard(data,{cash:1});
assert.match(vHtml,/Money flowing IN/);
assert.doesNotMatch(vHtml,/NaN|undefined|Infinity/);
// Phase 2: F&O institutional positioning & Stealth Accumulation 2D scatter map.
const faoHtml=desk.faoSection(data,{});
assert.match(faoHtml,/F&amp;O institutional positioning|F&O institutional positioning/);
assert.match(faoHtml,/FII Index Futures Long %/);
assert.doesNotMatch(faoHtml,/NaN|undefined|Infinity/);
const scatterHtml=desk.stealthScatter(data.insights.daily_sectors);
assert.match(scatterHtml,/Stealth Accumulation Map/);
assert.match(scatterHtml,/fd-qdot/);
assert.doesNotMatch(scatterHtml,/NaN|undefined|Infinity/);
console.log('flow-desk tests passed');
