/* The report is built from one authorised client record. Never read adviser
   drafts, ratings, CRM notes or other accounts to populate the client pages. */
window.AltahaJourney = function (K) {
  'use strict';
  const {S,esc,day,dshort,signed,inr,px,short,pct,ic,qty,finite} = K;
  const money=v=>inr(v,0);
  const amount=v=>signed(v,0);
  const tint=v=>v>0?'wj-pos':v<0?'wj-neg':'';
  const ratio=v=>finite(v)?Number(v).toFixed(1)+'%':'—';
  const start=c=>c.journey?.first||c.events?.at(-1)?.on_date||c.since;
  const asOf=c=>c.journey?.as_of||S.book?.as_of||c.spark?.dates?.at(-1)||K.today();
  const path=(c,ro)=>ro?'#mine/report':'#client/'+c.id+'/report';
  const printLink=(c,ro)=>`<a class="wd-btn primary sm" href="${path(c,ro)}">${ic('file')} Portfolio report</a>`;
  const note='Investment results include trading charges and exclude advisory fees and personal taxes. XIRR is the annualised return on dated cash flows. It needs at least 90 days and a valid solution.';
  const caption=c=>[c.journey?.check_ledger?'Reconcile ledger errors before relying on these balances.':'',
    c.holdings.some(h=>!h.priced)?'Some holdings lack quotes and are valued at cost.':''].filter(Boolean).join(' ');
  const stat=(name,val,sub='',cls='')=>`<div><small>${name}</small><b class="pv ${cls}">${esc(val)}</b>${sub?`<small>${esc(sub)}</small>`:''}</div>`;
  const tag=(text)=>`<span class="wj-cap">${esc(text)}</span>`;
  const signedCell=v=>`<span class="${tint(v)}">${esc(amount(v))}</span>`;
  const sourceName=c=>c.mode==='holdings'?'Recorded capital includes imported cost.':'Net capital includes deposits and automatic top-ups, less withdrawals.';
  function stats(c) {
    return `<div class="wj-stats">
      ${stat('Current value',money(c.value),'As of '+day(asOf(c)))}
      ${stat('Net capital',money(c.capital),'After withdrawals')}
      ${stat('Total profit / loss',amount(c.profit),'Since first entry',tint(c.profit))}
      ${stat('XIRR',pct(c.xirr),'Annualised',tint(c.xirr))}
    </div>`;
  }
  function cover(c,desk,report=false) {
    const firm=desk.firm||desk.display_name||'Your adviser';
    return `<header class="wj-cover">
      <img src="wealth-coast.png" alt="">
      <div class="wd-cid"><div>${tag(report?'Portfolio review':'Your portfolio')}
      <h2 class="pv">${esc(c.name)}</h2>
      <p>${esc(firm)}</p>
      <small>${esc(day(start(c)))} – ${esc(day(asOf(c)))}</small></div></div>
    </header>`;
  }
  function series(c) {
    const dates=c.spark?.dates||[], values=c.spark?.values||[];
    const marks=dates.map((d,i)=>[d,values[i]]).filter(([d,v])=>d>=start(c)&&d<=asOf(c)&&finite(v));
    if (marks.length<2) return '<p class="wj-hint">A value chart will appear when two dated portfolio values are available.</p>';
    const low=Math.min(...marks.map(r=>r[1])), high=Math.max(...marks.map(r=>r[1]));
    const X=i=>4+692*i/(marks.length-1),Y=v=>high===low?69:119-103*(v-low)/(high-low);
    const coords=marks.map(([,v],i)=>X(i).toFixed(1)+','+Y(v).toFixed(1));
    const stroke='M'+coords.join(' L');
    const estimate=c.journey?.limited_history||!c.journey||c.unpriced>0;
    return `<div class="wj-trend pv">
      <div class="wj-pair"><h3>Portfolio value</h3><small>${marks.length} recorded sessions</small></div>
      <svg viewBox="0 0 700 138" role="img" aria-label="${esc('Portfolio value from '+money(marks[0][1])+' to '+money(marks.at(-1)[1]))}">
      <defs><linearGradient id="wj-tide" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".21"/><stop offset="1" stop-color="currentColor" stop-opacity=".02"/></linearGradient></defs>
      ${[16,68,119].map(y=>`<path d="M4 ${y}H696" stroke="currentColor" opacity=".21" stroke-dasharray="3 5"/>`).join('')}
      <path d="${stroke} L696,134 L4,134Z" fill="url(#wj-tide)"/>
      <path class="wj-stroke" d="${stroke}" pathLength="1" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="2.6"/>
      ${marks.map(([d,v],i)=>`<circle cx="${X(i)}" cy="${Y(v)}" r="${!i||i===marks.length-1?4:2}" fill="currentColor"><title>${esc(day(d)+' · '+money(v))}</title></circle>`).join('')}</svg>
      <div class="wj-pair"><small>${esc(dshort(marks[0][0]))} · ${money(marks[0][1])}</small><small>${esc(dshort(marks.at(-1)[0]))} · ${money(marks.at(-1)[1])}</small></div>
      <p class="wj-hint">Includes deposits and withdrawals. ${estimate?'Where historical prices or fund NAVs are missing, the chart uses the last available close, a manual price or cost. It can differ from today’s value.':'Session closes may differ from current quotes.'}</p>
    </div>`;
  }
  function allocation(c) {
    const mix=c.asset_mix||{};
    const rows=[['Equity',mix.equity],['Funds',mix.mf],['Cash',c.cash]];
    const sum=rows.reduce((v,[,n])=>v+Math.max(0,n||0),0);
    let offset=0;
    const slices=rows.map(([label,n],i)=>{
      const w=sum>0?Math.max(0,n)*100/sum:0;
      const s=`<circle cx="60" cy="60" r="50" fill="none" pathLength="100" stroke-width="15" stroke="var(--wj-s${i})" stroke-dasharray="${w} ${100-w}" stroke-dashoffset="${-offset}" transform="rotate(-90 60 60)"><title>${label} · ${ratio(w)}</title></circle>`;
      offset+=w;return s;
    }).join('');
    return `<div class="wj-mix pv"><h3>Asset allocation</h3><div>
      <div class="wj-ring"><svg viewBox="0 0 120 120" aria-hidden="true">${slices}</svg><b>${c.holdings.length}<small>holdings</small></b></div>
      <div>${rows.map(([label,n],i)=>`<div class="wj-pair"><span><i style="background:var(--wj-s${i})"></i>${label}</span><b>${ratio(sum>0?n*100/sum:null)}</b></div>`).join('')}</div>
      </div></div>`;
  }
  function attribution(c) {
    const map=new Map();
    function add(sym,n) {map.set(sym,(map.get(sym)||0)+(n||0));}
    for (const h of c.holdings) add(h.symbol,h.pnl);
    for (const r of c.closed||[]) add(r.symbol,r.pnl);
    return [...map].sort((a,b)=>b[1]-a[1]);
  }
  function drivers(c,limit=5) {
    const all=attribution(c);
    const top=all.slice().sort((a,b)=>Math.abs(b[1])-Math.abs(a[1])).slice(0,limit);
    // Keep both sides of the story when all the largest moves have the same sign.
    if(all.at(-1)?.[1]<0 && !top.some(r=>r[1]<0)) top[top.length-1]=all.at(-1);
    if(all[0]?.[1]>0 && !top.some(r=>r[1]>0)) top[top.length-1]=all[0];
    top.sort((a,b)=>b[1]-a[1]);
    const peak=Math.max(1,...top.map(r=>Math.abs(r[1])));
    return `<section class="wj-drivers pv"><h3>Biggest contributors and detractors</h3>
      ${top.map(([sym,n])=>`<div class="wj-row"><span>${esc(sym)}</span><span class="ws-bar"><i class="${n<0?'loss':''}" style="--length:${50*Math.abs(n)/peak}%"></i></span><b>${signedCell(n)}</b></div>`).join('')||'<p>No investment gains or losses recorded.</p>'}
      <p class="wj-hint">Realised and open gains combined by holding, before dividends and trading charges.</p></section>`;
  }
  function outcome(c) {
    return `<section class="wj-bridge pv"><h3>How the profit adds up</h3>
      ${[['Gains on sales',c.realised],['Gain on current holdings',c.unrealised],['Dividends',c.dividends],['Trading charges',-c.charges],['Total profit / loss',c.profit]].map(([k,v])=>`<div class="wj-pair"><span>${k}</span><b>${signedCell(v)}</b></div>`).join('')}</section>`;
  }
  function goal(c) {
    const g=c.goal_view;
    if (!g?.amount) return '';
    return `<section class="wj-goal pv">${tag('Goal progress')}<div class="wj-pair"><h3>${esc(g.name||'Portfolio goal')}</h3><b>${ratio(g.progress_pct)}</b></div>
      <div class="wj-track"><i style="width:${Math.max(0,Math.min(100,g.progress_pct||0))}%"></i></div>
      <p>${money(c.value)} of ${money(g.amount)} · ${esc(day(g.by))}</p>
      <small>${esc(g.line||'')} Projections use assumed returns and are not guaranteed.</small></section>`;
  }
  function milestones(c) {
    const es=(c.events||[]).slice().sort((a,b)=>a.on_date.localeCompare(b.on_date));
    const rows=[];
    const first=es.find(e=>e.kind==='deposit'||e.kind==='topup');
    if(first) rows.push([first.on_date,first.kind==='topup'?'First automatic top-up':'First deposit',money(first.amount)]);
    const buy=es.find(e=>e.kind==='buy');
    if(buy) rows.push([buy.on_date,'First purchase · '+buy.symbol,qty(buy.qty)+' at '+px(buy.price)]);
    for(const [kind,label] of [['dividend','Latest dividend'],['withdrawal','Latest withdrawal'],['sell','Latest sale']]){
      const e=es.filter(x=>x.kind===kind).at(-1);
      if(e) rows.push([e.on_date,label+(e.symbol?' · '+e.symbol:''),kind==='sell'?qty(e.qty)+' at '+px(e.price):money(e.amount)]);
    }
    rows.sort(([a],[b])=>a.localeCompare(b));
    rows.push([asOf(c),'Portfolio today',money(c.value)]);
    return `<div class="wj-timeline pv">${rows.map(([d,k,v])=>`<div><small>${esc(day(d))}</small><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</div>`;
  }

  function grid(head,rows) {
    return `<div class="wj-scroll pv" tabindex="0"><table><thead><tr>${head.map(k=>'<th>'+k+'</th>').join('')}</tr></thead><tbody>
      ${rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
  }
  function holdings(rows) {
    return grid(['Holding','Weight','Units','Cost','Value','Open P&L','Return'],rows.map(h=>[
      esc(h.symbol),ratio(h.weight),qty(h.qty),money(h.cost),money(h.value),h.priced?signedCell(h.pnl):'At cost',h.priced?pct(h.pnl_pct,1):'—']));
  }
  function annual(rows) {
    return grid(['FY','Added','Taken out','Sold P&L','Income','Charges','Booked P&L'],rows.map(y=>[
      y.start+'–'+String(y.start+1).slice(-2),money(y.added),money(y.withdrawn),signedCell(y.realised),
      money(y.income),money(y.costs),signedCell(y.realised+y.income-y.costs)]));
  }
  function summary(c) {
    const all=attribution(c);
    const gain=all[0],loss=all.at(-1);
    return `<p class="wj-summary pv">${gain?.[1]>0?`<b>${esc(gain[0])}</b> contributed the most at ${amount(gain[1])}. `:''}
      ${loss?.[1]<0?`<b>${esc(loss[0])}</b> was the biggest drag at ${amount(loss[1])}. `:''}
      ${c.holdings.length?`The largest position, <b>${esc(c.holdings[0].symbol)}</b>, represents ${ratio(c.holdings[0].weight)} of the portfolio.`:'No open holdings.'}</p>`;
  }
  function commentary(c) {
    const entry=c.report_comment;
    if(!entry?.text)return '';
    return `<section class="wj-letter pv"><div class="wj-pair">${tag('From your adviser')}<small>${esc(day(entry.on))}</small></div>
      <p>${esc(entry.text)}</p></section>`;
  }
  function editComment(c) {
    const current=c.report_comment?.text||'';
    const demo=S.mode==='demo';
    K.modal({title:'Adviser commentary',sub:esc(c.name),
      body:`<p>Write what changed, what you propose and why. This appears in the client’s report and their approved portfolio. Private research stays separate.</p>
        ${K.field('Client-facing message',`<textarea rows="5" name="comment" maxlength="360" placeholder="Explain the next step in plain language.">${esc(current)}</textarea>`,'Leave blank to remove the message. Up to 360 characters.','full')}
        ${demo?'<p class="wd-note">Sample only. Edits last until the sample reloads.</p>':''}`,
      submit:demo?'Preview in sample':'Publish to portfolio',
      async onSubmit(fd){
        const text=fd.get('comment').trim();
        if(demo) {
          c.report_comment={text,on:S.book.as_of};
          K.render();
          return false;
        }
        await K.api('/wealth/clients/'+c.id,{method:'PUT',body:{report_comment:text}});
        return text?'Client commentary published.':'Client commentary removed.';
      }});
  }
  function report(c,desk,ro) {
    const firm=desk.firm||desk.display_name, b=desk.branding||{},pages=[];
    const header=`<div class="wj-pair wj-brand"><span>${!b.white_label?'<img alt="" src="wealth-mark.svg">':''}${esc(firm)}</span>
      <small>${esc([desk.reg_short,desk.registration].filter(Boolean).join(' '))}</small></div>`;
    const page=(title,html)=>pages.push([title,html]);
    page('Portfolio overview',cover(c,desk,true)+stats(c)+
      (caption(c)?`<p class="wj-caution">${caption(c)}</p>`:'')+summary(c)+series(c)+
      `<div class="wj-two">${allocation(c)}${outcome(c)}</div><p class="wj-hint">${sourceName(c)} ${note}</p>`);
    const positions=c.holdings||[], count=c.report_comment?.text?6:8;
    const heading=(a,t)=>tag(a)+'<h2>'+t+'</h2>';
    page('Performance',heading('Since the first entry','What drove performance')+
      drivers(c,5)+'<h3>Current holdings</h3>'+holdings(positions.slice(0,count))+
      `<div class="wj-pair wj-total pv"><span>Cash · ${money(c.cash)}</span><b>Total portfolio · ${money(c.value)}</b></div>
      <p class="wj-hint">Open profit and return use the cost of remaining units. Weights include cash. ${positions.length>count?'Holdings continue on the next page.':''}</p>${commentary(c)}`);
    for(let i=count;i<positions.length;i+=17) page('Holdings',heading('Continued','Current holdings')+holdings(positions.slice(i,i+17)));
    const years=c.journey?.years||[];
    const maxYears=c.goal_view?.amount?4:6;
    page('Journey',heading('Your milestones','The investment journey')+milestones(c)+
      '<h3>Cash flows and realised results</h3>'+
      (years.length?annual(years.slice(0,maxYears)):'<p class="wj-hint">No financial year breakdown is available yet.</p>')+
      `<p class="wj-hint">April to March. Additions include automatic top-ups. Booked P&amp;L excludes changes in the value of unsold holdings.</p>
      ${goal(c)}
      <div class="wj-fine">${esc(b.footer_note||'For the named client only. Please check the underlying ledger and statement with your adviser. Historical results do not guarantee future returns.')}</div>
      <img class="wj-end" src="wealth-skyline.svg" alt="">`);
    for(let i=maxYears;i<years.length;i+=16) page('History',heading('Continued','Financial years')+annual(years.slice(i,i+16)));
    const back=ro?'#mine':'#client/'+c.id;
    // Long labels, a full commentary and continued tables need more A4 space.
    const dense=c.name.length>40 || firm?.length>45 || b.footer_note?.length>170 ||
      c.report_comment?.text?.length>230 || positions.length>count || years.length>maxYears;
    return `<div class="wj-reader">
      <div class="wj-pair wj-controls"><a class="wr-link" href="${back}">${ic('back')} Back to portfolio</a>
      ${!ro&&S.book?.access?.can_write!==false?`<button type="button" class="wr-link" data-wj="comment" data-client="${c.id}">${ic('edit')} ${c.report_comment?.text?'Edit':'Add'} commentary</button>`:''}
      <button class="wd-btn primary sm" data-wj="print">${ic('print')} Print / Save PDF</button></div>
      <div class="wj-book${dense?' wj-dense':''}" data-private>${pages.map(([t,html],i)=>`<article class="wj-page">
        ${header}<div class="wj-body">${html}</div>
        <footer class="wj-pair"><span class="pv">${esc(c.name)} · ${esc(day(asOf(c)))}</span><span>${S.mode==='demo'?'Sample · ':''}${t} · ${i+1} / ${pages.length}</span></footer></article>`).join('')}</div></div>`;
  }
  function overview(c,desk) {
    return `<section class="wj-panel wd-chero">${cover(c,desk)}
      <div class="wj-body">${stats(c)}<div class="wj-pair wj-cta"><span class="pv">Today &nbsp; ${signedCell(c.day_change)} · ${pct(c.day_pct)}</span>
        ${printLink(c,true)}</div>
      ${caption(c)?`<p class="wj-caution">${caption(c)}</p>`:''}
      <div class="wj-two wj-focus">${series(c)}${allocation(c)}</div>
      ${summary(c)}${commentary(c)}
      <details><summary>Your journey and performance</summary>
        <div class="wj-two">${drivers(c)}${outcome(c)}</div>${milestones(c)}${goal(c)}<p class="wj-hint">${note}</p></details>
      <div class="wj-pair wj-tail"><small>Read-only portfolio · Managed by ${esc(desk.display_name)}</small>
        <button class="wr-link" data-act="statement" data-id="${c.id}">${ic('print')} Detailed statement</button></div></div></section>`;
  }
  function status(c) {
    return !c.portal||c.status==='closed'?'Access off':c.portal_hidden?'Hidden by client':c.portal_accepted?'Client connected':'Awaiting approval';
  }
  const accessButton=c=>`<button type="button" class="wr-link" data-wj="access" data-client="${c.id}">${ic('lock')} Client access · ${status(c)}</button>`;
  function access(c) {
    const writable=S.book.access?.can_write!==false && S.mode!=='demo' && c.status!=='closed';
    const url=new URL('wealth.html#mine',location.href).href;
    K.modal({title:'Client access',sub:esc(c.name)+' · '+status(c),noFocus:true,
      body:`<p>Only the client who signs in with the matching email can approve this invitation and view their portfolio, journey, fees and statements. Your research and private notes stay with your team.</p>
        <fieldset class="wd-form wl-fields" ${writable?'':'disabled'}>
        ${K.field('Client login email',`<input type="email" maxlength="254" name="email" value="${esc(c.email||'')}" autocomplete="off">`,'','full')}
        <label class="wd-toggle full"><input type="checkbox" name="portal" ${c.portal?'checked':''}> Allow read-only portfolio access</label></fieldset>
        <p class="wd-note">${S.mode==='demo'?'Sample desk. Use your own desk to enable access.':c.portal_hidden?'The client declined this invitation. Their choice is respected.':'Save access, then share this sign-in link with the client. No email is sent automatically.'}</p>
        <button class="wd-btn sm" type="button" data-copy-link>${ic('share')} Copy sign-in link</button>
        <p class="wd-note">${esc(url)}</p>`,
      submit:writable?'Save access':'',cancel:'Close',
      wire(form){
        const email=form.elements.email,allowed=form.elements.portal;
        const sync=()=>{email.required=allowed.checked;};
        sync();allowed.onchange=sync;
        form.querySelector('[data-copy-link]').onclick=async e=>{
          try{await navigator.clipboard.writeText(url);e.target.closest('button').textContent='Link copied';}
          catch(_){K.toast('Select the sign-in link below to copy it.');}
        };
      },
      async onSubmit(_,form) {
        if(!writable||!form.reportValidity()) return false;
        const email=form.elements.email.value.trim(), portal=form.elements.portal.checked;
        await K.api('/wealth/clients/'+c.id,{method:'PUT',body:{email,portal}});
        return portal?'Access saved. Use the sign-in link for this client.':'Client access off.';
      }});
  }
  function clientTools(c) {
    return `<div class="wj-pair wj-client-tools">${accessButton(c)}${printLink(c,false)}</div>`;
  }
  function roster(list) {
    return `<div class="wj-roster">${list.map(c=>`<div>
      <a class="wj-client-name pv" href="#client/${c.id}"><b>${esc(K.initials(c.name))}</b><span>${esc(c.name)}<small>${esc(c.risk)} · ${c.holdings.length} holdings</small></span></a>
      ${stat('Value',short(c.value))}${stat('Total P&L',amount(c.profit),'',tint(c.profit))}${stat('XIRR',pct(c.xirr),'',tint(c.xirr))}
      ${accessButton(c)}${printLink(c,false)}
    </div>`).join('')}</div>`;
  }
  function openPrint(){
    const root=K.$('wd-print'),book=document.querySelector('#wd-view .wj-book');
    if(!book || !root) return;
    if(S.priv) {K.toast('Show private amounts before printing.');return;}
    const copy=book.cloneNode(true);
    const gradient=copy.querySelector('#wj-tide');
    if(gradient){
      gradient.id='wj-print-tide';
      copy.querySelector('path[fill="url(#wj-tide)"]').setAttribute('fill','url(#wj-print-tide)');
    }
    root.replaceChildren(copy);root.setAttribute('data-private','');
    document.body.classList.add('wd-printing');
    const cleanup=()=>{document.body.classList.remove('wd-printing');root.replaceChildren();};
    window.addEventListener('afterprint',cleanup,{once:true});
    const images=[...root.querySelectorAll('img')].map(im=>im.decode().catch(()=>{}));
    Promise.all([document.fonts.ready,...images]).then(()=>{
      if(!S.priv&&root.firstChild&&document.querySelector('#wd-view .wj-book')===book) window.print();
      else cleanup();
    });
  }
  document.addEventListener('click',e=>{
    const btn=e.target.closest('[data-wj]');
    if(!btn)return;
    if(btn.dataset.wj==='print')openPrint();
    if(btn.dataset.wj==='comment' && S.view==='client' && S.book && S.book.access?.can_write!==false){
      const c=K.clientById(+btn.dataset.client);if(c)editComment(c);
    }
    if(btn.dataset.wj==='access' && S.book && S.mode!=='portal'){
      const c=K.clientById(+btn.dataset.client);if(c)access(c);
    }
    if(btn.dataset.wj==='logout') K.auth()?.signOut();
  });
  return {report,overview,printLink,clientTools,roster,summary,drivers,goal};
};
