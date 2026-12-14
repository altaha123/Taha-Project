/* Exercise the production renderer with recorded response shapes in Node. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, 'query.js'), 'utf8');
const nodes = {};
const scope = {
  document: {
    readyState: 'loading', addEventListener() {},
    getElementById(id) { return nodes[id] ||= {}; }
  },
  window: { addEventListener() {} }
};
vm.runInNewContext(source.replace('  window.AltahaQuery = {', `
  window.render = function(d) {
    state.data = d;
    state.results = d.results;
    paintResults();
    return $('qs-out').innerHTML;
  };
  window.AltahaQuery = {`), scope);
const render = scope.window.render;
const results = [{
  symbol: 'AAROH', name: 'Aaroh <Cables>', rs_rank: 86,
  change: {status:'new', before:{rs_rank:79},
    rules:[{rule:'Relative strength rank > 80', was:false, is:true}]}
}];
const d = { columns:[{id:'rs_rank', label:'Strength rank', unit:'num'}],
  changes:{day:'2026-12-14', prior:'2026-12-11', all:14, new:2, still:12, dropped:1, view:'new'},
  count:2, results };
const html = render(d);
assert.match(html, /14<\/b> companies match/);
assert.match(html, /data-change-view="new" aria-pressed="true"/);
assert.match(html, /79 → 86/);
assert.match(html, /Relative strength rank &gt; 80 · Fail → Pass/);
assert.match(html, /data-qs-watch="AAROH"/);
assert.match(html, /Aaroh &lt;Cables&gt;/);
assert.match(html, /1 of 2 shown/);
const none = render({...d,count:0,results:[],changes:{...d.changes,view:'all',all:0}});
assert.match(none, /Dropped out <b>1/);
assert.match(none, /No company meets/);
assert.doesNotMatch(render({...d,changes:null,count:0,results:[]}), /data-change-view/);
