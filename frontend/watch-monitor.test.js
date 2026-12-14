'use strict';
const assert = require('node:assert/strict');
const {series, live, hit, position} = require('./watch-monitor.js');

const now = Date.parse('2026-10-29T05:00:00Z');
const quote = {
  quote_at: new Date(now).toISOString(), source: 'Dhan (live)',
  low: 90, high: 110, ltp: 105, spark: [98,100], spark_dates: ['2026-10-27','2026-10-28']
};
assert.equal(live(quote, now), true);
assert.equal(live(quote, now + 60000), false);
assert.equal(live({...quote, quote_at:null}, now), false);
assert.equal(position(quote), .75);
assert.equal(position({...quote, low:110}), null);
assert.equal(position({...quote, low:0}), null);
assert.equal(position({...quote, high:100}), null);
const alert = {price:105, side:'above', created:now-10000};
assert.equal(hit(quote, alert, now), true);
assert.equal(hit(quote, {...alert, side:'below', price:100}, now), false);
assert.equal(hit(quote, {...alert, side:'below', price:106}, now), true);
assert.equal(hit(quote, {...alert, hit:quote.quote_at}, now), false);
assert.equal(hit(quote, {...alert, created:now}, now), false);
assert.equal(hit(quote, alert, now+60000), false);
for(const source of ['Dhan (snapshot)','Yahoo Finance (daily, delayed)','Universe scan price']) {
  assert.equal(hit({...quote,source}, alert, now),false);
}
assert.equal(hit({...quote, failed:true}, alert, now),false);
const prices = q => series(q, '1M', null, now).map(p=>p.px);
assert.deepEqual(prices(quote),[98,100,105]);
assert.deepEqual(prices({...quote,spark_dates:['2026-10-28','2026-10-29']}),[98,105]);
assert.deepEqual(prices({...quote,failed:true}),[98,100]);
assert.deepEqual(quote.spark,[98,100]);
const bars = series(quote, '1D', [[now/1000,0,0,0,104]], now);
assert.equal(bars[0].time, '10:30');
assert.deepEqual(bars.map(p=>p.px),[104]);
assert.deepEqual(series(quote,'1D',null,now),[]);
console.log('Watchlist freshness, levels, day range and chart points passed');
