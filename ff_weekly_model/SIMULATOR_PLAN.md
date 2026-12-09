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
