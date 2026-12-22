/* Research calculations shared by browser and regression tests. Percentages in,
   fractional returns inside the simulator, percentages out. No order routing. */
(function (root) {
  'use strict';
  const sum = xs => xs.reduce((a,b)=>a+b,0);
  const mean = xs => xs.length ? sum(xs)/xs.length : 0;
  const dot = (a,b)=>sum(a.map((v,i)=>v*b[i]));
  function random(seed) {
    return () => ((seed = (Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
  }

  function exit(path, mode, target, stop) {
    const entry=path[0][0], goal=entry*(1+target/100);
    let floor=entry*(1-stop/100), extended=false;
    for (let i=0;i<path.length;i++) {
      const [o,h,l,c]=path[i], fixed=mode==='fixed' || mode==='target';
      if (fixed && o>=goal-1e-8) return {price:goal,i,why:'Target'};
      if ((mode==='fixed'||mode==='trail') && l<=floor+1e-8) {
        return {price:Math.min(o,floor),i,why:o<floor?'Gap':h>=goal&&fixed?'Stop first':'Stop'};
      }
      if (fixed && h>=goal-1e-8) return {price:goal,i,why:'Target'};
      if (mode==='trail') {
        if (c>=goal) extended=true;
        floor=Math.max(floor,c*(1-stop/(extended?200:100)));
      }
    }
    return {price:path[path.length-1][3],i:path.length-1,why:'Time'};
  }

  function replay(batches, opts, list='picks') {
    let cash=opts.budget, peak=cash, dd=0, unknown=0, fees=0, turnover=0;
    const curve=[cash], daily=[], dates=[batches[0].day], trades=[], periods=[];
    for (const batch of batches) {
      const start=cash, items=[];
      for (const [symbol,path] of batch[list]) {
        const budget=start*opts.size/100;
        if (!path.length) {
          unknown++;
          if (opts.stress) cash-=budget*.20;
          continue;
        }
        const entry=path[0][0], qty=Math.floor(budget/entry);
        if (!qty) continue;
        const value=qty*entry, fee=value*opts.cost/100;
        const out=exit(path,opts.mode,opts.goal,opts.stop);
        items.push({symbol,qty,path,out,fee});
        cash-=value+fee/2;
        fees+=fee;
        turnover+=value/start;
        trades.push({symbol,date:batch.dates[0],end:batch.dates[out.i],why:out.why,
          pnl:qty*(out.price-entry)-fee,net:100*(out.price/entry-1)-opts.cost});
      }
      batch.dates.forEach((date,i)=>{
        let live=0;
        for (const pos of items) {
          if (i<pos.out.i) live+=pos.qty*pos.path[i][3];
          if (i===pos.out.i) cash+=pos.qty*pos.out.price-pos.fee/2;
        }
        const nav=cash+live;
        daily.push(nav/curve[curve.length-1]-1);
        dates.push(date); curve.push(nav);
        peak=Math.max(peak,nav); dd=Math.min(dd,nav/peak-1);
      });
      periods.push(cash/start-1);
    }
    const years=(Date.parse(dates[dates.length-1])-Date.parse(dates[0]))/31556952000;
    const gain=sum(trades.map(t=>Math.max(0,t.pnl))),loss=-sum(trades.map(t=>Math.min(0,t.pnl)));
    const vol=sdFast(daily),down=Math.sqrt(mean(daily.map(t=>Math.min(0,t)**2)));
    const ratio=v=>v>1e-10?mean(daily)*Math.sqrt(252)/v:null;
    return {curve,dates,daily,periods,trades,unknown,fees,turnover:turnover/years,
      dd:100*dd,sharpe:ratio(vol),sortino:ratio(down),factor:loss?gain/loss:null,
      win:trades.length?100*trades.filter(t=>t.pnl>0).length/trades.length:null,
      cagr:100*((cash/opts.budget)**(1/years)-1),cash,years};
  }
  function sdFast(xs) {
    const m=mean(xs);
    return Math.sqrt(mean(xs.map(x=>(x-m)**2)));
  }
  function normal(x) {
    const t=1/(1+.2316419*Math.abs(x));
    const tail=.39894228*Math.exp(-x*x/2)*t*(.31938153+t*(-.356563782+t*(1.781477937+t*(-1.821255978+t*1.330274429))));
    return x>=0?1-tail:tail;
  }
  function validate(test,control) {
    const rng=random(240), a=test.periods,b=control.periods, n=a.length;
    const annual=[],edge=[],draw=[];
    const width=Math.max(1,Math.ceil(20*n/test.daily.length));
    for(let s=0;s<1000;s++){
      let x=1,y=1,peak=1,dd=0,k=0;
      while(k<n){
        const start=Math.floor(rng()*n);
        for(let j=0;j<width && k<n;j++,k++){
          const i=(start+j)%n;
          x*=1+a[i];y*=1+b[i];
          peak=Math.max(x,peak);dd=Math.min(dd,x/peak-1);
        }
      }
      annual.push(100*(x**(1/test.years)-1));
      edge.push(100*(x**(1/test.years)-y**(1/test.years)));
      draw.push(100*dd);
    }
    const interval=v=>{v.sort((x,y)=>x-y);return [v[25],v[974]];};
    const m=mean(a),v=sdFast(a);
    const z=a.map(x=>v?(x-m)/v:0);
    // Approximate deflated Sharpe, 20 declared horizon/exit trials.
    const sr=v?m/v:0, nullMax=((1-.5772)*1.644854+.5772*2.088)/Math.sqrt(n-1);
    const denom=Math.sqrt(Math.max(1e-9,1-mean(z.map(x=>x**3))*sr+(mean(z.map(x=>x**4))-1)*sr*sr/4));
    const prob=v?normal((sr-nullMax)*Math.sqrt(n-1)/denom):null;
    return {annual:interval(annual),edge:interval(edge),draw:interval(draw),
      loss:100*annual.filter(x=>x<0).length/annual.length,deflated:prob==null?null:100*prob,
      adjusted:v?Math.min(1,20*(1-normal(sr*Math.sqrt(n-1)/denom))):null};
  }

  function covariance(rows) {
    const r=rows.map(x=>{const m=mean(x.trace);return x.trace.map(a=>(a-m)/100);});
    return r.map((a,i)=>r.map((b,j)=>(i===j?1:.7)*dot(a,b)/Math.max(1,a.length-1)));
  }
  function portfolio(rows,opts,method,limit) {
    const cov=covariance(rows), cap=opts.size/100;
    const mu=rows.map(r=>((r.levels[opts.n].mean+.49-opts.cost)/100)/opts.n);
    let weights=rows.map((r,i)=>Math.min(cap,1/rows.length,.005/Math.max(.01,r.atr_pct/100)));
    const clamp=ws=>{
      const v=ws.map((w,i)=>Math.max(0,Math.min(w,cap,.001*(rows[i].turnover_cr||0)*1e7/opts.budget)));
      return v.map(x=>x/Math.max(1,sum(v)));
    };
    if(method==='kelly') weights=mu.map((m,i)=>.25*m/Math.max(1e-6,cov[i][i]));
    if(method==='parity') {
      weights=cov.map((line,i)=>1/Math.sqrt(Math.max(1e-7,line[i])));
      for(let k=0;k<45;k++){
        const risk=weights.map((w,i)=>w*dot(cov[i],weights));
        const avg=mean(risk);
        if(avg<=0)break;
        weights=weights.map((w,i)=>w*Math.sqrt(avg/Math.max(avg*.1,risk[i])));
      }
      weights=weights.map(w=>w/Math.max(sum(weights),1e-8));
    }
    if(method==='growth'){
      weights=mu.map(()=>0);
      // Gradient of a log growth approximation with a risk-aversion factor of four.
      for(let k=0;k<180;k++) weights=clamp(weights.map((w,i)=>w+2*(mu[i]-4*dot(cov[i],weights))));
    }
    weights=clamp(weights);
    function risk(ws){
      const paths=rows[0].trace.map((_,d)=>sum(ws.map((w,i)=>w*rows[i].trace[d])));
      paths.sort((a,b)=>a-b);
      return Math.max(0,-mean(paths.slice(0,Math.ceil(.10*paths.length))));
    }
    const scale=Math.min(1,limit/Math.max(1e-8,risk(weights)));
    const units=weights.map((w,i)=>Math.floor(w*scale*opts.budget/rows[i].close));
    const actual=units.map((q,i)=>q*rows[i].close/opts.budget);
    return {units,weights:actual,cash:(1-sum(actual))*opts.budget,tail:risk(actual),
      volatility:100*Math.sqrt(Math.max(0,sum(actual.map((w,i)=>w*dot(cov[i],actual)))))*Math.sqrt(252)};
  }

  function basket(rows,n,penalty,depth) {
    const N=rows.length,dim=1<<N,card=Math.min(N,3),cov=covariance(rows);
    const members=m=>rows.map((_,i)=>i).filter(i=>m&(1<<i));
    const value=Array.from({length:dim},(_,mask)=>{
      const ids=members(mask);
      const score=sum(ids.map(i=>rows[i].levels[n].p/100));
      const corr=sum(ids.map(i=>sum(ids.filter(j=>j<i).map(j=>Math.max(0,cov[i][j]/Math.max(1e-9,Math.sqrt(cov[i][i]*cov[j][j])))))));
      return score-penalty*corr-4*(ids.length-card)**2;
    });
    const feasible=value.map((_,i)=>i).filter(i=>members(i).length===card);
    const best=feasible.reduce((a,b)=>value[a]>=value[b]?a:b);
    const rng=random(272);
    let state=feasible[0],anneal=state;
    for(let step=0;step<500;step++){
      const next=feasible[Math.floor(rng()*feasible.length)];
      if(value[next]>value[state]||rng()<Math.exp((value[next]-value[state])/(.5*(1-step/500)))) state=next;
      if(value[state]>value[anneal]) anneal=state;
    }
    // CPU statevector simulation. Uniform |+>, diagonal cost phase, then X mixers.
    let prob,energy=-Infinity,angles;
    for(const gamma of [.12,.28,.5,.73,1.07,1.38,1.9]) for(const theta of [-.9,-.55,-.3,.21,.45,.76,1.1]){
      const re=new Float64Array(dim).fill(1/Math.sqrt(dim)),im=new Float64Array(dim);
      const c=Math.cos(theta),s=Math.sin(theta);
      for(let layer=0;layer<depth;layer++){
        for(let j=0;j<dim;j++){
          const a=Math.cos(gamma*value[j]),b=Math.sin(gamma*value[j]),x=re[j];
          re[j]=x*a+im[j]*b;im[j]=im[j]*a-x*b;
        }
        for(let bit=1;bit<dim;bit*=2)for(let j=0;j<dim;j++)if(!(j&bit)){
          const k=j|bit,x=re[j],y=im[j];
          re[j]=c*x+s*im[k];im[j]=c*y-s*re[k];
          re[k]=c*re[k]+s*y;im[k]=c*im[k]-s*x;
        }
      }
      const chances=re.map((x,i)=>x*x+im[i]*im[i]);
      const score=dot(value,chances);
      if(score>energy){energy=score;prob=chances;angles=[gamma,theta];}
    }
    const order=feasible.slice().sort((a,b)=>prob[b]-prob[a]);
    const decode=i=>({names:members(i).map(j=>rows[j].symbol),score:value[i],p:prob[i]});
    return {best:decode(best),anneal:decode(anneal),sim:decode(order[0]),states:order.map(decode),
      angles,mass:sum(feasible.map(i=>prob[i])),norm:sum(prob)};
  }
  const api={exit,replay,validate,portfolio,basket,covariance};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.AltahaQuantumMath=api;
})(typeof window!=='undefined'?window:globalThis);
