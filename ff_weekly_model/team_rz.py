#!/usr/bin/env python3
"""Team red-zone trips and conversion per game, from play-by-play (2026-12-02, Joe: "red-zone trips for the
team. test that"). A trip = a drive with a snap at the opponent's 20 or closer (nflverse drive_inside20 /
yardline_100 <= 20); converted = the drive ended in a touchdown (fixed_drive_result).
    python team_rz.py --years 2023 2024 2025 2026  -> data/team_rz_<yr>.csv  (team, week, trips, td_trips)
"""
import argparse, collections, csv, os
HERE = os.path.dirname(os.path.abspath(__file__))
PBP = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse", "pbp_{}.csv")


def build(year):
    drives = {}
    with open(PBP.format(year), newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("season_type") != "REG" or not r.get("posteam") or not r.get("fixed_drive"):
                continue
            k = (r["game_id"], r["posteam"], r["fixed_drive"])
            d = drives.setdefault(k, {"week": int(r["week"]), "in20": False, "td": False})
            try:
                if float(r.get("yardline_100") or 99) <= 20:
                    d["in20"] = True
            except ValueError:
                pass
            if (r.get("fixed_drive_result") or "").strip().lower() == "touchdown":
                d["td"] = True
    out = collections.defaultdict(lambda: [0, 0])
    for (g, tm, _), d in drives.items():
        if d["in20"]:
            out[(tm, d["week"])][0] += 1
            out[(tm, d["week"])][1] += d["td"]
    games = {(tm, d["week"]) for (g, tm, _), d in drives.items()}
    path = os.path.join(HERE, "data", f"team_rz_{year}.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["team", "week", "trips", "td_trips"])
        for tm, wk in sorted(games):
            w.writerow([tm, wk] + out[(tm, wk)])
    tr = sum(v[0] for v in out.values()); td = sum(v[1] for v in out.values())
    print(f"  {year}: {len(games)} team-games, {tr / len(games):.2f} trips/game, {td / max(tr, 1):.1%} converted")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", default=[2026])
    for y in ap.parse_args().years:
        build(y)
