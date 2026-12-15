/* Shared mathematics. Dates are exchange sessions. Rates and weights use % units. */
(function (root, make) {
  const api = make();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.AltahaAnalysis = api;
})(globalThis,function () {
  'use strict';
  const ok = Number.isFinite;
  const sum = xs => xs.reduce((a,b)=>a+b,0);
  const mean = xs => xs.length ? sum(xs)/xs.length : null;
  const date = t => new Date(t * 1000 + 19800000).toISOString().slice(0,10);
  function closes(candles) {
    const rows = new Map();
    for (const row of candles || []) {
      if (ok(row[0]) && row[0]>0 && row[0]<1e11 && ok(row[4]) && row[4]>0) rows.set(date(row[0]),row[4]);
    }
    return [...rows].sort(([a],[b])=>a.localeCompare(b));
  }
  function chart(stock,index,sessions) {
    const b = new Map(closes(index));
    const own = closes(stock).slice(-sessions);
    const common = own.filter(([d])=>b.has(d));
    const matched = common.length >= Math.max(2,own.length*.8);
    const rows = matched ? common : own;
    return rows.map(([d,p])=>({d,p,stock:100*(p/rows[0][1]-1),
      index:matched ? 100*(b.get(d)/b.get(rows[0][0])-1) : null}));
  }

  // Simplified, integrated three-statement projection in crore. All non-cash
  // opening assets except PP&E are netted against non-debt liabilities.
  function forecast(a) {
    const keys=['sales','cash','debt','equity','growth','margin','tax','capex','depreciation','working','interest','payout'];
    if (!keys.every(k=>ok(a[k])) || a.sales<=0 || Math.min(a.debt,a.cash)<0 ||
        a.growth<=-100 || a.growth>200 || Math.abs(a.margin)>100 ||
        ['tax','interest','capex','working','payout','depreciation'].some(k=>a[k]<0 || a[k]>100)) return null;
    let {sales,cash,debt,equity}=a;
    let other = equity+debt-cash;
    return Array.from({length:5},(_,i)=>{
      const last=sales;
      sales *= 1+a.growth/100;
      const ebitda=sales*a.margin/100, dep=sales*a.depreciation/100;
      const pre=ebitda-dep-debt*a.interest/100, tax=Math.max(pre,0)*a.tax/100;
      const profit=pre-tax, dividends=Math.max(0,profit)*a.payout/100;
      const working=(sales-last)*a.working/100, capex=sales*a.capex/100;
      const cfo=profit+dep-working, fcf=cfo-capex;
      cash+=fcf-dividends;
      equity+=profit-dividends;
      other+=working+capex-dep;
      return {year:i+1,sales,ebitda,dep,pre,tax,profit,working,cfo,capex,fcf,dividends,cash,other,equity,debt};
    });
  }
  function pair(xs,ys) {
    if (xs.length!==ys.length || xs.length<3) return null;
    const mx=mean(xs), my=mean(ys);
    const dx=xs.map(x=>x-mx), dy=ys.map(y=>y-my);
    const denom=Math.sqrt(sum(dx.map(x=>x*x))*sum(dy.map(x=>x*x)));
    return denom ? sum(dx.map((x,i)=>x*dy[i]))/denom : null;
  }

  // Revalue constant holdings on dates available across all positions. Never
  // silently substitute a partial portfolio or line up series by array index.
  function risk(weights,prices) {
    const names=Object.keys(weights).filter(s=>weights[s]>0);
    if (!names.length) return {vol:0,drawdown:0,pairs:[],sessions:0,budget:[]};
    if (names.some(s=>!prices[s]?.length)) return null;
    const series=names.map(s=>new Map(prices[s]));
    const dates=Array.from(series[0].keys()).filter(d=>series.every(m=>m.get(d)>0)).sort().slice(-126);
    if (dates.length<21) return null;
    const each=series.map(m=>dates.slice(1).map((d,i)=>m.get(d)/m.get(dates[i])-1));
    const total=each[0].map((_,i)=>sum(names.map((s,j)=>weights[s]*each[j][i])));
    const avg=mean(total), variance=sum(total.map(x=>(x-avg)**2))/(total.length-1);
    let nav=1, high=1, drawdown=0;
    for (const p of total) { nav*=1+p/100; high=Math.max(nav,high); drawdown=Math.min(drawdown,100*(nav/high-1)); }
    const pairs=[];
    const budget=names.map((s,i)=>{
      names.slice(i+1).forEach((t,j)=>{
        const corr=pair(each[i],each[i+j+1]);
        if (ok(corr)) pairs.push({s,t,corr});
      });
      const cov=sum(each[i].map((x,k)=>x*(total[k]-avg)))/(total.length-1);
      return {s,share:variance ? 100*weights[s]*cov/variance : null};
    });
    return {vol:Math.sqrt(252*variance),drawdown,sessions:dates.length-1,
      pairs:pairs.sort((a,b)=>b.corr-a.corr),budget:budget.sort((a,b)=>b.share-a.share)};
  }
  function saleTax(h,amount,client,asOf) {
    if (!amount) return {tax:0,gain:0};
    const rates=client.tax?.rates;
    if (!h?.priced || !h.ltp || !rates || !ok(rates.short) || !ok(rates.long) ||
        h.symbol.startsWith('MF:') || !asOf || !ok(client.tax.exempt_left)) return null;
    let units=amount/h.ltp, long=0, short=0;
    for (const lot of [...(h.lots||[])].sort((a,b)=>a.date.localeCompare(b.date))) {
      if (!ok(lot.price) || !ok(lot.qty) || !ok(Date.parse(lot.date))) return null;
      const q=Math.min(units,lot.qty);
      const gain=q*(h.ltp-lot.price);
      if (Date.parse(asOf)-Date.parse(lot.date)>365*86400000) long+=gain;
      else short+=gain;
      units-=q;
      if (units<=1e-6) break;
    }
    if (units>1e-4) return null;
    return {tax:(Math.max(0,short)*rates.short+Math.max(0,long-client.tax.exempt_left)*rates.long)/100,gain:long+short};
  }
  function trade(c,target,weight,source,asOf) {
    if (!c || !(c.value>0) || !target || !ok(weight) || weight<0 || weight>100) return null;
    const before=Object.fromEntries(c.holdings.map(h=>[h.symbol,h.value*100/c.value]));
    const after={...before}, delta=weight-(before[target]||0), change=delta*c.value/100;
    const funding=delta>0 ? source : target;
    const sell=c.holdings.find(h=>h.symbol===funding);
    if (delta>0 && (source===target || (source ? !sell || sell.value+.01<change : c.cash+.01<change))) return null;
    after[target]=weight;
    if (delta>0 && source) after[source]=Math.max(0,before[source]-delta);
    return {before,after,change,cash:c.cash-(delta>0 && source ? 0 : change),
      tax:saleTax(sell,delta>0 && !source ? 0 : Math.abs(change),c,asOf)};
  }
  function lookThrough(c,allocations) {
    const grouped = new Map();
    let unknown=0;
    function add(s,amount,source) {
      const r=grouped.get(s)||{symbol:s,value:0,direct:0,funds:[]};
      r.value+=amount;
      if (source) r.funds.push(source);
      else r.direct+=amount;
      grouped.set(s,r);
    }
    for (const h of c.holdings) {
      if (!h.symbol.startsWith('MF:')) { add(h.symbol,h.value); continue; }
      const rows=allocations.filter(a=>a.fund===h.symbol);
      const total=sum(rows.map(r=>r.weight));
      if (total>100.00001 || rows.some(r=>!ok(r.weight) || r.weight<=0)) throw Error('Scheme weights must be positive and total at most 100%.');
      unknown+=h.value*Math.max(0,100-total)/100;
      rows.forEach(r=>add(r.symbol,h.value*r.weight/100,h.symbol));
    }
    return {rows:[...grouped.values()].sort((a,b)=>b.value-a.value),unknown};
  }

  function divisions(text) {
    const lines=text.split(/\r?\n/).filter(s=>s.trim());
    if (lines.length>20) throw Error('Use up to 20 segments.');
    const seen=new Set();
    return lines.map((line,i)=>{
      const [name,prior,sales,profit,...extra]=line.split(line.includes('\t')?'\t':',').map(s=>s.trim());
      if (!name || name.length>80 || seen.has(name.toLowerCase()) || extra.length ||
          [prior,sales,profit].some(n=>!n || !ok(+n) || Math.abs(+n)>1e10) || +sales<0 || +prior<0)
        throw Error('Check the label, duplicate names and three figures on row '+(i+1)+'.');
      seen.add(name.toLowerCase());
      return {name,prior:+prior,sales:+sales,profit:+profit};
    });
  }

  function calls(recs, stock, index, asOf) {
    const b = closes(index);
    return recs.map(r=>{
      const end=r.status==='closed' ? r.closed_on : asOf;
      const price=r.status==='closed' ? r.close_price : r.ltp;
      const dir=r.action==='sell' ? -1 : 1;
      const window=([d])=>d>=r.on_date && d<=end;
      const prices=closes(stock[r.symbol]), history=prices.filter(window);
      const bench=b.filter(window);
      const ret=price>0 && r.price>0 && end ? dir*(price/r.price-1)*100 : null;
      const span=xs=>xs.length>=2 && Date.parse(xs[0][0])-Date.parse(r.on_date)<=5*86400000 &&
        Date.parse(end)-Date.parse(xs.at(-1)[0])<=5*86400000;
      const relative=ok(ret) && span(bench) ? ret-dir*100*(bench.at(-1)[1]/bench[0][1]-1) : null;
      const adverse=span(history) && r.price>0 ? Math.min(0,...history.map(([,p])=>dir*(p/r.price-1)*100)) : null;
      const hit=r.target && span(history) ? history.find(([,p])=>dir*(p-r.target)>=0)?.[0]||false : null;
      return {...r,ret,relative,adverse,hit};
    });
  }
  return {chart,closes,mean,forecast,risk,trade,lookThrough,calls,divisions};
});
