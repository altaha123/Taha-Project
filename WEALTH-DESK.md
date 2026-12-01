# Wealth desk — for portfolio managers

`wealth.html`. Somebody who looks after other people's money signs in with
their usual Altaha email, sets up a desk once, and from then on that account
is a wealth manager's. Every client's portfolio is live. The price each stock
was **recommended** at sits beside the price the client **bought** at. Where
the arrangement is a share of the profits, the commission is worked out step
by step, settled and tracked until it is paid.

It replaces the spreadsheet most managers keep: one tab per client, a column
for the recommended price, another for the buying price, and a formula for the
fee that is never quite right after a bad quarter.

Code: `backend/wealth.py` (every rule, all the arithmetic, every statement),
`backend/wealth_insights.py` (health, risk, tax, goals, the brief: pure, from
the same ledger and quotes), `backend/wealth_share.py` (who else may open a
desk, moving it to another email, the backup file, the activity trail),
`backend/wealth_news.py` (news and filings on the stocks held, and their
briefs), `backend/wealth_routes.py` (HTTP only), `frontend/wealth.html`,
`frontend/wealth.js` (the book), `frontend/wealth-plus.js` (everything on top
of it), `frontend/wealth.css`, `frontend/wealth-plus.css`. Tests:
`backend/tests/test_wealth.py`, `test_wealth_insights.py`,
`test_wealth_share.py`, `test_wealth_news.py`,
`frontend/tests/wealth-browser.cjs`, `wealth-plus-browser.cjs`, fixtures from
`backend/tests/make_wealth_fixture.py`.

## What it looks like from outside

**Signed out:** what the desk does, a sign-in that comes back here
(`signin.html?next=wealth.html`), and **a sample desk** (`wealth.html?demo=1`).
The sample has five invented clients built around today's prices, so every
screen can be tried with no account. Nothing on it is saved.

**First time signed in:** two steps. *About you* asks for a name, a firm and a
registration (PMS `INP…`, RIA `INA…`, RA `INH…`, AMFI `ARN-…`, or none).
*How you charge* sets the default terms, with a live line: "on a client's
₹10,00,000 that makes 15% in a year, you earn ₹X". Then the first client.

**The desk**, seven tabs:

| Tab | What it answers |
|---|---|
| **Overview** | The book's value and today's move, a thirty-session chart, profit since the start, commission accrued, collected this financial year; a list of what needs attention (fees overdue, invoices unpaid, calls at target or stop, clients below the high-water mark, one stock over 30% of a client, idle cash, holdings with no price); the largest clients; what the book holds across clients, and by sector |
| **Clients** | Every client as a card: value, return, today, a sparkline, commission accrued or the gap to the high-water mark. Search, filter by status, sort |
| **A client** | Value, profit, return, XIRR, today; holdings with **recommended / bought at / edge / price / P&L / weight / stop→target**; the ledger; the fee with its working and a what-if; their profile and terms; a printable statement |
| **Recommendations** | Each call: stock, price, target, stop, horizon, why; where the price sits between stop and target; which clients were booked on it, their average fill against the call; a scorecard |
| **News** | The week's exchange filings and press on every stock the book holds, grouped by stock, with the clients who hold it and how much is in it; a short brief of each filing; filter by filings or press, or by client |
| **Commission** | Accrued now, billed and awaiting payment, collected this year; twelve months billed vs received; what the book would accrue if every price moved ±5–20%; each client's current period; every invoice, marked paid in one click |
| **Insights** | *Health and risk:* the book's score out of 100 and its six parts, volatility, deepest fall, worst and best day, and each client's measured risk beside their profile. *Growth and revenue:* money put in against what it earned, new money month by month, what made and cost money, the revenue run-rate and who it depends on. *Stock X-ray:* every stock added up across clients, as a heat map and a table. *Tax centre:* the year's gains, the estimate, and what can still be done |
| **Desk** | Profile and default terms, privacy, hand-set prices, CSV exports (holdings, ledger, fees, capital gains), sharing, moving and backing up, the activity trail, and closing the desk |

A client's page has six tabs of its own: **Holdings, Health, Tax, Ledger, Fees,
Profile**. Under the overview's hero sit **four tiles** (today's move and what
did it, profit booked this year, commission to bill, the book's health), each
a door to where its number came from; then **what is coming up** in the next
sixty days (period ends, lots turning long-term, goals falling due, the
financial year end), and a **heat map** of every stock sized by what is in
it. The new screens are charts first: a ring and a six-point web for health,
a half-dial for risk, one bar pulling right for what made money and left for
what cost it. The working behind each is folded under *How this is worked
out*, one tap away, not on the page. **Ctrl or ⌘ + K** searches clients, stocks and actions from
anywhere on the desk. The Clients tab can be cards or a table.

**Recommend once, book many.** A call is made once. *Book for clients* lists
every client: tick who acted, give an amount in rupees (the shares are worked
out) or a quantity, and change the fill price per client if theirs differed.
Every fill is checked before any is written, so a call is booked for all of
them or for none. Each trade keeps the recommended price beside the fill.
Typing a stock into the trade form picks up the open call on it by itself.

**Send a call to clients on WhatsApp.** Making a call opens the message to
send, composed from the call: buy or sell, the stock, the price, the target
and stop with how far each is from the price, the horizon, the manager's name
and firm, the registration number, and the standard market-risk line. The
*why* stays out unless it is ticked in, because the call form says a client
sees the price and not the reason. The message can be edited before it goes.
*Copy message* copies what is in the box; *Open WhatsApp* hands it to
WhatsApp to pick contacts, a group or a broadcast list; and every client
with a phone number gets their own *Send*, which opens their chat with "Hi
Ayesha," at the top (a ten-digit number is taken as an Indian mobile). A
sell, or a closed call, lists the clients who hold the stock first. *Next:
book for clients* goes on to booking. Any call can be sent again from its
card. Nothing is sent by this site: WhatsApp sends it, from the manager's own
account.

**News and filings on the stocks held.** The overview has *On your stocks
this week*: how many of the book's stocks were in the news, and the top four
with the latest filing or story on each. The **News** tab has all of them,
one card per stock: the clients who hold it, how much of the book is in it,
today's move, then each filing as a bold title and one plain line (its
category, when, a link to the PDF) and each press story (its publication, a
link). Three show per stock; the rest are behind "more". The exchange's own
wording is folded under *What the exchange says*. Two filings about one
event (the order letter, then the press release about the same order) are
listed once, with the second under the first: same category within three
days, and the same title or a large figure in common (years do not count). A client's Holdings tab has the
same for their stocks only. Stocks with a results, order, deal or regulatory
filing come first, then by how recent the news is and how much of the book is
in the stock. The tab's badge counts those.

*What is shown.* Filings come from the exchange feed `announcements.py`
already keeps (BSE, NSE as the fallback) and press from the RSS cache
`news_feed.py` keeps: the same two the Portfolio page joins, read from
memory, so the page costs no fetch. Shown: results, orders, M&A, buybacks,
fundraises, ratings, management changes, pledges, dividends, capex, bonuses,
regulatory action, and board-meeting notices (that is how a results date is
announced). Not shown: trading-window closures, compliance certificates,
anything the rules cannot place, and anything older than seven days. The
categories are keyword rules on the exchange's headline and the page says
they can be wrong. A colour says what kind of event a filing is, never which
way it cuts.

*Live.* While a news box is on screen and the browser tab is being looked
at, the page asks again every minute, and straight away on coming back to
the tab. Asking keeps the filing feed at most 90 seconds old and the press
at most three minutes (`WEALTH_NEWS_POLL_SECONDS`,
`WEALTH_NEWS_PRESS_SECONDS`), refreshed behind the answer. Anything that was
not there when this browser last looked is marked **New** (the ids seen are
kept in the browser), and a filing that lands while the page is open is
announced. A "Live · updated just now" mark says when it last asked.

*The brief.* With `ANTHROPIC_API_KEY` set, Claude reads each filing shown
(the text `filings_text.py` extracts from its PDF; the first 24,000
characters of a long one) and writes a title of at most seven words ("Won a
Rs 2,691 crore order") and one sentence of at most twenty, in everyday words
for somebody who does not follow markets: money in rupees and crore, rounded,
at most two numbers, and no procedure (auditors' reviews, regulation
numbers, standalone or consolidated). `BRIEF_STYLE` versions that
instruction; a brief written to an older one stays on show until it has been
written again. The filing reaches the model as data
inside `<filing>` tags, and the brief is told to give no view on the share.
Each filing is read once and its brief kept on disk
(`wealth_news_briefs.json`), since a filed document never changes. Reading
happens on a background thread: twelve filings a pass and sixty an hour at
most (`WEALTH_NEWS_MAX_PER_RUN`, `WEALTH_NEWS_HOURLY`), so a page load never
waits on a model and a large book cannot run up a bill. The page asks again
while briefs are being written. A scanned filing with no text, a refusal, or
no key leaves the exchange's own headline, and the page says which it is
showing. Press headlines are never rewritten. `WEALTH_NEWS_MODEL` (default
`claude-opus-5-5`, with the server-side refusal fallback) and
`WEALTH_NEWS_EFFORT` (default `low`) can be changed.

*Coverage.* The filing feed reads the last three days on each poll and keeps
what it has read in memory, up to 1,200 filings across every company. So
seven days is the most this shows, and after a restart it starts again from
three. A quiet small company may have nothing in it. Press matching covers the companies in `news_feed.py`'s alias table, the
larger ones. An empty week says it is empty, and says so differently while
the feed is still loading after the server wakes.

**Upload a holdings statement.** *Upload statement* on a client takes the
file their broker gives (Groww, Zerodha, Upstox, Angel One, Dhan, ICICI
Direct), as `.xlsx` or CSV, or rows pasted from a spreadsheet. The page
finds the table under the account lines, reads the statement's own date
("as on 04-11-2026"), and matches each stock. It matches by **ISIN** first,
which is exact, using NSE's own equity list. Failing that it matches by
ticker, then by company name, including names the statement cuts short
("TATA CONSULTANCY SERV LT", "TAMILNADU PETROPRODUCTS L"). Then it shows
**every change before anything is saved**, holding by holding:

| The statement shows | The desk does |
|---|---|
| a stock not held here | **buys** it at the statement's average price |
| more shares | buys the difference at the price that makes the two averages agree |
| fewer shares | sells the difference at the statement's closing price |
| the same shares at a different average | corrects the buying price |
| nothing for a stock held here | sells it at today's price; asks for one if there is none |
| the same shares at the same price | nothing |

Any row can be unticked. "Add every row as a new purchase" skips the
comparison, which suits a client's first statement. New purchases are dated
the statement's date, or the client's start date the first time; sales are
dated the statement's date. A stock that matches no NSE symbol (a BSE-only
share, say) can be given any short name. It is then added and **priced by
hand** at the statement's closing price, so it is valued rather than left
at cost. A statement whose account name is not this client's ("This
statement is for Priya Raman, and this is Ayesha Kapoor's portfolio") is
flagged before anything is saved.

*Add client* can start from a statement as well. Choosing the file fills in
the client's name and start date, and the review opens once the client is
created.

**The file never leaves the browser** (`frontend/statement-import.js`). A
statement's first lines carry the client's name and client code, and none of
that is needed to update a portfolio. The page reads the file itself (an
`.xlsx` is a zip of XML, which modern browsers can unzip without a library)
and sends each holding's stock, quantity and prices, plus the ISINs to look
up. ISINs identify a security, not a person. The browser test checks that
no request carries the client's name or code from the statement.

**Edit anything.** Every price in a client's holdings is a button.
*Recommended* and *Bought at* open the holding's editor, and so does the ⋯
menu:
- **Set the average:** type the broker's average buying price, or the
  recommended price, and every purchase the holding is made of is corrected
  by one factor, so their proportions stay as recorded. A bonus or split
  since is accounted for, so the recommended price is typed in today's terms.
- **Each purchase:** the date, quantity, buying price and recommended price
  of every purchase, each editable, with which ones are still held.

Every ledger entry has an edit button too. Every edit is checked the way a
new entry is: the whole ledger is replayed with the change first. A
correction that would leave a later sale selling shares that were never
there is refused with the reason, and nothing is written. An edit to a
period already settled says so; the settled amount stays as billed.

**Privacy.** The eye in the desk bar blurs every amount and name, for
screen-sharing in a client meeting. Hover over a figure to read it. It is
remembered on that browser.

**A client's own view.** Switch on *Show the client* and give their email.
When they sign in with that address they see their own portfolio, read-only:
holdings, ledger, fees and the working behind them, and a statement to print.
They never see the manager's notes, a note on any trade, or anybody else's
portfolio. The Me menu says "Your portfolio manager" for them and "Your
wealth desk" for a manager.

## Commission on booked profit, and telling the client

A desk that collects its share when profit is **booked**, not while it is on
paper, says so once. The Commission tab opens with *Commission is charged
on:* **Booked profit** · *All profit, booked and on paper*. Choosing one asks
first, then changes that one term for the desk's default and for every
client (`POST /wealth/terms/apply`); each client's share, hurdle and billing
period stay as they were, and invoices already raised are untouched. On
booked profit a gain earns nothing until it is sold.

Under it, the path the money takes, in three figures and one bar:
**Earned, not yet billed → Billed, awaiting payment → Received**. *Bill it*
lists every client who has earned something, each a tap from an invoice
(the settlement described below; the words on the page are "bill" and
"invoice").

**Profit booked.** Every sale is a card: the stock, the client, the profit
and its percentage, what was sold and at what price against what it had
cost, how long it was held, and the profit cut in two: the manager's share
and what the client keeps. A card says whether its share is *to bill* or
already *billed*. The share shown for a sale is share % × its profit after
that sale's charges, and nothing for a loss. With no hurdle and no fixed fee
that is exactly the sale's part of the bill, and a test checks the cards
add up to the bill. With either, the bill is worked out across the period,
so the card says "before the hurdle" and the fee is left out of the message
unless ticked.

**Congratulate the client.** Recording a sale at a profit opens the
congratulation by itself; any earlier sale has *Congratulate* on its card.
It shows the profit, composes a WhatsApp message from that sale ("🎉
Congratulations, Ayesha! We booked a profit in HAL…": shares and price
sold, the price bought at, how long held, the profit, the fee and what they
keep, what has been booked for them this year, and the manager's name and
registration), and offers three ways out: **Send on WhatsApp** (their own
chat when a phone number is on file), **Share as a picture** (the same
congratulation drawn as an image, handed to the phone's share sheet or
saved), and **Copy message**. The message can be edited first, and *Bill
commission* is one button away. Nothing is sent by this site.

A client looking at their own portfolio sees their booked profits and the
fee on each, without the buttons.

## Share, move, back up

The **Share** button in the desk bar opens one window with three tabs. Nothing
in it deletes a client, a trade or a settlement.

**People.** The owner gives another email access to the *whole* desk. They
sign in on Altaha with that email and the desk is there, in a switcher beside
the desk's name if they run one of their own.

| | Reads everything | Clients, trades, calls, settlements | Shares, moves, backs up, restores into, renames or closes the desk |
|---|---|---|---|
| **Viewer** | yes | no | no |
| **Partner** | yes | yes | no |
| **Owner** | yes | yes | yes |

Up to twelve people. A role is changed or taken away in the same list, and it
is gone at their next request. A member can leave a desk themselves. A Gmail
address is one inbox however it is typed (`a.b+work@gmail.com` reaches
`ab@gmail.com`), the same rule sign-in uses. This is not the same thing as
*Show the client*, which shows one client their own portfolio and nothing
else.

**Move to another email.** For changing the email one signs in with, or
passing the book on. It is an **offer**, not a push:

1. The owner types the other email twice, says what this account would like
   to keep afterwards (nothing, a viewer's seat or a partner's), and types
   `MOVE`.
2. Nothing has changed. The desk stays where it is, and the offer can be
   withdrawn. The window gives a message to send them by email or WhatsApp.
3. The person who signs in with that email sees the offer at the top of their
   wealth desk page (whose desk, how many clients, entries, calls and
   settlements) and accepts or declines.
4. On acceptance every row of the book is **re-keyed** to their account in
   one transaction: clients, ledger entries, calls, settlements, hand-set
   prices and the activity trail. Nothing is copied and nothing of the book is
   deleted; a trade still points at the call it was booked on. A test counts
   the rows before and after. The offer is claimed first, inside that
   transaction, so one withdrawn a moment earlier moves nothing.

So a mistyped address moves nothing, and nobody can be handed a book they did
not ask for. Only the address it was offered to can accept; to anybody else
the offer does not exist.

*Who can open the desk afterwards is the new owner's decision, and nobody
else's.* The people the old owner had let in do **not** come across: a seat
on a desk is its owner's word, and the owner has changed. The offer says how
many there were. The seat the old owner asked to keep is a box the new owner
ticks: ticked to begin with on a plain move, unticked when the desk is
joining one that already has clients. Without this, somebody could offer a
one-client desk to a manager with a real book, and the manager, by accepting,
would let the sender and whoever the sender had chosen into clients that
were never theirs.

*Where the receiving account already runs a desk,* accepting must say so
(`merge`), and the two become one: the incoming clients join the desk, a
client code already in use gets a suffix (`AK-01` → `AK-01-2`), a hand-set
price the receiving desk already has stands, and the incoming desk's profile
(name, firm, registration, default terms) is kept on the record of the move.
Each client carries their own fee terms, so no bill changes.

**Backup file.** *Download backup* is the whole desk as one JSON document
(`altaha-wealth-desk`, version 1): the profile, every client with their
ledger and settlements, every call, every hand-set price. *Restore* takes
such a file and **adds** what is in it: every client arrives as a new client
with their whole ledger, and trades are re-linked to the restored calls.
What is already on the desk is never changed. On an account with no desk the
file sets the desk up too, which is the other way to carry a desk across
accounts (the setup screen offers it). The file is read whole and checked
before anything is written, and it is held to what the desk itself would
accept: each client's ledger is replayed, so a sale of shares never bought
is refused as it would be if typed in; a settlement must have ended, end
after it starts and bill an amount that is an amount. A file that is not a
backup, or has one bad row, writes nothing and leaves no empty desk behind. It holds clients' names and trades, so only the owner can
take it.

**The activity trail.** Once two people can change a book, "who did that?"
needs an answer. Every write through the routes is noted with who, what and
when ("partner@… · Added to the ledger · Ayesha Kapoor: bought 40 TCS"), and
listed on the Desk tab, to everybody with access. The last 5,000 are kept.

## Insights

Everything here is worked out from the ledger and the quotes the book already
has (`wealth_insights.py`). Nothing is typed in and nothing is stored.

### Health, out of 100

One score for a portfolio, and one for the book, from six parts a manager
would check by hand. Each part goes to the page with its number and a
sentence, the way every score on this site does.

| Part | Out of | Full marks | None |
|---|---|---|---|
| Spread: the *effective* number of holdings, 1 / Σw² | 25 | 10 or more | 1 |
| Largest holding, as a share of the portfolio | 20 | 15% or less | 40% |
| Quality held: the value-weighted Altaha Score | 20 | the score itself, /100 | |
| Sector tilt: the largest sector | 15 | 30% or less | 60% |
| Money at work: cash | 10 | 10% or less | 35% |
| Recent fall: the deepest fall of today's holdings | 10 | 4% or less | 18% |

80 and up is *Strong*, 65 *Good*, 50 *Fair*, below that *Needs work*. It is a
prompt to look, not advice, and the page says so.

### Risk, and risk beside the profile

Volatility (annualised), the deepest fall from a peak, and the best and worst
sessions are measured on **today's holdings walked back** over the sessions
the quotes carry, about thirty. So a deposit or a trade inside the window is
not mistaken for a return. A hand-priced holding stands still.

Each client has a risk profile. Their portfolio is read as *low* (yearly
swings under 12%), *medium* (under 20%) or *high*, lifted a notch when one
stock is over 35% of it. A portfolio carrying more risk than the profile asks
for is flagged in *Needs your attention* and on the Insights tab's badge.
Thirty sessions is a short ruler, and the page says that too. A client
looking at their own portfolio sees neither the health score nor this
reading: both are the manager's working.

### Tax

India's capital gains on listed shares, lot by lot (FIFO, the same lots the
holdings are made of), at the rates in force from 23 July 2024:

- held twelve months or less: **short-term, 20%**;
- held longer: **long-term, 12.5%** on gains above **₹1,25,000** a financial
  year;
- a short-term loss is set off against any gain, a long-term loss against
  long-term gains only.

For the financial year so far: gains booked by term, the estimate with its
working, **losses worth booking** (holdings below cost, and what booking them
would take off the estimate), **lots about to turn long-term** (within sixty
days, with the date and what waiting saves), and the **tax-free room** (open
long-term gains that still fit this year's exemption). A bonus or split keeps
a lot's cost and its date. *Export → Capital gains* is every sale, lot by
lot, for the client's return.

It is an estimate for planning, before surcharge and cess, and leaves out
charges, grandfathering of pre-2018 purchases and the client's other income.
The page says so on every screen it appears on.

### A goal

A target amount and a date, per client. The page shows how far along the
portfolio is, the return a year it needs with nothing added, and the monthly
top-up that would close the gap at an assumed 12% a year (said on the page:
an assumption, not a promise).

### The book

- **Where it came from:** money clients put in plus what it earned equals
  the book today; net new money month by month for a year.
- **What made and cost money:** profit on paper and booked, by stock, across
  every client.
- **Revenue:** this period's accrual stretched to a year (a pace, never a
  forecast), the fee yield on the book, and how much of it the top three
  clients are.
- **Stock X-ray:** each stock added up across the clients who hold it, with
  who holds it, at what cost, and how much of their portfolio it is.
- **The four tiles:** the day's move with the two stocks that led it and the
  two that dragged, profit booked this year, commission to bill over a bar of
  received, billed and earned, and the book's health. The server also writes
  the same facts as sentences (`insights.brief`), from rules, not a model;
  the page no longer prints them.

## The arithmetic

### One ledger, everything else computed

Each client has one list of events: **buy, sell, money in, money out,
dividend, bonus/split**. Holdings (FIFO lots), cash, capital, profit and fees
are all computed from it on every load. No total is stored, so none can drift
away from what happened. A sale of shares never held, or a withdrawal larger
than the cash, is refused with the reason. Removing a buy that a later sale
depends on is refused too.

### Profit is one number

    profit = sale proceeds + value of what is held − cost of every buy
             + dividends − charges

That equals realised + unrealised + dividends − charges, and it equals value
less capital. A test pins all three. Money moving in or out is not a gain or a
loss, so deposits and withdrawals never touch it. **Booked** profit is the same
without the unrealised part.

### Capital, when only trades are recorded

Most managers record trades and not the money behind them. A buy that costs
more than the cash on hand is counted as the client topping up exactly the
shortfall that day. It is shown in the ledger as an automatic "Topped up"
line. With deposits recorded this changes nothing. With none, capital is
simply what the client had to put in, so returns, the hurdle and the fixed
fee all have an honest base. Sale proceeds are spent before new money is
counted.

### Return and XIRR

**Return** is profit on time-weighted capital, which is the Modified Dietz
return since inception. A rupee that arrived last month weighs a twelfth of
one that has been in all year. **XIRR** is the annualised, money-weighted
return of the client's own flows. It is shown once money has been in for 90
days, because annualising three weeks turns a good fortnight into a
fantastical number.

### The fee

For the period since the last settlement:

| Step | |
|---|---|
| New profit | profit now − the high-water mark (or − profit at the last settlement, when there is no mark) |
| Fixed fee | fixed % a year × capital × days invested / 365 |
| Hurdle | hurdle % a year × capital × days invested / 365 |
| Profit the share is taken from | **hard:** new profit − fixed fee − hurdle · **soft:** new profit − fixed fee, in full once it clears the hurdle · never below zero |
| Your share | share % × that |
| GST | 18% on fixed fee + share, when the desk charges it |

- **High-water mark:** the highest profit level at any past settlement, never
  below zero. A client who lost money pays no share until the loss is made
  back. It is on by default. It is what SEBI requires of a registered
  portfolio manager's performance fee, and it is fair. Turning it off shows a
  warning in red under the terms.
- **Rupee-days:** capital is counted for the days it was invested. ₹90,000
  that arrived ten days before a quarter end carries ten days of hurdle, not
  ninety.
- **The share comes after the fixed fee,** the way performance fees are
  usually measured: on returns net of the management fee.
- **Booked or total:** an agreement on booked profit only ignores gains on
  paper until a sale.

Every step goes to the page with its formula and its numbers, the way every
score on this site does. The what-if slider (share, hurdle, a price move)
re-runs `fee_math`, which `wealth.js` copies line for line, on the four
numbers the server sent. Dragging it never needs a request and never
disagrees with the bill. The browser test checks they agree.

### Billing periods

Monthly, quarterly, half-yearly or yearly. Periods end where India's financial
year does: 30 Jun, 30 Sep, 31 Dec, 31 Mar. A yearly agreement ends on 31 March.

### Settling

*Settle* crystallises the period. Its profit level becomes the mark the next
period is measured from, and the fee becomes an invoice: **due**, then
**paid** (with the date), or **waived**. A period that earned nothing is
recorded as **nothing due**, so the next one still starts from it.

- **As of a past date:** a quarter end can be settled a few days late. It is
  valued at that day's closes from the quotes' thirty-session history, so
  about six weeks back. Further than that is refused, not guessed.
- **A different amount:** the billed figure can be overridden (a rounding, a
  waiver, a negotiated number). The computed one is kept beside it.
- **Refused without prices:** a settlement on total profit is refused while
  any holding has no price, rather than measuring the profit at cost.
- **Undo:** only the latest settlement for a client can be undone, because
  every later period was measured from it.
- **A settlement from before Altaha:** *Record an earlier settlement* takes the
  date and the portfolio's value that day (from the broker's statement). The
  level is that value less the capital the ledger says was in by then. Or it
  takes the level itself. A client brought over from a spreadsheet is then not
  billed again for periods already paid. **Do this when onboarding an existing
  client**, or their whole history counts as one unsettled period.

## Prices

Live quotes come from `watchlist_quotes.py`, the same batched, cached path the
watchlists use: Yahoo daily closes, overlaid with Dhan's live price when it is
connected, plus the Altaha Score, name and sector from the universe scan. A
book with more than 25 names not yet cached gets the rest as `pending`, and
the page asks again a few times.

A **hand-set price** is for anything without a quote: an unlisted share, a
fund, a bond. It replaces the live price on the whole desk until cleared, and
the symbol is no longer sent to Yahoo, which would only fail slowly on every
load. A holding with neither is valued at cost and flagged.

**Bonuses and splits** must be recorded (a holding's ⋯ menu → *Bonus or
split*, for one client or every client who held it that day). Yahoo adjusts
its past prices for them, so without one, a holding bought before a 1:1 bonus
shows a 50% loss.

## The API

| Route | |
|---|---|
| `GET /wealth/desk` | my desk or null, and how many managers share a portfolio with me |
| `PUT /wealth/desk` | set up or edit (name, firm, registration, default terms) |
| `DELETE /wealth/desk` `{confirm: "DELETE"}` | everything on it, gone |
| `GET /wealth/book` | the whole book, valued |
| `GET /wealth/demo` | the sample desk (public; nothing stored) |
| `POST /wealth/clients` · `PUT`/`DELETE /wealth/clients/{id}` | clients |
| `POST /wealth/clients/{id}/events` `{events: [...]}` | trades, money, dividends, splits — all or nothing |
| `POST /wealth/clients/{id}/import` `{text, date}` | pasted rows |
| `DELETE /wealth/clients/{id}/events/{eid}` | one entry |
| `PUT /wealth/clients/{id}/events/{eid}` · `PUT /wealth/clients/{id}/events` `{edits}` | correct one entry, or several at once |
| `PUT /wealth/clients/{id}/holdings/{symbol}` `{avg, rec_price}` | a holding's average buying / recommended price |
| `POST /wealth/isin` `{isins}` | ISINs to NSE symbols, from NSE's equity list |
| `POST /wealth/clients/{id}/statement/plan` | what a holdings statement would change — nothing written |
| `POST /wealth/clients/{id}/statement/apply` `{rows, mode, as_of, buy_date, skip, prices}` | take it in, in one transaction; the plan is worked out again on the server |
| `POST /wealth/clients/{id}/settle` `{as_of, amount, note}` | crystallise the period |
| `POST /wealth/clients/{id}/past` | record an earlier settlement |
| `POST /wealth/settlements/{sid}` `{status, paid_on}` · `DELETE` | mark paid / waived / due; undo the latest |
| `POST /wealth/recs` · `PUT`/`DELETE /wealth/recs/{id}` | calls |
| `POST /wealth/recs/{id}/apply` `{fills: [...]}` | book a call for many clients |
| `PUT /wealth/prices` `{symbol, price}` | set or clear a hand price |
| `POST /wealth/corporate-action` `{symbol, factor, on_date}` | a bonus or split for every holder |
| `GET /wealth/news` | the week's filings and press on the stocks the book holds, with briefs; the briefs still to be written are queued |
| `GET /wealth/demo/news` | the same, for the sample desk (public) |
| `GET /wealth/shared` | the portfolios managers show me, read-only |
| `GET /wealth/export.csv?what=holdings\|ledger\|fees\|gains` | spreadsheets |
| `GET /wealth/share` | who has access, any move on offer (owner) |
| `POST /wealth/share/members` `{email, role}` · `PUT`/`DELETE /wealth/share/members/{id}` | let an email in, change their access, take it away |
| `POST /wealth/share/leave` `{owner_id}` | a member leaves a desk shared with them |
| `POST /wealth/share/transfer` `{email, confirm_email, keep_role, note}` · `DELETE` | offer the whole desk to another email; withdraw the offer |
| `POST /wealth/share/transfer/{id}/accept` `{merge, keep}` · `…/decline` | the person it was offered to takes it (`keep` grants the old owner the seat they asked for), or does not |
| `GET /wealth/backup.json` | the whole desk as one file (owner) |
| `POST /wealth/restore` `{backup}` | add a backup's clients, ledgers, calls and settlements to my own desk |
| `GET /wealth/activity` | who changed what, newest first |
| `POST /wealth/terms/apply` `{terms: {basis: "realised"}}` | one fee term, for the desk's default and every client (owner) |

`GET /wealth/desk` also lists `desks` (desks shared with me) and `incoming`
(desks offered to me). `GET /wealth/book` carries `insights` and, per client,
`health`, `risk_now`, `risk_fit`, `tax`, `goal`, `goal_view` and `bookings`
(every sale, with its profit and the manager's share). `totals.basis` says
what commission is charged on across the desk: `realised`, `total` or `mixed`.

**Somebody else's desk.** Any route can carry `?desk=<owner id>`. It then acts
on that desk if its owner has let the caller in: a viewer may `GET`, a partner
may also write, and the routes in the last column of the table above are the
owner's alone. The book says what the reader may do (`access`), so the page
draws the right buttons, and the server checks every request regardless.

Anything not yours answers **404**, the same as something that does not exist,
so one manager cannot probe for another's client ids. A desk that is not
shared with the caller answers 404 too. Signed out is 401; signed
in with no desk is 403.

## Design decisions worth knowing

**The arithmetic is on the server.** It is the bill. It is tested in Python,
and a client looking at their own portfolio sees the same numbers their
manager does. The page draws it. The one copy, `fee_math` in `wealth.js`, is
four lines that a browser test checks against the server's output.

**One events table, not trades plus cash plus corporate actions.** Ordering on
a day is fixed: money in, dividends and splits, then trades in the order they
were entered, then money out. So replaying the ledger always gives the same
answer.

**Same database as accounts.** Every row belongs to an account, the nightly R2
backup already copies the file, and `advisors.py` set the pattern. The
statements live in `wealth.py`, so moving to Postgres is two files.

**Moving a desk re-keys rows; it does not copy them.** Client, event, call and
settlement ids are global, so handing a desk to another account is one
`UPDATE … SET user_id` per table inside one transaction. There is no second
copy to drift, nothing to clean up afterwards, and no window in which a
client exists twice.

**New columns are added, never assumed.** `wm_clients.goal` arrived after
desks were in use, so it is added to the live table where missing
(`accounts._ensure_column`), and the three sharing tables are created on
first use. No existing row is rewritten.

**What is stored about a client:** a name, and optionally an email, a phone, a
city, tags, a goal and the manager's notes. No PAN, no Aadhaar, no bank details, no
demat login. The email matters only for showing them their own portfolio.
Deleting a client deletes their ledger and settlements. Deleting the desk
deletes everything. Under India's Digital Personal Data Protection Act the
manager is responsible for their clients' data; this keeps the amount of it
small and the delete real.

**Export cells are neutralised.** A name or note beginning with `= + - @` is
quoted as text in the CSV, so a spreadsheet does not run it as a formula.

**Polling, not sockets**, as everywhere on this instance. A book reloads after
each write and a few times while prices are still arriving.

## The regulatory line

The page says it plainly (`wealth.FEE_NOTE`). Under SEBI's rules a share of
profits is a **portfolio manager's** fee, and it must be measured from a
high-water mark. A registered **investment adviser** may charge only a fixed fee
or a fee on assets under advice, not a share of profits. A desk registered as
an RIA with a profit share in its default terms gets a warning on the Desk tab.
Altaha does the arithmetic; whether an arrangement is allowed depends on the
manager's registration. Managing other people's money for a share of the
profits without the registration for it is a question for a lawyer, and the
page says to ask one.

## What is deliberately not here

**Mutual funds by NAV.** A fund can be held at a hand-set price today. Live
NAVs from AMFI's daily file would be the next step.

**Broker connections.** Holdings arrive by uploading the broker's statement, not by
logging into a broker on the client's behalf. Holding someone's broker
credentials is not something this site should do.

**Invoices as documents.** The statement prints. A GST invoice with a number
series and the manager's GSTIN is a format decision for the manager.

**Historical valuation past six weeks.** Settling a date further back needs
that day's prices for every holding. *Record an earlier settlement* is the way
to bring old periods in.
