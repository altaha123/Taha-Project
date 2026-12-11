/* company-terms.js without a browser: which words are underlined, in which
   industry, and what the card for one says.
   Run: node frontend/company-terms.test.js */
'use strict';
const assert = require('node:assert/strict');
const T = require('./company-terms.js');

const words = (text, theme, seen) => T.split(text, theme, seen).filter(p => p.term).map(p => [p.text, p.term]);

/* ── A word means what it means in that industry ─────────────────────────── */

assert.deepEqual(words('Manufactures medicines, APIs, or runs hospitals.', 'pharma'), [['APIs', 'api']]);
assert.deepEqual(words('Offers payment APIs to developers.', 'fintech'), [['APIs', 'api_tech']]);
assert.match(T.termCard('api'), /Active Pharmaceutical Ingredient/);
assert.match(T.termCard('api_tech'), /Application Programming Interface/);

// An AMC is a fund house in finance and a service contract in engineering:
// outside finance it is left alone, not guessed at.
assert.deepEqual(words('Stakes in its AMC and insurance arms.', 'bank'), [['AMC', 'amc']]);
assert.deepEqual(words('Earns from AMC contracts on installed machines.', 'infra'), []);
// A chemical company's derivatives are not futures and options.
assert.deepEqual(words('Makes phenol derivatives.', 'infra'), []);
assert.deepEqual(words('Sensex derivatives trading.', 'exchange'), [['derivatives', 'fno']]);
assert.deepEqual(words('Sells generic spare parts.', 'auto'), []);

/* ── Letters are matched as written, and never inside another word ───────── */

assert.deepEqual(words('A rapid capital raise.', 'pharma'), [], '"api" inside "rapid" and "capital" is not API');
assert.deepEqual(words('The casa blanca hotel.', 'consumer'), [], 'CASA is capitals only');
assert.deepEqual(words('Low-cost CASA deposits.', 'bank'), [['CASA', 'casa']]);
assert.deepEqual(words('private-label apparel and Private Label food', 'retail'), [['private-label', 'privatelabel']]);

/* ── The longer reading wins, and nothing overlaps ───────────────────────── */

assert.deepEqual(words('Builds PCBAs and box-builds.', 'electronics'), [['PCBAs', 'pcb']]);
assert.deepEqual(words('complex printed circuit board assemblies (PCBAs)', 'electronics'),
  [['printed circuit board assemblies', 'pcb']]);
assert.deepEqual(words('Contract Development and Manufacturing Organization', 'pharma'),
  [['Contract Development and Manufacturing Organization', 'cdmo']]);

/* ── A word is underlined once on a card ─────────────────────────────────── */

const seen = {};
assert.deepEqual(words('A CDMO for global firms; the CDMO arm grew.', 'pharma', seen), [['CDMO', 'cdmo']]);
assert.deepEqual(words('Fees from its CDMO work and generics.', 'pharma', seen), [['generics', 'generic']]);
// The pieces put back together are the sentence, to the letter.
const sentence = 'Earns a take-rate on UPI & card payments <fast>.';
assert.equal(T.split(sentence, 'fintech').map(p => p.text).join(''), sentence);

/* ── Markup: a button for the word, and the reader's text escaped ────────── */

const html = T.mark('Uses <b>UPI</b> & "cards"', 'fintech');
assert.match(html, /<button type="button" class="tp-term" data-term="upi">UPI<\/button>/);
assert.ok(html.includes('&lt;b&gt;') && html.includes('&amp;') && html.includes('&quot;cards&quot;'));
assert.equal(T.mark(null, 'it'), '');

/* ── Every word has a card: a picture, a heading and a meaning ───────────── */

for (const [key, def] of Object.entries(T.TERMS)) {
  const card = T.termCard(key);
  assert.match(card, /class="tp-pic/, key + ' has no picture');
  assert.ok(def.t && def.say && def.say.length > 30, key + ' has no meaning');
  assert.ok(def.say.length < 240, key + ' is longer than a card should be');
  assert.ok(!/—/.test(def.say + (def.like || '')), key + ' uses a dash where a sentence would do');
  for (const step of def.flow || []) assert.ok(T.ICONS[step[0]], key + ' names an icon that does not exist: ' + step[0]);
  if (def.flow) assert.equal(def.flow.length, 3, key + ' is not three steps');
}
assert.equal(T.termCard('nonsense'), '');

/* ── A product's card ────────────────────────────────────────────────────── */

// A word in the product's name leads with that word's picture and explains it.
const cdmo = T.productCard({ name: 'Contract Drug Making (CDMO)', icon: 'gear', desc: 'Makes APIs for others.' }, 'pharma');
assert.match(cdmo, /class="tp-flow"/);
assert.match(cdmo, /Contract Drug Making \(CDMO\)/);
assert.match(cdmo, /Contract Development and Manufacturing Organisation/);
assert.match(cdmo, /Active Pharmaceutical Ingredient/);
// Otherwise the product's own icon, large.
const plain = T.productCard({ name: 'Zudio <stores>', icon: 'bag', desc: 'Value fashion chain.' }, 'retail');
assert.match(plain, /class="tp-pic tp-scene"/);
assert.ok(plain.includes('Zudio &lt;stores&gt;') && !plain.includes('<stores>'));
assert.doesNotMatch(plain, /tp-also/);
assert.match(T.productCard(undefined, 'it'), /tp-scene/);

console.log('company-terms: ' + Object.keys(T.TERMS).length + ' words, each with a picture; meanings follow the industry');
