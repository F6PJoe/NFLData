"""What should the Pressure column actually be?

Joe, 2026-11-24, after Sharp and the play-by-play disagreed by 21 ranks on
Arizona: he was never sure where to get pressure-rate-allowed when he
built this, and is open to changing it.

Column I today = the OPPONENT's season pressure rate allowed, charted by
Sharp Football, ranked 1 (allows least) to 32 (allows most). It is the
only scored column with no independent cross-check: F has the betting
market, J has 30+ analysts, G and H come from official play-by-play.
Sharp is one shop's subjective charting of hurries, and it correlates only
+0.43 with sacks+QB-hits from play-by-play on the same 32 teams.

Sharp can't be backtested -- they publish season-to-date only, so there is
no archive of what they said in week 8 of 2022. What CAN be tested is
whether the free play-by-play alternatives predict the thing the column is
a proxy for: a defense actually getting to the quarterback next week.

Target: the defense's sack rate (sacks per opponent dropback) in week W+1.
Candidates, all from prior weeks only:
  opp_prs_allowed   opponent's sack+hit rate allowed   <- column I's shape
  opp_sack_allowed  opponent's sack rate allowed
  own_sack_rate     the DEFENSE's own sack rate generated
  blend             equal-weight rank blend of the two best
Spearman, pooled 2021-25.
"""
import numpy as np, pandas as pd
from scipy.stats import spearmanr
from team_names import normalize

COLS = ["sack","qb_hit","qb_dropback","posteam","defteam","week"]
rows = []
for yr in range(2021, 2026):
    d = pd.read_csv(f"nflverse_data/play_by_play_{yr}.csv.gz", compression="gzip",
                    low_memory=False, usecols=COLS)
    d = d[d["posteam"].notna() & d["defteam"].notna() & (d["qb_dropback"] == 1)].copy()
    d["off"] = [normalize(t) for t in d["posteam"]]
    d["def"] = [normalize(t) for t in d["defteam"]]
    d["prs"] = ((d["sack"] == 1) | (d["qb_hit"] == 1)).astype(int)
    d["sk"] = (d["sack"] == 1).astype(int)
    for W in range(4, 17):
        nxt, early = W + 1, d[d["week"] <= W]
        if early.empty: continue
        oppprs = early.groupby("off")["prs"].mean()
        oppsk = early.groupby("off")["sk"].mean()
        ownsk = early.groupby("def")["sk"].mean()
        nx = d[d["week"] == nxt]
        g = nx.groupby(["def", "off"])["sk"].agg(["mean", "size"]).reset_index()
        for _, r in g[g["size"] >= 15].iterrows():
            if r["off"] not in oppprs.index or r["def"] not in ownsk.index: continue
            rows.append({"opp_prs_allowed": oppprs[r["off"]],
                         "opp_sack_allowed": oppsk[r["off"]],
                         "own_sack_rate": ownsk[r["def"]],
                         "actual": r["mean"]})
df = pd.DataFrame(rows)
print(f"{len(df):,} defense-games, 2021-25\n")
res = {}
for c in ("opp_prs_allowed", "opp_sack_allowed", "own_sack_rate"):
    res[c] = spearmanr(df[c], df["actual"]).correlation
    tag = "   <- column I's shape (via Sharp today)" if c == "opp_prs_allowed" else ""
    print(f"  {c:<20}{res[c]:>7.3f}{tag}")
best2 = sorted(res, key=res.get, reverse=True)[:2]
bl = df[best2[0]].rank(pct=True) + df[best2[1]].rank(pct=True)
print(f"  {'blend(' + '+'.join(b[:8] for b in best2) + ')':<20}"
      f"{spearmanr(bl, df['actual']).correlation:>7.3f}")
