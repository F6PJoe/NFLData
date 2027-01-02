"""
Computes the current NFL week from today's date, so the automated
Wed-Sun runs don't need a human to type --week each time.

Weeks are anchored to Tuesday (the standard fantasy/NFL "new week" boundary
-- matches ff_rankings' own EARLY WEEK phase starting Tuesday): Week 1
starts on NFL_WEEK1_TUESDAY and every 7 days after that is the next week.

NFL_WEEK1_TUESDAY needs updating once a year, at the start of each new
season -- there's no way to derive the season's kickoff date from pure
math, it's just whatever the NFL schedules that year. Verified for 2026:
today (2026-09-16, a Wednesday) computes to week 2, matching what every
other source in this pipeline (Subvertadown, the odds API) already
confirmed live.
"""

import datetime
from zoneinfo import ZoneInfo

NFL_WEEK1_TUESDAY = datetime.date(2026, 9, 8)  # <-- update each new season

ET = ZoneInfo("America/New_York")


def season_year():
    """The NFL season year -- NOT the calendar year.

    A season spans the new year: 2026's week 17 is played in January 2027.
    Four fetchers used to default to datetime.date.today().year, which was
    right for four months and wrong from January 1st. On 2027-01-01 the
    FantasyPros fetch started asking for week 17 of the 2027 season and got
    an empty board back; it looked exactly like a FantasyPros outage. Worse,
    the Tuesday week-18 run would have asked nflverse for the 2027 schedule
    and play_by_play_2027.csv.gz -- no team list, no ratings, nothing.

    NFL_WEEK1_TUESDAY already pins the season, and it's the one line that
    gets updated each year, so derive it from there rather than the clock.
    """
    return NFL_WEEK1_TUESDAY.year


def current_week(today=None):
    today = today or datetime.date.today()
    days_since = (today - NFL_WEEK1_TUESDAY).days
    if days_since < 0:
        return 1  # preseason / before kickoff -- default to week 1
    return days_since // 7 + 1


def week_window_utc(week=None):
    """(start, end) UTC datetimes bounding one NFL week, Tue 00:00 ET to the
    following Tue 00:00 ET -- the same Tuesday boundary current_week() uses.

    Used to decide which games belong to "this week." The Odds API returns
    every UPCOMING game, which by late in a week is mostly NEXT week's slate
    (checked live on a Sunday afternoon: only 6 of the 22 games returned
    were still this week's), so filtering by this window is what keeps next
    week's lines from being written in as if they were this week's.
    """
    week = week or current_week()
    start_date = NFL_WEEK1_TUESDAY + datetime.timedelta(days=7 * (week - 1))
    start = datetime.datetime.combine(start_date, datetime.time.min, tzinfo=ET)
    end = start + datetime.timedelta(days=7)
    return start.astimezone(datetime.timezone.utc), end.astimezone(datetime.timezone.utc)


def stale_week(rows, week=None, field="Week"):
    """Return the CSV's stamped week if it ISN'T the week we're pushing.

    Week-specific CSVs (Yahoo projections, FantasyPros ECR) look identical
    whatever week produced them -- same 32 teams, same columns, plausible
    numbers. So a leftover file from last week pushes silently and wrong,
    which is exactly what happened once: a week-2 yahoo_def.csv got blended
    with week-3 Subvertadown adjustments and put the Chargers at 8.51
    projected points in the worst matchup on the board. Only a human
    noticing the number was implausible caught it.

    Returns None when the file is for the right week, or has no stamp at
    all (an old file from before stamping existed -- the pushes warn rather
    than refuse in that case, since there's nothing to check against).
    """
    week = week or current_week()
    for r in rows:
        stamped = r.get(field)
        if stamped:
            return int(stamped) if int(stamped) != week else None
    return None


def teams_playing(schedule_csv="schedule.csv", floor=24):
    """How many teams a week-scoped source should return this week.

    Sources that only list the teams with a game -- Subvertadown's
    adjustments, FantasyPros' weekly ECR -- return 32 minus the byes. Their
    sanity guards used to hardcode "expect ~32, fail under 28", which held
    up by exactly one through every 4-bye week and then broke on week 11 of
    2026, the first 6-bye week: both sources correctly returned 26 and both
    were rejected as broken.

    schedule.csv (fetch_schedule.py, which runs first) knows the real
    number, so use it. Without it, fall back to a floor low enough to clear
    the biggest bye week the NFL schedules and high enough to still catch a
    source that has actually broken.
    """
    import csv as _csv
    import os as _os
    if _os.path.exists(schedule_csv):
        with open(schedule_csv, newline="", encoding="utf-8") as f:
            rows = list(_csv.DictReader(f))
        # Only trust it if it's THIS week's schedule. In CI that's always
        # true -- fetch_schedule.py runs first in the same job -- but a
        # local file can easily be last week's, and silently sizing the
        # guard off the wrong week is how this helper would hand back 28
        # during a 26-team week and reject good data all over again.
        stamped = {int(r["Week"]) for r in rows if r.get("Week")}
        if rows and stamped == {current_week()}:
            return len(rows)
    return floor


def guard_week(path, rows, label):
    """Refuse to push a week-specific CSV left over from another week.

    Returns True when it's safe to push. Callers bail out on False rather
    than raising, so one stale file skips its own column instead of
    stopping the whole run -- same contract as the missing-file checks.
    """
    wrong = stale_week(rows)
    if wrong is not None:
        print(f"[SKIP] {path} is stamped week {wrong}, but it's week "
              f"{current_week()} -- refusing to push stale {label}. "
              f"Re-run its fetcher.")
        return False
    if rows and "Week" not in rows[0]:
        print(f"[WARN] {path} has no week stamp (pre-dates stamping) -- "
              f"pushing it unchecked.")
    return True


if __name__ == "__main__":
    print(current_week())
