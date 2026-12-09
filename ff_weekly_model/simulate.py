#!/usr/bin/env python3
"""Game simulator, STEP 1 -- calibrated floors and ceilings around the model's projections (2026-12-08).

Plan: SIMULATOR_PLAN.md. Joe: "Build the game simulator ... Start with step 1: fit the spreads from the backtest
results and give me calibrated floors and ceilings around the current projections, checked week by week. Don't
change anything live."

Step 1 leaves the model's projection (the average) untouched and fits how far real weeks land from it. For each
position, every percentile (5th ... 95th) of the actual half-PPR score is a straight line in the projection plus
player traits that widen or narrow the range:
  proj           the model's projection (spread grows with it)
  td_frac x proj share of the projection that is TDs -- TD-dependent players swing more
  ypt x proj     projected yards per target (WR/TE/RB receiving) -- big-play receivers swing more
  vol x proj     his OWN swing: mean |actual - projection| / projection over his earlier games in the backtest
                 (walk-forward: only games before this one; shrunk to the position's norm, VOL_K games)
Fit by quantile regression (pinball loss, scipy linprog / HiGHS). Percentiles are sorted after prediction so they
never cross. Nothing here is read by project.py, lock.py or any cloud step.

    python simulate.py --dumps <dir with base_<yr>.csv> --check          # leave-one-season-out calibration
    python simulate.py --dumps <dir> --year 2026 --week 14 --out <csv>   # floors / ceilings for a live week
"""
import argparse
import collections
import csv
import json
import math
import os

import numpy as np
from scipy.optimize import linprog

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
TAUS = (0.05, 0.10, 0.20, 0.30, 0.50, 0.70, 0.80, 0.90, 0.95)
POSITIONS = ("QB", "RB", "WR", "TE")
VOL_K = 6.0          # earlier games worth of the position's norm mixed into a player's own swing
MIN_PROJ_VOL = 3.0   # games projected under this do not count toward a player's own swing (noise)


def num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def td_points(r, sfx="_p"):
    return 6 * (num(r.get("rectd" + sfx)) + num(r.get("rushtd" + sfx))) + 4 * num(r.get("ptd" + sfx))


def load_dumps(folder, years):
    rows = []
    for y in years:
        fp = os.path.join(folder, f"base_{y}.csv")
        if not os.path.exists(fp):
            continue
        for r in csv.DictReader(open(fp, encoding="utf-8")):
            r["year"] = y
            rows.append(r)
    rows.sort(key=lambda r: (r["year"], int(r["week"])))
    return rows


def add_features(rows, history=None):
    """td_frac, ypt, vol on every row (in place). vol uses only the player's games BEFORE the row
    (history: extra earlier rows that only feed vol, e.g. the backtest when scoring a live week)."""
    past = collections.defaultdict(list)          # pid -> [(year, week, |act - proj| / proj)]
    norm = collections.defaultdict(list)          # pos -> same, everyone
    events = [(r["year"], int(r["week"]), 0, r) for r in (history or [])] + \
             [(r["year"], int(r["week"]), 1, r) for r in rows]
    events.sort(key=lambda e: (e[0], e[1], e[2]))
    i = 0
    while i < len(events):
        j = i
        while j < len(events) and events[j][:2] == events[i][:2]:
            j += 1
        block = events[i:j]
        for _, _, kind, r in block:               # features from games strictly before this week
            if kind != 1:
                continue
            p = num(r["proj"])
            r["td_frac"] = min(td_points(r) / p, 1.0) if p > 0 else 0.0
            tg = num(r.get("tgt_p"))
            r["ypt"] = num(r.get("recyd_p")) / tg if tg > 0.5 else 0.0
            nm = norm[r["pos"]]
            n_mean = sum(nm[-2000:]) / len(nm[-2000:]) if nm else 0.6
            own = past[r["player_id"]]
            r["vol"] = (sum(own) + VOL_K * n_mean) / (len(own) + VOL_K) / n_mean if n_mean else 1.0
        for _, _, _, r in block:                  # then this week's results join the history
            p, a = num(r["proj"]), num(r.get("actual"), None) if r.get("actual") not in (None, "") else None
            if a is None or p < MIN_PROJ_VOL:
                continue
            x = abs(a - p) / p
            past[r["player_id"]].append(x)
            norm[r["pos"]].append(x)
        i = j
    return rows


FEATS = os.environ.get("SIM_FEATS", "curve").split(",")   # any of: curve, td, vol, ypt, tgt


def design(rows, pos):
    """[1, proj] + the FEATS terms. curve = sqrt(proj) (the spread bends at the top); tgt = projected targets
    (volume certainty) x proj / 10."""
    out = []
    for r in rows:
        p = num(r["proj"])
        v = [1.0, p]
        if "curve" in FEATS:
            v.append(math.sqrt(max(p, 0.0)))
        if "td" in FEATS:
            v.append(p * r["td_frac"])
        if "vol" in FEATS:
            v.append(p * r["vol"])
        if "ypt" in FEATS and pos in ("WR", "TE", "RB"):
            v.append(p * min(r["ypt"], 20.0) / 10.0)
        if "tgt" in FEATS and pos in ("WR", "TE", "RB"):
            v.append(p * num(r.get("tgt_p")) / 10.0)
        out.append(v)
    return np.array(out)


def qfit(X, y, tau):
    n, k = X.shape
    c = np.concatenate([np.zeros(k), tau * np.ones(n), (1 - tau) * np.ones(n)])
    A = np.hstack([X, np.eye(n), -np.eye(n)]) if n <= 3000 else None
    if A is None:                                 # sparse for big fits
        from scipy.sparse import hstack, identity, csr_matrix
        A = hstack([csr_matrix(X), identity(n), -identity(n)]).tocsr()
    bounds = [(None, None)] * k + [(0, None)] * (2 * n)
    res = linprog(c, A_eq=A, b_eq=y, bounds=bounds, method="highs")
    return res.x[:k]


def fit(rows):
    """{pos: {tau: coefs}} from rows with an actual score."""
    model = {}
    for pos in POSITIONS:
        rs = [r for r in rows if r["pos"] == pos and r.get("actual") not in (None, "")]
        if len(rs) < 200:
            continue
        X, y = design(rs, pos), np.array([num(r["actual"]) for r in rs])
        model[pos] = {str(t): qfit(X, y, t).tolist() for t in TAUS}
    return model


def predict(model, rows):
    """rows -> {tau: quantile} on each row (r['q']), sorted so they never cross."""
    for pos in POSITIONS:
        rs = [r for r in rows if r["pos"] == pos]
        if not rs or pos not in model:
            continue
        X = design(rs, pos)
        Q = np.column_stack([X @ np.array(model[pos][str(t)]) for t in TAUS])
        Q = np.sort(Q, axis=1)
        for r, q in zip(rs, Q):
            r["q"] = dict(zip(TAUS, q.tolist()))
    return rows


def p_above(q, line):
    """P(score >= line) from the percentile grid (linear between the fitted percentiles)."""
    xs = [q[t] for t in TAUS]
    if line <= xs[0]:
        return 1 - TAUS[0] * max(0.0, line / xs[0]) if xs[0] > 0 else 1 - TAUS[0]
    if line >= xs[-1]:
        return (1 - TAUS[-1]) * math.exp(-(line - xs[-1]) / max(xs[-1] - xs[-3], 1.0))
    for (t0, x0), (t1, x1) in zip(zip(TAUS, xs), zip(TAUS[1:], xs[1:])):
        if x0 <= line <= x1:
            return 1 - (t0 + (t1 - t0) * ((line - x0) / (x1 - x0) if x1 > x0 else 0))
    return 0.0


def pinball(rows, base=None):
    tot = 0.0
    for r in rows:
        a = num(r["actual"])
        q = r["q"] if base is None else r[base]
        for t in TAUS:
            d = a - q[t]
            tot += max(t * d, (t - 1) * d)
    return tot / len(rows)


def check(rows, years):
    """Leave-one-season-out: fit on the other seasons, score this one. Prints coverage + week-by-week."""
    out = []
    for y in years:
        train = [r for r in rows if r["year"] != y]
        test = [dict(r) for r in rows if r["year"] == y]
        m = fit(train)
        predict(m, test)
        global FEATS
        keep, FEATS = FEATS, []                                       # projection-only spread to compare
        base_rows = [dict(r) for r in test]
        predict(fit(train), base_rows)
        FEATS = keep
        for r, b in zip(test, base_rows):
            r["qb"] = b["q"]
        out += test
    return out


def coverage_table(rows, label):
    rel = [r for r in rows if num(r["proj"]) >= 5]
    print(f"\n{label}: share of weeks BELOW each percentile (should equal the percentile)  [players projected 5+]")
    print(f"  {'group':22}{'n':>6}" + "".join(f"{int(t*100):>6}" for t in TAUS) + f"{'pinball':>9}{'proj-only':>10}")
    groups = [("ALL", lambda r: True)] + [(p, lambda r, p=p: r["pos"] == p) for p in POSITIONS] + [
        ("proj 5-10", lambda r: 5 <= num(r["proj"]) < 10), ("proj 10-15", lambda r: 10 <= num(r["proj"]) < 15),
        ("proj 15+", lambda r: num(r["proj"]) >= 15),
        ("TD-heavy (td 45%+)", lambda r: r["td_frac"] >= 0.45), ("own swing high (vol 1.2+)", lambda r: r["vol"] >= 1.2),
        ("own swing low (vol <.85)", lambda r: r["vol"] < 0.85)]
    for g, f in groups:
        s = [r for r in rel if f(r)]
        if len(s) < 30:
            continue
        cov = [np.mean([num(r["actual"]) < r["q"][t] for r in s]) for t in TAUS]
        print(f"  {g:22}{len(s):6}" + "".join(f"{c:6.2f}" for c in cov) + f"{pinball(s):9.3f}{pinball(s, 'qb'):10.3f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dumps", required=True, help="folder with base_<yr>.csv backtest dumps (project.py --dump)")
    ap.add_argument("--years", default="2023,2024,2025,2026")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--year", type=int)
    ap.add_argument("--week", type=int)
    ap.add_argument("--proj", help="live projections csv (default data/projections_<yr>_wk<NN>.csv)")
    ap.add_argument("--out")
    a = ap.parse_args()
    years = [int(y) for y in a.years.split(",")]
    rows = add_features(load_dumps(a.dumps, years))
    if a.check:
        res = check(rows, years)
        for y in years:
            coverage_table([r for r in res if r["year"] == y], f"{y} (fit on the other seasons)")
        coverage_table(res, "ALL SEASONS")
        return
    # live week: fit on everything, features from the backtest history
    m = fit(rows)
    fp = a.proj or os.path.join(DATA, f"projections_{a.year}_wk{a.week:02d}.csv")
    live = []
    for r in csv.DictReader(open(fp, encoding="utf-8")):
        if r["pos"] not in POSITIONS:
            continue
        live.append(dict(player_id=r["player_id"], player=r["player"], pos=r["pos"], team=r["team"], year=a.year,
                         week=str(a.week), proj=r["half_ppr"], tgt_p=r["targets"], recyd_p=r["rec_yds"],
                         rectd_p=r["rec_td"], rushtd_p=r["rush_td"], ptd_p=r["pass_td"], actual=""))
    add_features(live, history=rows)
    predict(m, live)
    live.sort(key=lambda r: -num(r["proj"]))
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["player_id", "player", "pos", "team", "proj", "floor_p20", "p10", "median", "ceiling_p80", "p90",
                    "p95", "chance_15plus", "chance_20plus", "chance_25plus"])
        for r in live:
            q = r["q"]
            w.writerow([r["player_id"], r["player"], r["pos"], r["team"], round(num(r["proj"]), 1),
                        round(q[0.2], 1), round(q[0.1], 1), round(q[0.5], 1), round(q[0.8], 1), round(q[0.9], 1),
                        round(q[0.95], 1), round(p_above(q, 15), 2), round(p_above(q, 20), 2), round(p_above(q, 25), 2)])
    # (TD share / own swing are not written: tested 2026-12-08, they do not change the ranges -- SIMULATOR_PLAN.md)
    json.dump(m, open(os.path.splitext(a.out)[0] + "_coef.json", "w"), indent=1)
    print(f"  wrote {len(live)} players -> {a.out}")


if __name__ == "__main__":
    main()
