/* Daily candles are fetched on demand. Keep the close used by the scan as
   the right edge, even if a newer session has started while the list is open. */
(function () {
  'use strict';
  const cache = new Map();
  const colour = { gain: 'var(--gain)', loss: 'var(--loss)', ink: 'var(--text-primary)',
    accent: 'var(--highlight-text)', muted: 'var(--text-muted)', grid: 'var(--border)' };
  const money = v => '₹' + v.toLocaleString('en-IN', { maximumFractionDigits: 2 });
  const day = ts => new Date(ts * 1000 + 19800000).toISOString().slice(0, 10);
  const valid = v => Number.isFinite(v) && v > 0;
  function bars(data, row) {
    let fast, slow;
    const closes = [];
    return (data?.candles || []).filter(b => [0,1,2,3,4].every(i => valid(b[i])) &&
      (!row.price_asof || day(b[0]) <= row.price_asof)).map(b => {
      const [ts, o, h, l, c] = b, date = day(ts);
      const v = Math.max(0, Number(b[b.length-1]) || 0);
      fast = fast == null ? c : fast + (c-fast)*2/11;
      slow = slow == null ? c : slow + (c-slow)*2/21;
      // Match the scanner's rolling 22-close RSI calculation.
      closes.push(c);
      if (closes.length > 22) closes.shift();
      let gain = 0, loss = 0;
      for (let i=1; i<closes.length; i++) {
        const delta = closes[i] - closes[i-1], weight = i <= 14 ? 1 : 13/14;
        gain = gain*weight + Math.max(0,delta)/14;
        loss = loss*weight + Math.max(0,-delta)/14;
      }
      return { date, o, h, l, c, v, fast, slow, turnover: v*c/1e7,
        delivery: row.delivery?.history?.[date], rsi: gain+loss ? gain/(gain+loss)*100 : 50 };
    });
  }
  function draw(host, row, data, span) {
    const all = bars(data, row);
    const last = all.at(-1);
    if (!last || (row.price_asof && (last.date !== row.price_asof ||
        Math.abs(last.c/row.price-1) > .015))) {
      host.textContent = 'Matching daily candles are unavailable. Signal levels are shown below.';
      return;
    }
    const set = all.slice(-span), n = set.length, x = row.signals || {}, t = row.timing || {};
    // Reserve a fixed column for the labels even when the chart is in a phone drawer.
    const W = Math.max(300, Math.min(720, host.clientWidth - 16)), right = W - 94;
    const step = (right-12)/n, X = i => 10+(i+.5)*step;
    const flow = row.list === 'flow', dip = row.list === 'quick', emerging = row.list === 'emerging';
    const trend = row.list === 'technical', breakout = row.list === 'breakout';
    const morning = row.list === 'morning';
    const levels = morning
      ? [[row.high,'Day high',colour.accent], [row.low,'Day low',colour.loss]]
      : [[t.trigger, flow ? 'Reference' : 'Trigger', colour.accent], [t.invalidation,'Invalid',colour.loss]];
    if (dip || trend) levels.push([x.support,'Support',colour.gain]);
    if (emerging && x.first_pullback) levels.push([x.first_pullback, 'Prior break', colour.gain]);
    if (emerging) levels.push([row.high,'High',colour.ink], [x.resistance,'Resistance',colour.muted],
      [x.listing_open,'Debut',colour.gain]);
    const lo = Math.min(...set.map(b => b.l)), hi = Math.max(...set.map(b => b.h));
    const lines = levels.filter(([v]) => valid(v) && v > lo*.9 && v < hi*1.1);
    const min = Math.min(lo, ...lines.map(l => l[0])), max = Math.max(hi, ...lines.map(l => l[0]));
    const Y = p => 221 - 198*(p-min)/Math.max(.01, max-min);
    const line = (a,b,c,d,stroke,extra='') => '<line x1="'+a+'" y1="'+b+'" x2="'+c+'" y2="'+d+'" stroke="'+stroke+'" '+extra+'/>';
    const rect = (a,b,w,h,fill,opacity=1) => '<rect x="'+a+'" y="'+b+'" width="'+w+'" height="'+h+'" fill="'+fill+'" opacity="'+opacity+'"/>';
    const text = (a,b,label,fill=colour.muted) => '<text x="'+a+'" y="'+b+'" fill="'+fill+'">'+label+'</text>';
    const path = (points, stroke) => '<polyline points="'+points.join(' ')+'" fill="none" stroke="'+stroke+'" stroke-width="1.7"/>';
    let svg = '';
    for (let i=0; i<5; i++) svg += line(8,23+i*49.5,right,23+i*49.5,colour.grid);
    const offset = row.pattern === 'Breakout retest' ? x.retest?.ago || 0 : 0;
    const end = n-1-offset+(trend && row.plan?.style === 'watch' && row.flag_days ? 1 : 0);
    const days = row.live_now ? 0 : (row.flag_days || row.base_days || (emerging ? (x.long_base ? 60 : 15) : 0));
    if ((breakout || emerging || trend) && days && end > 1) {
      const start = Math.max(0, end-days);
      const range = set.slice(start, end);
      const y = Y(Math.max(...range.map(b => b.h)));
      svg += rect(X(start)-step/2,y,step*(end-start),Y(Math.min(...range.map(b => b.l)))-y,colour.accent,.12);
      if (row.flag_days && start >= 4) svg += line(X(start-4),Y(set[start-4].l),X(start-1),Y(set[start-1].h),colour.gain,'stroke-width="3"');
    }
    if ((dip || trend) && valid(x.support) && x.support <= max && x.support >= min) {
      svg += rect(8,Y(x.support*1.01),right-8,Y(x.support*.99)-Y(x.support*1.01),colour.gain,.11);
    }
    const maxV = Math.max(1,...set.map(b => b.v)), maxT = Math.max(1,...set.map(b => b.turnover));
    svg += rect(X(n-1)-step/2,10,step,300,colour.accent,.11);
    set.forEach((b,i) => {
      const a = X(i), col = b.c >= b.o ? colour.gain : colour.loss, w = step*.64;
      svg += line(a,Y(b.h),a,Y(b.l),col,'stroke-width="1.3"') +
        rect(a-w/2,Y(Math.max(b.o,b.c)),w,Math.max(1.4,Math.abs(Y(b.o)-Y(b.c))),col) +
        rect(a-w/2,310-56*b.v/maxV,w,56*b.v/maxV,col,.6);
      if (valid(b.delivery)) svg += rect(a-w/2,310-56*Math.min(b.delivery/maxV,1),w,56*Math.min(b.delivery/maxV,1),colour.ink);
      if (row.deal?.date === b.date) svg += text(a-6,Y(b.h)-6,'◆',colour.accent);
    });
    if (trend || dip) {
      for (const [field,col] of [['fast',colour.accent],['slow',colour.ink]]) {
        svg += path(set.map((b,i) => X(i)+','+Math.min(225,Math.max(10,Y(b[field])))),col);
      }
    }
    let prev = -15;
    // Allow enough vertical space for neighbouring callouts without touching volume.
    const labelStep = 30;
    const labelCount = lines.length;
    lines.sort((a,b)=>b[0]-a[0]).forEach(([p,label,col],i) => {
      const y = Y(p), yLabel = Math.min(222-(labelCount-1-i)*labelStep, Math.max(y,prev+labelStep));
      prev = yLabel;
      svg += line(8,y,right,y,col,'stroke-dasharray="5 4"') + line(right,y,right+7,yLabel,col) +
        text(right+9,yLabel+4,label,col) + text(right+9,yLabel+17,money(p),col);

    });
    svg += text(10,247,'Volume') + text(right+9,274,(maxV/1e5).toFixed(1)+' L');
    if (flow || dip) {
      svg += text(10,334,dip ? 'RSI (14)' : 'Turnover · ₹ Cr') +
        path(set.map((b,i) => X(i)+','+(397-58*(dip ? b.rsi/100 : b.turnover/maxT))),colour.accent) +
        text(right+9,366,dip ? last.rsi.toFixed(1) : last.turnover.toFixed(1));
    }
    const H = flow || dip ? 427 : 342;
    svg += text(9,H-10,set[0].date)+text(right-84,H-10,last.date);
    host.innerHTML = '<div class="idk-chart-head"><strong>Daily candles</strong>' +
      [30,60,120].map(d => '<button type="button" data-span="'+d+'" aria-pressed="'+(d===span)+'">'+d+'D</button>').join('')+
      '</div><div class="idk-chart-read"></div><div class="idk-chart-pan"><svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Daily candlestick chart with '+(morning ? 'the last session\u2019s high and low' : 'signal and invalidation levels')+'">'+svg+
      '<line class="idk-cursor" y1="8" y2="'+(H-30)+'" stroke="currentColor" opacity=".3"/></svg></div>';
    const chart = host.querySelector('svg'), read = host.querySelector('.idk-chart-read');
    function select(i) {
      const b = set[i], cursor = chart.querySelector('.idk-cursor');
      cursor.setAttribute('x1',X(i)); cursor.setAttribute('x2',X(i));
      read.textContent = b.date+'   O '+money(b.o)+'   H '+money(b.h)+'   L '+money(b.l)+'   C '+money(b.c)+
        '   Vol '+b.v.toLocaleString('en-IN')+(b.delivery != null ? '   Delivered '+(row.delivery?.derived_days?.includes(b.date) ? '≈ ' : '')+b.delivery.toLocaleString('en-IN') : '');
    }
    chart.onpointermove = e => {
      const box = chart.getBoundingClientRect();
      select(Math.min(n-1,Math.max(0,Math.floor(((e.clientX-box.left)*W/box.width-10)/step))));
    };
    chart.onpointerleave = () => select(n-1);
    select(n-1);
    host.querySelectorAll('button').forEach(b => { b.onclick = () => draw(host,row,data,Number(b.dataset.span)); });
  }
  window.AltahaIdeaChart = function (host, row, getJSON) {
    const url = '/chart?range=1D&ticker='+encodeURIComponent(row.symbol);
    const key = url+'@'+(row.price_asof || 'live');
    if (!cache.has(key) || Date.now()-cache.get(key).at > 300000) {
      if (cache.size > 24) cache.delete(cache.keys().next().value);
      cache.set(key,{ at: Date.now(), request: getJSON(url,25000) });
    }
    cache.get(key).request.then(data => {
      if (!data?.candles?.length) cache.delete(key);
      if (host.isConnected) draw(host,row,data,60);
    }).catch(() => { cache.delete(key); host.textContent = 'Chart unavailable. Reopen to retry.'; });
  };
})();
