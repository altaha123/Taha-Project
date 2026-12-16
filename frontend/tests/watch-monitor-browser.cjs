/* Exercise the production page with a deterministic, entirely offline feed. */
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const {chromium} = require('playwright');
const dir = 'test-results/watch-monitor';
fs.mkdirSync(dir, {recursive:true});
const symbols = ['TCS','M&M','RELIANCE','INFY','HDFCBANK','SBIN','ITC','LT','ABB','ICICIBANK'];
const names = ['Tata Consultancy Services','Mahindra & Mahindra','Reliance Industries','Infosys','HDFC Bank','State Bank of India','ITC Limited','Larsen & Toubro','ABB India','ICICI Bank'];
const moves = [3.15,2.85,1.82,0.72,-0.38,-1.45,-2.13,0.38,1.32,-0.93];
const now = Date.parse('2026-10-29T06:40:00Z');
let cycle = 0, failure = false, closed = false;
function quote(symbol) {
  const i = symbols.indexOf(symbol);
  const prev = [3420,3110,1482,1724,960,813,449,3580,5711,1340][i];
  const change = moves[i] + (cycle && !i ? 1 : 0);
  const ltp = +(prev * (1+change/100)).toFixed(2);
  const days = [], spark = [];
  for (let t=now; days.length<30; t-=86400000) if (![0,6].includes(new Date(t).getUTCDay())) days.unshift(new Date(t).toISOString().slice(0,10));
  for (let k=0;k<28;k++) spark.push(+(prev * (1 + .015 * Math.sin(k*2+i) + .018 * Math.cos(k*.58+i) + (k-28)*change/950)).toFixed(2));
  spark.push(prev,ltp);
  return {symbol, name:names[i], spark, spark_dates:days, ltp, prev_close:prev, change_pct:change,
    vwap:prev*1.001, high:Math.max(ltp,prev)*(i%3 ? 1.008:1.001), low:Math.min(ltp,prev)*.997,
    volume:1802309-i*31241, open:prev*.999, score:82-i, week_pct:100*(ltp/spark[24]-1),
    month_pct:100*(ltp/spark[8]-1), quote_at:new Date(now+cycle*20000).toISOString(),
    source:closed?'Dhan (snapshot)':'Dhan (live)'};
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  const page=await browser.newPage({viewport:{width:1440,height:1120}});
  const errors=[];
  page.setDefaultTimeout(12000);
  page.on('pageerror', e=>{if (/watchlists|watch-monitor/.test(e.stack)) { errors.push(e.stack); console.error(e); }});
  await page.clock.setFixedTime(new Date(now));
  await page.addInitScript(s=>{
    // Step just the watchlist's refresh clock, without waiting for wall time.
    const interval = window.setInterval;
    window.setInterval = function (fn, ms, ...args) {
      if (ms === 20000 && new Error().stack.includes('watchlists.js')) window.quoteTick = fn;
      return interval.call(window,fn,ms,...args);
    };
    localStorage.setItem('altaha-guide-dismissed','1');
    localStorage.setItem('altaha-watchlist-v1',JSON.stringify(s));
  },symbols);
  await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if (u.hostname==='altaha.test') {
      const file=path.resolve('frontend','.'+(u.pathname==='/'?'/index.html':u.pathname));
      if(!file.startsWith(path.resolve('frontend')+path.sep)||!fs.existsSync(file)) return route.abort();
      return route.fulfill({path:file});
    }
    if (['script','font','stylesheet'].includes(route.request().resourceType())) return route.abort();
    if (u.pathname==='/watchlist/quotes') {
      if(failure) return route.abort();
      return route.fulfill({json:{market_open:!closed,rows:symbols.map(quote),pending:[]}});
    }
    if (u.pathname==='/chart') {
      if(u.searchParams.get('range')==='5DAY') return route.fulfill({status:503,json:{}});
      return route.fulfill({json:{candles:Array.from({length:34},(_,i)=>[now/1000-300*(33-i),0,0,0,3000+i*5])}});
    }
    if(u.pathname==='/watchlist/featured') return route.fulfill({json:{lists:[
      {id:'f-top',name:'Top scores',emoji:'🎯',symbols:['TCS']},
      {id:'f-giants',name:'Nifty giants',emoji:'🏦',symbols:['INFY']},
      {id:'f-calls',name:'Open calls',emoji:'📈',symbols:['SBIN']}
    ]}});
    return route.fulfill({json:{rows:[],items:[],indices:[],book:[],rankings:[],symbols:[],status:'idle'}});
  });
  const el=s=>page.locator(s), click=s=>el(s).first().click();
  const shot=async name=>{await page.waitForTimeout(650); await page.screenshot({path:dir+'/'+name+'.png'});};
  await page.goto('https://altaha.test/?go=watchlists',{waitUntil:'domcontentloaded'});
  await el('.wm-on').first().waitFor();
  await page.evaluate(()=>document.fonts.ready);
  const theme=async t=>page.evaluate(mode=>document.documentElement.dataset.theme=mode,t);
  await theme('dark');
  await shot('desktop');
  assert.equal(await el('.wm-panel h3').innerText(),'TCS');
  assert.equal(await el('.wm-stock').count(),10);
  await click('[data-wl-open="M&M"]');
  assert.equal(await el('.wm-panel h3').innerText(),'M&M');
  assert.equal(await el('.wm-panel .wm-link').getAttribute('href'),'stock.html?ticker=M%26M&pane=chart');
  await click('[data-wm-range="1D"]');
  await el('#wm-cursor').waitFor();
  await el('#wm-cursor').press('ArrowLeft');
  assert.match(await el('#wm-read').innerText(),/3,160/);
  await click('[data-wm-range="5D"]');
  await el('#wm-plot button').waitFor();
  await click('#wm-plot button');
  await click('[data-wm-filter="Losers"]');
  assert.equal(await el('.wm-stock').count(),4);
  await click('[data-wm-filter="All"]');
  await click('[data-wl-open="TCS"]');
  await el('#wm-alert input').fill('3550');
  await click('[data-wm-refresh]');
  await el('[data-wm-refresh]:enabled').waitFor();
  assert.equal(await el('#wm-alert input').inputValue(),'3550');
  await click('#wm-alert button');
  await el('.wm-rule').waitFor();
  cycle=1;
  await page.clock.setFixedTime(new Date(now+20000));
  await page.evaluate(()=>window.quoteTick());
  await el('.wm-events button').first().waitFor();
  assert.match(await el('.wm-rule').innerText(),/Alert hit/);
  await theme('light');
  await page.evaluate(()=>scrollTo(0,0));
  await page.waitForTimeout(2900);
  await shot('light');
  await click('[data-wm-clear]');
  await click('[data-wm-range="3M"]');
  await el('#wm-cursor').waitFor();
  await click('[data-wm-range="1Y"]');
  await el('#wm-cursor').waitFor();
  await click('[data-wm-range="1M"]');
  failure=true;
  await click('[data-wm-refresh]');
  await el('.wm-status:has-text("Refresh failed")').waitFor();
  assert.equal(await el('.wm-on').count(),0);
  failure=false;closed=true;
  await click('[data-wm-refresh]');
  await el('.wm-status:has-text("Market closed")').waitFor();
  assert.equal(await el('.wm-on').count(),0);
  closed=false;
  await click('[data-wm-refresh]');
  await el('.wm-on').first().waitFor();
  for (const mode of ['cards','heat','race']) {
    await click('[data-v="'+mode+'"]');
    await click({cards:'.wl-card-sym',heat:'.wl-hcell',race:'.wl-lane-s'}[mode]);
    await el('#wm-dialog[open] #wm-cursor').waitFor();
    await page.keyboard.press('Escape');
    await el('#wm-dialog').waitFor({state:'hidden'});
  }
  await click('#wl-mode [data-v="monitor"]');
  await theme('dark');
  for (const width of [1024,768,320,390]) {
    await page.setViewportSize({width,height:844});
    await page.waitForTimeout(200);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow at '+width);
  }
  await page.evaluate(()=>scrollTo(0,0));
  await shot('phone');
  await el('.wm-board').scrollIntoViewIfNeeded();
  await click('[data-wl-open="TCS"]');
  await el('#wm-dialog[open] .wm-panel').waitFor();
  await shot('phone-chart');
  await click('.wm-close');
  await el('#wm-dialog').waitFor({state:'hidden'});
  assert.deepEqual(errors,[]);
  await browser.close();
  console.log('Watch monitor desktop and mobile passed');
})().catch(e=>{console.error(e);process.exit(1);});
