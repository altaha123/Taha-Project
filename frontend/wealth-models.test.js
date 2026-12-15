const test = require('node:test');
const assert = require('node:assert/strict');
const M = require('./wealth-models.js');
const book = require('./tests/fixtures/wealth-demo.json');
const filings = require('./tests/fixtures/fundamentals-reliance.json');
const near = (a,b,tolerance=1e-7) => assert.ok(Math.abs(a-b)<tolerance, a+' versus '+b);

test('FCFE discounting, terminal contribution and reverse solve', () => {
  near(M.dcf(10,0,10,0).value,100);
  near(M.dcf(10,5,10,5).value,210);
  const d = {flow:10,rate:12,terminal:4,price:100,bear:-5,base:5,bull:20};
  const v = M.valuation(d);
  near(M.dcf(d.flow,v.implied,d.rate,d.terminal).value,d.price);
  assert.ok(v.cases[0].value < v.cases[1].value && v.cases[2].value > v.cases[1].value);
  for (const edits of [{rate:4},{bear:12},{terminal:20},{base:null},{flow:0},{price:0}])
    assert.equal(M.valuation({...d,...edits}),null);
  assert.equal(M.valuation({...d,price:1e8}).implied,null);
});

test('material changes use like periods and compare profit signs', () => {
  const rows = M.earnings(filings.rows);
  near(rows[0].annual,10.53,.01);
  assert.equal(rows[1].annual,'Loss reversed');
  assert.equal(rows[1].material,true);
  assert.equal(M.earnings([filings.rows[0],filings.rows[3]])[0].sequential,null);
  assert.equal(M.earnings([]).length,0);
});

test('commitments are reconciled by quarter, units and reporting basis', () => {
  const g = {given:'2026-04-20', period:'2026-06-30', basis:'consolidated',metric:'revenue',target:269496,op:'gte'};
  assert.equal(M.outcome(M.reconcile(g,filings)),'Met');
  const miss = M.reconcile({...g,target:270000},filings);
  assert.equal(M.outcome(miss),'Missed');
  for (const patch of [{period:'2027-03-31'},{given:g.period},{basis:'standalone'}])
    assert.equal(M.outcome(M.reconcile({...g,...patch},filings)),'Pending');
  const data = {review:'2026-08-01',margin:9,growth:8,guidance:[miss]};
  assert.equal(M.flags(data,filings.rows[0],'2026-08-02').length,3);
});

test('both daily contribution views reconcile including cash and index cost', () => {
  for (const sector of [true,false]) {
    const r = M.attribution(book.clients,.2,sector);
    near(r.total,book.totals.day_change,.05);
    near(r.ret,book.totals.day_pct,.01);
    near(r.rows.reduce((s,h)=>s+h.excess,0),100*(r.ret-.2));
    near(r.rows.reduce((s,h)=>s+h.weight,0),100);
    assert.ok(r.rows.find(row=>row.name==='Cash').excess<0);
  }
  const c = structuredClone(book.clients[0]);
  c.holdings[0].prev_close = null;
  assert.equal(M.attribution([c],1).excess,null);
  assert.equal(M.attribution(book.clients,null).excess,null);
});

test('lifetime profit counts partial sales once and deducts actual charges', () => {
  for (const c of book.clients) near(M.attribution([c],null,false,true).total,c.profit,.04);
});

test('client checks expose both excess risk and incomplete risk data', () => {
  const c = {status:'active',holdings:[],cash:6000,value:100000,risk:'conservative',risk_fit:{fit:'match'},goal_view:{days_left:1200}};
  const fit = (c,target,risk)=>M.suitability(c,'ABC','Tech',target,36,risk);
  assert.equal(fit(c,5,'1').reasons.length,0);
  assert.equal(fit(c,8,'3').reasons.length,3);
  assert.equal(fit({...c,risk_fit:null,goal_view:null},5,'').reasons.length,3);
  assert.equal(fit({...c,holdings:[{symbol:'ABC',value:5000,sector:'Tech',priced:true}]},0,'').amount,-5000);
});
