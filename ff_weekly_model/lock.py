#!/usr/bin/env python3
"""Lock this week's projections before a kickoff window -- one command.

    python lock.py --year 2026 --week 7

Built 2026-10-24 so a lock is the same every time (and can be scheduled):
  1. archive the newest site projections from the CI run "Fetch Weekly
     Projections" into ff_weekly_proj/weekly/<yr>-wk<NN>, after checking
     the files are for THIS week (a team / opponent pair from the schedule)
  1b. refresh betting lines (they move after late QB news)
  2. freshness check, lock rules              -> stop if anything is stale
  3. late-news check: rebuilds the status sheet (every call kept), applies
     official inactives and new OUT / IR news
  4. projections, every version
  5. known-case checks                        -> stop BEFORE freezing if any fail
  6. freeze (teams already under way keep their earlier lock)
  7. comparison workbook + gap report + review workbook (team tabs)

Exit code 1 at the first failure; nothing is frozen after a failed check.
"""

import argparse
import csv
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)


def step(label, *cmd, cwd=HERE, fatal=True):
    print(f"\n  == {label}")
    r = subprocess.run(list(cmd), cwd=cwd)
    if r.returncode != 0:
        if not fatal:
            # after the freeze: the lock stands, the extra just did not get made
            # (e.g. the workbook open in Excel)
            print(f"\n  WARNING: {label} failed -- the projections ARE locked; re-run it when you can\n")
            return
        print(f"\n  LOCK STOPPED at: {label}\n")
        _stopped(label)
        sys.exit(1)


RUN = {}      # year / week / what, for the LAST RUN line on the Calls tab


def _what():
    return ("GitHub " if os.environ.get("GITHUB_ACTIONS") else "laptop ") + RUN.get("what", "lock")


def _stopped(label):
    """a stopped lock still says so on the sheet: status line, then the workbook rebuilt (non-fatal)."""
    if not RUN:
        return
    try:
        import review_book
        review_book.set_last_run(_what(), f"STOPPED at {label} -- NOT frozen; the previous lock stands. "
                                          f"The next run tries again.")
        subprocess.run([sys.executable, "review_book.py", "--year", str(RUN["y"]), "--week", str(RUN["w"]),
                        "--no-model-run"], cwd=HERE)
    except Exception as e:
        print(f"  (status line not written: {e})")


def step_parallel(jobs, fatal=True):
    """step() for several commands at once (Joe, 2026-11-01: the 7.5-minute
    run "is not going to cut it"): the projection versions and the model-only
    run do not depend on each other. Each run's output is printed in full when
    all are done; REVIEW_SYNCED stops them all syncing the workbook at once
    (main syncs it first)."""
    import tempfile
    env = dict(os.environ, REVIEW_SYNCED="1")
    procs = []
    for label, cmd in jobs:
        fh = tempfile.TemporaryFile(mode="w+")
        procs.append((label, subprocess.Popen(list(cmd), cwd=HERE, env=env, stdout=fh,
                                              stderr=subprocess.STDOUT, text=True), fh))
    bad = []
    for label, p, fh in procs:
        p.wait()
        fh.seek(0)
        print(f"\n  == {label}")
        print(fh.read().rstrip())
        if p.returncode != 0:
            bad.append(label)
    if bad and fatal:
        print(f"\n  LOCK STOPPED at: {', '.join(bad)}\n")
        _stopped(", ".join(bad))
        sys.exit(1)
    for label in bad:
        print(f"\n  WARNING: {label} failed -- the projections ARE locked; re-run it when you can\n")


def _archive_local(year, week):
    """the scrape this lock just ran (ff_weekly_proj/*.csv, the workflow's "Fresh site scrape" step) ->
    weekly/<yr>-wk<NN>, after the same schedule check as a CI artifact."""
    src = os.path.join(ROOT, "ff_weekly_proj")
    pairs = set()
    with open(os.path.join(HERE, "data", "games.csv"), newline="", encoding="utf-8") as fh:
        for g in csv.DictReader(fh):
            if g["season"] == str(year) and g["week"] == str(week):
                pairs |= {(g["home_team"], g["away_team"]), (g["away_team"], g["home_team"])}
    fp = os.path.join(src, "espn_qb.csv")
    if not os.path.exists(fp):
        return False
    with open(fp, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("Team") and r.get("Opp")]
    hits = sum(1 for r in rows if (r["Team"], r["Opp"].lstrip("@")) in pairs)
    if not rows or hits < 0.8 * len(rows):
        print(f"  fresh scrape is not week {week} ({hits}/{len(rows)}) -- using the CI artifact")
        return False
    dest = os.path.join(ROOT, "ff_weekly_proj", "weekly", f"{year}-wk{week:02d}")
    os.makedirs(dest, exist_ok=True)
    n = 0
    for f in glob.glob(os.path.join(src, "*.csv")):
        shutil.copy(f, dest)
        n += 1
    print(f"  archived this lock's fresh scrape ({n} files, {hits}/{len(rows)} QBs match week {week})")
    return True


def archive_site_projections(year, week):
    """Newest CI artifact -> weekly/<yr>-wk<NN>, verified against the schedule."""
    if os.environ.get("FRESH_SCRAPE") == "1" and _archive_local(year, week):
        return True
    # newest FINISHED run (2026-11-25: a rerun at 4:10 PM caught the scrape still running -- "no valid
    # artifacts found to download" -- and kept the older copy)
    run_id = subprocess.run(["gh", "run", "list", "--workflow", "fetch_weekly_projections.yml", "--status", "success",
                             "--limit", "1", "--json", "databaseId", "--jq", ".[0].databaseId"],
                            capture_output=True, text=True, cwd=ROOT).stdout.strip()
    if not run_id:
        print("  could not find a CI run -- keeping the current archive")
        return False
    tmp = tempfile.mkdtemp(prefix="ci_proj_")
    r = subprocess.run(["gh", "run", "download", run_id, "--name", "weekly-projection-csvs",
                        "--dir", tmp], cwd=ROOT)
    if r.returncode != 0:
        print("  download failed -- keeping the current archive")
        return False
    pairs = set()
    with open(os.path.join(HERE, "data", "games.csv"), newline="", encoding="utf-8") as fh:
        for g in csv.DictReader(fh):
            if g["season"] == str(year) and g["week"] == str(week):
                pairs |= {(g["home_team"], g["away_team"]), (g["away_team"], g["home_team"])}
    fp = os.path.join(tmp, "espn_qb.csv")
    with open(fp, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("Team") and r.get("Opp")]
    hits = sum(1 for r in rows if (r["Team"], r["Opp"].lstrip("@")) in pairs)
    if not rows or hits < 0.8 * len(rows):
        print(f"  CI files are not week {week} ({hits}/{len(rows)} match the schedule) -- not archived")
        return False
    dest = os.path.join(ROOT, "ff_weekly_proj", "weekly", f"{year}-wk{week:02d}")
    os.makedirs(dest, exist_ok=True)
    for f in glob.glob(os.path.join(tmp, "*.csv")):
        shutil.copy(f, dest)
    print(f"  archived CI run {run_id} -> {os.path.relpath(dest, ROOT)}  ({hits}/{len(rows)} QBs match week {week})")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--no-freeze", action="store_true", help="every step except the freeze (a test run)")
    args = ap.parse_args()
    y, w = str(args.year), str(args.week)
    py = sys.executable
    RUN.update(y=args.year, w=args.week, what="refresh (no freeze)" if args.no_freeze else "lock")

    print("\n  == site projections")
    archive_site_projections(args.year, args.week)
    # BETTING LINES move after late news (2026-10-24: CIN@BAL went from BAL -1.5 /
    # 48.5 to CIN -3 / 46.5 once Lamar was ruled out) -- refresh before projecting
    print("\n  == betting lines")
    import refresh_inputs
    refresh_inputs.swap_csv("games + lines", "https://github.com/nflverse/nfldata/raw/master/data/games.csv",
                            os.path.join(HERE, "data", "games.csv"), 5000, args.year)
    # the late-news check refreshes the injury report, rosters, Sleeper and news
    # first, so the freshness check comes AFTER it (2026-10-25: run before it,
    # it saw yesterday's Sleeper file and stopped the lock)
    # WEATHER at kickoff for outdoor games (weather.py, 2026-11-26) -- the wind / cold rules had no live data
    print("\n  == weather")
    try:
        import weather
        weather.forecast(args.year, args.week)
    except Exception as e:
        print(f"  WARN  weather            not updated ({type(e).__name__})")
    step("late-news check", py, "late_news.py", "--year", y, "--week", w)
    step("freshness check (lock rules)", py, "check_freshness.py", "--year", y, "--week", w, "--lock")
    import project
    import review_book
    if review_book.sync(args.year, args.week) is None:
        print("\n  WARNING: the review workbook could not be read -- its newest calls are NOT in\n")
    nocalls = os.path.join(HERE, "data", f"projections_{y}_wk{int(w):02d}_nocalls.csv")
    step_parallel([(f"projections ({name})", [py, "project.py", "--year", y, "--week", w, "--live"]
                    + ([] if name == "current" else ["--version", name])) for name in project.VARIANTS])
    # a refresh (no freeze) is never blocked by a check -- it still publishes, and the sheet says which check
    # failed; only a LOCK stops before freezing (2026-12-01: a WR carries check held every wk13 refresh)
    if args.no_freeze:
        r_ = subprocess.run([py, "check_projections.py", "--year", y, "--week", w], cwd=HERE)
        RUN["check_failed"] = r_.returncode != 0
        print("\n  == known-case checks" + ("  (FAILED -- refresh continues; see above)" if r_.returncode else ""))
    else:
        step("known-case checks", py, "check_projections.py", "--year", y, "--week", w)
    if not args.no_freeze:
        step("freeze", py, "score_week.py", "--year", y, "--week", w, "--freeze")
    review_book.set_last_run(_what(), ("LOCKED -- frozen for every game not yet started" if not args.no_freeze
                                       else "OK -- projections updated (not a lock)")
                             + ("; a known-case CHECK FAILED -- see the run log" if RUN.get("check_failed")
                                else "; all checks passed"))
    step_parallel([("model only (no calls)", [py, "project.py", "--year", y, "--week", w, "--live",
                                              "--ignore-sheet", "--out", nocalls]),
                   ("comparison workbook", [py, "build_comparison_xlsx.py", "--year", y, "--week", w]),
                   ("gap report", [py, "gap_report.py", "--year", y, "--week", w])], fatal=False)
    step("started games keep their lock", py, "score_week.py", "--year", y, "--week", w, "--keep-started", fatal=False)
    step("review workbook", py, "review_book.py", "--year", y, "--week", w, "--no-model-run", fatal=False)
    if not os.environ.get("GITHUB_ACTIONS"):   # laptop only (Joe 2026-11-24: not needed on GitHub)
        step("rankings files", py, "site_rankings_export.py", "--year", y, "--week", w, fatal=False)
    step("customer sheet", py, "customer_sheet.py", "--year", y, "--week", w, fatal=False)
    step("projections Google Sheet", py, "projections_gsheet.py", "--year", y, "--week", w,
         "--what", _what(), fatal=False)
    sab = os.path.join(os.path.dirname(os.path.dirname(HERE)), "SabotageFantasy", "weekly_stats", "project_stats.py")
    if os.path.exists(sab):
        step("sabotage stats", py, sab, "--year", y, "--week", w, fatal=False)
    print("\n  " + ("TEST RUN DONE (not frozen)." if args.no_freeze else "LOCKED.") + "\n")


if __name__ == "__main__":
    main()
