"""
How skilled must ANY method be to make 10% a month? Imaginary models of known skill on real returns.

    IDEAS_DATA=/path python research/quant_desk_ceiling.py     # after quant_desk_lab.py --features

Each imaginary model sees the true next month blurred with noise, so that its rank
correlation with the truth is the skill asked for. 2022-2026, 0.49% a month in costs.
"""
import json
import os

import numpy as np
import pandas as pd
from scipy.stats import norm

import quant_desk_lab as Q

rows = pd.read_pickle(Q.ROWS)
rows = rows[(rows["date"] >= Q.SPLIT) & rows["fwd"].notna() & ~rows["locked"]]
days = [g["fwd"].values for _, g in rows.groupby("date")]
rng = np.random.default_rng(5)
out = []
for skill in (0, .03, .06, .10, .15, .20, .30, .40, .50, .70, 1):
    rho = 2 * np.sin(np.pi * skill / 6)                     # rank correlation to normal correlation
    line = dict(skill=skill)
    for n in (10, 25):
        got = []
        for f in days:
            z = norm.ppf((pd.Series(f).rank().values - .5) / len(f))
            for _ in range(5):
                s = rho * z + np.sqrt(max(0, 1 - rho ** 2)) * rng.standard_normal(len(f))
                got.append(f[np.argsort(-s)[:n]].mean() - Q.COST)
        got = np.array(got)
        line[f"top{n}_month"] = round(100 * got.mean(), 2)
        line[f"top{n}_months_up"] = round(100 * (got > 0).mean(), 1)
    out.append(line)
print(pd.DataFrame(out).to_string())
json.dump(out, open(os.path.join(Q.HERE, "quant-desk-ceiling.json"), "w"), indent=1)
