const fs=require('node:fs'),http=require('node:http'),path=require('node:path');
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const learning={"score":{"2":{"graded":11,"mornings":8,"t":null,"better":0.26,"active":true,"said":27.4,"was":27.0,"original":{"order":0.6521,"top":-0.639},"learned":{"order":0.6545,"top":-0.4164}},"5":{"graded":8,"mornings":70,"t":2.3,"better":0.19,"active":true,"said":28.4,"was":25.4,"original":{"order":0.6421,"top":-1.8142},"learned":{"order":0.6429,"top":0.372}},"10":{"graded":4,"mornings":70,"t":-2.4,"better":-0.32,"active":false,"said":19.6,"was":15.2,"original":{"order":0.6948,"top":2.573},"learned":{"order":0.6874,"top":-2.759}},"20":{"graded":0,"mornings":0,"t":null,"better":null,"active":true},"60":{"graded":0,"mornings":0,"t":null,"better":null,"active":true}},"diary":[{"day":"2026-12-18","items":[{"n":10,"morning":"2026-12-07","said":18.63,"was":14.65,"count":710,"top":-2.759},{"n":2,"morning":"2026-12-17","said":27.06,"was":36.83,"count":695,"top":2.037}]},{"day":"2026-12-17","items":[{"n":10,"morning":"2026-12-04","said":19.58,"was":15.23,"count":709,"top":-1.616},{"n":5,"morning":"2026-12-11","said":26.81,"was":24.47,"count":707,"top":-3.668},{"n":2,"morning":"2026-12-16","said":26.47,"was":23.23,"count":706,"top":0.727}]},{"day":"2026-12-16","items":[{"n":10,"morning":"2026-12-03","said":19.55,"was":14.47,"count":712,"top":-3.608},{"n":5,"morning":"2026-12-10","said":27.2,"was":19.5,"count":718,"top":1.857},{"n":2,"morning":"2026-12-15","said":26.37,"was":15.23,"count":696,"top":1.166}]}],"students":[{"inputs":{"2":[["atr_pct",40.6],["atr5_pct",30.8],["market_pct",4.7]],"5":[["atr_pct",44.8],["atr5_pct",21.5],["market_pct",5.7]],"10":[["atr_pct",39.8],["atr5_pct",15.5],["down_rms",8.2]],"20":[["atr_pct",47.5],["atr5_pct",13.2],["down_rms",5.7]],"60":[["atr_pct",53.2],["atr5_pct",9.2],["upside_pct",8.6]]},"sessions":2522,"first":"2017-01-02","added":{"2":700,"5":701,"10":712,"20":690,"60":640},"rows":{"2":1022138,"5":1018450,"10":1012367,"20":1000334,"60":953488},"through":"2026-12-01","trained":"2026-12-07T08:00:00+05:30"}],"nights":1,"missed":["2026-12-14"],"saved":13,"proof":60,"through":"2026-12-01","using":"2026-12-01"};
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
if(!process.env.QR_SAMPLE){
  const rows=data.rows.slice(0,3).map(r=>({symbol:r.symbol,stop:6.2,weight:8,mean:.8,p:{10:35,20:20,35:8,50:2}}));
  data.strategy={market:true,week:1.2,breadth:56,plans:Object.fromEntries([5,10,60].map(n=>[n,{rows,count:3}]))};
  data.catalysts={version:'cat-2026-1',asof:'2026-12-18',ai_enabled:false,
    counts:{total:2,high:1,watch:0,caution:1,orders:1,results:0,transformation:0,concalls:0,policy:0,deals:1},
    items:[
      {symbol:'A&B',name:'India <Test>',sector:'Software',close:120,change_pct:2.5,week_pct:4.2,month_pct:9.1,
       turnover_cr:50,atr_pct:3,stop_pct:6,score:82,tier:'high',horizon:'15–30 sessions',
       primary_kind:'order',primary_label:'Order win',families:['order','delivery'],
       pillars:{materiality:32,smart_money:20,hygiene:20,risk:0},
       triggers:[{kind:'order',label:'Order win',points:32,text:'Order ₹300 Cr · 26% of trailing sales',url:'https://nsearchives.nseindia.com/o.pdf'}],
       red_flags:[],facts:{roce_pct:22,cfo_to_pat:0.95,debt_equity_x:0.2,pledge_pct:0},
       thesis:'Order win backed by strong cash conversion.',ai_note:null,read_by:'CA rules'},
      {symbol:'SHARE1',name:'India <Test>',sector:'Software',close:121,change_pct:-1,week_pct:22,month_pct:38,
       turnover_cr:15,atr_pct:4,stop_pct:8,score:18,tier:'caution',horizon:'15–30 sessions',
       primary_kind:'caution',primary_label:'Red flag',families:[],
       pillars:{materiality:0,smart_money:0,hygiene:0,risk:-30},
       triggers:[{kind:'caution',label:'Red flag',points:-24,text:'Regulatory caution <script>',url:'javascript:alert(1)'}],
       red_flags:['Regulatory caution','Already ran up before news'],facts:{},
       thesis:'Watch out: Regulatory caution.',ai_note:null,read_by:'CA rules'}
    ],
    scorecard:{version:'cat-2026-1',frozen_days:2,terms:{5:{count:2,verified:2,win_pct:50,avg_net:1.4,by_kind:[{kind:'order',label:'Order win',verified:2,win_pct:50,avg_net:1.4}]},20:{count:0,verified:0,win_pct:null,avg_net:null,by_kind:[]},60:{count:0,verified:0,win_pct:null,avg_net:null,by_kind:[]}}}};
  data.ledger={learning,days:0,version:"test",books:{plans:{60:{pending:null,closed:0}}},stats:Object.fromEntries([2,5,10,20,60].map(n=>[n,{verified:0,hits:0,missing:0,all_count:0,rows:[]}]))};
}
if(!process.env.QR_SAMPLE){
  data.rows[0].loss='loss-making'; data.rows[1].loss=false;
  data.spring={version:'spring-1',level:20,hold:20,by_range:[[2.2,20.1,15],[5.3,48.1,44.1]],mornings:9,open:false,
    study:{baskets:20,average:4.2,up:65,at_10:30,worst:-11.2,nifty500:1.6,crash:-40.2,touched:60.3,any_touched:35,any_day:.29},
    live:{baskets:1,average:1.2,up:100,at_10:0,touched:50},
    latest:{asof:'2026-12-18',breadth:27.3,week:45.4,signal:false,rows:['A&B','SHARE1','OTHER'].map((symbol,i)=>({symbol,name:'India <Test>',close:120+i,range:6.1,year:80.5,high:-4.2}))},
    baskets:[{day:'2026-11-18',saved:'2026-11-18T06:31:00+05:30',breadth:17.5,picks:['A&B','LOCKED'],
      result:{sessions:20,done:true,void:false,end:'2026-12-16',net:1.2,index:.4,rows:[{symbol:'A&B',entry:120,net:2.4,peak:12.5},{symbol:'LOCKED',entry:null,net:null,peak:null}]}}]};
  const report=JSON.parse(fs.readFileSync('backend/rebound_study.json'));
  data.rebound={threshold:10,breadth:9.1,count:100,discount:2,target:10.49,cost:.49,stop:8,history:report.history,
    plans:Object.fromEntries([10,20].map(n=>[n,{...report.limit[n],recovery:report.plans[n].test,
      rows:n===10?[]:[{symbol:'A&B',close:100,limit:98,week:-4,atr:4.6}],
      paper:n===10?null:{recent:[],saved:null,pending:null,trades:0,unknown:0,unfilled:0}}]))};
  data.twenty={session:data.session,asof:data.asof,observed:'2026-12-21T08:55:00+05:30',saved:'2026-12-21T08:55:01+05:30',
    coverage:{delivery:'15 of 15 shares',news:'ready',policy:'2 recent items'},screened:153,eligible:31,
    rows:Array.from({length:15},(_,i)=>({symbol:i?'SHARE'+i:'A&B',name:'India <Test>',sector:'Capital Goods',
      drivers:['momentum','delivery','policy'],price_p:24-i,change:2,week:3,close:250,atr:4,delivery:62,multiple:2.1,repeat:3,
      quantum:.27,risks:[],buyers:[{client:'Fund <script>',at:'2026-12-18',side:'buy',value_cr:3,institutional:true}],
      events:[{at:'2026-12-18',text:'Order win',url:'javascript:alert(1)'}],
      policies:[{at:'2026-12-16',text:'SHANTI Act · Possible nuclear link',url:'https://www.pib.gov.in/'}]})),
    learning:{saved:2,terms:{1:{count:12,through:'2026-12-18'},20:{count:0,days:0}},changes:[],performance:{}}};
  const record=JSON.parse(fs.readFileSync('backend/quantum_events.json')).record;
  const share=(symbol,extra)=>({symbol,name:'India <Test>',close:120,move:4.2,react:1.3,lead:1.6,cost:.49,labels:['Order win'],
    filings:[{at:'2026-12-18T11:20:00',text:'Order <script>',url:'javascript:alert(1)'}],...extra});
  data.news={status:'ready',asof:'2026-12-18',session:'2026-12-21',term:60,events:86,days:9,learned:{5:310,20:0,60:0},record,through:'2026-12-24',
    five:[share('A&B'),share('SHARE1')],warned_count:1,warned:[share('SHARE2',{move:-7.1,react:-2,labels:['Quarterly results'],fell:'2026-12-17'})],
    lessons:[{kind:'order',label:'Order win',seen:4000,good:.33,bad:.56,change:.02}],
    live:{mornings:9,picks:40,finished:0,up:0,graded:0,proof:240,t:null,proven:false,net:null,ahead:null,rows:[],
      warned:{5:{count:22,lead:-.9,behind:61},20:{count:0,lead:null,behind:null},60:{count:0,lead:null,behind:null}}}};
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
    if(u.pathname==='/ideas/quantum/desk'){
     const ok=route.request().headers()['x-admin-key']==='good';
     return route.fulfill({status:ok?200:401,headers:{'access-control-allow-origin':'*','access-control-allow-headers':'x-admin-key'},json:ok?deskData:{detail:'key'}});
    }
    return route.fulfill({headers:{'access-control-allow-origin':'*'},json:u.pathname==='/ideas/quantum'?data:{}});
   });
   const url='http://127.0.0.1:'+server.address().port+'/index.html#ideas/quantum';
   await page.goto(url);
   const q=page.locator('#view-quantum');
   await q.locator('.qr-today').waitFor();
   const tab=async k=>q.locator('.qr-tabs [data-page="'+k+'"]').click();
   const move=async k=>{
     await tab('tools');
     assert.equal(await q.locator('.qr-directory button').count(),19);
     await q.locator('.qr-directory [data-page="'+k+'"]').click();
   };
   const capture=async k=>{
     await page.evaluate(()=>window.scrollTo(0,0));
     await page.waitForTimeout(750);
     await page.screenshot({path:path.join(out,k+'-'+width+'.png')});
     assert.doesNotMatch(await q.innerText(),/undefined|NaN|Infinity/);
     assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth)<=width,'overflow in '+k);
   };
   assert.equal(await q.locator('.qr-tabs button').count(),5);
   assert.equal(await q.locator('.qr-candidate[open]').count(),0);
   await capture('today');
   if(!process.env.QR_SAMPLE){
     await tab('upmove');
     const text=await q.innerText();
     for(const t of ['No signal yet.','It needs 20% or lower.','Loss-making','Profitable','Not checked','Could not be bought','+12.50%'])assert.ok(text.includes(t),t);
     await capture('upmove');
     await q.screenshot({path:path.join(out,'upmove-full-'+width+'.png')});
     await tab('today');
   }
   if(!process.env.QR_SAMPLE){
     await tab('rebound');
     await q.getByText('Paper preview',{exact:true}).waitFor();
     await q.getByText('A&B',{exact:true}).waitFor();
     await q.locator('[data-fold="rebound-evidence"] summary').click();
     await capture('rebound');
     await q.locator('[data-opt="rebound"]').selectOption('10');
     await q.getByText('Historical replay',{exact:true}).waitFor();
     assert.equal(await q.locator('[data-fold="rebound-paper"]').count(),0);
     await capture('rebound10');
     await tab('today');
     assert.equal(await q.locator('.qr-twenty').count(),5);
     for(const k of [10,15,5]){
       await q.locator('[data-count="'+k+'"]').click();
       assert.equal(await q.locator('.qr-twenty').count(),k);
     }
     await q.locator('.qr-twenty summary').first().click();
     await q.getByText('Fund <script>',{exact:true}).first().waitFor();
     await q.getByText(/SHANTI Act/).first().waitFor();
     assert.equal(await q.locator('a[href^="javascript"]').count(),0);
     await capture('expanded');
     await tab('learned');
     await q.getByText(/first full result/).waitFor();
     await capture('forward');
     await tab('today');
     await q.locator('[data-page="newsTrial"]').click();
     await q.getByText('Nothing proven to buy today').waitFor();
     await q.locator('.qr-candidate summary').first().click();
     await q.getByText(/Shares that did this on their results trailed/).waitFor();
     await q.locator('[data-fold="five-A&B"] summary').click();
     await q.getByText(/one in twenty of these lost/).first().waitFor();
     assert.equal(await q.locator('a[href^="javascript"]').count(),0);
     await page.screenshot({path:path.join(out,'today-full-'+width+'.png'),fullPage:true});
     await q.locator('[data-page="newsLessons"]').click();
     await q.getByText('What did hold up',{exact:true}).waitFor();
     await q.locator('[data-fold="kinds"] summary').click();
     await capture('learned');
     await page.screenshot({path:path.join(out,'learned-full-'+width+'.png'),fullPage:true});
     // A failed read says so, and never looks like a quiet day.
     const kept=data.news;data.news={...kept,status:'unavailable'};
     await q.getByLabel('Refresh research').click();
     await tab('today');
     await q.locator('[data-page="newsTrial"]').click();
     await q.getByText(/could not be read/).waitFor();
     data.news=kept;
     await q.getByLabel('Refresh research').click();
     await q.getByText('Nothing proven to buy today').waitFor();
     await move('catalysts');
     await q.getByText('Read this first',{exact:true}).waitFor();
     await q.locator('.qr-candidate summary').first().click();
     await q.getByText('Order win backed by strong cash conversion.').waitFor();
     assert.equal(await q.locator('a[href^="javascript"]').count(),0);
     await capture('catalysts');
   }
   await move('screen');
   await q.getByText('3 shares passed').waitFor();
   await q.locator('.qr-candidate summary').first().click();
   await q.locator('.qr-explain [data-pin]').first().click();
   await q.locator('.qr-explain').first().getByText('Remove from basket').waitFor();
   await q.locator('[data-opt="plan"]').selectOption('60');
   await q.locator('.qr-candidate summary').first().click();
   await q.getByText(/Estimated chance of two consecutive/).first().waitFor();
   await q.locator('.qr-candidate').first().locator('[data-example="entry"]').fill('100');
   await q.locator('.qr-candidate').first().locator('[data-example="peak"]').fill('150');
   assert.match(await q.locator('output').first().innerText(),/Trailing stop .*120.00/);
   await move('results');
   await q.locator('.qr-performance').waitFor();
   await q.locator('[data-opt="plan"]').selectOption('10');
   await q.getByText('-2.49%',{exact:true}).first().waitFor();
   await capture('results');
   await q.locator('[data-fold="log"] summary').click();
   const pathDownload=page.waitForEvent('download');
   await q.locator('[data-path-csv]').click();
   assert.match((await pathDownload).suggestedFilename(),/paper-study-10/);
   await q.locator('[data-opt="plan"]').selectOption('60');
   await move('journal');
   await q.getByText('Forward paper trades',{exact:true}).waitFor();
   await capture('journal');
   await move('lessons');
   await q.getByText('Price model lessons',{exact:true}).waitFor();
   await q.getByText('Original is back in use').waitFor();
   await q.getByText('Learning is ahead').waitFor();
   await q.getByText(/No forecast was saved before 09:15/).waitFor();
   await capture('lessons');
   await tab('tools');
   await capture('tools');
   await move('rank');
   await q.getByText('lost 0.38% a trade on average').waitFor();
   assert.equal(await q.getByText('mean net').count(),0);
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
    if(k==='weights'){
      await q.locator('[data-opt="method"]').selectOption('parity');
      const firstWeight=await q.locator('table tbody tr').first().locator('td').nth(1).innerText();
      assert.ok(parseFloat(firstWeight)>=1,'Portfolio Lab weight must display in % not 100x too small: '+firstWeight);
      await q.locator('[data-opt="method"]').selectOption('growth');
    }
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
   // The Quant Desk: hidden without the owner's key (19 tools above), working with it, gone when refused.
   await page.evaluate(()=>localStorage.setItem('altaha-admin-key','good'));
   await page.goto(url);
   await q.locator('.qr-today').waitFor();
   await tab('tools');
   assert.equal(await q.locator('.qr-directory button').count(),20);
   await q.locator('.qr-directory [data-page="desk"]').click();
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
