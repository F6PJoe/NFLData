# Game Simulator -- design plan (2026-12-08)

Joe (2026-12-08): "I know you have said no to monte carlo simulations thinking the same results would still
happen cause its an average, but I really don't think thats how it works." / "I would be very interested in the
simulator." He is right that a simulation can do more than restate our averages: our projection is the model run
on the AVERAGE game, and the average over all the ways a game can go is not the same thing wherever the pieces
interact (game script, volume x efficiency, lopsided outcomes, teammates linked). And it gives what start/sit
needs: each player's whole range -- floor, ceiling, boom / bust chances, and how he moves with his QB and teammates.

## Goal

1. A full distribution for every player every week (mean, median, 10th / 20th / 80th / 90th percentile, P(15+),
   P(20+), P(25+) half-PPR, and the same for the stat line).
2. Find out whether simulated MEANS beat the current model's projections. If yes, they replace them; if no, the
   model keeps the means and the simulator supplies the ranges.
3. Ceilings that steer people to the boom players (Jefferson's 34-point weeks) WITHOUT distorting the published
   stat lines.

## Where it lives

Same project, its own file: `ff_weekly_model/simulate.py`. It reads the model's numbers every week -- it does not
copy the model's logic. Output beside the live projections like the test versions (noqbtd / epa / wrpull):
`data/sim_<yr>_wk<NN>.csv`. It changes NOTHING live until it is adopted under the usual standard.

## What the model already gives the simulator (inputs)

- `project.py project_week(...)` -> per player: targets, rec, rec_yds, rec_td, rush_att, rush_yds, rush_td,
  pass_att / cmp / yds / td / int, fum (the means).
- `_LAST_TEAM` / `data/team_volume_<yr>_wk<NN>.csv` -> per team: plays, pass_att, targets, nonqb_rush, qb_rush.
- `load_games()` -> Vegas implied points, spread (margin), wind, rain, temp for every game.
- Joe's calls are already inside the model's numbers (calls, Teams tab, weather override) -- the simulator must
  start from the model output AFTER calls, never re-derive around them.

## What gets simulated (per game, N = 10,000)

1. **Game flow**: final margin and total drawn around the Vegas spread / total (fit the spread of actual results
   vs the line from games.csv 2021-26). Plays per team drawn around the model's plays, tied to the game's pace.
2. **Game script -> pass rate**: each team's pass rate moves with the simulated margin (trailing teams throw more),
   fit from pbp 2021-26 (neutral / trailing / leading splits already in `data/neutral_<yr>.csv`, team_weekly).
   Calibrated so the AVERAGE over sims stays near the model's pass rate unless the fit says otherwise -- that gap
   is exactly what Goal 2 measures.
3. **Target / carry split**: the team's targets / carries shared out around each player's model share with real
   game-to-game randomness (Dirichlet-style; concentration fit per position / role from 2021-26 shares vs the
   player's own average). Injury exits as a small chance of a cut game (rate from the exit data the model has).
4. **Efficiency**: catch rate, yards per catch (lopsided: long plays), yards per carry -- drawn per game, with any
   link to volume that the data shows (high-volume games and efficiency).
5. **TDs**: team TDs drawn around the model's team TD expectation given the simulated points; then given out by
   red-zone share (model's TD shares). This links a WR's big day to his QB's.
6. **Weather**: the model's weather cuts already sit in the means; the simulator adds the extra spread bad weather
   brings (fit from measured-rain / recorded-wind games).

## Fitting the spreads (data)

- pbp 2016-2026: `ff_utilization/cached/nflverse/pbp_<yr>.csv`
- player weeks: `data/stats_player_week_<yr>.csv`; games, lines, scores: `data/games.csv`
- the model's walk-forward backtest dumps (projection vs actual for every player-week, 2024-26): the cleanest
  way to fit "how far real weeks land from OUR projection" by position, role and projection size.
- weather: `data/weather_hist.csv` (measured airport rain since 2026-12-08).

## How it is judged (week by week, Joe's standards)

1. **Means**: simulated mean vs current model, RMSE ALL / QB / RB / WR / TE for 2024 / 2025 / 2026, week-by-week
   breakdown + a few players' weekly lines. Adoption: net gain, no clear loss in any season, ties go to 2026.
2. **Stat lines** (the stat scorecard -- `statscore.py` pattern): per-stat RMSE + team volume. Points must come
   from the right stat; realistic volume.
3. **Ranges**: calibration -- about 20% of weeks land above the 80th percentile, 10% below the 10th, by position
   and by tier (top-6 WRs, WR13-24, RB lead backs, ...). Boom chances checked the same way (P(20+) vs actual rate).
4. **Start / sit**: rank accuracy (pairs called right) using the mean vs the median vs a ceiling-weighted score.

## Build order

1. Fit the spreads from the backtest residuals -> a distribution layer around the model's means (fast; gives
   calibrated floors / ceilings right away, means untouched). Check calibration.
2. Game-flow simulation (margin, pace, script -> pass rate) feeding shares / efficiency / TDs. Compare its means.
3. Teammate links (QB - WR, WR - WR) and TD budget per team.
4. Outputs: columns on the review workbook / projections sheet / customer sheet (Joe decides which), and a
   side-by-side run in the cloud lock (watch run time -- locks must stay fast near kickoff).

## Ground rules (from Joe, standing)

- No consensus inside the model or the simulator (consensus is a yardstick only; Joe plans to drop paid sites).
- Stat lines must be real -- publishable full stat lines, not just points.
- Show week-by-week breakdowns in every test; log every test in TESTED_SETTINGS.md.
- Nothing goes live without Joe's OK; never hand-push the private mirror; keys stay in .env.

## Step 1 results (2026-12-08) -- simulate.py, floors / ceilings around the projection

Fit on the model's walk-forward backtest 2023-26 (20,639 player-weeks, current model incl. the 12-08 weather rules),
judged leave-one-season-out (fit on three seasons, score the fourth), players projected 5+.
- Calibration, all seasons: share of weeks below the 5/10/20/30/50/70/80/90/95th percentiles = .05/.10/.20/.30/.50/
  .69/.80/.90/.95 -- every position within a point or two.
- 2026 week by week (fit on 2023-25 only): below floor (p20) .16-.25 a week, .20 overall; above ceiling (p80)
  .15-.25, .21 overall; above p90 .09 (about 160 players a week, so +/-4 points is noise).
- Spread shape: percentile = a + b x proj + c x sqrt(proj), per position (SIM_FEATS=curve). The bend matters: pinball
  loss 14.073 (straight line) -> 14.023, better in every season (2023 -.060, 2024 -.057, 2025 -.028, 2026 -.058); the
  straight line left the stars' floors too low (WRs projected 13+ fell below the floor 13% of weeks; curved 17%).
- Player traits add NOTHING once the projection is known (tested out-of-sample): TD share of the projection, yards
  per target, the player's own past swing, projected targets. With the projection alone, WRs 8+ land above the
  ceiling .20 (big-play) vs .22 (possession), .17 (TD-heavy) vs .21; below the floor .17 everywhere. So the range is
  a function of the projection: a Jefferson and a possession WR at the same projection have the same ceiling.
- Boom chances (P(15+), P(20+), P(25+)) match how often they come true within ~1-3 points (e.g. predicted 15-30% for
  20+ -> hit 20.6%); the very top (60-80% for 20+, 52 cases) runs high (hit 48%).
- Limits: a range cannot fix a wrong average (Allen 2026: ~22 projected, ~20 actual, below his floor 5 of 11
  weeks) -- that is step 2's job (game flow / script means).
Output: sim_out/floors_ceilings_<yr>_wk<NN>.csv (not synced, not read by any run).

## Step 2 results (2026-12-08) -- sim_game.py, game flow: does a simulated AVERAGE beat the model?

For every game, 4,000 final scores drawn around the Vegas line (team margin sd 13.6, total sd 12.8, corr .02 -- fit
from games.csv), shared by both teams. Each player's stats respond to each simulated game by role (QB, lead RB 12+
car, other RB, top WR 6.5+ tgt, other WR, TE) and stat, through curves fitted on the backtest: actual = projection x
(1 + b . x), x = game flow (margin / total vs the line, and their squares -- blowouts) + the expected game (spread,
total, squares). Simulated stat line = average over the draws; points rebuilt from it. Leave-one-season-out 2023-26.
What the data shows first (actual / projected by role): the model already prices the expected game -- points by
spread bucket .97-1.05 for every role. The flow is real but symmetric: lead-RB rush TDs .37 of projection in blowout
losses, 1.64 in blowout wins; top-WR targets up a little when trailing, down in blowouts either way.
Points RMSE change vs the model (positive = worse), 2023 / 2024 / 2025 / 2026:
  flow + expected game   +.0128 / +.0122 / +.0021 / +.0056
  flow only              +.0059 / +.0092 / -.0005 / +.0014
  expected game only     +.0070 / +.0013 / +.0049 / +.0007
  -> the simulated averages do NOT beat the model's. Averaging over every way the game can go does not move a
     player's mean enough to help once the model has priced the line; the extra fitted terms only add noise.
One consistent signal: QB PASSING by the expected game. Expected-game terms on QB pass att / yds only: pass yds RMSE
-.238 / -.260 / -.199 / -.618 and pass att better every season, but QB points +.012 / -.004 / +.011 / -.002 (ALL
+.0018 / -.0005 / +.0016 / -.0003) -- a stat-line gain at a points tie. Candidate for the MAIN model (QB passing volume
by spread / total), to test there under the usual standard -- not a reason to replace the means.
What the simulator is for, then: (1) the calibrated ranges of step 1 (floors / ceilings / boom chances -- the range is
a function of the projection); (2) LINKED outcomes -- the shared game draws make a QB's big day and his WR's big day
happen together (stacks, "both boom" chances, DFS lineups), which separate projections cannot show.

## Step 3 results (2026-12-08) -- the drive-by-drive engine (option 2: plays the game out from the model's inputs)

Joe: "shouldn't a simulator be able to run without projections?" -> "yes use option 2 and build step 3". Files:
sim_fit.py (fits the pieces from 2021-25 play-by-play -> sim_params.json), sim_engine.py (the engine + weekly output),
sim_check.py (backtest check). Nothing live reads any of them.
Engine: per game 10,000 simulations, both teams in the same game. Drives (10.4 a team; shared pace), each ending TD /
FG / other at the team's TD rate; plays per drive drawn from real drives of that ending; pass / run by the simulated
score (2nd half: trailing 7-14 +11 pts of pass rate, leading 21+ -23 pts); targets / carries shared out around the
model's shares with game-to-game role swings fitted around the MODEL's shares (targets: WR 104, RB 102, TE 173;
carries RB 11, QB 52 -- the first fit, around season shares, was far too loose); each game's catch rate and yards
per catch / carry swing (efficiency); per-catch / per-carry yards from the real distribution (long plays); TDs by
drive, scorer by that game's role x TD rate; QB passing from his receivers' yards that game. Inputs = every player's
model stat line after Joe's calls; calibrated so the averages land on the model's (raw engine within a few % of the
model -- Jefferson tgt 8.8 vs 9.0, TD .45 vs .48, yds 71 vs 72 -- then matched exactly). Shared scoring shock .10,
no separate team shock, drive-count sd x1.6 (chosen for the QB-opposing QB link without blowing up game totals).
Bug found + fixed: a plain Dirichlet with mixed concentrations moved average shares (QB carry share 15% -> 45%).
Backtest 2024-26 (players projected 5+): share of weeks below the 5/10/20/30/50/70/80/90/95th percentile =
.05/.10/.20/.30/.49/.69/.79/.89/.95; pinball 14.074 vs step 1's fitted ranges 14.078 (RB / WR / TE better, QB a bit
worse: 16.558 vs 16.472); every season even (2024 14.238 / 14.243, 2025 14.140 / 14.148, 2026 13.740 / 13.738); 2026
week by week below floor .17-.24, above ceiling .15-.24. Game realism: margin sd 13.2 (real 13.6), total sd 14.5
(real 12.8). Links (real vs simulated): QB-WR1 .38 / .41, QB-TE1 .30 / .33, QB-RB1 .07 / .16 (too linked), WR1-WR2
.02 / .00, RB1-RB2 -.10 / -.03 (not traded off enough), QB-opp QB .16 / .13, WR1-opp WR1 .08 / .06.
Weekly output: python sim_engine.py --year <yr> --week <N> -> sim_out/sim_players_<yr>_wk<NN>.csv (floor / median /
ceiling / p90, chance of 15+ / 20+ / 25+ / 30+, stat-line ranges, TD chance) and sim_stacks_<yr>_wk<NN>.csv (QB + each
pass catcher and the bring-back: link, chance both beat their own ceiling vs 4% unlinked, stack median / ceiling).
Open items: QB-RB link too strong, RB1-RB2 not negative enough, game totals a bit wide, QB ranges slightly behind
step 1; Joe's game-level knobs (own total / spread) not built yet.

## Step 3 rough spots fixed (2026-12-09)

Joe: "lets fix the rough spots first. not even sure I want to use the simulator". Added (sim_engine.py defaults):
game-plan pass-rate swing per team (sd .05) and a shared one (.03); in-game exits (RB 5%, WR / TE 3% of games he
plays 5-70%, his share goes to same-position teammates); a shared per-game yards-per-catch swing (.18, both defenses);
shared scoring shock .05 and drive-count sd x1.0 (were .10 / x1.6). Full check 2024-26, players projected 5+:
ranges .05/.09/.19/.30/.49/.69/.79/.90/.95, pinball 14.070 vs step 1 14.078 (was 14.074). Links real / before / now:
QB-RB1 .07 / .16 / .12, RB1-RB2 -.10 / -.03 / -.10, QB-opp QB .16 / .13 / .12, QB-WR1 .38 / .41 / .41, QB-TE1 .30 /
.33 / .33, WR1-WR2 .02 / .00 / -.02. Game totals sd 13.6 (was 14.5, real 12.8); margin 13.1 (real 13.6).
Value check for Joe: averages = the model's; floors / ceilings / boom chances = as good as step 1's simple fit (no
simulation needed); what only the simulator gives = linked outcomes (stacks, both-boom chances, bring-backs) and
stat-line ranges / TD chance.
