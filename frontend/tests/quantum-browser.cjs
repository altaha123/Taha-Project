const fs=require('node:fs'),http=require('node:http'),path=require('node:path');
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const deskData={status:'ready',asof:'2026-12-18',session:'2026-12-21',through:'2026-11-17',version:'t',rule:{size:25,keep:75,review:20,cost:.49,move:10},saved:null,frozen:2,
  proof:{'2022-26':{year:15.7,nifty500_year:9.9,average_share_year:12.7,worst_fall:-31.7,months_up:66.8,months_over_10:3.7,t_vs_average:.74},risk:{up:{said:36,happened:36},down:{said:30.1,happened:30.7}}},
  settled:{mornings:1,cases:600,up_said:35,up_was:33,down_said:30,down_was:31,top:1.2,average:.8},
  paper:{curve:[['2026-12-17',100.4,100.1,null],['2026-12-18',101.2,99.6,null]],reviews:[{day:'2026-12-17',held:['D&G','GONE'],replaced:100}]},
  rows:Array.from({length:14},(_,i)=>({symbol:i?'DESK'+i:'D&G',name:'Desk <b>',close:100+i,rank:i+1,up:40-i,down:30-i,momentum:90,linear:80,trees:70,held:!i}))};
const root=path.resolve('frontend'), out=path.resolve('test-results/quantum');
fs.mkdirSync(out,{recursive:true});
const server=http.createServer((req,res)=>{
  const file=path.resolve(root,'.'+new URL(req.url,'http://localhost').pathname);
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||fs.statSync(file).isDirectory())return res.writeHead(404).end();
  res.setHeader('Content-Type',({'.html':'text/html','.css':'text/css','.js':'text/javascript','.json':'application/json'})[path.extname(file)]||'application/octet-stream');
  res.end(fs.readFileSync(file));
});
const data=process.env.QR_SAMPLE?JSON.parse(fs.readFileSync(process.env.QR_SAMPLE)):
  {status:'ready',asof:'2026-12-18',session:'2026-12-21',regime:{state:'Mixed market',shift:0,track:Array.from({length:20},(_,i)=>[i/20,i+40,20,50,30])},
   sources:{delivery:'ready',deals:'ready'},ledger:null,lists:{Momentum:['A&B']},sectors:[{name:'Software',count:8,lead:'A&B',week:1,breadth:56,shift:1.2}],
   rows:Array.from({length:8},(_,i)=>({symbol:i?'SHARE'+i:'A&B',name:'India <Test>',sector:'Software',close:120+i,delivery:52,delivered:1.2,volume_pressure:.1,
     events:[{kind:'filing',at:'2026-12-17',text:'Order <script>',url:'javascript:alert(1)'}],market_pct:1,turnover_cr:50,atr_pct:3,change_pct:i-2,volume_x:1.7,relative_pct:1,
     stats:{},trace:Array.from({length:20},(_,j)=>Math.sin(j+i)*2),levels:Object.fromEntries([2,5,10,20,60].map(n=>[n,{rank:i+1,p:45-i,mean:1,tail:-9}]))}))};
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
 try{
  for(const width of [1360,390]){
   const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:width<500?'reduce':'no-preference'});
   await context.addInitScript(()=>localStorage.setItem('altaha-guide-dismissed','1'));
   const page=await context.newPage(),errors=[];
   page.setDefaultTimeout(7500);
   page.on('pageerror',e=>{console.log(e.message);errors.push(e.stack);});
   let down=false;
   await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.hostname==='127.0.0.1')return route.continue();
    if(u.pathname==='/ideas/quantum'&&down)return route.abort();
    if(route.request().resourceType()==='font')return route.abort();
    if(u.pathname==='/ideas/quantum/desk'){
     const ok=route.request().headers()['x-admin-key']==='good';
     return route.fulfill({status:ok?200:401,headers:{'access-control-allow-origin':'*','access-control-allow-headers':'x-admin-key'},json:ok?deskData:{detail:'key'}});
    }
    return route.fulfill({headers:{'access-control-allow-origin':'*'},json:u.pathname==='/ideas/quantum'?data:{}});
   });
   const url='http://127.0.0.1:'+server.address().port+'/index.html#ideas/quantum';
   await page.goto(url);
   const q=page.locator('#view-quantum');
   await q.locator('.qr-feature').waitFor();
   const desk=await q.locator('.qr-rail').isVisible();
   const move=async k=>{if(desk)await q.locator('.qr-rail [data-page="'+k+'"]').click();else await q.locator('[data-opt="page"]').selectOption(k);};
   assert.equal(await q.locator('.qr-rail button').count(),14);
   await q.getByText('lost 0.38% a trade on average').waitFor();
   assert.equal(await q.getByText('mean net').count(),0);
   await q.locator('.qr-rank').nth(1).click();
   await q.locator('.qr-terms [data-term="5"]').click();
   assert.equal(await q.locator('.qr-terms [data-term="5"]').getAttribute('aria-pressed'),'true');
   await q.locator('#qr-search').fill('zzzzzz');
   await q.getByText('No eligible share matches your search.').waitFor();
   await q.locator('#qr-search').fill('');
   if(width<500)assert.equal(await q.locator('.qr-draw').first().evaluate(el=>getComputedStyle(el).animationName),'none');
   for(const k of ['rank','market','rotation','flow','news','breaks','strategies','exit','weights','replay','validation','models','paper','quantum']){
    await move(k);
    if(k==='replay'){
     await q.locator('[data-opt="mode"]').selectOption('trail');
     await q.locator('[data-num="budget"]').fill('420000');
     await q.locator('[data-num="budget"]').press('Enter');
     await q.locator('[data-stress]').check();
     const download=page.waitForEvent('download');
     await q.locator('[data-export]').click();
     assert.match((await download).suggestedFilename(),/Altaha-5/);
    }
    if(k==='news')assert.equal(await q.locator('a[href^="javascript"]').count(),0);
    if(k==='quantum')await q.getByText('QAOA simulation',{exact:true}).waitFor();
    if(k==='weights')await q.locator('[data-opt="method"]').selectOption('growth');
    if(k==='rank'||k==='quantum'||k==='replay'||k==='models'){
     await page.evaluate(()=>window.scrollTo(0,0));
     await page.waitForTimeout(550);
     await page.screenshot({path:path.join(out,k+'-'+width+'.png')});
    }
    assert.doesNotMatch(await q.innerText(),/undefined|NaN|Infinity/);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth)<=width,'overflow in '+k);
    console.log(width,k);
   }
   await move('rank');
   down=true;
   await q.getByLabel('Refresh research').click();
   await q.getByText('NSE history unavailable').waitFor();
   down=false;
   await q.getByText('Check again').click();
   await q.locator('.qr-feature').waitFor();
   // The Quant Desk: hidden without the owner's key (14 tools above), working with it, gone when refused.
   await page.evaluate(()=>localStorage.setItem('altaha-admin-key','good'));
   await page.goto(url);
   await q.locator('.qr-feature').waitFor();
   await move('desk');
   await q.getByText('Scorecard',{exact:true}).waitFor();
   await q.getByText('Held, but not ranked today: GONE.').waitFor();
   await q.locator('#qr-desk-search').fill('desk1');
   assert.equal(await q.locator('#qr-desk-rows tbody tr').count(),5);
   await q.locator('#qr-desk-search').fill('');
   assert.equal(await q.locator('#qr-desk-rows tbody tr').count(),10);
   assert.doesNotMatch(await q.innerText(),/undefined|NaN|Infinity/);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth)<=width,'overflow in desk');
   await page.evaluate(()=>window.scrollTo(0,0));
   await page.screenshot({path:path.join(out,'desk-'+width+'.png'),fullPage:true});
   await page.evaluate(()=>localStorage.setItem('altaha-admin-key','bad'));
   await q.getByLabel('Refresh research').click();
   await q.getByText('The Quant Desk needs the admin key on this device.').waitFor();
   assert.equal(await page.evaluate(()=>localStorage.getItem('altaha-admin-key')),null);
   assert.deepEqual(errors,[]);
   await context.close();
  }
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exit(1);});
