/* Altaha • Quantum Research. External data is encoded at the rendering boundary. */
(function(){
  'use strict';
  const Q=window.AltahaQuantumMath, host=document.getElementById('view-quantum');
  const api=typeof API_BASE!=='undefined'?API_BASE:'https://taha-project.onrender.com';
  const s={page:new URLSearchParams(location.search).get('rebound')==='20'?'rebound':'today',rebound:20,count:5,plan:5,n:10,selected:'',budget:1000000,size:10,cost:.49,stop:5,mode:'fixed',stress:false,
    method:'parity',risk:2,penalty:.5,depth:2,section:'Momentum',catFilter:'all',basket:[],search:'',limit:10,
    daily:null,desk:null,deskSearch:'',study:null,on:false,entry:0,high:0,offset:0};
  const target={2:3,5:5,10:10,20:15,60:25};
  // What the daily first three made on average, 2024 to 18 Dec 2026, after 0.49% costs.
  // From quantum-study.json; quantum-math.test.js fails if the two part.
  const topThree={2:-1.16,5:-0.7,10:-0.38,20:-0.68,60:-2.63};
  // The same test for the model that trains again on new results (research/quantum-daily.json, 'fresh').
  const topLearned={2:-1.25,5:-0.54,10:0.04,20:0.15,60:-3.19};
  const taught=()=>!!s.daily?.ledger?.learning?.using&&s.daily.ledger.learning.score[s.n].active;
  const names={newsTrial:'News trial',newsLessons:'News results',rank:'All share forecasts',market:'Market regime',rotation:'Sector rotation',flow:'Accumulation',
    news:'Business events',catalysts:'Filing scorecard',screen:'Price screen',results:'Price screen backtest',journal:'Price screen paper trades',lessons:'Price model lessons',breaks:'Breakout signals',strategies:'Seven strategies',exit:'Exit planner',
    weights:'Portfolio lab',replay:'Backtesting',validation:'Validation',models:'Model comparison',
    paper:'Original forecast record',quantum:'Quantum lab',desk:'Quant Desk'};
  const groups=[['Explore','catalysts','news','rank','market','rotation','flow'],['Plan','screen','breaks','strategies','exit','weights'],
    ['Test','results','journal','lessons','replay','validation','models','paper','quantum']];
  // The Quant Desk is the owner's: the tool shows only on a device that holds the admin key,
  // and the server refuses the route without it.
  const ownerKey=()=>{try{return localStorage.getItem('altaha-admin-key')||'';}catch(_){return '';}};
  const directory=()=>ownerKey()?[['Owner','desk'],...groups]:groups;
  const glyphs={
    catalysts:'M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h3',screen:'M3 5h18l-7 8v6l-4 2v-8Z',results:'M3 20h18M5 16l5-6 4 3 6-8',
    journal:'M5 3h12a2 2 0 0 1 2 2v16H7a2 2 0 0 1-2-2zM9 8h6m-6 4h6',lessons:'m2 9 10-5 10 5-10 5Zm4 2v5q6 5 12 0v-5',
    rank:'M4 5h16M4 12h11M4 19h6', market:'M2 13h5l3-9 4 16 3-7h5',rotation:'M12 3a9 9 0 1 0 9 9H12ZM15 2v7h7a8 8 0 0 0-7-7Z',
    flow:'M4 20v-5m5 5V8m5 12V4m5 16V9',news:'M5 3h11l4 4v14H5zM9 9h4m-4 4h7m-7 4h5',
    breaks:'M2 17l6-6 4 4 9-11m-6 0h6v6M3 7h4',strategies:'m2 7 10-5 10 5-10 5Zm0 5 10 5 10-5M2 17l10 5 10-5',
    exit:'M11 4H4v16h7m-2-8h12m-5-5 5 5-5 5',weights:'M3 8h18v12H3zm5 0V4h8v4M3 13h18m-10-1h2v3h-2z',
    replay:'M3 12a9 9 0 1 1 3 7M3 5v7h6m3-5v6l3 2',validation:'m12 2 8 3v6q0 7-8 11-8-4-8-11V5Zm-4 9 3 3 5-6',
    models:'M3 5h18v14H3zM7 15v-4m5 4V8m5 7v-2',paper:'M6 4h12v17l-3-2-3 2-3-2-3 2zm3 4h6m-6 4h6m-6 4h3',
    desk:'M3 20h18M6 16v-5m6 5V4m6 12V8',
    quantum:'M4 4C-2 10 16 24 20 20S9 0 4 4ZM4 20C0 15 15 0 20 4S10 25 4 20ZM11 12h2'
  };
  const esc=v=>String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num=(v,d=1)=>v==null||!Number.isFinite(+v)?'—':(+v).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
  const pct=(v,d=1)=>v==null?'—':num(v,d)+'%';
  const sign=v=>v==null?'—':(v>0?'+':'')+pct(v,2);
  const money=(v,d=0)=>v==null?'—':'₹'+num(v,d);
  const day=v=>v?new Date(v.slice(0,10)+'T00:00:00Z').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}):'—';
  const tone=v=>v>0?'qr-up':v<0?'qr-down':'';
  const val=v=>'<span class="'+tone(v)+'">'+sign(v)+'</span>';
  const icon=k=>'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.65" aria-hidden="true"><path d="'+glyphs[k]+'"/></svg>';
  const head=(title,caption)=>'<div class="qr-head"><h2>'+title+'</h2><p>'+caption+'</p></div>';
  const note=t=>'<p class="qr-note">'+t+'</p>';
  const empty=t=>'<div class="qr-empty">'+t+'</div>';
  const btn=(attr,txt,on=false)=>'<button type="button" '+attr+' class="qr-btn'+(on?' chosen':'')+'">'+txt+'</button>';
  const jump=(key,label)=>btn('data-page="'+key+'"',label||names[key]);
  const legend=(...items)=>'<div class="qr-legend">'+items.map(t=>'<span>'+t+'</span>').join('')+'</div>';
  const kpis=items=>'<div class="qr-kpis">'+items.map(([k,v])=>'<div><span>'+k+'</span><strong>'+v+'</strong></div>').join('')+'</div>';
  const card=(title,content,extra='')=>'<section class="qr-card '+extra+'">'+(title?'<h3>'+title+'</h3>':'')+content+'</section>';
  const table=(headers,rows)=>'<div class="qr-scroll" tabindex="0"><table><thead><tr>'+headers.map(t=>'<th scope="col">'+t+'</th>').join('')+
    '</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(t=>'<td>'+t+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
  const meter=(v,gold=false)=>'<span class="qr-meter"><i class="'+(gold?'qr-amber':'')+'" style="width:'+Math.max(0,Math.min(100,v))+'%"></i></span>';
  const choose=(key,options)=>'<select aria-label="'+esc(key)+'" data-opt="'+key+'">'+Object.entries(options).map(([v,t])=>'<option value="'+esc(v)+'"'+(String(s[key])===v?' selected':'')+'>'+esc(t)+'</option>').join('')+'</select>';
  const input=(id,label,lo,hi,step=1)=>'<label>'+label+'<input type="number" inputmode="decimal" data-num="'+id+'" min="'+lo+'" max="'+hi+'" step="'+step+'" value="'+s[id]+'"></label>';
  const ranked=()=>s.daily.rows.slice().sort((a,b)=>a.levels[s.n].rank-b.levels[s.n].rank);
  const focus=()=>s.daily.rows.find(x=>x.symbol===s.selected)||ranked()[0];
  const stock=r=>'<button type="button" class="qr-ticker" data-stock="'+esc(r.symbol)+'">'+esc(r.symbol)+'</button>';
  const returns=r=>r.trace.reduce((a,x)=>a.concat(a[a.length-1]*(1+x/100)),[100]);
  let graphId=0;
  function graph(series,caption,small=false,compare=null,breadth=false,third=null){
    const validThird=third&&third.some(v=>v!=null)?third.map((v,i)=>v==null?series[i]:v):null;
    const all=[...series,...(compare||[]),...(validThird||[])];
    const id='qrFill'+(++graphId),W=small?118:620,H=small?36:152,hi=breadth?100:Math.max(...all),lo=breadth?0:Math.min(...all);
    const x=i=>5+(W-10)*i/Math.max(1,series.length-1),y=v=>H-7-(H-14)*(v-lo)/(hi-lo||1);
    const path=a=>a.map((v,i)=>(i?'L':'M')+x(i).toFixed(2)+' '+y(v).toFixed(2)).join('');
    const line=path(series);
    return '<svg class="qr-graph'+(small?' small':'')+'" role="img" aria-label="'+esc(caption)+'" viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none">'+
      '<defs><linearGradient id="'+id+'" x1="0" y1="0" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".3"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>'+
      (breadth?'<path d="M0 '+y(45)+'H620" stroke="var(--flow-gold)" stroke-dasharray="7 6" stroke-width="1.6"/>':small?'':[.15,.4,.65,.9].map(t=>'<path d="M0 '+H*t+'H620" stroke="currentColor" opacity=".16" stroke-dasharray="3 5"/>').join(''))+
      '<path d="'+line+'L'+(W-5)+' '+H+'H5Z" fill="url(#'+id+')"/>'+
      (compare?'<path d="'+path(compare)+'" class="qr-alt" stroke-width="2" fill="none"/>':'')+
      (validThird?'<path d="'+path(validThird)+'" class="qr-third" stroke-width="1.8" stroke-dasharray="5 4" fill="none"/>':'')+
      '<path pathLength="1" class="qr-draw" d="'+line+'" stroke-width="'+(small?1.6:2.5)+'" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" fill="none"/>'+
      '<circle cx="'+(W-5)+'" cy="'+y(series[series.length-1])+'" r="'+(small?2.6:4)+'" fill="currentColor"/></svg>';
  }

  const pages={today:'Today',upmove:'10% Upmove',rebound:'10% test',learned:'What it learned',tools:'Tools'};
  const plans={5:'5 sessions · +10%',10:'10 sessions · +10%',60:'60 sessions · +20–50%'};
  const fold=(key,title,content)=>'<details data-fold="'+esc(key)+'" class="qr-fold"><summary>'+title+'</summary><div>'+content+'</div></details>';
  const captions={
    rank:'Search every stock by its chance of touching a target.',market:'See how many shares are rising.',
    rotation:'Compare industries and their leaders.',flow:'Check delivery and disclosed deals.',
    news:'Read company announcements.',catalysts:'Fixed points for each filing. Not tested as a buy list.',
    screen:'The older screen from 21 sessions of prices.',results:'What the price screen would have made.',
    journal:'Follow its simulated ₹10 lakh accounts.',lessons:'How the nightly price models are doing.',breaks:'Inspect volatility and price trends.',
    strategies:'Compare Beta and six other screens.',exit:'Try different prices and stop distances.',
    weights:'Build a basket and test position sizes.',replay:'Change the original entry and exit assumptions.',
    validation:'Stress test the original strategy.',models:'Compare nine forecasting methods.',
    paper:'Review the original daily forecasts.',quantum:'Compare three ways to select a basket.',
    desk:'Follow 25 slow picks, their risks and the live record.'
  };
  function navigation(){
    const main=s.page in pages?s.page:'tools';
    const tabs='<nav class="qr-tabs" aria-label="Quantum Research">'+Object.entries(pages).map(([k,title])=>
      '<button type="button" data-page="'+k+'"'+(main===k?' aria-current="page"':'')+'>'+title+'</button>').join('')+'</nav>';
    const select=(key,items,label)=>'<select aria-label="'+label+'" data-opt="'+key+'">'+Object.entries(items).map(([n,t])=>
      '<option value="'+n+'"'+(+n===s[key]?' selected':'')+'>'+t+'</option>').join('')+'</select>';
    const plan=['screen','results','journal'].includes(s.page)?select('plan',plans,'Strategy period'):'';
    let back='';
    if(!(s.page in pages)){
      const term=['rank','strategies','exit','weights','replay','validation','models','paper','quantum'].includes(s.page);
      back='<div class="qr-flex qr-back"><button type="button" data-page="tools">← All tools</button>'+
        (term?select('n',Object.fromEntries(Object.entries(target).map(([n,t])=>[n,n+' sessions · +'+t+'%'])),'Original target'):'')+'</div>';
    }
    return '<div class="qr-navigate">'+tabs+plan+'</div>'+back;
  }
  function tools(){
    return '<div class="qr-directory">'+directory().map(([title,...keys])=>'<section><h2>'+title+'</h2>'+
      keys.map(k=>'<button type="button" data-page="'+k+'">'+icon(k)+'<span><b>'+names[k]+'</b><small>'+captions[k]+'</small></span></button>').join('')+
      '</section>').join('')+'</div>';
  }
  const goal=()=>s.plan===60?20:10;
  const objective=()=>s.plan===60?'Two closes in a row at least 20% above entry before the stop.':'A 10% rise from the opening price before the stop.';
  function rules(){
    return fold('rules','How does the screen work?',
      '<ol><li><b>Check the market.</b> The median five-session return must be at least zero and at least 45% of shares must have risen in the last session.</li>'+
      '<li><b>Estimate the upside.</b> '+objective()+' The model uses the next opening price as entry. Forecasts must reach the top quarter of scores from the calibration period.</li>'+
      '<li><b>Check the cost.</b> A second model groups similar return estimates. Their average after 0.49% trading costs must be positive.</li>'+
      '<li><b>Size the position.</b> Rank qualified shares by target chance, then return forecast and risk-adjusted growth. Limit each share to 12% of capital and budget 0.75% for a stop and costs. A gap can lose more.</li>'+
      '<li><b>Follow the exit.</b> '+(s.plan===60?
        'The stop starts 2.5 average ranges below entry, bounded to 7–15%. After a close at least 20% above entry, it rises to the higher of entry or the highest close less 70% of the original percentage distance. There is no profit cap.':
        'The stop sits 1.7 average ranges below entry, bounded to 4–10%. A target exits at +10%. If both levels are crossed within a daily bar, the stop takes priority after the opening price.')+
      ' Any remaining shares exit at the close of session '+s.plan+'.</li></ol>'+(s.page==='screen'?jump('results','See historical results'):''));
  }
  function illustrate(distance,price,peak){
    if(!Number.isFinite(price)||price<=0)return 'Enter a positive price.';
    const level=price*(1+goal()/100);
    const trailing=s.plan===60&&peak>=level;
    const floor=trailing?Math.max(price,peak*(1-.7*distance/100)):price*(1-distance/100);
    return (trailing?'Trailing stop ':'Initial stop ')+money(floor,2)+' · '+(s.plan===60?'First milestone ':'Target ')+money(level,2);
  }
  function preview(item,r){
    const g=goal(),long=s.plan===60;
    const exposure=item.weight>0?pct(item.weight,2)+' of paper capital':'Watch only';
    const lead=long?'Chance to hold +20%':'Chance of +10% first';
    const name=esc(r.symbol);
    const why=item.weight>0?'':!s.daily.strategy.market?'The market filter paused new entries.':
      item.mean<=0?'Similar forecasts lost money on average after costs.':'The estimated probability or position size was too low.';
    return '<details class="qr-candidate" data-fold="watch-'+name+'"><summary>'+
      '<span class="qr-identity"><b>'+name+'</b><small>'+esc(r.name)+'</small></span>'+
      graph(returns(r),'Last 20 sessions for '+r.symbol,true)+
      '<span><b>'+money(r.close,2)+'</b><small class="'+tone(r.change_pct)+'">'+sign(r.change_pct)+'</small></span>'+
      '<span><b>'+pct(item.p[g])+'</b><small>'+lead+'</small></span><i aria-hidden="true"></i></summary>'+
      '<div class="qr-explain"><p><b>'+exposure+'</b> · '+objective()+'</p>'+
      (long?'<p>Estimated chance of two consecutive closes at +35% or higher is '+pct(item.p[35])+'. At +50% it is '+pct(item.p[50])+'.</p>':'')+
      (why?note(why):'')+
      '<div class="qr-levels"><span>Initial stop<b>'+pct(item.stop,2)+' below entry</b></span>'+
      '<span>Average net return for similar scores<b>'+val(item.mean)+'</b></span>'+
      '<span>Typical daily range<b>'+pct(r.atr_pct,2)+'</b></span></div>'+
      '<div class="qr-example" data-distance="'+item.stop+'"><div class="qr-controls"><label>Example entry ₹<input data-example="entry" type="number" min=".01" step=".01" value="'+r.close+'" inputmode="decimal"></label>'+
      (long?'<label>Highest close ₹<input data-example="peak" type="number" min=".01" step=".01" value="'+r.close+'" inputmode="decimal"></label>':'')+
      '<output>'+illustrate(item.stop,r.close,r.close)+'</output></div></div>'+
      '<div class="qr-flex"><a class="qr-link" href="stock.html?ticker='+encodeURIComponent(r.symbol)+'">Stock analysis</a>'+
      (s.daily.rows.some(v=>v.symbol===r.symbol)?btn('data-pin="'+name+'"',s.basket.includes(r.symbol)?'Remove from basket':'+ Basket'):note('Outside the basket’s price and liquidity filters.'))+'</div></div></details>';
  }
  function priceScreen(d){
    const a=d.strategy, plan=a?.plans?.[s.plan];
    if(!plan)return empty('The new daily screen is unavailable. The historical test and research tools are still available.')+jump('results','View backtest');
    const count=plan.count,watch=count===0;
    const text=!a.market?'No new positions':watch?'No shares passed':count===1?'One share passed':count+' shares passed';
    const reason=[];
    if(a.week<0)reason.push('The median share fell '+pct(-a.week,2)+' over five sessions.');
    if(a.breadth<45)reason.push('Only '+pct(a.breadth)+' rose last session. The minimum is 45%.');
    const why=!a.market?(reason.join(' ')||'The market fell just below the entry threshold.'):watch?'Market conditions passed. No share cleared both the probability and net return checks.':
      'The market passed both checks. These shares also met the probability and after-cost return thresholds.';
    const items=plan.rows.slice(0,count||3);
    const breadth=d.regime.track.map(t=>t[1]);
    const chart='<div class="qr-breadth"><div class="qr-flex"><span>Shares rising</span><b>'+pct(a.breadth)+'</b></div>'+
      graph(breadth,'Percentage of shares rising each session, with a 45% reference line',false,null,true)+
      '<div class="qr-axis"><span>20 sessions</span><span>45% minimum</span></div></div>';
    const planWarn=s.plan===10?card('Test caution · 10-session plan',
      '<p>In the 2024–2026 test, this 10-session path model returned <b>−2.49% a year</b> (worst drawdown −9.52%). Treat it as a live paper test, not a proven edge.</p>'+
      note('Model: static path-2026-1 (separate from the nightly-retrained legacy touch models under Tools).'),'qr-warn'):
      card('Static price-only model · paper test',
        '<p>This screen uses only 21 sessions of NSE price and volume (static <b>path-2026-1</b>; median start-date CAGR in 2024–2026 was '+
        (s.plan===5?'<b>−0.23%</b>':'<b>−0.43%</b> on 15 trades')+'). It does not read news. Today does.</p>','qr-warn');
    return '<section class="qr-today"><div><div class="qr-cap">Paper screen &nbsp; / &nbsp; '+day(d.session)+'</div><h2>'+text+'</h2>'+
      '<p>'+why+'</p></div>'+chart+'</section>'+planWarn+
      '<section class="qr-shortlist"><div class="qr-flex"><h2>'+(watch?'Watch only':'Paper shortlist')+'</h2><span>'+num(d.rows.length,0)+' NSE shares screened</span></div>'+
      '<p>'+(watch?'The screen assigned no new capital.':'Paper trades follow a separate schedule.')+
      ' Select a share for risks and exit levels.</p><div class="qr-candidates">'+items.map(item=>{
        const r=d.rows.find(r=>r.symbol===item.symbol);
        return r?preview(item,r):'';
      }).join('')+'</div></section>'+rules();
  }

  const source=f=>'<li>'+(f.at?'<b>'+day(f.at)+', '+esc(f.at.slice(11,16))+'</b> · ':'')+esc(f.text)+
    (f.url&&String(f.url).startsWith('https://')?' <a href="'+esc(f.url)+'" target="_blank" rel="noopener noreferrer">Read the filing</a>':'')+'</li>';
  function newsShare(r,n,warned){
    const name=esc(r.symbol),w=n.record.warning,t=n.record.second;
    return '<details class="qr-candidate qr-news" data-fold="'+(warned?'warn-':'five-')+name+'"><summary>'+
      '<span class="qr-identity"><b>'+name+'</b><small>'+esc(r.labels.join(' · '))+'</small></span>'+
      '<span><b>'+money(r.close,2)+'</b><small>Last close</small></span>'+
      '<span><b class="'+tone(r.move)+'">'+sign(r.move)+'</b><small>'+(warned?'Fell '+day(r.fell).slice(0,-5):'vs median share')+'</small></span><i aria-hidden="true"></i></summary>'+
      '<div class="qr-explain"><h3>'+esc(r.name)+'</h3><ul class="qr-facts">'+r.filings.map(source).join('')+'</ul>'+
      (warned?'<p>It lagged the market sharply on the day. Shares that did this on their results trailed the average share by '+pct(-w[5].second.lead,2)+' over the next 5 sessions and '+
          pct(-w[20].second.lead,2)+' over 20, measured on '+num(w[5].second.events,0)+' cases in 2023–2026.</p>'+note(pct(100-w[5].second.behind,0)+' of them beat the average anyway. This is a reason to wait, not a forecast for one share.'):
        '<div class="qr-levels"><span>Expected lead, before costs<b>'+val(r.lead)+'</b></span><span>Trading cost used<b>'+pct(r.cost,2)+'</b></span>'+
        '<span>Exit in the test<b>Close of session '+n.term+'</b></span></div>'+
        '<p><b>Main risk.</b> In 2023–2026, one in twenty of these lost '+pct(-t.worst,0)+' or more. From '+money(r.close,2)+' that is '+money(r.close*(1+t.worst/100),2)+' or lower. The test used no stop.</p>')+
      '<div class="qr-flex"><a class="qr-link" href="stock.html?ticker='+encodeURIComponent(r.symbol)+'">Stock analysis</a>'+
      (s.daily.rows.some(v=>v.symbol===r.symbol)?btn('data-pin="'+name+'"',s.basket.includes(r.symbol)?'Remove from basket':'+ Basket'):note('Outside the basket’s price and liquidity filters.'))+'</div></div></details>';
  }
  const sizePicker=()=>'<div class="qr-flex qr-sizes" role="group" aria-label="Shortlist size">'+[5,10,15].map(n=>
    btn('data-count="'+n+'" aria-pressed="'+(n===s.count)+'"','Top '+n,n===s.count)).join('')+'</div>';
  const datedSource=e=>'<li><b>'+day(e.at)+'</b> · '+esc(e.text)+
    (/^https:\/\//i.test(e.url||'')?' <a class="qr-link" href="'+esc(e.url)+'" target="_blank" rel="noopener noreferrer">Source ↗</a>':'')+'</li>';
  function twentyShare(r,i){
    const sym=esc(r.symbol),reasons=r.drivers.join(' · ')||'Relative rank';
    const buyers=r.buyers.map(b=>'<li><b>'+esc(b.client)+'</b> '+(b.side==='buy'?'bought':'sold')+
      ' a net ₹'+num(b.value_cr,2)+' cr on '+day(b.at)+(b.institutional?' · likely institution by name':'')+
      (b.past?' · '+b.hits+' of '+b.past+' prior observed purchases touched +15%':'')+'</li>').join('');
    const flow=r.delivery==null?'Delivery unavailable':pct(r.delivery)+' delivered'+
      (r.multiple==null?'':' · '+num(r.multiple,2)+'× usual delivered value');
    return '<details class="qr-candidate qr-twenty" data-fold="twenty-'+sym+'"><summary>'+
      '<span class="qr-identity"><b>'+String(i+1).padStart(2,'0')+'　'+sym+'</b><small>'+esc(reasons)+'</small></span>'+
      '<span><b>'+money(r.close,2)+'</b><small>Last close</small></span>'+
      '<span><b class="'+tone(r.week)+'">'+sign(r.week)+'</b><small>Last 5 days</small></span>'+
      '<span><b>'+pct(r.price_p)+'</b><small>Chance of +15%¹</small></span><i aria-hidden="true"></i></summary>'+
      '<div class="qr-explain"><div><h3>'+esc(r.name)+'</h3>'+note(esc(r.sector||'NSE')+' · '+money(r.close,2)+' · '+sign(r.change)+' last session')+'</div>'+
      '<p><b>Why it ranked</b> · '+esc(reasons)+'</p>'+
      '<div class="qr-levels"><span>Delivery<b>'+flow+'</b></span><span>High delivery quantity<b>'+
      (r.repeat==null?'History unavailable':r.repeat+' of 5 sessions')+'</b></span><span>Typical daily range<b>'+pct(r.atr)+'</b></span></div>'+
      '<div><b>Disclosed large trades</b> · <a class="qr-link" href="https://www.nseindia.com/market-data/large-deals" target="_blank" rel="noopener noreferrer">NSE ↗</a>'+(buyers?'<ul class="qr-facts">'+buyers+'</ul>':note('No matching buyer or seller in the available disclosures.'))+
      note('NSE bulk and block deals · Net trades of ₹1 crore or more per client per day. Delivery alone cannot identify a buyer.')+'</div>'+
      '<div><b>Company developments</b>'+(r.events.length?'<ul class="qr-facts">'+r.events.map(datedSource).join('')+'</ul>':note('No matching event in available feeds.'))+'</div>'+
      '<div><b>Government and regulatory policy</b>'+(r.policies.length?'<ul class="qr-facts">'+r.policies.map(datedSource).join('')+'</ul>':note('No specific policy link found.'))+'</div>'+
      '<p><b>Risk</b> · '+esc(r.risks.join(' · ')||'The share could fall before reaching any target.')+' The test has no stop loss.</p>'+
      note('Four-qubit simulation · '+num(r.quantum,3)+' similarity difference. Positive values favour the stronger reference profile. This is a ranking input, not a return.')+
      '<div class="qr-flex"><a class="qr-link" href="stock.html?ticker='+encodeURIComponent(r.symbol)+'">Stock analysis ↗</a>'+
      btn('data-pin="'+sym+'"',s.basket.includes(r.symbol)?'Remove from basket':'+ Basket')+'</div></div></details>';
  }
  function shortlist(d){
    const t=d.twenty;
    if(!t)return empty('The 20-session ranking is unavailable. No older list has been substituted.')+jump('tools','Research tools');
    const rows=t.rows.slice(0,s.count), status=t.saved?'Saved before open · '+esc(t.saved.slice(11,16))+' IST':
        d.opened?'Unrecorded · missed pre-open window':'Preview · locks from 08:55 IST';
    const m=d.strategy;
    const partial=Object.entries(t.coverage).some(([k,v])=>['waiting','unavailable','delayed','stale','no dated records','no recent items'].includes(v)||String(v).startsWith('0 of'));
    return '<section class="qr-today"><div><div class="qr-cap">'+day(t.session)+' · '+status+'</div>'+
      '<h2>20-session shortlist</h2><p>Tracking rises of 10%, 15% and 20% from the opening price. These are research targets. A stock can miss all three.</p></div>'+
      '<dl class="qr-tally"><div><dt>Shares screened</dt><dd>'+num(t.screened,0)+'</dd></div><div><dt>Passed filters</dt><dd>'+num(t.eligible,0)+'</dd></div>'+
      '<div><dt>Market over 5 sessions</dt><dd>'+sign(m?.week)+'</dd></div></dl></section>'+
      '<section class="qr-shortlist"><div class="qr-flex"><h2>Ranked stocks</h2>'+sizePicker()+'</div>'+
      '<p>Machine learning + four-qubit simulation · Paper test only'+(m&&!m.market?' · Weak market, extra caution':'')+'</p>'+
      (partial?note('Some data is missing. Check coverage below before interpreting these ranks.'):'')+
      (rows.length?'<div class="qr-candidates">'+rows.map(twentyShare).join('')+'</div>':empty('No stocks passed the evidence and risk checks.'))+
      (rows.length&&rows.length<s.count?note('Only '+rows.length+' qualified. The list stops here.'):'')+
      note('¹ Price model alone estimates the chance of touching +15% during 20 sessions. The combined rank has no proven hit rate. Open a stock to see buyers, news and risks.')+'</section>'+
      fold('coverage',(partial?'Partial coverage':'Data coverage')+' · '+day(t.observed)+' at '+esc(t.observed.slice(11,16))+' IST',
        table(['Input','At ranking time'],Object.entries(t.coverage).map(([k,v])=>[esc(k),esc(v)]))+
        note('Missing evidence earns no confirmation. A missing feed can also hide risks.'))+
      fold('method20','How does a stock qualify?',
        '<p>We start with liquid NSE stocks, then look for relative strength or supporting business, policy or buying evidence. We exclude flagged disclosures, adverse policy matches, active results warnings and extreme recent run-ups.</p>'+
        '<p>The trained price model is combined with momentum, delivered value, repeated delivery spikes, disclosed trades, orders, results, filings and news. High delivery means at least 1.5× the median quantity over the 20 sessions preceding the latest close.</p>'+
        '<p>A simulated quantum circuit compares four inputs with strong and weak examples. Each completed day and 20-session period can change model weights. These initial rules are experimental.</p>'+
        '<p>Policy links are estimates. A policy can favour an industry without generating an order for a company. Read the source before relying on it.</p>')+
      (d.spring?card('10% Upmove','<p>'+upmoveState(d.spring)+'</p>'+btn('data-page="upmove"','Open 10% Upmove')):'')+
      '<div class="qr-flex">'+jump('learned','Check the track record')+jump('newsTrial','Separate news study')+'</div>';
  }
  function upmoveState(p){
    const m=p.latest;
    if(p.open)return 'A paper basket is open. It ends at the close of its '+p.hold+'th session.';
    if(!m)return 'The first reading comes with the next market update.';
    const now=pct(m.breadth,0)+' of liquid shares were above their 20-day average at the close on '+day(m.asof)+'.';
    return m.signal?'The market has sold off enough. '+now+' The basket is saved before the next open.':'No signal yet. '+now+' It needs '+pct(p.level,0)+' or lower.';
  }
  function upmovePage(d){
    const p=d.spring,top=head('10% Upmove','Volatile, strong shares, bought just after the whole market has sold off. This is the best way we found to catch a 10% rise in 20 sessions. Paper test: no orders and no alerts.');
    if(!p)return top+empty('The 10% Upmove record is unavailable right now. Saved baskets are not affected.');
    const t=p.study,l=p.live,m=p.latest;
    const checked=new Map(d.rows.map(r=>[r.symbol,r.loss]));
    const profit=x=>{const v=checked.get(x);return v?'<span class="qr-down">Loss-making</span>':v===false?'Profitable':'Not checked';};
    const link=x=>'<a class="qr-link" href="stock.html?ticker='+encodeURIComponent(x)+'">'+esc(x)+'</a>';
    return top+
      card('Is it time?','<p><b>'+upmoveState(p)+'</b></p>'+(m?
        kpis([['Shares above average now',pct(m.breadth,0)],['A week earlier',pct(m.week,0)],['Signal at or below',pct(p.level,0)]]):'')+
        note('Signals came about four times a year in the test. Most days the answer is to wait.'))+
      card(m&&m.signal?'Shares that fit':'Shares to watch',m&&m.rows.length?
        table(['Share','Profit','Close','Usual daily range','12-month momentum','From 52-week high'],m.rows.map(r=>[link(r.symbol),profit(r.symbol),money(r.close,2),pct(r.range),val(r.year),pct(r.high)]))+
        note((m.signal?'':'These fit the recipe, but the sell-off has not come. Bought on any day, shares like these averaged only '+sign(t.any_day)+' in 20 sessions. ')+
          'Ten shares: the most volatile of the stronger half. The list changes every session. Loss-making shares are marked, not removed, because the test did not remove them.'):
        empty('The list comes with the next market update.'))+
      card('What are the real odds?',table(['Within 20 sessions, 2022–2026','Rose 10% or more'],[
          ['This recipe, after a sell-off','<b>'+pct(t.touched,0)+'</b>'],['Any share, any day',pct(t.any_touched,0)]])+
        '<p>About '+num(100-t.touched,0)+' in 100 never got there, and a basket can lose heavily. The one bought into the 2020 crash lost '+pct(-t.crash)+'. It is not proven.</p>'+
        table(['Usual daily range','Rose 10%','Fell 10%'],p.by_range.map(r=>[pct(r[0]),pct(r[1],0),pct(r[2],0)]))+
        note('Volatility shows how far a share can move, not which way. That is why the recipe also needs strength and a sell-off.'))+
      card('Track record',table(['After costs','Baskets','Shares that rose 10%','Average basket','Made money'],[
          ['Test, 2022–2026',num(t.baskets,0),pct(t.touched,0),val(t.average),pct(t.up,0)],
          ['Live, on paper',num(l.baskets,0),pct(l.touched,0),l.average==null?'—':val(l.average),pct(l.up,0)]])+
        note('Each basket is held to the close of the '+p.hold+'th session. Selling at +10% made less in the test. The Nifty 500 averaged '+sign(t.nifty500)+' over the same windows.'+
          (p.baskets.length?'':' No live basket yet. '+num(p.mornings,0)+(p.mornings===1?' morning':' mornings')+' checked.')))+
      p.baskets.map(b=>{
        const r=b.result;
        return card('Basket of '+day(b.day),r&&r.void?empty('No prices for its first session, so it is not counted.'):
          kpis([['Result'+(r&&r.done?'':' so far'),r?val(r.net):'—'],['Nifty 500',r?val(r.index):'—'],['Sessions',(r?r.sessions:0)+' of '+p.hold],['Shares above average',pct(b.breadth,0)]])+
          table(['Share','Opening price','Highest rise','Net'],(r?r.rows:b.picks.map(x=>({symbol:x}))).map(x=>[link(x.symbol),x.entry==null?(r?'Could not be bought':'—'):money(x.entry,2),val(x.peak),val(x.net)]))+
          note('Saved '+esc(b.saved.slice(11,16))+' IST, before the open.'));
      }).join('');
  }
  function reboundPage(d){
    const b=d.rebound;
    if(!b)return empty('Rebound research is unavailable. The screen needs verified NSE prices and a working paper record.');
    const n=s.rebound, a=b.plans[n], t=a.test, p=a.paper, r=a.recovery;
    const examples=p?.pending?.rows||a.rows;
    const record=p?.started?'Tracking since '+day(p.started)+' · '+p.decisions+' decisions · '+p.batches+' batches':'Waiting for the first pre-open decision';
    const saved=p?.saved?'Decision saved at '+esc(p.saved.slice(11,16))+' IST · ':'';

    const stage=!p?'Historical replay':p.pending?'Batch in progress':!examples.length?'No new entries':p.saved?'Paper batch saved':d.opened?'Missed the open':'Paper preview';
    const context=!p?'The forward test runs for 20 sessions. This view shows the 10-session replay.':p.pending?'The batch from '+day(p.pending.day)+' has used '+p.pending.elapsed+' of '+n+' sessions. Its slots stay reserved until the deadline.':
      !examples.length?'Wait for a broad sell-off. At most '+pct(b.threshold,0)+' of eligible stocks can finish higher.':
      p.saved?'Saved before the open. Each paper limit expires at the end of the first session.':
      d.opened?'This list missed the recording window. It will be excluded from the paper record.':'The list locks before the open on '+day(d.session)+'.';
    const interval=ns=>sign(ns[0])+' to '+sign(ns[1]);
    const periods=[['2017–21',a.design],['2022–23',a.check],['2024–26',t],['2017–26 continuous',a.continuous]];
    return '<div class="qr-flex"><h2>Rebound · 10% net target</h2>'+
      choose('rebound',{10:'10 sessions · history',20:'20 sessions · forward test'})+'</div>'+
      '<section class="qr-today"><div><div class="qr-cap">NSE · '+day(d.session)+' · Paper only</div><h2>'+stage+'</h2><p>'+saved+context+'</p></div>'+
      '<dl class="qr-tally"><div><dt>Liquid shares screened</dt><dd>'+num(b.count,0)+'</dd></div>'+
      '<div><dt>Shares that rose</dt><dd>'+pct(b.breadth)+'</dd></div>'+
      '<div><dt>Sell-off threshold</dt><dd>≤ '+pct(b.threshold,0)+'</dd></div></dl></section>'+
      (p?note(record):'')+
      (examples.length?card(p.pending?'Reserved batch · signal prices':'One-day paper limits',
        table(['Symbol','Close','Limit','5 sessions','Typical range'],examples.map(r=>[
          '<a href="stock.html?ticker='+encodeURIComponent(r.symbol)+'">'+esc(r.symbol)+'</a>',money(r.close,2),money(r.limit,2),val(r.week),pct(r.atr,2)]))+
        note('These are theoretical levels. Unfilled limits expire after one trading session.')):'')+
      card('Exploratory replay · 2024 to '+day(b.history.through),
        '<p>We chose this rule after reviewing the same history. These results may overstate what a new trade can earn.</p>'+
        kpis([['Reached 10% net',t.hits+' / '+t.trades+' · '+pct(t.target)],['Lost money',pct(t.loss)],['Mean per fill',val(t.net)],['Worst fill',val(t.worst)]])+
        '<p>'+t.orders+' orders across '+t.batches+' dates. '+t.unfilled+' went unfilled and '+t.unknown+' could not be verified. The verified entries came from only '+t.filled_batches+' dates.</p>'+
        note('Other eligible shares averaged '+sign(t.matched_net)+' on the same dates under these rules. The estimated 95% range for the difference was '+interval(t.edge_interval)+'. This estimate excludes the effect of selecting the rule after testing.'))+
      card('One day to enter · '+n+' sessions to exit',
        '<p>A paper limit sits '+pct(b.discount,0)+' below the signal close. From the actual fill the price target is +'+pct(b.target,2)+' and the stop is −'+pct(b.stop,0)+'. Costs subtract '+pct(b.cost,2)+' per trade. A gap can lose more.</p>'+
        note('The target applies to one stock. Five slots use up to 25% of capital in each independent paper account. Gains are uncertain.'))+
      fold('rebound-rule','How the five stocks qualify',
        '<p>Start with liquid NSE equities after 21 complete sessions. Require a close of ₹50 or more and typical turnover of at least ₹10 crore. Exclude one-price sessions, large gaps and suspected price limits.</p>'+
        '<p>Sum five equally weighted ranks. Favour a daily range near 4.5%, a strong first 15 sessions, a five-session dip, shrinking ranges and a strong best day. Select the first five only when no more than 10% of eligible stocks rose.</p>'+
        '<p>A paper fill requires trading below the limit. A lower open improves the fill. For an intraday fill only a closing price above the target confirms a first-day win. Otherwise the open takes priority, then the stop if both levels trade. Exit any remainder at the deadline close.</p>'+
        '<p>Reserve each slot until the deadline, even without a fill. Only the 20-session strategy records new paper trades.</p>')+
      fold('rebound-evidence','Historical results and uncertainty',
        table(['Period','Orders','Fills','Hit 10%','Loss rate','Mean net'],periods.map(([label,o])=>
          [label,o.orders,o.trades,pct(o.target),pct(o.loss),val(o.net)]))+
        table(['Year','Fills','Hit 10%','Loss rate','Mean net'],Object.entries(t.years).map(([y,o])=>
          [esc(y),o.trades,pct(o.target),pct(o.loss),val(o.net)]))+
        '<p>The continuous run keeps holding periods across year groups. Separate runs restart in 2022 and 2024.</p>'+
        '<p>For 2024–26, the estimated 95% range for the mean is '+interval(t.net_interval)+'. With costs of 0.99%, the mean was '+sign(t.stress_net)+'.</p>'+
        '<p>The illustrative account returned '+sign(t.account.gain)+' in total with a maximum drawdown of '+pct(t.account.drawdown,2)+'. Unverified and unfilled positions stayed in cash.</p>'+
        note('The initial search compared '+num(b.history.variants,0)+' combinations across both horizons. Its recovery strategy lost money in the final period, averaging '+sign(r.net)+' per '+n+'-session trade. This follow-up tried 36 variations on previously seen data.'))+
      (p?fold('rebound-paper','Forward paper record · '+p.trades+' verified fills',
        (p.trades?kpis([['Reached 10% net',p.hits+' / '+p.trades],['Mean per fill',val(p.net)]]):note('No verified fills have finished yet.'))+
        (p.recent.length?table(['Symbol','End','Outcome','Net'],p.recent.map(r=>[esc(r.symbol),day(r.end),esc(r.reason),val(r.net)])):'')+
        note('Only lists saved before the open count. '+p.unfilled+' unfilled and '+p.unknown+' unverified. The latest ten outcomes appear here.')):'');
  }
  function report20(d){
    const t=d.twenty,l=t?.learning;
    if(!l)return empty('The 20-session record is unavailable.');
    const fast=l.terms[1],full=l.terms[20],last=l.last;
    const rows=[['hybrid','Combined'],['classical','Without quantum'],['price','Price rank only']].map(([id,name])=>{
      const rec=l.performance[id+s.count];
      return [name,rec?num(rec.count,0):'—',...[0,1,2].map(i=>rec?.count?pct(100*rec.hits[i]/rec.count):'—'),rec?.count?val(rec.net):'—',rec?.missing??'—'];
    });
    return head('What it learned','We save every screened stock before the open, including those that miss the shortlist. Each result is counted once per horizon.')+
      kpis([['Saved mornings',num(l.saved,0)],['One-day outcomes',num(fast.count,0)],['20-day outcomes',num(full.count,0)],['Completed lists',num(full.days,0)]])+
      card('Daily learning',note('Last one-day update · '+day(fast.through)+'　 Full test · '+day(full.through)+' · Buyers with completed records · '+num(l.buyers_learned,0))+
        (l.changes.length?table(['Largest weight changes since launch','Rank points'],l.changes.map(c=>[esc(c.feature),num(c.delta,2)])):
          '<p>Starting with the trained price model and initial rules. The first adjustment needs a verified closing price after a saved morning.</p>')+
        note('One-day performance makes a small adjustment. The main test rewards reaching each milestone and finishing higher, and penalises steep falls. A higher weight gives that input more influence per unit.'))+
      card('Did the shortlist work?',sizePicker()+(full.days?table(['Ranking','Verified','Hit 10%','Hit 15%','Hit 20%','Mean net','Unknown'],rows):
        empty('The first full result needs 20 completed trading sessions.'))+
        note('Targets use intraday highs. Mean net uses the day 20 close after 0.49% estimated costs from the first open. Same filters for all three lists. Overlapping observations are not independent or compounded returns.'))+
      (last?card('Latest completed list · '+day(last.day)+' to '+day(last.end),table(['Stock','Highest gain','Lowest move','Net at close'],last.rows.slice(0,s.count).map(r=>[esc(r.symbol),val(r.peak),val(r.low),val(r.net)]))):'')+
      '<div class="qr-flex">'+jump('today','View shortlist')+jump('newsLessons','Separate news study results')+'</div>';
  }
  function today(d){
    const n=d.news;
    if(!n||n.status!=='ready')return empty('The exchange’s filings for '+day(d.asof)+' could not be read. No list is shown without them. The server tries again on its own.')+jump('screen','Open the price screen');
    const t=n.record.second,l=n.live,w=n.record.warning[5];
    return '<section class="qr-today"><div><div class="qr-cap">For '+day(n.session)+'</div>'+
        '<h2>'+(!l.proven?'Nothing proven to buy today':n.five.length?(n.five.length===1?'One share':n.five.length+' shares')+' from the news':'Nothing today')+'</h2>'+
        '<p>'+(l.proven?'The live record has beaten the average share after costs over '+l.graded+' mornings.':
          'No way of buying on news that we tested beat the average share after costs. What did hold up is the list of shares to be careful with.')+'</p></div>'+
      '<dl class="qr-tally"><div><dt>Companies with news</dt><dd>'+num(n.events,0)+'</dd></div><div><dt>Be careful</dt><dd>'+num(n.warned_count,0)+'</dd></div>'+
        '<div><dt>'+(l.proven?'Picks':'On trial')+'</dt><dd>'+n.five.length+'</dd></div></dl></section>'+
      '<section class="qr-shortlist"><div class="qr-flex"><h2>Be careful with these</h2><span>Held up in both test periods</span></div>'+
        '<p>They fell on their results or board news in the last five sessions. Shares like these trailed the average share by '+pct(-w.first.lead,2)+' in 2019–2022 and '+pct(-w.second.lead,2)+' in 2023–2026 over the next 5 sessions.</p>'+
        (n.warned.length?'<div class="qr-candidates">'+n.warned.map(r=>newsShare(r,n,true)).join('')+'</div>'+(n.warned_count>n.warned.length?note('The '+n.warned.length+' that fell hardest, of '+n.warned_count+'.'):''):empty('No share fell on its results in the last five sessions.'))+'</section>'+
      '<section class="qr-shortlist"><div class="qr-flex"><h2>'+(l.proven?'From the news':'On trial')+'</h2><span>'+(l.proven?'Proven live':'Not proven')+'</span></div>'+
        '<p>'+(l.proven?'The highest expected lead among the day’s news, held '+n.term+' sessions.':
          'The news reader’s five favourites, saved each morning so it can be graded. In 2023–2026 this method made '+val(t.lead)+' a morning against the average share after costs. Do not treat them as recommendations.')+'</p>'+
        (n.five.length?'<div class="qr-candidates">'+n.five.map(r=>newsShare(r,n,false)).join('')+'</div>':empty('Nothing in the news cleared its own trading cost.'))+'</section>'+
      '<div class="qr-flex">'+jump('newsLessons','See what it learned')+jump('tools','All tools')+'</div>';
  }
  function learned(d){
    const n=d.news,top=head('What it learned','Every evening it reads the exchange’s filings, saves every company with news and marks the ones whose time is up. Those results change the next ranking.');
    if(!n||n.status!=='ready')return top+empty('The lessons are unavailable right now. Saved lists are not affected.');
    const l=n.live,r=n.record,w=r.warning,h=r.news_helps,sum=Object.values(n.learned).reduce((a,b)=>a+b,0);
    return top+
      kpis([['Past events studied',num(r.events,0)],['Days saved live',num(n.days,0)],['Live results learned',num(sum,0)],['Mornings graded',num(l.graded,0)+' of '+l.proof]])+
      card('Is it proven?','<p>'+(l.proven?'Yes. Its saved lists have beaten the average share after costs.':
          'No. The best method on 2019–2022 led the average share by '+pct(r.first.lead,2)+' a morning after costs. On 2023–2026, which it had not seen, the lead was '+val(r.second.lead)+'. The first result was luck or has gone.')+'</p>'+
        table(['Period','Lists','Lead over the average share','Share that rose','Average result'],[['2019–2022, used to choose',r.first],['2023–2026, the check',r.second]].map(([k,x])=>[k,num(x.days,0),val(x.lead),pct(x.up),val(x.made)]))+
        note('Results are after costs, held '+n.term+' sessions. The same ranking without reading the news did '+(Math.abs(h.t)<2?'about as well':h.t<0?'better':'worse')+'. The five are called proven only after '+l.proof+' graded mornings and a clear lead. That takes about 15 months.'))+
      card('What did hold up','<p>Shares that fell on their results kept lagging. Shares that fell as hard with nothing filed did not lag as much.</p>'+
        table(['Next','2019–2022','2023–2026','Same fall, no news, 2023–2026'],[5,20,60].map(k=>[k+' sessions',val(w[k].first.lead),val(w[k].second.lead),val(w[k].second.without_news)]))+
        note('Lead over the average share, before costs. We found this by looking through the results, so the live record below is its real test.'))+
      card('Live record',l.finished||l.warned[5].count?table(['List','Graded','Lead over the average share'],[['On trial, '+n.term+' sessions',l.finished,l.ahead==null?'—':val(l.ahead)],...[5,20,60].map(k=>['Be careful, '+k+' sessions',l.warned[k].count,l.warned[k].lead==null?'—':val(l.warned[k].lead)])]):
        empty(l.mornings?l.mornings+(l.mornings===1?' morning':' mornings')+' saved. The first warnings are graded after 5 sessions.':'The first list is saved before 09:15 on the next trading day.'))+
      fold('kinds','What it expects from each kind of news',table(['News','Past cases','After a good first day','After a bad first day','Changed by live results'],n.lessons.map(x=>[esc(x.label),num(x.seen,0),val(x.good),val(x.bad),x.change?val(x.change):'—']))+
        note('Expected lead over '+n.term+' sessions before costs, for an ordinary share. These estimates did not make money in the check, so read them as its current beliefs.'))+
      fold('limits','What it does not read','<ul class="qr-facts"><li>Twitter and other social posts. There is no reliable archive to test them on, and pump messages are common.</li><li>The numbers inside a filing, such as how large an order is. It reads the subject and first lines, and how the price took it.</li><li>Filings made only on BSE.</li></ul>');
  }

  function catalystsPage(d){
    const board=d.catalysts;
    const top=head('Filing scorecard','Real-world NSE/BSE filings, order wins, quarterly results, capex/PLI expansions, concalls, policy circulars and smart-money flows — scored 0–100 on CA audit checks.');
    if(!board)return top+empty('Catalyst intelligence is unavailable for this build.');
    const c=board.counts||{}, items=board.items||[];
    const filters=[['all','All ('+items.length+')'],['high','High score ('+(c.high||0)+')'],['order','Orders ('+(c.orders||0)+')'],
      ['results','Results ('+(c.results||0)+')'],['transformation','Expansion / PLI ('+(c.transformation||0)+')'],
      ['concall','Concalls ('+(c.concalls||0)+')'],['policy','Policy ('+(c.policy||0)+')'],
      ['deal','Smart money ('+(c.deals||0)+')'],['caution','Red flags ('+(c.caution||0)+')']];
    const shown=items.filter(it=>{
      const f=s.catFilter;
      if(f==='all')return true;
      if(f==='high')return it.tier==='high';
      if(f==='caution')return it.tier==='caution'||(it.red_flags&&it.red_flags.length);
      if(f==='deal')return it.families.includes('deal')||it.families.includes('delivery');
      return it.families.includes(f)||it.primary_kind===f;
    });
    const tierBadge=t=>t==='high'?'<span class="qr-tag qr-tag-high">High · CA passed</span>':
      t==='watch'?'<span class="qr-tag qr-tag-watch">Watch</span>':
      t==='caution'?'<span class="qr-tag qr-tag-risk">Red flag</span>':'<span class="qr-tag">Context</span>';
    const cardItem=it=>{
      const f=it.facts||{}, p=it.pillars||{}, nm=esc(it.symbol);
      const links=(it.triggers||[]).map(t=>'<li><b>'+esc(t.label)+'</b> ('+(t.points>0?'+':'')+num(t.points,0)+' pts): '+esc(t.text)+
        (t.url&&String(t.url).startsWith('https://')?' · <a href="'+esc(t.url)+'" target="_blank" rel="noopener noreferrer">Source PDF</a>':'')+'</li>').join('');
      const flags=(it.red_flags||[]).length?'<div class="qr-card qr-warn"><h3>CA red flags &amp; traps</h3><ul class="qr-facts">'+
        it.red_flags.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul></div>':'';
      const ai=it.ai_note?'<div class="qr-card"><h3>AI CA analyst note</h3><p>'+esc(it.ai_note)+'</p>'+note('Read by: '+esc(it.read_by||'CA rules + AI brief'))+'</div>':'';
      return '<details class="qr-candidate" data-fold="cat-'+nm+'"><summary>'+
        '<span class="qr-identity"><b>'+nm+' '+tierBadge(it.tier)+'</b><small>'+esc(it.name)+' · '+esc(it.sector)+' · '+esc(it.primary_label)+'</small></span>'+
        '<span><b>'+esc(it.horizon)+'</b><small>Research window</small></span>'+
        '<span><b>'+money(it.close,2)+'</b><small class="'+tone(it.change_pct)+'">'+sign(it.change_pct)+'</small></span>'+
        '<span><b>'+num(it.score,0)+' / 100</b><small>Catalyst score</small></span><i aria-hidden="true"></i></summary>'+
        '<div class="qr-explain"><p><b>CA thesis:</b> '+esc(it.thesis)+'</p>'+ai+flags+
        '<div class="qr-bars-grid">'+
          '<div class="qr-bar"><span>Event materiality</span>'+meter(100*(p.materiality||0)/40)+'<b>'+num(p.materiality,0)+' / 40</b></div>'+
          '<div class="qr-bar"><span>Smart money &amp; trend</span>'+meter(100*(p.smart_money||0)/25)+'<b>'+num(p.smart_money,0)+' / 25</b></div>'+
          '<div class="qr-bar"><span>CA financial hygiene</span>'+meter(100*(p.hygiene||0)/20)+'<b>'+num(p.hygiene,0)+' / 20</b></div>'+
          '<div class="qr-bar"><span>Anti-chase &amp; risk adj.</span>'+meter(Math.max(0,100+100*(p.risk||0)/35),true)+'<b>'+num(p.risk,0)+' pts</b></div>'+
        '</div>'+
        '<div class="qr-levels">'+
          '<span>ROCE / CFO÷PAT<b>'+(f.roce_pct!=null?pct(f.roce_pct):'—')+' / '+(f.cfo_to_pat!=null?num(f.cfo_to_pat,2)+'×':'—')+'</b></span>'+
          '<span>Debt÷Equity / Pledge<b>'+(f.debt_equity_x!=null?num(f.debt_equity_x,2)+'×':'—')+' / '+(f.pledge_pct!=null?pct(f.pledge_pct):'—')+'</b></span>'+
          '<span>5d / 20d move &amp; Stop guide<b>'+sign(it.week_pct)+' / '+sign(it.month_pct)+' · −'+pct(it.stop_pct,1)+'</b></span>'+
        '</div>'+
        (links?'<div><h3>Verified filing &amp; flow evidence</h3><ul class="qr-facts">'+links+'</ul></div>':'')+
        '<div class="qr-flex"><a class="qr-link" href="stock.html?ticker='+encodeURIComponent(it.symbol)+'">Stock analysis</a>'+
        btn('data-pin="'+nm+'"',s.basket.includes(it.symbol)?'Remove from basket':'+ Basket')+
        '<span class="qr-note">Liquidity ₹'+num(it.turnover_cr,1)+' Cr/day · '+esc(it.read_by||'CA rules')+'</span></div></div></details>';
    };
    const sc=board.scorecard, terms=sc?.terms||{};
    const termRows=['5','20','60'].map(k=>{
      const t=terms[k]||{};
      return [k+' sessions',num(t.verified||0,0),t.win_pct!=null?pct(t.win_pct):'—',t.avg_net!=null?val(t.avg_net):'—'];
    });
    const kindRows=(terms['20']?.by_kind?.length?terms['20'].by_kind:terms['5']?.by_kind)||[];
    return card('Read this first','<p>Buying the highest scores is not a proven idea. In a test of every NSE filing since 2017, buying the day’s five best by points like these trailed the average share over 5, 20 and 60 sessions. Use the board to read what happened, not to choose.</p>','qr-warn')+
    '<section class="qr-today"><div><div class="qr-cap">Filing scorecard &nbsp; / &nbsp; '+day(d.session)+'</div>'+
      '<h2>'+(c.high?c.high+' high scores':c.total?c.total+' active market events':'No major catalysts today')+'</h2>'+
      '<p>Reads corporate orders, quarterly results, capex/PLI expansions, earnings concalls, regulatory circulars, bulk deals and delivery spikes — then applies CA cash-flow, debt, pledge and anti-chase checks. '+
      (board.ai_enabled?'Claude CA briefs active in background.':'Running on deterministic CA audit rules (set ANTHROPIC_API_KEY for optional AI CA briefs).')+'</p></div>'+
      '<div class="qr-breadth"><div class="qr-flex"><span>Red flags shielded</span><b>'+num(c.caution||0,0)+'</b></div>'+
      '<p class="qr-note" style="color:var(--flow-secondary);margin-top:var(--sp-2)">Research only. No orders are sent.</p></div></section>'+
      kpis([['High score (65+)',num(c.high||0,0)],['Orders & Capex',num((c.orders||0)+(c.transformation||0),0)],['Results & Concalls',num((c.results||0)+(c.concalls||0),0)],['Red flags caught',num(c.caution||0,0)]])+
      '<div class="qr-sleeves">'+filters.map(([k,label])=>btn('data-cat="'+k+'"',label,s.catFilter===k)).join('')+'</div>'+
      (shown.length?'<div class="qr-candidates">'+shown.map(cardItem).join('')+'</div>':empty('No shares match this catalyst filter on '+day(d.asof)+'.'))+
      card('Catalyst learning scorecard (pre-open forward record)',
        kpis([['Frozen mornings',num(sc?.frozen_days||0,0)],['20d verified',num(terms['20']?.verified||0,0)],['20d win rate',terms['20']?.win_pct!=null?pct(terms['20'].win_pct):'—'],['20d avg net',terms['20']?.avg_net!=null?val(terms['20'].avg_net):'—']])+
        table(['Horizon','Verified picks','Win rate','Avg net (after 0.49%)'],termRows)+
        (kindRows.length?table(['Catalyst type','Verified','Win rate','Avg net'],kindRows.map(k=>[esc(k.label),k.verified,pct(k.win_pct),val(k.avg_net)])):'')+
        note('Every morning before 09:15 IST, top catalysts (score 50+, excluding red flags) are frozen permanently and graded at 5, 20 and 60 sessions so Quantum Research learns which real-world filings truly beat the market.'))+
      fold('cat-rules','How every filing is scored (0–100)',
        '<ol><li><b>Event materiality (0–40):</b> Measures order value vs trailing annual sales and market cap (penalizing non-binding MoUs), quarterly YoY growth &amp; EPS surprise, confirmed capex/PLI expansions, key concall briefs, and circulars that name the company. A circular about a whole sector is shown and scores nothing.</li>'+
        '<li><b>Smart money &amp; confirmation (0–25):</b> Checks delivery percentage and delivered-value spikes, disclosed net institutional bulk/block inflows, and relative price strength.</li>'+
        '<li><b>CA financial hygiene (0–20):</b> Rewards real operating cash flow backing profit (CFO/PAT ≥ 0.7×), healthy ROCE (≥ 18%), low debt (D/E ≤ 0.8×), and zero promoter pledge; penalizes negative cash flow, high leverage, and high pledging.</li>'+
        '<li><b>Anti-chase &amp; red-flag shield (0 to −35):</b> Penalizes stocks that already jumped 20%+ before the news (insider front-running) and flags regulatory warnings, FDA Form 483s, raids, auditor exits, or bulk outflows as Red Flags.</li></ol>');
  }

  function results(){
    const t=s.paths?.results?.[s.plan];
    if(!t)return s.paths===false?empty('Historical results unavailable.')+btn('data-retry-paths','Try again'):empty('Loading historical results…');
    const start=t.starts, check=t.checks;
    const rows=[['Selected rules',t],['Without the market filter',check.unfiltered],['Fixed 5% initial stop',check.fixed],
      ['10% per position',check.equal],['Costs raised to 0.99%',check.expensive],['Missing trades lose 20%',check.stress]];
    if(check.capped)rows.push(['Take profit at +20%',check.capped]);
    return '<section class="qr-performance">'+
      '<div><div class="qr-cap">Historical simulation</div><h2>'+money(t.cash)+'</h2><p>From ₹10 lakh · '+day(t.start)+' to '+day(t.end)+'</p></div>'+
      '<div class="'+tone(t.cagr)+'">'+graph(t.curve,'Account value at each group end')+'<div class="qr-axis"><span>₹10 lakh</span><span>'+money(t.cash)+'</span></div></div></section>'+
      kpis([['Annual return (CAGR)',val(t.cagr)],['Worst drawdown',val(t.dd)],['Profitable trades',t.winners+' of '+t.trades],['Periods in cash',t.flat+' of '+t.groups]])+
      card('How reliable is this result?','<p>Moving the start by 0 to '+(s.plan-1)+' sessions gave annual returns of '+val(start[0])+' to '+val(start[2])+'. The median was '+val(start[1])+'.</p>'+
      '<p>'+(s.plan===10?'The original ten-session strategy returned −9.82% a year and fell 28.37% from its peak over the same dates. ':
        s.plan===5?'Higher trading costs changed the annual return to '+val(check.expensive.cagr)+'. ':'Only '+t.trades+' trades closed in the main run. ')+
      'These historical dates were used in earlier research. The forward paper record is the independent test.</p>'+jump('journal','View paper trades'))+
      fold('checks','Compare changes to the rules',table(['Change','Annual return','Drawdown','Trades'],rows.map(([title,o])=>[title,val(o.cagr),val(o.dd),o.trades]))+
        note('Each comparison changes one rule with the same entry calendar. The fixed stop comparison keeps the same shares and sizes.'))+
      fold('log','Review the trades',table(['Entry','Share','Exit','Reason','Net'],t.history.slice(-10).reverse().map(v=>[day(v.start),esc(v.symbol),day(v.finish),esc(v.reason),val(v.net)]))+btn('data-path-csv','Download all trades'))+
      fold('method','Data and assumptions','<p>'+objective()+' Signals use completed NSE sessions. The models were trained on earlier years and calibrated on the two years before each test year.</p>'+
        '<p>Of '+num(t.accuracy.count,0)+' verified stock dates, '+pct(t.accuracy.observed)+' met the goal. The average forecast was '+pct(t.accuracy.predicted)+'.</p>'+
        '<p>Every '+s.plan+' sessions, up to three shares enter at the next open. Whole shares use the current account value. Unused cash earns zero. '+t.paused+' periods failed the market test. '+t.unknown+' unverifiable trades stayed in cash.</p>'+
        '<p>The curve shows period ends. Drawdown uses daily closes. Round trips cost 0.49%. Taxes, trading halts and actual fills can change returns. The prices are unadjusted.</p>')+rules();
  }

  function journal(d){
    const book=d.ledger?.books?.plans?.[s.plan];
    if(!book)return empty('Forward records unavailable for this strategy. No simulated history is substituted.');
    const current=book.pending;
    const status=!current?'Waiting for the next pre-open record':current.picks.length?'Tracking '+current.picks.length+' paper positions':'This period stays in cash';
    const need=current?.need||(current?.picks?.length?s.plan:1);
    const desc=!current?'The system records a forecast only on the session morning before 09:15 IST. It never backdates a trade.':
      'Recorded '+day(current.saved)+' at '+esc(current.saved.slice(11,16))+' IST. Entry session '+day(current.day)+'. '+current.elapsed+' of '+need+' sessions complete.';
    const mtm=current?.mtm;
    const activeTable=current?.picks.length?(mtm?.items?.length?
      table(['Share','Weight','Entry','Latest','Unrealised','Status'],mtm.items.map((m,idx)=>{
        const pk=current.picks[idx]||{};
        return [esc(m.symbol),pct(pk.weight,2),m.entry!=null?money(m.entry,2):'—',m.current!=null?money(m.current,2):'—',m.net!=null?val(m.net):'—',esc(m.status)];
      }))+note('Mark-to-market as of '+day(mtm.asof)+' close · est. account value '+money(mtm.equity)+' ('+val(100*mtm.pnl/Math.max(1,current.cash))+').'):
      table(['Share','Weight','Initial stop'],current.picks.map(r=>[esc(r.symbol),pct(r.weight,2),pct(r.stop,2)+' below entry']))):'';
    return head('Forward paper trades','Each strategy starts with ₹10 lakh of simulated capital. No orders are sent.')+
      card(status,'<p>'+desc+'</p>'+activeTable+
        note('Active position periods run for all '+s.plan+' sessions without overlap. Cash-only market pauses settle after 1 session so a single red morning never locks out the account for months.'))+
      (book.closed?kpis([['Settled value',money(book.cash)],['Closed trades',book.total],['Completed periods',book.closed],['Unverified trades',book.missing]])+
      book.history.map(row=>fold(row.day,day(row.day)+' – '+day(row.end)+' · '+money(row.cash),
        (row.trades.length?table(['Share','Exit','Reason','Net'],row.trades.map(t=>[esc(t.symbol),day(t.finish),esc(t.reason),val(t.net)])):'<p>No verified trades.</p>')+note(row.missing+' unknown trades stayed in cash.'))).join(''):
      note('Performance appears after the first full period. Historical simulations are in Backtest.'))+
      jump('paper','Original forecast record');
  }

  async function loadPaths(){
    if(s.fetchingPaths)return;
    s.fetchingPaths=true;
    try{
      const data=await fetchJSON('quantum-paths.json?v=20261222-qr2');
      s.paths=data?.results&&data.version==='path-2026-1'?data:false;
    }catch(_){s.paths=false;}
    s.fetchingPaths=false;
    if(s.page==='results')paint();
  }

  function feature(r){
    const a=r.levels[s.n],series=returns(r);
    return '<article class="qr-feature"><div><div class="qr-cap">NSE · '+esc(r.sector||'Equity')+' · Rank '+a.rank+'</div>'+
      '<a class="qr-lead" href="stock.html?ticker='+encodeURIComponent(r.symbol)+'">'+esc(r.symbol)+' <svg width="15" height="15" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 14 14 2M3 2h11v11" fill="none" stroke="currentColor" stroke-width="1.7"/></svg></a><p>'+esc(r.name)+'</p>'+
      '<div class="qr-price">'+money(r.close,2)+' <b>'+sign(r.change_pct)+'</b></div>'+
      '<div class="qr-feature-actions">'+jump('exit','Plan exit')+btn('data-pin="'+esc(r.symbol)+'"',s.basket.includes(r.symbol)?'Remove from basket':'+ Basket')+'</div></div>'+
      '<div class="qr-pricechart">'+graph(series,'21 closes rebased to 100')+'<div class="qr-axis"><span>20 sessions ago</span><span>'+sign(series[20]-100)+'</span></div></div>'+
      '<div class="qr-odds"><span>Chance of touching +'+target[s.n]+'%</span><strong>'+pct(a.p)+'</strong>'+meter(a.p)+
      '<small>From the next open over '+s.n+' sessions</small></div></article>';
  }
  function picks(){
    const filtered=ranked().filter(r=>(r.symbol+' '+r.name+' '+(r.sector||'')).toLowerCase().includes(s.search.toLowerCase()));
    const rows=filtered.slice(0,s.limit);
    return (rows.length?'<div class="qr-ranks"><div class="qr-rank-head"><span>Share</span><span>20 sessions</span><span>Volume</span><span>Est. chance</span></div>'+rows.map(r=>{
      const a=r.levels[s.n];
      return '<button class="qr-rank" data-stock="'+esc(r.symbol)+'" aria-pressed="'+(focus().symbol===r.symbol)+'">'+
        '<span><b>'+esc(r.symbol)+'</b><small>'+esc(r.name)+'</small></span>'+graph(returns(r),'20-session price history',true)+
        '<span>'+num(r.volume_x)+'×</span><span><strong>'+pct(a.p)+'</strong>'+meter(a.p)+'</span></button>';
    }).join('')+'</div>':empty('No eligible share matches your search.'))+
    (filtered.length>s.limit?btn('data-more','Show more · '+(filtered.length-s.limit)+' remaining'):'');
  }
  function ranks(r){
    const a=r.levels[s.n],test=(taught()?topLearned:topThree)[s.n];
    return '<div class="qr-card qr-warn" role="note"><p><b>These shares move a lot, in both directions.</b> In our tests from 2024 to 2026, buying the top three each day and holding for '+s.n+' sessions '+(test<0?'lost '+pct(-test,2):'made only '+pct(test,2))+' a trade on average, after costs. Use this list for research, not as a list of shares to buy.</p></div>'+
    note((taught()?'Trained on results to '+day(s.daily.ledger.learning.using)+' · ':'Original model · ')+'The forecast counts any target touch, even after a stop.')+feature(r)+fold('stats','Market and risk details',kpis([['Market',esc(s.daily.regime.state)],['Median week',val(r.market_pct)],['Top three · average trade',val(test)],['Bottom 5% cutoff',val(a.tail)]]))+
    '<div class="qr-two"><section class="qr-card qr-list"><div class="qr-flex"><h3>Opportunity ranks</h3><input type="search" aria-label="Search shares" placeholder="Search '+s.daily.rows.length+' shares" value="'+esc(s.search)+'" id="qr-search"></div><div id="qr-rows">'+picks()+'</div></section>'+
    '<div class="qr-stack">'+card('Across five horizons',Object.entries(target).map(([n,t])=>'<button class="qr-hbar" data-term="'+n+'" aria-pressed="'+(s.n===+n)+'"><span>+'+t+'% · '+n+'d</span>'+meter(r.levels[n].p)+'<b>'+pct(r.levels[n].p)+'</b></button>').join('')+
       note('Each horizon has a different target. A high touch rate can coexist with a negative closing return.'))+
    fold('moves','What moved',facts(r)+jump('breaks','Inspect breakout'))+
    fold('read','How to read this',note('The model ranks potential highs, without a stop. The lower cutoff uses final closes from similar calibration scores, after 0.49% costs. Rankings use unrounded scores before calibration.')+jump('models','See model evidence'))+'</div></div>';
  }
  function facts(r){
    return '<ul class="qr-facts"><li>Volume is <b>'+num(r.volume_x,2)+'×</b> its preceding 20-day median.</li><li>Five-day lead over the market median <b>'+sign(r.relative_pct)+'</b>.</li><li>Close versus prior 20-day high <b>'+sign(r.breakout_pct)+'</b>.</li></ul>';
  }
  function marketPage(d){
    const a=d.regime.track,last=a[a.length-1];
    return head(d.regime.state,'A three-state probability filter follows breadth and the median move of today’s eligible universe across 20 sessions.')+
      kpis([['Advancing',pct(last[1])],['Daily median',val(last[0])],['Trend shift',num(d.regime.shift,2)+'σ'],['Coverage',num(d.rows.length,0)]])+
      card('Participation over time',graph(a.map(x=>x[1]),'Advancing shares over 20 sessions')+'<div class="qr-axis"><span>20 observations</span><span>'+pct(last[1])+' advancing</span></div>')+
      card('Market state estimates',['Selling pressure','Mixed market','Broad advance'].map((k,i)=>'<div class="qr-bar"><span>'+k+'</span>'+meter(last[i+2])+'<b>'+pct(last[i+2])+'</b></div>').join('')+
        note('Fixed Gaussian assumptions and 82% state persistence. Recent changes can flag recovery, fading rallies, expansion or stress. This context does not alter the historical forecast.'))+jump('rotation');
  }

  function evidence(d){
    const mode=s.page;
    if(mode==='rotation'){
      const groups=d.sectors.filter(g=>g.count>=3);
      return head('Sector rotation','Rank sectors by median five-session performance. Turnover share is compared with the 60-day norm when available.')+
      (groups.length?card('',table(['Sector','Stocks','Week','Advancing','Share shift','Leader'],groups.map(g=>[esc(g.name),g.count,val(g.week),pct(g.breadth),g.shift==null?'—':num(g.shift,2)+'×',stock({symbol:g.lead})]))):
        empty('No date-matched sectors with at least three eligible shares. A completed company scan supplies these labels.'))+note('A sector leader has the highest relative five-day return within that group. Groups with fewer than three observations are excluded.');
    }
    if(mode==='flow'){
      const rows=d.rows.filter(r=>r.delivery!=null||r.delivered!=null||r.events.some(e=>e.kind==='deal')).sort((a,b)=>b.delivered-a.delivered);
      return head('Accumulation','Inspect delivered value, signed volume and disclosed client activity. Volume alone cannot identify institutional buyers.')+
        (rows.length?card('',table(['Share','Delivery','Value vs usual','Pressure','Disclosed deal'],rows.slice(0,s.limit).map(r=>[stock(r),pct(r.delivery),r.delivered==null?'—':num(r.delivered,2)+'×',num(r.volume_pressure,2),esc((r.events.find(e=>e.kind==='deal')||{}).text||'—')])) )+(rows.length>s.limit?btn('data-more','Show more'):''):
        empty('No matched delivery records or disclosed trades are available for this snapshot.'))+
        note('Delivery feed · '+esc(d.sources.delivery)+'   /   Disclosures · '+esc(d.sources.deals));
    }
    const events=d.rows.flatMap(r=>r.events.map(e=>({r,e}))).sort((a,b)=>b.e.at.localeCompare(a.e.at));
    const visible=events.filter(({e})=>s.event==='all'||!s.event||e.kind===s.event);
    return head('Business events','Recent results, orders, material filings and cautions linked to eligible shares. Sizing uses disclosed sales and market value where available.')+
      '<div class="qr-controls"><label>Source'+choose('event',{all:'All events',results:'Earnings',filing:'Filings',order:'Orders',deal:'Disclosures',press:'News',caution:'Cautions'})+'</label></div>'+
      (visible.length?card('',visible.slice(0,s.limit).map(({r,e})=>'<article class="qr-story"><div>'+stock(r)+' · '+day(e.at)+' · '+esc(e.kind)+'</div><p>'+esc(e.text)+'</p>'+
      (e.url&&/^https:\/\//.test(e.url)?'<a href="'+esc(e.url)+'" rel="noopener noreferrer" target="_blank">Source ↗</a>':'')+'</article>').join(''))+(visible.length>s.limit?btn('data-more','More events'):''):empty('No matched public items for this source. Coverage may be incomplete.'))+
      note(['filings','results','orders','news'].map(k=>k+' · '+esc(d.sources[k])).join('   /   ')+' · This evidence arrives separately from the price model.');
  }
  function diagnostics(r){
    const t=r.stats;
    return feature(r)+head('Breakout signals','Measurements of the latest 20 returns. Short histories make the estimates noisy.')+
      kpis([['Gap to prior high',val(r.breakout_pct)],['Range 3d / 20d',num(r.range_ratio,2)+'×'],['Close location',pct(r.location*100)],['True range',pct(r.atr_pct)]])+
      fold('metrics','Price diagnostics',table(['Measure','Value','Interpretation'],[
        ['Hurst estimate',num(t.hurst,2),'Four-day versus one-day scaling. Above 0.5 suggests persistence.'],
        ['Shannon entropy',num(t.entropy,2)+' bits','Near 1 means an even split of up and other days.'],
        ['Katz dimension',num(t.fractal,2),'Higher values indicate a more irregular path.'],
        ['Haar detail energy',pct(t.haar*100),'Share of energy from adjacent-day changes.'],
        ['GARCH volatility',pct(t.garch,2),'Daily volatility under fixed variance weights.'],
        ['Kalman gap',val(t.kalman),'Close relative to the filtered price.'],
        ['Skewness',num(t.skew,2),'Positive values indicate a longer right tail.']
      ]))+note('These diagnostics are exploratory. The forecasting models use 27 separate price, volume, volatility and breadth inputs.');
  }
  const sleeves={Beta:'Five sessions · +10% before a 5% fall. At least one share must score 30%, then shares scoring 20% or more compete on range.',
    Momentum:'10–30 sessions · Positive week, positive month and above the market’s weekly median.',
    Accumulation:'10–45 sessions · At least 40% delivery and 1.5× delivered value, with positive volume pressure.',
    Earnings:'5–60 sessions · Recently filed positive earnings growth with sales growth and positive profit.',
    Breakout:'3–20 sessions · Close at or above the prior high on 1.5× volume in the top 30% of the day’s range.',
    Turnaround:'1–6 months · Profit growth turns positive after negative growth, with rising sales.',
    Compounders:'6–36 months · Sales and profit growth above 10%, ROCE of at least 18%, debt to equity at most one. No doubling forecast.'};
  function strategies(d){
    const chosen=d.lists[s.section]||[];
    return head('Seven long-only strategies','Select a screen to inspect its rules and current matches. Only Beta has its own target-first backtest.')+
    '<div class="qr-sleeves">'+Object.keys(sleeves).map(k=>btn('data-sleeve="'+k+'"',k+' · '+(d.lists[k]||[]).length,s.section===k)).join('')+'</div>'+
    card(s.section, '<p>'+sleeves[s.section]+'</p>'+(chosen.length?table(['Share','Price','Week','Volume','Model chance'],chosen.map(sym=>{
      const r=d.rows.find(x=>x.symbol===sym);return [stock(r),money(r.close,2),val(r.week_pct),num(r.volume_x,2)+'×',pct(r.levels[s.n].p)];
    })):empty('No qualifying shares with complete inputs today.')))+
    note('Strategy windows are research hypotheses. The model column uses the selected forecast horizon. Financials and event-dependent strategies wait for matching coverage.')+
    '<a class="qr-link" href="#ideas/technicals/beta">Open the existing Beta study ↗</a>';
  }

  const modes={fixed:'Target and stop',hold:'Final close',target:'Target only',trail:'Trailing stop'};
  function exits(r){
    const op=s.entry||r.close,high=Math.max(s.high||op,op),goal=op*(1+target[s.n]/100),extended=high>=goal;
    const trail=high*(1-s.stop/(extended?200:100));
    return head('Exit planner · '+esc(r.symbol),'Use a hypothetical opening price and the highest completed close since entry to compare exit levels.')+
      card('Price path','<div class="qr-controls">'+input('entry','Entry ₹ · 0 uses close',0,10000000,.01)+input('high','Highest close ₹ · 0 uses entry',0,10000000,.01)+input('stop','Stop distance %',1,20,.5)+'</div>'+
      kpis([['Reference',money(op,2)],['Target',money(goal,2)],['Fixed stop',money(op*(1-s.stop/100),2)],['Trailing floor',money(trail,2)]])+
      '<p>'+(extended?'Target reached in the scenario. The trailing distance halves from the next session.':'The trailing floor rises with each new closing high. It never moves down during a trade.')+'</p>'+
      note('A gap can fill below the floor. Price levels are examples and do not place an order. The final time limit is '+s.n+' sessions.'))+
      card('Continuation evidence',facts(r)+note('Choose a share in All share forecasts. Compare the fixed target, trailing and time exits using the same historical entries.'))+jump('replay','Compare historical exits');
  }

  function assets(){
    const chosen=s.basket.map(sym=>s.daily.rows.find(r=>r.symbol===sym)).filter(Boolean);
    return chosen.length?chosen:ranked().slice(0,8);
  }
  function basketControls(rows){
    return '<div class="qr-flex"><p>'+(s.basket.length?'Custom basket · '+rows.length:'First '+rows.length+' by model rank')+'</p>'+jump('rank','Choose shares')+(s.basket.length?btn('data-clear','Reset basket'):'')+'</div>'+
      '<div class="qr-chips">'+rows.map(r=>stock(r)).join('')+'</div>'+note('Use + Basket on a share to select up to eight names. Inputs here use the last closing price.');
  }
  function weights(){
    const rows=assets(),p=Q.portfolio(rows,s,s.method,s.risk);
    return head('Portfolio lab','Allocate whole shares without borrowing. The model can leave the entire balance in cash.')+
      card('Allocation settings','<div class="qr-controls"><label>Method'+choose('method',{parity:'Risk parity',growth:'Expected log growth',kelly:'Quarter Kelly',range:'Range sizing'})+
      '</label>'+input('budget','Capital ₹',1000,100000000)+input('size','Stock cap %',1,30)+input('risk','Tail limit %',.1,10,.1)+input('cost','Costs %',0,5,.01)+'</div>'+basketControls(rows))+
      kpis([['Cash',money(p.cash)],['Invested',pct(100*(1-p.cash/s.budget))],['Daily tail loss',pct(p.tail,2)],['Annualised volatility',pct(p.volatility)]])+
      card('Illustrative holdings',table(['Share','Weight','Units','Position'],rows.map((r,i)=>[stock(r),pct(p.weights[i]*100,2),p.units[i],money(p.units[i]*r.close)]))+
        note('Risk parity balances contributions before caps. Growth and Kelly lean on historical averages that proved too hopeful for the highest ranks, so treat their weights with care. Range sizing budgets 0.5% per stock at one average range. All methods limit each position to 0.1% of median turnover.')+
        note('Daily tail loss is the mean of the two worst days in 20 sessions. Covariance shrinks off-diagonal estimates by 30%. This sample cannot bound future losses.'))+jump('quantum','Compare basket searches');
  }
  function quantum(){
    const rows=assets();
    const q=Q.basket(rows,s.n,s.penalty,s.depth);
    return head('Quantum lab','A CPU simulation tests which three names balance upside scores and recent correlations. No quantum hardware is involved.')+
      card('Candidate set',basketControls(rows)+'<div class="qr-controls">'+input('penalty','Correlation penalty',0,2,.1)+input('depth','QAOA layers',1,4)+'</div>')+
      kpis([['Simulated qubits',rows.length],['Possible states',2**rows.length],['Feasible baskets',q.states.length],['Feasible mass',pct(q.mass*100)]])+
      card('Same objective, three methods',table(['Search','Basket','Score'],[['Exhaustive',q.best],['Simulated annealing',q.anneal],['QAOA simulation',q.sim]].map(([k,v])=>[k,v.names.map(esc).join(' · '),num(v.score,4)]))+
       note('The exact search defines the best possible score. The simulator selects the most probable feasible state after a 49-angle grid search. Annealing uses 500 seeded proposals.'))+
      fold('prob','Simulated measurement probabilities',q.states.slice(0,6).map(item=>'<div class="qr-bar"><span>'+item.names.map(esc).join(' · ')+'</span>'+meter(100*item.p/q.sim.p)+'<b>'+pct(100*item.p,2)+'</b></div>').join('')+
        note('Bars are scaled to the most frequent feasible basket. The percentages are absolute quantum state probabilities. They do not estimate a profit. The score sums model chances and subtracts the penalty times positive pair correlations.'))+jump('models','View quantum kernel results');
  }

  const needsStudy=()=>['replay','validation','models'].includes(s.page);
  function backtest(validation){
    const opts=Object.assign({},s,{goal:target[s.n]});
    const batches=s.study.batches[s.n].slice(s.offset);
    const t=Q.replay(batches,opts),b=Q.replay(batches,opts,'range');
    const form='<div class="qr-controls"><label>Exit rule'+choose('mode',modes)+'</label>'+input('budget','Starting ₹',1000,100000000)+input('size','Per share %',1,30)+
      input('cost','Cost %',0,5,.01)+(s.mode==='fixed'||s.mode==='trail'?input('stop','Stop %',1,20,.5):'')+
      '<label>First group'+choose('offset',{0:'First',1:'Second',2:'Third'})+'</label></div>'+
      '<label class="qr-check"><input type="checkbox" data-stress '+(s.stress?'checked':'')+'> Stress unverified slots at −20% each</label>';
    const intro=head(validation?'Original strategy validation':'Original strategy backtest','Every '+s.n+' sessions, take the top three on the prior close. Enter at the next open and reserve each position’s capital through the end of its group.')+
      fold('assumptions','Change backtest settings',form+note(day(t.dates[0])+' – '+day(t.dates[t.dates.length-1])+' · '+batches.length+' groups · '+t.unknown+' unverified slots. Whole shares, idle cash earns zero, no leverage or taxes.'))+
      kpis([['Model CAGR',val(t.cagr)],['Range CAGR',val(b.cagr)],['Worst drawdown',val(t.dd)],['Ending value',money(t.cash)]]);
    if(validation){
      const stats=Q.validate(t,b),range=v=>sign(v[0])+' to '+sign(v[1]);
      const risk=Q.replay(batches,{...opts,cost:s.cost+.5});
      const missing=Q.replay(batches,{...opts,stress:true});
      const worst=t.daily.indexOf(Math.min(...t.daily));
      return intro+card('1,000 paired simulations',table(['Measure','Central 95% of resamples'],[
        ['Annualised growth',range(stats.annual)],['Growth difference vs range',range(stats.edge)],['Drawdown at group ends',range(stats.draw)]])+
        note('Each simulation resamples consecutive groups covering at least 20 sessions. '+pct(stats.loss)+' ended below starting capital. Short samples and choosing settings after viewing results can overstate confidence.'))+
        card('Stress tests',table(['Scenario','Result'],[
          ['Round-trip costs +0.50 points',sign(risk.cagr)+' CAGR'],['Unverified slots lose 20%',sign(missing.cagr)+' CAGR'],
          ['Worst day · '+day(t.dates[worst+1]),sign(t.daily[worst]*100)],
          ['Deflated Sharpe probability',pct(stats.deflated)],
          ['Adjusted one-sided p-value',num(stats.adjusted,4)]])+
          note('Approximate deflated Sharpe uses skew, kurtosis and 20 assumed independent trials. Bonferroni adjustment covers five horizons × four exits. Additional tuning increases the true number of trials.'))+jump('replay');
    }
    return intro+card('Account value in rupees',legend('Model rank','Highest range')+graph(t.curve,'Model versus range daily portfolio value',false,b.curve)+
      '<div class="qr-axis"><span>'+money(s.budget)+'</span><span>'+money(t.cash)+'</span></div>')+
      kpis([['Sharpe',num(t.sharpe,2)],['Sortino',num(t.sortino,2)],['Profit factor',num(t.factor,2)],['Profitable trades',pct(t.win)]])+
      card('Execution record',note(t.trades.length+' trades · '+money(t.fees)+' modelled costs · '+num(t.turnover,2)+'× annual purchases vs equity. Ratios assume zero risk-free return and 252 sessions.')+
      table(['Entry','Share','Exit','Net','P&L'],t.trades.slice(-8).reverse().map(x=>[day(x.date),esc(x.symbol),x.why,val(x.net),money(x.pnl)]))+
      '<div class="qr-flex">'+btn('data-export','Download trades')+jump('validation','Stress test')+'</div>')+
      fold('goal','Doubling goal',note('100% CAGR requires 5.95% compounded each month. On this interval, doubling every year would end at '+money(s.budget*2**t.years)+'. This is an arithmetic comparison, with no promised return.'))+
      note('Missing slots otherwise remain in cash. Costs apply once per round trip. Stops win ambiguous bars and can gap lower. A trailing floor rises with each close and tightens after the target. Daily bars assume fills even at price limits. This replay is separate from Beta and the paper ledger.');
  }

  function models(){
    const study=s.study.study[s.n];
    const rows=Object.entries(s.study.challengers).sort((a,b)=>a[1].brier-b[1].brier);
    return head('Model comparison','The daily XGBoost model estimates a target touch from the next open. The replay uses annual fits, with two prior years reserved for calibration.')+
      kpis([['Verified outcomes',num(study.count,0)],['AUC',num(study.auc,3)],['Brier error',num(study.brier,4)],['Observed rate',pct(study.observed)]])+
      card('Calibration · +'+target[s.n]+'% in '+s.n+' sessions',legend('Model estimate','Observed')+
       study.bins.map(([count,p,y])=>'<div class="qr-bar"><span>'+num(count,0)+' cases</span><span>'+meter(p)+meter(y,true)+'</span><b>'+pct(p)+' / '+pct(y)+'</b></div>').join('')+
       note('Grouped by 10-point probability bands. AUC measures ordering. Smaller Brier error means more accurate probability estimates.'))+
      card('Top three each day',table(['Signal year','Signals','Unknown','Target touch','Mean net close'],Object.entries(study.years).map(([k,v])=>[k,v.count,v.unknown,pct(v.hits,2),val(v.net)]))+
      note('Daily signals overlap. Unverified outcomes count as misses and are omitted from average returns.'))+
      fold('models','Compare nine models · +10% in 10 sessions',table(['Model','AUC','Brier','Top 3 hit','Net close'],rows.map(([name,o])=>[esc(name),num(o.auc,4),num(o.brier,5),pct(o.hits,2),val(o.net)]))+
        note('Fixed comparison across '+num(rows[0][1].count,0)+' verified stock dates. Trained on 2017–21, calibrated on 2022–23 and evaluated from 2024 through '+day(s.study.through)+'. The best result can arise by chance.')+
        note('Temporal fusion uses a compact gated LSTM and attention. The graph uses five correlated peers. Quantum kernel uses four simulated qubits. Challengers do not replace the daily model automatically.'))+jump('validation');
  }
  function paper(d){
    const log=d.ledger;
    if(!log)return empty('Forward storage is unavailable. No simulated outcomes have been substituted.');
    const h=log.stats[s.n],k=h.verified;
    return head('Forward paper trading','Each pre-open snapshot fixes all eligible forecasts. Track the three highest ranks per horizon under a next-open to final-close rule.')+
      kpis([['Frozen dates',log.days],['Verified picks',k],['Target touches',h.hits],['Mean net close',val(k?h.net/k:null)]])+
      card('Latest observations',note((log.saved?'Latest snapshot frozen '+day(log.saved)+' · '+log.saved.slice(11,16)+' IST.':'No pre-open snapshot for this session. Late visits cannot backdate a signal.')+
        ' '+h.missing+' unverified outcomes. Version '+esc(log.version)+'.')+
        (h.rows.length?table(['Entry session','Share','Estimate','Target','Net close'],h.rows.map(x=>[day(x.session),esc(x.symbol),pct(x.p),x.result?(x.result.hit?'Reached':'Missed'):(x.end?'Unknown':'Pending'),x.result?val(x.result.net):'—'])):empty('The first eligible pre-open observation starts this record.')))+
      fold('learn','First learning experiment',kpis([['All matured forecasts',h.all_count],['Model Brier',num(h.all_count?h.squared/h.all_count:null,4)],['Updated Brier',num(h.all_count?h.shadow/h.all_count:null,4)]])+
        note('Each completed window updates the observed rate within its forecast band. The next parallel estimate starts with 20 observations of weight on the original model. Lower error is better. In our 2024 to 2026 test this method made the forecasts worse, so it is recorded here but never used. See Learned for the method in use.'))+
      note('Paper entries can overlap. They are independent measurements with 0.49% round-trip costs. No actual trades, brokerage connection or realised portfolio performance.');
  }

  function deskRows(rows,markHeld=true){
    return table(['Rank','Share','Close','Touch +10%','Touch −10%','Momentum','Linear','Trees'],rows.map(r=>[r.rank,
      '<a href="stock.html?ticker='+encodeURIComponent(r.symbol)+'">'+esc(r.symbol)+'</a>'+(markHeld&&r.held?' · held':''),
      money(r.close,2),pct(r.up,0)+meter(r.up),pct(r.down,0)+meter(r.down,true),r.momentum,r.linear,r.trees]));
  }
  function deskList(d){
    const q=s.deskSearch.toLowerCase(),found=d.rows.filter(r=>(r.symbol+' '+r.name).toLowerCase().includes(q));
    return (found.length?deskRows(found.slice(0,s.limit),true):empty('No eligible share matches your search.'))+
      (found.length>s.limit?btn('data-more','Show more · '+(found.length-s.limit)+' remaining'):'');
  }
  function deskPage(){
    const d=s.desk;
    if(!ownerKey())return empty('The Quant Desk needs the admin key on this device.');
    if(!d||d.status!=='ready'){
      const p=d&&d.progress;
      return '<div class="qr-card qr-wait">'+icon('desk')+'<h2>'+(d===false||(d&&d.status==='unavailable')?'Quant Desk unavailable':'Preparing the Quant Desk')+'</h2><p>'+
        (d===false?'The server did not answer. Try again in a minute.':d&&d.status==='unavailable'?'NSE’s latest file could not be read. The server tries again by itself.':
        'The first build reads over a year of daily NSE files and takes a few minutes.'+(p?' '+p[0]+' of '+p[1]+' sessions ready.':''))+'</p>'+btn('data-refresh','Check again')+'</div>';
    }
    const c=d.paper.curve,last=c[c.length-1],from=v=>v==null?'—':val(v-100),past=d.proof['2022-26'],risk=d.proof.risk,live=d.settled;
    const held=d.rows.filter(r=>r.held),review=d.paper.reviews[0];
    const away=review?review.held.filter(x=>!held.some(r=>r.symbol===x)):[];
    const hasN500=c.some(x=>x[3]!=null);
    return head('Quant Desk','Ranks slowly, holds '+d.rule.size+' shares and shows both sides of the risk. A paper record, visible only to you.')+
      kpis([['Paper basket',last?from(last[1]):'Starts at the open'],['Nifty 500',last?from(last[3]):'—'],['Average share',last?from(last[2]):'—'],['Mornings saved',num(d.frozen,0)]])+
      (c.length>1?card('Paper value since '+day(c[0][0]),(hasN500?legend('Basket','Average share','Nifty 500'):legend('Basket','Average share'))+
        graph([100,...c.map(x=>x[1])],'Paper basket, average share and Nifty 500, starting at 100',false,[100,...c.map(x=>x[2])],false,hasN500?[100,...c.map(x=>x[3])]:null)):'')+
      card('The basket',(review?note('Chosen before the open on '+day(review.day)+', in equal parts. Reviewed every '+d.rule.review+' sessions. A share stays while it ranks in the first '+d.rule.keep+'. Its value is after '+d.rule.cost+'% costs. The other two lines pay none.')+
        deskRows(held,false)+(away.length?note('Held, but not ranked today: '+away.map(esc).join(', ')+'.'):''):empty('The first basket is saved the next time the ranks are ready before 09:15 IST.')))+
      card('Every ranked share','<div class="qr-controls"><label>Find a share<input type="search" id="qr-desk-search" value="'+esc(s.deskSearch)+'"></label></div><div id="qr-desk-rows">'+deskList(d)+'</div>'+
        note('The two chances cover the next 21 sessions from the next open and come from the share’s average daily range. Both can happen in one month. They say how far a share may move, not which way. The last three columns are each method’s opinion out of 100.')+
        (d.saved?'':note('Today’s ranks were not ready before 09:15 IST, so they are not in the record.')))+
      card('Scorecard',live.mornings?table(['After 21 sessions','Said','Happened'],[['Touched +10%',pct(live.up_said),pct(live.up_was)],['Touched −10%',pct(live.down_said),pct(live.down_was)]])+
        kpis([['First '+d.rule.size+' ranks · month',val(live.top)],['Average share · month',val(live.average)],['Mornings judged',num(live.mornings,0)]]):
        empty('The first live results arrive 21 sessions after the first saved morning.'))+
      card('What the past test found',table(['2022 to 2026','Quant Desk','Nifty 500','Average share'],[
        ['A year',val(past.year),val(past.nifty500_year),val(past.average_share_year)]])+
        kpis([['Worst fall',val(past.worst_fall)],['Months up',pct(past.months_up)],['Months of +10%',pct(past.months_over_10)]])+
        note('After '+d.rule.cost+'% costs for the basket, before tax. Its lead over the average share could be chance: t is '+num(past.t_vs_average,1)+', and 2 is the usual bar. In the same years the meter said '+
        pct(risk.up.said)+' for a rise and '+pct(risk.up.happened)+' happened, and '+pct(risk.down.said)+' for a fall and '+pct(risk.down.happened)+' happened. Trained through '+day(d.through)+'.'));
  }

  const inputs={atr_pct:'Daily range, 20 days',atr5_pct:'Daily range, 5 days',market_pct:'Market’s week',down_rms:'Size of falls',up_rms:'Size of rises',
    upside_pct:'Room to the recent high',downside_pct:'Room to the recent low',breadth:'Shares rising',volatility:'Volatility',turnover_cr:'Turnover',
    volume_x:'Volume',sustained_x:'Lasting volume',change_pct:'Day’s move',week_pct:'Week’s move',month_pct:'Month’s move',gap_pct:'Opening gap',
    location:'Close within the day',breakout_pct:'Distance to breakout',range_ratio:'Range change',best_day:'Best day',worst_day:'Worst day',gap_bias:'Usual gap',
    volume_pressure:'Buying pressure',relative_pct:'Strength against the market',close_volume:'Volume near the high',impulse:'Impulse',asymmetry:'Rises against falls'};
  function lessons(d){
    const l=d.ledger?.learning;
    const top=head('Price model lessons','Each evening the legacy touch-without-stop models (under Tools → All share forecasts) are marked against real prices and retrained. The price screen is separate and static; the original model stays beside the learner as an opt-in referee.');
    if(!l)return top+empty('The lessons are unavailable right now. The saved forecasts are not affected.');
    const terms=Object.keys(target),night=l.students[0],news=night&&Math.max(...terms.map(n=>night.added[n]||0));
    const judged=Math.max(...terms.map(n=>l.score[n].mornings));
    const verdict=n=>{const r=l.score[n];
      return !l.using?'Original in use':r.active&&r.t>2?'Learning is ahead':r.mornings>=l.proof&&!r.active?'Original is back in use':r.mornings<l.proof?'Shadow testing · '+r.mornings+' of '+l.proof:r.t>2?'Learning is ahead':'Original kept';};
    return top+
      kpis([['Trained on results to',l.through?day(l.through):'Not yet'],['Times retrained',num(l.nights,0)],['Mornings saved',num(l.saved,0)],['Mornings compared',num(judged,0)]])+
      card('Latest lesson',night?'<p>'+(news?'The model studied about '+num(news,0)+' new results':'The model studied every result')+' on '+day(night.trained)+'. It has now seen up to '+num(Math.max(...Object.values(night.rows)),0)+' past cases since '+day(night.first)+'.</p>'+
          table(['Forecast','What it relies on most'],terms.map(n=>['+'+target[n]+'% in '+n+' sessions',night.inputs[n].map(([k,v])=>esc(inputs[k]||k)+' '+pct(v,0)).join(' · ')]))+
        (l.through===l.using?'':note('This model starts with the next forecasts to be saved. Today’s were saved '+(l.using?'with the one trained to '+day(l.using):'with the original model')+'.')):
        empty('The first nightly training has not finished yet. Until then every forecast comes from the original model.'))+
      card('Is learning helping?',table(['Forecast','Accuracy gain','First three, learned','First three, original','Verdict'],terms.map(n=>{const r=l.score[n];
          return ['+'+target[n]+'% in '+n+' sessions',r.better==null?'—':val(r.better),r.learned?val(r.learned.top):'—',r.original?val(r.original.top):'—',verdict(n)];}))+
        note('Opt-in referee: the nightly model runs in shadow mode until it beats the original over '+l.proof+' mornings (t > 2). Until proven, Tools → All share forecasts keeps the original model live.'))+
      card('Marked homework',l.diary.length?l.diary.map((x,i)=>'<details data-fold="lesson-'+x.day+'" class="qr-fold"'+(i?'':' open')+'><summary>'+day(x.day)+'</summary><div>'+
          table(['Forecast','Made on','Said','Happened'],x.items.map(r=>['+'+target[r.n]+'% in '+r.n+' sessions',day(r.morning),pct(r.said),pct(r.was)]))+'</div></details>').join(''):
        empty('The first forecasts are marked when their time is up.'))+
      (l.missed.length?card('Mornings missed','<p>No forecast was saved before 09:15 on '+l.missed.map(day).join(', ')+'. Those days teach nothing, and they are never filled in later.</p>'):'')+
      card('What the test said first','<p>Several ways of learning were tried on 2020 to 2026. Correcting the percentages every day made 2024 to 2026 slightly worse, so it is not used. Training again on all the results made the errors 0.1% to 2.6% smaller. That is a real but small gain.</p>'+
        note('In that test the model trained again each quarter. Learning makes the chances more accurate. It has not made the first three ranks profitable at every period.'));
  }

  function area(){
    if(s.page==='desk')return deskPage();
    const d=s.daily;
    if(s.page==='tools')return tools();
    if(s.page==='results')return results();
    if(needsStudy()){
      if(!s.study)return empty(s.study===false?'Historical files unavailable. '+btn('data-refresh','Retry'):'Loading verified historical observations…');
      return s.page==='models'?models():backtest(s.page==='validation');
    }
    if(!d||d.status!=='ready'){
      const bad=d===false||(d&&d.status==='unavailable');
      return '<div class="qr-card qr-wait">'+icon('quantum')+'<h2>'+(bad?'NSE history unavailable':'Checking 21 completed sessions')+'</h2><p>'+
        (bad?'The latest dated snapshot could not be verified.':'The first load can take a little longer. Explore the historical study while you wait.')+
        '</p><div class="qr-flex">'+jump('models','Explore models')+btn('data-refresh','Check again')+'</div></div>';
    }
    if(!d.rows.length)return empty('No eligible shares on '+day(d.asof)+'.');
    const r=focus();
    switch(s.page){
      case 'today':return shortlist(d);
      case 'rebound':return reboundPage(d);
      case 'newsTrial':return today(d);
      case 'screen':return priceScreen(d);
      case 'lessons':return lessons(d);
      case 'catalysts':return catalystsPage(d);
      case 'journal':return journal(d);
      case 'learned':return report20(d);
      case 'newsLessons':return learned(d);
      case 'upmove':return upmovePage(d);
      case 'rank':return ranks(r);
      case 'market':return marketPage(d);
      case 'rotation':case 'news':case 'flow':return evidence(d);
      case 'breaks':return diagnostics(r);
      case 'strategies':return strategies(d);
      case 'exit':return exits(r);
      case 'weights':return weights();
      case 'paper':return paper(d);
      case 'quantum':return quantum();
      default:return '';
    }
  }

  function paint(scroll=false){
    if(!s.on)return;
    const d=s.daily,ready=d&&d.status==='ready';
    const prev=host.contains(document.activeElement)?document.activeElement:null;
    const key=prev&&['page','count','term','sleeve','opt','num','stock','pin'].find(k=>prev.dataset[k]!=null);
    const keep=host.dataset.page===s.page && host.dataset.plan===String(s.plan);
    const expanded=keep?new Set(Array.from(host.querySelectorAll('details[open]'),d=>d.dataset.fold)):new Set();
    host.dataset.page=s.page;host.dataset.plan=s.plan;
    host.innerHTML='<div class="qr"><header class="qr-top"><h1>Quantum Research</h1>'+
      '<div class="qr-status"><span>'+(ready?'NSE close · '+day(d.asof):'NSE daily data')+'</span>'+
      btn('data-refresh aria-label="Refresh research"',icon('replay'))+'</div></header>'+
      navigation()+'<div class="qr-main" id="qr-main">'+area()+'</div>'+
      '<footer>Paper research only · Forecasts can be wrong. No orders are sent.</footer></div>';
    host.querySelectorAll('details').forEach(d=>{if(expanded.has(d.dataset.fold))d.open=true;});
    if(key){
      const next=Array.from(host.querySelectorAll('[data-'+key+']')).find(x=>x.dataset[key]===prev.dataset[key]&&x.offsetWidth);
      if(next)next.focus({preventScroll:true});
    }
    if(scroll&&host.getBoundingClientRect().top<0)host.scrollIntoView({block:'start'});
  }
  function show(page){
    s.page=page;s.limit=10;s.search='';paint(true);
    if(needsStudy()&&s.study==null)loadStudy();
    if(s.page==='results'&&s.paths==null)loadPaths();
    if(page==='desk')loadDesk();
  }
  let timer,epoch=0;
  async function fetchJSON(path){
    const ctl=new AbortController(),to=setTimeout(()=>ctl.abort(),30000);
    try{
      const response=await fetch(path,{signal:ctl.signal,cache:'no-cache'});
      if(!response.ok)throw new Error('Network');
      return await response.json();
    }finally{clearTimeout(to);}
  }
  async function loadStudy(){
    if(s.loading)return;
    s.loading=true;
    try{
      const result=await fetchJSON('quantum-study.json?v=20261222-qr1');
      s.study=result&&result.batches&&result.challengers?result:false;
    }catch(_){s.study=false;}
    s.loading=false;
    if(needsStudy())paint();
  }
  let deskTimer;
  async function loadDesk(){
    clearTimeout(deskTimer);
    const key=ownerKey();
    if(!key)return;
    try{
      const response=await fetch(api+'/ideas/quantum/desk',{headers:{'X-Admin-Key':key},cache:'no-cache'});
      if(response.status===401){try{localStorage.removeItem('altaha-admin-key');}catch(_){}}
      const d=response.ok?await response.json():false;
      s.desk=d&&(d.status!=='ready'||Array.isArray(d.rows))?d:false;
    }catch(_){s.desk=false;}
    if(!s.on||s.page!=='desk')return;
    if(document.activeElement?.id!=='qr-desk-search')paint();
    if(s.desk&&s.desk.status!=='ready')deskTimer=setTimeout(()=>{if(s.on&&s.page==='desk'&&!document.hidden)loadDesk();},8000);
  }
  async function refresh(){
    const request=++epoch;
    clearTimeout(timer);
    try{
      const d=await fetchJSON(api+'/ideas/quantum');
      if(!s.on||request!==epoch)return;
      if(!d||!d.session||!['ready','building','unavailable'].includes(d.status)||(d.status==='ready'&&!Array.isArray(d.rows)))throw new Error('Missing snapshot');
      if(s.daily&&s.daily.session!==d.session){
        s.selected='';s.basket=[];s.high=s.entry=0;
      }
      s.daily=d;
    }catch(_){if(request!==epoch)return;s.daily=false;}
    if(!s.on)return;
    if(!host.querySelector('input:focus, summary:focus')||!host.querySelector('.qr-main>*:not(.qr-wait)'))paint();
    timer=setTimeout(()=>{if(!document.hidden&&s.on)refresh();},s.daily?.status==='building'?5000:120000);
  }
  function csv(){
    const runs=Q.replay(s.study.batches[s.n].slice(s.offset),{...s,goal:target[s.n]});
    const lines=[['Share','Entry','Exit','Reason','Net percent','Profit rupees'],...runs.trades.map(t=>[t.symbol,t.date,t.end,t.why,t.net,t.pnl])];
    download(lines,'Altaha-'+s.n+'-sessions.csv');
  }
  function download(lines,filename){
    const url=URL.createObjectURL(new Blob([lines.map(line=>line.map(v=>typeof v==='number'?v.toFixed(4):'"'+String(v).replace(/^[=+@-]/,"'$&").replace(/"/g,'""')+'"').join(',')).join('\n')],{type:'text/csv'}));
    const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  host.addEventListener('click',e=>{
    const b=e.target.closest('button');
    if(!b)return;
    const x=b.dataset;
    if(x.page)return show(x.page);
    if(x.count){s.count=Number(x.count);paint();return;}
    if('refresh' in x){
      if(s.page==='results'){s.paths=null;paint();loadPaths();return;}
      if(needsStudy()){s.study=null;paint();loadStudy();return;}
      if(s.page==='desk'){s.desk=null;paint();loadDesk();return;}
      s.daily=null;paint();refresh();return;
    }
    if('retryPaths' in x)return loadPaths();
    if('pathCsv' in x){
      const data=s.paths.results[s.plan].history;
      return download([['Share','Entry date','Entry price','Shares','Exit date','Exit price','Exit rule','Net percent','Profit rupees'],
        ...data.map(t=>[t.symbol,t.start,t.entry,t.qty,t.finish,t.exit,t.reason,t.net,t.pnl])],'Altaha-paper-study-'+s.plan+'.csv');
    }
    if('export' in x)return csv();
    if(x.term){
      s.n=Number(x.term);
      if(s.page==='rank'&&!s.selected)s.search='';
    }else if(x.stock){
      s.selected=x.stock;s.entry=s.high=0;
      if(s.page!=='rank')return show('rank');
    }else if(x.pin){
      if(s.basket.includes(x.pin))s.basket=s.basket.filter(a=>a!==x.pin);
      else if(s.basket.length<8)s.basket.push(x.pin);
      else {b.textContent='Basket full · 8';return;}
    }else if('clear' in x)s.basket=[];
    else if('more' in x)s.limit+=20;
    else if(x.sleeve)s.section=x.sleeve;
    else if(x.cat)s.catFilter=x.cat;
    else return;
    paint(!!x.stock);
  });
  host.addEventListener('input',e=>{
    if(e.target.hasAttribute('data-example')){
      const box=e.target.closest('.qr-example');
      box.querySelector('output').textContent=illustrate(+box.dataset.distance,
        +box.querySelector('[data-example="entry"]').value,Number(box.querySelector('[data-example="peak"]')?.value));
      return;
    }
    if(e.target.id==='qr-desk-search'){
      s.deskSearch=e.target.value;s.limit=10;
      host.querySelector('#qr-desk-rows').innerHTML=deskList(s.desk);
      return;
    }
    if(e.target.id!=='qr-search')return;
    s.search=e.target.value;s.limit=10;
    host.querySelector('#qr-rows').innerHTML=picks();
  });
  host.addEventListener('change',e=>{
    const el=e.target,{opt,num}=el.dataset;
    if(opt==='page')return show(el.value);
    if(opt)s[opt]=['offset','plan','n','rebound'].includes(opt)?Number(el.value):el.value;
    else if(num){
      const value=Math.max(+el.min,Math.min(+el.max,Number(el.value)||0));
      s[num]=num==='depth'?Math.round(value):value;
    }
    else if(el.hasAttribute('data-stress'))s.stress=el.checked;
    else return;
    paint();
  });
  document.addEventListener('visibilitychange',()=>{if(s.on&&!document.hidden){if(s.page==='desk')loadDesk();else refresh();}});
  window.AltahaQuantum={open(){
    if(s.on)return;
    s.on=true;paint();refresh();
    if(needsStudy()&&s.study==null)loadStudy();
    if(s.page==='results'&&s.paths==null)loadPaths();
    if(s.page==='desk')loadDesk();
  },close(){s.on=false;++epoch;clearTimeout(timer);clearTimeout(deskTimer);}};
  // A direct link can select this view before the deferred module arrives.
  if(host.style.display==="block")window.AltahaQuantum.open();
})();
