const test = require('node:test');
const assert = require('node:assert/strict');
const A = require('./wealth-analysis.js');
const near = (a,b) => assert.ok(Math.abs(a-b)<1e-7, a+' versus '+b);
const candles = values => values.map((v,i)=>[Date.UTC(2026,0,1+i)/1000,0,0,0,v]);

test('performance normalizes to the first common exchange close', () => {
  const stock=candles([98,100,106,120,110]);
  const chart=A.chart(stock,candles([null,200,200,210,220]),5);
  assert.equal(chart.length,4);
  near(chart.at(-1).stock,10);
  near(chart.at(-1).index,10);
  assert.ok(A.chart(stock,candles([null,200,210]),4).every(r=>r.index===null));
  assert.equal(A.chart(stock,[],3)[0].p,106);
  assert.equal(A.closes(stock.concat(stock)).length,5);
});

test('five linked years balance, including loss years and unfunded investment', () => {
  const inputs={sales:100,cash:5,debt:20,equity:55,growth:10,margin:20,tax:25,capex:8,depreciation:5,working:10,interest:10,payout:20};
  const rows=A.forecast(inputs);
  assert.equal(rows.length,5);
  near(rows[0].sales,110);
  near(rows[0].profit,10.875);
  near(rows[0].cash,5+10.875+5.5-1-8.8-2.175);
  for (const y of rows) near(y.cash+y.other,y.debt+y.equity);
  const loss=A.forecast({...inputs,margin:-5})[0];
  assert.ok(loss.cash<0);
  near(loss.dividends+loss.tax,0);
  assert.equal(A.forecast({...inputs,growth:-100}),null);
  assert.equal(A.forecast({...inputs,debt:null}),null);
});

test('trades respect funding limits, FIFO and remaining exemption', () => {
  const c={value:1000,cash:100,tax:{exempt_left:20,rates:{short:20,long:12.5}},
    holdings:[{symbol:'ABC',value:900,priced:true,ltp:100,lots:[
      {date:'2026-01-02',qty:7,price:80},{date:'2024-01-01',qty:2,price:60}]}]};
  const a=A.trade(c,'XYZ',30,'ABC','2026-02-04');
  near(a.after.ABC,60); near(a.after.XYZ,30);
  near(a.cash,100); near(a.tax.gain,100); near(a.tax.tax,11.5);
  assert.equal(A.trade(c,'XYZ',11,'','2026-02-04'),null);
  near(A.trade(c,'ABC',20,'','2026-02-04').cash,800);
  near(A.trade(c,'XYZ',10,'','2026-02-04').tax.tax,0);
  assert.equal(A.trade(c,'ABC',101,'','2026-02-04'),null);
});

test('risk uses shared dates and variance contributions sum to 100%', () => {
  const x=A.closes(candles(Array.from({length:33},(_,i)=>i%3?108:100)));
  const weights={a:60,b:30};
  assert.equal(A.risk(weights,{a:x}),null);
  assert.equal(A.risk(weights,{a:x,b:x.slice(0,20)}),null);
  const r=A.risk(weights,{a:x,b:x.slice(3)});
  near(r.sessions,29);
  near(r.pairs[0].corr,1);
  near(r.budget[0].share,200/3);
  near(r.budget[0].share+r.budget[1].share,100);
  assert.ok(r.vol>0 && r.drawdown<0);
});

test('look-through keeps undisclosed weights separate', () => {
  const client={holdings:[{symbol:'ABC',value:20},{symbol:'MF:1',value:80}]};
  const a=A.lookThrough(client,[{fund:'MF:1',symbol:'ABC',weight:25}]);
  near(a.unknown,60);
  near(a.rows[0].value,40);
  assert.deepEqual(a.rows[0].funds,['MF:1']);
  assert.throws(()=>A.lookThrough(client,[{fund:'MF:1',symbol:'ABC',weight:101}]));
});

test('closed sell calls use their closing date and the reverse direction', () => {
  const call={symbol:'ABC',action:'sell',price:100,target:85,on_date:'2026-01-01',status:'closed',closed_on:'2026-01-03',close_price:80};
  const [r]=A.calls([call],{ABC:candles([100,105,80,170])},candles([100,99,90,200]),'2026-01-04');
  near(r.ret,20); near(r.adverse,-5); near(r.relative,10);
  assert.equal(r.hit,'2026-01-03');
  assert.equal(A.calls([call],{},[])[0].relative,null);
});

test('segment rows retain losses and reject ambiguous input', () => {
  const rows=A.divisions('Energy,20,30,-2\nRetail\t25\t28\t4');
  near(rows[0].profit,-2);
  near(rows[1].sales,28);
  for (const bad of ['Retail,20,,30','Retail,20,30,4\nretail,4,5,2','Retail,1,000,50,15'])
    assert.throws(()=>A.divisions(bad));
});
