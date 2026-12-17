"""What the scan hands leaders.rank(): a listing age that is the company's,
not the length of the frame it downloaded (scan.listing_sessions)."""
import datetime as dt

import numpy as np
import pandas as pd

import leaders
import scan

TODAY = dt.date(2026, 12, 16)


def test_an_old_company_on_a_short_frame_is_not_on_the_emerging_list(monkeypatch):
    """End to end through leaders.rank(). A 400-day request returns about 270
    bars, inside the emerging list's 6 to 18 months: the bar count alone used
    to admit a company listed twenty years ago. Its age cannot be proved from
    that frame, so it is no age, and the list refuses it."""
    rng = np.random.default_rng(7)
    idx = pd.bdate_range(start=pd.Timestamp(TODAY - dt.timedelta(days=scan.DHAN_SCAN_DAYS)),
                         end=pd.Timestamp(TODAY))
    assert leaders.EMERGING_MIN_SESSIONS <= len(idx) <= leaders.EMERGING_MAX_SESSIONS
    monkeypatch.setattr(scan, "_LISTED", {f"S{i}": "2004-08-25" for i in range(40)})
    cands = []
    for i in range(40):
        c = 100 * np.exp(np.cumsum(rng.normal(0.002, 0.012, len(idx))))
        df = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c,
                           "Volume": np.full(len(idx), 2e6)}, index=idx)
        age = scan.listing_sessions(f"S{i}", df, TODAY.isoformat())
        assert age is None
        cands.append({"symbol": f"S{i}", "leader_sig": leaders.signals(df), "listed_sessions": age})
    blocks = leaders.rank(cands)
    assert blocks
    for b in blocks.values():
        e = b["lists"]["emerging"]
        assert not e["eligible"] and e["why_not"] == "Listing age could not be verified."
