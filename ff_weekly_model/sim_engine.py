#!/usr/bin/env python3
"""Drive-by-drive game simulator (2026-12-08, simulator step 3, option 2). Plan: SIMULATOR_PLAN.md.

Joe: "shouldn't a simulator be able to run without projections?" -> option 2: the engine plays every game out drive by
drive from the model's INPUTS (team volume, pass / run mix, each player's share of targets and carries, catch rate,
yards per catch / carry, TD shares, interceptions) and its projection is the average of those games. Floors, ceilings,
boom chances and LINKED outcomes (a QB's big day is his receivers' big day, from the same drives) come out of the
same engine. Inputs: every player's model stat line AFTER Joe's calls (calls, Teams tab, weather override all live
there) + the Vegas line. Pieces fitted from 2021-25 play-by-play: sim_params.json (sim_fit.py).

Per game, N simulations, both teams in the same simulated game:
  1. drives: total drives ~ Normal(2 x 10.45, sd) split between the teams; each drive ends TD / FG / other, at TD
     rates set so the team's average TDs = the model's; plays per drive drawn from real drives of that ending,
     scaled so the team's average plays = the model's.
  2. pass / run: each drive's plays split by the team's pass rate, which moves with the simulated score (2nd half:
     trailing by 7-14 +11 pts, leading by 21+ -23 pts -- pass_script_table); the base rate is set so the average
     attempts = the model's.
  3. players: targets / carries shared out by a Dirichlet-multinomial around the model's shares (game-to-game role
     swings fitted per position); catches binomial at his catch rate; every catch / carry gains yards drawn from
     the real per-play distribution (as a ratio to his average -- long plays included) times his average.
  4. TDs: each TD drive is a pass or run TD at the team's model split; the scorer is drawn by his share of THAT
     game's targets / carries x his TD rate per touch, so a bigger role that day means a better TD chance.
  5. QB: passing yards = his receivers' yards in that game x (model pass yds / model receiving yds); pass TDs = the
     pass-TD drives; INTs Poisson on attempts.
  6. every player's simulated stats are rescaled so their AVERAGE equals the model's exactly (the shape -- floors,
     ceilings, links -- is the simulation's; the average stays the model's, step 2 showed it cannot be beaten).
Nothing live reads this.

    python sim_engine.py --check --dumps <dir>       # backtest: ranges + links vs what happened (2024-26)
    python sim_engine.py --year 2026 --week 14 --out <csv>
"""
import argparse
import collections
import csv
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
PRM = json.load(open(os.path.join(HERE, "sim_params.json")))
N = int(os.environ.get("SIM_N", "4000"))
SIG_GAME = float(os.environ.get("SIM_SIG_GAME", "0.05"))   # shared scoring shock (shootout / slugfest), log scale
SIG_TEAM = float(os.environ.get("SIM_SIG_TEAM", "0.0"))   # each offense's own day
DRIVE_SD = float(os.environ.get("SIM_DRIVE_SD", "1.0"))   # game drive count sd = team drive sd x this
PR_GAME = float(os.environ.get("SIM_PR_GAME", "0.03"))   # shared pass-rate shock (both teams throw more that day)
PR_TEAM = float(os.environ.get("SIM_PR_TEAM", "0.05"))   # each team's own game plan (pass-heavy vs run-heavy)
EFF_GAME = float(os.environ.get("SIM_EFF_GAME", "0.18"))  # shared yards-per-catch swing (both defenses that day)
EXIT = {p: float(os.environ.get(f"SIM_EXIT_{p}", d)) for p, d in (("RB", "0.05"), ("WR", "0.03"), ("TE", "0.03"))}   # chance he leaves early
SACK_FRAC = 0.066           # dropbacks that are sacks (2026 league), so attempts = dropbacks x (1 - SACK_FRAC)
MAXD = 16                   # drive slots per team
STATS = ("tgt", "rec", "recyd", "rectd", "car", "rushyd", "rushtd", "patt", "pyds", "ptd", "int")
W = {"rec": 0.5, "recyd": 0.1, "rectd": 6.0, "rushyd": 0.1, "rushtd": 6.0, "pyds": 0.04, "ptd": 4.0, "int": -2.0}
QS = np.array(PRM["quantiles"])


def num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def _sampler(qvals):
    """inverse CDF from the 1st-99th percentiles (tails stretched past p1 / p99), mean scaled to exactly 1."""
    q = np.array(qvals)
    xs = np.concatenate([[q[0] - (q[1] - q[0])], q, [q[-1] * 1.8]])
    us = np.concatenate([[0.0], QS, [1.0]])
    grid = np.interp(np.linspace(0.0005, 0.9995, 2000), us, xs)
    mu = grid.mean()
    return lambda u: np.interp(u, us, xs) / mu


CATCH = {p: _sampler(v) for p, v in PRM["catch_yds"].items()}
CARRY = {p: _sampler(v) for p, v in PRM["carry_yds"].items()}
ALPHA_T, ALPHA_C = PRM["share_alpha_targets_model"], PRM["share_alpha_carries_model"]   # around the model's shares
EFF = {p: float(os.environ.get(f"SIM_EFF_{p}", d)) for p, d in (("WR", 0.25), ("TE", 0.30), ("RB", 0.25), ("QB", 0.25))}
CATCH_SIG = float(os.environ.get("SIM_CATCH_SIG", "0.35"))   # that game's catch rate, logit scale
DRIVE_PLAYS = {k: np.array(v) for k, v in PRM["drive_plays"].items()}
SCRIPT2 = {int(k): v for k, v in PRM["pass_script_table"]["2"].items() if v is not None}


def script_shift(margin, half2):
    """pass-rate change at this score (team view). 1st half: none (the fitted shape there is selection, not
    script); 2nd half: the fitted table, linear between bin centres."""
    if not half2.any():
        return np.zeros_like(margin)
    ks = sorted(SCRIPT2)
    cx = np.array([7 * k + 3.5 for k in ks])
    cy = np.array([SCRIPT2[k] for k in ks])
    return np.where(half2, np.interp(margin, cx, cy), 0.0)


def team_inputs(players):
    """model totals for one team from its players' stat lines."""
    t = collections.defaultdict(float)
    for p in players:
        for s in STATS:
            t[s] += num(p.get(s))
    t["ttd"] = t["ptd"] + t["rushtd"]
    t["plays"] = t["patt"] / (1 - SACK_FRAC) + t["car"]
    return t


def sim_drives(teams, implied, rng, base_rate, play_scale, td_p):
    """one game: per team (pass plays, runs, pass TDs, rush TDs) arrays of length N."""
    tot = np.clip(np.rint(rng.normal(2 * PRM["drives"]["mean"], PRM["drives"]["sd"] * DRIVE_SD, N)), 14, 2 * MAXD).astype(int)
    first = rng.integers(0, 2, N)                           # who gets the extra drive when odd
    nd = {0: (tot + (first == 0)) // 2, 1: (tot + (first == 1)) // 2}
    margin = np.zeros(N)                                    # team 0's lead
    zg = rng.standard_normal(N)
    zpg = rng.standard_normal(N) * PR_GAME
    prs = {i: zpg + rng.standard_normal(N) * PR_TEAM for i in (0, 1)}
    tdx = {i: td_p[i] * np.exp(SIG_GAME * zg + SIG_TEAM * rng.standard_normal(N) - (SIG_GAME ** 2 + SIG_TEAM ** 2) / 2)
           for i in (0, 1)}
    pts_tot = {0: np.zeros(N), 1: np.zeros(N)}
    out = {i: dict(dropbacks=np.zeros(N), runs=np.zeros(N), ptd=np.zeros(N), rtd=np.zeros(N)) for i in (0, 1)}
    for k in range(MAXD):
        for i in (0, 1):
            live = k < nd[i]
            if not live.any():
                continue
            u = rng.random(N)
            tp_ = np.minimum(tdx[i], 0.8)
            td = (u < tp_) & live
            fg = (~td) & (u < tp_ + PRM["drive_result_rate"]["FG"]) & live
            kind = np.where(td, "TD", np.where(fg, "FG", "other"))
            plays = np.zeros(N)
            for kk in ("TD", "FG", "other"):
                m = kind == kk
                if m.any():
                    plays[m] = rng.choice(DRIVE_PLAYS[kk], m.sum())
            plays = np.floor(plays * play_scale[i] + rng.random(N)) * live     # scaled, rounded at random (no extra noise)
            half2 = k >= nd[i] / 2
            lead = margin if i == 0 else -margin
            rate = np.clip(base_rate[i] + prs[i] + script_shift(lead, half2), 0.15, 0.9)
            db = rng.binomial(plays.astype(int), rate)
            out[i]["dropbacks"] += db
            out[i]["runs"] += plays - db
            is_pass_td = rng.random(N) < teams[i]["ptd"] / max(teams[i]["ttd"], 1e-6)
            out[i]["ptd"] += td & is_pass_td
            out[i]["rtd"] += td & ~is_pass_td
            pts = 7 * td + 3 * fg
            pts_tot[i] += pts
            margin = margin + (pts if i == 0 else -pts)
    out[0]["pts"], out[1]["pts"] = pts_tot[0], pts_tot[1]
    return out


def calibrate(teams, implied, rng):
    """base pass rate, play scale and TD rate per team so the averages match the model (two passes)."""
    exp_d = PRM["drives"]["mean"]
    mean_plays = sum(PRM["drive_result_rate"][k] * DRIVE_PLAYS[k].mean() for k in DRIVE_PLAYS)
    base = {i: teams[i]["patt"] / (1 - SACK_FRAC) / max(teams[i]["plays"], 1) for i in (0, 1)}
    scale = {i: teams[i]["plays"] / (exp_d * mean_plays) for i in (0, 1)}
    tdp = {i: min(teams[i]["ttd"] / exp_d, 0.7) for i in (0, 1)}
    for _ in range(2):
        o = sim_drives(teams, implied, rng, base, scale, tdp)
        for i in (0, 1):
            db, ru = o[i]["dropbacks"].mean(), o[i]["runs"].mean()
            want_db = teams[i]["patt"] / (1 - SACK_FRAC)
            scale[i] *= teams[i]["plays"] / max(db + ru, 1e-6)
            base[i] += (want_db / max(teams[i]["plays"], 1e-6)) - db / max(db + ru, 1e-6)
            got_td = (o[i]["ptd"] + o[i]["rtd"]).mean()
            tdp[i] = min(tdp[i] * teams[i]["ttd"] / max(got_td, 1e-6), 0.75)
    return base, scale, tdp


def share_draw(rng, shares, alphas):
    """Dirichlet around the shares (per-player concentration by position)."""
    # each share's own gamma with mean = his share, variance = share / alpha (alpha by position), then normalised.
    # (2026-12-08: a plain Dirichlet with mixed alphas moved the MEANS -- QB carry share 15% -> 45%, lead RB 65% -> 43%.)
    sh = np.maximum(np.array(shares), 1e-6)
    al = np.array(alphas)
    g = rng.gamma(sh * al, 1.0 / al, (N, len(sh)))
    return g / np.maximum(g.sum(axis=1, keepdims=True), 1e-12)


def apply_exits(rng, dr, poss):
    """in-game exits: with chance EXIT[pos] a player leaves early (plays a random 5-70% of the game); the share he
    loses goes to his same-position teammates who stayed (anyone left, if none) in proportion to their shares."""
    p = np.array([EXIT.get(x, 0.0) for x in poss])
    if not p.any():
        return dr
    out = dr.copy()
    ex = rng.random(dr.shape) < p[None, :]
    lost = out * ex * (1 - rng.uniform(0.05, 0.7, dr.shape))
    out -= lost
    poss = np.array(poss)
    for pos in set(poss):
        same = poss == pos
        rcv = same[None, :] & ~ex
        give = lost[:, same].sum(axis=1)
        w = out * rcv
        tot = w.sum(axis=1)
        ok = tot > 0
        out[ok] += w[ok] * (give[ok] / tot[ok])[:, None]
        rest = ~ok & (give > 0)                          # nobody of his position left: spread over everyone
        if rest.any():
            w2 = out[rest] * (~ex[rest])
            out[rest] += w2 * (give[rest] / np.maximum(w2.sum(axis=1), 1e-12))[:, None]
    return out / np.maximum(out.sum(axis=1, keepdims=True), 1e-12)


def yards(rng, counts, avg, sampler):
    """sum of per-play yards for count plays each (array N)."""
    kmax = int(counts.max()) if counts.size else 0
    if kmax == 0 or avg <= 0:
        return np.zeros(N)
    u = rng.random((N, kmax))
    y = sampler(u) * avg
    mask = np.arange(kmax)[None, :] < counts[:, None]
    return (y * mask).sum(axis=1)


def sim_game(players_by_team, implied, rng):
    """players_by_team: {0: [rows], 1: [rows]} with model stat lines -> {pid: {stat: array N}}."""
    teams = {i: team_inputs(players_by_team[i]) for i in (0, 1)}
    base, scale, tdp = calibrate(teams, implied, rng)
    o = sim_drives(teams, implied, rng, base, scale, tdp)
    geff = np.exp(EFF_GAME * rng.standard_normal(N) - EFF_GAME ** 2 / 2)   # one draw per game, both teams
    res = {"_game": {"margin": o[0]["pts"] - o[1]["pts"], "total": o[0]["pts"] + o[1]["pts"]}}
    for i in (0, 1):
        ps, t = players_by_team[i], teams[i]
        att = o[i]["dropbacks"] * (1 - SACK_FRAC)
        # targets
        rec_ps = [p for p in ps if num(p.get("tgt")) > 0.05]
        tgt_tot = att * (t["tgt"] / max(t["patt"], 1e-6))
        if rec_ps:
            sh = [num(p["tgt"]) / t["tgt"] for p in rec_ps]
            al = [ALPHA_T.get(p["pos"], 50.0) for p in rec_ps]
            dr = apply_exits(rng, share_draw(rng, sh, al), [p["pos"] for p in rec_ps])
            tg = rng.multinomial(np.rint(tgt_tot).astype(int), dr)
        rec_yds_team = np.zeros(N)
        tdw = np.zeros((N, len(rec_ps)))
        for j, p in enumerate(rec_ps):
            r = res.setdefault(p["player_id"], {s: np.zeros(N) for s in STATS})
            n_t = tg[:, j]
            cr = min(max(num(p["rec"]) / max(num(p["tgt"]), 1e-6), 0.02), 0.98)
            lg = math.log(cr / (1 - cr)) + CATCH_SIG * rng.standard_normal(N)          # that game's catch rate
            c = rng.binomial(n_t, 1 / (1 + np.exp(-lg)))
            ypc = num(p["recyd"]) / max(num(p["rec"]), 1e-6)
            e_ = EFF.get(p["pos"], 0.25)
            yd = yards(rng, c, ypc, CATCH.get(p["pos"], CATCH["WR"])) * np.exp(e_ * rng.standard_normal(N) - e_ * e_ / 2) * geff
            r["tgt"], r["rec"], r["recyd"] = n_t.astype(float), c.astype(float), yd
            rec_yds_team += yd
            tdw[:, j] = n_t * (num(p["rectd"]) / max(num(p["tgt"]), 1e-6))
        # receiving TDs: each pass TD to one receiver, weighted by that game's targets x TD rate per target
        if rec_ps:
            ptd = o[i]["ptd"].astype(int)
            w = tdw + 1e-9
            w = w / w.sum(axis=1, keepdims=True)
            rtd = rng.multinomial(ptd, w)
            for j, p in enumerate(rec_ps):
                res[p["player_id"]]["rectd"] = rtd[:, j].astype(float)
        # carries
        run_ps = [p for p in ps if num(p.get("car")) > 0.05]
        if run_ps:
            sh = [num(p["car"]) / t["car"] for p in run_ps]
            al = [ALPHA_C.get(p["pos"], 20.0) for p in run_ps]
            dr = apply_exits(rng, share_draw(rng, sh, al), [p["pos"] for p in run_ps])
            cg = rng.multinomial(np.rint(o[i]["runs"]).astype(int), dr)
            tdw = np.zeros((N, len(run_ps)))
            for j, p in enumerate(run_ps):
                r = res.setdefault(p["player_id"], {s: np.zeros(N) for s in STATS})
                n_c = cg[:, j]
                ypc = num(p["rushyd"]) / max(num(p["car"]), 1e-6)
                r["car"] = n_c.astype(float)
                e_ = EFF.get(p["pos"], 0.25)
                r["rushyd"] = yards(rng, n_c, ypc, CARRY.get(p["pos"], CARRY["RB"])) * np.exp(e_ * rng.standard_normal(N) - e_ * e_ / 2)
                tdw[:, j] = n_c * (num(p["rushtd"]) / max(num(p["car"]), 1e-6))
            w = tdw + 1e-9
            w = w / w.sum(axis=1, keepdims=True)
            ctd = rng.multinomial(o[i]["rtd"].astype(int), w)
            for j, p in enumerate(run_ps):
                res[p["player_id"]]["rushtd"] = ctd[:, j].astype(float)
        # QBs: passing from the team's receivers that game, split by the QBs' share of attempts
        qbs = [p for p in ps if num(p.get("patt")) > 0.5]
        qa = sum(num(p["patt"]) for p in qbs)
        for p in qbs:
            r = res.setdefault(p["player_id"], {s: np.zeros(N) for s in STATS})
            f_ = num(p["patt"]) / qa
            r["patt"] = att * f_
            r["pyds"] = rec_yds_team * (t["pyds"] / max(t["recyd"], 1e-6)) * f_
            r["ptd"] = o[i]["ptd"] * f_
            r["int"] = rng.poisson(np.maximum(att * f_ * num(p["int"]) / max(num(p["patt"]), 1e-6), 0))
    # mean-match every stat to the model (the simulation keeps the shape, the model keeps the average)
    model = {p["player_id"]: p for i in (0, 1) for p in players_by_team[i]}
    if os.environ.get("SIM_RAW") == "1":
        return res
    for pid, r in res.items():
        if pid == "_game":
            continue
        for s in STATS:
            want = num(model[pid].get(s))
            got = r[s].mean()
            if got > 1e-9 and want > 0:
                r[s] = r[s] * (want / got)
            elif want > 0:
                r[s] = np.full(N, want)
        r["pts"] = sum(W[s] * r[s] for s in W)
    return res


def games_lines():
    out = {}
    for r in csv.DictReader(open(os.path.join(DATA, "games.csv"), encoding="utf-8")):
        if r.get("game_type") != "REG" or not r.get("spread_line"):
            continue
        s, T = float(r["spread_line"]), float(r["total_line"])
        out[(r["season"], r["week"], r["home_team"])] = (r["game_id"], 0, T / 2 + s / 2)
        out[(r["season"], r["week"], r["away_team"])] = (r["game_id"], 1, T / 2 - s / 2)
    return out


def run_week(rows, year, week, lines, seed=11):
    """rows: player stat lines (dump columns *_p or live) -> {pid: sims}."""
    rng = np.random.default_rng(seed + 1000 * year + week)
    by_game = collections.defaultdict(lambda: {0: [], 1: []})
    for r in rows:
        g = lines.get((str(year), str(week), r["team"]))
        if g:
            by_game[g[0]][g[1]].append(r)
    res, gm = {}, {}
    for gid, side in by_game.items():
        if side[0] and side[1]:
            r = sim_game(side, None, rng)
            gm[gid] = r.pop("_game")
            res.update(r)
    res["_games"] = gm
    return res


def dump_rows(path):
    out = []
    for r in csv.DictReader(open(path, encoding="utf-8")):
        d = dict(player_id=r["player_id"], player=r["player"], pos=r["pos"], team=r["team"], week=r["week"],
                 proj=r["proj"], actual=r["actual"])
        for s in STATS:
            d[s] = r.get(s + "_p", 0)
            d[s + "_a"] = r.get(s + "_a", 0)
        out.append(d)
    return out


LIVE_COLS = {"tgt": "targets", "rec": "rec", "recyd": "rec_yds", "rectd": "rec_td", "car": "rush_att",
             "rushyd": "rush_yds", "rushtd": "rush_td", "patt": "pass_att", "pyds": "pass_yds", "ptd": "pass_td",
             "int": "pass_int"}


def live_rows(path):
    out = []
    for r in csv.DictReader(open(path, encoding="utf-8")):
        if r["pos"] not in ("QB", "RB", "WR", "TE"):
            continue
        d = dict(player_id=r["player_id"], player=r["player"], pos=r["pos"], team=r["team"], proj=r["half_ppr"])
        for s, c in LIVE_COLS.items():
            d[s] = num(r.get(c))
        out.append(d)
    return out


def p_over(x, line):
    return float(np.mean(x >= line))


def pct(x):
    """a chance as '8.8%' -- Excel opens it as a percentage (2026-12-09: 0.088 read as a plain number)."""
    return f"{100 * x:.0f}%" if x >= 0.095 else f"{100 * x:.1f}%"


def write_week(year, week, proj_path, out_dir, seed=11):
    """players: floor / median / ceiling / boom chances + stat-line ranges; stacks: QB + each pass catcher, and the
    bring-back (QB + the other team's top pass catcher)."""
    rows = live_rows(proj_path)
    res = run_week(rows, year, week, games_lines(), seed)
    res.pop("_games", None)
    by_pid = {r["player_id"]: r for r in rows}
    os.makedirs(out_dir, exist_ok=True)
    pfile = os.path.join(out_dir, f"sim_players_{year}_wk{week:02d}.csv")
    with open(pfile, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["player", "pos", "team", "proj", "floor_p20", "median", "ceiling_p80", "p90", "chance_15plus",
                    "chance_20plus", "chance_25plus", "chance_30plus", "targets_low", "targets_high", "rec_yds_low",
                    "rec_yds_high", "rush_yds_low", "rush_yds_high", "pass_yds_low", "pass_yds_high", "td_chance"])
        # low / high = 20th / 80th percentile, separate number columns (2026-12-09: "3-8" in one cell opened in
        # Excel as a date, 8-Mar)
        order = sorted(res, key=lambda k: -num(by_pid[k]["proj"]))
        for pid in order:
            r, x = by_pid[pid], res[pid]
            pts = x["pts"] + (num(r["proj"]) - x["pts"].mean())      # centred on the projection
            q = lambda a, t: float(np.quantile(a, t))
            rng_ = lambda s: [round(q(x[s], .2)), round(q(x[s], .8))] if num(r[s]) > 0.3 and q(x[s], .8) >= 1 else ["", ""]
            w.writerow([r["player"], r["pos"], r["team"], round(num(r["proj"]), 1), round(q(pts, .2), 1),
                        round(q(pts, .5), 1), round(q(pts, .8), 1), round(q(pts, .9), 1),
                        pct(p_over(pts, 15)), pct(p_over(pts, 20)), pct(p_over(pts, 25)),
                        pct(p_over(pts, 30)), *rng_("tgt"), *rng_("recyd"), *rng_("rushyd"), *rng_("pyds"),
                        pct(float(np.mean((x["rectd"] + x["rushtd"]) >= 0.5))) if r["pos"] != "QB" else ""])   # counts are
                        # mean-matched (a 1-TD game can read .98), so "scored" = .5+
    # stacks
    teams = collections.defaultdict(list)
    for pid in res:
        teams[by_pid[pid]["team"]].append(pid)
    opp = {}
    for (s_, wk_, tm), (gid, side, _) in games_lines().items():
        if s_ == str(year) and wk_ == str(week):
            opp.setdefault(gid, {})[side] = tm
    opp_of = {}
    for g, sd in opp.items():
        if len(sd) == 2:
            opp_of[sd[0]], opp_of[sd[1]] = sd[1], sd[0]
    sfile = os.path.join(out_dir, f"sim_stacks_{year}_wk{week:02d}.csv")
    with open(sfile, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        # correlation: how their scores move together (0 unrelated, 1 always together); both_big_game: chance both
        # beat their own ceiling (80th percentile) the same week -- 4% if they were unrelated (Joe 2026-12-09: the
        # always-4% column dropped, "link" renamed)
        w.writerow(["qb", "team", "with", "with_pos", "kind", "qb_proj", "with_proj", "correlation", "both_big_game",
                    "stack_median", "stack_ceiling_p80", "stack_p90"])
        for tm, pids in teams.items():
            qbs = sorted([p for p in pids if by_pid[p]["pos"] == "QB"], key=lambda p: -num(by_pid[p]["proj"]))
            if not qbs or num(by_pid[qbs[0]]["proj"]) < 8:
                continue
            qb = qbs[0]
            cat = sorted([p for p in pids if by_pid[p]["pos"] in ("WR", "TE", "RB") and num(by_pid[p]["tgt"]) >= 3],
                         key=lambda p: -num(by_pid[p]["proj"]))[:4]
            ot = opp_of.get(tm)
            back = sorted([p for p in teams.get(ot, []) if by_pid[p]["pos"] in ("WR", "TE")],
                          key=lambda p: -num(by_pid[p]["proj"]))[:1]
            for p, kind in [(c, "stack") for c in cat] + [(b, "bring-back") for b in back]:
                a_, b_ = res[qb]["pts"], res[p]["pts"]
                a_ = a_ + (num(by_pid[qb]["proj"]) - a_.mean())
                b_ = b_ + (num(by_pid[p]["proj"]) - b_.mean())
                ba, bb = np.quantile(a_, .8), np.quantile(b_, .8)          # "boom" = above his own ceiling
                both = float(np.mean((a_ > ba) & (b_ > bb)))
                st = a_ + b_
                w.writerow([by_pid[qb]["player"], tm, by_pid[p]["player"], by_pid[p]["pos"], kind,
                            round(num(by_pid[qb]["proj"]), 1), round(num(by_pid[p]["proj"]), 1),
                            round(float(np.corrcoef(a_, b_)[0, 1]), 2), pct(both),
                            round(float(np.median(st)), 1), round(float(np.quantile(st, .8)), 1),
                            round(float(np.quantile(st, .9)), 1)])
    print(f"  wrote {pfile}")
    print(f"  wrote {sfile}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dumps")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--years", default="2024,2025,2026")
    ap.add_argument("--year", type=int)
    ap.add_argument("--week", type=int)
    ap.add_argument("--proj", help="projections csv (default data/projections_<yr>_wk<NN>.csv)")
    ap.add_argument("--out", default=os.path.join(HERE, "sim_out"))
    a = ap.parse_args()
    if a.check:
        import sim_check
        sim_check.run(a.dumps, [int(y) for y in a.years.split(",")])
    elif a.year and a.week:
        write_week(a.year, a.week, a.proj or os.path.join(DATA, f"projections_{a.year}_wk{a.week:02d}.csv"), a.out)


if __name__ == "__main__":
    main()
