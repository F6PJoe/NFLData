# Settings tested and switched off -- removed from project.py 2026-10-28

Kept as a record of what was tried, why, and what the backtest said. Each entry is the
comment block and the setting as they stood in project.py before the cleanup (Joe,
2026-10-28: "do we need to simplify things"). Re-adding one means re-testing it with
baseline_guard.py under the adoption rule (net gain over 2024-26, 2026 not worse).

Also switched off on 2026-10-28 by the rule-by-rule switch-off test (removing each was
a net gain or zero): NEWS_EXIT_FRAC (news-reported exits), QB_CARRIES_TO_RBS,
K_QB_INT (per-QB interception rate), QB_OWN_CARRIES (QB carries from his own history;
removing it improved QB RMSE by .021 over three seasons).

## QBR_STARTER_ONLY
```
QBR_STARTER_ONLY = False
```

## PRIOR_SHARE_SEASONS
```
PRIOR_SHARE_SEASONS = 1   # 2-3 TESTED, worse (5.371 -> 5.376)
```

## PRIOR_SHARE_POS
```
# Positions the older seasons apply to (None = all). Added 2026-10-13 for
# Joe's down-year stars (Jefferson, Nabers): the September test was every
# position at once. WR-only TESTED 2026-10-13, not adopted: the down-year
# group (top-12 two years ago, not last year) 2026 wks 2-5 bias -0.84 -> -0.44,
# but WR RMSE 5.238 -> 5.272 in 2026 (2025 4.987 -> 4.979, 2024 flat) -- the
# older season holds back the risers. 3 seasons worse still. Efficiency the
# same way (EFF_HIST_SEASONS 2-3, WR only): 2024 better, 2025-26 worse.
PRIOR_SHARE_POS = None
```

## TEAM_PRIOR_W_PLAYS
```
TEAM_PRIOR_W_PLAYS = 0.0
```

## TD_CONC_REC
```
# Receiving-TD concentration (2026-09-26). Top WRs/TEs were right on targets
# and yards (more accurate than ESPN, 2024-25) but 0.06 TDs/gm LOW. 1.15 closes
# most of it (+0.063 -> +0.026 in 2024, +0.060 -> +0.017 in 2025) at no RMSE
# cost (2024 5.435 -> 5.435, 2025 5.319 -> 5.321); 1.3+ overshoots and hurts.
TD_CONC_REC = 1.0   # 1.15 until 2026-09-30; REC_TD_POS_EXP now carries this
```

## TGT_CONC
```
# Target concentration: star WR targets ran slightly low both seasons (-0.1,
# -0.8/gm for WRs averaging 15+). Shares ^ exponent, renormalised per team.
TGT_CONC = 1.0
```

## LG_TD_SPLIT_K
```
# IN-SEASON LEAGUE RATES (2026-09-30). Every league constant -- the pass/rush
# split of a team's touchdowns, and each position's yards per carry, catch
# rate, yards per target and TD rates that every player is shrunk toward --
# came from LAST season and never learned from this one. 2026 wks 1-3: RB
# rushing TDs 0.57 per team-game against 0.70 in 2024-25, YPC 4.13 vs 4.35,
# passing TDs 1.65 vs 1.48 -- RBs projected +1.55 pts too high with carries
# exactly right. Each rate is blended with last season's by team-games played
# this season (K = team-games of weight on last season; None = off).
LG_TD_SPLIT_K = None
```

## PASS_CAL_K
```
# SELF-CALIBRATING PASS VOLUME (2026-10-06): after each week, league pass
# attempts we projected vs what teams threw. Every team's pass attempts (and
# targets) are scaled by that ratio, shrunk toward 1 by team-games:
# n / (n + PASS_CAL_K). Unbiased seasons (2024-25 within 1%) are left alone;
# 2026 ran 3-5% short all three scored weeks. None = off.
PASS_CAL_K = None
```

## PLAYS_OPP_W
```
# SNAP SHARE LEADS TOUCHES (2026-09-30). A role change shows up in snaps a
# week before it shows up in touches: an RB whose snap share jumped 10+ points
# last week beat our carry projection by +0.7 the next week (2024 and 2025
# alike), one whose snaps fell 10+ points missed by -0.4 to -0.7. With this on,
# every past week's share is rescaled to the player's MOST RECENT snap level:
# share_w x (snap_latest / snap_w) ^ exponent, capped at 0.5x-2x. Exponent 0 =
# off. Separate exponents for carries and targets.
# GAME-LEVEL PLAYS (2026-09-30, Joe). Each team's plays came from its own pace
# only. PLAYS_OPP_W: a fast opponent means more possessions for you too --
# plays += W x (opponent's projected plays - league mean). PLAYS_TOTAL_W:
# plays x (1 + W x (game total / slate-average total - 1)). Volume only;
# touchdowns still come from the implied total. 0 = off.
# ADOPTED 2026-09-30: the game total, as Joe guessed ("more points, more
# plays"); opponent pace added nothing (0.25/0.5 flat). Backtest ALL, with
# SNAP_LEAD_TGT 0.25:  2024 5.425 -> 5.410   2025 5.322 -> 5.308
# 2026 wks 2-3 5.179 -> 5.148 -- better at EVERY position in 2024 and 2025
# (QB 7.261 -> 7.247 / 6.881 -> 6.861, RB 5.452 -> 5.412 / 5.754 -> 5.745,
# TE 4.108 -> 4.098 / 4.352 -> 4.332, WR 5.406 -> 5.404 / 5.006 -> 4.993).
# 0.5-0.8 all close; 1.0 overshoots in 2024-25.
PLAYS_OPP_W = 0.0
```

## RZ_EXP_TGT
```
# red-zone exponent for RECEIVING TDs only (None = RZ_EXP). 2026-10-18 test:
# big-play receivers score from outside the 10 (Parker Washington 4 TD in 5
# games, projected 0.30) and get no red-zone credit for it.
RZ_EXP_TGT = None
```

## ROUTE_HIST2_W
```
# The season BEFORE last in the route model's targets-per-route (2026-10-13,
# Joe: let target rate decide who is elite). TPRR holds year to year (r 0.73
# vs 0.66 for points per game) and barely depends on the QB: Jefferson's 2025
# was 9.4 ppg on a 0.252 TPRR. 0 = off. Only for players WITH older route
# data (FL from 2024). TESTED 2026 only (no FL 2023 yet): 1.0 moved the
# down-year stars (Nabers, Evans, Higgins) -0.84 -> -0.57 but also held up
# decliners (BTJ) and held back risers (P. Washington): WR 5.238 -> 5.249.
# Joe's plan is to catch risers/decliners by hand on the review sheet.
ROUTE_HIST2_W = 0.0
```

## SNAP_LEAD_CAR
```
SNAP_LEAD_CAR = 0.0
```

## SNAP_LEAD_TGT
```
SNAP_LEAD_TGT = 0.0   # 0.25 until routes replaced it (2026-10-01)
```

## REC_TD_POS_EXP
```
# RECEIVING TDs BY POSITION (2026-09-30). A team's receiving TDs were split by
# target share alone, as if a checkdown to the back scored as often as a fade
# to the tight end. League TDs per target: RB 0.029-0.034, WR ~0.050, TE
# 0.047-0.058. We projected RBs at 0.043-0.046 -- 124 RB receiving TDs in 2024
# vs 80 actual, 125 vs 93 in 2025 -- and TEs short every year (157 vs 172, 175
# vs 220). Each player's TD weight is now scaled by his position's league rate
# per target (^ exponent; 0 = off). The team total is unchanged.
# ADOPTED 2026-09-30 with TD_CONC_REC back to 1.0 (the target-share tilt had
# been partly doing this job): RB receiving TDs 124 -> 88 vs 80 actual (2024),
# 125 -> 83 vs 93 (2025); 2026 wks 2-3 RB 5.740 -> 5.726, TE 6.124 -> 6.014.
REC_TD_POS_EXP = 1.0
```

## LG_EFF_K
```
LG_EFF_K = None
```

## SAME_LINEUP_MODE
```
# "deflate" (2026-10-08): instead of DROPPING the weeks a bigger-role teammate
# missed (worse in both backtests), keep them but take the bump out -- his
# share that week x (1 - ALPHA x the absent teammate's share), the share his
# absence handed out. Nico Collins wk5 2026: missed wks 2-3, his teammates'
# shares from those weeks squeezed him to 23% against 27%/31% in the games he
# played. "drop" = the original rule.
# ADOPTED for WR/TE: ALL 2024 5.390 -> 5.387 (WR 5.375 -> 5.369), 2025 flat,
# 2026 5.191 -> 5.190 (WR 5.269 -> 5.264). RBs hurt 2025 (5.718 -> 5.734): out.
SAME_LINEUP_MODE = "deflate"
```

## QB_RATES_FROM_STARTS
```
QB_RATES_FROM_STARTS = None   # TESTED 'int'/'all': no effect (starts rate ~= all-QB rate)
```

## GS_BETA
```
GS_BETA = 0.0   # TESTED: run<->pass shift, worse overall at 0.5-2%/pt
```

## TOTAL_PASS_BETA
```
# TOTAL_PASS_BETA: pass rate per point of game total vs the slate (see team
# volume). TESTED 2026-10-22 at .002/.0035/.005: worse every season (ALL
# 5.378/5.290/5.106 -> 5.382/5.292/5.107 at .002, worse as it grows) -- the
# total already drives plays (PLAYS_TOTAL_W) and TDs (implied totals), so a
# pass tilt on top double-counts it. Off.
TOTAL_PASS_BETA = None
```

## TEAM_RATE_RETURN_ZERO
```
TEAM_RATE_RETURN_ZERO = False   # also for a back with NO games this season (all team games)
```

## PASS_RAMP_WEEKS
```
# PASS_RAMP_WEEKS / PASS_SHIFT_*: early or big-change trust in a team's pass
# rate (team volume block). TESTED 2026-10-22: ramp 6/10 and shift x.5/x.25
# all worse overall in every season incl. 2026 (ALL +.001 to +.009); QBs
# gained in 2026 (-.010 to -.021) but RB/WR lost more. Early pass rates are
# mostly game script (HOU wk2 75% trailing 6-20). Off.
PASS_RAMP_WEEKS = None
```

## CARRY_CAP
```
CARRY_CAP = None   # TESTED: career max / p95 / p90 all neutral-to-worse
```

## VAC_EQ_POS
```
VAC_EQ_POS = {}
```

## PRESEASON_W_NEW
```
PRESEASON_W_NEW = None      # None = PRESEASON_W
```

## PRESEASON_W_CHANGED
```
PRESEASON_W_CHANGED = None  # preseason weight for players on a NEW team. TESTED 2026-10-24 .75 flat-worse, 1.0 worse all 3 seasons: old-team usage still predicts. Off.
```

## PRESEASON_ACTIVE_DENOM
```
# Preseason SHARES among players actually in this season's pool only
# (2026-10-15, Joe on Mike Evans): his preseason line assumed Pearsall,
# Jennings et al. would play; with them out all year, dividing by a team total
# that still holds their preseason targets kept his share prior too low.
PRESEASON_ACTIVE_DENOM = False
```

## ROLE_UP_K_MULT
```
# RISING ROLES, TRUSTED SOONER (2026-10-18, Joe). When a player's recent
# share is ABOVE his prior, the prior's weight is x ROLE_UP_K_MULT (targets;
# ROLE_UP_K_MULT_CAR for carries); a falling share keeps the full prior, so a
# cold game or two still does not sink anyone. None = off. TESTED .75/.5/.25
# (targets), .5 carries, both: worse every time, most in 2026 (ALL 5.142 ->
# 5.145-5.150): rising shares mostly regress (often a teammate's absence,
# which VAC / same-lineup already cover). Off.
ROLE_UP_K_MULT = None
```

## TREND_K_MULT
```
# THIS SEASON'S TREND, WITH THE ROOM FULL (2026-10-20, Joe: "prioritize this
# season if it was a trend ... more than one big game, needs to not be due to
# other WR being hurt -- as soon as the other WR return all targets go back
# to normal"). ROLE_UP_K_MULT failed because rising shares were mostly a
# teammate's absence. Here only CLEAN games count: every same-position
# teammate with a role (SAME_LINEUP_MIN) who plays THIS week also played that
# one. With TREND_MIN_G+ clean games whose median share (so one big game is
# not enough) is TREND_MARGIN above his prior, his share is built from the
# clean games alone and the prior's weight is x TREND_K_MULT. None = off.
# TESTED 2026-10-20 (ALL 5.379/5.290/5.106 base): K .5 5.381/5.290/5.110,
# .25 worse, WR only / 4 games / big earners only (TREND_MIN_SHARE .20/.24)
# all flat-to-worse. The players it lifts were ALREADY projected high
# (+1.6 pts 2024 and 2026, -1.0 2025): routes, recency and ROLE_W already
# credit a rising role. 2026's short #1 receivers are team VOLUME (32.4
# targets a team-game vs 30.4 projected) with shares right -- but scaling
# volume up (PASS_CAL_K 32-128, LG_VOL_K 32) made 2026 worse too, since the
# points were not short. Off.
TREND_K_MULT = None
```

## SAME_LINEUP_ANY
```
# SAME_LINEUP_ANY: the same-lineup deflate (above) counts ANY absent teammate
# with a role, not just a bigger one -- a WR1 whose share rose while the WR2
# was out gives that bump back when the WR2 returns. False = bigger only.
# TESTED 2026-10-20: 5.380/5.290/5.107 vs 5.379/5.290/5.106 -- flat. Off.
SAME_LINEUP_ANY = False
```

## RETURN_APPEARED
```
RETURN_APPEARED = False   # count every game he appeared in as played. TESTED 2026-10-27: net +.001 (2025 worse) -- off; EXIT_PREGAME_KEEP fixes Henderson on its own
```

## WOWY_K_SHARE
```
WOWY_K_SHARE = None
```

## TEAM_TD_SPLIT_K
```
# TEAM TD SPLIT: a team's pass/rush TD split came only from its pass rate.
# With TEAM_TD_SPLIT_K the team's own pass-TD share this season (pass TDs /
# offensive TDs) is blended in, TEAM_TD_SPLIT_K TDs of weight on the model's
# split -- a team that cannot run near the goal line scores through the air.
# TESTED 2026-10-22 (K 10/20/40): 2026 QB better (6.574 -> 6.524) but 2025 QB
# much worse (6.915 -> 6.946-6.985) and RB worse -- a team's TD split does
# not persist; TDs are too few to read a team's tendency from. Off.
TEAM_TD_SPLIT_K = None
```

## TIER_CAL_ELITE_ONLY
```
TIER_CAL_ELITE_ONLY = False   # only team-WR1s who are also ELITE_TPRR target-earners. TESTED: 2026 better (5.167, WR 5.184) but 2025 worse (5.293, WR 4.980) -- off
```

## TIER_CAL_TE_K
```
# The same season calibration for each team's top TE (2026-10-15): TE1 yds/
# target ran 7.53 vs 7.58 projected (2024), 7.59 vs 7.48 (2025), 6.96 vs 7.51
# (2026, TEs down while WR1s are up). None = off.
TIER_CAL_TE_K = None
```

## MISS_YPT_QB
```
MISS_YPT_QB = None   # None = MISS_YPT; the QB's own yards can be cut separately
```

## VAC_TPRR_EXP
```
VAC_TPRR_EXP = 1.0
```

## DRAFT_PRIOR_MODE
```
# ROOKIES BY DRAFT CAPITAL (2026-10-07). A rookie had no history, so he started
# from his depth-chart slot -- or the deepest slot. First-round WRs then ran
# 8.6 projected vs 12.3 actual (2024 wks 2-5), 8.9 vs 11.1 (2025); 2025 second-
# round RBs 6.6 vs 9.3. The sites know draft capital; we did not. A rookie's
# prior is now his draft range's average share in the first month of a rookie
# season (data/draft_picks.csv, learned from the seasons BEFORE this one), or
# his slot prior if that is higher ("max"), or the two averaged ("blend").
# None = off.
DRAFT_PRIOR_MODE = None
```

## EFF_PRIOR_N
```
EFF_PRIOR_N = False
```

## EFF_HIST_SEASONS
```
# Seasons of efficiency history (1 = last season only) and the positions the
# older ones apply to (None = all) -- see PRIOR_SHARE_POS.
EFF_HIST_SEASONS = 1
```

## K_TD_RATE
```
# TESTED AND REJECTED: a per-player touchdown-rate multiplier. Swept both
# directions and down-only (the asymmetry that worked for QB rushing TDs), at
# k=150/80/40 touches. Every setting was worse than having no player TD term
# at all (5.390 -> 5.392/5.395/5.399) and TD tracking moved 14% -> 15%. Who
# scores is dominated by team context and volume; individual scoring ability
# does not survive out of sample. K_TD_RATE huge = the term is OFF.
K_TD_RATE = 1e9
```

## TD_CAP_UP
```
TD_CAP_UP = False
```

## PRIOR_GAME_WEIGHT
```
PRIOR_GAME_WEIGHT = 0.0   # swept in sweep_prior_weight.py
```

## HALF_LIFE_TGT_POS
```
# Target-share half-life by position (2026-10-13, Joe: WR downgrades off a
# game or two were wrong -- consensus right 58 times). None = HALF_LIFE.
HALF_LIFE_TGT_POS = {}
```

## LOW_K_MULT
```
# Depth-player shrinkage (2026-09-25, closing the gap to ETR): a player whose
# prior is under 8% of targets / 15% of carries has his prior weight cut to a
# quarter, so this season's empty games count. 2025: RMSE unchanged (5.341),
# RB3+ gap -0.54 -> -0.37, WR4+ -0.20 -> -0.10, TE1 +0.59 -> +0.49, but WR1
# -0.39 -> -0.48 (the freed targets flow up). Adopted because 2025 is the
# season everything was tuned on, and every independent signal -- ETR, the
# consensus, wk2 2026 actuals -- says stars were LOW and depth HIGH.
# REMOVED 2026-09-25 after the 2024 holdout: switching it off IMPROVED both
# seasons (2024 -0.004, 2025 -0.001). LOW_K_MULT=1.0 means no effect; the code
# path is kept so it can be re-tested.
LOW_SHARE_T, LOW_SHARE_C, LOW_K_MULT = 0.08, 0.15, 1.0
```

## NEWS_EXIT_FRAC
```
# NEWS-REPORTED EXITS (2026-10-15, Joe: the injury log should help the model,
# not just him). A news item ABOUT the player tagged EXIT ("49ers lose WR
# Deebo Samuel to hamstring injury", "did not return") marks the game he left;
# if his snaps that day were under NEWS_EXIT_FRAC of his usual, the game is
# dropped like a play-by-play exit. A looser snap cut confirmed only by the
# injury report was WORSE (2025 5.292 -> 5.306): listed players with reduced
# snaps usually stay limited. An actual "left the game" report is different.
NEWS_EXIT_FRAC = None
```

## QB_OWN_CARRIES
```
QB_OWN_CARRIES = False# DFS model only -- see main()
```

## QB_CARRIES_TO_RBS
```
QB_CARRIES_TO_RBS = False
```

## K_QB_INT
```
# Per-QB interception rate with HEAVY shrinkage (2026-09-26). Light shrinkage
# (20-150 att) lost to the league rate in 2023-24; at k=500 attempts elite QBs'
# INT over-projection falls 2024 +0.19 -> +0.13, 2025 +0.12 -> +0.06, with QB
# RMSE flat (2024 7.261) to better (2025 6.886 -> 6.881). Good passers really
# do throw fewer picks; it just takes a lot of attempts to trust it.
K_QB_INT = 1e9
```


## The position-mean "ranking" model (`--ranking`, `--dfs`)
Retired as the default 2026-09-25 (Joe: "I'm only worried about the DFS"): it used
league position means for every player's efficiency and ran in-form skill players
+0.76 points light. Live runs still computed it and then discarded it until it was
removed 2026-10-28. The DFS model is now simply "the model"; its efficiency inputs
(player_eff, qb_rush, qb_pass, the proven-TD tables) are required, not optional.
The removal left every projection identical (3 backtest seasons, week 7 live).

## qb_start_carries() (QB start-carries table)
Only QB_OWN_CARRIES read it. Removed with that rule, along with the unused
qb_ypa_by_week() helper.

## PARTIAL_GAME (and PARTIAL_MIN_F / _PBP_ONLY / _SNAP_ORDER / _MATES)
Joe 2026-10-28: "build the partial game so it gets counted, but not counted as a he
didn't play in 3 qtrs." An exit game's share was measured over the plays before he
left and counted as that fraction of a game (research/partial_games.py, with the
2024-25 participation calibration: the play-by-play exit moment is exact; snap-only
exits were half in-and-out games). Against dropping the game (ALL 2024/2025/2026 wks 2-7):
```
partial, every exit              -.003/+.004/+.003  net +.004  (WR +.008/+.011)
+ clean-exit timing (SNAP_ORDER)  -.003/+.005/+.003  net +.005
+ backups deflated, WR/TE         -.003/+.004/+.003  net +.004
+ backups deflated, RB/WR/TE      -.002/+.006/+.005  net +.009
stints under 25% still dropped    -.002/+.002/+.001  net +.001
stints under 50% still dropped    -.002/ .000/+.001  net -.001  (2026 just past even)
play-by-play exits only           -.002/+.001/+.003  net +.002
pbp only, under 25% dropped       -.002/ .000/+.001  net -.001  (2026 just past even)
```
None passed. Every partial version helped 2026 QBs (-.006 to -.013): 2026-only,
re-test around wk 10-12. Replaced by EXIT_KEEP_W (the game as it happened, at a weight).

RE-TESTED 2026-10-31 (Joe: "I thought we were looking at the number of routes/targets/
carries etc. a player got for the portion of a game they were active") as PARTIAL_ALL:
FULL's left-hurt treatment for every flagged exit, on top of the exit route fixes, against
EXIT_KEEP_W (5.3585/5.2685/5.0766):
```
WR/TE                       -.0002/+.0027/+.0048  net +.0073  (WR 2026 +.012)
RB/WR/TE                    -.0017/+.0029/+.0074  net +.0087
WR/TE, stints under 25% out -.0003/+.0014/+.0037  net +.0047
RB/WR/TE, under 25% out     -.0015/+.0018/+.0078  net +.0082
```
Worst cases are the NEXT game after the exit, played still banged up: McConkey 2026 wk2
7.9 -> 10.1 (actual 5.0), A.J. Brown wk6 8.1 -> 10.1 (4.2), Flowers wk3 13.2 -> 16.9 (12.9).

## EXIT_KEEP_NEXT
The kept exit game counted only for his NEXT game, then dropped out. Next game as
good as EXIT_KEEP_W, but season-long worse: RB1/WR.5/TE.5 -.001/.000/+.006 net +.005
(2026 clearly worse); full weight -.001/-.001/+.006 net +.004.

# Removed 2026-10-30 -- returning backs (Jacobs wk8)

Tested 2026-10-29/30 while working out why Jacobs (back from the exempt list) was
projected for 11 carries in wk8 -- he got 21 (Lloyd 3, Strong 1). All ALL-position
RMSE changes, 2024/2025/2026 (wks 2-7), vs the baseline of the day. What WAS adopted
from this work: RETURN_MIN_MISSED 1, PRESEASON_ABSENT "scale", the 65% workhorse line
(RETURN_STAR_*), WH_RETURN (proven workhorse, backup didn't take the job, 2-6 missed)
and RETURN_OUT_DEFLATE (unproven back outscored by his fill-in) -- see project.py.
Removing these left every projection identical (3 backtest seasons, wk8 live).

Also tested by value only (no code to remove): SAME_LINEUP_POS with RB +.004;
RETURN_MID_DEFLATE .5 / .75 +.001 / +.002; RETURN_STAR_DEFLATE .8 even, 1.0 +.001;
workhorse line 70% +.001, 70/70 +.003.

## ABSENT_GAME_W (and ABSENT_MIN_RANK / ABSENT_LEAD_SHARE / ABSENT_MIN_RUN)
Joe: backups weighted to the games WITH the returning starter.
```
RB .5 / .25 / .1                          net +.002 / +.003 / +.005
RB .25 + WR/TE .5                          net +.004
No. 3 back only (MIN_RANK 2) .5/.25/.1     net +.001 / +.001 / +.002
No. 3 back, lead back's 2+ game absence
  (LEAD_SHARE .4, MIN_RUN 2) .5/.25/.1/.01 all even (.000/.000/.000)
  ... .25 + FIRST_BACK_SCALE lead 1.176    net +.001
```
The 2024-26 data behind the No. 3 idea: when a lead back returned, the No. 2 back
ran 7.7 projected / 9.0 actual carries, the No. 3+ 1.9 / 1.6 (game 1) -- opposite
misses. The narrow version touched 138 of ~13,200 player-weeks: 67 better, 71 worse.
```
# GAMES WITH THE STARTER COUNT MORE (2026-10-29, Joe on Jacobs wk8: "the backup
# players should be more heavily weighted to the one game too"). Once a bigger
# teammate at his position is back -- active this week, and has played this
# season -- a player's games WITHOUT him count as ABSENT_GAME_W[pos] of a game,
# so the games alongside him carry the weight (needs at least one). Weighting,
# not the same-lineup deflate: the share in those games is not marked down,
# they just count less. None = off.
ABSENT_GAME_W = None
# ...only for a player with ABSENT_MIN_RANK+ bigger teammates at his position:
# 2 = the No. 3 back and deeper (2026-10-30, Joe on Pierre Strong: "a 3rd RB
# ... should [not] be projected for much of anything"). 2024-26, a lead back's
# return: the No. 2 back ran 7.7 projected / 9.0 actual carries (game 1),
# 7.7 / 8.7 (game 2); the No. 3+ 1.9 / 1.6 and 2.4 / 1.5 -- opposite misses
# that cancelled out when every backup was cut the same.
ABSENT_MIN_RANK = 1
# ...and only for games missed by a LEAD back (ABSENT_LEAD_SHARE+ of the
# carries) inside a run of ABSENT_MIN_RUN+ straight missed games.
ABSENT_LEAD_SHARE = 0.0
ABSENT_MIN_RUN = 1
```

## RETURN_EARLY (and RETURN_EARLY_FULL)
Full strength .000/+.001/+.002 (net +.003); mild +.001. Replaced by WH_RETURN, which
counts a start-of-season absence only for a proven workhorse whose backup didn't take
the job.
```
# START-OF-SEASON ABSENCE, AFTER HIS FIRST GAME BACK (2026-10-29, Joe on Jacobs
# wk8: "if Jacobs is getting his normal workload, then Lloyd and Strong should
# not be"). With zero games the teammates' weeks are deflated (RETURN_DEFLATE);
# after one game back the rule only saw absences AFTER a played game, so Lloyd's
# and Strong's wks 1-6 counted in full again. RETURN_EARLY keeps the weeks
# before his first game as an absence, at the zero-games strength.
RETURN_EARLY = False
RETURN_EARLY_FULL = True   # zero-games strength; False = the usual mid-season / workhorse strength
```

## EASE_IN, FIRST_BACK_SCALE (and EASE_MIN_* / FIRST_BACK_MIN_*, scale_first_games_back())
```
EASE_IN all backs .85 / .75 / .6           net +.001 / +.002 / +.005
EASE_IN RB .75 + WR/TE .85                  net +.005
EASE_IN 2+ missed                           net +.003
EASE_IN lead backs (share .4) .85 / .75 / .9, 2+ missed   +.001 each; .85, 3+ missed even
FIRST_BACK_SCALE 1.176 all / lead only / 1.1              +.003 / even / +.001
FIRST_BACK all + ABSENT_GAME_W .5 / .25                   +.004 / +.006
```
Backs who fit WH_RETURN came back at 106% of their old share in game 1 (2022-25), so
no automatic ease-in; Joe eases by hand on the sheet ("85", "85 only").
```
# EASE-IN, FIRST GAME BACK FROM A LONG INJURY (2026-10-29, Joe on Charbonnet wk8:
# "first week back off a major knee injury, I would think they would ease him
# in some" -- 60 by hand). A player who missed EASE_MIN_MISSED+ straight team
# games while on the injury report (any listing; not a suspension -- Jacobs)
# has his share x EASE_IN[pos] in his first game back; teammates absorb the
# rest. A start-of-season absence counts if he has last-season history.
# None = off.
# FIRST GAME BACK = 85% (2026-10-29, Joe: "use the usage from the first game
# back as the baseline for the second game back for all running backs ...
# knowing that the first game was only 85%"). A back's first game after
# missing FIRST_BACK_MIN_MISSED+ team games is scaled by FIRST_BACK_SCALE
# (1/0.85: lead backs got 9.0 carries vs 10.1 projected in that game,
# 2024-26) so it reads as a full workload in every projection after it;
# his backups come down when the shares are normalised. Only players whose
# share before the absence was FIRST_BACK_MIN_SHARE+. None = off.
FIRST_BACK_SCALE = None
FIRST_BACK_MIN_MISSED = 2
FIRST_BACK_MIN_SHARE = 0.0
EASE_IN = None
EASE_MIN_MISSED = 3
EASE_MIN_SHARE = 0.0   # only players whose share before the absence was at least this (a lead back)
_INJ_LISTED = {}   # pid -> weeks on this season's injury report, set in main()
```

## PRESEASON_ABSENT "skip", "implied", PRESEASON_GIVEBACK (and PACE_MIN_G, _absent_factor())
"skip" (no preseason blend for a start-of-season absentee) +.007/+.015/+.006.
"implied" +.001/+.001/.000 (net +.002); GIVEBACK even, nothing on top of WH_RETURN;
implied + giveback +.001. By a returner's first game the preseason half is a third
of his number (Jacobs wk8 11.0 -> 11.2 carries).
```
# PER GAME, NOT THE SEASON TOTAL (2026-10-30, Joe: "we had no idea how many
# games Jacobs would miss. that was a complete guess ... should we be using the
# total carry amount or looking at more of the split in workload?"). Jacobs'
# 118.5 carries at his 2025 pace (15.6/g) = 7.6 games: the projections guessed
# ~9 missed, he missed 6. "implied" scales a start-of-season absentee by
# 17 / (preseason total / his per-game pace last season) -- undoing the guess,
# not the actual -- at most PRESEASON_ABSENT_MAX, never below the "scale"
# factor; needs PACE_MIN_G+ games and a real per-game role last season.
# PRESEASON_GIVEBACK: the carries / targets the scale adds come back off his
# same-position teammates' lines (Lloyd's 189 included the starts he made in
# Jacobs' place), in proportion to their lines, so the team total holds.
# TESTED 2026-10-30, not adopted: "implied" +.001/+.001/.000 (net +.002);
# GIVEBACK .000/.000/.000 (even) and nothing on top of WH_RETURN (RB 2024 -.009
# -> -.007); implied + giveback +.001. By the time a start-of-season absentee
# plays, his preseason half is a third of his number (Jacobs wk8 11.0 -> 11.2
# carries).
PRESEASON_GIVEBACK = False
PACE_MIN_G = 6
_PREV_PACE = {}    # pid -> (targets/g, carries/g, games) last season, set in main()
```

## RETURN_KEPT_DEFLATE (and RETURN_KEPT_MIN)
A stronger cut of the fill-in's games when he did NOT outscore a non-workhorse lead
back (game 2: 12.1 projected vs 13.6 actual carries): .5 even.
```
RETURN_KEPT_DEFLATE = None
RETURN_KEPT_MIN = 0.45
```

## LEAD_SKIP_LIM (2026-10-31)
With LEAD_SKIP_EXIT (adopted), the ROUTE_LEAD_TGT anchor also skipping games he PLAYED
hurt (listed, under INJ_SNAP_FRAC of his usual snaps -- DJ Moore wk4, 39% of routes).
On top of both adopted fixes: 5.3585/5.2692/5.0769 -> 5.360/5.269/5.077 (2024 worse,
RB 2025 +.002); alone 5.360/5.270/5.083. Not adopted -- a FULL call on the sheet drops
those games for one player.
```
LEAD_SKIP_LIM = False
```

## GS_PASS_ID / GS_PASS_BASE / GS_RUSH_ID (2026-10-31) -- code kept, off
Joe: "a strong passing team is likely to get their lead by passing, just early on";
"in close games ... a lot more passing later on". pbp 2021-25 (2,718 team-games, team
type = last season's pass rate tercile), dog by 7 -> favored by 7: pass-first dropbacks
40.4 -> 41.5, runs 22.7 -> 24.3; middle 39.5 -> 39.0, 23.5 -> 26.5; run-first 39.7 ->
37.4, 24.5 -> 27.6. In-game, within 8 at the snap: Q1 57.8% pass, Q2 64.1, Q3 57.7, Q4
61.4; games that stayed close Q4 64.5% vs blowouts 59.4%. But a SMALL SPREAD does not
add dropbacks at the same total (+-1, no pattern), so closeness is not a pregame input.
Rule tested: dropbacks x (1 + margin x (BASE + ID x (team pass rate - league))); the
GS_RUSH run boost x (1 - RUSH_ID x dev) for pass-first teams. vs current code
5.359/5.268/5.077:
```
pass side (.063 / -.0011)      +.001 / +.001 / +.001
run side (9)                    .000 / +.001 /  .000
both                           +.002 / +.002 / +.001
both, half                     +.001 / +.001 /  .000
both, x1.5                     +.003 / +.002 / +.001
```
Half strength week by week: 2024 5 better / 12 worse, 2025 8 / 9, 2026 3 / 4 (all
within +-.007). Only 9 player-weeks moved .3+ pts in 3 seasons, 5 closer (Lamar 2024
wk18 BAL favored: 26.6 -> 25.1 passes, threw 32; A.J. Brown 2024 wk14 13.4 -> 12.9,
scored 6.3). The pattern is real but worth ~1-2 plays a team, and the team's own pass
rate already carries most of it. Not adopted.
```
GS_PASS_ID = None
GS_PASS_BASE = 0.0
GS_RUSH_ID = None
```

## ROOKIE_KEFF_MULT / ROOKIE_KEFF_POS (2026-11-01) -- code kept, off
Joe: "shouldn't we be weighting rookies early season production more than league
average any sooner". A player with no earlier NFL season has the efficiency shrink
weight (K_EFF_TGT / K_EFF_CAR x POS_KEFF_MULT) x ROOKIE_KEFF_MULT. Study first: 2022-25
WRs with 20-60 targets in wks 1-8 kept, into wks 9-18, rookies 26% of a yds/target
edge / 41% catch rate / 14% TD rate / 27% pts per target (n=29); veterans 13 / 18 /
12 / 13% (n=198) -- the model already credits 50% at 40 targets. Backtest vs
5.3585 / 5.2685 / 5.0766 (ALL, 4 decimals; rookie player-weeks in brackets):
```
x0.25 (trust own numbers much more)  +.0001 / +.0018 / -.0010   (-.002 / +.011 / .000)
x0.5  (trust more)                   -.0003 / +.0006 / -.0004   (-.003 / +.004 / .000)
x2    (trust less)                   +.0006 / -.0001 / +.0002   (+.005 / -.001 / .000)
WR rookies only x0.5                 +.0001 / +.0004 / -.0003   (.000 / +.002 / -.001)
```
x0.5 week by week: 2024 9 better / 8 worse, 2025 6 / 11, 2026 5 / 2. Boston 2026 at
x0.5 +0.3 to +0.6 a week (closer wks 2, 4, 5; further wks 3, 6, 7), Concepcion -0.1
to -0.4. Even result (within +-.001) -> Joe's call; not adopted for wk8. Re-test x0.5
at wks 10-12 (the 2026 lean is a 2026-only signal).
```
ROOKIE_KEFF_MULT = None
ROOKIE_KEFF_POS = ("WR", "TE", "RB")
```

## MATCHUP_EPA_HL (2026-11-03) -- code kept, off
Joe: "what if we did a more recent EPA counts more as the season goes on than the full
season EPA, especially for defense played against". This season's games in a defense's
EPA rating weighted 0.5 ** (weeks back / HL); shrinkage still on the real play count.
vs current (EPA matchups at half strength, every game equal), 2024 / 2025 / 2026:
```
HL 3 weeks   +.0003 / -.0003 / -.0003   (weeks better/worse 10-6, 7-9, 3-3)
HL 5 weeks   +.0001 / -.0001 / -.0002   (9-7, 9-7, 3-3)
HL 8 weeks    .0000 / -.0001 / -.0001   (10-6, 10-6, 4-2)
```
Noise. The ratings lean on last season (2x weight) early and are shrunk by plays, and at
half strength a defense rating moves a player only a few tenths, so re-weighting within
the season barely changes anything. Re-test with the EPA re-check at wks 10-12.
```
MATCHUP_EPA_HL = None
```

## QB passing-TD rate strength and QB own yards per carry (2026-11-03)

Joe on Lawrence / Stroud (under consensus) and Daniels (rushing). ALL RMSE vs current,
2024 / 2025 / 2026 (wks 2-8):
```
QB_PASS_TD_K 200          +.001 / +.002 / -.001   fails (net +.002)
QB_PASS_TD_K 100          +.002 / +.003 / -.002   fails; QB weeks better 8/17, 8/17, 4/7
QB_PASS_TD_W 0.75         +.002 / +.006 / -.002   fails (2025 clearly worse)
QB_PASS_TD_W 1.0          +.005 / +.014 / -.002   fails
QB_PASS_TD_HIST_W 0.5     +.000 / +.000 / +.001   fails
QB_PASS_TD_HIST_W 0.25    +.000 / +.000 / +.002   fails
QB_PASS_TD_HIST_W 0       +.001 / +.001 / +.006   fails (2026 clearly worse; QB weeks better 2/7)
K_QB_YPC 50               -.005 / +.002 / +.003   fails (2026 worse; QB 2024 -.037)
K_QB_YPC 100              -.005 / +.002 / +.002   fails (net -.001 but 2026 worse; 2026 QB weeks 3/7, 2025 5/17)
K_QB_YPC 200              -.004 / +.002 / +.002   fails
```
Lawrence barely moves under any of them (TD this season only: +0.3/g) -- his misses are
boom/bust weeks, not a steady under-projection. Own ypc helps the runners we were under
(Maye, Daniels 2026) but over-projects others (Lamar, Murray, Daniels 2025); the "rush N"
sheet call covers a QB Joe expects to run more. Re-test K_QB_YPC 100 at wks 10-12 (2024
liked it a lot).
Mixed the backs' way (K_QB_YPC 120 carries; QB_YPC_SEASONS / QB_YPC_HIST_W = past
seasons used / their weight in the rate, carries behind the shrinkage stay real):
```
1 season x0.2 (backs' setup)  -.003 / +.002 / +.002   fails
1 season x0.5                 -.003 / +.002 / +.002   fails
1 season x1.0                 -.003 / +.002 / +.002   fails
4 seasons x0.2                -.004 / +.002 / +.002   fails
2 seasons x0.5                -.004 / +.002 / +.002   fails
```
The mix barely matters. QB RUSHING YARDS do get more accurate every season (error per game
17.00 -> 16.60, 15.04 -> 14.97, 15.95 -> 15.74 at K 100), but the league rate was hiding
two other misses, so total points get worse in 2025-26:
  - pocket QBs it cuts (Goff, Stafford, Cousins) were already UNDER on passing
    (2026 -44 yds and -0.26 TD a game, 2025 -26 / -0.39), so less rushing makes them worse;
  - runners it boosts (Allen, Maye, Lamar) were already OVER on passing
    (2026 +12 yds / +0.18 TD, 2025 +11 / +0.22);
  - both groups get about 1 carry a game too many.
2024 had neither passing miss, which is why it liked own ypc (-.034 at QB).
```
QB_PASS_TD_K = 400.0, QB_PASS_TD_W = 0.5, QB_PASS_TD_HIST_W = 1.0, K_QB_YPC = None,
QB_YPC_HIST_W = 1.0, QB_YPC_SEASONS = 4
```

## QB passing this-season weight, own INT rate, QB carry trim (2026-11-03)

ALL RMSE vs current, 2024 / 2025 / 2026 (QB in brackets where it moved):
```
QB_YPA_HIST_W 0.5                 .000 / +.001 /  .000   fails
QB_YPA_HIST_W 0.2                 .000 / +.001 /  .000   fails
  either + own ypc (backs' way)  -.003 / +.002-3 / +.002  fails
QB_RUSH_MULT 0.9                 +.003 / +.001 / +.001   fails (QB -.009/-.006 in 2025-26, RB +.005: the carries land on the wrong backs)
QB_RUSH_MULT 0.8                 +.007 / +.004 / +.003   fails
QB_RUSH_MULT 0.9 + own ypc       -.001 / +.002 / +.002   fails
K_QB_INT 300                     +.001 /  .000 / +.002   fails (QB 2026 +.016)
K_QB_INT 1000                     .000 /  .000 / +.001   fails
all together                     -.001 / +.002 / +.004   fails
```
The QB passing miss is VOLUME, not efficiency: running QBs throw ~2.4 fewer passes a game
than projected (2025 32.1 vs 29.7, 2026 31.7 vs 29.4) and pocket QBs 1.3-4 more (2026 34.9
vs 38.9). Next candidate: the QB's style (scramble/rush rate) shaping his team's pass
attempts. Until then own ypc keeps failing because it exposes that miss.
```
QB_YPA_HIST_W = 1.0, K_QB_INT = None, QB_RUSH_MULT = 1.0
```

## QB style shapes team pass volume -- ADOPTED 2026-11-03 (Joe)

QB_STYLE_PASS (team pass rate moves S x (starters' avg carries per attempt - his)),
QB_STYLE_QB_RUNS (share of the run side that is the QB's own scrambles). vs current:
```
S 0.1, runs to backs        +.001 /  .000 / -.002   net -.001
S 0.2, runs to backs        +.001 /  .000 / -.003   net -.002 (RB +.005)
S 0.3, runs to backs        +.002 /  .000 / -.004   net -.002
S 0.2, all to QB            -.002 /  .000 / -.002   net -.004 (QB +.017 2025-26)
S 0.2, half to QB           -.001 / -.001 / -.003   net -.005  <- ADOPTED
S 0.25, half to QB          -.001 / -.001 / -.003   net -.005 (TE 2024 +.004)
S 0.2, quarter to QB         .000 / -.001 / -.003   net -.004
S 0.2 half + own QB ypc     -.003 /  .000 / -.002   net -.005 (2026 less: left off; re-test wks 10-12)
```

## QB form: move a QB toward his season-long miss (2026-11-04)

Joe: Purdy slipping with SF's injuries, Daniels / Lawrence low, Darnold high. QB_FORM_W moves
a QB's projection W x his average (actual - model) this season, shrunk by QB_FORM_K games
(backtest only). vs current, 2024 / 2025 / 2026 (QB in brackets):
```
W .25 K4   -.001 /  .000 / +.001   (QB -.004 / -.002 / +.008)  fails
W .5  K2   +.005 / +.005 / +.008   fails
W .5  K4   +.001 / +.002 / +.004   fails (QB 2026 +.031)
W .5  K8   -.001 / +.001 / +.002   fails
W .75 K4   +.006 / +.008 / +.009   fails
```
QB misses don't carry over: early-season miss vs later-season miss correlates +.12 / +.10 /
+.08, and in 2026 only 9 of 25 QBs kept the same direction (Purdy +4.3 in wks 2-5, -5.9 in
6-8; Goff, Stafford, Young the same flip). Consistent ones: Herbert / Jones over, Burrow /
Cousins under. Wks 3-8 2026 QB error: ours 7.01, consensus 6.85.
```
QB_FORM_W = None
```

## Lead-back carry trim -- ADOPTED 2026-11-04 (Joe)

Backs projected 20+ carries got 2-3 fewer every season (21.3 vs 19.1, 21.3 vs 18.5, 22.2 vs
19.5); top-8 2026 backs 19.7 projected vs 18.0 actual (sites 18.1). In those games the team
ran fewer plays -- other backs +0.6/+0.4/+1.1, team runs -2.2/-3.5/-1.7, passes -1.0/+0.3/-0.7
-- so the trim drops most carries and never makes passes. vs current (2024 / 2025 / 2026):
```
keep .5 above 15, all to backups    +.009 / -.002 / +.006   fails
keep .7 above 15, all to backups    +.003 / -.003 /  .000   even
keep .85 above 15, all to backups   +.001 / -.002 / -.002   net -.003
keep .9 above 12 / above 10         +.001-2 / -.002-3 / -.002   net -.003
keep .85 above 15, 30% to backups   +.001 / -.002 / -.002   net -.003  <- ADOPTED
  same, lead back keeps his TDs     +.001 / -.001 / -.001   net -.001
keep .7 above 15, 30-50%, keep TDs  +.002 / -.002 / -.002   net -.002
```
```
CARRY_TRIM_K = 0.85, CARRY_TRIM_AT = 15.0, CARRY_TRIM_BACKUPS = 0.3, CARRY_TRIM_TD = True
```

## Pass-catcher target trim (2026-11-04)

TGT_TRIM {pos: (keep, above N targets)}, TGT_TRIM_REST = share of the trimmed targets given to
the team's other catchers (rest dropped). When a WR1 was projected 9+ targets his team threw
-1.3 / -0.7 / -1.5 fewer passes than projected and his teammates were not up (-1.08 / -0.16 /
+0.12), so dropping them fits. vs current (2024 / 2025 / 2026, WR in brackets):
```
WR .85 above 8, all to teammates  +.001 / -.001 / -.002   net -.002
WR .7 above 8, 30% to teammates   +.002 / -.002 / -.004   net -.004
WR .7 above 8, dropped            +.002 / -.002 / -.005   net -.005 (WR +.005/-.005/-.012)
WR .7 above 9, dropped            +.001 / -.001 / -.005   net -.005
WR .6 above 9, dropped            +.001 / -.001 / -.006   net -.006 (WR +.003/-.003/-.015)  <- ADOPTED (Joe)
WR .5 above 8, 30% to teammates   +.005 / -.001 / -.004   even (2024 WR +.011)
WR .7 above 7, 30%                +.005 / -.001 / -.002   fails
WR .7/8 + TE .85/7, dropped       +.001 / -.002 / -.005   net -.006 (2026 less than WR .6/9)
TE .85 above 5.5, 50%             -.001 / +.001 / +.001   fails
TE .7 above 5, 50%                 .000 / +.002 / +.003   fails
```

## TE matchup strength, QB own ypc re-test, QB carry trim (2026-11-04)

vs current (after QB style, carry trim, WR target trim), 2024 / 2025 / 2026:
```
MATCHUP_EPA_BETA_POS TE 0 (no TE matchup)  .000 / +.001 / +.003   fails (TE 2026 +.015)
  TE 0.5                                  +.001 / +.001 / -.002   even (TE 2026 -.011)
  TE 0.75                                 +.001 / +.001 / -.003   net -.001, even band (TE +.004/+.006/-.018) -- ADOPTED (Joe 2026-11-04)
  TE 1.0                                  +.002 / +.003 / -.004   fails
K_QB_YPC 120 (backs' mix) / 300 / 300 all -.002 to -.004 / +.001-2 / +.001-2   fail (QB 2024 -.016 to -.026, 2025-26 +.008 to +.016)
QB_CARRY_TRIM .5 above 4 (alone)           +.015 / -.002 / +.001   fails (QB 2024 +.095)
  .5/4 / .7/4 / .5/5 / .3/4 / .5/3 + own ypc  all fail on 2024 (+.003 to +.019)
```
QB rushing: running QBs (6+ projected carries) get 1-2 too many carries at too low a yds/carry
(8.5/7.3 at 4.1 vs 5.2; 8.0/6.0 at 4.6 vs 4.7; 7.3/5.5 at 4.4 vs 5.3) -- the misses cancel in
yards. But their TOTAL miss swings by season (2024 18.2 vs 20.6, 2025 19.3 vs 18.3, 2026
19.1 vs 20.3), so every fix wins one season and loses another. The "rush N" call is the tool.
TE: touchdowns are 44-63% of TE squared error (top-12: 6.19 -> 4.63 / 6.54 -> 3.97 / 6.78 ->
4.30 if the TDs had been known).
```
MATCHUP_EPA_BETA_POS = {"TE": 0.75}, QB_CARRY_TRIM = None, K_QB_YPC = None
```

## QB matchup strength, PASS_RECON_W (2026-11-04)

```
MATCHUP_EPA_BETA_POS QB 0 / 0.5 / 0.75   .000 / .000 / .000 exactly -- the QB_drop (dropback
    EPA) rating is computed but Matchups.apply never uses a QB "ypa" factor: QB passing yards
    only follow the receivers' adjusted yards, INTs use "int" (residual mode only). Not wired.
PASS_RECON_W 0     +.003 / +.001 / -.001   fails
PASS_RECON_W 0.5   -.001 / +.001 / +.001   fails
PASS_RECON_W 0.75  -.002 / +.002 / +.004   fails
```
2026 wks 3-8 QB components vs the sites' stat lines (starters, 15+ att): points error QB1-12
ours 6.92 / sites 7.03, QB13-32 6.39 / 6.47; every component within a hair. Starting QBs'
pass yards projected low every season: 214 vs 229, 216 vs 222, 219 vs 230 (partly selection:
15+ att drops early exits).

## QB matchup wired, in-season league QB efficiency, team's own TDs, own sack rate (2026-11-04)

vs current, 2024 / 2025 / 2026 (QB in brackets):
```
MATCHUP_QB_USE td                +.002 / +.001 / -.003   even (QB +.012 / +.002 / -.017)
MATCHUP_QB_USE td/int            +.003 / +.001 / -.003   fails
MATCHUP_QB_USE yds/td/int        +.005 / +.001 / -.006   fails (QB 2026 -.040, 2024 +.032)
  td/int at QB beta 0.5          +.005 / +.001 / -.005   fails
LG_QB_EFF_K 2000 / 5000           .000 /  .000 /  .000   no effect
TEAM_TD_OWN_W .25                +.002 / +.006 / +.006   fails (Vegas beats team history)
TEAM_TD_OWN_W .5                 +.005 / +.013 / +.014   fails
SACK_OWN_K 500                    .000 /  .000 /  .000   even
SACK_OWN_K 200                    .000 / -.001 / -.001   net -.002 (QB -.004/-.001/-.002)
SACK_OWN_K 100 / 150              .000 / -.001 / -.001   net -.002 (QB -.005/-.003/-.004; QB weeks 9-8, 10-7, 3-4)
SACK_OWN_K 100 + QB_USE td       +.002 / -.001 / -.004   net -.003 (QB +.007/-.001/-.021; QB weeks 7-10, 8-9, 5-2)
```
The QB dropback rating, like the TE one, is a 2026-led signal.
ADOPTED 2026-11-04 (Joe): SACK_OWN_K = 100.0, MATCHUP_QB_USE = ("td",).

## QB own yards per carry, proven runners only / healthy only (2026-11-04)

Joe on Daniels (6.0 ypc 2024, 4.8 in 2025 on the knee, 8.7 this year on 27 carries, model
4.4-4.6 = league QB rate). QB_YPC_PROVEN = (past carries, ypc) -- own rate only for those
QBs, only upward; QB_YPC_HEALTHY skips QBs on that week's injury report. vs current:
```
proven 100/5.0, K 120        -.006 / +.003 / +.002   fails (QB -.034 / +.024 / +.010)
proven 100/5.0, K 300        -.004 / +.002 / +.001   fails
proven 100/5.0, K 60         -.006 / +.004 / +.002   fails
proven 150/5.5, K 120        -.005 / +.003 / +.002   fails
proven 60/5.0, K 120         -.006 / +.003 / +.002   fails
proven 100/5.0 K120, 2 seasons -.005 / +.003 / +.003 fails
+ healthy only (any / status) K 300   -.004 / +.002 / +.001   fails
+ healthy, + QB_CARRY_TRIM .7/6       -.001 / -.001 / +.001   fails (2026)
every QB, healthy only, K 300         -.004 / +.002 / +.002   fails
```
Hurt most: Lamar (2026 6.8 projected carries vs 3.0, 2025 8.7 vs 5.1), Daniels 2025 (+3.6);
helped: Daniels 2026 (-2.2), Maye. Runners' carries are too high, so a higher rate overshoots.
Added the sheet call instead: "ypc 6.5" / "rush 6 ypc 6.5" (Daniels wk9: 15.2 -> 16.9).
```
K_QB_YPC = None, QB_YPC_PROVEN = None, QB_YPC_HEALTHY = None
```

### A backup taking over mid-season (2026-11-04, Joe on Milton / PHI)
Milton (no starts) read the Eagles' pass rate and QB-run share from nothing, so they fell
to the anchor -- half last season's Hurts offense. McKee's wks 6-8 (no Smith/Wicks,
Saquon limited: 61-68 plays, 34-45 passes) were ignored. Joe: McCarthy (2 starts) IS the
Giants' starter -- read his own games; Fagnano is brand new; Lock has history. So the
fair version is "no starts before this week" only. Starts are counted from EARLIER games
(a backtest's qb_patt holds the week being projected -- first run counted it). ALL
change 2024 / 2025 / 2026:
```
NEW_STARTER_GAMES=1               (no prior starts: read the games since the regular went down)   .000 / .000 / .000   even (QB 2024 -.001)
NEW_STARTER_GAMES=1 + NEW_STARTER_LG (and league anchor, not last season's team)   .000 / .000 / .000   even (WR 2024 +.001, QB 2025 +.001)
NEW_STARTER_GAMES=3 + NEW_STARTER_LG                                         -.001 / .000 / .000   net gain, but QB 2025 +.003
```
Rare (a QB taking over after another backup already started). Wk9 it fires only on PHI
(era = McKee's wks 6-8; Lock / Fagnano already have a game with real snaps): pass att 28.5
-> 29.1 (29.4 with LG), Milton 5.3 -> 4.3 carries, Goedert 6.70 -> 6.85. The bigger PHI gap
is PLAYS: the 39.5 total cuts them to 56 (McKee's starts at totals 39.5 / 43.5 / 40.5 ran
61 / 62 / 68).
```
NEW_STARTER_GAMES = 1, NEW_STARTER_LG = False   ADOPTED 2026-11-04 (Joe's tiebreak: tie + toward consensus/FTN)
```

### Near misses re-judged by Joe's tiebreak (2026-11-04)
Joe: "If it is essentially a tie, but making our projections align closer to consensus or at
least other reputable sources, I would be ok with the change." 2026 wks 3-8 backtest, change in
the average |ours - source| on the player-weeks each setting moves (- = closer):
```
setting                                         backtest ALL        QBs vs cons  vs FTN  Joe's names vs cons
proven 100/5 K300 + healthy + QB_CARRY_TRIM .7/6  -.001/-.001/+.001   -0.14        -0.08   -0.11
QB_PASS_TD_HIST_W 0.5                            .000/ .000/+.001    -0.02        -0.01   -0.03
K_QB_YPC 100                                    -.005/+.002/+.002    -0.04         .00    -0.08
K_QB_INT 1000                                    .000/ .000/+.001     .00         +0.02   -0.11
QB_FORM_W .25                                   -.001/ .000/+.001    +0.03        +0.08   +0.07
PASS_RECON_W 0.5                                -.001/+.001/+.001    +0.02        +0.02   +0.04
```
proven/healthy/trim + NEW_STARTER_GAMES 1 together: ALL -.001 / -.001 / +.001, QB -.003 / -.005 /
+.006 -- toward the sources but QBs a bit further from actual in 2026. Asked Joe.
(QB_YPC_HEALTHY via --set "any" ran as "status" -- a --set string becomes a tuple.)
**ADOPTED 2026-11-04 (Joe):** QB_YPC_PROVEN 100/5.0, K_QB_YPC 300, QB_YPC_HEALTHY "status",
QB_CARRY_TRIM 0.7/6 -- "even though I know you're saying it is a small hit to this year. I think
we've seen some weird cases this year with some of the running QBs playing injured." Baseline
saved: 2024 5.367 (QB 7.214), 2025 5.261 (6.896), 2026 5.150 (6.803). The carry trim skips a
QB with Joe's "QB carries" call (his number is never trimmed).

### Designed runs vs scrambles vs kneel-downs (2026-11-04, not a setting)
Joe: "would it be important to figure out avg number of rushes by designed runs and scrambles.
I would think designed runs is more predictable" + "is a scramble considered a pass play in the
run-pass split". Play-by-play 2023-26, starter games (15+ dropbacks),
research/qb_run_types.py + qb_run_types_followup.py. Stat-line carries = designed + scrambles + kneels in
100% of games.
- A starter's game: 1.37 designed (3.1 ypc -- sneaks), 1.87 scrambles (7.5), 0.64 kneels (-1.1).
  Runners (5+ a game): 3.2 / 3.0 / 0.7.
- Joe is right on predictability: odd-vs-even starts r .85 designed, .75 scrambles, .15 kneels;
  next game r .66 / .49 / .07.
- But splitting does NOT help the forecast: next-game carries miss 2.177 one number -> 2.156
  apart, and ALL of that gain is kneels (kneels at league avg, designed+scrambles together:
  2.156). Rushing yards 16.18 -> 16.16. Best pull to league ~2-3 games for both kinds.
- Scrambles follow dropbacks (+10 dropbacks -> +0.46), designed runs follow team runs (+10 ->
  +0.50), but the game's REAL dropbacks didn't improve the scramble forecast (2.165 vs 2.161).
- Injury: runners (4+) on the practice report with no game status (81 games): designed -0.43 a
  game vs his norm, scrambles -0.05 -- the injury shows up in designed runs. Q/D only 8 games.
- Team data: a scramble (and a kneel) counts as a RUN in team_weekly pass_rate / qb_rush_share
  (official stats); a sack counts as a pass. Same definition in history and projection, so
  pass attempts / targets are not biased; QB carries ride team runs, not dropbacks.
Not built. Possible tests: kneels out of QB carries/ypc (game-script item), and a designed-run
cut for a runner on the practice report.
- Per QB 2024-26 (12+ starts) scrambles per dropback: Daniels .131, Fields .105, Maye .101,
  Lamar .086, Allen .083 ... Goff .016, Cousins .010, Stafford .009 (league .053). The model's QB
  carries are already his own (team QB share of runs in his starts, last season as anchor).
- LEG injuries only (Joe: "only cut the designed runs for a QB who has a leg injury maybe?"):
  runners listed with a leg injury (30 games) designed -0.22, scrambles +0.15; other injuries
  (48) designed -0.44. Leg injuries do NOT cut designed runs more -- not built. (nflverse's
  practice_status is mostly the week's last day, "Full", so DNP/limited can't be split out.)

### KNEELS_OUT (2026-11-04) -- FAILS, off
Kneels out of QB carries / yards and team runs / plays (inputs only; grading uses the real
line), league kneel yards per team game added back to the starter. data/qb_kneels_<yr>.csv
(build_qb_kneels.py, 2021-26; in the daily refresh). Baseline = QB rushing set on.
```
KNEELS_OUT=1            ALL -.002 / .000 / +.004   QB -.021 / -.003 / +.025   net +.002 FAILS
 + QB_YPC_PROVEN 100/5.75   identical (no proven runner sits between 5.0 and 5.75 kneel-free)
```
QB rushing yards miss 16.75 -> 16.63 / 14.97 -> 15.06 / 15.72 -> 15.72. Pocket QBs (< 3
projected carries) rush yds 6.0 -> 5.0 (actual 6.1) / 7.2 -> 6.0 (5.6) / 7.8 -> 6.4 (6.2):
closer in 2025-26 -- but in 2026 those QBs are UNDER-projected on everything else by 0.95 pts
a game (2024 -0.24, 2025 +0.21), and the kneel yards were covering it (Cousins, Stafford, Goff,
Burrow worse on total). Herbert 2026 becomes a proven runner kneel-free (+0.57, over-projected
already). Revisit after the 2026 pocket-QB passing gap is understood.
Follow-up (same night): projected starters (20+ projected att), passing points proj vs actual --
pocket QBs +0.95 / +0.76 / -0.53 (2024 / 25 / 26), runners 5+ -0.88 / -0.26 / +0.10. The 2026
pocket gap is nearly all Burrow (6 g, -6.2 a game: 252 yds / 2.2 TD projected vs 310 / 3.2),
then Cousins -3.3, Young -2.3, Love -1.5; Prescott +4.7, Jones +2.8, Darnold +2.1 the other way.
No passing rule to make (2024-25 lean the other way; form-chasing already failed). KNEELS_OUT
goes on the wks 10-12 re-test list -- its 2026 loss is a few QBs over 7 weeks (Herbert +41,
Cousins +21, Burrow +11 squared-error).
Without Burrow (Joe: "is there a trend to go on then?"): 2026 pocket QBs even (-0.02, 9 QBs low /
8 high). Kneel test still loses 2026 QBs without him (+.023; without Burrow + Herbert +.010).
The trend that DOES repeat (projected starters, no Burrow, no injury exits; passing pts):
```
          pocket (<3 car)                       runners (5+)
2024  +0.67 (yds -.06 TD +.64 INT +.09)   -0.93 (yds -.24 TD -.24 INT -.46)
2025  +0.62 (yds +.42 TD +.33 INT -.14)   -0.46 (yds -.32 TD  .00 INT -.15)
2026  -0.02 (yds -.14 TD +.03 INT +.09)   -0.85 (yds -.84 TD +.13 INT -.13)
```
Running QBs' passing is low every season: too many INTs projected (league INT rate for all;
~0.23 / 0.08 / 0.07 a game) and too few yards. Same with QB_STYLE_PASS 0 (pocket +0.49 / +0.71 /
+0.23, runners -0.78 / -0.24 / -0.71) -- not the style rule. Lead: tie the INT rate (maybe
yds/att) to the QB's style -- steadier than his own INT rate (K_QB_INT failed 2026).

### QB_STYLE_INT / QB_STYLE_YPA (2026-11-04, Joe: "sure go ahead and test it") -- FAIL, off
INT rate x (1 - S x rel), ypa x (1 + Y x rel), rel = (his carries per attempt - starters') /
starters' (shrunk QB_STYLE_K 300); one-sided = runners only. QB RMSE change:
```
QB_STYLE_INT .3               -.020 / +.008 / +.015   (ALL -.003 / +.001 / +.002)
QB_STYLE_INT .3 one-sided     -.017 / +.011 / +.007
QB_STYLE_INT .15              -.011 / +.004 / +.007
QB_STYLE_INT .15 one-sided    -.009 / +.005 / +.003
QB_STYLE_YPA .05 one-sided    -.005 / +.003 / +.002
```
Why only 2024: runners' TOTAL points (rushing too) proj - actual, projected starters: -1.81 /
+0.25 / +0.69 (healthy games -1.93 / +0.05 / -0.36). In 2025 their rushing runs a bit high and
cancels the passing gap; in 2026 5 of 48 runner games ended in an injury exit (10%, vs 3% for
both groups over 2024-26). The "no injury exits" table above overstated the 2026 gap. Pocket QBs'
total: +1.09 / +1.14 / -0.59. No stable direction to build on -- nothing to re-test early.

### Big gaps vs consensus -- which part of the model to fix (2026-11-04)
Joe: "it can look bad to be so much higher or lower on a player than the rest that I can't
really defend" ... "I would prefer to fix the model for WR, QB and TE. a review step isn't a bad
intermediary". Review step: the gap report now prints on the workbook's Calls tab (BIG GAPS).
2026 wks 3-8, current model walk-forward vs archived consensus (research/who_is_right.py):
3+ pt gaps 39 of 1850 player-weeks, we were closer 51%; usually we're the HIGH one (30/39); WR
gaps consensus closer 64%, QB we 62%, TE 3 of 4. Fantasy-relevant 3+ gaps: halfway to consensus
6.16 -> 5.83 miss (all the way 6.08).
Which PART holds up (research/gap_parts.py; slope of actual-cons on ours-cons, 1 = ours fully
right): WR targets .23 rec yds .49 TD .50, yds/target .03, TD/target .16; TE targets .32, yds/tgt
.35, TD/tgt .81; QB att .61 yds .57 TD .83 INT .02, carries -.25 rush yds -.02 (2026 QB rush yds
ours 17.4 / cons 16.3 / actual 14.5); RB carries .11 rush yds .00 rush TD .68.
Big WR/TE gaps (2.5+) are 72% TARGETS. With team volume taken out, our target SHARE gaps are
mostly right (slope WR .65, TE .55; when our share is 3+ pts above cons: ours .162 cons .116
actual .157; below: .210 / .253 / .221); team targets slope .59.
```
POS_KEFF_MULT WR:1 (was .5)  ALL -.001 / .000 / +.001 even; WR -.003/+.001/+.002, QB -.004/-.006/+.001
   2026 WR: |vs cons| .964 -> .956, |vs FTN| 1.064 -> 1.044, 3+ gaps 10 -> 8 (2+ 46 -> 49);
   QB 3+ gaps 13 -> 12; WR stars -.01 cons / -.04 FTN / -.02 actual  -> QUALIFIES by the tiebreak,
   position catch WR 2026 +.002 -> asked Joe
POS_KEFF_MULT WR:2           ALL -.002 / .000 / +.004 (WR 2026 +.007) FAILS
POS_KEFF_MULT TE:1           ALL +.001 / .000 / .000 (TE +.002/.000/-.003) FAILS (net +.001)
K_QB_RUSH 6 (was 3)          ALL +.001 / +.002 / +.001 (QB +.009 2025) FAILS
```

### REC_TD_OWN_K -- a receiver's own TD rate (2026-11-05) -- FAILS, off
Joe: "are we using the players usual TD rate or the teams or NFL average for everybody?" ...
"yes please test it, I would assume we need to test TE TD rate too". Receivers' TD weight =
target share x position league TDs/target x red-zone role (RZ_EXP .5) x WR1 season tier,
renormalised to the team's passing TDs. Test: his own TDs/target (last season + this season)
shrunk toward the position rate by K targets, in place of the league rate.
```
REC_TD_OWN_K WR:300    ALL +.004 / +.002 /  .000   WR +.008 / +.005 / -.002   fails
REC_TD_OWN_K WR:1000   ALL +.001 / +.001 /  .000   WR +.003 / +.002 / -.001   fails
REC_TD_OWN_K TE:300    ALL -.002 / +.002 / +.003   TE -.008 / +.010 / +.006   fails
REC_TD_OWN_K TE:1000   ALL -.001 / +.001 / +.001   TE -.004 / +.003 / +.002   fails (near tie)
```
Tiebreak check (2026 wks 3-8): TE 1000 -- TE |vs cons| .912 -> .914, 3+ gaps 4 -> 5 (no help);
WR 300 -- WR stars +.06 further from consensus, +.08 from FTN. The red-zone role (his share of
targets inside the 10) stays the player-specific TD piece.

### POS_SPREAD TE / TOP_SHRINK WR (2026-11-05) -- ADOPTED
Joe: "I thought we were pretty bad for TE too. but yes do any test you think is helpful".
Scoreboard (research/scoreboard_vs_sources.py, wks 3-8, same player-weeks): published WR 5.01
(field 4.96-5.05, tie with consensus), TE 4.80 vs consensus 4.67; today's model rerun WR 4.98,
TE 4.70. Calibration slope of actual on our projection: TE .952 / .938 / .906 every season (top
TEs high -- TDs .51 vs .31, .52 vs .33 in 2024-25 -- low TEs low); WR 1.003 / .952 / .992 but
the 14+ tier high every season (yds/target 9.18 vs 8.94, 8.90 vs 8.65, 9.80 vs 8.68).
```
POS_SPREAD TE:.95                 ALL .000 / .000 / -.001   TE -.002 / -.003 / -.008  passes
TOP_SHRINK WR:14/.85              ALL .000 / -.001 / -.001  WR  .000 / -.002 / -.002  passes
both                              ALL .000 / -.001 / -.002  (net -.003)               ADOPTED
TE .92 + WR 14/.85                TE .000 / -.003 / -.010 -- 2024 gain gone, kept .95
```
2026 wks 3-8 vs consensus: WR stars .16 closer (FTN .26, actual .06); relevant TEs |vs cons|
.912 -> .851, |vs FTN| 1.042 -> .970, 3+ TE gaps 4 -> 1; WR |vs cons| .964 -> .944. Week by
week 2026 TE better 4 / same 1 / worse 2 (all within .03). Wk9: Bowers 13.29 -> 12.83, Kittle
13.05 -> 12.62, McBride 11.81 -> 11.45; Nacua 19.19 -> 18.42, St. Brown -0.36, Lamb -0.32,
Chase -0.29; backup TEs +0.17. Baseline saved 2026-11-05.
SPREAD_TO_QB (same day, Joe: "go ahead and test the QBs, but I feel like we were low on QBs a lot
already"): the receivers' WR/TE change in yards / TDs passed to their QB(s) so each team adds up.
ALL .000 / .000 / -.001, QB .000 / -.001 / -.005 -- ADOPTED; 2026 wks 3-8 QBs .04 closer to
consensus and FTN, QB 3+ gaps 13 -> 10. Wk9: Stafford 18.52 -> 18.25, Cousins -.22, Goff -.16.
QB level check: published 2026 wks 3-8 QBs -0.15 vs actual (consensus -0.09; cons 15+ tier
-0.60 vs -0.35). Today's model on all games, projected starters: -0.35 / +0.48 / +0.40
(2026: 17+ -0.3, 14-17 +0.6, under 14 +1.1) -- the QB rushing / style changes since then lifted
QBs; slope 1.08 / .91 / 1.18, no steady spread fix.

### MISS_TEAM_GAMES / MISS_TD (2026-11-05) -- 2 games ADOPTED, TD move off
Joe on Purdy wk9 (21.55): "He does not play nearly as well without Evans, remove Deebo and its
even worse"; both missed wk7 and the 2nd half of wk6. Purdy wks 1-5 with them 23.0 a game (8.4
yds/att, 13 TD / 2 INT); wk6 2nd half + wk7 without them 9.9 a game (7.2, 1 TD / 2 INT).
Bug-like gap: "absent" (VAC_EQ / VAC_TPRR / MISS_YPT) = played in calendar week-1 or week-2, so
SF wk9 (bye wk8, both out wk7) had nobody missing.
```
MISS_TEAM_GAMES 2            ALL -.001 / .000 / -.002 (net -.003)  QB +.001/.000/-.004  ADOPTED
MISS_TEAM_GAMES 3            ALL +.005 / -.002 / +.001  fails
MISS_TD .5                   ALL +.003 / +.001 / .000   QB +.020 / +.016 / -.013  fails
MISS_TEAM_GAMES 2 + TD .25   ALL .000 / .000 / -.003    QB +.010 / +.007 / -.017  (2026-only QB gain)
```
Wk9: Kittle 18.02 -> 16.30, CMC 21.88 -> 20.89, Purdy 21.55 -> 21.16 (254 -> 244 yds; TDs 2.46
unchanged -- SF -10 vs LV, total 51.5, 30.8 implied). Re-test MISS_TD wks 10-12.

### BYE_AWARE (2026-11-05) -- ADOPTED
Joe: "i'm concerned that you did not find that Evans and Deebo were both out in Week 7 why did that
happen?" The model had wk7 (its real targets); the "just went out" rule looked back by calendar
week, so the SF wk8 bye hid Evans (fixed by MISS_TEAM_GAMES 2 above). The bye hid a newly-out
role player (10%+ of touches) 10 / 5 / 2 times in 2024 / 25 / 26. Deebo: no snaps wk6 or wk7
(last played wk5) -- two missed games, treated as already absorbed, as designed.
Same blind spot found in injury_confirmed: a snap collapse is an injury exit when the report that
week or "the next" lists him -- read as week+1, the bye after the game. BYE_AWARE = the team's
previous GAME (and live, the Sleeper tag backs his team's last game). ALL even every season, WR
2024 -.002 -- adopted as a correctness fix. Calendar half-life weights are unaffected (a bye
shifts every past game equally).

### K_RZ re-test (2026-11-05, Joe: Parkinson "so high"; Raridon "not replacing [Henry's]
productivity 100%")
Both lean on the red-zone role: Raridon 3 of NE's 14 targets inside the 10 in 2026 (21% vs 9%
overall), Parkinson 3 of LA's 17 (18% vs 6%; 2025 10 of 57 vs 10%) -> 0.42 TDs each.
```
K_RZ 40 (was 20)   ALL .000 / .000 / -.001   TE +.002 / .000 / .000   WR 2026 -.002
K_RZ 80            ALL .000 / +.001 / -.001  TE +.004 / +.001 / .000
```
Trusting red-zone roles less makes TEs worse (2024) -- kept 20. Raridon wk9: 5.1 targets (his
recent ~4 beside Henry -- last 4 games Raridon 16 targets, Henry 19 -- plus ~1 of Henry's); model
alone with Henry in 5.36, with Joe's calls 7.89 vs Henry's own 8.89. Parkinson: 6 / 6 targets in
wks 6-7 (Adams out since wk7), DNP Wed (ribs), missed wk8 -- projected as playing (no call).
Rams TE split (Joe: "together both don't usually do well, its maybe one of them"): 2025 both played
8 g -- Parkinson 2.9 tgt / 6.2 pts, Higbee 3.5 / 5.1; one alone -- Parkinson 4.7 / 8.7 (7 g),
Higbee 4.0 / 8.8 (2 g). 2026 both 6 g: Parkinson 3.2 / 3.9, Higbee 4.3 / 6.0. Wk9 projection 4.0 /
7.31 and 4.0 / 7.00 (TDs .42 + .30 + Allen .25 vs Rams TEs 4 TDs in 8 games). League-wide check
(current model, TEs 3+ projected targets): two-TE committees proj - actual -0.57 / -0.18 / +0.05,
lone TEs -0.29 / -0.53 / +0.19 -- committees are NOT over-projected in general, so no rule; a
Rams-specific pattern for Joe's calls. Roles P TE1 / H TE2 change nothing (model order already
P first). What-if Parkinson OUT: Higbee 8.50 (4.8 tgt), Allen 5.54, Nacua 19.67.

### HALF_LIFE_TGT_POS TE (2026-11-05) -- fails, off
Joe on Higbee 8.50 (TE10): "Shouldn't the model be smart enough to know the role is not consistent
and not give him basically his ceiling projection?" His 8.5 = Rams 37.3 projected attempts (last 3
games 33 / 29 / 25; wks 3-5 55 / 51 / 54) x 14.3% share (recent 12.5 / 10 / 8%, + part of
Parkinson's) + 0.39 TDs (1 TD in 8 games) with Adams and Parkinson out. Faster recency for TE
target share: TE 2 weeks TE +.005 / +.003 / -.001 (ALL net +.001) fails; 3 weeks +.001 / +.001 /
.000. Volatility itself does not lower an average (a Monte Carlo returns the same mean); the
judgment on a shrinking role is Joe's Call number.

### Model vs Joe's published RANKINGS (2026-11-05, research/rank_check.py)
Joe: "the model and the rankings are waaaaay off in quite a few spots ... Ideally these projections
become my rankings in the future too so they need to be really really good." Wks 4-8, Joe's
published top N (QB 24 / RB 36 / WR 48 / TE 24) who played; rank correlation with actual finish:
QB rankings .455 / model as published .444 / today's model .461; RB .462 / .475 / .456; WR .305 /
.291 / .325; TE .278 / .226 / .250. 5+ spot disagreements, whose rank was closer: RB model 21 vs
15; WR 52 vs 47; QB rankings 11 vs 7 (Darnold in 6 of 19 -- model higher every time; Bryce Young
model low twice); TE rankings 13 vs 6 (model high on low-tier TEs: Gadsden, Ferguson, Andrews,
Barner, Otton). Small samples (5 weeks).

## PLAY-CALLER PASS TENDENCY (study, 2026-11-08 -- not built)
Joe: when a play-caller changes teams, blend the team's last-season pass rate with the caller's rate
elsewhere (same QB, no big roster change). playcallers.csv (ESPN preseason guides 2023-26, 128 rows;
mid-season changes still to fill) + research/playcaller_proe.py (pass rate and PROE from nflverse xpass).
Predicting 2024-26 team-season pass rate from last season, mean abs error (pass-rate pts):
  caller moved teams, his last season known (n=14): team-only 4.68, +25% caller 4.55, 50% 4.64, caller-only 5.63
    same QB (7): team-only best 4.40; new QB (7): 50% best 4.45 (vs 4.95) -- opposite of the hypothesis, n tiny
  PROE year to year: same caller r=.46; caller changed: team's old PROE r=-.39, caller's old PROE r=.10
  model-style prior (w x team last + (1-w) x league): same caller w=.5 2.99 (best); changed caller w=.5 2.74,
    w=.25 2.76 -- today's 50/50 TEAM_PRIOR_W_RATE is already right for both groups
Verdict: a caller's tendency on another roster barely carries (r=.10); nothing to build yet. Revisit with
2018-22 caller lists (more moves) -- 18 new callers in 2026 alone. Preseason only; k=8 takes over in season.
EXTENDED 2026-11-08 (Joe OK'd pbp 2016-20 download; playcallers.csv now 2016-26, 380 rows incl. 27 mid-season
changes, 65 UNVERIFIED): test 2017-26, weeks credited to whoever called them, opening caller scored on his weeks.
  caller new to team w/ 8+ game history elsewhere (n=53): CALLER's last PROE vs new team's PROE r=-0.00
    (verified-only n=48: .04); TEAM's last PROE r=.46 even with the new caller (same caller r=.53)
  model 50/50 team+league prior: 2.85 MAE; + caller shift .25 2.90, .5 3.37, 1.0 4.65 (worse every step)
    new QB only (24): 2.99 -> 2.88 at .25 (verified 3.11 -> 3.05) -- tiny, not worth a rule
  w x team + (1-w) x league: .5 best overall (3.13), .25-.5 tied for new callers -- current TEAM_PRIOR_W_RATE stands
Verdict: REJECTED. A team's pass tendency follows the team (roster, QB, front office), not the play-caller.

## TE SLOWER SHARES (2026-11-10, Joe: "lets test whatever we have to for TE"; baseline re-saved with wk9)
Why: wks 3-9 our TE departures from consensus were right only 40% (1-2 pts) / 29% (2-3 pts); bias even
(+.26 vs +.21). TE miss vs consensus is spread evenly: targets RMSE 2.61 vs 2.50, rec 2.20/2.14, yds 27.3/26.8,
TD .52/.51 -- it's WHICH TEs get the targets.
ALL / TE change vs baseline 5.366/5.260/5.140 (TE 4.055/4.305/4.276):
  POS_KT_MULT TE 2      ALL .000/.000/-.001  TE +.002/+.002/-.008   cleanest; 2026 TE better wks 2-4,6-9, worse wk5
  POS_KT_MULT TE 2.5    ALL .000/+.001/-.003 TE +.004/+.005/-.014
  POS_KT_MULT TE 4      ALL +.001/+.002/-.004 TE +.010/+.014/-.021
  POS_KT_MULT TE 1      ALL .000/.000/+.003 TE .000/-.002/+.014  FAILS
  ROUTE_MODEL_W_POS TE 0  ALL -.001/+.001/-.001 TE -.002/+.008/-.008
  HALF_LIFE_TGT_POS TE 8  ALL .000/.000/-.001 TE .000/.000/-.003
  POS_KEFF_MULT TE .75  ALL even, TE +.002/.000/-.002
  TE 2.5 + route 0      ALL -.001/+.003/-.004 TE +.002/+.015/-.025
  TE 2.5 + half-life 8  ALL .000/+.001/-.003 TE +.004/+.006/-.016
Pattern: slower TE shares help 2026, hurt 2024-25 TE -- a 2026-only signal (re-test wks 10-12). Moves a TE
0.1-0.3 pts a week; far smaller than the ~0.14 pts/player-week gap to consensus. Not the main lever.

## TRADE FIXES (2026-11-10, wk10 trades: Cousins LV->MIN, Downs IND->KC, Allen IND->SF)
1. QB backups behind a starter TRADED IN were judged on the starter's weeks -- weeks he started for his OLD
   team, when the backups were starting for theirs (Kyler kept 21% of MIN's attempts behind Cousins' START;
   Cousins 9.5 pts / 21 att). Now only weeks the starter played for THIS team count (_QB_TEAM_WK, current
   season only). Cousins 12.9 / 28.6 att, Kyler 0.3. Backtest even (.000/.000/.000).
2. A player traded AWAY was skipped by vacated roles (he is in the pool, for his new team), so plain
   normalisation handed his share around by size -- IND: Warren 11.0 targets. Now his old team treats him as
   absent (VAC_EQ / VAC_TPRR). Warren 9.4, Treadwell 3.8 -> 4.4, Burks 2.3 -> 3.0, Dulin 2.3 -> 3.0.
   Backtest ALL .000/-.001/.000 (TE -.002/-.005/.000) -- net gain, kept.
Study (2023-26, 157 team-games a 15%+ WR missed): remaining WRs gained 1.76x their proportional share of
his targets, TEs 1.06x, RBs 0.56x -- the model's split still leans proportional (next test).
3. (2026-11-11) The bench check (availability: no snaps in his team's last game + 3rd or deeper) removed a
   player TRADED in -- Keenan Allen had no SF snaps because he played for IND. Now snaps for any team's last
   game count. Backtest unchanged.

## VAC_EQ_POS (2026-11-11, Joe: Rams wk10 TEs too high with Puka out -- TEs got 43% of LA targets vs 26% season)
Even split of an absent WR's share among the remaining WRs (instead of VAC_EQ .25), ALL vs 5.366/5.260/5.140:
  WR .50   +.004/+.001/-.002  (TE 2026 -.011)  FAILS net +.003
  WR .75   +.011/+.009/+.002  FAILS            WR 1.0  +.020/+.019/+.009 FAILS
An EVEN split hands WR5/WR6 the same bump as the WR3 -- the study's 1.76x is concentrated in the next man up.
Next idea (not built): same-position split by route share / depth slot rather than evenly. Off ({}).

## ELITE_FADE (2026-11-11, Joe on Metcalf: "he is no longer on a cold stretch")
Elite last-season efficiency weight fades to EFF_PRIOR_WEIGHT as this season's games pile up.
vs current code (ALL 5.366/5.259/5.140): 4-10 games .000/.000/.000 (QB 2025 +.002); 6-8 +.001/.000/.000;
2-8 .000/.000/+.001 FAILS; 6-12 / 8-8 +.001/.000/.000. Wk10 moves only Lamb/Chase/Olave/London (+-0.25).
Not adopted -- no gain. NOTE: Metcalf is NOT lifted by the elite rule (fade leaves him at 11.96). His
11.96 = 9.0 tgt (26% of a 36.6-att, 49.5-total game; he averages 8.0, 6 in wks 7-8) + 0.43 TD (1 in 8 games)
+ efficiency shrunk toward the league (last season at weight 0 still gives 11.05: 6.5 yds/tgt vs his 5.9).

## 2026-11-12 pass (top WRs, TE matchup, Saints backs)
Calibration by projected-target tier (backtest dumps): WRs projected 9-10 targets score 14.5/15.1, 13.9/14.1,
14.7/15.4 (proj/actual 2024/25/26); 10+ : 15.7/21.6 (n12), 15.9/15.2, 17.1/17.8 -- about right on average,
a little low in 2024 and 2026. TE tiers level; the TE problem is ORDER, not level.
TGT_TRIM_EXEMPT (proven alphas skip the WR trim; games, tgt/g): 4/10 +.000/-.001/+.002 FAILS; 4/9 same;
3/11 FAILS; 4/9.5 FAILS; 6/10 .000/-.001/-.001 passes -- sign flips with the games cutoff = noise. Off.
MATCHUP_EPA_BETA_POS TE 0: TE -.004/-.008/+.020, ALL fails; TE .25: TE -.006/-.010/+.009 fails (2026 worse).
The TE matchup helps 2026; Fannin wk10 was one case, not the TE leak.
NO backs: Kamara 7/6/6 carries wks 6/7/9 whoever leads (Miller 20, 8; Estime 15). Model wk10: Estime 10.1,
Kamara 8.3 -- the replacement does not inherit the departed lead back's role (idea: role inheritance).
FILL-IN LEAD BACK (lead back absent, the back we project to lead; n 32/29/12): carries 11.5/11.7, 11.8/13.1,
12.2/11.2 (proj/actual) -- no inheritance rule; targets 2.2/3.2, 2.1/2.7, 2.2/2.4 (short every season).
VAC_EQ_POS RB.t (absent back's TARGETS split among the backs): .5 +.002/-.002/.000 even; .75 FAILS +.003;
1.0 FAILS +.008. Off.
CHANGED_KT_POS (less weight on a new-team player's old-team share): TE .1 +.001/-.001/+.002 FAILS (TE 2026
+.010); TE .5 FAILS; TE/WR/RB .1 FAILS +.010 (WR +.009/+.005/+.012). Old-team history HELPS -- Likely is the
exception, not the rule. Backup-TE-on-starter's-return = ABSENT_GAME_W (tested 10-29: WR/TE .5 net +.004, worse).
TE 2x (POS_KT_MULT TE 2.0) ADOPTED 2026-11-12 (Joe: 'i'm good with that test'); re-test wks 10-12.

## CUT NEWS (2026-11-12, Joe: the Kendre Miller cut 'should have been caught by the code')
news.py: CUT tag when cut/waive/release sits next to THIS player's name (multi-player headlines no longer
share tags; waived/released no longer SIGNED). availability: newest roster-move item a CUT by his current
team in the last 21 days -> removed ('news: cut by his team'); Joe's sheet call wins. Backtest unchanged.

## RE-SIGNED / PRACTICE-SQUAD PLAYERS (2026-11-12, Joe: "know if they were picked up again"; Mitchell)
- Sleeper's team (matched by name + position among this season's players) moves a player within hours of a
  signing or trade; the team-moves file still wins. Kendre Miller NO -> DAL.
- A not-playable roster row from ANOTHER team is ignored as stale (his "CUT" by NO).
- Practice squad (DEV) + offensive snaps in his team's last game = treated as available (repeat elevation:
  Mitchell PHI, Herbert ATL). Out / Doubtful / Sleeper tags still remove him.
Live-only; backtest unchanged.
- Practice squad + newest roster-move news is a signing/elevation in the last 6 days = available (first call-up, no snaps yet). Joe 2026-11-12.

## 2026-11-14: share calibration, league pass volume, SHARE_PRIOR_FADE (Joe on Likely: 27% season, projected 21%)
Calibration by season-to-date share (4+ games; season / projected / actual next week), 2024/25/26:
  WR 24-30%: 26.5/25.5/26.2, 26.9/26.9/27.0, 26.7/25.7/25.9   WR 30%+: 33.0/29.6/30.1, 33.1/29.5/30.6, 32.4/31.3/33.4
  TE 22%+: 25.2/25.0/25.6, 25.0/25.9/23.3, 27.1/26.2/23.0     RB carries 60%+: 66.7/64.7/65.1, 65.0/63.0/62.5, 67.7/68.2/64.3
  top-2 pair at 50%+ combined: 54.6/51.1/52.8, 53.0/49.2/49.2, 53.7/51.1/48.2 -- shares are calibrated league-wide.
Likely wk10 = NYG-specific: pair at 56.5% pulled to 47%; 8.6% went to Desrosiers + Hyatt (0 targets).
LG_VOL_K 8 / 1 (league volume baseline follows this season faster): no change in any season (K 32 is already
~90% this season by wk10). 2026 pass attempts still project 32.5 vs 33.2 actual -- cause not found.
SHARE_PRIOR_FADE (prior weight x F/(F+games)), vs 5.367/5.259/5.148 (2026 now wks 2-10):
  all F16 .000/.000/+.003; F8 +.001/.000/+.005 FAILS; F4 +.002/+.001/+.008 FAILS; WR+TE F8 FAILS;
  TE F8 TE -.001/-.001/+.009; TE F4 TE .000/.000/+.017. Leaning harder on this season's share is WORSE,
  most of all for TEs in 2026 -- even with Likely's wk10 in the sample. Off.
WHO THE FADE HURTS (all-position F8 vs current, weeks 6+, 2024-26, RMSE; role = this season's touches vs last):
  role about the same: WR +.006, RB +.003   TE role DOWN +.020 (they bounce back)   WR role UP +.003
  helps: no last season (TE -.011, RB -.004, WR -.003), WR role DOWN -.003, RB role UP -.004.
SHARE_PRIOR_FADE_DOWN (fade only when this season's share < r x prior -- the BTJ case): WR F8 r.8 +.000/+.001/
  (2026 n/a) FAILS; WR F4 r.8 -.001/+.001 even; WR+RB F4 r.7 -.001/+.001 even. No gain -> off.
FADE_GROUPS (Joe: "there was some positives. why not use those?") -- fade only for the groups that improved
(no last season / WR role down / RB role up), vs current code 5.367/5.259/5.148 (2026 wks 2-10):
  all three F8 .000/.000/.000; F4 .000/.000/.000 (TE 2025 -.007, 2026 +.004; RB 2024 +.003); F2 .000/.000/.000
  new only F4 -.001/.000/+.001 (WR/TE 2026 worse); WR_down F4 -.001/+.001/.000; RB_up F4 .000/.000/.000.
Every version a wash -- the group gains (picked after seeing them) were offset elsewhere. Off.

## 2026-11-17 star WRs (Joe: "their ceiling games make us look real bad when we are that low"; JSN)
Published finals wks 3-10, WRs by consensus tier (ours / cons / actual): 15+ 16.8/16.9/17.2 (n35);
12-15 12.1/13.1/12.8 (n79); 9-12 9.9/10.3/10.4; 5-9 6.9/7.0/7.2. Target-share calibration by
season-to-date share is level (30%+: projected 30.4%, actual 30.9%; 25-30%: 25.8 / 26.9).
Per player wks 3-10 (proj/actual): JSN tgt 9.6/10.9, TD .58/.75; Nico tgt 7.1/7.5, ypt 9.1/9.0, TD .38/.67;
Parker tgt 6.6/6.6, ypt 9.0/10.1, TD .36/.71; Jefferson tgt 9.1/8.2 (we are HIGH, consensus higher).
JSN share: 37.1% 2026, 35.8% 2025; model wk10 blend .351 -> route model .338 -> /1.060 team sum -> .326 x 27.7.
vs baseline re-saved with wk10 graded (2024 / 2025 / 2026 ALL):
  TGT_TRIM=None                   -.002/+.001/.000  net -.001 passes (WR -.004/+.001/-.001)
  TGT_TRIM=WR:0.8/9               -.001/.000/.000   net -.001
  TGT_TRIM=WR:0.6/10              -.001/.000/.000   net -.001
  TOP_SHRINK=None                 -.001/+.001/.000  even (2026 QB +.003)
  NORM_EXCESS_P=0.5               -.001/-.001/.000  net -.002 (TE -.003/-.002/-.003)  <- ADOPTED
  NORM_EXCESS_P=0                 -.002/.000/.000   net -.002 (2026 QB +.002, RB 2024 +.004)
  NORM_EXCESS_P=0.75              -.001/.000/.000   net -.001
  NORM_EXCESS_P=0.5 + TGT_TRIM=None  -.003/.000/.000 net -.003 (WR -.006/+.003/.000) -- trim is Joe's 11-04 pick: his call
Ablation (wk10 live, no calls), JSN pts/targets: base 15.2/9.0, no TOP_SHRINK 15.4, no route 15.4/9.1,
no VAC 15.4/9.1, no trim 15.3, no ROLE 15.2, LG_VOL_K 0 15.2 -- nothing single explains him.
Follow-up (same day; vs the NORM_EXCESS_P baseline), all FAIL:
  ROUTE_MODEL_W_POS WR 0.2  net +.003 (2026 +.001) | WR 0  net +.016 (2026 +.008) | WR 0.6 net +.008
  POS_KEFF_MULT WR 0.25 (less yds/tgt shrink) net +.003 (2025 QB +.006) | WR 1.0 net .000, 2026 +.002
Team volume (backtest team dump, skill targets proj/actual): 2024 30.7/31.2, 2025 30.7/30.3, 2026 30.8/31.5 --
2026 low only wks 3-6 (league threw a lot), wks 7-10 level (wk10 31.2/31.3). Nothing to fix league-wide.
JSN wks 3-10: targets 9.6/10.9 = share (33.9% proj vs 35.7%, ~0.55 tgt) + SEA volume (28.4 vs 30.5, ~0.7 tgt;
all from two shootouts, 45 and 46 targets -- the other six games SEA threw 25.5, under our number).
WR tiers cut by OUR projection (wks 3-10, ours/cons/actual): 15+ 17.0/16.7/16.3; 12-15 13.1/13.4/14.1;
9-12 10.4/10.6/10.8; 5-9 6.6/6.9/7.1 -- below 15 points we run ~0.3-1.0 low (consensus too, a bit less);
cut by consensus the 12-15 gap looks bigger than it is (selection). RMSE about even every tier.

## 2026-11-17 top of the slate (Joe: "maybe we aren't adjusting high enough on the very top, like top 2-3 each week")
WRs ranked each week by OUR backtest projection, proj/actual (targets): WR1-3 2024 15.9/16.9 (9.4/9.6),
2025 15.8/14.6 (9.6/9.6), 2026 17.2/20.3 (10.2/11.5); WR4-6 14.4/11.4, 14.2/15.3, 15.1/14.1.
Published 2026 wks 3-10: top 3 by ours 17.5 / cons 17.0 / actual 16.8; top 3 by consensus 17.3 / 17.3 / 18.3
(targets 10.4 vs 12.0) -- whichever list you rank by looks high (selection).
TOP_RANK_BOOST {WR: (N, mult)} (points, targets scaled too) vs baseline (ALL 2024/2025/2026, WR):
  3 x1.05  -.001/+.002/-.003 net -.002 (WR -.001/+.003/-.007)     3 x1.07 -.002 (2025 WR +.005)
  3 x1.10  .000/+.005/-.005 even (2025 WR +.009)                   5 x1.05 FAILS (+.003)
  2 x1.05  -.002/+.001/-.004 net -.005 (WR -.003/+.001/-.010)  <- ADOPTED
  2 x1.08  -.002/+.002/-.006 net -.006   2 x1.10 -.002/+.003/-.007 net -.006 (2025 WR +.005)
  1 x1.08  -.003/+.002/-.001 net -.002   3 x1.10 + TOP_SHRINK None FAILS (2025 +.007)
  3 x1.05 points only (targets unscaled): same as with targets.
  With the boost adopted, TGT_TRIM=None now FAILS: net +.004, 2026 +.002 (WR +.005) -- the trim stays.

## 2026-11-17 WR patches: is there a natural cause? (Joe: "find what would naturally get the boosts/adjustments")
Raw model (TGT_TRIM, TOP_SHRINK, TOP_RANK_BOOST all off), WRs ranked by our projection, pts gap split
(actual - proj) into share / team volume / ypt / TD:
  WR1-2  2024 +0.2 share +0.4 vol | 2025 -0.3 / -0.6 (TD -0.6) | 2026 +0.3 / +1.4 (team threw 36.4 vs 34.0)
         -> the top two's SHARE is right every season; their miss is team volume + TDs, sign flips by season.
  WR3-6  share too high every season: 28.1/25.5%, 28.6/28.2%, 30.0/28.1% -- what the trim was catching.
WRs projected 24%+ share, by share vs last season (proj/actual share, all 3 seasons): steady 28.0/27.9;
UP 4+ pts 28.2/26.4 (2024 -2.2, 2025 -0.8, 2026 -3.5); DOWN 27.1/26.6; no last season 28.2/28.8.
RISER_KT (kt x M when this season's share is 4+ pts over the prior; RISER_MIN, RISER_SAME_TEAM), vs baseline:
  2/.04 net -.001 (2024 WR +.004, 2026 WR -.005, TE +.003)  3/.04 FAILS +.001   2/.04 min .22 even
  3/.04 min .22 FAILS   2/.04 same team FAILS +.003   2/.04 min .22 same team FAILS
  with all three patches off: patches off alone +.009 (2026 +.006); + RISER 2/.04 (min .22) +.008.
Conclusion: the riser share bias is real but is not what the patches do; they work as shrinkage of the
extreme WR projections (regression to the mean), with the top two (long, stable records) the exception.
RISER_KT left in the code, off.

## 2026-11-17 RB highs (oddity_rate: 16 of our 35 breaks were RBs too high, net -12 pts)
research/rb_breaks.py, 18 weeks 3-10 we were 3+ over the other sites: carries ours 16.9 / field 11.3 /
actual 11.7; targets 3.9 / 2.3 / 3.4; rush TD .55 / .41 / .61 -- the gap is CARRIES. Backtest carries are
calibrated in every bin all 3 seasons (17-20: 18.4/18.9, 18.3/15.9, 18.4/17.6), so the causes were live:
  one-back backfields (pool missing the backups): Warren x3, Shipley (18.2 live vs 9.3 backtest; Pierce 11
  carries), McLaughlin (15.1 vs 6.4; Estime), Hubbard, Cook -- wks 3-7, before RB_MIN_BACKUP (10-24) and
  the pool-add fix (11-15); wrong availability: Singletary wk10 (Skattebo auto-OUT by late_news, played 18).
  Lead backs 20+: 21.1/19.9, 20.8/19.1, 21.5/19.7 -- CARRY_TRIM_K .75 FAILS (+.002), AT 18 K .6 FAILS
  (+.003, 2026 RB +.009), K .8 AT 14 FAILS (+.003). Current trim stays.
late_news: an ESPN Out before the game-day list is posted no longer switches a player whose report is
BLANK either (only Out / Doubtful on the report does).

## 2026-11-17 JSN / top-WR tests (Joe: "we didn't really fix the fact that we are off on JSN")
JSN backtest 2026 wks 2-10: raw share 36.5% (actual ~34-36%) -- the share is right; TGT_TRIM takes him from
~10.1 to ~9.6 targets every week (actual avg 10.9). Live wk10 was 8.7 (team volume/sheet), backtest 9.66.
Published wks 3-10, top-12 WRs each week (by avg of ours+consensus): WR1-4 ours 16.9 / cons 17.0 / actual
17.4; WR5-8 13.8/13.9/14.1; WR9-12 11.8/12.9/12.6. Low on Chase (-4.3), JSN (-3.3), Puka (-2.2), Lamb (-2.0);
high on Jefferson (+3.2), St. Brown (+2.5), Olave (+2.1), London (+1.6) -- consensus misses the same way.
Raw (untrimmed) WR targets by raw bucket, proj/actual: 9.5-10.5 9.87/9.64, 9.98/9.24, 10.07/8.79 (too high
all 3 seasons -> trim is right); 10.5-11.5 10.85/11.50, 10.88/10.64, 10.92/10.30 (mixed).
PERSISTENCE: WRs we were 3+ pts low on over their prior 4+ games, next-week miss -0.48 / +0.07 / +0.84
(corr .11/.00/.06) -- being low on a WR for weeks does NOT predict being low next week (targets slightly:
+0.3/+0.5/+1.0). No player-specific correction.
POS_KT_MULT WR 1.0 (more weight on this season): ALL +.002/+.002/+.002 FAILS (WR +.005/+.005/+.007).
POS_KT_MULT WR 2.25 (more weight on last season): ALL +.001/+.001/-.001 net +.001 FAILS. WR 1.5 stays.
(TD own rate REC_TD_OWN_K and TGT_TRIM_EXEMPT already failed 11-05 / 11-12.)

## 2026-11-17 OWN-LEVEL TRIM (Joe: "can we have the trim have exceptions? and adds/removes people as it deems necessary")
TGT_TRIM_OWN {pos: (min games, mult, floor)}: with 6+ games (this season + last) the trim line is
max(floor, mult x his own targets a game) instead of the fixed 9. vs baseline (ALL 2024/2025/2026, net):
  WR 6/1.0/9 (exceptions only)  +.001/.000/.000  FAILS      WR 6/1.0/8  -.000 even
  WR 6/1.0/7  +.003/-.002/-.002 net -.001                   WR 6/1.05/7 net -.001   WR 10/1.0/7 net -.002
  WR 6/1.0/6  +.001/-.003/-.004 net -.006                   WR 10/1.0/6 net -.006   WR 6/1.1/6 net -.003
  WR 6/1.0/5  .000/-.003/-.004 net -.007 (WR -.002/-.005/-.006)  <- ADOPTED      WR 6/1.0/4 net -.005
  + TE (TGT_TRIM TE keep .6 / .8, own 6/1.0/3): net -.006 / -.007, TE +.012/+.015/-.019, +.003/+.005/-.012
    -- helps 2026 TE only, hurts 2024-25 TE: NOT adopted (2026-only signal; re-test wks 11-13).
  + CARRY_TRIM_OWN 6,1.0,15 / 12 alone FAIL; with the WR rule, floor 8 net -.004, floor 10 -.005 (2026 RB
    +.012/+.009) -- worse than WR alone, off.
Who moves (2026 backtest): lifted 38 WR-weeks, tgt 10.37->10.86 vs 10.58 actual; cut 207, 7.17->6.79 vs
7.01. JSN 9.9->10.1 (act 10.9), Chase 10.1->10.7, Puka 11.2->11.9, Lamb 10.0->10.2, Jefferson 9.1->8.8 (7.9).
Miss: Matthew Golden cut ~1.1/wk (his rookie year drags his own level; 2026 actual 9-13) -- the riser case.
TRIM_OWN_PRIOR_W (weight on last season's games in the own level; Joe on Golden, rookie year drags him):
  0 +.000/+.002/.000 FAILS; .25 net +.001 FAILS; .5 net +.001 FAILS; 0 with 4 games net +.003 FAILS. Stays 1.0.
Golden wk10: share 30.2% this season (9 g) vs 16.6% last, blend k 4.5 -> 25.6%, raw 27.9% / team 1.055;
GB projected 34.6 pass att a game wks 2-10 vs 36.4 actual (31 early -> 38-40 wks 6-7). Risers as a group
are still over-projected (RISER_KT, 11-17), so Golden is the exception the rules can't catch -- a review call.

## 2026-11-18 TEAM PERSONNEL CHANGES (Joe: "pulling harder and faster into using new usage rates for teams that
## had fairly major personnel changes during the offseason and then adjust again when there are major injuries")
Turnover = share of last season's targets held by players no longer on the team (team_turnover; PROJ_TURNOVER=1
prints it). 2026: NYG 53%, MIA 50%, WAS 49%, GB 39%, NE 38% ... DEN 3%, LA 0%.
STUDY (bare last-season share vs next-week share, 2022-26): best prior weight WR 4.5 games at <20% departed,
2 at 20-35%+; TE 4.5/3/2; RB no pattern. In the model it does not carry over:
  TURNOVER_KT 0.2,0.35,0.5 (holdover prior weight x.5 on remade teams)  .000/.000/+.002 FAILS (TE +.001/+.003/+.004)
  TURNOVER_KT 0.2,0.35,0.75                                              .000/.000/+.001 FAILS
  TURNOVER_PRE 0.2,0.4,0.75 (lean on the preseason half on remade teams) -.001/+.001/+.001 FAILS
  TURNOVER_PRE 0.2,0.4,0.25 (lean on last season instead)                +.001/-.001/+.002 FAILS
  Why: the model is already level on remade teams -- holdover WR/TE targets proj/actual, 35%+ departed:
  wks 2-4 4.90/4.89, 5-8 4.77/5.07, 9+ 4.82/4.77 (RMSE 2.48/2.66/2.47, LOWER than stable teams' 2.89/2.94/2.69).
  apply_vacated (departed shares to holdovers) + the preseason blend already do this job.
STAR OUT (OUT_LINEUP_K: blend teammates' share in the games the 18%+ star already missed). Study 2021-26 vs a
plain proportional hand-out: 3+ games 87.3 -> 75.8. In the model:
  OUT_LINEUP_K 2  +.007/+.005/+.006 FAILS   K 4 +.003/+.002/+.004 FAILS   K 6 WR/TE only +.001/.000/+.002 FAILS
  Why: on those weeks the model is already level -- teammate targets proj/actual with 1 / 2 / 3+ games
  without him 3.47/3.44, 3.80/3.91, 4.28/4.39; the K2 blend 2.209 vs model 2.208 RMSE. Recency (HALF_LIFE 4)
  + VAC_EQ / VAC_TPRR + same-lineup deflate already use the games without him. The study's baseline was weak.
All four settings left in the code, off.

## 2026-11-18 SEASON-AVERAGE PULL (Joe: "JSN, Golden, etc. all being under projected for targets is a huge problem
## and should not have to be adjusted manually. There needs to be a way for the model to figure that out.")
Calibration by season-to-date targets a game (WR, 4+ games; proj/actual next week): 7-8.5 7.43/7.51, 8.5-10
8.56/8.81 (8.32/8.63, 8.92/9.00, 8.17/8.77), 10+ 9.92/9.65 (9.35/9.39, 10.12/9.58, 10.33/10.00) -- the high-volume
group is NOT low as a group. Residual slopes (actual - proj targets) per season: WR season avg - proj +.14/+.06/+.14,
TE +.30/+.20/+.16, TE season share - proj share +10.6/+11.9/+14.4 (t 1.6-2.4); air-yards share, share volatility,
last season's share, last-3, team volume gap -- mixed signs.
SEASON_PULL {pos: (a, min games)} (projected receiving line moves a of the way to his own targets a game this
season, exit games skipped), vs baseline (ALL 2024/2025/2026; WR; TE):
  WR .15 + TE .25           +.002/+.004/-.006 even  (WR +.002/+.008/-.005, TE +.004/.000/-.020)
  WR .1 + TE .2             +.001/+.002/-.005 net -.002 (WR worse 2024-25)
  TE .25                    +.001/.000/-.004 net -.003 (TE +.005/.000/-.020)
  up only, WR .15 + TE .25  -.001/+.003/-.001 FAILS (WR 2025 +.008)
  up only, TE .25           -.001/-.001/.000 net -.002 (TE -.006/-.007/-.004)
  up only, TE .4            -.001/-.002/-.001 net -.004 (TE -.007/-.009/-.005)  <- ADOPTED (TE better every season)
  up only, TE .6 net -.002; TE .4 at 3 games FAILS (TE 2026 +.007); TE .25 at 6 games net -.001
  + WR .15 lineup-matched average (SEASON_PULL_LINEUP) up only: WR +.000/+.006/-.001; both ways WR +.001/+.005/-.005
  + WR .3 only when 1.5+ apart (SEASON_PULL_MIN_GAP): WR +.007/+.012/-.004 FAILS; 2.5+ apart +.004/+.003/-.003;
    WR .5 at 2.0+ apart +.016/+.009/-.004 FAILS.
WR pull lifted ~800 WR-weeks a season (mostly 4-5 target WRs): 2024 4.72->4.83 vs 5.00 actual, 2025 4.58->4.69
vs 4.52, 2026 4.96->5.06 vs 5.06 -- the group bias flips by season (league volume), so WR pull only fits 2026.
Biggest 2026 gain Golden (+30 sq-err); 2025 losses Puka, Shaheed, Egbuka, Keenan Allen. WR pull off.
TE adopted, 2026 per week (TE RMSE change): wk5 -.016 6 -.023 7 +.033 8 -.010 9 -.001 10 -.027 (better 5, worse 1);
2024 better 8 / worse 6 weeks, 2025 8 / 5. Likely wk5-10 6.9->7.7, 8.2->8.8, 7.9->8.7, 6.7->7.6, 6.0->7.1 (act 13/11/4/6/11).

## 2026-11-18 LINEUP-MATCHED SEASON PULL (Joe: "only be pulling WR2 toward his avg targets per game for when the
## WR1 was also healthy ... TE are mixed into this too cause there are some TE like Bowers, McBride")
SEASON_PULL_MATCH s: his average counts only games where each WR/TE teammate with s+ of the targets was in/out as
this week (their exit games skipped); _BIGGER = only teammates bigger than him; _IN_ONLY = no pull when one is out;
SEASON_PULL_CONSERVE {pos: c} = the extra targets come out of his teammates. vs baseline WITH the TE pull (ALL; WR; TE):
  match .15, WR .25/3 + TE              +.002/+.008/+.001 FAILS (TE +.010/+.009/-.004 -- matching hurts the TE pull)
  match .15, WR .4/3 + TE               +.004/+.012/+.003 FAILS     both ways WR .25 +.006/+.010/-.001 FAILS
  match .15, TE only                    +.001/+.002/.000 FAILS
  match .20 bigger in-only, TE only     .000/+.002/-.001 FAILS (TE -.001/+.005/-.006)
  match .20 bigger in-only, WR .25/3    +.001/+.006/+.001 FAILS (WR +.001/+.009/+.001)
  match .20 bigger in-only, WR .15/4    .000/+.004/-.001 FAILS (WR .000/+.005/-.001)
  match .20 bigger (not in-only) WR .25 .000/+.006/+.001 FAILS
  conserve WR 1.0, WR .15/4 (unmatched) .000/+.003/-.001 FAILS (WR +.001/+.004/-.003, QB 2025 +.003 not +.006)
  conserve WR 1.0, WR .25/4             +.002/+.005/-.001 FAILS    conserve .5 WR .15 .000/+.003/.000 FAILS
  conserve + match .20 bigger in-only WR .25/3  +.001/+.006/.000 FAILS
Every WR pull makes 2025 worse (WR +.004 to +.020), whichever games are averaged; 2026 WR at best -.003.
Matching the lineup did not rescue it, and it HURT the TE pull (fewer games -> noisier average). Main: TE unmatched.
SIDE VERSION "wrpull" (VARIANTS; Joe OK'd): TE as main + WR .15/4 matched (.20, bigger, in-only). Backtest
ALL .000/+.003/.000, WR .000/+.005/-.001. Runs with lock/rerun next to current/noqbtd/epa; judge live wks 11-13.
Wk10 2026: Golden 7.56 -> 7.96 (his 10.2 a game), JSN 10.09 -> 10.23 (11.0).

## PER-PLAYER EXCEPTIONS (2026-11-18, Joe: "can we add exceptions into the model for certain players that are constantly over or under projected")
Study on the walk-forward dumps (current model, TE season pull in), each player-week corrected by that
player's OWN past misses this season (weeks before it only), shrunk n/(n+K). Not in project.py.
- Persistence: players missed the same way in 75%+ of 6+ games. Going forward they keep missing that way
  only 31-68% of games (about a coin flip). UNDER groups keep about 1/3 of the miss in points
  (+4.4 -> +1.8, +4.9 -> +0.3, +5.4 -> +3.3; 5-10 players each). OVER groups keep about none (-2.5 -> -0.1, +0.1, +1.0).
- Points correction, both ways: worse in every season at almost every setting (K 4-16, min 3/5 games,
  same-way 0/.7, last season's miss as 0/3 games). For example, K8 min5 same.7: +.013 / +.015 / -.002.
- Target correction, both ways: worse or flat (e.g. K8 min5 same.7: +.005 / +.000 / -.002).
- Points, UNDER only: 2025 worse at most settings (+.002 to +.031).
- Targets, UNDER only, 6+ games, 75% same way: K6 +.001/+.001/-.006, K10 +.000/+.000/-.004,
  K16 .000/.000/-.003. Flat in 2024-25; the whole gain is 2026 weeks 8-9 WRs (Golden, Burden, Lemon,
  Hutchinson). Week 10: +.006. A 2026-only signal, so NOT adopted. Re-test over weeks 10-12, and it would
  need the model's own past projections inside project.py (not built).

## STEADY RISERS + EARLY-SEASON CURVE (2026-11-18, Joe: "should we look back at adopting their season avgs
## faster ... I like the conditional testing of this. lets try it")
Steady = his share beat his prior (last season + preseason) by 3+ pts in 75%+ of his games (min games).
vs 5.363/5.254/5.192; also 2026 wks 2-6 / 7-10 and WR (Joe's 2026 rule, 11-18):
  faster adoption (prior weight x M for steady risers): 6 g x.5 +.0005/+.0002/-.0003; x.25 +.0010/-.0002/-.0002;
    4 g x.5 +.0009/+.0003/+.0014; up+down x.5 +.0001/+.0009/-.0003; WR+TE same as WR. NOTHING -- not the lever.
  steady risers skip the WR target trim: 6 g -.0006/+.0008/-.0020 (WR 26 -.004, wks 7-10 -.010); 5 g
    -.0005/+.0009/-.0028 (WR 26 -.006, both halves better); 4 g -.0004/+.0012/-.0015; 66% -.0023/+.0021/-.0020;
    85% +.0007/+.0001/-.0018; gap .05 -.0004/-.0002/-.0019. 2026 movers: Golden wks 6-10 7.3 -> 8.5 tgt
    (actual 11.4), Vele, M. Washington. 2024: Jennings 6.5 -> 7.5 (8.2), Higgins, Shakir; 2025 M. Washington
    5.7 -> 6.2 (3.6), JSN 9.3 -> 9.9 (7.5).
  early-season curve (prior weight x M through week W, carries too): thru 4 x.67 (faster) +.0013/-.0003/+.0025
    WORSE; thru 4 x1.5 -.0003/-.0001/-.0013; thru 6 x1.5 -.0002/-.0006/-.0015; thru 4 x2 -.0003/+.0002/-.0033;
    thru 3 x2 -.0008/-.0008/-.0027 (weeks 2-3 ALL better every season; by position RB/TE/WR flip by season).
ADOPTED together: KT_EARLY 3/2 + KT_STEADY 5/.75/.03/1.0 + TRIM_EXEMPT_STEADY: guard ALL -.002/+.001/-.005,
net -.006 (2026 halves -.0063/-.0044). Passes the old rule too. Judge live wks 11-13 (wk11: GB bye; moves Hutchinson only).
Answer to "when to adapt in early weeks": lean MORE on last season in weeks 1-3, then the normal curve.

## GOLDEN FOLLOW-UP (2026-11-18, Joe: "that not adjusting golden more is strange")
Golden wk10: share 30.2% this season, prior 16.6% counted as 4.5 games -> 25.6%; route model + team total ->
26.4% of GB's 32.2 = 8.5 targets (actual 10.1/g). On top of the adopted trim exemption (vs 5.361/5.255/5.187):
KT_STEADY_FAST (gap, x) -- big steady risers trust this season faster: .03 x.5 +.0008/.0000/-.0003;
  .03 x0 +.0022/-.0002/-.0008; .06 x0 +.0030/+.0001/-.0005 (WR 26 wks 7-10 +.004); .08 x.25, .10 x0 worse.
WHY: the lookalikes' targets come up closer to actual, but their efficiency was already projected too high
(2024 lifted: yds/tgt 7.55 proj vs 6.24 actual, TD/tgt .049 vs .019) so points get worse. Golden is the
exception (8.34 proj vs 8.52 actual yds/tgt).
+ KT_STEADY_FAST_YPT (only if his yds/target this season >= 7/7.5/8/8.5): still +.0014 to +.0027 2024, WR 26
  wks 7-10 +.004. FAILS. Off (code kept).
EXCEPTION LIST (Joe: "the model could look at the players in the exception list each week and see if they
still need to be there. and then look at other players to see if anybody needs to be added"), on the dumps:
add = missed same way in 75%+ of 6+ games, avg 1+ target; while on, + A x his avg target miss over the last
N games (points via his projected pts/target); off after a game missed the other way (rem1) or 2 (rem2).
  points-based: worse every season at almost every setting.
  targets, both ways: 2024/25 +.002 to +.012, 2026 -.000 to -.003.
  targets, LOW only, .33 x last 6, rem1: +.0016/+.0011/-.0030 (WR +.001/+.003/-.006) -- best balance;
  .75 x last 3: +.006/+.0055/-.0042. 2024/25 list members fell back (Shakir, Downs, Pickens, Jefferson, Rice);
  2026 list caught Golden, Burden, Hutchinson, Watson, Higgins, Lemon (misses: Boston, Raridon, A. Williams).
  Not built into project.py (needs the model's own past projections in-run). Waits on Joe's 2026-rule cap.

## 2026-11-18 ROLE PROMOTION BY PERSONNEL (Joe on Golden: "his new role is not being counted enough. Doubs is gone,
## Wicks gone, Reed hurt" / "make sure another player didn't come in and keep them at their place ... RB and TE the same")
Place = rank at his position by LAST season's share (carries for RBs) among the players who can stand ahead of him
this week; newcomers count by their own last-season share (no-history players by their prior), so a signing stays
ahead. Moved up from last season's place -> share prior + ROLE_PROMO x (league avg share at new place - old place).
STUDY (current model, holdovers, proj vs actual pts): promoted TEs beat the model ~+0.4 pts more than other TEs in all
three seasons (Kraft 24, Barner/Strange 25); WRs only in 2026 (Golden, Burden, M. Washington); RBs no.
IN THE MODEL -- every version fails (ALL 2024/2025/2026, own position in brackets):
  who = active this week   x1   WR+TE +.008/+.004/+.001 (WR +.014/+.009/+.004)   TE only +.005/-.001/+.005 (TE +.016/+.002/+.017)
                           x.5  WR+TE +.004/+.002/+.001   RB x1 +.002/.000/+.003 (RB +.007/.000/+.011)
  who = recent (active or in last 3 team games: a long injury promotes, a one-week one does not)
                           x1   WR+TE +.006/+.004/+.001   WR +.003/+.004/-.002 (WR +.008/+.009/+.002)   TE +.003/.000/+.003
                           x.5  WR+TE +.003/+.002/+.001   RB +.001/.000/+.001
  who = roster (offseason departures only)
                           x1   WR+TE +.003/+.003/+.003   x.5 +.002/+.001/+.001   TE x.5 .000/.000/+.001 (TE +.001/+.001/+.004)
Why: when starters leave, the WHOLE room moves up a place (GB 2026: Watson, Golden, Melton, Savion Williams all
promoted). Team targets are fixed, so the lifts get normalized back down and the depth players -- whose place gap is
largest relative to their share -- gain most. Golden went DOWN, 10.7 -> 10.3 pts (actual 14.7); Melton 1.9 -> 2.6
(actual 0.5). apply_vacated (departed shares to holdovers by their old share, x.5) + this season's games already do
the room-level job; what the model misses is WHICH holdover takes the departed starter's role, and the place order
from last season cannot tell that (Golden was GB's WR5 by share in 2025). GB team targets are fine (288/318, 23 of
the 30 in wk3's 51-target game); the miss is the split -- Golden 7.4/9.9 tgt, Watson 7.1/7.9, Kraft 6.4/5.6.
ROLE_PROMO / ROLE_PROMO_POS / ROLE_PROMO_WHO left in the code, off.

## 2026-11-18 EXCEPTION LIST BUILT INTO THE MODEL (EXLIST) -- ADOPTED .33 WR/RB
Joe: "the model could look at the players in the exception list each week and see if they still need to be there. and
then look at other players to see if anybody needs to be added" / "the exception list would only be for 2026".
Built in project.py (backtest walk-forward; live replays the season's backtest with the list off, cached in
data/exlist_cache). Reproduces the exlist.py study exactly (.33 all three positions +.0015/+.0011/-.0030).
  .33 RB/WR/TE  +.0015/+.0011/-.0030   TE +.0045/+.0002/+.0012 -- TEs worse every season, so TEs are out
  .33 WR/RB     +.0008/+.0010/-.0033   WR +.0015/+.0028/-.0065  RB +.0009/-.0002/-.0025  (2026 wks 7-10 -.0075)  ADOPTED
  .33 WR only   +.0006/+.0011/-.0026   .5 WR/RB +.0018/+.0019/-.0046   .33 add at 70% +.0020/+.0028/-.0031
Week by week (.33 WR/RB, ALL RMSE change): 2026 wk8 -.010, wk9 -.023, wk10 +.003. 2024/25 mixed week to week (+.014
worst, 2024 wk10). 2026 moves: Golden wk8-10 12.1/12.9/12.6 -> 13.5/14.6/13.8 (actual 17.4/27.4/9.5); Burden 9.5/9.8
-> 10.2/10.7 (15.1/17.2); Hutchinson, Lemon, Higgins, Corum, Swift up and right; Boston wk10 7.8 -> 8.7 (2.1),
A. Williams, Jeanty wrong. baseline_guard: -.001 net (2024 +.001, 2025 +.001, 2026 -.003; WR 2026 -.006) -> saved.
Live wk11 list: Lemon, Burden, Kamara (new), Hutchinson (GB on bye -- Golden/Watson not projected).
Review workbook: Flag column note ("LIST since wkN ...") + EXCEPTION LIST table on the Calls tab. A call on the sheet
for a listed player wins -- the list skips him and the Flag says so.

## 2026-11-18 EXCEPTION LIST FOLLOW-UP (Joe: "does it make sense to remove them after one bad game? maybe that was a
## fluke or an injury game? is 6+ games too many? That would have undershot Watson for six weeks. should this only be WR?")
Vs the adopted list (.33 WR/RB, 6 games, off after 1 game under), ALL 2024/2025/2026 (minus = better):
  off after 2 straight games under          .0000/+.0003/+.0005   off when last-6 avg miss <= 0   +.0003/.0000/+.0004
  skip games he was knocked out of (pbp)    .0000/+.0006/.0000    skip exits + avg-based removal  +.0003/+.0004/+.0004
  add at 5 games                            +.0005/-.0011/-.0009  ADOPTED (WR +.0009/-.0022/-.0013, RB +.0003/-.0009/-.0014)
  add at 4 games                            +.0026/+.0008/+.0013 (2026 wks 2-6 +.0042)   3 games +.0034/+.0007/+.0044
  5 games + avg-based removal               +.0002/-.0010/+.0015   5 games at 70%  +.0015/+.0005/-.0010
  5 games x.5 strength                      +.0020/-.0007/-.0025   5 games WR only +.0001/-.0008/+.0001 (RB +.0025 in 2026)
  5 games + TEs                             +.0012/-.0010/.0000 (TE +.0048/+.0006/+.0048 -- TEs still out)
Why one game is enough: removal is followed by the add check the same week, so a player whose season record still
qualifies goes right back on -- one bad game only drops a player whose record was borderline. Watson 2026: low on
targets 7 of 9 games but by +0.8 on average (wk4 3 targets on 6.8 projected), under the 1-target line at any game
count; his points were not undershot (wk6 14.7 proj / 7.9, wk7 13.1 / 8.2). Golden goes on at wk7 with 5 games.
baseline_guard -> saved (2024 5.363, 2025 5.255, 2026 5.183).
2026-11-18 later: EXLIST raised to .5 (Joe: "I would be fine with the half if it helps 2026"). 5 games, WR/RB:
vs .33 +.0015/+.0004/-.0016; baseline_guard 2024 +.001, 2025 .000, 2026 -.002 (WR -.003) -> saved.
Live wk11 list: Lemon +1.2, Burden +1.2, A. Mitchell +1.2 (new), Kamara +1.0 (new), Hutchinson +1.0 pts.

## 2026-11-18 LEAD-BACK TRIM / RB RECEIVING / TE TARGETS + TDs (Joe: "test the lead back trim. I do worry its going to
## really over project guys like David Montgomery" / "what is there for TE that we are above on?" / RB receiving)
Context, 2026 wks 2-10 vs that week's archived site projections (sites avg 5+): outside every site's range, ours vs
site avg vs ours-clamped RMSE -- above 6.74/6.83/6.73, below 6.72/6.84/6.67; RB below 6.93/6.85/6.75 (ours 9.90,
sites 11.82, actual 10.67), TE above 5.96/5.88/5.85 (ours 9.55, sites 7.85, actual 8.37). Clamping = consensus-dependent, not used.
All lead backs (sites 10+): car 15.9 ours / 14.2 sites / 15.9 actual, rec yds 20.1 / 20.7 / 22.1 (2026 only; 2024-25 level).
vs current (ALL 2024/2025/2026; 2026 halves wks 2-6 / 7-10):
  CARRY_TRIM_K off   -.0011/+.0018/-.0001 (-.0021/+.0026), RB -.004/+.006/.000  FAILS (2025, late 2026) -- trim stays
  CARRY_TRIM_K .925  -.0007/+.0008/-.0003   CARRY_TRIM_AT 18  -.0008/+.0009/+.0003   both fail
  SEASON_PULL off (TE)  +.0015/+.0014/+.0011, TE +.007/+.008/+.005 -- the TE pull is helping
  RB own receiving efficiency (POS_KEFF_MULT RB) .5  -.0015/+.0012/-.0011   .25 -.0023/+.0024/-.0019 (-.0022/-.0014)   .1 -.0028/+.0041/-.0021
  TE matchup beta .5  -.0007/-.0008/+.0007   .25 -.0010/-.0010/+.0022 (2026 worse -- matchup stays .75)
  RZ_EXP .35  +.0001/+.0002/-.0011 (wks 2-6 +.0006)
  TE target trim .85>5.5 -.0007/.0000/-.0019 (+.0003/-.0048)  .85>6 -.0008/+.0001/-.0016  .75>6.5 -.0010/+.0003/-.0018
                 .7>6 -.0012/+.0006/-.0023 (+.0010/-.0067)  .6>7 -.0012/+.0004/-.0020 (.0000/-.0045)
TE TDs by projected targets mixed by season (7+: .41/.26 2024, .38/.54 2025, .51/.48 2026) -- no TD-rate rule; the
target trim does the job (2026 5-7 target TEs 5.8 proj / 5.2 actual).
ADOPTED together, RB .25 + TE .6>7: baseline_guard -.003/+.003/-.004 (RB -.009/+.007/-.007, TE -.007/+.002/-.008), net -.004 -> saved.

## 2026-11-19 TE TRIM EXEMPTION (Joe: "you sure the TE trim needs to happen for player like McBride/Bowers?")
Trimmed TEs by player (fixed .6>7 vs no trim): McBride 2024 11.4->10.9 (act 12.5), 2025 13.2->12.0 (15.2), 2026 13.0->11.7
(12.5); Bowers 11.4->10.8 (12.8), 10.7->10.1 (9.6), 13.1->12.2 (15.6) -- the gain came from T. Warren, Kittle, Engram, Kelce.
TGT_TRIM_OWN TE (min games, mult, floor) vs the fixed trim: 6/1/7 +.0005/-.0006/-.0001 (TE 2026 wks 2-6 +.0022)
  6/1.1/7 +.0007/-.0008/-.0001 (TE +.0036/-.0046/-.0015; 2026 halves -.0001/-.0002)  4/1/7 = 6/1/7   6/1/5 +.0014/-.0007/-.0017
  no TE trim at all +.0012/-.0004/+.0020.  ADOPTED 6/1.1/7 (a tie; McBride/Bowers move toward actual every season).
Week 11 traces (no change made): HOU 12.5-pt favorite (implied ~28) and WAS (implied ~30.5, week's highest) carry
Montgomery's 0.70 rush TDs / 14.7 carries and Schultz's 0.41 / Okonkwo's 0.33 TDs -- team TDs split by role at the
position's league rate, not the player's own (Schultz .020 TD/tgt 2026, Okonkwo 0; REC_TD_OWN_K failed 2026-11-05).
McCaffrey: SF raw target shares sum to 122% (Evans, Kittle, Deebo, Allen) so his 14.9% is cut to 3.7 targets (5.4 a
game this season), Kaelon Black 9.1 carries, TD rate league-based (his 2026 .087/carry). Warren: wk10 committee
(Warren 7, Nichols 6, Dowdle 5 carries) + PIT 16.5 implied, 21 non-QB carries projected (sites ~26).

## 2026-11-19 TOUCHDOWN RATES AGAIN (Joe: "why are we not using his TD rate" -- McCaffrey, Schultz, Okonkwo)
Rushing TDs: own rate only for PROVEN backs (last season 100+ carries at 1.5x the position rate, rb_rush_td_proven);
McCaffrey's 2025 (.032/carry) did not qualify, so his 2026 .087 is unused. RB_TD_CUR (this season's rate once he has
min carries at ratio x league, shrunk by RB_TD_CUR_K) vs current, ALL / RB:
  40/1.5 .000/+.0007/+.0008 (RB +.0002/+.0027/+.0027)   60/1.5 +.0002/+.0005/+.0005   60/1.3 -.0002/+.0012/+.0004
  60/1.5 K75 +.0003/+.0006/+.0007 -- ALL FAIL. Left in the code, off.
Receiving TDs, this season only (REC_TD_OWN_HIST_W 0): TE 150 -.0021/+.0027/+.0020 (TE -.006/+.009/+.007)
  TE 300 -.0015/+.0011/+.0010   TE 600 -.0010/+.0006/+.0005   TE/WR/RB 300 -.0025/+.0024/+.0029 -- ALL FAIL (2024 only).
Why (2024-26, rate so far this season vs the NEXT game): backs 1.5x+ league on 60+ carries: own 6.1 / league 3.2 /
next 4.1 per 100 carries; under .5x: 1.0 / 3.2 / 2.9. TEs 1.5x+ on 25+ targets: 11.3 / 5.3 / 7.5 per 100 targets;
under .5x (Okonkwo, 0 TDs): 1.0 / 5.3 / 4.9 -- a zero means almost nothing; a third of a high rate carries over, and
the red-zone role (RZ_EXP) + team implied total already give the model part of it.

## 2026-11-19 SAME LINEUP FOR TARGETS ACROSS POSITIONS (SAME_LINEUP_XTGT) -- Joe: "it should be utilizing numbers from
## when the lineups match or at least the closest we can get"
SF wk11: Evans back after wks 7-10; SAME_LINEUP_POS only deflates a WR/TE's weeks without a BIGGER same-position
teammate, so Kittle (TE, 28% recent > Evans) and McCaffrey (RB) were untouched. Trace: matching barely moves CMC
(3.7 -> 3.8 tgt) -- SF's oversubscription (raw 122%) comes from newcomers' old-team priors (Allen 1 game, Deebo, Evans).
vs current, ALL (2026 halves):  match .12 w.25 -.0011/+.0007/+.0001   match .12 w.5 -.0007/-.0001/.0000
  match .18 w.25 -.0011/+.0009/+.0006   bigger .15 -.0003/+.0007/-.0003   all .15 +.0018/+.0022/-.0021 (RB worse)
  all .15 WR/TE only +.0013/+.0016/-.0024 (-.0011/-.0042; WR -.0049 2026) -- 2026-only, net +.0005: left OFF, Joe to decide
  all .20 WR/TE +.0014/+.0007/-.0016   all .15 WR only +.0030/+.0006/-.0023

## 2026-11-19 BLOWOUT GARBAGE TIME (GARBAGE, build_garbage.py) -- ADOPTED for RBs
Joe: "only ... if the backup got significant work late in the game and he usually is not used that much or at all."
Flag: after the first 4th-quarter play 17+ apart, a player usually under 10% of his team's carries/targets (earlier
games; last season if none) got 4+ touches (RB) / 3+ targets (WR/TE). 2023-26: 40/51/48/27 team-games. In a flagged
game shares = shares before garbage time (PIT wk10: Warren 7 of 11 carries at play 29 of 54).
  all positions, share  -.0031/-.0001/-.0019 (RB -.009/-.005/-.011; WR +.0025 2025, +.0012 2026)   weight -.0029/+.0001/-.0014
  RB only, share  -.0027/-.0018/-.0028 (RB -.0095/-.0060/-.0104; 2026 halves -.0038/-.0016)  ADOPTED, guard net -.008
  RB only, weight -.0027/-.0016/-.0026
2026 RB by week: wk2 -.031 wk3 -.013 wk4 -.022 wk5 -.012 wk6 +.001 wk7 +.016 wk8 -.027 wk9 +.044 wk10 -.038.
build_garbage.py runs in the daily refresh (refresh_inputs.py).

## 2026-11-19 TEAM PASS RATE WITHOUT THE GAME SCRIPT (TEAM_RATE_SRC) -- Joe: "for the team being blown out, they will
## pass heavily so the rate is way higher than it normally is"
Already in the model: GS_RUSH (run side, ~1%/pt of spread, adopted); pass-side shift by spread tested 2026-10-31,
even-to-worse (7-pt dog -> 7-pt favorite moves dropbacks 1-2 plays; pass-first teams 40.4 -> 41.5).
Team pass-rate HISTORY from every play vs (level-matched to the league's overall rate), ALL / WR:
  neutral (wp .2-.8, not last 2 min)  -.0072/+.0039/+.0054 (WR -.009/+.004/+.006)   x.5 -.0044/+.0010/+.0022
  pre-garbage (drop 4th q 17+ apart)  -.0033/+.0034/+.0043 (WR .000/+.005/+.003)    x.5 -.0020/+.0011/+.0018
ALL FAIL (2024 only). Likely why: a team that trails big tends to keep trailing -- its blowout passing is partly its
real profile, which the spread captures only in part. TEAM_RATE_SRC left in the code, off.
SF wk11: 4 of 10 sites (draftsharks, 4for4, fftoday, fantasysharks) + ETR have no Evans projection -- their
McCaffrey / Kittle / Allen run higher, so SF consensus is partly an Evans-out view (Joe has him in).

## 2026-11-19 GAME TOTAL -> PLAYS (PLAYS_TOTAL_W) and FAVORITE RUN BOOST (GS_RUSH) re-swept on full 2026
Joe wk11: Brown / Javonte / Monangai above every site. Their teams' volume is the main reason: TEN@DAL 54.5 and
CIN@WAS 53.5 vs a 45.0 slate average -> plays x1.14 / x1.12; DAL -8.5, CIN -6.5, CHI -11.5 -> runs +8.5/6.5/11.5%.
Our DAL/CIN/WAS pass att and CIN non-QB runs sit above every site. PLAYS_TOTAL_W was fit on 2026 wks 2-3 only.
vs current (.65 / .01), ALL 2024/2025/2026 (RB):
  PLAYS_TOTAL_W 0    +.0051/+.0068/+.0160 (RB +.026/+.008/+.022)   .25 +.0017/+.0021/+.0067   .4 +.0004/+.0002/+.0023
  PLAYS_TOTAL_W .9   +.0017/+.0027/+.0020
  GS_RUSH 0          +.0068/+.0019/+.0041 (RB +.021/+.007/+.011)   .005 +.0031/+.0005/+.0018 (RB +.010/+.002/+.005)
ALL WORSE -- .65 and .01 stand. Brown is a CIN problem, not a rule problem: CIN non-QB runs +3.5 a game over
projection in 2026 (proj 22.4, actual 18.9, over 6 of 8; most of any team) -- they keep throwing with a lead (wk7 won
by 22 with 18 runs; wk8 -13.5 favorite, 48 passes). Brown over in 7 of 8 weeks (+3.6 pts/g, carries 15-18 vs 9-13).
Live wk11 at PLAYS_TOTAL_W 0 Brown is still 14.7 (sites 12.2-14.2 pts, ETR 15.6). Fix for CIN = a team-sheet pass rate.

## 2026-11-19 A NEW QB'S OWN PASSING (NEW_QB_W) -- Joe: "readjust Minn so the model is built for Cousins being QB
## and not the other three. Cousins is far better."
Team passing yards / completions = PASS_RECON_W (25%) x the QB's own figure + 75% x the receivers' (their yards per
target were earned with whoever threw to them). Test: the QB weight rises toward W as this week's starter's share of
the team's earlier attempts (this season + last x NEW_QB_HIST_W .5) falls. MIN wk11: Cousins 6% -> weight .95.
vs current, ALL 2024/2025/2026 (QB):
  W 1     -.0069/+.0021/+.0082 (QB -.009/+.001/+.022)   W .75 -.0049/+.0012/+.0053 (QB -.007/.000/+.014)
  W .5    -.0022/+.0003/+.0030   W 1, last season 0  -.0066/+.0046/+.0069   W .75 yards only -.0045/+.0008/+.0049
  W 1, QBs with 500+ attempts on record  -.0029/+.0016/+.0017
  upgrades only (QB's own yards above the receivers'): W 1 -.0064/+.0033/+.0060   W .5 -.0020/+.0006/+.0024
                                                       W 1 + 500 att -.0049/+.0008/+.0024
ALL FAIL (2024 only; 2026 both halves worse). 2026 QB-weeks moved 8+ yds by W 1: closer in 16 of 35. Cousins every
time (LV wk2 218 -> 231, actual 253; wk4 227 -> 236, 365; MIN wk10 187 -> 211, 207) and Purdy; Malik Willis (6 weeks,
own ypa from little data), Wentz wk9, Brissett/Huntley/Beck worse. NEW_QB_* left in the code, off.
For one team: team sheet column qb_own (0-100, model 25). wk11 MIN: qb_own 100 + pass_rate 60 (Joe's wk10 call carried
over) -> Cousins 14.0 -> 15.3 (196 -> 228 yds; sites mostly 227-251), Jefferson 15.2 -> 16.9, Hockenson 7.4 -> 8.2.

## 2026-11-19 TEAM EXCEPTION LIST (TEAMX) -- Joe: "would the Cincy pass game rate be an exception that would get
## reevaluated each week? Should we do the same for other teams like that?"
The player exception list's rules for a team's PASS SHARE (pass att / (pass att + runs)), walk-forward on the model's own
team projections: add after 5+ games missed the same way in 75%+ by 3+ pts on average (either direction); share +
TEAMX x avg miss over the last 6; off after 1 game the other way; a team-sheet pass rate wins. Live replays the season.
vs current, ALL 2024/2025/2026 (QB):
  TEAMX .5   +.0002/+.0008/+.0024 (QB -.002/-.004/.000; WR +.001/+.004/+.003; RB 2026 wks 7-10 +.009)
  TEAMX 1    +.0014/+.0022/+.0053   .5 vs that week's league miss +.0027/+.0020/+.0011   1 vs league +.0058/+.0037/+.0027
  .5 add after 4 games +.0009/+.0019/+.0046   .5 add at 70% / 2 pts +.0005/+.0001/+.0006
ALL FAIL. Why: team misses do not carry over. 2026 team miss wks 2-6 vs wks 7-10, correlation across teams: pass share
-.11, runs -.02, plays +.02 -- what is persistent the model's team rates already hold; the rest is game flow.
CIN never qualified: share misses -2/+10/+19/-9/0/+14/-6/+9 (5 of 8 more). Its run overshoot (Brown) is plays and game
flow, not a steady pass lean. Wk11 the list would have moved CAR +0.7, DET -2.4, LAC -2.9, PHI +3.3 pts of pass share.
TEAMX* left in the code, off. Withdrew the CIN pass_rate 68 suggestion; Brown stays a player-level watch-list item.

## 2026-11-25 EXCEPTION LIST CUT SIDE ON ITS OWN (EXLIST_HI) -- FAILS, off
Joe on BTJ ("2 or fewer targets in 4 straight"): "why not make this part of the exceptions". The EXLIST rules
mirrored for players OVER-projected on targets (WR/RB), with the adopted low side on. vs cur6, ALL 2024/2025/2026:
  .33 +.0011/+.0007/+.0015   .5 +.0025/+.0015/+.0027   1.0 +.0103/+.0056/+.0074
  .5 add after 4 games +.0005/+.0016/+.0054   .5 avg miss 1.5+ +.0023/+.0013/+.0015
Worse every season at every setting (WR worst: .5 +.0070/+.0016/+.0068). Cold target streaks revert -- the
watch list's suggested call stays Joe's to use.

## 2026-11-25 QB PASSING-TD RATE (QB_PTD_W) -- FAILS, off
Joe on Cam Ward: "TDs are being spread around too much and maybe not enough of a TD rate". Team passing TDs x
(1 + W x (starter's TD/att, shrunk 250 att, / league - 1)). vs cur6 ALL / QB, 2024/2025/2026:
  W .5        -.000/+.015/-.001   QB -.002/+.075/-.005
  W .5 HL4    +.000/+.011/-.002   QB -.001/+.050/-.009   (2026 QB by week: 8 -.07, 9 -.04, 10 -.08, 11 +.04)
  W .5 shift  +.005/+.013/+.001   W 1 +.008/+.035/+.002   W 1 HL4 +.006/+.024/+.001   W 1 HL4 shift +.011/+.021/+.002
2025 QBs much worse at every setting; only 2026 wks 8-10 help (a 2026-only signal -- re-test after wk13).
Ward himself goes DOWN under it (season TD rate 2.8% < league): wk11 16.7 -> 16.3. The QB pass TDs CALL
(review sheet) is the lever for a QB Joe believes in.

## 2026-11-25 GAME TOTAL -> EFFICIENCY instead of plays (EFF_TOTAL_W) -- FAILS, off
Joe: "should we be taking plays away just because its a low total game? ... they might just not amount to as
many touchdowns". Data 2021-26 by Vegas total (<40 -> 49+): plays 61.6 -> 63.7, yds/play 5.13 -> 6.01, TDs 1.84
-> 2.86 -- the total says much more about efficiency than plays. Test: PLAYS_TOTAL_W cut to .1/.3 and every
player's yards x (1 + W x (total/avg - 1)). vs cur6 ALL 2024/2025/2026:
  plays .1 only +.0036/+.0040/+.0110   .1 + eff .4 +.0007/+.0023/+.0033   .1 + eff .5 +.0009/+.0029/+.0029
  .1 + eff .65 +.0021/+.0046/+.0034   .3 + eff .3 +.0007/+.0018/+.0011
Every version worse every season (WR worst). The current plays rule stays: moving volume with the total fits the
model's results better than moving yards per play, even though plays themselves barely move with the total.

## 2026-11-26 EXCEPTION LIST, LOWER ADD BAR (Joe on Christian Watson: under-projected on targets 7 of 9 games,
avg +0.8 -- just under the 1.0 bar). EXLIST_ADD vs cur6 (5 / .75 / 1.0), ALL 2024/2025/2026:
  5/.75/.75  -.0004/+.0001/+.0003   5/.75/.5  -.0003/-.0001/-.0000 (WR 2026 +.0010, RB 2026 -.0016)
  5/.70/.75  +.0018/+.0033/+.0006   6/.75/.75  -.0011/+.0014/+.0007
All within noise. .75 would have added Watson from wk7 (wk7 13.1 -> 13.9, actual 8.2; wk8 12.3 -> 13.0, actual
13.3). Kept 1.0.

## 2026-11-26 WEATHER FORECAST FEED + RAIN (RAIN_SCALE)
Joe on KC@BUF (35 mph gusts, heavy rain): the adopted wind/cold rules read nflverse's wind/temp, filled only AFTER a
game -- they never fired live. weather.py: Open-Meteo forecast at kickoff for outdoor games (retractable roofs
skipped), archive for 2021+ (data/weather_hist.csv, 1,043 games); load_games fills missing wind/temp + rain.
Filling wind/temp from the archive (cur7 vs cur6): +.0004/-.0002/-.0004 -- neutral.
RAIN (rain mm over the game's 3 hours, vs the team's own season avg, wind <15): 2-6 mm ypa .96 ypc .96 TDs .92;
6-12 mm ypa .84 TDs .76; 12+ ypa .90 TDs .74. Rule: tiers 2 mm (4% pass yds, 4% rush yds, 8% TDs), 6 mm (13%,
7%, 25%) x RAIN_SCALE. vs cur7, ALL 2024/2025/2026 (2026 wks 2-6 / 7-11):
  .5   +.0003/-.0019/-.0057 (-.0027/-.0089)   QB +.006/-.005/-.021
  .75  +.0007/-.0026/-.0080 (-.0034/-.0129)   QB +.010/-.007/-.030
  1.0  +.0012/-.0033/-.0098 (-.0035/-.0166)   QB +.014/-.008/-.037

## 2026-11-29 WIND GUSTS (GUST_SCALE) -- FAILS, off
Joe: "lots of weather today, especially some wind issues". Dry games, sustained 10-15 mph: gusts <25 ypa 1.00 pass TD
.98 (246); gusts 25-35 ypa .93 pass TD .84 TDs .81 (170). Rule: gusts >= GUST_MIN with wind 10-15 -> pass/rec yds
-7%, pass/rec TDs -15% x scale. vs cur8 (rain .5 in), ALL 2024/2025/2026:
  .5 @25 +.0002/+.0001/+.0006   1.0 @25 +.0005/+.0005/+.0030   .5 @30 -.0006/+.0010/+.0000   1.0 @30 -.0015/+.0021/+.0002
No version helps -- the Vegas total (which drives our TDs / plays) likely prices a windy forecast already; the gust
effect in raw team totals does not add to the model. Sustained-wind rule unchanged.

## 2026-11-29 RUNNING QBs IN BAD WEATHER (RUNQB_MIN / RUNQB_BOOST) -- tiny, off pending Joe
Joe on Watson: "Do QBs that scramble/run more take less of a hit". QB starts 2021-26 vs own avg, bad weather (rain 2+
or wind 15+): runners (6+ car/g) total 1.00 (pass .95, rush 1.08; 56 starts), middle .90, pocket .90.
vs cur9, ALL 2024/2025/2026 (QB):
  rushing exempt from rain cut, 6+ car   -.0000/+.0001/-.0002 (QB -.0001/+.0004/-.0014)   5+ car same
  exempt + 4% rush boost, 6+             -.0001/+.0003/-.0005 (QB -.0008/+.0019/-.0034)
  exempt + 8% rush boost, 6+             -.0002/+.0005/-.0007 (QB -.0014/+.0036/-.0054)   5+ ~same
Few games qualify (runner QBs in rain/15+ wind); all within noise, 2025 a hair worse with a boost.

## 2026-12-02 RED ZONE: TEAM TRIPS / CONVERSION, ROLE RECENCY, GOAL-LINE ROLE
Joe: "should we be having predicted red zone opportunities be part of the TD predictions?" ... "red-zone trips for
the team. test that and anything you think needs to be tested". team_rz.py: drives reaching the 20, share ending in a
TD (~4 trips/game, 58-63%). Prior conversion vs TDs beyond Vegas: corr +.107/-.058/+.040; prior trips +.095/+.017/+.088.
vs cur10, ALL 2024/2025/2026:
  team trips .5   +.0042/+.0092/+.0059   trips 1.0 +.0128/+.0221/+.0160   (QB much worse)
  team conv .5    -.0025/+.0070/+.0020   trips+conv .5 +.0029/+.0183/+.0096
  -> FAIL: the Vegas total already carries the team's scoring; red-zone history only adds noise on top.
  role recency HL 4 games  +.0005/-.0002/-.0015 (2026 wks 7-11 -.0029; TE/RB gain, WR 2024 +.0018)
  role recency HL 8 games  +.0001/+.0001/-.0008
  goal-line role (inside 5) -.0014/+.0019/-.0017 (2025 RB/TE worse)

## 2026-12-02 BLOWOUT TDs (BLOWOUT_W) -- FAILS, off
Joe on Nix (DEN -16.5) / Darnold: big favourites run out the clock. Favourite by > MIN moves W x (margin - MIN)/10 of
its passing TDs to its backs (cap 30%). vs cur11, ALL 2024/2025/2026 (QB):
  .2 @7  +.0032/-.0009/+.0010 (QB +.014/+.001/+.005)   .4 @7 +.0071/+.0007/+.0036 (QB +.028/+.008/+.016)
  .2 @3  +.0069/-.0019/+.0037   .4 @10 +.0031/-.0016/+.0020
QBs worse in every version: big favourites' QBs still throw their TDs. The QB passing % / QB pass TDs cells are the lever.

## 2026-12-03 STORM GAMES IN PLAYER HISTORY (STORM_EFF_W) -- WR-only version passes, pending Joe
Joe on Downs / KC@BUF: a storm game drags a player's efficiency for weeks. Storm = rain 6+ mm or wind 15+ (weather_hist
rebuilt through wk12: 2026 storms wk2 CHI/MIN, wk5 CLE/NYJ, wk8 ATL/TB, wk12 BUF/KC/CIN/NO). vs cur12, ALL 2024/25/26:
  all positions .5   -.0013/+.0010/+.0008  (WR/QB better every season, RB/TE worse every season)
  all .25 -.0018/+.0007/+.0009   all 0 -.0029/+.0009/+.0014   rain 2+ -.0010/+.0016/+.0001   wind 12+ -.0009/-.0007/+.0014
  WR ONLY 0 (storm games dropped from WR efficiency)  -.0052/-.0006/-.0007  (QB -.0058/-.0012/-.0018) -- passes
  WR only .25 -.0035/-.0004/-.0005   WR only .5 -.0024/+.0002/-.0001

## 2026-12-03 EXCEPTION LIST: WHERE THE EXTRA TARGETS COME FROM -- EXLIST_TAKE .5 ADOPTED
Joe on DeVonta Smith (+2.6 targets from the list, Milton unchanged): "taking away from other WR/TE/RB too ... use both?"
vs cur13 ALL 2024/2025/2026: to QB -.0004/+.0020/-.0010 (QB +.0138 in 2025) | take all -.0006/-.0011/+.0003 |
take half -.0004/-.0006/+.0000 (ADOPTED) | half take + rest to QB -.0008/+.0003/-.0005 (QB 2025 +.0065).

## 2026-12-03 PLAYS CAP / RUN-SIDE TOTAL WEIGHT -- FAIL, off
Joe on DET@ATL (54.5 total vs week avg 43.7 -> DET 73 plays): "73 plays in this game is crazy high". By total vs the
week avg 2024-26 (<.85 / .85-.95 / .95-1.05 / 1.05-1.15 / 1.15+): model team pts 57.9/64.5/71.5/79.0/88.0 vs actual
58.1/67.2/72.3/78.1/89.2 (points calibrated); pass att model 28.7 -> 37.1, actual 31.1 -> 36.4; carries model 23.4 ->
30.1, actual 27.1/27.2/26.8/26.8/26.2 (flat). The extra volume stands in for the efficiency of high-total games.
vs cur14, ALL 2024/2025/2026:
  PLAYS_TOTAL_CAP .03 +.0038/+.0015/+.0128  .05 +.0030/+.0012/+.0099  .08 +.0020/+.0000/+.0063  .10 +.0012/-.0003/+.0042
  PLAYS_TOTAL_RUN_W 0 +.0035/-.0004/+.0048  .2 +.0022/-.0006/+.0029  .4 +.0010/-.0005/+.0014
  RUN_W 0 + PLAYS_TOTAL_W .5 +.0041/-.0002/+.0059   RUN_W 0 + EFF_TOTAL_W .2 +.0037/+.0007/+.0019   + EFF .4 +.0052/+.0036/+.0016
  2026 weeks (cap .08): 3 better, 7 worse; (run 0): 5 better, 6 worse. RB worst every time. Current rule kept.

## 2026-12-03 RAIN / SNOW SPLIT (weather.py) -- ADOPTED (data fix)
Joe: "snow won't impact the game if they are predicting 6+ mm of precip but its supposed to be snow?". rain_mm now
counts liquid rain + showers only; snowfall goes to snow_cm (no snow rule -- too few games). History rebuilt: 23 games'
rain changed, 2 changed tier (2023_18 NYJ@NE 7.7 -> 0.5 mm, 5 cm snow; 2021_17 DET@SEA 2.8 -> 0.6). vs cur14:
-.0001/+.0000/+.0000 (neutral). Wk13 MIA@DEN: 2.2 cm snow, 0 rain -> no rain cut.

## 2026-12-04 STAT-LINE ACCURACY: carries / TDs by game total -- ADOPTED 2026-12-05 (PLAYS_TOTAL_RUN_W 0 + TD_TOTAL_W .5 rush; Joe: "the actual stat projections should lineup more accurately")
Joe: "I do need the actual stats to be correct not just the fantasy points". New scorecard (scratch statscore.py):
RMSE per stat (pass att/yds, carries, rush yds, targets, rec, rec yds, TDs) + team pass att / carries. Per team-game
2024-26, lowest -> highest total vs week avg (model / actual): carries 23.4/27.1 -> 30.1/26.2; rush yds 100/112 ->
140/122; rush TD .71/.75 -> 1.06/1.38; pass TD 1.09/.82 -> 2.08/1.97. RB ypc already right (4.17/4.02 -> 4.63/4.62).
Points were right only because too many rush YARDS covered too few rush TDs in shootouts.
1) STAT_RUN_W / STAT_PASS_W (volume only, points identical by construction, run after the exception list): carries
   RMSE -.03/-.07/-.07, team carries -.20/-.28/-.29; pass .4: pass att -.02/-.02/-.08. BUT makes RB ypc wrong
   (high totals 5.24 vs 4.62 actual). Live: pass side moved PHI receivers' points (exception-list replay reads the
   adjusted targets) -- must be fixed before any use.
2) PLAYS_TOTAL_RUN_W 0 + TD_TOTAL_W (team TDs x 1 + W x (total/avg - 1)), vs cur16 points ALL 2024/2025/2026:
   side both .5 +.0049/+.0013/+.0022; split .3 +.0032/-.0011/+.0007, .5 +.0037/-.0008/-.0006, .7 +.0048/+.0004/-.0010,
   1.0 +.0070/+.0034/+.0004; rush .3 +.0013/-.0004/+.0011, **rush .5 +.0005/+.0004/-.0001**, rush .8 +.0002/+.0028/-.0003;
   run .2 + rush .5 -.0000/+.0012/-.0006; run .3 + split .5 +.0028/+.0002/-.0015; td split .5 alone +.0024/+.0022/-.0017.
   rush .5 stat card: carries -.034/-.064/-.070, rush yds -.043/-.057/-.207, team carries -.20/-.27/-.29, others flat.
   Weeks (points): 2024 8 better / 8 worse, 2025 6/10, 2026 4/7, all within +/-.014. Points a tie, stats clearly better.
   Live wk13: DET carries 32.4 -> 28.0, rush yds 164 -> 143, rush TD 1.07 -> 1.46 (Gibbs 24.3 car 129 yds .91 TD 26.1 pts
   -> 21.3 / 113 / 1.28 / 26.7).
PLAYS_TOTAL_CAP (2026-12-03) also in code, off. TD_TOTAL_SIDE added to --set's text settings.

## 2026-12-05 TD FLOOR FOR LOW IMPLIED TOTALS (IMP_TD_FLOOR) -- FAILS, off
Joe on Ollie Gordon's TDs (MIA implied 10.0 at DEN -16.5 -> team 0.51 TDs). The fitted implied->TD line (2025) gives
0.58 at 10, 1.03 at 13; 2021-26 actual: 12-14 implied 1.36 TDs (28 games), 14-16 1.27, 16-18 1.74 (~.10 per point).
Floor = team TDs >= f x implied, vs cur17 ALL 2024/2025/2026: .09 +.0001/+.0009/+.0003; .10 +.0000/+.0024/+.0015;
.105 +.0003/+.0032/+.0024. Backtest teams under 16 implied: model 1.16 TDs vs 1.19 actual already (floor .10 -> 1.36).

## 2026-12-05 TE SEASON PULL SKIPS GAMES THE BIGGER SAME-POSITION TEAMMATE MISSED (SEASON_PULL_SKIP_BIG_OUT) -- ADOPTED
Joe on Gavin Bartholomew (3.8 pts, 2.2 tgt; 0.6 tgt a game with Hockenson healthy): "when Hockinson is healthy, he barely
gets usage". The pull's 3.5 a game came from wk5 (Hockenson 3% snaps) and wk10 (Hockenson out). Now games where a
same-position teammate with a bigger season target average was out / left early are skipped (only when he plays this
week). vs cur17 ALL +.0008/-.0001/-.0003, TE +.0041/-.0016/-.0016; TE weeks better/worse 5/7, 9/5, 6/2; changed
player-weeks' avg miss 3.67->3.64 (107), 2.99->2.95 (147), 2.41->2.29 (27). Wk13: Bartholomew 3.82 -> 2.49 (1.4 tgt).

## 2026-12-05 STARTERS' OWN TD RATE (TD_OWN_START) -- WR/TE FAIL; RB 5g/12 car/K120 ADOPTED (Joe: "ok push the RB TD rule")
Joe: "a TD rule that we should test on starters only ... carry their TD rate this season more, maybe also only after a
certain number of games" (earlier own-rate tests included low-usage players). {pos: (min games, min usage a game, K)}:
this season only, WR/TE TDs per target, RB TDs per carry (proven backs keep theirs), shrunk by K toward the position
rate, capped x.5-x2. vs cur18 ALL 2024/2025/2026 (pos):
  all 5g WR6/TE4/RB12, K 50/50/80   +.0013/+.0101/+.0027 (WR +.0004/+.0182/+.0076, TE +.0071/+.0180/+.0064)
  all K 150/150/250                 +.0002/+.0043/+.0007    loose 4g WR5/TE3.5/RB10 K100/150  -.0008/+.0092/+.0036
  strict 6g WR7/TE5/RB14 K75/120    +.0022/+.0048/-.0004    WR 5/6/50 alone +.0015/+.0066/+.0022   TE 5/4/50 alone -.0010/+.0029/+.0019
  RB 5g 12 car: K50 +.0007/-.0002/-.0018 (RB +.0021/-.0012/-.0067); K80 +.0005/-.0001/-.0015; **K120 +.0003/-.0001/-.0013
  (RB +.0010/-.0005/-.0048)**; K200 +.0002/-.0000/-.0010; 4g/10 car K80 +.0011/+.0016/-.0015; 6g/14 +.0009/-.0003/-.0008;
  5g/15 +.0006/+.0004/-.0006.
  RB K120 weeks (RB): 2024 5 better / 8 worse, 2025 8/5, 2026 3/4 -- the 2026 gain is wks 11-12 (-.028/-.032).
  Live wk13: +-.05 rush TDs, +-.3 pts (Coleman .51->.56, Warren .32->.27, Swift .44->.49).

## 2026-12-05 WR/TE OWN TD RATE BY TARGET SHARE (TD_OWN_SHARE) -- FAILS, off
Joe: "what about only the starters, that get, lets say over a 20% target rate (I would test different rates)".
5+ games this season, projected target share >= s, own TDs/target this season shrunk by K. vs cur19 (RB rule in),
ALL 2024/2025/2026 (WR; TE):
  15% K100 -.0022/+.0091/+.0020 (WR -.0032/+.0163/+.0045; TE -.0060/+.0132/+.0006)
  20% K50  -.0016/+.0099/+.0023   20% K100 -.0011/+.0073/+.0013   20% K200 -.0011/+.0033/+.0005
  25% K100 +.0006/+.0032/+.0007   30% K100 -.0017/+.0022/-.0000 (WR -.0038/+.0053/+.0006; TE +.0001/+.0020/-.0011)
  WR 20% only -.0006/+.0056/+.0004   TE 15% only -.0027/+.0025/+.0005   TE 20% only -.0015/+.0018/+.0008
Same shape every time: 2024 better, 2025 clearly worse, 2026 even to worse. Receivers' TDs regress; the red-zone
share (RZ_EXP) is the part that carries over.

## 2026-12-08 LIVE REVIEWS (wks 11-13) + HOUR-BY-HOUR WEATHER
Joe: "yes run the reviews. and dive into the weather as well. Checking the hour-by-hour and adjusting closer to game
time is important." Baseline cur20 = current model with wk13 stats.
WRPULL side version, live wks 11-13 (frozen finals): differs on 10 player-weeks, closer on 5, current on 5; RMSE
wk11 .00, wk12 -.01, wk13 -.01. Backtest was .000/+.003/.000. A tie that lost 2025 -> recommend dropping the side version.
EXLIST live wks 11-13 (17 listed player-weeks, frozen finals vs final minus added_pts): pts RMSE 6.01 with the list,
5.47 without; targets 2.83 vs 2.10; closer on 4 of 17. Backtest EXLIST off (noexl) vs cur20: -.0009/+.0008/+.0011;
2026 week by week (list on minus off) wk7 -.011, wk8 -.010, wk9 -.032, wk10 +.005, wk11 +.018, wk12 +.014, wk13 +.003 --
it helped the weeks it was designed on (7-9) and hurt every week since. Recommend off (Joe to decide).
WEATHER OFF (nowx: WX_SCALE 0, RAIN_SCALE 0, WIND_PASS_PENALTY 0) vs cur20: -.0014/+.0068/+.0135 (QB 2026 +.045) --
the weather rules earn their keep.
Hourly archive for 1,005 outdoor games 2021-26 (scratch wx_hourly.csv); no-weather model, 2023-26, 1,204 team-games,
actual / projected: dry + calm pts 1.016; wind mean 10-15 .955; kickoff 15+ .972; game mean 15+ .961; rain 2-6 mm .975
(TDs .94); rain 6+ mm .830 (TDs .66, pass yds .88, 28 team-games). Calm-kickoff/windy-late and windy-kickoff/calm-late
games: 2 each in 4 seasons -- too rare to measure. Game-wide wind (mean / max / 2nd half) correlates a bit better with
the pass-yds shortfall than kickoff wind (-.10 vs -.08).
Forecast vs recorded game wind (pbp weather line), wks 12-13, 16 games: avg miss 3.6 mph at T-48h, 3.5 T-24h, 3.2 T-6h,
3.2 T-2h, 2.9 at our final run. TEN wk13: forecast 17 mph / 3.3 mm at the final, recorded "Rain, 12 mph"; archive
(ERA5) 10 mph / 14.1 mm. CLE wk13: forecast 16 / 1.4 mm, recorded "Rain, 20 mph". Archive rain/wind != forecast.
Test settings added (off): WX_WIND_SRC (wind_<src> column of weather_hist), RAIN_SRC, WX_SMOOTH (lo,hi), RAIN_SMOOTH
(a,b,c); weather.py reads env WX_HIST_FILE for a test history. vs cur20, ALL 2024/2025/2026:
  archive kickoff wind (control)  -.0015/+.0027/-.0003     archive mean  -.0014/+.0032/-.0015   max -.0018/+.0023/-.0007
  archive 2nd half                -.0020/+.0031/-.0019     (the 2025 loss is the archive replacing recorded wind)
  recorded kickoff x archive shape: mean -.0008/+.0019/-.0015  2nd half -.0003/+.0005/-.0025  max +.0005/+.0006/-.0016
    2nd half week by week: 2024 driven by wk4 -.016; 2025 9 weeks worse, 5 better; 2026 wk2 -.014, wk8 -.007, wk11 -.005.
    Stat lines: pass yds -.068/+.067/-.230, team pass att -.010/+.023/-.003. Promising but noisy -- NOT adopted; re-check.
  rain over 4 hours               +.0004/-.0000/+.0002  fails
  sliding wind 5-15  -.0000/-.0008/-.0010 but pass yds +.057/-.047/+.133, team pass att +.021/-.005/+.048 (points from
    the wrong stat); 4-14 +.0013/+.0005/-.0011, 6-16 -.0012/+.0008/-.0008, 5-12 +.0009/+.0003/-.0007 -- no stable spot. fails
  sliding rain 1-2-6 +.0004/-.0005/-.0002, 1-3-8 +.0001/+.0001/+.0001 -- neutral, fails

## 2026-12-08 STRONGER WIND / HEAVY RAIN / MEASURED RAIN + WEATHER OVERRIDE (Teams tab)
Joe: "should we apply the cuts differently for a team that is favored vs underdogs?" / "why are we not cutting pass
attempts at all for heavy rain?" / "I'm good testing the stronger wind levels" / "we need to find the actual rain".
No-weather model 2023-26 vs dry+calm: bad weather favored -- att -6%, pass yds -13%, TDs -8%, rush yds -13%, pts -11%;
underdog -- att -2.5%, pass yds -12%, TDs -29%, rush yds +10%, pts -14% (40 team-games each). Wind 15-20 dry: att -2%,
pass yds -8%, pts -6% (58); 20-25 dry: att -15%, pass yds -22%, pts -15% (8). Avg gusts 30-40 dry: no effect (48).
Vegas totals already drop with wind (15-20 -3%, 20-25 -5%, 25+ -9% vs the week avg).
New test settings (off): WIND20_YDS / WIND20_RATE, RAIN_RATE (mm, cut[, underdog cut]), RAIN_T2, RAIN_CUTS via --set
("2:a/b/c,6:a/b/c"). vs cur20 (archive rain), ALL 2024/2025/2026:
  wind 20+ yds .10 rate .03  .0000/-.0013/.0000   .15/.05 .0000/-.0018/.0000 (WR 2025 -.004; pass yds -.097, att -.022)
  .20/.08 .0000/-.0021/.0000 (QB 2025 +.0013)  rate .05 only .0000/-.0012/.0000  -- only 2025 has 20+ games; .15/.05 passes
  heavy-rain pass rate 6mm .04   +.0004/+.0001/-.0028    fav .06 dog .02 +.0004/+.0003/-.0038
  heavy-rain cuts .15/.02/.35    +.0008/-.0005/-.0102 (QB 2024 +.0067)    .13/.035/.25 +.0005/-.0004/-.0073
MEASURED RAIN: hourly precipitation at each stadium's nearest airport (Iowa Environmental Mesonet ASOS, 25 stations,
2021-26; scratch measure.py -> measured.csv, 1,017 games). Correlation with the points shortfall: measured -.161, archive
-.099. Archive said 6mm+ where the airport measured <2mm in 8 team-games (4 the other way). TEN wk13: airport 1.8 mm in
the game window (35 mm fell 10-11 AM), archive 14.1. No-weather model vs measured rain (2023-26): 0.5-2mm pts .971
(TDs .885); 2-6mm att .898, pass yds .793, TDs .651, pts .782 (28); 6-12mm pts .894 (20); 12+ pts .613 (4).
Backtests with measured rain in the history (WX_HIST_FILE):
  current rules, measured input vs cur20        -.0025/+.0000/+.0014
  vs that (mbase): heavy .15/.02/.35   -.0006/+.0001/-.0083   pass rate 6mm .04 -.0003/.0000/-.0031
    face value 1mm .02/0/.07, 3mm .15/.02/.30 + rate 3mm .04   -.0020/+.0001/-.0099
    face value 1mm .01/0/.04, 3mm .10/.02/.20 + rate .03       -.0009/-.0001/-.0057
    face value 2mm .08/.01/.18, 6mm .15/.02/.30 (mcal3)        -.0041/-.0003/-.0111
    mcal3 + pass rate 2mm .03 (mcal4)                          -.0043/+.0001/-.0122
  mcal4 vs cur20: -.0067/+.0001/-.0108; stat lines pass att -.002/-.018/-.030, pass yds -.220/-.028/-.350, rec yds
  -.022/-.005/-.038, pass TD -.004/+.001/-.004, team pass att -.003/-.013/-.036, team carries -.004/-.010/-.020, rush yds
  +.018/+.010/+.017. Best candidate (needs measured rain in the history + a forecast scale live).
Forecast vs measured, wet games wks 12-13 (final forecast before kickoff): 24.5 mm forecast vs 14.1 measured over 7 games
(6 of 7 high; PIT 6.1 vs 2.8, CHI 5.4 vs 3.0, TEN 3.3 vs 1.8) -> forecast ~1.7x measured.
WEATHER OVERRIDE BUILT: Teams tab "Wind (mph)" / "Rain (mm)" (+ a Forecast column) -> team_adjust csv -> project.py
replaces both teams' game wind / rain before any weather rule. Tested wk14 ATL@CLE 20 mph / 8 mm: only ATL / CLE moved
(Sanders 13.7 -> 12.1, Penix 12.6 -> 11.0, London 11.1 -> 9.9).

## 2026-12-08 ADOPTED: MEASURED-RAIN RULE + 20+ MPH WIND LEVEL (Joe: "yes, I think it makes sense to adopt the two
## new rules, I want whatever is going to improve things. We clearly got the weather wrong last week")
weather_hist.csv rain_mm is now the nearest airport's measured rain over the game's first 3 hours (weather.py ASOS,
933 games; 22 without a full station window and 18 abroad keep the archive); update_history measures new games.
RAIN_SCALE 1.0, RAIN_CUTS {2: (.08, .01, .18), 6: (.15, .02, .30)}, RAIN_RATE (2, .03), RAIN_FCST_MULT .6 (live
forecast rain x .6), WIND20_YDS .15, WIND20_RATE .05. Full package (cur21, real history file incl. the storm rule on
measured rain) vs cur20, ALL 2024/2025/2026: -.0046/-.0015/-.0106 (QB -.026/-.002/-.046, WR -.001/-.004/-.007, TE
-.003/-.001/-.012, RB .000/+.001/+.003). Stat lines: pass att -.002/-.040/-.030, pass yds -.181/-.151/-.364, rec yds
-.009/-.013/-.031, pass TD -.004/.000/-.004, team pass att -.003/-.028/-.036, team carries -.004/-.014/-.020; rush
yds +.018/+.021/+.017. Week by week 2026: wk2 -.023, wk3 -.020, wk4 +.008, wk5 -.015, wk8 -.030, wk9 -.011, wk12 -.036,
wk13 +.015. Team-tab weather line shows forecast rain "counted as" x .6 and the new cuts.
WR-pull vs exception list (Joe: "is it possible the wr season pull and exception list were conflicting"): they overlap
-- in the wrpull version the list adds a bit less (Golden wk12 +1.25 -> +1.14 targets; Burden off wk12); the published
model never ran the pull.

## 2026-12-08 RB IN RAIN + MARKET-GAP TRACES
RBs in 2mm+ measured rain (125 player-games): carries 7.8 old / 8.3 new / 8.6 actual, rush yds 33.3 / 35.6 / 34.8 (ypc
4.31 proj vs 4.05). Rain rush-yds cut .05 / .06 (rbr5) vs cur21 -.0004/-.0001/-.0007 (RB -.0011/-.0006/-.0020) ADOPTED;
.04/.04 -.0003/-.0001/-.0005; RB receiving yds spared from wind cuts (WX_RB_REC_EXEMPT) .0000/-.0001/+.0002 -- off.
Week 13 in the weather games (players 7+ pts): published 296.9, new rule on actual weather 307.2, actual 312.2.
WR target trim: off +.0023/+.0046/+.0108 (WR 2026 +.023); keep .8 +.0006/+.0016/+.0033; own level from this season only
(TRIM_OWN_PRIOR_W 0) +.0046/+.0037/+.0053; .5 +.0020/+.0007/+.0003 -- the trim stays. It was not what held Nabers down
(never trimmed in the backtest: 7.8 proj vs 9.6 actual, driven by 20 / 15-target wks 5-6; wks 7-13 he averaged 8.0).
Market-gap scoreboard (live finals vs consensus, consensus 5+ pts): wks 3-6 vs 7-13 -- WR targets LOWER 19-25 then 27-27
(even); WR targets HIGHER 7-13 then 1-12; TE targets HIGHER 1-5 then 1-8; TE rec TD HIGHER 3-6 then 7-26 (LaPorta x7);
RB rush TD HIGHER 11-13 then 3-27 (secondary backs: Ekeler, Marks, A. Jones, White, Singletary, Montgomery, Hall);
carries LOWER 7-11 then 15-23. Traces: team pass att matches consensus for NYG/GB/ATL/MIA/MIN/HOU -- WR gaps are share,
not QB volume (actual QB yds ran above BOTH for NYG 251 vs 211/213 and GB 285 vs 262/263). Shares of att ours / cons /
actual: Nabers .24/.30/.28, Golden .22/.25/.27, London .26/.29/.30, Watson .20/.22/.20, Waddle .20/.21/.17, Jefferson
.29/.30/.31, Collins .23/.23/.21 (Collins pts ours 11.7 / cons 13.0 / actual 12.1 -- not a miss). RB carry shares: Gibbs
.87/.81/.81 (we're high), Gordon .66/.65/.79, Chase Brown role fell .80 -> .25 (both slow), Skattebo: NYG team RB carries
20.9/24.3/23.8. Backtest calibration by tier is flat over 2024-26 (TE rec TD .2-.3 tier: .25/.22, .24/.31, .24/.11; RB
6-10 carries rush TD .22/.21, .27/.29, .25/.25) -- the "higher than market" misses are selection (our big departures from
the market are mostly noise), not a fixed bias.

## 2026-12-08 QB PASSING BY THE EXPECTED GAME (QB_SCRIPT_ATT / _YDS / _REC) -- from the simulator session (Joe's request)
Simulator step 2 (sim_game.py): QB pass att / yds mispriced by the Vegas spread / total -- big dogs .92 of projected
yds and att, favorites' yds 1.04-1.05. Re-fit on cur21 dumps 2024-26, actual = proj x (1 + b . x), x = (margin/10,
its square, (total-44)/10, its square): att b (.0164, -.0431, -.0555, -.0247), yds b (.0597, -.0094, -.0381, .0286);
leave-one-season-out QB pass att RMSE 8.89->8.79 / 8.39->8.31 / 9.20->9.02, pass yds 76.15->75.83 / 71.64->71.63 /
73.17->72.56. Applied before PASS_RECON_W (so the team's receivers follow through the existing reconciliation;
QB yds minus team rec yds stays -0.5 avg, ~2 yds typical, as before). vs cur22 (all 12-08 adoptions), ALL 2024/25/26:
  QB att + yds (qs)            -.0003/-.0001/-.0018 (QB -.0028/+.0003/-.0028, RB -.0007/-.0006/-.0016, WR +.0005/+.0001/
                               -.0010, TE +.0005/-.0001/-.0034); pass att -.077/-.076/-.149, pass yds -.139/-.174/-.271,
                               rec yds -.003/-.008/-.009, team pass att +.034/-.029/+.004. PASSES (pooled b, in-sample).
  + receivers' targets/catches/yds scaled directly (qsr)  +.0015/+.0028/-.0004 (WR +.0065/+.0041/+.0074) FAILS
  yds only + receivers (qsry)  -.0005/+.0016/-.0024 FAILS (2025)
qs week by week: 2024 mixed +-.005 (wk13 +.008); 2025 mixed; 2026 wk2 -.010, wk9 -.007, wk11 -.005, wk13 -.005, wk12 +.009.

2026-12-08 ADOPTED (Joe: "yes turn it on"): QB_SCRIPT_ATT / QB_SCRIPT_YDS at the pooled b above; QB_SCRIPT_REC off.

## 2026-12-09 JOE'S WEEK-14 ODDITIES -- five fixes + combinations (all FAIL, all off)
Joe: Lions high, Ward low / Pollard high, Chase Brown + Woody Marks TD rates, Coleman targets with Harvey back,
Richardson / Shedeur carries, Charbonnet TDs. Baseline c23 = current code on refreshed inputs (Dec 9 measured-rain
history). ALL / QB / RB RMSE change, 2024 / 2025 / 2026 (negative = better):
1. TEAM_TD_SPLIT_K (team's own pass-TD share this season) re-test:
   10 +.0081/+.0201/+.0017 (QB +.039/+.064/-.026, RB +.005/+.027/+.026); 20 +.0053/+.0132/-.0009 (QB +.025/+.044/
   -.024, RB +.003/+.017/+.015); 40 +.0025/+.0080/-.0013. Pass TD RMSE worse every season (20: +.005/+.015/+.002),
   RB rush TD worse every season. FAILS again -- a team's TD split this season does not carry to next week.
2. TD_OWN_START RB carries cutoff 12 -> 10 / 8 / 6 (RB:5/N/120): 10 +.0006/+.0010/-.0006; 8 +.0003/+.0023/-.0015
   (RB +.001/+.0085/-.0053); 6 .0000/+.0024/-.0022 (RB .0000/+.0086/-.0080). Week by week (6): 2026 better 6 of 8
   weeks (wk9-13 every week), 2025 worse 10 of 13, 2024 5 better / 8 worse. Net tie, 2025 a clear loss. Live wk14
   (6): Brown rush TD .32 -> .23 (10.9 -> 10.4), Marks .60 -> .56. 2026-only lean: re-test end of season.
3. QB_OWN_PRIOR 3 (QB-rush anchor = starter's own share of team runs in his past starts): ALL -.0012/-.0009/+.0028
   (QB -.0007/+.0014/+.0111). QB CARRIES clearly better every season (-.009/-.027/-.066), team carries -.002/-.006
   in 2025-26 -- but QB points worse in 2026 (5 better / 7 worse weeks; Daniel Jones carries 3.1 -> 3.9 vs 3.3 actual,
   Cousins 2.9 -> 2.2 vs 2.7). Live wk14: Richardson 5.0 -> 7.5 car (12.4 -> 13.8), Taylor 15.1 -> 12.6 car (13.0 ->
   11.7), Shedeur 4.7 -> 5.0 (his 2025 starts were 2.6 a game). FAILS on points; stat line better -- Joe's call.
   + QB_TRIM_OWN_EXEMPT 6 (own-history runners skip QB_CARRY_TRIM): -.0045/+.0022/+.0049, QB carries WORSE 2024-25
   (+.061/+.067) -- the trim is right on average even for real runners (they get 1-2 too many carries untrimmed).
   + QB_CARRY_TRIM off: -.0049/+.0023/+.0048, same story. FAIL.
4. EXLIST_MATES (exception-list misses from weeks a key same-position teammate, now active, was out don't count):
   .25 -.0007/+.0014/+.0020, .40 +.0019/+.0006/+.0006. Targets -.001/.000/-.002, rec yds -.004/+.010/-.002. FAILS.
   Live wk14 (.25): Coleman, DeVonta Smith, Tank Dell drop off the list; Coleman 4.5 -> 3.6 targets.
5. QB_SCRIPT_REC 2 (targets only follow the QB attempts change) / 3 (+ catches): +.0018/+.0009/+.0024 / +.0022/
   +.0013/+.0018 (points move through the exception list's replay); TARGETS WORSE +.006/-.001/+.005. FAILS -- the
   receivers' target totals are closer to actual than the attempts-matched version, so leave targets > attempts.
COMBINATIONS: all five (tds20 + own6 + qbo + exm25 + rec2) +.0033/+.0176/+.0001; own6 + qbo -.0012/+.0014/+.0006;
own6 + qbo + exm25 -.0018/+.0029/+.0024; tds40 + own6 + qbo +.0016/+.0088/-.0014; all five + trim exempt -.0003/
+.0204/+.0019. None passes; no combination beats its parts (the TD split drives the 2025 loss in every one).
### Follow-ups (2026-12-09, Joe: "the actual stats should prob match... figure out what actually makes it worse"; "sure test the QB goal-line role")
QB_OWN_PRIOR -- why points got worse while QB carries got better: split by component, 2026 QB points +.0111 = rush yds
+.0073, rush TD +.0039, passing -.0008, even though QB rush yds RMSE improved -.275 and rush TD -.001. The carries move
lands on QBs whose OTHER numbers were off: when the rule LOWERS carries it is spot on (2.5 vs 2.7 actual 2024, 2.8 vs
2.9 2025, 3.0 vs 2.8 2026); when it RAISES them it overshoots (7.3 vs 5.9 2025, 5.2 vs 4.7 2026) and those 2026 QBs'
passing was already +0.72 pts high. Biggest 2026 losses: Daniel Jones (pass TD proj 1.27 vs 0.50 actual), Cousins
(pass yds 234 vs 286 -- his carries cut correctly, total falls further below), Lamar's 4 hurt games (6.7 car vs 3.0).
  QB_OWN_PRIOR_W .5 (half own, half team): -.0009/-.0008/+.0011 (QB -.0016/-.0005/+.0040); EVERY stat better: QB
    carries -.020/-.026/-.049, RB carries -.006/-.004/-.001, RB rush yds -.010/-.005/-.003, team carries -.001/-.001/
    -.004. Weeks: 2024 11 better/3 worse, 2025 9/7, 2026 3/8. Net points -.0006 but 2026 worse -- Joe's call (stats).
    Live wk14: Richardson 5.0 -> 6.4 car (12.4 -> 13.2), Taylor 15.1 -> 13.9 car (13.0 -> 12.3).
  QB_OWN_PRIOR_DOWN (own only when lower): +.0005/-.0008/+.0012 FAIL.  W .5 + DOWN not run.
QB_RTD_CUR (unproven QB, this season's rush-TD rate, min carries / x league / K): 20/1.5/40 -.0007/+.0003/-.0003
  (QB -.0085/+.0008/-.0015, RB +.0030/+.0019/-.0006 -- TDs come out of the backs); QB rush TD RMSE -.003/.000/.000;
  weeks 2024 8 better/6 worse, 2025 7/7, 2026 7/1. PASSES (net gain, 2025 flat, 2026 better).
  20/1.5/80 -.0005/+.0001/-.0001; 15/2/40 -.0001/+.0002/-.0002; 25/1.5/20 -.0008/+.0002/-.0003 (QB 2025 +.0019).
  Live wk14 (20/1.5/40): Ward rush TD .13 -> .23 (15.3 -> 15.7), Burrow .11 -> .18, Pollard .93 -> .89; Winston (NYG
  backup this week) .08 -> .14. Small because the rate is per carry and Ward is projected for 2.8 carries.
  QB_OWN_PRIOR 3 + DOWN + QB_RTD_CUR 20/1.5/40: -.0002/-.0005/+.0009 FAIL.
SEA goal line (Joe on Barner): inside the 5 in 2026 -- carries Wilson 7, Barner 6, Charbonnet 6, Holani 5; TDs from
  there Barner 4, Charbonnet 2. Model: Barner 0.8 carries, 0.03 rush TD (TE league rate; RZ concentration capped x4
  then ^0.5). No sheet call for TDs exists.

### ADOPTED 2026-12-09: QB_RTD_CUR = (20, 1.5, 40) (Joe: "i'm good with the qb goal-line rule")
vs c23 ALL -.0007/+.0003/-.0003 (QB -.0085/+.0008/-.0015); weeks better/worse 2024 8/6, 2025 7/7, 2026 7/1.
Live wk14: Ward rush TD .13 -> .23 (15.3 -> 15.7), Burrow .11 -> .18, Winston .08 -> .14, Pollard .93 -> .89.
Winston's backup goal-line package (4 rush TDs on 2-4 carries a game, wks 7-13) is still mostly missed -- a
per-carry rate can't see a goal-line-only role; a rushing-TD sheet call would (not built).

### FIX 2026-12-09: a Teams-tab plays call is no longer re-scaled by the game total (live only)
MIN plays 61 (Joe) came out 59.0 after PLAYS_TOTAL_W's low-total cut (39.5 total). Joe's number already is the
game's plays, so teams with a plays call skip that cut. Backtests never read the sheet -> unaffected.
Cousins wk14 with Joe's MIN row (pass rate 58, plays 61, QB own .75): 30.0 att / 201 yds / 14.4 -> 32.9 / 229 / 15.4.
Trace: PROJ_TEAM=MIN prints a team's plays / pass rate / dropbacks / sacks / attempts.

### FIX 2026-12-09: Teams-tab Pass rate is the FINAL rate; Model pass rate column shows the final rate (Joe: "yes")
Joe entered DET 60 thinking the model was at 69 (column L). L was attempts / .885 / plays: it counted scrambles
as passes (the Pass rate cell, Season column and model count them as runs) and was read before the expected-game
cut to QB attempts. The projections already had DET at ~60. Now: L (and Model pass att) use the QBs' FINAL attempts,
dropbacks = att / .934, scrambles in runs. An entered Pass rate skips wind / rain / GS_PASS / GS_RUSH / QB style /
QB_SCRIPT_ATT, and the game-total plays change keeps his mix. Live only (backtests never read the sheet).
Wk14 rerun: DET 60, MIN 58 in column L; Gibbs 25.0, Goff 23.8 (38.2 att). Model consensus column now drops
placeholders like the published consensus (see ff_weekly_proj/build_consensus.py).

### ADOPTED 2026-12-10: team TD split middle ground -- TEAM_TD_SPLIT_K 60, TEAM_TD_SPLIT_PREV .5, TEAM_TD_SPLIT_CAP .05
The team's own pass/rush TD split this season + half of last season's, blended with the model's number (K 60
TDs), and held within +/-5 points of it. Game-level pass-TD check 2021-26 (pbp, weeks before each game only):
league-only worse than the model 5 of 6 seasons; own split alone (K 10-80) much worse 2022 / 2025; this version
better 2021 / 23 / 24 / 26, slightly worse 2022 / 25; red-zone (inside-20) pass rate a tiny steady gain (not built).
Full backtest vs c24 (current code): ALL -.0014 / +.0059 / -.0026 (sum +.0019), QB +.002 / +.029 / -.023,
pass TD .000 / +.009 / -.003; weeks better/worse 7/9, 5/11, 7/5. 2025 a clear loss -- Joe adopted it anyway
("I would be ok with the adoption"; injuries -- QBs, LA's two WRs -- reshaping offenses in 2026).
tsB (cap .08) -.0011/+.0066/-.0034; tsC (K 40) -.0011/+.0069/-.0022.

### BUILT 2026-12-10: Teams-tab "Pass TD %" (Joe: "yes build the pass TD% cell")
The passing share of the team's offensive TDs, applied LAST (after the game-total TD change, blowout, QB pass-TD
rate and the split rule); QBs keep their share of the rushing side. New read-only columns: Season pass TD % and
Model pass TD %. Test wk14: HOU 75 -> Marks rush TD .60 -> .39 (13.1 -> 11.9), Collins .33 -> .38, Stroud 1.77 ->
2.06 pass TD; ATL 50 -> Bijan .28 -> .46 (14.8 -> 15.7). Wk14 split (season / model): HOU 81/68, LV 80/67,
GB 80/67, ATL 50/62, IND 32/52.

### 2026-12-10 (Joe on LA / TE TDs): SAME PERSONNEL and IN-SEASON POSITION TD RATES -- both FAIL, off
vs c25 (current code incl. the adopted team TD split), ALL fantasy pts 2024 / 2025 / 2026 [weekly starters = top
15 QB / 30 RB / 50 WR / 15 TE each week]:
  PERSON_W .3 (pass rate + TD split from games with this week's top-receiver status): +.0004 / -.0002 / +.0005
     [starters +.0010 / -.0009 / +.0005]; QB -.002/-.005/-.005, RB +.0003/+.0009/+.0045. Stat lines 2026 better
     (team pass att -.029, pass yds -.128, team carries -.026) but 2024 team pass att +.019.
  PERSON_W .1: +.0009 / -.0003 / +.0010 [starters +.0022 / -.0009 / +.0010]; QB -.002/-.007/-.006.
  LG_TD_K 1000: +.0013 / -.0019 / +.0016 (TE +.0068 / -.0044 / +.0067); LG_TD_K 3000: +.0006 / -.0017 / +.0009.
     In-season position TD rates do NOT fix 2026 TE TDs (they get worse) -- the TE bias is not last season's rate.
LA wk14 with PERSON_W .1: pass rate .58 -> .53 -- the Teams-tab Pass rate cell remains the tool for LA.

### 2026-12-10 LOW-TOTAL PLAYS CUT LIMIT (PLAYS_TOTAL_LOWCAP; Joe on CLE at 35.5) -- FAIL / noise, off
Low-total games lose at most X% of plays; high totals untouched. vs c25 ALL 2024/2025/2026 [weekly starters]:
  0    -.0021/+.0034/+.0006 [-.0018/+.0038/+.0020]   .03  -.0003/+.0015/-.0001 [+.0011/+.0008/-.0005]
  .06  +.0008/+.0004/-.0001 [+.0019/-.0005/-.0005]   .10  +.0007/-.0004/-.0002 [+.0018/-.0005/.0000]
Nothing clears noise; 2026 weeks better/worse 4-5 / 7-8. The low-total pass-att shortfall (proj ~29 vs ~31) is
real but fixing it doesn't improve points. CLE: Teams-tab Plays is the lever.
ADOPTED 2026-12-10: PLAYS_TOTAL_LOWCAP .03 (Joe: "i'm good with it. apply it") -- near-tie on points, stat lines more
realistic (low-total team pass att 31.7 proj vs 31.2 actual, was 28.9). CLE wk14 (35.5 total): ~58 -> ~64 plays.

### 2026-12-13 PASSING YARDS CALIBRATION (YDS_CAL) / QB OWN WEIGHT AFTER 6 STARTS (QB_OWN_STARTS) -- FAIL, off
Joe: QBs low on pass yds vs consensus (mobile QBs most). vs c26 ALL 2024/2025/2026:
  YDS_CAL .025 -.0022/+.0040/+.0019  .035 -.0025/+.0061/+.0030 (pass yds RMSE +.10/+.50/+.24)  .05 -.0026/+.0097/+.0056
  QB_OWN_STARTS 6/.5 +.0014/+.0013/+.0015  6/.75 +.0038/+.0036/+.0035   both (.035 + 6/.5) -.0010/+.0075/+.0048
Why: over ALL projected-starter games our pass yds are on target (223/226, 220/219, 225/226); the "low" view
counted only 15+ attempt games (early exits / benchings left out). Consensus appears to project a full game.

### 2026-12-13 LONGER HALF-LIFE LATE IN THE SEASON (HALF_LIFE_LATE) -- PASSES
Joe: "I wonder if accounting for season averages more helps later in the season". vs c26 ALL [late wks 9+, starters]:
  from wk9: 6  -.0003/-.0006/-.0006 [-.0023/-.0044/-.0037]   8  -.0001/-.0006/-.0007 [-.0036/-.0063/-.0040]
            12 -.0001/+.0001/-.0008 [-.0042/-.0074/-.0050]   from wk7: 8 -.0001/-.0008/-.0006
  hl 9/8: RB -.0032/-.0048/-.0016, WR +.0011/+.0022/-.0006; late weeks better/worse 4/6, 6/4, 3/2; carries RMSE
  +.004/+.025/+.010, rush yds -.017/-.024/+.027.

## Rule-combination search, per position (2026-12-13) -- FAILED to transfer
Backward elimination over 38 rules, five tracks (ALL / QB / RB / WR / TE), rules
chosen on 2024+2025 (starters pts, weekly rank, stat lines), checked on 2026.
Every track's final set made its own position WORSE on 2026 points:
ALL (-matchup,tdsplit,spull,wx,teamypc) +0.026; QB (-tdsplit,wind20,spull,preeff)
+0.041, rank -19.8; RB (-qbrtd,exlist,tdown,teamypc,tiertd) +0.010; WR
(-matchup,lowcap,missypt,qbscript,vacprior,tdtot,spull) +0.012; TE (-matchup,
tdsplit,tiertd,tdslope,lowcap,inline) +0.064. The rules 2024-25 want out
(matchup, tdsplit) are the 2026-adopted ones -> season-dependent, not conflicts.
Only single removals helping one position all 3 seasons: TIER_CAL_TD off for TE
(-.0095/-.0060/-.0058, 11 of 12 2026 weeks better) and QB_SCRIPT off for WR
(-.0021/-.0023/-.0037) -- both zero-sum with another position (tier TD boost to
WR1 takes TDs from TEs; WR -.0036/.0044/.0065 worse without it. QB_SCRIPT off
hurts QB stat lines +0.13/+0.17/+0.31%). Not adoptable as per-position splits.

## TIER_TD_KEEP_TE, PASS_RECON_PART (2026-12-13)
TIER_TD_KEEP_TE True (WR1's TD boost no longer takes from TEs) -- PASSES, ALL every season, rank too:
  ALL -.0009/-.0005/-.0002 (rank +0.1/+1.6/+0.7)  TE -.0090/-.0059/-.0058 (rank +2.1/+6.4/+3.7)
  WR +.0004/+.0004/+.0012 (vs +.0036/+.0044/+.0065 with the boost off)  QB/RB ~0. TE weeks better 10/7, 9/7, 11/1;
  week 2 biggest in 2024-25 (-.105/-.102, the boost runs off one week of data). Stat lines: TE rec TD error down a hair.
  ADOPTED 2026-12-13 (Joe: "if you think it helps then yes turn it on").
PASS_RECON_PART (each side only part way to the blended QB / receivers figure) -- FAILS, ALL / QB:
  .75  +.0007/-.0003/-.0007 (QB -.0015/+.0043/-.0014, rank -6.4/-2.7/-3.2)
  .50  +.0017/+.0004/-.0008 (QB +.0008/+.0095/+.0005, rank -16.5/+5.9/-12.0)
  .25  +.0025/+.0026/-.0002 (QB -.0011/+.0228/+.0072, rank -16.4/+7.5/-12.1)
  WR/TE a little better in 2025-26, worse 2024; QB rank worse every step looser. Exact match stays.

## Player props vs our projections (2026-12-14, Joe: "lets see what props do ... more so than just QB")
Saved Odds API pulls (free key), 2026 wks 9/11/12/13, latest snapshot per game, median line across books,
1106 player-games (props only exist for relevant players). Prop line x out-of-week mean scale; anytime TD
-> -ln(1-p); pass TD O/U -> Poisson mean. Stat error, ours (locked, with calls) -> prop:
  QB pass yds 73.1 -> 70.8 (ours avg 219, prop 226, actual 226; prop closer 67/108)   pass TD 1.07 -> 1.10
  rush yds 26.3 -> 26.3   catches 1.92 -> 1.89   rec yds 28.6 -> 28.8   TDs .47 = .47
Points (blend only the priced stats, weights chosen on the other weeks): locked 5.469 -> 5.470 (QB 7.40 -> 7.43);
model-only 5.547 -> 5.482 (QB 7.63 -> 7.46, RB 6.00 -> 5.84). Fixed blends on the locked set: QB pass yds 50%
5.469 -> 5.470; yards + catches 50% 5.469 -> 5.460 (TE worse). => props carry the same news Joe's calls do;
on top of the calls they add ~nothing in points. Only clear win: QB pass-yds stat (bias + error). No history
for 2024-25 (historical odds = paid), so a props rule can only be judged on 2026 wks 9+. Not built.

## EXIT_OLD_W (2026-12-14, Joe on Jacobs wk14: model-only 10.8 carries, his FULL call 15.3, actual 19)
Jacobs' GB games: wk7 52% snaps (back from the exempt list), wk8 71%, wk9 15% (left hurt, OUT wk10), wk13 65%
(listed, played hurt). The wk9 exit stays at full weight for backs (EXIT_KEEP_W RB 1.0), five weeks later.
Test: an exit game counts at EXIT_KEEP_W only while it is his most recent game, then at EXIT_OLD_W. vs current:
  0    ALL +.0010/+.0017/+.0009 (RB -.0027/+.0064/+.0036)  FAILS
  0.5  ALL -.0003/+.0003/+.0005 (RB -.0007/+.0037/+.0007)  FAILS (2026 worse, RB worse 2025-26)
2026 wks 8-14 lead backs (model-only) whose exit was 2+ games back: n 8, carries 12.7 vs 12.8 actual -- no
general under-projection; backs keep coming back lighter. Jacobs is a call (FULL), not a rule. Off.
Re-scored vs a fresh baseline (c27 = current code; the c26/keepte dumps had drifted: 2025 QB -.0019, 2026 TE
+.0023 from inputs updated since): EXIT_OLD_W 0 ALL +.0009/+.0022/+.0008, 0.5 -.0003/+.0007/+.0004 -- both FAIL.

## WH_SKIP_EXITS (2026-12-14, Jacobs) -- a left-hurt game is left out of the workhorse-return checks
Jacobs before his wk10-12 absence: 36 of ~71 GB RB carries (51%, wk9 exit included) -> no workhorse return;
without wk9 71%. vs c27: 2024 .0000, 2025 .0000 (never fires), 2026 ALL -.0017 (RB -.0036 rank -3.6, WR -.0022,
TE +.0033). Fires on 2 backs: Barkley PHI wks 7/8/11/12 (wk7 10.0 -> 14.9 car, got 7; wk11 14.1 -> 15.1, got 17),
Jacobs wk13 10.0 -> 13.9 car (got 18; Johnson 8.5 -> 5.3, got 5). Live wk14 model-only: Jacobs 10.8 -> 13.3 car
(got 19), Johnson 6.9 -> 4.6. Passes the letter of the standard on two players. Asked Joe.

## WH_HEALTHY, WH_FILL_MODE (2026-12-14, Joe: workhorse checks on healthy games; fill-in judged by usage /
## yards / ypc, not points -- "3 goalline carries and scored (Chris Rodriguez)" shouldn't cost Tuten his role)
vs c27, ALL (RB):
  healthy            .0000/.0000/-.0017 (RB .0000/+.0001/-.0036, rank -3.6) -- same backs as WH_SKIP_EXITS
  yards / ypc / usage (identical: only the yards test ever decides)  -.0025/+.0018/+.0020 (RB -.0083/+.0050/+.0057) FAILS
  healthy + ypc (= + usage)  -.0028/+.0018/-.0001 (RB -.0081/+.0050/+.0013, RB rank 2026 -4.8)
Backs moved (1.5+ carries): 2024 SEA Walker/Charbonnet (better, sq-err 610 -> 534), WAS Robinson/Rodriguez (worse,
555 -> 599: Robinson 14.3 got 5, 12.5 got 5; Rodriguez 2.7 got 13), 2025 TEN Pollard (worse), 2026 PHI Barkley
wk7 (worse), GB Jacobs wk13 (better). A handful of backs, about a coin flip. Not adopted -- FULL / SPLIT calls.

## Speed + sheet cells (2026-12-14, not model rules)
dccache.py: depth-chart reads cached -> live run 98 s -> 16 s (37 s right after a refresh); output byte-identical
live and backtest (2025, 2026 dumps cmp-identical). rerun.py --quick / "Quick preview.bat". Review sheet: "Set carries"
(was QB carries; QB + RB rows), "Set targets" (new; RB / WR / TE -- teammates' targets, catches, yards and TDs
re-scaled so team totals and the QB's line stay put), "Yds per carry / catch" (was QB yds/carry). Tested live wk14
on a copy: Kraft 5.8 -> 8 targets, GB teammates x0.93, team targets / yards / TDs and Love's line unchanged.

## Starting-RB TDs (2026-12-14, Joe's TD review: published wks 9-14 starting backs 0.65 vs 0.73 actual)
Backtest RB1-12 (by projection) TDs vs actual: .748/.775, .809/.814, .854/.896 -- low a little, all 3 seasons.
CAR_TD_EXP (rush-TD weight x carry share^(e-1)) and RZ_EXP vs c27, ALL (RB):
  CAR_TD_EXP 1.2  -.0007/+.0011/-.0004 (RB -.0029/+.0033/-.0006, rank -4.8/+3.0/+3.6) -- even (net .0000); RB1-12
                  TDs .770/.770, .839/.814, .881/.903. Not adopted (tie; 2026 inside +-.001).
  CAR_TD_EXP 1.4  -.0005/+.0032/+.0002 (RB 2025 +.0097) FAILS
  RZ_EXP .75      +.0003/-.0005/+.0032 FAILS;  RZ_EXP 1.0  +.0044/+.0022/+.0115 FAILS
TD_OWN_START RB carries cutoff (Joe: Woody Marks wk14 0.53 rush TDs -- 2 TDs on 124 car, 11.3 a game, just under the
12 cutoff, so his own rate was ignored): vs c27 ALL (RB)
  RB 5/8/120    +.0005/+.0042/-.0033 (RB +.0013/+.0144/-.0108)  FAILS (2025)
  RB 5/10/120   +.0007/+.0020/-.0018 (RB +.0023/+.0068/-.0060)  FAILS
  RB 5/10/60    +.0016/+.0027/-.0025 (RB +.0052/+.0090/-.0084)  FAILS
A back's own TD rate carried forward in 2026, not in 2024-25 -- another 2026-only signal. Cutoff stays 12.

## Receiving TDs per CATCH (2026-12-14, Joe: "TD rate per completion" instead of per target) -- FAILS
REC_TD_OWN_PER "catch", REC_TD_OWN_K (catches) vs c27, ALL (position):
  WR 200   +.0107/+.0076/+.0053 (WR +.0224/+.0184/+.0126)     TE 200  -.0059/+.0060/+.0065 (TE -.0252/+.0400/+.0160)
  RB 200   +.0012/+.0008/-.0010 (RB +.0005/+.0022/-.0050)     all 600 +.0015/+.0038/+.0041
## Where TD error comes from (c27 dumps, RB/WR/TE projected 0.2+ TDs, rushing + receiving TDs per player-game)
  model .623/.623/.608 | team's actual total TDs known (model split) .575/.574/.565 | team's actual rush AND pass TDs
  known .519/.517/.495 | if every projection were the true average (coin-flip floor) ~.45. Team skill TDs/game proj
  2.17/2.25/2.21 vs actual 2.21/2.23/2.23; rush share proj .31/.33/.33 vs .33/.33/.34 -- totals and split right on
  average; the game-to-game miss is which team / side scored, not knowable before kickoff.
## Set TDs cell (review sheet, RB / WR / TE) -- built 2026-12-14 (Joe: "give me the TD cell")

## TD CHECK flag + TD exception list (2026-12-14, Joe: "build the flag ... in the notes"; "what about creating an
## exception list we can use for TD rate, like we do targets for WR?") -- both LOSE to the model, every season
TD CHECK (review_book.td_check): his TDs per carry / per target this season, blended toward the position rate (K 100
carries / 60 targets), x this week's projected volume; flagged at 0.12+ TDs from the model, projected 6+ pts (28
players wk14). Backtest on the flagged player-weeks (c27 dumps), TD error model -> flag (points model -> flag):
  2024 n 401  .686 -> .708 (7.62 -> 7.76)   2025 n 437  .703 -> .726 (7.34 -> 7.51)   2026 n 240  .636 -> .666 (7.40 -> 7.51)
  flag says MORE: model .41/.35/.38, flag .61/.57/.59, actual .48/.39/.39; FEWER: model .52/.59/.64, flag .33/.39/.43,
  actual .55/.53/.59 -- the model was closer both ways. Built, not shown (TD_CHECK_SHOW False).
TD exception list (model + his own TD misses so far / (games + k), |adj| >= .1, 4+ games): TD error worse every season
  k 4 .648->.668 / .655->.690 / .631->.662;  k 8 .665->.674 / .667->.694 / .620->.641;  k 16 .651->.653 / .716->.732 / .628->.651
Season-to-date TD over / under-performance does not carry into the next game beyond what the model has. Not built.

## Low-history starting QB (NEWQB_*), 2026-12-18 (Joe on Ewers JAX wk15: model alone 17.0 vs sites 12.4)
Starting QBs (20+ projected att) by career pass attempts before the game, bias proj - actual: under 100 att pass TD
+.20/+.07/+.15, pass yds +1.5/+13.4/+18.1; 100-400 pass yds +13.4/+10.3/+5.9, TDs ~0; carries mixed.
vs fresh baseline, ALL (QB):
  a  <100 x.88, 100-400 x.95   +.0048/-.0116/+.0015 (QB +.0204/-.0213/-.0031)  2026 worse
  b  <100 x.85 only            +.0027/-.0109/-.0021 (QB +.0162/-.0263/-.0077; TE -.0022/-.0057/-.0205) net -.0103
     -- passes the standard; ALL rank -1.2/+3.3/-3.9. Changed QB-weeks 22/36/20: 6.68->7.12, 8.10->7.84, 7.24->6.94
  c  <100 x.85, 100-400 x.93   +.0060/-.0129/+.0033  2026 worse
  d  a + carries x.8 under 100 +.0056/-.0124/+.0012  2026 worse
Live wk15 model-only with b: Ewers 17.0 -> 14.7 (86 career att), Beck ARI 15.5 -> 13.2; JAX / ARI receivers down
~10%. ADOPTED b 2026-12-18 (Joe: "yes turn it on").

## Ceiling / floor in the RANKINGS order (2026-12-23, Joe: "if a player has a much higher ceiling than somebody he is
## close to ... he gets pushed over that player") -- FAILS as proposed; TE hint the other way
Rank = projection x (1 + a x (own ceiling - own floor drop)), own = past misses above / below projection, walk-forward,
shrunk 6 games. FP-style gap (bt2.week_gap: ECR top N + actual top N, average points for each finish), t60_b dumps, weeks
2-17 / 2-17 / 2-13. Change per week, minus = better, 2024 / 2025 / 2026:
  as proposed a +.25  QB +1.4/+1.7/-0.1  RB +1.0/+2.2/+0.6  WR +1.9/+0.4/+3.1  TE +0.7/+1.3/+0.9; +.5 worse still
  opposite   a -.25   QB +0.6/+0.7/+0.6  RB +0.6/-1.9/-0.2  WR +0.6/+0.8/-4.1  TE -1.1/-1.5/-1.7 (weeks 9-6/12-3/6-5)
Ceiling only, swing width, TD share, yds/target, QB rush share: no setting held up on the season left out, except TE.
Close pairs (within 1 pt, both 6+): bigger past ceiling scores more QB 56/55/60%, RB 55/48/49, WR 51/49/44, TE 52/48/41.
Locked 2026 finals wks 3-13 vs FP ECR, gap per week: QB 188.0 / 186.4, RB 291.3 / 292.3, WR 442.6 / 439.8, TE 148.9 / 153.0.

## Our order vs the best FP experts (2026-12-23, Joe: "yes") -- no missing piece found in our own data
Best 5 rankers per position, picked on the OTHER weeks, blended; FP-style gap per week. Locked 2026 finals wks 3-13, ours /
best 5 / ECR / half-half: QB 188.0/186.8/186.4/187.0, RB 291.3/291.0/292.3/288.8, WR 442.6/438.1/439.8/440.5, TE
148.9/152.7/153.0/150.2. When they differ from us by 1+ pts of rank value, share of the difference that was real (finals):
WR experts higher +.56 (n 196; backtest +.49/+.15/+.36), RB higher +.31 / lower +.26 (backtest +.11/.43/.28, +.24/.23/.26), QB ~.1.
Their differences lean toward season average (r .2-.5), but pulling our projections toward season average, last 3 games or last
season (both ways, or up only) made the gap worse at nearly every position and strength; nothing passed held-out. Not built.

## This week's simulated floor / ceiling as a TIEBREAKER in the rankings (2026-12-23, Joe: Jefferson 13.4 with 9.5 / 20.1
## over Flowers 13.4 with 8.9 / 18.5 -- "a slight bump") -- no gain
sim_engine.py (10,000 sims, p20 / p80, average kept at the model's) on every week of the t60_b dumps; the floor + ceiling
beyond what is normal for his projection moves him by up to T/2, so only players within T points can swap. FP-style gap,
each week scored alone. T 0.5, change per week 2024 / 25 / 26 (weeks better-worse over all three seasons):
  QB +2.0/+1.1/-0.4 (14-29)   RB +0.1/-0.8/-0.2 (20-23)   WR +1.1/+0.4/-0.2 (22-21)   TE +0.2/+0.4/+0.8 (17-27)
T 1 and 2, ceiling only, floor only: nothing better in all three seasons.
Pairs within 0.5 where one has both a higher floor and ceiling (by .3+): he outscored the other QB 104/198, RB 95/179, WR
327/631, TE 39/66 = 53%. Neighbours' ceilings differ by a median .3-.4 points, so there is little to break ties with.

## QB_STARTER_ONLY (2026-12-23, Joe: "i would prefer to give the backups no points") -- costs QB accuracy every season
Starter takes every pass; backups' carries to him ("starter") or to the running backs ("backs"). Starting QBs (15+ att),
2024 / 2025 / 2026, points RMSE (weeks better-worse):
  starter  +.038 (6-11) / +.043 (4-13) / +.065 (1-13)    backs  +.024 (5-11) / +.025 (5-11) / +.033 (1-13)
  pass att error +.190/+.146/+.119, pass yds +.9/+.8/+.5. Attempts already ran +.52/+.57/+.24 high over all starts (early
  exits included) -> +.73/+.81/+.43. ALL backs +.0023/+.0031/+.0045.
Wk16: starters 31.3 -> 32.2 att (sites 32.0). CORRECTED + ADOPTED "backs" the same day: the numbers above are unfair -- the
backtest lists a backup only in games he actually played, so whole games never had the split; live, every starter lost ~2.9%
every week. Split applied to every start, split -> full: points 7.591->7.567 / 7.517->7.539 / 7.320->7.315 (weeks 11-6, 7-10,
7-7), pass yds err 77.5->77.1 / 72.6->72.4 / 72.0->71.6, att err even; whole games better all 3 seasons. The 2026-12-13
QB1_PASS_SHARE 1.0 "failure" had the same flaw.
How often a backup throws (2024-26, 1,482 team games): none 85%, 1-4 att 9%, 5+ 7% (1 in 15; avg 16 att). Avg 1.2, median 0; 87%
of backup passes come in the 5+ games (38 starter hurt, 35 a 17+ point game, 28 other). Starter att 32.6 when he goes all the way.

## QB_RUSH_REST (2026-12-24, Joe: "8 carries this season should not equal 1.4 projected carries Kyle Allen. him being removed really should do almost nothing") -- ADOPTED "drop" the same day (Joe: "yes turn it on")
Cause: a backup's QB-carry share averaged each week's SHARE (BUF wk11: Josh Allen 0 carries, Kyle Allen 1 kneel = 100%) and
started from a 15% default. Real, games the starter finished (75%+ of passes), 2024 / 25 / 26 (1,475 games): backups 0.22 /
0.24 / 0.20 carries a game, about half kneels; starter share of QB carries .948 / .941 / .948.
New: starter's share from actual carry counts (+40 carries of .95). Against "live" (the old split forced in every backtest
game, as the live sheet does). Points RMSE, 2024 / 2025 / 2026 (weeks better-worse, everyone):
  drop (rest to nobody)   ALL -.0014 (10-6) / -.0001 (9-8) / +.0003 (8-6)   QB -.015 / +.010 / +.000   RB +.002 / -.005 / +.001
  backs (rest to the RBs) ALL -.0014 (11-5) / +.0004 (7-9) / +.0001 (6-7)   QB -.015 / +.010 / +.000   RB +.002 / -.003 / +.000
  starter (all to him)    ALL -.0022 (11-5) / +.0017 (7-9) / +.0021 (5-8)   QB -.023 / +.025 / +.011   RB +.003 / -.005 / +.002
Stat lines (drop): lead backs' carries ran +.39/+.68/+.35 high -> +.05/+.31/+.01; rush yds error +.10/-.16/-.11. Cost: QB
carries -.24/+.02/-.07 -> +.07/+.34/+.24, QB rush yds error -.19/+.21/+.11.
Wk16 (drop): Cook 20.8 -> 20.4 car, 19.16 -> 18.93; Skattebo 14.8 -> 13.8, 13.08 -> 12.63; QBs up to +.27 (Rattler).
QB_SNEAK_BACKUP (2 TDs, 3 games) -- ADOPTED with it (Joe: "Winston is a real one because his are goalline sneaks. most QBs
don't do that"). Winston in the 7 games McCarthy finished (wk7, 10-15): 15 carries, no kneels, 15 of 15 with 2 or fewer to go, 6 inside
the 3, 4 TDs. Next most TDs by a backup 2024-26: 1. He keeps his share of QB carries and his TD rate, no passes. 2024 / 2025
unchanged, 2026 ALL -.0005; Winston wks 12-15 projected 2.6 a game, scored 2.7. Wk16 against the old live numbers: Winston 2.1 car /
.23 TD / 2.28 pts, McCarthy 15.93 -> 14.96, Skattebo 13.08 -> 12.18, Tracy 5.86 -> 5.54.
(check_projections.py swaps in an old roster file for a moment: never run live projections beside it.)

## QB PASS TDs CALL IS FINAL (2026-12-24, Joe: "my call should be final for everything")
The matchup step ran after the "QB pass TDs" cell: Allen 1.6 -> 1.56 (DEN), Willis 1.2 -> 1.19. Now put back after it. Nobody else moves.

## ALL CALLS FINAL (2026-12-24, Joe: "my call should be final for everything right, so adjustments, weather, defense, etc. then my calls")
Audit of every cell, call -> what came out. Already exact: Set carries, Set targets, Set TDs, RB yds/carry, WR yds/catch, plays. Fixed:
- Teams pass rate: the similar-lineup blend (WOWY_K_TEAM) ran after it -- HOU 65 -> 61.9. Now 65 (the other six teams were fine).
- QB run share: backup share, carry trim and QB style moved it -- 30 -> 27.8, 20 -> 18.4. Now 30.6 / 20.2 / 20.0.
- Pass TD %: goal-line QB and matchup steps moved it -- 50 -> 53, 70 -> 77. Re-split last at his number, team TDs kept.
- QB yds/carry: matchup moved it (6 -> 5.6). Set last. QB pass TDs: fixed earlier the same day.
Not a final number by design: Call % (85), role, QB passing %, QB own passing (they scale the model). Backtests identical (no calls in them).
Wk16: only HOU moves -- Stroud 14.25 -> 14.62 (36.1 -> 37.9 att), Marks 9.07 -> 8.68 (15.6 -> 14.4 car), Collins 10.77 -> 11.07.
(Parallel live runs of a changed project.py collide on the exception-list replay file: run one first.)

## MISSING PLAYERS (2026-12-24, Joe: Boutte not on the Texans tab before TNF; "make sure that doesn't happen again. I would prefer to see inactive players on the sheet marked as out and zeros than not being able to adjust for them when needed")
Cause: Boutte (Out wks 12-14, full practice but inactive wk15, off the wk16 report, WR5 on the chart) hit the rotation rule "no snaps last
game, 3rd or deeper" as if benched, and a removed player had no sheet row. The TNF lock went out without him.
- availability.py returning(): inactive last game + Out / Doubtful in the 4 weeks before = injury, not the bench. 2026: 20 such cases, 8 had a
  touch or target the next game (other inactives 24%). Wk16: only Boutte comes back; no other team moves. Lock check added.
- review_book.py: every active-roster QB / RB / WR / TE is on his team tab, plus reserve / practice-squad players who have played this season.
  Unprojected = Model role OUT, 0.0 points, Status says why. Not a call. PLAY turns him on (tested: IR, practice squad, buried); QBs need START.

2026-12-25 (Joe Mixon SEA, elevated from the practice squad to start wk16): the whole practice squad is listed on the team tabs too (he had no
snaps this season, so the 12-24 list missed him), and a sheet add with no stats and no depth-chart row gets his name from the roster file.

## QB COMPLETIONS / INTERCEPTIONS (2026-12-25, Joe, on Mayfield: "need decimals, completions or at least the completion percentage (maybe both) and also would like to see the interceptions ... I should prob be able to tweak those too")
- Ours / consensus on the team tabs: QBs show attempts, completions, cmp%, yards, TDs, INTs, rushing; yards have a decimal for everyone.
- New QB cells, applied last so they are final: "QB comp %" (receivers' catches move with it, never past their targets; yards / TDs / attempts /
  targets don't) and "QB INTs" (his own line only). Calls only -- with both blank the projections are identical.
- Last 3 games: QBs show comp/att, %, yards, pass TDs, INTs; rushing and receiving TDs are listed separately.

## HOME / ROAD, RECENT TRENDS, LEARNED CORRECTION, OPEN SIDE VERSIONS (2026-12-29, Joe) -- nothing adopted
HOME / ROAD ("Carolina is a good case"): not an input before today. Average miss home / road, players projected 5+: 2024 +.25/+.32, 2025
-.17/-.03, 2026 +.03/-.07 (the spread and total already carry it). A unit's own home-road split of our misses so far (2+ each, shrunk) vs its next
miss, slope 2024/25/26: team -.72/-.14/-.62, player -.15/-.19/+.07, defense +.19/+.60/-.44 -- does not carry forward. CAR 2026: home 33.6 scored
vs 23.8 implied, road 24.4 vs 21.5; our misses are LOW both places (+24 home, +9 road a game).
RECENT TRENDS: change per week 2024/25/26, ALL. Half-life 2.5 from wk9 +.0041/+.0029/.0000; defense EPA half-life 3 +.0007/-.0001/+.0004;
half-life 8 from wk9 (the 12-13 "PASSES") now +.0001/-.0004/+.0004 -- no longer passes. Last-4-game miss vs next miss, wk11+: team -.05/+.06/+.02,
defense -.25/+.20/-.09, player +.08/+.09/+.08. Player nudge (.05 x avg miss of last 4, wk11+): -.0031/-.0034/-.0019, but last 3
-.0049/+.0017/-.0001 and last 6 -.0012/-.0015/.0000 -- tiny and depends on the window.
LEARNED CORRECTION (boosted trees like the NBA minutes one; 40 inputs; trained on other seasons, judged on the unseen one), 2024/25/26: smallest
+.011/+.014/-.0003, bigger +.018/+.022/+.004 and +.034/+.049/+.017; ridge 2026 +.005. Fails.
SIDE VERSIONS, locked finals (cons 5+), avg change a week vs main: noqbtd -.0016 (6-6, last five weeks -.020; backtest +.0040/-.0074/-.0003, QB
+.027/-.055/+.005); epa full strength -.0028 (8-4, last five +.010); wrpull -.0026 (4-2); without Joe's calls +.121 (0-6).

## WHAT JOE'S CALLS ARE WORTH + COMPLETION % (2026-12-29, Joe) -- ATT_FIT_W .5 ADOPTED
CALLS, wks 11-16 re-run on today's code (cons 5+, avg weekly RMSE): no input 6.671 | outs only 6.598 | outs + workload/role 6.533 | every call 6.520 |
consensus 6.549 (yardstick only -- Joe 12-29: this replaces his consensus, no blending). CORRECTION: the frozen "_nocalls" file also ignores OUT marks (Gibbs,
Swift, Chase Brown still projected), so main vs nocalls (-.12) overstates the calls: about half is knowing who is out. Workload + role = .065 of the
.078; rush/tgt/tds/ypc/ptd/Teams cells ~.013. Only moves of 1+ pts keep .067. Hand-set cells: 38/39/40/65/99/124 (wks 11-16). Workload/role calls
that LOWER a RB/WR/TE: closer 33 of 44; that RAISE one: 29 of 57. Touches miss on called players 4.79 -> 4.25 with his calls; a rule going 25%
toward his last game 4.62 (his direction matches last game's 69%).
COMPLETION %: too high where team targets exceed .967 of attempts (wk17 PHI 1.12, MIA 1.10, SF 1.07, BAL 1.05, CIN 1.04, BUF 1.03). Attempts halfway to
targets/.967, points unchanged: attempts miss 7.833->7.802 / 7.536->7.499 / 7.863->7.852 (weeks 11-6, 13-4, 8-6), cmp% miss 12.80->12.58 / 11.30->11.15
/ 10.98->10.92 (13-4, 14-3, 7-7). PASSES. Cutting targets + catches instead: pts +.0015/+.0018/+.0017 fails; QB's own cmp% on catches 2025-26 worse.
Live wk16 check: only QB attempts move, except PIT, where Joe's comp % call (Howard 61.5) then applies to the new attempts (-.03 pts or less).
LEANING TOWARD A PLAYER'S LAST GAME (Joe: "would break a lot of things, especially if ... the starter was out") -- FAILS, he was right. RB/WR/TE 5+ pts
whose last game was 4+ touches off our number; touches miss ours -> leaning 25%, 2024 / 2025 / 2026:
  up, a teammate was out then and is BACK   4.86->5.43 / 3.87->3.98 / 4.30->5.23   (+7 to +10 last game, -0.7 / +1.2 / -0.4 the next)
  up, same teammates                        4.58->4.66 / 4.82->5.06 / 4.89->5.09   (+6.4 last game, +0.4 the next)
  down, same teammates                      5.14->5.19 / 4.73->4.77 / 4.85->4.98

### 2026-12-29 (evening) FILL-IN'S OLD GAMES, STAT RATES, WEATHER FORECAST -- only the weather and Tuesday-injury rules are live
Change in weekly RMSE, average of the weeks, 2024/2025/2026 (wks 2-16); minus = better; (weeks better-worse).
- Joe: "once a starter has been back and got 75%+ of the carries, his fill-in's old games count much less". RETURN_SETTLED 2 games /
  1.0 / .25, lead .75: ALL -.0005 (8-5) / -.0001 (5-2) / -.0001 (4-6). Backs moved 1+ carry: 3 / 2 / 12, points miss
  3.10->2.11 / 4.05->3.02 / 4.26->3.78; carries miss 2.01->1.06 / 2.91->2.01 / 4.87->5.03. RECOMMENDED (small, rarely fires).
  Lead .55: +.0010/+.0020/-.0004. 1 game: +.0019/+.0016/-.0020. 1 game at 75%: +.0005/+.0001/-.0004. LOCKED_LEAD: worse all three.
- Joe's broader version, "got his original workload back (carries or receptions)... has it removed from them" (weight 0): 1 game
  back +.0011/+.0012/+.0004; 2 games +.0011/+.0013/+.0002; targets only +.0008/+.0003/+.0001; carries, 75% lead only
  +.0009/-.0001/-.0010 (2024 RB +.0035). FAIL.
- Stat rates by implied points / spread: yds per catch low everywhere (10.7 proj, 11.0 real), yds/att 7.01/6.96/7.06 vs 7.22/7.10/7.15,
  comp % 65.6/65.9/65.7 vs 66.7/65.3/64.9. Corrections fitted on the other two seasons by implied points: pass yds
  +.0010/+.0013/+.0010, rush yds +.0026/0/-.0001, pass TDs +.0024/-.0026/+.0012, all three +.0058/-.0022/+.0007. FAIL.
- Yards +1%, catches -1%: -.0009/+.0010/+.0005, pass yds miss worse 2025-26. FAIL. Catches and completions -1% alone (REC_CAL .01):
  +.0003/-.0002/-.0001, catches closer 5-12 / 13-4 / 10-5 weeks, comp % 64.9/65.3/65.1, yds per catch 10.79/10.66/10.85. TIE on
  points, better on stats in 2025-26, worse in 2024. .015 the same.
- Self-correcting from season-to-date totals (rec / yards / rush yds / TDs, 4-week ramp): rec -.0003/-.0002/+.0002 but catches
  miss worse in 2026; yards -.0009/+.0016/+.0010; TDs +.0060/+.0014/-.0004. FAIL.
- Weather forecast vs what was recorded, wks 12-16: wind = 1.6 + .75 x forecast same day, 2.0 + .66 x at 1-2 days, 3.2 + .51 x at
  3-7 days; rain about .5 / .45 / .25 of the forecast.
  ADOPTED (Joe: "yes scale down the weather early in the week"): weather.py EARLY_SCALE, 1+ days before the game, down only;
  +1.1 mph for recorded wind running above the archive's; game day unchanged. Tuesday only: ESPN Questionable / Active dated
  after his team's last game beats Sleeper's Out (availability.py).
- Joe: "there needs to be a broader test, right?" ~390 cases of a back who got extra carries while a teammate was out, by the
  starter's share of the RB carries since he came back, fill-in's carries projected > actual 2024 / 2025 / 2026: under 40%
  8.6>9.1 / 8.8>7.3 / 10.5>9.4; 40-55% 5.8>7.8 / 7.0>7.3 / 7.0>9.0; 55-65% 5.9>6.6 / 6.2>6.4 / 5.2>5.6; 65-75% 4.3>5.0 / 4.9>4.5 /
  5.6>6.1; 75%+ 2.2>1.8 / 3.9>5.0 / 4.7>2.8. WR / TE targets: no steady miss.
  Every back's weeks without a bigger teammate shrunk by the teammate's role (as WR/TE already are): full strength
  +.0034/+.0012/-.0028; half (SL_RB .5) +.0006/+.0001/-.0026, RB +.0031/-.0003/-.0113; .35 +.0002/+.0001/-.0019; full, only when
  the starter has 55%+ since +.0022/+.0008/-.0013. HALF + the 75% rule: +.0003/+.0001/-.0024 (9-8, 8-8, 7-8), RB
  +.0023/-.0005/-.0104, team carries miss 2026 closer 10 of 15 weeks. ADOPTED (Joe: "we want to turn on whatever gave us this result right?").
- Joe: 1% fewer catches "seems really arbitrary" -- dropped. League catch rate updated in season (1500 targets; + the player's
  past seasons moved with it): -.0001 all three seasons, comp % only 65.7 -> 65.7 in 2026. Not worth adding.

### 2026-12-29 (night) ADDING UP THE SMALL ONES (Joe: "if we add up all of those and they wind up as a net gain for us, don't we want to use it?")
Nine earlier near-misses re-run on top of the fill-in rule (SL_RB .5 + RETURN_SETTLED). ALL 2024/2025/2026 (weeks better-worse):
  league catch rate in season (LG_CATCH_K 1500 + HIST)  -.0000 (9-8) / -.0001 (11-6) / -.0001 (11-4)
  same lineup targets (SAME_LINEUP_XTGT .12/match/.5)    -.0004 (10-7) / -.0000 (8-9) / -.0012 (10-5)
  QB rush share half his own (QB_OWN_PRIOR 3, W .5)      -.0010 (13-4) / -.0007 (9-8) / -.0004 (9-6)
  exception list lower bar (EXLIST_ADD 5/.75/.5)         -.0001 (5-5) / -.0009 (9-3) / -.0014 (8-1)
  CAR_TD_EXP 1.2 +.0004/+.0022/+.0006   half-life 9/8 -.0003/-.0001/+.0023   noqbtd +.0041/-.0076/-.0016
  epa full +.0097/-.0001/+.0007   wrpull +.0011/+.0023/+.0007   ALL NINE summed +.0139/-.0043/-.0006
FIRST FOUR TOGETHER, run in the model: -.0016 (10-7) / -.0020 (12-5) / -.0031 (11-4); QB -.002/-.001/-.002, RB -.002/-.005/-.003,
  WR -.002/-.002/-.004, TE even/even/-.002; carries miss better all three, 2026 tgt / rec / rec yds each closer 11 of 15 weeks.
  + noqbtd: +.0019/-.0098/-.0047 (2024 loses). Picked on two seasons, scored on the third (sums): 2024 +.0029, 2025 -.0017,
  2026 -.0023; the four were picked every time, noqbtd is what lost 2024. ADOPTED: the four (Joe: "sure").

### 2026-12-29 (night) COMPLETION % AND THE QB'S OWN ACCURACY (Joe on Richardson: ours 60%, consensus 5 lower, "for his career he has been low")
Completions = 25% QB's own rate + 75% receivers' catch rates. More weight on his own, on top of the four small ones (ALL 2024/25/26):
  50%  -.0000/+.0007/+.0004   50% only when his own is lower +.0003/+.0009/+.0003   100% only when lower +.0009/+.0014/+.0007. FAIL.
QBs with a career rate under 61% (250+ att) mostly complete what we project: Young 20 games ours 65.2 / real 64.6, Ward 16 63.2 / 62.7,
Winston 12 63.5 / 63.6, Penix 9 64.5 / 65.9, McCarthy 8 61.9 / 59.6. Richardson is the exception: 5 games ours 60.9, real 53.8 -> a call, not a rule.
THIS SEASON'S OWN COMPLETION % (Joe: "move it more toward this season's rate for them if they have enough pass attempts"), after the four, scored on
the saved lines. Both ways, 90+ att, up to 50%: pts -.0005/+.0002/+.0004, catches miss -.0015/+.0008/-.0003 -- FAIL (a HIGHER season rate did not
carry in 2025-26). DOWN ONLY, 90+ att, 25% of the way: pts +.0001/+.0001/+.0001 (6-9, 8-8, 7-7), catches -.0004/-.0007/-.0015 (8-7, 9-7, 9-5),
cmp% miss -.01/.00/+.03. A tie on points, catches closer every season. 35% the same; 30+ att +.0001/+.0005/+.0005. ADOPTED (Joe: "yes push the comp % fix"), CMP_SEASON.

### 2026-12-29 (night) COMPLETIONS VS CATCHES (Joe on Bryce Young's 22.4) -- FIX
The matchup step (and the exception list) moved receivers' catches and the QB's yards / TDs but not his completions. Now they follow.
Team gap |completions - catches| .41/.41/.53 -> .12/.10/.12 (2024/25/26). Completions miss +.017 (7-10) / -.046 (13-4) / +.007 (7-8);
comp % miss +.016 / -.219 / -.118; points and catches even (-.0001/.0000/-.0002).
SEASON AVERAGES, 2026 wk6-16, change per +1 of season average, ours / consensus / REAL: WR rec TD .39/.51/.26 (n463), RB rush TD .55/.50/.55 (n359),
WR targets .83/.77/.68, WR yds .81/.74/.69. Consensus Tue -> lock (wk12-16): WR TD .60 -> .60, RB TD .51 -> .53 (no early-week effect).
TOP 12 WR a week by CONSENSUS (n168) ours/cons/REAL: tgt 9.17/9.25/8.86, yds 82.6/81.5/79.7, TD .51/.56/.49, pts 14.48/14.60/13.88 -- not low.
WATCH: TE rec TDs real/ours 2026 wk9+ .75 (all 2026 .89), WR 1.08; 2025 was the reverse (TE 1.19, WR .89), so no fixed correction.
"LOOK AT" MARKS on the team tabs (display only): consensus AND season average both on one side of ours, 2026 wk5-16, ours -> real: RB TDs low
.47 -> .54 (n79), high .70 -> .59 (68); WR TDs low .33 -> .42 (69), high .39 -> .32 (37); TE TDs high .41 -> .16 (55); RB carries low 12.1 -> 13.2,
high 15.5 -> 14.8; RB targets low 2.8 -> 4.0, high 4.4 -> 3.1; WR targets high 7.4 -> 5.7; TE targets high 6.6 -> 5.6. Not marked (went the other
way): WR targets low 6.4 -> 5.7, TE TDs low .21 -> .08; season average alone higher (TDs): ours .45, real .37.
OUR PAST MISSES ON A PLAYER do not carry forward (2024-26, slope of next miss on average miss so far): RB TD -.01/-.20/+.23, WR TD +.27/+.11/-.07,
WR pts +.15/+.14/-.24, QB pts .00/+.14/+.07. RB carries is the exception: +.10/+.21/+.38.
