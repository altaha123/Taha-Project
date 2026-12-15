const test = require('node:test');
const assert = require('node:assert/strict');
const {assess} = require('./wealth-review.js');
const M = require('./wealth-models.js');

const clients=new Map([[1,{risk:'aggressive',stock_limit_pct:12.5}],[2,{risk:'moderate'}]]);
const position={symbol:'AAA',ltp:100,priced:true,holders:[{id:1,weight:10}]};
const call={symbol:'AAA',status:'open',action:'buy',stop:80,target:120,hit:{kind:'stop',on:'2026-11-02'}};
const check=(price,rec=call)=>assess({...position,ltp:price},[rec],clients,M.limits);

test('today’s price and the first historical crossing have separate meanings',()=>{
  assert.equal(check(95).current,false);
  assert.equal(check(80).current,true);
  assert.equal(check(125).kind,'target');
  assert.equal(check(125).current,true);
  assert.equal(check(60,{...call,status:'closed'}).kind,'watch');
  assert.equal(check(null).kind,'price');
});

test('a sell call reverses stop and target direction',()=>{
  const sell={...call,action:'sell',stop:120,target:80};
  assert.equal(check(75,sell).kind,'target');
  assert.equal(check(120,sell).kind,'stop');
  assert.equal(check(119,sell).current,false);
});

test('the saved client limit takes priority over a generic profile guide',()=>{
  const p={...position,holders:[{id:1,weight:13},{id:2,weight:25}]};
  const r=assess(p,[],clients,M.limits);
  assert.equal(r.kind,'weight');
  assert.equal(r.over[0].id,1);
  assert.equal(r.over[0].excess,.5);
  assert.equal(r.over[1].mandate,false);
  assert.equal(assess({...p,symbol:'MF:123'},[],clients,M.limits).kind,'watch');
  assert.deepEqual(M.clientLimits(clients.get(1)),[12.5,40]);
  assert.deepEqual(M.clientLimits(clients.get(2)),[10,30]);
});
