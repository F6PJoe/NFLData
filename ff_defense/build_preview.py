#!/usr/bin/env python3
"""
Build an ADVANCE preview of a future week on its own tab.

Joe, 2026-12-16: he wanted to look ahead at weeks 16 and 17 for playoff
planning, knowing some inputs wouldn't exist yet.

What is actually available for a future week, checked live rather than
assumed:

    column              wk 16   wk 17   why
    Team / Opp            Y       Y     nflverse has the whole season
    Imp (Vegas)           Y       N     books post ~2 weeks out
    Def Rating            Y       Y     season-to-date, same for any week
    Opp Off EPA           Y       Y     season-to-date, opponent-based
    Pressure              Y       Y     season-to-date, opponent-based
    ECR                   N       N     FantasyPros publishes week by week
    Proj (Yahoo)          Y       Y     S_PW_<week> offers ~2 weeks ahead

So a week-16 preview is missing only ECR, and week 17 is missing ECR and
the lines. Anything unavailable is left blank and named in the tab's own
header note, so the board never implies it knows something it doesn't.

Two things this preview is NOT:
  * It carries no Subvertadown adjustment. That sheet holds one current
    week grid with no week column, so there is nothing to read for a
    future week. Proj here is raw Yahoo, which is why it won't match the
    Live tab's Proj even for the same team.
  * Rost%/Start% are TODAY's ownership, not a forecast. Useful for "who
    can I still get," meaningless as a prediction of week 17 rosters.

SCORE is summed over whatever columns exist, so a preview score is not
comparable to a Live score -- fewer columns, smaller numbers. The header
note says how many columns went into it. Within a single preview tab the
ranking is still meaningful, which is the point.

Usage:
    python build_preview.py --week 16
    python build_preview.py --week 17 --tab "Week 17 Preview"

Requires: google-api-python-client, google-auth
"""

import argparse
import csv
import os
import subprocess
import sys
from pathlib import Path

from team_names import abbr_to_nickname, normalize

SHEET_ID = "1lTRoatl-YQHlv78YeisG7eFyz2xqaConGUoPo4medpQ"
SERVICE_ACCT = str(Path(__file__).parent.parent / "triple-baton-456523-e4-b9ec3cbd6e3d.json")
HERE = Path(__file__).parent

HEADERS = ["SCORE", "Team", "Rost%", "Start%", "Opp", "Imp", "Def Rating",
           "Opp Off EPA", "Pressure", "ECR", "Proj"]


def run(script, *args):
    """Run a fetcher; return True if it succeeded."""
    r = subprocess.run([sys.executable, str(HERE / script), *args], cwd=HERE,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"  [skip] {script} {' '.join(args)} -- {r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.returncode}")
    return r.returncode == 0


def load(path, key, value, cast=str):
    if not os.path.exists(HERE / path):
        return {}
    with open(HERE / path, newline="", encoding="utf-8") as f:
        return {normalize(r[key]): cast(r[value])
                for r in csv.DictReader(f) if r.get(value)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--tab", default=None, help='default: "Week <N> Preview"')
    args = ap.parse_args()
    week, tab = args.week, args.tab or f"Week {args.week} Preview"

    print(f"Building {tab}...")

    # Season-to-date inputs -- identical whatever week we're previewing.
    run("fetch_def_rating.py")
    run("fetch_nflverse_epa.py")
    run("fetch_pressure_rate.py")
    # Week-specific inputs. Each may legitimately not exist yet.
    ok_sched = run("fetch_schedule.py", "--week", str(week),
                   "--out", f"schedule_w{week}.csv")
    ok_odds = run("fetch_implied_totals.py", "--week", str(week),
                  "--out", f"implied_w{week}.csv")
    ok_yahoo = run("fetch_yahoo_def.py", "--week", str(week),
                   "--out", f"yahoo_w{week}.csv")

    if not ok_sched:
        raise SystemExit(f"No schedule for week {week} -- cannot build a preview.")

    sched = {}
    with open(HERE / f"schedule_w{week}.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sched[normalize(r["Team"])] = r["Opp"]

    dr = load("def_rating.csv", "Team", "Rank", int)
    epa = load("nflverse_epa.csv", "Team", "Rank", int)
    prs = load("pressure_rate.csv", "Team", "Rank", int)
    proj = load(f"yahoo_w{week}.csv", "Team", "Projection", float) if ok_yahoo else {}
    rost = load(f"yahoo_w{week}.csv", "Team", "RosterPct", float) if ok_yahoo else {}
    start = load(f"yahoo_w{week}.csv", "Team", "StartPct", float) if ok_yahoo else {}

    # Imp: rank the OPPONENT's implied total, 1 = highest, same convention
    # and the same sort as push_implied_totals_to_sheet.py.
    imp_rank = {}
    if ok_odds:
        imp = load(f"implied_w{week}.csv", "Team", "ImpliedTotal", float)
        for i, (t, _) in enumerate(sorted(imp.items(), key=lambda kv: -kv[1]), start=1):
            imp_rank[t] = i

    have = {"Imp": bool(imp_rank), "ECR": False, "Proj": bool(proj)}
    missing = [c for c, ok in have.items() if not ok]
    scored = [c for c in ("Imp", "Def Rating", "Opp Off EPA", "Pressure", "ECR")
              if have.get(c, True)]

    rows = []
    for team in sorted(sched):
        opp = normalize(sched[team])
        cells = {
            "Team": abbr_to_nickname(team), "Opp": sched[team],
            "Rost%": rost.get(team, ""), "Start%": start.get(team, ""),
            "Imp": imp_rank.get(opp, ""), "Def Rating": dr.get(team, ""),
            "Opp Off EPA": epa.get(opp, ""), "Pressure": prs.get(opp, ""),
            "ECR": "", "Proj": round(proj[team], 2) if team in proj else "",
        }
        rows.append(cells)

    # Proj rank, ascending so the best projection scores highest -- the same
    # thing RANK.EQ(K, K:K, 1) does inside the Live tab's formula.
    vals = sorted(r["Proj"] for r in rows if r["Proj"] != "")
    for r in rows:
        base = sum(int(r[c]) for c in ("Imp", "Def Rating", "Opp Off EPA", "Pressure")
                   if r[c] != "")
        prank = (1 + sum(1 for v in vals if v < r["Proj"])) if r["Proj"] != "" else 0
        r["SCORE"] = base + prank + (0 if str(r["Opp"]).startswith("@") else 5)
    rows.sort(key=lambda r: -r["SCORE"])

    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build
    creds = Credentials.from_service_account_file(
        SERVICE_ACCT, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sheet = build("sheets", "v4", credentials=creds,
                  cache_discovery=False).spreadsheets()

    meta = sheet.get(spreadsheetId=SHEET_ID).execute()
    tabs = {sh["properties"]["title"]: sh["properties"]["sheetId"]
            for sh in meta["sheets"]}
    if tab not in tabs:
        sheet.batchUpdate(spreadsheetId=SHEET_ID, body={"requests": [
            {"addSheet": {"properties": {"title": tab,
                                         "gridProperties": {"rowCount": 40,
                                                            "columnCount": 14}}}}
        ]}).execute()
        print(f"  created tab '{tab}'")
    sheet.values().clear(spreadsheetId=SHEET_ID, range=f"'{tab}'!A:N",
                         body={}).execute()

    values = [HEADERS] + [[r[h] for h in HEADERS] for r in rows]
    sheet.values().update(
        spreadsheetId=SHEET_ID, range=f"'{tab}'!A1", valueInputOption="RAW",
        body={"values": values}).execute()

    note = [[f"ADVANCE PREVIEW -- week {week}. Not the live board."],
            [f"Missing (blank): {', '.join(missing) if missing else 'nothing'}"],
            [f"SCORE covers {len(scored)} rank columns + Proj"
             f"{' + home bonus' if True else ''}, so it is NOT"],
            ["comparable to the Live tab's SCORE. Ranking within this tab is."],
            ["Proj is raw Yahoo -- no Subvertadown adjustment for future weeks."],
            ["Rost%/Start% are today's ownership, not a forecast."]]
    sheet.values().update(
        spreadsheetId=SHEET_ID, range=f"'{tab}'!M1", valueInputOption="RAW",
        body={"values": note}).execute()

    print(f"  wrote {len(rows)} teams to '{tab}'"
          + (f"; blank: {', '.join(missing)}" if missing else ""))


if __name__ == "__main__":
    main()
