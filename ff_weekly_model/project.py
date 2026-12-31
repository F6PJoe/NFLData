#!/usr/bin/env python3
"""The weekly projection itself, plus a walk-forward backtest against 2025.

Volume x efficiency, with every piece set by what the data said rather than by
feel (see ff_weekly_model/ notes and the fitted constants in data/):

  plays      team pace, shrunk toward the league mean (k=16 -- team history
             barely predicts play count, so this stays close to league average)
  pass rate  team history (k=8), adjusted down in high wind
  targets    player's share, blended against a prior whose k depends on whether
             he stayed put (3), changed teams (1), or has no history (2, with
             the preseason DEPTH CHART as the prior -- 17% better than a
             position average)
  carries    same, k=0.5 for everyone; backfield roles churn too fast to trust
             last season even for a returning back
  efficiency a player's own rate, blended toward the position mean with
             weight equal to his ACCUMULATED TOUCHES. Efficiency really is
             noise for the many low-volume players who dominate the average;
             it is not noise for a receiver with 60 targets behind him. (The
             old position-mean "ranking" model ran in-form skill players
             0.76p light; it was retired 2026-09-25 and removed 2026-10-28.)
  TDs        implied team total from the Vegas line, split pass/rush by the
             projected pass rate, then allocated by target/carry share

STRICTLY walk-forward: projecting week w uses only weeks < w of the current
season, the prior season, the preseason depth chart, and that week's betting
line. Nothing from week w's box score reaches the projection.

Usage:
    python project.py --year 2025                    # walk-forward backtest
    python project.py --year 2026 --week 3 --live    # project an upcoming week
"""

import argparse
import collections
import csv
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "ff_weekly_proj"))
import scoring  # noqa: E402
sys.path.insert(0, HERE)
from dccache import depth_cached as _depth_cached, file_cached as _file_cached  # noqa: E402

POSITIONS = ("RB", "WR", "TE")          # share DENOMINATORS are skill-only
ALL_POSITIONS = ("QB", "RB", "WR", "TE")  # positions we actually project
HALF_PPR = 0.5

K_PLAYS, K_PASS_RATE, K_QB_RUSH = 16, 8, 3   # K_PASS_RATE re-swept 2026-09-24 (3/5/8/12): flat
K_QB_PASS_SHARE, K_QB_RUSH_SHARE = 12.0, 12.0   # fit: flat optimum 8-20
# TESTED AND REJECTED: blending each QB's own yards-per-attempt into the
# projection. In isolation a passer's own ypa does beat the league mean at
# predicting his next ypa (1.895 vs 1.912), but feeding it into the projection
# made FANTASY POINT accuracy worse at every shrinkage setting tried (7.23 to
# 7.27 QB RMSE, against 7.22 using the league mean). The extra variance costs
# more than the signal is worth once it is multiplied by projected attempts.
# Measured on 2025, conditional on the QB actually taking a snap: the QB listed
# first takes 96% of his team's pass attempts (MEDIAN 100%) and 85% of its QB
# rushing. A QB2 only appears when the starter goes down mid-game -- which is
# not projectable, so the model does not try. Whoever is the highest-ranked
# AVAILABLE quarterback is projected as the starter; the rest split the rest.
QB1_PASS_SHARE, QB1_RUSH_SHARE = 0.96, 0.85
# BACKUPS GET NOTHING (2026-12-23, Joe: "i would prefer to give the backups no points. I think is skews the overall
# projection"): the starter takes every pass and the backups are left out. Their carries: "starter" = to him too,
# "backs" = to the running backs. A start-chance call (85) still blends in the backup's games. None = split (.96 / .85).
# ADOPTED "backs" 2026-12-23. The old .96 tests were unfair to it: the backtest lists a backup only in games he played,
# the live sheet cut every starter ~3% every week. Fair comparison: points -.024/+.022/-.005 (weeks 25-24), pass yds
# better every season; 85% of starters go all the way (32.6 att).
QB_STARTER_ONLY = "backs"
# QB_RUSH_REST (2026-12-24, Joe: "8 carries this season should not equal 1.4 projected carries Kyle Allen. him being
# removed really should do almost nothing"): how much of the team's QB carries the backups are worth, and who gets it.
# The old share averages each week's share (a 1-0 kneel week = 100%) and starts every backup at 15%; in games the starter
# finished backups really run 0.2 a game (5% of QB carries), half of it kneels. "backs" = actual carries, the rest to the
# running backs; "drop" = actual carries, the rest to nobody; "starter" = all to him; "live" = the old split forced in
# every backtest game (what the live sheet does). None = off. ADOPTED "drop" 2026-12-24 (Joe: "yes turn it on").
QB_RUSH_REST = "drop"
QB_RUSH_REST_SHARE = 0.95    # the starter's usual share of QB carries when he goes the distance (2024-26 .946)
QB_RUSH_REST_K = 40.0        # carries of that share mixed in
# GOAL-LINE BACKUP (2026-12-24, Joe: "Winston is a real one because his are goalline sneaks. most QBs don't do that"): a
# backup with (rushing TDs, games) or more in games this week's starter finished this season keeps his own real share of
# the QB carries and his own TD rate (mixed with 40 carries of league rate), no passes. Kneel-downs never score, so
# mop-up backups can't qualify. 2024-26: only Winston (NYG 2026, 15 carries / 4 TDs in 7 games). None = off.
QB_SNEAK_BACKUP = (2.0, 3.0)
QB1_SKIP_MISSED = True
QB_BACKUP_ON_STARTER_WEEKS = True
# TESTED 2026-09-24, NONE ADOPTED -- all default OFF (flags kept to re-test):
#   TEAM_RATE_STARTER_ONLY  team pass rate + QB-rush share from the current
#                           starter's games only: ALL 5.369 -> 5.371.
#   QBR_STARTER_ONLY        QB-rush share only: 5.369 -> 5.370. It cannot
#                           reach Winston anyway -- the fallback is the TEAM's
#                           prior season, which for NYG was also Dart. The
#                           real fix is QB carries from the QB's OWN history.
#   K_QB_INT                per-QB interception rate: helped 2025 (QB 6.927 ->
#                           6.912) but the league rate beat own rate at
#                           predicting next-week INTs in 2023 AND 2024. Noise.
#   EFF_PRIOR_WEIGHT        lean harder on this season's efficiency (history
#                           x0.5/0.25/0.1): flat to worse. Two cold weeks
#                           (Metcalf, 3.5 yds/tgt) are mostly not signal.
# ON 2026-10-10 (Joe: read Minnesota's lean from Kyler's games, not
# Wentz's). Re-tested on 2024/25/26: dead even (+-0.001), so kept as his rule.
TEAM_RATE_STARTER_ONLY = True
# A BACKUP TAKING OVER MID-SEASON (test, 2026-11-04, Joe on Milton / PHI: the
# Eagles' last few games -- no Smith, Wicks, Saquon limited -- say more about
# this offense than last year's Hurts team). With TEAM_RATE_STARTER_ONLY a QB
# with no starts reads the team pass rate / QB-rush share / sack rate from
# nothing and falls to the anchor (half the team's LAST season). When this
# week's starter has under NEW_STARTER_GAMES starts and another QB started more
# of the team's games this season (the regular starter, now out):
#   NEW_STARTER_GAMES  read them from the games the regular starter did NOT
#                      start (Milton: McKee's wks 6-8). None = off.
#   NEW_STARTER_LG     anchor pass rate and QB-rush share to the LEAGUE, not
#                      the team's last season (another QB's offense). False = off.
# ADOPTED 2026-11-04 (Joe's tiebreak: a tie that moves us toward consensus / FTN)
# at 1 -- QBs with no starts before this week only (McCarthy's own 2 starts stay his):
# ALL .000 / .000 / .000 (QB 2024 -.001); wk9 fires on PHI only (Milton reads McKee's
# wks 6-8): Goedert 6.70 -> 6.85, Lemon 6.87 -> 7.02, toward consensus and FTN.
NEW_STARTER_GAMES = 1
NEW_STARTER_LG = False
# WHICH GAMES ARE EXITS (EXIT_KEEP_W below decides what happens to them). Joe's
# call (2026-09-25, twice): a game a back LEFT hurt does not count against
# him. ON for RBs, confirmed by the injury report (that week or the next) or a
# current Sleeper tag. Measured: 37 such games in 2025, RB RMSE 5.793 -> 5.799
# -- slightly WORSE, because a back still on the report often plays hurt again.
# Kept on as his judgement; the snap-only version (no confirmation) flagged
# 1,203 player-weeks and was worse again.
SKILL_EXIT_DROP = True
SKILL_EXIT_CONFIRM = True
PBP_EXIT_DROP = True    # neutral in RMSE (77 exit games in 2025), logically right
# EXIT GAMES KEPT, AT A WEIGHT (2026-10-28, Joe: "the season long is not what
# I'm worried about, its the next game effect"). The exits found above are no
# longer thrown out: the game stays at the share he actually had, counted as
# EXIT_KEEP_W of a game (a position left out is still dropped; None = all
# dropped, the old rule). 2024-26, his NEXT game after an exit (241 games):
# dropping it ran +0.93 pts high (backs +0.67 carries, WR/TE +0.33 targets) --
# players come back to a lighter load. Backs in full: next game +1.40 -> +0.51
# pts, season ALL .000/.000/-.001 (passes). WR/TE at half (Joe's call -- in
# full they ran -0.31 targets LOW): next game +0.90 -> +0.02 pts, season
# -.002/+.001/+.001 vs backs-only (2026 a hair past even; kept as his rule).
# Last season's play-by-play exits are still dropped from the prior.
EXIT_KEEP_W = {"RB": 1.0, "WR": 0.5, "TE": 0.5}
# EXIT_OLD_W (test, 2026-12-14, Joe on Jacobs wk14: model 10.8 carries, he had 19): the kept exit game is
# meant for the NEXT game ("its the next game effect"), but it stayed in his history at full weight after
# that -- Jacobs' wk9 exit (4 carries, 15% snaps) still pulled his wk14 share down five weeks later. With a
# number, an exit game counts at EXIT_KEEP_W only while it is his most recent game; after he plays again it
# counts as EXIT_OLD_W of a game (0 = dropped). None = off.
EXIT_OLD_W = None
_EXIT_W = {}   # pid -> {week: weight} for kept exit games under 1, set in main()
# BLOWOUT GARBAGE TIME (2026-11-19, Joe on PIT wk10: "I would only consider this a thing if the backup got
# significant work late in the game and he usually is not used that much or at all"). data/garbage_<yr>.csv
# (build_garbage.py): team-games where a usually-unused player got real work after garbage time started (4th
# quarter, 17+ apart). GARBAGE: every player's share in those games = his share BEFORE garbage time; "weight"
# also counts the game as the fraction of plays run before it (like a partial game). None = off.
# ADOPTED 2026-11-19 for backs ("share", RB): ALL -.0027/-.0018/-.0028, RB -.0095/-.0060/-.0104, both 2026 halves
# better; baseline_guard net -.008. All positions -.0031/-.0001/-.0019 (WR/TE worse 2025-26); "weight" no better.
GARBAGE = "share"
GARBAGE_POS = ("RB",)   # whose shares it changes
# TEAM PASS RATE WITHOUT THE GAME SCRIPT (2026-11-19, Joe: "the team being blown out will pass heavily so the rate
# is way higher than it normally is"). A team's pass-rate history came from every play, so a game it trailed big
# (or led big) moved its rate for next week. TEAM_RATE_SRC: "neutral" = competitive plays only (win prob .2-.8,
# outside the last 2 minutes of each half; research/neutral.py), "pregarbage" = all plays before garbage time
# (4th quarter, 17+ apart; build_garbage.py). Rescaled to the season's overall league rate; TEAM_RATE_SRC_W of it
# mixed with the raw rate. The spread's game script (GS_RUSH) is unchanged. None = off.
TEAM_RATE_SRC = None
TEAM_RATE_SRC_W = 1.0
# AUDIT FIXES 2026-09-25. Team TD split now follows the team's projected pass
# rate (the documented behaviour; the code had used one league ratio for every
# team): slope 1.0 best, ALL 5.343 -> 5.341, QB 6.899 -> 6.886. Fumbles are
# projected at the league rate per touch (they were 0 for everyone while actual
# scoring subtracts them): ALL 5.352 -> 5.343, QB 6.941 -> 6.899, bias +0.27
# -> +0.19.
TD_SPLIT_SLOPE = 1.0
# Receiving-TD concentration (2026-09-26). Top WRs/TEs were right on targets
# and yards (more accurate than ESPN, 2024-25) but 0.06 TDs/gm LOW. 1.15 closes
# most of it (+0.063 -> +0.026 in 2024, +0.060 -> +0.017 in 2025) at no RMSE
# cost (2024 5.435 -> 5.435, 2025 5.319 -> 5.321); 1.3+ overshoots and hurts.
TD_CONC_REC = 1.0   # 1.15 until 2026-09-30; REC_TD_POS_EXP now carries this
# TEST VERSIONS (2026-09-26), OFF in the current model -- see VARIANTS.
# Passing TDs: teams of QBs averaging 20+ threw 2.14 pass TDs/gm in 2024
# against 1.65 projected (2025: 1.88 vs 1.79) while the QB's SHARE of them was
# right -- the Vegas total undersold elite passing offences. A QB's own passing
# TD rate (per attempt, shrunk by K attempts toward the league rate) scales his
# team's passing-TD total by W of the difference; CONSERVE of the added TDs
# comes out of the team's rushing TDs. Receivers' TDs move with it.
# PROMOTED TO THE MAIN MODEL 2026-10-06 (Joe) after winning two live weeks
# as a test version: closer on 19 of 24 differing players in wk3, 17 of 27 in
# wk4, best on elite QBs both weeks. The old behaviour runs on as "noqbtd".
QB_PASS_TD_K = 400.0
QB_PASS_TD_W = 0.5
QB_PASS_TD_CONSERVE = 0.5  # ADOPTED 2026-10-22 re-test under Joe's rule (6 together: ALL -.002/-.008/-.001)
# SAME-LINEUP SHARES (2026-09-30). The QB rule -- a backup is judged only on
# the games this week's starter played -- never existed for skill players. A
# back's share averaged EVERY week, including the ones his starter missed, and
# with K_CAR at 0.5 those weeks carried almost straight into the projection:
# MarShawn Lloyd 12.9 projected carries in wk3 2026, 4 actual. With this on, a
# player's weeks count only if every teammate at his position with a BIGGER
# role who is active this week also played that week. No weeks left -> prior.
SAME_LINEUP_POS = ("WR", "TE")   # deflate mode (2026-10-08)
# League VOLUME anchors (plays, pass rate) learned in-season the same way:
# every team is pulled toward the league mean, and that mean was last
# season's. 2026 wks 2-4: projected 31.9-32.1 pass attempts per team-game
# against 33.1-34.3 actual. None = off.
LG_VOL_K = 32   # ADOPTED 2026-10-22 (net-gain standard): ALL 2024 -.002, 2025 -.002, 2026 +.001; QB best
# ONE PASSING GAME PER TEAM (2026-10-06, Joe: "if elite WRs are getting the
# ball wouldn't that help yards both ways?"). QB passing yards came from the
# QB's own yards per attempt and receiving yards from each receiver's yards
# per target, separately -- wk4 2026 they disagreed by up to 35 yards a team
# (SF QB 270 vs receivers 236; CAR 230 vs 260), though in real games they are
# equal (2025: 224.7 vs 225.0 a team-game). Each team gets ONE total, PASS_
# RECON_W x the QB's figure + the rest x the receivers', and both sides are
# scaled to it; completions and catches the same. None = off.
# ADOPTED at 0.25 -- the receivers' side carries most of the weight, so an
# elite WR room lifts its QB: ALL 2024 5.394 -> 5.389, 2025 5.305 -> 5.303,
# 2026 5.189 -> 5.188; QB 7.239 -> 7.220 / 6.921 -> 6.914 / 6.417 -> 6.405.
# QB-only (1.0) was worst; receivers-only (0) nearly as good as 0.25.
PASS_RECON_W = 0.25
# PASS_RECON_PART (test, 2026-12-13, Joe: "a lot of sites don't have QB and receiving stats completely match up"):
# each side (QB pass yds / completions, receivers' sum) moves this fraction of the way to the blended team figure.
# 1 = exact match (current); 0 = no matching (= PASS_RECON_W None). None = 1.
PASS_RECON_PART = None
# PASSING YARDS CALIBRATION (test, 2026-12-13, Joe: "we are low on pass yds for QBs across the league" -> "should it
# be yards per attempt or yards per completion?"): 2026 wks 3-13 QB games: completions right (20.5 vs 20.7), yards
# per completion 10.90 vs 11.29 actual. YDS_CAL: QB pass yds and every receiver's rec yds x (1 + YDS_CAL) -- yards
# per completion / catch up, catches unchanged. None = off.
YDS_CAL = None
# QB_OWN_STARTS (n, w): a QB with n+ starts this season (half his team's attempts) gets at least weight w on his OWN
# passing yards in the receivers reconciliation (Lawrence ~8.4 yds/att, projected 6.6). None = off.
QB_OWN_STARTS = None
# A NEW QB'S OWN PASSING (2026-11-19, test; Joe on Cousins back in MIN: "we need to readjust Minn so the
# model is built for Cousins being QB and not the other three"). The receivers' yards per target and catch
# rates were earned with whoever threw to them; PASS_RECON_W gives this week's QB only 25% of the team's
# passing yards / completions. With W set, that weight rises toward W as this week's starter's share of
# the team's earlier pass attempts (this season before this week + last season x NEW_QB_HIST_W) falls:
# weight = PASS_RECON_W + (W - PASS_RECON_W) x (1 - his share). Works both ways -- a better QB coming in
# lifts the receivers, a backup taking over lowers them. NEW_QB_CMP: completions too (else yards only).
# NEW_QB_MIN_ATT: only QBs with this many attempts of their own on record (last 4 seasons). None = off.
# TESTED 2026-11-19 -- all FAIL (help 2024, hurt 2025-26), ALL / QB:
#   W 1 -.0069/+.0021/+.0082 (QB -.009/+.001/+.022)   .75 -.0049/+.0012/+.0053   .5 -.0022/+.0003/+.0030
#   W 1 last season 0 -.0066/+.0046/+.0069   .75 yards only -.0045/+.0008/+.0049   W 1 min 500 att -.0029/+.0016/+.0017
#   upgrades only: W 1 -.0064/+.0033/+.0060   .5 -.0020/+.0006/+.0024   W 1 + min 500 -.0049/+.0008/+.0024
# 2026 QB-weeks moved 8+ yds by W 1: closer in 16 of 35 -- Cousins (LV wk2/4, MIN wk10 187 -> 211, actual 207)
# and Purdy closer; Malik Willis (6 weeks), backups worse. For one team: team sheet column qb_own.
NEW_QB_W = None
NEW_QB_HIST_W = 0.5
NEW_QB_CMP = True
NEW_QB_MIN_ATT = None
NEW_QB_UP_ONLY = None   # 1 = only when the QB's own yards beat the receivers' (an upgrade, e.g. Cousins for Wentz)
_NEWQB_PREV = {}    # team -> (last season's team pass attempts, {QB: his attempts for that team})
_NEWQB_CAREER = {}  # QB -> attempts on record (prior seasons loaded + this season)
# LOW-HISTORY STARTING QB (test, 2026-12-18, Joe on Quinn Ewers JAX wk15: model alone 17.0 -- 1.56 pass TDs, 226
# yds, 5.3 carries -- vs sites 12.4; "I don't think Ewers should be given what the model is giving him"). A team's
# starting QB with fewer than NEWQB_CAREER_ATT[i] career pass attempts before this game gets his passing yards and
# TDs x NEWQB_PASS_MULT[i] (his receivers take the difference, like the QB passing % cell) and his carries x
# NEWQB_CAR_MULT[i]. Backtest bias, starting QBs under 100 career attempts: pass TD +.20/+.07/+.15, pass yds
# +1.5/+13.4/+18.1 (2024/25/26); 100-400: pass yds +13.4/+10.3/+5.9. A sheet call on him wins. None = off.
# ADOPTED 2026-12-18 (Joe: "yes turn it on"): under 100 career attempts, passing x0.85 -- ALL +.0027/-.0109/-.0021
# (QB +.0162/-.0263/-.0077, TE -.0022/-.0057/-.0205). A 100-400 tier and a carry cut both made 2026 worse.
NEWQB_CAREER_ATT = (100.0,)
NEWQB_PASS_MULT = (0.85,)
NEWQB_CAR_MULT = None       # e.g. (1.0, 1.0)
_QB_ATT_WK = {}             # QB -> {(year, week): pass attempts}, 4 seasons back (NEWQB rule)
_QB_YEAR = [0]
# WEATHER ON PASSING EFFICIENCY (2026-10-07). WR yards per target 2023-25:
# wind under 10 mph 7.94, 10-14 mph 7.45 (-6%), 15+ mph 7.27 (-8.5%); outdoor
# under 40F 7.59 vs 7.70 at 40-69F (-1.5%). Passing yards (QB and receivers)
# are cut by those amounts x WX_SCALE in outdoor games. 0 = off. The wind/temp
# come from games.csv, which only has them AFTER a game -- live use needs a
# forecast.
WX_SCALE = 0.5  # ADOPTED 2026-10-22 re-test under Joe's rule (6 together: ALL -.002/-.008/-.001)
WX_CUTS = {"wind15": 0.085, "wind10": 0.06, "cold": 0.015}
# RAIN (test, 2026-11-26, Joe on KC@BUF / TB / JAX / WAS: "Heavy rain is something to look at"). Open-Meteo archive
# rain over a game's 3 hours (weather.py), 2021-26 outdoor team-games vs the team's own season average, wind <15:
#   2-6 mm (92): yds/pass .96, yds/carry .96, TDs .92   6+ mm (34): yds/pass .84-.90, yds/carry .91-1.05, TDs .74-.76
# RAIN_SCALE x these cuts: passing + receiving yards, rushing yards, and every TD (pass / rec / rush). None = off.
RAIN_SCALE = 1.0   # 2026-12-08: face value, on MEASURED rain (was .5 on the archive's, ADOPTED 2026-11-26)
RAIN_CUTS = {2.0: (0.08, 0.05, 0.18), 6.0: (0.15, 0.06, 0.30)}    # rain mm -> (pass yds, rush yds, TDs)
# rush yds .01/.02 -> .05/.06 ADOPTED 2026-12-08 (Joe: "if RB gets worse, shouldn't we adjust how much the weather is
# affecting that position"): RBs in 2mm+ rain got more carries (8.3 proj, 8.6 act) but lost ~6% a carry (4.05 vs 4.31
# proj). vs cur21 ALL -.0004/-.0001/-.0007, RB -.0011/-.0006/-.0020, rush yds -.007/-.009/-.007. (.04/.04 smaller gain;
# sparing RB receiving yds from the wind cut: even, not adopted.)
# ADOPTED 2026-12-08 (Joe: "I want whatever is going to improve things. We clearly got the weather wrong last week")
# with RAIN_RATE (2, .03), the history's rain now MEASURED at the nearest airport (weather.py ASOS): vs the old rule on
# archive rain ALL -.0067/+.0001/-.0108; pass yds -.220/-.028/-.350, pass att -.002/-.018/-.030, team carries
# -.004/-.010/-.020, rush yds +.018/+.010/+.017. Was {2: (.04, .04, .08), 6: (.13, .07, .25)} x .5 on the archive.
# RAIN_FCST_MULT: the live forecast ran ~1.7x the airport's measured rain in wet games wks 12-13 (24.5 vs 14.1 mm, 6 of
# 7 high: PIT 6.1 vs 2.8, CHI 5.4 vs 3.0, TEN 3.3 vs 1.8) -- forecast rain is scaled to the measured scale the rule
# was fit on. Joe's own rain on the Teams tab is NOT scaled. Re-check as games come in.
RAIN_FCST_MULT = 0.6
# HOUR-BY-HOUR WEATHER (2026-12-08, Joe: "Checking the hour-by-hour and adjusting closer to game time is
# important" -- CIN@CLE wk13: 16 mph at kickoff, 22-23 gusting 40 in the 2nd half). Test settings, None = as before
# (wind = nflverse / kickoff hour, rain = the game's first 3 hours). WX_WIND_SRC "mean" / "max" / "late": the wind
# over the game's 4 hours (kickoff hour + 3) from weather.py's hourly columns; RAIN_SRC "rain4": rain over 4 hours.
WX_WIND_SRC = None
RAIN_SRC = None
# SLIDING CUTS (test, 2026-12-08): forecasts miss wind by ~3 mph (wks 12-13 vs the recorded game wind), so a step at
# 15 mph / 6 mm flips a whole cut on a small miss (TEN wk13: 6.4 -> 3.3 mm took the heavy cut off 35 min before
# kickoff). WX_SMOOTH (lo, hi): wind cut and pass-rate penalty slide from 0 at lo mph to full at hi. RAIN_SMOOTH
# (a, b, c): rain cut slides from 0 at a mm to tier 1 at b mm to tier 2 at c mm. None = the steps.
WX_SMOOTH = None
RAIN_SMOOTH = None
# STRONGER LEVELS (test, 2026-12-08, Joe: "I'm good testing the stronger wind levels" / "why are we not cutting pass
# attempts at all for heavy rain?"). No-weather model 2023-26 vs dry+calm games: wind 20-25 dry att -15%, pass yds
# -22% (8 team-games); heavy rain 6mm+ att -7.5% (favored -12%, underdog -4%), pass yds -15%, TDs -35%, rush yds -2%.
# WIND20_YDS: passing-yards cut at 20+ mph (face value, replaces the 15+ one); WIND20_RATE: extra pass-rate cut at 20+.
# RAIN_RATE (mm, cut[, underdog cut]): pass-rate cut at that much rain. RAIN_T2 (pass yds, rush yds, TDs): heavy-rain
# cuts at face value instead of tier 2 x RAIN_SCALE. None = off.
WIND20_YDS = 0.15     # ADOPTED 2026-12-08 with WIND20_RATE .05 (Joe: "adopt the two new rules"): ALL .0000/-.0018/.0000
WIND20_RATE = 0.05    # (only 2025 had 20+ mph games), WR 2025 -.004, pass yds -.097, pass att -.022
RAIN_RATE = (2.0, 0.03)   # ADOPTED 2026-12-08 with the measured-rain cuts above
# WX_RB_REC_EXEMPT (test, 2026-12-08, Joe: "if RB gets worse, shouldn't we adjust how much the weather is affecting
# that position"): wind cuts skip RB receiving yards (20+ mph: RBs projected 6.8 rec yds, caught 10.8 -- check-downs).
WX_RB_REC_EXEMPT = None
# QB PASSING BY THE EXPECTED GAME (test, 2026-12-08, from the simulator session at Joe's request): actual = projection x
# (1 + b . x), x = (margin/10, (margin/10)^2, (total-44)/10, ((total-44)/10)^2) from the Vegas line; big dogs' attempts
# and yards run low (.92), favorites' yards high (1.04-1.05). QB_SCRIPT_ATT / _YDS = b for pass att (and cmp) / pass yds;
# QB_SCRIPT_REC: the team's targets / catches / receiving yds move the same way (stat lines stay consistent). None = off.
# ADOPTED 2026-12-08 QB att + yds (Joe: "yes turn it on"): vs cur22 ALL -.0003/-.0001/-.0018, QB -.0028/+.0003/-.0028;
# pass att -.077/-.076/-.149, pass yds -.139/-.174/-.271. Receivers follow via PASS_RECON_W. _REC (scale them directly) FAILS.
QB_SCRIPT_ATT = (0.0164, -0.0431, -0.0555, -0.0247)
QB_SCRIPT_YDS = (0.0597, -0.0094, -0.0381, 0.0286)
QB_SCRIPT_REC = None
# QB_SCRIPT_REC 2 (test, 2026-12-09, Joe: TEN/DET showed more targets than QB attempts): receivers' TARGETS only follow
# the attempts change (points identical by construction); 3 = targets + catches (yards still follow via PASS_RECON_W).
# TEAM TD SPLIT re-test (2026-12-09, Joe on Marks / Pollard / Brown / Charbonnet: "we do need to look at team split
# again"): the team's own pass-TD share THIS SEASON (pass TDs / offensive TDs) blended in with TEAM_TD_SPLIT_K TDs of
# weight on the model's pass-rate split. Failed 2026-10-22 with 7 weeks of 2026; None = off.
TEAM_TD_SPLIT_K = 60      # ADOPTED 2026-12-10 with PREV .5 / CAP .05 (Joe: "I would be ok with the adoption for this")
# middle ground (test, 2026-12-10, Joe: "hard to believe using a team's pass to rush TD rate is not better than a
# league average"): last season's team split counted at TEAM_TD_SPLIT_PREV weight, and the result held within
# +/- TEAM_TD_SPLIT_CAP of the model's own number. Game-level check 2021-26 (K 60, prev .5, cap .05): pass-TD
# error better 2021 / 23 / 24 / 26, slightly worse 2022 / 25.
TEAM_TD_SPLIT_PREV = 0.5  # vs c24 ALL -.0014/+.0059/-.0026, QB +.002/+.029/-.023, pass TD .000/+.009/-.003;
TEAM_TD_SPLIT_CAP = 0.05  # weeks better/worse 7/9, 5/11, 7/5 -- 2025 a loss; Joe adopted for 2026 (QB / WR injuries)
_TEAM_TD_PREV = {}   # team -> (pass TDs, all offensive TDs) last season
# SAME PERSONNEL (test, 2026-12-10, Joe on LA without Puka / Adams): a team's pass rate and TD split from games
# played with THIS week's top receivers. A WR / TE with PERSON_SHARE+ of the team's targets in his games (3+ games)
# is a top receiver; a past game where any top receiver's status (played / not) differs from this week counts
# PERSON_W. None = off.
PERSON_W = None
PERSON_SHARE = 0.18
_PWT = {}   # (player, week) -> (team, targets, position) this season
# LEAGUE TD RATES IN-SEASON (test, 2026-12-10, Joe: "do we ever adjust the league averages during the season"):
# the position TD rates per target / carry (which split a team's TDs between RB / WR / TE) blended with this
# season's to date, LG_TD_K targets / carries of last season's. 2026 TEs: 2025 rate high -> TE TDs high. None = off.
LG_TD_K = None
# QB CARRIES FROM THE QB (test, 2026-12-09, Joe on Richardson / Shedeur: "why would carries above 6 get trimmed on QBs
# that clearly run more than that?"). The team's QB-rush share is anchored on the TEAM's last season (another QB's runs
# for IND / CLE). QB_OWN_PRIOR = min past starts: the anchor becomes this week's starter's own share of team runs in his
# starts (last 4 seasons, x QB_RUSH_TD_DECAY per season back). QB_TRIM_OWN_EXEMPT = carries a start: a QB whose own
# past starts average that many keeps all his carries (QB_CARRY_TRIM skips him). None = off.
QB_OWN_PRIOR = 3.0   # 2026-12-29: one of the FOUR SMALL ONES, see LG_CATCH_K (was None)
QB_TRIM_OWN_EXEMPT = None
# (2026-12-09, Joe: "if the QB carries being more accurate fails on points, we need to figure out what makes it worse")
# QB_OWN_PRIOR_W: weight on his own share (rest on the team's); QB_OWN_PRIOR_DOWN: only when his own share is LOWER.
QB_OWN_PRIOR_W = 0.5   # 2026-12-29: one of the FOUR SMALL ONES, see LG_CATCH_K (was 1.0)
QB_OWN_PRIOR_DOWN = None
# QB GOAL-LINE ROLE THIS SEASON (ADOPTED 2026-12-09, Joe on Ward / Winston): a QB without two proven seasons whose
# rushing TDs THIS season come at QB_RTD_CUR[1] x the league QB rate or better on QB_RTD_CUR[0]+ carries gets that rate,
# shrunk by QB_RTD_CUR[2] carries (the TDs come out of the team's pool, as for proven runners). None = off.
QB_RTD_CUR = (20, 1.5, 40)
_QB_OWN = {}   # QB -> [weighted share sum, weighted starts, weighted carries]
# EXCEPTION LIST, SAME LINEUP (test, 2026-12-09, Joe on Coleman: "Stop the exception list from counting weeks a key
# teammate was out"): a past miss does not count if a same-position teammate (RB with RB, WR with WR/TE) who averages
# EXLIST_MATES of the offensive snaps in his games was absent that week and is active now. None = off.
EXLIST_MATES = None
RAIN_T2 = None
# GUSTS (test, 2026-11-29, Joe: "lots of weather today, especially some wind issues"). Dry 2021-26 games with
# sustained wind 10-15 mph (Open-Meteo archive), vs the team's own season avg: gusts <25 ypa 1.00, pass TD .98;
# gusts 25-35 (170) ypa .93, pass TD .84, TDs .81. GUST_SCALE x (GUST_CUTS pass+rec yds, pass+rec TDs) when the
# game's gusts reach GUST_MIN mph and sustained wind is 10+ (15+ already has the wind rule's cut). None = off.
# RUNNING QBs IN BAD WEATHER (test, 2026-11-29, Joe on Watson: "Do QBs that scramble/run more take less of a hit").
# QB starts 2021-26 vs his own season avg, bad weather (rain 2+ mm or wind 15+): runners (6+ carries/g) pass pts .95,
# rush pts 1.08, total 1.00 (56); middle (4-6) total .90; pocket total .90. RUNQB_MIN: a QB projected for this many
# carries counts as a runner -- his rushing is left out of the rain cut, and RUNQB_BOOST raises his carries /
# rushing yards / rushing TDs by that share in bad weather. None = off.
RUNQB_MIN = None
RUNQB_BOOST = None
GUST_SCALE = None
GUST_MIN = 25.0
GUST_CUTS = (0.07, 0.15)
PLAYS_TOTAL_W = 0.65
# PLAYS CAP (test, 2026-12-03, Joe on DET@ATL 54.5 total: "73 plays in this game is crazy high"). The total rule is
# linear, so a total 25% over the week average adds +16% plays; real plays move ~3% across the whole total range.
# PLAYS_TOTAL_CAP: the rule's change is held to +/- this fraction (.06 = +/-6%). None = off.
PLAYS_TOTAL_CAP = None
# PLAYS_TOTAL_LOWCAP (test, 2026-12-10, Joe on CLE at a 35.5 total: "did we test a too low number of plays for really
# low totals?"): the low-total plays cut can't exceed this (e.g. .03 = at most -3%); high totals untouched. 2024-26
# lowest-total games (<.85 of the week avg): pass att projected 28.9, actual 31.2. None = off.
PLAYS_TOTAL_LOWCAP = 0.03   # ADOPTED 2026-12-10 (Joe: "i'm good with it. apply it"): points tie, team pass att better all 3 seasons
# PLAYS_TOTAL_RUN_W: the total rule's weight on the RUN side (carries) only; the pass side keeps PLAYS_TOTAL_W.
# 2024-26 by total vs the week avg (<.85 -> 1.15+): actual carries 27.1 / 27.2 / 26.8 / 26.8 / 26.2 (flat), the
# model's 23.4 -> 30.1; actual pass att 31.1 -> 36.4, the model's 28.7 -> 37.1. None = same as PLAYS_TOTAL_W.
PLAYS_TOTAL_RUN_W = 0.0   # ADOPTED 2026-12-05 with TD_TOTAL_W .5 rush (Joe: "the actual stat projections should lineup more accurately")
# STAT-LINE VOLUME (test, 2026-12-04, Joe: "I do need the actual stats to be correct not just the fantasy points").
# PLAYS_TOTAL_W stays for points, but its extra volume is really efficiency: as the LAST step, each player's
# carries (STAT_RUN_W) / pass attempts + targets (STAT_PASS_W) are re-set to move with the total only by that weight
# (0 = ignore the total); yards, TDs, receptions, completions and fumbles stay, so FANTASY POINTS DO NOT CHANGE --
# yards per carry / attempt / target absorb it. A Teams-tab Plays line is left alone. None = off.
STAT_RUN_W = None
STAT_PASS_W = None
# ATTEMPTS FIT THE TARGETS (ADOPTED 2026-12-29, Joe: "some of our completion percentages for QBs seem strange"). Some
# teams came out with more targets than pass attempts (wk17 PHI 1.12 per attempt, BUF 1.03), so the catches made the
# QB's completion % too high. As a last step the QBs' attempts move ATT_FIT_W of the way to targets / ATT_FIT_TGT
# (.967 targets per attempt, 2024-26 actual). ONLY attempts move -- completions, yards, TDs and points don't. A team
# with a pass rate or plays call on the Teams tab is left alone. Attempts miss 7.833 -> 7.802 / 7.536 -> 7.499 /
# 7.863 -> 7.852 (2024/25/26), completion % miss better every season too. 0 = off.
# CMP_SEASON (ADOPTED 2026-12-29, Joe on Richardson: "move it more toward this season's rate for them if they have enough pass
# attempts"): (min attempts this season, weight): a starter whose completion % THIS SEASON is below ours moves that much of the
# way down to it; his receivers' catches move with his completions (yards, TDs, targets don't). Down only: a higher season rate
# did not carry over in 2025-26. Points even all three seasons, catches closer all three. None = off.
CMP_SEASON = (90.0, 0.25)
ATT_FIT_W = 0.5
ATT_FIT_TGT = 0.967
# TDs BY GAME TOTAL (test, 2026-12-04, same study). Per team-game 2024-26, lowest -> highest total vs the week avg:
# rush TDs model .71 -> 1.06, actual .75 -> 1.38; pass TDs model 1.09 -> 2.08, actual .82 -> 1.97 -- the model's TDs
# move too little with the total (the extra carries' yards were covering for it). TD_TOTAL_W: team TDs x
# (1 + W x (game total / week avg - 1)). TD_TOTAL_SIDE: "both" (pass and rush alike), "rush" (all the change on
# rushing TDs), "split" (a rise goes to rushing TDs, a cut to passing TDs -- the pattern above). None = off.
TD_TOTAL_W = 0.5        # ADOPTED 2026-12-05 (with PLAYS_TOTAL_RUN_W 0): points +.0005/+.0004/-.0001 (tie);
TD_TOTAL_SIDE = "rush"   # carries -.034/-.064/-.070, rush yds -.043/-.057/-.207, team carries -.20/-.27/-.29
# TD FLOOR FOR LOW IMPLIED TOTALS (test, 2026-12-05, Joe on Ollie Gordon's TDs; MIA implied 10.0 at DEN -16.5).
# The implied -> TDs line (fit_implied_to_td, last season) is too steep at the bottom: 2025 fit gives 0.58 TDs at
# 10 implied, 1.03 at 13; 2021-26 actual: implied 12-14 1.36 TDs, 14-16 1.27, 16-18 1.74 (about 0.10 per implied
# point all the way down). IMP_TD_FLOOR: team TDs at least this x implied points. None = off.
IMP_TD_FLOOR = None   # TESTED 2026-12-05: .09/.10/.105 all worse (TESTED_SETTINGS.md)
# GAME TOTAL -> EFFICIENCY (test, 2026-11-25, Joe: "should we be taking plays away just because its a low total
# game? both teams still might run a lot of plays, they might just not amount to as many touchdowns"). 2021-26
# team-games by Vegas total, <40 -> 49+: plays 61.6 -> 63.7 (+3%), yards/play 5.13 -> 6.01 (+17%), TDs 1.84 -> 2.86.
# EFF_TOTAL_W: every player's passing / rushing / receiving YARDS x (1 + W x (game total / week avg - 1));
# volume and TDs untouched. Meant with PLAYS_TOTAL_W cut toward the real play effect (~.1). None = off.
EFF_TOTAL_W = None
# ADOPTED 2026-09-30 for targets at 0.25 (0.5+ overshoots; carries at any
# strength were flat to worse -- an RB's snaps swing with game script).
# RED-ZONE ROLES (redzone.py, 2026-10-01). Touchdowns were split by OVERALL
# share; a goal-line back or a red-zone tight end scores beyond his share, a
# between-the-20s player short of it. Each player's TD weight is scaled by
# his red-zone concentration -- share of team plays inside the 10 / overall
# share, over the same games -- shrunk toward 1 by the team's red-zone plays
# in his games (K_RZ), last season counting RZ_HIST_W. ^RZ_EXP; 0 = off.
# Team TD totals are unchanged (weights are renormalised per team).
# ADOPTED at half strength: ALL 2024 5.410 -> 5.409, 2025 5.308 -> 5.306,
# 2026 5.148 -> 5.146; TE 4.098 -> 4.090 / 4.332 -> 4.329. Small -- TDs are
# noisy even with roles known -- but the same sign in all three seasons.
# Full strength / K 10 / last season at full weight were flat to worse.
RZ_EXP = 0.5
# CAR_TD_EXP (test, 2026-12-14, Joe on TD projections: starting backs ran low -- wks 9-14 published 0.65 vs 0.73
# actual; backtest RB1-12 .748/.775, .809/.814, .854/.896): a back's rushing-TD weight x (his carry share)^(e-1),
# so TDs lean toward the lead back beyond his carry share; renormalised, the team's rush TDs are unchanged. None = off.
CAR_TD_EXP = None
K_RZ = 20.0
RZ_HIST_W = 0.5
# RZ_HL (test, 2026-12-02): this season's red-zone role weeks weighted by recency, half-life in games. None = alike.
RZ_HL = 4   # ADOPTED 2026-12-02 (Joe: "lets try the 4 game version"): +.0005/-.0002/-.0015, 2026 wks 7-11 -.0029
RZ_LINE = 10   # test: the red-zone role measured inside this yard line (5 = goal-line plays)
# TEAM RED-ZONE TRIPS / CONVERSION (test, 2026-12-02, Joe: "red-zone trips for the team. test that"). team_rz.py:
# drives reaching the 20 and the share ending in a TD. Team TDs (from Vegas) x (1 + W x (own / league - 1)) for
# trips per game (shrunk 4 games) and conversion (shrunk 30 trips); last season counts half. None = off.
TEAM_RZ_TRIP_W = None
# BLOWOUT TDs (test, 2026-12-02, Joe on Nix / Darnold: big favorites run out the clock). A favourite by more than
# BLOWOUT_MIN moves BLOWOUT_W x (margin - BLOWOUT_MIN) / 10 of its passing TDs to its backs (cap 30%). None = off.
BLOWOUT_W = None
# STORM GAMES IN HISTORY (test, 2026-12-03, Joe on Downs / KC@BUF: one storm drags a player's efficiency for
# weeks). A game his team played in heavy rain (STORM_RAIN+ mm) or wind (STORM_WIND+ mph) counts STORM_EFF_W of
# a game in his efficiency (catch rate, yards / TDs per touch). None = off.
STORM_EFF_W = 0.0   # ADOPTED 2026-12-03 WR-only (Joe: "ok yes count the WR only version"): storm games left out
STORM_RAIN = 6.0
STORM_WIND = 15.0
STORM_POS = ("WR",)   # WR only: -.0052/-.0006/-.0007 (RB/TE got worse when included)
# STORM_GAP (2026-12-03, Joe: "noticed there was a weather game and ... a significant gap (lower) in points scored")
# a weather game counts as a storm only if the combined score was under STORM_GAP x the Vegas total. None = any.
STORM_GAP = None
_STORM = None


def _storm_games():
    """{(season, week, team)} played in a storm -- weather_hist.csv (archive) + nflverse wind."""
    global _STORM
    if _STORM is None:
        _STORM = set()
        hp = os.path.join(DATA, "weather_hist.csv")
        low_ = None
        if STORM_GAP:
            low_ = set()
            for r in csv.DictReader(open(os.path.join(DATA, "games.csv"), encoding="utf-8")):
                if r.get("home_score") not in ("", None) and num(r.get("total_line")) > 0 and                         num(r["home_score"]) + num(r["away_score"]) < STORM_GAP * num(r["total_line"]):
                    low_.add((str(r["season"]), int(r["week"]), r["home_team"]))
        if os.path.exists(hp):
            for r in csv.DictReader(open(hp, encoding="utf-8")):
                if num(r.get("rain_mm")) >= STORM_RAIN or num(r.get("wind")) >= STORM_WIND:
                    if low_ is not None and (str(r["season"]), int(r["week"]), r["home_team"]) not in low_:
                        continue
                    for t in (r["home_team"], r["away_team"]):
                        _STORM.add((str(r["season"]), int(r["week"]), t))
        gp = os.path.join(DATA, "games.csv")
        if os.path.exists(gp):
            for r in csv.DictReader(open(gp, encoding="utf-8")):
                if r.get("roof") not in ("dome", "closed") and num(r.get("wind")) >= STORM_WIND and r.get("week") and (
                        not STORM_GAP or (r.get("home_score") not in ("", None) and num(r.get("total_line")) > 0 and
                                          num(r["home_score"]) + num(r["away_score"]) < STORM_GAP * num(r["total_line"]))):
                    for t in (r["home_team"], r["away_team"]):
                        _STORM.add((str(r["season"]), int(r["week"]), t))
    return _STORM
BLOWOUT_MIN = 7.0
TEAM_RZ_CONV_W = None
_TEAM_RZ = {}      # (year, team) -> [(week, trips, td_trips)]
_RZ_LG = (4.0, 0.60)
_RZ_YEAR = None
# Position-specific shrinkage (2026-10-01): multipliers on the target-share
# prior weight (K_TGT) and the efficiency pull (K_EFF_TGT / K_EFF_CAR).
# Tested TE/RB x0.5 and x2 on both: all mixed (one season up, one down) except
# TE efficiency x0.5 -- better in all three, if barely (TE 4.090 -> 4.087,
# 4.329 -> 4.327, 4.843 -> 4.841): a receiving TE's yards per target is more
# his own than a WR's is.
# WR x0.5 added 2026-10-13 with ROUTE_HIST_W 1.0 (Joe: "elite WR need to be
# paid attention to more"). Last year's top-12 WRs ran LOW in wks 2-5 in all
# three seasons (-0.36 / -0.44 / -2.11), their target share 0.7-1.6 pts under:
# the pulls toward the average WR compress the elite. Together, WR RMSE
# 5.375 -> 5.376 / 4.989 -> 4.987 / 5.256 -> 5.238, ALL 2026 5.203 -> 5.197,
# elite wks 2-5 bias -0.22 / -0.25 / -1.92. The rest of the 2026 gap is their
# TEAMS throwing 36.7 targets a game vs 32.2 projected (league +1.6) and 9.87
# yds/target vs 8.62 -- not seen in 2024-25, so not modelled.
# BY STAGE OF SEASON (2026-10-20, Joe: "6 weeks in, shouldn't we be utilizing
# this season more?"). 1.0 / 0.75 / 0.5 split wks 2-6 / 7-12 / 13-18: WR
# 2024 wk 7-12 5.232 -> 5.233-5.236, wk 13-18 5.444 -> 5.445-5.452; 2025 the
# same pattern -- a lighter prior is no better LATE in the season either
# (n is the game count, so this season's weight already grows: 57% of the
# target share at 6 games, 74% at 13). RBs a hair better lighter (<0.005).
POS_KT_MULT = {"WR": 1.5, "TE": 2.0, "RB": 1.5}   # 1.5 with PRESEASON_W, 2026-10-13; TE 2.0 ADOPTED 2026-11-12 (Joe): ALL .000/.000/-.001, TE +.002/+.002/-.008 -- a 2026 signal, RE-TEST wks 10-12
POS_KEFF_MULT = {"TE": 0.5, "WR": 0.5, "RB": 0.25}   # RB 0.25 ADOPTED 2026-11-18 (Joe: "what else are we wrong on for RB? you said receiving maybe?"): lead backs' rec yds 20.1 proj / 22.1 actual in 2026; RB .5 -.0015/+.0012/-.0011, .25 -.0023/+.0024/-.0019 (RB -.009/+.007/-.008, both 2026 halves better), .1 -.0028/+.0041/-.0021
# ROUTE PARTICIPATION (fl_routes.py, 2026-10-01): the same rescale as the snap
# version, but by ROUTE % -- the share of dropbacks a player actually ran a
# route on -- which separates a receiving TE from a blocking one in a way
# total snaps cannot. Exponent 0 = off.
# ADOPTED at 0.5, REPLACING the snap version for targets: ALL 2024 5.408 ->
# 5.405, 2025 5.306 -> 5.304, 2026 wks 2-3 5.146 -> 5.147; TE 4.087 -> 4.083,
# 4.327 -> 4.319. FL data: past seasons in data/fl_util (pulled 2026-10-01 with
# Joe's OK), this season read from the usage tool's weekly file.
ROUTE_LEAD_TGT = 0.5
# ROUTE-BASED TARGET MODEL (2026-10-01): a second estimate of each player's
# target share -- his recent route participation x his targets per route run
# (TPRR, this season + last season at ROUTE_HIST_W, shrunk to the position
# mean by K_TPRR routes) -- compared within his team, then blended into the
# usual share at ROUTE_MODEL_W. 0 = off. Players with no route data keep
# their usual share.
# ADOPTED 2026-10-01 at 40% (RBs 75% -- a back's route % IS his passing-down
# role): ALL 2024 5.405 -> 5.396, 2025 5.304 -> 5.293, 2026 wks 2-3 5.147 ->
# 5.136. 75%+ for everyone overshoots; last-game-only route % is worse; K_TPRR
# 75/300 no better than 150.
ROUTE_MODEL_W = 0.4
K_TPRR = 150.0
# back to 0.5 2026-10-18 (Joe: "we should 100% be trusting role changes ...
# we have 5 weeks"): with 2023 route data, preseason priors etc. in, last
# season's routes at half weight are better in all three seasons -- ALL
# 5.380/5.291/5.143 -> 5.379/5.290/5.142 (RB, TE better too). Shorter
# HALF_LIFE (2.5-3), faster-fading share priors and more this-season
# efficiency were all WORSE: trust this season's ROLE, not a short hot streak.
ROUTE_HIST_W = 0.5
# 2 -> 3 (2026-10-13, Joe: WR downgrades off a game or two were wrong). Route
# share averaged over the last 3 games: WR 5.371 -> 5.361 / 4.984 -> 4.981 /
# 5.210 -> 5.209, ALL 5.387 -> 5.382 / 5.296 -> 5.294 / 5.177 -> 5.178. 4-6 and
# a longer WR target half-life (HALF_LIFE_TGT_POS 6-8) were flat or worse.
ROUTE_RECENT_N = 3
# TE 0.2 (2026-10-15, Joe OK'd): a TE's routes are a weaker target signal
# (chips, decoys). TE 4.061/4.298/4.423 -> 4.054/4.304/4.401 (2025 a hair
# worse), ALL 5.381/5.290/5.167 -> 5.379/5.291/5.163; live wks 3-5 TE 6.21 -> 6.19.
ROUTE_MODEL_W_POS = {"RB": 0.75, "TE": 0.2}
# A SHEET NUMBER SCALES THE ROUTE ESTIMATE TOO (2026-10-31). The route model's
# estimate ignored Joe's number, so it undid ROUTE_MODEL_W of it: "150" on
# Chism moved him 4.1 -> 4.6 targets, a "75" on a WR landed near 85%. Only
# sheet numbers make availability other than 0/1, and backtests have none,
# so this is live-only: the call means what the sheet says it means.
ROUTE_MODEL_SHEET = True
# ROUTE VACANCY (2026-10-31, Joe on Chism wk8: "Efton ran the routes that Brown
# or Hollins would normally have run"). A receiver's route % is his average
# over his last ROUTE_RECENT_N games, so with starters out this week the ones
# left add up to fewer routes than the team will actually run. ROUTE_VAC tops
# the position back up to its usual team total (sum of route %, last
# ROUTE_RECENT_N games): "order" = next man up (highest route % first, each
# up to ROUTE_VAC_CAP), "room" = in proportion to each one's room under it.
# TESTED, NOT ADOPTED (vs 5.3585/5.2685/5.0766): order +.0054/+.0024/-.0046,
# room +.0049/+.0029/-.0022, WR+TE +.0077/+.0030/-.0017, cap .9 net +.0043;
# only receivers at 40%+ routes (chosen after seeing deep backups filled to
# full time: Ford-Wheaton NYG 2024 wk5 2.5 -> 6.5, actual 0) +.0042/+.0034/
# -.0038, 30%+ net +.0071. Helps 2026 every way, hurts 2024-25: re-test wk
# 10-12. Chism wk8 would be 4.1 -> 5.0 targets.
ROUTE_VAC = None
ROUTE_VAC_POS = ("WR",)
ROUTE_VAC_CAP = 0.95
ROUTE_VAC_MIN = 0.0   # only receivers already at this route % or more are topped up
SNAP_LEAD_POS = ("RB", "WR", "TE")
# ROUTE RATES FROM GAMES HE LEFT HURT (2026-10-31, Joe: "we need to figure out
# why we are so much lower on DJM, Ladd and JJ"). Since EXIT_KEEP_W keeps a
# receiver's exit game, its tiny route % was read as his role: Jefferson wk3
# (6% of routes) put him at 67% route participation in the route model (wk8
# 7.5 targets); McConkey's wk6 (16%) became the ROUTE_LEAD_TGT anchor and
# halved every earlier week. RM_SKIP_EXIT: the route model's route % skips
# exit games. LEAD_SKIP_EXIT: the ROUTE_LEAD_TGT anchor is his last game he
# did not leave hurt.
# ADOPTED both: ALL 5.3581/5.2690/5.0825 -> 5.3585/5.2692/5.0769 (net -.0050;
# route model alone -.0001/-.0019/-.0020, net -.0038). Chase wk5 10.5 -> 15.2
# (actual 16.7), Jefferson wk5 11.5 -> 13.5 (15.8). The anchor also skipping
# games he PLAYED hurt (_INJ_LIMITED) was worse: TESTED_SETTINGS.md.
RM_SKIP_EXIT = True
LEAD_SKIP_EXIT = True
_EXITS = set()   # (pid, week) exit games this season, set in main()
# A FULL call counts a game he left hurt as the part he played healthy, which
# took it off _EXITS -- and back into the route reads above, at route % / share
# of the game (2026-10-31: Jefferson FULL read wk3 as 46% routes, 11.19 ->
# 10.95). The route reads still skip it; the target/carry shares keep it.
_FULL_LEFT = set()   # (pid, week) such games, set in main()
# ROLES on the review sheet (2026-10-31, Joe: "I choose who is RB1, RB2, RB3,
# WR1, WR2, WR3, etc and the call ... then the projection model would
# recalculate"). See role_multipliers. A player the model barely uses counts
# as ROLE_MIN_USAGE touches, and no role moves anyone more than ROLE_MAX_MULT x.
ROLE_MIN_USAGE = 0.5
ROLE_MAX_MULT = 8.0
# ROLE_NORMAL (2026-10-31, Joe on McConkey WR1 getting only the Chargers' top
# receiver's 4.4 targets while he was hurt: "I meant for the backup to get that
# WR1 usage for the team. If ladd or somebody like that takes it back, now that
# he is healthy, it should go back to his normal usage"). A player given his
# own slot or a higher one gets the slot's work on his team OR his own normal
# usage, whichever is more: his share in his healthy games this season and
# last (not listed going in, not played hurt, at least FULL_FRAC of his best
# snaps; a game he left hurt counts as the part he played healthy), with his
# current team -- any team if he has under ROLE_NORMAL_MIN games there -- times
# his team's volume this week. A backup moved up has a small normal, so he
# takes the slot's work; a player moved DOWN takes the slot's work. A second
# run corrects each moved player to his goal after the team's shares re-balance.
# The players a moved-up player jumps over must have played in those games too:
# Allen RB1 over Hall (wk8) otherwise read his 4 games WITHOUT Hall as normal.
ROLE_NORMAL = True
ROLE_NORMAL_MIN = 3
# ROLE_NORMAL_DOWN (2026-10-31, Joe: "when the starter comes back and takes
# their WR1 or RB1 role back and the player who was taking his place moves back
# to WR2 or RB2, they go back to their workload when the starter was there").
# A player moved DOWN -- by his own role or by the others' -- gets his share
# in games where the players placed above him played (never more than the
# player above him, and never more than the model has him at now: Joe,
# "QJ being projected higher than McConkey right now is just dead wrong" --
# Johnston's 2025 games beside McConkey, 22% of the targets, had lifted him
# from 4.2 to 6.4); under ROLE_NORMAL_MIN such games, the slot's work. For
# both directions a game counts only if those players were already AHEAD of
# him going in (their usage in that season's earlier games, last season's for
# week 1): Dobbins under Coleman has no such game, so it stays a swap.
ROLE_NORMAL_DOWN = True
# ROLE_SLOT_CREW (2026-11-01, Joe on Allen RB1 / Hall RB2: "closer to the usual
# workload Hall would get when he was RB1 when Allen was also active, not just
# when he was RB1 by himself"). The slots that change hands keep the model's
# combined work for them, split the way those slots USUALLY split it in games
# where the same players -- everyone placed at or above the lowest changed
# slot -- were all active and not hurt, with nobody else at the position ahead
# of them (each game's order = their usage going in). Under ROLE_NORMAL_MIN
# such games: the model's number for the player now in each slot, as before
# (a straight swap: Allen took Hall's workhorse-return 21 touches). Raw slot
# history instead of a split ran Cleveland's WR1 at 7.8 targets against the
# model's 5.7 -- the model's regression is kept; only the split comes from
# the games.
ROLE_SLOT_CREW = True
# AUDIT 2026-10-31 (Joe: "I thought we fixed this?"): other places that read
# his recent games one by one and so took a kept exit game as a full game --
# "role": ROLE_W's last-3 check; "dud": DUD_REPEAT's count of duds in the
# last 4; "elite": ELITE_TPRR's last-3 route %. Names listed skip exit games.
# TESTED vs 5.3585/5.2692/5.0769: role .0000/-.0008/-.0003 (net -.0010, even;
# ADOPTED as Joe's call 2026-10-31, "turn on the route-role fix"; wk8 McConkey
# 5.27 -> 5.41); dud no player-week moved; elite .0000/.0000/+.0003 (8
# player-weeks) -- both off.
EXIT_SKIP = ("role",)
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
# HIS OWN RECEIVING-TD RATE (2026-11-05, test; Joe: "are we using the players
# usual TD rate or the teams or NFL average for everybody?" ... "yes please test
# it, I would assume we need to test TE TD rate too"). Receivers' TD weight used
# the position's league TDs per target for everyone, plus his red-zone role
# (RZ_EXP). With {pos: K} set, his own TDs per target -- last season (x
# REC_TD_OWN_HIST_W) + this season, weeks before this one -- shrunk toward the
# position rate by K targets, replaces the league rate for that position.
# None = off. TESTED 2026-11-05, all fail (ALL / position):
#   WR 300   +.004/+.002/.000, WR +.008/+.005/-.002     WR 1000 +.001/+.001/.000, WR +.003/+.002/-.001
#   TE 300   -.002/+.002/+.003, TE -.008/+.010/+.006    TE 1000 -.001/+.001/+.001, TE -.004/+.003/+.002
# and none moved us toward consensus / FTN (WR 300: WR stars +.06 / +.08 further).
REC_TD_OWN_K = None
REC_TD_OWN_HIST_W = 1.0
# REC_TD_OWN_PER (test, 2026-12-14, Joe: "for receiving TD (RB/WR/TE) TD rate per completion"): "catch" = his own
# receiving TDs per CATCH vs the position's TDs per catch, shrunk by K catches (REC_TD_OWN_K then counts catches).
# None / "target" = per target (the version tested 2026-11-05).
REC_TD_OWN_PER = None
# STARTERS' OWN TD RATE (test, 2026-12-05, Joe: "a TD rule that we should test on starters only ... carry their TD
# rate this season more, maybe also only after a certain number of games" -- earlier own-rate tests included
# low-usage players whose rate is noise). {pos: (min games, min usage a game, K)}: with min games THIS season at
# min targets a game (WR/TE) or carries a game (RB), his TD weight x (his TDs + K x league rate) / (his chances
# + K) / league rate -- receiving TDs per target (WR/TE), rushing TDs per carry (RB; proven backs keep theirs).
# Capped x0.5 - x2. None = off.
TD_OWN_START = {"RB": (5.0, 12.0, 120.0)}   # RB ADOPTED 2026-12-05 (Joe: "ok push the RB TD rule"): +.0003/-.0001/-.0013, RB +.0010/-.0005/-.0048; WR/TE versions FAIL
# WR/TE BY TARGET SHARE (test, 2026-12-05, Joe: "what about only the starters, that get, lets say over a 20% target
# rate (I would test different rates)"). {pos: (min games, min projected target share, K)}: a receiver with min games
# this season whose projected share of his team's targets is min share+ gets his own TDs per target this season,
# shrunk by K toward the position rate (capped x.5-x2). None = off.
TD_OWN_SHARE = None
# SPREAD OF THE PROJECTIONS (2026-11-05, Joe: "I thought we were pretty bad for
# TE too ... do any test you think is helpful"). Actual points on our projection
# have a slope under 1 for TEs every season (.952 / .938 / .906): the top TEs
# run high (12+: +1.68 / +2.77 / -0.14, TDs .51 vs .31 and .52 vs .33 in
# 2024-25) and the low ones low (5-7: -0.73 / -1.04 / +0.22). Top WRs (14+)
# run a bit high too (yds/target 9.18 vs 8.94, 8.90 vs 8.65, 9.80 vs 8.68).
# POS_SPREAD {pos: s}: each player's points move to the week's position average
# (players projected 1+) + s x his distance from it. TOP_SHRINK {pos: (L, s)}:
# only the part above L points is kept at s. Done as a last step by scaling his
# scoring stats (catches, yards, TDs, fumbles); targets / carries are left as
# projected. None = off.
# ADOPTED 2026-11-05 (passes the rule outright) at TE 0.95 + WR 14 / 0.85:
#   ALL .000 / -.001 / -.002 (net -.003), TE -.002 / -.003 / -.008, WR .000 / -.002 / -.002;
#   2026 wks 3-8 vs consensus: WR stars .16 closer (FTN .26), relevant TEs |gap| .912 -> .851,
#   TE 3+ gaps 4 -> 1. Alone: TE .95 -.002/-.003/-.008; WR 14/.85 .000/-.002/-.002.
#   TE .92 lost the 2024 gain (.000/-.003/-.010) -- kept .95.
POS_SPREAD = {"TE": 0.95}
TOP_SHRINK = {"WR": (14.0, 0.85)}
# NORM_EXCESS_P: a team's target shares summing over 1 lose the excess in proportion to share^P
# (see project_week). ADOPTED 2026-11-17 at 0.5: ALL -.001/-.001/.000 (net -.002), TE -.003/-.002/-.003;
# 0 net -.002 (2026 QB +.002), .75 net -.001. Small: JSN wk10 15.2 -> 15.4, Nabers 9.9 -> 10.4.
NORM_EXCESS_P = 0.5
# TOP OF THE SLATE (2026-11-17, Joe: "maybe we aren't adjusting high enough on the very top, like top 2-3
# each week"). Backtest WR1-3 by our rank, proj/actual: 2024 15.9/16.9, 2025 15.8/14.6, 2026 17.2/20.3.
# {pos: (N, mult)}: the week's top N at the position x mult (points; targets too if TOP_RANK_BOOST_TGT).
# ADOPTED at WR top 2 x1.05: ALL -.002/+.001/-.004 (net -.005), WR -.003/+.001/-.010. 2 x1.08 net -.006
# (2025 +.002), 2 x1.10 -.006 (2025 WR +.005), 3 x1.05 -.002, 3 x1.10 even, 5 x1.05 FAILS, 1 x1.08 -.002.
# Chosen after seeing 2026 -- re-check wks 11-13.
TOP_RANK_BOOST = {"WR": (2.0, 1.05)}
TOP_RANK_BOOST_TGT = True
RISER_KT = None          # (kt multiplier, share gap) for a WR whose share is up on last season (2026-11-17 test)
RISER_POS = ("WR",)
RISER_SAME_TEAM = False
RISER_MIN = 0.0         # only risers whose share this season is at least this
# STEADY CHANGE -> TRUST THIS SEASON SOONER (2026-11-18, Joe: "should we look back at adopting their
# season avgs faster in the current season" / "I like the conditional testing"). KT_STEADY =
# (min games, share of games, gap, kt multiplier): when his share beat his prior (last season +
# preseason) by KT_STEADY gap in at least that share of his games this season (min games+), the
# prior's weight x multiplier. Steady across the season, not a last-4-games streak (ROLE_SHIFT,
# which failed). KT_STEADY_DOWN: also when it was BELOW by the gap that often. KT_STEADY_POS.
# TRIM_EXEMPT_STEADY: a steady riser also skips the WR target trim. KT_EARLY = (through week, mult):
# the prior's weight x mult in early weeks (the shape of the season curve). None/False = off.
# TESTED 2026-11-18 vs 5.363/5.254/5.192 (2026 halves wks 2-6 / 7-10): faster adoption for steady
# risers does nothing (6 g x.5 +.0005/+.0002/-.0003; x.25, 4 g, both ways, WR+TE all flat-to-worse).
# Trim exemption is what helps: 5 g/75%/.03 -.0005/+.0009/-.0028 (WR 2026 -.006, both halves better);
# 6 g -.0006/+.0008/-.0020. Early weeks: prior x2 through wk3 -.0008/-.0008/-.0027 (ALL better in wks
# 2-3 every season; RB/TE/WR flip by season); x1.5 thru wk4 -.0003/-.0001/-.0013; x.67 (faster) worse.
# ADOPTED 2026-11-18 together (Joe: "I like the conditional testing of this. lets try it"):
# ALL -.002/+.001/-.005 (net -.006). The 2026 gain is mostly Golden (wks 6-10 7.3 -> 8.5 tgt, actual
# 11.4); judge live wks 11-13 under Joe's 2026 rule (11-18).
KT_STEADY = (5.0, 0.75, 0.03, 1.0)   # x1.0 = no faster adoption; only flags steady risers for the trim exemption
KT_STEADY_POS = ("WR",)
KT_STEADY_DOWN = False
TRIM_EXEMPT_STEADY = True
KT_EARLY = (3.0, 2.0)
KT_STEADY_FAST_YPT = None   # ...only if his yards per target this season are at least this (2026-11-18 test: risers whose efficiency fell were the ones who fell back)
KT_STEADY_FAST = None   # (gap, kt mult): a steady riser whose share beat his prior by THIS gap in KT_STEADY's share of games -> prior weight x mult (test 2026-11-18)
# ROLE PROMOTION BY PERSONNEL (2026-11-18, Joe on Golden: "his new role is not being counted enough.
# Doubs is gone, Wicks gone, Reed hurt" / "make sure another player didn't come in and keep them at their
# place on the depth chart ... RB and TE would need to work the same way"). Per game: his place = his rank
# at his position, by LAST season's share (targets; carries for RBs), among the players active for his
# team that week -- a newcomer counts by his own last-season share (a no-history player by his prior), so
# a signing who out-earned him elsewhere stays ahead of him. Last season's place = his rank on last
# season's team. Moved up -> his share prior + ROLE_PROMO x (league-average share at the new place -
# at the old place), last season's averages by place. Holdovers only. None = off.
ROLE_PROMO = None
ROLE_PROMO_POS = ("WR", "TE")
ROLE_PROMO_WHO = "active"   # who can stay ahead of him: "active" = active this week; "roster" = on his team
                            # this season (only offseason departures promote); "recent" = active this week or
                            # in any of his team's last 3 games (a long injury promotes, a one-week one does not)
# EXCEPTION LIST (2026-11-18, Joe: "players individual exceptions could be kept and then the model could look at
# the players in the exception list each week and see if they still need to be there. and then look at other
# players to see if anybody needs to be added"). Walk-forward on the model's OWN target misses this season (its
# raw projection, before this list): ADD a player when, over his EXLIST_ADD[0]+ games (projected EXLIST_MIN_PTS+
# pts), he beat his projected targets in EXLIST_ADD[1]+ of them by EXLIST_ADD[2]+ targets on average. ON the list:
# + EXLIST x his average target miss over his last EXLIST_N games (when still positive), at his own projected
# points per target. REMOVED after EXLIST_REM straight games under his projected targets (re-added the same week
# if his full-season record still qualifies). Low misses only: the HIGH side failed. Live runs replay the
# season's backtest first (the model's own past misses; cached). A call on the review sheet for him wins: the
# list skips him. None = off. In the model (vs the adopted baseline, ALL 2024/2025/2026):
#   .33 RB/WR/TE +.0015/+.0011/-.0030 (TE +.0045/+.0002/+.0012 -- worse every season)   .5 +.0030/+.0020/-.0043
#   .33 WR/RB    +.0008/+.0010/-.0033 (WR +.0015/+.0028/-.0065, RB +.0009/-.0002/-.0025; 2026 wks 7-10 -.0075)
#   .5  WR/RB    +.0018/+.0019/-.0046   add at 70% of games: +.0020/+.0028/-.0031
# ADOPTED .33 WR/RB 2026-11-18 under Joe's 2026 rule (Joe: "the exception list would only be for 2026"): it can only
# fire from week 8, so there is no early-2026 half to check -- judged live wks 11-13; re-test in the offseason.
EXLIST = 0.5   # 2026-11-18 Joe: "I would be fine with the half if it helps 2026" (5 games: vs .33 +.0015/+.0004/-.0016)
EXLIST_ADD = (5.0, 0.75, 0.5)   # 2026-12-29: one of the FOUR SMALL ONES, see LG_CATCH_K (was (5, 0.75, 1.0))
EXLIST_N = 6
EXLIST_REM = 1
EXLIST_MIN_PTS = 3.0
# WHERE THE LIST'S EXTRA TARGETS COME FROM (test, 2026-12-03, Joe on DeVonta Smith +2.6 targets while Milton did not
# move: "maybe we should look at it taking away from other WR/TE/RB too. perhaps have it use both?"). EXLIST_TAKE:
# that share of the added targets (and their catches / yards / TDs, at each teammate's own rates) is taken from his
# WR/TE/RB teammates by their targets; EXLIST_TO_QB: the rest (new volume) adds its yards / TDs to his QB(s).
# None / None = the adopted add-only list.
EXLIST_TAKE = 0.5   # ADOPTED 2026-12-03 (Joe: "sure lets go for it"): -.0004/-.0006/+.0000; to-QB failed 2025
EXLIST_TO_QB = None
EXLIST_POS = ("WR", "RB")
# THE CUT SIDE ON ITS OWN (test, 2026-11-25, Joe on BTJ: "why not make this part of the exceptions"). The same
# rules mirrored: ON after EXLIST_HI_ADD[0]+ games UNDER his projected targets in [1]+ of them by [2]+ on
# average; while on, - EXLIST_HI x his average miss over the last EXLIST_N games; OFF after one game over.
# (2026-11-18 both sides together failed 2024/25.) None = off.
EXLIST_HI = None
EXLIST_HI_ADD = (5, 0.75, 1.0)
EXLIST_HI_POS = ("WR", "RB")
EXLIST_SKIP_EXITS = False   # games he was knocked out of (pbp injury exits) do not count toward add / remove
EXLIST_REM_MODE = "streak"  # "streak" = off after EXLIST_REM straight games under; "mean" = off when his average
                            # miss over his last EXLIST_N games is no longer positive (one bad game rarely does it)
# TEAM EXCEPTION LIST (2026-11-19, test; Joe on CIN: "would the Cincy pass game rate be an exception that
# would get reevaluated each week? Should we do the same for other teams like that?"). The player list's idea
# for a team's PASS SHARE of its plays (pass attempts / (pass attempts + runs)): walk-forward on the model's
# OWN team projections this season (before this list). ADD a team when, over TEAMX_ADD[0]+ games, its
# actual share missed ours in the same direction in TEAMX_ADD[1]+ of them by TEAMX_ADD[2]+ on average
# (high or low). ON: share + TEAMX x its average miss over its last TEAMX_N games (plays, TDs unchanged;
# runs and passes trade). REMOVED after TEAMX_REM straight games the other way (re-added the same week if
# its season record still qualifies). A team-sheet pass_rate wins. Live runs replay the season. None = off.
# TESTED 2026-11-19 -- all FAIL, ALL 2024/2025/2026 (QB slightly better, WR/RB worse, 2026 wks 7-10 worst):
#   .5 +.0002/+.0008/+.0024   1 +.0014/+.0022/+.0053   .5 vs league miss +.0027/+.0020/+.0011   1 lg +.0058/+.0037/+.0027
#   .5 add after 4 games +.0009/+.0019/+.0046   .5 add 70% / 2 pts +.0005/+.0001/+.0006
# Why: a team's miss does not carry over -- 2026 team misses wks 2-6 vs 7-10 correlate -.11 (pass share), -.02
# (runs), +.02 (plays). CIN never qualified (share misses -9 to +19, game flow). TEAMX* left in the code, off.
TEAMX = None
TEAMX_ADD = (5, 0.75, 0.03)
TEAMX_N = 6
TEAMX_REM = 1
TEAMX_LG = None      # 1 = measure each miss against that week's league-average miss
_TEAMX_ADJ = {}      # team -> pass-share change applied this week
_TEAMX_RAW = {}      # team -> the model's own pass share this week (before the list)
_STAT_TEAM = {}      # pid -> team (last project_week)
_STAT_VOL = {}       # team -> (game total / week avg, the plays factor applied) for STAT_RUN_W / STAT_PASS_W
_TEAMX_LAST = []     # live: [(team, games, same-direction games, avg miss, change, since week)]
_EXLIST_LAST = []          # live: [(pid, games, low, avg miss, added targets, added pts, since week)]
_ROLE_TEAM_CUR = {}        # pid -> his team this season (ROLE_PROMO_WHO)
_ROLE_PREV = ({}, {}, {})   # (pid -> last-season rank on his team, pid -> last-season share, (pos, rank) -> avg share)
# ...and the receivers' change in yards / TDs passed to their QB(s), so the
# team still adds up (2026-11-05, Joe: "go ahead and test the QBs"). None = off.
# ADOPTED 2026-11-05: ALL .000 / .000 / -.001, QB .000 / -.001 / -.005; 2026 wks 3-8 QBs
# .04 closer to consensus and FTN, QB 3+ gaps 13 -> 10.
SPREAD_TO_QB = True
# DEFENSIVE MATCHUPS (matchups.py): per defense, per position, per stat --
# actual vs our own projection for the players who faced it, shrunk toward
# no effect by games / (games + MATCHUP_K). None = off.
MATCHUP_K = None     # set below (EPA matchups adopted 2026-11-03)
MATCHUP_STATS = ()   # () = every factor; else a subset, e.g. ypc,ypt
MATCHUP_POS = ()     # () = every position
# EPA version (matchups.EpaMatchups): MATCHUP_MODE "epa" uses play-by-play EPA
# allowed, net of each offense's own average, shrunk by plays (MATCHUP_EPA_K)
# and scaled into stats by MATCHUP_EPA_BETA; last season seeds it at
# MATCHUP_EPA_PRIOR of its weight. Needs MATCHUP_K set (any value) to switch on.
# ADOPTED 2026-11-03 at HALF the test version's strength (Joe: "lets go with
# half, especially if it helps QB, WR and TE"). The "epa" test version (beta
# .5) beat consensus wk8 and the current model in 4 of 5 live weeks (wks 4-8),
# but over 3 seasons vs current 5.359/5.268/5.174 (2026 = wks 2-8): beta .5
# +.0138/-.0025/-.0107 (net +.0006; 2024 worse 14 of 17 wks); prior 1
# +.0113/-.0021/-.0096; beta .25 +.0058/-.0021/-.0074 (net -.0037, the best
# total; 2024 just over the .005 line -- Joe's call); beta .15
# +.0032/-.0015/-.0049 (passes the rule exactly). Beta .25 by position, 2026:
# QB 6.838 -> 6.814, WR 5.026 -> 5.019, TE 4.392 -> 4.379, RB 5.280 -> 5.285.
# The full-strength version keeps running beside it as "epa". Re-test wks 10-12.
MATCHUP_K = 1.0
MATCHUP_MODE = "epa"
MATCHUP_EPA_BETA = 0.25
MATCHUP_EPA_K = 100.0
MATCHUP_EPA_PRIOR = 2.0
# RECENT GAMES COUNT MORE (2026-11-03, Joe: "what if we did a more recent EPA
# counts more as the season goes on than the full season EPA, especially for
# defense played against"). This season's games weighted 0.5 ** (weeks back /
# MATCHUP_EPA_HL) in a defense's rating; the shrink toward zero still uses the
# real play count. None = every game equal. TESTED 2026-11-03 vs current
# (EPA half): half-life 3 +.0003/-.0003/-.0003, 5 +.0001/-.0001/-.0002, 8
# .0000/-.0001/-.0001 -- noise (the ratings lean on last season early and are
# shrunk by plays; at half strength they move a player a few tenths). Off.
MATCHUP_EPA_HL = None
# per-position strength override, e.g. {"TE": 0.5} (2026-11-04, Joe: "is there
# something about opposing teams and how well they do against TE"). {} = off.
# ADOPTED 2026-11-04 (Joe) TE 0.75: ALL +.001 / +.001 / -.003 (net -.001,
# even band; TE +.004 / +.006 / -.018). 0.5 even, 1.0 fails, TE 0 +.004.
# A 2026-led signal -- re-test at wks 10-12.
MATCHUP_EPA_BETA_POS = {"TE": 0.75}
# QB DEFENSIVE MATCHUP (2026-11-04 test): the dropback-EPA rating each defense
# already gets (QB_drop) was never applied -- QB passing moved only through his
# receivers' matchups. Which QB stats it moves: ("yds", "td", "int"). () = off.
# ADOPTED 2026-11-04 (Joe) "td", with SACK_OWN_K 100: ALL +.002 / -.001 /
# -.004 (net -.003; QB +.007 / -.001 / -.021). A 2026-led signal like the TE
# matchup -- re-test at wks 10-12. yds+td+int: QB 2026 -.040 but 2024 +.032.
MATCHUP_QB_USE = ("td",)
# IN-SEASON LEAGUE QB EFFICIENCY (test): league yards per attempt / completion
# % blended from last season toward this season's starts so far, K attempts.
LG_QB_EFF_K = None
# TEAM TDs FROM THE OFFENSE TOO (test): the Vegas-implied TDs move W x the gap
# to the team's own TDs per game this season, shrunk by TEAM_TD_OWN_K games.
TEAM_TD_OWN_W = None
TEAM_TD_OWN_K = 4.0
# QB PASSING-TD RATE (test, 2026-11-25, Joe on Cam Ward: "kinda feels like the TDs are being spread around too
# much and maybe not enough of a TD rate for Cam Ward"). The team's passing TDs x (1 + W x (r / league - 1)),
# r = the starter's passing TDs per attempt in his games for this team, shrunk to the league rate by K attempts;
# QB_PTD_HL = half-life in games (recent games count more), None = every game alike. QB_PTD_SHIFT: the extra
# passing TDs come OUT of the team's rushing TDs (total unchanged) instead of being added. Clamp .7-1.4. None = off.
QB_PTD_W = None
QB_PTD_K = 250.0
QB_PTD_HL = None
QB_PTD_SHIFT = None
# OWN SACK RATE (test): dropbacks lost to sacks from the team's starter games,
# shrunk toward the league rate by SACK_OWN_K dropbacks. None = league rate.
# ADOPTED 2026-11-04 (Joe) at 100: ALL .000 / -.001 / -.001, QB better every
# season (-.005 / -.003 / -.004).
SACK_OWN_K = 100.0
# QB CARRY TRIM (2026-11-04, Joe: "very surprised the rushing for QBs can't get
# fixed"). Running QBs (6+ projected carries) got 1-2 fewer than projected --
# 8.5/7.3, 8.0/6.0, 7.3/5.5 -- at a better yards per carry than the league QB
# rate we give them (5.2 vs 4.1, 4.7 vs 4.6, 5.3 vs 4.4): two misses that
# cancel, which is why K_QB_YPC alone kept failing. (keep, above N carries):
# carries above N keep that fraction, the rest are dropped. None = off.
# ADOPTED 2026-11-04 (Joe, with the QB rushing set below -- "we've seen some
# weird cases this year with some of the running QBs playing injured") at
# 0.7 / 6: with QB_YPC_PROVEN 100/5.0, K_QB_YPC 300, QB_YPC_HEALTHY "status"
# and NEW_STARTER_GAMES 1: ALL -.001 / -.001 / +.001, QB -.003 / -.005 / +.006;
# QBs moved toward consensus (0.14 closer) and FTN (0.08) on the changed weeks.
QB_CARRY_TRIM = (0.7, 6.0)
# KNEEL-DOWNS OUT (2026-11-04, Joe: "yes I was going to say take out the kneel
# downs"). The stat line counts a kneel as a QB carry (0.64 a starter game at
# -1.1 yds; Stafford 1.0 kneels vs 0.8 real runs a game) and kneels are pure
# game script (odd-vs-even starts r .15). With this on, the model's inputs drop
# them from QB carries / rushing yards and from team plays and runs
# (data/qb_kneels_<yr>.csv, build_qb_kneels.py), and the starter gets the
# league's kneel yards per team game back. Grading still uses the real line.
# TESTED 2026-11-04: ALL -.002 / .000 / +.004, QB -.021 / -.003 / +.025 -- fails
# (2026 pocket QBs under-projected on passing; kneel yards were covering it).
KNEELS_OUT = None
# FILL-IN BACKS (ADOPTED 2026-12-29, Joe on KC / LAC / NO: "once a starter has been back ... his fill-in's old games count much
# less", "there needs to be a broader test, right?", "we want to turn on whatever gave us this result right?"). SL_RB: a back's
# weeks without a bigger RB teammate who plays this week x (1 - SL_RB x that teammate's role) -- what WR/TE targets already get,
# at half strength. With RETURN_SETTLED below: ALL +.0003/+.0001/-.0024, RB +.0023/-.0005/-.0104. None = off.
SL_RB = 0.5
# FOUR SMALL ONES (ADOPTED TOGETHER 2026-12-29, Joe: "if we add up all of those and they wind up as a net gain for us, don't we
# want to use it?"): LG_CATCH_K here, SAME_LINEUP_XTGT, QB_OWN_PRIOR / _W, EXLIST_ADD. Together ALL -.0016/-.0020/-.0031.
# LG_CATCH_K: each position's league catch rate = last season's + this season's so far (K targets); LG_CATCH_HIST 1: a
# player's past seasons are moved by the same ratio. None = off.
LG_CATCH_K = 1500.0
LG_CATCH_HIST = 1.0
SAME_LINEUP_MIN = 0.20   # a teammate "has a role" at this share or more
# SAME LINEUP FOR TARGETS, ACROSS POSITIONS (2026-11-19, Joe: "it should be utilizing numbers from when the lineups
# match or at least the closest we can get" -- SF wk11: Evans back after wks 7-10, Kittle's 26-32% without him,
# McCaffrey squeezed when SF's raw target shares summed to 122%). (min target role, "bigger" | "all"): a WR/TE/RB's
# TARGET share in a week a pass-catching teammate (any of WR/TE/RB, target role at min+, active this week) missed is
# x (1 - that teammate's role), floor .2. "bigger" = only teammates with a bigger target role than his; "all" = every
# one. Same-position bigger teammates already covered by SAME_LINEUP_POS are skipped. Carries untouched.
# (min, "match", w): instead of shrinking his share in those weeks, they COUNT as w of a game (target share
# only) -- his projection leans on the games where the lineup matched; fewer of them -> more prior. None = off.
SAME_LINEUP_XTGT = (0.12, "match", 0.5)   # 2026-12-29: one of the FOUR SMALL ONES, see LG_CATCH_K (was None)
SAME_LINEUP_XTGT_POS = ("WR", "TE", "RB")   # whose target shares it adjusts (teammates counted: always WR/TE/RB)
# Named test versions, run alongside the current model each week and scored
# against it (--version NAME writes projections_<yr>_wk<NN>_<NAME>.csv).
# Backtest 2026-09-26 (QB RMSE, 2024 / 2025; current 7.261 / 6.881):
#   K=400 half-strength  7.241 / 6.930   hot-QB bias -2.38 -> -1.66 / +0.06 -> +0.54
#   K=400 full           7.255 / 7.007   K=1000 7.237 / 6.964   K=150 7.281 / 7.040
#   CONSERVE 0.5 / 1     QB same, RB worse in 2024 (5.473 -> 5.490 / 5.533)
# The seasons disagree -- 2024 wants it, 2025 does not -- so it runs as a test
# version beside the current model instead of replacing it.
# TGT_CONC 1.03 / 1.05 / 1.1 was worse at every position in both seasons and
# pushed star WRs further ABOVE what they scored: not run as a version.
# "epa" (2026-09-30): defensive EPA matchups, last season's ratings at 2x
# weight seeding this season's, half-strength. 2025 ALL 5.322 -> 5.318, 2026
# wks 2-3 5.179 -> 5.165, better at every position in both; 2024 untestable
# (no 2023 play-by-play). This season's early EPA alone was noise.
VARIANTS = {
    "current": {},
    "noqbtd": {"QB_PASS_TD_K": None},   # the main model without the QB passing-TD rate
    # full-strength EPA matchups (the main model runs them at half since 2026-11-03)
    "epa": {"MATCHUP_K": 1.0, "MATCHUP_MODE": "epa", "MATCHUP_EPA_BETA": 0.5,
            "MATCHUP_EPA_PRIOR": 2.0},
    # WR season-average pull, lineup-matched (2026-11-18, Joe: "only be pulling WR2 toward his avg targets
    # per game for when the WR1 was also healthy"). Backtest: WR 2024 .000 / 2025 +.005 / 2026 -.001 --
    # fails, a 2026-only signal; run live wks 11-13 next to the main model (Joe OK'd the side version).
    "wrpull": {"SEASON_PULL": {"TE": (0.4, 4.0), "WR": (0.15, 4.0)}, "SEASON_PULL_MATCH": 0.20,
               "SEASON_PULL_MATCH_BIGGER": True, "SEASON_PULL_MATCH_IN_ONLY": True,
               "SEASON_PULL_MATCH_FOR": ("WR",)},
}
PROJECT_FUMBLES = True
BACKUP_EFF_MULT = 0.92    # ADOPTED 2026-10-24 (Huntley): ALL +.002/-.002/-.004, QB 2026 -.017; .95 -.003 net, .85 -.003 (see starter_wks)
BACKUP_CATCH_MULT = 1.0
BACKUP_START_FRAC = 0.5
TEAM_RATE_RETURN_W = 0.0   # ADOPTED 2026-10-24 (with EXIT_RETURN_FRAC: ALL 2024 -.004, 2025/26 flat; .5 half the gain) -- weight of games a returning workhorse back missed, in the team pass rate
RB_MIN_BACKUP = 0.20   # see the no-team-plays-one-back guard
RB_LONE_MIN = 0.02     # any other back above 2% of the lead back's share = a backup exists; 0.10-0.25 fired on real 2026 workhorses (Cook, Gibbs, Henry: RB 5.011 -> 5.035)
GS_RUSH = 0.01   # fit: RB 5.819 -> 5.806, QB/WR/TE unchanged; 3%+ worse
# GAME SCRIPT BY TEAM TYPE (2026-10-31, Joe: "a strong passing team is likely
# to get their lead by passing, just early on"). pbp 2021-25, 2,718 team-games,
# dog by 7 -> favored by 7: pass-first teams (66% pass last season) dropbacks
# 40.4 -> 41.5, runs 22.7 -> 24.3; middle (62%) 39.5 -> 39.0, 23.5 -> 26.5;
# run-first (57%) 39.7 -> 37.4, 24.5 -> 27.6. Team type = his projected pass
# rate minus the league's (dev). GS_PASS_ID: dropbacks x (1 + margin x
# (GS_PASS_BASE + GS_PASS_ID x dev)); the table fits .063 / -.0011. GS_RUSH_ID:
# the GS_RUSH run boost x (1 - GS_RUSH_ID x dev) for pass-first teams only
# (run-first and middle teams add runs alike); the table fits ~9. None = off.
# TESTED 2026-10-31 vs current code 5.359/5.268/5.077: pass side +.001/+.001/
# +.001, run side .000/+.001/.000, both +.002/+.002/+.001, half .001/.001/.000,
# x1.5 +.003/+.002/+.001 -- even-to-worse, stronger worse. Half strength moved
# 9 player-weeks by .3+ pts in 3 seasons (5 closer); weeks 16-12 / 8-9 / 3-4
# better-worse. The pattern is real but ~1-2 plays a team: the team's own
# pass rate already carries most of it. Off; TESTED_SETTINGS.md.
GS_PASS_ID = None
GS_PASS_BASE = 0.0
GS_RUSH_ID = None
# Vacated roles (see project_week): 25% of an absent player's share split
# evenly among the teammates at his position. Fit 2026-09-24: ALL 5.370 ->
# 5.357, better at every position; 50%+ hurts TEs (a TE3 is a blocker), and no
# per-position mix beat a flat 25%.
VAC_EQ = 0.25
# Per-position override of VAC_EQ for the ABSENT player's position (2026-11-11, Joe on the Rams wk10:
# "both Rams TE in the top 10 is waaay too high" -- Puka out, his targets went 43% to the TEs). 2023-26,
# 157 team-games a 15%+ WR missed: remaining WRs gained 1.76x their proportional share of his targets,
# TEs 1.06x, RBs 0.56x. {} = VAC_EQ everywhere.
VAC_EQ_POS = {}
# A player on a NEW team: extra multiplier on his target-share prior weight, by position (2026-11-12,
# Joe on Likely: "we should 100% not be looking at his Ravens usage as much"). {} = off.
CHANGED_KT_POS = {}
# OFFSEASON TURNOVER, TEAM BY TEAM (2026-11-18, Joe: "pulling harder and faster into using new usage
# rates for teams that had fairly major personnel changes during the offseason ... team based, not a
# base league average"). Per team, the share of last season's targets (carries) that belonged to players
# no longer on it (departed). A holdover's share-prior weight (kt / kc) is x 1 at TURNOVER_KT[0] departed
# or less, x TURNOVER_KT[2] at TURNOVER_KT[1] or more, linear between -- so on a remade team this
# season's games take over sooner. Study 2022-26 (bare last-season share vs next-week share): best prior
# weight WR 4.5 games at <20% departed, 2 at 20-35%, 2 at 35%+; TE 4.5 / 3 / 2; RB 2 / 3 / 3 (no pattern).
# None = off. TURNOVER_POS = positions it applies to; TURNOVER_CAR = also the carry prior.
TURNOVER_KT = None
TURNOVER_POS = ("WR", "TE")
TURNOVER_CAR = False
# ...or, instead of shrinking the prior, lean on the PRESEASON part of it (it knows the new roster):
# (lo, hi, w) -- a holdover's PRESEASON_W goes to w at hi departed or more, linear from lo. None = off.
TURNOVER_PRE = None
_TURNOVER = {}     # team -> (departed target share, departed carry share), set in main()
# STAR OUT: USE THE GAMES WITHOUT HIM (2026-11-18, Joe: "adjust again when there are major injuries during
# the season"). When a teammate with OUT_STAR_MIN+ of the targets (games he played, 2+) is out this week,
# a pass-catcher's share in the games this season he ALREADY missed (with this week's other big-role
# teammates on the field) is blended in: (m x that share + OUT_LINEUP_K x the model's share) / (m + K),
# m = those games. Study 2021-26, 2,800 teammate-weeks: next-week share error with 1 game without him
# 78.6 -> 75.6 (K 2), 2 games 80.1 -> 73.3, 3+ 87.3 -> 75.8 (vs the best proportional hand-out).
# None = off. OUT_LINEUP_K_CAR: the same for carries (lead back out, OUT_STAR_MIN_CAR of the carries).
OUT_LINEUP_K = None
OUT_STAR_MIN = 0.18
OUT_LINEUP_POS = ("WR", "TE", "RB")
OUT_LINEUP_K_CAR = None
OUT_STAR_MIN_CAR = 0.40
SHARE_PRIOR_FADE = None   # see project_week; None = off
SHARE_PRIOR_FADE_DOWN = None
FADE_GROUPS = None
FADE_DOWN_R, FADE_UP_R = 0.8, 1.25
# Vacated TARGETS to the best target-earners (2026-10-13, Joe: when a stud WR
# is out, the elite target-getter left should absorb the most). This fraction
# of an absent player's target share goes to his remaining teammates by
# route% x targets-per-route (the route model's estimate) ^ VAC_TPRR_EXP --
# volume only, efficiency untouched. Scope "pos" = same position, "team" =
# every pass-catcher. 0 = off. ADOPTED 0.25 / team: ALL 5.395 -> 5.395,
# 5.306 -> 5.305, 5.197 -> 5.193; WR 5.382 -> 5.380, flat, 5.238 -> 5.231.
# Same-position or ^2 helped 2026 more but hurt 2024.
VAC_TPRR = 0.25
# ELITE TARGET-EARNERS, re-judged every week (2026-10-13, Joe: "a way to
# determine who the top guys are weekly ... elite guys who are not hurt, who
# might be just not doing as well"). Rolling targets per route run = this
# season to date + all of last season (ELITE_MIN_ROUTES+), recent route share
# ELITE_MIN_RP+. For WRs at ELITE_TPRR+ the model chased form: projected 0.81
# LOW when slumping (pts/target 20%+ under his last season), 1.00 HIGH when
# hot; the tier below was the reverse (slumps real, +1.16). For the elite,
# last season's efficiency counts ELITE_EFF_PRIOR_W in the rate instead of
# EFF_PRIOR_WEIGHT, so a cold or hot stretch moves them less. None = off.
# ADOPTED .25 / 1.0 as Joe's rule: slump bias -0.81 -> -0.52, hot +1.00 ->
# +0.77, RMSE identical all three seasons (2.0 went further, -0.29 / +0.60,
# but cost a hair: WR 5.383 / 4.988 / 5.239).
ELITE_TPRR = 0.25
ELITE_MIN_ROUTES = 150
ELITE_MIN_RP = 0.6
ELITE_POS = ("WR",)
ELITE_EFF_PRIOR_W = 1.0
# ELITE RULE FADES WITH GAMES (2026-11-11, Joe on Metcalf, 8 games at 5.9 yds/tgt: "he is no longer
# on a cold stretch"). (g0, g1): the elite prior weight fades linearly from ELITE_EFF_PRIOR_W at g0
# games this season to EFF_PRIOR_WEIGHT at g1 -- half a season of form is his level, not a stretch.
# None = off (the elite weight all season).
ELITE_FADE = None
# PRESEASON PROJECTIONS as a starting point (preseason.py, 2026-10-13, Joe:
# "we had consensus projections, ranks, depth chart data available to us just
# like they did"). Each player's preseason projected targets / carries, as a
# share of his team's, blended into his share PRIOR at PRESEASON_W
# (PRESEASON_W_NEW for players with no usage history -- rookies, mostly). The
# prior fades as this season's games pile up, exactly like last season's
# usage. PRESEASON_EFF moves the efficiency shrink target (yds/target, catch
# rate) from the position mean toward his preseason rate. 0 = off.
# ADOPTED 0.5 with POS_KT_MULT 1.5 (the prior lasts 1.5x as long): ALL
# 5.395 -> 5.387, 5.305 -> 5.296, 5.193 -> 5.177; WR 5.380 -> 5.371, 4.987 ->
# 4.984, 5.231 -> 5.210; RB and TE better every season too, QB unchanged.
# Rookies at 0.75-1.0 helped 2026, hurt 2024-25. Efficiency at 0.5: ~nothing.
PRESEASON_W = 0.5
# MISSED THE START OF THE SEASON (2026-10-29, Joe on Jacobs wk8: "why were our
# projections so much lower than everybody else's"). Preseason projections
# are SEASON totals, so a player known to miss the first weeks reads as a
# smaller role: Jacobs 118 carries (Lloyd 189) -> his prior 47% of GB's
# carries against his real 67% in 2025. "scale": his preseason line is per
# game he was expected to play (x 17 / (17 - games missed at the start), at
# most PRESEASON_ABSENT_MAX). None = off.
# ADOPTED "scale" 2026-10-29: ALL +.002/-.001/-.002 (2026 better at every
# position: QB -.001 RB -.003 WR -.001 TE -.003). "skip" (no preseason blend
# for him) +.007/+.015/+.006 -- removed, TESTED_SETTINGS.md.
# The live run's second prior pass had ignored it until start_absences().
PRESEASON_ABSENT = "scale"
PRESEASON_ABSENT_MAX = 2.0
VAC_PRIOR_W = 0.5           # vacated offseason roles (apply_vacated). ADOPTED 2026-10-24: ALL +.001/0/-.001 (tie -> 2026; RB 2026 5.014 -> 5.010); 1.0 net worse
PRESEASON_EFF = 0.25  # ADOPTED 2026-10-22 re-test under Joe's rule (6 together: ALL -.002/-.008/-.001)
_PRESEASON_RATES = {}
_PRE_PART = {}      # pid -> (w, stretch, tgt share, carry share), set by apply_preseason
# DEPTH-CHART DEMOTION (2026-10-13). nflverse's daily ESPN depth charts: a
# back listed as a BACKUP in the last snapshot before the week, who was the
# STARTER for most of his last 3 games, kept being projected his old workload
# -- 2024-26: 8.0 carries projected, 6.5 actual, 2.1 pts too high (n=50).
# His usage is scaled by DEPTH_DEMOTE[pos] (rest to teammates, like LIMITED).
# Promotions, and every WR/TE move, were already priced in (route data sees a
# role change as fast as the chart does). {} = off. TESTED RB 0.8/0.65/0.5:
# 2025 better (RB 5.698 -> 5.682 at .65), 2024 worse (5.408 -> 5.413), 2026
# flat -- and the promoted back, who inherits the work, went from 0.9 to 1.3
# pts too high: the lost carries do not go cleanly to the new starter. Off.
DEPTH_DEMOTE = {"RB": 0.8}  # ADOPTED 2026-10-22 re-test under Joe's rule (6 together: ALL -.002/-.008/-.001)
_DEPTH_FLAG = {}
# SUSTAINED ROLE CHANGE (2026-10-15, Joe on Mike Evans: "utilize the fact that
# over the last three full games he has had that kind of volume"). When each
# of a player's last ROLE_N games had a target share at least ROLE_MARGIN
# (relative) above the projected share -- or each was that far below -- the
# share moves ROLE_W of the way to his average over those games. None = off.
# ADOPTED .3 for WRs as Joe's rule: ALL identical all 3 seasons, WR 5.357 ->
# 5.358 / 4.975 / 5.182 -> 5.179. For RB/TE it hurt 2024-25 (streaky usage
# that fades) -- WR only. .5/.7 hurt more.
ROLE_W = 0.3
ROLE_N = 3
ROLE_MARGIN = 0.20
ROLE_POS = ("WR",)
# RETURNING PLAYERS (2026-10-22, Joe on Josh Jacobs, back from the exempt
# list wk7 with no 2026 games: "we should not have to boost Jacobs that high
# ... rely more on historical data for them"). A player active this week with
# NO games this season and a prior role (RETURN_MIN_SHARE of carries for an
# RB, targets otherwise) gets his history -- and every same-position
# teammate's games this season, all played without him, are deflated by
# RETURN_DEFLATE x his prior share, exactly as SAME_LINEUP_MODE "deflate"
# does for WR/TE. Without it Lloyd / Kaleb Johnson / Strong kept their
# Jacobs-less shares and Jacobs (68% of GB RB carries in 2025) got 47%.
# Covers RBs too, which the general deflate does not. None = off.
# ADOPTED 1.0, RBs only: ALL 5.379/5.290/5.106 -> 5.378/5.290/5.106, RB 5.413 ->
# 5.409 (2024: McCaffrey wk10 back 9.9 -> 15.2 carries, got 13), 2025-26
# flat. WR/TE returners came back BELOW their history (A.J. Brown, Godwin,
# Hollywood Brown, Deebo: snaps limited, rust) -- WR 2026 5.082 -> 5.085: off.
RETURN_DEFLATE = 1.0
RETURN_MIN_SHARE = 0.20
RETURN_MIN_TEAM_GAMES = 2
RETURN_POS = ("RB",)
# RETURN_SETTLED (ADOPTED 2026-12-29 with SL_RB): (games g, strength s, week weight w): the returner has played g+ games since
# his latest absence with at least RETURN_SETTLED_LEAD of the backs' carries -> teammates' weeks inside his absences are cut at
# strength >= s and count as w of a game. None = off.
RETURN_SETTLED = (2.0, 1.0, 0.25)
RETURN_SETTLED_LEAD = 0.75
_FILL_W = {}
# MID-SEASON RETURNS (2026-10-22, Joe: "is this going to be applied everywhere?
# For when long term absences happen"). A back who played, then missed
# RETURN_MIN_MISSED+ straight games: teammates' weeks INSIDE the absence are
# deflated at RETURN_MID_DEFLATE strength. Full strength was WORSE (RB
# 5.407 -> 5.432 / 5.698 -> 5.708): returners ended +1.7 pts high, since
# their own pre-injury games already rate them right and fill-ins keep
# part of the job (Hunt 2024, Vidal 2025, Tracy 2024). ADOPTED .25 after
# 2 games: RB 5.407 -> 5.404, 5.698 -> 5.697, 5.023 -> 5.022.
RETURN_MID_DEFLATE = 0.25
# ONE MISSED GAME COUNTS TOO (2026-10-29, Joe: "reduce the other RB on the team
# usage too, not carry it over from the weeks the starter wasn't there"):
# RETURN_MIN_MISSED 2 -> 1, ALL -.001/.000/.000 (RB -.002/.000/-.002). Tested
# the same night, not adopted: stronger mid strength .5 / .75 (net +.001 /
# +.002), workhorse strength .8 (even) / 1.0 (+.001).
RETURN_MIN_MISSED = 1
# ESTABLISHED WORKHORSES (2026-10-22, Joe: "if somebody like CMC or Jonathan
# Taylor were to return midseason, they would likely have taken their full
# share of work again"). 2023-26, 11 returns at 65%+ of carries: 76% before
# -> 64% after, fill-ins 64% during -> 27% after (Taylor 89 -> 91, Saquon
# 87 -> 85, Conner 68 -> 69, Mixon 63 -> 77). The exceptions were lesser backs
# (Singletary, Zamir White, Pierce). A returner at RETURN_STAR_SHARE+ this
# season AND RETURN_STAR_PRIOR+ last season gets RETURN_STAR_DEFLATE. The
# prior check keeps out fill-ins inflated by a star's absence (Jordan Mason
# 2024 cutting into McCaffrey). Full strength was worse (returners score
# less per touch at first). ADOPTED .6/.5/.6: RB 5.404 -> 5.401, 5.697 ->
# 5.696, 2026 flat. RAISED to 65% both seasons (2026-10-30, Joe: "60-40 split
# is not really that big of a difference ... the primary back and starter, but
# not a workhorse"): ALL .000/-.001/.000 (RB -.001/-.001/.000). 65% this
# season only or last season only: -.001; 70%: +.001, 70/70: +.003 (and 70
# would leave out Jacobs, 67% in 2025).
RETURN_STAR_SHARE = 0.65
RETURN_STAR_DEFLATE = 0.6
RETURN_STAR_PRIOR = 0.65
RETURN_ROUTES = True   # their route participation too: ALL 2024 5.378 -> 5.377 (RB 5.409 -> 5.407), 2025-26 flat
# PROVEN WORKHORSE BACK, BACKUP DIDN'T TAKE THE JOB (2026-10-30, Joe: Jacobs 21
# carries wk8, Lloyd 3, Strong 1 -- "he is one of the true workhorse backs").
# 2021-26 lead-back returns (52): proven (65%+ of RB carries last season) and
# the top fill-in did NOT outscore him -> 7 of 9 got the role back; the fill-in
# outscored him (Tracy over Singletary, Hunt over Pacheco) -> 4 of 12. A back
# with WH_PRIOR+ of his team's RB carries last season (RB vs RB only, WH_MIN_G+
# games), and WH_SHARE+ this season before the absence when he played 2+ games
# first, who missed WH_MIN_MISSED+ straight team games -- at the START of the
# season too -- and whose top fill-in scored no more than WH_MARGIN half-PPR
# pts/g above him: his teammates' games inside the absence are deflated at
# WH_RETURN strength x his last-season carry share. WH_SELF_K: his own prior
# is at least his last-season share and counts as that many games (his eased
# first game back weighs less). None = off.
# ADOPTED 1.0 / max 6 missed / self k 2: ALL -.002/.000/.000 (RB -.009/.000/
# -.001). Uncapped +.002 (RB 2024 +.005): it fired on 5 backs in 2024-26 --
# Mixon and Taylor 2024 and Jacobs wk7 2026 helped; Pacheco 2024 (broken leg,
# 9 missed) and McCaffrey 2024 (Achilles, 8) came back light. The 2021-26
# study agrees (every 7+ game absence came back lighter: Pacheco, Irving,
# Hampton); Jacobs missed 6, not hurt. The cap was chosen AFTER seeing those
# two -- only 3 backs carry the gain. Strength .8 uncapped +.001; self k 2
# alone (uncapped) +.002.
WH_RETURN = 1.0
WH_PRIOR = 0.65
WH_SHARE = 0.65
WH_MIN_G = 6
WH_MIN_MISSED = 2
WH_MAX_MISSED = 6   # latest absence longer than this -> not a workhorse return
WH_MARGIN = 1.0
WH_SELF_K = 2
# WH_SKIP_EXITS (test, 2026-12-14, Jacobs wk14): a game he LEFT hurt is left out of the workhorse checks (his share
# and pts/g before the absence). His wk9 exit (4 carries) put him at 51% of GB's RB carries before the absence ->
# no workhorse return; without it 71%. False = off.
WH_SKIP_EXITS = False
# WH_HEALTHY (test, 2026-12-14, Joe: Barkley "is playing through injury and keeps leaving games early"): the
# workhorse checks read only his HEALTHY games before the absence -- no game he left hurt, none he was listed for
# going in (Questionable / Doubtful / limited or no practice; rest days fine). False = off.
WH_HEALTHY = False
# WH_FILL_MODE (test, 2026-12-14, Joe: "just looking at raw points might not be a great check ... if he got 3
# goalline carries and scored (Chris Rodriguez), I would not expect that to be a reason Tuten loses his role"):
# how "his fill-in outplayed him" is judged, in the workhorse return AND the non-workhorse return cut.
#   None     half-PPR pts/g, fill-in > starter + WH_MARGIN (current)
#   "yards"  yards from scrimmage/g, fill-in > starter + WH_YDS_MARGIN -- TDs left out
#   "ypc"    "yards" AND the fill-in's yards per carry at least the starter's
#   "usage"  "ypc" AND the fill-in's carries + targets/g at least WH_USE_FRAC of the starter's
WH_FILL_MODE = None
WH_YDS_MARGIN = 10.0
WH_USE_FRAC = 0.8
_WH_WEEK = {}      # pid -> {week: (team, carries, half-PPR pts)} this season, set in main()
_WH_TEAM_RB = {}   # (team, week) -> RB carries this season
_WH_YDS = {}       # pid -> {week: (carries, targets, rush yds, rec yds)} this season (WH_FILL_MODE)
_WH_PREGAME = set()  # (pid, week) listed going in (WH_HEALTHY)
_WH_PREV = {}      # pid -> (RB-carry share, half-PPR pts/g, games, skill carry share) last season
_QB_LISTED = {}    # (QB pid, week) -> game status ("" = practice listing only), QB_YPC_HEALTHY
_QB_RYD = {}       # QB -> {week: [carries, rushing yards]}, week 0 = weighted history (K_QB_YPC)
_KNEEL_YDS_G = 0.0  # KNEELS_OUT: league kneel yards per team game (last season), back to the QBs
_QB_YPC_CALL = {}  # pid -> yards per carry, a QB's "ypc 6.5" call on the review sheet
_QB_RUSH = {}      # pid -> rushing attempts, a QB's "rush 6.5" call on the review sheet
_TGT_CALL = {}     # pid -> targets, an RB / WR / TE's "Set targets" cell on the review sheet (2026-12-14)
_TD_CALL = {}      # pid -> total TDs (rush + rec), an RB / WR / TE's "Set TDs" cell (2026-12-14)
_QB_YCMP = {}      # pid -> passing yards a completion, his "QB yds/comp" cell (2026-12-31)
_QB_CPCT, _QB_INTS = {}, {}   # pid -> completion rate / interceptions, his "QB comp %" / "QB INTs" cells (2026-12-25)
_QB_PPCT = {}      # pid -> passing yards + TDs multiplier, a QB's "QB passing %" cell (2026-12-02)
_QB_PTD = {}       # pid -> passing TDs, a QB's "QB pass TDs" cell on the review sheet (2026-11-25)
_WH_FORCE = {}     # pid -> "FULL" (force the workhorse return) / "SPLIT" (no workhorse return), review sheet
# NON-WORKHORSE RETURNS (2026-10-30, Joe: "now what about the non-workhorse
# backs?"). Current model 2024-26: a lead back (45%+) whose fill-in OUTSCORED
# him by WH_MARGIN+ came back to 6.7 carries in game 1 against 8.0 projected
# (fill-in 10.9 vs 10.2); one whose fill-in did not was 13.6 vs 12.1 by game
# 2. RETURN_OUT_DEFLATE: teammates' absence games are deflated at this
# strength (instead of RETURN_MID / STAR / zero-games) when his fill-in
# outscored him. None = off.
# ADOPTED OUT .1, unproven backs only (under WH_PRIOR last season): ALL
# .000/-.001/-.001 (RB .000/-.002/-.003); at 0 -.001/-.001/.000 (tie, 2026
# decides). For every returner, 0 / .1: +.001 / even -- RB 2024 +.007 / +.006,
# all Seattle: Charbonnet outscored Walker (72% the year before) in the 2
# games he missed, kept 10.5 projected carries, got 2. (A stronger cut when the
# fill-in did NOT outscore him, .5: even -- removed, TESTED_SETTINGS.md.)
RETURN_OUT_DEFLATE = 0.1
RETURN_OUT_UNPROVEN = True   # ...only for backs under WH_PRIOR last season (not Walker 2024)
# TRADED MIDSEASON (Joe, MHJ ARI -> HOU wk6 2026): usage x TRADE_MULT[0] in
# his first game with the new team, x TRADE_MULT[1] in the second. None = off.
# ADOPTED (.5, .75): 2024 5.380 -> 5.379, 2025 5.293 -> 5.291 (19 / 25 midseason
# moves); WR + TE better. (.4,.65) about the same, (.75,.9) about half the gain.
TRADE_MULT = (0.5, 0.75)
_PREV_TEAM = {}   # pid -> his team in his last game LAST season
NEW_TEAM_MULT = 0.5   # ADOPTED 2026-10-24 (last season's team != this one): ALL 2025 -.001, 2026 -.004 (see NEW TEAM, NO GAMES YET in pass 1)
# TEAM-SPECIFIC "WITHOUT HIM" HISTORY (2026-10-16, Joe: "we need to be looking
# at history for each team when there are injured players and how the offense
# runs, divvies up targets, etc. not put a blanket across the whole league").
# When a player with a real role (WOWY_MIN_CAR carry share in his last 2
# games) is OUT this week, the team's own games
# this season WITHOUT him set (a) its pass rate and QB run share, blended
# n:WOWY_K_TEAM, and (b) each remaining player's target / carry share,
# blended n:WOWY_K_SHARE (n = games without him). The league-wide vacated-
# role split (VAC_*) is scaled down by the same weight. None = off.
# Buffalo wk6 2026 without DJ Moore (wk5): 35% passing, Allen 10 runs, Cook
# 25 carries, Shakir 17% / Coleman 11% of targets.
# ADOPTED team part, K 4: ALL 5.379/5.292/5.148 -> 5.380/5.291/5.143, QB
# 7.227/6.924/6.689 -> 7.232/6.914/6.661. The SHARE part lost at every K
# (2-16; K 2: 2024 5.379 -> 5.400): one or two games of target split without a
# player is mostly noise -- left off.
# STUD BACKS ONLY (2026-10-28). The switch-off test said drop the rule (net
# -.005); Joe: "I wonder if its better for when a stud RB is missing, as in
# they pass more?" It is: only when a back with 50%+ of the carries is out,
# ALL -.001/-.001/-.005 (net -.007, 2026 wks 2-7) -- better than off. A missing
# receiver (15%+ of targets, the old trigger) does not change the pass rate.
WOWY_K_TEAM = 4
WOWY_MIN_CAR = 0.50
_TEAM_WEEK = {}
_LAST_TEAM = {}   # team_proj of the last project_week call
_DEBUG_PIDS = set(filter(None, os.environ.get("PROJ_DEBUG", "").split(",")))   # player ids to trace
_DEBUG_TEAMS = set(filter(None, os.environ.get("PROJ_TEAM", "").upper().split(",")))   # teams to trace (volume)
# TEAM RUN GAME (2026-10-22, Joe: "the Texans run game is kinda bad"; GB's
# all season). An RB's yards per carry was shrunk toward the LEAGUE RB mean;
# with TEAM_YPC_W the mean he is shrunk toward is moved toward his TEAM's
# non-QB yards per carry this season (itself shrunk to the league by
# TEAM_YPC_K carries). A back with a big sample barely moves; a new or
# part-time back on a bad rushing team stops getting league-average yards.
# TESTED 2026-10-22 (.5 / 1.0, K 75-150): 2026 RB better (5.022 -> 5.010-5.017)
# but 2024 and 2025 worse (5.401 -> 5.404, 5.696 -> 5.705) -- a team's
# rushing efficiency is mostly its backs, already in their own rates. Live
# wk7 moved nobody more than 0.2. Off.
TEAM_YPC_W = 0.5   # ADOPTED 2026-10-22 at .5 with LG_VOL_K: net even, 2026 RB 5.022 -> 5.016 (tie -> 2026)
TEAM_YPC_K = 150.0
_TEAM_RUSH = {}    # (team, week) -> (non-QB rush yds, non-QB carries, pass TDs, rush TDs)
# PLAYED HURT (2026-10-15, Joe: don't penalize them for missing time). A game
# where he was on that week's injury report AND played under INJ_SNAP_FRAC of
# his usual snap share is skipped when the route model reads his route
# participation -- Mike Evans wk2-5 2026 (54/33/59/63% snaps, questionable /
# limited) read as a part-timer: 11.5 pts, 13.3 without the route model.
# None = off. TESTED .75/.85/.95: mixed (2025 worse) -- and the premise was
# wrong for Evans: his route% was a normal 72-77%; the route model was
# DILUTING his recent targets-per-route surge (.32/.35 vs .26 in 2025).
INJ_SNAP_FRAC = 0.6  # ADOPTED 2026-10-22 re-test under Joe's rule (6 together: ALL -.002/-.008/-.001)
_INJ_LIMITED = set()
# TOP-RECEIVER SEASON CALIBRATION (2026-10-13). How teams' top receivers
# convert targets swings by SEASON, not by player: our team-WR1s ran +0.07
# (2024), -0.93 (2025, everyone's WR1 converted worse) and +0.99 (2026) pts a
# game vs projection -- so no fixed elite boost works. Instead: this season's
# WR1s (each team-game's most-targeted WR, weeks before this one) vs last
# season's, per stat (yds/target, catch rate, TDs/target); the ratio, shrunk
# toward 1 by TIER_CAL_K targets, scales this week's projected team-WR1.
# None = off. ADOPTED 100 (better every season at every K, 4000 down to 25):
# ALL 5.382 -> 5.381, 5.294 -> 5.290, 5.178 -> 5.168; WR 5.361 -> 5.358,
# 4.981 -> 4.971, 5.209 -> 5.189. TDs included (without: a bit less gain).
TIER_CAL_K = 100
TIER_CAL_TD = True
# TIER_TD_KEEP_TE (test, 2026-12-13): the WR1's TD boost renormalises inside the team's pass-TD pool, so it took
# TDs from the TEs too (TIER_CAL_TD off: TE -.0095/-.0060/-.0058, WR +.0036/+.0044/+.0065). True = the TEs keep
# the share they'd have without the boost; the WR1's change comes out of the other WRs / RBs only. False = off.
# ADOPTED 2026-12-13 (Joe): ALL -.0009/-.0005/-.0002, TE -.0090/-.0059/-.0058, WR +.0004/+.0004/+.0012.
TIER_TD_KEEP_TE = True
# A FILL-IN is not the WR1 (Joe, 2026-10-14: "you can't give Harris Ladd
# McConkey's full efficiency just cause he replaces him"). With True, the team
# gets no calibrated WR1 when an absent WR had the bigger usual share.
# ADOPTED as Joe's rule: 2024-25 identical, 2026 5.168 -> 5.171 (WR 5.189 ->
# 5.193). Wk5 2026: Tre Harris 9.10 -> 8.44 yds/target (13.1 -> 12.3 pts),
# Shakir, Downs, Worthy, Wicks the same way.
TIER_CAL_REAL_WR1 = True
# ...unless the fill-in is an ELITE_TPRR target-earner himself (Davante Adams
# behind Puka, wk2 2026: 35.5). ADOPTED: 2026 5.171 -> 5.167, WR 5.193 ->
# 5.186 -- better than the old blanket boost too (5.168 / 5.189); 2024-25 same.
TIER_CAL_FILLIN_ELITE = True
_TIER_RATIO = {}
# RECEIVERS OUT -> LESS EFFICIENT PASSING (2026-10-13, Joe: LAC wk5 2026 with
# McConkey and Q. Johnston out). 2024-26, team-games missing 35%+ of their
# usual WR targets: pass attempts held (32.0 proj, 32.1 actual) but QB
# passing yards fell 14 short (222 -> 208). Yards per target / per attempt
# are cut by MISS_YPT x the share of team targets the absent WRs had. 0 = off.
# TESTED .15/.3/.5 (with and without the QB): 2024-25 a hair better (ALL
# 5.381 -> 5.378, 5.290 -> 5.289), 2026 worse (5.168 -> 5.169-5.176, QB
# 6.667 -> 6.67-6.71, also via PASS_RECON). Mixed -- off.
MISS_YPT = 0.15  # ADOPTED 2026-10-22 re-test under Joe's rule (6 together: ALL -.002/-.008/-.001)
# WHO COUNTS AS "OUT" (2026-11-05, Joe on Purdy wk9: "He does not play nearly as
# well without Evans, remove Deebo and its even worse"). An absent player only
# counted (VAC_EQ / VAC_TPRR / MISS_YPT) if he played in calendar weeks
# week-1 or week-2 -- so SF wk9 (bye wk8, Evans and Deebo out wk7) had NOBODY
# missing. MISS_TEAM_GAMES N = played in any of his team's last N games (byes
# skipped). None = the calendar weeks.
# ADOPTED 2026-11-05 at 2: ALL -.001 / .000 / -.002 (net -.003), QB +.001 / .000 / -.004,
# RB -.001 / -.001 / -.004, TE -.002 / +.002 / -.002. 3 games fails (2024 +.005).
# Wk9 SF: Evans (out wk7 + 2nd half wk6) now counts -- Kittle 18.02 -> 16.30, CMC 21.88 ->
# 20.89, Purdy 21.55 -> 21.16 (254 -> 244 yds).
MISS_TEAM_GAMES = 2
# BYE WEEKS IN THE INJURY CHECK (2026-11-05, Joe: "i'm concerned that you did not find that
# Evans and Deebo were both out in Week 7 why did that happen?"). A snap collapse counts as
# an injury exit when backed by the report for that week or "the next" -- read as week+1,
# which after a bye is the bye (no report). True = the team's next GAME. None = old.
# ADOPTED 2026-11-05: ALL even every season, WR 2024 -.002 -- a correctness fix.
BYE_AWARE = True
# ...and passing TDs: with receivers out, QBs ran +0.15 / +0.07 / +0.17 TDs a
# game over projection (2024-26, <20% of targets missing; 20%+: +.17/+.05/+.41)
# vs ~0 with everyone in. MISS_TD x the missing share of the team's passing TDs
# go to its rushing TDs (team total unchanged). None = off.
# TESTED 2026-11-05: .5 ALL +.003/+.001/.000 (QB +.020/+.016/-.013) fails; .25 with
# MISS_TEAM_GAMES 2: ALL .000/.000/-.003 but QB +.010/+.007/-.017 -- a 2026-only QB gain,
# re-test wks 10-12.
MISS_TD = None
# TEAM SHEET (2026-10-15, Joe: ATL is run-first whoever plays QB). Live runs
# read data/team_adjust_<yr>_wk<NN>.csv -- team, pass_rate (47 or 0.47),
# plays, qb_rush_share (the QB's share of the team's runs), qb_own (share of the team's passing
# yards / completions built on this week's starter's own efficiency; model 25%), note -- and a
# filled cell REPLACES the model's team number before
# wind and game script. The QB, backs and receivers all follow from it.
_TEAM_ADJ = {}
# Dud-week floor, SUPERSTARS ONLY (Joe: one bad week from a Chase should not
# crater him). Applied to everyone with 8+ games it was worse at every level
# (floor 50% -> 5.373, 80% -> 5.401); limited to a 25%+ target share (or 60%+
# carry share) backed by 12+ games it helps slightly: 5.357 -> 5.356, WR
# 5.023 -> 5.017. Downward only -- breakouts are never capped.
DUD_MIN_SHARE, DUD_MIN_SHARE_CAR = 0.25, 0.60
DUD_FLOOR = 0.65
# No-history players OFF the depth chart (2026-09-25): WR/TE start from the
# deepest slot, RBs from an RB3's share, instead of the position mean (an RB2's
# workload, taken only over backs who got carries). Plus fullback games now
# count as games (FB_ZEROS). 2025: ALL 5.341 -> 5.316, the largest single gain
# of the project -- RB 5.791 -> 5.752, WR 5.016 -> 4.989, TE 4.374 -> 4.357.
NO_HISTORY_DEEPEST = True
NO_HISTORY_RB_RANK = 3
# DEEPER SLOT NEVER ABOVE THE ONE AHEAD (2026-10-30, Joe on Adam Randall BAL
# wk8, listed RB4, on reserve all year, projected 4.8 carries): last season's
# RB4 average was 21.7% of the carries (12 backs), above RB3's 16.6% -- last
# season's shares of the backs listed 4th on THIS year's chart, starters
# listed low while hurt (Jacobs 68%, Pacheco, Charbonnet). "car" caps carry
# shares slot by slot, "all" targets too, None = off. First adopted "car" as
# Joe's call, but that test's --set read "car" as a tuple and ran "all"; true
# "car" was 5.363 / 5.272 / 5.086 (even). With INLINE_SLOTS backs and
# receivers no longer use these figures (their in-line ones replace them), so
# this only reaches tight ends: "all" ADOPTED with INLINE_SLOTS below (ALL
# 2024 5.360 -> 5.358, 2025 / 2026 equal; "car" and None identical there).
SLOT_MONOTONIC = "all"
# IN-LINE SLOTS (2026-10-31, Joe: "shouldn't we be looking at who the RB4 was
# for a team that game"; "the per game personnel available is different than
# what season long team stats would show"). The slot figures above are season
# averages keyed to a preseason chart. Instead, from every game last season:
# that week's chart order among the players who DRESSED (a snap on offense or
# special teams), and what the 1st, 2nd, 3rd... in line got in THAT game,
# zeros included -- 2025 RB3 in line 6.5% of the carries, RB4 2.9%, against
# 16.6% for both. A no-history player is then placed by where he stands in
# line THIS week among the teammates projected to play (Adam Randall BAL wk8
# 2026: 4th, behind Henry, Hill and Ali). The positions listed use it; None = off.
# ADOPTED ("RB", "WR") with SLOT_MONOTONIC "all", against the code before
# (2026 wks 2-8, TNF only in wk8): ALL 2024 5.363 -> 5.358, 2025 5.272 ->
# 5.269, 2026 5.086 -> 5.082 -- every season better. RB only 5.359 / 5.271 /
# 5.083; adding TE 5.358 / 5.269 / 5.084 (TE 2026 4.440 -> 4.452, worse).
INLINE_SLOTS = ("RB", "WR")
# ...and his preseason half, which is a season-long figure too (a backup's
# projection counts the weeks a starter is hurt): "nostretch" drops the
# missed-games stretch (PRESEASON_ABSENT) for him, "deep" drops the preseason
# half at 3rd in line or deeper. None = blend as before. TESTED with RB, WR:
# nostretch 5.360 / 5.270 / 5.082 (2025 +.001, even -- Joe's call); deep
# (with RB, TE) 2025 +.002 worse.
INLINE_PRE = None
# TEAM SLOTS (2026-10-31, Joe: "should that be more like team usage from their
# slot, not league-wide slot?"). The in-line figure from this TEAM's own games:
# "cur" this season's games before the week, "prev" last season's, "both" --
# shrunk toward the league-wide figure as INLINE_TEAM_K games. None = off.
# TESTED, not adopted (ALL 2024 / 2025 / 2026 against 5.358 / 5.269 / 5.082):
# cur k8 5.358 / 5.270 / 5.083, cur k4 5.359 / 5.269 / 5.083, prev k8 5.360 /
# 5.271 / 5.080, prev k4 the same, both k8 5.360 / 5.270 / 5.080, both k16
# 5.359 / 5.270 / 5.081 -- last season's team helps 2026 by .002 but costs
# 2024-25 as much or more. A team's own 3rd / 4th in line is a thin sample.
INLINE_TEAM = None
INLINE_TEAM_K = 8.0
# PRESEASON FADE (2026-10-31, Joe: "we have to be careful with using preseason
# projections past the first game if a role has changed"). The preseason part
# of the share prior shrinks as his games this season pile up: weight
# PRESEASON_W x F / (F + games), 0 = gone after his first game. Applies to
# PRESEASON_FADE_WHO "all" or "new" (no-history players). None = off.
# TESTED (vs 5.358 / 5.269 / 5.082): every position, gone after game 1
# 5.368 / 5.272 / 5.084 (WR 2024 +.017), F 3 5.362 / 5.270 / 5.081; no-history
# only F 0 5.362 / 5.269 / 5.086, F 3 5.360 / 5.269 / 5.083 -- receivers keep
# needing it. BACKS ONLY (PRESEASON_FADE_POS RB) is even: F 0 5.358 / 5.270 /
# 5.082, F 1 5.358 / 5.269 / 5.081 (RB 2026 5.118 -> 5.115), F 3 5.358 / 5.269 /
# 5.082 -- Joe's call (found after the all-position run).
PRESEASON_FADE = None
PRESEASON_FADE_WHO = "all"
PRESEASON_FADE_POS = None   # positions it applies to (None = all)
# ROLE CHANGED AGAINST THE PRIOR (2026-10-31, Joe on BTJ, "the clear No. 3 on
# the team", and Parker Washington the No. 1 -- neither what last season or the
# preseason said). When ROLE_SHIFT_N of his last ROLE_SHIFT_L games sit on the
# same side of his PRIOR (last season + preseason) by more than ROLE_SHIFT_M
# of it (and ROLE_SHIFT_ABS share points), the prior counts ROLE_SHIFT x its
# usual games: the season's own games take over. Targets only. None = off.
# TESTED, all worse (vs 5.358 / 5.269 / 5.082): x.33 WR+TE 5.362 / 5.268 /
# 5.089 (WR 2026 +.014), x0 5.365 / 5.268 / 5.098, x.5 5.360 / 5.269 / 5.087,
# WR only 5.361 / 5.270 / 5.088, +RB 5.362 / 5.268 / 5.090, margin .25 5.362 /
# 5.269 / 5.090, .5 5.361 / 5.267 / 5.087, 4 of 4 5.360 / 5.269 / 5.084. BTJ
# helped a little; more receivers who drifted off their usual share drifted
# back (Kalif Raymond, Tre Harris, Pitts) -- as ROLE_W found at .5 / .7.
ROLE_SHIFT = None
ROLE_SHIFT_POS = ("WR", "TE")
ROLE_SHIFT_M, ROLE_SHIFT_ABS = 0.35, 0.04
ROLE_SHIFT_N, ROLE_SHIFT_L = 3, 4
# LAST FULL SEASON'S EFFICIENCY (2026-10-31, Joe on Ekeler: "maybe use his
# efficiency, but not usage rate?"). A player with under 4 games last season
# also takes the efficiency of his most recent season with 4+ (up to 3 back).
# Usage is untouched. False = off.
# TESTED: even -- ALL 5.358 / 5.269 / 5.082 unchanged (RB, WR 2025 -.001, QB
# 2025 +.001); wk8 2026 moves 18 players, Ekeler most (3.30 -> 3.41). Joe's call.
EFF_LAST_FULL = False
FB_ZEROS = True
DUD_REPEAT = 3   # fit: release floor after 3 duds in last 4 (ALL 5.341 -> 5.340, RB 5.801 -> 5.793)
DUD_MIN_GAMES = 12
TEAM_PRIOR_W_RATE = 0.5   # fit: 50% best (WR 5.055 -> 5.051); plays anchor TESTED, hurts QB
PBP_EXIT_MIN_SECS = 900
SKILL_EXIT_FRAC, SKILL_EXIT_MIN_REF = 0.5, 0.5
EXIT_PREGAME_KEEP = True    # ADOPTED 2026-10-27: a light game he was listed for BEFORE kickoff is not an exit (Henderson wk6). ALL -.002/-.001/-.002 (2026 wks 2-7), RB 2026 -.005
EXIT_RETURN_FRAC = 0.25   # ADOPTED 2026-10-24: ALL 2024 -.001, 2025/26 flat (Dowdle wk6 kept) -- first game back from an OUT: exit only under this fraction of usual snaps (None = same rule)
# FULL on the review sheet uses a broader cut than the automatic exit rule:
# Joe is vouching that he is back to 100%, so any game under FULL_FRAC of his
# usual snaps is treated as played hurt (2026-10-15: Mike Evans wk2 54% after
# 75% in wk1 -- he left early -- slipped under the automatic 50% cut).
FULL_FRAC = 0.8
# FULL FOR BACKS WHO SPLIT (2026-10-30, Joe on Jeremiyah Love wk8). A back's snap
# share swings with game script and the rotation, so "under 80% of his best
# game" threw out Love's normal 40-49% games (wks 1, 2, 4, 5) and kept only his
# wk3 (91% of the carries): FULL took him 11.5 -> 15.5 carries. At these
# positions a short game is thrown out only with an injury sign -- listed
# before kickoff, or a flagged exit. Live only (not backtestable). () = off.
FULL_SIGN_ONLY = ()
# Extended to WR/TE 2026-10-08 (Joe: "if we project him as in he needs to be
# full go"). A snap collapse (under half his usual) confirmed by the injury
# report drops that game for every skill position -- it catches exits the
# play-by-play never logs (Jefferson wk3 2026: 12% of snaps, no "was injured"
# line). Measured cost +0.001-0.003 RMSE (TE mostly): kept as his rule, like
# the RB version, since a player projected to play is projected healthy.
SKILL_EXIT_POSITIONS = ("RB", "WR", "TE")
# THIS SEASON COUNTS FASTER (2026-09-30, Joe: "more emphasis on what is
# happening this year"). Last season's efficiency now counts at 50% per target
# and 20% per carry in a player's RATE; the touch count behind the pull to the
# league mean is unchanged (EFF_PRIOR_N off -- scaling it too was worse).
# Henry wk4 2026: 5.20 YPC on 307 carries in 2025, 4.56 on 66 this year ->
# his own rate 5.08 before, about 4.9 now. Backtest ALL / RB:
#   2024 5.435 -> 5.427 / 5.473 -> 5.455   2025 5.320 -> 5.320 / 5.752 -> 5.757
#   2026 wks 2-3 5.191 -> 5.185 / 4.753 -> 4.723
# The one earlier test (all stats x0.5/0.25/0.1, 2025 only) read as flat -- 2025
# is the one season where it is.
EFF_PRIOR_WEIGHT = 0.5
EFF_PRIOR_WEIGHT_RUSH = 0.2
# Last season's efficiency is IGNORED when he played fewer than this many
# games in it (2026-10-15, Joe on Mike Evans: 8 injured 2025 games at 5.94
# yds/target still dragged a 9.59 2026). None = off. ADOPTED 10 as Joe's
# rule ("don't penalize them for missing time"): ALL 5.379/5.291/5.163 ->
# 5.380/5.293/5.162, WR 5.357/4.972/5.187 -> 5.357/4.975/5.182. Wk6: Evans
# 11.5 -> 12.7, Garrett Wilson 12.7 -> 13.5.
EFF_PRIOR_MIN_G = 10
QB1_MIN_WEEK_SHARE = 0.3   # fit: 30% best (QB 6.990 -> 6.986); typical starter takes ~100%
# Player efficiency -- see player_eff_by_week(). Fitted in research/fit_dfs_efficiency.py:
# on in-form skill players position means ran +0.76p LIGHT, and this closes
# it to +0.03p while nudging RMSE 5.427 -> 5.409. The aggregate number hid this
# for a long time, because elite QBs are over-projected by almost exactly as
# much as elite skill players are under-projected, and the two cancelled.
K_EFF_TGT, K_EFF_CAR = 80.0, 120.0
# ROOKIES' OWN EFFICIENCY (2026-11-01, Joe: "shouldn't we be weighting rookies
# early season production more than league average any sooner"). A player with
# no earlier NFL season (no history in player_eff) at ROOKIE_KEFF_POS has the
# shrink weight above x ROOKIE_KEFF_MULT: under 1 trusts his own yards per
# target / catch rate / yards per carry sooner. 2022-25 WRs with 20-60 targets
# in wks 1-8: rookies kept 26% of a yds/target edge and 41% of a catch-rate edge
# into wks 9-18 (veterans 13% / 18%); the model already credits 50% at 40
# targets. None = off. TESTED 2026-11-01 vs 5.3585/5.2685/5.0766 (4 decimals):
# x.25 +.0001/+.0018/-.0010 (rookies 2025 +.011); x.5 -.0003/+.0006/-.0004
# (net -.0001, EVEN -- Joe's call; 2025 worse in 11 of 17 weeks, 2026 better
# 5 of 7); x2 +.0006/-.0001/+.0002; WR only x.5 +.0001/+.0004/-.0003. Re-test
# x.5 at wks 10-12 (2026-only lean). Off; TESTED_SETTINGS.md.
ROOKIE_KEFF_MULT = None
ROOKIE_KEFF_POS = ("WR", "TE", "RB")
QB_RUSH_TD_DECAY = 0.75   # per season back; fit in research/fit_qb_rush_td.py
# SUPERSEDED NOTE (kept for the reasoning): giving each QB his own rushing-TD
# rate off a SINGLE prior season was tested and rejected -- The rate IS
# player-specific (0.125 TD/carry at the top vs 0.000 at the bottom, league
# 0.048) and it closes most of the gap to consensus on Allen and Hurts. But
# against ACTUAL 2025 outcomes it made QB RMSE worse (7.037 -> 7.059) and left
# the elite bias untouched (-0.68 -> -0.69), because we already over-project
# in-form QBs. The consensus is the one running hot here, not us. qb_rush_hist
# and the qb_rush parameter are kept so this is cheap to re-test on more data.
# Downward adjustment took the low group from +0.79 to -0.06 with no RMSE cost.
# Upward is gated on a PROVEN role (QB_RUSH_TD_MIN_SEASONS qualifying seasons)
# and conserves the team's touchdowns -- see the CONSERVE block in project_week.
K_QB_RUSH_TD_DOWN = 40.0
# Shrunk by ATTEMPTS, and this is why the first attempt at it failed: that
# version shrank by GAMES off ONE prior season, which gave even a 500-attempt
# starter almost none of his own number. Validated on four target seasons
# predicting next-week passing yards -- k=100 wins in 2023 (+3.5%), 2024
# (+3.4%) and 2025 (+2.3%), and loses only in 2022, the one year with a single
# season of history behind it. Two seasons is the threshold, as it was for the
# QB rushing-TD work.
K_QB_YPA = 100.0
# QB OWN YARDS PER CARRY (2026-11-03, Joe: "we should not be blending the more
# mobile QBs back toward league average"). Every QB's rushing yards were his
# carries x the league QB rate -- Daniels 4.4 a carry, the same as Goff. With
# K set, his own rate (weighted history + this season) shrunk by K carries
# toward the league rate. None = the league rate for everyone (the old way).
# TESTED 2026-11-03: 100 for every QB -> -.005/+.002/+.002, fails (2026 worse).
# ADOPTED 2026-11-04 (Joe) at 300 for proven runners only (QB_YPC_PROVEN), see
# QB_CARRY_TRIM for the numbers. TESTED_SETTINGS.md
K_QB_YPC = 300.0
# QB PASS-TD RATE, THIS SEASON FIRST (2026-11-03, Joe on Lawrence): the
# weighted past seasons in a QB's own passing-TD rate (QB_PASS_TD_K) count
# this much; 1.0 = as much as their attempts say (the old way), 0 = this
# season only.
# ...and the backs' way of mixing seasons (2026-11-03, Joe: "a mix of that QB's
# past yards-per-carry and then this year's"): past seasons count this much in
# the RATE while the carries behind the shrinkage stay real (backs: last
# season only, at EFF_PRIOR_WEIGHT_RUSH 0.2), from the last QB_YPC_SEASONS
QB_YPC_HIST_W = 1.0
QB_YPC_SEASONS = 4
# PROVEN RUNNERS ONLY (2026-11-04, Joe: "no sense to give Daniels a 4.6 ypc
# when he is averaging over 7"): with QB_YPC_PROVEN = (carries, ypc), K_QB_YPC
# applies only to a QB whose past seasons (QB_YPC_SEASONS, weighted) hold that
# many carries at that rate or better, and only UPWARD; everyone else keeps the
# league rate. None = every QB, both ways. ADOPTED 2026-11-04 at 100 carries
# / 5.0 a carry (see QB_CARRY_TRIM).
QB_YPC_PROVEN = (100.0, 5.0)
# ...and not for a QB on that week's injury report (Lamar 2026: 6.8 projected
# carries vs 3.0 on the ankle; Daniels 2025 on the knee): "any" = listed at
# all, "status" = with a game status (Questionable / Doubtful). None = off.
# ADOPTED 2026-11-04 as "status" (see QB_CARRY_TRIM).
QB_YPC_HEALTHY = "status"
# QB PASSING, THIS SEASON FIRST (2026-11-03, Joe): past seasons count this much
# in his yards per attempt / completion % (and INT rate, with K_QB_INT) while
# the attempts behind the shrinkage stay real -- the receivers' way
# (EFF_PRIOR_WEIGHT 0.5). 1.0 = the old pooled history.
QB_YPA_HIST_W = 1.0   # TESTED 2026-11-03: .5/.2 no gain; TESTED_SETTINGS.md
# QB OWN INTERCEPTION RATE: shrunk by K attempts toward the league rate.
# None = the league rate for everyone (the old way).
K_QB_INT = None   # TESTED 2026-11-03: 300/1000 worse in 2026
# QB CARRIES x this (the rest go to the backs). 1.0 = off.
QB_RUSH_MULT = 1.0   # TESTED 2026-11-03: .9/.8 fail (backs get worse)
# QB STYLE AND TEAM PASS VOLUME (2026-11-03, Joe). Split by the starter's carries
# per pass attempt going in, the most-pocket quarter of team-games threw +1.1 /
# +0.9 / +2.0 more passes than projected (2024-26) and the most-mobile quarter
# -0.6 / -1.7 / -0.6 fewer: the team pass rate does not see who is under
# center. With S set, the pass rate moves S x (this week's starters' average
# carries per attempt - his team's QBs'), plays unchanged; the runs go the
# other way. His carries per attempt: history + this season, shrunk toward the
# starters' average by QB_STYLE_K attempts. None = off.
# ADOPTED 2026-11-03 (Joe) at 0.2, half the run side to the QB: ALL -.001 /
# -.001 / -.003 (net -.005; WR -.002/-.005/-.004, TE 2026 -.009, QB -.008/
# +.006/+.004); weeks better 8-9, 9-8, 5-2. 0.1 -.001 net, 0.3 -.002 (run side
# all to the backs: RB +.005); all to the QB -.004 net but QB +.017.
QB_STYLE_PASS = 0.2
QB_STYLE_K = 300.0
# where the run side of that shift goes: this fraction to the QBs' own carries
# (a scramble), the rest to the team's runs in their usual split. 0 = all usual.
QB_STYLE_QB_RUNS = 0.5
# QB STYLE AND HIS PASSING (2026-11-04, test; Joe: "sure go ahead and test it").
# Projected starters 2024-26 (no injury exits): running QBs' passing came out
# low every season (-0.93 / -0.46 / -0.85 pts) -- too many INTs at the league
# rate (actual about 80% of it) and a few yards short -- while pocket QBs were
# even to high. With S set, his INT rate x (1 - S x rel) and yards per attempt
# x (1 + Y x rel), rel = (his carries per attempt - the starters') / the
# starters', shrunk by QB_STYLE_K; capped at +/-50% (INT) / 20% (ypa).
# QB_STYLE_EFF_ONE_SIDED: only runners move (rel below 0 counts as 0).
# TESTED 2026-11-04, all fail -- 2024 better, 2025-26 worse (QB): INT .3
# -.020/+.008/+.015, .3 one-sided -.017/+.011/+.007, .15 -.011/+.004/+.007,
# .15 one-sided -.009/+.005/+.003; YPA .05 one-sided -.005/+.003/+.002. Runners'
# TOTAL points are only low in 2024 (-1.8); 2025-26 their rushing / injury exits
# offset the passing gap. TESTED_SETTINGS.md
QB_STYLE_INT = None
QB_STYLE_YPA = None
QB_STYLE_EFF_ONE_SIDED = None
# QB FORM (2026-11-04, Joe: Purdy slipping, Daniels / Lawrence low, Darnold
# high). Over 2026 wks 3-8 the QBs playing well were under-projected (Burrow
# -9.5, Maye -6.5, Daniels -4.9, Lawrence -4.1 a game) and the ones playing
# badly over (Jones +5.3, Herbert +4.5): the QB's own season barely enters a
# projection built from the team. With W set, his projection moves W x his
# average miss this season (actual - model, games he started), shrunk by
# QB_FORM_K games. BACKTEST ONLY. TESTED 2026-11-04, every version worse:
# W .25 K4 -.001/.000/+.001 (QB 2026 +.008); W .5 K4 +.001/+.002/+.004;
# W .5 K8 -.001/+.001/+.002; W .75 K4 +.006/+.008/+.009. A QB's miss before
# midseason vs after correlates only +.12 / +.10 / +.08 (2024-26) -- Purdy
# beat us by 4.3 a game in wks 2-5, then missed by 5.9 in wks 6-8. Off.
QB_FORM_W = None
QB_FORM_K = 4.0
# LEAD-BACK CARRY TRIM (2026-11-04, Joe: "all these RB are projected a lot
# higher"). Backs projected 20+ carries got 2-3 fewer (2024 21.3 vs 19.1,
# 2025 21.3 vs 18.5, 2026 22.2 vs 19.5) while backs under 14 got slightly
# more; the 2026 top-8 backs ran 19.7 projected vs 18.0 actual (sites 18.1).
# With K set, a back's carries above CARRY_TRIM_AT keep this fraction of the
# excess; the rest go to his team's other backs in proportion to their
# carries, each at his own yards per carry and TD rate. None = off.
# ADOPTED 2026-11-04 (Joe) at 0.85 above 15, 30% to the other backs:
# ALL +.001 / -.002 / -.002 (net -.003; RB +.004/-.007/-.005). Harder trims
# fail (.5 above 15: +.009/-.002/+.006); all to the backups scores the same
# but puts carries where they didn't go.
CARRY_TRIM_K = 0.85
CARRY_TRIM_AT = 15.0
# where the trimmed carries go (Joe: "should we turn those carries into pass
# attempts?"). In 20+ carry games the lead back's -2.3/-2.8/-2.8 went: other
# backs +0.6/+0.4/+1.1, team runs -2.2/-3.5/-1.7, passes -1.0/+0.3/-0.7 -- the
# team just ran fewer plays. This fraction goes to the other backs, the rest
# is dropped (never passes). CARRY_TRIM_TD: his TDs shrink with his carries
# (True) or stay (False -- top-8 backs' TDs were right: 0.89 vs 0.94).
CARRY_TRIM_BACKUPS = 0.3
CARRY_TRIM_TD = True
# TARGET TRIM, same idea for pass-catchers (2026-11-04 test). WRs projected 9+
# targets: 9.9 vs 9.7 / 9.9 vs 9.3 / 10.3 vs 9.7 (pts 15.2/15.6, 14.9/14.2,
# 16.5/15.4); TEs 5.5-7 targets 6.2/5.9, 6.2/5.4, 6.1/5.8. Per position:
# {pos: (keep fraction, above N targets)}; trimmed targets go to the team's
# other WR/TE/RB in proportion (TGT_TRIM_REST), the rest are dropped. None = off.
# ADOPTED 2026-11-04 (Joe): WRs keep 60% of targets above 9, the rest dropped
# (a WR1's team threw -1.3/-0.7/-1.5 fewer passes, teammates not up): ALL
# +.001 / -.001 / -.006 (net -.006; WR +.003/-.003/-.015). TE trims fail.
TGT_TRIM = {"WR": (0.6, 9.0), "TE": (0.6, 7.0)}   # TE ADOPTED 2026-11-18 (TEs above every site: 9.55 proj / 8.37 actual, tgt 6.11/5.48): TE .6/7 -.0012/+.0004/-.0020 (TE -.007/+.003/-.009, 2026 wks 2-6 .000, 7-10 -.0045); .85/5.5 -.0007/.0000/-.0019 (wks 2-6 +.0003); .75/6.5 -.0010/+.0003/-.0018
TGT_TRIM_REST = 0.0
# PROVEN ALPHAS skip the trim (2026-11-12, Joe: "way lower on top tier WR projections"; Puka projected
# 11.0 vs 14.0 actual, Lamb 9.3 vs 13.0 wks 3-9). (min games, min targets a game THIS season): a WR
# already averaging that many keeps his full projection. None = everyone trimmed.
TGT_TRIM_EXEMPT = None
# OWN-LEVEL TRIM (2026-11-17, Joe: "can we have the trim have exceptions? and adds/removes people as it
# deems necessary"). (min games, mult, floor): with min games (this season + last) the trim line is
# max(floor, mult x his own targets a game) instead of the fixed line -- a WR averaging 10.9 is not trimmed
# at 10.1; with floor under the fixed line a WR projected well above his own level is trimmed even below
# it. Fewer games keep the fixed line. CARRY_TRIM_OWN is the same for RB carries. None = off.
TGT_TRIM_OWN = {"WR": (6.0, 1.0, 5.0), "TE": (6.0, 1.1, 7.0)}   # WR ADOPTED 2026-11-17; TE 2026-11-19 (Joe: "you sure the TE trim needs to happen for player like McBride/Bowers who usually get a ton of targets"): TE line = max(7, 1.1 x his own targets a game), +.0007/-.0008/-.0001 vs the fixed .6>7 trim (a tie; McBride/Bowers closer to actual every season)
CARRY_TRIM_OWN = None
TRIM_OWN_PRIOR_W = 1.0   # weight on last season's games in the own level
# SEASON-AVERAGE PULL (2026-11-18, Joe: "JSN, Golden, etc. all being under projected for targets is a
# huge problem and should not have to be adjusted manually"; earlier: "mix the projection with the yearly
# average for that player once they hit a certain number of targets"). {pos: (a, min games)}: with min
# games this season, his projected receiving line moves a x the way from our projected targets to his own
# targets a game this season (exit games skipped) -- volume and share together, so a team that throws
# more than we project shows up too. Residual study 2024-26 (actual - projected targets vs season avg -
# projected, 4+ games, projected 4+): WR slope +.14 / +.06 / +.14, TE +.30 / +.20 / +.16 -- same sign every
# season. SEASON_PULL_UP: only pull UP (never below the model). None = off.
SEASON_PULL = {"TE": (0.4, 4.0)}   # ADOPTED 2026-11-18 (TE, up only), see TESTED_SETTINGS.md
SEASON_PULL_UP = True
# his games WITHOUT this week's bigger-role teammates are marked down the same-lineup way (lineup_keep)
SEASON_PULL_LINEUP = False
# {pos: targets}: pull only when his season average and our projection are this far apart
SEASON_PULL_MIN_GAP = {}
# {pos: c}: c of a pulled player's extra targets are taken from his teammates (team total kept)
SEASON_PULL_CONSERVE = {}
# LINEUP-MATCHED AVERAGE (2026-11-18, Joe: "We should only be pulling WR2 toward his avg targets per game
# for when the WR1 was also healthy ... TE are mixed into this too cause there are some TE like Bowers,
# McBride who constantly get a lot of targets"). The big target-earners on his team -- SEASON_PULL_MATCH_POS
# players with SEASON_PULL_MATCH+ of the targets in the games they played (2+) -- are each IN or OUT this
# week; only his games where every one of them was in / out the same way count toward his average. A game
# where one of them left early (exit game) is skipped. Fewer matching games than SEASON_PULL's min -> no
# pull. None = every game counts (SEASON_PULL_LINEUP aside).
SEASON_PULL_MATCH = None
SEASON_PULL_MATCH_POS = ("WR", "TE")
SEASON_PULL_MATCH_BIGGER = False   # only teammates with a BIGGER season share than his
SEASON_PULL_MATCH_IN_ONLY = False  # no pull at all in a week one of those teammates is out
SEASON_PULL_MATCH_FOR = ("WR", "TE")   # positions whose average is lineup-matched
# SAME-POSITION STARTER OUT (test, 2026-12-05, Joe on Gavin Bartholomew: "when Hockinson is healthy, he barely
# gets usage"). His season average skips the games where a teammate AT HIS POSITION with a bigger season target
# average was out or left early -- only when that teammate plays this week. (Bartholomew 3.5 a game came from
# wk5, Hockenson 3% snaps, and wk10, Hockenson out.) Narrower than SEASON_PULL_MATCH (WR + TE teammates).
SEASON_PULL_SKIP_BIG_OUT = True   # ADOPTED 2026-12-05: +.0008/-.0001/-.0003 (tie, 2026 better), TE +.0041/-.0016/-.0016; changed player-weeks better every season
QB_PASS_TD_HIST_W = 1.0   # TESTED 2026-11-03: 0.5/0.25/0 all worse in 2026; TESTED_SETTINGS.md
K_RB_RUSH_TD = 150.0   # carries; fit 150-300 flat, 150 best calibrated
# THIS SEASON'S GOAL-LINE ROLE (2026-11-19, Joe on McCaffrey: "why are we not using his TD rate, or at least getting
# him much closer to it?" -- 10 rushing TDs on 115 carries in 2026, 2025 rate ordinary so not "proven").
# (min carries this season, ratio): a back NOT proven on last season with that many carries this season at
# ratio x the position rate or more gets his own rate (this season, shrunk by RB_TD_CUR_K carries). None = off.
RB_TD_CUR = None
RB_TD_CUR_K = 150.0
QB_RUSH_TD_MIN_SEASONS = 2   # qualifying SEASONS, not weeks -- picks out Allen and Hurts
K_TGT = {"same team": 3.0, "changed team": 1.0, "no history": 2.0}
K_CAR = {"same team": 0.5, "changed team": 0.5, "no history": 0.5}


def _k_tgt(group):
    return K_TGT[group]


def _k_car(group):
    return K_CAR[group]
WIND_THRESHOLD, WIND_PASS_PENALTY = 15.0, 0.026   # measured within-team
# How fast the season's own evidence outweighs what came before it. Fitted:
# RMSE 5.408 flat -> 5.390 at a 4-week half-life, and it is an INTERIOR
# optimum -- 2 weeks is worse than 3, 10 worse than 6 -- which says the model
# is now about as responsive as the signal justifies. Most of a mid-season
# "breakout" is noise, so chasing it harder makes projections worse, not better.
HALF_LIFE = 4.0
# HALF_LIFE_LATE (from_week, weeks) (test, 2026-12-13, Joe: "I wonder if accounting for season averages more helps
# later in the season"): from that week on, a longer half-life -- more of the season, less of the last few games.
HALF_LIFE_LATE = None
# TARGET-SHARE HALF-LIFE BY POSITION (re-test 2026-11-05, Joe on Higbee: "Shouldn't the model
# be smart enough to know the role is not consistent"). {pos: weeks} for the target share
# only; None = HALF_LIFE for all. (2026-10-13: longer WR 6-8 flat or worse.)
# TESTED 2026-11-05: TE 2 -> TE +.005 / +.003 / -.001 (ALL net +.001) fails; TE 3 -> TE
# +.001 / +.001 / .000 even. Faster TE recency chases swings that mostly bounce back.
HALF_LIFE_TGT_POS = None


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def recent_mean(series, week, half_life=None, weights=None):
    """Mean of prior weeks, weighting recent ones more.

    The flat average could not see a breakout. A receiver who ran 3 targets a
    game for eight weeks and 9 for the next three averages 4.6, so the model
    kept projecting him at 4.6 while his actual role had doubled -- we tracked
    only 22% of a breakout and 7% of a bust. Weighting by recency lets the
    season's own evidence move the number, which is the only way a bust or a
    breakout ever gets picked up.

    half_life=None restores the old flat mean exactly. `weights` ({week: f})
    counts a game as f of a game, in the mean and in n (EXIT_KEEP_W).
    """
    past = [(w, v) for w, v in series.items() if w < week]
    if not past:
        return 0.0, 0
    if weights:
        gw = [weights.get(w, 1.0) for w, _ in past]
        ex_ = weights.get("_exits")
        if ex_ and EXIT_OLD_W is not None:
            last_ = max(w for w, _ in past)
            gw = [float(EXIT_OLD_W) if (w in ex_ and w != last_) else g for g, (w, _) in zip(gw, past)]
        if half_life is None:
            n_ = sum(gw)
            return (sum(g * v for g, (_, v) in zip(gw, past)) / n_ if n_ else 0.0), n_
        tw = tv = 0.0
        for g, (w, v) in zip(gw, past):
            wt = g * 0.5 ** ((week - w - 1) / half_life)
            tw += wt; tv += v * wt
        return (tv / tw if tw else 0.0), sum(gw)
    if half_life is None:
        return sum(v for _, v in past) / len(past), len(past)
    tw = tv = 0.0
    for w, v in past:
        wt = 0.5 ** ((week - w - 1) / half_life)
        tw += wt; tv += v * wt
    # n stays the GAME COUNT -- how much evidence exists is a separate
    # question from what that evidence currently says.
    return (tv / tw if tw else 0.0), len(past)


def blend(observed, n, prior, k):
    return prior if n + k == 0 else (n * observed + k * prior) / (n + k)


# ---------------------------------------------------------------- loading

def load_team_moves(year, week):
    """Trades the depth chart has not picked up yet, from data/team_moves_<year>.csv
    (player_id, player, from_team, to_team, from_week, note): the moves in
    effect for `week`, the latest per player. Live projections only."""
    path = os.path.join(DATA, f"team_moves_{year}.csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.DictReader(fh)
                if (r.get("player_id") or "").strip() and (r.get("to_team") or "").strip()
                and int(r.get("from_week") or 0) <= week]
    latest = {}
    for r in sorted(rows, key=lambda r: int(r["from_week"])):
        latest[r["player_id"].strip()] = {**r, "player_id": r["player_id"].strip(),
                                          "to_team": r["to_team"].strip().upper()}
    return list(latest.values())


_POOL_ADDS = set()       # players put in the pool by hand this run (pool_add_players)


def pool_add_players(year, week, pos, pos_prev, sheet=True):
    """pid -> (team, position, source) for players Joe put on a team who have no position yet
    (no game this season, on no current depth chart): team-moves rows, and review-sheet rows with
    a team whose call is not OUT. Position from last season, else the nflverse roster, else the
    sheet's pos column; players at no skill position are skipped."""
    want = {mv["player_id"]: (mv["to_team"], "team-moves file")
            for mv in load_team_moves(year, week)}
    path = os.path.join(DATA, f"review_{year}_wk{week:02d}.csv")
    sheet_pos = {}
    if sheet and os.path.exists(path):
        import read_review
        with open(path, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                pid, tm = (r.get("player_id") or "").strip(), (r.get("team") or "").strip().upper()
                raw = (r.get("decision") or "").strip()
                if not pid or not tm or not raw or read_review.parse_decision(raw)[0] <= 0:
                    continue
                want.setdefault(pid, (tm, "review sheet"))
                sheet_pos[pid] = (r.get("pos") or "").strip().upper()
    want = {p: v for p, v in want.items() if p not in pos}
    if not want:
        return {}
    ros = {}
    rpath = os.path.join(DATA, f"roster_{year}.csv")
    if os.path.exists(rpath):
        with open(rpath, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("gsis_id") in want:
                    ros[r["gsis_id"]] = r.get("position", "")
    out = {}
    for pid, (tm, why) in want.items():
        po = next((x for x in (pos_prev.get(pid), ros.get(pid), sheet_pos.get(pid))
                   if x in ALL_POSITIONS), None)
        if po:
            out[pid] = (tm, po, why)
    return out


@_file_cached(lambda year: [os.path.join(DATA, f"stats_player_week_{year}.csv")])
def load_players(year):
    path = os.path.join(DATA, f"stats_player_week_{year}.csv")
    with open(path, newline="", encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r.get("season_type") == "REG"]


def load_teams(year):
    path = os.path.join(DATA, f"team_weekly_{year}.csv")
    with open(path, newline="", encoding="utf-8") as fh:
        return {(r["team"], int(r["week"])): r for r in csv.DictReader(fh)}


def strip_kneels(rows, year):
    """KNEELS_OUT: copies of the stat rows with each QB's kneel-downs taken out
    of his carries and rushing yards -> (rows, {(team, week): [kneels, yds]}).
    Rows without a kneel are the same objects; no file -> rows unchanged."""
    path = os.path.join(DATA, f"qb_kneels_{year}.csv")
    team_k = collections.defaultdict(lambda: [0, 0.0])
    if not os.path.exists(path):
        return rows, team_k
    with open(path, newline="", encoding="utf-8") as fh:
        kn = {(r["player_id"], int(r["week"])): (int(r["kneels"]), float(r["kneel_yds"]))
              for r in csv.DictReader(fh)}
    out = []
    for r in rows:
        k = kn.get((r["player_id"], int(r["week"]))) if r.get("position") == "QB" else None
        if k:
            n_ = min(k[0], num(r["carries"]))
            r = dict(r)
            r["carries"] = str(num(r["carries"]) - n_)
            r["rushing_yards"] = str(num(r["rushing_yards"]) - k[1])
            team_k[(r["team"], int(r["week"]))][0] += n_
            team_k[(r["team"], int(r["week"]))][1] += k[1]
        out.append(r)
    return out, team_k


def strip_team_kneels(teams, team_k):
    """KNEELS_OUT: the same kneels out of the team-week runs, QB runs and plays
    (pass rate and QB rush share recomputed). In place."""
    for key, (n_, y_) in team_k.items():
        r = teams.get(key)
        if not r or not n_:
            continue
        r = dict(r)
        rush = max(int(float(r["rush_att"])) - n_, 0)
        qb = max(int(float(r["qb_rush_att"])) - n_, 0)
        plays = max(int(float(r["plays"])) - n_, 1)
        r.update(rush_att=str(rush), qb_rush_att=str(qb), plays=str(plays),
                 qb_rush_share=str(round(qb / rush, 4) if rush else 0),
                 pass_rate=str(round(int(float(r["dropbacks"])) / plays, 4)),
                 rush_yds=str(int(float(r["rush_yds"]) - y_)))
        teams[key] = r


def load_games(year):
    """(team, week) -> dict with implied points and wind."""
    path = os.path.join(DATA, "games.csv")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached",
                            "nflverse", "games.csv")
    out = {}
    try:
        import weather as _wx                  # forecast / archive weather (weather.py, 2026-11-26)
        wx_ = _wx.load(year)
    except Exception:
        wx_ = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["season"] != str(year) or r.get("game_type") != "REG":
                continue
            tot, spr = num(r["total_line"], None), num(r["spread_line"], None)
            if tot is None or spr is None:
                continue
            wk = int(r["week"])
            wind = num(r["wind"], 0.0) if r["roof"] not in ("dome", "closed") else 0.0
            temp = num(r.get("temp"), None) if r["roof"] not in ("dome", "closed") else None
            # WEATHER BEFORE THE GAME (2026-11-26, Joe on KC@BUF: "I thought we had weather pulling ahead of
            # time"): nflverse fills wind / temp only AFTER a game, so a live run read no weather at all.
            # Missing wind / temp now come from weather.py (forecast live; archive for past games). Rain too.
            w_ = wx_.get((r["home_team"], wk))
            if w_ and r["roof"] not in ("dome", "closed"):
                if not (r.get("wind") or "").strip() and w_.get("wind") not in (None, ""):
                    wind = float(w_["wind"])
                if not (r.get("temp") or "").strip() and w_.get("temp") not in (None, ""):
                    temp = float(w_["temp"])
            rain = float(w_["rain_mm"]) if w_ and w_.get("rain_mm") not in (None, "") and                 r["roof"] not in ("dome", "closed") else 0.0
            if w_ and (w_.get("source") or "").startswith("forecast"):
                wind_e, rain_e, _ = _wx.early_scale(w_)     # days before the game: scaled down (weather.py EARLY_SCALE)
                rain *= RAIN_FCST_MULT if rain_e is None else rain_e   # -> the measured scale the rain rule was fit on
                if rain_e is not None and wind_e is not None and not (r.get("wind") or "").strip() and \
                        r["roof"] not in ("dome", "closed"):
                    wind = wind_e
            if w_ and r["roof"] not in ("dome", "closed"):
                if WX_WIND_SRC and w_.get(f"wind_{WX_WIND_SRC}") not in (None, ""):
                    wind = float(w_[f"wind_{WX_WIND_SRC}"])
                if RAIN_SRC and w_.get(RAIN_SRC) not in (None, ""):
                    rain = float(w_[RAIN_SRC])
            gust = float(w_["gust"]) if w_ and w_.get("gust") not in (None, "") and                 r["roof"] not in ("dome", "closed") else 0.0
            # margin = expected points for minus against (positive = favoured)
            out[(r["home_team"], wk)] = {"implied": tot / 2 + spr / 2, "wind": wind, "rain": rain, "gust": gust,
                                         "temp": temp, "margin": spr, "opp": r["away_team"]}
            out[(r["away_team"], wk)] = {"implied": tot / 2 - spr / 2, "wind": wind, "rain": rain, "gust": gust,
                                         "temp": temp, "margin": -spr, "opp": r["home_team"]}
    return out


WEEK1_THURSDAY = {2024: "2024-09-05", 2025: "2025-09-04", 2026: "2026-09-10"}


@_depth_cached(None)
def chart_positions(year):
    """gsis_id -> position from the newest depth-chart snapshot."""
    path = os.path.join(DATA, f"depth_charts_{year}.csv")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(HERE), "ff_projections", "cached",
                            "nflverse", f"depth_charts_{year}.csv")
    snaps = collections.defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["pos_abb"] in ALL_POSITIONS and r["gsis_id"]:
                snaps[r["dt"]][r["gsis_id"]] = r["pos_abb"]
    return snaps[max(snaps)] if snaps else {}


@_depth_cached(None)
def current_roster(year):
    """Who is on each team RIGHT NOW, from the newest depth-chart snapshot.

    Distinct from load_depth_chart(), which deliberately freezes at preseason
    because it serves as a PRIOR. This one answers "who could play this week",
    so it must be current.
    """
    path = os.path.join(DATA, f"depth_charts_{year}.csv")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(HERE), "ff_projections", "cached",
                            "nflverse", f"depth_charts_{year}.csv")
    snaps = collections.defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["pos_abb"] not in ALL_POSITIONS or not r["gsis_id"]:
                continue
            snaps[r["dt"]][r["gsis_id"]] = r["team"]
    return (snaps[max(snaps)], max(snaps)) if snaps else ({}, None)


_AUDIT = None


def _audit_mod():
    """audit_vs_sources, imported lazily so a missing benchmark never stops a run."""
    global _AUDIT
    if _AUDIT is None:
        sys.path.insert(0, HERE)
        try:
            import audit_vs_sources
            _AUDIT = audit_vs_sources
        except Exception:
            _AUDIT = False
    return _AUDIT or None


def cons_key(player_name):
    a = _audit_mod()
    return a.norm(player_name) if a else ""


def load_consensus_for(year, week):
    """-> ({normalised name: half-PPR points}, label describing the source).

    The benchmark, written alongside our own number so the two can be eyeballed
    side by side. It is NEVER an input -- nothing downstream reads these
    columns, and the projection is identical whether or not they resolve.
    """
    a = _audit_mod()
    if not a:
        return {}, "unavailable"
    directory, label = a.resolve_dir(year, week)
    # Built from the individual sources rather than the pre-averaged consensus
    # file, because that file counts a source's 0-point placeholder as a real
    # projection (see audit_vs_sources.load_source). Same sources, same
    # scoring, just the average of the ones that actually projected him.
    per = {}
    for name in a.SOURCES:
        for k, v in a.load_source(directory, name).items():
            per.setdefault(k, []).append(v[0])
    if not per:
        return {}, "none found"
    # placeholders out, the same rule as the published consensus (ff_weekly_proj/build_consensus.py, 2026-12-09)
    for k, v in per.items():
        if len(v) >= 3:
            xs = sorted(v)
            med = xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2
            if med >= 8.0:
                per[k] = [x for x in v if x >= 0.25 * med]
    return ({k: sum(v) / len(v) for k, v in per.items()},
            f"mean of sources that projected him, {label}")


def week_cutoffs(year):
    """week -> the first gameday of that week, as a date string."""
    path = os.path.join(DATA, "games.csv")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached",
                            "nflverse", "games.csv")
    out = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("season") != str(year) or r.get("game_type") != "REG":
                continue
            day = r.get("gameday")
            if day:
                wk = int(r["week"])
                out[wk] = min(out.get(wk, day), day)
    return out


def qb_ranks_as_of(year, cutoff):
    """gsis_id -> depth rank for QBs, from the last chart before `cutoff`.

    Deliberately NOT load_depth_chart()'s preseason snapshot. That one is a
    PRIOR for players with no usage history and must stay frozen; this one
    answers "who is starting", which changes week to week. Reading the
    preseason chart here put Tua ahead of Penix all season and left Atlanta's
    actual starter projected for 0.2 points.
    """
    chart = load_depth_chart(year, cutoff=cutoff)
    return {p: rk for p, (pos, rk) in chart.items() if pos == "QB"}


def load_team_adjust(year, week):
    """team -> {pass_rate, plays} from data/team_adjust_<yr>_wk<NN>.csv (live only)."""
    path = os.path.join(DATA, f"team_adjust_{year}_wk{week:02d}.csv")
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            tm = (r.get("team") or "").strip().upper()
            a = {}
            pr = (r.get("pass_rate") or "").strip().rstrip("%")
            if pr:
                v = float(pr)
                a["pass_rate"] = v / 100 if v > 1 else v
            pl = (r.get("plays") or "").strip()
            if pl:
                a["plays"] = float(pl)
            qr = (r.get("qb_rush_share") or "").strip().rstrip("%")
            if qr:
                v = float(qr)
                a["qb_rush_share"] = v / 100 if v > 1 else v
            # qb_own: how much of the team's passing yards / completions come from this week's
            # starter's OWN efficiency instead of his receivers' (model default PASS_RECON_W = 25%).
            # 100 = built entirely on the QB (Joe 11/19, MIN: "built for Cousins ... not the other three")
            pt = (r.get("pass_td") or "").strip().rstrip("%")
            if pt:
                v = float(pt)
                a["pass_td"] = v / 100 if v > 1 else v
            qo = (r.get("qb_own") or "").strip().rstrip("%")
            if qo:
                v = float(qo)
                a["qb_own"] = v / 100 if v > 1 else v
            for k_ in ("wind", "rain"):                 # Joe's weather read (Teams tab, 2026-12-08)
                x_ = (r.get(k_) or "").strip()
                if x_:
                    a[k_] = float(x_)
            if tm and a:
                out[tm] = a
    return out


@_depth_cached(None)
def depth_names(year):
    """gsis_id -> name from the depth-chart file (both nflverse schemas)."""
    out = {}
    for path in (os.path.join(DATA, f"depth_charts_{year}.csv"),
                 os.path.join(os.path.dirname(HERE), "ff_projections", "cached",
                              "nflverse", f"depth_charts_{year}.csv")):
        if os.path.exists(path):
            with open(path, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    g = r.get("gsis_id")
                    nm = r.get("player_name") or r.get("full_name")
                    if g and nm:
                        out.setdefault(g, nm)
            break
    return out


def tier_ratios(cur_rows, prev_rows, position="WR"):
    """week -> {ypt, catch, tdpt, n}: this season's team-WR1 rates (weeks before
    it) over last season's."""
    def stats(rows, wk_max=None):
        top = {}
        for r in rows:
            if r["position"] != position:
                continue
            w = int(r["week"])
            if wk_max is not None and w >= wk_max:
                continue
            k = (r["team"], w)
            if k not in top or num(r["targets"]) > num(top[k]["targets"]):
                top[k] = r
        a = collections.Counter()
        for r in top.values():
            a["tgt"] += num(r["targets"]); a["rec"] += num(r["receptions"])
            a["yds"] += num(r["receiving_yards"]); a["td"] += num(r["receiving_tds"])
        return a
    pv = stats(prev_rows)
    if not pv["tgt"]:
        return {}
    out = {}
    for w in range(1, 23):
        cu = stats(cur_rows, w)
        if not cu["tgt"]:
            continue
        out[w] = {"ypt": (cu["yds"] / cu["tgt"]) / (pv["yds"] / pv["tgt"]),
                  "catch": (cu["rec"] / cu["tgt"]) / (pv["rec"] / pv["tgt"]),
                  "tdpt": ((cu["td"] / cu["tgt"]) / (pv["td"] / pv["tgt"])) if pv["td"] else 1.0,
                  "n": cu["tgt"]}
    return out


def injury_limited(year, frac):
    """{(pid, week)}: on that week's injury report and under `frac` of his usual
    snap share (his best earlier game this season, else last season's average)."""
    path = os.path.join(DATA, f"injuries_{year}.csv")
    listed = set()
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("gsis_id") and (r.get("report_status") or r.get("practice_status")):
                    listed.add((r["gsis_id"], int(r["week"])))
    sp, spp = load_snap_pct(year), load_snap_pct(year - 1)
    out = set()
    for pid, wks in sp.items():
        prev = list(spp.get(pid, {}).values())
        for w, v in wks.items():
            if (pid, w) not in listed:
                continue
            before = [wks[x] for x in wks if x < w]
            ref = max(before) if before else (sum(prev) / len(prev) if prev else None)
            if ref and v < frac * ref:
                out.add((pid, w))
    return out


@_depth_cached(None)
def _depth_flag_snaps(year, path):
    """depth_flags' table: {day: {gsis_id: best skill rank that day}} (cached, 2026-12-14)."""
    snaps = collections.defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["pos_abb"] in POSITIONS and r["gsis_id"]:
                d = snaps[r["dt"][:10]]
                d[r["gsis_id"]] = min(d.get(r["gsis_id"], 9), int(r["pos_rank"]))
    return dict(snaps)


@_depth_cached(None)
def _depth_chart_names(year, path):
    """{gsis_id: player_name} from the depth-chart file, first appearance wins (cached, 2026-12-14)."""
    out = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("gsis_id") and r.get("player_name"):
                out.setdefault(r["gsis_id"], r["player_name"])
    return out


def depth_flags(year, cur_rows):
    """(pid, week) -> "demoted" / "promoted", from the last depth-chart snapshot
    before each week's first game vs the snapshots before his last 3 games."""
    import bisect
    path = os.path.join(DATA, f"depth_charts_{year}.csv")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(HERE), "ff_projections", "cached",
                            "nflverse", f"depth_charts_{year}.csv")
    if not os.path.exists(path):
        return {}
    snaps = _depth_flag_snaps(year, path)
    dates = sorted(snaps)
    cut = week_cutoffs(year)

    def at(day):
        i = bisect.bisect_left(dates, day) - 1
        return snaps[dates[i]] if i >= 0 else {}
    played = collections.defaultdict(set)
    for r in cur_rows:
        if num(r["targets"]) > 0 or num(r["carries"]) > 0:
            played[r["player_id"]].add(int(r["week"]))
    chart_at = {w: at(day) for w, day in cut.items()}
    out = {}
    for w in cut:
        now_c = chart_at[w]
        for pid, now in now_c.items():
            prev = [chart_at[x].get(pid) for x in sorted(played[pid]) if x < w and x in chart_at][-3:]
            prev = [p_ for p_ in prev if p_]
            if not prev:
                continue
            was = sum(1 for p_ in prev if p_ == 1) / len(prev)
            if now > 1 and was >= 0.5:
                out[(pid, w)] = "demoted"
            elif now == 1 and was < 0.5:
                out[(pid, w)] = "promoted"
    return out


@_depth_cached(2025)
def load_depth_chart(year=2025, cutoff=None):
    """Last depth-chart snapshot before week 1 -- the prior for no-history players.

    Deliberately a PRESEASON snapshot: it is only ever used as a starting guess
    for players with no usage history, and once a player has games those games
    say more than any chart. Matches how the 17% improvement was measured.
    """
    cutoff = cutoff or WEEK1_THURSDAY.get(year, f"{year}-09-10")
    path = os.path.join(DATA, f"depth_charts_{year}.csv")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(HERE), "ff_projections", "cached",
                            "nflverse", f"depth_charts_{year}.csv")
    best, chart = "", {}
    snaps = collections.defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["pos_abb"] not in ALL_POSITIONS or not r["gsis_id"] or r["dt"] >= cutoff:
                continue
            snaps[r["dt"]][r["gsis_id"]] = (r["pos_abb"], min(int(r["pos_rank"]), 5))
    if snaps:
        best = max(snaps)
        chart = snaps[best]
    return chart


_CHART_SNAPS = {}


@_depth_cached(None)
def _chart_snaps(year):
    """chart_before's table: (sorted snapshot dates, [{gsis_id: (pos, rank)} per date])."""
    path = os.path.join(DATA, f"depth_charts_{year}.csv")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(HERE), "ff_projections", "cached",
                            "nflverse", f"depth_charts_{year}.csv")
    snaps = collections.defaultdict(dict)
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["pos_abb"] in POSITIONS and r["gsis_id"]:
                    snaps[r["dt"]][r["gsis_id"]] = (r["pos_abb"], int(r["pos_rank"]))
    dts = sorted(snaps)
    return (dts, [snaps[d] for d in dts])


def chart_before(year, day):
    """{gsis_id: (pos, rank)} from the last depth-chart snapshot dated before
    `day` (YYYY-MM-DD; "9999" = the newest). Skill positions only."""
    if year not in _CHART_SNAPS:
        _CHART_SNAPS[year] = _chart_snaps(year)
    import bisect
    dts, charts = _CHART_SNAPS[year]
    i = bisect.bisect_left(dts, day)
    return charts[i - 1] if i else {}


def dressed_by_game(year):
    """(team, week) -> {gsis_id: position} for everyone with a snap on offense
    or special teams -- the players who dressed."""
    xwalk = {}
    px = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse", "players.csv")
    if os.path.exists(px):
        with open(px, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("pfr_id") and r.get("gsis_id"):
                    xwalk[r["pfr_id"]] = r["gsis_id"]
    out = collections.defaultdict(dict)
    for path in (os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse",
                              f"snaps_{year}.csv"),
                 os.path.join(os.path.dirname(HERE), "ff_projections", "cached", "nflverse",
                              f"snap_counts_{year}.csv")):
        if not os.path.exists(path):
            continue
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                g = xwalk.get(r.get("pfr_player_id"))
                if g and r.get("game_type") == "REG" and \
                        num(r.get("offense_snaps")) + num(r.get("st_snaps")) > 0:
                    out[(r["team"], int(r["week"]))][g] = r.get("position", "")
        break
    return out


def inline_games(year, rows, positions):
    """INLINE_SLOTS: [(team, week, pos, k, target share, carry share)], the k-th
    player in line (k capped at 5) in every team-game of `year`. In line =
    that week's depth chart order among the players who dressed; dressed
    players the chart did not list go last, by their usage in earlier weeks.
    Shares are of the team's skill targets / carries, as shares_by_week."""
    day = {}
    path = os.path.join(DATA, "games.csv")
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["season"] == str(year) and r.get("game_type") == "REG" and r.get("gameday"):
                for t in (r["home_team"], r["away_team"]):
                    day[(t, int(r["week"]))] = r["gameday"]
    tot = collections.defaultdict(lambda: [0.0, 0.0])
    stat = collections.defaultdict(dict)
    for r in rows:
        if r["position"] not in POSITIONS:
            continue
        k = (r["team"], int(r["week"]))
        t, c = num(r["targets"]), num(r["carries"])
        tot[k][0] += t; tot[k][1] += c
        stat[k][r["player_id"]] = (t, c, r["position"])
    dressed = dressed_by_game(year)
    used = collections.defaultdict(float)          # pid -> share so far (unlisted order)
    out = []
    for (tm, wk) in sorted(tot, key=lambda k: k[1]):
        T = tot[(tm, wk)]
        st = stat[(tm, wk)]
        if (tm, wk) not in day or not (T[0] and T[1]):
            continue
        chart = chart_before(year, day[(tm, wk)])
        who = dict(dressed.get((tm, wk), {}))
        for pid, (_, _, p) in st.items():
            who.setdefault(pid, p)
        for p in positions:
            line = []
            for pid, p_snap in who.items():
                c = chart.get(pid)
                if c and c[0] == p:
                    line.append(((0, c[1], 0.0), pid))
                elif not c and (st.get(pid, (0, 0, p_snap))[2] == p):
                    line.append(((1, 0, -used[pid]), pid))
            for i, (_, pid) in enumerate(sorted(line), 1):
                t, c, _ = st.get(pid, (0.0, 0.0, p))
                out.append((tm, wk, p, min(i, 5), t / T[0], c / T[1]))
        for pid, (t, c, _) in st.items():
            used[pid] += t / T[0] + c / T[1]
    return out


def inline_table(games, positions):
    """INLINE_SLOTS: (pos, k) -> (target share, carry share), the mean over
    every team-game in `games` (inline_games)."""
    acc = collections.defaultdict(list)
    for _, _, p, k, a, b in games:
        acc[(p, k)].append((a, b))
    out = {k: (sum(a for a, _ in v) / len(v), sum(b for _, b in v) / len(v))
           for k, v in acc.items()}
    for p in positions:                   # a slot no game reached: the one above
        for k in range(2, 6):
            if (p, k) not in out and (p, k - 1) in out:
                out[(p, k)] = out[(p, k - 1)]
    return out


_INLINE = None      # {"table", "year", "day": week -> chart day}, set in main()


def inline_priors(priors, week, active, avail, pos, tgt_cur, car_cur):
    """INLINE_SLOTS: each no-history player's share prior from where he stands
    in line this week -- that week's chart order among the teammates at his
    position projected to play (unlisted ones last, by usage so far)."""
    chart = chart_before(_INLINE["year"], _INLINE["day"].get(week, "9999"))
    pre = globals().get("_PRE_PART", {})
    flags = INLINE_PRE or ()
    groups = collections.defaultdict(list)
    for pid, tm in active.items():
        p = pos.get(pid)
        if p not in INLINE_SLOTS or (avail is not None and avail.get(pid, 1.0) <= 0):
            continue
        c = chart.get(pid)
        if c and c[0] == p:
            key = (0, c[1], 0.0)
        else:
            key = (1, 0, -sum(v for w, v in tgt_cur.get(pid, {}).items() if w < week)
                   - sum(v for w, v in car_cur.get(pid, {}).items() if w < week))
        groups[(tm, p)].append((key, pid))
    table = _INLINE["table"]
    out = dict(priors)
    for (tm, p), line in groups.items():
        for i, (_, pid) in enumerate(sorted(line), 1):
            if pid not in priors or priors[pid][0] != "no history" or (p, min(i, 5)) not in table:
                continue
            g, _, _, nt, nc = priors[pid]
            st, sc = table[(p, min(i, 5))]
            if INLINE_TEAM:
                own = [(a, b) for w, a, b in _INLINE["team"].get((tm, p, min(i, 5)), ())
                       if w < week]
                if own:
                    n_, k_ = len(own), INLINE_TEAM_K
                    st = (sum(a for a, _ in own) + k_ * st) / (n_ + k_)
                    sc = (sum(b for _, b in own) + k_ * sc) / (n_ + k_)
            part = pre.get(pid)
            if part and not ("deep" in flags and i >= 3):
                w, f, pt_, pc_ = part
                f = 1.0 if "nostretch" in flags else f
                if pt_ is not None:
                    st = (1 - w) * st + w * f * pt_
                if pc_ is not None:
                    sc = (1 - w) * sc + w * f * pc_
            out[pid] = (g, st, sc, nt, nc)
    return out


# ------------------------------------------------------- derived constants

def role_multipliers(usage, roles, own=None, slot=None):
    """One team's position group. usage: {pid: carries + targets (backs) or
    targets}; roles: {pid: slot} from the sheet (1 = top). Those players take
    their slots, everyone else fills the open slots in the model's order, and
    each player's usage multiplier = that slot's usage / his own. own
    (ROLE_NORMAL): {pid: his normal usage when healthy}; slot (ROLE_SLOT_CREW):
    {slot index: that slot's usual usage with these players}. See role_work."""
    work = role_work(usage, roles, own, slot)
    return {p: 1.0 if w == usage[p] else min(w / max(usage[p], ROLE_MIN_USAGE), ROLE_MAX_MULT)
            for p, w in work.items()}


def even_goals(usage, evens):
    """EVEN (review sheet, 2026-11-03): usage {pid: carries + targets (backs)
    or targets}; evens: the players marked EVEN in one team's position group.
    -> {pid: usage he is given}: their combined usage, shared equally."""
    ps = [p for p in evens if usage.get(p, 0.0) > 0]
    if len(ps) < 2:
        return {}
    each = sum(usage[p] for p in ps) / len(ps)
    return {p: each for p in ps}


def role_work(usage, roles, own=None, slot=None):
    """role_multipliers: {pid: the usage he is given}. A slot that changes
    hands carries slot[i] (ROLE_SLOT_CREW) when given, else the model's usage
    for the player now there. A player moved UP gets his own normal (own) when
    that is more; one moved DOWN gets it instead of the slot's work -- never
    more than he has now or than the player placed above him."""
    placed, order = role_slots(usage, roles)
    work = {}
    for i, p in enumerate(placed):
        j = order.index(p)
        w = slot[i] if slot and i != j and i in slot else usage[order[i]]
        if i < j and p in roles and own and p in own:
            w = max(w, min(own[p], work[placed[i - 1]]) if i else own[p])
        elif i > j:          # moving down never raises him (Johnston under McConkey)
            w = min(own[p] if own and p in own else w, usage[p], work[placed[i - 1]])
        work[p] = w
    return work


def role_slots(usage, roles):
    """role_multipliers: (players in slot order, the model's order)."""
    order = sorted(usage, key=lambda p: -usage[p])
    n = len(order)
    placed = [None] * n
    for p, k in sorted(roles.items(), key=lambda kv: kv[1]):
        if p not in usage:
            continue
        k = min(max(k, 1), n)
        while k <= n and placed[k - 1] is not None:   # two players named for one slot
            k += 1
        if k <= n:
            placed[k - 1] = p
    rest = [p for p in order if p not in placed]
    return [p if p is not None else rest.pop(0) for p in placed], order


def own_normal(games, team, min_games=ROLE_NORMAL_MIN):
    """ROLE_NORMAL: (target share, carry share) in his healthy games, or None
    under min_games of them. games: [(team, weight, target share, carry
    share)]; those with `team` count, or all of them when he has fewer than
    min_games there."""
    mine = [g for g in games if g[0] == team]
    use = mine if sum(g[1] for g in mine) >= min_games else games
    wt = sum(g[1] for g in use)
    if wt < min_games:
        return None
    return sum(g[1] * g[2] for g in use) / wt, sum(g[1] * g[3] for g in use) / wt


def route_vacancy(rp_of, team_of_pid, pos, route_full, week):
    """ROUTE_VAC: raise this week's route % (rp_of, in place) where the
    receivers we project add up to less than the team's usual total."""
    tot = collections.defaultdict(lambda: collections.defaultdict(float))
    for pid, wks in route_full.items():
        po = pos.get(pid)
        if pid == "_lg" or po not in ROUTE_VAC_POS:
            continue
        for w, v in wks.items():
            if 0 < w < week and v.get("team"):
                tot[(v["team"], po)][w] += v["route_pct"]
    groups = collections.defaultdict(list)
    for pid in rp_of:
        if pos.get(pid) in ROUTE_VAC_POS:
            groups[(team_of_pid[pid], pos.get(pid))].append(pid)
    for key, pids in groups.items():
        wk_ = sorted(tot.get(key, {}))[-int(ROUTE_RECENT_N):]
        if not wk_:
            continue
        gap = sum(tot[key][w] for w in wk_) / len(wk_) - sum(rp_of[p] for p in pids)
        if gap <= 0:
            continue
        room = {p: max(ROUTE_VAC_CAP - rp_of[p], 0.0) if rp_of[p] >= ROUTE_VAC_MIN else 0.0
                for p in pids}
        if ROUTE_VAC == "room":
            tr = sum(room.values())
            for p in pids:
                rp_of[p] += room[p] * min(gap, tr) / tr if tr else 0.0
        else:
            for p in sorted(pids, key=lambda p: -rp_of[p]):
                add = min(room[p], gap)
                rp_of[p] += add
                gap -= add
                if gap <= 0:
                    break


def route_lead_weeks(pid, weeks, rp, week):
    """ROUTE_LEAD_TGT: his games whose route % can anchor his current role --
    before `week`, with routes run, and (LEAD_SKIP_EXIT) not left hurt."""
    return [w for w in weeks if w < week and rp.get(w, 0) > 0
            and not (LEAD_SKIP_EXIT and ((pid, w) in _EXITS or (pid, w) in _FULL_LEFT))]


def route_model_weeks(pid, cur):
    """ROUTE_MODEL_W: his games whose route % reads as his role -- not played
    hurt (_INJ_LIMITED) and (RM_SKIP_EXIT) not left hurt; all of them if none."""
    healthy = [w for w in cur if (pid, w) not in _INJ_LIMITED
               and not (RM_SKIP_EXIT and ((pid, w) in _EXITS or (pid, w) in _FULL_LEFT))]
    return healthy or cur


def shares_by_week(rows):
    """player -> {week: (tgt_share, carry_share)} over SKILL-position denominators."""
    tt = collections.defaultdict(lambda: [0.0, 0.0])
    skill = [r for r in rows if r["position"] in POSITIONS]
    for r in skill:
        t = tt[(r["team"], int(r["week"]))]
        t[0] += num(r["targets"]); t[1] += num(r["carries"])
    tgt, car, pos, team = (collections.defaultdict(dict), collections.defaultdict(dict),
                           {}, collections.defaultdict(collections.Counter))
    for r in skill:
        pid, wk = r["player_id"], int(r["week"])
        d = tt[(r["team"], wk)]
        pos[pid] = r["position"]; team[pid][r["team"]] += 1
        if d[0]:
            tgt[pid][wk] = num(r["targets"]) / d[0]
        if d[1]:
            car[pid][wk] = num(r["carries"]) / d[1]
    modal = {p: c.most_common(1)[0][0] for p, c in team.items()}
    return tgt, car, pos, modal


def fill_observed_zeros(tgt, car, pos, year, snaps_by_week=None):
    """A player who was ON THE FIELD but recorded nothing got a genuine ZERO.

    stats_player_week only carries rows for players with a stat line, so a back
    who took 3 snaps and no carries is indistinguishable from one who was not
    there -- and the model then projects him from his prior instead of from the
    zero he actually posted. ARI wk1 2026: Bam Knight 3 snaps, Corey Kiner 8,
    neither with a carry, both still drawing ~7 projected carries.
    """
    if snaps_by_week is None:
        snaps_by_week = load_snaps_by_week(year)
    added = 0
    for wk, players in snaps_by_week.items():
        for pid, (snaps, position) in players.items():
            if snaps <= 0:
                continue
            # A fullback's game is a real game: he is projected off the depth
            # chart (often as a TE), so his empty weeks must count against him.
            # Andrew Beck, NYJ, played wk2 2026 as "FB" with 0 touches and was
            # still projected for 3 targets because FB rows were skipped.
            if position == "FB" and FB_ZEROS:
                if pid not in pos:
                    continue
            elif position not in POSITIONS:
                continue
            pos.setdefault(pid, position)
            if wk not in tgt[pid]:
                tgt[pid][wk] = 0.0; added += 1
            if wk not in car[pid]:
                car[pid][wk] = 0.0
    return added


def load_snaps_by_week(year):
    """week -> {gsis_id: (offense_snaps, position)}."""
    base = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse")
    xwalk = {}
    px = os.path.join(base, "players.csv")
    if os.path.exists(px):
        with open(px, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("pfr_id") and r.get("gsis_id"):
                    xwalk[r["pfr_id"]] = r["gsis_id"]
    path = os.path.join(base, f"snaps_{year}.csv")
    out = collections.defaultdict(dict)
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("game_type") != "REG":
                continue
            g = xwalk.get(r.get("pfr_player_id"))
            if g:
                out[int(r["week"])][g] = (float(r.get("offense_snaps") or 0),
                                          r.get("position", ""))
    return out


@_file_cached(lambda year: [os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse", f)
                            for f in ("players.csv", f"snaps_{year}.csv")])
def load_snap_pct(year):
    """gsis_id -> {week: offensive snap share}."""
    base = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse")
    xwalk = {}
    px = os.path.join(base, "players.csv")
    if os.path.exists(px):
        with open(px, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("pfr_id") and r.get("gsis_id"):
                    xwalk[r["pfr_id"]] = r["gsis_id"]
    out = collections.defaultdict(dict)
    path = os.path.join(base, f"snaps_{year}.csv")
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            g = xwalk.get(r.get("pfr_player_id"))
            if g and r.get("game_type") == "REG":
                out[g][int(r["week"])] = num(r.get("offense_pct"))
    return out


def drop_exit_weeks(tgt, car, pct_cur, pct_prev=None, frac=None, min_ref=None,
                    positions=None, confirmed=None, returning=None, pregame=None,
                    collect=None):
    """Remove games a player LEFT early from his usage history. -> count.
    With `collect` (a set), the exits are added to it instead of removed
    (EXIT_KEEP_W decides what happens to them).

    A regular (min_ref+ of snaps) who suddenly plays under `frac` of his normal
    share almost always got hurt in that game. Saquon Barkley, wk2 2026: 71% of
    snaps in wk1, then 12 snaps (16%) and out -- and his 4 carries were being
    read as a real week, dragging his wk3 number down. Same principle as the
    QB starter rule: a PAST exit discounts PAST usage; nothing predicts a
    future injury. Walk-forward: week w is judged only against weeks before it
    (and last season's average when there are none).
    """
    frac = SKILL_EXIT_FRAC if frac is None else frac
    min_ref = SKILL_EXIT_MIN_REF if min_ref is None else min_ref
    dropped = 0
    for pid, wks in pct_cur.items():
        if positions is not None and positions.get(pid) not in SKILL_EXIT_POSITIONS:
            continue
        prev_avg = None
        if pct_prev and pct_prev.get(pid):
            v = list(pct_prev[pid].values())
            prev_avg = sum(v) / len(v)
        for w in sorted(wks):
            before = [wks[x] for x in wks if x < w]
            ref = max(before) if before else prev_avg
            if ref is None or ref < min_ref:
                continue
            # FIRST GAME BACK (2026-10-24, Joe on Rico Dowdle wk6: 33% of snaps
            # after missing wks 3-5 is a planned ramp, not an exit): a game
            # right after he was ruled out only counts as an exit under
            # EXIT_RETURN_FRAC of his usual snaps
            f_ = EXIT_RETURN_FRAC if (EXIT_RETURN_FRAC is not None and returning
                                      and (pid, w) in returning) else frac
            # LISTED BEFORE THE GAME (EXIT_PREGAME_KEEP, 2026-10-27, Henderson NE
            # wk6: Questionable + limited practice, then 24% of snaps): a light
            # game he was already listed for is a planned reduced role, not an
            # injury exit -- keep it
            if EXIT_PREGAME_KEEP and pregame and (pid, w) in pregame:
                continue
            if wks[w] < f_ * ref:
                # With `confirmed`, a snap collapse only counts as an injury
                # exit when the injury report backs it up -- he is listed that
                # week or the next. Without that check it flagged 1,203 player-
                # weeks in 2025, catching benchings and receiver rotation.
                if confirmed is not None and (pid, w) not in confirmed:
                    continue
                if collect is not None:
                    collect.add((pid, w)); dropped += 1
                    continue
                for d in (tgt, car):
                    if pid in d and w in d[pid]:
                        del d[pid][w]
                dropped += 1
    return dropped


def rb_backup_need(carry_shares):
    """Extra carry share an unnamed backup takes when a team's projected backs
    leave the lead back more than 1 - RB_MIN_BACKUP of the RB carries and no
    other back has RB_LONE_MIN of his share (see NO TEAM PLAYS ONE BACK)."""
    cl = [c for c in carry_shares if c > 0]
    if not RB_MIN_BACKUP or not cl or sum(1 for c in cl if c >= RB_LONE_MIN * max(cl)) >= 2:
        return 0.0
    return max(0.0, max(cl) / (1 - RB_MIN_BACKUP) - sum(cl))


def new_team_no_games(pid, team, played_this_season, team_games):
    """NEW_TEAM_MULT applies: last season's team is not this one, he has not
    played this season, and the team has played 2+ games (Sills TB wk7 yes;
    Jacobs GB wk7 no -- same team, just back from the exempt list)."""
    prev = _PREV_TEAM.get(pid)
    return bool(prev) and prev != team and not played_this_season and team_games >= 2


def prev_team_map(prev_rows):
    """pid -> his team in his last game of the previous season."""
    out = {}
    for r in sorted(prev_rows, key=lambda r: int(r["week"])):
        out[r["player_id"]] = r["team"]
    return out


def listed_pregame(year, rest_ok=False):
    """{(gsis_id, week)}: listed BEFORE that week's game as Questionable /
    Doubtful, or limited / did not practice -- a known limitation going in.
    rest_ok: a practice day off marked "Not injury related" is not a listing
    (Higbee's veteran rest days, 2026)."""
    path = os.path.join(DATA, f"injuries_{year}.csv")
    out = set()
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rest = rest_ok and "not injury related" in " ".join(
                (r.get(k) or "") for k in ("report_primary_injury", "practice_primary_injury")).lower()
            if r.get("gsis_id") and (r.get("report_status") in ("Questionable", "Doubtful")
                                     or ((r.get("practice_status") or "").startswith(("Limited", "Did Not"))
                                         and not rest)):
                out.add((r["gsis_id"], int(r["week"])))
    return out


def first_games_back(year):
    """{(gsis_id, week)}: his first game after missing one or more games while
    on the injury report (any listing) -- a return from injury. Rico Dowdle
    2026: Out wks 3-4, Questionable and inactive wk5, back wk6."""
    path = os.path.join(DATA, f"injuries_{year}.csv")
    if not os.path.exists(path):
        return set()
    listed = collections.defaultdict(set)
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if (r.get("report_status") or r.get("practice_status")) and r.get("gsis_id"):
                listed[r["gsis_id"]].add(int(r["week"]))
    out = set()
    for pid, wks in load_snap_pct(year).items():
        played = sorted(w for w, v in wks.items() if v > 0)
        for a, b in zip(played, played[1:]):
            if any(a < w < b for w in listed.get(pid, ())):
                out.add((pid, b))
    return out


def injury_confirmed(year, sleeper_now=None, last_week=None, last_game_of=None):
    """(gsis_id, week) pairs where a snap collapse in that week is backed by an
    injury listing: the official report for that week or the next (any game
    status or practice status), plus -- for the live week only -- a CURRENT
    Sleeper tag on his most recent game. Saquon Barkley, wk2 2026: 12 snaps
    after 71% in wk1, and Questionable (arm) since."""
    out = set()
    tw_ = collections.defaultdict(list)          # BYE_AWARE: team -> its game weeks
    if BYE_AWARE:
        for (tm_, wk_) in load_games(year):
            tw_[tm_].append(wk_)
    path = os.path.join(DATA, f"injuries_{year}.csv")
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if (r.get("report_status") or r.get("practice_status")) and r.get("gsis_id"):
                    w = int(r["week"])
                    pw = w - 1                   # "the game before this report"
                    if BYE_AWARE:
                        pr_ = [x for x in tw_.get(r.get("team"), ()) if x < w]
                        if pr_:
                            pw = max(pr_)        # ...skipping a bye
                    out.add((r["gsis_id"], w)); out.add((r["gsis_id"], pw))
    if sleeper_now and last_week:
        for pid in sleeper_now:
            out.add((pid, (last_game_of or {}).get(pid, last_week) if BYE_AWARE else last_week))
    return out


def drop_pbp_exits(tgt, car, year, min_secs=None, collect=None):
    """Remove games a player was KNOCKED OUT of (per play-by-play) from his
    usage history. -> count dropped. With `collect`, add them to it instead.

    Uses data/injury_exits_<year>.csv (build_injury_exits.py): the pbp line
    "X was injured during the play" with no later "has returned". A snap-count
    version of this flagged 1,203 player-weeks in 2025 and made WRs worse,
    because receiver snap shares swing with formations; an actual recorded
    injury does not. `min_secs` = only exits with at least that much game
    time left, so a late-game knock that cost him nothing is kept.
    """
    min_secs = PBP_EXIT_MIN_SECS if min_secs is None else min_secs
    path = os.path.join(DATA, f"injury_exits_{year}.csv")
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("exited") != "1" or num(r.get("secs_remaining")) < min_secs:
                continue
            pid, wk = r["player_id"], int(r["week"])
            if collect is not None:
                if wk in tgt.get(pid, {}) or wk in car.get(pid, {}):
                    collect.add((pid, wk)); n += 1
                continue
            hit = False
            for d in (tgt, car):
                if pid in d and wk in d[pid]:
                    del d[pid][wk]; hit = True
            n += hit
    return n


def team_rate_src(teams, year):
    """TEAM_RATE_SRC: each team-game's pass_rate from neutral / pre-garbage plays, level-matched (in place)."""
    if TEAM_RATE_SRC == "neutral":
        path, dbk, plk, mn = os.path.join(DATA, f"neutral_{year}.csv"), "db", "plays", 15
    else:
        path, dbk, plk, mn = os.path.join(DATA, f"team_pregarbage_{year}.csv"), "db_pre", "plays_pre", 15
    if not os.path.exists(path):
        return
    src = {}
    for r in csv.DictReader(open(path, newline="", encoding="utf-8")):
        if num(r[plk]) >= mn:
            src[(r["team"], int(r["week"]))] = num(r[dbk]) / num(r[plk])
    keys = [k for k in teams if k in src]
    if not keys:
        return
    raw_m = sum(float(teams[k]["pass_rate"]) for k in keys) / len(keys)
    src_m = sum(src[k] for k in keys) / len(keys)
    f_ = raw_m / src_m if src_m else 1.0
    for k in keys:
        r = dict(teams[k])
        r["pass_rate"] = str(TEAM_RATE_SRC_W * src[k] * f_ + (1 - TEAM_RATE_SRC_W) * float(r["pass_rate"]))
        teams[k] = r


def apply_garbage(tgt, car, year, pos=None):
    """GARBAGE: shares in flagged blowout games -> shares before garbage time (in place).
    Returns {pid: {week: fraction of the team's plays run before garbage time}}."""
    path = os.path.join(DATA, f"garbage_{year}.csv")
    frac = collections.defaultdict(dict)
    if not os.path.exists(path):
        return frac
    games = collections.defaultdict(dict)
    for r in csv.DictReader(open(path, newline="", encoding="utf-8")):
        games[(r["team"], int(r["week"]))][r["player_id"]] = r
    for (tm, wk), ps in games.items():
        any_ = next(iter(ps.values()))
        tc, tg = num(any_["team_car_pre"]), num(any_["team_tgt_pre"])
        f_ = num(any_["plays_pre"]) / num(any_["plays"]) if num(any_["plays"]) else 1.0
        for pid, r in ps.items():
            if pos is not None and pos.get(pid) not in GARBAGE_POS:
                continue
            if wk in tgt.get(pid, {}) and tg:
                tgt[pid][wk] = num(r["tgt_pre"]) / tg
            if wk in car.get(pid, {}) and tc:
                car[pid][wk] = num(r["car_pre"]) / tc
            if wk in tgt.get(pid, {}) or wk in car.get(pid, {}):
                frac[pid][wk] = f_
    return frac


def full_dropped_weeks(snaps, week):
    """FULL on the review sheet: his games before `week` under FULL_FRAC of
    his best game this season -- the ones he played hurt."""
    sp = {w: v for w, v in snaps.items() if w < week}
    best = max(sp.values(), default=0.0)
    return [w for w in sorted(sp) if sp[w] < FULL_FRAC * best]


def full_plan(pid, snaps, week, exits, pregame, p=None):
    """FULL: his short games (full_dropped_weeks) -> (dropped, left_hurt).
    A short game he was listed for BEFORE kickoff was played hurt: dropped. One
    he left hurt (a flagged exit) is counted as the part he played healthy.
    Any other short game: dropped -- except at a FULL_SIGN_ONLY position, where
    a short game with no injury sign is just his normal role and stays."""
    short = full_dropped_weeks(snaps, week)
    left = [w for w in short if (pid, w) in exits and (pid, w) not in pregame]
    if p in FULL_SIGN_ONLY:
        short = [w for w in short if w in left or (pid, w) in pregame]
    return [w for w in short if w not in left], left


def keep_exit_games(tgt, car, exits, pos):
    """EXIT_KEEP_W: an exit game stays at the share he actually had, counted
    as EXIT_KEEP_W[position] of a game; a position with no weight is dropped.
    -> {pid: {week: weight}} for weights under 1 (recent_mean's `weights`)."""
    out = collections.defaultdict(dict)
    for pid, w in exits:
        wt = (EXIT_KEEP_W or {}).get(pos.get(pid), 0.0)
        if wt <= 0:
            for d in (tgt, car):
                d.get(pid, {}).pop(w, None)
        else:
            if wt < 1:
                out[pid][w] = wt
            if EXIT_OLD_W is not None:          # recent_mean re-weights it once it is not his last game
                out[pid].setdefault("_exits", set()).add(w)
    return dict(out)


# (QB, week) -> the team he played for that week. A starter TRADED in (Cousins LV -> MIN, wk10
# 2026) started his weeks for another team; his new backups must not be judged on those weeks --
# Kyler was MIN's starter then, so he kept 21% of the attempts behind Cousins' START.
_QB_TEAM_WK = {}


def newqb_share(qb, tm, week, teams_cur, qb_patt):
    """NEW_QB_W: this QB's share of team `tm`'s pass attempts before `week` (this season) plus last
    season's at NEW_QB_HIST_W. No earlier attempts at all -> 1.0 (nothing to re-base)."""
    n_ = d_ = 0.0
    for (t, w), r in teams_cur.items():
        if t != tm or w >= week:
            continue
        pa = num(r["pass_att"])
        d_ += pa
        if _QB_TEAM_WK.get((qb, w), tm) == tm:
            n_ += qb_patt.get(qb, {}).get(w, 0.0) * pa
    pt, pq = _NEWQB_PREV.get(tm, (0.0, {}))
    n_ += NEW_QB_HIST_W * pq.get(qb, 0.0)
    d_ += NEW_QB_HIST_W * pt
    return n_ / d_ if d_ else 1.0


def qb_shares_by_week(rows, teams, record_team=False):
    """QB -> {week: (share of team pass attempts, share of team QB carries)}.

    Quarterback usage is close to binary -- a healthy starter takes essentially
    every attempt -- so these shares mostly encode who is starting, and the
    availability layer does the rest when he is not.
    """
    patt, ratt = collections.defaultdict(dict), collections.defaultdict(dict)
    if record_team:
        _QB_TEAM_WK.clear()
    for r in rows:
        if r["position"] != "QB":
            continue
        wk, tm = int(r["week"]), r["team"]
        if record_team:
            _QB_TEAM_WK[(r["player_id"], wk)] = tm
        t = teams.get((tm, wk))
        if not t:
            continue
        tpa, tqr = int(t["pass_att"]), int(t["qb_rush_att"])
        pid = r["player_id"]
        if tpa:
            patt[pid][wk] = num(r["attempts"]) / tpa
        if tqr:
            ratt[pid][wk] = num(r["carries"]) / tqr
    return patt, ratt


def team_games(teams, before=None):
    """team -> games played (before `before`, if given)."""
    out = collections.Counter()
    for (tm, wk) in teams:
        if before is None or wk < before:
            out[tm] += 1
    return out


def qb_efficiency_means(rows):
    """League QB rates from the PRIOR season -- same principle as the skill
    positions: a passer's own efficiency history is not worth modelling."""
    a = collections.Counter()
    s_ = collections.Counter()           # STARTS only (15+ attempts)
    for r in rows:
        if r["position"] != "QB":
            continue
        a["att"] += num(r["attempts"]); a["cmp"] += num(r["completions"])
        a["yds"] += num(r["passing_yards"]); a["int"] += num(r["passing_interceptions"])
        if num(r["attempts"]) >= 15:
            s_["att"] += num(r["attempts"]); s_["int"] += num(r["passing_interceptions"])
            s_["cmp"] += num(r["completions"]); s_["yds"] += num(r["passing_yards"])
        a["car"] += num(r["carries"]); a["ryd"] += num(r["rushing_yards"])
        a["rtd"] += num(r["rushing_tds"]); a["ptd"] += num(r["passing_tds"])
    att = a["att"] or 1
    satt = s_["att"] or 1
    # Interceptions per attempt taken over STARTS: the all-QB rate includes
    # backups' and garbage-time throws, and applied to every starter it put
    # elite QBs at 0.71 INTs a game against 0.57 actual (2024-25).
    int_rate = a["int"] / att
    return {"ypa": a["yds"] / att, "comp_pct": a["cmp"] / att,
            "int_rate": int_rate, "ypc": a["ryd"] / (a["car"] or 1),
            "rush_td_rate": a["rtd"] / (a["car"] or 1),
            "ptd_rate": a["ptd"] / att}


def player_eff_by_week(rows, prior_rows=(), older=()):
    """pid -> {week: Counter of raw efficiency inputs}, week 0 = prior season.

    Efficiency is noise for MOST players, which is why the position mean is
    the anchor. But that average is dominated by hundreds of low-volume
    players; the elite tier converts touches above the mean consistently. So
    a player's own rate is blended toward the position mean with
    weight equal to his ACCUMULATED TOUCHES -- 60 targets says something about
    a receiver's yards per target, 8 does not.
    """
    out = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    # one prior season (older seasons were tested and rejected -- see
    # TESTED_SETTINGS.md, EFF_HIST_SEASONS)
    seasons = [(prior_rows, 1.0, 0)]
    storm_ = _storm_games() if STORM_EFF_W is not None else set()
    for src, wt, back in seasons:
        for r in src:
            if r["position"] not in POSITIONS:
                continue
            c = out[r["player_id"]][0]
            if back == 0:
                c["g"] += 1
            wt_ = wt * (STORM_EFF_W if r["position"] in STORM_POS and
                        (str(r.get("season")), int(r["week"]), r.get("team")) in storm_ else 1.0)
            for key, col in (("tgt", "targets"), ("rec", "receptions"),
                             ("rec_yds", "receiving_yards"), ("car", "carries"),
                             ("rush_yds", "rushing_yards"), ("rec_td", "receiving_tds"),
                             ("rush_td", "rushing_tds")):
                c[key] += num(r[col]) * wt_
    # EFF_LAST_FULL: under 4 games last season -> add his most recent season
    # with 4+ (`older`, newest first). Efficiency only, never usage.
    for src in older:
        seen = collections.defaultdict(collections.Counter)
        for r in src:
            if r["position"] not in POSITIONS:
                continue
            c = seen[r["player_id"]]
            c["g"] += 1
            for key, col in (("tgt", "targets"), ("rec", "receptions"),
                             ("rec_yds", "receiving_yards"), ("car", "carries"),
                             ("rush_yds", "rushing_yards"), ("rec_td", "receiving_tds"),
                             ("rush_td", "rushing_tds")):
                c[key] += num(r[col])
        for pid, c in seen.items():
            if c["g"] >= 4 and (pid not in out or out[pid][0]["g"] < 4):
                out[pid][0].update(c)
    for src, wk_of in (((), None), (rows, lambda r: int(r["week"]))):
        for r in src:
            if r["position"] not in POSITIONS:
                continue
            c = out[r["player_id"]][wk_of(r)]
            sw_ = STORM_EFF_W if r["position"] in STORM_POS and (
                str(r.get("season")), int(r["week"]), r.get("team")) in storm_ else 1.0
            c["tgt"] += num(r["targets"]) * sw_; c["rec"] += num(r["receptions"]) * sw_
            c["rec_yds"] += num(r["receiving_yards"]) * sw_; c["car"] += num(r["carries"]) * sw_
            c["rush_yds"] += num(r["rushing_yards"]) * sw_
            c["rec_td"] += num(r["receiving_tds"]) * sw_; c["rush_td"] += num(r["rushing_tds"]) * sw_
    return out


def qb_rush_td_proven(prior_seasons, min_seasons=QB_RUSH_TD_MIN_SEASONS,
                      min_carries=50, ratio=1.5):
    """QBs who have PROVEN a goal-line role: pid -> their own TD/carry rate.

    The gate is a qualifying SEASON, not an accumulated rate, and that
    distinction is the whole thing. Requiring `min_carries` at `ratio` times
    the league rate in a full season separates Josh Allen (0.135, 0.118, 0.125
    across three straight years) from a quarterback who had one hot November.
    Measured on 2023-25: for QBs clearing this bar the LEAGUE rate under-
    projects them by 3.4 TDs a season, and their own rate cuts that to 1.6.

    An earlier version gated on accumulated rate over 30 carries, swept in the
    flukes, and concluded -- wrongly -- that upward adjustment never works.
    """
    per = collections.defaultdict(dict)
    for i, src in enumerate(prior_seasons):
        for r in src:
            if r["position"] == "QB":
                d = per[r["player_id"]].setdefault(i, [0.0, 0.0])
                d[0] += num(r["carries"]); d[1] += num(r["rushing_tds"])
    lg = {}
    for i, src in enumerate(prior_seasons):
        c = sum(num(r["carries"]) for r in src if r["position"] == "QB")
        t = sum(num(r["rushing_tds"]) for r in src if r["position"] == "QB")
        lg[i] = t / c if c else 0.0
    out = {}
    for pid, seasons in per.items():
        good = [i for i, (c, t) in seasons.items()
                if c >= min_carries and lg[i] and t / c > ratio * lg[i]]
        if len(good) < min_seasons:
            continue
        tc = sum(c for c, _ in seasons.values())
        tt = sum(t for _, t in seasons.values())
        if tc >= 100:
            out[pid] = tt / tc
    return out


def rb_rush_td_proven(prior_seasons, min_seasons=1, min_carries=100, ratio=1.5):
    """RBs with a PROVEN goal-line role: pid -> [carries, rushing TDs] history.

    Same question that fixed Josh Allen, asked of running backs, and it passes:
    for backs with a full season at 1.5x the position rate on 100+ carries,
    the league rate under-projected them by 2.1 rushing TDs a season (2023-25)
    and their own rate, shrunk by K_RB_RUSH_TD carries, took RMSE 3.77 -> 3.08
    with the bias at zero. RECEIVING touchdowns failed the identical test at
    every position (WR, TE and RB), so this is rushing only -- goal-line
    carries are a role a team hands a player; who catches the TD pass is not.
    """
    per = collections.defaultdict(dict)
    lg = {}
    for i, src in enumerate(prior_seasons):
        c_ = t_ = 0.0
        for r in src:
            if r["position"] != "RB":
                continue
            d = per[r["player_id"]].setdefault(i, [0.0, 0.0])
            d[0] += num(r["carries"]); d[1] += num(r["rushing_tds"])
            c_ += num(r["carries"]); t_ += num(r["rushing_tds"])
        lg[i] = t_ / c_ if c_ else 0.0
    out = {}
    for pid, seasons in per.items():
        good = [i for i, (c, t) in seasons.items()
                if c >= min_carries and lg[i] and t / c > ratio * lg[i]]
        if len(good) >= min_seasons:
            out[pid] = [sum(c for c, _ in seasons.values()),
                        sum(t for _, t in seasons.values())]
    return out


def carry_games(rows, prior_seasons=()):
    """RB -> {week key: carries} for every game he recorded a carry; history
    seasons get negative keys so they never collide with this season's weeks."""
    out = collections.defaultdict(dict)
    for back, src in enumerate(reversed(prior_seasons), start=1):
        for r in src:
            if r["position"] == "RB" and num(r["carries"]) > 0:
                out[r["player_id"]][-100 * back + int(r["week"])] = num(r["carries"])
    for r in rows:
        if r["position"] == "RB" and num(r["carries"]) > 0:
            out[r["player_id"]][int(r["week"])] = num(r["carries"])
    return out


def qb_rush_yds_hist(rows, prior_seasons=(), decay=QB_RUSH_TD_DECAY):
    """QB -> {week: [carries, rushing yards]}; week 0 is weighted history
    (same decay as the rushing-TD history). For K_QB_YPC."""
    out = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0.0]))
    for back, src in enumerate(reversed(prior_seasons)):
        w = decay ** back
        for r in src:
            if r["position"] == "QB":
                c = out[r["player_id"]][0]
                c[0] += num(r["carries"]) * w
                c[1] += num(r["rushing_yards"]) * w
    for r in rows:
        if r["position"] == "QB":
            c = out[r["player_id"]][int(r["week"])]
            c[0] += num(r["carries"]); c[1] += num(r["rushing_yards"])
    return out


def qb_pass_hist(rows, prior_seasons=(), decay=QB_RUSH_TD_DECAY):
    """QB -> {week: [attempts, completions, yards, INTs, TDs]}; week 0 is weighted history.

    Shrunk by ATTEMPTS rather than games, which is the point: a starter with
    500 attempts behind him has earned his own yards-per-attempt, a backup with
    40 has not. The earlier rejection of this used one prior season and shrank
    by games, which gave even Josh Allen barely any of his own number.
    """
    out = collections.defaultdict(lambda: collections.defaultdict(
        lambda: [0.0, 0.0, 0.0, 0.0, 0.0]))
    for back, src in enumerate(reversed(prior_seasons)):
        w = decay ** back
        for r in src:
            if r["position"] != "QB":
                continue
            c = out[r["player_id"]][0]
            c[0] += num(r["attempts"]) * w
            c[1] += num(r["completions"]) * w
            c[2] += num(r["passing_yards"]) * w
            c[3] += num(r["passing_interceptions"]) * w
            c[4] += num(r["passing_tds"]) * w
    for r in rows:
        if r["position"] != "QB":
            continue
        c = out[r["player_id"]][int(r["week"])]
        c[0] += num(r["attempts"]); c[1] += num(r["completions"])
        c[2] += num(r["passing_yards"]); c[3] += num(r["passing_interceptions"])
        c[4] += num(r["passing_tds"])
    return out


def qb_rush_hist(rows, prior_seasons=(), decay=QB_RUSH_TD_DECAY):
    """QB -> {week: [carries, rushing TDs]}. Week 0 holds the weighted history.

    Rushing touchdowns are the most player-specific thing a quarterback does --
    Josh Allen ran at 0.118 then 0.125 per carry while Jared Goff sat on 0.000
    in both seasons, against a league rate of 0.052. Giving everyone the league
    rate projected Allen for 3.8 rushing TDs in a season he scored 12, and gave
    Goff 4.1 in a season he scored none.

    The catch is that ONE season cannot tell a genuinely elite runner from a
    fluke, and the flukes regress hard: personalising off a single prior season
    over-projected the whole high-rate group by +2.07 points a game. So history
    accumulates across seasons with a recency decay, and the shrinkage is by
    ACCUMULATED CARRIES -- which gives a multi-year runner most of his own rate
    and a one-year spike only a partial nudge, rather than all or nothing.

    `prior_seasons` is oldest-first; the most recent gets full weight.
    """
    out = collections.defaultdict(lambda: collections.defaultdict(
        lambda: [0.0, 0.0]))
    for back, src in enumerate(reversed(prior_seasons)):
        w = decay ** back
        for r in src:
            if r["position"] != "QB":
                continue
            c = out[r["player_id"]][0]
            c[0] += num(r["carries"]) * w
            c[1] += num(r["rushing_tds"]) * w
    for r in rows:
        if r["position"] != "QB":
            continue
        c = out[r["player_id"]][int(r["week"])]
        c[0] += num(r["carries"]); c[1] += num(r["rushing_tds"])
    return out


def blended_rates(hist, week, mean, k_tgt, k_car, prior_w=None):
    """A player's own rates, shrunk toward the position mean by his volume."""
    # C. history (week 0) and this season are pooled, but history is scaled by
    # EFF_PRIOR_WEIGHT when computing the RATE -- so this season's form can
    # count for more -- while the touch count behind the shrinkage stays the
    # real one. 1.0 = the old pooled behaviour.
    a = collections.Counter(); n = collections.Counter()
    for wk, c in (hist or {}).items():
        if wk == 0 and EFF_PRIOR_MIN_G and c.get("g", 99) < EFF_PRIOR_MIN_G:
            continue
        if wk < week:
            w = (EFF_PRIOR_WEIGHT if prior_w is None else prior_w) if wk == 0 else 1.0
            wr = (EFF_PRIOR_WEIGHT_RUSH if EFF_PRIOR_WEIGHT_RUSH is not None
                  else EFF_PRIOR_WEIGHT) if wk == 0 else 1.0
            for key, v in c.items():
                w_ = wr if key in ("car", "rush_yds") else w
                a[key] += v * w_ * (mean.get("catch_r", 1.0) if wk == 0 and key == "rec" else 1.0)
                n[key] += v
    tgt, car = a["tgt"], a["car"]
    ntgt, ncar = n["tgt"], n["car"]
    ypt = blend(a["rec_yds"] / tgt, ntgt, mean["ypt"], k_tgt) if tgt else mean["ypt"]
    catch = blend(a["rec"] / tgt, ntgt, mean["catch"], k_tgt) if tgt else mean["catch"]
    ypc = blend(a["rush_yds"] / car, ncar, mean["ypc"], k_car) if car else mean["ypc"]
    return {"ypt": ypt, "catch": catch, "ypc": ypc}


def efficiency_means(rows):
    """Position-level efficiency, fit on the PRIOR season (out of sample)."""
    agg = collections.defaultdict(lambda: collections.Counter())
    for r in rows:
        if r["position"] not in POSITIONS:
            continue
        a = agg[r["position"]]
        a["tgt"] += num(r["targets"]); a["rec"] += num(r["receptions"])
        a["rec_yds"] += num(r["receiving_yards"]); a["car"] += num(r["carries"])
        a["rush_yds"] += num(r["rushing_yards"])
        a["rec_td"] += num(r["receiving_tds"]); a["rush_td"] += num(r["rushing_tds"])
    return {p: {"ypt": a["rec_yds"] / a["tgt"] if a["tgt"] else 0,
                "catch": a["rec"] / a["tgt"] if a["tgt"] else 0,
                "ypc": a["rush_yds"] / a["car"] if a["car"] else 0,
                "tdpt": a["rec_td"] / a["tgt"] if a["tgt"] else 0,
                "tdpc": a["rush_td"] / a["car"] if a["car"] else 0}
            for p, a in agg.items()}


def league_constants(teams_prior, rows_prior=()):
    """League means and ratios from the prior season."""
    n = len(teams_prior) or 1
    plays = sum(int(r["plays"]) for r in teams_prior.values()) / n
    pr = sum(float(r["pass_rate"]) for r in teams_prior.values()) / n
    qbr = sum(float(r["qb_rush_share"]) for r in teams_prior.values()) / n
    pass_att = sum(int(r["pass_att"]) for r in teams_prior.values())
    drop = sum(int(r["dropbacks"]) for r in teams_prior.values())
    td = sum(int(r["total_td"]) for r in teams_prior.values())
    ptd = sum(int(r["pass_td"]) for r in teams_prior.values())
    # QBs take ~21% of all rushing TDs (sneaks, scrambles) and it is stable
    # year to year. Handing the whole rushing-TD pool to the backfield
    # over-projected RB touchdowns by 28%.
    qb_rtd = sum(num(r["rushing_tds"]) for r in rows_prior if r["position"] == "QB")
    all_rtd = sum(num(r["rushing_tds"]) for r in rows_prior)
    # Fumbles LOST per touch, so the projection is scored the way the actual
    # game is. They were projected as zero for everyone while actual points and
    # every outside source subtract them -- a small bias always in our favour.
    sk = [r for r in rows_prior if r["position"] in POSITIONS]
    sk_f = sum(num(r["rushing_fumbles_lost"]) + num(r["receiving_fumbles_lost"]) for r in sk)
    sk_t = sum(num(r["carries"]) + num(r["receptions"]) for r in sk)
    qb = [r for r in rows_prior if r["position"] == "QB"]
    qb_f = sum(num(r["sack_fumbles_lost"]) + num(r["rushing_fumbles_lost"]) for r in qb)
    qb_t = sum(num(r["attempts"]) + num(r["carries"]) for r in qb)
    return {"plays": plays, "pass_rate": pr, "qb_rush_share": qbr,
            "fum_skill": sk_f / sk_t if sk_t else 0.0,
            "fum_qb": qb_f / qb_t if qb_t else 0.0,
            "sack_rate": 1 - pass_att / drop if drop else 0.065,
            "pass_td_frac": ptd / td if td else 0.6,
            "qb_rush_td_frac": qb_rtd / all_rtd if all_rtd else 0.21}


def fit_implied_to_td(teams, games):
    """Linear map from a team's implied points to expected touchdowns."""
    xs, ys = [], []
    for (tm, wk), r in teams.items():
        g = games.get((tm, wk))
        if g:
            xs.append(g["implied"]); ys.append(int(r["total_td"]))
    if len(xs) < 10:
        return lambda p: p / 7.0
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom if denom else 0
    a = my - b * mx
    return lambda p: max(0.0, a + b * p)


# ------------------------------------------------------------- projection


def apply_preseason(priors, pre, team_of, pos, absent=None):
    """Blend preseason target / carry shares into the share priors (PRESEASON_W).
    absent: pid -> team games he missed at the start of the season (PRESEASON_ABSENT)."""
    absent = absent or {}
    tt, tc = collections.defaultdict(float), collections.defaultdict(float)
    for pid, v in pre.items():
        tm = team_of.get(pid)
        if tm and pos.get(pid) in POSITIONS:
            tt[tm] += v["tgt"]; tc[tm] += v["car"]
    out = dict(priors)
    parts = {}          # pid -> (w, stretch, tgt share, carry share), for inline_priors
    for pid, (g, pt, pc, nt, nc) in priors.items():
        v, tm = pre.get(pid), team_of.get(pid)
        if not v or not tm or pos.get(pid) not in POSITIONS:
            continue
        w = PRESEASON_W
        if TURNOVER_PRE and g == "same team" and tm in _TURNOVER and pos.get(pid) in TURNOVER_POS:
            lo_, hi_, wh_ = TURNOVER_PRE
            d_ = _TURNOVER[tm][0]
            w = PRESEASON_W if d_ <= lo_ else wh_ if d_ >= hi_ else                 PRESEASON_W + (wh_ - PRESEASON_W) * (d_ - lo_) / (hi_ - lo_)
        f = 1.0
        if PRESEASON_ABSENT and absent.get(pid):
            f = min(17.0 / max(17 - absent[pid], 1), PRESEASON_ABSENT_MAX)
        st = f * v["tgt"] / tt[tm] if tt[tm] else pt
        sc = f * v["car"] / tc[tm] if tc[tm] else pc
        out[pid] = (g, (1 - w) * pt + w * st, (1 - w) * pc + w * sc, nt, nc)
        parts[pid] = (w, f, v["tgt"] / tt[tm] if tt[tm] else None,
                      v["car"] / tc[tm] if tc[tm] else None)
    globals()["_PRE_PART"] = parts
    return out


def start_absences(pre, team_of, tgt_cur, car_cur, games, week=None):
    """PRESEASON_ABSENT: pid -> team games he missed at the START of the season
    (2+), before his first game -- or, with no game yet, before `week`."""
    if not PRESEASON_ABSENT:
        return {}
    tw = collections.defaultdict(list)
    for (t_, w_) in games:
        tw[t_].append(w_)
    out = {}
    for pid in pre:
        tm = team_of.get(pid)
        seen = set(tgt_cur.get(pid, {})) | set(car_cur.get(pid, {}))
        if not tm or (not seen and not week):
            continue
        first = min(seen) if seen else week
        n = sum(1 for w_ in tw.get(tm, ()) if w_ < first)
        if n >= 2:
            out[pid] = n
    return out


def apply_vacated(priors, tgt_prev, car_prev, team_prev, team_cur, chart, pos, pos_prev):
    """VACATED OFFSEASON ROLES (VAC_PRIOR_W, 2026-10-24, Joe: Egbuka when Mike
    Evans left TB; Golden / Watson when Romeo Doubs left GB). A prior was each
    player's own share last season, so a holdover never inherited the targets of
    a starter who LEFT in the offseason -- only the preseason half knew. Per team
    and position: last season's shares of the players who left, minus what the
    newcomers' priors already take, are handed to the holdovers in proportion
    to their own priors (x VAC_PRIOR_W)."""
    out = dict(priors)
    for kind, prev, idx in (("tgt", tgt_prev, 1), ("car", car_prev, 2)):
        dep = collections.defaultdict(float)
        for pid, wks in prev.items():
            tm = team_prev.get(pid)
            p = pos_prev.get(pid) or pos.get(pid)
            if not tm or p not in POSITIONS or len(wks) < 4 or (kind == "car" and p != "RB"):
                continue
            now = team_cur.get(pid)
            if (now and now != tm) or (not now and pid not in chart):
                dep[(tm, p)] += sum(wks.values()) / len(wks)
        new_, hold = collections.defaultdict(float), collections.defaultdict(list)
        for pid, v in priors.items():
            tm, p = team_cur.get(pid), pos.get(pid)
            if not tm or p not in POSITIONS:
                continue
            if v[0] == "same team":
                hold[(tm, p)].append(pid)
            else:
                new_[(tm, p)] += v[idx]
        for key, d in dep.items():
            vac = d - new_.get(key, 0.0)
            hs = hold.get(key, [])
            tot = sum(out[q][idx] for q in hs)
            if vac <= 0 or tot <= 0:
                continue
            for q in hs:
                g, pt, pc, nt, nc = out[q]
                add = VAC_PRIOR_W * vac * out[q][idx] / tot
                out[q] = (g, pt + add, pc, nt, nc) if idx == 1 else (g, pt, pc + add, nt, nc)
    return out


def team_turnover(tgt_prev, car_prev, team_prev, team_cur, chart, pos, pos_prev):
    """team -> (departed share of last season's targets, of its carries) -- TURNOVER_KT."""
    tot = collections.defaultdict(lambda: [0.0, 0.0])
    dep = collections.defaultdict(lambda: [0.0, 0.0])
    for i, prev in enumerate((tgt_prev, car_prev)):
        for pid, wks in prev.items():
            tm = team_prev.get(pid)
            p = pos_prev.get(pid) or pos.get(pid)
            if not tm or p not in POSITIONS or not wks:
                continue
            v = sum(wks.values()) / 17.0
            tot[tm][i] += v
            now = team_cur.get(pid)
            if (now and now != tm) or (not now and pid not in chart):
                dep[tm][i] += v
    return {tm: (dep[tm][0] / t[0] if t[0] else 0.0, dep[tm][1] / t[1] if t[1] else 0.0)
            for tm, t in tot.items()}


def teamx_new():
    return {"hist": collections.defaultdict(list), "on": {}, "since": {}}


def teamx_check(st, week, teams):
    """TEAMX: remove / add for this week; returns {team: pass-share change}."""
    out = {}
    on = st["on"]
    for tm in teams:
        h = [m for _, m in st["hist"].get(tm, [])]
        if tm in on and len(h) >= TEAMX_REM:
            sg = on[tm]
            if all(m * sg < 0 for m in h[-int(TEAMX_REM):]):
                del on[tm]
        if tm not in on and len(h) >= TEAMX_ADD[0]:
            mean = sum(h) / len(h)
            sg = 1 if mean > 0 else -1
            if sum(m * sg > 0 for m in h) / len(h) >= TEAMX_ADD[1] and abs(mean) >= TEAMX_ADD[2]:
                on[tm] = sg
                st["since"].setdefault(tm, week)
        if tm not in on:
            st["since"].pop(tm, None)
            continue
        last = h[-int(TEAMX_N):]
        mean = sum(last) / len(last)
        if mean * on[tm] > 0:
            out[tm] = TEAMX * mean
    return out


def teamx_record(st, week, misses):
    """misses = {team: actual pass share - the model's own}"""
    if TEAMX_LG and misses:
        lg_ = sum(misses.values()) / len(misses)
        misses = {k: v - lg_ for k, v in misses.items()}
    for tm, m in misses.items():
        st["hist"][tm].append((week, m))


def teamx_misses(raw, teams_cur, week):
    out = {}
    for tm, s_ in raw.items():
        a_ = teams_cur.get((tm, week))
        if not a_:
            continue
        pa, ra = num(a_["pass_att"]), num(a_["rush_att"])
        if pa + ra > 0:
            out[tm] = pa / (pa + ra) - s_
    return out


def _file_sig(fp):
    """the stats file's CONTENT hash for the replay cache keys (2026-12-05: keyed on size + mtime, every cloud run
    re-downloads the file, so the cache never hit and each projection version replayed the season twice)."""
    import hashlib
    if not os.path.exists(fp):
        return 0
    with open(fp, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def teamx_replay(year, week, sets, version):
    """Live: the model's own team projections this season (list off), cached like exlist_replay."""
    import hashlib, subprocess
    stats = os.path.join(DATA, f"stats_player_week_{year}.csv")
    key = hashlib.sha1(open(os.path.abspath(__file__), "rb").read()
                       + repr((sorted(sets), version, _file_sig(stats))).encode()).hexdigest()[:12]
    cdir = os.path.join(DATA, "exlist_cache")
    os.makedirs(cdir, exist_ok=True)
    fp = os.path.join(cdir, f"teamx_{year}_{key}.csv")
    if not os.path.exists(fp):
        print("  team exception list: replaying this season's team projections (~40 s) ...")
        cmd = [sys.executable, os.path.abspath(__file__), "--year", str(year), "--team-dump", fp + ".tmp",
               "--version", version]
        for s_ in sets:
            cmd += ["--set", s_]
        cmd += ["--set", "TEAMX=None", "--set", "EXLIST=None"]
        r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(fp + ".tmp"):
            print("  team exception list: replay FAILED -- list not applied this run")
            print(r.stderr[-1500:])
            return None
        os.replace(fp + ".tmp", fp)
    byw = collections.defaultdict(dict)
    for r in csv.DictReader(open(fp, encoding="utf-8")):
        w = int(r["week"])
        if w >= week:
            continue
        pp, rp, pa, ra = (float(r[k]) for k in ("patt_p", "rush_p", "patt_a", "rush_a"))
        if pp + rp > 0 and pa + ra > 0:
            byw[w][r["team"]] = pa / (pa + ra) - pp / (pp + rp)
    st = teamx_new()
    for w in sorted(byw):
        teamx_check(st, w, list(byw[w]))
        teamx_record(st, w, byw[w])
    return st


def exlist_new(year=None):
    st = {"hist": collections.defaultdict(list), "on": {}, "since": {}, "exits": set(), "on_hi": {}}
    if EXLIST_SKIP_EXITS and year:
        path = os.path.join(DATA, f"injury_exits_{year}.csv")
        if os.path.exists(path):
            for r in csv.DictReader(open(path, newline="", encoding="utf-8")):
                if r.get("exited") == "1" and num(r.get("secs_remaining")) >= PBP_EXIT_MIN_SECS:
                    st["exits"].add((r["player_id"], int(r["week"])))
    if EXLIST_MATES and year:                         # who played each week, and for whom (test)
        base = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse")
        xw = {}
        px = os.path.join(base, "players.csv")
        if os.path.exists(px):
            for r in csv.DictReader(open(px, newline="", encoding="utf-8")):
                if r.get("pfr_id") and r.get("gsis_id"):
                    xw[r["pfr_id"]] = r["gsis_id"]
        snap = collections.defaultdict(dict)            # week -> {pid: (team, pos, offense pct)}
        path = os.path.join(base, f"snaps_{year}.csv")
        if os.path.exists(path):
            for r in csv.DictReader(open(path, newline="", encoding="utf-8")):
                g = xw.get(r.get("pfr_player_id"))
                if g and r.get("game_type") == "REG" and num(r.get("offense_snaps")) > 0:
                    snap[int(r["week"])][g] = (r["team"], r.get("position", ""), num(r.get("offense_pct")))
        st["snap"] = snap
    return st


def _exlist_hist(st, pid, week, cand):
    """His recorded misses, minus (EXLIST_MATES) weeks a key same-position teammate active now was absent."""
    h = st["hist"].get(pid, [])
    snap = st.get("snap")
    if not EXLIST_MATES or not snap or not h:
        return [m for _, m in h]
    grp = lambda p: "RB" if p in ("RB", "FB", "HB") else "WR" if p in ("WR", "TE") else p
    me = [(w, snap[w][pid]) for w in snap if w < week and pid in snap[w]]
    if not me:
        return [m for _, m in h]
    tm_, g_ = me[-1][1][0], grp(me[-1][1][1])
    games = collections.defaultdict(list)
    for w in snap:
        if w < week:
            for q, (t, p, pc) in snap[w].items():
                if q != pid and t == tm_ and grp(p) == g_:
                    games[q].append(pc)
    keys = {q for q, v in games.items() if len(v) >= 2 and sum(v) / len(v) >= EXLIST_MATES and q in cand}
    if not keys:
        return [m for _, m in h]
    return [m for w, m in h if not any(q not in snap.get(w, {}) for q in keys)]


def exlist_check(st, week, cand):
    """EXLIST: remove / add for this week. cand = {pid: (position, raw projected pts)}.
    Returns {pid: targets to add} for the players on the list with a positive recent miss."""
    hist, on, since = st["hist"], st["on"], st["since"]
    out = {}
    for pid, (po, pr) in cand.items():
        if po not in EXLIST_POS or pr < EXLIST_MIN_PTS:
            continue
        h = _exlist_hist(st, pid, week, cand) if EXLIST_MATES else [m for _, m in hist.get(pid, [])]
        if pid in on and EXLIST_MATES and len(h) < EXLIST_ADD[0]:
            del on[pid]                               # too few same-lineup games left to keep him on
        if pid in on and EXLIST_REM_MODE == "mean":
            last = h[-int(EXLIST_N):]
            if last and sum(last) / len(last) <= 0:
                del on[pid]
        elif pid in on and len(h) >= EXLIST_REM and all(m < 0 for m in h[-int(EXLIST_REM):]):
            del on[pid]
        if pid not in on and len(h) >= EXLIST_ADD[0]:
            if (sum(m > 0 for m in h) / len(h) >= EXLIST_ADD[1]
                    and sum(h) / len(h) >= EXLIST_ADD[2]):
                on[pid] = week
                since.setdefault(pid, week)
        if pid not in on:
            since.pop(pid, None)
        if pid in on:
            last = h[-int(EXLIST_N):]
            mean = sum(last) / len(last)
            if mean > 0:
                out[pid] = EXLIST * mean
    if EXLIST_HI:
        hi = st.setdefault("on_hi", {})
        for pid, (po, pr) in cand.items():
            if po not in EXLIST_HI_POS or pr < EXLIST_MIN_PTS or pid in out:
                continue
            h = [m for _, m in hist.get(pid, [])]
            if pid in hi and h and h[-1] > 0:
                del hi[pid]
            if pid not in hi and len(h) >= EXLIST_HI_ADD[0]:
                if (sum(m < 0 for m in h) / len(h) >= EXLIST_HI_ADD[1]
                        and -sum(h) / len(h) >= EXLIST_HI_ADD[2]):
                    hi[pid] = week
            if pid in hi:
                last = h[-int(EXLIST_N):]
                mean = sum(last) / len(last)
                if mean < 0:
                    out[pid] = EXLIST_HI * mean
    return out


def exlist_record(st, week, misses):
    """misses = {pid: (raw projected pts, raw projected targets, actual targets)}"""
    for pid, (pr, tp, ta) in misses.items():
        if pr >= EXLIST_MIN_PTS and (pid, week) not in st["exits"]:
            st["hist"][pid].append((week, ta - tp))


def exlist_apply(proj, adds, team_of=None, pos_of=None):
    """Add targets at his own projected catch rate / yards / TDs per target. Returns {pid: (tgt, pts) added}.
    EXLIST_TAKE / EXLIST_TO_QB (with team_of / pos_of): where the extra volume comes from."""
    done = {}
    for pid, add in adds.items():
        v = proj.get(pid)
        t = (v or {}).get("targets", 0.0)
        if not v or t <= 0:
            continue
        before = points(v, None)
        f_ = max((t + add) / t, 0.3)
        v = dict(v)
        old_ = {k: v.get(k, 0.0) for k in ("targets", "rec", "rec_yds", "rec_td")}
        for k in ("targets", "rec", "rec_yds", "rec_td"):
            if k in v:
                v[k] = v[k] * f_
        proj[pid] = v
        done[pid] = (add, points(v, None) - before)
        if team_of is None or pos_of is None or not (EXLIST_TAKE or EXLIST_TO_QB):
            continue
        tm_ = team_of.get(pid)
        gain_ = {k: v.get(k, 0.0) - old_[k] for k in old_}
        take_ = min(max(EXLIST_TAKE or 0.0, 0.0), 1.0)
        mates_ = [q for q in proj if q != pid and team_of.get(q) == tm_ and pos_of.get(q) in ("WR", "TE", "RB")
                  and proj[q].get("targets", 0.0) > 0]
        mt_ = sum(proj[q]["targets"] for q in mates_)
        if take_ and mt_ > 0:
            cut_ = min(take_ * gain_["targets"], 0.5 * mt_)
            for q in mates_:
                fq_ = 1 - cut_ / mt_
                proj[q] = dict(proj[q])
                for k in ("targets", "rec", "rec_yds", "rec_td"):
                    if k in proj[q]:
                        proj[q][k] *= fq_
        if EXLIST_TO_QB:
            share_ = 1 - take_
            qbs_ = [q for q in proj if team_of.get(q) == tm_ and pos_of.get(q) == "QB"]
            qy_ = sum(proj[q].get("pass_yds", 0.0) for q in qbs_)
            for q in qbs_:
                if qy_ > 0:
                    w_ = proj[q].get("pass_yds", 0.0) / qy_
                    proj[q] = dict(proj[q])
                    proj[q]["pass_yds"] = proj[q].get("pass_yds", 0.0) + share_ * gain_["rec_yds"] * w_
                    proj[q]["pass_td"] = proj[q].get("pass_td", 0.0) + share_ * gain_["rec_td"] * w_
                    proj[q]["pass_cmp"] = proj[q].get("pass_cmp", 0.0) + share_ * gain_["rec"] * w_
    return done


def exlist_replay(year, week, sets, version):
    """Live: the model's own past misses this season -- a backtest of the season (list off), cached
    on project.py + settings + the stats file. Returns the list state as of `week`."""
    import hashlib, subprocess
    stats = os.path.join(DATA, f"stats_player_week_{year}.csv")
    key = hashlib.sha1(open(os.path.abspath(__file__), "rb").read()
                       + repr((sorted(sets), version, _file_sig(stats))).encode()).hexdigest()[:12]
    cdir = os.path.join(DATA, "exlist_cache")
    os.makedirs(cdir, exist_ok=True)
    fp = os.path.join(cdir, f"replay_{year}_{key}.csv")
    if not os.path.exists(fp):
        print("  exception list: replaying this season's backtest for the model's own misses (~40 s) ...")
        cmd = [sys.executable, os.path.abspath(__file__), "--year", str(year), "--dump", fp + ".tmp",
               "--version", version]
        for s_ in sets:
            cmd += ["--set", s_]
        cmd += ["--set", "EXLIST=None"]
        r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(fp + ".tmp"):
            print("  exception list: replay FAILED -- list not applied this run")
            print(r.stderr[-1500:])
            return None
        os.replace(fp + ".tmp", fp)
    byw = collections.defaultdict(dict)
    for r in csv.DictReader(open(fp, encoding="utf-8")):
        w = int(r["week"])
        if w < week:
            byw[w][r["player_id"]] = (r["pos"], float(r["proj"]), float(r["tgt_p"]), float(r["tgt_a"]))
    st = exlist_new(year)
    for w in sorted(byw):
        exlist_check(st, w, {pid: (po, pr) for pid, (po, pr, _, _) in byw[w].items()})
        exlist_record(st, w, {pid: (pr, tp, ta) for pid, (po, pr, tp, ta) in byw[w].items()})
    return st


def role_prev(tgt_prev, car_prev, team_prev, pos_prev, pos):
    """ROLE_PROMO: last season's place at his position on his team (by target share; carry share
    for RBs, 4+ games), his share, and the league-average share at each place."""
    rank, share, slot = {}, {}, collections.defaultdict(list)
    groups = collections.defaultdict(list)
    for pid in set(tgt_prev) | set(car_prev):
        p = pos_prev.get(pid) or pos.get(pid)
        if p not in POSITIONS or p == "QB":
            continue
        wks = (car_prev if p == "RB" else tgt_prev).get(pid, {})
        if len(wks) < 4 or not team_prev.get(pid):
            continue
        share[pid] = sum(wks.values()) / len(wks)
        groups[(team_prev[pid], p)].append(pid)
    for (tm, p), ids in groups.items():
        for k, pid in enumerate(sorted(ids, key=lambda q: -share[q]), 1):
            rank[pid] = min(k, 6)
            slot[(p, min(k, 6))].append(share[pid])
    return rank, share, {k: sum(v) / len(v) for k, v in slot.items()}


def preseason_rates(pre, pos):
    """pid -> preseason {ypt, catch} for receivers with a real target projection."""
    return {pid: {"ypt": v["rec_yds"] / v["tgt"], "catch": v["rec"] / v["tgt"]}
            for pid, v in pre.items() if v["tgt"] >= 20 and pos.get(pid) in POSITIONS}


def build_priors(tgt_cur, car_cur, tgt_prev, car_prev, pos, team_cur,
                 team_prev, chart, extra_ids=(), depth_weight=0.0):
    """Per player: (group, target_share_prior, carry_share_prior)."""
    # These fallbacks MUST come from the prior season. Deriving them from
    # tgt_cur/car_cur leaks the week being projected into its own prior, and in
    # week 1 there is no current season to derive them from at all.
    rank_tgt, rank_car = collections.defaultdict(list), collections.defaultdict(list)
    for pid, wks in tgt_prev.items():
        if pid in chart and len(wks) >= 4:
            rank_tgt[chart[pid]].append(sum(wks.values()) / len(wks))
    for pid, wks in car_prev.items():
        if pid in chart and len(wks) >= 4:
            rank_car[chart[pid]].append(sum(wks.values()) / len(wks))
    rt = {k: sum(v) / len(v) for k, v in rank_tgt.items()}
    rc = {k: sum(v) / len(v) for k, v in rank_car.items()}
    if SLOT_MONOTONIC:
        for d in ((rc,) if SLOT_MONOTONIC == "car" else (rt, rc)):
            for p in {k[0] for k in d}:
                ks = sorted(k for k in d if k[0] == p)
                for a, b in zip(ks, ks[1:]):
                    d[b] = min(d[b], d[a])

    pmean_t, pmean_c = collections.defaultdict(list), collections.defaultdict(list)
    for pid, wks in tgt_prev.items():
        if pid in pos:
            pmean_t[pos[pid]].extend(wks.values())
    for pid, wks in car_prev.items():
        if pid in pos:
            pmean_c[pos[pid]].extend(wks.values())
    pt = {p: sum(v) / len(v) for p, v in pmean_t.items() if v}
    pc = {p: sum(v) / len(v) for p, v in pmean_c.items() if v}

    out = {}
    # extra_ids covers players on the depth chart with no current-season
    # rows yet -- week-1 inactives and un-debuted rookies. Without them a
    # returning RB1 like Josh Jacobs simply vanishes from the slate.
    for pid in set(tgt_cur) | set(car_cur) | set(extra_ids):
        p = pos.get(pid)
        hist_t, hist_c = tgt_prev.get(pid, {}), car_prev.get(pid, {})
        if len(hist_t) >= 4:
            group = ("same team" if team_prev.get(pid) == team_cur.get(pid)
                     else "changed team")
            pri_t = sum(hist_t.values()) / len(hist_t)
            pri_c = (sum(hist_c.values()) / len(hist_c)) if hist_c else pc.get(p, 0)
            # The depth chart knows things last season's usage does not -- a back
            # listed 5th is not getting last year's carries no matter what he did
            # elsewhere. Pull the prior toward the rank average.
            key = chart.get(pid)
            if depth_weight and key in rt:
                pri_t = (1 - depth_weight) * pri_t + depth_weight * rt[key]
            if depth_weight and key in rc:
                pri_c = (1 - depth_weight) * pri_c + depth_weight * rc[key]
        else:
            group = "no history"
            key = chart.get(pid)
            # Off the depth chart at his position -> the DEEPEST slot, not the
            # position mean. That mean is taken over backs who actually got
            # carries, so it is an RB2's workload (~37% of carries): fullbacks
            # and a linebacker listed at RB (Ben VanSumeren, DJ Herman, wk3
            # 2026) were inheriting it. NO_HISTORY_DEEPEST=False restores it.
            off_chart = key not in rt
            if NO_HISTORY_DEEPEST and off_chart and p:
                deep = [k_ for k_ in rt if k_[0] == p]
                key = max(deep, key=lambda k_: k_[1]) if deep else key
            pri_t = rt.get(key, pt.get(p, 0))
            pri_c = rc.get(key, pc.get(p, 0))
            # Backs are the exception: some who were off the preseason chart
            # became real contributors (signings, injuries), so the deepest slot
            # under-shoots them. They start from NO_HISTORY_RB_RANK instead.
            # ...but not a POOL ADD (practice-squad call-up Joe put in by hand, Nate Carter KC
            # wk10 2026): from the RB3 start he took half of a two-back room (11.9 carries next
            # to Emmett Johnson's 12.3; ETR 2.9 pts). He starts from the deepest slot instead.
            if (NO_HISTORY_DEEPEST and off_chart and p == "RB" and NO_HISTORY_RB_RANK
                    and pid not in _POOL_ADDS):
                pri_c = rc.get(("RB", NO_HISTORY_RB_RANK), pri_c)
                pri_t = rt.get(("RB", NO_HISTORY_RB_RANK), pri_t)
        out[pid] = (group, pri_t, pri_c, len(hist_t), len(hist_c))
    return out


def workhorse_return(q, tm, played, tw):
    """WH_RETURN: a proven workhorse back whose fill-in did not take the job ->
    (team weeks he missed, his last-season carry share or None), else None.
    Joe's sheet decides first: FULL forces it for any back returning from 2+
    missed games, SPLIT turns it off."""
    force = _WH_FORCE.get(q)
    if force == "SPLIT":
        return None
    prev = _WH_PREV.get(q)
    if force != "FULL" and (not prev or prev[2] < WH_MIN_G or prev[0] < WH_PRIOR):
        return None
    runs, run = [], []
    for w in tw + [None]:
        if w is not None and w not in played:
            run.append(w)
            continue
        if len(run) >= WH_MIN_MISSED:
            runs.append(run)
        run = []
    if not runs:
        return None
    if force == "FULL":
        return {w for r_ in runs for w in r_}, (prev[3] if prev else None)
    if WH_MAX_MISSED and len(runs[-1]) > WH_MAX_MISSED:
        return None
    gs = {w for r_ in runs for w in r_}
    ref, before = _returner_ref(q, played, runs[-1][0])
    if WH_HEALTHY and len(before) < 2 and sum(1 for w in played if w < runs[-1][0] and w in _WH_WEEK.get(q, {})) >= 2:
        return None    # he played before the absence, but not 2 healthy games -- no proof of a workhorse role
    if len(before) >= 2:
        wk = _WH_WEEK.get(q, {})
        rb_ = sum(_WH_TEAM_RB.get((wk[w][0], w), 0.0) for w in before)
        if WH_SHARE and rb_ and sum(wk[w][1] for w in before) / rb_ < WH_SHARE:
            return None
    if WH_FILL_MODE:
        if _fill_in_took_job(q, tm, gs, before):
            return None
        return gs, prev[3]
    fp = _fill_in_pts(q, tm, gs)
    if fp is not None and fp > ref + WH_MARGIN:
        return None
    return gs, prev[3]


def _fill_in_took_job(q, tm, gone, before):
    """WH_FILL_MODE: did his top fill-in (most carries in the weeks he missed) outplay him -- by yards, not TDs?
    Compared with his own games `before` the absence. No data either side -> False."""
    best = None
    for pid, d in _WH_YDS.items():
        if pid == q:
            continue
        g_ = [w for w in gone if w in d and (_WH_WEEK.get(pid, {}).get(w) or (None,))[0] == tm]
        c_ = sum(d[w][0] for w in g_)
        if g_ and c_ > 0 and (best is None or c_ > best[0]):
            best = (c_, [d[w] for w in g_])
    mine = [_WH_YDS.get(q, {}).get(w) for w in before]
    mine = [m for m in mine if m]
    if not best or not mine:
        return False
    def agg(v):
        n = len(v)
        car = sum(x[0] for x in v); tgt = sum(x[1] for x in v); ry = sum(x[2] for x in v); yy = sum(x[3] for x in v)
        return (car + tgt) / n, (ry + yy) / n, (ry / car if car else 0.0)
    fu, fy, fc = agg(best[1])
    su, sy, sc = agg(mine)
    took = fy > sy + WH_YDS_MARGIN
    if WH_FILL_MODE in ("ypc", "usage"):
        took = took and fc >= sc
    if WH_FILL_MODE == "usage":
        took = took and fu >= WH_USE_FRAC * su
    return took


def _returner_ref(q, played, start):
    """His half-PPR pts/g before the absence that began in week `start`: his
    last 4 games this season when he played 2+, else last season's."""
    wk = _WH_WEEK.get(q, {})
    before = [w for w in sorted(played) if w < start and w in wk
              and not ((WH_SKIP_EXITS or WH_HEALTHY) and (q, w) in _EXITS)
              and not (WH_HEALTHY and (q, w) in _WH_PREGAME)][-4:]
    if len(before) >= 2:
        return sum(wk[w][2] for w in before) / len(before), before
    prev = _WH_PREV.get(q)
    return (prev[1] if prev else None), before


def _fill_in_pts(q, tm, gone):
    """Half-PPR pts/g of his top fill-in -- the teammate back with the most
    carries in the weeks he missed -- or None."""
    best = None
    for pid, d in _WH_WEEK.items():
        if pid == q:
            continue
        g_ = [w for w in gone if w in d and d[w][0] == tm]
        c_ = sum(d[w][1] for w in g_)
        if g_ and c_ > 0 and (best is None or c_ > best[0]):
            best = (c_, sum(d[w][2] for w in g_) / len(g_))
    return best[1] if best else None


def stat_volume(proj):
    """STAT_RUN_W / STAT_PASS_W: carries / pass attempts + targets re-set to move with the game total only by that
    weight; yards, TDs, receptions, completions, fumbles kept -- fantasy points unchanged. Runs LAST (after the
    exception list, which adds targets at the player's own per-target rates and records the model's misses)."""
    if STAT_RUN_W is None and STAT_PASS_W is None:
        return
    for p_, v_ in proj.items():
        tm_ = _STAT_TEAM.get(p_)
        if tm_ not in _STAT_VOL or not isinstance(v_, dict):
            continue
        ratio_, f_ = _STAT_VOL[tm_]
        if STAT_RUN_W is not None and v_.get("rush_att"):
            v_["rush_att"] *= (1 + STAT_RUN_W * (ratio_ - 1)) / f_
        if STAT_PASS_W is not None:
            g_ = (1 + STAT_PASS_W * (ratio_ - 1)) / f_
            for k_ in ("pass_att", "targets"):
                if v_.get(k_):
                    v_[k_] *= g_


def fit_attempts(proj, team_of, pos_of):
    """ATT_FIT_W: move each team's QB attempts toward what its targets need (attempts only; points unchanged)."""
    if not ATT_FIT_W:
        return
    tot_ = {}
    for p_, v_ in proj.items():
        t_ = tot_.setdefault(team_of.get(p_), [0.0, 0.0])
        t_[0] += v_.get("targets", 0.0) or 0.0
        t_[1] += (v_.get("pass_att", 0.0) or 0.0) if pos_of.get(p_) == "QB" else 0.0
    for p_, v_ in proj.items():
        tm_ = team_of.get(p_)
        tg_, at_ = tot_[tm_]
        adj_ = _TEAM_ADJ.get(tm_, {})
        if (not tm_ or pos_of.get(p_) != "QB" or not v_.get("pass_att") or at_ < 15 or tg_ < 15
                or adj_.get("pass_rate") or adj_.get("plays")):
            continue
        v_["pass_att"] *= 1 + ATT_FIT_W * (tg_ / ATT_FIT_TGT / at_ - 1)


def season_cmp(proj, team_of, pos_of, qb_pass, week):
    """CMP_SEASON: completions (and the receivers' catches) part of the way down to the starter's rate this season."""
    if not CMP_SEASON:
        return
    qbs_ = collections.defaultdict(list)
    for p_, v_ in proj.items():
        if pos_of.get(p_) == "QB" and v_.get("pass_att") and v_.get("pass_cmp"):
            qbs_[team_of.get(p_)].append(p_)
    for tm_, ids_ in qbs_.items():
        q_ = max(ids_, key=lambda p: proj[p]["pass_att"])
        c_ = [x for w, x in (qb_pass.get(q_) or {}).items() if 0 < w < week]
        att_, cmp_ = sum(x[0] for x in c_), sum(x[1] for x in c_)
        v_ = proj[q_]
        ours_ = v_["pass_cmp"] / v_["pass_att"]
        if v_["pass_att"] < 15 or att_ < CMP_SEASON[0] or cmp_ / att_ >= ours_:
            continue
        new_ = v_["pass_att"] * (ours_ + CMP_SEASON[1] * (cmp_ / att_ - ours_))
        tot_ = sum(proj[p]["pass_cmp"] for p in ids_)
        f_ = (tot_ - v_["pass_cmp"] + new_) / tot_
        v_["pass_cmp"] = new_
        for p_, r_ in proj.items():
            if team_of.get(p_) == tm_ and pos_of.get(p_) != "QB" and r_.get("rec", 0.0) > 0:
                r_["rec"] *= f_


def yards_calls(proj, team_of, pos_of, name):
    """Joe's passing-yards cells, last so his numbers are final (2026-12-31, on Rattler). QB yds/comp: his yards =
    his completions x it, and his receivers' yards move with them by share. WR / TE yds per catch: his yards = his
    catches x it, and the other pass catchers give up or take the difference, so the QB's yards stay the same (Joe:
    "so it redistributes yards across the other pass catchers"). When they can't (nobody left, or they would move by
    more than half), the QB takes the rest, so the team always adds up."""
    teams_ = {team_of.get(p) for p in list(_QB_YCMP) + list(_QB_YPC_CALL) if p in proj}
    for tm_ in sorted(t for t in teams_ if t):
        ids_ = [p for p in proj if team_of.get(p) == tm_]
        qbs_ = [p for p in ids_ if pos_of.get(p) == "QB" and proj[p].get("pass_yds", 0.0) > 0]
        rec_ = [p for p in ids_ if pos_of.get(p) != "QB" and proj[p].get("rec_yds", 0.0) > 0]
        tot_ = sum(proj[p]["rec_yds"] for p in rec_)
        move_ = 0.0
        for p in qbs_:
            if p in _QB_YCMP and proj[p].get("pass_cmp", 0.0) > 0:
                old_ = proj[p]["pass_yds"]
                proj[p]["pass_yds"] = proj[p]["pass_cmp"] * _QB_YCMP[p]
                move_ += proj[p]["pass_yds"] - old_
                print(f"  YDS/COMP (sheet): {name.get(p, p)} -- {_QB_YCMP[p]:g} a completion: passing yds "
                      f"{old_:.1f} -> {proj[p]['pass_yds']:.1f}, receivers follow")
        set_ = [p for p in rec_ if p in _QB_YPC_CALL and pos_of.get(p) in ("WR", "TE") and proj[p].get("rec", 0.0) > 0]
        if tot_ <= 0 or not (set_ or move_):
            continue
        want_ = max(tot_ + move_, 0.0)              # what the team's pass catchers add up to
        for p in set_:
            old_ = proj[p]["rec_yds"]
            proj[p]["rec_yds"] = proj[p]["rec"] * _QB_YPC_CALL[p]
            print(f"  YDS/CATCH: {name.get(p, p)} -- {_QB_YPC_CALL[p]:g} yds/catch (sheet): receiving yds "
                  f"{old_:.1f} -> {proj[p]['rec_yds']:.1f}")
        fixed_ = sum(proj[p]["rec_yds"] for p in set_)
        rest_ = [p for p in rec_ if p not in set_]
        r0_ = sum(proj[p]["rec_yds"] for p in rest_)
        f_ = min(max((want_ - fixed_) / r0_, 0.5), 1.5) if r0_ else 1.0
        for p in rest_:
            proj[p]["rec_yds"] *= f_
        left_ = fixed_ + r0_ * f_ - want_
        q0_ = sum(proj[p]["pass_yds"] for p in qbs_)
        if abs(left_) > 0.05 and q0_ > 0:
            for p in qbs_:
                proj[p]["pass_yds"] *= max(q0_ + left_, 0.0) / q0_
            print(f"    {tm_}: the other pass catchers can't cover it -- {left_:+.1f} yds to the QB")


def project_week(week, *, teams_cur, games, tgt_cur, car_cur, pos, priors,
                 eff, lg, imp_to_td, tgt_per_att, active, avail=None,
                 qb_patt=None, qb_ratt=None, qb_eff=None,
                 qb_games=None, team_qbr_prev=None, qb_rank=None,
                 player_eff, qb_rush, qb_pass, qb_td_proven, rb_td_proven,
                 team_prior=None, team_of=None, carry_hist=None,
                 rz_use=None, route_pct=None, route_full=None,
                 half_life=None):
    """Projections for every active skill player in `week`. No week-`week` data used."""
    _steady_up = set()   # KT_STEADY risers (TRIM_EXEMPT_STEADY)
    if LG_TD_K and week > 1:
        ag_ = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        for q_, wks_ in player_eff.items():
            p_ = pos.get(q_)
            for w_, c_ in wks_.items():
                if 0 < w_ < week and p_:
                    a_ = ag_[p_]; a_[0] += c_.get("tgt", 0.0); a_[1] += c_.get("rec_td", 0.0)
                    a_[2] += c_.get("car", 0.0); a_[3] += c_.get("rush_td", 0.0)
        eff = {p_: dict(v_) for p_, v_ in eff.items()}
        for p_, a_ in ag_.items():
            if p_ in eff:
                if a_[0]:
                    eff[p_]["tdpt"] = blend(a_[1] / a_[0], a_[0], eff[p_]["tdpt"], LG_TD_K)
                if a_[2]:
                    eff[p_]["tdpc"] = blend(a_[3] / a_[2], a_[2], eff[p_]["tdpc"], LG_TD_K)
    if LG_CATCH_K and week > 1:
        ag_ = collections.defaultdict(lambda: [0.0, 0.0])
        for q_, wks_ in player_eff.items():
            for w_, c_ in wks_.items():
                if 0 < w_ < week and pos.get(q_) in eff:
                    ag_[pos[q_]][0] += c_.get("tgt", 0.0); ag_[pos[q_]][1] += c_.get("rec", 0.0)
        eff = {p_: dict(v_) for p_, v_ in eff.items()}
        for p_, (t_, r_) in ag_.items():
            if t_ and eff[p_].get("catch"):
                new_ = blend(r_ / t_, t_, eff[p_]["catch"], LG_CATCH_K)
                eff[p_]["catch_r"] = new_ / eff[p_]["catch"] if LG_CATCH_HIST else 1.0
                eff[p_]["catch"] = new_
    if half_life is None:            # read at call time, so --set HALF_LIFE works
        half_life = HALF_LIFE
        if HALF_LIFE_LATE and week >= HALF_LIFE_LATE[0]:
            half_life = HALF_LIFE_LATE[1]
    if INLINE_SLOTS and _INLINE:
        priors = inline_priors(priors, week, active, avail, pos, tgt_cur, car_cur)
    # --- team volume from weeks strictly before `week`
    tv = {}
    # every team playing this week gets an entry, even with NO history -- in
    # week 1 there is none, and blend() with n=0 correctly returns the league
    # mean. Building tv only from teams with history silently projected nobody.
    for (tm, wk) in games:
        if wk == week:
            tv.setdefault(tm, [])
    for (tm, wk), r in teams_cur.items():
        if wk >= week:
            continue
        tv.setdefault(tm, []).append(r)
    # in-season league rates (LG_TD_SPLIT_K / LG_EFF_K) -- see the constants
    n_tg = sum(1 for (tm, wk) in teams_cur if wk < week)
    if LG_VOL_K and n_tg:
        cur_tg = [r for (tm, wk), r in teams_cur.items() if wk < week]
        pl = sum(num(r["plays"]) for r in cur_tg) / len(cur_tg)
        pr = sum(num(r["pass_rate"]) for r in cur_tg) / len(cur_tg)
        lg = dict(lg)
        lg["plays"] = blend(pl, n_tg, lg["plays"], LG_VOL_K)
        lg["pass_rate"] = blend(pr, n_tg, lg["pass_rate"], LG_VOL_K)
    # A. A team's run/pass lean depends on who is at quarterback. Minnesota
    # passed on 44% of plays in wks 1-2 of 2026 with Carson Wentz under centre;
    # carrying that forward once Kyler Murray returned projected them as a
    # run team. With TEAM_RATE_STARTER_ONLY the pass rate and QB-rush share are
    # read only from games this week's starter started and stayed in.
    starter_wks = {}
    if TEAM_RATE_STARTER_ONLY and qb_patt is not None:
        best = {}
        for pid, tm in active.items():
            if pos.get(pid) != "QB":
                continue
            if avail is not None and avail.get(pid, 1.0) <= 0:
                continue
            rk = (qb_rank or {}).get(pid, 9)
            if tm not in best or rk < best[tm][0]:
                best[tm] = (rk, pid)
        for tm, (_, pid) in best.items():
            starter_wks[tm] = {w for w, v in qb_patt.get(pid, {}).items()
                               if v >= QB1_MIN_WEEK_SHARE}
    # a backup taking over (NEW_STARTER_GAMES / NEW_STARTER_LG): the team's
    # games NOT started by its regular starter this season
    backup_era = {}
    if (NEW_STARTER_GAMES or NEW_STARTER_LG) and starter_wks:
        team_wks = collections.defaultdict(set)
        for (tm_, wk_) in teams_cur:
            if wk_ < week:
                team_wks[tm_].add(wk_)
        for tm, (_, pid) in best.items():
            # starts BEFORE this week (a backtest's qb_patt already holds this
            # week's actual starter -- live it does not)
            prior_ = {w for w in starter_wks[tm] if w < week}
            if len(prior_) >= (NEW_STARTER_GAMES or 3):
                continue
            starts = {q: {w for w, v in qb_patt.get(q, {}).items()
                          if v >= QB1_MIN_WEEK_SHARE and w in team_wks[tm]}
                      for q, t_ in active.items() if t_ == tm and pos.get(q) == "QB"}
            reg = max(starts, key=lambda q: len(starts[q]), default=None)
            if reg and reg != pid and len(starts[reg]) > len(prior_):
                backup_era[tm] = team_wks[tm] - starts[reg]
    # BACKUP QB STARTING (2026-10-24, Joe: "Huntley at 17.1 seems quite high"):
    # receivers' yards per target and catch rate were earned with the regular
    # starter. A team whose starter this week started under BACKUP_START_FRAC
    # of its games so far (3+ played) gets x BACKUP_EFF_MULT. None = off.
    backup_teams = set()
    if BACKUP_EFF_MULT is not None and starter_wks:
        n_games = collections.Counter(t_ for (t_, w_) in games if w_ < week)
        backup_teams = {tm for tm, sw in starter_wks.items()
                        if n_games.get(tm, 0) >= 3
                        and len({w for w in sw if w < week}) < BACKUP_START_FRAC * n_games[tm]}
    # --- who is OUT this week with a real role, and the team's games without him
    wowy_wk, played_wk = {}, collections.defaultdict(set)
    if WOWY_K_TEAM and team_of:
        for d_ in (tgt_cur, car_cur):
            for pid, wks in d_.items():
                played_wk[pid] |= {w for w in wks if w < week}
        absent = collections.defaultdict(list)
        for pid, t_ in team_of.items():
            if pos.get(pid) not in POSITIONS:
                continue
            if pid in active and (avail is None or avail.get(pid, 1.0) > 0):
                continue
            rec = sorted(played_wk.get(pid, ()))[-2:]
            if not rec:
                continue
            cs_ = sum(car_cur.get(pid, {}).get(w, 0.0) for w in rec) / len(rec)
            if cs_ >= WOWY_MIN_CAR:
                absent[t_].append(pid)
        for tm, abs_ in absent.items():
            wk_ = {int(h["week"]) for h in tv.get(tm, []) if int(h["week"]) < week}
            wk_ = {w for w in wk_ if all(w not in played_wk.get(q, ()) for q in abs_)}
            if wk_:
                wowy_wk[tm] = wk_
    # RETURNING WORKHORSE, TEAM SIDE (2026-10-24, Joe on Saquon: "when he
    # returns [he] should get the full workload"). PHI wk7: McKee's only start
    # (wk6, 78% passing) came without Saquon, as did Hurts' 69% wk5; with Hurts
    # AND Saquon PHI threw 50-58%. Games a returning workhorse back (same test
    # as RETURN_STAR_*) missed count TEAM_RATE_RETURN_W toward the team's pass
    # rate. None = off (every game counts 1).
    ret_abs = collections.defaultdict(set)
    if TEAM_RATE_RETURN_W is not None and RETURN_STAR_SHARE:
        tw_all = collections.defaultdict(list)
        for (tm_, wk_) in games:
            if wk_ < week:
                tw_all[tm_].append(wk_)
        for q, tm_ in active.items():
            if pos.get(q) != "RB" or (avail is not None and avail.get(q, 1.0) <= 0):
                continue
            g_, p_t, p_c, _, _ = priors.get(q, ("no history", 0.0, 0.0, 0, 0))
            if g_ == "no history" or p_c < RETURN_STAR_PRIOR:
                continue
            tw_ = sorted(tw_all.get(tm_, []))
            played = {w for w in set(car_cur.get(q, {})) | set(tgt_cur.get(q, {})) if w < week}
            if not played:
                # a back gone ALL season (Jacobs wk7) would wipe out every game
                # the team has played -- mid-season absences only
                continue
            own = [v for w, v in car_cur.get(q, {}).items() if w < week]
            if not own or blend(sum(own) / len(own), len(own), p_c, 2.0) < RETURN_STAR_SHARE:
                continue
            run = []
            for w in tw_ + [None]:
                if w is not None and w not in played and any(x < w for x in played):
                    run.append(w)
                    continue
                if len(run) >= (RETURN_MIN_MISSED or 2):
                    ret_abs[tm_] |= set(run)
                run = []
    pw_ = collections.defaultdict(dict)      # team -> {week: weight} (PERSON_W)
    if PERSON_W is not None and _PWT:
        tt_ = collections.defaultdict(float)                      # (team, week) -> targets
        for (q_, w_), (t_, n_, p_) in _PWT.items():
            if w_ < week:
                tt_[(t_, w_)] += n_
        own_ = collections.defaultdict(lambda: [0.0, 0.0, 0])     # (team, player) -> targets, team targets, games
        for (q_, w_), (t_, n_, p_) in _PWT.items():
            if w_ < week and p_ in ("WR", "TE") and tt_[(t_, w_)]:
                o_ = own_[(t_, q_)]; o_[0] += n_; o_[1] += tt_[(t_, w_)]; o_[2] += 1
        top_ = collections.defaultdict(list)
        for (t_, q_), (a_, b_, g_) in own_.items():
            if g_ >= 3 and a_ / b_ >= PERSON_SHARE:
                top_[t_].append(q_)
        for t_, qs_ in top_.items():
            now_ = {q_: active.get(q_) == t_ and (avail is None or avail.get(q_, 1.0) > 0) for q_ in qs_}
            for (t2_, w_) in tt_:
                if t2_ == t_:
                    then_ = {q_: _PWT.get((q_, w_), (None,))[0] == t_ for q_ in qs_}
                    if then_ != now_:
                        pw_[t_][w_] = PERSON_W
    team_proj = {}
    _lg_pa = sum(num(h["pass_att"]) for hs_ in tv.values() for h in hs_)
    _lg_ptd = (sum(num(h["pass_td"]) for hs_ in tv.values() for h in hs_) / _lg_pa) if _lg_pa else None
    _wkg = {t_: g_ for (t_, w_), g_ in games.items() if w_ == week}
    _wk_tot = {t_: g_["implied"] + _wkg[g_["opp"]]["implied"] for t_, g_ in _wkg.items() if g_.get("opp") in _wkg}
    _avg_tot = sum(_wk_tot.values()) / len(_wk_tot) if _wk_tot else 0.0
    for tm, hist in tv.items():
        n = len(hist)
        qhist = ([h for h in hist if int(h["week"]) in starter_wks[tm]]
                 if tm in starter_wks else hist)
        if NEW_STARTER_GAMES and backup_era.get(tm):   # a backup took over: the games since
            qhist = [h for h in hist if int(h["week"]) in backup_era[tm]]
        nq = len(qhist)
        # The anchor was the LEAGUE mean for every team, so with two games
        # played Dallas and Cincinnati (36.7 and 37.6 attempts a game in 2025)
        # projected like a 32-attempt league-average offense and every alpha
        # receiver on a pass-heavy team came out low. TEAM_PRIOR_W pulls the
        # anchor toward the team's own last season.
        tpri = (team_prior or {}).get(tm)
        if NEW_STARTER_LG and tm in backup_era:        # last season was another QB's offense
            tpri = None
        pl_anchor = lg["plays"]
        pr_anchor = lg["pass_rate"] if not tpri else (
            TEAM_PRIOR_W_RATE * tpri[1] + (1 - TEAM_PRIOR_W_RATE) * lg["pass_rate"])
        plays = blend(sum(int(h["plays"]) for h in hist) / n if n else 0, n,
                      pl_anchor, K_PLAYS)
        ph = qhist if TEAM_RATE_STARTER_ONLY else hist
        wt_ = [TEAM_RATE_RETURN_W if int(h["week"]) in ret_abs.get(tm, ()) else 1.0 for h in ph]
        if pw_.get(tm):
            wt_ = [w_ * pw_[tm].get(int(h["week"]), 1.0) for w_, h in zip(wt_, ph)]
        obs_pr = (sum(w_ * float(h["pass_rate"]) for w_, h in zip(wt_, ph)) / sum(wt_)
                  if ph and sum(wt_) else 0)
        prate = blend(obs_pr, sum(wt_), pr_anchor, K_PASS_RATE)
        adj = _TEAM_ADJ.get(tm, {})
        if adj.get("pass_rate"):
            prate = adj["pass_rate"]
        if adj.get("plays"):
            plays = adj["plays"]
        qbr_override = adj.get("qb_rush_share")
        # QB rushing is a property of the quarterback, so the league mean is a
        # poor prior: it drags Washington and Philadelphia down toward pocket
        # passers. Use the team's own prior season where we have it.
        qb_prior = (team_qbr_prev or {}).get(tm, lg["qb_rush_share"])
        if NEW_STARTER_LG and tm in backup_era:        # last season's QB runs were another QB's
            qb_prior = lg["qb_rush_share"]
        if QB_OWN_PRIOR and starter_wks and tm in best:   # the starter's own runs (test)
            o_ = _QB_OWN.get(best[tm][1])
            if o_ and o_[1] >= QB_OWN_PRIOR:
                own_ = o_[0] / o_[1]
                if not (QB_OWN_PRIOR_DOWN and own_ > qb_prior):
                    qb_prior = QB_OWN_PRIOR_W * own_ + (1 - QB_OWN_PRIOR_W) * qb_prior
        qh = qhist if TEAM_RATE_STARTER_ONLY else hist
        qbr = blend(sum(float(h["qb_rush_share"]) for h in qh) / len(qh) if qh else 0, len(qh),
                    qb_prior, K_QB_RUSH)
        if qbr_override:
            qbr = qbr_override
        elif WOWY_K_TEAM and tm in wowy_wk:
            hw = [h for h in hist if int(h["week"]) in wowy_wk[tm]]
            ww_ = [TEAM_RATE_RETURN_W if int(h["week"]) in ret_abs.get(tm, ()) else 1.0 for h in hw]
            if hw and sum(ww_):
                n_ = sum(ww_)
                if not adj.get("pass_rate"):      # Joe's pass rate is final (2026-12-24: HOU 65 came out 61.9)
                    prate = (sum(w_ * float(h["pass_rate"]) for w_, h in zip(ww_, hw)) + WOWY_K_TEAM * prate) / (n_ + WOWY_K_TEAM)
                qbr = (n_ * sum(float(h["qb_rush_share"]) for h in hw) / n_ + WOWY_K_TEAM * qbr) / (n_ + WOWY_K_TEAM)
        g = games.get((tm, week))
        dev_ = prate - lg["pass_rate"]          # GS_PASS_ID / GS_RUSH_ID team type
        # Joe's pass rate (Teams tab) is the FINAL rate for the game (2026-12-09, Joe: "how am I supposed to know
        # there is a model cut of Goff's attempts"): no weather / game-script / QB-style / expected-game moves after it
        gx = None if adj.get("pass_rate") else g
        if gx and WX_SMOOTH:
            prate -= WIND_PASS_PENALTY * min(max((g["wind"] - WX_SMOOTH[0]) / (WX_SMOOTH[1] - WX_SMOOTH[0]), 0.0), 1.0)
        elif gx and g["wind"] >= WIND_THRESHOLD:
            prate -= WIND_PASS_PENALTY
        if gx and WIND20_RATE and g["wind"] >= 20:          # 20+ mph: an extra pass-rate cut (test)
            prate -= WIND20_RATE
        if gx and RAIN_RATE and (g.get("rain") or 0.0) >= RAIN_RATE[0]:   # heavy rain: fewer dropbacks (test)
            prate -= RAIN_RATE[1] if (g.get("margin") or 0.0) > 0 or len(RAIN_RATE) < 3 else RAIN_RATE[2]
        dropbacks = plays * prate
        if GS_PASS_ID is not None and gx and "margin" in g:
            dropbacks *= min(max(1 + g["margin"] * (GS_PASS_BASE + GS_PASS_ID * dev_), 0.8), 1.2)
        sack_ = lg["sack_rate"]
        if SACK_OWN_K and qhist:
            sk_ = sum(num(h["sacks"]) for h in qhist)
            db_ = sum(num(h["dropbacks"]) for h in qhist)
            if db_:
                sack_ = blend(sk_ / db_, db_, lg["sack_rate"], SACK_OWN_K)
        pass_att = dropbacks * (1 - sack_)
        rush_att = plays * (1 - prate)
        if tm in _DEBUG_TEAMS:
            print(f"  [team {tm}] plays {plays:.1f}  pass rate {prate:.3f}  dropbacks {dropbacks:.1f}  "
                  f"sack rate {sack_:.3f}  pass att {pass_att:.1f}")
        # GAME SCRIPT on the RUN side only: a team expected to trail runs less
        # (and one expected to lead, more), without inventing extra pass
        # attempts (a run<->pass shift was tested: worse -- TESTED_SETTINGS.md).
        if GS_RUSH and gx and "margin" in g:
            gs_ = GS_RUSH * (max(0.0, 1 - GS_RUSH_ID * max(dev_, 0.0)) if GS_RUSH_ID is not None else 1.0)
            rush_att *= max(0.6, 1 + gs_ * g["margin"])
        tds = imp_to_td(g["implied"]) if g else lg["plays"] * 0 + 2.4
        if IMP_TD_FLOOR and g:
            tds = max(tds, IMP_TD_FLOOR * g["implied"])
        if TEAM_TD_OWN_W and n:
            own_td = sum(num(h["total_td"]) for h in hist) / n
            tds += TEAM_TD_OWN_W * n / (n + TEAM_TD_OWN_K) * (own_td - tds)
        _blow = 0.0
        if BLOWOUT_W and g and g.get("margin", 0.0) > BLOWOUT_MIN:
            _blow = min(BLOWOUT_W * (g["margin"] - BLOWOUT_MIN) / 10.0, 0.3)
        if (TEAM_RZ_TRIP_W or TEAM_RZ_CONV_W) and _RZ_YEAR:
            cur_ = [x for x in _TEAM_RZ.get((_RZ_YEAR, tm), []) if x[0] < week]
            old_ = _TEAM_RZ.get((_RZ_YEAR - 1, tm), [])
            tr_ = sum(x[1] for x in cur_) + 0.5 * sum(x[1] for x in old_)
            tt_ = sum(x[2] for x in cur_) + 0.5 * sum(x[2] for x in old_)
            gm_ = len(cur_) + 0.5 * len(old_)
            f_ = 1.0
            if TEAM_RZ_TRIP_W:
                f_ *= 1 + TEAM_RZ_TRIP_W * ((tr_ + 4 * _RZ_LG[0]) / (gm_ + 4) / _RZ_LG[0] - 1)
            if TEAM_RZ_CONV_W:
                f_ *= 1 + TEAM_RZ_CONV_W * ((tt_ + 30 * _RZ_LG[1]) / (tr_ + 30) / _RZ_LG[1] - 1)
            tds *= min(max(f_, 0.8), 1.25)
        # The docstring always said touchdowns split pass/rush by the projected
        # PASS RATE; the code used one league ratio for every team, so Dallas
        # and a run-first team got the same passing-TD share -- and game script
        # changed run volume without touching the rushing-TD share.
        ptf = lg["pass_td_frac"]
        if TD_SPLIT_SLOPE:
            ptf = min(max(ptf + TD_SPLIT_SLOPE * (prate - lg["pass_rate"]), 0.35), 0.85)
        if TEAM_TD_SPLIT_K and hist:                  # the team's own split this season (test)
            ww_ = {int(h["week"]): pw_.get(tm, {}).get(int(h["week"]), 1.0) for h in hist}
            p_ = sum(ww_[int(h["week"])] * num(h["pass_td"]) for h in hist)
            a_ = p_ + sum(ww_[int(h["week"])] * num(h["rush_td"]) for h in hist)
            pv_ = _TEAM_TD_PREV.get(tm)
            if TEAM_TD_SPLIT_PREV and pv_:
                p_ += TEAM_TD_SPLIT_PREV * pv_[0]; a_ += TEAM_TD_SPLIT_PREV * pv_[1]
            own_ = (p_ + TEAM_TD_SPLIT_K * ptf) / (a_ + TEAM_TD_SPLIT_K)
            if TEAM_TD_SPLIT_CAP is not None:
                own_ = ptf + min(max(own_ - ptf, -TEAM_TD_SPLIT_CAP), TEAM_TD_SPLIT_CAP)
            ptf = min(max(own_, 0.35), 0.85)
        team_proj[tm] = {
            "plays": plays,
            "targets": pass_att * tgt_per_att,
            "pass_att": pass_att,
            "nonqb_rush": rush_att * (1 - qbr * QB_RUSH_MULT),
            "qb_rush": rush_att * qbr * QB_RUSH_MULT,
            "pass_td": tds * ptf,
            "rush_td": tds * (1 - ptf) * (1 - lg["qb_rush_td_frac"]),
            # the 21% of rushing TDs taken OUT of the backfield belongs to QBs
            "qb_rush_td": tds * (1 - ptf) * lg["qb_rush_td_frac"],
            "sack_rate": sack_,      # for the Teams tab's model pass rate (2026-12-18: SEA 46 entered, shown 45)
        }
        if TD_TOTAL_W and tm in _wk_tot and _avg_tot:
            tp_ = team_proj[tm]
            x_ = TD_TOTAL_W * (_wk_tot[tm] / _avg_tot - 1)
            if TD_TOTAL_SIDE == "both":
                ks_ = ("pass_td", "rush_td", "qb_rush_td")
            elif TD_TOTAL_SIDE == "rush" or x_ > 0:          # "split": a rise goes to rushing TDs
                ks_ = ("rush_td", "qb_rush_td")
            else:                                            # "split": a cut comes off passing TDs
                ks_ = ("pass_td",)
            d_ = tds * x_
            pool_ = sum(tp_[k_] for k_ in ks_)
            if pool_ > 0:
                for k_ in ks_:
                    tp_[k_] = max(tp_[k_] + d_ * tp_[k_] / pool_, 0.0)
            if tm in _DEBUG_TEAMS:
                print(f"  [team {tm}] TDs: implied {g['implied'] if g else 0:.1f} -> {tds:.2f} TDs, pass share {ptf:.2f}; "
                      f"game total {_wk_tot[tm]:.1f} vs week avg {_avg_tot:.1f} -> {d_:+.2f} TDs on {'/'.join(ks_)}; "
                      f"now pass {tp_['pass_td']:.2f}, RB rush {tp_['rush_td']:.2f}, QB rush {tp_['qb_rush_td']:.2f}")
        if _blow:
            d_ = team_proj[tm]["pass_td"] * _blow
            team_proj[tm]["pass_td"] -= d_
            team_proj[tm]["rush_td"] += d_
        if QB_PTD_W and qhist and _lg_ptd:
            qs_ = sorted(qhist, key=lambda h: int(h["week"]))
            wt_ = [(0.5 ** ((len(qs_) - 1 - i) / QB_PTD_HL)) if QB_PTD_HL else 1.0 for i in range(len(qs_))]
            a_ = sum(w_ * num(h["pass_att"]) for w_, h in zip(wt_, qs_))
            t_ = sum(w_ * num(h["pass_td"]) for w_, h in zip(wt_, qs_))
            if a_ > 0:
                r_ = (t_ + QB_PTD_K * _lg_ptd) / (a_ + QB_PTD_K)
                f_ = min(max(1 + QB_PTD_W * (r_ / _lg_ptd - 1), 0.7), 1.4)
                tp_ = team_proj[tm]
                d_ = tp_["pass_td"] * (f_ - 1)
                tp_["pass_td"] += d_
                if QB_PTD_SHIFT:
                    pool_ = tp_["rush_td"] + tp_["qb_rush_td"]
                    if pool_ > 0:
                        k_ = max(pool_ - d_, 0.0) / pool_
                        tp_["rush_td"] *= k_
                        tp_["qb_rush_td"] *= k_
        if adj.get("pass_td") is not None:     # Joe's Pass TD % (Teams tab) -- final, after every TD step (2026-12-10)
            tp_ = team_proj[tm]
            all_ = tp_["pass_td"] + tp_["rush_td"] + tp_["qb_rush_td"]
            r_ = tp_["rush_td"] + tp_["qb_rush_td"]
            qf_ = tp_["qb_rush_td"] / r_ if r_ else lg["qb_rush_td_frac"]
            tp_["pass_td"] = all_ * adj["pass_td"]
            tp_["rush_td"] = all_ * (1 - adj["pass_td"]) * (1 - qf_)
            tp_["qb_rush_td"] = all_ * (1 - adj["pass_td"]) * qf_
            if tm in _DEBUG_TEAMS:
                print(f"  [team {tm}] Pass TD % (sheet) {adj['pass_td']:.0%}: pass {tp_['pass_td']:.2f}, "
                      f"RB rush {tp_['rush_td']:.2f}, QB rush {tp_['qb_rush_td']:.2f}")


    # --- game-level plays (PLAYS_TOTAL_W)
    _STAT_VOL.clear()
    if PLAYS_TOTAL_W:
        wk_games = {tm: g for (tm, wk), g in games.items() if wk == week}
        tot = {tm: g["implied"] + wk_games[g["opp"]]["implied"]
               for tm, g in wk_games.items() if g.get("opp") in wk_games}
        avg_tot = sum(tot.values()) / len(tot) if tot else 0.0
        base = {tm: tp["plays"] for tm, tp in team_proj.items()}
        for tm, tp in team_proj.items():
            g = wk_games.get(tm)
            if not g or not base[tm]:
                continue
            if _TEAM_ADJ.get(tm, {}).get("plays"):     # Joe's plays call already is this game's plays (2026-12-09:
                continue                                # MIN 61 came out 59 after the low-total cut)
            new = base[tm]
            if tm in tot and avg_tot:
                d_ = PLAYS_TOTAL_W * (tot[tm] / avg_tot - 1)
                if PLAYS_TOTAL_CAP is not None:
                    d_ = min(max(d_, -PLAYS_TOTAL_CAP), PLAYS_TOTAL_CAP)
                if PLAYS_TOTAL_LOWCAP is not None:            # limit only the LOW-total cut (test)
                    d_ = max(d_, -PLAYS_TOTAL_LOWCAP)
                new *= 1 + d_
            f_ = new / base[tm]
            if tm in tot and avg_tot and not _TEAM_ADJ.get(tm, {}).get("plays"):
                _STAT_VOL[tm] = (tot[tm] / avg_tot, f_)
            fr_ = f_
            if PLAYS_TOTAL_RUN_W is not None and tm in tot and avg_tot:
                fr_ = 1 + PLAYS_TOTAL_RUN_W * (tot[tm] / avg_tot - 1)
            ps_, rs_ = tp["pass_att"], tp["nonqb_rush"] + tp["qb_rush"]
            if _TEAM_ADJ.get(tm, {}).get("pass_rate") and ps_ + rs_:   # Joe's rate: same plays, his mix
                f_ = fr_ = (f_ * ps_ + fr_ * rs_) / (ps_ + rs_)
            for k in ("targets", "pass_att"):
                tp[k] *= f_
            for k in ("nonqb_rush", "qb_rush"):
                tp[k] *= fr_
            # plays: each side moved by its own factor (the same as before when fr_ == f_)
            tp["plays"] *= (f_ * ps_ + fr_ * rs_) / (ps_ + rs_) if ps_ + rs_ else f_

    # --- TEAM EXCEPTION LIST (TEAMX): pass share moved by the team's repeated misses
    _TEAMX_RAW.clear()
    for tm, tp in team_proj.items():
        r_ = tp["nonqb_rush"] + tp["qb_rush"]
        n_ = tp["pass_att"] + r_
        if n_ <= 0 or tp["pass_att"] <= 0:
            continue
        s_ = tp["pass_att"] / n_
        _TEAMX_RAW[tm] = s_
        d_ = _TEAMX_ADJ.get(tm)
        if d_ and not _TEAM_ADJ.get(tm, {}).get("pass_rate") and r_ > 0:
            s2 = min(max(s_ + d_, 0.35), 0.80)
            fp_ = s2 / s_
            fr_ = (1 - s2) * n_ / r_
            for k in ("pass_att", "targets"):
                tp[k] *= fp_
            for k in ("nonqb_rush", "qb_rush"):
                tp[k] *= fr_

    for tm in _DEBUG_TEAMS & set(team_proj):
        print(f"  [team {tm}] after total / team exception list: pass att {team_proj[tm]['pass_att']:.1f}  "
              f"targets {team_proj[tm]['targets']:.1f}  plays {team_proj[tm]['plays']:.1f}")

    _FILL_W.clear()
    # --- same-lineup weeks (SAME_LINEUP_POS): which past weeks of each player
    # were played with this week's bigger-role teammates on the field
    lineup_keep = {}
    if SAME_LINEUP_POS:
        role = {}
        for pid, tm in active.items():
            po = pos.get(pid)
            if po not in SAME_LINEUP_POS or tm not in team_proj:
                continue
            if avail is not None and avail.get(pid, 1.0) <= 0:
                continue
            g_, p_t, p_c, _, _ = priors.get(pid, ("no history", 0.0, 0.0, 0, 0))
            series, pri, kk = ((car_cur, p_c, _k_car(g_)) if po == "RB"
                               else (tgt_cur, p_t, _k_tgt(g_)))
            o_, n_ = recent_mean(series.get(pid, {}), week, half_life, _EXIT_W.get(pid))
            role[pid] = (tm, po, blend(o_, n_, pri, kk))
        for pid, (tm, po, r_) in role.items():
            mates = [q for q, (t2, p2, r2) in role.items()
                     if q != pid and t2 == tm and p2 == po and r2 >= SAME_LINEUP_MIN]
            weeks = set(tgt_cur.get(pid, {})) | set(car_cur.get(pid, {}))
            bigger = [q for q in mates if role[q][2] >= r_]
            if not bigger:
                continue
            fac = {}
            for w in weeks:
                if w >= week:
                    continue
                m_ = 1.0
                for q in bigger:
                    if not (w in tgt_cur.get(q, {}) or w in car_cur.get(q, {})):
                        m_ *= max(1.0 - role[q][2], 0.2)
                if m_ < 1.0:
                    fac[w] = m_
            if fac:
                lineup_keep[pid] = ("deflate", fac)

    if SL_RB:
        role = {}
        for pid, tm in active.items():
            if pos.get(pid) != "RB" or tm not in team_proj or (avail is not None and avail.get(pid, 1.0) <= 0):
                continue
            g_, p_t, p_c, _, _ = priors.get(pid, ("no history", 0.0, 0.0, 0, 0))
            o_, n_ = recent_mean(car_cur.get(pid, {}), week, half_life, _EXIT_W.get(pid))
            role[pid] = (tm, blend(o_, n_, p_c, _k_car(g_)))
        on_ = lambda q, w: w in tgt_cur.get(q, {}) or w in car_cur.get(q, {})
        for pid, (tm, r_) in role.items():
            fac = {}
            for q, (t2, r2) in role.items():
                if q == pid or t2 != tm or r2 < max(r_, SAME_LINEUP_MIN):
                    continue
                for w in set(tgt_cur.get(pid, {})) | set(car_cur.get(pid, {})):
                    if w >= week or on_(q, w):
                        continue
                    fac[w] = fac.get(w, 1.0) * max(1.0 - SL_RB * r2, 0.2)
            if fac:
                lineup_keep[pid] = ("deflate", fac)

    tgt_keep = {}
    if SAME_LINEUP_XTGT:
        mn_x, mode_x = SAME_LINEUP_XTGT[0], SAME_LINEUP_XTGT[1]
        w_x = SAME_LINEUP_XTGT[2] if len(SAME_LINEUP_XTGT) > 2 else 0.25
        trole = {}
        for pid, tm in active.items():
            po = pos.get(pid)
            if po not in ("WR", "TE", "RB") or tm not in team_proj:
                continue
            if avail is not None and avail.get(pid, 1.0) <= 0:
                continue
            g_, p_t, _, _, _ = priors.get(pid, ("no history", 0.0, 0.0, 0, 0))
            o_, n_ = recent_mean(tgt_cur.get(pid, {}), week, half_life, _EXIT_W.get(pid))
            trole[pid] = (tm, po, blend(o_, n_, p_t, _k_tgt(g_)))
        for pid, (tm, po, r_) in trole.items():
            if po not in SAME_LINEUP_XTGT_POS:
                continue
            mates = [q for q, (t2, p2, r2) in trole.items() if q != pid and t2 == tm and r2 >= mn_x
                     and (mode_x in ("all", "match") or r2 >= r_)]
            mates = [q for q in mates if not (po in SAME_LINEUP_POS and trole[q][1] == po and trole[q][2] >= r_
                                              and pid in lineup_keep)]
            fac = {}
            for w in tgt_cur.get(pid, {}):
                if w >= week:
                    continue
                m_ = 1.0
                for q in mates:
                    if not (w in tgt_cur.get(q, {}) or w in car_cur.get(q, {})):
                        m_ *= w_x if mode_x == "match" else max(1.0 - trole[q][2], 0.2)
                if m_ < 1.0:
                    fac[w] = max(m_, w_x) if mode_x == "match" else m_
            if fac:
                tgt_keep[pid] = (mode_x, fac)
                if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                    print(f"  [debug {pid}] same lineup (targets): " + ", ".join(f"wk{w} x{f:.2f}" for w, f in sorted(fac.items())))

    # --- returning players (RETURN_DEFLATE): teammates' games without him.
    # Zero games this season (Jacobs wk7 2026): every teammate week. With
    # RETURN_MIN_MISSED, also a MID-season absence of that many straight team
    # games after he had played: only the weeks inside the absence.
    ret_fac = {}   # pid -> {week: factor}, for the route model too
    wh_ret = {}    # WH_RETURN workhorses back -> last-season carry share
    if RETURN_DEFLATE:
        team_wks = collections.defaultdict(list)
        if isinstance(games, dict):
            for (tm_, wk_) in games:
                if wk_ < week:
                    team_wks[tm_].append(wk_)
        for q, tm in active.items():
            po = pos.get(q)
            if po not in RETURN_POS or tm not in team_proj:
                continue
            if avail is not None and avail.get(q, 1.0) <= 0:
                continue
            tw = sorted(team_wks.get(tm, []))
            sh_q = car_cur.get(q, {}) if po == "RB" else tgt_cur.get(q, {})
            played = {w for w in set(tgt_cur.get(q, {})) | set(car_cur.get(q, {})) if w < week}
            g_, p_t, p_c, _, _ = priors.get(q, ("no history", 0.0, 0.0, 0, 0))
            pri = p_c if po == "RB" else p_t
            wh = workhorse_return(q, tm, played, tw) if (WH_RETURN and po == "RB") else None
            if wh:
                gone, role_q = wh[0], wh[1] or pri
                wh_ret[q] = role_q
            elif not played:
                if len(tw) < RETURN_MIN_TEAM_GAMES or g_ == "no history":
                    continue
                gone, role_q = set(tw), pri
            else:
                if not RETURN_MIN_MISSED:
                    continue
                gone, run = set(), []
                for w in tw + [None]:
                    if w is not None and w not in played and any(x < w for x in played):
                        run.append(w)
                        continue
                    if len(run) >= RETURN_MIN_MISSED:
                        gone |= set(run)
                    run = []
                if not gone:
                    continue
                own = [v for w, v in sh_q.items() if w < week]
                role_q = blend(sum(own) / len(own), len(own), pri, 2.0) if own else pri
            if role_q < RETURN_MIN_SHARE:
                continue
            str_ = WH_RETURN if wh else RETURN_DEFLATE if not played else (
                RETURN_STAR_DEFLATE if RETURN_STAR_SHARE and role_q >= RETURN_STAR_SHARE and pri >= RETURN_STAR_PRIOR
                else RETURN_MID_DEFLATE)
            if not wh and po == "RB" and RETURN_OUT_DEFLATE is not None:
                # did his top fill-in outscore him? (latest absence's start)
                tw_g = [w for w in tw if w <= max(gone)]
                k_ = len(tw_g) - 1
                while k_ > 0 and tw_g[k_ - 1] in gone:
                    k_ -= 1
                ref_, bf_ = _returner_ref(q, played, tw_g[k_])
                fp_ = _fill_in_pts(q, tm, gone)
                pv_ = _WH_PREV.get(q)
                proven_ = bool(pv_) and pv_[2] >= WH_MIN_G and pv_[0] >= WH_PRIOR
                took_ = (_fill_in_took_job(q, tm, gone, bf_) if WH_FILL_MODE else
                         (ref_ is not None and fp_ is not None and fp_ > ref_ + WH_MARGIN))
                if took_ and not (RETURN_OUT_UNPROVEN and proven_):
                    str_ = RETURN_OUT_DEFLATE
            settled_ = None
            if RETURN_SETTLED and po == "RB" and played and gone:
                since_ = [w for w in played if w > max(gone)]
                if len(since_) >= RETURN_SETTLED[0]:
                    sh_ = []
                    for w in since_:
                        rb_ = sum(car_cur.get(x, {}).get(w, 0.0) for x, t3 in active.items() if t3 == tm and pos.get(x) == "RB")
                        if rb_ > 0:
                            sh_.append(car_cur.get(q, {}).get(w, 0.0) / rb_)
                    if sh_ and sum(sh_) / len(sh_) >= RETURN_SETTLED_LEAD:
                        str_ = max(str_, RETURN_SETTLED[1])
                        settled_ = RETURN_SETTLED[2]
            # a returner with a workload number on the review sheet gives back
            # only that part of his old role (2026-10-29, Charbonnet wk8 at 50%:
            # Wilson's games were still cut as if he took all 42% back). "N only"
            # is applied after this, so it keeps teammates as they are.
            m_q = 1.0 if avail is None else avail.get(q, 1.0)
            f_q = max(1.0 - str_ * role_q * m_q, 0.2)
            for pid, t2 in active.items():
                if pid == q or t2 != tm or pos.get(pid) != po:
                    continue
                fac = dict(lineup_keep.get(pid, ("deflate", {}))[1])
                for w in set(tgt_cur.get(pid, {})) | set(car_cur.get(pid, {})):
                    if w < week and w in gone:
                        fac[w] = fac.get(w, 1.0) * f_q
                        ret_fac.setdefault(pid, {})[w] = ret_fac.get(pid, {}).get(w, 1.0) * f_q
                        if settled_ is not None and settled_ < 1.0 and any(
                                w2 > max(gone) for w2 in car_cur.get(pid, {}) if w2 < week):
                            _FILL_W.setdefault(pid, {})[w] = settled_
                lineup_keep[pid] = ("deflate", fac)

    # --- pass 1: raw blended shares
    raw = {}
    role_last = {}
    m_of = {}
    for pid, tm in active.items():
        if tm not in team_proj or pos.get(pid) not in eff:
            continue
        group, pri_t, pri_c, n_pt, n_pc = priors.get(
            pid, ("no history", 0.0, 0.0, 0, 0))
        po_r = pos.get(pid)
        if ROLE_PROMO and group == "same team" and po_r in ROLE_PROMO_POS and pid in _ROLE_PREV[0]:
            rk_, sh_, sl_ = _ROLE_PREV
            mine_ = sh_[pid]
            def _key(q):
                if q in sh_:
                    return sh_[q]
                v_ = priors.get(q)
                return (v_[2] if po_r == "RB" else v_[1]) if v_ else 0.0
            if ROLE_PROMO_WHO == "roster":
                pool_ = {q for q, t2 in _ROLE_TEAM_CUR.items() if t2 == tm} | {q for q, t2 in active.items() if t2 == tm}
            elif ROLE_PROMO_WHO == "recent":
                pool_ = {q for q, t2 in active.items() if t2 == tm}
                pool_ |= {q for q, t2 in _ROLE_TEAM_CUR.items() if t2 == tm and any(
                    week - 3 <= w_ < week for w_ in set(tgt_cur.get(q, {})) | set(car_cur.get(q, {})))}
            else:
                pool_ = {q for q, t2 in active.items() if t2 == tm}
            new_rk = 1 + sum(1 for q in pool_
                             if q != pid and pos.get(q) == po_r and _key(q) > mine_)
            new_rk = min(new_rk, 6)
            old_rk = rk_[pid]
            if new_rk < old_rk and (po_r, new_rk) in sl_ and (po_r, old_rk) in sl_:
                add_ = ROLE_PROMO * max(0.0, sl_[(po_r, new_rk)] - sl_[(po_r, old_rk)])
                if po_r == "RB":
                    pri_c += add_
                else:
                    pri_t += add_
                if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                    print(f"  [debug {pid}] role promotion: {po_r}{old_rk} last season -> {po_r}{new_rk} "
                          f"this week, prior +{add_:.3f}")
        past_t = [v for w, v in tgt_cur.get(pid, {}).items() if w < week]
        past_c = [v for w, v in car_cur.get(pid, {}).items() if w < week]
        kt = _k_tgt(group) * POS_KT_MULT.get(pos.get(pid), 1.0)
        kc = _k_car(group) * POS_KT_MULT.get((pos.get(pid), "car"), 1.0)
        if group == "changed team" and CHANGED_KT_POS:
            kt *= CHANGED_KT_POS.get(pos.get(pid), 1.0)
        if TURNOVER_KT and group == "same team" and tm in _TURNOVER:
            def _tf(d_):
                lo_, hi_, mu_ = TURNOVER_KT
                if d_ <= lo_:
                    return 1.0
                if d_ >= hi_:
                    return mu_
                return 1.0 + (mu_ - 1.0) * (d_ - lo_) / (hi_ - lo_)
            if pos.get(pid) in TURNOVER_POS:
                kt *= _tf(_TURNOVER[tm][0])
            if TURNOVER_CAR and pos.get(pid) == "RB":
                kc *= _tf(_TURNOVER[tm][1])
        # SHARE PRIOR FADES WITH GAMES (2026-11-14, Joe on Likely, 27% of targets over 8 games,
        # projected 21%: "we should be closer to the target share for the season average now that
        # we are at week 10"). {pos: F}: the prior's weight x F / (F + his games this season).
        # SHARE_PRIOR_FADE_DOWN r: only when his share THIS season is under r x his prior share
        # (a role that shrank -- BTJ 2026; Joe: "I can't imagine after 9 weeks we can't trust this
        # year's role"). Steady and rising players keep the full prior.
        _down_ok = (not SHARE_PRIOR_FADE_DOWN or len(past_t) < 3 or not pri_t
                    or sum(past_t) / len(past_t) < SHARE_PRIOR_FADE_DOWN * pri_t)
        if SHARE_PRIOR_FADE and pos.get(pid) in SHARE_PRIOR_FADE and _down_ok:
            f_ = SHARE_PRIOR_FADE[pos.get(pid)]
            kt *= f_ / (f_ + len(past_t))
            kc *= f_ / (f_ + len(past_c))
        # TARGETED FADE (2026-11-14, Joe: "it looks like there was some positives. why not use
        # those?"): fade the share prior only for the groups where the all-player fade helped --
        # FADE_GROUPS = {"new": F, "WR_down": F, "RB_up": F}; down/up = this season's share vs his
        # prior below FADE_DOWN_R / above FADE_UP_R (3+ games). Chosen AFTER seeing the group table.
        if FADE_GROUPS and len(past_t) + len(past_c) > 0:
            po_ = pos.get(pid)
            cur_t = sum(past_t) / len(past_t) if past_t else 0.0
            cur_c = sum(past_c) / len(past_c) if past_c else 0.0
            f_ = None
            if group == "no history" and "new" in FADE_GROUPS:
                f_ = FADE_GROUPS["new"]
            elif po_ == "WR" and "WR_down" in FADE_GROUPS and len(past_t) >= 3 and pri_t                     and cur_t < FADE_DOWN_R * pri_t:
                f_ = FADE_GROUPS["WR_down"]
            elif po_ == "RB" and "RB_up" in FADE_GROUPS and len(past_c) >= 3 and pri_c                     and cur_c > FADE_UP_R * pri_c:
                f_ = FADE_GROUPS["RB_up"]
            if f_ is not None:
                kt *= f_ / (f_ + len(past_t))
                kc *= f_ / (f_ + len(past_c))
        # RISERS (2026-11-17, Joe: find what would NATURALLY get the WR boosts / trims). Raw model,
        # WRs projected 24%+ of team targets: share UP 4+ pts on last season -> projected 28.2%,
        # actual 26.4% (2024 -2.2, 2025 -0.8, 2026 -3.5 pts); steady -> 28.0 / 27.9. A jump in share
        # half-holds, so a riser's last-season prior gets more weight: kt x RISER_KT[0] when this
        # season's mean share (3+ games) is RISER_KT[1]+ above the prior. RISER_POS / RISER_SAME_TEAM.
        if KT_EARLY and week <= KT_EARLY[0]:
            kt *= KT_EARLY[1]
            kc *= KT_EARLY[1]
        if KT_STEADY and pos.get(pid) in KT_STEADY_POS and len(past_t) >= KT_STEADY[0] and pri_t > 0:
            mg_s, fr_s, gap_s, mu_s = KT_STEADY
            up_ = sum(v >= pri_t + gap_s for v in past_t) / len(past_t)
            dn_ = sum(v <= pri_t - gap_s for v in past_t) / len(past_t)
            if up_ >= fr_s or (KT_STEADY_DOWN and dn_ >= fr_s):
                kt *= mu_s
                if up_ >= fr_s:
                    _steady_up.add(pid)
                if KT_STEADY_FAST and sum(v >= pri_t + KT_STEADY_FAST[0] for v in past_t) / len(past_t) >= fr_s:
                    ok_eff = True
                    if KT_STEADY_FAST_YPT:
                        cs_ = [c_ for w_, c_ in (player_eff.get(pid) or {}).items() if 0 < w_ < week]
                        tg_ = sum(c_.get("tgt", 0.0) for c_ in cs_)
                        ypt_ = sum(c_.get("rec_yds", 0.0) for c_ in cs_) / tg_ if tg_ else 0.0
                        ok_eff = ypt_ >= KT_STEADY_FAST_YPT
                        if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                            print(f"  [debug {pid}] steady fast: {ypt_:.2f} yds/target this season (need {KT_STEADY_FAST_YPT})")
                    if ok_eff:
                        kt *= KT_STEADY_FAST[1]
                if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                    print(f"  [debug {pid}] steady change: up {up_:.2f} down {dn_:.2f} of {len(past_t)} g -> kt x {mu_s}")
        if RISER_KT and pos.get(pid) in RISER_POS and len(past_t) >= 3 and pri_t > 0 \
                and (group == "same team" or not RISER_SAME_TEAM) \
                and sum(past_t) / len(past_t) >= max(pri_t + RISER_KT[1], RISER_MIN):
            kt *= RISER_KT[0]
        # availability scales the share BEFORE normalisation, so a removed
        # player's touches are handed to his teammates rather than vanishing
        m = 1.0 if avail is None else avail.get(pid, 1.0)
        if m <= 0:
            continue
        m_of[pid] = m
        if TRADE_MULT and _TEAM_WEEK:
            tw_ = sorted((w_, t_) for (p_, w_), t_ in _TEAM_WEEK.get(pid, {}).items() if w_ < week)                 if isinstance(_TEAM_WEEK.get(pid), dict) else []
            if tw_ and any(t_ != tm for _, t_ in tw_):
                n_new = sum(1 for _, t_ in tw_ if t_ == tm)
                if tw_[-1][1] != tm:
                    m *= TRADE_MULT[0]
                elif n_new == 1 and len(TRADE_MULT) > 1:
                    m *= TRADE_MULT[1]
        # NEW TEAM, NO GAMES YET (2026-10-24, Joe on David Sills, TB wk7: "4.9
        # seems kinda high for a guy who is likely not to see much work"): a
        # player on a new team who has not played for anyone this season kept
        # his OLD team's share (Sills: 10% of ATL's 2025 targets). TRADE_MULT
        # only caught moves made THIS season. x NEW_TEAM_MULT. None = off.
        if NEW_TEAM_MULT is not None and new_team_no_games(
                pid, tm, past_t or past_c, sum(1 for (t_, w_) in games if t_ == tm and w_ < week)):
            m *= NEW_TEAM_MULT
        if DEPTH_DEMOTE and _DEPTH_FLAG.get((pid, week)) == "demoted":
            m *= DEPTH_DEMOTE.get(pos.get(pid), 1.0)
        st_, sc_ = tgt_cur.get(pid, {}), car_cur.get(pid, {})
        if route_pct is not None and ROUTE_LEAD_TGT and pos.get(pid) in SNAP_LEAD_POS:
            rp = route_pct.get(pid) or {}
            seen = route_lead_weeks(pid, st_, rp, week)
            if seen:
                last_r = rp[max(seen)]
                st_ = {w: (v * min(max((last_r / rp[w]) ** ROUTE_LEAD_TGT, 0.5), 2.0)
                           if w < week and rp.get(w, 0) > 0 else v)
                       for w, v in st_.items()}
        if pid in lineup_keep:
            fac = lineup_keep[pid][1]
            st_ = {w: v * fac.get(w, 1.0) for w, v in st_.items()}
            sc_ = {w: v * fac.get(w, 1.0) for w, v in sc_.items()}
        if pid in tgt_keep and tgt_keep[pid][0] != "match":
            st_ = {w: v * tgt_keep[pid][1].get(w, 1.0) for w, v in st_.items()}
        if DUD_FLOOR:
            # One dud week from an established player should not drag him down
            # as if it were his new role. With a prior backed by DUD_MIN_GAMES+
            # games, a week below DUD_FLOOR x that prior counts only up to the
            # floor. DOWNWARD only -- a breakout is never capped, which is why
            # this is not the rejected PRIOR_GAME_WEIGHT (that slowed both;
            # TESTED_SETTINGS.md).
            # Ja'Marr Chase, wk1 2026: 12% share against a 32% prior.
            # ONE dud is cushioned; repeated duds are believed. If DUD_REPEAT or
            # more of his last 4 games sit below the floor, it is a real role
            # change -- a new alpha, a QB change -- not a bad week.
            def floored(series, pri):
                recent = [v for w, v in sorted(series.items()) if w < week
                          and not ("dud" in EXIT_SKIP and (pid, w) in _EXITS)][-4:]
                if DUD_REPEAT and sum(1 for v in recent if v < DUD_FLOOR * pri) >= DUD_REPEAT:
                    return series
                return {w: max(v, DUD_FLOOR * pri) for w, v in series.items()}
            if n_pt >= DUD_MIN_GAMES and pri_t >= DUD_MIN_SHARE:
                st_ = floored(st_, pri_t)
            if n_pc >= DUD_MIN_GAMES and pri_c >= DUD_MIN_SHARE_CAR:
                sc_ = floored(sc_, pri_c)
        gw_ = _EXIT_W.get(pid)
        gwt_ = gw_
        if pid in tgt_keep and tgt_keep[pid][0] == "match":
            gwt_ = {w: (gw_ or {}).get(w, 1.0) * tgt_keep[pid][1].get(w, 1.0)
                    for w in set(st_) | {k for k in (gw_ or {}) if k != "_exits"}}
            if gw_ and "_exits" in gw_:
                gwt_["_exits"] = gw_["_exits"]
        ot, nt = recent_mean(st_, week, (HALF_LIFE_TGT_POS or {}).get(pos.get(pid), half_life), gwt_)
        gwc_ = gw_
        if pid in _FILL_W:                       # RETURN_SETTLED: a fill-in's old games count less (carries)
            gwc_ = dict(gw_ or {})
            for w, x_ in _FILL_W[pid].items():
                gwc_[w] = gwc_.get(w, 1.0) * x_
        oc, nc = recent_mean(sc_, week, half_life, gwc_)
        part_ = _PRE_PART.get(pid) if PRESEASON_FADE is not None else None
        if part_ and (PRESEASON_FADE_WHO == "all" or group == "no history") and (
                not PRESEASON_FADE_POS or pos.get(pid) in PRESEASON_FADE_POS):
            # the prior is (1 - w) x rest + w x preseason; give the preseason
            # part a weight that shrinks with his games this season
            w_, f_, ps_t, ps_c = part_
            if ps_t is not None and nt > 0:
                wn = w_ * PRESEASON_FADE / (PRESEASON_FADE + nt)
                rest = (pri_t - w_ * f_ * ps_t) / (1 - w_)
                pri_t = (1 - wn) * rest + wn * f_ * ps_t
            if ps_c is not None and nc > 0:
                wn = w_ * PRESEASON_FADE / (PRESEASON_FADE + nc)
                rest = (pri_c - w_ * f_ * ps_c) / (1 - w_)
                pri_c = (1 - wn) * rest + wn * f_ * ps_c
        if ROLE_SHIFT is not None and pos.get(pid) in ROLE_SHIFT_POS and pri_t > 0:
            last_ = [v for w, v in sorted(st_.items()) if w < week][-int(ROLE_SHIFT_L):]
            gap_ = max(ROLE_SHIFT_M * pri_t, ROLE_SHIFT_ABS)
            if max(sum(v < pri_t - gap_ for v in last_),
                   sum(v > pri_t + gap_ for v in last_)) >= ROLE_SHIFT_N:
                kt *= ROLE_SHIFT
        if WH_SELF_K and pid in wh_ret:
            pri_c, kc = max(pri_c, wh_ret[pid]), max(kc, WH_SELF_K)
        raw[pid] = (tm,
                    m * blend(ot, nt, pri_t, kt),
                    m * blend(oc, nc, pri_c, kc))
        if _DEBUG_PIDS and pid in _DEBUG_PIDS:
            print(f"  [debug {pid}] group {group}  m {m:.2f}")
            print(f"     targets: this season {ot:.3f} over {nt} g, prior {pri_t:.3f} (k {kt:.2f}) -> {raw[pid][1]:.3f}")
            print(f"     carries: this season {oc:.3f} over {nc} g, prior {pri_c:.3f} (k {kc:.2f}) -> {raw[pid][2]:.3f}")
            print(f"     weekly tgt shares {dict((w, round(v, 3)) for w, v in sorted(st_.items()) if w < week)}")
            print(f"     weekly car shares {dict((w, round(v, 3)) for w, v in sorted(sc_.items()) if w < week)}")
        if ROLE_W and pos.get(pid) in ROLE_POS:
            last_ = [st_[w_] for w_ in sorted(w_ for w_ in st_ if w_ < week
                     and not ("role" in EXIT_SKIP and (pid, w_) in _EXITS))][-ROLE_N:]
            if len(last_) == ROLE_N:
                role_last[pid] = (m, sum(last_) / ROLE_N, min(last_), max(last_))

    # --- route-based target model (ROUTE_MODEL_W)
    est = {}
    if ROUTE_MODEL_W and route_full is not None:
        lg_tprr = route_full.get("_lg", {})
        rp_of, tprr_of = {}, {}
        for pid, (tm, ts, cs) in raw.items():
            po = pos.get(pid)
            r_ = route_full.get(pid)
            if not r_ or po not in ("RB", "WR", "TE"):
                continue
            # only games still in his history: one he LEFT hurt (dropped from
            # tgt_cur by the exit rules or FULL) must not count here either --
            # Jefferson wk5 2026 averaged in a 6%-of-routes wk3 exit
            kept = tgt_cur.get(pid, {})
            cur = sorted(w for w in r_ if 0 < w < week and w in kept)
            if not cur:
                continue
            cur_rp = route_model_weeks(pid, cur)
            nr = int(ROUTE_RECENT_N)
            rp = sum(r_[w]["route_pct"] for w in cur_rp[-nr:]) / len(cur_rp[-nr:])
            # a returning teammate takes his routes back too (Lloyd ran GB's
            # RB routes all 2026 without Jacobs; 2025 backups saw 1-2 targets)
            if RETURN_ROUTES and pid in ret_fac:
                rp *= sum(ret_fac[pid].get(w, 1.0) for w in cur_rp[-nr:]) / len(cur_rp[-nr:])
            rt = sum(r_[w]["routes"] for w in cur); tg = sum(r_[w]["tgt"] for w in cur)
            if 0 in r_:
                rt += ROUTE_HIST_W * r_[0]["routes"]; tg += ROUTE_HIST_W * r_[0]["tgt"]
            m_ = lg_tprr.get(po, 0.2)
            tprr = (tg + m_ * K_TPRR) / (rt + K_TPRR)
            rp_of[pid], tprr_of[pid] = rp, tprr
        if ROUTE_VAC:
            route_vacancy(rp_of, {p: raw[p][0] for p in rp_of}, pos, route_full, week)
        for pid in rp_of:
            est[pid] = rp_of[pid] * tprr_of[pid] * (m_of.get(pid, 1.0) if ROUTE_MODEL_SHEET else 1.0)
        by_tm = collections.defaultdict(list)
        for pid in est:
            by_tm[raw[pid][0]].append(pid)
        for tm, pids in by_tm.items():
            tot_est = sum(est[p] for p in pids)
            tot_sh = sum(raw[p][1] for p in pids)
            if tot_est <= 0:
                continue
            for p in pids:
                t0, ts0, cs0 = raw[p]
                rm = est[p] / tot_est * tot_sh
                w_ = ROUTE_MODEL_W_POS.get(pos.get(p), ROUTE_MODEL_W)
                raw[p] = (t0, (1 - w_) * ts0 + w_ * rm, cs0)

    # --- sustained role change (ROLE_W): after the route model, so it has the last word
    if ROLE_W and role_last:
        for pid, (m_, avg_, lo_, hi_) in role_last.items():
            tm_, ts_, cs_ = raw[pid]
            base_ = ts_ / m_ if m_ else ts_
            if base_ > 0 and (lo_ >= base_ * (1 + ROLE_MARGIN) or hi_ <= base_ * (1 - ROLE_MARGIN)):
                raw[pid] = (tm_, (1 - ROLE_W) * ts_ + ROLE_W * m_ * avg_, cs_)

    # --- pass 2: RECONCILE. Blending each player independently leaves a team's
    # shares not summing to 1 (measured: 8.8% too many targets league-wide, and
    # up to +47% on individual teams). Normalising restores the identity that
    # every target belongs to exactly one player.
    # VACATED ROLES. An absent player's share used to be handed out purely in
    # proportion to what his teammates already had, so the RB1 soaked up almost
    # all of an absent RB2's work: Jaylen Warren projected 21 carries in wk3
    # 2026 with Rico Dowdle out, having actually had 10 and 11. With VAC_EQ,
    # that fraction of the vacated share is split EVENLY among the same-
    # position players still available -- the next man up takes a real role --
    # and normalisation spreads the rest as before. "Absent" = played for the
    # team in either of the last two weeks and is not in this week's pool.
    miss_wr = collections.defaultdict(float)
    absent_wr_best = collections.defaultdict(float)
    raw_pre = dict(raw)
    if VAC_EQ and team_of:
        vac = collections.defaultdict(float)          # (tm, pos, kind) -> share
        for pid, t_ in team_of.items():
            po = pos.get(pid)
            # a player TRADED away (Downs / Allen IND -> KC / SF, wk10 2026) is in this week's pool,
            # but for his NEW team -- to his old team he is gone, so his share is vacated there too
            # (before: skipped, and plain normalisation handed most of it to Tyler Warren)
            if (pid in raw and raw[pid][0] == t_) or t_ not in team_proj or po not in POSITIONS:
                continue
            if MISS_TEAM_GAMES:              # his team's last N GAMES (byes skipped)
                tw_ = sorted((w for (tm2, w) in teams_cur if tm2 == t_ and w < week),
                             reverse=True)[:int(MISS_TEAM_GAMES)]
            else:
                tw_ = (week - 1, week - 2)
            recent = [w for w in tw_
                      if w in tgt_cur.get(pid, {}) or w in car_cur.get(pid, {})]
            if not recent:
                continue
            g_, p_t, p_c, _, _ = priors.get(pid, ("no history", 0.0, 0.0, 0, 0))
            ot_, nt_ = recent_mean(tgt_cur.get(pid, {}), week, half_life, _EXIT_W.get(pid))
            oc_, nc_ = recent_mean(car_cur.get(pid, {}), week, half_life, _EXIT_W.get(pid))
            vac[(t_, po, "t")] += blend(ot_, nt_, p_t, _k_tgt(g_))
            if po == "WR":
                sh_ = blend(ot_, nt_, p_t, _k_tgt(g_))
                miss_wr[t_] = min(miss_wr[t_] + sh_, 0.6)
                absent_wr_best[t_] = max(absent_wr_best[t_], sh_)
            vac[(t_, po, "c")] += blend(oc_, nc_, p_c, _k_car(g_))
        mates = collections.defaultdict(list)
        for pid, (tm, _, _) in raw.items():
            mates[(tm, pos.get(pid))].append(pid)
        for (tm, po, kind), v in vac.items():
            # a POOL ADD (practice-squad call-up put in by hand) is not the next man up: Joe on Nate
            # Carter, KC wk10 2026, "he is the backup" -- with Walker / Ott out he drew an even half
            # of their carries (11.9 next to Emmett Johnson's 12.3)
            who = [p_ for p_ in mates.get((tm, po), []) if p_ not in _POOL_ADDS] or mates.get((tm, po), [])
            if not who or v <= 0:
                continue
            # "RB.t" / "RB.c" = that position's targets / carries only (2026-11-12: fill-in lead backs
            # 2.2 projected targets vs 3.2 actual 2024, 2.1 / 2.7 2025, 2.2 / 2.4 2026)
            _vp = VAC_EQ_POS or {}
            bump = _vp.get(f"{po}.{kind}", _vp.get(po, VAC_EQ)) * v / len(who)
            for pid in who:
                t0, ts0, cs0 = raw[pid]
                raw[pid] = (t0, ts0 + (bump if kind == "t" else 0.0),
                            cs0 + (bump if kind == "c" else 0.0))
            if VAC_TPRR and kind == "t":
                pool = [p_ for (t2, _), l_ in mates.items() if t2 == tm for p_ in l_]
                wts = {p_: est.get(p_, 0.0) for p_ in pool}
                tw = sum(wts.values())
                if tw > 0:
                    for p_, w_ in wts.items():
                        t0, ts0, cs0 = raw[p_]
                        raw[p_] = (t0, ts0 + VAC_TPRR * v * w_ / tw, cs0)

    tot_t, tot_c = collections.defaultdict(float), collections.defaultdict(float)
    for tm, ts, cs in raw.values():
        tot_t[tm] += ts; tot_c[tm] += cs
    if (OUT_LINEUP_K is not None or OUT_LINEUP_K_CAR is not None) and team_of:
        def _played(q, w):
            return w in tgt_cur.get(q, {}) or w in car_cur.get(q, {})

        def _season_share(q, series):
            v_ = [x for w, x in series.get(q, {}).items() if w < week]
            return (sum(v_) / len(v_), len(v_)) if v_ else (0.0, 0)
        changed = False
        for kind, K_, smin, series in (("t", OUT_LINEUP_K, OUT_STAR_MIN, tgt_cur),
                                       ("c", OUT_LINEUP_K_CAR, OUT_STAR_MIN_CAR, car_cur)):
            if K_ is None:
                continue
            stars_out, stars_in = collections.defaultdict(list), collections.defaultdict(list)
            for q, t_ in team_of.items():
                if pos.get(q) not in POSITIONS or (kind == "c" and pos.get(q) != "RB"):
                    continue
                sh_, g_ = _season_share(q, series)
                if g_ < 2 or sh_ < smin:
                    continue
                if q in raw and raw[q][0] == t_:
                    stars_in[t_].append(q)
                elif t_ in team_proj:
                    stars_out[t_].append(q)
            for pid, (tm, ts, cs) in list(raw.items()):
                if not stars_out.get(tm) or pos.get(pid) not in OUT_LINEUP_POS:
                    continue
                if kind == "c" and pos.get(pid) != "RB":
                    continue
                tot_ = tot_t[tm] if kind == "t" else tot_c[tm]
                if not tot_:
                    continue
                wks = [w for w, x in series.get(pid, {}).items()
                       if w < week and (pid, w) not in _EXITS
                       and all(not _played(q, w) for q in stars_out[tm])
                       and all(_played(q, w) for q in stars_in[tm] if q != pid)]
                if not wks:
                    continue
                m_ = len(wks)
                wo_ = sum(series[pid][w] for w in wks) / m_
                cur_ = (ts if kind == "t" else cs) / tot_
                new_ = (m_ * wo_ + K_ * cur_) / (m_ + K_)
                if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                    print(f"  [debug {pid}] star out ({kind}): {m_} games without, share {wo_:.3f} vs model {cur_:.3f} -> {new_:.3f}")
                raw[pid] = (tm, new_ * tot_, cs) if kind == "t" else (tm, ts, new_ * tot_)
                changed = True
        if changed:
            tot_t, tot_c = collections.defaultdict(float), collections.defaultdict(float)
            for tm, ts, cs in raw.values():
                tot_t[tm] += ts; tot_c[tm] += cs
    # NO TEAM PLAYS ONE BACK (2026-10-24, Joe: "A team never goes into a game
    # with just a single RB. Bijan is a beast, but can't do 100%"). ATL wk7:
    # Brian Robinson out, Herbert / Jam Miller off the depth chart -> Bijan got
    # every RB carry (26.6). 2023-25: a workhorse lead back (60%+ that game)
    # averaged 78% of RB carries, backups 22%; one back with ALL of them in
    # 3.8% of games. When the backs we project leave the lead back more than
    # 1 - RB_MIN_BACKUP of the RB carries, an unnamed backup takes the rest
    # (those carries are not given to anyone we project). None = off.
    if RB_MIN_BACKUP:
        rb_c = collections.defaultdict(list)
        for pid, (tm, ts, cs) in raw.items():
            if pos.get(pid) == "RB" and cs > 0:
                rb_c[tm].append(cs)
        for tm, cl in rb_c.items():
            tot_c[tm] += rb_backup_need(cl)
    # MISS_TD: receivers out -> some passing TDs become rushing TDs
    if MISS_TD:
        for tm_, m_ in miss_wr.items():
            tp = team_proj.get(tm_)
            if tp and m_ > 0:
                d_ = tp["pass_td"] * MISS_TD * m_
                tp["pass_td"] -= d_
                tp["rush_td"] += d_
    # team-WR1s this week and the season calibration for them (TIER_CAL_K)
    tier1, tier_r = set(), None
    if TIER_CAL_K and _TIER_RATIO.get(week):
        t_ = _TIER_RATIO[week]
        tier_r = {k_: blend(t_[k_], t_["n"], 1.0, TIER_CAL_K) for k_ in ("ypt", "catch", "tdpt")}
        best_ = {}
        for pid, (tm, ts, cs) in raw.items():
            if pos.get(pid) == "WR" and (tm not in best_ or ts > best_[tm][0]):
                best_[tm] = (ts, pid)
        tier1 = {v[1] for v in best_.values()}
    # elite target-earners this week (ELITE_TPRR)
    elite_now = set()
    if ELITE_TPRR and route_full is not None:
        for pid in raw:
            r_ = route_full.get(pid)
            if not r_ or pos.get(pid) not in ELITE_POS:
                continue
            cw = sorted(w for w in r_ if 0 < w < week)
            rt = sum(r_[w]["routes"] for w in cw) + (r_[0]["routes"] if 0 in r_ else 0)
            tg = sum(r_[w]["tgt"] for w in cw) + (r_[0]["tgt"] if 0 in r_ else 0)
            cw_rp = [w for w in cw if not ("elite" in EXIT_SKIP and (pid, w) in _EXITS)]
            rps = [r_[w]["route_pct"] for w in cw_rp[-3:]]
            if (rt >= ELITE_MIN_ROUTES and tg / rt >= ELITE_TPRR
                    and (not rps or sum(rps) / len(rps) >= ELITE_MIN_RP)):
                elite_now.add(pid)
    if TIER_CAL_REAL_WR1 and tier1:
        tier1 = {p_ for p_ in tier1
                 if raw_pre[p_][1] >= absent_wr_best.get(raw_pre[p_][0], 0.0)
                 or (TIER_CAL_FILLIN_ELITE and p_ in elite_now)}

    # --- quarterbacks: same volume x rate shape, own denominators
    if qb_patt is not None:
        qraw, avail_qbs, team_starter = {}, {}, {}
        for pid, tm in active.items():
            if pos.get(pid) != "QB" or tm not in team_proj:
                continue
            m = 1.0 if avail is None else avail.get(pid, 1.0)
            if m <= 0:
                continue
            avail_qbs.setdefault(tm, []).append((qb_rank.get(pid, 9), pid, m))

        # the starter is the best-ranked QB still standing after availability
        for tm, lst in avail_qbs.items():
            lst.sort()
            starter_keep = []
            team_starter[tm] = lst[0][1]
            for i, (rk, pid, m) in enumerate(lst):
                if i == 0:
                    pri_p, pri_r = QB1_PASS_SHARE, QB1_RUSH_SHARE
                else:
                    rest = len(lst) - 1
                    pri_p = (1 - QB1_PASS_SHARE) / rest
                    pri_r = (1 - QB1_RUSH_SHARE) / rest
                pp = [v for w, v in qb_patt.get(pid, {}).items() if w < week]
                pr = [v for w, v in qb_ratt.get(pid, {}).items() if w < week]
                gp = (qb_games or {}).get(tm, 0)
                if i > 0 and QB1_SKIP_MISSED and QB_BACKUP_ON_STARTER_WEEKS:
                    # A BACKUP is judged only on the games this week's starter
                    # started and stayed in. Weeks he filled in while the
                    # starter was out are exactly the bump that has to vanish
                    # when the starter returns -- Wentz started both games
                    # Kyler missed and was still holding 14% of Minnesota's
                    # attempts for week 3.
                    sk_ = [w for w in starter_keep if _QB_TEAM_WK.get((lst[0][1], w), tm) == tm]
                    pp = [qb_patt.get(pid, {}).get(w, 0.0) for w in sk_]
                    pr = [qb_ratt.get(pid, {}).get(w, 0.0) for w in sk_]
                    gp = len(sk_)
                if i == 0 and QB1_SKIP_MISSED:
                    # This week's STARTER is judged only on games he actually
                    # started and stayed in. Dividing by team games (right for
                    # backups, whose empty weeks are real zeros) turned a
                    # starter's injury week into a 0% share, and a game he LEFT
                    # (Kyler, wk1 2026: 5 attempts, concussion, Wentz took 19)
                    # into a 21% one. Weeks under QB1_MIN_WEEK_SHARE are dropped;
                    # if none are left -- or he is a new starter with no games
                    # -- he gets the starter default outright. That discounts
                    # PAST usage for a PAST exit; it predicts nothing.
                    keep = [w for w, v in qb_patt.get(pid, {}).items()
                            if w < week and v >= QB1_MIN_WEEK_SHARE]
                    pp = [qb_patt[pid][w] for w in keep]
                    pr = [qb_ratt.get(pid, {}).get(w, 0.0) for w in keep]
                    gp = len(keep)
                    starter_keep = keep
                qraw[pid] = (tm,
                             m * blend(sum(pp) / gp if gp else 0, gp,
                                       pri_p, K_QB_PASS_SHARE),
                             m * blend(sum(pr) / gp if gp else 0, gp,
                                       pri_r, K_QB_RUSH_SHARE))
        sneak_ = {}        # goal-line backups (QB_SNEAK_BACKUP): pid -> (carries, TDs) in the starter's games
        if QB_STARTER_ONLY:
            for tm_, st_q in team_starter.items():
                mates_ = [q_ for q_, v_ in qraw.items() if v_[0] == tm_ and q_ != st_q]
                if QB_RUSH_REST and tm_ in team_proj:
                    f_ = 1.0
                    if QB_RUSH_REST == "live":
                        f_ = qraw[st_q][2] / (avail.get(st_q, 1.0) if avail else 1.0)
                    elif QB_RUSH_REST != "starter":
                        c_ = t_ = 0.0
                        for w_, v_ in qb_patt.get(st_q, {}).items():
                            if 0 < w_ < week and v_ >= QB1_MIN_WEEK_SHARE:
                                own_tm = _QB_TEAM_WK.get((st_q, w_), tm_)
                                c_ += ((qb_rush or {}).get(st_q, {}).get(w_) or (0, 0))[0]
                                t_ += sum((h_.get(w_) or (0, 0))[0] for q_, h_ in (qb_rush or {}).items()
                                          if _QB_TEAM_WK.get((q_, w_)) == own_tm)
                        f_ = (c_ + QB_RUSH_REST_K * QB_RUSH_REST_SHARE) / (t_ + QB_RUSH_REST_K)
                    f_ = min(max(f_, 0.0), 1.0)
                    if _TEAM_ADJ.get(tm_, {}).get("qb_rush_share"):    # Joe's QB run share is final (2026-12-24)
                        f_ = 1.0
                    if QB_SNEAK_BACKUP and QB_RUSH_REST != "live":
                        full_ = [w_ for w_, v_ in qb_patt.get(st_q, {}).items()
                                 if 0 < w_ < week and v_ >= 0.75 and _QB_TEAM_WK.get((st_q, w_), tm_) == tm_]
                        for q_ in mates_:
                            h_ = (qb_rush or {}).get(q_, {})
                            g_ = [h_[w_] for w_ in full_ if w_ in h_ and h_[w_][0] > 0
                                  and _QB_TEAM_WK.get((q_, w_)) == tm_]
                            cq_, tq_ = sum(x_[0] for x_ in g_), sum(x_[1] for x_ in g_)
                            if tq_ < QB_SNEAK_BACKUP[0] or len(g_) < QB_SNEAK_BACKUP[1]:
                                continue
                            all_ = sum((h2_.get(w_) or (0, 0))[0] for q2_, h2_ in qb_rush.items() for w_ in full_
                                       if _QB_TEAM_WK.get((q2_, w_)) == tm_)
                            sneak_[q_] = (cq_, tq_)
                            sh_ = (1.0 if avail is None else avail.get(q_, 1.0)) * cq_ / all_
                            # the starter's own share: his carries without the goal-line backup's in the count
                            f0_ = (c_ + QB_RUSH_REST_K * QB_RUSH_REST_SHARE) / (max(t_ - cq_, c_) + QB_RUSH_REST_K)
                            qraw[q_] = (tm_, 0.0, sh_)
                            qraw[st_q] = (tm_, qraw[st_q][1], f0_ * (1 - sh_))
                            f_ = min(f0_ * (1 - sh_) + sh_, 1.0)
                            if _TEAM_ADJ.get(tm_, {}).get("qb_rush_share"):
                                f_ = 1.0
                            break
                    tp_ = team_proj[tm_]
                    for k_, b_ in (("qb_rush", "nonqb_rush"), ("qb_rush_td", "rush_td")):
                        # touchdowns always stay with the team (they come from the Vegas total)
                        if QB_RUSH_REST != "drop" or k_ == "qb_rush_td":
                            tp_[b_] += tp_[k_] * (1 - f_)
                        tp_[k_] *= f_
                elif QB_STARTER_ONLY == "backs" and mates_ and tm_ in team_proj:
                    tot_ = qraw[st_q][2] + sum(qraw[q_][2] for q_ in mates_)
                    f_ = qraw[st_q][2] / tot_ if tot_ else 1.0
                    tp_ = team_proj[tm_]
                    for k_, b_ in (("qb_rush", "nonqb_rush"), ("qb_rush_td", "rush_td")):
                        tp_[b_] += tp_[k_] * (1 - f_); tp_[k_] *= f_
                for q_ in mates_:
                    if q_ not in sneak_:
                        del qraw[q_]
        qt, qr = collections.defaultdict(float), collections.defaultdict(float)
        for tm, ps, rs in qraw.values():
            qt[tm] += ps; qr[tm] += rs

        own_, lg_cpa = {}, 0.0
        if QB_STYLE_PASS or QB_STYLE_INT or QB_STYLE_YPA:
            def cpa_(pid):
                a_ = sum(v[0] for wk, v in (qb_pass.get(pid) or {}).items() if wk < week)
                c_ = sum(v[0] for wk, v in (qb_rush.get(pid) or {}).items() if wk < week)
                return a_, c_
            own_ = {pid: cpa_(pid) for pid in qraw}
            st_ = [v for pid, v in own_.items() if v[0] >= 100]
            lg_cpa = sum(c for _, c in st_) / sum(a for a, _ in st_) if st_ else 0.0
        if QB_STYLE_PASS:
            for tm_ in qt:
                if not qt[tm_] or not lg_cpa or _TEAM_ADJ.get(tm_, {}).get("pass_rate"):
                    continue
                cpa_t = sum(ps_ / qt[tm_] * blend(own_[q_][1] / own_[q_][0] if own_[q_][0] else lg_cpa,
                                                   own_[q_][0], lg_cpa, QB_STYLE_K)
                            for q_, (t_, ps_, _) in qraw.items() if t_ == tm_)
                tp = team_proj[tm_]
                d_ = tp["plays"] * QB_STYLE_PASS * (lg_cpa - cpa_t)     # dropbacks
                run_ = tp["nonqb_rush"] + tp["qb_rush"]
                d_ = max(min(d_, 0.5 * run_), -0.5 * tp["pass_att"])
                new_att = tp["pass_att"] + d_ * (1 - lg["sack_rate"])
                tp["targets"] *= new_att / tp["pass_att"] if tp["pass_att"] else 1.0
                tp["pass_att"] = new_att
                if run_:
                    q_d = min(QB_STYLE_QB_RUNS * d_, tp["qb_rush"])    # scrambles
                    if _TEAM_ADJ.get(tm_, {}).get("qb_rush_share"):
                        q_d = 0.0
                    f_ = (run_ - (d_ - q_d)) / run_
                    tp["nonqb_rush"] *= f_
                    tp["qb_rush"] = tp["qb_rush"] * f_ - q_d

        # "RUSH 6.5" on a QB (review sheet, 2026-11-03): his rushing attempts
        # are set; the difference comes out of (or goes back to) the team's
        # backs, so total plays are unchanged. His TD rate and ypc stay his.
        for pid, n_ in _QB_RUSH.items():
            tm_ = qraw[pid][0] if pid in qraw else None
            if tm_ and qr[tm_]:
                tp = team_proj[tm_]
                # every QB on the team in carries, then his set to the call
                car_ = {q_: rs_ / qr[tm_] * tp["qb_rush"] for q_, (t_, _, rs_) in qraw.items() if t_ == tm_}
                d_ = min(n_ - car_[pid], tp["nonqb_rush"])
                car_[pid] += d_
                tp["qb_rush"] += d_
                tp["nonqb_rush"] -= d_
                for q_, c_ in car_.items():
                    qraw[q_] = (tm_, qraw[q_][1], c_)
                qr[tm_] = sum(car_.values())

    lg_qb_td_rate = qb_eff.get("rush_td_rate", 0.0) if qb_eff else 0.0

    def qb_ypc(pid, week):
        """K_QB_YPC: his own yards per carry, shrunk toward the league QB rate."""
        if pid in _QB_YPC_CALL:              # Joe's "ypc 6.5" wins
            return _QB_YPC_CALL[pid]
        if not K_QB_YPC:
            return qb_eff["ypc"]
        if QB_YPC_HEALTHY and (pid, week) in _QB_LISTED and (
                QB_YPC_HEALTHY == "any" or _QB_LISTED[(pid, week)]):
            return qb_eff["ypc"]
        if QB_YPC_PROVEN:
            h_ = (_QB_RYD.get(pid) or {}).get(0)
            if not h_ or h_[0] < QB_YPC_PROVEN[0] or h_[1] / h_[0] < QB_YPC_PROVEN[1]:
                return qb_eff["ypc"]
        c_ = n_ = y_ = 0.0
        for wk, (c, y) in (_QB_RYD.get(pid) or {}).items():
            if wk < week:
                h_ = QB_YPC_HIST_W if wk == 0 else 1.0
                c_ += c * h_; y_ += y * h_; n_ += c
        r_ = blend(y_ / c_, n_, qb_eff["ypc"], K_QB_YPC) if c_ else qb_eff["ypc"]
        return max(r_, qb_eff["ypc"]) if QB_YPC_PROVEN else r_

    def qb_rtd(pid, week, rs, carries, tp):
        """His own goal-line role where we have the carries to justify it."""
        if not lg_qb_td_rate:
            return rs * tp["qb_rush_td"]      # no league rate: league share
        if pid in sneak_:                 # goal-line backup: his own rate in that role
            return carries * blend(sneak_[pid][1] / sneak_[pid][0], sneak_[pid][0], lg_qb_td_rate, K_QB_RUSH_TD_DOWN)
        a_car = a_td = 0.0
        for wk, (c, t) in (qb_rush.get(pid) or {}).items():
            if wk < week:
                a_car += c; a_td += t
        # Downward is always trusted: a QB who never runs one in keeps not
        # running one in. Upward needs a PROVEN goal-line role -- two full
        # seasons at 1.5x the league rate on 50+ carries (qb_rush_td_proven).
        # A loose one-accumulated-rate gate swept in flukes and looked like
        # upward adjustment never works; the season gate shows it does.
        proven = (qb_td_proven or {}).get(pid)
        if QB_RTD_CUR and not proven:                 # this season's goal-line role (test)
            cc_ = sum(c for wk, (c, t) in (qb_rush.get(pid) or {}).items() if 0 < wk < week)
            tt_ = sum(t for wk, (c, t) in (qb_rush.get(pid) or {}).items() if 0 < wk < week)
            if cc_ >= QB_RTD_CUR[0] and tt_ / cc_ >= QB_RTD_CUR[1] * lg_qb_td_rate:
                return carries * blend(tt_ / cc_, cc_, lg_qb_td_rate, QB_RTD_CUR[2])
        if a_car:
            own = a_td / a_car
            if own >= lg_qb_td_rate:
                # only a PROVEN goal-line role earns an upward move
                rate = (blend(own, a_car, lg_qb_td_rate, K_QB_RUSH_TD_DOWN)
                        if proven else lg_qb_td_rate)
            else:
                rate = blend(own, a_car, lg_qb_td_rate, K_QB_RUSH_TD_DOWN)
        else:
            rate = proven if proven else lg_qb_td_rate
        return carries * rate


    # CONSERVE TEAM TOUCHDOWNS. A QB's own rushing-TD rate used to be added on
    # top of the implied total, so a proven goal-line runner created touchdowns
    # from nothing -- and his total overshot even as his rushing line got right.
    # When Allen runs it in from the 2, that is a score that would otherwise
    # have been a pass or a handoff. So the change from the league-share
    # baseline comes OUT of the rest of the team's pool (or goes back into it
    # for a QB who never runs one in), and the team still scores exactly what
    # the Vegas line says it will.
    if qb_patt is not None and qb_rush is not None:
        shift = collections.defaultdict(float)
        for pid, (tm, ps, rs) in qraw.items():
            tp = team_proj[tm]
            rsn = rs / qr[tm] if qr[tm] else 0.0
            shift[tm] += (qb_rtd(pid, week, rsn,
                                 rsn * tp["qb_rush"], tp)
                          - rsn * tp["qb_rush_td"])
        for tm, x in shift.items():
            tp = team_proj[tm]
            pool = tp["pass_td"] + tp["rush_td"]
            if pool > 0 and x:
                f = max(pool - x, 0.0) / pool
                tp["pass_td"] *= f
                tp["rush_td"] *= f

    # QB's own passing-TD rate (test version, QB_PASS_TD_K) -- see constants.
    if QB_PASS_TD_K and qb_patt is not None and qb_pass is not None and qb_eff:
        lg_ptd = qb_eff.get("ptd_rate", 0.0)
        mult, wsum = collections.defaultdict(float), collections.defaultdict(float)
        for pid, (tm, ps, rs) in qraw.items():
            aa = tt = 0.0
            for wk, v in (qb_pass.get(pid) or {}).items():
                if wk < week:
                    h_ = QB_PASS_TD_HIST_W if wk == 0 else 1.0
                    aa += v[0] * h_; tt += v[4] * h_
            m_ = blend(tt / aa, aa, lg_ptd, QB_PASS_TD_K) / lg_ptd if aa and lg_ptd else 1.0
            mult[tm] += ps * m_; wsum[tm] += ps
        for tm, x in mult.items():
            if not wsum[tm]:
                continue
            tp = team_proj[tm]
            m_ = 1 + QB_PASS_TD_W * (x / wsum[tm] - 1)
            add = tp["pass_td"] * (m_ - 1)
            tp["pass_td"] += add
            tp["rush_td"] = max(tp["rush_td"] - QB_PASS_TD_CONSERVE * add, 0.0)

    # TD shares get a per-player multiplier, then are renormalised so each
    # team still scores exactly the touchdowns its implied total says it will.
    tdw_t, tdw_c = {}, {}
    for pid, (tm, ts, cs) in raw.items():
        mt, mc = 1.0, 1.0
        hist = (rb_td_proven or {}).get(pid)
        lg_rate = eff[pos[pid]].get("tdpc", 0.0)
        if hist and lg_rate:
            hc, ht = hist
            for wk, c in (player_eff.get(pid) or {}).items():
                if 0 < wk < week:          # this season, on top of history
                    hc += c["car"]; ht += c["rush_td"]
            mc = blend(ht / hc, hc, lg_rate, K_RB_RUSH_TD) / lg_rate if hc else 1.0
        elif RB_TD_CUR and lg_rate and pos[pid] == "RB":
            hc = ht = 0.0
            for wk, c in (player_eff.get(pid) or {}).items():
                if 0 < wk < week:
                    hc += c["car"]; ht += c["rush_td"]
            if hc >= RB_TD_CUR[0] and ht / hc >= RB_TD_CUR[1] * lg_rate:
                mc = blend(ht / hc, hc, lg_rate, RB_TD_CUR_K) / lg_rate
                if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                    print(f"  [debug {pid}] this season's TD rate: {ht:.0f} TD / {hc:.0f} car -> x{mc:.2f} league")
        # Receiving TDs CONCENTRATE on a team's top targets beyond their
        # share -- red-zone looks go to the WR1/TE1. Straight proportion
        # left top WRs at 0.44 TDs a game against 0.51 actual (2024-25),
        # while their targets and yards were already right. The exponent
        # tilts the split toward the top; renormalising below keeps the
        # team's receiving-TD total unchanged.
        tdw_t[pid] = (ts / tot_t[tm] if tot_t[tm] else 0.0) * mt
        if REC_TD_POS_EXP:
            tdw_t[pid] *= eff[pos[pid]].get("tdpt", 0.0) ** REC_TD_POS_EXP
        if REC_TD_OWN_K and pos[pid] in REC_TD_OWN_K:
            per_c_ = REC_TD_OWN_PER == "catch"
            lg_t = eff[pos[pid]].get("tdpt", 0.0)
            if per_c_:
                lg_t = lg_t / eff[pos[pid]]["catch"] if eff[pos[pid]].get("catch") else 0.0
            t_ = d_ = 0.0
            for wk, c in (player_eff.get(pid) or {}).items():
                if wk < week:                  # week 0 = last season
                    w_ = REC_TD_OWN_HIST_W if wk == 0 else 1.0
                    t_ += (c.get("rec", 0.0) if per_c_ else c["tgt"]) * w_; d_ += c["rec_td"] * w_
            if t_ and lg_t:
                tdw_t[pid] *= blend(d_ / t_, t_, lg_t, REC_TD_OWN_K[pos[pid]]) / lg_t
        if tier_r and TIER_CAL_TD and pid in tier1:
            tdw_t[pid] *= tier_r["tdpt"]
        tdw_c[pid] = (cs / tot_c[tm] if tot_c[tm] else 0.0) * mc
        if CAR_TD_EXP and pos[pid] == "RB" and tot_c[tm] and cs > 0:
            tdw_c[pid] *= (cs / tot_c[tm]) ** (float(CAR_TD_EXP) - 1)
        if TD_OWN_START and pos[pid] in TD_OWN_START:
            mg_, mu_, k_ = TD_OWN_START[pos[pid]]
            gs_ = [c for wk, c in (player_eff.get(pid) or {}).items() if 0 < wk < week]
            rush_ = pos[pid] == "RB"
            ch_ = sum(c["car"] if rush_ else c["tgt"] for c in gs_)
            td_ = sum(c["rush_td"] if rush_ else c["rec_td"] for c in gs_)
            lg_ = eff[pos[pid]].get("tdpc" if rush_ else "tdpt", 0.0)
            if len(gs_) >= mg_ and ch_ / len(gs_) >= mu_ and lg_ and not (rush_ and hist):
                m_ = min(max((td_ + k_ * lg_) / (ch_ + k_) / lg_, 0.5), 2.0)
                if rush_:
                    tdw_c[pid] *= m_
                else:
                    tdw_t[pid] *= m_
                if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                    print(f"  [debug {pid}] starter TD rate: {td_:.0f} TD / {ch_:.0f} in {len(gs_)} g -> x{m_:.2f}")
        if TD_OWN_SHARE and pos[pid] in TD_OWN_SHARE and tot_t[tm]:
            mg_, ms_, k_ = TD_OWN_SHARE[pos[pid]]
            gs_ = [c for wk, c in (player_eff.get(pid) or {}).items() if 0 < wk < week]
            lg_ = eff[pos[pid]].get("tdpt", 0.0)
            if len(gs_) >= mg_ and ts / tot_t[tm] >= ms_ and lg_:
                ch_ = sum(c["tgt"] for c in gs_); td_ = sum(c["rec_td"] for c in gs_)
                m_ = min(max((td_ + k_ * lg_) / (ch_ + k_) / lg_, 0.5), 2.0)
                tdw_t[pid] *= m_
                if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                    print(f"  [debug {pid}] share TD rate: share {ts / tot_t[tm]:.2f}, {td_:.0f} TD / {ch_:.0f} tgt -> x{m_:.2f}")
        if RZ_EXP and rz_use is not None and rz_use.get(pid):
            a_ = [0.0] * 8
            for wk, c in rz_use[pid].items():
                if wk < week:
                    w_ = RZ_HIST_W if wk == 0 else (0.5 ** ((week - 1 - wk) / RZ_HL) if RZ_HL else 1.0)
                    for i in range(8):
                        a_[i] += c[i] * w_
            for (rz, trz, al, tal), key in (((0, 1, 4, 5), "c"), ((2, 3, 6, 7), "t")):
                if a_[trz] > 0 and a_[al] > 0 and a_[tal] > 0:
                    conc = (a_[rz] / a_[trz]) / (a_[al] / a_[tal])
                    conc = min(max(blend(conc, a_[trz], 1.0, K_RZ), 0.25), 4.0)
                    if key == "c":
                        tdw_c[pid] *= conc ** RZ_EXP
                    else:
                        tdw_t[pid] *= conc ** RZ_EXP
                    if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                        print(f"  [debug {pid}] red-zone {'carry' if key == 'c' else 'target'} concentration "
                              f"x{conc:.2f} -> x{conc ** RZ_EXP:.2f}")
        if _DEBUG_PIDS and pid in _DEBUG_PIDS:
            print(f"  [debug {pid}] TD weights: carry share {cs / tot_c[tm] if tot_c[tm] else 0:.3f} x own/proven "
                  f"{mc:.2f}{' (proven runner)' if hist else ''} -> {tdw_c[pid]:.3f}; target share "
                  f"{ts / tot_t[tm] if tot_t[tm] else 0:.3f} -> {tdw_t[pid]:.3f}")
    st_, sc_ = collections.defaultdict(float), collections.defaultdict(float)
    for pid, (tm, _, _) in raw.items():
        st_[tm] += tdw_t[pid]; sc_[tm] += tdw_c[pid]
    tdf_ = {}                                      # TIER_TD_KEEP_TE: per-player pass-TD share factor
    if TIER_TD_KEEP_TE and tier_r and TIER_CAL_TD and tier_r.get("tdpt"):
        te_, nb_ = collections.defaultdict(float), collections.defaultdict(float)
        for pid, (tm, _, _) in raw.items():
            if pos[pid] == "TE":
                te_[tm] += tdw_t[pid]
            else:
                nb_[tm] += tdw_t[pid] / (tier_r["tdpt"] if pid in tier1 else 1.0)
        for pid, (tm, _, _) in raw.items():
            d_ = te_[tm] + nb_[tm]; n_ = st_[tm] - te_[tm]
            if d_ > 0 and n_ > 0:
                tdf_[pid] = 1.0 / d_ if pos[pid] == "TE" else nb_[tm] / d_ / n_

    if _DEBUG_PIDS:
        for pid in _DEBUG_PIDS:
            if pid in raw:
                tm_ = raw[pid][0]; tp_ = team_proj[tm_]
                print(f"  [debug {pid}] final raw tgt {raw[pid][1]:.3f} / team {tot_t[tm_]:.3f}, raw car {raw[pid][2]:.3f} / team {tot_c[tm_]:.3f}"
                      f" | {tm_} plays {tp_['plays']:.1f} targets {tp_['targets']:.1f} non-QB rush {tp_['nonqb_rush']:.1f}")
    # NORM_EXCESS_P (2026-11-17, Joe on JSN: 37% of SEA's targets this season, 36% last, projected
    # 32.6%): when a team's blended target shares sum to MORE than 1, the excess is taken in
    # proportion to share^P instead of share (P < 1 takes relatively more from the small shares --
    # the fringe and returning players whose blends overlap -- and less from the alpha). Teams at or
    # under 1 are normalised as before. None = plain proportional normalisation.
    norm_t = {}
    if NORM_EXCESS_P is not None:
        by_tm = collections.defaultdict(list)
        for pid, (tm, ts, cs) in raw.items():
            by_tm[tm].append((pid, ts))
        for tm, l_ in by_tm.items():
            ex = tot_t[tm] - 1.0
            if ex <= 0:
                continue
            w_ = {p_: (t_ ** NORM_EXCESS_P if t_ > 0 else 0.0) for p_, t_ in l_}
            W_ = sum(w_.values())
            if W_ <= 0:
                continue
            adj = {p_: max(t_ - ex * w_[p_] / W_, 0.25 * t_) for p_, t_ in l_}
            s_ = sum(adj.values())
            for p_, v_ in adj.items():
                norm_t[p_] = v_ / s_ if s_ else 0.0
    out = {}
    for pid, (tm, ts, cs) in raw.items():
        tp = team_proj[tm]
        ts = norm_t[pid] if pid in norm_t else (ts / tot_t[tm] if tot_t[tm] else 0.0)
        cs = cs / tot_c[tm] if tot_c[tm] else 0.0
        targets, carries = ts * tp["targets"], cs * tp["nonqb_rush"]
        e = eff[pos[pid]]
        td_t, td_c = ts, cs
        km = POS_KEFF_MULT.get(pos[pid], 1.0)
        pr_ = _PRESEASON_RATES.get(pid) if PRESEASON_EFF else None
        if pr_:
            e = dict(e)
            for k_ in ("ypt", "catch"):
                e[k_] = (1 - PRESEASON_EFF) * e[k_] + PRESEASON_EFF * pr_[k_]
        if TEAM_YPC_W and pos[pid] == "RB" and _TEAM_RUSH:
            ty_ = [v for (t_, w_), v in _TEAM_RUSH.items() if t_ == tm and w_ < week]
            ry_, rc_ = sum(v[0] for v in ty_), sum(v[1] for v in ty_)
            if rc_:
                t_ypc = (ry_ + TEAM_YPC_K * e["ypc"]) / (rc_ + TEAM_YPC_K)
                e = dict(e)
                e["ypc"] = (1 - TEAM_YPC_W) * e["ypc"] + TEAM_YPC_W * t_ypc
        if ROOKIE_KEFF_MULT is not None and pos[pid] in ROOKIE_KEFF_POS and 0 not in (player_eff.get(pid) or {}):
            km *= ROOKIE_KEFF_MULT
        pw_ = None
        if pid in elite_now:
            pw_ = ELITE_EFF_PRIOR_W
            if ELITE_FADE:
                g_ = sum(1 for w_ in (player_eff.get(pid) or {}) if 0 < w_ < week)
                f_ = min(max((g_ - ELITE_FADE[0]) / max(ELITE_FADE[1] - ELITE_FADE[0], 1e-9), 0.0), 1.0)
                pw_ = pw_ + f_ * (EFF_PRIOR_WEIGHT - pw_)
        e = blended_rates(player_eff.get(pid), week, e, K_EFF_TGT * km, K_EFF_CAR * km,
                          prior_w=pw_)
        if tm in backup_teams:
            e = dict(e)
            e["ypt"] *= BACKUP_EFF_MULT; e["catch"] *= BACKUP_CATCH_MULT
        if MISS_YPT and miss_wr.get(tm):
            e = dict(e)
            e["ypt"] *= 1 - MISS_YPT * miss_wr[tm]
        if tier_r and pid in tier1:
            e = dict(e)
            e["ypt"] *= tier_r["ypt"]; e["catch"] *= tier_r["catch"]
        td_t = (tdw_t[pid] * tdf_[pid] if pid in tdf_ else
                tdw_t[pid] / st_[tm] if st_[tm] else ts)
        td_c = tdw_c[pid] / sc_[tm] if sc_[tm] else cs
        if _DEBUG_PIDS and pid in _DEBUG_PIDS:
            print(f"  [debug {pid}] TD shares: {td_c:.3f} of {tm}'s {tp['rush_td']:.2f} rush TDs = {td_c * tp['rush_td']:.2f}; "
                  f"{td_t:.3f} of {tp['pass_td']:.2f} pass TDs = {td_t * tp['pass_td']:.2f}")
        out[pid] = {
            "rec": targets * e["catch"], "rec_yds": targets * e["ypt"],
            "rec_td": td_t * tp["pass_td"], "rush_yds": carries * e["ypc"],
            "rush_td": td_c * tp["rush_td"],
            "fum": (carries + targets * e["catch"]) * lg.get("fum_skill", 0.0) if PROJECT_FUMBLES else 0.0,
            "targets": targets, "rush_att": carries,
        }

    def _own_level(pid, key, min_g):
        pe_ = player_eff.get(pid) or {}
        cur_ = [c_.get(key, 0.0) for w_, c_ in pe_.items() if 0 < w_ < week]
        pr_ = pe_.get(0) or {}
        g_ = len(cur_) + TRIM_OWN_PRIOR_W * pr_.get("g", 0)
        if g_ < min_g or g_ <= 0:
            return None
        return (sum(cur_) + TRIM_OWN_PRIOR_W * pr_.get(key, 0.0)) / g_

    if CARRY_TRIM_K is not None:
        rbs_ = collections.defaultdict(list)
        for pid, v in out.items():
            if pos.get(pid) == "RB" and pid in raw:
                rbs_[raw[pid][0]].append(pid)

        def _rush_scale(pid, f, td=True):
            v = out[pid]
            n_ = v["rush_att"] * f
            fum_c = v["rush_att"] * lg.get("fum_skill", 0.0) * (f - 1) if PROJECT_FUMBLES else 0.0
            out[pid] = dict(v, rush_att=n_, rush_yds=v["rush_yds"] * f,
                            rush_td=v["rush_td"] * f if td else v["rush_td"], fum=v["fum"] + fum_c)
        for tm, ps_ in rbs_.items():
            for pid in ps_:
                c_ = out[pid]["rush_att"]
                at_ = CARRY_TRIM_AT
                if CARRY_TRIM_OWN:
                    own_ = _own_level(pid, "car", CARRY_TRIM_OWN[0])
                    if own_ is not None:
                        at_ = max(CARRY_TRIM_OWN[2], CARRY_TRIM_OWN[1] * own_)
                if c_ <= at_:
                    continue
                cut = (c_ - at_) * (1 - CARRY_TRIM_K)
                rest = [q for q in ps_ if q != pid and out[q]["rush_att"] > 0]
                pool = sum(out[q]["rush_att"] for q in rest)
                if not pool:
                    continue
                _rush_scale(pid, (c_ - cut) / c_, CARRY_TRIM_TD)
                for q in rest:
                    _rush_scale(q, 1 + CARRY_TRIM_BACKUPS * cut / pool, CARRY_TRIM_TD)

    if TGT_TRIM:
        pc_ = collections.defaultdict(list)
        for pid, v in out.items():
            if pos.get(pid) in ("WR", "TE", "RB") and pid in raw:
                pc_[raw[pid][0]].append(pid)

        def _rec_scale(pid, f):
            v = out[pid]
            fum_c = v["rec"] * lg.get("fum_skill", 0.0) * (f - 1) if PROJECT_FUMBLES else 0.0
            out[pid] = dict(v, targets=v["targets"] * f, rec=v["rec"] * f, rec_yds=v["rec_yds"] * f,
                            rec_td=v["rec_td"] * f, fum=v["fum"] + fum_c)
        for tm, ps_ in pc_.items():
            for pid in ps_:
                k_at = TGT_TRIM.get(pos.get(pid)) if isinstance(TGT_TRIM, dict) else None
                t_ = out[pid]["targets"]
                if not k_at:
                    continue
                at_ = k_at[1]
                if TGT_TRIM_OWN and pos.get(pid) in TGT_TRIM_OWN:
                    mg_, mu_, fl_ = TGT_TRIM_OWN[pos.get(pid)]
                    own_ = _own_level(pid, "tgt", mg_)
                    if own_ is not None:
                        at_ = max(fl_, mu_ * own_)
                if t_ <= at_:
                    continue
                if TRIM_EXEMPT_STEADY and pid in _steady_up:
                    continue
                if TGT_TRIM_EXEMPT:
                    gw_ = [c_.get("tgt", 0.0) for w_, c_ in (player_eff.get(pid) or {}).items() if 0 < w_ < week]
                    if len(gw_) >= TGT_TRIM_EXEMPT[0] and sum(gw_) / len(gw_) >= TGT_TRIM_EXEMPT[1]:
                        continue
                cut = (t_ - at_) * (1 - k_at[0])
                rest = [q for q in ps_ if q != pid and out[q]["targets"] > 0]
                pool = sum(out[q]["targets"] for q in rest)
                if not pool:
                    continue
                _rec_scale(pid, (t_ - cut) / t_)
                for q in rest:
                    _rec_scale(q, 1 + TGT_TRIM_REST * cut / pool)

    if SEASON_PULL:
        bigs_ = collections.defaultdict(list)      # team -> [(pid, in this week)]
        if SEASON_PULL_MATCH is not None and team_of:
            for q, t_ in team_of.items():
                if pos.get(q) not in SEASON_PULL_MATCH_POS:
                    continue
                v_ = [x for w, x in tgt_cur.get(q, {}).items() if w < week]
                if len(v_) < 2 or sum(v_) / len(v_) < SEASON_PULL_MATCH:
                    continue
                in_ = q in raw and raw[q][0] == t_
                bigs_[t_].append((q, in_, sum(v_) / len(v_)))
        for pid, v in list(out.items()):
            sp_ = SEASON_PULL.get(pos.get(pid))
            if not sp_ or pid not in raw or v["targets"] <= 0:
                continue
            a_, mg_ = sp_
            fac_ = lineup_keep.get(pid, ("", {}))[1] if SEASON_PULL_LINEUP else {}
            tm_ = raw[pid][0]
            ok_w = None
            if SEASON_PULL_MATCH is not None and pos.get(pid) in SEASON_PULL_MATCH_FOR:
                own_ = [x for w, x in tgt_cur.get(pid, {}).items() if w < week]
                own_ = sum(own_) / len(own_) if own_ else 0.0
                mine_ = [(q, in_) for q, in_, sh_ in bigs_.get(tm_, ())
                         if q != pid and (not SEASON_PULL_MATCH_BIGGER or sh_ > own_)]
                if SEASON_PULL_MATCH_IN_ONLY and any(not in_ for _, in_ in mine_):
                    continue
                ok_w = set()
                for w_ in (player_eff.get(pid) or {}):
                    if not 0 < w_ < week:
                        continue
                    good = True
                    for q, in_ in mine_:
                        pl_ = w_ in tgt_cur.get(q, {}) or w_ in car_cur.get(q, {})
                        if pl_ != in_ or (pl_ and (q, w_) in _EXITS):
                            good = False
                            break
                    if good:
                        ok_w.add(w_)
            bad_w = set()
            if SEASON_PULL_SKIP_BIG_OUT:
                own_ = [x for w, x in tgt_cur.get(pid, {}).items() if w < week]
                own_ = sum(own_) / len(own_) if own_ else 0.0
                for q, (tq_, _, _) in raw.items():
                    if q == pid or tq_ != tm_ or pos.get(q) != pos.get(pid):
                        continue
                    vq_ = [x for w, x in tgt_cur.get(q, {}).items() if w < week]
                    if len(vq_) < 2 or sum(vq_) / len(vq_) <= own_:
                        continue
                    for w_ in (player_eff.get(pid) or {}):
                        if 0 < w_ < week and (w_ not in tgt_cur.get(q, {}) or (q, w_) in _EXITS):
                            bad_w.add(w_)
            gw_ = [c_.get("tgt", 0.0) * fac_.get(w_, 1.0) for w_, c_ in (player_eff.get(pid) or {}).items()
                   if 0 < w_ < week and (pid, w_) not in _EXITS and (ok_w is None or w_ in ok_w) and w_ not in bad_w]
            if len(gw_) < mg_:
                continue
            tpg_ = sum(gw_) / len(gw_)
            t_ = v["targets"]
            nt_ = t_ + a_ * (tpg_ - t_)
            if SEASON_PULL_UP and nt_ < t_:
                continue
            if abs(tpg_ - t_) < SEASON_PULL_MIN_GAP.get(pos.get(pid), 0.0):
                continue
            f_ = nt_ / t_
            if _DEBUG_PIDS and pid in _DEBUG_PIDS:
                print(f"  [debug {pid}] season pull: {t_:.2f} tgt -> {nt_:.2f} (his {tpg_:.2f} a game over {len(gw_)})")
            fum_c = v["rec"] * lg.get("fum_skill", 0.0) * (f_ - 1) if PROJECT_FUMBLES else 0.0
            out[pid] = dict(v, targets=t_ * f_, rec=v["rec"] * f_, rec_yds=v["rec_yds"] * f_,
                            rec_td=v["rec_td"] * f_, fum=v["fum"] + fum_c)
            if SEASON_PULL_CONSERVE.get(pos.get(pid)):
                extra_ = (nt_ - t_) * SEASON_PULL_CONSERVE[pos.get(pid)]
                mates_ = [q for q in out if q != pid and q in raw and raw[q][0] == tm_
                          and pos.get(q) in ("WR", "TE", "RB") and out[q]["targets"] > 0]
                pool_ = sum(out[q]["targets"] for q in mates_)
                if pool_ > extra_ > 0 or extra_ < 0 < pool_:
                    g_ = 1 - extra_ / pool_
                    for q in mates_:
                        w_ = out[q]
                        out[q] = dict(w_, targets=w_["targets"] * g_, rec=w_["rec"] * g_,
                                      rec_yds=w_["rec_yds"] * g_, rec_td=w_["rec_td"] * g_)

    if qb_patt is not None:
        lg_qb_ypa, lg_qb_cmp = qb_eff["ypa"], qb_eff["comp_pct"]
        if LG_QB_EFF_K and qb_pass:
            sa_ = sc_ = sy_ = 0.0
            for wks_ in qb_pass.values():
                for wk_, (x_, c_, y_, _i, _t) in wks_.items():
                    if 0 < wk_ < week and x_ >= 15:
                        sa_ += x_; sc_ += c_; sy_ += y_
            if sa_:
                lg_qb_ypa = blend(sy_ / sa_, sa_, lg_qb_ypa, LG_QB_EFF_K)
                lg_qb_cmp = blend(sc_ / sa_, sa_, lg_qb_cmp, LG_QB_EFF_K)
        for pid, (tm, ps, rs) in qraw.items():
            tp = team_proj[tm]
            # a team throws exactly 100% of its attempts, however many QBs play
            ps = ps / qt[tm] if qt[tm] else 0.0
            rs = rs / qr[tm] if qr[tm] else 0.0
            att = ps * tp["pass_att"]
            carries = rs * tp["qb_rush"]
            # (Joe's "QB carries" call is his number -- never trimmed)
            o_ = _QB_OWN.get(pid) if QB_TRIM_OWN_EXEMPT else None
            runner_ = bool(o_ and o_[1] >= (QB_OWN_PRIOR or 3) and o_[2] / o_[1] >= QB_TRIM_OWN_EXEMPT)
            if QB_CARRY_TRIM and pid not in _QB_RUSH and not _TEAM_ADJ.get(tm, {}).get("qb_rush_share") and carries > QB_CARRY_TRIM[1] and not runner_:
                carries = QB_CARRY_TRIM[1] + (carries - QB_CARRY_TRIM[1]) * QB_CARRY_TRIM[0]
            ypa, cmp_pct = lg_qb_ypa, lg_qb_cmp
            int_rate = qb_eff["int_rate"]
            aa = na = ac = ay = ai = 0.0
            for wk, (x, c_, y, i_, _t) in (qb_pass.get(pid) or {}).items():
                if wk < week:
                    h_ = QB_YPA_HIST_W if wk == 0 else 1.0
                    aa += x * h_; ac += c_ * h_; ay += y * h_; ai += i_ * h_; na += x
            if aa:
                ypa = blend(ay / aa, na, lg_qb_ypa, K_QB_YPA)
                cmp_pct = blend(ac / aa, na, lg_qb_cmp, K_QB_YPA)
                if K_QB_INT:
                    int_rate = blend(ai / aa, na, qb_eff["int_rate"], K_QB_INT)
            if (QB_STYLE_INT or QB_STYLE_YPA) and lg_cpa:
                a_, c_ = own_.get(pid, (0.0, 0.0))
                rel_ = (blend(c_ / a_ if a_ else lg_cpa, a_, lg_cpa, QB_STYLE_K) - lg_cpa) / lg_cpa
                if QB_STYLE_EFF_ONE_SIDED:
                    rel_ = max(rel_, 0.0)
                if QB_STYLE_INT:
                    int_rate *= max(0.5, min(1.5, 1 - QB_STYLE_INT * rel_))
                if QB_STYLE_YPA:
                    ypa *= max(0.8, min(1.2, 1 + QB_STYLE_YPA * rel_))
            out[pid] = {
                "pass_att": att, "pass_cmp": att * cmp_pct,
                "pass_yds": att * ypa * (1 - MISS_YPT * miss_wr.get(tm, 0.0)),
                "pass_td": ps * tp["pass_td"],
                "pass_int": att * int_rate,
                "rush_att": carries,
                "rush_yds": carries * qb_ypc(pid, week) + (ps * _KNEEL_YDS_G if KNEELS_OUT else 0.0),
                "rush_td": qb_rtd(pid, week, rs, carries, tp),
                "rec": 0.0, "rec_yds": 0.0, "rec_td": 0.0,
                "fum": (att + carries) * lg.get("fum_qb", 0.0) if PROJECT_FUMBLES else 0.0,
                "targets": 0.0,
            }
    if WX_SCALE:
        for pid, v in out.items():
            tm_ = (raw.get(pid) or (qraw.get(pid) if qb_patt is not None else None) or (None,))[0]
            g_ = games.get((tm_, week)) if tm_ else None
            if not g_:
                continue
            cut = 0.0
            wd = g_.get("wind") or 0.0
            if WX_SMOOTH:                       # sliding cut, no cliff at 10 / 15 mph (test)
                cut += WX_CUTS["wind15"] * min(max((wd - WX_SMOOTH[0]) / (WX_SMOOTH[1] - WX_SMOOTH[0]), 0.0), 1.0)
            elif wd >= 20 and WIND20_YDS:                   # 20+ mph level (test): its own passing-yards cut
                cut += WIND20_YDS / WX_SCALE
            elif wd >= 15:
                cut += WX_CUTS["wind15"]
            elif wd >= 10:
                cut += WX_CUTS["wind10"]
            if g_.get("temp") is not None and g_["temp"] < 40:
                cut += WX_CUTS["cold"]
            if cut:
                f_ = 1 - WX_SCALE * cut
                for k in ("rec_yds", "pass_yds"):
                    if k in v and not (k == "rec_yds" and WX_RB_REC_EXEMPT and pos.get(pid) == "RB"):
                        v[k] *= f_
    if RUNQB_MIN and RUNQB_BOOST:
        for pid, v in out.items():
            if pid not in qraw or v.get("rush_att", 0.0) < RUNQB_MIN:
                continue
            g_ = games.get((qraw[pid][0], week))
            if g_ and ((g_.get("rain") or 0.0) >= 2.0 or (g_.get("wind") or 0.0) >= 15.0):
                for k in ("rush_att", "rush_yds", "rush_td"):
                    if k in v:
                        v[k] *= 1 + RUNQB_BOOST
    if GUST_SCALE:
        for pid, v in out.items():
            tm_ = (raw.get(pid) or (qraw.get(pid) if qb_patt is not None else None) or (None,))[0]
            g_ = games.get((tm_, week)) if tm_ else None
            if g_ and (g_.get("gust") or 0.0) >= GUST_MIN and 10.0 <= (g_.get("wind") or 0.0) < 15.0:
                py_, td_ = (1 - GUST_SCALE * c for c in GUST_CUTS)
                for k in ("rec_yds", "pass_yds"):
                    if k in v:
                        v[k] *= py_
                for k in ("pass_td", "rec_td"):
                    if k in v:
                        v[k] *= td_
    if RAIN_SCALE:
        for pid, v in out.items():
            tm_ = (raw.get(pid) or (qraw.get(pid) if qb_patt is not None else None) or (None,))[0]
            g_ = games.get((tm_, week)) if tm_ else None
            rn_ = (g_ or {}).get("rain") or 0.0
            cut_ = None
            if RAIN_SMOOTH:                     # sliding cut (test): 0 at a, tier 1 at b, tier 2 at c and up
                a_, b_, c3_ = RAIN_SMOOTH
                t1_, t2_ = (v_ for _, v_ in sorted(RAIN_CUTS.items()))
                if rn_ > a_:
                    if rn_ < b_:
                        cut_ = tuple(x * (rn_ - a_) / (b_ - a_) for x in t1_)
                    else:
                        f3_ = min((rn_ - b_) / (c3_ - b_), 1.0)
                        cut_ = tuple(x + f3_ * (y - x) for x, y in zip(t1_, t2_))
            else:
                for lim_, c_ in sorted(RAIN_CUTS.items()):
                    if rn_ >= lim_:
                        cut_ = c_
            if cut_:
                py_, ry_, td_ = (1 - RAIN_SCALE * c for c in cut_)
                if RAIN_T2 and rn_ >= max(RAIN_CUTS):      # heavy rain, its own cuts at face value (test)
                    py_, ry_, td_ = (1 - c for c in RAIN_T2)
                if RUNQB_MIN and pid in qraw and v.get("rush_att", 0.0) >= RUNQB_MIN:
                    for k in ("rec_yds", "pass_yds"):
                        if k in v:
                            v[k] *= py_
                    if "pass_td" in v:
                        v["pass_td"] *= td_
                    continue
                for k in ("rec_yds", "pass_yds"):
                    if k in v:
                        v[k] *= py_
                if "rush_yds" in v:
                    v["rush_yds"] *= ry_
                for k in ("pass_td", "rec_td", "rush_td"):
                    if k in v:
                        v[k] *= td_
    if QB_SCRIPT_ATT or QB_SCRIPT_YDS:            # passing by the EXPECTED game (test, 2026-12-08)
        ca_ = tuple(float(x) for x in QB_SCRIPT_ATT) if QB_SCRIPT_ATT else None
        cy_ = tuple(float(x) for x in QB_SCRIPT_YDS) if QB_SCRIPT_YDS else None
        for pid, v in out.items():
            tm_ = (raw.get(pid) or (qraw.get(pid) if qb_patt is not None else None) or (None,))[0]
            g_ = games.get((tm_, week)) if tm_ else None
            if not g_ or g_.get("margin") is None:
                continue
            o_ = games.get((g_.get("opp"), week))
            m_ = g_["margin"] / 10
            t_ = ((g_["implied"] + (o_["implied"] if o_ else g_["implied"])) - 44) / 10
            x_ = (m_, m_ * m_, t_, t_ * t_)
            fa = 1 + sum(a * b for a, b in zip(ca_, x_)) if ca_ and not _TEAM_ADJ.get(tm_, {}).get("pass_rate") else 1.0
            fy = 1 + sum(a * b for a, b in zip(cy_, x_)) if cy_ else 1.0
            if pos.get(pid) == "QB":
                for k in ("pass_att", "pass_cmp"):
                    if k in v:
                        v[k] *= fa
                if "pass_yds" in v:
                    v["pass_yds"] *= fy
            elif QB_SCRIPT_REC in (2, 2.0, 3, 3.0):      # targets (2) / + catches (3) only
                for k in (("targets",) if QB_SCRIPT_REC in (2, 2.0) else ("targets", "rec")):
                    if k in v:
                        v[k] *= fa
            elif QB_SCRIPT_REC:
                for k in ("targets", "rec"):
                    if k in v:
                        v[k] *= fa
                if "rec_yds" in v:
                    v["rec_yds"] *= fy
    if PASS_RECON_W is not None and qb_patt is not None:
        team_of_out = {pid: raw[pid][0] for pid in raw if pid in out}
        team_of_out.update({pid: qraw[pid][0] for pid in qraw if pid in out})
        by_t = collections.defaultdict(list)
        for pid, tm in team_of_out.items():
            by_t[tm].append(pid)
        for tm, pids in by_t.items():
            qbs = [p for p in pids if pos.get(p) == "QB" or p in qraw]
            rec = [p for p in pids if p not in qbs]
            wn_ = PASS_RECON_W
            if _TEAM_ADJ.get(tm, {}).get("qb_own") is not None:      # team sheet call wins
                wn_ = _TEAM_ADJ[tm]["qb_own"]
            elif NEW_QB_W is not None and qbs:
                st_ = max(qbs, key=lambda p: out[p].get("pass_att", 0.0))
                if not NEW_QB_MIN_ATT or _NEWQB_CAREER.get(st_, 0.0) >= NEW_QB_MIN_ATT:
                    f_ = newqb_share(st_, tm, week, teams_cur, qb_patt)
                    wn_ = PASS_RECON_W + (NEW_QB_W - PASS_RECON_W) * (1 - f_)
                    if os.environ.get("PROJ_NEWQB") and f_ < 0.9:
                        print(f"  [new QB] {tm} {st_}: {f_:.0%} of the team's earlier attempts -> his own passing "
                              f"weight {wn_:.2f} (QB {sum(out[p].get('pass_yds', 0.0) for p in qbs):.0f} yds "
                              f"vs receivers {sum(out[p].get('rec_yds', 0.0) for p in rec):.0f})")
            if QB_OWN_STARTS and qbs and _TEAM_ADJ.get(tm, {}).get("qb_own") is None:
                st_ = max(qbs, key=lambda p: out[p].get("pass_att", 0.0))
                ns_ = sum(1 for w_, f_ in (qb_patt.get(st_) or {}).items() if 0 < w_ < week and f_ >= 0.5)
                if ns_ >= QB_OWN_STARTS[0]:
                    wn_ = max(wn_, QB_OWN_STARTS[1])
            for qk, rk in (("pass_yds", "rec_yds"), ("pass_cmp", "rec")):
                q_ = sum(out[p].get(qk, 0.0) for p in qbs)
                r_ = sum(out[p].get(rk, 0.0) for p in rec)
                if q_ <= 0 or r_ <= 0:
                    continue
                w_ = wn_ if (qk == "pass_yds" or NEW_QB_CMP) else PASS_RECON_W
                if NEW_QB_UP_ONLY and q_ <= r_ and _TEAM_ADJ.get(tm, {}).get("qb_own") is None:
                    w_ = PASS_RECON_W
                t_ = w_ * q_ + (1 - w_) * r_
                pf_ = 1.0 if PASS_RECON_PART is None else float(PASS_RECON_PART)
                tq_, tr_ = q_ + pf_ * (t_ - q_), r_ + pf_ * (t_ - r_)
                for p in qbs:
                    out[p][qk] = out[p].get(qk, 0.0) * tq_ / q_
                for p in rec:
                    out[p][rk] = out[p].get(rk, 0.0) * tr_ / r_
    if YDS_CAL:
        for pid, v in out.items():
            k_ = "pass_yds" if pos.get(pid) == "QB" else "rec_yds"
            if k_ in v:
                v[k_] *= 1 + YDS_CAL
    if POS_SPREAD or TOP_SHRINK or TOP_RANK_BOOST:
        scale_ = ("rec", "rec_yds", "rec_td", "rush_yds", "rush_td", "fum")
        spread_d = collections.defaultdict(float)      # (team, stat) -> receivers' change
        for p_ in set(POS_SPREAD or {}) | set(TOP_SHRINK or {}) | set(TOP_RANK_BOOST or {}):
            ids_ = [pid for pid in out if pos.get(pid) == p_]
            pts_ = {pid: points(out[pid], p_) for pid in ids_}
            new_ = dict(pts_)
            if POS_SPREAD and p_ in POS_SPREAD:
                on_ = [v for v in pts_.values() if v >= 1]
                if on_:
                    m_ = sum(on_) / len(on_)
                    for pid, v in pts_.items():
                        if v >= 1:
                            new_[pid] = m_ + POS_SPREAD[p_] * (v - m_)
            if TOP_SHRINK and p_ in TOP_SHRINK:
                lv_, s_ = TOP_SHRINK[p_]
                for pid, v in new_.items():
                    if v > lv_:
                        new_[pid] = lv_ + s_ * (v - lv_)
            if TOP_RANK_BOOST and p_ in TOP_RANK_BOOST:
                # TOP OF THE SLATE (2026-11-17, Joe: "maybe we aren't adjusting high enough on the
                # very top, like top 2-3 each week"): the week's top N at the position x mult.
                # Targets / catches scale with it when TOP_RANK_BOOST_TGT (a volume call, not luck).
                n_, mu_ = TOP_RANK_BOOST[p_]
                for pid in sorted(new_, key=lambda q: -new_[q])[:int(n_)]:
                    new_[pid] *= mu_
                    if TOP_RANK_BOOST_TGT and pid in out:
                        out[pid] = dict(out[pid], targets=out[pid]["targets"] * mu_)
            for pid in ids_:
                if pts_[pid] > 0 and abs(new_[pid] - pts_[pid]) > 1e-9:
                    f_ = new_[pid] / pts_[pid]
                    old_ = out[pid]
                    out[pid] = {k: (v * f_ if k in scale_ and isinstance(v, (int, float)) else v)
                                for k, v in old_.items()}
                    tm_ = raw[pid][0] if pid in raw else None
                    if SPREAD_TO_QB and tm_:
                        for k in ("rec_yds", "rec_td"):
                            spread_d[(tm_, k)] += out[pid].get(k, 0.0) - old_.get(k, 0.0)
        # SPREAD_TO_QB: the receivers' change goes to their QB(s), so the team still adds up
        if SPREAD_TO_QB and qb_patt is not None:
            q_by_t = collections.defaultdict(list)
            for pid in qraw:
                if pid in out:
                    q_by_t[qraw[pid][0]].append(pid)
            for (tm_, k), d_ in spread_d.items():
                qk_ = "pass_yds" if k == "rec_yds" else "pass_td"
                tot_ = sum(out[q].get(qk_, 0.0) for q in q_by_t.get(tm_, ()))
                for q in q_by_t.get(tm_, ()):
                    if tot_ > 0:
                        out[q][qk_] = max(out[q][qk_] + d_ * out[q][qk_] / tot_, 0.0)
    if EFF_TOTAL_W:
        wk_g = {tm: g for (tm, wk), g in games.items() if wk == week}
        tot_ = {tm: g["implied"] + wk_g[g["opp"]]["implied"] for tm, g in wk_g.items() if g.get("opp") in wk_g}
        avg_ = sum(tot_.values()) / len(tot_) if tot_ else 0.0
        if avg_:
            for p_, v_ in out.items():
                tm_ = (raw.get(p_) or (qraw.get(p_) if qb_patt is not None else None) or (None,))[0]
                if tm_ in tot_:
                    e_ = 1 + EFF_TOTAL_W * (tot_[tm_] / avg_ - 1)
                    for k_ in ("pass_yds", "rush_yds", "rec_yds"):
                        if k_ in v_:
                            v_[k_] *= e_
    # QB PASS TDs (review sheet, 2026-11-25, Joe on Cam Ward: "maybe not enough of a TD rate" / "guys
    # who have a higher rate should get more trickled down to them"): his passing TDs are set; the
    # difference goes to his team's receivers (WR / TE / RB) in proportion to the receiving TDs each is
    # already projected for. Rushing TDs, yards and volume are unchanged.
    # QB PASSING % (review sheet, 2026-12-02): his passing yards and TDs x the call; his team's receivers'
    # receiving yards / TDs take the difference by their own share, so the team still adds up
    if NEWQB_CAREER_ATT and NEWQB_PASS_MULT:
        st_by_tm = {}
        for p_ in out:
            if pos.get(p_) == "QB" and p_ in qraw:
                tm_ = qraw[p_][0]
                if tm_ not in st_by_tm or out[p_].get("pass_att", 0) > out[st_by_tm[tm_]].get("pass_att", 0):
                    st_by_tm[tm_] = p_
        yr_ = _QB_YEAR[0]
        for tm_, p_ in st_by_tm.items():
            if p_ in _QB_PPCT or p_ in _QB_PTD or out[p_].get("pass_att", 0) < 15:
                continue
            car_att = sum(a_ for (y_, w_), a_ in (_QB_ATT_WK.get(p_) or {}).items() if (y_, w_) < (yr_, week))
            for i_, lim_ in enumerate(NEWQB_CAREER_ATT):
                if car_att < lim_:
                    f_ = NEWQB_PASS_MULT[i_]
                    rec_ = [p for p in out if p in raw and raw[p][0] == tm_]
                    for qk_, rk_ in (("pass_yds", "rec_yds"), ("pass_td", "rec_td")):
                        d_ = out[p_].get(qk_, 0.0) * (f_ - 1)
                        out[p_][qk_] = max(out[p_].get(qk_, 0.0) + d_, 0.0)
                        tot_ = sum(out[p].get(rk_, 0.0) for p in rec_)
                        if tot_ > 0:
                            for p in rec_:
                                out[p][rk_] = max(out[p].get(rk_, 0.0) + d_ * out[p].get(rk_, 0.0) / tot_, 0.0)
                    if NEWQB_CAR_MULT and NEWQB_CAR_MULT[i_] != 1.0:
                        cf_ = NEWQB_CAR_MULT[i_]
                        for k_ in ("rush_att", "rush_yds", "rush_td"):
                            out[p_][k_] = out[p_].get(k_, 0.0) * cf_
                    if _DEBUG_PIDS and p_ in _DEBUG_PIDS:
                        print(f"  [debug {p_}] low-history QB: {car_att:.0f} career att -> passing x{f_}")
                    break
    for pid, f_ in _QB_PPCT.items():
        if pid not in out or pos.get(pid) != "QB" or pid not in qraw or f_ <= 0:
            continue
        tm_ = qraw[pid][0]
        rec_ = [p for p in out if p in raw and raw[p][0] == tm_]
        for qk_, rk_ in (("pass_yds", "rec_yds"), ("pass_td", "rec_td")):
            d_ = out[pid].get(qk_, 0.0) * (f_ - 1)
            out[pid][qk_] = max(out[pid].get(qk_, 0.0) + d_, 0.0)
            tot_ = sum(out[p].get(rk_, 0.0) for p in rec_)
            if tot_ > 0:
                for p in rec_:
                    out[p][rk_] = max(out[p].get(rk_, 0.0) + d_ * out[p].get(rk_, 0.0) / tot_, 0.0)
    for pid, n_ in _QB_PTD.items():
        if pid not in out or pos.get(pid) != "QB" or pid not in qraw:
            continue
        tm_ = qraw[pid][0]
        d_ = n_ - out[pid].get("pass_td", 0.0)
        out[pid]["pass_td"] = max(n_, 0.0)
        rec_ = [p for p in out if p in raw and raw[p][0] == tm_ and out[p].get("rec_td", 0.0) > 0]
        tot_ = sum(out[p]["rec_td"] for p in rec_)
        for p in rec_:
            out[p]["rec_td"] = max(out[p]["rec_td"] + d_ * out[p]["rec_td"] / tot_, 0.0)
    # STAT-LINE VOLUME: each player's team, for stat_volume() (run by the caller AFTER the exception list)
    _STAT_TEAM.clear()
    _STAT_TEAM.update({p_: (raw.get(p_) or qraw.get(p_) or (None,))[0] for p_ in out})
    globals()["_LAST_TEAM"] = team_proj   # read by --team-dump (diagnostics)
    return out


def points(stat, position=None):
    if position == "QB":
        return scoring.qb_points(stat)
    return (scoring.rushing_points(stat) + scoring.receiving_points(stat, HALF_PPR)
            + scoring.fumble_points(stat))


def actual_points(r):
    if r["position"] == "QB":
        return points({"pass_yds": num(r["passing_yards"]),
                       "pass_td": num(r["passing_tds"]),
                       "pass_int": num(r["passing_interceptions"]),
                       "rush_yds": num(r["rushing_yards"]),
                       "rush_td": num(r["rushing_tds"]),
                       "fum": num(r["sack_fumbles_lost"])
                              + num(r["rushing_fumbles_lost"])}, "QB")
    return points({"rush_yds": num(r["rushing_yards"]), "rush_td": num(r["rushing_tds"]),
                   "rec": num(r["receptions"]), "rec_yds": num(r["receiving_yards"]),
                   "rec_td": num(r["receiving_tds"]),
                   "fum": num(r["rushing_fumbles_lost"]) + num(r["receiving_fumbles_lost"])})


# ---------------------------------------------------------------- backtest

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, default=2025)
    ap.add_argument("--week", type=int, default=None)
    ap.add_argument("--dump", help="backtest: write every projected/actual pair to this CSV")
    ap.add_argument("--live", action="store_true",
                    help="project an UPCOMING week (no actuals needed)")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--team-dump", help="backtest: write projected vs actual TEAM volume")
    ap.add_argument("--pool", help="live re-run of a past week: only players in this "
                                   "locked projections file are available")
    ap.add_argument("--version", default="current", choices=sorted(VARIANTS),
                    help="a named test version (see VARIANTS); output files get its name")
    ap.add_argument("--out", help="live: write the projections here instead of data/")
    ap.add_argument("--ignore-sheet", action="store_true",
                    help="live: the model on its own -- no review-sheet calls, roles or team sheet")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override one model constant (testing)")
    args = ap.parse_args()
    # team red-zone trips (team_rz.py) for TEAM_RZ_TRIP_W / TEAM_RZ_CONV_W
    globals()["_RZ_YEAR"] = args.year
    for y_ in (args.year - 1, args.year):
        p_ = os.path.join(DATA, f"team_rz_{y_}.csv")
        if os.path.exists(p_):
            rows_ = list(csv.DictReader(open(p_, encoding="utf-8")))
            for r_ in rows_:
                _TEAM_RZ.setdefault((y_, r_["team"]), []).append((int(r_["week"]), int(r_["trips"]), int(r_["td_trips"])))
            if y_ == args.year - 1 and rows_:
                trp_ = sum(int(r_["trips"]) for r_ in rows_)
                globals()["_RZ_LG"] = (trp_ / len(rows_), sum(int(r_["td_trips"]) for r_ in rows_) / max(trp_, 1))
    for k, v in VARIANTS[args.version].items():
        globals()[k] = v
    for kv in args.set:
        k, v = kv.split("=", 1)
        assert k in globals() and k.isupper(), f"unknown constant {k}"
        if k == "QB_YPC_PROVEN":     # 100/5.0
            globals()[k] = None if v == "None" else tuple(float(x) for x in v.split("/"))
            continue
        if k == "STORM_POS":
            globals()[k] = tuple(x for x in v.split("/") if x)
            continue
        if k == "MATCHUP_QB_USE":    # yds/td/int
            globals()[k] = tuple(x for x in v.split("/") if x and x != "None")
            continue
        if k == "SAME_LINEUP_XTGT":
            globals()[k] = None if v == "None" else tuple(float(x) if i != 1 else x for i, x in enumerate(v.split("/")))
            continue
        if k in ("QB_CARRY_TRIM", "RISER_KT", "KT_STEADY", "KT_EARLY", "KT_STEADY_FAST", "EXLIST_ADD", "RB_TD_CUR", "TEAMX_ADD", "EXLIST_HI_ADD", "QB_RTD_CUR", "QB_OWN_STARTS", "HALF_LIFE_LATE", "RETURN_SETTLED", "NEWQB_CAREER_ATT", "NEWQB_PASS_MULT", "NEWQB_CAR_MULT"):     # 0.5/4 | 3/0.04
            globals()[k] = None if v == "None" else tuple(float(x) for x in v.split("/"))
            continue
        if k == "MATCHUP_EPA_BETA_POS":   # TE:0.5,WR:0.3
            globals()[k] = {a.split(":")[0]: float(a.split(":")[1]) for a in v.split(",") if a}
            continue
        if k in ("TGT_TRIM", "TOP_SHRINK", "TOP_RANK_BOOST", "TGT_TRIM_OWN", "SEASON_PULL", "TD_OWN_START", "TD_OWN_SHARE"):           # WR:0.85/8,TE:0.85/5.5 | WR:14/0.85
            globals()[k] = None if v == "None" else {
                a.split(":")[0]: tuple(float(x) for x in a.split(":")[1].split("/")) for a in v.split(",") if a}
            continue
        if k in ("POS_KT_MULT", "POS_KEFF_MULT", "ROUTE_MODEL_W_POS", "DEPTH_DEMOTE", "EXIT_KEEP_W",
                 "REC_TD_OWN_K", "SEASON_PULL_MIN_GAP", "SEASON_PULL_CONSERVE", "POS_SPREAD", "HALF_LIFE_TGT_POS", "VAC_EQ_POS", "CHANGED_KT_POS", "SHARE_PRIOR_FADE", "FADE_GROUPS"):
            globals()[k] = None if v == "None" else {
                a.split(":")[0]: float(a.split(":")[1]) for a in v.split(",") if a}
            continue
        if k == "RAIN_CUTS":        # "2:0.04/0.04/0.08,6:0.13/0.07/0.25" (test)
            globals()[k] = {float(t.split(":")[0]): tuple(float(x) for x in t.split(":")[1].split("/"))
                            for t in v.split(",") if t}
            continue
        try:
            globals()[k] = float(v)
        except ValueError:
            globals()[k] = (None if v == "None" else v if k in ("QB_STARTER_ONLY", "QB_RUSH_REST", "MATCHUP_MODE", "PRESEASON_ABSENT", "SLOT_MONOTONIC",
                                                                "INLINE_TEAM", "PRESEASON_FADE_WHO", "ROLE_PROMO_WHO", "EXLIST_REM_MODE", "GARBAGE", "TEAM_RATE_SRC",
                                                                "ROUTE_VAC", "TD_TOTAL_SIDE", "WX_WIND_SRC", "RAIN_SRC")
                            else tuple(float(x) if x.replace(".", "", 1).isdigit() else x
                                       for x in v.split(",") if x))
    prev_year = args.year - 1

    cur_rows, prev_rows = load_players(args.year), load_players(prev_year)
    teams_cur, teams_prev = load_teams(args.year), load_teams(prev_year)
    if TEAM_RATE_SRC:
        team_rate_src(teams_cur, args.year)
        team_rate_src(teams_prev, prev_year)
    cur_rows_real = cur_rows            # the real stat lines -- what the backtest grades
    if KNEELS_OUT:
        cur_rows, k_cur = strip_kneels(cur_rows, args.year)
        prev_rows, k_prev = strip_kneels(prev_rows, prev_year)
        strip_team_kneels(teams_cur, k_cur)
        strip_team_kneels(teams_prev, k_prev)
        globals()["_KNEEL_YDS_G"] = sum(y for _, y in k_prev.values()) / max(len(teams_prev), 1)
    games_cur, games_prev = load_games(args.year), load_games(prev_year)
    chart = load_depth_chart(args.year)
    if INLINE_SLOTS:
        # backtest: the chart before each week's first game; live: the newest
        g_prev = inline_games(prev_year, prev_rows, INLINE_SLOTS)
        team_ = collections.defaultdict(list)       # (team, pos, k) -> [(week, tgt, car)]
        if INLINE_TEAM in ("prev", "both"):
            for tm, _, p, k, a, b in g_prev:
                team_[(tm, p, k)].append((0, a, b))  # week 0: before every week
        if INLINE_TEAM in ("cur", "both"):
            for tm, wk, p, k, a, b in inline_games(args.year, cur_rows, INLINE_SLOTS):
                team_[(tm, p, k)].append((wk, a, b))
        globals()["_INLINE"] = {"table": inline_table(g_prev, INLINE_SLOTS),
                                "team": dict(team_), "year": args.year,
                                "day": {} if args.live else week_cutoffs(args.year)}

    tgt_cur, car_cur, pos, team_cur = shares_by_week(cur_rows)
    tgt_prev, car_prev, pos_prev, team_prev = shares_by_week(prev_rows)
    # players who were on the field but posted no stat line recorded a real
    # zero, not a missing week
    fill_observed_zeros(tgt_cur, car_cur, pos, args.year)
    exits = set() if EXIT_KEEP_W else None
    if SKILL_EXIT_DROP:
        conf = None
        if SKILL_EXIT_CONFIRM:
            tags_now = None
            if args.live and args.week:
                try:
                    sys.path.insert(0, HERE)
                    import availability as _av
                    tags_now = set(_av.sleeper_tags(args.year)[0])
                except Exception:
                    tags_now = None
            lg_of = None
            if BYE_AWARE and args.live and args.week:
                tm_of = {}                       # his team's last GAME before this week
                for r in cur_rows:
                    if int(r["week"]) < args.week:
                        tm_of[r["player_id"]] = r["team"]
                gw_ = collections.defaultdict(list)
                for (tm_, wk_) in games_cur:
                    if wk_ < args.week:
                        gw_[tm_].append(wk_)
                lg_of = {pid: max(gw_[t]) for pid, t in tm_of.items() if gw_.get(t)}
            conf = injury_confirmed(args.year, tags_now,
                                    (args.week - 1) if args.week else None, lg_of)
        drop_exit_weeks(tgt_cur, car_cur, load_snap_pct(args.year),
                        load_snap_pct(args.year - 1), positions=pos, confirmed=conf,
                        returning=first_games_back(args.year),
                        pregame=listed_pregame(args.year) if EXIT_PREGAME_KEEP else None,
                        collect=exits)
    if PBP_EXIT_DROP:
        drop_pbp_exits(tgt_cur, car_cur, args.year, collect=exits)
        drop_pbp_exits(tgt_prev, car_prev, args.year - 1)   # last season's: still dropped
    if exits:
        globals()["_EXIT_W"] = keep_exit_games(tgt_cur, car_cur, exits, pos)
        globals()["_EXITS"] = set(exits)
    if GARBAGE:
        gw_ = apply_garbage(tgt_cur, car_cur, args.year, pos)
        apply_garbage(tgt_prev, car_prev, args.year - 1, {**pos, **pos_prev})
        if GARBAGE == "weight":
            ew_ = dict(_EXIT_W)
            for pid_, wd_ in gw_.items():
                d_ = dict(ew_.get(pid_, {}))
                for w_, f_ in wd_.items():
                    d_[w_] = min(d_.get(w_, 1.0), f_)
                ew_[pid_] = d_
            globals()["_EXIT_W"] = ew_
    # shares_by_week only walks skill positions (they define the denominators),
    # so quarterbacks are absent from `pos` until we add them explicitly.
    for r in cur_rows:
        if r["position"] == "QB":
            pos.setdefault(r["player_id"], "QB")
    for r in prev_rows:
        if r["position"] == "QB":
            pos.setdefault(r["player_id"], "QB")
    eff = efficiency_means(prev_rows)
    lg = league_constants(teams_prev, prev_rows)
    imp_to_td = fit_implied_to_td(teams_prev, games_prev)          # prior season only
    skill_tgt = sum(num(r["targets"]) for r in prev_rows if r["position"] in POSITIONS)
    pass_att = sum(int(t["pass_att"]) for t in teams_prev.values())
    tgt_per_att = skill_tgt / pass_att if pass_att else 0.95
    tgt_pri, car_pri = tgt_prev, car_prev
    priors = build_priors(tgt_cur, car_cur, tgt_pri, car_pri, pos,
                          team_cur, team_prev, chart)
    if VAC_PRIOR_W:
        priors = apply_vacated(priors, tgt_prev, car_prev, team_prev, team_cur, chart, pos, pos_prev)
    globals()["_TURNOVER"] = team_turnover(tgt_prev, car_prev, team_prev, team_cur, chart, pos, pos_prev)
    globals()["_ROLE_PREV"] = role_prev(tgt_prev, car_prev, team_prev, pos_prev, pos)
    globals()["_ROLE_TEAM_CUR"] = dict(team_cur)
    if os.environ.get("PROJ_TURNOVER"):
        for tm_, (a_, b_) in sorted(_TURNOVER.items(), key=lambda kv: -kv[1][0]):
            print(f"  turnover {tm_}: targets {a_:.0%} carries {b_:.0%}")
    if DEPTH_DEMOTE:
        globals()["_DEPTH_FLAG"] = depth_flags(args.year, cur_rows)
    if TRADE_MULT:
        tw = collections.defaultdict(dict)
        for r in cur_rows:
            if r["position"] in ALL_POSITIONS:
                tw[r["player_id"]][(r["player_id"], int(r["week"]))] = r["team"]
        globals()["_TEAM_WEEK"] = tw
    if TEAM_YPC_W:
        tr_ = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        for r in cur_rows:
            k_ = (r["team"], int(r["week"]))
            if r["position"] in ("RB", "WR", "TE"):
                tr_[k_][0] += num(r.get("rushing_yards")); tr_[k_][1] += num(r.get("carries"))
            tr_[k_][2] += num(r.get("passing_tds"))
            tr_[k_][3] += num(r.get("rushing_tds"))
        globals()["_TEAM_RUSH"] = dict(tr_)
    if NEW_TEAM_MULT is not None:
        globals()["_PREV_TEAM"] = prev_team_map(prev_rows)
    if INJ_SNAP_FRAC:
        globals()["_INJ_LIMITED"] = injury_limited(args.year, INJ_SNAP_FRAC)
    if TIER_CAL_K:
        globals()["_TIER_RATIO"] = tier_ratios(cur_rows, prev_rows)
    if WH_RETURN or RETURN_OUT_DEFLATE is not None:
        def _rb_weeks(rows):
            d, trb = collections.defaultdict(dict), collections.defaultdict(float)
            for r in rows:
                if r["position"] != "RB":
                    continue
                c_, t_ = num(r.get("carries")), num(r.get("targets"))
                trb[(r["team"], int(r["week"]))] += c_
                if c_ + t_ > 0:
                    d[r["player_id"]][int(r["week"])] = (
                        r["team"], c_, (num(r.get("fantasy_points")) + num(r.get("fantasy_points_ppr"))) / 2)
            return d, trb
        wk_cur, trb_cur = _rb_weeks(cur_rows)
        wk_prev, trb_prev = _rb_weeks(prev_rows)
        prev_ = {}
        for pid, d in wk_prev.items():
            rb_ = sum(trb_prev[(t_, w)] for w, (t_, _, _) in d.items())
            sk_ = car_prev.get(pid, {})
            prev_[pid] = (sum(c_ for _, c_, _ in d.values()) / rb_ if rb_ else 0.0,
                          sum(p_ for _, _, p_ in d.values()) / len(d), len(d),
                          sum(sk_.values()) / len(sk_) if sk_ else 0.0)
        globals().update(_WH_WEEK=dict(wk_cur), _WH_TEAM_RB=dict(trb_cur), _WH_PREV=prev_)
        if WH_FILL_MODE:
            yd_ = collections.defaultdict(dict)
            for r in cur_rows:
                if r["position"] == "RB":
                    yd_[r["player_id"]][int(r["week"])] = (num(r.get("carries")), num(r.get("targets")),
                                                            num(r.get("rushing_yards")), num(r.get("receiving_yards")))
            globals()["_WH_YDS"] = dict(yd_)
        if WH_HEALTHY:
            globals()["_WH_PREGAME"] = listed_pregame(args.year, rest_ok=True)
    pre_now = {}
    if PRESEASON_W or PRESEASON_EFF:
        import preseason
        names_ = {}
        for r in prev_rows + cur_rows:
            names_[r["player_id"]] = r.get("player_display_name") or r.get("player_name", "")
        for pid, nm in depth_names(args.year).items():
            names_.setdefault(pid, nm)
        # live: a player with no stat line yet (un-debuted rookie, season-long
        # reserve) only gets a position from the chart further down, so his
        # preseason line never matched (Adam Randall BAL wk8 2026: 30 carries
        # ignored). The backtest has every player's position from his games.
        pos_pre = dict(pos)
        if args.live:
            for pid, p in chart_positions(args.year).items():
                pos_pre.setdefault(pid, p)
        pre_now = preseason.load(args.year, names_, pos_pre)
        globals()["_PRESEASON_RATES"] = preseason_rates(pre_now, pos)
        if PRESEASON_W:
            priors = apply_preseason(priors, pre_now, team_cur, pos,
                                     start_absences(pre_now, team_cur, tgt_cur, car_cur, games_cur,
                                                    args.week if args.live else None))

    # --- quarterback layer
    _QB_YEAR[0] = args.year
    if NEWQB_CAREER_ATT:
        _QB_ATT_WK.clear()
        for y_ in range(args.year - 4, args.year + 1):
            for r_ in load_players(y_) if os.path.exists(os.path.join(DATA, f"stats_player_week_{y_}.csv")) else []:
                if r_["position"] == "QB":
                    d_ = _QB_ATT_WK.setdefault(r_["player_id"], {})
                    k_ = (y_, int(r_["week"]))
                    d_[k_] = d_.get(k_, 0.0) + num(r_["attempts"])
    qb_patt, qb_ratt = qb_shares_by_week(cur_rows, teams_cur, record_team=True)
    qb_patt_p, qb_ratt_p = qb_shares_by_week(prev_rows, teams_prev)
    if NEW_QB_W is not None:
        _NEWQB_PREV.clear(); _NEWQB_CAREER.clear()
        for (tm_, wk_), r_ in teams_prev.items():
            t_, q_ = _NEWQB_PREV.get(tm_, (0.0, {}))
            _NEWQB_PREV[tm_] = (t_ + num(r_["pass_att"]), q_)
        for r_ in prev_rows:
            if r_["position"] == "QB" and r_["team"] in _NEWQB_PREV:
                q_ = _NEWQB_PREV[r_["team"]][1]
                q_[r_["player_id"]] = q_.get(r_["player_id"], 0.0) + num(r_["attempts"])
        if NEW_QB_MIN_ATT:
            for y_ in range(args.year - 4, args.year + 1):
                fp_ = os.path.join(DATA, f"stats_player_week_{y_}.csv")
                if not os.path.exists(fp_):
                    continue
                for r_ in csv.DictReader(open(fp_, encoding="utf-8")):
                    if r_["position"] == "QB" and r_.get("season_type", "REG") == "REG" and (
                            y_ < args.year or not args.live or int(r_["week"]) < args.week):
                        _NEWQB_CAREER[r_["player_id"]] = _NEWQB_CAREER.get(r_["player_id"], 0.0) + num(r_["attempts"])
    qb_eff = qb_efficiency_means(prev_rows)
    # (QB priors are no longer built here: the starter is decided inside
    # project_week from the depth chart, after availability filtering.)
    team_qbr_prev = {}
    for (tm, wk), r in teams_prev.items():
        team_qbr_prev.setdefault(tm, []).append(float(r["qb_rush_share"]))
    team_qbr_prev = {t: sum(v) / len(v) for t, v in team_qbr_prev.items()}
    _TEAM_TD_PREV.clear()
    for (tm, wk), r in teams_prev.items():
        a_ = _TEAM_TD_PREV.get(tm, (0.0, 0.0))
        _TEAM_TD_PREV[tm] = (a_[0] + num(r["pass_td"]), a_[1] + num(r["pass_td"]) + num(r["rush_td"]))
    qb_kw = dict(qb_patt=qb_patt, qb_ratt=qb_ratt,
                 qb_eff=qb_eff, team_qbr_prev=team_qbr_prev)
    cutoffs = week_cutoffs(args.year)
    route_now = route_full_now = None
    if ROUTE_LEAD_TGT or ROUTE_MODEL_W:
        import fl_routes
        fl_cur = fl_routes.load(args.year)
        route_now = {pid: {w: v["route_pct"] for w, v in wks.items()}
                     for pid, wks in fl_cur.items()}
        if ROUTE_MODEL_W:
            fl_prev = fl_routes.load(args.year - 1)
            route_full_now = {pid: dict(wks) for pid, wks in fl_cur.items()}
            lg_ = collections.defaultdict(lambda: [0.0, 0.0])
            pos_prev = {r["player_id"]: r["position"] for r in prev_rows}
            for pid, wks in fl_prev.items():
                rt = sum(v["routes"] for v in wks.values())
                tg = sum(v["tgt"] for v in wks.values())
                route_full_now.setdefault(pid, {})[0] = {"routes": rt, "tgt": tg}
                po = pos.get(pid) or pos_prev.get(pid)
                if po in ("RB", "WR", "TE"):
                    lg_[po][0] += tg; lg_[po][1] += rt
            route_full_now["_lg"] = {po: tg / rt for po, (tg, rt) in lg_.items() if rt}
    rz_now = None
    if RZ_EXP:
        import redzone
        redzone.LINE = int(RZ_LINE)
        played = collections.defaultdict(lambda: collections.defaultdict(dict))
        for yr, rows_ in ((args.year, cur_rows), (args.year - 1, prev_rows)):
            for r in rows_:
                if r["position"] in POSITIONS:
                    played[yr][r["player_id"]][int(r["week"])] = r["team"]
        rz_now = redzone.usage(args.year, played)
    hist_seasons = []
    for yr in range(args.year - 4, args.year):
        try:
            rows_ = load_players(yr)
        except FileNotFoundError:
            continue
        hist_seasons.append(strip_kneels(rows_, yr)[0] if KNEELS_OUT else rows_)
    _PWT.clear()
    for r_ in cur_rows:
        if r_.get("season_type", "REG") == "REG" and r_.get("position") in ("WR", "TE", "RB"):
            _PWT[(r_["player_id"], int(r_["week"]))] = (r_.get("team") or r_.get("recent_team"), num(r_["targets"]),
                                                       r_["position"])
    bt_eff = player_eff_by_week(cur_rows, prev_rows,
                                older=hist_seasons[-2::-1] if EFF_LAST_FULL else ())
    _QB_OWN.clear()
    if QB_OWN_PRIOR or QB_TRIM_OWN_EXEMPT:            # each QB's own runs in his past starts (test)
        yrs_ = [yr for yr in range(args.year - 4, args.year)
                if os.path.exists(os.path.join(DATA, f"stats_player_week_{yr}.csv"))]
        for back_, (yr, rows_) in enumerate(zip(reversed(yrs_), reversed(hist_seasons))):
            w_ = QB_RUSH_TD_DECAY ** back_
            try:
                tms_ = load_teams(yr)
            except FileNotFoundError:
                continue
            for r in rows_:
                if r["position"] != "QB" or r.get("season_type", "REG") != "REG" or num(r["attempts"]) < 15:
                    continue
                t_ = tms_.get((r["team"], int(r["week"])))
                ra_ = num(t_["rush_att"]) if t_ else 0.0
                if ra_ <= 0:
                    continue
                o_ = _QB_OWN.setdefault(r["player_id"], [0.0, 0.0, 0.0])
                o_[0] += w_ * min(num(r["carries"]) / ra_, 1.0); o_[1] += w_; o_[2] += w_ * num(r["carries"])
    bt_qbr = qb_rush_hist(cur_rows, hist_seasons)
    bt_qbp = qb_pass_hist(cur_rows, hist_seasons)
    if QB_YPC_HEALTHY:
        ip_ = os.path.join(DATA, f"injuries_{args.year}.csv")
        if os.path.exists(ip_):
            with open(ip_, newline="", encoding="utf-8-sig") as fh:
                globals()["_QB_LISTED"] = {
                    (r["gsis_id"], int(r["week"])): (r.get("report_status") or "").strip()
                    for r in csv.DictReader(fh)
                    if r.get("position") == "QB" and r.get("game_type", "REG") == "REG"
                    and (r.get("practice_primary_injury") or r.get("report_primary_injury"))
                    and (r.get("report_status") or "").strip() != "Out"}
    globals()["_QB_RYD"] = qb_rush_yds_hist(cur_rows, hist_seasons[-int(QB_YPC_SEASONS):] if QB_YPC_SEASONS else [])
    bt_prov = qb_rush_td_proven(hist_seasons, min_seasons=QB_RUSH_TD_MIN_SEASONS)
    bt_rbp = rb_rush_td_proven(hist_seasons)
    tp_acc = collections.defaultdict(list)
    for (tm_, _w), r_ in teams_prev.items():
        tp_acc[tm_].append((int(r_["plays"]), float(r_["pass_rate"])))
    qb_kw["team_of"] = team_cur
    qb_kw["carry_hist"] = carry_games(cur_rows, hist_seasons[-2:])
    qb_kw["team_prior"] = {t: (sum(a for a, _ in v) / len(v), sum(b for _, b in v) / len(v))
                           for t, v in tp_acc.items()}

    if args.live:
        if not args.week:
            ap.error("--live requires --week")
        roster, asof = current_roster(args.year)
        for pid, p in chart_positions(args.year).items():
            pos.setdefault(pid, p)
        # POOL ADDS (Joe 2026-11-15, Nate Carter KC wk10: "he is the backup"): a player Joe put on
        # a team -- a team-moves row, or a review-sheet row with a team and a play call -- but who
        # is on no current depth chart and has no game this season (a practice-squad call-up) was
        # in neither `pos` nor the priors, so the pool filter dropped him whatever the sheet said.
        # He now gets a position (his last season, else the nflverse roster, else the sheet) and a
        # prior like any off-chart player (no history -> the deep-slot / NO_HISTORY_RB_RANK start).
        pool_adds = pool_add_players(args.year, args.week, pos, pos_prev,
                                     sheet=not args.ignore_sheet)
        globals()["_POOL_ADDS"] = set(pool_adds)
        for pid_, (tm_, po_, why_) in pool_adds.items():
            pos.setdefault(pid_, po_)
            print(f"  pool add: {pid_} {po_} {tm_} ({why_})")
        priors = build_priors(tgt_cur, car_cur, tgt_pri, car_pri, pos,
                              team_cur, team_prev, chart,
                              extra_ids=set(roster) | set(pool_adds))
        if VAC_PRIOR_W:
            priors = apply_vacated(priors, tgt_prev, car_prev, team_prev,
                                   {**roster, **team_cur}, chart, pos, pos_prev)
        globals()["_TURNOVER"] = team_turnover(tgt_prev, car_prev, team_prev,
                                               {**roster, **team_cur}, chart, pos, pos_prev)
        globals()["_ROLE_PREV"] = role_prev(tgt_prev, car_prev, team_prev, pos_prev, pos)
        globals()["_ROLE_TEAM_CUR"] = {**roster, **team_cur}
        if pre_now and PRESEASON_W:
            tm_all = {**roster, **team_cur}
            priors = apply_preseason(priors, pre_now, tm_all, pos,
                                     start_absences(pre_now, tm_all, tgt_cur, car_cur, games_cur,
                                                    args.week))
        played = {r["player_id"]: r["team"] for r in cur_rows
                  if r["position"] in ALL_POSITIONS and int(r["week"]) < args.week}
        active = {**roster, **played}          # season usage wins on team
        # ...except after a TRADE: the newest depth chart has him somewhere else
        # than his last game (Marvin Harrison Jr., ARI -> HOU, wk6 2026). The new
        # team wins, and his old team treats him as gone (VAC hands his share
        # to his old teammates, since team_cur still points there).
        for pid_, tm_new in roster.items():
            if pid_ in played and played[pid_] != tm_new:
                print(f"  team change: {pid_} {played[pid_]} -> {tm_new} (newest depth chart)")
                active[pid_] = tm_new
        # ...and a trade the depth chart has not caught up with yet: the
        # team-moves file (Joe, 2026-11-04: Brissett ARI -> BAL two days before
        # BAL plays). Same effect as above -- the new team wins. A fact, not a
        # call, so it applies to the model-only run too.
        for mv in load_team_moves(args.year, args.week):
            if active.get(mv["player_id"]) != mv["to_team"]:
                print(f"  team change: {mv['player']} {active.get(mv['player_id'], '-')} -> "
                      f"{mv['to_team']} (team-moves file)")
            active[mv["player_id"]] = mv["to_team"]
        # ...and a sheet-only pool add (no team-moves row): the sheet's team
        for pid_, (tm_, _po, why_) in pool_adds.items():
            if why_ == "review sheet" and pid_ not in active:
                active[pid_] = tm_
        # ...and SLEEPER's team for anyone who has played this season: it catches a signing or
        # trade within hours, before the depth chart / roster file (Kendre Miller, cut by NO
        # 2026-11-07, DAL by the 11th -- Joe 2026-11-12). The team-moves file (Joe's word) wins.
        try:
            import availability as _av
            _moved = {mv["player_id"] for mv in load_team_moves(args.year, args.week)}
            _fix = {"LAR": "LA", "JAC": "JAX", "WSH": "WAS", "OAK": "LV"}
            _teams = {tm for (tm, _w) in games_cur}
            # by name + position among this season's players (Sleeper's gsis_id is mostly blank,
            # and a just-cut player is on no depth chart to match through)
            _byname = collections.defaultdict(set)
            for r_ in cur_rows:
                if r_["position"] in ALL_POSITIONS and r_["player_id"] in played:
                    _byname[(_av.norm_name(r_["player_display_name"]), r_["position"])].add(r_["player_id"])
            _blob, _ = _av._sleeper_blob()
            for v_ in (_blob or {}).values():
                if not isinstance(v_, dict) or not v_.get("team"):
                    continue
                nm_ = f"{v_.get('first_name', '')} {v_.get('last_name', '')}".strip()
                ids_ = _byname.get((_av.norm_name(nm_), v_.get("position")), ())
                if len(ids_) != 1:
                    continue
                pid_ = next(iter(ids_))
                t_ = _fix.get(v_["team"], v_["team"])
                if pid_ not in _moved and t_ in _teams and active.get(pid_) != t_:
                    print(f"  team change: {nm_} {active.get(pid_, '-')} -> {t_} (Sleeper)")
                    active[pid_] = t_
        except Exception as e_:
            print(f"  Sleeper team check skipped ({type(e_).__name__}: {e_})")
        # BYE WEEKS: only teams with a game this week. Without this the bye teams
        # were projected anyway (wk5 2026 CAR, KC; wk6 CIN, DET, MIA, MIN).
        playing = {tm for (tm, wk_) in games_cur if wk_ == args.week}
        if playing:
            byes = sorted({t for t in active.values() if t not in playing})
            active = {p_: t for p_, t in active.items() if t in playing}
            if byes:
                print(f"  bye week: {', '.join(byes)}")
        active = {p: t for p, t in active.items() if p in pos}
        import availability
        import read_review
        # CURRENT ranks (not the preseason prior) -- the rotation check needs to
        # know who is listed where right now.
        rank_now = {pid: rk for pid, (p_, rk) in
                    load_depth_chart(args.year, cutoff="9999-01-01").items()}
        if args.ignore_sheet:
            review, problems, flags, roles, sheet_only, sheet_chances = {}, [], {}, {}, {}, {}
        else:
            import review_book
            review_book.sync(args.year, args.week)   # calls made in the workbook
            review, problems = read_review.load(args.year, args.week)
            flags = read_review.load_flags(args.year, args.week)
            roles = read_review.load_roles(args.year, args.week)
            sheet_only = read_review.load_only(args.year, args.week)
            sheet_chances = read_review.load_chances(args.year, args.week)
        # FULL: games he LEFT hurt (snaps under SKILL_EXIT_FRAC of his usual)
        # come out of his history -- Joe's call that he is back at 100%. The
        # blanket version (every confirmed WR/TE exit) tested slightly worse,
        # so it is per player, on the review sheet.
        # "Usual" = his best game THIS season (2026-10-29, Joe on McConkey: "the
        # only full game he played was week 3" -- his 49% wk1 and 46% wk2 had
        # nothing earlier to compare against). Not last season: a role that
        # shrank this season would lose every real game; rookies have none.
        # A short game he LEFT hurt (and was not listed for going in) counts as
        # the part he played healthy (2026-10-29, Joe on McConkey wk1: "he got
        # hurt essentially at half time, his usage before that was really
        # good"); a short game he was already listed for is dropped.
        if flags:
            sp_all = load_snap_pct(args.year)
            full_ids = [pid for pid, fl in flags.items() if fl == "FULL"]
            pre_ = listed_pregame(args.year) if full_ids else set()
            for pid in full_ids:
                sp = sp_all.get(pid, {})
                drop_, left_ = full_plan(pid, sp, args.week, exits or set(), pre_, pos.get(pid))
                for w in drop_:
                    for d_ in (tgt_cur, car_cur):
                        d_.get(pid, {}).pop(w, None)
                    print(f"  FULL: dropped wk{w} for {pid} ({sp[w]:.0%} of snaps"
                          + (", listed before the game)" if (pid, w) in pre_ else ")"))
                if not left_:
                    continue
                import partial_games
                tm_wk = {(r["player_id"], int(r["week"])): r["team"] for r in cur_rows
                         if r["player_id"] == pid}
                for w in left_:
                    tm_wk.setdefault((pid, w), team_cur.get(pid))
                info = partial_games.estimate({(pid, w) for w in left_}, tm_wk,
                                              partial_games.team_plays(args.year, pos), sp_all,
                                              None, partial_games.pbp_exit_secs(args.year))
                for w in left_:
                    f_, rt_, rc_ = info.get((pid, w), (0.0, 0.0, 0.0))
                    if f_ <= 0 or (rt_ <= 0 and rc_ <= 0):
                        for d_ in (tgt_cur, car_cur):
                            d_.get(pid, {}).pop(w, None)
                        print(f"  FULL: dropped wk{w} for {pid} (left before any targets or carries)")
                        continue
                    for d_, r_ in ((tgt_cur, rt_), (car_cur, rc_)):
                        if r_ > 0 and w in d_.get(pid, {}):
                            d_[pid][w] = min(d_[pid][w] / r_, 1.0)
                    _EXIT_W.setdefault(pid, {})[w] = f_
                    _EXITS.discard((pid, w))
                    _FULL_LEFT.add((pid, w))
                    if route_now and w in route_now.get(pid, {}):
                        route_now[pid][w] = min(route_now[pid][w] / f_, 1.0)
                    if route_full_now and w in route_full_now.get(pid, {}):
                        v_ = dict(route_full_now[pid][w])
                        v_["route_pct"] = min(v_["route_pct"] / f_, 1.0)
                        route_full_now[pid][w] = v_
                    print(f"  FULL: wk{w} for {pid} counted as the part he played healthy"
                          f" ({f_:.0%} of the game; target share {tgt_cur.get(pid, {}).get(w, 0):.0%})")
        # FULL / SPLIT on a returning back: Joe overrules the workhorse-return
        # call either way (2026-10-30)
        # (EVEN is a SPLIT too: an even share is not a workhorse return)
        globals()["_QB_RUSH"] = {} if args.ignore_sheet else read_review.load_rush(args.year, args.week)
        for pid, n_ in _QB_RUSH.items():
            print(f"  RUSH: {pid} -- {n_:g} QB rushing attempts (sheet)")
        globals()["_QB_YPC_CALL"] = {} if args.ignore_sheet else read_review.load_rush(
            args.year, args.week, read_review.parse_ypc)
        for pid, y_ in _QB_YPC_CALL.items():
            print(f"  YPC: {pid} -- {y_:g} yards per carry (sheet)")
        globals()["_TGT_CALL"] = {} if args.ignore_sheet else read_review.load_tgt(args.year, args.week)
        globals()["_TD_CALL"] = {} if args.ignore_sheet else read_review.load_tgt(args.year, args.week, "tds")
        for pid, n_ in _TD_CALL.items():
            print(f"  TDs: {pid} -- {n_:g} total TDs (sheet)")
        for pid, n_ in _TGT_CALL.items():
            print(f"  TARGETS: {pid} -- {n_:g} targets (sheet)")
        globals()["_QB_PPCT"] = {} if args.ignore_sheet else read_review.load_ppct(args.year, args.week)
        for pid, f_ in _QB_PPCT.items():
            print(f"  PASSING %: {pid} -- x{f_:.2f} (sheet)")
        for g_, c_ in (("_QB_CPCT", "cpct"), ("_QB_INTS", "ints"), ("_QB_YCMP", "ycmp")):
            globals()[g_] = {} if args.ignore_sheet else read_review.load_qb_cell(args.year, args.week, c_)
        globals()["_QB_PTD"] = {} if args.ignore_sheet else read_review.load_ptd(args.year, args.week)
        for pid, t_ in _QB_PTD.items():
            print(f"  PASS TDs: {pid} -- {t_:g} (sheet)")
        globals()["_WH_FORCE"] = {pid: ("SPLIT" if fl == "EVEN" else fl) for pid, fl in flags.items()
                                  if fl in ("FULL", "SPLIT", "EVEN")}
        for pid, fl in flags.items():
            if fl == "SPLIT":
                print(f"  SPLIT: {pid} -- no workhorse return, his backups keep their share")
        # START: this QB is his team's starter (rank 0 beats every depth rank)
        qrank_live = dict(qb_ranks_as_of(args.year, "9999"))
        for pid, fl in flags.items():
            if fl == "START":
                qrank_live[pid] = 0
                print(f"  START: {pid} set as his team's starting QB")
        for pid, (grp_, k_) in roles.items():
            if grp_ == "QB" and k_ == 1 and qrank_live.get(pid) != 0:
                qrank_live[pid] = 0
                print(f"  ROLE QB1: {pid} set as his team's starting QB")
        for who, what in problems:
            print(f"  !! review sheet: could not read {what!r} for {who} "
                  f"-- treated as PLAY")
        avail, reason = availability.build(args.year, args.week, candidates=active,
                                           depth_rank=rank_now, review=review,
                                           positions=pos)
        globals()["_TEAM_ADJ"] = {} if args.ignore_sheet else load_team_adjust(args.year, args.week)
        for tm_, a_ in _TEAM_ADJ.items():
            print(f"  team sheet: {tm_} " + ", ".join(f"{k} {v:g}" for k, v in a_.items()))
        # WEATHER OVERRIDE (2026-12-08, Joe: "I'm good with an override of the weather"): his wind / rain for a game
        # replace the forecast for both teams before any weather rule reads them
        for tm_, a_ in _TEAM_ADJ.items():
            g_ = games_cur.get((tm_, args.week))
            if not g_ or not ("wind" in a_ or "rain" in a_):
                continue
            for k_ in ((tm_, args.week), (g_.get("opp"), args.week)):
                if k_ in games_cur:
                    if "wind" in a_:
                        games_cur[k_]["wind"] = a_["wind"]
                    if "rain" in a_:
                        games_cur[k_]["rain"] = a_["rain"]
            print(f"  WEATHER (your call): {tm_}/{g_.get('opp')} -- " + ", ".join(
                f"{k} {a_[k]:g}" for k in ("wind", "rain") if k in a_))
        if args.pool:
            # RE-RUN a past week with the player pool as it was LOCKED: today's
            # Sleeper tags would otherwise rule out players who did play then.
            with open(args.pool, newline="", encoding="utf-8") as fh:
                pool = {r["player_id"] for r in csv.DictReader(fh)}
            for pid_ in list(avail):
                if pid_ not in pool:
                    if avail[pid_] > 0:
                        reason[pid_] = "not in the locked pool"
                    avail[pid_] = 0.0
                elif avail[pid_] <= 0 and review.get(pid_) != 0.0:
                    # today's tags removed him; the locked pool says he played
                    # then. An explicit OUT on the sheet stays OUT (2026-10-27:
                    # "or 1.0" turned a re-run's Spears OUT back into a full go)
                    avail[pid_] = review.get(pid_, 1.0)
        name = {r["player_id"]: r["player_display_name"] for r in cur_rows}
        for r in load_players(prev_year):
            name.setdefault(r["player_id"], r["player_display_name"])
        # 61 players -- rookies, and anyone who missed all of last season -- appear
        # on the depth chart but in neither stats file. Take their name from there.
        dpath = os.path.join(DATA, f"depth_charts_{args.year}.csv")
        if os.path.exists(dpath):
            for gid_, nm_ in _depth_chart_names(args.year, dpath).items():
                name.setdefault(gid_, nm_)
        # ...and a sheet add in none of those: the roster file (2026-12-25, Joe Mixon SEA: practice squad, no stats in two
        # seasons, on no chart -> projected with a blank name)
        rpath_ = os.path.join(DATA, f"roster_{args.year}.csv")
        if any(p_ not in name for p_ in _POOL_ADDS) and os.path.exists(rpath_):
            with open(rpath_, newline="", encoding="utf-8") as fh:
                for r_ in csv.DictReader(fh):
                    if r_.get("gsis_id") in _POOL_ADDS and r_.get("full_name"):
                        name.setdefault(r_["gsis_id"], r_["full_name"])
        if TEAMX:
            st_ = teamx_replay(args.year, args.week, args.set, args.version)
            if st_ is not None:
                tms_ = sorted(set(active.values()))
                globals()["_TEAMX_ADJ"] = teamx_check(st_, args.week, tms_)
                globals()["_TEAMX_LAST"] = []
                for tm_ in sorted(st_["on"]):
                    if tm_ not in tms_:
                        continue
                    h_ = [m for _, m in st_["hist"].get(tm_, [])]
                    sg_ = st_["on"][tm_]
                    d_ = _TEAMX_ADJ.get(tm_, 0.0)
                    _TEAMX_LAST.append((tm_, len(h_), sum(m * sg_ > 0 for m in h_), sum(h_) / len(h_), d_,
                                        st_["since"].get(tm_)))
                    print(f"  team exception list: {tm_} -- passed {'MORE' if sg_ > 0 else 'LESS'} than projected in "
                          f"{sum(m * sg_ > 0 for m in h_)} of {len(h_)} games (avg {100 * sum(h_) / len(h_):+.1f} pts of "
                          f"pass share), on since wk{st_['since'].get(tm_)}: share {100 * d_:+.1f} pts"
                          + (" -- team sheet pass rate wins" if _TEAM_ADJ.get(tm_, {}).get("pass_rate") else ""))
                if not args.out:
                    sfx_ = "" if args.version == "current" else "_" + args.version
                    with open(os.path.join(DATA, f"teamx_{args.year}_wk{args.week:02d}{sfx_}.csv"),
                              "w", newline="", encoding="utf-8") as fh:
                        w_ = csv.writer(fh)
                        w_.writerow(["team", "games", "games_same_way", "avg_share_miss", "share_change", "on_since_wk"])
                        for row_ in _TEAMX_LAST:
                            w_.writerow([row_[0], row_[1], row_[2], round(row_[3], 4), round(row_[4], 4), row_[5]])
        # one projection with a given availability (the hedges below run two)
        def _run(av):
            return project_week(args.week, teams_cur=teams_cur, games=games_cur,
                                tgt_cur=tgt_cur, car_cur=car_cur, pos=pos,
                                priors=priors, eff=eff, lg=lg, imp_to_td=imp_to_td,
                                tgt_per_att=tgt_per_att, active=active, avail=av,
                                qb_games=team_games(teams_cur, args.week),
                                qb_rank=qrank_live,
                                player_eff=bt_eff, qb_rush=bt_qbr, qb_pass=bt_qbp,
                                qb_td_proven=bt_prov, rb_td_proven=bt_rbp,
                                rz_use=rz_now, route_pct=route_now,
                                route_full=route_full_now, **qb_kw)
        # QB START CHANCE (2026-10-15). On a quarterback, a review-sheet number
        # under 100 is the chance he STARTS: the team is projected once with him
        # and once with his backup, and every player on it is blended by that
        # chance -- how the sites hedge an uncertain starter. 2026 wks 3-5: on
        # the 91 games with a settled starter our QBs beat consensus (6.53 vs
        # 6.75); the whole gap was three all-or-nothing starter calls (Keenum,
        # Bagent, Mariota). A plain usage cut could not hedge: Lamar at 60% went
        # 18.3 -> 17.8, Huntley 1.2 -> 1.9.
        # ROLES (role_multipliers): one run with everyone who plays at full
        # usage gives each slot's work; the sheet's players take their slots,
        # and the role multiplier rides on top of any number in the call column
        grp_roles = {p_: ro_ for p_, ro_ in roles.items() if ro_[0] != "QB"}
        goal_ = {}                                       # pid -> usage he is given
        if grp_roles:
            pre_ = _run({p_: (1.0 if m_ > 0 else 0.0) for p_, m_ in avail.items()})
            groups_ = collections.defaultdict(dict)
            for p_, v_ in pre_.items():
                po_ = pos.get(p_)
                if po_ in ("RB", "WR", "TE"):
                    groups_[(active[p_], po_)][p_] = v_.get("targets", 0.0) + (
                        v_.get("rush_att", 0.0) if po_ == "RB" else 0.0)
            for p_, (grp_, k_) in grp_roles.items():
                if p_ not in pre_:
                    print(f"  !! role {grp_}{k_} for {name.get(p_, p_)}: not projected to play -- ignored")
                elif pos.get(p_) != grp_:
                    print(f"  !! role {grp_}{k_} for {name.get(p_, p_)}: he is a {pos.get(p_)} -- ignored")
            if ROLE_NORMAL:
                vol_ = collections.defaultdict(lambda: [0.0, 0.0])   # team -> skill targets, carries
                for p_, v_ in pre_.items():
                    if pos.get(p_) in POSITIONS:
                        vol_[active[p_]][0] += v_.get("targets", 0.0)
                        vol_[active[p_]][1] += v_.get("rush_att", 0.0)
                import partial_games
                sp_c, sp_p = load_snap_pct(args.year), load_snap_pct(prev_year)
                pre_c, pre_p = listed_pregame(args.year, True), listed_pregame(prev_year, True)
                dr_c, dr_p = dressed_by_game(args.year), dressed_by_game(prev_year)
                tm_c = {(r["player_id"], int(r["week"])): r["team"] for r in cur_rows}
                tm_p = {(r["player_id"], int(r["week"])): r["team"] for r in prev_rows}
                ex_ = {(p_, w_) for p_, w_ in (exits or set()) if p_ in grp_roles and (p_, w_) not in _FULL_LEFT}
                part_ = partial_games.estimate(ex_, tm_c, partial_games.team_plays(args.year, pos), sp_c,
                                               None, partial_games.pbp_exit_secs(args.year)) if ex_ else {}

                def ahead_(q_, w, tg_, ca_, old_, rb_):
                    """his usage share going into week w: that season's earlier
                    games, else the season before (old_), else None"""
                    for t_, c_, before_ in ((tg_, ca_, w),) + (((old_[0], old_[1], 99),) if old_ else ()):
                        ws_ = [x for x in set(t_.get(q_, {})) | set(c_.get(q_, {})) if x < before_]
                        if ws_:
                            return sum(t_.get(q_, {}).get(x, 0.0) + (c_.get(q_, {}).get(x, 0.0) if rb_ else 0.0)
                                       for x in ws_) / len(ws_)
                    return None

                def normal_games(p_, above_, with_=()):
                    """his healthy games in which every player placed above him
                    dressed and was already ahead of him going in, and every
                    player in with_ (the ones he jumps over) dressed"""
                    rb_ = pos.get(p_) == "RB"
                    games_ = []
                    for cur_, tg_, ca_, sp_, pl_, tw_, dr_, old_ in (
                            (True, tgt_cur, car_cur, sp_c, pre_c, tm_c, dr_c, (tgt_prev, car_prev)),
                            (False, tgt_prev, car_prev, sp_p, pre_p, tm_p, dr_p, None)):
                        wks_ = sorted(w for w in set(tg_.get(p_, {})) | set(ca_.get(p_, {}))
                                      if not cur_ or w < args.week)
                        best_ = max((sp_.get(p_, {}).get(w, 0.0) for w in wks_), default=0.0)
                        for w in wks_:
                            t_, c_, wt_ = tg_.get(p_, {}).get(w, 0.0), ca_.get(p_, {}).get(w, 0.0), 1.0
                            if (p_, w) in pl_ or (cur_ and (p_, w) in _INJ_LIMITED):
                                continue                      # listed going in / played hurt
                            if any(a_ not in dr_.get((tw_.get((p_, w)), w), {}) for a_ in (*above_, *with_)):
                                continue                      # someone ahead of / beside him was out
                            mine_ = ahead_(p_, w, tg_, ca_, old_, rb_) or 0.0
                            them_ = [ahead_(a_, w, tg_, ca_, old_, rb_) for a_ in above_]
                            if any(x_ is None or x_ <= mine_ for x_ in them_):
                                continue                      # the order was different then
                            if cur_ and (p_, w) in _FULL_LEFT:  # FULL already made it his healthy part
                                wt_ = _EXIT_W.get(p_, {}).get(w, 1.0)
                            elif cur_ and (p_, w) in ex_:     # left hurt: the part he played healthy
                                f_, rt_, rc_ = part_.get((p_, w), (0.0, 0.0, 0.0))
                                if f_ <= 0:
                                    continue
                                t_ = min(t_ / rt_, 1.0) if rt_ > 0 else t_
                                c_ = min(c_ / rc_, 1.0) if rc_ > 0 else c_
                                wt_ = f_
                            elif sp_.get(p_, {}).get(w, 0.0) < FULL_FRAC * best_:
                                continue                      # a short game
                            games_.append((tw_.get((p_, w)), wt_, t_, c_))
                    return games_

                ex_p = set()
                drop_pbp_exits(tgt_prev, car_prev, prev_year, collect=ex_p)

                def crew_slots(crew_, tm_, po_):
                    """ROLE_SLOT_CREW: {slot index: (target share, carry share)}
                    the k-th of crew_ (by usage going in) had, over games for
                    tm_ in which all of them were active and none was hurt
                    (listed going in, played hurt, left hurt -- low snaps alone
                    are a backup's normal game) and nobody else at the position
                    was ahead of them going in (per-game personnel)"""
                    rb_ = po_ == "RB"
                    acc_ = collections.defaultdict(list)
                    for cur_, tg_, ca_, pl_, dr_, old_, hurt_ in (
                            (True, tgt_cur, car_cur, pre_c, dr_c, (tgt_prev, car_prev),
                             set(exits or ()) | _FULL_LEFT | set(_INJ_LIMITED)),
                            (False, tgt_prev, car_prev, pre_p, dr_p, None, ex_p)):
                        for (t_, w), who_ in dr_.items():
                            if t_ != tm_ or (cur_ and w >= args.week) or any(q_ not in who_ for q_ in crew_):
                                continue
                            if any((q_, w) in pl_ or (q_, w) in hurt_ for q_ in crew_):
                                continue                      # someone was hurt
                            go_ = {q_: ahead_(q_, w, tg_, ca_, old_, rb_) for q_ in crew_}
                            if any(v is None for v in go_.values()):
                                continue
                            lo_ = min(go_.values())
                            if any(ps_ == po_ and q_ not in crew_ and (ahead_(q_, w, tg_, ca_, old_, rb_) or 0.0) > lo_
                                   for q_, ps_ in who_.items()):
                                continue                      # someone else was ahead of them then
                            for k_, q_ in enumerate(sorted(crew_, key=lambda q: -go_[q])):
                                acc_[k_].append((tg_.get(q_, {}).get(w, 0.0), ca_.get(q_, {}).get(w, 0.0)))
                    return {k_: (sum(a for a, _ in v) / len(v), sum(b for _, b in v) / len(v))
                            for k_, v in acc_.items() if len(v) >= ROLE_NORMAL_MIN}
            for (tm_, po_), usage_ in groups_.items():
                want_ = {p_: k_ for p_, (grp_, k_) in grp_roles.items() if p_ in usage_ and grp_ == po_}
                if not want_:
                    continue
                own_ = {}
                placed_, order_ = role_slots(usage_, want_)
                slot_ = {p_: usage_[order_[i_]] for i_, p_ in enumerate(placed_)}
                if ROLE_NORMAL:
                    for i_, p_ in enumerate(placed_):
                        if (p_ in want_ and i_ < order_.index(p_)) or \
                                (ROLE_NORMAL_DOWN and i_ > order_.index(p_)):   # moved up / down
                            # moved up: the players he jumps over must have
                            # played too -- not his fill-in games (Allen RB1
                            # over Hall wk8: 19.2 touches from Hall's 4 missed)
                            jumped_ = [q_ for q_ in order_[:order_.index(p_)] if q_ in placed_[i_ + 1:]]
                            on_ = own_normal(normal_games(p_, placed_[:i_], jumped_), tm_)
                            if on_:
                                own_[p_] = on_[0] * vol_[tm_][0] + (on_[1] * vol_[tm_][1] if po_ == "RB" else 0.0)
                slotw_ = {}
                changed_ = [i_ for i_, p_ in enumerate(placed_) if order_[i_] != p_]
                if ROLE_NORMAL and ROLE_SLOT_CREW and changed_:
                    # the model's combined work for the changed slots, split the
                    # way those slots usually split it with these players active
                    sh_ = crew_slots(placed_[:max(changed_) + 1], tm_, po_)
                    if all(k_ in sh_ for k_ in changed_):
                        u_ = {k_: sh_[k_][0] * vol_[tm_][0] + (sh_[k_][1] * vol_[tm_][1] if po_ == "RB" else 0.0)
                              for k_ in changed_}
                        tot_ = sum(usage_[placed_[k_]] for k_ in changed_)
                        if sum(u_.values()) > 0:
                            for k_ in changed_:
                                slotw_[k_] = tot_ * u_[k_] / sum(u_.values())
                                slot_[placed_[k_]] = slotw_[k_]
                work_ = role_work(usage_, want_, own_, slotw_)
                for p_, mm_ in role_multipliers(usage_, want_, own_, slotw_).items():
                    if abs(mm_ - 1.0) > 1e-6:
                        goal_[p_] = work_[p_] * avail.get(p_, 1.0)
                        avail[p_] = avail.get(p_, 1.0) * mm_
                        note_ = ""
                        if placed_.index(p_) in slotw_:
                            note_ = f", the slot's usual split with these players active {slotw_[placed_.index(p_)]:.1f}"
                        if p_ in own_ and abs(work_[p_] - slot_[p_]) > 1e-9:
                            note_ = (f", his normal when healthy {own_[p_]:.1f}"
                                     if placed_.index(p_) < order_.index(p_) else
                                     f", his workload with the players above him playing {own_[p_]:.1f}")
                            if work_[p_] < own_[p_] - 1e-9:
                                note_ += f" (capped at the player above him, {work_[p_]:.1f})"
                        print(f"  ROLE: {name.get(p_, p_)} ({tm_} {po_}"
                              + (f"{want_[p_]}" if p_ in want_ else ", moved by the others")
                              + f") usage x{mm_:.2f}" + note_)
        # EVEN (2026-11-03, Joe: Hall / Allen "split" meant 50/50): the players
        # marked EVEN at one position on a team share their combined work
        # equally, after any roles -- each keeps his own efficiency, and the
        # rest of the team is untouched
        evens_ = collections.defaultdict(list)
        for p_, fl_ in flags.items():
            if fl_ == "EVEN" and p_ in active and avail.get(p_, 1.0) > 0 and pos.get(p_) in ("RB", "WR", "TE"):
                evens_[(active[p_], pos[p_])].append(p_)
        evens_ = {k_: v_ for k_, v_ in evens_.items() if len(v_) >= 2}
        if evens_:
            now_ = _run(avail)
            for (tm_, po_), ps_ in evens_.items():
                use_ = {p_: (goal_[p_] if p_ in goal_ else
                             now_.get(p_, {}).get("targets", 0.0)
                             + (now_.get(p_, {}).get("rush_att", 0.0) if po_ == "RB" else 0.0))
                        for p_ in ps_}
                eg_ = even_goals(use_, ps_)
                for p_, g_ in eg_.items():
                    avail[p_] = avail.get(p_, 1.0) * g_ / use_[p_]
                    goal_[p_] = g_
                print(f"  EVEN: {tm_} {po_} " + ", ".join(f"{name.get(p_, p_)} {use_[p_]:.1f}" for p_ in ps_)
                      + (f" -> {next(iter(eg_.values())):.1f} each" if eg_ else " (fewer than two playing -- ignored)"))
        # the team's shares re-balance around the moved players: re-run and
        # correct every moved player toward his goal until all are within
        # 2% (up to 4 runs). Two fixed passes see-sawed on a swapped pair --
        # cutting Hall handed Allen 2 more touches (goal 18.9, got 21.0)
        for _ in range(4 if goal_ else 0):
            mid_ = _run(avail)
            got_ = {p_: (mid_[p_].get("targets", 0.0) + (mid_[p_].get("rush_att", 0.0)
                                                          if pos.get(p_) == "RB" else 0.0))
                    if p_ in mid_ else 0.0 for p_ in goal_}
            if all(abs(got_[p_] - g_) <= 0.02 * g_ for p_, g_ in goal_.items() if got_[p_] > 0):
                break
            for p_, g_ in goal_.items():
                if got_[p_] > 0:
                    avail[p_] *= min(max(g_ / got_[p_], 1 / ROLE_MAX_MULT), ROLE_MAX_MULT)
        hedge = {pid_: m for pid_, m in review.items()
                 if pos.get(pid_) == "QB" and 0 < m < 1 and pid_ in active}
        # CHANCE TO PLAY, any position ("chance 25" on the sheet, 2026-10-16):
        # teammates blended by the chance; his OWN line stays "if he plays",
        # since only players who play are graded.
        chances = {pid_: c_ for pid_, c_ in sheet_chances.items()
                   if pid_ in active and 0 < c_ < 1}
        hedge.update(chances)
        # "N ONLY" PASS-CATCHERS, QB SIDE (2026-10-25, Joe: "we have Puka lower at
        # like 70%, shouldn't that affect Stafford as well"): the receivers keep
        # their numbers (no guessing who replaces him), but his QB is blended
        # N% "he plays" / rest "he sits" -- Stafford 18.9 with Puka, 17.0 without
        only_qb = {pid_: f_ for pid_, f_ in sheet_only.items()
                   if pid_ in active and 0 < f_ < 1 and pos.get(pid_) in ("WR", "TE", "RB")
                   and pid_ not in hedge}
        hedge.update(only_qb)
        if not hedge:
            proj = _run(avail)
        else:
            av_a, av_b = dict(avail), dict(avail)
            for pid_ in hedge:
                av_a[pid_], av_b[pid_] = (1.0 if pid_ in chances else 1.0), 0.0
            # a QB start chance makes HIM the starter in run A even while the
            # depth chart still lists the old starter first (McCarthy over
            # Winston, NYG wk7 2026): the team's other QBs sit out run A
            for pid_ in hedge:
                if pid_ not in chances and pid_ not in only_qb:
                    for q_, t_ in active.items():
                        if q_ != pid_ and t_ == active[pid_] and pos.get(q_) == "QB":
                            av_a[q_] = 0.0
            pa, pb = _run(av_a), _run(av_b)
            by_team = collections.defaultdict(list)
            for pid_, m in hedge.items():
                by_team[active[pid_]].append(m)
            chance = {t_: sum(v_) / len(v_) for t_, v_ in by_team.items()}
            proj = {}
            only_teams = {active[p_] for p_ in only_qb}
            for pid_ in set(pa) | set(pb):
                c = chance.get(active.get(pid_), 1.0)
                va, vb = pa.get(pid_, {}), pb.get(pid_, {})
                if pid_ in chances or pid_ in only_qb:
                    proj[pid_] = dict(va)
                    continue
                if active.get(pid_) in only_teams and pos.get(pid_) != "QB":
                    proj[pid_] = dict(va)      # receivers / backs unchanged
                    continue
                proj[pid_] = {k: c * va.get(k, 0.0) + (1 - c) * vb.get(k, 0.0)
                                  for k in set(va) | set(vb)}
            for pid_, m in hedge.items():
                what = ("chance to play" if pid_ in chances else
                        "N only (his QB blended)" if pid_ in only_qb else "QB start chance")
                print(f"  {what}: {pid_} {m:.0%} ({active[pid_]} teammates blended)")
        # EPA matchups need only play-by-play, so they run live too (the
        # residual version needs every past week's projection: backtest only)
        if MATCHUP_K and MATCHUP_MODE == "epa":
            import matchups
            matchups.BETA_POS = dict(MATCHUP_EPA_BETA_POS or {})
            matchups.QB_USE = tuple(MATCHUP_QB_USE or ())
            mu = matchups.EpaMatchups(args.year, MATCHUP_EPA_BETA, MATCHUP_EPA_K,
                                      MATCHUP_EPA_PRIOR, stats=MATCHUP_STATS or None,
                                      positions=MATCHUP_POS or None, half_life=MATCHUP_EPA_HL)
            opp = {k: g["opp"] for k, g in games_cur.items() if "opp" in g}
            proj = mu.apply(proj, args.week, active, pos, opp)
            # a "QB pass TDs" call is his final number: the matchup step doesn't re-scale it (2026-12-24, Allen 1.6 -> 1.56)
            for pid_, n_ in _QB_PTD.items():
                if pid_ in proj and pos.get(pid_) == "QB":
                    proj[pid_] = dict(proj[pid_])
                    print(f"  PASS TDs (sheet): {name.get(pid_, pid_)} matchup would make it "
                          f"{proj[pid_].get('pass_td', 0.0):.2f}, kept at {n_:g}")
                    proj[pid_]["pass_td"] = max(n_, 0.0)
        # EXCEPTION LIST: the model's own repeated target misses this season (replayed)
        if EXLIST:
            st_ = exlist_replay(args.year, args.week, args.set, args.version)
            if st_ is not None:
                called_ = set(review) | set(roles) | set(sheet_only) | set(sheet_chances) | set(goal_)
                cand_ = {pid_: (pos.get(pid_), points(v_, pos.get(pid_))) for pid_, v_ in proj.items()
                         if pid_ not in called_}
                adds_ = exlist_check(st_, args.week, cand_)
                done_ = exlist_apply(proj, adds_, active, pos)
                globals()["_EXLIST_LAST"] = []
                for pid_ in sorted(st_["on"], key=lambda q: -done_.get(q, (0, 0))[1]):
                    if pid_ not in cand_:
                        continue
                    h_ = [m for _, m in st_["hist"].get(pid_, [])]
                    a_, b_ = done_.get(pid_, (0.0, 0.0))
                    _EXLIST_LAST.append((pid_, len(h_), sum(m > 0 for m in h_), sum(h_) / len(h_),
                                         a_, b_, st_["since"].get(pid_, st_["on"][pid_])))
                    print(f"  exception list: {name.get(pid_, pid_)} -- low on targets {sum(m > 0 for m in h_)} of "
                          f"{len(h_)} games (avg {sum(h_) / len(h_):+.1f}), on since wk{st_['since'].get(pid_, st_['on'][pid_])}: "
                          f"+{a_:.1f} targets, +{b_:.1f} pts")
                skipped_ = [q for q in st_["on"] if q in called_ and q in proj]
                for q in skipped_:
                    print(f"  exception list: {name.get(q, q)} qualifies but has a call on the sheet -- your call wins")
                if not args.out:
                    with open(os.path.join(DATA, f"exlist_{args.year}_wk{args.week:02d}{'' if args.version == 'current' else '_' + args.version}.csv"),
                              "w", newline="", encoding="utf-8") as fh:
                        w_ = csv.writer(fh)
                        w_.writerow(["player_id", "player", "games", "games_low", "avg_tgt_miss",
                                     "added_tgt", "added_pts", "on_since_wk", "skipped_for_call"])
                        for row_ in _EXLIST_LAST:
                            w_.writerow([row_[0], name.get(row_[0], "")] + [round(x, 2) if isinstance(x, float) else x
                                                                            for x in row_[1:]] + [""])
                        for q in skipped_:
                            h_ = [m for _, m in st_["hist"].get(q, [])]
                            w_.writerow([q, name.get(q, ""), len(h_), sum(m > 0 for m in h_),
                                         round(sum(h_) / len(h_), 2), 0, 0, st_["since"].get(q, ""), "yes"])
        # PASS TD % (Teams tab) is final (2026-12-24, Joe: "my call should be final for everything"): the QB goal-line
        # and matchup steps moved it (50 -> 53). The team's projected TDs stay the same, split at his number.
        for tm_, a_ in _TEAM_ADJ.items():
            if a_.get("pass_td") is None:
                continue
            ids_ = [q for q in proj if active.get(q) == tm_]
            if any(q in _QB_PTD for q in ids_):       # his own QB pass TDs call wins
                continue
            p_ = sum(proj[q].get("pass_td", 0.0) for q in ids_ if pos.get(q) == "QB")
            r_ = sum(proj[q].get("rush_td", 0.0) for q in ids_)
            if p_ <= 0 or r_ <= 0:
                continue
            fp_, fr_ = a_["pass_td"] * (p_ + r_) / p_, (1 - a_["pass_td"]) * (p_ + r_) / r_
            for q in ids_:
                proj[q] = dict(proj[q])
                for k_, x_ in (("pass_td", fp_), ("rec_td", fp_), ("rush_td", fr_)):
                    if proj[q].get(k_):
                        proj[q][k_] *= x_
        # "85 only" on the sheet: his own line scaled, teammates untouched
        for pid_, f_ in sheet_only.items():
            if pid_ in proj:
                proj[pid_] = {k: v * f_ for k, v in proj[pid_].items()}
                print(f"  his line only: {pid_} x{f_:.2f} (teammates unchanged)")
        # RB / WR yards per carry from the sheet (2026-12-06, Joe on Jacobs back from the finger: "is there a
        # number that would get his projection up"). The "QB yds/carry" cell on a non-QB row sets his rushing
        # yards = projected carries x that number, applied last so nothing rescales it. Carries and TDs untouched.
        # RB CARRIES from the sheet (2026-12-13, Joe: "new orleans etienne 13 carries is not getting picked up"): the
        # "QB carries" cell on an RB row sets his carries; his rushing yards / TDs / fumbles scale with them, and the
        # difference comes out of (or goes back to) the team's other backs, so the team's carries stay the same.
        for pid_, n_ in _QB_RUSH.items():
            if pid_ not in proj or pos.get(pid_) != "RB" or proj[pid_].get("rush_att", 0.0) <= 0:
                continue
            v_ = proj[pid_]; c_ = v_["rush_att"]; f_ = n_ / c_
            mates_ = [q for q in proj if q != pid_ and active.get(q) == active.get(pid_) and pos.get(q) == "RB"
                      and q not in _QB_RUSH and proj[q].get("rush_att", 0.0) > 0]
            tot_ = sum(proj[q]["rush_att"] for q in mates_)
            g_ = max(tot_ - (n_ - c_), 0.0) / tot_ if tot_ else 1.0
            for q, k in [(pid_, f_)] + [(q, g_) for q in mates_]:
                for s_ in ("rush_att", "rush_yds", "rush_td"):
                    proj[q][s_] = proj[q].get(s_, 0.0) * k
            print(f"  RB CARRIES (sheet): {name.get(pid_, pid_)} {c_:.1f} -> {n_:g}; other backs x{g_:.2f}")
        # TARGETS from the sheet (2026-12-14, Joe: "sometimes I would want the rushing to get cut or boosted ...
        # but not the passing work"): the "Set targets" cell on an RB / WR / TE row sets his targets; his catches,
        # receiving yards and TDs scale with them (his own rates). His teammates' (RB / WR / TE, not themselves set)
        # targets, catches, yards and TDs are re-scaled so the team's totals of each stay what they were -- the QB's
        # line and the team's passing don't move. Carries untouched.
        for pid_, n_ in _TGT_CALL.items():
            if pid_ not in proj or pos.get(pid_) not in ("RB", "WR", "TE"):
                continue
            v_ = proj[pid_]; t_ = v_.get("targets", 0.0)
            if t_ <= 0:
                print(f"  TARGETS (sheet): {name.get(pid_, pid_)} has no projected targets -- ignored (give him a "
                      f"role or a Call first)")
                continue
            team_ = [q for q in proj if active.get(q) == active.get(pid_) and pos.get(q) in ("RB", "WR", "TE")]
            mates_ = [q for q in team_ if q != pid_ and q not in _TGT_CALL and proj[q].get("targets", 0.0) > 0]
            keys_ = ("targets", "rec", "rec_yds", "rec_td")
            before_ = {k: sum(proj[q].get(k, 0.0) for q in team_) for k in keys_}
            f_ = n_ / t_
            for k in keys_:
                v_[k] = v_.get(k, 0.0) * f_
            fixed_ = [q for q in team_ if q not in mates_]
            g_ = {}
            for k in keys_:
                m_ = sum(proj[q].get(k, 0.0) for q in mates_)
                need_ = before_[k] - sum(proj[q].get(k, 0.0) for q in fixed_)
                g_[k] = max(need_, 0.0) / m_ if m_ else 1.0
                for q in mates_:
                    proj[q][k] = proj[q].get(k, 0.0) * g_[k]
            print(f"  TARGETS (sheet): {name.get(pid_, pid_)} {t_:.1f} -> {n_:g}; teammates' targets "
                  f"x{g_['targets']:.2f}")
        for pid_ in set(_QB_RUSH) | set(_TGT_CALL):      # set to 0 touches: nothing left to fumble (2026-12-29)
            if pid_ in proj and pos.get(pid_) != "QB" and proj[pid_].get("rush_att", 0.0) + proj[pid_].get("targets", 0.0) <= 0:
                proj[pid_]["fum"] = 0.0
        # TDs from the sheet (2026-12-14, Joe: "give me the TD cell"; Woody Marks wk14 0.53 rushing TDs on 2 all
        # season): the "Set TDs" cell on an RB / WR / TE row sets his rushing + receiving TDs, split as the model split
        # them (all rushing for a back with none projected, all receiving for a WR / TE). Teammates absorb the change
        # so the team's TDs stay put: his rushing part from the team's other backs, his receiving part from the
        # other backs / receivers / tight ends -- the QB's passing TDs still add up. Volume and yards untouched.
        # QB rows (2026-12-23, Joe: "do i have a way to adjust QB rushing TDs?"): the same cell is his RUSHING TDs. The
        # difference comes out of (or goes back to) his backs' rushing TDs; carries, yards and passing TDs untouched.
        for pid_, n_ in _TD_CALL.items():
            if pid_ not in proj or pos.get(pid_) != "QB":
                continue
            r0_ = proj[pid_].get("rush_td", 0.0)
            mates_ = [q for q in proj if active.get(q) == active.get(pid_) and pos.get(q) == "RB"
                      and q not in _TD_CALL and proj[q].get("rush_td", 0.0) > 0]
            m_ = sum(proj[q]["rush_td"] for q in mates_)
            g_ = max(m_ - (n_ - r0_), 0.0) / m_ if m_ else 1.0
            for q in mates_:
                proj[q]["rush_td"] *= g_
            proj[pid_]["rush_td"] = n_
            print(f"  RUSH TDs (sheet): {name.get(pid_, pid_)} {r0_:.2f} -> {n_:g}; his backs' rushing TDs x{g_:.2f}")
        for pid_, n_ in _TD_CALL.items():
            if pid_ not in proj or pos.get(pid_) not in ("RB", "WR", "TE"):
                continue
            v_ = proj[pid_]; r0_, c0_ = v_.get("rush_td", 0.0), v_.get("rec_td", 0.0)
            if r0_ + c0_ > 0:
                r1_, c1_ = n_ * r0_ / (r0_ + c0_), n_ * c0_ / (r0_ + c0_)
            else:
                r1_, c1_ = (n_, 0.0) if pos.get(pid_) == "RB" else (0.0, n_)
            for k_, d_, grp_ in (("rush_td", r1_ - r0_, ("RB",)), ("rec_td", c1_ - c0_, ("RB", "WR", "TE"))):
                mates_ = [q for q in proj if q != pid_ and active.get(q) == active.get(pid_) and pos.get(q) in grp_
                          and q not in _TD_CALL and proj[q].get(k_, 0.0) > 0]
                m_ = sum(proj[q][k_] for q in mates_)
                g_ = max(m_ - d_, 0.0) / m_ if m_ else 1.0
                for q in mates_:
                    proj[q][k_] *= g_
            v_["rush_td"], v_["rec_td"] = r1_, c1_
            print(f"  TDs (sheet): {name.get(pid_, pid_)} {r0_ + c0_:.2f} -> {n_:g} (rush {r1_:.2f}, rec {c1_:.2f})")
        # WR / TE: the same cell is YARDS PER CATCH (2026-12-10) -- see yards_calls, below
        for pid_, y_ in _QB_YPC_CALL.items():
            if pos.get(pid_) in ("WR", "TE"):
                continue
            if pid_ in proj and proj[pid_].get("rush_att", 0.0) > 0:      # QBs too: the matchup step had moved it
                old_ = proj[pid_].get("rush_yds", 0.0)
                proj[pid_]["rush_yds"] = proj[pid_]["rush_att"] * y_
                print(f"  YPC: {name.get(pid_, pid_)} -- {y_:g} yds/carry (sheet): rushing yds "
                      f"{old_:.1f} -> {proj[pid_]['rush_yds']:.1f}")
        stat_volume(proj)        # STAT_RUN_W / STAT_PASS_W: volume only, points unchanged
        fit_attempts(proj, active, pos)     # QB attempts fit the team's targets; before his comp % call, so that is final
        season_cmp(proj, active, pos, bt_qbp, args.week)
        # QB COMP % / QB INTs from the sheet (2026-12-25, Joe, on Mayfield: "I should prob be able to tweak those too").
        # Last, so his number is final. Completions = his attempts x the %; his receivers' catches scale with them (never
        # more than their targets). Yards, TDs, attempts and targets don't move. INTs change only the QB's own line.
        for pid_, r_ in _QB_CPCT.items():
            v_ = proj.get(pid_)
            if not v_ or pos.get(pid_) != "QB" or v_.get("pass_cmp", 0.0) <= 0:
                continue
            c0_, c1_ = v_["pass_cmp"], v_["pass_att"] * r_
            qbs_ = sum(proj[q].get("pass_cmp", 0.0) for q in proj if active.get(q) == active.get(pid_) and pos.get(q) == "QB")
            f_ = (qbs_ - c0_ + c1_) / qbs_
            v_["pass_cmp"] = c1_
            for q in proj:
                if active.get(q) == active.get(pid_) and pos.get(q) != "QB" and proj[q].get("rec", 0.0) > 0:
                    proj[q]["rec"] = min(proj[q]["rec"] * f_, max(proj[q].get("targets", 0.0), proj[q]["rec"]))
            print(f"  COMP % (sheet): {name.get(pid_, pid_)} {c0_:.1f} -> {c1_:.1f} completions ({100 * r_:g}%); "
                  f"his receivers' catches x{f_:.3f}")
        yards_calls(proj, active, pos, name)
        for pid_, n_ in _QB_INTS.items():
            if pid_ in proj and pos.get(pid_) == "QB":
                print(f"  INTs (sheet): {name.get(pid_, pid_)} {proj[pid_].get('pass_int', 0.0):.2f} -> {n_:g}")
                proj[pid_]["pass_int"] = n_
        rows = sorted(((points(v, pos.get(pid)), pid)
                       for pid, v in proj.items()), reverse=True)
        cons, cons_label = load_consensus_for(args.year, args.week)
        tag = "" if args.version == "current" else f"_{args.version}"
        dest = args.out or os.path.join(DATA, f"projections_{args.year}_wk{args.week:02d}{tag}.csv")
        # team totals beside the projections (check_projections, gap_report):
        # the unnamed-backup carries and team volume are not in the player file
        if _LAST_TEAM and not args.out:
            with open(os.path.join(DATA, f"team_volume_{args.year}_wk{args.week:02d}{tag}.csv"),
                      "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                # qb_pass_att: the QBs' FINAL attempts (after the expected-game cut), for the Teams tab
                qpa_ = {}
                for pid_, v_ in proj.items():
                    if pos.get(pid_) == "QB":
                        qpa_[active.get(pid_)] = qpa_.get(active.get(pid_), 0.0) + v_.get("pass_att", 0.0)
                w.writerow(["team", "plays", "pass_att", "targets", "nonqb_rush", "qb_rush", "qb_pass_att",
                            "pass_td", "rush_td", "qb_rush_td", "sack_rate"])
                for tm_, tp_ in sorted(_LAST_TEAM.items()):
                    w.writerow([tm_] + [round(tp_.get(k, 0.0), 2) for k in
                                        ("plays", "pass_att", "targets", "nonqb_rush", "qb_rush")]
                               + [round(qpa_.get(tm_, 0.0), 2)]
                               + [round(tp_.get(k, 0.0), 3) for k in ("pass_td", "rush_td", "qb_rush_td", "sack_rate")])
        with open(dest, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["player_id", "player", "pos", "team", "half_ppr",
                        "consensus", "diff",
                        "pass_att", "pass_cmp", "pass_yds", "pass_td", "pass_int",
                        "rush_att", "rush_yds", "rush_td",
                        "targets", "rec", "rec_yds", "rec_td", "fum"])
            for pts, pid in rows:
                v = proj[pid]
                # Blank rather than 0 when the market has no number for him --
                # a real 0 and "nobody projected him" are different facts.
                c = cons.get(cons_key(name.get(pid, "")))
                qb = pos[pid] == "QB"

                def col(key, nd=1, only_qb=False):
                    # Blank out the half of the stat line that cannot apply, so
                    # a QB does not show a column of zero targets and a running
                    # back does not show zero pass attempts.
                    if only_qb != qb:
                        return ""
                    return round(v.get(key, 0.0), nd)

                w.writerow([pid, name.get(pid, ""), pos[pid], active[pid],
                            round(pts, 2),
                            "" if c is None else round(c, 2),
                            # model minus consensus -- the workbook's Diff
                            "" if c is None else round(pts - c, 2),
                            col("pass_att", 1, True), col("pass_cmp", 1, True),
                            col("pass_yds", 1, True), col("pass_td", 2, True),
                            col("pass_int", 2, True),
                            round(v.get("rush_att", 0.0), 1),
                            round(v.get("rush_yds", 0.0), 1),
                            round(v.get("rush_td", 0.0), 2),
                            col("targets"), col("rec"), col("rec_yds"),
                            col("rec_td", 2),
                            # fumbles lost (customer sheet, 2026-11-20); already in half_ppr
                            round(v.get("fum", 0.0), 2)])
        print()
        print(f"  {args.year} week {args.week} projections  "
              f"(depth chart as of {asof})")
        print()
        print(f"  {'#':<4}{'player':<24}{'pos':<5}{'tm':<5}{'proj':>7}{'tgt':>7}{'car':>7}")
        for i, (pts, pid) in enumerate(rows[:args.top], 1):
            v = proj[pid]
            print(f"  {i:<4}{name.get(pid, pid):<24}{pos[pid]:<5}{active[pid]:<5}"
                  f"{pts:>7.1f}{v['targets']:>7.1f}{v['rush_att']:>7.1f}")
        print()
        removed = [(p, reason[p]) for p, m in avail.items() if m == 0.0]
        byreason = collections.Counter(r.split(":")[0] for _, r in removed)
        print(f"  availability: {len(removed)} of {len(active)} removed  "
              + ", ".join(f"{k} {v}" for k, v in byreason.most_common()))
        print(f"  {len(rows):,} players -> {os.path.basename(dest)}")
        if cons:
            matched = sum(1 for _, pid in rows
                          if cons_key(name.get(pid, "")) in cons)
            print(f"  consensus columns: {matched} of {len(rows)} matched "
                  f"({cons_label})")
        else:
            print(f"  consensus columns: EMPTY -- {cons_label}")

        # The depth chart names the NOMINAL starter and knows nothing about who
        # is hurt, so without an injury source the model will hand a job back to
        # a man who was ruled out days ago. The official report is a Wed-Fri
        # artifact; Sleeper covers the gap but is only as fresh as its cache.
        report = availability._injury_report(args.year, args.week)
        graded = sum(1 for v in report.values()
                     if v in availability.BLOCKING_REPORT)
        tags, tag_date = availability.sleeper_tags()
        print(f"  injury sources: official report {graded} Out/Doubtful"
              f" for wk{args.week}"
              + (f", sleeper snapshot {tag_date}" if tag_date else ", sleeper MISSING"))
        if not graded:
            print()
            print(f"  *** The official week {args.week} injury report has no "
                  "Out/Doubtful designations yet. ***")
            if tag_date:
                print(f"  Sleeper ({tag_date}) is carrying the load. That is a "
                      "good stand-in, not a")
                print("  substitute -- re-run once the Wednesday report lands "
                      "before publishing.")
            else:
                print("  And no Sleeper snapshot was found, so NOTHING is "
                      "filtering injuries.")
                print("  Do not publish these.")
        print()
        return

    by_week = collections.defaultdict(list)
    for r in cur_rows_real:
        if r["position"] in ALL_POSITIONS:
            by_week[int(r["week"])].append(r)

    ctx = dict(teams_cur=teams_cur, games=games_cur, tgt_cur=tgt_cur, car_cur=car_cur,
               pos=pos, eff=eff, lg=lg, imp_to_td=imp_to_td, tgt_per_att=tgt_per_att)
    globals()["_CTX"] = (ctx, by_week, priors,
                         dict(tgt_cur=tgt_cur, car_cur=car_cur, tgt_prev=tgt_prev,
                              car_prev=car_prev, pos=pos, team_cur=team_cur,
                              team_prev=team_prev, chart=chart))

    weeks = [args.week] if args.week else sorted(w for w in by_week if 2 <= w <= 18)
    err = collections.defaultdict(lambda: collections.defaultdict(list))

    dump_rows = []
    team_rows = []
    mu = None
    if MATCHUP_K:
        import matchups
        matchups.BETA_POS = dict(MATCHUP_EPA_BETA_POS or {})
        matchups.QB_USE = tuple(MATCHUP_QB_USE or ())
        if MATCHUP_MODE == "epa":
            mu = matchups.EpaMatchups(args.year, MATCHUP_EPA_BETA, MATCHUP_EPA_K,
                                      MATCHUP_EPA_PRIOR, stats=MATCHUP_STATS or None,
                                      positions=MATCHUP_POS or None, half_life=MATCHUP_EPA_HL)
        else:
            mu = matchups.Matchups(MATCHUP_K, MATCHUP_STATS or None, MATCHUP_POS or None)
        opp = {k: g["opp"] for k, g in games_cur.items() if "opp" in g}
        # week 1 is never scored, but what defenses allowed in it still counts
        if 1 not in weeks and by_week.get(1) and MATCHUP_MODE != "epa":
            act1 = {r["player_id"]: r["team"] for r in by_week[1]}
            p1 = project_week(1, teams_cur=teams_cur, games=games_cur, tgt_cur=tgt_cur,
                              car_cur=car_cur, pos=pos, priors=priors, eff=eff, lg=lg,
                              imp_to_td=imp_to_td, tgt_per_att=tgt_per_att,
                              active=act1, qb_games=team_games(teams_cur, 1),
                              qb_rank=qb_ranks_as_of(args.year, cutoffs.get(1, "9999")),
                              player_eff=bt_eff, qb_rush=bt_qbr, qb_pass=bt_qbp,
                              qb_td_proven=bt_prov, rb_td_proven=bt_rbp,
                              **qb_kw)
            mu.update(1, p1, by_week[1])
    qb_form = collections.defaultdict(list)   # QB_FORM: pid -> his misses so far
    _txst = teamx_new()
    for w in weeks:
        active = {r["player_id"]: r["team"] for r in by_week[w]}
        if TEAMX:
            globals()["_TEAMX_ADJ"] = teamx_check(_txst, w, sorted({t for (t, w_) in teams_cur if w_ == w}))
        proj = project_week(w, teams_cur=teams_cur, games=games_cur, tgt_cur=tgt_cur,
                            car_cur=car_cur, pos=pos, priors=priors, eff=eff, lg=lg,
                            imp_to_td=imp_to_td, tgt_per_att=tgt_per_att,
                            active=active, qb_games=team_games(teams_cur, w),
                            qb_rank=qb_ranks_as_of(args.year,
                                                   cutoffs.get(w, "9999")),
                            player_eff=bt_eff, qb_rush=bt_qbr, qb_pass=bt_qbp,
                            qb_td_proven=bt_prov, rb_td_proven=bt_rbp,
                            rz_use=rz_now,
                            route_pct=route_now, route_full=route_full_now, **qb_kw)
        if TEAMX:
            teamx_record(_txst, w, teamx_misses(_TEAMX_RAW, teams_cur, w))
        if args.team_dump:
            for tm_, tp_ in globals().get("_LAST_TEAM", {}).items():
                a_ = teams_cur.get((tm_, w))
                g_ = games_cur.get((tm_, w), {})
                if a_:
                    team_rows.append((w, tm_, round(tp_.get("plays", 0), 2), int(a_["plays"]),
                                      round(tp_["pass_att"], 2), int(a_["pass_att"]),
                                      round(tp_["nonqb_rush"] + tp_["qb_rush"], 2), int(a_["rush_att"]),
                                      round(tp_["targets"], 2),
                                      g_.get("implied", ""), g_.get("margin", "")))
        if mu is not None:
            raw_proj = proj
            proj = mu.apply(raw_proj, w, active, pos, opp)
            mu.update(w, raw_proj, by_week[w])
        raw_q = {pid: points(v, "QB") for pid, v in proj.items() if pos.get(pid) == "QB"}
        if QB_FORM_W:
            proj = dict(proj)
            for pid, base in raw_q.items():
                res = qb_form.get(pid)
                if res and base > 1:
                    adj = QB_FORM_W * sum(res) / len(res) * len(res) / (len(res) + QB_FORM_K)
                    f_ = max(0.5, (base + adj) / base)
                    proj[pid] = {k: v * f_ if isinstance(v, (int, float)) else v
                                 for k, v in proj[pid].items()}
        if EXLIST:
            if w == weeks[0]:
                _exst = exlist_new(args.year)
            raw_x = {r["player_id"]: (r["position"], points(proj[r["player_id"]], r["position"]),
                                      proj[r["player_id"]].get("targets", 0.0), num(r["targets"]))
                     for r in by_week[w] if r["player_id"] in proj}
            proj = dict(proj)
            exlist_apply(proj, exlist_check(_exst, w, {k: (v[0], v[1]) for k, v in raw_x.items()}),
                         {r["player_id"]: r["team"] for r in by_week[w]},
                         {r["player_id"]: r["position"] for r in by_week[w]})
            exlist_record(_exst, w, {k: (v[1], v[2], v[3]) for k, v in raw_x.items()})
        if STAT_RUN_W is not None or STAT_PASS_W is not None:
            proj = {k: dict(v) for k, v in proj.items()}
            stat_volume(proj)
        if ATT_FIT_W:
            proj = {k: dict(v) for k, v in proj.items()}
            wk_ = {r["player_id"]: r for r in by_week[w] if r["player_id"] in proj}
            fit_attempts({k: proj[k] for k in wk_}, {k: r["team"] for k, r in wk_.items()},
                         {k: r["position"] for k, r in wk_.items()})
            season_cmp({k: proj[k] for k in wk_}, {k: r["team"] for k, r in wk_.items()},
                       {k: r["position"] for k, r in wk_.items()}, bt_qbp, w)
        for r in by_week[w]:
            pid = r["player_id"]
            if pid not in proj:
                continue
            a = actual_points(r)
            if pid in raw_q and num(r["attempts"]) >= 15:
                qb_form[pid].append(a - raw_q[pid])
            p = points(proj[pid], r["position"])
            v_ = proj[pid]
            dump_rows.append((w, pid, r.get("player_display_name") or r.get("player_name", ""),
                              r["position"], r["team"], round(p, 3), round(a, 3),
                              round(v_.get("targets", 0), 2), num(r["targets"]),
                              round(v_.get("rec", 0), 2), num(r["receptions"]),
                              round(v_.get("rec_yds", 0), 1), num(r["receiving_yards"]),
                              round(v_.get("rec_td", 0), 3), num(r["receiving_tds"]),
                              round(v_.get("rush_att", 0), 2), num(r["carries"]),
                              round(v_.get("rush_yds", 0), 1), num(r["rushing_yards"]),
                              round(v_.get("rush_td", 0), 3), num(r["rushing_tds"]),
                              round(v_.get("pass_att", 0), 1), num(r["attempts"]),
                              round(v_.get("pass_yds", 0), 1), num(r["passing_yards"]),
                              round(v_.get("pass_td", 0), 3), num(r["passing_tds"]),
                              round(v_.get("pass_int", 0), 3), num(r["passing_interceptions"])))
            # baselines, all walk-forward
            hist = [actual_points(x) for x in
                    (row for wk in range(1, w) for row in by_week.get(wk, [])
                     if row["player_id"] == pid)]
            std = sum(hist) / len(hist) if hist else None
            l3 = sum(hist[-3:]) / len(hist[-3:]) if hist else None
            grp = r["position"]
            err[grp]["model"].append((p - a) ** 2)
            err["ALL"]["model"].append((p - a) ** 2)
            if std is not None:
                err[grp]["season avg"].append((std - a) ** 2)
                err["ALL"]["season avg"].append((std - a) ** 2)
                err[grp]["last 3"].append((l3 - a) ** 2)
                err["ALL"]["last 3"].append((l3 - a) ** 2)

    if args.dump:
        with open(args.dump, "w", newline="", encoding="utf-8") as fh:
            w_ = csv.writer(fh)
            w_.writerow(["week", "player_id", "player", "pos", "team", "proj", "actual",
                         "tgt_p", "tgt_a", "rec_p", "rec_a", "recyd_p", "recyd_a",
                         "rectd_p", "rectd_a", "car_p", "car_a", "rushyd_p", "rushyd_a",
                         "rushtd_p", "rushtd_a", "patt_p", "patt_a", "pyds_p", "pyds_a",
                         "ptd_p", "ptd_a", "int_p", "int_a"])
            w_.writerows(dump_rows)
    if args.team_dump:
        with open(args.team_dump, "w", newline="", encoding="utf-8") as fh:
            w_ = csv.writer(fh)
            w_.writerow(["week", "team", "plays_p", "plays_a", "patt_p", "patt_a",
                         "rush_p", "rush_a", "tgt_p", "implied", "margin"])
            w_.writerows(team_rows)

    def rmse(v):
        return math.sqrt(sum(v) / len(v)) if v else float("nan")

    print(f"\n  walk-forward backtest, {args.year} weeks {weeks[0]}-{weeks[-1]}  "
          f"(half-PPR, RMSE in fantasy points)\n")
    print(f"  {'':<6}{'n':>8}{'MODEL':>9}{'season avg':>13}{'last 3':>10}{'vs best baseline':>19}")
    for grp in ("ALL", "QB", "RB", "WR", "TE"):
        e = err.get(grp)
        if not e:
            continue
        m, s, l = rmse(e["model"]), rmse(e["season avg"]), rmse(e["last 3"])
        best = min(s, l)
        print(f"  {grp:<6}{len(e['model']):>8,}{m:>9.3f}{s:>13.3f}{l:>10.3f}"
              f"{(best - m) / best * 100:>18.1f}%")
    print()


if __name__ == "__main__":
    main()
