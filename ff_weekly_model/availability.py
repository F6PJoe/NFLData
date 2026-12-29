#!/usr/bin/env python3
"""Who is playing this week, and how much -- applied BEFORE share normalisation.

This is the layer that decides which players compete for a team's touches. It
is a filter on the pool, not a projection: the model never predicts whether
someone will play. Official designations, roster transactions and Joe's own
call decide that, in this order of authority:

  1. roster status      RES / EXE / CUT / DEV / INA / RET  -> removed
                        (catches IR, the commissioner's exempt list, practice
                         squad and cuts -- none of which are "injuries" and
                         none of which any injury feed reports)
  2. injury report      Out / Doubtful                     -> removed
  3. rotation check     no snaps last week AND listed 3rd or deeper -> removed
                        (a healthy scratch nobody designates; kept conservative
                         so a returning starter listed 1st or 2nd is never cut)
  4. Joe's review sheet the Questionable calls, which OVERRIDE the above

Returns a multiplier per player: 0.0 removes him and hands his share to his
teammates, 1.0 is untouched, and values between scale him down and give the
remainder back to the position group.

Every exclusion carries a reason, so a surprising projection can always be
traced to the file that caused it.
"""

import collections
import csv
import datetime
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dccache import depth_cached as _depth_cached  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
UTIL = os.path.join(os.path.dirname(HERE), "ff_utilization", "cached", "nflverse")

PLAYABLE_STATUS = {"ACT"}
BLOCKING_REPORT = {"Out", "Doubtful"}
# Sleeper statuses that mean "cannot play", beyond the two above. These are
# administrative facts rather than judgement calls, so they are applied and
# not put on the review sheet. nflverse roster status is supposed to catch
# them, but it lagged badly -- Jonathon Brooks sat on IR with an abdominal
# injury while nflverse still read ACT, and the model handed him 5.4 points
# and a slice of Carolina's backfield.
SLEEPER_BLOCKING = {"IR", "PUP", "Sus", "DNR", "COV", "NA"}
STATUS_MEANING = {"RES": "injured reserve", "EXE": "exempt list", "CUT": "released",
                  "DEV": "practice squad", "INA": "inactive", "RET": "retired",
                  "TRD": "traded"}


def _roster_status(year, week=None):
    """Latest status AT OR BEFORE `week`. Using the newest row regardless of
    week leaks the future into a backfilled projection -- a player placed on IR
    after week 1 would be scrubbed from the week 1 slate."""
    path = os.path.join(DATA, f"roster_{year}.csv")
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            pid, wk = r.get("gsis_id"), int(r.get("week") or 0)
            if not pid or (week is not None and wk > week):
                continue
            prev = out.get(pid)
            if prev is None or wk >= prev[1]:
                out[pid] = (r.get("status", ""), wk)
    return {p: s for p, (s, _) in out.items()}


def _roster_status_week(year, week=None):
    """pid -> the week of his latest roster row at or before `week` (see _roster_status)."""
    path = os.path.join(DATA, f"roster_{year}.csv")
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            pid, wk = r.get("gsis_id"), int(r.get("week") or 0)
            if pid and (week is None or wk <= week) and wk >= out.get(pid, -1):
                out[pid] = wk
    return out


def _roster_team(year, week=None):
    """pid -> team of his latest roster row at or before `week`."""
    path = os.path.join(DATA, f"roster_{year}.csv")
    out = {}
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                pid, wk = r.get("gsis_id"), int(r.get("week") or 0)
                if pid and (week is None or wk <= week) and wk >= out.get(pid, ("", -1))[1]:
                    out[pid] = (r.get("team", ""), wk)
    return {p: t for p, (t, _) in out.items()}


def _designated_return(year, week):
    """Players whose latest roster row at or before `week` is reserve,
    designated for return (status_description_abbr R48)."""
    path = os.path.join(DATA, f"roster_{year}.csv")
    if not os.path.exists(path):
        return set()
    out = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            pid, wk = r.get("gsis_id"), int(r.get("week") or 0)
            if not pid or wk > week:
                continue
            if pid not in out or wk >= out[pid][1]:
                out[pid] = (r.get("status_description_abbr", ""), wk)
    return {p for p, (a, _) in out.items() if a == "R48"}


def _injury_report(year, week):
    path = os.path.join(DATA, f"injuries_{year}.csv")
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["week"] == str(week) and r.get("gsis_id"):
                out[r["gsis_id"]] = r.get("report_status", "")
    return out


SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def norm_name(s):
    """Lowercase, strip punctuation and generational suffixes."""
    s = (s or "").lower()
    s = "".join(c for c in s if c.isalnum() or c.isspace())
    parts = [p for p in s.split() if p not in SUFFIXES]
    return " ".join(parts)


@_depth_cached(None)
def _gsis_by_name(year):
    """(name, team) and name -> gsis_id, from the newest depth-chart snapshot.

    Sleeper leaves gsis_id null for most players -- 84% of tagged skill players
    when this was written, including starting quarterbacks -- so matching on it
    alone silently loses them. Name plus team is the fallback.
    """
    path = os.path.join(DATA, f"depth_charts_{year}.csv")
    if not os.path.exists(path):
        return {}, {}
    snaps = collections.defaultdict(list)
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("gsis_id") and r.get("player_name"):
                snaps[r["dt"]].append((r["player_name"], r["team"], r["gsis_id"]))
    if not snaps:
        return {}, {}
    pair, solo = {}, collections.defaultdict(set)
    for nm, tm, gid in snaps[max(snaps)]:
        pair[(norm_name(nm), tm)] = gid
        solo[norm_name(nm)].add(gid)
    # a bare name is only safe where it is unambiguous
    return pair, {n: next(iter(g)) for n, g in solo.items() if len(g) == 1}


SLEEPER = os.path.join(os.path.dirname(HERE), "ff_projections", "cached", "sleeper")


def sleeper_tags(year=None, before=None):
    """gsis_id -> (status, body part) from the newest cached Sleeper snapshot.

    A SECOND injury source, and on most days a faster one. The official report
    is a Wednesday-to-Friday artifact: on Tuesday it is empty, while Sleeper is
    already carrying what beat reporters filed over the weekend. It has no week
    column -- it describes right now -- so the cache's age is what matters, and
    the caller is expected to surface it.
    """
    blob, stamp = _sleeper_blob(before)
    if not blob:
        return {}, None
    pair, solo = _gsis_by_name(year) if year else ({}, {})
    out = {}
    for v in blob.values():
        if not isinstance(v, dict):
            continue
        st = v.get("injury_status")
        if not st:
            continue
        gid = v.get("gsis_id")
        if not gid:
            nm = norm_name(f"{v.get('first_name','')} {v.get('last_name','')}")
            gid = pair.get((nm, v.get("team"))) or solo.get(nm)
        if gid:
            out[gid] = (st, v.get("injury_body_part") or "")
    return out, stamp


def _sleeper_blob(before=None):
    """Newest snapshot -- or, with before="YYYY-MM-DD", the newest one dated
    strictly earlier (what Sleeper said before that day)."""
    if not os.path.isdir(SLEEPER):
        return None, None
    snaps = sorted(f for f in os.listdir(SLEEPER)
                   if f.startswith("players_nfl_") and f.endswith(".json")
                   and (before is None or f[len("players_nfl_"):-len(".json")] < before))
    if not snaps:
        return None, None
    with open(os.path.join(SLEEPER, snaps[-1]), encoding="utf-8") as fh:
        return json.load(fh), snaps[-1][len("players_nfl_"):-len(".json")]


def sleeper_meta(year=None):
    """gsis_id -> {player, pos, team} for anyone Sleeper knows about.

    Needed because a player Sleeper has already ruled out is filtered before
    the projections file is written, so his name has to come from somewhere
    else for the review sheet to be able to list him.
    """
    blob, _ = _sleeper_blob()
    if not blob:
        return {}
    pair, solo = _gsis_by_name(year) if year else ({}, {})
    out = {}
    for v in blob.values():
        if not isinstance(v, dict):
            continue
        nm = f"{v.get('first_name','')} {v.get('last_name','')}".strip()
        gid = v.get("gsis_id") or pair.get((norm_name(nm), v.get("team")))             or solo.get(norm_name(nm))
        if gid:
            out[gid] = {"player": nm, "pos": v.get("position") or "-",
                        "team": v.get("team") or "-"}
    return out


def _last_week_snaps(year, week):
    """-> ({team: {player: offense snaps}} in EACH TEAM's most recent game
    before `week`, {team: that week}). Per team, not one league week: a team
    coming off a bye has no snaps "last week", and the rotation check was
    removing every player listed 3rd or lower on it (Miami wk7 2026, off its
    wk6 bye: Kevin Coleman Jr., 17% of the targets, "no snaps in wk6")."""
    path = os.path.join(UTIL, f"snaps_{year}.csv")
    xwalk = {}
    px = os.path.join(UTIL, "players.csv")
    if os.path.exists(px):
        with open(px, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("pfr_id") and r.get("gsis_id"):
                    xwalk[r["pfr_id"]] = r["gsis_id"]
    if not os.path.exists(path):
        return {}, None
    byteam = collections.defaultdict(lambda: collections.defaultdict(dict))
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            g = xwalk.get(r.get("pfr_player_id"))
            if g and r.get("game_type") == "REG" and int(r["week"]) < week:
                byteam[r.get("team")][int(r["week"])][g] = float(r.get("offense_snaps") or 0)
    snaps, last = {}, {}
    for tm, wks in byteam.items():
        lw = max(wks)
        last[tm] = lw
        snaps[tm] = wks[lw]
    return snaps, last


def _ord(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1:'st', 2:'nd', 3:'rd'}.get(n % 10, 'th')}"


def _signed_news(year, days=6):
    """player_ids whose newest roster-move news item (last `days` days) is a signing / elevation."""
    import datetime
    path = os.path.join(DATA, f"news_{year}.csv")
    if not os.path.exists(path):
        return set()
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    newest = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if set((r.get("tags") or "").split()) & {"CUT", "SIGNED"}:
                if r["player_id"] not in newest or r["published"] > newest[r["player_id"]]["published"]:
                    newest[r["player_id"]] = r
    return {pid for pid, r in newest.items() if "SIGNED" in r["tags"].split() and r["published"] >= since}


def _cut_news(year, days=None):
    """player_id -> (team that cut him, date) when his newest CUT / SIGNED / TRADE news item is a CUT (within `days`
    if set). 2026-12-19 (Joe: "marquise brown is no longer on the eagles"): a 21-day limit let Hollywood Brown, cut by
    PHI 2026-11-13, back onto the Eagles' wk15 projections. No limit now -- build() keeps a cut only until he plays a
    game for that team again (_played_for_after)."""
    import datetime
    path = os.path.join(DATA, f"news_{year}.csv")
    if not os.path.exists(path):
        return {}
    since = ((datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
             if days else "0000")
    newest = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            t = set((r.get("tags") or "").split())
            if not t & {"CUT", "SIGNED", "TRADE"}:
                continue
            if r["player_id"] not in newest or r["published"] > newest[r["player_id"]]["published"]:
                newest[r["player_id"]] = r
    return {pid: (r["team"], r["published"][:10]) for pid, r in newest.items()
            if "CUT" in r["tags"].split() and r["published"] >= since}


def _played_for_after(year, pid, team, day):
    """True when he has a stat line for `team` in a game played after `day` (YYYY-MM-DD) -- re-signed and playing."""
    gpath, spath = os.path.join(DATA, "games.csv"), os.path.join(DATA, f"stats_player_week_{year}.csv")
    if not (os.path.exists(gpath) and os.path.exists(spath)):
        return False
    gd = {}
    for g in csv.DictReader(open(gpath, newline="", encoding="utf-8")):
        if g["season"] == str(year):
            gd[(int(g["week"]), g["home_team"])] = gd[(int(g["week"]), g["away_team"])] = g["gameday"]
    for r in csv.DictReader(open(spath, newline="", encoding="utf-8")):
        if r.get("player_id") == pid and r.get("team") == team and gd.get((int(r["week"]), team), "") > day:
            return True
    return False



def _espn_in_play(e, tag_date, last_game=None):
    """ESPN has him Questionable / Active and is as new as the Sleeper copy, or (last_game given, Tuesdays) newer than
    his team's last game."""
    d = str(e.get("date", ""))
    return e.get("status") in ("Questionable", "Active", "Probable") and (
        d >= str(tag_date or "") or bool(last_game and d > last_game))


def _is_tuesday():
    """Tuesday in New York (the cloud runs on UTC)."""
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo("America/New_York")).weekday() == 1


def build(year, week, *, candidates, depth_rank=None, review=None, positions=None):
    """candidates: {player_id: team}. -> ({pid: multiplier}, {pid: reason}).

    positions ({pid: pos}) lets the rotation check use a player's rank among
    the players still AVAILABLE, not his printed depth-chart slot. Without it,
    a team's RB3 was cut for being "listed 3rd" even when the RB2 ahead of him
    was out -- which in week 3 2026 handed Jaylen Warren 100% of Pittsburgh's
    carries once Rico Dowdle was ruled out.
    """
    status = _roster_status(year, week)
    roster_team = _roster_team(year, week)
    signed_news = _signed_news(year)
    report = _injury_report(year, week)
    dtr = _designated_return(year, week)

    # THIS WEEK'S official game designation outranks a roster status: a
    # player listed Questionable has been designated to return / activated
    # (Jordan Mason MIN wk7 2026: Questionable, roster still "RES"). So does
    # NO designation for a player designated to return who is on this week's
    # practice report (Jadarian Price SEA wk8 2026, Joe: "doesn't carry an
    # injury designation ... sounds like he will play").
    def off_reserve(pid):
        rep_ = report.get(pid)
        return rep_ == "Questionable" or (rep_ == "" and pid in dtr)
    tags, _tag_date = sleeper_tags(year)
    # ESPN's live injury list (espn_injuries.py): when it is newer and says the player is still in play
    # (Questionable / Active), a Sleeper "Out" does not remove him (2026-12-02: Sleeper had Higbee and Purdy
    # Out early in the week while both practiced and ESPN listed them Questionable -- Mac Jones was projected
    # as the 49ers' starter). The official report and game-day inactives still decide.
    try:
        import espn_injuries as _ei
        _espn, _espn_at = _ei.load(year)
    except Exception:
        _espn, _espn_at = {}, ""
    # TUESDAY (2026-12-29, Joe on Bijan / London / Charbonnet: "I'm fine with the injury status from ESPN overruling
    # Sleeper on the first runs (maybe Tuesday only)"): Sleeper's "Out" is still LAST week's until practice reports start,
    # so on Tuesday an ESPN Questionable / Active dated AFTER his team's last game keeps him in play.
    tue_, last_gm = _is_tuesday(), {}
    if tue_:
        for g_ in csv.DictReader(open(os.path.join(DATA, "games.csv"), newline="", encoding="utf-8")):
            if g_["season"] == str(year) and int(g_["week"]) < int(week):
                for t_ in (g_["home_team"], g_["away_team"]):
                    last_gm[t_] = max(last_gm.get(t_, ""), g_["gameday"])
    snaps, snap_week = _last_week_snaps(year, week)
    depth_rank = depth_rank or {}
    review = review or {}
    status_wk = _roster_status_week(year, week)

    def played_since(pid):
        """STALE RESERVE STATUS (2026-12-17, Joe: "tracy played last week. so he is not on IR"): nflverse's weekly
        roster still had Tyrone Tracy (NYG) as RES for wks 13-14 after he played wk14. A reserve / non-playable
        status counts only if it is NEWER than his team's last game; if he took offensive snaps in that game and
        the roster row is from that week or earlier, it is outdated. A new IR placement still blocks him through
        the injury report, Sleeper and ESPN below."""
        tm_ = candidates.get(pid)
        lw = snap_week.get(tm_) if snap_week else None
        return bool(lw and snaps.get(tm_, {}).get(pid, 0) > 0 and status_wk.get(pid, 0) <= lw)

    # who is gone for a reason that has nothing to do with the rotation check,
    # so that everyone behind them moves up a slot before it runs
    gone = set()
    for pid in candidates:
        st = status.get(pid)
        rep = report.get(pid, "")
        tag = "" if rep else tags.get(pid, ("", ""))[0]
        if st and st not in PLAYABLE_STATUS and off_reserve(pid):
            st = None
        if st and st not in PLAYABLE_STATUS and played_since(pid):
            st = None
        # a roster row from ANOTHER team is stale: he has moved since (Kendre Miller: "CUT" by NO,
        # then signed by DAL -- 2026-11-12, Joe: "it needs to ... know if they were picked up again")
        if st and st not in PLAYABLE_STATUS and roster_team.get(pid) and roster_team[pid] != candidates[pid]:
            st = None
        # PRACTICE SQUAD but he played offense in his team's last game = a game-day elevation that
        # is likely to repeat (Elijah Mitchell PHI wk9 2026, 57% of the snaps in wk8; Khalil
        # Herbert ATL). Joe 2026-11-12. Out / Doubtful / Sleeper tags below still remove him.
        if st == "DEV" and snaps.get(candidates[pid], {}).get(pid, 0) > 0:
            st = None
        # ...or the news says he was signed / elevated / promoted in the last 6 days (a first call-up,
        # before he has any snaps -- Joe 2026-11-12: "it won't catch practice squad players if they
        # are activated before then")
        if st == "DEV" and pid in signed_news:
            st = None
            if tag == "IR":   # Sleeper's IR tag is the same roster status
                tag = ""
        if ((st and st not in PLAYABLE_STATUS) or rep in BLOCKING_REPORT
                or tag in BLOCKING_REPORT or tag in SLEEPER_BLOCKING
                or review.get(pid) == 0.0):
            gone.add(pid)

    def live_rank(pid):
        r = depth_rank.get(pid, 1)
        if not positions or pid not in positions:
            return r
        tm, po = candidates[pid], positions[pid]
        ahead = sum(1 for q, t in candidates.items()
                    if q != pid and t == tm and positions.get(q) == po
                    and depth_rank.get(q, 99) < r and q not in gone)
        return ahead + 1

    # a player whose empty last week was an INJURY, not the bench: officially
    # Questionable now (designated to return), or ruled out / on reserve last
    # week. Only these skip the rotation check -- a practice-report listing
    # alone does not (Hollywood Brown, Sills: healthy depth, rightly removed).
    # "Last week" is his TEAM's last game, the one the snaps come from -- off a
    # bye, week-1 has no report (Tre Harris LAC wk8 2026: Out wk6, bye wk7,
    # limited and undesignated wk8, removed as "no snaps in wk6").
    prev, prev_rep = {}, {}

    def returning(pid):
        if report.get(pid) == "Questionable":
            return True
        lw = snap_week.get(candidates[pid], week - 1)
        if lw not in prev:
            prev[lw] = (_injury_report(year, lw), _roster_status(year, lw)) if lw and lw >= 1 else ({}, {})
        if prev[lw][0].get(pid) in BLOCKING_REPORT or prev[lw][1].get(pid) in ("RES", "PUP", "EXE"):
            return True
        # ...or HELD OUT one more game after the injury (2026-12-24, Kayshon Boutte HOU: Out wks 12-14, full practice and
        # inactive wk15, off the report wk16, listed 5th -> removed on a night he was active). Inactive for the last game
        # and ruled Out / Doubtful in the 4 weeks before it = injury, not the bench. Game-day inactives still remove him.
        if prev[lw][1].get(pid) == "INA":
            for w_ in range(max(lw - 4, 1), lw):
                if w_ not in prev_rep:
                    prev_rep[w_] = _injury_report(year, w_)
                if prev_rep[w_].get(pid) in BLOCKING_REPORT:
                    return True
        return False

    cut_news = _cut_news(year)
    mult, reason = {}, {}
    for pid in candidates:
        st = status.get(pid)
        # off reserve (see off_reserve above); Out / Doubtful are handled just
        # below either way
        if st and st not in PLAYABLE_STATUS and off_reserve(pid):
            st = None
        if st and st not in PLAYABLE_STATUS and played_since(pid):
            st = None
        if st and st not in PLAYABLE_STATUS:
            mult[pid] = 0.0
            reason[pid] = f"roster: {STATUS_MEANING.get(st, st)}"
            continue
        rep = report.get(pid, "")
        if rep in BLOCKING_REPORT:
            mult[pid] = 0.0
            reason[pid] = f"injury report: {rep}"
            continue
        # Sleeper only gets a say where the official report is silent -- an
        # official designation always outranks an aggregated one.
        if not rep:
            tag, part = tags.get(pid, ("", ""))
            if tag == "IR" and off_reserve(pid):
                tag = ""
            e_ = _espn.get(pid) or {}
            if tag and tag != "IR" and _espn_in_play(e_, _tag_date, last_gm.get(candidates[pid])):
                tag = ""                        # ESPN's newer report keeps him in play
            if tag in BLOCKING_REPORT or tag in SLEEPER_BLOCKING:
                mult[pid] = 0.0
                reason[pid] = f"sleeper: {tag}" + (f" ({part})" if part else "")
                continue
        # CUT in the news by this team in the last 3 weeks (news.py CUT tag) -- the weekly roster
        # file can lag a Saturday cut by days (Kendre Miller NO, cut 2026-11-07, projected as the
        # lead back on Sunday). Joe's sheet call still wins below.
        if (cut_news.get(pid, (None,))[0] == candidates[pid]
                and not _played_for_after(year, pid, candidates[pid], cut_news[pid][1])):
            mult[pid] = 0.0
            reason[pid] = "news: cut by his team"
            continue
        # rotation check -- conservative on purpose. Not for a player on THIS
        # week's injury report: his empty last week was the injury, not the
        # bench (Jordan Mason MIN wk7 2026: off IR, Questionable, listed 4th
        # on the chart while on reserve, so "no snaps in wk6, 4th" removed him)
        tm_ = candidates[pid]
        # ...and a player who MOVES UP because someone ahead of him is out this week is not "3rd or deeper"
        # by last week's standard (2026-11-29, Joe: "abdullah is on the roster, why would he not show up?" --
        # Tuten OUT, Abdullah 4th -> 3rd, no snaps in wk11 as the 4th back -> removed; the sites gave him ~5
        # carries as Rodriguez's early-down backup). One step deeper is allowed for each such absence.
        moved_ = 0
        if positions and pid in positions:
            moved_ = sum(1 for q, t in candidates.items() if q != pid and t == tm_ and q in gone
                         and positions.get(q) == positions[pid] and depth_rank.get(q, 99) < depth_rank.get(pid, 1))
        if tm_ in snap_week and live_rank(pid) >= 3 + moved_ and not returning(pid):
            # ...nor for a player TRADED in: no snaps in his new team's last game is the trade,
            # not the bench (Keenan Allen IND -> SF wk10 2026: 56% of IND's snaps in wk9, listed
            # 4th on SF's chart -> removed). Snaps for ANY team in its last game count.
            if not any(snaps.get(t_, {}).get(pid, 0) > 0 for t_ in snaps):
                mult[pid] = 0.0
                reason[pid] = (f"rotation: no snaps in {tm_}'s last game (wk{snap_week[tm_]}) "
                               f"(effectively {_ord(live_rank(pid))})")
                continue
        mult[pid] = 1.0

    # Joe's calls win over everything above
    for pid, m in review.items():
        if pid in candidates:
            mult[pid] = m
            reason[pid] = ("review sheet: OUT" if m == 0.0
                           else f"review sheet: {m:.0%} usage")
    return mult, reason


def summarise(mult, reason, names=None):
    names = names or {}
    removed = [(p, reason[p]) for p, m in mult.items() if m == 0.0]
    reduced = [(p, reason[p]) for p, m in mult.items() if 0 < m < 1]
    by = collections.Counter(r.split(":")[0] for _, r in removed)
    return removed, reduced, by
