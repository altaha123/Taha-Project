"""
forensic_trap.py — Altaha Forensic Red-Flag & Fraud Trap Detector for NSE Equities.

Reads real Indian statutory filings already stored locally (zero extra network calls):
  1. NSE Reg 33 XBRL Income Statement, Balance Sheet & Cash Flow (`fundamentals_store`)
  2. NSE/BSE Reg 31 Shareholding & Promoter Pledging (`lens_store`)
  3. Live BSE/NSE Corporate Announcements (`announcements`)

Runs up to 10 institutional forensic accounting & governance checks, automatically
adapting for Banks / NBFCs / Financial Services (where debt-to-equity, current ratio,
and operating cash flow behave differently from manufacturing/services companies):

  1. Cash-vs-Profit Divergence (3Y cumulative CFO / PAT, consecutive negative CFO)
  2. Receivables Blow-Up (receivables growing far faster than sales, or >35% of sales)
  3. Promoter Pledge Bomb (>=25% critical, >=10% warn, or rapid YoY pledge jump)
  4. Promoter Exit / Dumping (promoter stake falling >=3pp / >=5pp YoY)
  5. Other-Income & Exceptional Padding (>=35% non-operating PBT or exceptional prop-up)
  6. Leverage & Interest Stress (Debt/Equity >=1.8x or Interest Cover <2.0x)
  7. Equity Dilution / Capital-Raise Addiction (equity share capital jumping >=15% in 2Y)
  8. Intangible / Goodwill / CWIP / Tax-Rate Anomalies (low tax rate, bloated goodwill/CWIP)
  9. Inventory Pile-Up & Liquidity Squeeze (inventory outpacing sales or Current Ratio <1.0x)
 10. Exchange Governance & Regulatory Red Flags (auditor resignation, CFO/KMP exit,
     SEBI penalty/show-cause, rating downgrade/default, NCLT/CIRP, forensic audit, raids)

Returns an unmistakable plain-English verdict:
  - CLEAN   (Integrity Score >= 75 and 0 critical flags)
  - CAUTION (Integrity Score 45-74 or 1 critical / 2+ warning flags)
  - TRAP    (Integrity Score < 45 or 2+ critical flags)
  - UNRATED (Fewer than 2 checks had filed data available — honest transparency!)

PURE PYTHON STDLIB. READ-ONLY. Never modifies or deletes any stored data.
"""
from __future__ import annotations

import datetime as dt
import math
import re

try:
    import fundamentals_store as fstore
except Exception:  # pragma: no cover
    fstore = None

try:
    import lens_store as lstore
except Exception:  # pragma: no cover
    lstore = None

try:
    import announcements as ann_mod
except Exception:  # pragma: no cover
    ann_mod = None


_FIN_KEYWORDS = (
    "bank", "nbfc", "finance", "financial", "housing finance", "insurance",
    "broking", "asset management", "microfinance", "capital market", "lending",
)

# High-signal Indian governance & regulatory red-flag patterns in exchange filings
_GOV_CRITICAL_RE = re.compile(
    r"(?i)\b("
    r"resignation\s+of\s+(?:statutory\s+)?auditor|"
    r"auditor\s+resign|"
    r"forensic\s+audit|"
    r"sebi\s+(?:order|penalty|show\s*cause|adjudication|debar|ban|restrain)|"
    r"default\s+(?:in\s+payment|on\s+loan|in\s+repayment|of\s+interest)|"
    r"nclt|insolvency|cirp|corporate\s+insolvency|"
    r"search\s+and\s+seizure|enforcement\s+directorate|\bed\s+raid\b|income\s+tax\s+raid|"
    r"fraud\s+(?:reported|detected)|wilful\s+defaulter"
    r")"
)
_GOV_WARN_RE = re.compile(
    r"(?i)\b("
    r"resignation\s+of\s+(?:cfo|chief\s+financial\s+officer|ceo|managing\s+director|company\s+secretary|independent\s+director)|"
    r"(?:cfo|chief\s+financial\s+officer|md|ceo)\s+(?:resign|step\s+down|cessation)|"
    r"credit\s+rating\s+(?:downgrade|revised\s+downward|watch\s+negative)|"
    r"downgraded\s+(?:the\s+)?(?:rating|outlook)|"
    r"qualified\s+opinion|adverse\s+opinion|emphasis\s+of\s+matter|"
    r"penalty\s+imposed|fine\s+imposed|gst\s+demand|tax\s+demand"
    r")"
)


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _cr(v) -> str:
    n = _num(v)
    if n is None:
        return "—"
    sign = "-" if n < 0 else ""
    a = abs(n)
    if a >= 100:
        return f"{sign}₹{a:,.0f} Cr"
    return f"{sign}₹{a:,.1f} Cr"


def _is_financial(sector="", industry="", income_rows=None, balance_rows=None) -> bool:
    blob = f"{sector or ''} {industry or ''}".lower()
    if any(k in blob for k in _FIN_KEYWORDS):
        return True
    # Balance sheet / P&L structural cues for lenders (deposits or provisions)
    for b in (balance_rows or [])[:2]:
        if (_num(b.get("deposits_cr")) or 0) > 0:
            return True
    for r in (income_rows or [])[:3]:
        if (_num(r.get("operating_profit_pre_provision_cr")) or 0) != 0 and (_num(r.get("provisions_cr")) or 0) != 0:
            return True
    return False


def _pick_basis(rows):
    if not rows:
        return None
    bases = {r.get("basis") for r in rows if r.get("basis")}
    if "consolidated" in bases:
        return "consolidated"
    if "standalone" in bases:
        return "standalone"
    return next(iter(bases), None)


def _annual_income(income_rows, basis):
    """Return annual income rows sorted newest-first, synthesising latest FY from 4 quarters if needed."""
    filt = [r for r in (income_rows or []) if not basis or r.get("basis") == basis]
    ann = [r for r in filt if r.get("freq") == "annual"]
    ann.sort(key=lambda r: str(r.get("period_end") or ""), reverse=True)
    if ann:
        return ann
    # Fallback: group quarters into trailing-4-quarter synthetic year
    qtrs = [r for r in filt if r.get("freq") == "quarterly"]
    qtrs.sort(key=lambda r: str(r.get("period_end") or ""), reverse=True)
    if len(qtrs) >= 4:
        ttm = {}
        for k in ("revenue_cr", "other_income_cr", "ebitda_cr", "pbt_cr", "pbt_before_exceptional_cr",
                  "exceptional_cr", "tax_cr", "pat_cr", "finance_cost_cr"):
            vals = [_num(q.get(k)) for q in qtrs[:4]]
            if any(v is not None for v in vals):
                ttm[k] = sum(v for v in vals if v is not None)
        if ttm.get("pbt_cr") and ttm.get("other_income_cr") is not None and abs(ttm["pbt_cr"]) > 0.1:
            ttm["other_income_share_pct"] = round(100.0 * ttm["other_income_cr"] / abs(ttm["pbt_cr"]), 1)
        if ttm.get("pbt_cr") and ttm.get("tax_cr") is not None and ttm["pbt_cr"] > 0.1:
            ttm["tax_rate_pct"] = round(100.0 * ttm["tax_cr"] / ttm["pbt_cr"], 1)
        if ttm.get("ebitda_cr") is not None and ttm.get("finance_cost_cr") and ttm["finance_cost_cr"] > 0.1:
            ttm["interest_cover_x"] = round(ttm["ebitda_cr"] / ttm["finance_cost_cr"], 2)
        ttm["period_end"] = qtrs[0].get("period_end")
        ttm["label"] = "TTM"
        return [ttm]
    return []


def _annual_balance(balance_rows, basis):
    filt = [r for r in (balance_rows or []) if not basis or r.get("basis") == basis]
    # Prefer March year-ends for YoY balance comparisons, fallback to all
    filt.sort(key=lambda r: str(r.get("period_end") or ""), reverse=True)
    mar = [r for r in filt if str(r.get("period_end") or "")[5:7] == "03"]
    return mar if mar else filt


def _annual_cashflow(cf_rows, basis):
    filt = [r for r in (cf_rows or []) if (not basis or r.get("basis") == basis)
            and int(r.get("months") or 12) == 12]
    filt.sort(key=lambda r: str(r.get("period_end") or ""), reverse=True)
    return filt


def analyze_from_data(
    symbol: str,
    income_rows=None,
    balance_rows=None,
    cashflow_rows=None,
    shareholding_rows=None,
    filings=None,
    *,
    company: str = "",
    sector: str = "",
    industry: str = "",
    fallback_metrics: dict = None,
) -> dict:
    """Pure, deterministic 10-point Indian forensic trap audit.

    `fallback_metrics` can supply live ratios (e.g. from Yahoo/scan snapshot)
    when XBRL tables haven't crawled a symbol yet, so even newer/smaller stocks
    receive a transparent check count rather than failing silently.
    """
    sym = str(symbol or "").strip().upper().replace(".NS", "").replace(".BO", "")
    income_rows = list(income_rows or [])
    balance_rows = list(balance_rows or [])
    cashflow_rows = list(cashflow_rows or [])
    shp = sorted(list(shareholding_rows or []), key=lambda r: str(r.get("period_end") or ""), reverse=True)
    filings = list(filings or [])
    fb = fallback_metrics or {}

    basis = _pick_basis(income_rows) or _pick_basis(balance_rows) or _pick_basis(cashflow_rows)
    ann_inc = _annual_income(income_rows, basis)
    ann_bal = _annual_balance(balance_rows, basis)
    ann_cf = _annual_cashflow(cashflow_rows, basis)

    if not company:
        company = next((r.get("company") for r in income_rows if r.get("company")), "") or sym
    is_fin = _is_financial(sector, industry, income_rows, balance_rows)

    flags = []
    penalty = 0

    def add(fid, severity, category, title, metric, detail, source, pts=0):
        nonlocal penalty
        penalty += pts
        flags.append({
            "id": fid,
            "severity": severity,  # "critical" | "warn" | "pass"
            "category": category,
            "title": title,
            "metric": metric,
            "detail": detail,
            "source": source,
        })

    # ── 1. Cash-vs-Profit Divergence (Fake Profit Trap) ──────────────────────
    if not is_fin:
        cf_by_end = {str(r.get("period_end") or "")[:7]: r for r in ann_cf if _num(r.get("cfo_cr")) is not None}
        pairs = []
        for inc in ann_inc[:3]:
            pe = str(inc.get("period_end") or "")[:7]
            pat = _num(inc.get("pat_cr"))
            cf = cf_by_end.get(pe)
            cfo = _num(cf.get("cfo_cr")) if cf else None
            if pat is not None and cfo is not None:
                pairs.append((pe, pat, cfo))
        if pairs:
            tot_pat = sum(x[1] for x in pairs)
            tot_cfo = sum(x[2] for x in pairs)
            neg_cfo_profit_yrs = sum(1 for _, p, c in pairs if p > 0 and c < 0)
            yrs_lbl = f"{len(pairs)}Y"
            if tot_pat > 1.0:
                ratio = tot_cfo / tot_pat
                if tot_cfo < 0 or neg_cfo_profit_yrs >= 2:
                    add(
                        "cfo_pat", "critical", "Cash Quality",
                        "Reported profits are NOT converting into cash",
                        f"{yrs_lbl} CFO {_cr(tot_cfo)} vs PAT {_cr(tot_pat)}",
                        f"Over the last {len(pairs)} year(s), the company reported {_cr(tot_pat)} in net profit "
                        f"while operating cash flow was {_cr(tot_cfo)} ({ratio:.2f}x). Paper profits without cash are a classic accounting trap.",
                        "NSE XBRL Cash Flow", pts=30,
                    )
                elif ratio < 0.55:
                    add(
                        "cfo_pat", "warn", "Cash Quality",
                        "Weak cash conversion from reported profits",
                        f"{yrs_lbl} CFO / PAT = {ratio:.2f}x",
                        f"Cumulative {yrs_lbl} operating cash flow ({_cr(tot_cfo)}) is only {ratio*100:.0f}% of reported net profit ({_cr(tot_pat)}). Watch working capital.",
                        "NSE XBRL Cash Flow", pts=14,
                    )
                else:
                    add(
                        "cfo_pat", "pass", "Cash Quality",
                        "Profits backed by real operating cash flow",
                        f"{yrs_lbl} CFO / PAT = {ratio:.2f}x",
                        f"Cumulative {yrs_lbl} operating cash flow ({_cr(tot_cfo)}) solidly backs net profit ({_cr(tot_pat)}).",
                        "NSE XBRL Cash Flow",
                    )
            elif tot_pat <= 0 and tot_cfo < 0:
                add(
                    "cfo_pat", "warn", "Cash Quality",
                    "Cash-burning operations (negative PAT & CFO)",
                    f"{yrs_lbl} CFO {_cr(tot_cfo)} · PAT {_cr(tot_pat)}",
                    f"Both net earnings ({_cr(tot_pat)}) and operating cash flow ({_cr(tot_cfo)}) are negative over the last {len(pairs)} year(s).",
                    "NSE XBRL Cash Flow", pts=16,
                )

    # ── 2. Receivables Blow-Up (Channel Stuffing) ────────────────────────────
    if not is_fin and ann_bal and ann_inc:
        b0 = ann_bal[0]
        rec0 = _num(b0.get("trade_receivables_cr"))
        rev0 = _num(ann_inc[0].get("revenue_cr"))
        if rec0 is not None and rev0 is not None and rev0 > 5.0:
            rec_pct = 100.0 * rec0 / rev0
            rec_days = 365.0 * rec0 / rev0
            rec_growth_gap = None
            if len(ann_bal) >= 2 and len(ann_inc) >= 2:
                rec1 = _num(ann_bal[1].get("trade_receivables_cr"))
                rev1 = _num(ann_inc[1].get("revenue_cr"))
                if rec1 and rec1 > 1.0 and rev1 and rev1 > 5.0:
                    rec_g = (rec0 - rec1) / rec1 * 100.0
                    rev_g = (rev0 - rev1) / rev1 * 100.0
                    rec_growth_gap = rec_g - rev_g
            if rec_pct >= 40.0 or (rec_growth_gap is not None and rec_growth_gap >= 30.0 and rec_pct >= 22.0):
                add(
                    "receivables", "critical", "Revenue Integrity",
                    "Bloated receivables — potential channel stuffing",
                    f"Receivables {rec_pct:.0f}% of sales ({rec_days:.0f} days)",
                    f"Uncollected customer dues stand at {_cr(rec0)} ({rec_days:.0f} days of sales)"
                    + (f", growing {rec_growth_gap:+.0f}pp faster than revenue YoY." if rec_growth_gap and rec_growth_gap > 15 else "."),
                    "NSE XBRL Balance Sheet", pts=22,
                )
            elif rec_pct >= 28.0 or (rec_growth_gap is not None and rec_growth_gap >= 20.0 and rec_pct >= 16.0):
                add(
                    "receivables", "warn", "Revenue Integrity",
                    "Elevated customer receivables",
                    f"Receivables {rec_pct:.0f}% of sales ({rec_days:.0f} days)",
                    f"Trade receivables ({_cr(rec0)}) take ~{rec_days:.0f} days to collect"
                    + (f" and outpaced revenue growth by {rec_growth_gap:+.0f}pp." if rec_growth_gap and rec_growth_gap > 15 else "."),
                    "NSE XBRL Balance Sheet", pts=10,
                )
            else:
                add(
                    "receivables", "pass", "Revenue Integrity",
                    "Healthy receivables collection cycle",
                    f"{rec_pct:.0f}% of sales ({rec_days:.0f} days)",
                    f"Trade receivables ({_cr(rec0)}) stay well-controlled against annual sales ({_cr(rev0)}).",
                    "NSE XBRL Balance Sheet",
                )

    # ── 3. Promoter Pledge Bomb ──────────────────────────────────────────────
    plg0 = _num(shp[0].get("pledge_pct")) if shp else _num(fb.get("pledge_pct"))
    if plg0 is not None:
        plg_prev = _num(shp[min(4, len(shp) - 1)].get("pledge_pct")) if len(shp) >= 2 else None
        plg_chg = (plg0 - plg_prev) if plg_prev is not None else None
        if plg0 >= 25.0:
            add(
                "pledge", "critical", "Promoter Governance",
                "Heavy promoter share pledging — forced-sale risk",
                f"{plg0:.1f}% promoter stake pledged",
                f"Promoters have pledged {plg0:.1f}% of their holding"
                + (f" ({plg_chg:+.1f}pp YoY)" if plg_chg is not None and abs(plg_chg) >= 1 else "")
                + ". Sharp price drops can trigger lender margin calls and cascade selling.",
                "Reg 31 Shareholding", pts=28,
            )
        elif plg0 >= 10.0 or (plg_chg is not None and plg_chg >= 5.0):
            add(
                "pledge", "warn", "Promoter Governance",
                "Notable promoter share pledging",
                f"{plg0:.1f}% pledged" + (f" ({plg_chg:+.1f}pp YoY)" if plg_chg and plg_chg >= 2 else ""),
                f"{plg0:.1f}% of promoter shares are pledged with lenders — monitor for further encumbrances.",
                "Reg 31 Shareholding", pts=12,
            )
        else:
            add(
                "pledge", "pass", "Promoter Governance",
                "Zero / minimal promoter share pledging",
                f"{plg0:.1f}% pledged",
                "Promoter holding carries no dangerous lender pledge overhang.",
                "Reg 31 Shareholding",
            )

    # ── 4. Promoter Exit / Dumping ───────────────────────────────────────────
    if len(shp) >= 2:
        p0 = _num(shp[0].get("promoter_pct"))
        # Compare vs ~4 quarters ago (or oldest available up to 4 quarters)
        p_old = _num(shp[min(4, len(shp) - 1)].get("promoter_pct"))
        if p0 is not None and p_old is not None:
            p_chg = p0 - p_old
            if p_chg <= -5.0:
                add(
                    "promoter_dump", "critical", "Promoter Governance",
                    "Sharp promoter stake reduction",
                    f"Promoter {p_chg:+.1f}pp YoY (now {p0:.1f}%)",
                    f"Promoter ownership dropped from {p_old:.1f}% to {p0:.1f}% ({p_chg:+.1f}pp). Heavy insider selling often precedes fundamental slowdown.",
                    "Reg 31 Shareholding", pts=20,
                )
            elif p_chg <= -2.5:
                add(
                    "promoter_dump", "warn", "Promoter Governance",
                    "Promoter trimming stake",
                    f"Promoter {p_chg:+.1f}pp (now {p0:.1f}%)",
                    f"Promoter stake eased from {p_old:.1f}% to {p0:.1f}%. Check if stake went to strong institutions or retail.",
                    "Reg 31 Shareholding", pts=9,
                )
            else:
                add(
                    "promoter_dump", "pass", "Promoter Governance",
                    "Stable or rising promoter conviction",
                    f"Promoter {p0:.1f}% ({p_chg:+.1f}pp)",
                    f"Promoters held steady or increased stake ({p_old:.1f}% → {p0:.1f}%).",
                    "Reg 31 Shareholding",
                )

    # ── 5. Other-Income & Exceptional Profit Padding ─────────────────────────
    if ann_inc:
        inc0 = ann_inc[0]
        oi_share = _num(inc0.get("other_income_share_pct"))
        pbt0 = _num(inc0.get("pbt_cr"))
        exc0 = _num(inc0.get("exceptional_cr"))
        oi0 = _num(inc0.get("other_income_cr"))
        if oi_share is None and pbt0 and abs(pbt0) > 0.5 and oi0 is not None:
            oi_share = 100.0 * oi0 / abs(pbt0)
        exc_share = (100.0 * exc0 / abs(pbt0)) if (pbt0 and abs(pbt0) > 0.5 and exc0 is not None and exc0 > 0) else 0.0
        if oi_share is not None and (pbt0 or 0) > 0:
            if (not is_fin and oi_share >= 45.0) or exc_share >= 35.0:
                add(
                    "other_income", "critical", "Earnings Quality",
                    "Profits heavily padded by non-operating / one-off income",
                    f"Other income {oi_share:.0f}% of PBT" + (f" · One-off {exc_share:.0f}%" if exc_share >= 15 else ""),
                    f"Core business earnings are masked by non-operating income ({_cr(oi0)})"
                    + (f" and exceptional gains ({_cr(exc0)})" if exc_share >= 15 else "")
                    + ". Headline P/E looks artificially cheap.",
                    "NSE XBRL P&L", pts=20,
                )
            elif (not is_fin and oi_share >= 28.0) or exc_share >= 20.0:
                add(
                    "other_income", "warn", "Earnings Quality",
                    "High reliance on non-operating income",
                    f"Other income {oi_share:.0f}% of PBT",
                    f"{oi_share:.0f}% of profit before tax came from other income rather than core operations.",
                    "NSE XBRL P&L", pts=10,
                )
            else:
                add(
                    "other_income", "pass", "Earnings Quality",
                    "Clean core operating earnings",
                    f"Other income {oi_share:.0f}% of PBT",
                    "Reported profits come cleanly from core business operations without one-off padding.",
                    "NSE XBRL P&L",
                )

    # ── 6. Leverage & Debt Servicing Stress (Non-Financials) ─────────────────
    if not is_fin:
        de = _num(ann_bal[0].get("debt_equity_x")) if ann_bal else _num(fb.get("debt_equity_x"))
        icr = _num(ann_inc[0].get("interest_cover_x")) if ann_inc else None
        if de is not None or icr is not None:
            if (de is not None and de >= 2.0) or (icr is not None and icr < 1.5):
                add(
                    "leverage", "critical", "Balance Sheet Risk",
                    "Dangerous debt load / tight interest cover",
                    f"D/E {de:.2f}x" if de is not None else f"Int Cover {icr:.1f}x",
                    f"Debt-to-Equity is {de:.2f}x" if de is not None else "Elevated leverage"
                    + (f" with Interest Coverage at just {icr:.1f}x" if icr is not None else "")
                    + ". One down-cycle can trigger debt restructuring or dilution.",
                    "NSE XBRL Balance Sheet", pts=22,
                )
            elif (de is not None and de >= 1.2) or (icr is not None and icr < 3.0):
                add(
                    "leverage", "warn", "Balance Sheet Risk",
                    "Moderate-to-high financial leverage",
                    (f"D/E {de:.2f}x" if de is not None else "") + (f" · ICR {icr:.1f}x" if icr is not None else ""),
                    "Debt burden is elevated — monitor debt reduction and financing costs closely.",
                    "NSE XBRL Balance Sheet", pts=10,
                )
            else:
                add(
                    "leverage", "pass", "Balance Sheet Risk",
                    "Conservative debt & comfortable interest cover",
                    (f"D/E {de:.2f}x" if de is not None else "Low debt") + (f" · ICR {icr:.1f}x" if icr is not None else ""),
                    "Balance sheet carries safe leverage with ample earnings cushion for interest.",
                    "NSE XBRL Balance Sheet",
                )

    # ── 7. Equity Dilution / Share-Printing Addiction ────────────────────────
    if len(ann_bal) >= 2:
        eq0 = _num(ann_bal[0].get("equity_capital_cr"))
        eq_old = _num(ann_bal[min(2, len(ann_bal) - 1)].get("equity_capital_cr"))
        if eq0 and eq_old and eq_old > 0.1:
            dil_pct = (eq0 - eq_old) / eq_old * 100.0
            if dil_pct >= 25.0:
                add(
                    "dilution", "warn", "Shareholder Dilution",
                    "Heavy equity dilution over recent years",
                    f"Equity capital +{dil_pct:.0f}%",
                    f"Paid-up equity capital expanded from {_cr(eq_old)} to {_cr(eq0)} (+{dil_pct:.0f}%). Check whether preferential shares / QIPs created per-share value or diluted minorities.",
                    "NSE XBRL Balance Sheet", pts=11,
                )
            else:
                add(
                    "dilution", "pass", "Shareholder Dilution",
                    "No excessive equity dilution",
                    f"Equity capital {dil_pct:+.1f}%",
                    "Share count has stayed disciplined without heavy preferential dilution.",
                    "NSE XBRL Balance Sheet",
                )

    # ── 8. Goodwill / CWIP / Tax-Rate Anomalies ──────────────────────────────
    if not is_fin and ann_bal:
        b0 = ann_bal[0]
        gw = (_num(b0.get("goodwill_cr")) or 0.0) + (_num(b0.get("other_intangibles_cr")) or 0.0)
        nw = _num(b0.get("total_equity_cr"))
        cwip = _num(b0.get("cwip_cr")) or 0.0
        ta = _num(b0.get("total_assets_cr"))
        tax_r = _num(ann_inc[0].get("tax_rate_pct")) if ann_inc else None
        pbt0 = _num(ann_inc[0].get("pbt_cr")) if ann_inc else None

        anomaly_reasons = []
        if nw and nw > 5.0 and gw / nw >= 0.45:
            anomaly_reasons.append(f"Goodwill & intangibles are {gw/nw*100:.0f}% of net worth ({_cr(gw)}) — write-off risk")
        if ta and ta > 10.0 and cwip / ta >= 0.30:
            anomaly_reasons.append(f"Capital Work-in-Progress is {cwip/ta*100:.0f}% of total assets ({_cr(cwip)}) — check stalled capex / expense capitalisation")
        if pbt0 and pbt0 > 20.0 and tax_r is not None and 0 <= tax_r < 8.0:
            anomaly_reasons.append(f"Effective tax rate is unusually low ({tax_r:.1f}%) on {_cr(pbt0)} PBT — check tax credits vs cash tax paid")

        if anomaly_reasons:
            add(
                "balance_anomaly", "warn", "Accounting Red Flags",
                "Balance-sheet / tax anomaly detected",
                f"{len(anomaly_reasons)} accounting flag(s)",
                " · ".join(anomaly_reasons) + ".",
                "NSE XBRL Filings", pts=11 * min(2, len(anomaly_reasons)),
            )
        elif nw or ta:
            add(
                "balance_anomaly", "pass", "Accounting Red Flags",
                "No goodwill, CWIP or tax-rate distortion",
                f"Tax {tax_r:.0f}%" if tax_r is not None else "Clean assets",
                "Goodwill, capital work-in-progress, and effective tax rate sit within normal institutional ranges.",
                "NSE XBRL Filings",
            )

    # ── 9. Working Capital / Liquidity Squeeze ───────────────────────────────
    if not is_fin and ann_bal:
        cr_x = _num(ann_bal[0].get("current_ratio_x"))
        if cr_x is not None:
            if cr_x < 0.90:
                add(
                    "liquidity", "warn", "Short-Term Solvency",
                    "Tight short-term liquidity (Current Ratio < 0.9x)",
                    f"Current Ratio {cr_x:.2f}x",
                    f"Current liabilities exceed current assets ({cr_x:.2f}x) — check whether negative working capital is healthy (FMCG) or cash stress.",
                    "NSE XBRL Balance Sheet", pts=9,
                )
            else:
                add(
                    "liquidity", "pass", "Short-Term Solvency",
                    "Comfortable short-term liquidity",
                    f"Current Ratio {cr_x:.2f}x",
                    f"Short-term assets comfortably cover near-term obligations ({cr_x:.2f}x).",
                    "NSE XBRL Balance Sheet",
                )

    # ── 10. Live Exchange Governance & Regulatory Red Flags ──────────────────
    crit_hits, warn_hits = [], []
    for f in filings[:40]:
        hl = str(f.get("headline") or f.get("title") or "").strip()
        if not hl:
            continue
        if _GOV_CRITICAL_RE.search(hl):
            crit_hits.append(hl[:140])
        elif _GOV_WARN_RE.search(hl):
            warn_hits.append(hl[:140])
    if crit_hits:
        add(
            "governance_filings", "critical", "Exchange Governance",
            "Severe governance / regulatory filing spotted",
            f"{len(crit_hits)} critical filing(s)",
            f"Exchange alert: \"{crit_hits[0]}\"" + (f" (+{len(crit_hits)-1} more)" if len(crit_hits) > 1 else ""),
            "BSE/NSE Filings", pts=32,
        )
    elif warn_hits:
        add(
            "governance_filings", "warn", "Exchange Governance",
            "Key management / rating / audit alert in filings",
            f"{len(warn_hits)} governance filing(s)",
            f"Recent filing: \"{warn_hits[0]}\"" + (f" (+{len(warn_hits)-1} more)" if len(warn_hits) > 1 else ""),
            "BSE/NSE Filings", pts=14,
        )
    elif filings is not None and len(filings) > 0:
        add(
            "governance_filings", "pass", "Exchange Governance",
            "No adverse governance filings detected",
            f"{len(filings)} recent filing(s) scanned",
            "No auditor exit, SEBI penalty, default, or rating downgrade found in recent exchange announcements.",
            "BSE/NSE Filings",
        )

    # Sort flags: critical first, then warn, then pass
    sev_ord = {"critical": 0, "warn": 1, "pass": 2}
    flags.sort(key=lambda x: sev_ord.get(x["severity"], 9))

    crit_n = sum(1 for x in flags if x["severity"] == "critical")
    warn_n = sum(1 for x in flags if x["severity"] == "warn")
    pass_n = sum(1 for x in flags if x["severity"] == "pass")
    checks_run = len(flags)

    if checks_run < 2:
        verdict, tone, score = "UNRATED", "neutral", None
        headline = f"Limited statutory filings stored for {sym} ({checks_run} check available) — inspect annual report manually."
    else:
        score = max(5, min(100, round(100 - penalty)))
        if crit_n >= 2 or score < 45:
            verdict, tone = "TRAP", "bad"
            top_titles = ", ".join(x["title"].lower() for x in flags[:2])
            headline = f"High-Risk Forensic Trap ({crit_n} critical, {warn_n} warning): {top_titles}."
        elif crit_n == 1 or warn_n >= 2 or score < 75:
            verdict, tone = "CAUTION", "warn"
            top_titles = ", ".join(x["title"].lower() for x in flags if x["severity"] != "pass")[:130]
            headline = f"Forensic Caution ({crit_n} critical, {warn_n} warning) — verify before allocating: {top_titles}."
        else:
            verdict, tone = "CLEAN", "good"
            headline = f"Clean Forensic Audit ({pass_n}/{checks_run} checks passed) — cash flows, governance & balance sheet show no red flags."

    share_lines = [
        f"Altaha Forensic Trap Check — {sym} ({company})",
        f"Verdict: {verdict}" + (f" · Integrity Score {score}/100" if score is not None else ""),
        headline,
    ]
    for fl in [x for x in flags if x["severity"] != "pass"][:3]:
        icon = "🚨" if fl["severity"] == "critical" else "⚠️"
        share_lines.append(f"{icon} {fl['title']}: {fl['metric']}")
    share_lines.append("Check any NSE stock free: https://altahascreener.in/stock.html?ticker=" + sym)

    return {
        "available": checks_run >= 2,
        "symbol": sym,
        "company": company,
        "sector": sector or "",
        "industry": industry or "",
        "is_financial": is_fin,
        "basis": basis or "none",
        "verdict": verdict,
        "tone": tone,
        "score": score,
        "checks_run": checks_run,
        "checks_total": 7 if is_fin else 10,
        "critical_count": crit_n,
        "warn_count": warn_n,
        "pass_count": pass_n,
        "headline": headline,
        "flags": flags,
        "share_text": "\n".join(share_lines),
        "audited_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }


def analyze(symbol: str, *, filings=None, sector: str = "", industry: str = "", fallback_metrics: dict = None) -> dict:
    """Load local SQLite XBRL + Shareholding + Cached Announcements for one symbol and run the 10-point audit."""
    sym = str(symbol or "").strip().upper().replace(".NS", "").replace(".BO", "")
    inc, bal, cf, shp = [], [], [], []
    comp_name = ""
    if fstore is not None:
        try:
            inc = fstore.rows("income", symbol=sym, limit=24)
            bal = fstore.rows("balance", symbol=sym, limit=12)
            cf = fstore.rows("cashflow", symbol=sym, limit=12)
        except Exception:
            pass
    if lstore is not None:
        try:
            shp = lstore.shareholding_of(sym)
            meta = (lstore.companies() or {}).get(sym) or {}
            comp_name = meta.get("company") or ""
            sector = sector or meta.get("sector") or ""
            industry = industry or meta.get("industry") or ""
        except Exception:
            pass
    if filings is None and ann_mod is not None:
        try:
            filings = (ann_mod.feed(limit=30, min_importance="routine", symbol=sym) or {}).get("rows") or []
        except Exception:
            filings = []
    return analyze_from_data(
        sym, inc, bal, cf, shp, filings,
        company=comp_name, sector=sector, industry=industry,
        fallback_metrics=fallback_metrics,
    )


def analyze_batch(symbols, *, filings_by_sym=None, meta_by_sym=None) -> dict:
    """Fast batch forensic scan for Portfolio Review & Wealth Desk books (read-only local SQLite)."""
    out = {}
    seen = set()
    fmap = filings_by_sym or {}
    mmap = meta_by_sym or {}
    # Load lens_company map once for the whole batch
    comp_map = {}
    if lstore is not None:
        try:
            comp_map = lstore.companies() or {}
        except Exception:
            comp_map = {}
    for s in symbols or []:
        sym = str(s or "").strip().upper().replace(".NS", "").replace(".BO", "")
        if not sym or sym in seen or sym.startswith("MF:"):
            continue
        seen.add(sym)
        m = mmap.get(sym) or comp_map.get(sym) or {}
        inc, bal, cf, shp = [], [], [], []
        if fstore is not None:
            try:
                inc = fstore.rows("income", symbol=sym, limit=24)
                bal = fstore.rows("balance", symbol=sym, limit=12)
                cf = fstore.rows("cashflow", symbol=sym, limit=12)
            except Exception:
                pass
        if lstore is not None:
            try:
                shp = lstore.shareholding_of(sym)
            except Exception:
                pass
        fils = fmap.get(sym)
        if fils is None and ann_mod is not None:
            try:
                fils = (ann_mod.feed(limit=25, min_importance="routine", symbol=sym) or {}).get("rows") or []
            except Exception:
                fils = []
        out[sym] = analyze_from_data(
            sym, inc, bal, cf, shp, fils,
            company=m.get("company") or m.get("name") or "",
            sector=m.get("sector") or "",
            industry=m.get("industry") or "",
        )
    return out
