/* Cash and sector reports have separate clocks. Never infer buyer identity from delivery. */
(function(root, factory) {
  const desk = factory();
  if (typeof module === 'object' && module.exports) module.exports = desk;
  else root.AltahaFlowDesk = desk;
})(typeof window !== 'undefined' ? window : this, function() {
  'use strict';
  const esc = x => String(x ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const valid = Number.isFinite;
  const sum = xs => xs.length && xs.every(valid) ? xs.reduce((a,b)=>a+b,0) : null;
  const amount = x => valid(x) ? (x<0?'−':x>0?'+':'')+Math.abs(x).toLocaleString('en-IN',{maximumFractionDigits:1}) : '—';
  const tone = x => x>0?'positive':x<0?'negative':'';
  const ink = (x,suffix='') => '<b class="'+tone(x)+'">'+amount(x)+(valid(x)?suffix:'')+'</b>';
  const plain = (x,suffix) => valid(x)?x.toLocaleString('en-IN',{maximumFractionDigits:2})+suffix:'—';
  const date = iso => iso ? new Date(iso+'T00:00:00Z').toLocaleDateString('en-IN',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'}) : 'Unavailable';
  const cards = d => (d.sectors||[]).concat(d.unscored||[]);
  const latest = (d,c) => c?.fpi?.period_end && c.fpi.period_end===d.fpi?.latest_period?.end ? c.fpi.latest_cr : null;
  const metric = (label,value) => '<div><small>'+esc(label)+'</small><strong>'+value+'</strong></div>';
  const button = (key,val,name,on=false) => '<button type="button" data-fd="'+key+'" data-val="'+esc(val)+'" aria-pressed="'+on+'">'+esc(name)+'</button>';
  const group = (label,html) => '<div class="fd-actions" role="group" aria-label="'+esc(label)+'">'+html+'</div>';
  const sector = c => '<button type="button" class="fd-link" data-sector="'+esc(c.slug)+'">'+esc(c.short)+' ↗</button>';
  const head = (name,note,controls='') => '<div class="fd-head"><div><h3>'+esc(name)+'</h3><p>'+esc(note)+'</p></div>'+controls+'</div>';
  const box = (key,content,extra='') => '<section id="fd-'+key+'" class="fd-panel '+extra+'">'+content+'</section>';
  const nothing = text => '<p class="fd-note">'+esc(text)+'</p>';
  const table = (headers,rows) => '<div class="fd-scroll"><table><thead><tr>'+headers.map(h=>'<th scope="col">'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';

  function spark(xs,label) {
    if (!xs || xs.length<2 || !xs.every(valid)) return '';
    const lo=Math.min(...xs), span=Math.max(...xs)-lo;
    const pts=xs.map((x,i)=>[i*120/(xs.length-1),span?32-28*(x-lo)/span:18]);
    const path='M'+pts.map(([x,y])=>x.toFixed(1)+' '+y.toFixed(1)).join(' L');
    return '<svg class="fd-spark" viewBox="0 0 120 38" preserveAspectRatio="none" role="img" aria-label="'+esc(label+' · '+xs.join(', '))+'"><path d="'+path+' V38H0Z" fill="currentColor" opacity=".1"/><path d="'+path+'" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" fill="none"/></svg>';
  }
  function cashSummary(d,windowSize) {
    const days=d.market?.days||[], recent=days.slice(-windowSize);
    const totals=['fii','dii'].map(k=>sum(recent.map(r=>r[k])));
    return totals.concat(sum(totals)).map((v,i)=>{
      const points=days.slice(-20).map(r=>i===2?sum([r.fii,r.dii]):r[['fii','dii'][i]]);
      return '<div class="fd-total '+tone(v)+'"><span>'+['FII · Foreign','DII · Domestic','Combined net'][i]+'</span><strong>'+amount(v)+'</strong><small>'+(v===null?'Incomplete':v>0?'Net buying':v<0?'Net selling':'Balanced')+'</small>'+spark(points,'Net ₹ crore, last '+points.length+' recorded sessions')+'</div>';
    }).join('');
  }
  function overview(d,s) {
    const days=d.market?.days||[], n=days.length;
    const windows=[1,5,20,60].filter(k=>k<=n);
    return '<div class="fd-head"><small>NSE cash · Provisional · ₹ crore · '+date(days[n-1]?.date)+'</small>'+
      group('Recorded cash sessions',windows.map(k=>button('cash',k,k+'D',s.cash===k)).join(''))+'</div>'+
      '<div class="fd-totals" aria-live="polite">'+cashSummary(d,s.cash)+'</div>'+
      '<nav class="fd-nav" aria-label="Money Flow sections">'+[['river','Money River'],['pulse','Overview'],['rotation','Sector rotation'],['smart','Smart money'],['history','History'],['portfolio','My portfolio'],['alerts','Alerts']].map(([k,v])=>button('jump',k,v,k==='river')).join('')+'</nav>';
  }

  // Aggregate the small tails separately so all six displayed streams reconcile.
  function streams(heat,i,expanded) {
    const rows=(heat.rows||[]).map(r=>({...r,value:r.cells[i]?.net_cr})).filter(r=>valid(r.value));
    const split=[1,-1].map(sign=>rows.filter(r=>sign*r.value>0).sort((a,b)=>Math.abs(b.value)-Math.abs(a.value)));
    const limits=[Math.max(3,6-split[1].length),Math.max(3,6-split[0].length)];
    return {known:rows.length,groups:split.map((xs,k)=>{
      const limit=limits[k];
      if(expanded||xs.length<=limit)return xs;
      const tail=xs.slice(limit-1);
      return xs.slice(0,limit-1).concat({short:'Other '+(k?'outflows':'inflows')+' ('+tail.length+')',value:sum(tail.map(r=>r.value))});
    })};
  }
  function river(d,s) {
    const heat=d.heatmap||{}, periods=heat.periods||[],i=s.period,p=periods[i];
    if(!p)return head('Money River','Awaiting the first NSDL report.');
    const {groups,known}=streams(heat,i,s.expanded), shown=groups.flat(), n=shown.length;
    const totals=groups.map(rows=>sum(rows.map(x=>x.value))??0);
    const picker=group('NSDL fortnight',button('period',-1,'‹')+'<select data-fd-choice="fortnight" aria-label="NSDL period">'+periods.map((t,j)=>'<option value="'+j+'" '+(i===j?'selected':'')+'>'+date(t.end)+'</option>').join('')+'</select>'+button('period',1,'›')+button('replay',0,s.playing?'Pause':'Replay',s.playing));
    const title=head('Money River','FPI equity · ₹ crore · '+date(p.start)+' – '+date(p.end),picker);
    if(!n)return title+nothing(known?'No non-zero reported flows.':'No sector data for this period.');
    const peak=Math.max(...shown.map(r=>Math.abs(r.value))), height=n*52;
    let start=0,paths='',labels='',sums='';
    groups.forEach((rows,k)=>{
      if(!rows.length)return;
      const centre=(start+rows.length/2)*52;
      let y=centre-(Math.abs(totals[k])/peak*41+3*(rows.length-1))/2;
      const color=k?'var(--flow-outhead)':'var(--flow-inhead)';
      sums+='<div style="grid-row:span '+rows.length+'"><small style="color:'+color+'">'+(k?'Outflows':'Inflows')+'</small><strong>'+amount(totals[k])+'</strong></div>';
      rows.forEach(r=>{
        const h=Math.abs(r.value)/peak*41, end=(start+.5)*52-h/2;
        const path='M0 '+y+' C175 '+y+' 211 '+end+' 400 '+end+' v'+h+' C211 '+(end+h)+' 175 '+(y+h)+' 0 '+(y+h)+'Z';
        const line='M0 '+(y+h/2)+' C175 '+(y+h/2)+' 211 '+(end+h/2)+' 400 '+(end+h/2);
        paths+='<g data-band="'+start+'"><path d="'+path+'" fill="url(#fd-r'+k+')"/><path d="M0 '+y+'v'+h+' M400 '+end+'v'+h+'" stroke="'+color+'" stroke-width="4"/>'+
          (h>3?'<path class="fd-current" d="'+line+'" fill="none" pathLength="100" stroke="'+color+'" stroke-width="1.5" stroke-dasharray="6 94" style="animation-delay:'+Math.min(400,start*45)+'ms;animation-direction:'+(k?'reverse':'normal')+'"/>':'')+'</g>';
        labels+='<button type="button" data-stream="'+start+'" '+(r.slug?'data-sector="'+esc(r.slug)+'"':'data-fd="expand"')+'><span>'+esc(r.short)+'</span>'+ink(r.value)+'</button>';
        y+=h+3;start++;
      });
    });
    const changes=(heat.rows||[]).map(r=>({name:r.short,now:r.cells[i]?.net_cr,prior:r.cells[i-1]?.net_cr}))
      .filter(r=>valid(r.now)&&valid(r.prior)).map(r=>({...r,delta:r.now-r.prior}))
      .sort((a,b)=>Math.abs(b.delta)-Math.abs(a.delta));
    const shift=changes[0];
    const insight=shift&&shift.delta?'<div class="fd-shift"><span>Largest change</span> '+esc(shift.name)+' · '+ink(shift.prior)+' → '+ink(shift.now)+' Cr</div>':'';
    return title+'<div class="fd-streams" style="--rows:'+n+'"><div class="fd-sums">'+sums+'</div><div class="fd-water"><svg viewBox="0 0 400 '+height+'" preserveAspectRatio="none" aria-hidden="true"><defs>'+
      ['var(--flow-in)','var(--flow-out)'].map((color,k)=>'<linearGradient id="fd-r'+k+'"><stop stop-color="'+color+'" stop-opacity=".35"/><stop offset="1" stop-color="'+color+'" stop-opacity=".92"/></linearGradient>').join('')+
      '</defs>'+paths+'</svg></div><div class="fd-names">'+labels+'</div></div><div class="fd-foot"><span>'+known+' of '+(heat.rows||[]).length+' reported rows · Net '+ink(sum(totals),' Cr')+'</span>'+
      (n>6||shown.some(r=>!r.slug)?button('expand',0,s.expanded?'Show biggest flows':'Show all flows'):'')+'</div>'+
      insight+'<small>Width reflects size in this fortnight. Net excludes non-sector rows. Select a sector for history and latest stocks.</small>';
  }

  function pulse(d){
    const m=d.insights?.sentiment, score=m?.score, brief=d.insights?.brief;
    const bands=['Strong distribution','Distribution','Neutral','Accumulation','Strong accumulation'];
    const trend=(d.insights?.trend||[]).map(r=>r.score).concat(score);
    const dial='<div class="fd-gauge"><svg viewBox="0 0 200 114" role="img" aria-label="Sentiment '+(score??'unavailable')+' out of 100">'+
      ['var(--dial-sell)','var(--dial-weak)','var(--dial-mid)','var(--dial-firm)','var(--dial-buy)'].map((v,i)=>'<path d="M16 100A84 84 0 0 1 184 100" pathLength="100" fill="none" stroke="'+v+'" stroke-width="13" stroke-dasharray="19 81" stroke-dashoffset="'+(-i*20)+'"/>').join('')+
      (valid(score)?'<circle cx="16" cy="100" r="7" fill="var(--mf-ink)" stroke="var(--mf-card)" stroke-width="3" style="transform-origin:100px 100px;transform:rotate('+score*1.8+'deg)"/>':'')+
      '<text x="100" y="94" text-anchor="middle" font-family="var(--font-display)" font-size="48" fill="currentColor">'+(score??'—')+'</text></svg><b>'+(valid(score)?bands[Math.min(4,Math.floor(score/20))]:'Insufficient coverage')+'</b>'+spark(trend,'Sentiment, recorded snapshots')+'</div>';
    const method='<details><summary>How the index works'+(m?' · '+m.coverage+'% coverage':'')+'</summary>'+
      (m?table(['Input','Weight','Score'],m.parts.map(x=>[esc(x.label),x.weight+'%',plain(x.value,'')])):'')+
      nothing('Experimental, 0–100. Pressure measures five-session net buying relative to absolute net flows. Acceleration compares five and twenty sessions. Breadth counts positive sectors and stocks scoring at least 60. Both cash series and 70% weight coverage are required. Available weights are rescaled. Each band spans 20 points.')+'</details>';
    return '<div class="fd-pair">'+box('pulse',head('Institutional sentiment','Experimental · descriptive only')+dial+method)+
      box('brief',head(brief?.ai?'AI-curated daily brief':'Daily brief',brief?.ai?'Verified facts selected by '+brief.model:'Calculated from reported figures')+
      '<ul class="fd-facts">'+(brief?.lines?.length?brief.lines:['The next evening snapshot will populate this brief.']).map(line=>'<li>'+esc(line)+'</li>').join('')+'</ul>'+
      nothing('Index closes · '+date(d.insights?.index_date)+'   /   Delivery · '+date(d.insights?.delivery_date)))+'</div>';
  }
  function battle(d,s) {
    const days=(d.market?.days||[]).slice(-s.cash);
    const f=sum(days.map(r=>r.fii)),b=sum(days.map(r=>r.dii)),v=Math.abs(f)+Math.abs(b);
    const complete=valid(f)&&valid(b);
    const text=!complete?'Incomplete figures':!v?'Both flows flat':f<0&&b>0?'Domestic buying covered '+Math.round(100*b/-f)+'% of foreign selling':f>0&&b<0?'Foreign buying covered '+Math.round(100*f/-b)+'% of domestic selling':f*b===0?'One side flat':f>0?'Both groups bought':'Both groups sold';
    const leaders=['fii','dii'].map(k=>{
      const known=days.filter(x=>valid(x[k])).sort((a,b)=>a[k]-b[k]);
      return [k.toUpperCase(),...[known.at(-1),known[0]].map(x=>x?ink(x[k])+' · '+date(x.date):'—')];
    });
    return head('FII vs DII',text,group('Comparison period',[1,5,20,60].filter(n=>n<=(d.market?.days?.length||0)).map(n=>button('cash',n,n+'D',n===s.cash)).join('')))+
      '<div class="fd-foot"><span>FII '+ink(f,' Cr')+'</span><span>DII '+ink(b,' Cr')+'</span></div>'+
      (complete&&v?'<div class="fd-bar"><i style="width:'+100*Math.abs(f)/v+'%"></i></div>'+nothing('Share of absolute net activity · FII '+Math.round(100*Math.abs(f)/v)+'% / DII '+(100-Math.round(100*Math.abs(f)/v))+'% · '+days.length+' recorded sessions'):'')+
      (days.length>1?table(['₹ crore','Highest net','Lowest net'],leaders):'');
  }

  function signal(d,c) {
    const flow=latest(d,c), rs=c.rs?.rs_1m;
    if (!valid(flow)||!valid(rs)||flow===0||rs===0) return 'Inconclusive';
    if (flow>0 && c.quadrant==='Improving') return 'Emerging';
    if (flow>0 && rs>0) return 'Leadership';
    if (flow<0 && rs>0) return 'Hidden weakness';
    if (flow<0 && rs<0) return 'Distribution';
    return 'Inflow, price lagging';
  }
  function radar(d,s) {
    const choices=['All','Emerging','Leadership','Hidden weakness','Distribution','Inflow, price lagging','Inconclusive'];
    const list=cards(d).filter(c=>!s.signal||signal(d,c)===choices[s.signal]);
    return head('Smart money radar','Latest NSDL fortnight against one-month performance relative to Nifty 50.',
      '<select aria-label="Sector signal" data-fd-choice="signal">'+choices.map((x,i)=>'<option value="'+i+'" '+(i===s.signal?'selected':'')+'>'+esc(x)+'</option>').join('')+'</select>')+
      (list.length?table(['Sector','FPI · ₹ Cr','Vs Nifty · pts','Price rotation','Signal'],list.map(c=>[sector(c),ink(latest(d,c)),ink(c.rs?.rs_1m),esc(c.quadrant||'—'),esc(signal(d,c))])):nothing('No sectors meet this combination.'))+
      nothing('Emerging requires inflow and improving price momentum. Leadership pairs inflows with outperformance. Hidden weakness pairs outflows with outperformance. Distribution pairs outflows with underperformance. These windows differ.');
  }
  function detector(d,s){
    const list=(d.insights?.leaders||[]).filter(r=>{
      if(s.screen==='quiet')return valid(r.range10)&&r.range10<=6&&r.deliv_ratio>1&&r.vol_ratio_5d>1;
      if(s.screen==='high')return valid(r.near_high)&&r.near_high>=-3;
      if(s.screen==='deals')return r.net>0;
      return s.screen!=='80'||r.score>=80;
    });
    return head('Hidden accumulation','Up to 100 stocks scoring 60+ · Delivery to '+date(d.insights?.delivery_date),
        group('Accumulation filters',[['all','All'],['quiet','Tight range'],['high','Near high'],['deals','Net deals +'],['80','80+']].map(([k,l])=>button('screen',k,l,k===s.screen)).join('')))+
      nothing('Tight range requires a 10-close range ≤6% and rising delivery share and volume vs the previous 20 sessions. Near high means within 3% of the highest close in 20 sessions. Delivery indicates participation, not the identity of a buyer.')+
      (list.length?'<div class="fd-leaders">'+list.slice(0,s.more?100:6).map(r=>{
        const c=cards(d).find(x=>x.slug===r.slug);
        return '<article><div class="fd-foot"><a href="stock.html?ticker='+encodeURIComponent(r.symbol)+'">'+esc(r.symbol)+' ↗</a><b>'+r.score+' / 100</b></div><div class="fd-foot"><small>'+esc(c?.short)+' · FPI '+amount(latest(d,c))+' Cr</small>'+spark(r.closes,'Closing prices ₹')+'</div>'+
          '<div class="fd-factors">'+metric('5D delivery',plain(r.deliv_5d,'%'))+metric('Volume',plain(r.vol_ratio_5d,'×'))+metric('10D range',plain(r.range10,'%'))+'</div>'+
          '<details><summary>Why it stands out</summary>'+nothing((r.reasons||[]).join(' '))+nothing('5D price '+amount(r.chg_5d)+'% · 20D high gap '+plain(r.near_high,'%')+' · Net deals (30D) '+amount(r.net)+' Cr')+'</details></article>';
      }).join('')+'</div>'+(list.length>6?button('more',0,s.more?'Show fewer':'Show all '+list.length):''):nothing('No qualifying stocks with enough data for this filter.'));
  }

  function calendar(d,s){
    const series=d.insights?.calendar||[],months=[...new Set(series.map(x=>x.date.slice(0,7)))];
    const month=months.includes(s.month)?s.month:months.at(-1);
    const days=series.filter(x=>x.date.startsWith(month)),current=days.find(x=>x.date===s.day)||days.at(-1);
    if(!current)return head('Flow calendar','The next recorded cash-market snapshot will populate the calendar.');
    const net=r=>s.side==='both'?sum([r.fii_net,r.dii_net]):r[s.side+'_net'];
    const maximum=Math.max(1,...days.map(r=>Math.abs(net(r))));
    const controls='<select data-fd-choice="month" aria-label="Calendar month">'+months.slice().reverse().map(m=>'<option '+(m===month?'selected':'')+'>'+m+'</option>').join('')+'</select>'+
      group('Participant',['fii','dii','both'].map((k,i)=>button('side',k,['FII','DII','Net'][i],s.side===k)).join(''));
    const total=sum(days.map(net));
    return head('Flow calendar',days.length+' recorded sessions · '+amount(total)+' Cr net · Blanks are unrecorded days',controls)+
      '<div class="fd-cal">'+['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(day=>'<small>'+day+'</small>').join('')+
      days.map(day=>{
        const when=new Date(day.date+'T00:00:00Z'),x=net(day);
        const index=(new Date(month+'-01T00:00:00Z').getUTCDay()+6)%7+when.getUTCDate()-1;
        return '<button class="'+tone(x)+'" style="grid-column:'+(index%7+1)+';grid-row:'+(2+Math.floor(index/7))+';--intensity:'+(6+Math.abs(x)/maximum*20)+'%" data-fd="day" data-val="'+esc(day.date)+'" aria-label="'+date(day.date)+' '+amount(x)+' crore" aria-pressed="'+(day===current)+'"><small>'+when.getUTCDate()+'</small><b>'+amount(x)+'</b></button>';
      }).join('')+'</div><div class="fd-foot"><b>'+date(current.date)+'</b><span>Nifty 50 '+ink(current.nifty,'%')+'</span></div>'+
      table(['₹ crore','Purchases','Sales','Net'],['fii','dii'].map(k=>[k.toUpperCase(),plain(current[k+'_buy'],''),plain(current[k+'_sell'],''),ink(current[k+'_net'])]));
  }
  function study(d,s){
    const list=(d.insights?.studies||[]).filter(r=>r.kind===s.study);
    const controls=group('First positive net after three negatives',['fii','dii','fpi'].map((k,i)=>button('study',k,['FII turns','DII turns','Sector FPI turns'][i],k===s.study)).join(''));
    const rows=[5,20,60].map(n=>{
      const data=list.map(e=>e.results[n]).filter(Boolean);
      const avg=i=>sum(data.map(r=>r[i]))/data.length;
      return [n+'D',data.length,ink(avg(0),'%'),ink(avg(1),'%'),plain(100*data.filter(x=>x[0]>0).length/data.length,'%'),ink(Math.min(...data.map(x=>x[2])),'%')];
    });
    return head('Historical signal study','First net buying after three consecutive '+(s.study==='fpi'?'selling fortnights · Matched sector indices':'selling sessions · Nifty 50'),controls)+
      (list.length?table(['Horizon','Events','Mean return','Nifty 50','Positive','Worst drawdown'],rows)+
        '<details><summary>Inspect entry dates and returns</summary>'+table(['Index','Period end','Recorded by','Entry close','5D','20D','60D'],list.map(e=>[esc(e.label),esc(e.date),esc(e.known),esc(e.entry),...[5,20,60].map(n=>ink(e.results[n]?.[0],'%'))]))+'</details>':
        nothing('No completed events with verified observation dates and at least five later closes. Late imports cannot earn past returns.'))+
      nothing('Entry uses the first Nifty session after all four observations were stored or last revised, in India time. Imports over 3 days late for cash or 15 days late for sectors are excluded. Forward returns use closing prices, before costs. Only complete windows count. Events can overlap. This is an event study, not a trading return.');
  }

  function exposure(d,holdings) {
    const universe=d.insights?.universe||{},bySector=new Map(cards(d).map(c=>[c.slug,c]));
    const grouped=new Map();
    for(const h of holdings){
      const sym=String(h.symbol).toUpperCase().replace(/\.NS$/,'');
      if(valid(+h.qty)&&+h.qty>0)grouped.set(sym,(grouped.get(sym)||0)+Number(h.qty));
    }
    return [...grouped].map(([symbol,qty])=>{
      const [slug,price]=Array.isArray(universe[symbol])?universe[symbol]:[];
      const c=bySector.get(slug);
      return {symbol,c,flow:latest(d,c),value:valid(price)&&price>0?qty*price:null};
    }).sort((a,b)=>b.value-a.value);
  }
  function positions(d){
    return exposure(d,typeof window!=='undefined'?window.AltahaPortfolio?.flowHoldings?.()||[]:[]);
  }
  function portfolio(d){
    const rows=positions(d),priced=rows.filter(r=>r.value),total=sum(priced.map(r=>r.value));
    const weight=sign=>plain(100*priced.filter(r=>Math.sign(r.flow||0)===sign).reduce((a,b)=>a+b.value,0)/total,'%');
    return head('My portfolio','Current holdings · Delivery file closes on '+date(d.insights?.delivery_date)+' · Calculated in this browser',
      '<a class="fd-link" href="#portfolio/portfolio">Portfolio review ↗</a>')+
      (!rows.length?nothing('Add holdings in Portfolio review to see sector exposure here.'):
      (total?'<div class="fd-factors">'+metric('Inflow sectors',weight(1))+metric('Outflow sectors',weight(-1))+metric('Flat or unknown',weight(0))+'</div>':'')+
      nothing(priced.length+' of '+rows.length+' holdings priced. Weights use priced holdings only. Sector flows do not identify purchases of these stocks.')+
      table(['Holding','Weight','Sector','FPI · ₹ Cr','Signal'],rows.map(r=>[esc(r.symbol),r.value?plain(r.value*100/total,'%'):'—',r.c?sector(r.c):'—',ink(r.flow),r.c?esc(signal(d,r.c)):'Unmapped'])));
  }

  const rules={turn:'FII turns positive',pace:'FII selling intensifies',flip:'Sector reverses after 3 outflows',lead:'New leadership',cross:'Stock crosses 80',risk:'Holding in distribution sector',deal:'Net bulk / block buying ≥ ₹10 Cr',diverge:'Price and flows diverge'};
  function matches(d,prefs,held) {
    const found=[],ins=d.insights||{},m=d.market||{},ds=m.days||[];
    function add(key,msg){if(prefs[key])found.push(msg)}
    if(ds.at(-1)?.fii>0 && ds.at(-2)?.fii<0)add('turn','FII selling turned to buying on '+date(ds.at(-1).date));
    if(m.sessions_in_20d===20&&valid(m.fii_5d)&&m.fii_20d<0&&m.fii_5d/5<m.fii_20d/20*1.25)add('pace','Five-session FII selling pace exceeded the 20-session average by over 25%.');
    const chosen=slug=>!prefs.sector||slug===prefs.sector;
    for(const c of cards(d).filter(c=>chosen(c.slug))){
      const cells=d.heatmap?.rows?.find(r=>r.slug===c.slug)?.cells.slice(-4)||[];
      const periods=d.heatmap?.periods?.slice(-4)||[];
      const consecutive=periods.length===4 && periods.slice(1).every((p,i)=>Date.parse(p.start)-Date.parse(periods[i].end)===86400000);
      if(consecutive&&cells.length===4&&cells.slice(0,3).every(r=>r.net_cr<0)&&cells[3].net_cr>0)add('flip',c.short+' reversed to inflow after three outflows.');
      if(ins.previous?.[c.slug] && c.quadrant==='Leading' && ins.previous[c.slug]!=='Leading')add('lead',c.short+' entered Leading.');
      if(latest(d,c)*c.rs?.rs_1m<0)add('diverge',c.short+' · FPI '+amount(latest(d,c))+' Cr vs relative performance '+amount(c.rs.rs_1m)+' pts.');
    }
    for(const r of ins.leaders||[]){
      if(!chosen(r.slug))continue;
      if(r.score>=80&&valid(r.previous)&&r.previous<80)add('cross',r.symbol+' crossed 80 · '+r.score);
      if(r.net>=10)add('deal',r.symbol+' · '+amount(r.net)+' Cr net deals over 30 days.');
    }
    for(const r of held)if(r.c&&chosen(r.c.slug)&&signal(d,r.c)==='Distribution')add('risk',r.symbol+' · '+r.c.short+' is in distribution.');
    return found;
  }
  const prefsKey='altaha.flow-alerts.v1';
  function preferences(){try{return JSON.parse(localStorage.getItem(prefsKey))||{}}catch{return {}}}
  function alerts(d){
    const prefs=preferences(),list=matches(d,prefs,positions(d));
    return head('My flow alerts','Saved on this device · Checks when Money Flow opens and every 15 minutes while visible.',
      '<select data-fd-choice="alertSector" aria-label="Alert sector"><option value="">All sectors</option>'+cards(d).map(c=>'<option value="'+esc(c.slug)+'" '+(prefs.sector===c.slug?'selected':'')+'>'+esc(c.short)+'</option>').join('')+'</select>')+
      '<div class="fd-rules">'+Object.entries(rules).map(([k,label])=>'<label><input type="checkbox" data-rule="'+k+'" '+(prefs[k]?'checked':'')+'>'+label+'</label>').join('')+'</div>'+
      nothing('Cash alerts cover the whole market. Stock alerts cover the displayed accumulation universe. Crossings require a previous stored score.')+
      '<div class="fd-foot">'+button('notify',0,prefs.notify?'Disable browser notifications':'Enable browser notifications',!!prefs.notify)+'<span aria-live="polite" id="fd-notice">'+list.length+' matches</span></div>'+
      (list.length?'<ul class="fd-facts">'+list.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>':'');
  }

  function create(d) {
    return {cash:1,period:(d.heatmap?.periods?.length||0)-1,expanded:false,playing:false,
      screen:'all',signal:0,side:'both',study:'fii',more:false};
  }
  function layout(d,s,views){
    return overview(d,s)+box('river',river(d,s),'fd-ocean')+pulse(d)+box('battle',battle(d,s))+
      views.tiles+views.market+views.heat+'<div id="fd-rotation">'+views.rotation+views.caps+'</div>'+
      box('smart',radar(d,s))+box('detector',detector(d,s))+box('history',calendar(d,s))+
      box('study',study(d,s))+box('portfolio',portfolio(d))+box('alerts',alerts(d))+views.ranking;
  }
  function wire(host,d,s,still) {
    const get=sel=>host.querySelector(sel),many=sel=>Array.from(host.querySelectorAll(sel));
    const ctrl=new AbortController(), opts={signal:ctrl.signal};
    let timer,frame;
    function update(key,fn){
      const target=get('#fd-'+key);
      if(target)target.innerHTML=fn(d,s);
    }
    function stop(){clearTimeout(timer);s.playing=false}
    function paintRiver(){
      // Animate the same sector between ranks. Flow thickness always reflects
      // the newly selected report, including when a sector changes sign.
      const oldPositions=new Map();
      if(!still())many('[data-stream][data-sector]').forEach(el=>{
        oldPositions.set(el.dataset.sector,el.getBoundingClientRect().top);
      });
      update('river',river);
      if(oldPositions.size)many('[data-stream][data-sector]').forEach(el=>{
        const previous=oldPositions.get(el.dataset.sector);
        if(!valid(previous)||!el.animate)return;
        const offset=Math.max(-56,Math.min(56,previous-el.getBoundingClientRect().top));
        if(offset)el.animate([{transform:'translateY('+offset+'px)',opacity:.45},{transform:'translateY(0)',opacity:1}],
          {duration:430,easing:'cubic-bezier(.2,.8,.2,1)'});
      });
      many('[data-fd="period"]').forEach(b=>{
        b.disabled=s.period+Number(b.dataset.val)<0||s.period+Number(b.dataset.val)>=d.heatmap.periods.length;
        b.setAttribute('aria-label',b.dataset.val==='1'?'Next fortnight':'Previous fortnight');
      });
    }
    function replay(){
      if(!host.isConnected||!host.offsetWidth||document.hidden){stop();paintRiver();return}
      s.period++;
      if(s.period>=d.heatmap.periods.length-1)stop();
      paintRiver();
      if(s.playing)timer=setTimeout(replay,1900);
    }
    function refreshBook(){update('portfolio',portfolio);update('alerts',alerts)}
    function notify(){
      const prefs=preferences();
      if(!prefs.notify||window.Notification?.permission!=='granted')return;
      const count=matches(d,prefs,positions(d)).length;
      const stamp=[d.as_of,d.market?.latest?.date,d.fpi?.latest_period?.end].join('/');
      if(count&&prefs.last!==stamp)try {
        new Notification('Altaha · Money Flow',{body:count+' matches in your flow alerts.',tag:'altaha-flow'});
        localStorage.setItem(prefsKey,JSON.stringify({...prefs,last:stamp}));
      }catch{get('#fd-notice').textContent='Browser delivery unavailable. Alerts remain on this page.'}
    }
    function save(key,value){
      try{localStorage.setItem(prefsKey,JSON.stringify({...preferences(),[key]:value}));update('alerts',alerts)}
      catch{get('#fd-notice').textContent='Settings could not be saved on this device.'}
    }
    host.addEventListener('click',async e=>{
      const b=e.target.closest('[data-fd]');if(!b||!host.contains(b))return;
      const key=b.dataset.fd,val=b.dataset.val;
      if(key==='jump'){
        if(val!=='river'&&s.playing){stop();paintRiver()}
        const dest=get('#fd-'+val),bar=get('.fd-nav');
        if(!dest)return;
        const top=dest.getBoundingClientRect().top+scrollY-(parseFloat(getComputedStyle(bar).top)||0)-bar.offsetHeight-12;
        window.scrollTo({top,behavior:still()?'instant':'smooth'});
        return;
      }
      if(key==='period'||key==='replay'||key==='expand'){
        const wasPlaying=s.playing;stop();
        if(key==='expand')s.expanded=!s.expanded;
        if(key==='period')s.period+=Number(val);
        if(key==='replay'&&!wasPlaying&&d.heatmap.periods.length>1){
          if(s.period===d.heatmap.periods.length-1)s.period=0;
          s.playing=true;timer=setTimeout(replay,1900);
        }
        paintRiver();
      }
      if(key==='cash'){
        s.cash=Number(val);
        get('.fd-totals').innerHTML=cashSummary(d,s.cash);
        update('battle',battle);
        many('[data-fd="cash"]').forEach(el=>el.setAttribute('aria-pressed',el.dataset.val===val));
      }
      if(key==='screen'||key==='more'){
        if(key==='screen'){s.screen=val;s.more=false}else s.more=!s.more;
        update('detector',detector);
      }
      if(key==='side'||key==='day'){s[key]=val;update('history',calendar)}
      if(key==='study'){s.study=val;update('study',study)}
      if(key==='notify'){
        if(preferences().notify)save('notify',false);
        else{
          try{
            if(!window.Notification||await Notification.requestPermission()!=='granted')throw Error();
            save('notify',true);notify();
          }catch{get('#fd-notice').textContent='Permission unavailable. In-page alerts still work.'}
        }
      }
      if(!b.isConnected&&e.detail===0){
        const next=many('[data-fd]').find(x=>x.dataset.fd===key&&x.dataset.val===val&&!x.disabled);
        next?.focus({preventScroll:true});
      }
    },opts);
    host.addEventListener('change',e=>{
      const {fdChoice:k,rule}=e.target.dataset,v=e.target.value;
      if(rule)save(rule,e.target.checked);
      if(k==='alertSector')save('sector',v);
      if(k==='fortnight'){stop();s.period=+v;paintRiver()}
      if(k==='signal'){s.signal=+v;update('smart',radar)}
      if(k==='month'){s.month=v;s.day='';update('history',calendar)}
      if(k||rule)get(k?'[data-fd-choice="'+k+'"]':'[data-rule="'+rule+'"]')?.focus({preventScroll:true});
    },opts);
    function focus(e){
      const node=e.target.closest('[data-stream]');
      many('[data-band]').forEach(el=>el.classList.toggle('fd-dim',!!node&&node.dataset.stream!==el.dataset.band));
    }
    const riverNode=get('#fd-river');
    ['pointerover','focusin'].forEach(name=>riverNode.addEventListener(name,focus,opts));
    ['pointerleave','focusout'].forEach(name=>riverNode.addEventListener(name,()=>many('.fd-dim').forEach(el=>el.classList.remove('fd-dim')),opts));
    function navState(){
      frame=null;
      const bar=get('.fd-nav');if(!bar?.offsetWidth)return;
      const buttons=many('[data-fd="jump"]');
      const active=buttons.filter(b=>get('#fd-'+b.dataset.val).getBoundingClientRect().top<=bar.getBoundingClientRect().bottom+30).pop()||buttons[0];
      buttons.forEach(b=>b.setAttribute('aria-pressed',b===active));
    }
    window.addEventListener('scroll',()=>{if(!frame)frame=requestAnimationFrame(navState)},{...opts,passive:true});
    window.addEventListener('altaha-auth',refreshBook,opts);
    window.addEventListener('storage',refreshBook,opts);
    window.addEventListener('altaha-portfolio-ready',refreshBook,opts);
    paintRiver();notify();navState();
    const gauge=get('.fd-gauge circle');
    if(gauge && !still() && gauge.animate && 'IntersectionObserver' in window){
      const io=new IntersectionObserver(events=>{
        if(!events.some(e=>e.isIntersecting))return;
        io.disconnect();
        gauge.animate([{transform:'rotate(0deg)'},{transform:gauge.style.transform}],
          {duration:900,easing:'cubic-bezier(.2,.8,.2,1)'});
      });
      io.observe(gauge.parentNode);
      ctrl.signal.addEventListener('abort',()=>io.disconnect());
    }
    return {refreshBook,stop:()=>{stop();paintRiver()},destroy:()=>{stop();ctrl.abort();cancelAnimationFrame(frame)}};
  }
  return {create,layout,wire,streams,exposure,matches,signal,cashSummary,radar,study};
});
