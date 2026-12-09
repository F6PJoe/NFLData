#!/usr/bin/env python3
"""Game simulator, STEP 2 -- game flow (2026-12-08). Plan: SIMULATOR_PLAN.md. Joe: "yes go with step 2".

For every game, draw N final scores around the Vegas line: the team's margin d ~ Normal(expected margin, SD_D) and the
game total t ~ Normal(total line, SD_T) (the spreads of real results around the line, fit from games.csv; margin and
total nearly independent, corr .02). Both teams share each draw (one team's +7 is the other's -7).

Each player's stats respond to each simulated game through a curve fitted for his ROLE and STAT (QB / lead RB, 12+
projected carries / other RB / top WR, 6.5+ projected targets / other WR / TE x targets, catches, yards, TDs,
carries, attempts ...): actual = projection x (1 + b . x), with
    x = [dd, dd^2, dt, dt^2, s, s^2, s*dd, T, T^2, T*dt]     dd = (margin - expected margin)/10, dt = (total - line)/10,
                                                             s = expected margin/10, T = (total line - 44)/10
fitted on the model's walk-forward backtest (what the model projected vs what happened). The s / T terms catch what
the model misses about the EXPECTED game (big favourites' QBs run less, lead backs on favourites score more ...); the
dd / dt terms are the game flow -- what happens to his line when the game goes some other way than expected, and the
squares are where flow can move an AVERAGE (blowouts both ways).

The simulated stat line is the average over the draws; points are rebuilt from it (half PPR). The model's projection
itself is untouched -- this is scored beside it. Nothing here is read by project.py, lock.py or any cloud step.

    python sim_game.py --dumps <dir with base_<yr>.csv> --check          # leave-one-season-out vs the model
"""
import argparse
import collections
import csv
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
W = {"tgt": 0.0, "rec": 0.5, "recyd": 0.1, "rectd": 6.0, "car": 0.0, "rushyd": 0.1, "rushtd": 6.0,
     "patt": 0.0, "pyds": 0.04, "ptd": 4.0, "int": -2.0}
STATS = {"QB": ["patt", "pyds", "ptd", "int", "car", "rushyd", "rushtd"],
         "RB lead": ["car", "rushyd", "rushtd", "tgt", "rec", "recyd", "rectd"],
         "RB other": ["car", "rushyd", "rushtd", "tgt", "rec", "recyd", "rectd"],
         "WR top": ["tgt", "rec", "recyd", "rectd"], "WR other": ["tgt", "rec", "recyd", "rectd"],
         "TE": ["tgt", "rec", "recyd", "rectd"]}
N_SIM = int(os.environ.get("SIM_N", "4000"))
RIDGE = float(os.environ.get("SIM_RIDGE", "50"))
TERMS = os.environ.get("SIM_TERMS", "flow,expect").split(",")    # flow = dd/dt terms; expect = s/T terms
# SIM_ONLY "QB:patt/pyds,RB lead:rushtd": only these role-stats take the simulated mean (test); blank = all
ONLY = {tuple(x.split(":")[0:1]) + (st,) for x in os.environ.get("SIM_ONLY", "").split(",") if x
        for st in x.split(":")[1].split("/")}


def num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def role(r):
    p = r["pos"]
    if p == "RB":
        return "RB lead" if num(r.get("car_p")) >= 12 else "RB other"
    if p == "WR":
        return "WR top" if num(r.get("tgt_p")) >= 6.5 else "WR other"
    return p if p in ("QB", "TE") else None


def games():
    """(season, week, team) -> (expected margin, total line, real margin or None, real total or None)."""
    out = {}
    for r in csv.DictReader(open(os.path.join(DATA, "games.csv"), encoding="utf-8")):
        if r.get("game_type") != "REG" or not r.get("spread_line") or not r.get("total_line"):
            continue
        s, T = float(r["spread_line"]), float(r["total_line"])
        played = r.get("home_score") not in ("", None)
        h, a = (float(r["home_score"]), float(r["away_score"])) if played else (None, None)
        out[(r["season"], r["week"], r["home_team"])] = (s, T, h - a if played else None, h + a if played else None, r["game_id"], 1)
        out[(r["season"], r["week"], r["away_team"])] = (-s, T, a - h if played else None, h + a if played else None, r["game_id"], -1)
    return out


def feats(dd, dt, s, T):
    """the x vector (arrays allowed for dd / dt)."""
    cols = []
    if "flow" in TERMS:
        cols += [dd, dd * dd, dt, dt * dt]
    if "expect" in TERMS:
        one = np.ones_like(dd) if isinstance(dd, np.ndarray) else 1.0
        cols += [s * one, s * s * one]
    if "flow" in TERMS:
        cols += [s * dd]
    if "expect" in TERMS:
        one = np.ones_like(dd) if isinstance(dd, np.ndarray) else 1.0
        cols += [T * one, T * T * one]
    if "flow" in TERMS:
        cols += [T * dt]
    return cols


def load(folder, years):
    G = games()
    rows = []
    for y in years:
        fp = os.path.join(folder, f"base_{y}.csv")
        if not os.path.exists(fp):
            continue
        for r in csv.DictReader(open(fp, encoding="utf-8")):
            g = G.get((str(y), r["week"], r["team"]))
            rl = role(r)
            if not g or rl is None:
                continue
            r.update(year=y, role=rl, s=g[0] / 10, T=(g[1] - 44) / 10, gid=g[4], side=g[5],
                     dd=(g[2] - g[0]) / 10 if g[2] is not None else None,
                     dt=(g[3] - g[1]) / 10 if g[3] is not None else None)
            rows.append(r)
    return rows


def fit(rows):
    """{(role, stat): b} by ridge least squares on actual - proj = proj x (b . x)."""
    out = {}
    for rl, stats in STATS.items():
        rs = [r for r in rows if r["role"] == rl and r["dd"] is not None]
        for st in stats:
            p = np.array([num(r[st + "_p"]) for r in rs])
            a = np.array([num(r[st + "_a"]) for r in rs])
            m = p > 0.02
            if m.sum() < 100:
                continue
            X = np.column_stack([np.array(c) for c in feats(np.array([r["dd"] for r in rs]), np.array([r["dt"] for r in rs]),
                                                               np.array([r["s"] for r in rs]), np.array([r["T"] for r in rs]))])
            Xp = X[m] * p[m][:, None]
            y = a[m] - p[m]
            k = Xp.shape[1]
            out[(rl, st)] = np.linalg.solve(Xp.T @ Xp + RIDGE * np.eye(k), Xp.T @ y)
    return out


def sd_flow(rows):
    dd = np.array([r["dd"] for r in rows if r["dd"] is not None and r["role"] == "QB"])
    dt = np.array([r["dt"] for r in rows if r["dt"] is not None and r["role"] == "QB"])
    return float(dd.std()), float(dt.std())


def simulate(model, rows, sdd, sdt, seed=7):
    """r['sim'] = {stat: simulated mean}, r['sim_pts'] (in place). One set of draws per game, shared by both teams."""
    rng = np.random.default_rng(seed)
    draws = {}
    for r in rows:
        if r["gid"] not in draws:
            draws[r["gid"]] = (rng.standard_normal(N_SIM) * sdd, rng.standard_normal(N_SIM) * sdt)
        zd, zt = draws[r["gid"]]
        dd, dt = zd * r["side"], zt                   # home margin deviation; the away team sees its negative
        X = feats(dd, dt, r["s"], r["T"])
        sim = {}
        for st in STATS[r["role"]]:
            b = model.get((r["role"], st))
            p = num(r[st + "_p"])
            if b is None or p <= 0 or (ONLY and (r["role"], st) not in ONLY):
                sim[st] = p
                continue
            mult = 1 + sum(bi * xi for bi, xi in zip(b, X))
            sim[st] = p * float(np.clip(mult, 0.0, 4.0).mean())
        r["sim"] = sim
        r["sim_pts"] = num(r["proj"]) + sum(W[st] * (sim[st] - num(r[st + "_p"])) for st in sim)
    return rows


def check(rows, years):
    res = []
    for y in years:
        tr = [r for r in rows if r["year"] != y]
        te = [dict(r) for r in rows if r["year"] == y]
        sdd, sdt = sd_flow(tr)
        simulate(fit(tr), te, sdd, sdt)
        res += te
    rmse = lambda v: math.sqrt(sum(v) / len(v)) if v else float("nan")
    print(f"simulated average vs the model's projection, leave-one-season-out (SIM_TERMS={','.join(TERMS)}, ridge {RIDGE:g})")
    print(f"  change in points RMSE (negative = simulation more accurate)")
    print(f"  {'':8}" + "".join(f"{y:>10}" for y in years) + f"{'model 2026':>12}")
    for pos in ("ALL", "QB", "RB", "WR", "TE"):
        line = []
        for y in years:
            s = [r for r in res if r["year"] == y and (pos == "ALL" or r["pos"] == pos)]
            line.append(rmse([(r["sim_pts"] - num(r["actual"])) ** 2 for r in s]) - rmse([(num(r["proj"]) - num(r["actual"])) ** 2 for r in s]))
        b26 = rmse([(num(r["proj"]) - num(r["actual"])) ** 2 for r in res if r["year"] == years[-1] and (pos == "ALL" or r["pos"] == pos)])
        print(f"  {pos:8}" + "".join(f"{x:+10.4f}" for x in line) + f"{b26:12.3f}")
    print("\n  stat lines: change in RMSE per stat (negative = simulation more accurate)")
    labs = [("pass att", "patt", ("QB",)), ("pass yds", "pyds", ("QB",)), ("pass TD", "ptd", ("QB",)), ("QB carries", "car", ("QB",)),
            ("QB rush yds", "rushyd", ("QB",)), ("RB carries", "car", ("RB",)), ("RB rush yds", "rushyd", ("RB",)),
            ("RB rush TD", "rushtd", ("RB",)), ("targets", "tgt", ("WR", "TE", "RB")), ("receptions", "rec", ("WR", "TE", "RB")),
            ("rec yds", "recyd", ("WR", "TE", "RB")), ("rec TD", "rectd", ("WR", "TE", "RB"))]
    for lab, st, ps in labs:
        line = []
        for y in years:
            s = [r for r in res if r["year"] == y and r["pos"] in ps and st in r["sim"]]
            line.append(rmse([(r["sim"][st] - num(r[st + "_a"])) ** 2 for r in s]) - rmse([(num(r[st + "_p"]) - num(r[st + "_a"])) ** 2 for r in s]))
        print(f"  {lab:12}" + "".join(f"{x:+10.3f}" for x in line))
    y = years[-1]
    print(f"\n  {y} week by week, change in points RMSE:")
    wk = collections.defaultdict(list)
    for r in res:
        if r["year"] == y:
            wk[int(r["week"])].append(r)
    print("   " + "  ".join(f"wk{w} {rmse([(r['sim_pts'] - num(r['actual'])) ** 2 for r in wk[w]]) - rmse([(num(r['proj']) - num(r['actual'])) ** 2 for r in wk[w]]):+.3f}" for w in sorted(wk)))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dumps", required=True)
    ap.add_argument("--years", default="2023,2024,2025,2026")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    years = [int(y) for y in a.years.split(",")]
    rows = load(a.dumps, years)
    if a.check:
        check(rows, years)


if __name__ == "__main__":
    main()
