/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — company-terms.js
   The words a company's description is written in, each with a picture.

   "Manufactures APIs" tells a reader nothing unless they already know what an
   API is. On the stock page's About card every such word is underlined, and
   resting on it (or tapping it, or reaching it with Tab) opens a small card:
   a picture, what the letters stand for, what it means in plain words and one
   everyday example. A product card opens one the same way.

   Three things to know before adding to it:

   · A word can mean two things. API is the medicine inside a tablet at a drug
     maker and a doorway between two programs at a software company; AMC is a
     fund house in finance and a service contract in engineering. `only` and
     `not` say which industries (company_story.py's visual_theme) a meaning
     belongs to. A word with no meaning for the company's industry is left
     alone, never guessed at.
   · A picture is either three steps (`flow`: an icon and a few words each) or
     a drawing (`art`). Nothing here is a photograph and nothing is fetched.
   · Every colour and size is a token. The drawings carry class names and
     stock.css paints them, so they follow the theme, light and dark.

   The top half has no DOM in it and is what company-terms.test.js runs under
   Node. `wire` at the foot is the only part that touches a page.
   ═══════════════════════════════════════════════════════════════════════════ */
(function (root) {
  'use strict';

  /* ── Icons: 24 by 24, drawn as strokes ─────────────────────────────────── */
  var ICONS = {
    pay:     '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M3 10h18M7 14h4"/>',
    bill:    '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3z"/><path d="M9 8h6M9 12h6"/>',
    gov:     '<path d="M3 20h18M5 20V10M9 20V10M15 20V10M19 20V10M2 10l10-6 10 6z"/>',
    ai:      '<rect x="7" y="7" width="10" height="10" rx="2"/><path d="M9 3v4M15 3v4M9 17v4M15 17v4M3 9h4M3 15h4M17 9h4M17 15h4"/>',
    bag:     '<path d="M6 8h12l-1 12H7L6 8z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>',
    store:   '<path d="M4 10h16v10H4zM3 10l2-6h14l2 6M9 20v-6h6v6"/>',
    cart:    '<circle cx="9" cy="20" r="1.5"/><circle cx="17" cy="20" r="1.5"/><path d="M3 4h2l2.5 11h11l2-8H6"/>',
    spark:   '<path d="M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z"/>',
    watch:   '<circle cx="12" cy="12" r="6"/><path d="M12 9v3l2 1.5M9 3h6M9 21h6"/>',
    radar:   '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12l6.5-4.5"/>',
    jet:     '<path d="M12 2l3 8 6 3-6 2-1 6-2-2-2 2-1-6-6-2 6-3z"/>',
    chip:    '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M10 10h4v4h-4zM9 2v4M15 2v4M9 18v4M15 18v4"/>',
    phone:   '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/>',
    gear:    '<circle cx="12" cy="12" r="3.5"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
    auto:    '<path d="M4 15l2-6h12l2 6v4h-2v-2H6v2H4z"/><circle cx="7.5" cy="15" r="1.3"/><circle cx="16.5" cy="15" r="1.3"/>',
    bank:    '<path d="M3 20h18M4 10h16M6 10v10M12 10v10M18 10v10M2 10l10-6 10 6"/>',
    energy:  '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    /* The rest are for the pictures. */
    pill:    '<rect x="3" y="8" width="18" height="8" rx="4"/><path d="M12 8v8"/>',
    flask:   '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3M7.5 15h9"/>',
    factory: '<path d="M3 21V10l6 4v-4l6 4V5h5v16zM7 17h2M12 17h2M17 17h1"/>',
    person:  '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.8-4 3.4-6 7-6s6.2 2 7 6"/>',
    people:  '<circle cx="9" cy="9" r="3"/><path d="M3.5 19c.6-3.2 2.6-5 5.5-5s4.9 1.8 5.5 5"/><circle cx="17" cy="8" r="2.4"/><path d="M16.5 13.2c2.2.3 3.6 1.9 4 4.8"/>',
    coin:    '<circle cx="12" cy="12" r="8.5"/><path d="M9 8h6M9 11h6M9 8c4 0 4 6 0 6l5 4"/>',
    doc:     '<path d="M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5"/>',
    box:     '<path d="M3 8l9-5 9 5v8l-9 5-9-5zM3 8l9 5 9-5M12 13v8"/>',
    globe:   '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    wrench:  '<path d="M14.5 6.5a4 4 0 0 0-5.3 5L3.5 17.2a1.6 1.6 0 0 0 2.3 2.3l5.7-5.7a4 4 0 0 0 5-5.3l-2.6 2.6-2-2z"/>',
    cloud:   '<path d="M7 18a4 4 0 0 1-.6-8A5.5 5.5 0 0 1 17 9.5a4.2 4.2 0 0 1 .5 8.5z"/>',
    truck:   '<path d="M2 7h11v9H2zM13 10h4l4 3v3h-8z"/><circle cx="6.5" cy="17.5" r="1.7"/><circle cx="17" cy="17.5" r="1.7"/>',
    home:    '<path d="M3 11l9-7 9 7M5.5 9.5V20h13V9.5M10 20v-6h4v6"/>',
    plane:   '<path d="M2.5 13.5l19-8-5 15-4-6z"/><path d="M12.5 14.5l4-4"/>',
    drop:    '<path d="M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z"/>',
    chart:   '<path d="M4 4v16h16M8 15l3.5-4 3 2.5L19 8"/>',
    lock:    '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    check:   '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.8 2.8L16 9.8"/>',
    clock:   '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    scan:    '<path d="M4 8V5h3M20 8V5h-3M4 16v3h3M20 16v3h-3M8 9h3v3H8zM13 12h3v3h-3zM8 14h2"/>',
    sensor:  '<circle cx="12" cy="12" r="2.5"/><path d="M7.5 7.5a6.4 6.4 0 0 0 0 9M16.5 7.5a6.4 6.4 0 0 1 0 9M4.6 4.6a10.5 10.5 0 0 0 0 14.8M19.4 4.6a10.5 10.5 0 0 1 0 14.8"/>',
    repeat:  '<path d="M4 11a8 8 0 0 1 14-4.5L20 8M20 4v4h-4M20 13a8 8 0 0 1-14 4.5L4 16M4 20v-4h4"/>',
    hands:   '<path d="M3 12l4-4 4 2 2-2 4 1 4 4M7 16l3 3 3-2 3 2 5-6M3 12l4 4"/>',
    plus:    '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M12 8v8M8 12h8"/>'
  };

  function icon(key) {
    return '<svg viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[key] || ICONS.gear) + '</svg>';
  }

  /* ── Drawings ──────────────────────────────────────────────────────────────
     Each is an SVG and a legend under it. The legend is HTML, so its words
     wrap and take the page's own type; the SVG carries no text. */
  var ART = {
    /* A tablet, cut open: the small part that treats you, and the rest. */
    pill: {
      svg: '<rect class="tpa-shell" x="30" y="22" width="176" height="64" rx="32"/>' +
           '<g class="tpa-fill"><circle cx="62" cy="44" r="3"/><circle cx="78" cy="64" r="3"/><circle cx="94" cy="40" r="3"/>' +
           '<circle cx="154" cy="66" r="3"/><circle cx="168" cy="42" r="3"/><circle cx="182" cy="60" r="3"/>' +
           '<circle cx="64" cy="66" r="3"/><circle cx="142" cy="38" r="3"/></g>' +
           '<circle class="tpa-core" cx="118" cy="54" r="17"/>' +
           '<path class="tpa-lead" d="M118 37V12M118 12h104"/>' +
           '<text class="tpa-t" x="226" y="16">API</text>',
      key: [['core', 'The API: the medicine itself'], ['fill', 'Filler and coating that hold the tablet together']]
    },
    /* Two tablets with the same core. One is the brand, one the copy. */
    twins: {
      svg: '<rect class="tpa-shell" x="18" y="12" width="108" height="46" rx="23"/><circle class="tpa-core" cx="72" cy="35" r="12"/>' +
           '<rect class="tpa-shell" x="154" y="12" width="108" height="46" rx="23"/><circle class="tpa-core" cx="208" cy="35" r="12"/>' +
           '<path class="tpa-lead" d="M131 35h18"/><path class="tpa-lead" d="M131 31h18M131 39h18"/>' +
           '<text class="tpa-t" x="72" y="78" text-anchor="middle">Original brand</text>' +
           '<text class="tpa-t is-quiet" x="72" y="92" text-anchor="middle">costs more</text>' +
           '<text class="tpa-t" x="208" y="78" text-anchor="middle">Generic</text>' +
           '<text class="tpa-t is-quiet" x="208" y="92" text-anchor="middle">costs less</text>',
      key: [['core', 'The same medicine inside both']]
    },
    /* A circuit board: chips, and the tracks that join them. */
    board: {
      svg: '<rect class="tpa-shell" x="34" y="10" width="212" height="76" rx="8"/>' +
           '<path class="tpa-lead" d="M66 34h40M106 34v28M106 62h54M160 62V40M160 40h44M66 66h24M204 40v30"/>' +
           '<rect class="tpa-core" x="94" y="22" width="26" height="22" rx="3"/><rect class="tpa-core" x="148" y="50" width="30" height="24" rx="3"/>' +
           '<g class="tpa-fill"><circle cx="60" cy="34" r="4"/><circle cx="60" cy="66" r="4"/><circle cx="210" cy="40" r="4"/><circle cx="204" cy="74" r="4"/></g>',
      key: [['core', 'Chips and parts soldered on'], ['lead', 'Copper tracks that connect them']]
    },
    /* A wind turbine on its tower. */
    turbine: {
      svg: '<path class="tpa-lead" d="M40 88h200"/><path class="tpa-shell" d="M136 88l3-46h2l3 46z"/>' +
           '<path class="tpa-core" d="M140 42l-6-34h12zM140 42l32 14-6 10zM140 42l-32 14 6 10z"/>' +
           '<circle class="tpa-shell" cx="140" cy="42" r="5"/>' +
           '<path class="tpa-lead" d="M196 70l-8 12h8l-4 10"/>',
      key: [['core', 'Blades turned by the wind'], ['lead', 'Electricity sent to the grid']]
    }
  };

  /* ── The words ─────────────────────────────────────────────────────────────
     m     what to look for. Letters in capitals are matched exactly as
           written (API, never "api" inside a word); anything else in any case.
     t     the word as the card's heading prints it
     full  what the letters stand for, when they stand for something
     say   what it means
     like  one everyday example (optional)
     flow  three steps, [icon, words]   |   art  one of ART
     only / not   the industries this meaning belongs to */
  var TERMS = {
    api: { m: ['APIs?', 'active pharmaceutical ingredients?'], only: ['pharma'], t: 'API', full: 'Active Pharmaceutical Ingredient',
      say: 'The part of a medicine that actually treats you. The rest of a tablet is filler and coating.',
      like: 'In a fever tablet, paracetamol is the API.', art: 'pill' },
    api_tech: { m: ['APIs?'], not: ['pharma'], t: 'API', full: 'Application Programming Interface',
      say: 'A doorway that lets one piece of software ask another to do something for it.',
      like: 'A cab app shows you a map by asking a maps service through its API.',
      flow: [['phone', 'An app asks for something'], ['repeat', 'The API carries the request'], ['cloud', 'Another program answers']] },
    cdmo: { m: ['CDMOs?', 'contract development and manufacturing(?: organi[sz]ation)?'], t: 'CDMO', full: 'Contract Development and Manufacturing Organisation',
      say: 'A company that develops and makes medicines for other drug companies, which then sell them under their own names.',
      like: 'A kitchen that cooks for several restaurant brands.',
      flow: [['flask', 'A drug company invents a medicine'], ['factory', 'The CDMO develops and makes it'], ['pill', 'It is sold under the drug company’s name']] },
    generic: { m: ['generics?', 'generic (?:medicines?|drugs?)'], only: ['pharma'], t: 'Generics', full: 'Generic medicines',
      say: 'Copies of a medicine whose patent has run out. The active ingredient is the same and the price is usually far lower.',
      art: 'twins' },
    formulation: { m: ['formulations?'], only: ['pharma'], t: 'Formulations', full: 'Finished medicines',
      say: 'The medicine in the form you take it: a tablet, capsule, syrup or injection. It is the API mixed with other ingredients.',
      flow: [['flask', 'The API, the medicine itself'], ['gear', 'Mixed, shaped and packed'], ['pill', 'A tablet, syrup or injection']] },
    biosimilar: { m: ['biosimilars?'], t: 'Biosimilars', full: 'Copies of biologic medicines',
      say: 'Near-copies of a medicine that is made from living cells, sold once the original’s patent has ended.',
      flow: [['flask', 'The original biologic medicine'], ['clock', 'Its patent ends'], ['pill', 'A biosimilar is sold for less']] },
    nbfc: { m: ['NBFCs?', 'non-banking financial compan(?:y|ies)'], t: 'NBFC', full: 'Non-Banking Financial Company',
      say: 'A lender that is not a bank. It cannot run savings or current accounts, so it borrows from banks and markets and lends that money on at a higher rate.',
      flow: [['bank', 'Borrows from banks and markets'], ['hands', 'Lends to people and businesses'], ['coin', 'Keeps the difference in interest']] },
    nim: { m: ['NIMs?', 'net interest margins?'], t: 'Net Interest Margin', full: 'NIM',
      say: 'The gap between the interest a lender earns on its loans and the interest it pays for the money.',
      like: 'Earn 9% on loans, pay 5% on deposits: the gap is what the lender keeps.',
      flow: [['people', 'Pays savers a lower rate'], ['bank', 'The lender sits in between'], ['home', 'Charges borrowers a higher rate']] },
    casa: { m: ['CASA'], t: 'CASA', full: 'Current Account and Savings Account',
      say: 'Money sitting in current and savings accounts. A bank pays little or nothing on it, so it is the cheapest money the bank has to lend.',
      flow: [['person', 'You keep money in a savings account'], ['bank', 'The bank pays you very little on it'], ['hands', 'And lends it out at much more']] },
    amc: { m: ['AMCs?', 'asset management compan(?:y|ies)'], only: ['bank', 'fintech', 'exchange'], t: 'AMC', full: 'Asset Management Company',
      say: 'A company that runs mutual funds. It pools money from many investors, invests it and keeps a small yearly fee.',
      flow: [['people', 'Investors put money in'], ['chart', 'The AMC invests it for them'], ['coin', 'It keeps a small yearly fee']] },
    demat: { m: ['demat'], t: 'Demat', full: 'Dematerialised account',
      say: 'An account that holds your shares electronically, the way a bank account holds your money.',
      flow: [['person', 'You buy shares'], ['doc', 'They sit in your demat account'], ['lock', 'A depository keeps the record safe']] },
    kyc: { m: ['e-KYC', 'KYC'], t: 'KYC', full: 'Know Your Customer',
      say: 'The identity check a financial firm must do before it opens an account for you.',
      flow: [['person', 'You share your ID'], ['scan', 'It is checked and recorded'], ['check', 'Your account opens']] },
    fno: { m: ['F&O', 'derivatives?'], only: ['bank', 'fintech', 'exchange'], t: 'F&O', full: 'Futures and Options',
      say: 'Contracts whose value follows a share or an index. Traders use them to bet on a price move or to protect against one, and the exchange earns a fee on every trade.',
      flow: [['person', 'A trader places a contract'], ['repeat', 'The exchange matches it'], ['coin', 'The exchange earns a fee']] },
    sip: { m: ['SIPs?'], t: 'SIP', full: 'Systematic Investment Plan',
      say: 'A fixed amount that goes into a mutual fund automatically every month.',
      flow: [['coin', 'A fixed amount each month'], ['repeat', 'Goes into a mutual fund'], ['chart', 'Builds up over the years']] },
    ipo: { m: ['IPOs?'], t: 'IPO', full: 'Initial Public Offering',
      say: 'The first time a company sells its shares to the public and lists on a stock exchange.',
      flow: [['store', 'A privately owned company'], ['people', 'Sells shares to the public'], ['chart', 'And trades on the exchange']] },
    upi: { m: ['UPI'], t: 'UPI', full: 'Unified Payments Interface',
      say: 'India’s instant bank-to-bank payment system. It is what moves the money when you scan a QR code.',
      flow: [['scan', 'You scan and pay'], ['repeat', 'UPI moves the money at once'], ['store', 'The shop’s bank receives it']] },
    gateway: { m: ['payment gateways?'], t: 'Payment gateway',
      say: 'The software that takes your card or UPI payment on a website and passes the money to the seller.',
      like: 'The online version of the card machine at a shop’s counter.',
      flow: [['phone', 'You pay on a website'], ['lock', 'The gateway checks and moves it'], ['store', 'The seller is paid']] },
    takerate: { m: ['take[- ]rates?'], t: 'Take rate',
      say: 'The small cut a platform keeps from each payment or order that passes through it.',
      like: 'On a payment of ₹1,000, a take rate of 1% is ₹10.',
      flow: [['pay', 'A payment passes through'], ['coin', 'The platform keeps a small cut'], ['store', 'The rest goes to the seller']] },
    emi: { m: ['EMIs?'], t: 'EMI', full: 'Equated Monthly Instalment',
      say: 'A purchase or a loan paid back in equal amounts every month.',
      flow: [['bag', 'Buy it now'], ['repeat', 'Pay the same amount each month'], ['coin', 'The lender earns interest or a fee']] },
    ems: { m: ['EMS', 'electronics manufacturing services'], not: ['pharma', 'bank', 'consumer'], t: 'EMS', full: 'Electronics Manufacturing Services',
      say: 'A factory for hire. It builds phones, TVs and other electronics for the brands that design and sell them.',
      like: 'The phone carries the brand’s logo, but this company put it together.',
      flow: [['doc', 'A brand designs the product'], ['factory', 'The EMS factory builds it'], ['phone', 'The brand sells it under its own name']] },
    pcb: { m: ['PCBAs?', 'PCBs?', 'printed circuit boards?(?: assembl(?:y|ies))?', 'circuit boards?'], t: 'PCB', full: 'Printed Circuit Board',
      say: 'The board inside every gadget that holds its chips and connects them to one another.', art: 'board' },
    osat: { m: ['OSAT'], t: 'OSAT', full: 'Outsourced Semiconductor Assembly and Test',
      say: 'The last step in making a chip: the silicon wafer is cut into chips, and each is sealed in its casing and tested.',
      flow: [['radar', 'A wafer full of chips arrives'], ['chip', 'Each is cut, packaged and tested'], ['phone', 'Finished chips go to device makers']] },
    oem: { m: ['OEMs?'], t: 'OEM', full: 'Original Equipment Manufacturer',
      say: 'The brand whose name is on the finished product, such as a car maker or a phone maker. Parts suppliers sell to OEMs.',
      flow: [['gear', 'A supplier makes the parts'], ['factory', 'The OEM builds the product'], ['person', 'You buy it from the OEM']] },
    pli: { m: ['PLI'], t: 'PLI', full: 'Production Linked Incentive',
      say: 'A government scheme that pays manufacturers a cash incentive for making more in India.',
      flow: [['factory', 'A company makes more in India'], ['gov', 'The government checks its output'], ['coin', 'And pays a cash incentive']] },
    epc: { m: ['EPC'], t: 'EPC', full: 'Engineering, Procurement and Construction',
      say: 'A contract to design a project, buy everything it needs, build it and hand over the finished thing.',
      flow: [['doc', 'Designs the project'], ['truck', 'Buys the materials'], ['factory', 'Builds it and hands it over']] },
    mro: { m: ['MRO', 'ROH', 'repair (?:&|and) overhaul'], t: 'MRO', full: 'Maintenance, Repair and Overhaul',
      say: 'Servicing aircraft and engines so they can keep flying. The work repeats for as long as the fleet is in service.',
      flow: [['plane', 'An aircraft flies its hours'], ['wrench', 'It comes in for checks and repair'], ['check', 'And goes back into service']] },
    iot: { m: ['IoT'], t: 'IoT', full: 'Internet of Things',
      say: 'Everyday machines fitted with sensors and connected to the internet, so they can report on themselves and be controlled from afar.',
      like: 'An electricity meter that sends in its own reading.',
      flow: [['sensor', 'A device senses something'], ['cloud', 'Sends it over the internet'], ['phone', 'You see it or control it']] },
    saas: { m: ['SaaS'], t: 'SaaS', full: 'Software as a Service',
      say: 'Software rented over the internet for a monthly or yearly fee, in place of being bought once.',
      flow: [['person', 'A customer subscribes'], ['cloud', 'Uses the software online'], ['repeat', 'Pays every month or year']] },
    cloud: { m: ['cloud'], t: 'Cloud',
      say: 'Renting computers and storage in someone else’s data centres over the internet, in place of owning servers.',
      flow: [['box', 'A company’s own servers'], ['cloud', 'Moved to rented data centres'], ['coin', 'It pays for what it uses']] },
    erp: { m: ['ERP'], t: 'ERP', full: 'Enterprise Resource Planning',
      say: 'The one system a large company runs on: its accounts, stock, orders and payroll in the same software.',
      flow: [['doc', 'Orders and accounts'], ['box', 'Stock and payroll'], ['check', 'All in one system']] },
    fmcg: { m: ['FMCG'], t: 'FMCG', full: 'Fast-Moving Consumer Goods',
      say: 'Everyday things bought often and used up quickly: soap, biscuits, toothpaste.',
      flow: [['factory', 'Made in bulk'], ['store', 'Sold in shops everywhere'], ['repeat', 'Bought again and again']] },
    fmeg: { m: ['FMEG'], t: 'FMEG', full: 'Fast-Moving Electrical Goods',
      say: 'Household electrical items sold through shops: fans, lights and switches.',
      flow: [['factory', 'Made in bulk'], ['store', 'Sold through electrical shops'], ['home', 'Fitted in homes']] },
    b2b: { m: ['B2B'], t: 'B2B', full: 'Business to Business',
      say: 'Selling to other companies, not to the public.',
      flow: [['factory', 'One business'], ['truck', 'Supplies'], ['store', 'Another business']] },
    d2c: { m: ['D2C'], t: 'D2C', full: 'Direct to Consumer',
      say: 'A brand selling straight to its buyers through its own website or shops, with no middleman.',
      flow: [['factory', 'The brand makes it'], ['phone', 'Sells on its own site or shop'], ['person', 'Straight to the buyer']] },
    privatelabel: { m: ['private[- ]labels?'], t: 'Private label',
      say: 'Products a retailer sells under its own brand. With no brand owner in the middle, the retailer keeps more of the price.',
      flow: [['factory', 'Made for the retailer'], ['bag', 'Sold under the retailer’s own brand'], ['coin', 'More of the price stays with it']] },
    qcom: { m: ['quick commerce'], t: 'Quick commerce',
      say: 'Groceries and essentials delivered in about ten minutes from small warehouses close to homes.',
      flow: [['phone', 'You order on the app'], ['box', 'Packed at a warehouse nearby'], ['clock', 'At your door in minutes']] },
    darkstore: { m: ['dark stores?'], t: 'Dark store',
      say: 'A small warehouse inside a neighbourhood that serves online orders only. No shoppers walk in.',
      flow: [['box', 'Stocked like a shop'], ['lock', 'Closed to shoppers'], ['truck', 'Serves online orders nearby']] },
    o2c: { m: ['O2C'], t: 'O2C', full: 'Oil to Chemicals',
      say: 'Turning crude oil into fuels such as petrol and diesel, and into chemicals and plastics.',
      flow: [['drop', 'Crude oil comes in'], ['factory', 'The refinery processes it'], ['box', 'Fuels, chemicals and plastics go out']] },
    wtg: { m: ['WTGs?', 'wind turbine generators?', 'wind turbines?'], t: 'Wind turbine', full: 'WTG: Wind Turbine Generator',
      say: 'The whole machine: a tower, the blades the wind turns, and the generator that makes electricity from the turning.', art: 'turbine' },
    om: { m: ['O&M', 'operations (?:&|and) maintenance'], t: 'O&M', full: 'Operations and Maintenance',
      say: 'A long contract to keep equipment running after it has been sold. It brings in money every year.',
      flow: [['box', 'The equipment is sold once'], ['wrench', 'Then kept running for years'], ['repeat', 'A fee comes in every year']] },
    bbps: { m: ['BBPS', 'Bharat BillPay'], t: 'BBPS', full: 'Bharat Bill Payment System',
      say: 'The national system that lets you pay an electricity, gas, water or phone bill from one app.',
      flow: [['phone', 'You pay from any app'], ['repeat', 'BBPS routes the payment'], ['bill', 'The biller marks it paid']] },
    jv: { m: ['JVs?', 'joint ventures?'], t: 'Joint venture', full: 'JV',
      say: 'A business that two companies own together, sharing its costs and its profits.',
      flow: [['store', 'One company'], ['plus', 'Joins with another'], ['hands', 'They share the profit']] },
    orderbook: { m: ['order[- ]books?'], t: 'Order book',
      say: 'Orders already won but not yet delivered. It shows how much work is lined up for the years ahead.',
      flow: [['doc', 'An order is won'], ['box', 'It waits in the order book'], ['coin', 'It becomes sales when delivered']] }
  };

  var ORDER = Object.keys(TERMS);
  var RX = {};
  ORDER.forEach(function (key) {
    var def = TERMS[key];
    // Exact case where the pattern has a capital in it; any case otherwise.
    var exact = [], loose = [];
    def.m.forEach(function (src) { (/[A-Z]/.test(src) ? exact : loose).push(src); });
    RX[key] = [];
    if (exact.length) RX[key].push(new RegExp('(^|[^A-Za-z0-9])(' + exact.join('|') + ')(?![A-Za-z0-9])', 'g'));
    if (loose.length) RX[key].push(new RegExp('(^|[^A-Za-z0-9])(' + loose.join('|') + ')(?![A-Za-z0-9])', 'gi'));
  });

  function applies(def, theme) {
    if (def.only && def.only.indexOf(theme) < 0) return false;
    if (def.not && def.not.indexOf(theme) > -1) return false;
    return true;
  }

  /* Every place a word that can be explained appears, first to last, none
     overlapping another (the longer reading wins: "payment gateway" before
     "gateway", "PCBA" before "PCB"). */
  function hits(text, theme) {
    text = String(text == null ? '' : text);
    var found = [];
    ORDER.forEach(function (key) {
      if (!applies(TERMS[key], theme)) return;
      RX[key].forEach(function (rx) {
        rx.lastIndex = 0;
        var m;
        while ((m = rx.exec(text))) {
          var start = m.index + m[1].length;
          found.push({ key: key, start: start, end: start + m[2].length });
          if (rx.lastIndex === m.index) rx.lastIndex++;
        }
      });
    });
    found.sort(function (a, b) { return a.start - b.start || (b.end - b.start) - (a.end - a.start); });
    var out = [], at = 0;
    found.forEach(function (h) { if (h.start >= at) { out.push(h); at = h.end; } });
    return out;
  }

  /* The text in pieces: plain runs, and the words to underline. A word is
     underlined once: `seen` is carried from one block of a card to the next
     so the same word is not underlined in every line that uses it. */
  function split(text, theme, seen) {
    text = String(text == null ? '' : text);
    seen = seen || {};
    var out = [], at = 0;
    hits(text, theme).forEach(function (h) {
      if (seen[h.key]) return;
      seen[h.key] = true;
      if (h.start > at) out.push({ text: text.slice(at, h.start) });
      out.push({ text: text.slice(h.start, h.end), term: h.key });
      at = h.end;
    });
    if (at < text.length) out.push({ text: text.slice(at) });
    return out;
  }

  function termsIn(text, theme) {
    var keys = [];
    hits(text, theme).forEach(function (h) { if (keys.indexOf(h.key) < 0) keys.push(h.key); });
    return keys;
  }

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /* The text as markup, each explainable word a button. */
  function mark(text, theme, seen) {
    return split(text, theme, seen).map(function (part) {
      return part.term
        ? '<button type="button" class="tp-term" data-term="' + esc(part.term) + '">' + esc(part.text) + '</button>'
        : esc(part.text);
    }).join('');
  }

  var ARROW = '<svg class="tp-arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>';

  function picture(def) {
    if (def.art && ART[def.art]) {
      var a = ART[def.art];
      return '<div class="tp-pic tp-art"><svg viewBox="0 0 280 96" aria-hidden="true">' + a.svg + '</svg>' +
        '<ul class="tp-key">' + a.key.map(function (k) {
          return '<li><i class="is-' + esc(k[0]) + '" aria-hidden="true"></i>' + esc(k[1]) + '</li>';
        }).join('') + '</ul></div>';
    }
    if (def.flow) {
      return '<div class="tp-pic"><div class="tp-flow">' + def.flow.map(function (step, i) {
        return (i ? ARROW : '') + '<figure><span class="tp-fi">' + icon(step[0]) + '</span>' +
          '<figcaption>' + esc(step[1]) + '</figcaption></figure>';
      }).join('') + '</div></div>';
    }
    return '';
  }

  /* The card for one word. */
  function termCard(key) {
    var def = TERMS[key];
    if (!def) return '';
    return picture(def) +
      '<div class="tp-body">' +
        '<div class="tp-h"><b>' + esc(def.t) + '</b>' + (def.full ? '<span>' + esc(def.full) + '</span>' : '') + '</div>' +
        '<p class="tp-say">' + esc(def.say) + '</p>' +
        (def.like ? '<p class="tp-like"><span>For example</span>' + esc(def.like) + '</p>' : '') +
      '</div>';
  }

  /* The card for one product. Where the product's own name or description
     uses a word that has a picture, that picture leads: "Contract drug
     making (CDMO)" is better shown as the three steps of a CDMO than as a
     cog. Otherwise the product's own icon, drawn large. */
  function productCard(prod, theme) {
    prod = prod || {};
    var keys = termsIn((prod.name || '') + '. ' + (prod.desc || ''), theme).slice(0, 2);
    var lead = keys.length ? picture(TERMS[keys[0]]) : '';
    return (lead || '<div class="tp-pic tp-scene">' + icon(prod.icon) + '</div>') +
      '<div class="tp-body">' +
        '<div class="tp-h"><b>' + esc(prod.name || '') + '</b></div>' +
        (prod.desc ? '<p class="tp-say">' + esc(prod.desc) + '</p>' : '') +
        keys.map(function (k) {
          var def = TERMS[k];
          return '<p class="tp-also"><b>' + esc(def.t) + (def.full ? ' · ' + esc(def.full) : '') + '</b>' + esc(def.say) + '</p>';
        }).join('') +
      '</div>';
  }

  /* ── On a page ─────────────────────────────────────────────────────────────
     One card for the whole page, moved to whatever is being looked at.

     It opens on hover, on keyboard focus and on a tap; it closes when the
     pointer or the focus leaves, on Escape, on a tap anywhere else and when
     the page scrolls. It is a tooltip, so it holds nothing to click and never
     takes the focus: a reader on a keyboard hears it as the description of
     the word they are on (aria-describedby). */
  var pop = null, owner = null, showTimer = null, wired = false, openedAt = 0;

  function ensurePop() {
    if (pop) return pop;
    pop = document.createElement('div');
    pop.className = 'tp-pop';
    pop.id = 'tp-pop';
    pop.setAttribute('role', 'tooltip');
    pop.hidden = true;
    document.body.appendChild(pop);
    return pop;
  }

  function place(el) {
    var gap = 10, edge = 12;
    var r = el.getBoundingClientRect();
    var vw = document.documentElement.clientWidth, vh = window.innerHeight;
    var w = pop.offsetWidth, h = pop.offsetHeight;
    var left = Math.max(edge, Math.min(r.left + r.width / 2 - w / 2, vw - w - edge));
    // Below the word when there is room, above it when there is not; and if
    // there is room for neither, wherever more of it shows.
    var below = r.bottom + gap, above = r.top - gap - h;
    var top = below + h <= vh - edge ? below : (above >= edge ? above
      : (vh - r.bottom > r.top ? below : Math.max(edge, above)));
    pop.style.left = Math.round(left + window.pageXOffset) + 'px';
    pop.style.top = Math.round(top + window.pageYOffset) + 'px';
    pop.classList.toggle('is-above', top < r.top);
  }

  function hide() {
    clearTimeout(showTimer);
    if (!pop || pop.hidden) { owner = null; return; }
    pop.hidden = true;
    pop.classList.remove('in');
    if (owner) { owner.removeAttribute('aria-describedby'); owner.classList.remove('is-open'); }
    owner = null;
  }

  function show(el, html) {
    if (!html) return;
    ensurePop();
    if (owner && owner !== el) hide();
    owner = el;
    openedAt = Date.now();
    pop.innerHTML = html;
    pop.hidden = false;
    el.setAttribute('aria-describedby', 'tp-pop');
    el.classList.add('is-open');
    place(el);
    // The next frame, so the card fades in from where it now is.
    pop.classList.remove('in');
    (window.requestAnimationFrame || setTimeout)(function () { if (pop && !pop.hidden) pop.classList.add('in'); });
  }

  /* `box` holds the words and the product cards; `ctx.products` is the list
     the cards were drawn from, and `ctx.theme` the company's industry. Call
     again after redrawing the box: what it reads is in the markup. */
  function wire(box, ctx) {
    if (!box || typeof document === 'undefined') return;
    box.__tpCtx = ctx || {};
    if (box.__tpWired) return;
    box.__tpWired = true;

    function target(node) {
      return node && node.closest ? node.closest('.tp-term, [data-prod]') : null;
    }
    function cardFor(el) {
      var c = box.__tpCtx;
      if (el.hasAttribute('data-term')) return termCard(el.getAttribute('data-term'));
      return productCard((c.products || [])[Number(el.getAttribute('data-prod'))], c.theme);
    }
    function open(el, wait) {
      clearTimeout(showTimer);
      if (owner === el) return;
      if (wait) showTimer = setTimeout(function () { show(el, cardFor(el)); }, wait);
      else show(el, cardFor(el));
    }

    /* A finger is not a pointer that rests and leaves. A browser follows a
       tap with the mouse events a mouse would have sent, a leave among them,
       and that leave closed the card the tap had just opened. For a moment
       after a touch those are ignored: the tap opens and closes the card. */
    var touchedAt = 0;
    box.addEventListener('touchstart', function () { touchedAt = Date.now(); }, { passive: true });
    function fromTouch() { return Date.now() - touchedAt < 800; }

    box.addEventListener('mouseover', function (e) {
      var el = target(e.target);
      if (el && box.contains(el) && !fromTouch()) open(el, 90);
    });
    box.addEventListener('mouseout', function (e) {
      var el = target(e.target);
      if (!el || fromTouch()) return;
      // Moving between a card's own children is not leaving it.
      if (e.relatedTarget && el.contains(e.relatedTarget)) return;
      hide();
    });
    box.addEventListener('focusin', function (e) {
      var el = target(e.target);
      if (el) open(el, 0);
    });
    box.addEventListener('focusout', hide);
    box.addEventListener('click', function (e) {
      var el = target(e.target);
      if (!el) return;
      // A tap opens it and a second tap closes it. The tap that opened it
      // also arrives here, a moment after the focus or the hover it caused
      // did the opening, and must not close it again.
      if (owner === el && pop && !pop.hidden) {
        if (Date.now() - openedAt > 350) hide();
        return;
      }
      open(el, 0);
    });

    if (wired) return;
    wired = true;
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); });
    document.addEventListener('click', function (e) {
      if (owner && !(e.target.closest && e.target.closest('.tp-term, [data-prod]'))) hide();
    });
    window.addEventListener('scroll', hide, { passive: true });
    window.addEventListener('resize', hide);
  }

  var api = {
    ICONS: ICONS, TERMS: TERMS, icon: icon,
    split: split, mark: mark, termsIn: termsIn,
    termCard: termCard, productCard: productCard,
    wire: wire, hide: hide
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.AltahaTerms = api;
})(typeof window !== 'undefined' ? window : this);
