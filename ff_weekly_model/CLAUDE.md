# F6P Weekly Model (ff_weekly_model)

## Goal
Our own weekly **half-PPR projections with full stat lines**, published on the site and turned into
weekly rankings. Two things have to be true every week:
- **Accurate week to week.** This is weekly, not season-long. The NFL changes fast, so the model has to
  adapt quickly (injuries, trades, new starters, role changes).
- **The stat lines have to be real.** Joe publishes full stat lines (attempts, carries, targets, yards,
  TDs), so the points must come from the right stats with realistic volume. A rule that gains points by
  moving them into the wrong stat does not pass. A good set of projections should also be a good set of
  rankings.

One model: volume (team plays, pass rate, player shares) x efficiency (each player's own rates, shrunk by
how much he has done) + Vegas-implied team TDs split among the players. Every rule is a constant near the
top of `project.py`. Each one has a note above it saying what it does, when it was tested, the numbers,
and who decided. `TESTED_SETTINGS.md` is the full record of every test, passed or failed. Read it
before proposing a test, because a lot has been tried.

"Every version" in a run means the main model plus side versions run beside it for comparison only
(`project.py --version epa | noqbtd | wrpull`), and the model-only run (`--ignore-sheet`, written as
`_nocalls`). The main version is the one that's published. Don't add new versions or a second model;
new ideas go in as switches on the main model.

## How a week runs
1. **Calls.** Joe makes calls on the calls Google Sheet, which mirrors `F6P Week N Review.xlsx`:
   - team tabs with role and call dropdowns;
   - a Teams tab for pass rate, plays, QB run share, QB own passing and Pass TD %;
   - a Key tab explaining every cell.
   `calls_gsheet.py` moves the sheet to and from the xlsx, and `review_book.py` builds and syncs it. The
   synced calls land in `data/review_<yr>_wk<NN>.csv` and `data/team_adjust_<yr>_wk<NN>.csv`.
2. **Rerun on the laptop.** Use `Rerun projections.bat`, which runs `rerun.py`:
   - pull from the private repo;
   - fresh reports (first run of the day; on game day, again after 11:30 AM ET for inactives);
   - sync the calls, project every version, run the checks;
   - build the comparison workbook and gap report, rebuild the workbook;
   - push to the private repo.
   The workbook must be saved and closed first.
   `Quick preview.bat` (`rerun.py --quick`) is the fast what-if: sync the calls, project the main version
   only, keep started games' locks and rebuild the workbook / sheet. No fresh reports, side versions, comparison
   files or private push. The full rerun is for when the calls are final.
3. **Locks run in the cloud.** The GitHub Actions workflow `.github/workflows/weekly_model_lock.yml`
   calls `cloud_run.py gate` every 10 minutes (also triggered externally) and chooses lock / refresh / skip:
   - lock = `refresh_inputs.py` + `lock.py`, for a kickoff 55-85 min away;
   - refresh = a daily refresh, a calls-sheet change, or an ESPN injury change.
   `lock.py` freezes the projections. Games already under way keep their lock.
4. **Private state** (calls, workbook, outputs, news, the consensus archive, ETR uploads) lives in the
   private repo `F6PJoe/NFLData-private`. The laptop clone is at `%USERPROFILE%\NFLData-private`, outside
   OneDrive. Sync it only with `python private_sync.py pull|push`; rerun.py does both. **Never hand-push
   the private mirror.** On 2026-12-03 a hand push overwrote a cloud lock. If private_sync fails, inspect
   the clone (a stuck rebase or detached HEAD) instead of forcing it.

## Commands
```
python rerun.py                                    # this week, after calls (what the .bat runs)
python rerun.py --quick                            # QUICK PREVIEW (Quick preview.bat): calls -> main projection -> sheet, ~1 min
python project.py --year 2026 --week 14 --live --ignore-sheet --out <file>   # model only, no calls
python project.py --year 2025 --dump <file>.csv    # walk-forward backtest, one row per player-week
python project.py --year 2025 --dump <file>.csv --set NAME=VALUE [--set ...]  # test a setting
python baseline_guard.py [--set NAME=VALUE]        # current code / candidate vs the saved baseline
python lock.py --year 2026 --week 14 [--no-freeze] # a lock (--no-freeze = practice)
python private_sync.py pull | push
```
Debug env vars for a live run:
- `PROJ_DEBUG=<player_ids>`: TD weights and shares.
- `PROJ_TEAM=<teams>`: team volume trace and TD pools.
- `PROJ_NEWQB=1`: new-QB passing weight.

## Testing a rule: the adoption standard
- **Backtests are walk-forward.** Week w is projected from weeks < w only, for 2024, 2025 and 2026
  (2026 grades weeks 2+). The score is RMSE in half-PPR points per player-week, so 5.1 means the typical
  miss on one player in one week.
- **Adopt** when the net over the three seasons is a gain, 2026 is not worse (within +/-0.001 is even),
  and no season is clearly worse (0.005+). On a near-tie, 2026 decides, or moving toward consensus and
  FTN breaks the tie.
  - Joe has also said a rule must "help 2026, and 2 of 3 seasons". Which version to keep is unsettled,
    so report both.
  - Joe has made exceptions himself (team TD split, 2026-12-10). The decision is always his.
- **Every report shows** a week-by-week breakdown, per-position results, weekly rank accuracy (Spearman
  within the fantasy-relevant pool) and the stat scorecard (per-stat error). Add a named player's weekly
  line when a player prompted the test.
- **Nothing goes live without Joe's OK.** A new rule ships as a switch defaulting to off. Record every
  result in `TESTED_SETTINGS.md`, passed or failed, with the numbers.
- **Be careful with season-dependent rules.** 2024-25 and 2026 often disagree. The 2026-12-13
  per-position rule search, chosen on 2024-25, made 2026 worse on every track. Rules adopted mainly for
  2026 are listed in the constants' notes so they can be re-tested.

## Which source wins (calls vs. automatic feeds)
- **Joe's call wins** over news and depth charts. Late news never overrides a START call.
- **Availability is automatic, only toward OUT.** Official game-day inactives and a new Sleeper "Out"
  switch a player off. `late_news.py` only ever switches players OFF. ESPN's IR or suspension list sets
  OUT ("auto (ESPN)") but never over a START. Questionable / Doubtful players are flagged, not changed.
- **Workload stays Joe's.** "He'll play" keeps the existing workload call. Feeds change availability,
  never a workload number.
- `data/team_moves_<yr>.csv` (trades) is a fact, not a call, so it applies in the model-only run too.
  `data/watch_list.csv` suggestions are never entered without Joe.

## Late season (weeks 15-18)
Resting starters, eliminated teams and early hooks are handled with Joe's calls (OUT / a number). The
model doesn't predict them, and backtests grade those weeks like any other. Flag a locked-seed or
eliminated team's starters on the sheet. No automatic rule unless Joe asks for one.

## Standing rules
- **Keep changes scoped.** Change only what was asked (a constant, a switch, one function). No
  refactors or cleanups nobody asked for in `project.py`, `rerun.py`, `lock.py`, `cloud_run.py` or
  `private_sync.py`. The pipeline runs locks unattended.
- **Never commit** `.env.txt` or `.env` (keys), Joe's review / comparison workbooks, or `customer_sheets/`
  (private state belongs in the private repo).
- In the FF_ADP repo, **`git add` specific paths only.** Joe has unrelated uncommitted work in
  `ff_rankings`, `ff_utilization` and `*_points_against`. Commit or push only when he asks or approves.
- **No consensus-dependent model rules.** Consensus (`ff_weekly_proj`, the average of the site
  projections) is a benchmark for testing only, and Joe plans to stop pulling it.
- Don't spend paid odds-api credits. Don't scrape DraftKings or FanDuel.
- **Calls belong to Joe.** Never enter or change a call on his sheet without his OK. Label who made a
  call honestly: Joe, Claude's suggestion, or automatic (injury report, inactives, ESPN). Ask before using
  a number taken from news or comments.
- "He'll play / he's active" keeps his existing workload call. Change it only if Joe says full or gives
  a new number.
- Role and slot numbers come from who actually dressed each game, not season averages.
- When testing live without touching Joe's sheet: monkeypatch `review_book.sync`, back up any
  `data/review_*` / `data/team_adjust_*` file you write to, and restore it (check with `cmp`).

## Key data
- `dccache.py` caches what's read from the ~85 MB `depth_charts_<yr>.csv` (keyed on the file's content, in the
  system temp folder), which cut a projection run from ~100 s to ~16 s. Output is identical; `PROJ_NO_DC_CACHE=1`
  turns it off.
- `dccache.file_cached` does the same for play-by-play, snap counts and the player stats file. The daily refresh
  (`refresh_inputs.py`) downloads those three only when a finished game from an earlier week is missing
  (`played_missing`). The model projects week w from weeks before w, so they matter once a week. Depth charts,
  injuries, rosters, Sleeper, news and lines still update daily.
- The full rerun builds only the Half PPR rankings file. Customer sheet and Sabotage / IDP are not in it (Joe
  2026-12-14); the locks still build the customer sheet.
- `data/games.csv`: schedule and Vegas lines. Team TDs come from the implied totals.
- `data/stats_player_week_<yr>.csv`, `injuries_<yr>.csv`, `depth_charts_<yr>.csv`, `epa_agg_<yr>.csv`
  (defensive matchups), weather, Sleeper and ESPN injuries. All refreshed by `refresh_inputs.py`.
- `ff_weekly_proj/weekly/<yr>-wkNN/`: archived site projections and consensus (benchmark), plus `etr.csv`.
- `data/team_moves_<yr>.csv`: trades the depth chart hasn't caught yet. `data/watch_list.csv`: players
  the model is routinely wrong on, shown on the Calls tab as suggestions only.
- Outputs: `data/projections_<yr>_wk<NN>*.csv` (`_final` = locked), customer sheet, site rankings
  (laptop only).
