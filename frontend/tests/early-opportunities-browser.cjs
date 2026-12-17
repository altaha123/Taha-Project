/* Run from repository root. This runs the home page with only local files and simulated quotes. */
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const { chromium } = require('playwright');
const groups = {quiet:'Silent Accumulation', flag:'Impulse & Consolidation', catalyst:'Business Catalysts',
  volume:'First Volume Breakout', reversal:'Emerging Reversals'};
const at = '2026-12-16T10:30:20+05:30';
const sample = [
  ['PINE', 'Pine Components', 'flag', 'near', 345.4, 348, 'Lower volume after a strong advance'],
  ['ORBIT', 'Orbit Power', 'catalyst', 'pending', 478, 475, 'New manufacturing facility commissioned'],
  ['OAK', 'Oak Pharmaceuticals', 'quiet', 'watching', 205, 211, 'Delivery rising inside a tight range'],
  ['RAIN', 'Rain Technologies', 'reversal', 'watching', 715.2, 731, 'Near a 60-session high after a wider base'],
  ['SOUTH', 'South Textiles', 'volume', 'watching', 385, 399, 'Strong close on the first volume surge']
];
const rows = sample.map(([symbol,name,group,state,price,trigger,reason],i) => ({
  symbol,name,groups:[group],state,price,trigger,close:price-3,stop:price-12,quote_at:at,reasons:[reason],
  distance:100*(trigger/price-1),volume_x:1.6,delivery_x:2.1,turnover:18,first:price-4,first_at:at,since_pct:1.3,
  evidence:i===0?[{kind:'filing',at,text:'Patent granted for a new process',url:'https://example.org/file'}]:[],
  morning:i===4?{volume:1,original:22}:null,
  closes:[5,4,6,7,5,6,8,6,8,9,8,10,12,13,10,10,11,13,12,12].map((x,j)=>price-15+x+Math.sin(i*j)*3)
}));
const out = path.resolve('test-results/early');
fs.mkdirSync(out,{recursive:true});
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1330,height:1060}});
    const errors=[];
    page.on('pageerror', e=>errors.push(e.message));
    page.setDefaultTimeout(9000);
    await page.addInitScript(()=>{
      localStorage.setItem('altaha-session-v1','tok-test');
      localStorage.setItem('altaha-guide-dismissed','1');
      // The owner's admin key, except on the visitor's first visit below.
      if (location.search.includes('visitor')) localStorage.removeItem('altaha-admin-key');
      else localStorage.setItem('altaha-admin-key','owner-test');
      window.sent=[];
      window.Notification = class {
        static permission='granted';
        static requestPermission(){return Promise.resolve('granted');}
        constructor(title){window.sent.push(title);}
      };
    });
    let offline = false, earlyAsked = 0, earlyRefused = 0;
    await page.route('**/*', route=>{
      const u = new URL(route.request().url());
      if (u.hostname === 'fixture.test'){
        const root = path.resolve('frontend');
        const file=path.join(root,u.pathname==='/'?'index.html':decodeURIComponent(u.pathname));
        if(file.startsWith(root+path.sep) && fs.existsSync(file) && fs.statSync(file).isFile()) return route.fulfill({path:file});
        return route.fulfill({status:404});
      }
      if(u.pathname==='/ideas/early'){
        earlyAsked++;
        // As the server: no admin key, no answer.
        if(route.request().headers()['x-admin-key']!=='owner-test'){ earlyRefused++; return route.fulfill({status:401,json:{detail:'owner only'}}); }
      }
      if(u.pathname==='/ideas/early') return offline?route.fulfill({status:503}):route.fulfill({json:{
        status:'live',asof:'2026-12-15',at,persisted:true,groups,rows:u.searchParams.has('compact')?rows.filter(r=>r.alert):rows,sources:{delivery:{status:'ready',asof:'2026-12-15',read_at:at}},coverage:5,universe:5
      }});
      return route.fulfill({json:{available:false,rows:[],symbols:[],book:[],items:[],sectors:[],rankings:[],status:'idle',indices:[]}});
    });
    // A visitor without the admin key: the desk, and no Early Opportunities.
    await page.goto('https://fixture.test/?visitor=1',{waitUntil:'domcontentloaded'});
    await page.locator('#idk-doors [role=tab]').first().waitFor();
    await page.waitForTimeout(800);
    assert.equal(await page.locator('#idk-early, #eo-toggle').count(),0,'a visitor sees Early Opportunities');
    assert.equal(earlyAsked,0,'a visitor\u2019s page asked for /ideas/early');
    // The owner.
    await page.goto('https://fixture.test/',{waitUntil:'domcontentloaded'});
    await page.locator('#eo-toggle').waitFor();
    assert.equal(await page.locator('#eo-body').isVisible(),false);
    assert.equal(await page.locator('#idk-doors [role=tab]').count(),3);
    await page.locator('#eo-toggle').click();
    await page.locator('.eo-row').first().waitFor();
    await page.waitForTimeout(1550);
    assert.equal(await page.locator('.eo-row').count(),5);
    assert.equal(await page.locator('#eo-more').isVisible(),false);
    await page.locator('#idk-early').screenshot({path:out+'/desktop.png'});
    await page.locator('[data-filter=volume]').click();
    await page.locator('[data-sort=volume]').click();
    assert.match(await page.locator('#eo-list').innerText(), /Morning #22/);
    await page.locator('[data-filter=all]').click();
    await page.fill('#eo-search','pine');
    assert.equal(await page.locator('.eo-row').count(),1);
    await page.fill('#eo-search','');
    await page.locator('.eo-row summary').first().click();
    await page.click('#eo-alerts');
    assert.equal(await page.locator('#eo-alerts').getAttribute('aria-pressed'),'true');
    assert.deepEqual(await page.evaluate(()=>window.sent),[]);
    rows[0].state='triggered';
    rows[0].price=349;
    rows[0].distance=-.29;
    rows[0].alert={id:'test-pine',price:349,at,bar_volume_x:2.84,depth:'spread'};
    await page.click('#eo-refresh');
    await page.locator('.eo-confirm').waitFor();
    await page.click('#eo-refresh');
    await page.waitForFunction(()=>!document.getElementById('eo-refresh').disabled);
    assert.equal(await page.evaluate(()=>window.sent.length),1);
    assert.equal(await page.locator('.eo-row[open]').count(),1);
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.evaluate(()=>document.documentElement.dataset.theme='dark');
    for(const width of [1090,850,720,390,320]){
      await page.setViewportSize({width,height:1030});
      assert.equal(await page.locator('#idk-early').evaluate(n=>n.scrollWidth<=n.clientWidth+1),true,'overflow at '+width);
      if(width===390){
        await page.evaluate(()=>window.scrollTo(0,0));
        await page.waitForTimeout(400);
        await page.screenshot({path:out+'/mobile.png'});
        await page.locator('#eo-select').selectOption('quiet');
        assert.equal(await page.locator('.eo-row').count(),1);
        await page.locator('#eo-select').selectOption('all');
      }
    }
    assert.equal(await page.locator('.eo-trace').evaluate(n=>getComputedStyle(n).animationName),'none');
    offline=true;
    await page.click('#eo-refresh');
    await page.waitForFunction(()=>document.querySelector('#eo-status').textContent.includes('failed'));
    offline=false;
    await page.evaluate(()=>{localStorage.removeItem('altaha-session-v1');document.documentElement.classList.add('gate-out');window.dispatchEvent(new Event('altaha-auth'));});
    await page.locator('.eo-row').first().waitFor();
    assert.equal(await page.locator('.eo-confirm,#eo-body [data-state=triggered]').count(),0);
    assert.equal(await page.locator('#eo-alerts').isVisible(),false);
    assert.equal(earlyRefused,0,'the owner\u2019s page asked without the key');
    assert.deepEqual(errors,[]);
    console.log('Early Opportunities browser tests passed (owner only)');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
