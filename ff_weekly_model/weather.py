#!/usr/bin/env python3
"""Game-time weather for outdoor games -- forecast (live) and history (backtests). 2026-11-26.

Joe 2026-11-26 (KC@BUF, 35 mph gusts + heavy rain): "I thought we had weather pulling ahead of time. please fix
that". The adopted wind / cold rules (project.py WX_SCALE, WIND_PASS_PENALTY) read wind and temp from nflverse's
games.csv, which fills them only AFTER a game -- so they never fired on a live projection. This fills the gap:

  forecast(year, week)  Open-Meteo forecast at each outdoor game's kickoff hour ->
                        data/weather_<yr>_wk<NN>.csv (wind / gust mph, temp F, rain mm over the game's 3 hours)
  history(seasons)      Open-Meteo archive for every outdoor game 2021+ -> data/weather_hist.csv (same columns),
                        for the heavy-rain study and backtests

Open-Meteo is free with no key (api.open-meteo.com / archive-api.open-meteo.com). Times are asked in ET (the
schedule's clock). Domes and closed roofs are skipped; retractable roofs ("open" / blank) count as outdoors.

    python weather.py --year 2026 --week 12
    python weather.py --history 2021 2026
"""
import argparse
import csv
import datetime
import json
import os
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

# stadium_id (nflverse games.csv) -> (lat, lon)
STADIUMS = {
    "ATL97": (33.755, -84.401), "BAL00": (39.278, -76.623), "BOS00": (42.091, -71.264),
    "BUF00": (42.774, -78.787), "BUF01": (42.774, -78.787), "CAR00": (35.226, -80.853), "CHI98": (41.862, -87.617),
    "CIN00": (39.095, -84.516), "CLE00": (41.506, -81.700), "DAL00": (32.748, -97.093),
    "DEN00": (39.744, -105.020), "DET00": (42.340, -83.046), "GNB00": (44.501, -88.062),
    "HOU00": (29.685, -95.411), "IND00": (39.760, -86.164), "JAX00": (30.324, -81.637),
    "KAN00": (39.049, -94.484), "LAX01": (33.953, -118.339), "MIA00": (25.958, -80.239),
    "MIN01": (44.974, -93.258), "NAS00": (36.166, -86.771), "NOR00": (29.951, -90.081),
    "NYC01": (40.814, -74.074), "PHI00": (39.901, -75.168), "PHO00": (33.528, -112.263),
    "PIT00": (40.447, -80.016), "SEA00": (47.595, -122.332), "SFO01": (37.403, -121.970),
    "TAM00": (27.976, -82.503), "VEG00": (36.091, -115.184), "WAS00": (38.908, -76.864),
    "LON00": (51.556, -0.280), "LON01": (51.456, -0.341), "LON02": (51.604, -0.066), "GER00": (48.219, 11.625),
    "MUN01": (48.219, 11.625), "FRA00": (50.069, 8.645), "MEX00": (19.303, -99.150),
    "SAO00": (-23.545, -46.474), "MAD01": (40.453, -3.688), "RIO00": (-22.912, -43.230),
    "PAR00": (48.924, 2.360), "MEL00": (-37.820, 144.983), "DUB00": (53.361, -6.251),
}
COVERED = ("dome", "closed")
RETRACTABLE = ("ATL97", "DAL00", "HOU00", "IND00", "PHO00")   # counted only when the roof was OPEN (known after)
COLS = ["game_id", "season", "week", "home_team", "away_team", "gameday", "gametime", "roof",
        "wind", "gust", "temp", "rain_mm", "snow_cm", "source"]
# rain_mm counts LIQUID rain only (rain + showers); snow is kept apart in snow_cm, so a snow game does not get the
# heavy-rain cut (2026-12-03, Joe: "snow won't impact the game if they are predicting 6+ mm of precip but its
# supposed to be snow?" -- yes; wind and cold rules still apply; too few snow games 2021+ to fit a snow rule).
HOURLY = "wind_speed_10m,wind_gusts_10m,temperature_2m,precipitation,rain,showers,snowfall"
# MEASURED RAIN (2026-12-08, Joe: "we need to find the actual rain that feel to properly backtest"): the archive
# (a reanalysis) put 14.1 mm on TEN wk13 when the airport measured 1.8 in the game window (35 mm fell 10-11 AM), and
# it called 8 team-games 2023-26 heavy rain that were nearly dry. The history's rain_mm is now the hourly
# precipitation measured at each stadium's nearest airport weather station (ASOS, via the Iowa Environmental Mesonet,
# free, no key) over the game's first 3 hours -- source "...+asos". Snow games keep the archive's liquid rain (ASOS
# counts melted snow). Stadiums with no station (abroad) keep the archive.
ASOS = {"ATL97": "ATL", "BAL00": "DMH", "BOS00": "OWD", "BUF00": "BUF", "BUF01": "BUF", "CAR00": "CLT",
        "CHI98": "MDW", "CIN00": "LUK", "CLE00": "BKL", "DAL00": "GKY", "DEN00": "DEN", "GNB00": "GRB",
        "HOU00": "HOU", "IND00": "IND", "JAX00": "CRG", "KAN00": "MKC", "MIA00": "OPF", "NAS00": "BNA",
        "NYC01": "TEB", "PHI00": "PHL", "PHO00": "GEU", "PIT00": "AGC", "SEA00": "BFI", "SFO01": "SJC",
        "TAM00": "TPA", "WAS00": "DCA"}


def _get(url, params, tries=3):
    q = url + "?" + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(q, headers={"User-Agent": "weekly-model"}),
                                        timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def _games(filter_fn):
    out = []
    for r in csv.DictReader(open(os.path.join(DATA, "games.csv"), encoding="utf-8")):
        if r.get("game_type") != "REG" or not filter_fn(r):
            continue
        if (r.get("roof") or "").lower() in COVERED or r.get("stadium_id") not in STADIUMS:
            continue
        if r.get("stadium_id") in RETRACTABLE and (r.get("roof") or "").lower() != "open":
            continue                          # before the game: assume the roof is closed
        out.append(r)
    return out


def _at_game(h, gameday, gametime):
    """the game's 3 hours from the hourly block (times are ET) -> wind, gust, temp at kickoff, rain total."""
    t0 = datetime.datetime.strptime(f"{gameday} {gametime or '13:00'}", "%Y-%m-%d %H:%M")
    idx = {t: i for i, t in enumerate(h["time"])}
    hrs = [idx.get((t0.replace(minute=0) + datetime.timedelta(hours=k)).strftime("%Y-%m-%dT%H:%M")) for k in range(4)]
    hrs = [i for i in hrs if i is not None]
    if not hrs:
        return None
    k = hrs[0]
    v = lambda key, i: h[key][i] if h.get(key) and h[key][i] is not None else None
    def liquid(i):
        if v("rain", i) is None:
            return v("precipitation", i) or 0.0
        return (v("rain", i) or 0.0) + (v("showers", i) or 0.0)
    return {"wind": v("wind_speed_10m", k), "gust": v("wind_gusts_10m", k), "temp": v("temperature_2m", k),
            "rain_mm": round(sum(liquid(i) for i in hrs[:3]), 2),
            "snow_cm": round(sum(v("snowfall", i) or 0.0 for i in hrs[:3]), 2)}


def _asos(station, d0, d1):
    """{'YYYY-MM-DD HH': precipitation inches} -- hourly routine reports (:53) from the IEM ASOS service."""
    q = ("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?" + urllib.parse.urlencode(
        {"station": station, "data": "p01i", "tz": "America/New_York", "format": "onlycomma", "latlon": "no",
         "missing": "empty", "trace": "0.0001", "direct": "no", "report_type": "3",
         "year1": d0.year, "month1": d0.month, "day1": d0.day, "year2": d1.year, "month2": d1.month, "day2": d1.day}))
    req = urllib.request.Request(q, headers={"User-Agent": "weather-study/1.0"})
    with urllib.request.urlopen(req, timeout=120) as fh:
        lines = fh.read().decode("utf-8").splitlines()
    out = {}
    for r in csv.DictReader(lines):
        try:
            out[r["valid"][:13]] = float(r["p01i"])
        except (TypeError, ValueError):
            pass
    return out


def measured_rain(rows):
    """rows (history dicts, in place): rain_mm -> the airport's measured rain over the game's first 3 hours, for
    every row not yet measured. A game the station has no full window for is marked tried ("no asos") so the
    daily refresh does not ask again. -> number measured."""
    by = {}
    for r in rows:
        src = r.get("source") or ""
        if "asos" in src:
            continue
        sid = r.get("stadium_id") or _STADIUM_OF.get(r["game_id"])
        if sid in ASOS:
            by.setdefault(ASOS[sid], []).append(r)
    n = 0
    for st, rs in sorted(by.items()):
        days = [datetime.date.fromisoformat(r["gameday"]) for r in rs]
        try:
            obs = _asos(st, min(days), max(days) + datetime.timedelta(days=1))
        except Exception as e:
            print(f"  {st}: airport rain failed ({type(e).__name__})")
            continue
        for r in rs:
            t0 = datetime.datetime.strptime(f"{r['gameday']} {r.get('gametime') or '13:00'}",
                                            "%Y-%m-%d %H:%M").replace(minute=0)
            v = [obs.get((t0 + datetime.timedelta(hours=k)).strftime("%Y-%m-%d %H")) for k in range(3)]
            if any(x is None for x in v):
                r["source"] = (r.get("source") or "") + " (no asos)"
                continue
            if not float(r.get("snow_cm") or 0):          # snow: keep the archive's liquid rain
                r["rain_mm"] = round(sum(x if x >= 0.001 else 0.0 for x in v) * 25.4, 2)
            r["source"] = (r.get("source") or "") + "+asos"
            n += 1
        time.sleep(1)
    return n


_STADIUM_OF = {}


def _stadiums():
    if not _STADIUM_OF:
        for g in _games(lambda r: True):
            _STADIUM_OF[g["game_id"]] = g.get("stadium_id")
    return _STADIUM_OF


def _row(r, w, source):
    return dict(game_id=r["game_id"], season=r["season"], week=r["week"], home_team=r["home_team"],
                away_team=r["away_team"], gameday=r["gameday"], gametime=r.get("gametime", ""),
                roof=r.get("roof", ""), wind=_r(w["wind"]), gust=_r(w["gust"]), temp=_r(w["temp"]),
                rain_mm=w["rain_mm"], snow_cm=w.get("snow_cm", ""), source=source)


def _r(x):
    return "" if x is None else round(x, 1)


# A FORECAST DAYS OUT RUNS WORSE THAN THE GAME (2026-12-29, Joe on SF, 20 mph / 5.4 mm on Tuesday for Sunday: "yes scale
# down the weather early in the week"). Forecasts days before vs what was recorded, wks 12-16: least days before the
# game -> (wind: a + b x forecast, rain x). Only ever scaled DOWN. Game day keeps the forecast wind and project.py's
# RAIN_FCST_MULT, as before. Joe's own wind / rain on the Teams tab is never scaled.
EARLY_SCALE = ((3, 4.3, 0.51, 0.26), (1, 3.1, 0.66, 0.46))


def early_scale(row):
    """a forecast row -> (wind the model reads, rain multiplier or None = the game-day one, days before the game)."""
    wind = float(row["wind"]) if row.get("wind") not in (None, "") else None
    try:
        md = row["source"].split()[-2]
        day = datetime.date.fromisoformat(row["gameday"])
        made = datetime.date(day.year, int(md[:2]), int(md[3:5]))
        if made > day + datetime.timedelta(days=60):       # a January game, forecast made in December
            made = made.replace(year=day.year - 1)
        days = (day - made).days
    except Exception:
        return wind, None, None
    for d_, a_, b_, r_ in EARLY_SCALE:
        if days >= d_:
            return (None if wind is None else round(min(wind, a_ + b_ * wind), 1)), r_, days
    return wind, None, days


def forecast_path(year, week):
    return os.path.join(DATA, f"weather_{year}_wk{week:02d}.csv")


def forecast(year, week, quiet=False):
    """the week's outdoor games: forecast at kickoff (or the archive for games already played)."""
    games = _games(lambda r: r["season"] == str(year) and r["week"] == str(week))
    rows = []
    today = datetime.date.today()
    for r in games:
        lat, lon = STADIUMS[r["stadium_id"]]
        day = datetime.date.fromisoformat(r["gameday"])
        try:
            if (day - today).days > 15:
                continue
            # NBM first (National Blend of Models, 2.5 km hourly -- what Kevin Roth / MySportsWeather uses; Joe
            # 2026-12-03: "I trust this guy a lot"), Open-Meteo's default (GFS in the US) when NBM has no data
            w, src = None, ""
            for model in ((("ncep_nbm_conus", "NBM"),) if lat > 20 and lon < -60 else ()) + (("best_match", "default"),):
                model = model[0]
                try:
                    h = _get("https://api.open-meteo.com/v1/forecast",
                         {"latitude": lat, "longitude": lon, "hourly": HOURLY, "wind_speed_unit": "mph",
                          "temperature_unit": "fahrenheit", "timezone": "America/New_York", "models": model,
                          "start_date": r["gameday"], "end_date": (day + datetime.timedelta(days=1)).isoformat()})["hourly"]
                except Exception:
                    continue
                w = _at_game(h, r["gameday"], r.get("gametime"))
                if w and w.get("wind") is not None:
                    src = model
                    break
            if w:
                rows.append(_row(r, w, f"forecast {src} {datetime.datetime.now():%m-%d %H:%M}"))
        except Exception as e:
            print(f"  WARN  weather            {r['away_team']}@{r['home_team']}: {type(e).__name__}")
    if rows:
        with open(forecast_path(year, week), "w", newline="", encoding="utf-8") as fh:
            w_ = csv.DictWriter(fh, fieldnames=COLS)
            w_.writeheader()
            w_.writerows(rows)
    if not quiet:
        bad = [f"{x['away_team']}@{x['home_team']} wind {x['wind']} gust {x['gust']} rain {x['rain_mm']}mm"
           + (f" snow {x['snow_cm']}cm" if (x.get("snow_cm") or 0) > 0 else "")
               for x in rows if (x["wind"] or 0) >= 10 or (x["rain_mm"] or 0) >= 2 or (x.get("snow_cm") or 0) >= 1]
        print(f"  ok    weather            {len(rows)} outdoor games" + (f"; notable: {'; '.join(bad)}" if bad else ""))
    return rows


def load(year, week=None):
    """{(home_team, week): row} from the week's forecast file (live) and the history file (backtests)."""
    out = {}
    hp = os.environ.get("WX_HIST_FILE") or os.path.join(DATA, "weather_hist.csv")   # env: a test history file
    if os.path.exists(hp):
        for r in csv.DictReader(open(hp, encoding="utf-8")):
            if r["season"] == str(year):
                out[(r["home_team"], int(r["week"]))] = r
    import glob
    for fp in sorted(glob.glob(os.path.join(DATA, f"weather_{year}_wk*.csv"))):
        for r in csv.DictReader(open(fp, encoding="utf-8")):
            out.setdefault((r["home_team"], int(r["week"])), r)     # the archive (actual) wins over a forecast
    return out


def update_history(year):
    """add only this season's played outdoor games MISSING from weather_hist.csv (2026-12-05: the daily refresh
    rebuilt every season 2021+ on each cloud run -- a dome game played (Thursday KC@LA) never lands in the outdoor
    history, so "week 13 played > week 12 in the history" stayed true and each run spent ~5 min on Open-Meteo).
    A game the archive has no data for yet (it lags a few days) is left out and tried again next time."""
    hp = os.path.join(DATA, "weather_hist.csv")
    if not os.path.exists(hp):
        return history(2021, year)
    with open(hp, encoding="utf-8") as fh:
        if next(csv.reader(fh), []) != COLS:        # older layout (before snow_cm): rebuild once
            return history(2021, year)
    old = list(csv.DictReader(open(hp, encoding="utf-8")))
    have = {r["game_id"] for r in old}
    _stadiums()
    todo = [r for r in old if "asos" not in (r.get("source") or "")]
    if todo:                                   # first run after 2026-12-08, then only games the station lacked
        n_ = measured_rain(todo)
        with open(hp, "w", newline="", encoding="utf-8") as fh:
            w_ = csv.DictWriter(fh, fieldnames=COLS)
            w_.writeheader()
            w_.writerows(old)
        print(f"  ok    weather history    airport rain for {n_} older game(s)")
    miss = [r for r in _games(lambda r: r["season"] == str(year) and r.get("home_score") not in ("", None))
            if r["game_id"] not in have]
    if not miss:
        print("  ok    weather history    up to date")
        return 0
    by_st = {}
    for r in miss:
        by_st.setdefault(r["stadium_id"], []).append(r)
    rows = []
    for sid, gs in sorted(by_st.items()):
        lat, lon = STADIUMS[sid]
        d0 = min(g["gameday"] for g in gs)
        d1 = (datetime.date.fromisoformat(max(g["gameday"] for g in gs)) + datetime.timedelta(days=1)).isoformat()
        try:
            h = _get("https://archive-api.open-meteo.com/v1/archive",
                     {"latitude": lat, "longitude": lon, "hourly": HOURLY, "wind_speed_unit": "mph",
                      "temperature_unit": "fahrenheit", "timezone": "America/New_York",
                      "start_date": d0, "end_date": d1})["hourly"]
        except Exception as e:
            print(f"  {sid}: archive failed ({type(e).__name__})")
            continue
        for g in gs:
            w = _at_game(h, g["gameday"], g.get("gametime"))
            if w and w.get("wind") is not None:
                rows.append(_row(g, w, "archive"))
    measured_rain(rows)
    if rows:
        with open(hp, "a", newline="", encoding="utf-8") as fh:
            csv.DictWriter(fh, fieldnames=COLS).writerows(rows)
    print(f"  ok    weather history    {len(rows)} of {len(miss)} missing game(s) added")
    return len(rows)


def history(y0, y1):
    """archive weather for every outdoor game in seasons y0..y1 -> data/weather_hist.csv"""
    games = _games(lambda r: y0 <= int(r["season"]) <= y1 and r.get("home_score") not in ("", None))
    by_st = {}
    for r in games:
        by_st.setdefault(r["stadium_id"], []).append(r)
    rows = []
    for sid, gs in sorted(by_st.items()):
        lat, lon = STADIUMS[sid]
        d0 = min(g["gameday"] for g in gs)
        d1 = max(g["gameday"] for g in gs)
        d1 = (datetime.date.fromisoformat(d1) + datetime.timedelta(days=1)).isoformat()
        try:
            h = _get("https://archive-api.open-meteo.com/v1/archive",
                     {"latitude": lat, "longitude": lon, "hourly": HOURLY, "wind_speed_unit": "mph",
                      "temperature_unit": "fahrenheit", "timezone": "America/New_York",
                      "start_date": d0, "end_date": d1})["hourly"]
        except Exception as e:
            print(f"  {sid}: archive failed ({type(e).__name__})")
            continue
        for g in gs:
            w = _at_game(h, g["gameday"], g.get("gametime"))
            if w:
                rows.append(_row(g, w, "archive"))
        print(f"  {sid}: {len(gs)} games", flush=True)
        time.sleep(1)
    _stadiums()
    print(f"  airport rain: {measured_rain(rows)} games measured")
    with open(os.path.join(DATA, "weather_hist.csv"), "w", newline="", encoding="utf-8") as fh:
        w_ = csv.DictWriter(fh, fieldnames=COLS)
        w_.writeheader()
        w_.writerows(sorted(rows, key=lambda x: x["game_id"]))
    print(f"  weather history: {len(rows)} outdoor games -> weather_hist.csv")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int)
    ap.add_argument("--week", type=int)
    ap.add_argument("--history", type=int, nargs=2)
    a = ap.parse_args()
    if a.history:
        history(*a.history)
    else:
        forecast(a.year, a.week)
