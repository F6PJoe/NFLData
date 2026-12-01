"""Does the offensive rating need to know who's playing QB?

Joe, 2026-11-24: with backup and third-string QBs everywhere and the
Colts gutted at the deadline, should the offensive rating weight recent
games more? His cases: Baltimore better with Brissett the last two weeks,
the Colts far worse than their season line, Arizona unable to score.

An earlier test (backtest_recency.py) said blanket recency weighting
makes BOTH ratings worse. But that measured the average team, and the
caveat was written down at the time: if recency helps the handful of
teams whose situation actually changed and hurts the other 28, the
average looks exactly like that result.

So this splits the question. For each team-week, who started at QB is
known by Tuesday, so it's fair game as an input. Teams are split into:
  STABLE  -- the upcoming starter started every prior game
  CHANGED -- he didn't (new starter, injury return, benching)
and four ways of rating the offense are compared on each group:
  full      season-to-date EPA, shrunk to league average (column H today)
  recency   same, exponential half-life 4 weeks
  qb_only   only games the upcoming starter started, same shrinkage
  qb_blend  equal-weight rank blend of full + qb_only
Scored by Spearman against that team's ACTUAL offensive EPA next week.
"""
import numpy as np, pandas as pd
from scipy.stats import spearmanr
from fetch_nflverse_epa import fetch_pbp
from team_names import normalize

K = 350

def shrink(mean, n, league):
    return (mean * n + league * K) / (n + K)

rows = []
for yr in range(2021, 2026):
    p = fetch_pbp(yr, extra_cols=["passer_player_id", "game_id"])
    p = p[p["epa"].notna() & p["posteam"].notna()].copy()
    p["team"] = [normalize(t) for t in p["posteam"]]
    league = p["epa"].mean()

    # starter = QB with the most pass attempts for that team in that game
    att = (p[p["passer_player_id"].notna()]
           .groupby(["team", "week", "passer_player_id"]).size()
           .reset_index(name="n"))
    starter = (att.sort_values("n").groupby(["team", "week"]).tail(1)
               .set_index(["team", "week"])["passer_player_id"])

    for W in range(3, 17):
        nxt = W + 1
        wk = p[p["week"] == nxt]
        actual = wk.groupby("team")["epa"].agg(["mean", "size"])
        actual = actual[actual["size"] >= 20]
        early = p[p["week"] <= W]
        for t in actual.index:
            if (t, nxt) not in starter.index: continue
            qb = starter[(t, nxt)]
            e = early[early["team"] == t]
            if e.empty: continue
            # which prior weeks did this QB start?
            his = [w for w in e["week"].unique() if (t, w) in starter.index
                   and starter[(t, w)] == qb]
            stable = len(his) == e["week"].nunique()
            full = shrink(e["epa"].mean(), len(e), league)
            lam = 0.5 ** (1 / 4)
            w_ = lam ** (W - e["week"])
            rec = shrink(np.average(e["epa"], weights=w_), w_.sum(), league)
            eq = e[e["week"].isin(his)]
            qb_only = shrink(eq["epa"].mean(), len(eq), league) if len(eq) else league
            rows.append({"stable": stable, "full": full, "recency": rec,
                         "qb_only": qb_only, "actual": actual.loc[t, "mean"]})

df = pd.DataFrame(rows)
df["qb_blend"] = df["full"].rank(pct=True) + df["qb_only"].rank(pct=True)
for label, sub in (("STABLE  (same QB all year)", df[df.stable]),
                   ("CHANGED (different starter)", df[~df.stable]),
                   ("ALL", df)):
    print(f"\n{label}   n={len(sub):,}")
    for col in ("full", "recency", "qb_only", "qb_blend"):
        r = spearmanr(sub[col], sub["actual"]).correlation
        tag = "  <- column H today" if col == "full" else ""
        print(f"   {col:<10}{r:>7.3f}{tag}")
