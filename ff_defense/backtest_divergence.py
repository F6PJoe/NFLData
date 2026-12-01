"""Does recency weighting pay off in the TAIL -- when recent form has
sharply diverged from the season line?

Joe, 2026-11-24. Arizona traded Brissett and started three QBs in three
weeks: season offensive EPA ranks them 25th, their last three weeks rank
them 32nd. Column H votes 25. He asked whether the rating should weight
recent games more.

backtest_recency.py said no (blanket recency hurts both columns).
backtest_qb_change.py said the gain on QB-change teams is +0.012, inside
the noise, and smaller than the loss on stable teams. But both measured
AVERAGES, and Arizona isn't average -- it's the tail.

So: split team-weeks by how far the recent rating has moved from the
season rating (|rank(last 3 wks) - rank(season)|) and ask, inside each
bucket, whether recency weighting predicts next week better. If the gain
is concentrated in the tail, a targeted rule is justified. If it's flat
or negative even there, the season rating stays as it is.

Scored the same way throughout: Spearman against the team's ACTUAL
offensive EPA/play the following week, 2021-25.
"""
import numpy as np, pandas as pd
from scipy.stats import spearmanr
from fetch_nflverse_epa import fetch_pbp
from team_names import normalize

K = 350
rows = []
for yr in range(2021, 2026):
    p = fetch_pbp(yr)
    p = p[p["epa"].notna() & p["posteam"].notna()].copy()
    p["team"] = [normalize(t) for t in p["posteam"]]
    league = p["epa"].mean()
    for W in range(4, 17):
        nxt = W + 1
        a = p[p["week"] == nxt].groupby("team")["epa"].agg(["mean", "size"])
        a = a[a["size"] >= 20]
        early = p[p["week"] <= W]
        recent = early[early["week"] > W - 3]
        if recent.empty: continue
        se = early.groupby("team")["epa"].agg(["mean", "size"])
        season = ((se["mean"] * se["size"] + league * K) / (se["size"] + K))
        re_ = recent.groupby("team")["epa"].agg(["mean", "size"])
        recent_r = ((re_["mean"] * re_["size"] + league * K) / (re_["size"] + K))
        s_rank, r_rank = season.rank(ascending=False), recent_r.rank(ascending=False)
        lam = 0.5 ** (1 / 4)
        for t in a.index:
            if t not in season.index or t not in recent_r.index: continue
            e = early[early["team"] == t]
            w_ = lam ** (W - e["week"])
            wtd = (np.average(e["epa"], weights=w_) * w_.sum() + league * K) / (w_.sum() + K)
            rows.append({"gap": abs(r_rank[t] - s_rank[t]),
                         "season": season[t], "recency": wtd,
                         "recent_only": recent_r[t], "actual": a.loc[t, "mean"]})

df = pd.DataFrame(rows)
qs = df["gap"].quantile([.5, .8, .95])
buckets = [("gap 0-50th  (steady)", df[df.gap <= qs[.5]]),
           ("gap 50-80th", df[(df.gap > qs[.5]) & (df.gap <= qs[.8])]),
           ("gap 80-95th", df[(df.gap > qs[.8]) & (df.gap <= qs[.95])]),
           ("gap 95th+   (the Arizona tail)", df[df.gap > qs[.95]])]
print(f"divergence = |recent-3wk rank - season rank|; "
      f"cutoffs {qs[.5]:.0f} / {qs[.8]:.0f} / {qs[.95]:.0f} ranks\n")
print(f"{'bucket':<32}{'n':>6}{'season':>9}{'recency':>9}{'recent':>9}{'best':>12}")
for lbl, sub in buckets:
    if len(sub) < 40: continue
    r = {c: spearmanr(sub[c], sub["actual"]).correlation
         for c in ("season", "recency", "recent_only")}
    best = max(r, key=r.get)
    print(f"{lbl:<32}{len(sub):>6}{r['season']:>9.3f}{r['recency']:>9.3f}"
          f"{r['recent_only']:>9.3f}{best:>12}")
