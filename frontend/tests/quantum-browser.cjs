const fs=require('node:fs'),http=require('node:http'),path=require('node:path');
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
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
if(!process.env.QR_SAMPLE){
  const rows=data.rows.slice(0,3).map(r=>({symbol:r.symbol,stop:6.2,weight:8,mean:.8,p:{10:35,20:20,35:8,50:2}}));
  data.strategy={market:true,week:1.2,breadth:56,plans:Object.fromEntries([5,10,60].map(n=>[n,{rows,count:3}]))};
  data.ledger={days:0,version:"test",books:{plans:{60:{pending:null,closed:0}}},stats:Object.fromEntries([2,5,10,20,60].map(n=>[n,{verified:0,hits:0,missing:0,all_count:0,rows:[]}]))};
}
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
    return route.fulfill({headers:{'access-control-allow-origin':'*'},json:u.pathname==='/ideas/quantum'?data:{}});
   });
   const url='http://127.0.0.1:'+server.address().port+'/index.html#ideas/quantum';
   await page.goto(url);
   const q=page.locator('#view-quantum');
   await q.locator('.qr-today').waitFor();
   const tab=async k=>q.locator('.qr-tabs [data-page="'+k+'"]').click();
   const move=async k=>{
     await tab('tools');
     assert.equal(await q.locator('.qr-directory button').count(),14);
     await q.locator('.qr-directory [data-page="'+k+'"]').click();
   };
   const capture=async k=>{
     await page.evaluate(()=>window.scrollTo(0,0));
     await page.waitForTimeout(750);
     await page.screenshot({path:path.join(out,k+'-'+width+'.png')});
     assert.doesNotMatch(await q.innerText(),/undefined|NaN|Infinity/);
     assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth)<=width,'overflow in '+k);
   };
   assert.equal(await q.locator('.qr-tabs button').count(),4);
   assert.equal(await q.locator('.qr-candidate[open]').count(),0);
   await capture('today');
   if(!process.env.QR_SAMPLE)await q.getByText('3 shares passed').waitFor();
   await q.locator('.qr-candidate summary').first().click();
   await q.locator('.qr-explain [data-pin]').first().click();
   await q.locator('.qr-explain').first().getByText('Remove from basket').waitFor();
   await q.locator('[data-opt="plan"]').selectOption('60');
   await q.locator('.qr-candidate summary').first().click();
   await q.getByText(/Estimated chance of two consecutive/).first().waitFor();
   await q.locator('.qr-candidate').first().locator('[data-example="entry"]').fill('100');
   await q.locator('.qr-candidate').first().locator('[data-example="peak"]').fill('150');
   assert.match(await q.locator('output').first().innerText(),/Trailing stop .*120.00/);
   await tab('results');
   await q.locator('.qr-performance').waitFor();
   await q.locator('[data-opt="plan"]').selectOption('10');
   await q.getByText('-2.49%',{exact:true}).first().waitFor();
   await capture('results');
   await q.locator('[data-fold="log"] summary').click();
   const pathDownload=page.waitForEvent('download');
   await q.locator('[data-path-csv]').click();
   assert.match((await pathDownload).suggestedFilename(),/paper-study-10/);
   await q.locator('[data-opt="plan"]').selectOption('60');
   await tab('journal');
   await q.getByText('Forward paper trades',{exact:true}).waitFor();
   await capture('journal');
   await tab('tools');
   await capture('tools');
   await move('rank');
   await q.locator('.qr-rank').nth(1).click();
   await q.locator('[data-opt="n"]').selectOption('5');
   assert.equal(await q.locator('[data-opt="n"]').inputValue(),'5');
   await q.locator('#qr-search').fill('zzzzzz');
   await q.getByText('No eligible share matches your search.').waitFor();
   await q.locator('#qr-search').fill('');
   if(width<500)assert.equal(await q.locator('.qr-draw').first().evaluate(el=>getComputedStyle(el).animationName),'none');
   for(const k of ['rank','market','rotation','flow','news','breaks','strategies','exit','weights','replay','validation','models','paper','quantum']){
    await move(k);
    if(k==='replay'){
     await q.locator('[data-fold="assumptions"] summary').click();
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
   await tab('today');
   down=true;
   await q.getByLabel('Refresh research').click();
   await q.getByText('NSE history unavailable').waitFor();
   down=false;
   await q.getByText('Check again').click();
   await q.locator('.qr-today').waitFor();
   assert.deepEqual(errors,[]);
   await context.close();
  }
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exit(1);});
