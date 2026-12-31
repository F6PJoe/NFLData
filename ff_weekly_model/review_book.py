#!/usr/bin/env python3
"""The weekly review WORKBOOK -- one tab per team, calls made from dropdowns.

Joe, 2026-10-31: "its really hard to look through the review sheet the way its
built ... build it in tabs by team and position group, so I can swap out order
of who will play what role if I want to and add an in/out call or full or 80"
and "I choose who is RB1, RB2, RB3, WR1, WR2, WR3, etc and the call ... I
wouldn't be touching the actual stats. then the projection model would
recalculate".

The CSV sheet (data/review_<yr>_wk<NN>.csv) stays the model's input -- lock,
late news and everything else read it as before. This workbook is where the
calls are made. On each team tab, per player:

    Your role   RB1 / RB2 / WR3 / TE1 / QB1 ... -- he takes the work the model
                projects for that slot on his team; the rest of the group
                shifts down (project.role_multipliers). QB1 = he starts.
    Call        OUT / PLAY / FULL / SPLIT / EVEN / START / a number / "85 only" /
                "chance 50" -- the same words as always (read_review.py)
    QB carries  QB rows only: how many times he runs (a number) -- and
    QB yds/carry  his rushing yards per carry. Their own cells (Joe, 2026-11-04:
                "should there be two separate fields for the QB rush call and
                the original calls"), so a QB can be START / chance 50 / 85
                only AND have a rushing call. Blank = the model's. The extra
                carries come out of his backs; passing untouched. First named
                "QB rushes" / "QB ypc" -- Joe read "rush 7" as yards per carry,
                so they were renamed and the Key tab added the same day.
    Set carries / Set targets / Yds per carry / catch  (2026-12-14, Joe: "sometimes I would want the rushing
                to get cut or boosted ... but not the passing work") -- the QB cells renamed and a Targets cell
                added: rushing work, passing work and efficiency each set on its own (POS_COLS says which
                positions use which). Teammates absorb the difference.
    Note        free text

The Key tab explains every fill-in column and every call in plain words
(Joe, 2026-11-04: "Maybe there needs to be a tab with a key for all this").

Everything else is information: status, practice, injury, source, news, the
last three games, the model's own projection and the one with your calls.

sync() copies the edits into the CSV: only cells that changed since the
workbook was built (or last synced), so an edit made straight in the CSV is
never overwritten by a stale workbook value. project.py --live and
build_review_queue.py sync first, so a lock never misses a workbook call.

    python review_book.py --year 2026 --week 8           # sync, then build
    python review_book.py --year 2026 --week 8 --sync    # copy edits into the CSV only
"""

import argparse
import collections
import csv
import datetime
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
sys.path.insert(0, HERE)

GROUPS = ("QB", "RB", "WR", "TE")
GROUP_NAME = {"QB": "QUARTERBACKS", "RB": "RUNNING BACKS", "WR": "WIDE RECEIVERS", "TE": "TIGHT ENDS"}
ROLE_SLOTS = {"QB": 3, "RB": 5, "WR": 6, "TE": 3}
CALLS = ("OUT,PLAY,FULL,SPLIT,EVEN,START,LIMITED,25,50,60,70,75,80,85,90,110,125,150,200,"
         "85 only,70 only,chance 50,chance 25")
RUSHES = "0,1,2,3,4,5,6,7,8,9,10,12,14,16,18,20"   # Set carries dropdown (any number can be typed)
YPCS = "4,4.5,5,5.5,6,6.5,7,7.5,8,10,11,12,13,14,15"   # Yds per carry / catch dropdown
TGTS = "0,1,2,3,4,5,6,7,8,9,10,11,12"    # Set targets dropdown (2026-12-14)
TDSV = "0,0.1,0.2,0.25,0.3,0.4,0.5,0.6,0.7,0.75,0.8,0.9,1"   # Set TDs dropdown (2026-12-14)
PTDS = "0.5,0.75,1,1.25,1.5,1.75,2,2.25,2.5"   # QB pass TDs dropdown (2026-11-25)
PPCTS = "80,85,90,95,105,110,115,120,125"       # QB passing % dropdown (2026-12-02)
CPCTS = "56,58,60,62,64,66,68,70,72"         # QB comp % dropdown (2026-12-25)
YCMPS = "9,9.5,10,10.5,11,11.5,12,12.5,13"   # QB yds/comp dropdown (2026-12-31)
INTSV = "0.3,0.4,0.5,0.6,0.7,0.8,0.9,1,1.25,1.5"   # QB INTs dropdown (2026-12-25)
COLS = ["Pos", "Model role", "Player", "Your role", "Call", "Set carries", "Set targets", "Set TDs", "Yds per carry / catch", "QB pass TDs", "QB passing %", "QB comp %", "QB yds/comp", "QB INTs",
        "Status", "Practice", "Model pts", "With calls", "Consensus", "ETR", "Look at", "Ours / consensus", "Season avg",
        "Last 4 avg", "Last 3 games", "Note / news", "player_id"]
# 2026-12-29 (Joe): Note + News are one read-only column, Injury is part of Status; Flag, Source, Change, Carries, Car chg,
# Targets, Tgt chg and Pass att are gone ("I never use these columns")
# D-N widths + SHORT_HEADERS: as Joe set them on the WAS tab, 2026-12-31 (pixels = 7 x width - 1)
WIDTH = [5, 7, 22, 9, 64 / 7, 59 / 7, 64 / 7, 59 / 7, 75 / 7, 69 / 7, 74 / 7, 10, 68 / 7, 62 / 7, 24, 22, 8, 8, 9, 6, 13, 42, 38, 32, 90, 80, 12]
C = {name: i + 1 for i, name in enumerate(COLS)}      # column numbers
HEADER_ROW = 4
CALLS_TAB = "Calls"
KEY_TAB = "Key"
TEAMS_TAB = "Teams"
# Teams tab (2026-11-19, Joe: "yes add it") -- the team sheet, data/team_adjust_<yr>_wk<NN>.csv
TEAM_INPUTS = [("Pass rate", "pass_rate"), ("Plays", "plays"), ("QB run share", "qb_rush_share"),
               ("QB own passing", "qb_own"), ("Pass TD %", "pass_td"), ("Wind (mph)", "wind"), ("Rain (mm)", "rain"),
               ("Note", "note")]
# Pass TD % (2026-12-10, Joe: "yes build the pass TD% cell"): the share of the team's offensive TDs that are
# PASSING TDs -- e.g. 75 for HOU (2.08 pass / 0.50 rush a game). Final: the game-total TD change and the team's
# own-split rule run first, then his split. QBs keep their league share of the rushing TDs.
# Wind / Rain (2026-12-08, Joe: "I'm good with an override of the weather"): his own read of the game's weather
# (e.g. Kevin Roth's pregame update) replaces the forecast for BOTH teams in that game; the model's weather cuts
# then run on his numbers. Wind = sustained mph at kickoff; rain = mm over the game's first 3 hours.
# what Joe edits, in the order kept in the sync state (older state files hold
# only the first three -- padded with blanks)
EDIT_KEYS = ("role", "call", "note", "rush", "ypc", "ptd", "ppct", "tgt", "tds", "cpct", "ints", "ycmp")
EDIT_COLS = {"role": "Your role", "call": "Call", "note": "Note", "rush": "Set carries",
             "ypc": "Yds per carry / catch", "ptd": "QB pass TDs", "ppct": "QB passing %", "tgt": "Set targets",
             "tds": "Set TDs", "cpct": "QB comp %", "ints": "QB INTs", "ycmp": "QB yds/comp"}
# a workbook built before a rename (2026-12-14, Joe: carries / targets / efficiency each their own cell, so the
# "QB carries" / "QB yds/carry" cells -- used on every position by then -- lost the "QB")
OLD_HEADERS = {"QB rushes": "Set carries", "QB ypc": "Yds per carry / catch", "QB carries": "Set carries", "QB yds/carry": "Yds per carry / catch"}
# what the team tabs SHOW for a column (2026-12-31, Joe's own wording on WAS); everything else keeps the full name
SHORT_HEADERS = {"Set carries": "Set car", "Set targets": "Set tgts", "Yds per carry / catch": "Yds per car/rec",
                 "QB passing %": "QB pass%", "QB comp %": "QB comp%", "QB yds/comp": "QB y/c"}
OLD_HEADERS.update({v: k for k, v in SHORT_HEADERS.items()})        # the reader takes either
SHEET_COLS = {"role": "role", "call": "decision", "note": "note", "rush": "rush", "ypc": "ypc", "ptd": "ptd", "ppct": "ppct",
              "tgt": "tgt", "tds": "tds", "cpct": "cpct", "ints": "ints", "ycmp": "ycmp"}
# which of those cells each position uses (green on his row)
POS_COLS = {"QB": ("Set carries", "Set TDs", "Yds per carry / catch", "QB pass TDs", "QB passing %", "QB comp %", "QB yds/comp", "QB INTs"), "RB": ("Set carries", "Set targets", "Set TDs", "Yds per carry / catch"),
            "WR": ("Set targets", "Set TDs", "Yds per carry / catch"), "TE": ("Set targets", "Set TDs", "Yds per carry / catch")}


LAST_RUN = os.path.join(DATA, "last_run.json")


def set_last_run(what, status):
    """the LAST RUN line on the Calls tab (lock.py / rerun.py)."""
    with open(LAST_RUN, "w", encoding="utf-8") as fh:
        json.dump({"what": what, "status": status, "when": f"{datetime.datetime.now():%a %m/%d %I:%M %p} ET"}, fh)


def last_run():
    return json.load(open(LAST_RUN, encoding="utf-8")) if os.path.exists(LAST_RUN) else {}


def book_path(year, week):
    return os.path.join(HERE, f"F6P Week {week} Review.xlsx")


def state_path(year, week):
    return os.path.join(DATA, f"review_book_{year}_wk{week:02d}.json")


def sheet_path(year, week):
    return os.path.join(DATA, f"review_{year}_wk{week:02d}.csv")


def _cell(v):
    return "" if v is None else str(v).strip()


# ------------------------------------------------------------------ sync

def _num_cell(v):
    """A number as the workbook shows it: 7 not 7.0, so the sync state and a
    cell Excel re-saves read back the same."""
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return _cell(v)


def _sheet_num(x):
    """A sheet value for a number cell: "7" -> 7, "6.5" -> 6.5 (numbers, so
    Excel doesn't flag them as text); anything else as typed, blank -> None."""
    if re.fullmatch(r"\d+(?:\.\d+)?", x or ""):
        f = float(x)
        return int(f) if f == int(f) else f
    return x or None


def _edit_tuple(v):
    """The edit values in EDIT_KEYS order, from a read_edits dict or an older
    3-long state list."""
    vals = [v.get(k, "") for k in EDIT_KEYS] if isinstance(v, dict) else list(v or [])
    return tuple((vals + [""] * len(EDIT_KEYS))[:len(EDIT_KEYS)])


def read_edits(year, week):
    """{pid: {role, call, note, rush, ypc, team, player, pos}} from the team
    tabs, or None if the workbook cannot be read. Locked tabs are skipped.
    Columns are found by their header names, so a workbook built before a
    column was added still reads right (its missing columns read blank)."""
    from openpyxl import load_workbook
    path = book_path(year, week)
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except (PermissionError, OSError) as e:
        print(f"  !! review workbook could not be read ({e.__class__.__name__}) -- its edits are NOT in")
        return None
    out = {}
    for ws in wb.worksheets:
        if ws.title in (CALLS_TAB, KEY_TAB, TEAMS_TAB):
            continue
        rows = ws.iter_rows(values_only=True)
        first = next(rows, None)
        if first and _cell(first[0]).startswith("LOCKED"):
            continue
        col = {}
        for row in rows:
            if not col:                       # still above the header row
                names = [_cell(x).replace("▼", "").strip() for x in row]
                names = [OLD_HEADERS.get(n, n) for n in names]
                if "player_id" in names:
                    col = {n: i for i, n in enumerate(names) if n}
                continue

            def get(name):
                i = col.get(name)
                return _num_cell(row[i]) if i is not None and i < len(row) else ""
            pid = get("player_id")
            if not pid:
                continue
            e = {k: get(name) for k, name in EDIT_COLS.items() if name in col or k != "note"}   # no Note column since 12-29
            e["role"] = e["role"].upper()
            e.update(team=ws.title, player=get("Player"), pos=get("Pos"))
            out[pid] = e
    wb.close()
    return out


def _describe(e):
    """'START / rush 7 / ypc 6.5' -- one player's edits, for the sync message."""
    parts = [e["role"], e["call"]] + [f"{k} {e[k]}" for k in ("rush", "tgt", "tds", "ypc", "ptd", "ppct", "cpct", "ycmp", "ints") if e.get(k)]
    return "/".join(x for x in parts if x) or "cleared"


def _final_rate(v_):
    """the model's pass rate for the game, the SAME measure as the Pass rate cell, the season column and the
    model (team_weekly): dropbacks = attempts + sacks (league 6.6%), QB scrambles count as runs."""
    att = _num(v_.get("qb_pass_att")) or _num(v_.get("pass_att"))
    runs = (_num(v_.get("nonqb_rush")) or 0) + (_num(v_.get("qb_rush")) or 0)
    if not att:
        return None
    sk = _num(v_.get("sack_rate"))          # the team's own sack rate (2026-12-18: SEA 46 entered showed 45 at 6.6%)
    db = att / (1 - sk) if sk and 0 < sk < 0.3 else att / 0.934
    return round(100 * db / (db + runs))


def team_adjust_path(year, week):
    return os.path.join(DATA, f"team_adjust_{year}_wk{week:02d}.csv")


def read_team_edits(year, week):
    """{team: {pass_rate, plays, qb_rush_share, qb_own, note}} from the Teams tab; None if the workbook
    can't be read or has no Teams tab (built before 2026-11-19). Locked rows are skipped."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(book_path(year, week), read_only=True, data_only=True)
    except (PermissionError, OSError):
        return None
    if TEAMS_TAB not in wb.sheetnames:
        wb.close()
        return None
    out, col = {}, {}
    for row in wb[TEAMS_TAB].iter_rows(values_only=True):
        if not col:
            names = [_cell(x) for x in row]
            if "Team" in names and "Pass rate" in names:
                col = {n: i for i, n in enumerate(names) if n}
            continue

        def get(name):
            i = col.get(name)
            return _num_cell(row[i]) if i is not None and i < len(row) else ""
        tm = get("Team").upper()
        if not tm or get("Locked"):
            continue
        out[tm] = {k: get(name) for name, k in TEAM_INPUTS}
    wb.close()
    return out


def sync_teams(year, week):
    """Teams tab -> data/team_adjust csv. The tab is the whole team sheet: rows with any number filled are
    written; locked games keep what the csv already had. -> number of teams with a line, or None."""
    edits = read_team_edits(year, week)
    if edits is None:
        return None
    path = team_adjust_path(year, week)
    old = {r["team"]: r for r in _read_csv(path)} if os.path.exists(path) else {}
    rows = {tm: r for tm, r in old.items() if tm not in edits}         # locked / not on the tab: kept
    for tm, e in edits.items():
        if any(e[k] for _, k in TEAM_INPUTS if k != "note"):
            rows[tm] = dict(team=tm, **e)
    fields = ["team"] + [k for _, k in TEAM_INPUTS]
    new = sorted(rows.values(), key=lambda r: r["team"])
    if [[r.get(k, "") for k in fields] for r in new] == \
            [[r.get(k, "") for k in fields] for r in sorted(old.values(), key=lambda r: r["team"])]:
        return len(new)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in fields} for r in new)
    desc = "; ".join(f"{r['team']} " + ", ".join(f"{n.lower()} {r.get(k)}" for n, k in TEAM_INPUTS
                                                  if k != "note" and r.get(k)) for r in new) or "none"
    print(f"  review workbook: Teams tab copied into the team sheet -- {desc}")
    return len(new)


def team_splits(year, week):
    """{team: dict} pass rate this season before `week`: overall, while TRAILING, while LEADING (by the score at
    the snap), and the average game pass rate as FAVOURITE / UNDERDOG (Vegas spread). 2026-12-03, Joe: "season
    avg for pass rate total, season avg when they were trailing and season avg when ahead ... underdogs and
    favorites". Play-by-play counted once per season into data/team_passrate_splits_<yr>.csv."""
    pbp = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse", f"pbp_{year}.csv")
    cache = os.path.join(DATA, f"team_passrate_splits_{year}.csv")
    if os.path.exists(pbp) and (not os.path.exists(cache) or os.path.getmtime(cache) < os.path.getmtime(pbp)):
        agg = {}
        with open(pbp, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("season_type") != "REG" or not r.get("posteam") or r.get("play_type") not in ("pass", "run"):
                    continue
                if r.get("two_point_attempt") == "1" or r.get("qb_kneel") == "1" or r.get("qb_spike") == "1":
                    continue
                try:
                    sd = float(r.get("score_differential") or 0)
                except ValueError:
                    sd = 0.0
                k = (r["posteam"], int(r["week"]))
                a = agg.setdefault(k, [0, 0, 0, 0, 0, 0])     # db/plays trailing, leading, tied
                i = 0 if sd < 0 else 2 if sd > 0 else 4
                a[i] += r.get("qb_dropback") == "1"
                a[i + 1] += 1
        with open(cache, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["team", "week", "db_trail", "plays_trail", "db_lead", "plays_lead", "db_tied", "plays_tied"])
            for (t, wk), a in sorted(agg.items()):
                w.writerow([t, wk] + a)
    out = {}
    for r in _read_csv(cache):
        if int(r["week"]) >= week:
            continue
        a = out.setdefault(r["team"], [0.0] * 6)
        for i, k in enumerate(("db_trail", "plays_trail", "db_lead", "plays_lead", "db_tied", "plays_tied")):
            a[i] += _num(r.get(k)) or 0.0
    spread, total = {}, {}
    for r in _read_csv(os.path.join(DATA, "games.csv")):
        if r.get("season") == str(year) and r.get("game_type") == "REG" and r.get("spread_line") not in ("", None):
            s_ = _num(r["spread_line"]) or 0.0
            spread[(r["home_team"], int(r["week"]))] = s_
            spread[(r["away_team"], int(r["week"]))] = -s_
            if r.get("total_line") not in ("", None):
                total[(r["home_team"], int(r["week"]))] = total[(r["away_team"], int(r["week"]))] = _num(r["total_line"])
    fav = {}
    plays = {}      # (team, key) -> [plays]: all / fav / dog / lo / mid / hi (Joe 2026-12-13: plays averages + splits)
    for r in _read_csv(os.path.join(DATA, f"team_weekly_{year}.csv")):
        wk = int(r["week"])
        if wk < week and _num(r.get("plays")):
            pl_ = _num(r["plays"])
            plays.setdefault((r["team"], "all"), []).append((wk, pl_))
            if (r["team"], wk) in spread:
                sp_ = spread[(r["team"], wk)]
                if sp_:
                    plays.setdefault((r["team"], "fav" if sp_ > 0 else "dog"), []).append((wk, pl_))
            t_ = total.get((r["team"], wk))
            if t_:
                plays.setdefault((r["team"], "lo" if t_ < 42 else "mid" if t_ < 47 else "hi"), []).append((wk, pl_))
        if wk >= week or (r["team"], wk) not in spread or not _num(r.get("plays")):
            continue
        key = "fav" if spread[(r["team"], wk)] > 0 else "dog" if spread[(r["team"], wk)] < 0 else None
        if key:
            fav.setdefault((r["team"], key), []).append((_num(r.get("dropbacks")) or 0.0) / _num(r["plays"]))
    res = {}
    for t in set(out) | {k[0] for k in fav}:
        a = out.get(t, [0.0] * 6)
        pct = lambda d, p: round(100 * d / p) if p else None
        g = lambda k: fav.get((t, k), [])
        res[t] = {"trail": pct(a[0], a[1]), "lead": pct(a[2], a[3]),
                  "fav": f"{round(100 * sum(g('fav')) / len(g('fav')))} ({len(g('fav'))})" if g("fav") else "",
                  "dog": f"{round(100 * sum(g('dog')) / len(g('dog')))} ({len(g('dog'))})" if g("dog") else ""}
        for k_ in ("all", "fav", "dog", "lo", "mid", "hi"):
            v_ = [x for _, x in plays.get((t, k_), [])]
            res[t]["pl_" + k_] = (round(sum(v_) / len(v_), 1) if k_ == "all" else
                                  f"{sum(v_) / len(v_):.0f} ({len(v_)})") if v_ else ""
        l3_ = [x for _, x in sorted(plays.get((t, "all"), []))[-3:]]
        res[t]["pl_l3"] = round(sum(l3_) / len(l3_), 1) if l3_ else ""
    return res


def write_teams(ws, year, week, order, games, now, sty):
    """The Teams tab: one row per team this week; green cells = the team sheet."""
    Font, PatternFill, Alignment, Border, Side = sty
    adj = {r["team"]: r for r in _read_csv(team_adjust_path(year, week))}
    try:
        import weather as W
        wx_ = W.load(year, week)          # (home team, week) -> forecast / actual row
    except Exception:
        wx_ = {}
    vol = {r["team"]: r for r in _read_csv(os.path.join(DATA, f"team_volume_{year}_wk{week:02d}.csv"))}
    season = {}
    std_ = {}
    for r in _read_csv(os.path.join(DATA, f"team_weekly_{year}.csv")):
        if int(r["week"]) < week:
            a_ = season.setdefault(r["team"], [0.0, 0.0])
            a_[0] += _num(r.get("dropbacks")) or 0.0
            a_[1] += _num(r.get("plays")) or 0.0
            t_ = std_.setdefault(r["team"], [0.0, 0.0])
            t_[0] += _num(r.get("pass_td")) or 0.0
            t_[1] += (_num(r.get("pass_td")) or 0.0) + (_num(r.get("rush_td")) or 0.0)
    try:
        splits = team_splits(year, week)
    except Exception as e:
        print(f"  (team pass-rate splits skipped: {type(e).__name__})")
        splits = {}
    BB, BF = Font(name="Arial", size=10, bold=True), Font(name="Arial", size=10)
    INPUT = PatternFill("solid", fgColor="E2EFDA")
    BOX = Border(*(Side(style="thin", color="A9D08E"),) * 4)
    LOCK = PatternFill("solid", fgColor="D9D9D9")
    ws.cell(1, 1, "TEAMS -- whole-team adjustments (the team sheet). Fill a green cell to REPLACE the model's "
                  "number for that team; leave blank for the model's.").font = Font(name="Arial", size=13, bold=True)
    lines = ("Pass rate: % of plays that are dropbacks (passes + sacks; QB scrambles count as runs) -- compare 'Season pass rate'. "
             "Plays: plays per game. QB run share: % of the team's runs the QB takes.",
             "QB own passing: % of the team's passing yards and catches built on THIS week's QB's own passing "
             "instead of what his receivers did with earlier QBs (model 25%; 100 = all him -- a new, better QB). "
             "WIND / RAIN: your read of the game's weather, replacing the forecast for BOTH teams (wind = mph at "
             "kickoff; rain = mm over the first 3 hours: light 1-2, steady 3-6, heavy 6+; 1 inch = 25 mm).",
             "Lines do NOT carry to next week -- each week's tab starts from that week's sheet. "
             "Model pass rate = where the projections END UP this week, after every adjustment (team history, QB style, "
             "game script, the expected-game cut to QB attempts, wind). A Pass rate you enter IS the final rate -- "
             "nothing moves it afterwards. "
             "Pass TD %: the share of the team's TDs that are PASSING TDs (75 = 75% passing) -- compare 'Season pass TD %' "
             "and 'Model pass TD %'; it is final, and the running backs / receivers split their side as before. "
             "Splits this season: pass rate while TRAILING / LEADING (score at the snap); average game pass rate "
             "as FAVOURITE / UNDERDOG (games in brackets). PLAYS this season: average, last 3 games, as favourite / "
             "underdog, and by the game's Vegas total (under 42 / 42-46.5 / 47+), games in brackets.")
    for i, t in enumerate(lines):
        ws.cell(2 + i, 1, t).font = BF
    hdr = ["Team", "Opp", "Pass rate", "Plays", "QB run share", "QB own passing", "Pass TD %", "Wind (mph)", "Rain (mm)",
           "Note", "Forecast (wind / rain)", "Season pass rate", "Model pass rate", "Season pass TD %", "Model pass TD %",
           "Trailing", "Leading", "As favorite", "As underdog", "Plays (season)", "Plays last 3", "Plays as fav",
           "Plays as dog", "Plays total <42", "Plays total 42-46.5", "Plays total 47+", "Model plays", "Model pass att",
           "Model runs", "Locked"]
    HR = 6
    for j, h in enumerate(hdr, 1):
        c = ws.cell(HR, j, h)
        c.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="375623" if h in [n for n, _ in TEAM_INPUTS] else "1F3864")
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for i, tm in enumerate(order):
        r = HR + 1 + i
        gm = games[tm]
        locked = bool(gm["kickoff"] and gm["kickoff"] <= now)
        a_ = adj.get(tm, {})
        v_ = vol.get(tm, {})
        sp = season.get(tm)
        w_ = wx_.get((tm, week)) or wx_.get((gm.get("opp", ""), week))
        fc_ = (f"{_num(w_.get('wind')):.0f} mph / {_num(w_.get('rain_mm')) or 0:.1f} mm"
               if w_ and _num(w_.get("wind")) is not None else ("indoors" if not w_ else ""))
        vals = [tm, gm.get("opp", "")] + [_sheet_num_safe(a_.get(k, "")) for _, k in TEAM_INPUTS] + [fc_,
            round(100 * sp[0] / sp[1]) if sp and sp[1] else None,
            # the model's own pass rate THIS week (2026-12-03, Joe: "is the season pass rate ... the one being used"):
            # as DROPBACKS (pass attempts + sacks + scrambles), the same measure as the season column: projected
            # attempts / .885 (2026 league: 6.6% of dropbacks are sacks, 4.9% scrambles). Counting a running
            # QB's scrambles as runs showed WAS at 49 vs 57 (2026-12-03).
            # FINAL (2026-12-09, Joe: Goff's expected-game cut was listed nowhere): the QBs' attempts after every
            # cut, against the team's runs. Was attempts / .885 / plays, which counted scrambles as passes and read
            # before the cut -- DET showed 69 for a game projected at 60.
            _final_rate(v_),
            # passing share of the team's offensive TDs: this season / the model this week (2026-12-10)
            round(100 * std_[tm][0] / std_[tm][1]) if std_.get(tm) and std_[tm][1] else None,
            round(100 * _num(v_.get("pass_td")) / (_num(v_.get("pass_td")) + _num(v_.get("rush_td"))
                                                    + _num(v_.get("qb_rush_td"))))
            if v_.get("pass_td") and _num(v_.get("pass_td")) + _num(v_.get("rush_td")) else None,
            (splits.get(tm) or {}).get("trail"), (splits.get(tm) or {}).get("lead"),
            (splits.get(tm) or {}).get("fav", ""), (splits.get(tm) or {}).get("dog", ""),
            *[(splits.get(tm) or {}).get(k_, "") for k_ in ("pl_all", "pl_l3", "pl_fav", "pl_dog", "pl_lo", "pl_mid",
                                                             "pl_hi")],
            round(_num(v_.get("plays")), 1) if v_.get("plays") else None,
            round(_num(v_.get("qb_pass_att")) or _num(v_.get("pass_att")), 1) if v_.get("pass_att") else None,
            round(_num(v_.get("nonqb_rush")) + _num(v_.get("qb_rush")), 1) if v_.get("plays") else None,
            "yes" if locked else ""]
        for j, x in enumerate(vals, 1):
            c = ws.cell(r, j, x)
            c.font = BB if j == 1 else BF
            if locked:
                c.fill = LOCK
            elif hdr[j - 1] in [n for n, _ in TEAM_INPUTS]:
                c.fill, c.border = INPUT, BOX
    from openpyxl.utils import get_column_letter
    for i_, wd in enumerate((7, 6, 10, 8, 11, 13, 10, 10, 10, 50, 16, 11, 11, 11, 11, 9, 9, 11, 11,
                             10, 10, 10, 10, 10, 11, 10, 10, 11, 10, 7), 1):
        col = get_column_letter(i_)
        ws.column_dimensions[col].width = wd
    ws.freeze_panes = ws.cell(HR + 1, 2)
    ws.sheet_properties.tabColor = "375623"


# LOOK AT / SEASON AVG / LAST 4 AVG columns (2026-12-29, Joe: "hard for me to make calls when I don't have those kinds of stats in front of me ...
# a reference might be helpful to make better decisions on the tweaks"; "put it on the team
# tab"). Read only. A number is marked only when consensus AND his season average are both on the same side of
# ours by the gap below, and only for the kinds of gap that held up in 2026 weeks 5-16 (ours -> real): RB TDs low .47 -> .54,
# high .70 -> .59; WR TDs low .33 -> .42, high .39 -> .32; TE TDs high .41 -> .16; RB carries low 12.1 -> 13.2, high 15.5 ->
# 14.8; RB targets low 2.8 -> 4.0, high 4.4 -> 3.1; WR targets high 7.4 -> 5.7; TE targets high 6.6 -> 5.6. NOT marked: WR
# targets low (6.4 -> 5.7) and TE TDs low (.21 -> .08) went the other way. Nothing here feeds the model.
REF_GAP = {"TDs": 0.10, "Carries": 1.0, "Targets": 0.7}
REF_MARK = {("RB", "TDs"): "LH", ("WR", "TDs"): "LH", ("TE", "TDs"): "H", ("RB", "Carries"): "LH", ("RB", "Targets"): "LH",
            ("WR", "Targets"): "H", ("TE", "Targets"): "H"}
REF_PTS = {"TDs": 6.0, "Carries": 0.6, "Targets": 1.0}       # rough points per unit, only to order the list
REF_MIN = 4.0                                                # half-PPR points (ours or consensus) to be marked


def ref_mark(pos, stat, ours, cons, season):
    """'LOW' / 'HIGH' if our number is worth a look, else ''."""
    if None in (ours, cons, season):
        return ""
    g_, how_ = REF_GAP[stat], REF_MARK.get((pos, stat), "")
    if "L" in how_ and cons - ours >= g_ - 1e-9 and season - ours >= g_ - 1e-9:
        return "LOW"
    if "H" in how_ and ours - cons >= g_ - 1e-9 and ours - season >= g_ - 1e-9:
        return "HIGH"
    return ""


def ref_looks(q, c, h):
    """[(stat, 'LOW' / 'HIGH', ours, consensus, season average, last 4)] worth a look for one player: q his projection,
    c his consensus line ({} = none), h his games this season (4+ needed)."""
    pos, out = q.get("pos"), []
    pts = max(_num(x) or 0.0 for x in (q.get("half_ppr"), c.get("Fantasy Points (Half-PPR)"), c.get("Fantasy Points (Half)")))
    if pos not in ("RB", "WR", "TE") or not c or len(h) < 4 or pts < REF_MIN:
        return out
    f_ = lambda r, ks: sum(_num(r.get(k)) or 0.0 for k in ks)
    for stat, a, b, k in (("TDs", ("rush_td", "rec_td"), ("Rush TD", "Rec TD"), ("rushing_tds", "receiving_tds")),
                          ("Carries", ("rush_att",), ("Rush Att",), ("carries",)), ("Targets", ("targets",), ("Targets",), ("targets",))):
        v = (f_(q, a), f_(c, b), sum(f_(r, k) for r in h) / len(h), sum(f_(r, k) for r in h[-4:]) / len(h[-4:]))
        m = ref_mark(pos, stat, *v[:3])
        if m:
            out.append((stat, m) + v)
    return out


# stats side by side, the same lines in Ours / consensus, Season avg and Last 4 avg (2026-12-29, Joe: "make it so the row is
# not as tall": a QB was 10 lines, now 4)
BOX_LINES = {"QB": (("att", "cmp"), ("cmp%", "yds"), ("TD", "INT"), ("car", "ryds", "rTD")), "RB": (("car", "ryds"), ("tgt", "rec"), ("TD",)),
             "WR": (("tgt", "rec"), ("yds", "TD")), "TE": (("tgt", "rec"), ("yds", "TD"))}


def stat_box(pos, texts):
    """{stat: text} -> the cell: 'att 34.4 · cmp 22.1' lines, laid out by BOX_LINES."""
    return "\n".join(" · ".join(f"{k} {texts[k]}" for k in line) for line in BOX_LINES[pos])


def hist_box(pos, games, want=None):
    """His averages a game over `games`, laid out like the Ours / consensus cell. The number of games is added at the end
    (with `want`: only when there are fewer than that)."""
    if not games:
        return ""
    t = lambda *k: sum(_num(g.get(x)) or 0.0 for g in games for x in k)
    a, n = (lambda *k: t(*k) / len(games)), len(games)
    if pos == "QB":
        parts = [("att", a("attempts"), 1), ("cmp", a("completions"), 1),
                 ("cmp%", 100 * t("completions") / t("attempts") if t("attempts") else 0.0, 1), ("yds", a("passing_yards"), 1),
                 ("TD", a("passing_tds"), 2), ("INT", a("passing_interceptions"), 2), ("car", a("carries"), 1),
                 ("ryds", a("rushing_yards"), 1), ("rTD", a("rushing_tds"), 2)]
    elif pos == "RB":
        parts = [("car", a("carries"), 1), ("ryds", a("rushing_yards"), 1), ("tgt", a("targets"), 1), ("rec", a("receptions"), 1),
                 ("TD", a("rushing_tds", "receiving_tds"), 2)]
    else:
        parts = [("tgt", a("targets"), 1), ("rec", a("receptions"), 1), ("yds", a("receiving_yards"), 1), ("TD", a("receiving_tds"), 2)]
    fmt = lambda x, nd: f"{x:.{nd}f}".lstrip("0") if nd == 2 and x < 1 else f"{x:.{nd}f}"
    return stat_box(pos, {k: fmt(v, nd) for k, v, nd in parts}) + ("" if want and n >= want else f"  ({n} g)")


def _sheet_num_safe(x):
    try:
        return _sheet_num(str(x).strip())
    except Exception:
        return x or None


def sync(year, week):
    """Copy calls changed in the workbook into the CSV sheet. -> number copied
    (0 if no workbook or nothing changed), None if it could not be done.
    REVIEW_SYNCED=1 in the environment: the caller already synced (rerun.py /
    lock.py, before projecting every version AT ONCE) -- skip, so parallel runs
    never write the sheet together."""
    if os.environ.get("REVIEW_SYNCED") == "1":
        return 0
    # calls made on the Google Sheet (calls_gsheet.py, from week 13 of 2026): sheet -> workbook first
    import calls_gsheet
    calls_gsheet.pull(year, week)
    n = _sync(year, week)
    if n is not None:
        calls_gsheet.after_sync(year, week)
    return n


def _sync(year, week):
    if not os.path.exists(book_path(year, week)):
        return 0
    edits = read_edits(year, week)
    if edits is None:
        return None
    sync_teams(year, week)
    sp = state_path(year, week)
    state = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
    no_note = {pid for pid, e in edits.items() if "note" not in e}      # notes stay as they are on the CSV
    for pid in no_note:
        edits[pid]["note"] = _edit_tuple(state.get(pid))[EDIT_KEYS.index("note")]
    changed = {pid: e for pid, e in edits.items() if _edit_tuple(state.get(pid)) != _edit_tuple(e)}
    if not changed:
        return 0
    path = sheet_path(year, week)
    rows, fields = [], ["player_id", "player", "pos", "team", "injury", "practice", "source",
                        "proj", "decision", "role", "rush", "ypc", "ptd", "ppct", "tgt", "tds", "cpct", "ints", "ycmp", "note"]
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rd = csv.DictReader(fh)
            fields = list(rd.fieldnames or fields)
            rows = list(rd)
    for col in ("decision", "note", "role", "rush", "ypc", "ptd", "ppct", "tgt", "tds", "cpct", "ints", "ycmp"):
        if col not in fields:
            fields.insert(fields.index("note") if col != "note" and "note" in fields else len(fields), col)
    by_pid = {r.get("player_id"): r for r in rows if r.get("player_id")}
    for pid, e in changed.items():
        r = by_pid.get(pid)
        if r is None:                        # a player not on the sheet yet: a manual row
            r = {k: "" for k in fields}
            r.update(player_id=pid, player=e["player"], pos=e["pos"], team=e["team"], source="manual")
            rows.append(r)
            by_pid[pid] = r
        for k in EDIT_KEYS:
            if k != "note" or pid not in no_note:
                r[SHEET_COLS[k]] = e[k]
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in fields} for r in rows)
    try:
        os.replace(tmp, path)
    except PermissionError:
        os.remove(tmp)
        print(f"  !! {os.path.basename(path)} is open (Excel?) -- workbook calls NOT copied in; close it")
        return None
    for pid, e in changed.items():
        state[pid] = list(_edit_tuple(e))
    with open(sp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    names = ", ".join(f"{e['player']} {_describe(e)}" for e in changed.values())
    print(f"  review workbook: {len(changed)} change(s) copied into the sheet -- {names}")
    return len(changed)


# ------------------------------------------------------------------ build

def _read_csv(path, enc="utf-8"):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding=enc) as fh:
        return list(csv.DictReader(fh))


def exlist_rows(year, week):
    """This week's exception list as the last live run wrote it (project.py EXLIST)."""
    return _read_csv(os.path.join(DATA, f"exlist_{year}_wk{week:02d}.csv"))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _usage(r):
    """The number a role is ranked by: pass attempts (QB), carries + targets
    (RB), targets (WR/TE) -- as project.role_multipliers ranks them."""
    if not r:
        return 0.0
    if r["pos"] == "QB":
        return _num(r.get("pass_att")) or 0.0
    t = _num(r.get("targets")) or 0.0
    return t + ((_num(r.get("rush_att")) or 0.0) if r["pos"] == "RB" else 0.0)


def _games(year, week):
    """team -> {opp, home, kickoff (datetime), label, vegas}."""
    out = {}
    for g in _read_csv(os.path.join(DATA, "games.csv")):
        if g["season"] != str(year) or g["week"] != str(week):
            continue
        try:
            ko = datetime.datetime.strptime(f"{g['gameday']} {g['gametime']}", "%Y-%m-%d %H:%M")
        except ValueError:
            ko = None
        sp, tot = _num(g.get("spread_line")), _num(g.get("total_line"))
        for tm, opp, home in ((g["home_team"], g["away_team"], True), (g["away_team"], g["home_team"], False)):
            vegas = ""
            if sp is not None and tot is not None:
                mine = tot / 2 + (sp / 2 if home else -sp / 2)
                line = -sp if home else sp
                vegas = f"Vegas: {tm} {line:+g}, total {tot:g}, implied {mine:.1f}"
            when = (f"{g.get('weekday', '')[:3]} {ko:%m/%d} {ko:%I:%M %p}".replace(" 0", " ") + " ET") if ko else ""
            out[tm] = {"opp": opp, "home": home, "kickoff": ko, "vegas": vegas,
                       "label": f"{tm} {'vs' if home else '@'} {opp} -- {when}"}
    return out


def _weather_notes(year, week):
    """team -> 'weather (forecast 12-05 09:10): 38F, wind 11 mph (gusts 19), rain 4.7 mm -> model: passing yds -5%, ...'
    2026-12-05, Joe: "can we put the weather forecast on the top of each team as information for me to have".
    The cuts are the model's adopted weather rules (project.py WX_CUTS x WX_SCALE, WIND_PASS_PENALTY, RAIN_CUTS x
    RAIN_SCALE), summed the way the model applies them."""
    try:
        import weather as W
        import project as P
        wx = W.load(year, week)
    except Exception:
        return {}
    out = {}
    adj = {r_["team"]: r_ for r_ in _read_csv(team_adjust_path(year, week))}
    for g in _read_csv(os.path.join(DATA, "games.csv")):
        if g["season"] != str(year) or g["week"] != str(week):
            continue
        roof = (g.get("roof") or "").lower()
        r = wx.get((g["home_team"], week))
        mine = [a for a in (adj.get(g["home_team"]), adj.get(g["away_team"])) if a and (a.get("wind") or a.get("rain"))]
        if mine and r is not None:
            r = dict(r)
            if mine[0].get("wind"):
                r["wind"] = mine[0]["wind"]
            if mine[0].get("rain"):
                r["rain_mm"] = mine[0]["rain"]
            r["source"] = "your call"
        if roof in ("dome", "closed"):
            txt = "weather: indoors (dome)"
        elif r is None:
            txt = ("weather: retractable roof (counted as closed)" if g.get("stadium_id") in W.RETRACTABLE
                   else "weather: no forecast yet")
        else:
            f = lambda k: _num(r.get(k))
            wind, gust, temp, rain, snow = f("wind"), f("gust"), f("temp"), f("rain_mm"), f("snow_cm")
            src = (r.get("source") or "").split()
            when = (f"forecast {' '.join(src[-2:])}" if src and src[0] == "forecast"
                    else "YOUR CALL (Teams tab)" if r.get("source") == "your call" else "actual")
            bits = []
            if temp is not None:
                bits.append(f"{temp:.0f}F")
            if wind is not None:
                bits.append(f"wind {wind:.0f} mph" + (f" (gusts {gust:.0f})" if gust else ""))
            bits.append(f"rain {rain:.1f} mm" if rain else "no rain")
            if snow:
                bits.append(f"snow {snow:.1f} cm")
            py = ry = td = 0.0
            rate = 0.0
            if (r.get("source") or "").startswith("forecast"):
                wind_e, rain_e, _ = W.early_scale(r)      # days before the game: scaled down (weather.py EARLY_SCALE)
                if rain:                                  # the model reads forecast rain on the measured scale
                    rain_m = rain * (P.RAIN_FCST_MULT if rain_e is None else rain_e)
                    bits[bits.index(f"rain {rain:.1f} mm")] += f" (counted as {rain_m:.1f})"
                    rain = rain_m
                if wind is not None and wind_e is not None and round(wind_e) < round(wind):
                    i_ = next(i for i, b in enumerate(bits) if b.startswith("wind "))
                    bits[i_] += f" (counted as {wind_e:.0f}, early forecast)"
                    wind = wind_e
            if wind is not None and wind >= 20 and P.WIND20_YDS:
                py += P.WIND20_YDS
            elif wind is not None and wind >= 15:
                py += P.WX_SCALE * P.WX_CUTS["wind15"]
            elif wind is not None and wind >= 10:
                py += P.WX_SCALE * P.WX_CUTS["wind10"]
            if temp is not None and temp < 40:
                py += P.WX_SCALE * P.WX_CUTS["cold"]
            if rain and P.RAIN_SCALE:
                tier = max((t for t in P.RAIN_CUTS if rain >= t), default=None)
                if tier is not None:
                    a, b, c = P.RAIN_CUTS[tier]
                    py += P.RAIN_SCALE * a; ry += P.RAIN_SCALE * b; td += P.RAIN_SCALE * c
            if wind is not None and wind >= P.WIND_THRESHOLD:
                rate += P.WIND_PASS_PENALTY
            if wind is not None and wind >= 20 and P.WIND20_RATE:
                rate += P.WIND20_RATE
            if rain and P.RAIN_RATE and rain >= P.RAIN_RATE[0]:
                rate += P.RAIN_RATE[1]
            cuts = [f"passing yds -{100 * py:.0f}%" if py else "",
                    f"pass rate -{100 * rate:.1f} pts" if rate else "",
                    f"rushing yds -{100 * ry:.0f}%" if ry else "", f"TDs -{100 * td:.0f}%" if td else ""]
            cuts = [c for c in cuts if c]
            txt = (f"weather ({when}): " + ", ".join(bits)
                   + ("  ->  model: " + ", ".join(cuts) if cuts else "  ->  no weather cut"))
        out[g["home_team"]] = out[g["away_team"]] = txt
    return out


def _game_stats(year):
    """(player_id, week) -> his box score line (2026-12-25, Joe: "last 3 games ... TDs split between rush/rec, more
    broken down passing stats too")."""
    return {(r["player_id"], int(r["week"])): r
            for r in _read_csv(os.path.join(DATA, f"stats_player_week_{year}.csv")) if r.get("season_type", "REG") == "REG"}


def _last_games(log_rows, pid, week, n=3, box=None):
    mine = sorted((x for x in log_rows if x["player_id"] == pid and int(x["week"]) < week),
                  key=lambda x: int(x["week"]))[-n:]
    parts = []
    for x in mine:
        bits = []
        if x["report_status"]:
            bits.append(x["report_status"][0] + (f" {x['injury'].lower()}" if x["injury"] else ""))
        if x["practice"]:
            bits.append(x["practice"])
        if x["snaps"]:
            use = [x["snaps"] + " snaps"]
            b_ = (box or {}).get((pid, int(x["week"])), {})
            i_ = lambda k: int(_num(b_.get(k)) or 0)
            if x["pos"] == "QB" and i_("attempts"):      # not a receiver's trick-play throw
                use += [f"{i_('completions')}/{i_('attempts')} ({100 * i_('completions') / i_('attempts'):.0f}%)",
                        f"{i_('passing_yards')} yds", f"{i_('passing_tds')} pass TD", f"{i_('passing_interceptions')} INT"]
            if x["targets"] not in ("", "0"):
                use.append(f"{x['targets']} tgt")
            if x["carries"] not in ("", "0"):
                use.append(f"{x['carries']} car")
            use += [f"{i_(k)} {lab}" for k, lab in (("rushing_tds", "rush TD"), ("receiving_tds", "rec TD")) if i_(k)]
            use.append(f"{x['points']} pts")
            bits.append(", ".join(use))
        else:
            bits.append("did not play")
        if x["left_early"]:
            bits.append("LEFT EARLY")
        if x["sheet_call"]:
            bits.append(f"you: {x['sheet_call']}")
        parts.append(f"wk{x['week']}: " + ", ".join(bits))
    return " | ".join(parts)


def _news(year, days=5):
    """pid -> 'MM-DD HH:MM [TAGS] headline' (newest two, last `days` days)."""
    cutoff = (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    by = collections.defaultdict(list)
    for r in _read_csv(os.path.join(DATA, f"news_{year}.csv")):
        if r.get("player_id") and r.get("published", "") >= cutoff:
            by[r["player_id"]].append(r)
    return {pid: " | ".join(f"{r['published'][5:16]} " + (f"[{r['tags']}] " if r.get("tags") else "")
                            + r["headline"]
                            for r in sorted(v, key=lambda r: r["published"], reverse=True)[:2])
            for pid, v in by.items()}


# ------------------------------------------------------------------ the Key tab

HEADER_TIPS = {   # hover notes on the fill-in headers
    "Your role": "Move a player to a slot on his team: QB1-3, RB1-5, WR1-6, TE1-3. "
                 "Blank = the model's order. Full list: Key tab.",
    "Call": "Plays or not, and how much: OUT, PLAY, FULL, SPLIT, EVEN, START, LIMITED, "
            "a % like 80, '85 only', 'chance 50'. Full list: Key tab.",
    "Set carries": "QB / RB: how many times he RUNS the ball -- e.g. 6 for a QB, 16 for a back. The difference comes "
                   "out of (or goes back to) the team's other backs. Targets and catches unchanged. Blank = the model's.",
    "Set targets": "RB / WR / TE: his TARGETS -- e.g. 7. The difference comes out of (or goes back to) his teammates' "
                   "targets, so the team's passing stays the same. Carries unchanged. Blank = the model's.",
    "Set TDs": "QB: his RUSHING TDs only -- e.g. 0.5; his backs absorb the difference (passing TDs: QB pass TDs cell). "
               "RB / WR / TE: his TOTAL TDs (rushing + receiving) -- e.g. 0.3. His rushing and receiving TDs move "
               "together; teammates absorb the difference so the team's TDs (and his QB's passing TDs) stay the same. "
               "Volume and yards unchanged. Blank = the model's.",
    "Yds per carry / catch": "QB / RB: his rushing YARDS PER CARRY -- e.g. 5. WR / TE: his YARDS PER CATCH -- e.g. 13; the "
                             "other pass catchers give up or take the yards, so his QB's yards stay the same. Blank = the model's. Does not change how often he runs or catches, or his TDs.",
    "QB pass TDs": "QBs only. His PASSING TDs -- e.g. 1.5. Blank = the model's. The change goes to his "
                   "receivers (WR / TE / RB) by their projected receiving TDs; rushing TDs unchanged.",
    "QB passing %": "QBs only. His PASSING YARDS AND TDs as a % of the model's -- 115 = 15% more, 85 = 15% "
                    "less. His receivers' yards and TDs move with it. Attempts and rushing unchanged.",
    "QB comp %": "QBs only. His COMPLETION % -- e.g. 65. Blank = the model's. His receivers' catches move with it; "
                 "yards, TDs, attempts and targets unchanged.",
    "QB yds/comp": "QBs only. His passing YARDS PER COMPLETION -- e.g. 11. Blank = the model's. His receivers' yards move "
                   "with it; completions, catches, TDs and attempts unchanged.",
    "QB INTs": "QBs only. His INTERCEPTIONS -- e.g. 0.6. Blank = the model's. Changes only his own line.",
}
KEY_FILL_IN = [   # (column, what to type, what it does, example)
    ("Your role", "QB1-QB3, RB1-RB5, WR1-WR6, TE1-TE3",
     "Puts him in that slot on his team. He gets the work the model projects for that slot -- or, moved UP, "
     "his own normal workload from games with the players above him playing, if that is more. Everyone else "
     "at his position shifts down a slot. QB1 = he starts.",
     "RB1 on the backup when the starter is out"),
    ("Call", "a word or number from the CALLS list below",
     "Whether he plays, and how much of his usual work he gets.", "OUT  /  80  /  START"),
    ("Set carries", "a number -- QB or RB rows",
     "How many times he RUNS the ball. The difference comes out of (or goes back to) the team's other backs. His "
     "rushing yards and TDs follow his carries. His targets and catches do NOT change. Blank = the model's number. "
     "Use it to move only the RUSHING work (e.g. a FULL starter whose backup still has too many carries).",
     "6  =  six runs (QB);  16  =  16 carries (RB)"),
    ("Set targets", "a number -- RB, WR or TE rows",
     "How many TARGETS he gets. The difference comes out of (or goes back to) his teammates' targets (backs, "
     "receivers, tight ends) in proportion, so the team's passing -- and his QB's line -- stays the same. His "
     "catches, yards and TDs follow his own rates. His carries do NOT change. Blank = the model's number.",
     "7  =  seven targets"),
    ("Set TDs", "a number -- any row",
     "QB: his RUSHING TDs only. His running backs' rushing TDs take or give back the difference; his carries, rushing "
     "yards and passing TDs do not change (passing TDs have their own cell, QB pass TDs). RB / WR / TE: His TOTAL TOUCHDOWNS (rushing + receiving) -- the expected number, so 0.3 = about a 1-in-4 chance he scores. His "
     "rushing and receiving TDs move in proportion. Teammates take or give back the difference (backs for rushing "
     "TDs; backs, receivers and tight ends for receiving TDs), so the team's TDs and his QB's passing TDs stay the "
     "same. Carries, targets and yards do not change. Blank = the model's number.",
     "0.3  =  0.3 TDs (Marks-type back who rarely scores)"),
    ("Yds per carry / catch", "a number -- QB, RB, WR or TE rows",
     "QB / RB: his rushing YARDS PER CARRY. WR / TE: his YARDS PER CATCH. Changes his yards only -- not how "
     "often he runs or catches (Set carries / Set targets / Call do that) and not his TDs. WR / TE: the other pass "
     "catchers give up or take the difference, so his QB's yards stay the same (QB yds/comp moves those). Blank = the model's.",
     "5  =  5 yards a run (QB / RB);  13  =  13 yards a catch (WR / TE)"),
    ("QB pass TDs", "a number -- QB rows only",
     "His PASSING TDs. The difference goes to his receivers -- WRs, TEs and backs -- in proportion to the "
     "receiving TDs the model already projects for each (so his red-zone targets get the most). Rushing TDs "
     "and his yards do not change. Blank = the model's number.",
     "1.5  =  a TD and a half"),
    ("QB passing %", "a % -- QB rows only",
     "His PASSING YARDS AND TDs as a % of the model's (100 = the model). The change goes to his receivers' "
     "receiving yards and TDs, each by his share. Attempts, completions and rushing do not change. If QB pass "
     "TDs is also filled, that sets his TDs after this.", "115  =  15% more passing"),
    ("QB comp %", "a % -- QB rows only",
     "His COMPLETION %. His completions become his attempts x this, and his receivers' catches move with them (never "
     "more than their targets). Yards, TDs, attempts and targets do not change -- use QB passing % for yards. "
     "Blank = the model's.", "65  =  completes 65% of his passes"),
    ("QB yds/comp", "a number, 5 to 20 -- QB rows only",
     "His passing YARDS PER COMPLETION. His yards become his completions x this, and his receivers' yards move with "
     "them, each by his share. Completions, catches, TDs and attempts do not change. Blank = the model's.",
     "11  =  11 yards a completion"),
    ("QB INTs", "a number -- QB rows only",
     "His INTERCEPTIONS (2 points off each). Nothing else changes. Blank = the model's.", "0.6  =  0.6 interceptions"),
    ("Teams tab: Wind (mph) / Rain (mm)", "a number",
     "Your read of the game's weather (e.g. a pregame weather update) -- replaces the forecast for BOTH teams in "
     "that game; the model's wind and rain cuts then run on your numbers. Wind = sustained mph at kickoff. Rain = "
     "mm over the game's first 3 hours (light 1-2, steady 3-6, heavy 6+; 1 inch = 25 mm). Blank = the forecast.",
     "TEN: wind 12, rain 2"),
    ("Teams tab: Pass rate / Plays / QB run share / QB own passing", "a number (60 = 60%)",
     "Replaces the model's number for the WHOLE team (the team sheet). QB own passing = how much of the "
     "team's passing yards and catches come from this week's QB's own passing (model 25%) -- 100 for a new, "
     "better QB whose receivers' numbers were earned with worse ones. Blank = the model's. Weekly: nothing "
     "carries over.", "MIN: pass rate 60, QB own passing 100 (Cousins)"),
]
KEY_CALLS = [     # (type this in Call, what it does)
    ("(blank)  or  PLAY", "Plays normally -- no change."),
    ("OUT", "Won't play. His work goes to his teammates."),
    ("LIMITED", "Plays at 60% of his usual work; the other 40% goes to his teammates."),
    ("FULL", "Plays, full go. Any recent game he LEFT hurt is thrown out of his history. A back returning "
             "from 2+ missed games gets his full lead-back job back."),
    ("SPLIT", "A back returning from injury: his backups KEEP the share they earned while he was out. "
              "It does NOT mean 50/50 -- that is EVEN."),
    ("EVEN", "Everyone marked EVEN at one position on a team splits their combined work equally (two backs = "
             "50/50). Each keeps his own yards per touch."),
    ("START", "This QB starts; the others become backups. Nobody has to be marked OUT."),
    ("a number:  80  or  150", "80 = 80% of his usual work, the rest to teammates. 150 = 50% more, taken "
                               "from teammates. On a QB, a number under 100 = the CHANCE HE STARTS "
                               "(blended with his backup)."),
    ("85 only", "His own line x 85%, teammates unchanged -- eased in, and nobody picks up the missing work."),
    ("chance 50", "50% chance he plays. His teammates' numbers blend both cases; HIS number is what he "
                  "scores if he plays."),
    ("rush 6  /  ypc 7  (old way)", "Still works typed in Call, same as the QB cells: 'rush 6' = 6 CARRIES, "
                                    "'ypc 7' = 7 YARDS PER CARRY, 'rush 6 ypc 7' = both. If the QB cells are "
                                    "filled too, they win."),
]
KEY_INFO = [      # the read-only columns
    ("Model role", "Where the model ranks him at his position on his team (RB1 = most work). OUT = on the roster but the "
                   "model gives him nothing (inactive, reserve, buried); Status says why. PLAY in Call turns him on."),
    ("Status / Practice", "Official injury report and practice (days in brackets); otherwise his "
                                   "roster status or Sleeper's tag."),
    ("Model pts", "Half-PPR points from the model alone -- none of your calls."),
    ("With calls", "Half-PPR points with ALL your calls in (his and his teammates')."),
    ("Consensus / ETR", "The sites' half-PPR projections, to compare."),
    ("Look at", "Our number looks low (blue) or high (orange): consensus AND his season average are both on that side of it. In "
                "2026 the real number usually landed part of the way there. Only gaps that held up are marked -- WR targets that "
                "look low and a big TD average by itself did not. It changes nothing by itself."),
    ("Ours / consensus", "Our projected stats next to the sites' average."),
    ("Season avg / Last 4 avg", "What he has really averaged a game, laid out like Ours / consensus."),
    ("Last 3 games", "His last three games: injury, practice, snaps, left early."),
    ("Note / news", "Automatic notes (e.g. ESPN status) and the latest news about him."),
]


def write_key(ws, Font, PatternFill, Alignment):
    """The Key tab: every fill-in column and every call, in plain words."""
    title = Font(name="Arial", size=14, bold=True)
    sec = Font(name="Arial", size=12, bold=True)
    head, hfill = Font(name="Arial", bold=True, color="FFFFFF"), PatternFill("solid", fgColor="375623")
    bold, body = Font(name="Arial", size=10, bold=True), Font(name="Arial", size=10)
    green = PatternFill("solid", fgColor="E2EFDA")
    wrap = Alignment(wrap_text=True, vertical="top")
    ws.cell(1, 1, "KEY -- what you can fill in, and what it does").font = title
    ws.cell(2, 1, "Fill in the GREEN cells on the team tabs. Save, close the workbook, then run "
                  "'Rerun projections.bat'. Edits on this tab are ignored.").font = body
    r = 4

    def table(r, label, heads, rows, fill_first=False):
        ws.cell(r, 1, label).font = sec
        r += 1
        for i, h in enumerate(heads, start=1):
            c = ws.cell(r, i, h)
            c.font, c.fill, c.alignment = head, hfill, wrap
        r += 1
        for vals in rows:
            for i, v in enumerate(vals, start=1):
                c = ws.cell(r, i, v)
                c.font, c.alignment = bold if i == 1 else body, wrap
                if i == 1 and fill_first:
                    c.fill = green
            r += 1
        return r + 1

    r = table(r, "THE GREEN CELLS", ["Column", "What to type", "What it does", "Example"],
              [((f"{SHORT_HEADERS[x[0]]}  ({x[0]})" if x[0] in SHORT_HEADERS else x[0]),) + tuple(x[1:]) for x in KEY_FILL_IN], True)
    r = table(r, "CALLS  (the Call column)", ["Type this", "What it does"], KEY_CALLS, True)
    r = table(r, "THE OTHER COLUMNS  (information only)", ["Column", "What it shows"], KEY_INFO)
    ws.cell(r, 1, "TAB COLOURS").font = sec
    for i, line in enumerate(("orange = a listed player with no call yet",
                              "blue = calls made",
                              "grey = the game has started (locked -- edits there are ignored)"), start=1):
        ws.cell(r + i, 1, line).font = body
    r += i + 2
    ws.cell(r, 1, "BIG GAPS (Calls tab)").font = sec
    for i, line in enumerate((
            "Players we have 3+ points away from the consensus (and from ETR when it has him), with why: "
            "our targets / carries / team volume against theirs.",
            "Nothing to fill in there. Keep it if it is our read; if not, make a call on his team tab "
            "(a role, or a number in Call).",
            "Often the consensus is just behind on news (a new starter, an OUT) -- those are easy to keep."), start=1):
        ws.cell(r + i, 1, line).font = body
    for col, wd in zip("ABCD", (26, 30, 90, 30)):
        ws.column_dimensions[col].width = wd
    ws.sheet_properties.tabColor = "375623"


def build(year, week, run_model=True):
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    import audit_vs_sources as A
    import availability
    import read_review

    path = book_path(year, week)
    if os.path.exists(path):
        try:
            open(path, "r+b").close()
        except PermissionError:
            sys.exit(f"  WORKBOOK NOT REBUILT -- {os.path.basename(path)} is open in Excel. "
                     f"Save and close it, then run again.")
    synced = sync(year, week)
    if synced is None:
        sys.exit("  WORKBOOK NOT REBUILT -- its edits could not be copied into the sheet (above)")
    w2 = f"{week:02d}"
    base_p = os.path.join(DATA, f"projections_{year}_wk{w2}_nocalls.csv")
    if run_model:
        r = subprocess.run([sys.executable, os.path.join(HERE, "project.py"), "--year", str(year),
                            "--week", str(week), "--live", "--ignore-sheet", "--out", base_p],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print((r.stderr.strip().splitlines() or ["?"])[-1])
            sys.exit("  model-only projection failed")
    proj = {r["player_id"]: r for r in _read_csv(os.path.join(DATA, f"projections_{year}_wk{w2}.csv"))}
    base = {r["player_id"]: r for r in _read_csv(base_p)}
    sheet = _read_csv(sheet_path(year, week), "utf-8-sig")
    ids = read_review._ids_by_name(year)
    unmatched = []
    sheet_by = {}
    for r in sheet:
        pid = (r.get("player_id") or "").strip() or ids.get(((r.get("player") or "").lower(), r.get("team", "")))
        if pid:
            sheet_by[pid] = r
        elif (r.get("decision") or r.get("role") or "").strip():
            unmatched.append(r)
    inj = {r["gsis_id"]: r for r in _read_csv(os.path.join(DATA, f"injuries_{year}.csv"))
           if r["week"] == str(week) and r.get("gsis_id")}
    days = {r["gsis_id"]: r["days"] for r in _read_csv(os.path.join(DATA, f"team_reports_{year}_wk{w2}.csv"))}
    status = availability._roster_status(year, week)
    dtr = availability._designated_return(year, week)
    tags, _ = availability.sleeper_tags(year)
    log_rows = _read_csv(os.path.join(DATA, f"player_log_{year}.csv"))
    news = _news(year)
    box = _game_stats(year)
    vol = {r["team"]: r for r in _read_csv(os.path.join(DATA, f"team_volume_{year}_wk{w2}.csv"))}
    games = _games(year, week)
    wx_notes = _weather_notes(year, week)
    etr = {}
    cons_line = {}      # norm name -> the consensus stat line (2026-12-03, Joe: "see the actual projected stats
    try:                # vs consensus of the players on the calls sheet")
        directory, _ = A.resolve_dir(year, week)
        for r in _read_csv(os.path.join(directory, "etr.csv"), "utf-8-sig"):
            etr[A.norm(r["Player"])] = _num(r.get("Half PPR Proj"))
        for p_ in ("qb", "rb", "wr", "te"):
            for r in _read_csv(os.path.join(directory, f"consensus_{p_}.csv"), "utf-8-sig"):
                cons_line[A.norm(r.get(p_.upper(), ""))] = r
    except Exception:
        pass

    def cons_pts(name):
        """The consensus points of a player we have at zero (OUT): 2026-12-29, Joe: "don't hide the projections if we mark
        them as out. it will help me see where the missing stats are in our projections vs consensus"."""
        c = cons_line.get(A.norm(name)) or {}
        v = _num(c.get("Fantasy Points (Half-PPR)") or c.get("Fantasy Points (Half)") or c.get("Fantasy Points"))
        return v if v else None

    def vs_cons(q, name, g=None):
        """'tgt 7.1/7.1 · yds 56/59 · TD .34/.50' -- ours / consensus (ours = 0 for a player we have OUT)."""
        c = cons_line.get(A.norm(name))
        if not c or (not q and not cons_pts(name)):
            return ""
        q = q or {"pos": g}
        f_ = lambda x: _num(x) or 0.0
        if q.get("pos") == "QB":
            # 2026-12-25, Joe: "need decimals, completions or at least the completion percentage (maybe both) and ... interceptions"
            pc_ = lambda a, n: 100 * a / n if n else 0.0
            a0, a1, m0, m1 = f_(q.get("pass_att")), f_(c.get("Pass Att")), f_(q.get("pass_cmp")), f_(c.get("Pass Comp"))
            parts = [("att", a0, a1, 1), ("cmp", m0, m1, 1), ("cmp%", pc_(m0, a0), pc_(m1, a1), 1),
                     ("yds", f_(q.get("pass_yds")), f_(c.get("Pass Yds")), 1), ("TD", f_(q.get("pass_td")), f_(c.get("Pass TD")), 2),
                     ("INT", f_(q.get("pass_int")), f_(c.get("Pass Int")), 2),
                     # 2026-12-05, Joe: "hard to see rushing projected stats (except yards I think)"
                     ("car", f_(q.get("rush_att")), f_(c.get("Rush Att")), 1), ("ryds", f_(q.get("rush_yds")), f_(c.get("Rush Yds")), 1),
                     ("rTD", f_(q.get("rush_td")), f_(c.get("Rush TD")), 2)]
        elif q.get("pos") == "RB":
            parts = [("car", f_(q.get("rush_att")), f_(c.get("Rush Att")), 1), ("ryds", f_(q.get("rush_yds")), f_(c.get("Rush Yds")), 1),
                     ("tgt", f_(q.get("targets")), f_(c.get("Targets")), 1), ("rec", f_(q.get("rec")), f_(c.get("Rec")), 1),
                     ("TD", f_(q.get("rush_td")) + f_(q.get("rec_td")), f_(c.get("Rush TD")) + f_(c.get("Rec TD")), 2)]
        else:
            parts = [("tgt", f_(q.get("targets")), f_(c.get("Targets")), 1), ("rec", f_(q.get("rec")), f_(c.get("Rec")), 1),
                     ("yds", f_(q.get("rec_yds")), f_(c.get("Rec Yds")), 1), ("TD", f_(q.get("rec_td")), f_(c.get("Rec TD")), 2)]
        fmt = lambda x, nd: f"{x:.{nd}f}".lstrip("0") if nd == 2 and x < 1 else f"{x:.{nd}f}"
        return stat_box(q["pos"], {k: f"{fmt(a, nd)}/{fmt(b, nd)}" for k, a, b, nd in parts})
    short = {"Did Not Participate In Practice": "DNP", "Limited Participation in Practice": "LIMITED",
             "Full Participation in Practice": "FULL"}

    # who goes on which tab
    team_of, pos_of, name_of = {}, {}, {}
    for src in (base, proj):
        for pid, r in src.items():
            team_of[pid], pos_of[pid], name_of[pid] = r["team"], r["pos"], r["player"]
    for pid, r in sheet_by.items():
        if r.get("pos") in GROUPS and r.get("team") in games:
            team_of.setdefault(pid, r["team"]); pos_of.setdefault(pid, r["pos"])
            name_of.setdefault(pid, r.get("player", pid))
    for pid, r in inj.items():         # ruled out on the report: listed so you see who is missing
        if r["position"] in GROUPS and r["team"] in games and r.get("report_status") in ("Out", "Doubtful"):
            team_of.setdefault(pid, r["team"]); pos_of.setdefault(pid, r["position"])
            name_of.setdefault(pid, r["full_name"])
    # EVERYONE ELSE ON THE ROSTER (2026-12-24, Joe, Boutte missing from the Texans tab: "I would prefer to see inactive
    # players on the sheet marked as out and zeros than not being able to adjust for them when needed"): active-roster
    # players the model gives nothing, the practice squad, and reserve players who have played this season. Shown as OUT with
    # 0.0; it is not a call (nothing to undo next week) -- PLAY in Call turns him on.
    unused = set()
    used_ = collections.Counter()
    for r in log_rows:
        n_ = (_num(r.get("targets")) or 0.0) + (_num(r.get("carries")) or 0.0)
        used_[r["player_id"]] += n_ + (0.01 if (r.get("snaps") or "").strip("0% ") else 0.0)
    last_ = {}
    for r in _read_csv(os.path.join(DATA, f"roster_{year}.csv")):
        pid, wk_ = r.get("gsis_id"), int(r.get("week") or 0)
        if pid and wk_ <= week and (pid not in last_ or wk_ >= last_[pid][0]):
            last_[pid] = (wk_, r)
    for pid, (_wk, r) in sorted(last_.items(), key=lambda x: -used_[x[0]]):
        if pid in team_of or r.get("position") not in GROUPS or r.get("team") not in games:
            continue
        # practice squad: all of them (2026-12-25, Joe Mixon SEA: elevated to START, no snaps this season, not listed)
        if r["status"] in ("ACT", "INA", "DEV") or (r["status"] in ("RES", "PUP", "EXE", "SUS") and used_[pid] > 0):
            team_of[pid], pos_of[pid], name_of[pid] = r["team"], r["position"], r["full_name"]
            unused.add(pid)
    model_role = {}
    for tm in games:
        for g in GROUPS:
            ranked = sorted((p for p in base if team_of.get(p) == tm and pos_of.get(p) == g),
                            key=lambda p: -_usage(base[p]))
            for i, p in enumerate(ranked):
                model_role[p] = f"{g}{i + 1}"

    def status_of(pid):
        r = inj.get(pid, {})
        if r.get("report_status"):
            return r["report_status"]
        st = status.get(pid, "")
        if st and st not in availability.PLAYABLE_STATUS:
            return availability.STATUS_MEANING.get(st, st) + (" (designated to return)" if pid in dtr else "")
        tag, part = tags.get(pid, ("", ""))
        if tag:
            return f"Sleeper: {tag}" + (f" ({part})" if part else "")
        if pid in unused and pid not in proj:
            return "not in the model's rotation"
        return ""

    def practice_of(pid):
        s_ = sheet_by.get(pid, {}).get("practice", "")
        if s_ and s_ != "-":
            return s_
        r = inj.get(pid, {})
        p_ = short.get(r.get("practice_status", ""), r.get("practice_status", ""))
        return f"{p_} ({days[pid]})" if p_ and days.get(pid) else p_

    now = datetime.datetime.now()
    HF = Font(name="Arial", bold=True, color="FFFFFF")
    HFILL = PatternFill("solid", fgColor="1F3864")
    GFILL = PatternFill("solid", fgColor="D9E1F2")
    LOCKFILL = PatternFill("solid", fgColor="D9D9D9")
    EDIT = PatternFill("solid", fgColor="FFF2CC")
    # Joe, 2026-10-31: the dropdown arrow only shows on the clicked cell, so the
    # cells he fills in are shaded green and boxed to tell them apart
    INPUT, INHFILL = PatternFill("solid", fgColor="E2EFDA"), PatternFill("solid", fgColor="375623")
    BOX = Border(*(Side(style="thin", color="A9D08E"),) * 4)
    INPUT_COLS = ("Your role", "Call")
    QB_COLS = ("Set carries", "Yds per carry / catch", "QB pass TDs", "QB passing %", "Set targets", "Set TDs", "QB comp %", "QB INTs", "QB yds/comp")   # input cells, EDIT_KEYS[3:] order
    DROP_COLS = ("Your role", "Call") + QB_COLS
    BF, BB = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    WRAP = Alignment(wrap_text=True, vertical="top")
    TOP = Alignment(vertical="top")

    wb = Workbook()
    calls_ws = wb.active
    calls_ws.title = CALLS_TAB
    write_key(wb.create_sheet(KEY_TAB), Font, PatternFill, Alignment)
    state, calls, todo, problems, worth = {}, [], [], [], []
    hist_ = collections.defaultdict(list)        # his games this season before this week, in order
    for (pid_, w_), r_ in sorted(box.items(), key=lambda x: x[0][1]):
        if w_ < week:
            hist_[pid_].append(r_)
    order = sorted(games, key=lambda t: (games[t]["kickoff"] or datetime.datetime.max,
                                         min(t, games[t]["opp"]), games[t]["home"]))
    write_teams(wb.create_sheet(TEAMS_TAB, 2), year, week, order, games, now,
                (Font, PatternFill, Alignment, Border, Side))
    for tm in order:
        gm = games[tm]
        locked = bool(gm["kickoff"] and gm["kickoff"] <= now)
        ws = wb.create_sheet(tm)
        if locked:
            ws.sheet_properties.tabColor = "A6A6A6"
        ws.cell(1, 1, ("LOCKED -- this game has started; edits here are ignored. " if locked else "")
                + gm["label"]).font = Font(name="Arial", size=13, bold=True,
                                           color="C00000" if locked else "000000")
        v = vol.get(tm)
        team_line = gm["vegas"]
        if wx_notes.get(tm):
            team_line += "  |  " + wx_notes[tm]
        if v:
            team_line += (f"  |  model: {float(v['plays']):.0f} plays, {float(v['pass_att']):.0f} pass att, "
                          f"{float(v['targets']):.0f} targets, {float(v['nonqb_rush']):.1f} RB carries")
        ws.cell(2, 1, team_line).font = BF
        ws.cell(3, 1, "Green cells are yours: click one for its dropdown arrow (right edge), or type. "
                      "What every column and call does: see the KEY tab. "
                      "Save, close, then run 'Rerun projections.bat'."
                      ).font = Font(name="Arial", size=9, italic=True)
        for i, name in enumerate(COLS, start=1):
            c = ws.cell(HEADER_ROW, i, SHORT_HEADERS.get(name, name) + (" ▼" if name in DROP_COLS and not locked else ""))
            c.font, c.fill = HF, INHFILL if name in INPUT_COLS + QB_COLS and not locked else HFILL
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if name in HEADER_TIPS and not locked:      # shows when the mouse is over the header
                c.comment = Comment(HEADER_TIPS[name], "F6P")
                c.comment.width, c.comment.height = 260, 110
        dv_role = {g: DataValidation(type="list", formula1=f'"{",".join(f"{g}{k}" for k in range(1, ROLE_SLOTS[g] + 1))}"',
                                     allow_blank=True, showErrorMessage=False) for g in GROUPS}
        dv_call = DataValidation(type="list", formula1=f'"{CALLS}"', allow_blank=True, showErrorMessage=False)
        dv_qb = {"Set carries": DataValidation(type="list", formula1=f'"{RUSHES}"', allow_blank=True,
                                             showErrorMessage=False),
                 "Set targets": DataValidation(type="list", formula1=f'"{TGTS}"', allow_blank=True,
                                             showErrorMessage=False),
                 "Set TDs": DataValidation(type="list", formula1=f'"{TDSV}"', allow_blank=True,
                                           showErrorMessage=False),
                 "Yds per carry / catch": DataValidation(type="list", formula1=f'"{YPCS}"', allow_blank=True,
                                          showErrorMessage=False),
                 "QB pass TDs": DataValidation(type="list", formula1=f'"{PTDS}"', allow_blank=True,
                                               showErrorMessage=False),
                 "QB passing %": DataValidation(type="list", formula1=f'"{PPCTS}"', allow_blank=True,
                                                showErrorMessage=False),
                 "QB comp %": DataValidation(type="list", formula1=f'"{CPCTS}"', allow_blank=True,
                                             showErrorMessage=False),
                 "QB yds/comp": DataValidation(type="list", formula1=f'"{YCMPS}"', allow_blank=True,
                                               showErrorMessage=False),
                 "QB INTs": DataValidation(type="list", formula1=f'"{INTSV}"', allow_blank=True,
                                           showErrorMessage=False)}
        if not locked:
            for dv in list(dv_role.values()) + [dv_call] + list(dv_qb.values()):
                ws.add_data_validation(dv)
        row = HEADER_ROW + 1
        has_call = has_todo = False
        for g in GROUPS:
            mine = [p for p in team_of if team_of[p] == tm and pos_of.get(p) == g]
            if not mine:
                continue
            mine.sort(key=lambda p: (p not in base, -_usage(base.get(p)), -_usage(proj.get(p))))
            ws.cell(row, 1, GROUP_NAME[g]).font = BB
            for i in range(1, len(COLS) + 1):
                ws.cell(row, i).fill = GFILL
            row += 1
            for pid in mine:
                s_ = sheet_by.get(pid, {})
                b, q = base.get(pid), proj.get(pid)
                bp = _num(b["half_ppr"]) if b else None
                qp = _num(q["half_ppr"]) if q else (0.0 if b else None)
                role, call, note = (s_.get("role") or "").strip().upper(), (s_.get("decision") or "").strip(), \
                    (s_.get("note") or "").strip()
                rush, ypc, ptd, ppct, tgt, tds = ((s_.get(k) or "").strip()
                                                  for k in ("rush", "ypc", "ptd", "ppct", "tgt", "tds"))
                rush_v, ypc_v, ptd_v, ppct_v, tgt_v, tds_v = (_sheet_num(rush), _sheet_num(ypc), _sheet_num(ptd),
                                                              _sheet_num(ppct), _sheet_num(tgt), _sheet_num(tds))
                cpct, ints, ycmp = ((s_.get(k) or "").strip() for k in ("cpct", "ints", "ycmp"))
                st = status_of(pid)
                out_ = pid not in base             # OUT and zeros until he gets a call
                if out_:
                    bp, qp = 0.0, (qp if q else 0.0)
                vals = {"Pos": g, "Model role": model_role.get(pid, "OUT" if out_ else "-"), "Player": name_of.get(pid, pid),
                        "Your role": role, "Call": call, "Set carries": rush_v, "Yds per carry / catch": ypc_v, "Set targets": tgt_v, "Set TDs": tds_v,
                        "QB pass TDs": ptd_v, "QB passing %": ppct_v, "QB comp %": _sheet_num(cpct), "QB yds/comp": _sheet_num(ycmp), "QB INTs": _sheet_num(ints),
                        "Note": note, "Status": st,
                        "Practice": practice_of(pid),
                        "Injury": (s_.get("injury") or inj.get(pid, {}).get("report_primary_injury")
                                   or inj.get(pid, {}).get("practice_primary_injury") or ""),
                        "Model pts": bp, "With calls": qp,
                        "Change": (qp - bp) if (qp is not None and bp is not None
                                                and abs(qp - bp) >= 0.05) else None,
                        "Consensus": _num((q or b or {}).get("consensus")) if (q or b) else cons_pts(name_of.get(pid, "")),
                        "ETR": etr.get(A.norm(name_of.get(pid, ""))),
                        "Ours / consensus": vs_cons(q or b, name_of.get(pid, ""), g),
                        "Last 3 games": _last_games(log_rows, pid, week, box=box),
                        "player_id": pid}
                h_ = hist_.get(pid, [])
                looks_ = [] if locked else ref_looks(q or {}, cons_line.get(A.norm(name_of.get(pid, ""))) or {}, h_)
                worth.extend((REF_PTS[x[0]] * min(abs(x[3] - x[2]), abs(x[4] - x[2])), tm, vals["Player"], g) + x for x in looks_)
                vals["Look at"] = "\n".join(f"{x[0]} {x[1].lower()}" for x in looks_)
                vals["Season avg"], vals["Last 4 avg"] = hist_box(g, h_), hist_box(g, h_[-4:], 4)
                inj_ = str(vals["Injury"] or "")
                show_ = dict(vals, Status=" -- ".join(x for x in (st, inj_ if inj_.lower() not in (st or "").lower() else "") if x))
                show_["Note / news"] = " | ".join(x for x in (note, news.get(pid, "")) if x)
                for name, val in show_.items():
                    if name not in C:
                        continue
                    c = ws.cell(row, C[name], val)
                    c.font = BF
                    c.alignment = WRAP if name in ("Last 3 games", "Note / news", "Practice", "Status", "Look at", "Ours / consensus", "Season avg", "Last 4 avg") else TOP
                    if isinstance(val, float):
                        # 2026-12-18: Set TDs 0.75 showed as "0.8" (Joe typed .8, the cell held 0.75) -- the green
                        # input cells show what was typed, two decimals
                        c.number_format = "0.00" if name in QB_COLS else "0.0"
                if looks_ and len({x[1] for x in looks_}) == 1:
                    ws.cell(row, C["Look at"]).fill = PatternFill("solid", fgColor="BDD7EE" if looks_[0][1] == "LOW" else "F8CBAD")
                if locked:
                    for i in range(1, len(COLS) + 1):
                        ws.cell(row, i).fill = LOCKFILL
                else:
                    for name in INPUT_COLS + POS_COLS.get(g, ()):
                        ws.cell(row, C[name]).fill, ws.cell(row, C[name]).border = INPUT, BOX
                    dv_role[g].add(ws.cell(row, C["Your role"]))
                    dv_call.add(ws.cell(row, C["Call"]))
                    for name, dv in dv_qb.items():
                        if name in POS_COLS.get(g, ()):
                            dv.add(ws.cell(row, C[name]))
                    state[pid] = [role, call, note] + [_num_cell(ws.cell(row, C[n]).value) for n in QB_COLS]
                if call or role or rush or ypc or ptd or ppct or tgt or tds or cpct or ints or ycmp:
                    has_call = True
                    calls.append((tm, pid, vals, locked))
                    if not locked:
                        if call and not read_review.parse_decision(call)[2]:
                            problems.append((tm, vals["Player"], f"call '{call}' not understood -- treated as PLAY"))
                        for name, x in (("Set carries", rush), ("Set targets", tgt), ("Set TDs", tds),
                                        ("Yds per carry / catch", ypc), ("QB pass TDs", ptd),
                                        ("QB passing %", ppct)):
                            if x and name not in POS_COLS.get(g, ()):
                                problems.append((tm, vals["Player"], f"{name} {x} on a {g} -- not used for "
                                                                     f"{g}s, ignored"))
                            elif x and read_review.rush_number(x, zero=name in ("Set carries", "Set targets", "Set TDs")) is None:
                                problems.append((tm, vals["Player"], f"{name} '{x}' is not a number -- ignored"))
                        for name, x, k_ in (("QB comp %", cpct, "cpct"), ("QB INTs", ints, "ints"), ("QB yds/comp", ycmp, "ycmp")):
                            if x and g != "QB":
                                problems.append((tm, vals["Player"], f"{name} {x} on a {g} -- QBs only, ignored"))
                            elif x and read_review.qb_cell(x, k_) is None:
                                problems.append((tm, vals["Player"], f"{name} '{x}' not usable ("
                                                 f"{dict(cpct='30 to 90', ints='0 to 5', ycmp='5 to 20')[k_]}) -- ignored"))
                        if call and (rush or ypc) and (read_review.parse_rush(call) is not None
                                                       or read_review.parse_ypc(call) is not None):
                            problems.append((tm, vals["Player"], f"rushing in both Call ('{call}') and "
                                                                 f"Set carries / Yds per carry / catch -- those cells win"))
                        ro = read_review.parse_role(role) if role else None
                        if role and ro is None:
                            problems.append((tm, vals["Player"], f"role '{role}' not understood -- ignored"))
                        elif ro and ro[0] != g:
                            problems.append((tm, vals["Player"], f"role {role} on a {g} -- ignored"))
                        elif ro and ro[0] != "QB" and pid not in proj:
                            problems.append((tm, vals["Player"], f"role {role}, but he is not projected to "
                                                                 f"play ({st or 'out'}) -- ignored"))
                elif s_ and not locked and st not in ("Out", "Doubtful"):
                    has_todo = True
                    todo.append((tm, pid, vals))
                row += 1
        last = row - 1
        if not locked and last > HEADER_ROW:
            rng = f"{get_column_letter(C['Your role'])}{HEADER_ROW + 1}:{get_column_letter(C['QB INTs'])}{last}"
            ws.conditional_formatting.add(rng, FormulaRule(formula=[f"LEN({get_column_letter(C['Your role'])}{HEADER_ROW + 1})>0"],
                                                           fill=EDIT))
            if has_todo:
                ws.sheet_properties.tabColor = "F4B084"
            elif has_call:
                ws.sheet_properties.tabColor = "5B9BD5"
        for i, wd in enumerate(WIDTH, start=1):
            ws.column_dimensions[get_column_letter(i)].width = wd
        ws.column_dimensions[get_column_letter(C["player_id"])].hidden = True
        ws.freeze_panes = ws.cell(HEADER_ROW + 1, C["Your role"])
        ws.row_dimensions[HEADER_ROW].height = 28

    # --- the Calls tab: every call made, and who is listed with no call yet
    ws = calls_ws
    ws.cell(1, 1, f"Week {week} review -- calls").font = Font(name="Arial", size=14, bold=True)
    for i, line in enumerate((
            "Make calls on the team tabs (one per team, in kickoff order). This tab is a summary -- edits here are ignored.",
            "What every column and call means: the KEY tab (next tab).",
            "Tab colours: orange = a listed player with no call yet, blue = calls made, grey = game started (locked).",
            "Every run reads your calls (GitHub: each morning ~9 AM ET and ~75 min before every kickoff; "
            "or 'Rerun projections.bat' on the laptop) and rewrites this sheet with the new numbers."), start=2):
        ws.cell(i, 1, line).font = Font(name="Arial", size=10)
    r0 = i + 2
    # LAST RUN (2026-11-24, Joe away for the Thanksgiving-week locks): did the last lock go through?
    lr_ = last_run()
    if lr_:
        bad_ = "STOPPED" in lr_.get("status", "")
        c_ = ws.cell(r0, 1, f"LAST RUN: {lr_.get('when', '')} -- {lr_.get('what', '')} -- {lr_.get('status', '')}")
        c_.font = Font(name="Arial", size=11, bold=True, color="C00000" if bad_ else "375623")
        r0 += 2

    def table(r, title, heads, items):
        ws.cell(r, 1, title).font = Font(name="Arial", size=12, bold=True)
        r += 1
        for i, h in enumerate(heads, start=1):
            c = ws.cell(r, i, h)
            c.font, c.fill = HF, HFILL
        r += 1
        for vals in items:
            for i, v in enumerate(vals, start=1):
                c = ws.cell(r, i, v)
                c.font = BF
                if isinstance(v, float):
                    c.number_format = "0.0"
                if i == 1 and v in wb.sheetnames:
                    c.hyperlink = f"#'{v}'!A1"
                    c.font = Font(name="Arial", size=10, color="0563C1", underline="single")
            r += 1
        if not items:
            ws.cell(r, 1, "(none)").font = BF
            r += 1
        return r + 1

    # NEXT LOCK -- WHAT NEEDS YOU (2026-11-24): only the teams in the next kickoff window, so on a phone
    # there is one short list to clear before that lock (~75 min before kickoff)
    up_ = sorted({g_["kickoff"] for g_ in games.values() if g_["kickoff"] and g_["kickoff"] > now})
    if up_:
        k0_ = up_[0]
        win_ = sorted(t_ for t_, g_ in games.items() if g_["kickoff"] and k0_ <= g_["kickoff"] < k0_ + datetime.timedelta(hours=1))
        lock_at_ = k0_ - datetime.timedelta(minutes=80)
        rv2_ = {r["player_id"]: r for r in _read_csv(os.path.join(DATA, f"review_{year}_wk{week:02d}.csv"), "utf-8-sig")}
        pj2_ = {r["player_id"]: r for r in _read_csv(os.path.join(DATA, f"projections_{year}_wk{week:02d}_nocalls.csv"), "utf-8-sig")}
        need_, seen_ = [], set()
        try:
            import espn_injuries
            inj_, _ = espn_injuries.load(year)
        except Exception:
            inj_ = {}
        for pid_, v_ in inj_.items():
            p_ = pj2_.get(pid_)
            tm_ = (p_ or {}).get("team") or v_["team"]
            if tm_ not in win_ or v_["status"] in ("Active",) or not p_:
                continue
            call_ = (rv2_.get(pid_) or {}).get("decision", "")
            if v_["status"] in ("Injured Reserve", "Suspension") and call_.upper() == "OUT":
                continue                                   # already switched
            if call_ and v_["status"] not in ("Out", "Doubtful"):
                continue                                   # a call is made
            need_.append((tm_, v_["player"], p_.get("pos", ""), f"ESPN: {v_['status']}" + (f" (your call: {call_})" if call_ else ""),
                          round(float(p_["half_ppr"]), 1), v_["comment"][:160]))
            seen_.add(pid_)
        for tm_, pid_, v_ in todo:
            if tm_ in win_ and pid_ not in seen_:
                need_.append((tm_, v_["Player"], v_["Pos"], f"listed: {v_['Status']}", v_["Model pts"],
                              f"{v_.get('Practice') or ''} {v_.get('Injury') or ''}".strip()))
        for tm_, nm_, why_ in problems:
            if tm_ in win_:
                need_.append((tm_, nm_, "", "call not used", "", why_))
        for g_ in _read_csv(os.path.join(DATA, f"gap_report_{year}_wk{week:02d}.csv"), "utf-8-sig"):
            if g_.get("team") in win_:
                need_.append((g_["team"], g_["player"], g_.get("pos", ""),
                              f"3+ pts off consensus (ours {g_.get('ours')} vs {g_.get('consensus')})",
                              round(float(g_["ours"]), 1) if g_.get("ours") else "", g_.get("why (ours vs consensus)", "")))
        need_.sort(key=lambda x: (x[0], -(x[4] if isinstance(x[4], (int, float)) else 0)))
        r0 = table(r0, f"NEXT LOCK -- {', '.join(win_)} -- locks about {lock_at_:%a %I:%M %p} ET "
                       f"(kickoff {k0_:%a %I:%M %p}): WHAT NEEDS YOU",
                   ["Team", "Player", "Pos", "Why", "Model pts", "Detail"], need_)
    if problems:
        r0 = table(r0, "CHECK THESE -- calls the model could not use", ["Team", "Player", "Problem"], problems)
    # WORTH A LOOK (2026-12-29): the biggest "Look at" marks on the team tabs
    fw_ = lambda st_, v_: f"{v_:.2f}" if st_ == "TDs" else f"{v_:.1f}"
    r0 = table(r0, "WORTH A LOOK -- consensus and his season average are both on the same side of our number (go part of the way, not all the way)",
               ["Team", "Player", "Pos", "Our number", "Ours", "Consensus", "Season avg", "Last 4 avg"],
               [(tm_, pl_, g_, f"{st_} look {m_}") + tuple(fw_(st_, v_) for v_ in vs_)
                for _, tm_, pl_, g_, st_, m_, *vs_ in sorted(worth, key=lambda x: -x[0])[:15]])
    # BIG GAPS (Joe 2026-11-04: "it can look bad to be so much higher or lower on a
    # player than the rest that I can't really defend") -- gap_report.py's list, so
    # each one is kept on purpose or gets a call on its team tab
    gaps, gp_ = [], os.path.join(DATA, f"gap_report_{year}_wk{week:02d}.csv")
    if os.path.exists(gp_):
        with open(gp_, newline="", encoding="utf-8-sig") as fh:
            for g in csv.DictReader(fh):
                f_ = lambda k: float(g[k]) if g.get(k) not in (None, "") else ""
                gaps.append((g["team"], g["player"], g["pos"], f_("ours"), f_("consensus"), f_("etr"),
                             f_("gap"), g.get("why (ours vs consensus)", "")))
        stamp = datetime.datetime.fromtimestamp(os.path.getmtime(gp_)).strftime("%a %I:%M %p")
        r0 = table(r0, f"BIG GAPS vs consensus (3+ pts, gap report {stamp}) -- keep it as our read, "
                       "or make a call on the team tab",
                   ["Team", "Player", "Pos", "Ours", "Consensus", "ETR", "Gap", "Why (ours vs consensus)"], gaps)

    # WATCH LIST (Joe 2026-11-14: "yes keep a list") -- players the model is routinely wrong on in the
    # same direction, where no league-wide rule passes the backtest. data/watch_list.csv, kept by Claude;
    # the suggested call is only a suggestion -- type it on the team tab to use it.
    wl_ = os.path.join(DATA, "watch_list.csv")
    if os.path.exists(wl_):
        def _pts(fn):
            p_ = os.path.join(DATA, fn)
            return ({r["player_id"]: r for r in csv.DictReader(open(p_, encoding="utf-8-sig"))}
                    if os.path.exists(p_) else {})
        cur_, base_ = _pts(f"projections_{year}_wk{week:02d}.csv"), _pts(f"projections_{year}_wk{week:02d}_nocalls.csv")
        rv_ = {r["player_id"]: r for r in csv.DictReader(open(os.path.join(DATA, f"review_{year}_wk{week:02d}.csv"),
                                                               encoding="utf-8-sig"))}
        wl = []
        for w_ in csv.DictReader(open(wl_, encoding="utf-8")):
            pid_ = w_["player_id"]; c_ = cur_.get(pid_) or base_.get(pid_)
            if not c_:
                continue
            fv = lambda d, k: round(float(d[k]), 2) if d and d.get(k) not in (None, "") else ""
            call_ = " ".join(x for x in ((rv_.get(pid_) or {}).get("role", ""), (rv_.get(pid_) or {}).get("decision", "")) if x)
            wl.append((c_["team"], w_["player"], c_["pos"], fv(base_.get(pid_), "half_ppr"), fv(cur_.get(pid_), "half_ppr"),
                       fv(c_, "consensus"), call_, w_["suggested"], w_["why"]))
        r0 = table(r0, "WATCH LIST -- the model is routinely wrong on these the same way; suggested call (yours to use)",
                   ["Team", "Player", "Pos", "Model pts", "With calls", "Consensus", "Your call", "Suggested", "Why"], wl)

    # EXCEPTION LIST (project.py EXLIST, 2026-11-18) -- applied by the model itself, re-checked every week
    ex_ = exlist_rows(year, week)
    if ex_:
        pj_ = {r["player_id"]: r for r in _read_csv(os.path.join(DATA, f"projections_{year}_wk{week:02d}.csv"), "utf-8-sig")}
        rows_ = []
        for x_ in ex_:
            p_ = pj_.get(x_["player_id"], {})
            skip_ = x_.get("skipped_for_call") == "yes"
            rows_.append((p_.get("team", ""), x_["player"], p_.get("pos", ""), "" if skip_ else f"wk{x_['on_since_wk']}",
                          f"{x_['games_low']} of {x_['games']}", round(float(x_["avg_tgt_miss"]), 1),
                          "not applied (your call)" if skip_ else f"+{float(x_['added_tgt']):.1f} tgt / +{float(x_['added_pts']):.1f} pts"))
        r0 = table(r0, "EXCEPTION LIST -- players the model keeps under-projecting on targets; the model adds the "
                       "difference itself (off after a game under his projected targets)",
                   ["Team", "Player", "Pos", "On since", "Games low", "Avg target miss", "Added this week"], rows_)

    def qb_rushing(v):
        parts = [f"{v['Set carries']} carries" if v.get("Set carries") is not None else "",
                 f"{v['Set targets']} targets" if v.get("Set targets") is not None else "",
                 f"{v['Set TDs']} TDs" if v.get("Set TDs") is not None else "",
                 f"{v['Yds per carry / catch']} yds/carry or catch" if v.get("Yds per carry / catch") is not None else "",
                 f"{v['QB pass TDs']} pass TDs" if v.get("QB pass TDs") is not None else "",
                 f"passing {v['QB passing %']}%" if v.get("QB passing %") is not None else "",
                 f"{v['QB comp %']}% completions" if v.get("QB comp %") is not None else "",
                 f"{v['QB yds/comp']} yds/comp" if v.get("QB yds/comp") is not None else "",
                 f"{v['QB INTs']} INTs" if v.get("QB INTs") is not None else ""]
        return ", ".join(p for p in parts if p)

    r0 = table(r0, "Your calls", ["Team", "Player", "Pos", "Your role", "Call", "Usage / efficiency cells", "Note",
                                  "Model pts", "With calls", "Change", "Locked"],
               [(tm, v["Player"], v["Pos"], v["Your role"], v["Call"], qb_rushing(v), v["Note"],
                 v["Model pts"], v["With calls"], v["Change"], "yes" if lk else "")
                for tm, _, v, lk in calls])
    r0 = table(r0, "Listed on the injury report / news -- no call yet", ["Team", "Player", "Pos", "Status",
                                                                         "Practice", "Injury", "Model pts"],
               [(tm, v["Player"], v["Pos"], v["Status"], v["Practice"], v["Injury"], v["Model pts"])
                for tm, _, v in todo])
    if unmatched:
        table(r0, "Rows on the CSV sheet whose player could not be found", ["Team", "Player", "Call", "Role"],
              [(r.get("team", ""), r.get("player", ""), r.get("decision", ""), r.get("role", "")) for r in unmatched])
    for col, wd in zip("ABCDEFGHIJK", (8, 24, 6, 18, 26, 18, 30, 10, 10, 8, 8)):
        ws.column_dimensions[col].width = wd

    tmp = path.replace(".xlsx", ".tmp.xlsx")
    wb.save(tmp)
    try:
        os.replace(tmp, path)
    except PermissionError:
        os.remove(tmp)
        sys.exit(f"  WORKBOOK NOT REBUILT -- {os.path.basename(path)} is open in Excel")
    with open(state_path(year, week), "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    for tm, nm, why in problems:
        print(f"  !! {tm} {nm}: {why}")
    print(f"  review workbook: {len(order)} team tabs, {len(calls)} calls, {len(todo)} listed with no call"
          + (f", {len(problems)} PROBLEM(S) -- see the Calls tab" if problems else "")
          + f" -> {os.path.basename(path)}")
    import calls_gsheet
    calls_gsheet.push(year, week)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--sync", action="store_true", help="only copy workbook edits into the CSV sheet")
    ap.add_argument("--no-model-run", action="store_true",
                    help="reuse the existing model-only projection file")
    args = ap.parse_args()
    if args.sync:
        sys.exit(0 if sync(args.year, args.week) is not None else 1)
    build(args.year, args.week, run_model=not args.no_model_run)


if __name__ == "__main__":
    main()
