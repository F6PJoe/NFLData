#!/usr/bin/env python3
"""Backtest check of the drive-by-drive engine (sim_engine.py) on the model's walk-forward dumps (2026-12-08).

1. ranges: share of weeks below each simulated percentile (players projected 5+), pinball loss vs step 1's fitted
   ranges (simulate.py, leave-one-season-out) -- the engine has to be at least as well calibrated.
2. game realism: spread of simulated margins / totals vs real results around the line (13.6 / 12.8).
3. links: correlation of (actual - projection) between teammates / opponents in real games vs the same pairs'
   correlation inside the simulated games (QB-WR1, QB-TE1, QB-RB1, WR1-WR2, RB1-RB2, QB-opposing QB, WR1-opp WR1).
"""
import collections
import os
import sys

import numpy as np

import sim_engine as E
import simulate as S1

TAUS = S1.TAUS


def run(dumps, years):
    lines = E.games_lines()
    all1 = S1.add_features(S1.load_dumps(dumps, [2023] + years))
    q1 = {}
    for y in years:                                   # step-1 ranges, leave-one-season-out
        te = [dict(r) for r in all1 if r["year"] == y]
        S1.predict(S1.fit([r for r in all1 if r["year"] != y]), te)
        for r in te:
            q1[(y, r["week"], r["player_id"])] = r["q"]
    recs, pairs_act, pairs_sim, gsd = [], collections.defaultdict(list), collections.defaultdict(list), []
    for y in years:
        rows = E.dump_rows(os.path.join(dumps, f"base_{y}.csv"))
        weeks = sorted({int(r["week"]) for r in rows})
        for w in weeks:
            wr = [r for r in rows if int(r["week"]) == w]
            res = E.run_week(wr, y, w, lines)
            for gid, g in res.pop("_games").items():
                gsd.append((g["margin"].std(), g["total"].std()))
            by_team = collections.defaultdict(list)
            for r in wr:
                if r["player_id"] in res:
                    sims = res[r["player_id"]]["pts"]
                    shift = E.num(r["proj"]) - sims.mean()
                    qs = {t: float(np.quantile(sims, t)) + shift for t in TAUS}
                    recs.append(dict(y=y, w=w, pos=r["pos"], proj=E.num(r["proj"]), act=E.num(r["actual"]),
                                     q=qs, q1=q1.get((y, r["week"], r["player_id"]))))
                    by_team[r["team"]].append(r)
            # links
            opp = {}
            for (s_, wk_, tm), (gid, side, _) in lines.items():
                if s_ == str(y) and wk_ == str(w):
                    opp.setdefault(gid, {})[side] = tm
            def top(tm, pos, k=0):
                ps = sorted([r for r in by_team.get(tm, []) if r["pos"] == pos], key=lambda r: -E.num(r["proj"]))
                return ps[k] if len(ps) > k and E.num(ps[k]["proj"]) >= 4 else None
            for gid, sides in opp.items():
                if len(sides) < 2:
                    continue
                for i in (0, 1):
                    tm, ot = sides[i], sides[1 - i]
                    cand = {"QB-WR1": (top(tm, "QB"), top(tm, "WR")), "QB-TE1": (top(tm, "QB"), top(tm, "TE")),
                            "QB-RB1": (top(tm, "QB"), top(tm, "RB")), "WR1-WR2": (top(tm, "WR"), top(tm, "WR", 1)),
                            "RB1-RB2": (top(tm, "RB"), top(tm, "RB", 1)), "WR1-opp WR1": (top(tm, "WR"), top(ot, "WR"))}
                    if i == 0:
                        cand["QB-opp QB"] = (top(tm, "QB"), top(ot, "QB"))
                    for k, (a, b) in cand.items():
                        if a is None or b is None:
                            continue
                        pairs_act[k].append((E.num(a["actual"]) - E.num(a["proj"]), E.num(b["actual"]) - E.num(b["proj"])))
                        pairs_sim[k].append(float(np.corrcoef(res[a["player_id"]]["pts"], res[b["player_id"]]["pts"])[0, 1]))
            print(f"  {y} wk{w}: {len(wr)} players", flush=True)
    rel = [r for r in recs if r["proj"] >= 5]
    print("\nRANGES (players projected 5+): share of weeks below each percentile -- should equal the percentile")
    print(f"  {'group':10}{'n':>6}" + "".join(f"{int(t*100):>6}" for t in TAUS) + f"{'pinball':>9}{'step 1':>8}")
    def pin(rs, key):
        tot = 0.0
        for r in rs:
            for t in TAUS:
                d = r["act"] - r[key][t]
                tot += max(t * d, (t - 1) * d)
        return tot / len(rs)
    for g, f in [("ALL", lambda r: True)] + [(p, lambda r, p=p: r["pos"] == p) for p in ("QB", "RB", "WR", "TE")] + \
            [(str(y), lambda r, y=y: r["y"] == y) for y in years]:
        s = [r for r in rel if f(r) and r["q1"]]
        cov = [np.mean([r["act"] < r["q"][t] for r in s]) for t in TAUS]
        print(f"  {g:10}{len(s):6}" + "".join(f"{c:6.2f}" for c in cov) + f"{pin(s, 'q'):9.3f}{pin(s, 'q1'):8.3f}")
    print("\n  2026 week by week: below floor (p20) / above ceiling (p80)")
    print("   " + "  ".join(f"wk{w} {np.mean([r['act'] < r['q'][0.2] for r in rel if r['y'] == years[-1] and r['w'] == w]):.2f}/"
                            f"{np.mean([r['act'] > r['q'][0.8] for r in rel if r['y'] == years[-1] and r['w'] == w]):.2f}"
                            for w in sorted({r['w'] for r in rel if r['y'] == years[-1]})))
    m, t = np.mean([g[0] for g in gsd]), np.mean([g[1] for g in gsd])
    print(f"\nGAME REALISM: simulated margin sd {m:.1f} (real 13.6), total sd {t:.1f} (real 12.8)")
    print("\nLINKS: correlation of the two players' scores -- real games (actual - projection) vs inside the simulation")
    for k in ("QB-WR1", "QB-TE1", "QB-RB1", "WR1-WR2", "RB1-RB2", "QB-opp QB", "WR1-opp WR1"):
        a = np.array(pairs_act[k])
        if len(a) < 30:
            continue
        print(f"  {k:12} n {len(a):5}   real {np.corrcoef(a[:, 0], a[:, 1])[0, 1]:+.2f}   simulated {np.mean(pairs_sim[k]):+.2f}")


if __name__ == "__main__":
    run(sys.argv[1], [int(y) for y in (sys.argv[2] if len(sys.argv) > 2 else "2024,2025,2026").split(",")])
