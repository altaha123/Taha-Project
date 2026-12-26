const assert = require('node:assert/strict');
const Q = require('./quantum-math.js');
const data = require('./quantum-study.json');
const opts = {mode:'fixed', budget:1e6, size:10, cost:.49, n:10, goal:10, stop:5};
const near = (x,y) => assert.ok(Math.abs(x-y)<1e-6, x+' vs '+y);

const both = [[100,114,93,104]];
assert.equal(Q.exit(both,'fixed',10,5).why,'Stop first');
near(Q.exit(both,'target',10,5).price,110);
assert.equal(Q.exit(both,'hold',10,5).price,104);
const gap = [[100,106,96,105],[86,94,85,89]];
assert.deepEqual(Q.exit(gap,'fixed',10,5),{price:86,i:1,why:'Gap'});
const trail = [[100,115,96,112],[113,115,104,107]];
near(Q.exit(trail,'trail',10,5).price,109.2);
assert.equal(Q.exit(trail,'trail',10,5).i,1);

const groups = data.batches[10];
const a = Q.replay(groups,opts);
const b = Q.replay(groups,opts,'range');
// Reconciled independently by summing daily changes in value for each lot.
near(a.cash,736256.229529);
near(b.cash,821182.439106);
near(a.dd,-28.367443676);
near(a.cagr,-9.819220226);
assert.equal(a.unknown,7);
assert.equal(a.trades.length,212);
near(opts.budget+a.trades.reduce((v,t)=>v+t.pnl,0),a.cash);
assert.ok(Q.replay(groups,{...opts,stress:true}).cash<a.cash);
assert.deepEqual(Q.validate(a,a).edge,[0,0]);
assert.deepEqual(Q.validate(a,b),Q.validate(a,b));
assert.equal(Object.keys(data.challengers).length,9);
for(const n of [2,5,10,20,60]){
  for (const [index,block] of data.batches[n].entries()){
    if(index)assert.equal(data.batches[n][index-1].dates[n-1],block.day);
    assert.ok(block.day<block.dates[0]);
    for(const side of ['picks','range']){
      assert.equal(block[side].length,3);
      assert.ok(block[side].every(([,bars])=>!bars.length||bars.length===n));
    }
  }
}
const rows = Array.from({length:8},(_,i)=>({
  levels:{10:{p:51-i,mean:-.8}},symbol:'S'+i,turnover_cr:20,close:120+i,atr_pct:2,
  trace:Array.from({length:20},(_,j)=>2*Math.sin(j+i))
}));
for(const method of ['range','growth','parity','kelly']){
  const p=Q.portfolio(rows,opts,method,2);
  assert.ok(p.cash>=0&&p.cash<=opts.budget);
  assert.ok(p.weights.every(w=>w>=0&&w<=.1));
  if(method==='growth'||method==='kelly')assert.equal(p.cash,opts.budget);
}
const sim = Q.basket(rows,10,0,2);
assert.deepEqual(sim.best.names,['S0','S1','S2']);
assert.equal(sim.states.length,56);
assert.ok(sim.states.every(x=>x.score<=sim.best.score));
near(sim.norm,1);
assert.ok(sim.mass>0&&sim.mass<=1);
// The warning above the public ranks must say what the published study says, and be a loss.
const page = require('node:fs').readFileSync(require('node:path').join(__dirname,'quantum.js'),'utf8');
for (const [,n,shown] of page.match(/topThree=\{(.*?)\}/)[1].matchAll(/(\d+):(-?[\d.]+)/g)) {
  const years = Object.values(data.study[n].years), seen = v => v.count-v.unknown;
  const net = years.reduce((a,v)=>a+v.net*seen(v),0)/years.reduce((a,v)=>a+seen(v),0);
  assert.ok(Math.abs(net-shown)<.006 && shown<0, n+' sessions: '+net);
}
const daily = JSON.parse(require('node:fs').readFileSync(require('node:path').join(__dirname,'../research/quantum-daily.json'),'utf8'));
for (const [,n,shown] of page.match(/topLearned=\{(.*?)\}/)[1].matchAll(/(\d+):(-?[\d.]+)/g))
  assert.equal(+shown,daily.fresh['test '+n].net);
console.log('Quantum Research scenarios passed');
