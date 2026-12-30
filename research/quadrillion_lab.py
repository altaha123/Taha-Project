"""
The Quadrillion lab: 3.9 quadrillion rules, searched exactly.

    IDEAS_DATA=/path python research/quadrillion_lab.py --check    # against brute force on small cases
    IDEAS_DATA=/path python research/quadrillion_lab.py --search   # after billion_lab.py --rows; needs gcc
    IDEAS_DATA=/path python research/quadrillion_lab.py --final

THE PROTOCOL, WRITTEN BEFORE ANY RESULT WAS SEEN
1. Shares, prices, costs, the 102,150 share rules and the three periods are billion_lab's.
2. The market side is wider: each of the 8 readings is cut at five edges (sixths of 2017-20) and a
   rule may demand any unbroken range on every one of them: 21 ranges, 8 readings, 21^8 = 37.8
   billion market states. With the share rules that is 3.86 x 10^15 rules.
3. HOW SO MANY ARE COVERED. Branch and bound. A rule needs at least 20 lists, so none inside a
   group of market states can average more than the 20 best lists of that group. When that is not above
   the mark to beat, the whole group is ruled out in one step. Nothing is sampled or skipped: the
   answer is the same as trying each rule in turn. The rules are covered, not run one by one.
4. SEARCH on 2017-20: for each share rule its best market state, with 20 lists in 8 separate
   20-session blocks. The 1,000 best share rules go on.
5. CONFIRM on 2021-23: those with at least 10 lists there. The winner has the highest lower-of-the-two averages.
6. FINAL on 2024-26, once, one basket at a time, with the same three bars as before.
7. LUCK: the same search on scrambled data, twice.
2024-26 has by now been read for two other rules (SPRING.md, BILLION.md), so it is a check, not untouched.
"""
import argparse
import ctypes
import json
import os
import subprocess
import tempfile
import time

import numpy as np
import pandas as pd

import billion_lab as B
import ideas_study as S

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "quadrillion-lab.json")
WIN = os.path.join(S.DATA, "quadrillion_top.pkl")
BINS, KEEP, LISTS, BLOCKS = 6, 1000, 20, 8
RANGES = [(lo, hi) for lo in range(BINS) for hi in range(lo, BINS)]

C = r"""
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#define W 4
typedef struct { uint64_t w[W]; } set;
typedef struct { int F, K, need, blocks; const double *x; const int *blk; set (*m)[64]; int *lo, *hi;
                 double best; int pick[16], now[16]; int64_t nodes; } job;
static inline int count(const set *s){int c=0;for(int i=0;i<W;i++)c+=__builtin_popcountll(s->w[i]);return c;}
static double top(const job *j,const set *s,int k){double t=0;int n=0;
  for(int i=0;i<W;i++){uint64_t w=s->w[i];while(w){t+=j->x[i*64+__builtin_ctzll(w)];if(++n==k)return t/k;w&=w-1;}}return -1e9;}
static int spread(const job *j,const set *s){uint64_t b[2]={0,0};
  for(int i=0;i<W;i++){uint64_t w=s->w[i];while(w){int q=j->blk[i*64+__builtin_ctzll(w)];b[q>>6]|=1ull<<(q&63);w&=w-1;}}
  return __builtin_popcountll(b[0])+__builtin_popcountll(b[1]);}
static void walk(job *j,const set *s,int f){
  j->nodes++;
  int n=count(s);
  double a=top(j,s,n);
  if(a>j->best&&spread(j,s)>=j->blocks){j->best=a;memcpy(j->pick,j->now,sizeof j->pick);for(int g=f;g<j->F;g++)j->pick[g]=-1;}
  for(int g=f;g<j->F;g++){                      /* the next reading to be narrowed is g; those before stay whole */
    for(int k=0;k<j->K;k++){
      set t;int c=0;
      for(int i=0;i<W;i++){t.w[i]=s->w[i]&j->m[g][k].w[i];c+=__builtin_popcountll(t.w[i]);}
      if(c<j->need||c==n)continue;               /* too few lists, or the same lists as before */
      if(top(j,&t,j->need)<=j->best)continue;    /* nothing inside can win */
      int same=0;                                /* a narrower range with the same lists stands for this one */
      for(int q=0;q<j->K&&!same;q++)if(q!=k&&j->lo[q]>=j->lo[k]&&j->hi[q]<=j->hi[k]){
        int e=1;for(int i=0;i<W;i++)if((s->w[i]&j->m[g][q].w[i])!=t.w[i]){e=0;break;}same=e;}
      if(same)continue;
      for(int q=f;q<g;q++)j->now[q]=-1;
      j->now[g]=k;walk(j,&t,g+1);j->now[g]=-1;
    }}
}
/* x sorted from best to worst; bin[f*n+d]; start: the mark to beat. Returns the best average. */
double solve(int n,int F,int K,const double *x,const int *bin,const int *blk,int *lo,int *hi,int need,int blocks,double start,int *pick,int64_t *nodes){
  set (*m)[64]=calloc(F,sizeof *m),all;memset(&all,0,sizeof all);
  for(int d=0;d<n;d++)all.w[d>>6]|=1ull<<(d&63);
  for(int f=0;f<F;f++)for(int k=0;k<K;k++)for(int d=0;d<n;d++)if(bin[f*n+d]>=lo[k]&&bin[f*n+d]<=hi[k])m[f][k].w[d>>6]|=1ull<<(d&63);
  job j={F,K,need,blocks,x,blk,m,lo,hi,start};
  for(int f=0;f<16;f++)j.pick[f]=-2,j.now[f]=-1;
  if(n>=need&&top(&j,&all,need)>start)walk(&j,&all,0);
  memcpy(pick,j.pick,F*sizeof(int));*nodes+=j.nodes;free(m);return j.best;
}
void many(int R,int D,int F,int K,const float *X,const int *bin,int *lo,int *hi,int need,int blocks,const double *start,double *best,int *pick,int64_t *nodes){
  #pragma omp parallel for schedule(dynamic,8)
  for(int r=0;r<R;r++){
    double x[256];int o[256],b[256*16],blk[256],n=0;
    for(int d=0;d<D;d++){float v=X[(int64_t)r*D+d];if(v==v)o[n++]=d;}
    for(int i=1;i<n;i++){int q=o[i],k=i-1;float v=X[(int64_t)r*D+q];while(k>=0&&X[(int64_t)r*D+o[k]]<v){o[k+1]=o[k];k--;}o[k+1]=q;}
    for(int i=0;i<n;i++){x[i]=X[(int64_t)r*D+o[i]];blk[i]=o[i]/4;for(int f=0;f<F;f++)b[f*n+i]=bin[f*D+o[i]];}
    int64_t c=0;best[r]=solve(n,F,K,x,b,blk,lo,hi,need,blocks,start[r],pick+(int64_t)r*F,&c);nodes[r]=c;
  }
}
"""


def engine():
    d = tempfile.mkdtemp()
    open(d + "/q.c", "w").write(C)
    subprocess.check_call(["gcc", "-O3", "-march=native", "-fopenmp", "-shared", "-fPIC", d + "/q.c", "-o", d + "/q.so"])
    return ctypes.CDLL(d + "/q.so")


def run(lib, X, bins, start, need=LISTS, blocks=BLOCKS, ranges=RANGES):
    """X: share rules by lists. Best market state of each share rule above its start, or pick -2 for none."""
    X, bins = np.ascontiguousarray(X, "float32"), np.ascontiguousarray(bins, "int32")
    R, D = X.shape
    F, lo, hi = len(bins), np.array([r[0] for r in ranges], "int32"), np.array([r[1] for r in ranges], "int32")
    best, pick, nodes, start = np.empty(R), np.empty((R, F), "int32"), np.empty(R, "int64"), np.ascontiguousarray(start, "float64")
    p = lambda a, t: a.ctypes.data_as(ctypes.POINTER(t))
    lib.many(R, D, F, len(ranges), p(X, ctypes.c_float), p(bins, ctypes.c_int), p(lo, ctypes.c_int), p(hi, ctypes.c_int), need, blocks,
             p(start, ctypes.c_double), p(best, ctypes.c_double), p(pick, ctypes.c_int), p(nodes, ctypes.c_int64))
    return best, pick, nodes


def inside(pick, bins, ranges=RANGES):
    ok = np.ones(bins.shape[1], bool)
    for f, k in enumerate(pick):
        if k >= 0:
            ok &= (bins[f] >= ranges[k][0]) & (bins[f] <= ranges[k][1])
    return ok


def check(cases=60):
    """Small enough to try every rule: three readings, 9,261 market states."""
    import itertools
    lib, rng = engine(), np.random.default_rng(3)
    for c in range(cases):
        D = int(rng.integers(60, 190))
        X = rng.normal(0, .08, (1, D)).astype("float32")
        X[0, rng.random(D) < .1] = np.nan
        bins = rng.integers(0, BINS, (3, D))
        want = -9.
        for t in itertools.product(range(len(RANGES)), repeat=3):
            k = inside(t, bins) & np.isfinite(X[0])
            if k.sum() >= LISTS and len(set(np.flatnonzero(k) // 4)) >= BLOCKS:
                want = max(want, float(X[0, k].astype(float).mean()))
        got, pick, _ = run(lib, X, bins, [-9.])
        k = inside(pick[0], bins) & np.isfinite(X[0])
        assert abs(got[0] - want) < 1e-6 and abs(float(X[0, k].astype(float).mean()) - want) < 1e-6, (c, got, want)
    print(cases, "cases agree with brute force")


def market(D, idx):
    base = D["mkt"].iloc[B.era(D, "search")]
    edges = {k: base[k].quantile(np.arange(1, BINS) / BINS).values for k in base}
    return edges, np.stack([np.searchsorted(edges[k], D["mkt"][k].values[idx], side="left") for k in base])


def climb(X, bins, rounds=3):
    """A quick good answer for each share rule, one reading at a time: only a mark to beat."""
    have, v = np.isfinite(X), np.nan_to_num(X).astype("float64")
    G = np.stack([(bins[f] >= lo) & (bins[f] <= hi) for f in range(len(bins)) for lo, hi in RANGES])
    ok, best = have.copy(), np.full(len(X), -9.)
    block = np.eye((X.shape[1] + 3) // 4, dtype="float32")[np.arange(X.shape[1]) // 4]
    for _ in range(rounds):
        n, s = ok.astype("float64") @ G.T, (v * ok) @ G.T
        a = np.where(n >= LISTS, s / np.maximum(n, 1), -9)
        k = a.argmax(axis=1)
        new = ok & G[k]
        wide = ((new.astype("float32") @ block) > 0).sum(axis=1) >= BLOCKS
        better = wide & (a.max(axis=1) > best)
        best, ok = np.where(better, a.max(axis=1), best), np.where(better[:, None], new, ok)
    return best


def search(D, lib, rng=None):
    c, trip = B.share_rules(D)
    a, b = B.era(D, "search"), B.era(D, "confirm")
    A, Z = B.baskets(D, a, c, trip, rng).T, B.baskets(D, b, c, trip, rng).T
    edges, ga = market(D, a)
    _, gb = market(D, b)
    if rng is not None:
        ga, gb = np.roll(ga, rng.integers(20, len(a) - 20), 1), np.roll(gb, rng.integers(20, len(b) - 20), 1)
    t0, first = time.time(), climb(A, ga)
    # Best prospects first: their exact answers lift the mark that the rest must beat. The 1,000 best are unchanged.
    best, pick, nodes = np.full(len(A), -9.), np.full((len(A), len(ga)), -2, "int32"), np.zeros(len(A), "int64")
    turn, floor = np.argsort(-first, kind="stable"), float(np.sort(first)[-KEEP])
    for s in range(0, len(turn), 1000):
        k = turn[s:s + 1000]
        best[k], pick[k], nodes[k] = run(lib, A[k], ga, np.maximum(first[k], floor) - 1e-9)
        floor = max(floor, float(np.sort(np.where(pick[:, 0] != -2, best, first))[-KEEP]))
    found = np.flatnonzero(pick[:, 0] != -2)
    order = found[np.argsort(-best[found], kind="stable")][:KEEP]
    later = [Z[r][inside(pick[r], gb) & np.isfinite(Z[r])] for r in order]
    n, m = np.array([len(x) for x in later]), np.array([x.mean() if len(x) else np.nan for x in later])
    low = np.where(n >= 10, np.minimum(best[order], m), -9)
    w = int(low.argmax())
    p = lambda v: round(100 * float(v), 2)
    def name(r):
        e = lambda k, i: f"{edges[k][i]:.3f}"
        out = []
        for k, g in zip(edges, pick[r]):
            if g >= 0:
                lo, hi = RANGES[g]
                out.append(k + (f" above {e(k, lo - 1)}" if lo else "") + (f" up to {e(k, hi)}" if hi < BINS - 1 else ""))
        return dict(share=[f"{D['names'][c[k][0]]} {'top' if c[k][1] else 'bottom'} {c[k][2]:.0%}" for k in trip[r]], market=out)
    res = dict(rules=len(trip) * len(RANGES) ** len(edges), groups_examined=int(nodes.sum()), seconds=round(time.time() - t0),
               best_found=p(best[order[0]]), best_later=None if not n[0] else p(m[0]), best_later_lists=int(n[0]), best_rule=name(order[0]),
               top_1000=dict(found=p(best[order].mean()), later=p(np.nanmean(m)), with_10_lists=int((n >= 10).sum())),
               any_share_confirm=p(D["fwd"][b][D["ok"][b]].mean()),
               winner=dict(name(order[w]), search=p(best[order[w]]), confirm=p(m[w]), confirm_lists=int(n[w])) if low[w] > -9 else None)
    return res, dict(trip=trip[int(order[w])], pick=pick[order[w]])


def main_search():
    D, lib = pd.read_pickle(B.CACHE), engine()
    real, win = search(D, lib)
    pd.to_pickle(win, WIN)
    print(json.dumps(real, indent=1), flush=True)
    luck = []
    for k in range(2):
        r, _ = search(D, lib, np.random.default_rng(200 + k))
        luck.append({q: r[q] for q in ("best_found", "best_later", "top_1000", "winner", "seconds")})
        print("scrambled", json.dumps(luck[-1]), flush=True)
    json.dump(dict(real=real, scrambled=luck), open(OUT, "w"), indent=1)


def final():
    D, w, saved = pd.read_pickle(B.CACHE), pd.read_pickle(WIN), json.load(open(OUT))
    c, _ = B.share_rules(D)
    idx = B.era(D, "final", 1)
    x, g = B.baskets(D, idx, c, [w["trip"]])[:, 0], inside(w["pick"], market(D, idx)[1])
    take, i = [], 0
    while i < len(idx):
        if g[i] and np.isfinite(x[i]):
            take.append(i); i += B.HOLD
        else:
            i += 1
    r, pool, q = x[take], x[np.isfinite(x)], lambda v: round(100 * float(v), 1)
    f = dict(baskets=len(r), share_rule_on_every_day=q(pool.mean()))
    if len(r):
        rng = np.random.default_rng(1)
        f.update(average=q(r.mean()), up=q((r > 0).mean()), at_10=q((r >= .10).mean()), worst=q(r.min()), best=q(r.max()),
                 p_against_random_dates=float((np.array([rng.choice(pool, len(r)).mean() for _ in range(5000)]) >= r.mean()).mean()),
                 list=[dict(signal=str(D["dates"][idx[k]].date()), net=q(x[k])) for k in take])
    saved["final"] = f
    saved["verdict"] = dict(minimum=bool(len(r) and (r >= .10).mean() >= .9), average=bool(len(r) and r.mean() >= .10),
                            edge=bool(len(r) and f["p_against_random_dates"] < .05))
    json.dump(saved, open(OUT, "w"), indent=1)
    print(json.dumps(dict(winner=saved["real"]["winner"], final=f, verdict=saved["verdict"]), indent=1))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("check", "search", "final"):
        a.add_argument("--" + k, action="store_true")
    a = a.parse_args()
    if a.check: check()
    if a.search: main_search()
    if a.final: final()
