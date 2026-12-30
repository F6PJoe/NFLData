#!/usr/bin/env python3
"""Refresh every input the weekly model reads -- meant to run at least daily.

Until now every one of these was fetched by hand, which is how week 3 was
nearly built on a Tuesday injury file with no Out/Doubtful designations in it.

Fetched (each to a temp file, sanity-checked, and only then swapped in, so a
failed or partial download can never overwrite good data):

  data/stats_player_week_<yr>.csv   nflverse player stats
  data/injuries_<yr>.csv            official NFL injury report
  data/depth_charts_<yr>.csv        nflverse depth charts
  data/games.csv                    schedule + betting lines (nfldata)
  ff_utilization/cached/nflverse/pbp_<yr>.csv, snaps_<yr>.csv
                                    same files, same names ff_utilization's own
                                    fetcher writes -- WITHOUT running that
                                    fetcher, which also rebuilds its tables
  ff_projections/cached/sleeper/players_nfl_<date>.json
                                    Sleeper injury tags

Then rebuilt: team/QB features, QB kneel-downs, and play-by-play injury exits.

With --week N it also re-runs the week's projections, review sheet and
comparison workbook, so one command leaves everything current.

Usage:
    python refresh_inputs.py --year 2026
    python refresh_inputs.py --year 2026 --week 3
"""

import argparse
import csv
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
UTIL = os.path.join(ROOT, "ff_utilization", "cached", "nflverse")
SLEEPER = os.path.join(ROOT, "ff_projections", "cached", "sleeper")
REL = "https://github.com/nflverse/nflverse-data/releases/download"
UA = {"User-Agent": "Mozilla/5.0 (F6P weekly model refresh)"}


def download(url, timeout=300):
    fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(url)[1] or ".tmp")
    os.close(fd)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as fh:
        shutil.copyfileobj(r, fh)
    return tmp


def csv_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return sum(1 for _ in csv.DictReader(fh))


def max_week(path, season=None):
    best = 0
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            if season and r.get("season") and r["season"] != str(season):
                continue
            try:
                best = max(best, int(r.get("week") or 0))
            except ValueError:
                pass
    return best


LINE_COLS = ("away_moneyline", "home_moneyline", "spread_line", "away_spread_odds", "home_spread_odds", "total_line",
             "under_odds", "over_odds")


def keep_lines(path, season):
    """LAST GOOD BETTING LINES (2026-12-29: nfldata's games.csv came back with every week 17 line blank for one run, so every
    team was projected as average -- Burrow 24.8 -> 18.9). Lines of this season's games are saved to lines_<season>.csv next to
    games.csv; a game not played yet whose line is blank gets its last good one. -> the games filled in."""
    saved_p = os.path.join(os.path.dirname(path), f"lines_{season}.csv")
    saved = {}
    if os.path.exists(saved_p):
        with open(saved_p, newline="", encoding="utf-8") as fh:
            saved = {r["game_id"]: r for r in csv.DictReader(fh)}
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        cols, rows = rd.fieldnames, list(rd)
    now, filled = f"{datetime.datetime.now():%Y-%m-%d %H:%M}", []
    for r in rows:
        if r["season"] != str(season) or r.get("home_score"):
            continue
        old = saved.get(r["game_id"])
        if r.get("spread_line") and r.get("total_line"):
            new = {c: r.get(c, "") for c in LINE_COLS}
            saved[r["game_id"]] = {"game_id": r["game_id"], "saved": now, **new}
        elif old:
            r.update({c: old[c] for c in LINE_COLS if c in r})
            filled.append((r["game_id"], old["saved"]))
    if saved:
        with open(saved_p, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["game_id", "saved", *LINE_COLS])
            w.writeheader()
            w.writerows(saved[k] for k in sorted(saved))
    if filled:
        with open(path + ".tmp", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        os.replace(path + ".tmp", path)
        print(f"  WARN  betting lines      {len(filled)} game(s) had no line -- using the last good ones (saved "
              f"{min(s for _, s in filled)}): {', '.join(g for g, _ in filled)}")
    return [g for g, _ in filled]


def swap_csv(label, url, dest, min_rows, season=None, week_col=True):
    """Download, check, replace. Refuses to move backwards in weeks."""
    try:
        tmp = download(url)
    except Exception as e:  # noqa: BLE001 -- report and keep the old file
        print(f"  FAIL  {label:<18} download error: {e}  (kept existing file)")
        return False
    n = csv_rows(tmp)
    if n < min_rows:
        print(f"  FAIL  {label:<18} only {n} rows, expected {min_rows}+  (kept existing)")
        os.remove(tmp)
        return False
    if week_col and os.path.exists(dest):
        old_w, new_w = max_week(dest, season), max_week(tmp, season)
        if new_w < old_w:
            print(f"  FAIL  {label:<18} new file reaches wk{new_w}, current wk{old_w}  "
                  f"(kept existing)")
            os.remove(tmp)
            return False
    shutil.move(tmp, dest)
    if os.path.basename(dest) == "games.csv" and season:
        try:
            keep_lines(dest, season)
        except Exception as e:  # noqa: BLE001 -- the backup must never stop a run
            print(f"  WARN  betting lines      backup not used ({type(e).__name__}: {e})")
    extra = f", through wk{max_week(dest, season)}" if week_col else ""
    print(f"  ok    {label:<18} {n:>7,} rows{extra}")
    return True


def _week_now(year):
    """The week being projected: the first regular-season week with a game today or later (rerun.this_week)."""
    today = datetime.date.today().isoformat()
    last = {}
    path = os.path.join(DATA, "games.csv")
    if not os.path.exists(path):
        return None
    for g in csv.DictReader(open(path, newline="", encoding="utf-8")):
        if g["season"] == str(year) and g["game_type"] == "REG":
            w = int(g["week"])
            last[w] = max(last.get(w, ""), g["gameday"])
    return min((w for w, d in last.items() if d >= today), default=max(last) + 1 if last else None)


def played_missing(path, year, team_cols):
    """PLAYED-GAME FILES ONLY WHEN A NEW WEEK NEEDS THEM (2026-12-14, Joe: "I don't think we need to re-download stats,
    play-by-play and snaps ... until we try to build the next week of projections"). The model projects week w from
    weeks before w only, so these files matter once a week. -> how many (week, team) games from FINISHED regular-season
    games before this week are missing from the local file (0 = up to date; None = no file / can't tell)."""
    w_now = _week_now(year)
    if w_now is None or not os.path.exists(path):
        return None
    need = set()
    for g in csv.DictReader(open(os.path.join(DATA, "games.csv"), newline="", encoding="utf-8")):
        # finished = played on an EARLIER day (2026-12-15: nfldata's games.csv had no week-14 scores Tuesday, so
        # "has a result" said nothing was missing and the week-14 stats were never downloaded)
        if (g["season"] == str(year) and g["game_type"] == "REG" and int(g["week"]) < w_now
                and (g.get("gameday") or "9999") < datetime.date.today().isoformat()):
            need |= {(int(g["week"]), g["home_team"]), (int(g["week"]), g["away_team"])}
    have = set()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            if r.get("season") and r["season"] != str(year):
                continue
            try:
                wk = int(r.get("week") or 0)
            except ValueError:
                continue
            for c in team_cols:
                if r.get(c):
                    have.add((wk, r[c]))
    return len(need - have)


def swap_played(label, url, dest, min_rows, year, team_cols):
    """swap_csv, but skipped when the local file already has every finished game before this week."""
    miss = played_missing(dest, year, team_cols)
    if miss == 0:
        print(f"  skip  {label:<18} has every finished game before wk{_week_now(year)} (next download: new week)")
        return True
    return swap_csv(label, url, dest, min_rows, year)


def refresh_sleeper():
    try:
        tmp = download("https://api.sleeper.app/v1/players/nfl", timeout=180)
        with open(tmp, encoding="utf-8") as fh:
            blob = json.load(fh)
        if len(blob) < 5000:
            raise ValueError(f"only {len(blob)} players")
        os.makedirs(SLEEPER, exist_ok=True)
        dest = os.path.join(SLEEPER, f"players_nfl_{datetime.date.today():%Y-%m-%d}.json")
        shutil.move(tmp, dest)
        tagged = sum(1 for v in blob.values() if isinstance(v, dict) and v.get("injury_status"))
        print(f"  ok    {'sleeper tags':<18} {len(blob):>7,} players, {tagged:,} tagged")
    except Exception as e:  # noqa: BLE001
        print(f"  FAIL  {'sleeper tags':<18} {e}  (kept existing snapshot)")


PULLED = os.path.join(DATA, "reports_pulled.txt")


def now_et():
    """The time in New York (game days and the 11:30 inactives run on ET)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("America/New_York")).replace(tzinfo=None)
    except Exception:
        return datetime.datetime.now()


def mark_pulled():
    """Record when the reports were last pulled (rerun.py reads it)."""
    with open(PULLED, "w", encoding="utf-8") as fh:
        fh.write(now_et().isoformat(timespec="seconds"))


def last_pulled():
    try:
        with open(PULLED, encoding="utf-8") as fh:
            return datetime.datetime.fromisoformat(fh.read().strip())
    except (OSError, ValueError):
        return None


def refresh_sheet(year, week):
    """The injury/status sheet, brought fully up to date -- used by the full
    refresh AND before every lock (late_news.py), so a Friday status or a
    Saturday downgrade is never missed (Joe, 2026-10-22). Pulls the official
    report, Sleeper and news, rebuilds the sheet (every call kept, practice
    filled in) and rewrites its history/news columns. -> True if the sheet
    was rebuilt; False (loudly) if it could not be, e.g. open in Excel."""
    swap_csv("injury report", f"{REL}/injuries/injuries_{year}.csv",
             os.path.join(DATA, f"injuries_{year}.csv"), 50, year)
    # nflverse runs a day behind the clubs' own pages -- bring the week up to date
    run("team_reports.py", "--year", str(year), "--week", str(week))
    swap_csv("weekly rosters", f"{REL}/weekly_rosters/roster_weekly_{year}.csv",
             os.path.join(DATA, f"roster_{year}.csv"), 1000, year)
    refresh_sleeper()
    run("news.py", "--year", str(year))
    ok = run("build_review_queue.py", "--year", str(year), "--week", str(week))
    try:                                        # game-time weather forecast (weather.py, 2026-11-26)
        import weather
        weather.forecast(year, week)
    except Exception as e:
        print(f"  WARN  weather            not updated ({type(e).__name__})")
    # ESPN's live injury list: IR / suspended -> OUT (espn_injuries.py, 2026-11-24); never fails the refresh
    try:
        import espn_injuries
        espn_injuries.apply(year, week)
    except Exception as e:
        print(f"  WARN  ESPN injuries      skipped ({type(e).__name__}: {str(e)[:120]})")
    ok = run("player_log.py", "--year", str(year), "--week", str(week)) and ok
    if not ok:
        print("  !!! the status sheet was NOT fully updated -- see above")
    else:
        mark_pulled()
    return ok


def run(script, *args):
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                       capture_output=True, text=True)
    tail = (r.stdout.strip().splitlines() or [""])[-1]
    print(f"  {'ok' if r.returncode == 0 else 'FAIL':<5} {script:<28} {tail.strip()[:70]}")
    if r.returncode != 0:
        print("       " + (r.stderr.strip().splitlines() or ["(no error text)"])[-1][:120])
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--week", type=int, help="also rebuild this week's outputs")
    args = ap.parse_args()
    y = args.year
    print(f"\n  refreshing inputs for {y}  ({datetime.datetime.now():%Y-%m-%d %H:%M})\n")

    swap_played("player stats", f"{REL}/stats_player/stats_player_week_{y}.csv",
                os.path.join(DATA, f"stats_player_week_{y}.csv"), 500, y, ("team",))
    swap_csv("injury report", f"{REL}/injuries/injuries_{y}.csv",
             os.path.join(DATA, f"injuries_{y}.csv"), 50, y)
    # CLUB PAGES (2026-10-30): nflverse had Thursday's practice and no Sunday
    # game statuses on Friday night -- the clubs' own report pages are current
    if args.week:
        run("team_reports.py", "--year", str(y), "--week", str(args.week))
    # roster STATUS (ACT / RES / EXE / PUP ...): availability reads it first, and
    # it had not been refreshed since wk2 (2026-10-24: Jordan Mason still "RES"
    # after being designated to return)
    swap_csv("weekly rosters", f"{REL}/weekly_rosters/roster_weekly_{y}.csv",
             os.path.join(DATA, f"roster_{y}.csv"), 1000, y)
    swap_csv("depth charts", f"{REL}/depth_charts/depth_charts_{y}.csv",
             os.path.join(DATA, f"depth_charts_{y}.csv"), 10000, week_col=False)
    swap_csv("games + lines", "https://github.com/nflverse/nfldata/raw/master/data/games.csv",
             os.path.join(DATA, "games.csv"), 5000, y)
    os.makedirs(UTIL, exist_ok=True)
    swap_played("play-by-play", f"{REL}/pbp/play_by_play_{y}.csv",
                os.path.join(UTIL, f"pbp_{y}.csv"), 1000, y, ("home_team", "away_team"))
    swap_played("snap counts", f"{REL}/snap_counts/snap_counts_{y}.csv",
                os.path.join(UTIL, f"snaps_{y}.csv"), 500, y, ("team",))
    # weather history for played games (rain, storms) -- the WR storm rule and the rain backtests need each
    # finished week in it (2026-12-03: week 12's KC@BUF storm was missing until rebuilt by hand)
    try:                 # only the missing played games (2026-12-05: was a full 2021+ rebuild on every run)
        import weather
        weather.update_history(y)
    except Exception as e:
        print(f"  WARN  weather history    not updated ({type(e).__name__})")
    refresh_sleeper()

    print()
    run("build_team_qb_features.py", "--year", str(y))
    run("build_qb_kneels.py", "--year", str(y))      # KNEELS_OUT (2026-11-04)
    run("build_injury_exits.py", "--year", str(y))
    run("build_garbage.py", "--year", str(y))       # GARBAGE blowout games (2026-11-19)
    run("news.py", "--year", str(y))
    if not args.week:
        run("player_log.py", "--year", str(y))
    if args.week:              # newest site-projections scrape -> local consensus copy (Joe 2026-11-07)
        try:
            import lock
            lock.archive_site_projections(y, args.week)
        except Exception as e:
            print(f"  consensus not updated ({type(e).__name__}: {e})")
    mark_pulled()

    if args.week:
        print()
        # FRESHNESS (2026-10-24): never project from a stale input -- the roster
        # file sat at week 2 for five weeks before anyone noticed
        if not run("check_freshness.py", "--year", str(y), "--week", str(args.week)):
            subprocess.run([sys.executable, os.path.join(HERE, "check_freshness.py"),
                            "--year", str(y), "--week", str(args.week)])
            print("  STOPPED before projecting: an input is stale (above).")
            sys.exit(1)
        run("project.py", "--year", str(y), "--week", str(args.week), "--live")
        run("build_review_queue.py", "--year", str(y), "--week", str(args.week))
        # history + news columns on the sheet, fresh-news players added (decisions untouched)
        run("player_log.py", "--year", str(y), "--week", str(args.week))
        run("project.py", "--year", str(y), "--week", str(args.week), "--live")
        # every test version, projected from the same inputs (see project.VARIANTS)
        sys.path.insert(0, HERE)
        import project
        for name in project.VARIANTS:
            if name != "current":
                run("project.py", "--year", str(y), "--week", str(args.week), "--live",
                    "--version", name)
        run("build_comparison_xlsx.py", "--year", str(y), "--week", str(args.week))
        # known-case output checks + the gap report (2026-10-24)
        if not run("check_projections.py", "--year", str(y), "--week", str(args.week), "--output-only"):
            subprocess.run([sys.executable, os.path.join(HERE, "check_projections.py"),
                            "--year", str(y), "--week", str(args.week), "--output-only"])
        run("gap_report.py", "--year", str(y), "--week", str(args.week))
        # the team-tab workbook the calls are made in (2026-10-31)
        run("review_book.py", "--year", str(y), "--week", str(args.week))
    print()


if __name__ == "__main__":
    main()
