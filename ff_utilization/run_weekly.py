#!/usr/bin/env python3
"""
Run the whole weekly cycle in one command: fetch both sources, merge, build
both teaser views, then upload all 3 files over SFTP.

Equivalent to running by hand:
    python fetch_nflverse_utilization.py --year Y --weeks 1-N
    python fetch_fantasylife_utilization.py --year Y --weeks 1-N
    python build_published.py --year Y --weeks 1-N
    python build_teaser.py --year Y --weeks 1-N --view weekly
    python build_teaser.py --year Y --weeks 1-N --view season
    python sftp_upload.py --dry-run
    python sftp_upload.py

Stops immediately if any build step fails (non-zero exit) -- it will not
upload half-built or missing data.

By default it still pauses before the actual upload: it runs the dry-run,
shows you what would change, and asks for a yes. That checkpoint is the one
thing this script deliberately does NOT automate away -- a bad week's source
data (a broken feed, a missing game) is something you want to notice before
it goes out, not something that silently ships because one command happened
to string every step together. Pass --yes to skip the prompt if you're
confident and want a true single unattended command (e.g. from a scheduled
CI run, where nothing can answer the prompt anyway).

--year/--weeks are optional. Omit either (or both) and the current NFL
season/week are auto-detected from the league's own schedule data -- so a
scheduled run (cron-job.org -> workflow_dispatch, say) never needs its
payload edited week to week. Always printed loudly before anything runs, so
a bad guess is visible in the log rather than silently shipping the wrong
week. Pass them explicitly to pin a specific week (backfilling, testing,
or just not trusting the auto-detect for a given week).

Usage:
    python run_weekly.py                        # auto-detect year + week
    python run_weekly.py --yes                   # same, unattended
    python run_weekly.py --year 2026 --weeks 1-2 # pinned
    python run_weekly.py --year 2026 --weeks 1-2 --yes
"""

import argparse
import csv
import datetime
import io
import json
import subprocess
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent

# Must match build_published.py's own constant -- this is how run() below
# tells "FL isn't ready yet, stop and wait" apart from an actual crash.
FL_NOT_READY_EXIT_CODE = 3
# Written by build_published.py on every run.
MISSING_TEAMS_PATH = HERE / "data" / "missing_teams.json"


def run(cmd, allow_exit_code=None):
    print(f"\n$ {' '.join(cmd)}", flush=True)
    result = subprocess.run([sys.executable] + cmd, cwd=HERE)
    if result.returncode == 0 or result.returncode == allow_exit_code:
        return result.returncode
    sys.exit(f"\nFAILED: {' '.join(cmd)} (exit {result.returncode}) -- "
             f"stopping here, nothing uploaded.")


def auto_current_week():
    """(year, week) for "right now", from the NFL's own published schedule --
    not a calendar-math guess. Season year: NFL seasons are named for the
    year they START in, so a January/February/March game is still part of
    LAST year's season (season "2026" runs Sep 2026 - Feb 2027). Week: the
    highest week whose earliest game has already kicked off -- deliberately
    "started", not "finished", so a Friday-morning run (only Thursday's game
    played) still resolves to the current week rather than the prior one."""
    today = datetime.date.today()
    year = today.year - 1 if today.month <= 3 else today.year

    url = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()

    by_week = {}
    for row in csv.DictReader(io.StringIO(data.decode("utf-8"))):
        if row["season"] != str(year) or row["game_type"] != "REG":
            continue
        wk = int(row["week"])
        by_week.setdefault(wk, []).append(datetime.date.fromisoformat(row["gameday"]))

    started = [wk for wk, dates in by_week.items() if min(dates) <= today]
    if not started:
        sys.exit(f"Could not auto-detect the current NFL week -- no {year} "
                 f"season games have started yet. Pass --year/--weeks explicitly.")
    return year, max(started)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, default=None)
    ap.add_argument("--weeks", default=None,
                    help="ALWAYS 1-N, N = the current week -- never just the "
                         "new week alone (see CLAUDE.md). Omit to auto-detect.")
    ap.add_argument("--yes", action="store_true",
                    help="skip the confirmation prompt and upload immediately")
    ap.add_argument("--strict-after", metavar="HH:MM", default=None,
                    help="from this US Eastern time on, end the run failed "
                         "(after uploading) if any team that played the newest "
                         "week is still missing FL routes")
    args = ap.parse_args()

    if args.year is None or args.weeks is None:
        auto_year, auto_week = auto_current_week()
        year = args.year if args.year is not None else auto_year
        weeks = args.weeks if args.weeks is not None else f"1-{auto_week}"
        print(f"Auto-detected: year={year}, current week={auto_week} "
              f"(weeks={weeks})", flush=True)
    else:
        year, weeks = args.year, args.weeks

    y, w = str(year), weeks

    run(["fetch_nflverse_utilization.py", "--year", y, "--weeks", w])
    run(["fetch_fantasylife_utilization.py", "--year", y, "--weeks", w])
    rc = run(["build_published.py", "--year", y, "--weeks", w],
             allow_exit_code=FL_NOT_READY_EXIT_CODE)
    if rc == FL_NOT_READY_EXIT_CODE and args.strict_after and not past_et(args.strict_after):
        # Same rule as the missing-teams check at the bottom: an early run
        # stops quietly (nothing uploaded) and leaves the red X to the last run.
        print(f"\nFantasyLife hasn't posted this week's routes yet -- nothing "
              f"uploaded. Not failing the run before {args.strict_after} ET; "
              f"the later scheduled run will retry.")
        return
    if rc == FL_NOT_READY_EXIT_CODE:
        # By design, not a bug: the newest week's official-basis data exists
        # but FantasyLife hasn't posted that week's routes yet, so every
        # player for it got dropped (see build_published.py's own warning
        # above for the detail). Stopping here, before the teasers or SFTP
        # upload even run, means the live site is untouched -- it keeps
        # showing last week as current rather than getting overwritten with
        # a rebuild that doesn't actually contain anything new. A failed
        # exit here is also what makes GitHub mail a "workflow run failed"
        # notification for a scheduled run (double-check your GitHub
        # notification settings for Actions if you're not seeing those).
        sys.exit(f"\nSTOPPING: FantasyLife hasn't posted this week's routes "
                 f"yet -- nothing built further, nothing uploaded, the live "
                 f"site is untouched. Re-run this later once FL has caught "
                 f"up (see the WARNING above for detail).")
    run(["build_teaser.py", "--year", y, "--weeks", w, "--view", "weekly"])
    run(["build_teaser.py", "--year", y, "--weeks", w, "--view", "season"])

    print("\n--- build done, checking what the upload would change ---", flush=True)
    run(["sftp_upload.py", "--dry-run"])

    if not args.yes:
        reply = input("\nUpload these 3 files now? [y/N] ").strip().lower()
        if reply != "y":
            print("Not uploading. Re-run with --yes, or `python sftp_upload.py` "
                  "when you're ready.")
            return

    run(["sftp_upload.py"])
    print("\nDone -- data built and uploaded.")

    # A team that played but has no routes yet still gets uploaded without it
    # (the rest of the week is worth publishing). Only the day's LAST scheduled
    # run should go red over that, so earlier runs don't email a failure the
    # later run is there to fix.
    if args.strict_after and past_et(args.strict_after):
        missing = json.loads(MISSING_TEAMS_PATH.read_text(encoding="utf-8"))
        if missing["teams"]:
            sys.exit(f"\nUPLOADED, BUT INCOMPLETE: week {missing['week']} has no "
                     f"rows for {', '.join(missing['teams'])} -- FantasyLife "
                     f"hasn't posted their routes yet. Re-run once it has.")


def past_et(hhmm):
    """True once the current US Eastern time is at or after HH:MM."""
    h, m = (int(x) for x in hhmm.split(":"))
    now = datetime.datetime.now(ZoneInfo("America/New_York"))
    return (now.hour, now.minute) >= (h, m)


if __name__ == "__main__":
    main()
