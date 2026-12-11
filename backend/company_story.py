"""
Altaha Screener — company_story.py
Plain-English "What this company does" + Products & Services cards for every NSE stock.

Numbers (PE, ROCE, Altaha Score) tell you HOW a company is performing, not WHAT it
actually sells. This module turns raw provider descriptions and curated Indian-company
profiles into a visual, jargon-free business card:
  - simple_summary: 1-2 sentences explaining the business to a friend
  - products:       3-4 concrete products, brands, or services (with icon keys)
  - how_it_earns:   plain-English revenue engine
  - customers:      who actually pays the company
  - visual_theme:   drives the bespoke product/industry illustration on stock.html
"""

import re


def _clean_sym(sym):
    return str(sym or "").strip().upper().replace(".NS", "").replace(".BO", "")


# Curated plain-English playbooks for high-interest Indian companies.
# Each entry uses verified public products/brands and simple everyday language.
CURATED = {
    "INFIBEAM": {
        "visual_theme": "fintech",
        "simple_summary": "AvenuesAI (formerly Infibeam Avenues) runs the digital pipes behind online payments in India — when you pay on a website, hotel portal, or pay an electricity bill, its software processes the money.",
        "how_it_earns": "Earns a small fee (take-rate) on every digital payment processed through its gateways, plus software licensing fees from enterprises and governments.",
        "customers": ["Online Merchants", "Banks", "Government (GeM)", "SMEs"],
        "products": [
            {"name": "CCAvenue", "icon": "pay", "desc": "Flagship online payment gateway used by millions of Indian & UAE merchants to accept UPI, cards, and netbanking."},
            {"name": "BillAvenue", "icon": "bill", "desc": "Bharat BillPay (BBPS) platform for paying electricity, gas, water, FASTag, and broadband bills."},
            {"name": "GeM Tech Platform", "icon": "gov", "desc": "Enterprise e-commerce software powering India's Government e-Marketplace procurement portal."},
            {"name": "Phronetic.AI", "icon": "ai", "desc": "AI-powered fraud detection, risk scoring, and video-analytics suite for financial & retail clients."},
        ],
    },
    "TRENT": {
        "visual_theme": "retail",
        "simple_summary": "Tata Group's fast-fashion powerhouse — runs affordable trendy clothing stores (Zudio) and department stores (Westside) across Indian cities.",
        "how_it_earns": "Designs and sells its own private-label apparel, footwear, and lifestyle goods directly through owned and franchised retail stores.",
        "customers": ["Young Shoppers", "Urban Families", "Value Buyers"],
        "products": [
            {"name": "Zudio", "icon": "bag", "desc": "Fast-growing value fashion chain known for trendy clothes & footwear under ₹999."},
            {"name": "Westside", "icon": "store", "desc": "Flagship department stores selling in-house apparel, cosmetics, and home decor."},
            {"name": "Star Bazaar", "icon": "cart", "desc": "Hypermarket & fresh grocery chain operated in partnership with Tesco."},
            {"name": "Zara India (JV)", "icon": "spark", "desc": "Operates Zara and Massimo Dutti stores in India through a joint venture with Inditex."},
        ],
    },
    "TITAN": {
        "visual_theme": "retail",
        "simple_summary": "India's largest branded jewellery and watchmaker from the Tata Group — owns Tanishq, Titan Watches, Fastrack, and Titan Eye+.",
        "how_it_earns": "Earns making charges and brand margins on gold/diamond jewellery, watches, eyewear, and sarees sold through 3,000+ retail outlets.",
        "customers": ["Wedding Buyers", "Middle & Affluent India", "NRI Shoppers"],
        "products": [
            {"name": "Tanishq & Mia", "icon": "spark", "desc": "India's most trusted gold & diamond jewellery brand (over 85% of Titan's revenue)."},
            {"name": "CaratLane", "icon": "bag", "desc": "Omnichannel everyday diamond jewellery brand built for younger online-first buyers."},
            {"name": "Titan & Fastrack", "icon": "watch", "desc": "Analog watches, smartwatches, and youth fashion accessories."},
            {"name": "Titan Eye+ & Taneira", "icon": "store", "desc": "Prescription eyewear chain and handcrafted ethnic saree brand."},
        ],
    },
    "BEL": {
        "visual_theme": "defence",
        "simple_summary": "Bharat Electronics builds the 'electronic brains' for India's armed forces — radars, missile electronics, battlefield radios, and Electronic Voting Machines.",
        "how_it_earns": "Executes multi-year defence electronics contracts for the Indian Army, Navy, and Air Force, backed by a massive order book.",
        "customers": ["Indian Army", "Indian Navy", "Indian Air Force", "Election Commission"],
        "products": [
            {"name": "Defence Radars", "icon": "radar", "desc": "Surveillance, weapon-locating, and air-defence radar systems for border & naval protection."},
            {"name": "Missile & Avionics", "icon": "jet", "desc": "Electronic warfare suites, Akash missile electronics, and cockpit systems."},
            {"name": "Secure Comms", "icon": "chip", "desc": "Encrypted military communication networks, sonars, and satellite terminals."},
            {"name": "EVMs & Smart Cities", "icon": "gov", "desc": "Electronic Voting Machines (EVMs), VVPATs, and homeland security tech."},
        ],
    },
    "HAL": {
        "visual_theme": "defence",
        "simple_summary": "Hindustan Aeronautics designs, manufactures, and services fighter jets, military helicopters, and aircraft engines for India's defence forces.",
        "how_it_earns": "Builds indigenous aircraft (Tejas, Prachand) under long-term defence orders and earns high-margin recurring revenue from Repair & Overhaul (ROH).",
        "customers": ["Indian Air Force", "Indian Army", "Indian Navy", "Coast Guard"],
        "products": [
            {"name": "LCA Tejas Fighter", "icon": "jet", "desc": "India's indigenous light combat fighter aircraft built in Bengaluru."},
            {"name": "LCH Prachand & Dhruv", "icon": "radar", "desc": "Indigenous combat and utility helicopters designed for high-altitude operations."},
            {"name": "Aero Engines & MRO", "icon": "gear", "desc": "Recurring maintenance, repair, and overhaul for India's Sukhoi-30 & helicopter fleets."},
            {"name": "Space Structures", "icon": "spark", "desc": "Cryogenic engines and launch vehicle assemblies supplied to ISRO."},
        ],
    },
    "DIXON": {
        "visual_theme": "electronics",
        "simple_summary": "Dixon Technologies is India's largest contract electronics maker — it builds smartphones, LED TVs, washing machines, and laptops inside Indian factories for global brands.",
        "how_it_earns": "Charges per-unit manufacturing & assembly fees under high-volume contracts (plus PLI incentives) for brands like Motorola, Xiaomi, Samsung, and Acer.",
        "customers": ["Global Smartphone Brands", "TV & Appliance Brands", "Telecom Operators"],
        "products": [
            {"name": "Smartphones (EMS)", "icon": "phone", "desc": "Assembles millions of smartphones for Motorola, Xiaomi, Transsion, and others."},
            {"name": "LED TVs & Displays", "icon": "chip", "desc": "Contract manufacturing of smart TVs for major Indian and global television brands."},
            {"name": "Home Appliances", "icon": "gear", "desc": "Semi-automatic and fully automatic washing machines and LED lighting."},
            {"name": "Laptops & Telecom", "icon": "ai", "desc": "IT hardware (laptops/tablets) and 5G telecom routers/modems under India's PLI scheme."},
        ],
    },
    "KAYNES": {
        "visual_theme": "electronics",
        "simple_summary": "Kaynes Technology manufactures complex circuit boards, IoT modules, and electronic systems used inside EVs, trains, satellites, and medical machines — and is expanding into OSAT chip packaging.",
        "how_it_earns": "High-margin contract manufacturing of mission-critical printed circuit board assemblies (PCBAs) and turnkey electronic box-builds.",
        "customers": ["EV & Auto OEMs", "Railways & Aerospace", "Industrial & Medical"],
        "products": [
            {"name": "Auto & EV Electronics", "icon": "auto", "desc": "Instrument clusters, battery management systems, and sensors for cars & EVs."},
            {"name": "Railways & Aerospace", "icon": "radar", "desc": "Signalling electronics (Kavach ecosystem), avionics, and defence subsystems."},
            {"name": "Industrial IoT", "icon": "chip", "desc": "Smart meters, industrial controllers, and connected medical devices."},
            {"name": "OSAT Semiconductor", "icon": "ai", "desc": "Upcoming chip assembly, testing, and packaging facility in Gujarat."},
        ],
    },
    "ETERNAL": {
        "visual_theme": "consumer",
        "simple_summary": "Eternal (formerly Zomato) runs India's leading food delivery app, Blinkit 10-minute quick commerce, Hyperpure restaurant supplies, and District going-out tickets.",
        "how_it_earns": "Earns commissions, platform fees, and ad revenue on food & Blinkit orders, plus B2B margins supplying groceries to restaurants.",
        "customers": ["Urban Consumers", "Restaurants", "D2C Brands"],
        "products": [
            {"name": "Zomato Food Delivery", "icon": "cart", "desc": "Connects millions of hungry customers with 2.5L+ restaurants across India."},
            {"name": "Blinkit Quick Commerce", "icon": "bag", "desc": "10-minute delivery of groceries, electronics, and daily essentials from dark stores."},
            {"name": "Hyperpure B2B", "icon": "store", "desc": "Farm-to-fork wholesale supply of fresh ingredients to restaurants and hotels."},
            {"name": "District", "icon": "spark", "desc": "Dining-out reservations, movie tickets, concerts, and live events app."},
        ],
    },
    "ZOMATO": {
        "visual_theme": "consumer",
        "simple_summary": "Zomato (now Eternal) operates India's leading food delivery app, Blinkit 10-minute quick commerce, Hyperpure restaurant supplies, and District going-out platform.",
        "how_it_earns": "Earns commissions, delivery/platform fees, and brand ads on Zomato & Blinkit orders, plus B2B supply margins via Hyperpure.",
        "customers": ["Urban Consumers", "Restaurants", "D2C Brands"],
        "products": [
            {"name": "Zomato Food Delivery", "icon": "cart", "desc": "Online food ordering and restaurant discovery across 800+ Indian cities."},
            {"name": "Blinkit", "icon": "bag", "desc": "10-minute delivery of groceries, gadgets, and household essentials."},
            {"name": "Hyperpure", "icon": "store", "desc": "Wholesale kitchen ingredient supply chain for restaurants."},
            {"name": "District", "icon": "spark", "desc": "Dining-out discounts, movies, and live concert ticketing."},
        ],
    },
    "RELIANCE": {
        "visual_theme": "energy",
        "simple_summary": "India's largest private conglomerate — operates Jio telecom, Reliance Retail stores, giant oil refineries/petrochemicals, and is building a massive green-energy gigafactory.",
        "how_it_earns": "Recurring monthly telecom subscriptions (Jio), nationwide retail store sales, refining/chemical spreads (O2C), and digital media.",
        "customers": ["480M+ Jio Users", "Indian Retail Shoppers", "Global Fuel & Chemical Buyers"],
        "products": [
            {"name": "Jio Digital & 5G", "icon": "phone", "desc": "India's largest mobile 5G network, JioFiber broadband, and enterprise cloud."},
            {"name": "Reliance Retail", "icon": "store", "desc": "18,000+ stores spanning Reliance Fresh, Smart, Trends, Digital, and AJIO."},
            {"name": "O2C Refining & Petrochem", "icon": "energy", "desc": "World's largest single-site refining complex in Jamnagar making fuels & polymers."},
            {"name": "New Energy", "icon": "spark", "desc": "Solar module, battery storage, and green hydrogen giga-complexes under development."},
        ],
    },
    "TCS": {
        "visual_theme": "it",
        "simple_summary": "Tata Consultancy Services is India's largest IT giant — it builds, modernizes, and runs mission-critical banking, retail, and cloud software for the world's biggest corporations.",
        "how_it_earns": "Multi-year IT consulting, application outsourcing, cloud migration, and AI engineering contracts billed largely in USD, EUR, and GBP.",
        "customers": ["Global Banks & Insurers", "Fortune 500 Retailers", "Telecom & Healthcare"],
        "products": [
            {"name": "Cloud & App Engineering", "icon": "ai", "desc": "Migrating legacy enterprise systems to AWS, Azure, and Google Cloud."},
            {"name": "BFSI Core Tech", "icon": "bank", "desc": "Banking, payments, and insurance platforms including TCS BaNCS."},
            {"name": "Enterprise AI & Data", "icon": "chip", "desc": "AI-driven automation, analytics, and ERP transformations."},
            {"name": "Managed IT Ops", "icon": "gear", "desc": "24/7 cybersecurity and infrastructure management for global clients."},
        ],
    },
    "INFY": {
        "visual_theme": "it",
        "simple_summary": "Infosys is a global IT consulting and digital services leader that helps Fortune 500 enterprises build cloud platforms, AI workflows, and core banking systems.",
        "how_it_earns": "Long-term digital transformation, managed services, and software licensing contracts (including Finacle banking software).",
        "customers": ["US & European Banks", "Global Enterprises", "Manufacturing & Energy"],
        "products": [
            {"name": "Infosys Cobalt", "icon": "ai", "desc": "Enterprise cloud modernization suite and digital engineering services."},
            {"name": "Infosys Topaz", "icon": "spark", "desc": "Generative AI platform for automating enterprise workflows."},
            {"name": "Finacle Banking", "icon": "bank", "desc": "Core banking software powering major banks across 100+ countries."},
            {"name": "Consulting & ERP", "icon": "gear", "desc": "SAP, Salesforce, and supply-chain software implementations."},
        ],
    },
    "HDFCBANK": {
        "visual_theme": "bank",
        "simple_summary": "India's largest private-sector bank — collects savings & fixed deposits from millions of households and lends them out as home loans, car loans, credit cards, and business loans.",
        "how_it_earns": "Earns Net Interest Margin (spread between loan interest charged and deposit interest paid) plus card, forex, and wealth fees.",
        "customers": ["Salaried & Retail Customers", "MSMEs", "Large Corporates"],
        "products": [
            {"name": "Retail & Home Loans", "icon": "bank", "desc": "Home loans (post-HDFC merger), auto loans, personal loans, and gold loans."},
            {"name": "Credit Cards & PayZapp", "icon": "pay", "desc": "India's #1 credit card issuer and merchant payment acquiring network."},
            {"name": "CASA & Deposits", "icon": "bill", "desc": "Low-cost savings, salary, and current accounts across 8,800+ branches."},
            {"name": "Corporate & Wealth", "icon": "spark", "desc": "Working capital loans, treasury services, and HDB/HDFC AMC/Life subsidiaries."},
        ],
    },
    "ICICIBANK": {
        "visual_theme": "bank",
        "simple_summary": "India's second-largest private bank — known for industry-leading digital banking (iMobile), clean retail & SME lending, and strong insurance/AMC subsidiaries.",
        "how_it_earns": "Spread between retail/SME/corporate lending rates and low-cost CASA deposits, plus digital transaction and wealth fees.",
        "customers": ["Retail Households", "SMEs & Startups", "Large Enterprises"],
        "products": [
            {"name": "Retail & SME Lending", "icon": "bank", "desc": "Mortgages, business banking, vehicle loans, and credit cards."},
            {"name": "iMobile & InstaBIZ", "icon": "phone", "desc": "Top-rated retail and business mobile banking apps."},
            {"name": "Corporate & Treasury", "icon": "bill", "desc": "Trade finance, cash management, and working-capital credit."},
            {"name": "Financial Ecosystem", "icon": "spark", "desc": "Stakes in ICICI Prudential Life, ICICI Lombard, and ICICI Prudential AMC."},
        ],
    },
    "BAJFINANCE": {
        "visual_theme": "fintech",
        "simple_summary": "Bajaj Finance is India's largest consumer NBFC — it powers the 0%-EMI checkout at electronics stores alongside personal loans, SME credit, and housing finance.",
        "how_it_earns": "Borrows wholesale funds at low AAA rates and lends across consumer durables, SMEs, gold, and mortgages at healthy spreads + cross-sell fees.",
        "customers": ["90M+ Retail Borrowers", "Electronics/Retail Stores", "SMEs & Doctors"],
        "products": [
            {"name": "Consumer EMI Card", "icon": "pay", "desc": "Instant no-cost EMI financing across 1.5L+ electronics, furniture & retail stores."},
            {"name": "Personal & SME Loans", "icon": "bank", "desc": "Fast digital personal loans, professional loans, and small-business credit."},
            {"name": "Bajaj Housing Finance", "icon": "store", "desc": "Fast-growing home loan and loan-against-property subsidiary."},
            {"name": "Fixed Deposits & App", "icon": "phone", "desc": "AAA-rated retail FDs and super-app cross-selling insurance & mutual funds."},
        ],
    },
    "CDSL": {
        "visual_theme": "exchange",
        "simple_summary": "Central Depository Services is one of only two electronic vaults in India where your demat shares sit safely after you buy them on Zerodha, Groww, or Angel One.",
        "how_it_earns": "Collects annual issuer fees from listed companies, transaction fees when shares move, IPO/corporate-action fees, and e-KYC charges.",
        "customers": ["14 Cr+ Demat Investors", "Brokers (Zerodha/Groww)", "Listed Companies"],
        "products": [
            {"name": "Demat Custody Vault", "icon": "bank", "desc": "Holds electronic shares, mutual funds, and bonds for over 14 crore investor accounts."},
            {"name": "Transaction & Pledge Fees", "icon": "pay", "desc": "Earns a fee every time shares are sold, transferred, or pledged for margin."},
            {"name": "Issuer & IPO Services", "icon": "gov", "desc": "Annual fees from listed companies and allotment processing for new IPOs."},
            {"name": "CDSL Ventures (e-KYC)", "icon": "ai", "desc": "India's largest KYC registration agency (KRA) for onboarding new market investors."},
        ],
    },
    "BSE": {
        "visual_theme": "exchange",
        "simple_summary": "Asia's oldest stock exchange — operates equity & Sensex derivatives trading, India's largest mutual fund distribution platform (StAR MF), and SME listings.",
        "how_it_earns": "Charges transaction fees on Sensex/Bankex options and cash equity trades, StAR MF order fees, listing fees, and data feeds.",
        "customers": ["Traders & Institutions", "Mutual Fund Distributors", "Listed Companies"],
        "products": [
            {"name": "Sensex & Bankex F&O", "icon": "spark", "desc": "High-growth index derivatives contracts driving surging exchange volumes."},
            {"name": "BSE StAR MF", "icon": "pay", "desc": "India's largest online mutual fund order routing platform processing crores of SIPs."},
            {"name": "Cash Equity & SME", "icon": "bank", "desc": "Stock trading, IPO listings, and India's biggest SME listing platform."},
            {"name": "CDSL Stake & Data", "icon": "chip", "desc": "Strategic stake in CDSL plus real-time market data and clearing services."},
        ],
    },
    "DMART": {
        "visual_theme": "retail",
        "simple_summary": "Avenue Supermarts runs DMart — India's everyday-low-price supermarket chain where families buy groceries, snacks, home essentials, and budget apparel.",
        "how_it_earns": "Owns most of its store real estate (zero rent burden), pays suppliers super fast for deep bulk discounts, and passes savings on to drive huge store turnover.",
        "customers": ["Value-Conscious Families", "Monthly Grocery Shoppers"],
        "products": [
            {"name": "DMart Supermarkets", "icon": "store", "desc": "370+ large-format owned stores focused on everyday low prices."},
            {"name": "Foods & Groceries", "icon": "cart", "desc": "Staples, packaged foods, dairy, and FMCG products (~57% of sales)."},
            {"name": "General Merchandise", "icon": "bag", "desc": "Higher-margin kitchenware, plastics, bedsheets, and everyday apparel."},
            {"name": "DMart Ready", "icon": "phone", "desc": "Online grocery pickup points and home delivery in major metros."},
        ],
    },
    "POLYCAB": {
        "visual_theme": "infra",
        "simple_summary": "India's #1 wires and cables manufacturer — makes the electrical wires inside homes, factories, power grids, and solar parks, plus fans and switches.",
        "how_it_earns": "Sells copper/aluminium power cables and house wires through 4,000+ dealers nationwide and exports globally, plus fast-moving electrical goods (FMEG).",
        "customers": ["Real Estate & Builders", "Power Utilities & Factories", "Homeowners"],
        "products": [
            {"name": "Power & Control Cables", "icon": "energy", "desc": "Heavy-duty cables for infrastructure, solar farms, metros, and factories."},
            {"name": "House Wires", "icon": "gear", "desc": "Flame-retardant residential wiring with India's highest organized market share."},
            {"name": "Fans, Lights & Switches", "icon": "spark", "desc": "Consumer electrical appliances (FMEG) sold across retail hardware stores."},
            {"name": "EPC Turnkey Projects", "icon": "gov", "desc": "Power distribution and rural electrification infrastructure projects."},
        ],
    },
    "SUZLON": {
        "visual_theme": "energy",
        "simple_summary": "India's leading wind-turbine manufacturer — designs, installs, and maintains giant wind turbines that generate clean electricity for utilities and factories.",
        "how_it_earns": "Sells multi-megawatt wind turbine generators (WTGs) and earns sticky, high-margin annuity cash flow from 20-year Operations & Maintenance contracts.",
        "customers": ["Power Utilities", "Commercial & Industrial Renewables", "PSUs"],
        "products": [
            {"name": "S144 Wind Turbines", "icon": "energy", "desc": "Flagship 3 MW-series wind turbines engineered for low-wind Indian sites."},
            {"name": "20-Year O&M Services", "icon": "gear", "desc": "High-margin recurring maintenance across 15+ GW of installed wind turbines."},
            {"name": "Forge & Foundry", "icon": "chip", "desc": "In-house manufacturing of rotor blades, towers, and turbine castings."},
        ],
    },
    "TATAMOTORS": {
        "visual_theme": "auto",
        "simple_summary": "India's #1 commercial truck & electric car maker — owns Tata passenger cars/EVs (Nexon, Punch), Tata trucks/buses, and luxury British marque Jaguar Land Rover (JLR).",
        "how_it_earns": "Sells luxury SUVs globally via JLR (Range Rover, Defender), commercial trucks/buses, and domestic passenger SUVs & EVs.",
        "customers": ["Global Luxury SUV Buyers", "Indian Car & EV Buyers", "Logistics Fleets"],
        "products": [
            {"name": "Jaguar Land Rover", "icon": "auto", "desc": "Range Rover, Defender, and Discovery luxury SUVs sold globally."},
            {"name": "Tata Passenger & EVs", "icon": "energy", "desc": "Nexon.ev, Punch.ev, Curvv, and Harrier — India's electric car market leader."},
            {"name": "Commercial Trucks & Buses", "icon": "gear", "desc": "Heavy trucks, Ace mini-trucks, and electric city buses."},
        ],
    },
    "M&M": {
        "visual_theme": "auto",
        "simple_summary": "Mahindra & Mahindra is the world's largest tractor maker by volume and India's dominant SUV brand (Scorpio, XUV700, Thar), plus Tech Mahindra and Mahindra Finance.",
        "how_it_earns": "High-margin SUV and farm tractor sales across urban & rural India, backed by steady dividends from its IT and financial subsidiaries.",
        "customers": ["Indian SUV Enthusiasts", "Farmers", "Commercial Fleet Owners"],
        "products": [
            {"name": "Flagship SUVs", "icon": "auto", "desc": "Thar, Scorpio-N, XUV700, XUV 3XO, and new Born Electric SUVs."},
            {"name": "Farm Tractors", "icon": "gear", "desc": "Over 40% market share in Indian farm tractors (Mahindra & Swaraj brands)."},
            {"name": "Last-Mile & LCVs", "icon": "energy", "desc": "Bolero Pick-ups and electric 3-wheelers for urban & rural cargo."},
            {"name": "Group Ecosystem", "icon": "spark", "desc": "Large holdings in Tech Mahindra, Mahindra Finance, and Mahindra Lifespaces."},
        ],
    },
    "IRCTC": {
        "visual_theme": "consumer",
        "simple_summary": "The monopoly online train-ticketing, railway catering, and Rail Neer bottled-water arm of Indian Railways.",
        "how_it_earns": "Collects convenience fees on over 80% of all reserved Indian train tickets, catering contracts on trains, tourism packages, and Rail Neer water sales.",
        "customers": ["Rail Passengers", "Tourists", "Indian Railways"],
        "products": [
            {"name": "Online Train Ticketing", "icon": "phone", "desc": "High-margin monopoly e-ticketing portal booking 12L+ tickets daily."},
            {"name": "Railway Catering", "icon": "cart", "desc": "On-board meals, e-catering, and food plazas across trains and stations."},
            {"name": "Rail Neer Water", "icon": "store", "desc": "Packaged drinking water bottled exclusively for railway stations and trains."},
            {"name": "Rail Tourism", "icon": "spark", "desc": "Bharat Gaurav tourist trains, Maharaja Express, and hotel bookings."},
        ],
    },
    "BHARATWIRE": {
        "visual_theme": "infra",
        "simple_summary": "Bharat Wire Ropes manufactures heavy-duty steel wire ropes and slings used in cranes, ports, mines, elevators, oil rigs, and suspension bridges.",
        "how_it_earns": "Manufactures specialty steel wire ropes at its Maharashtra plants and sells to domestic infrastructure firms and global industrial buyers in 50+ countries.",
        "customers": ["Ports & Shipping", "Mining & Oil Rigs", "Construction & Cranes"],
        "products": [
            {"name": "General & Crane Wire Ropes", "icon": "gear", "desc": "High-tensile steel ropes for tower cranes, hoists, and industrial lifting."},
            {"name": "Marine & Offshore Ropes", "icon": "energy", "desc": "Corrosion-resistant ropes for ports, shipping vessels, and offshore rigs."},
            {"name": "Elevator & Mining Ropes", "icon": "chip", "desc": "Precision-engineered haulage ropes for deep mining and high-rise elevators."},
        ],
    },
    "ADFFOODS": {
        "visual_theme": "consumer",
        "simple_summary": "ADF Foods makes ready-to-eat ethnic Indian meals, pickles, chutneys, cooking pastes, and frozen snacks — mostly exported to Indian diaspora & mainstream supermarkets in the US, UK, and Europe.",
        "how_it_earns": "Sells branded packaged foods (Ashoka, Soul, Camel) across 55+ countries plus private-label food distribution for global grocery chains.",
        "customers": ["US / UK / EU Supermarkets", "Indian Diaspora", "Global Food Chains"],
        "products": [
            {"name": "Ashoka Ethnic Foods", "icon": "cart", "desc": "Flagship export brand of ready-to-eat curries, naans, pickles, and frozen snacks."},
            {"name": "Soul & Truly Indian", "icon": "bag", "desc": "Gourmet chutneys, olive-oil pickles, and natural Indian sauces for global aisles."},
            {"name": "Frozen & Agency Distribution", "icon": "store", "desc": "Global distribution network supplying ethnic & specialty foods to overseas retailers."},
        ],
    },
    "PPLPHARMA": {
        "visual_theme": "pharma",
        "simple_summary": "Piramal Pharma makes medicines three ways: it develops and manufactures drugs for other pharma companies (a CDMO), sells anaesthesia and other hospital medicines in over 100 countries, and owns everyday Indian brands like Little's and Lacto Calamine.",
        "how_it_earns": "Fees from drug companies that hire it to develop and make their medicines, sales of hospital generics to hospitals worldwide, and over-the-counter products sold through chemists in India.",
        "customers": ["Global Drug Companies", "Hospitals", "Indian Families"],
        "products": [
            {"name": "Contract Drug Making (CDMO)", "icon": "gear", "desc": "Piramal Pharma Solutions develops and manufactures APIs and formulations for other drug companies."},
            {"name": "Hospital Generics", "icon": "spark", "desc": "Piramal Critical Care: inhaled anaesthetics such as sevoflurane, plus pain and intensive-care injectables."},
            {"name": "Consumer Healthcare", "icon": "bag", "desc": "Over-the-counter brands sold at chemists: Little's, Lacto Calamine, Polycrol, Tetmosol and i-pill."},
        ],
    },
    "SUNPHARMA": {
        "visual_theme": "pharma",
        "simple_summary": "Sun Pharma is India's largest medicine maker. It sells branded medicines prescribed by Indian doctors, generics in the US, and a growing set of its own specialty medicines for skin and eye conditions.",
        "how_it_earns": "Sells branded generics through doctors and chemists in India, generics and specialty medicines in the US, and medicines across emerging markets.",
        "customers": ["Doctors & Chemists in India", "US Pharmacies & Wholesalers", "Emerging Markets"],
        "products": [
            {"name": "India Branded Medicines", "icon": "spark", "desc": "Prescription brands across heart, diabetes, stomach and brain-related conditions."},
            {"name": "US Generics", "icon": "store", "desc": "Lower-cost copies of off-patent medicines, sold to US wholesalers and pharmacy chains."},
            {"name": "Specialty Medicines", "icon": "ai", "desc": "Its own patented brands such as Ilumya for psoriasis and Cequa for dry eye."},
            {"name": "APIs", "icon": "gear", "desc": "Active ingredients made for its own medicines and for other drug makers."},
        ],
    },
    "CIPLA": {
        "visual_theme": "pharma",
        "simple_summary": "Cipla is best known for inhalers and breathing medicines. It sells branded medicines in India, generics in the US and medicines across South Africa and other emerging markets.",
        "how_it_earns": "Sells prescription and over-the-counter medicines through doctors and chemists in India, and generics to wholesalers and pharmacies abroad.",
        "customers": ["Doctors & Chemists in India", "US Pharmacies & Wholesalers", "South Africa & Emerging Markets"],
        "products": [
            {"name": "Inhalers & Respiratory", "icon": "spark", "desc": "Asthma and breathing medicines, including the Asthalin, Seroflo and Foracort inhalers."},
            {"name": "India Branded Medicines", "icon": "store", "desc": "Prescription brands for long-term and short-term illnesses, sold through chemists."},
            {"name": "US Generics", "icon": "gear", "desc": "Lower-cost copies of off-patent medicines, including hard-to-make inhaled and injectable ones."},
            {"name": "Consumer Health", "icon": "bag", "desc": "Over-the-counter brands such as Nicotex, Cofsils and Omnigel."},
        ],
    },
    "DRREDDY": {
        "visual_theme": "pharma",
        "simple_summary": "Dr. Reddy's makes affordable copies of off-patent medicines and sells them in the US, India, Russia and other countries. It also makes the active ingredients that go into them.",
        "how_it_earns": "Sells generics to US wholesalers and pharmacies, branded generics through doctors in India and emerging markets, and APIs to other drug makers.",
        "customers": ["US Pharmacies & Wholesalers", "Doctors & Chemists in India", "Other Drug Makers"],
        "products": [
            {"name": "US Generics", "icon": "store", "desc": "Lower-cost copies of medicines whose patents have ended, its largest business."},
            {"name": "India & Emerging Markets", "icon": "spark", "desc": "Branded generics such as Omez and Nise, sold through doctors and chemists."},
            {"name": "APIs", "icon": "gear", "desc": "Active ingredients sold to drug makers around the world."},
            {"name": "Biosimilars", "icon": "ai", "desc": "Near-copies of complex biologic medicines, mainly for cancer care."},
        ],
    },
    "DIVISLAB": {
        "visual_theme": "pharma",
        "simple_summary": "Divi's Laboratories does not sell tablets. It makes the active ingredients inside them, in very large quantities, and supplies drug companies around the world.",
        "how_it_earns": "Sells APIs for off-patent medicines in bulk, and makes ingredients to order for large global drug companies under long contracts.",
        "customers": ["Global Drug Companies", "Generic Medicine Makers", "Food & Feed Companies"],
        "products": [
            {"name": "Generic APIs", "icon": "gear", "desc": "Bulk active ingredients such as naproxen, dextromethorphan and gabapentin."},
            {"name": "Custom Synthesis", "icon": "ai", "desc": "Ingredients made to order for big drug companies' own patented medicines."},
            {"name": "Nutraceuticals", "icon": "spark", "desc": "Carotenoids such as beta-carotene, used in food, supplements and animal feed."},
        ],
    },
}


# Sector/industry -> visual theme + fallback revenue model + customers
_THEME_RULES = [
    ("fintech",     r"fintech|payment|gateway|broker|wealth|asset manage|\bamc\b|\bnbfc\b|credit"),
    ("exchange",    r"exchange|depository|clearing|market infrastructure|capital market"),
    ("bank",        r"\bbank\b|banking|microfinance|housing finance|lending|financial"),
    ("defence",     r"defen[cs]e|aerospace|missile|shipbuild|ammunition"),
    ("electronics", r"electronic|semiconductor|\bems\b|circuit|\bpcb\b|telecom equipment|cable"),
    ("it",          r"software|information technology|\bit\s+(?:services|solutions|consulting|enabled|infrastructure)\b|consulting|internet|\bsaas\b|cloud|\btech\b"),
    ("retail",      r"retail|apparel|fashion|jewel|footwear|supermarket|department store|e-commerce"),
    ("auto",        r"\bauto\b|automotive|auto parts|vehicle|\bcars?\b|tractor|tyre|tire|two.?wheeler|mobility"),
    ("pharma",      r"pharma|healthcare|health care|hospital|diagnostic|biotech|medical|\bdrug"),
    ("energy",      r"power|energy|solar|wind|renewable|\boil\b|\bgas\b|refin|petro|utility|electric"),
    ("infra",       r"infra|construct|cement|steel|metal|wire rope|\bpipes?\b|engineering|capital goods|machinery|industrial|chemical"),
    ("consumer",    r"fmcg|food|beverage|hotel|tourism|travel|restaurant|media|entertainment|consumer"),
]

_THEME_DEFAULTS = {
    "fintech":     ("Earns transaction fees, platform take-rates, or lending spreads on digital financial services.", ["Merchants & Consumers", "Enterprises", "Financial Institutions"]),
    "exchange":    ("Collects recurring transaction, custody, listing, and data fees as market activity grows.", ["Retail & Institutional Investors", "Brokers", "Listed Companies"]),
    "bank":        ("Collects customer deposits and lends them out for interest spread (Net Interest Margin) plus banking fees.", ["Retail Households", "SMEs", "Corporates"]),
    "defence":     ("Executes multi-year government defence manufacturing contracts and recurring maintenance/overhaul orders.", ["Armed Forces", "Defence PSUs", "Global Exports"]),
    "electronics": ("Manufactures and assembles electronic components, circuit boards, or devices under volume contracts.", ["OEM Brands", "Industrial & Auto", "Exports"]),
    "it":          ("Bills global and Indian enterprises for software development, cloud modernization, and managed IT contracts.", ["Global Enterprises", "BFSI & Retail Clients", "Tech Firms"]),
    "retail":      ("Sells branded consumer products directly through physical stores and online channels at retail markups.", ["Indian Shoppers", "Urban Households", "Online Buyers"]),
    "auto":        ("Designs and manufactures vehicles or auto components sold through dealer networks and OEM supply contracts.", ["Vehicle Buyers", "Auto OEMs", "Fleet Operators"]),
    "pharma":      ("Manufactures medicines, APIs, or runs hospitals/diagnostics serving domestic patients and export markets.", ["Patients & Hospitals", "Pharmacies", "Global Export Markets"]),
    "energy":      ("Generates, refines, or distributes power, fuels, or renewable energy equipment under long-term tariffs or sales.", ["Utilities & Grids", "Industrial Buyers", "Consumers"]),
    "infra":       ("Manufactures industrial equipment, materials, or executes EPC infrastructure projects backed by order books.", ["Infrastructure & Govt", "Factories & Builders", "Exports"]),
    "consumer":    ("Sells everyday branded goods, food, hospitality, or consumer services driven by repeat customer demand.", ["Everyday Consumers", "Retail Channels", "Exports"]),
}


def _detect_theme(sector, industry, desc):
    # Prioritize structured sector/industry classification over free-text description
    meta = f"{sector or ''} {industry or ''}".lower()
    if meta.strip():
        for theme, pat in _THEME_RULES:
            if re.search(pat, meta):
                return theme
    hay = f"{meta} {(desc or '')[:300]}".lower()
    for theme, pat in _THEME_RULES:
        if re.search(pat, hay):
            return theme
    return "infra"


def _simple_sentences(desc, name, sector, industry):
    """Strip legal boilerplate ('was incorporated in...', 'headquartered in...')
    and return the clearest 1-2 sentences explaining what the company actually does."""
    if not desc:
        ind = industry or sector or "listed Indian"
        return f"{name or 'This company'} operates in the {ind} space in India."
    raw = re.sub(r"\s+", " ", str(desc)).strip()
    sents = re.split(r"(?<=[.!?])\s+", raw)
    keep = []
    for s in sents:
        low = s.lower()
        if any(skip in low for skip in ("was incorporated", "was founded in", "formerly known as",
                                        "headquartered in", "based in ", "subsidiary of ")):
            continue
        if len(s) >= 24:
            keep.append(s)
        if len(keep) == 2:
            break
    if not keep:
        keep = sents[:2]
    out = " ".join(keep).strip()
    return out[:340].rsplit(" ", 1)[0] + "…" if len(out) > 345 else out


_THEME_FALLBACK_PRODUCTS = {
    "fintech":     [("Digital Payments & Platforms", "pay", "Online payments, transaction processing, or financial software."), ("Merchant & Lending Services", "bill", "Fee-based fintech tools and credit distribution for businesses.")],
    "exchange":    [("Market Infrastructure", "bank", "Trading, settlement, or custody platforms for capital markets."), ("Data & Listing Services", "ai", "Recurring fees from issuers, brokers, and market data feeds.")],
    "bank":        [("Retail & SME Lending", "bank", "Home, personal, vehicle, and small-business credit products."), ("Deposits & Fee Services", "pay", "Savings/current accounts, cards, payments, and treasury income.")],
    "defence":     [("Defence Systems & Equipment", "radar", "Specialized platforms, electronics, or hardware for armed forces."), ("Lifecycle Support & MRO", "gear", "Long-term maintenance, upgrades, and spares contracts.")],
    "electronics": [("Electronic Assemblies & PCBs", "chip", "Contract electronics manufacturing and precision components."), ("OEM & Industrial Modules", "gear", "Sub-systems built for consumer, auto, and telecom brands.")],
    "it":          [("Enterprise Software & Cloud", "ai", "Application development, cloud migration, and digital engineering."), ("Managed IT & Consulting", "gear", "Long-term technology outsourcing and support contracts.")],
    "retail":      [("Branded Store Network", "store", "Direct-to-consumer retail outlets across Indian cities."), ("Omnichannel & Private Labels", "bag", "In-house merchandise sold across stores and online apps.")],
    "auto":        [("Vehicles & Mobility", "auto", "Passenger, commercial, or two-wheeler platforms and parts."), ("Aftermarket & Spares", "gear", "High-margin replacement components and dealer servicing.")],
    "pharma":      [("Medicines & Formulations", "spark", "Branded generics, specialty therapies, or healthcare delivery."), ("APIs & Export Markets", "gear", "Active ingredients and regulated-market medical supply.")],
    "energy":      [("Power & Fuel Generation", "energy", "Electricity generation, renewables, or refining capacity."), ("Grid & Industrial Supply", "gear", "Long-term power purchase agreements and fuel distribution.")],
    "infra":       [("Industrial Products & Materials", "gear", "Core engineering goods, metals, chemicals, or building materials."), ("Projects & Order Book", "gov", "EPC execution and long-cycle industrial supply contracts.")],
    "consumer":    [("Branded Consumer Offerings", "cart", "Everyday packaged goods, food, hospitality, or lifestyle brands."), ("Distribution Reach", "store", "Repeat household demand across urban and rural retail channels.")],
}


# "operates as a pharmaceutical company in the United States, Europe, Japan,
# India, and internationally" lists where a company sells, not what. Read as
# products, those became cards named Europe, Japan and Internationally.
_PLACE = re.compile(
    r"\b(?:united states|u\.?s\.?a?|america|europe|japan|china|asia|africa|australia|canada|germany|france|"
    r"united kingdom|u\.?k\.?|russia|brazil|mexico|middle east|latin america|singapore|korea|"
    r"international(?:ly)?|overseas|abroad|rest of the world|other countries|emerging markets)\b"
)
# A phrase that names nothing: "a pharmaceutical company", "its subsidiaries".
_VAGUE = re.compile(
    r"^(?:as\s+)?(?:a|an|the)?\s*(?:[a-z-]+\s+){0,3}(?:company|business|group|subsidiar(?:y|ies)|firm|enterprise|"
    r"operations?|activities|services provider|solutions provider)$|^(?:through|together with|along with)\b"
)


def _extract_products(desc, industry, theme):
    """Pull up to 4 clean product/service chips from a provider summary so even
    non-curated small caps show structured offerings instead of a raw text wall."""
    icon_by_theme = {
        "fintech": "pay", "exchange": "bank", "bank": "bank", "defence": "radar",
        "electronics": "chip", "it": "ai", "retail": "store", "auto": "auto",
        "pharma": "spark", "energy": "energy", "infra": "gear", "consumer": "cart",
    }
    ico = icon_by_theme.get(theme, "gear")
    if not desc:
        if industry:
            fb = _THEME_FALLBACK_PRODUCTS.get(theme, _THEME_FALLBACK_PRODUCTS["infra"])
            return [
                {"name": industry, "icon": ico, "desc": "Primary operating line classified on the exchange."},
                {"name": fb[0][0], "icon": fb[0][1], "desc": fb[0][2]},
            ]
        return [{"name": n, "icon": ic, "desc": d} for n, ic, d in _THEME_FALLBACK_PRODUCTS.get(theme, _THEME_FALLBACK_PRODUCTS["infra"])]

    raw = re.sub(r"\s+", " ", str(desc)).strip()
    # Look for "offers/provides/manufactures (and sells/markets/...) X, Y, and Z."
    m = re.search(
        r"\b(?:offers|provides|manufactures|produces|operates|sells|develops|designs|delivers|supplies)"
        r"(?:,\s*(?:manufactures|produces|develops|designs|sells|markets|distributes|supplies))*"
        r"(?:,?\s+and\s+(?:sells|markets|distributes|supplies|exports|services|maintains|installs|delivers|manufactures|produces))?"
        r"\s+([^.;]{15,240})",
        raw, re.I,
    )
    items = []
    if m:
        chunk = re.sub(r"\b(?:a range of|various|wide range of|portfolio of|including|such as)\b", "", m.group(1), flags=re.I)
        parts = re.split(r",|\band\b|;", chunk)
        seen = set()
        for p in parts:
            t = re.sub(r"\s+(?:across|throughout|worldwide|globally|in\s+india|for\s+domestic|for\s+various)\b.*$", "", p, flags=re.I)
            t = re.sub(r"^(?:the|a|an|its|their|of|in|for|to|sells|markets|distributes|supplies|exports)\s+", "", t.strip(" .,-–—"), flags=re.I).strip()
            if not (4 <= len(t) <= 46):
                continue
            key = t.lower()
            if key in seen or any(w in key for w in ("india", "worldwide", "globally", "segments", "limited", "company", "export markets", "domestic")):
                continue
            if _PLACE.search(key) or _VAGUE.search(key):
                continue
            seen.add(key)
            label = t[0].upper() + t[1:]
            items.append({"name": label, "icon": ico, "desc": f"Core offering in {industry or 'its operating segment'}."})
            if len(items) == 4:
                break

    # Also catch explicit "operates through X, Y, and Z segments"
    if len(items) < 2:
        m2 = re.search(r"operates\s+(?:through|in)\s+(?:the\s+)?([^.;]{10,200})\s+segments?", raw, re.I)
        if m2:
            # "A, B and C, and D": the commas separate. A lone "and" only does
            # where there are no commas, or "Contract Development and
            # Manufacturing" is cut into two divisions.
            seg = m2.group(1)
            for p in (re.split(r",\s*(?:and\s+)?", seg) if "," in seg else re.split(r"\band\b", seg)):
                t = re.sub(r"^and\s+", "", p.strip(" .,-"))
                if 3 <= len(t) <= 60:
                    items.append({"name": t[0].upper() + t[1:], "icon": ico, "desc": "One of the divisions the company reports."})
                if len(items) == 4:
                    break

    if len(items) < 2:
        # One lone phrase is rarely a product list. The industry's usual
        # lines say more than a single card, or than a card named after the
        # industry itself.
        fb = _THEME_FALLBACK_PRODUCTS.get(theme, _THEME_FALLBACK_PRODUCTS["infra"])
        items = [{"name": n, "icon": ic, "desc": d} for n, ic, d in fb]
    return items[:4]


_ALIASES = {
    "CCAVENUE": "INFIBEAM",
    "AVENUESAI": "INFIBEAM",
    "INFOBEAM": "INFIBEAM",
}


def build_story(symbol, name=None, sector=None, industry=None, description=None):
    """Build the plain-English business & product story for any NSE/US stock."""
    sym = _clean_sym(symbol)
    hit = CURATED.get(_ALIASES.get(sym, sym))
    if hit:
        return {
            "curated": True,
            "visual_theme": hit["visual_theme"],
            "simple_summary": hit["simple_summary"],
            "how_it_earns": hit["how_it_earns"],
            "customers": list(hit["customers"]),
            "products": [dict(p) for p in hit["products"]],
        }

    theme = _detect_theme(sector, industry, description)
    earns, custs = _THEME_DEFAULTS.get(theme, _THEME_DEFAULTS["infra"])
    return {
        "curated": False,
        "visual_theme": theme,
        "simple_summary": _simple_sentences(description, name or sym, sector, industry),
        "how_it_earns": earns,
        "customers": list(custs),
        "products": _extract_products(description, industry or sector, theme),
    }
