#!/usr/bin/env python3
"""Fit the drive-by-drive simulator's pieces from nflverse play-by-play (2026-12-08, simulator step 3).

Writes ff_weekly_model/sim_params.json, read by sim_engine.py:
  drives        drives per team per game (mean, sd) and the gap between the two teams
  drive_plays   plays (dropbacks + runs) per drive, by how the drive ended (TD / FG / other): the empirical counts
  pass_script   pass rate shift by score margin at the snap (logit, per 7 points), 1st half and 2nd half
  catch_yds     yards per catch, by position, as a ratio to the player's season yards per catch (empirical quantiles)
  carry_yds     yards per carry for backs and QBs the same way
  share_alpha   game-to-game spread of target / carry shares (Dirichlet-multinomial concentration), by position
Nothing live reads this.

    python sim_fit.py --years 2021 2025
"""
import argparse
import collections
import csv
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PBP = os.path.join(ROOT, "ff_utilization", "cached", "nflverse", "pbp_{y}.csv")
QS = [i / 100 for i in range(1, 100)]


def f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def positions():
    pos = {}
    for y in range(2021, 2027):
        fp = os.path.join(HERE, "data", f"stats_player_week_{y}.csv")
        if not os.path.exists(fp):
            continue
        for r in csv.DictReader(open(fp, encoding="utf-8")):
            pos[r["player_id"]] = r["position"]
    return pos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs=2, type=int, default=[2021, 2025])
    a = ap.parse_args()
    POS = positions()
    drives_tg = collections.Counter()               # (game, team) -> drives
    drive_plays = collections.defaultdict(list)     # result -> plays
    script = collections.defaultdict(lambda: [0, 0])  # (half, margin bin) -> [pass, plays]
    team_pass = collections.defaultdict(lambda: [0, 0])  # (game, team) -> [pass, plays] for the logit baseline
    snaps = []                                      # (game, team, half, margin, is_pass)
    catches = collections.defaultdict(list)         # (season, player) -> yards
    carries = collections.defaultdict(list)
    tg_targets = collections.defaultdict(lambda: collections.Counter())   # (game, team) -> player -> targets
    tg_carries = collections.defaultdict(lambda: collections.Counter())
    for y in range(a.years[0], a.years[1] + 1):
        fp = PBP.format(y=y)
        cur = {}                                    # (game, drive) -> [team, plays, result]
        for r in csv.DictReader(open(fp, encoding="utf-8")):
            if r.get("season_type", "REG") not in ("REG", "") or not r["posteam"]:
                continue
            g, tm = r["game_id"], r["posteam"]
            is_pass = r["pass"] == "1"
            is_run = r["rush"] == "1"
            if not (is_pass or is_run) or r.get("two_point_attempt") == "1":
                continue
            key = (g, r["fixed_drive"])
            d = cur.setdefault(key, [tm, 0, r["fixed_drive_result"]])
            d[1] += 1
            q = int(f(r["qtr"], 1))
            m = f(r["score_differential"])
            snaps.append((g, tm, 1 if q <= 2 else 2, m, 1 if is_pass else 0))
            if is_pass and r["receiver_player_id"]:
                tg_targets[(g, tm)][r["receiver_player_id"]] += 1
                if r["complete_pass"] == "1":
                    catches[(y, r["receiver_player_id"])].append(f(r["yards_gained"]))
            if is_run and r["rusher_player_id"] and r.get("qb_scramble") != "1":
                tg_carries[(g, tm)][r["rusher_player_id"]] += 1
                carries[(y, r["rusher_player_id"])].append(f(r["yards_gained"]))
        for (g, _), (tm, n, res) in cur.items():
            drives_tg[(g, tm)] += 1
            k = "TD" if res == "Touchdown" else "FG" if res == "Field goal" else "other"
            drive_plays[k].append(n)
        print(f"  {y}: {len(cur)} drives", flush=True)
    # drives per team-game
    dv = np.array(list(drives_tg.values()))
    games = collections.defaultdict(list)
    for (g, tm), n in drives_tg.items():
        games[g].append(n)
    gaps = np.array([abs(v[0] - v[1]) for v in games.values() if len(v) == 2])
    # pass rate by margin: logit of the pass rate relative to the team-game's own rate, per 7 points
    tgr = collections.defaultdict(lambda: [0, 0])       # baseline = the team's SEASON pass rate (a team-game
    for g, tm, h, m, p in snaps:                        # baseline hides most of the script: a team that trails
        tgr[(g[:4], tm)][0] += p                        # all game already has a high pass rate that game)
        tgr[(g[:4], tm)][1] += 1
    xs, ys, hs = [], [], []
    for g, tm, h, m, p in snaps:
        pr = (tgr[(g[:4], tm)][0] + 0.5) / (tgr[(g[:4], tm)][1] + 1)
        xs.append(max(-28, min(28, m)) / 7.0)
        ys.append(p - pr)
        hs.append(h)
    xs, ys, hs = np.array(xs), np.array(ys), np.array(hs)
    slope, table = {}, {}
    for h in (1, 2):                                       # binned shape too (per 7 points, -4..+3 -> -28..+28)
        m_ = hs == h
        table[str(h)] = {str(lo): (float(ys[m_ & (xs >= lo) & (xs < lo + 1)].mean())
                                   if (m_ & (xs >= lo) & (xs < lo + 1)).sum() > 300 else None) for lo in range(-4, 4)}
    for h in (1, 2):
        m_ = hs == h
        b = float(np.polyfit(xs[m_], ys[m_], 1)[0])          # pass-rate points per 7 of margin
        slope[str(h)] = b
        for lo in (-4, -3, -2, -1, 0, 1, 2, 3):                # shape check: mean deviation by margin bin
            mm = m_ & (xs >= lo) & (xs < lo + 1)
            if mm.sum() > 500:
                print(f"  half {h} margin {7*lo:+d}..{7*lo+7:+d}: pass rate vs season {ys[mm].mean():+.3f} (n {mm.sum()})")
    # yards per catch / carry as a ratio to the player's season average (players with 15+)
    def ratios(d, pos_of, keep, min_n):
        out = collections.defaultdict(list)
        for (y, pid), v in d.items():
            p = pos_of.get(pid)
            if p not in keep or len(v) < min_n:
                continue
            mu = sum(v) / len(v)
            if mu <= 1.0:
                continue
            out[p] += [x / mu for x in v]
        return {p: [float(np.quantile(v, q)) for q in QS] for p, v in out.items()}
    catch_q = ratios(catches, POS, ("WR", "TE", "RB"), 15)
    carry_q = ratios(carries, POS, ("RB", "QB", "WR"), 15)
    # Dirichlet-multinomial concentration: Var(x) = n p (1-p) (n + a) / (1 + a), p = his season share
    def alpha(tg, pos_of, keep):
        season = collections.defaultdict(lambda: [0, 0])          # (season, team, pid) -> [his, team]
        for (g, tm), c in tg.items():
            y = g[:4]
            n = sum(c.values())
            for pid, k in c.items():
                season[(y, tm, pid)][0] += k
            for pid in list(c):
                pass
            season[(y, tm, "_team")][1] += n
        out = {}
        for p in keep:
            num_, den_ = 0.0, 0.0
            for (g, tm), c in tg.items():
                y = g[:4]
                n = sum(c.values())
                tot = season[(y, tm, "_team")][1]
                for pid, k in c.items():
                    if pos_of.get(pid) != p:
                        continue
                    sp = season[(y, tm, pid)][0] / tot if tot else 0
                    if sp < 0.05:
                        continue
                    num_ += (k - n * sp) ** 2
                    den_ += n * sp * (1 - sp)
            ratio = num_ / den_ if den_ else 1.0                    # = (n + a) / (1 + a) at the typical n
            nbar = 35.0 if p in ("WR", "TE") else 25.0
            out[p] = float((nbar - ratio) / (ratio - 1)) if ratio > 1 else 200.0
        return out
    params = {
        "drives": {"mean": float(dv.mean()), "sd": float(dv.std()), "gap_mean": float(gaps.mean())},
        "drive_plays": {k: [int(x) for x in v] for k, v in drive_plays.items()},
        "drive_result_rate": {k: len(v) / sum(len(x) for x in drive_plays.values()) for k, v in drive_plays.items()},
        "pass_script": slope, "pass_script_table": table,
        "catch_yds": catch_q, "carry_yds": carry_q, "quantiles": QS,
        "share_alpha_targets": alpha(tg_targets, POS, ("WR", "TE", "RB")),
        "share_alpha_carries": alpha(tg_carries, POS, ("RB", "QB", "WR")),
        "years": a.years,
    }
    json.dump(params, open(os.path.join(HERE, "sim_params.json"), "w"))
    print(json.dumps({k: v for k, v in params.items() if k not in ("drive_plays", "catch_yds", "carry_yds", "quantiles")}, indent=1))
    for k, v in params["drive_plays"].items():
        print(f"  plays per {k} drive: mean {np.mean(v):.1f} sd {np.std(v):.1f}")
    for p, q in catch_q.items():
        print(f"  catch yds / his avg, {p}: p10 {q[9]:.2f} p50 {q[49]:.2f} p90 {q[89]:.2f} p99 {q[98]:.2f}")
    for p, q in carry_q.items():
        print(f"  carry yds / his avg, {p}: p10 {q[9]:.2f} p50 {q[49]:.2f} p90 {q[89]:.2f} p99 {q[98]:.2f}")


if __name__ == "__main__":
    main()
