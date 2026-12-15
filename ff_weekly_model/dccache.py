#!/usr/bin/env python3
"""Disk cache for functions that read the big depth-chart files (2026-12-14, Joe: "is there a way to make it so
I can see how my adjustments ... will impact the projections faster").

data/depth_charts_<yr>.csv is ~85 MB (a snapshot every day) and a projection run read it about ten times --
roughly 40 of its ~100 seconds. Each wrapped function's result is pickled under the system temp folder, keyed
on the function, its arguments and the depth-chart files' CONTENT hash, so a changed file (the daily refresh)
simply misses the cache once. Results are the same objects the function returns. Not synced anywhere (temp
folder). PROJ_NO_DC_CACHE=1 turns it off.
"""
import functools
import hashlib
import os
import pickle
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
CACHE = os.path.join(tempfile.gettempdir(), "ff_weekly_model_dc_cache")
_SIG = {}


def _files(year):
    return [os.path.join(DATA, f"depth_charts_{year}.csv"),
            os.path.join(DATA, f"depth_charts_{year}_oldschema.csv"),
            os.path.join(os.path.dirname(HERE), "ff_projections", "cached", "nflverse", f"depth_charts_{year}.csv")]


def _sig(year):
    if year not in _SIG:
        h = hashlib.sha1()
        for fp in _files(year):
            h.update(fp.encode())
            if os.path.exists(fp):
                with open(fp, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 22), b""):
                        h.update(chunk)
        _SIG[year] = h.hexdigest()
    return _SIG[year]


def depth_cached(default_year=None):
    """Decorator: the function's first argument (or `year=`) is the season whose depth-chart files it reads."""
    def deco(fn):
        @functools.wraps(fn)
        def wrap(*a, **k):
            if os.environ.get("PROJ_NO_DC_CACHE"):
                return fn(*a, **k)
            year = a[0] if a else k.get("year", default_year)
            try:
                key = hashlib.sha1(repr((fn.__module__, fn.__name__, a, sorted(k.items()), _sig(year))).encode()).hexdigest()
                fp = os.path.join(CACHE, f"{fn.__name__}_{key}.pkl")
                if os.path.exists(fp):
                    with open(fp, "rb") as fh:
                        return pickle.load(fh)
            except Exception:
                return fn(*a, **k)
            out = fn(*a, **k)
            try:
                os.makedirs(CACHE, exist_ok=True)
                tmp = f"{fp}.{os.getpid()}.tmp"
                with open(tmp, "wb") as fh:
                    pickle.dump(out, fh, protocol=pickle.HIGHEST_PROTOCOL)
                os.replace(tmp, fp)
            except Exception:
                pass
            return out
        return wrap
    return deco


_FSIG = {}


def _file_sig(paths):
    h = hashlib.sha1()
    for fp in paths:
        h.update(fp.encode())
        if os.path.exists(fp):
            st = os.stat(fp)
            key = (fp, st.st_size, st.st_mtime_ns)
            if key not in _FSIG:
                fh_ = hashlib.sha1()
                with open(fp, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 22), b""):
                        fh_.update(chunk)
                _FSIG[key] = fh_.hexdigest()
            h.update(_FSIG[key].encode())
    return h.hexdigest()


def file_cached(paths_of):
    """Decorator like depth_cached, keyed on the CONTENT of the files paths_of(*args, **kwargs) names (2026-12-14:
    the play-by-play, snaps and stats files, re-read on every run)."""
    def deco(fn):
        @functools.wraps(fn)
        def wrap(*a, **k):
            if os.environ.get("PROJ_NO_DC_CACHE"):
                return fn(*a, **k)
            try:
                key = hashlib.sha1(repr((fn.__module__, fn.__name__, a, sorted(k.items()),
                                         _file_sig(paths_of(*a, **k)))).encode()).hexdigest()
                fp = os.path.join(CACHE, f"{fn.__name__}_{key}.pkl")
                if os.path.exists(fp):
                    with open(fp, "rb") as fh:
                        return pickle.load(fh)
            except Exception:
                return fn(*a, **k)
            out = fn(*a, **k)
            try:
                os.makedirs(CACHE, exist_ok=True)
                tmp = f"{fp}.{os.getpid()}.tmp"
                with open(tmp, "wb") as fh:
                    pickle.dump(out, fh, protocol=pickle.HIGHEST_PROTOCOL)
                os.replace(tmp, fp)
            except Exception:
                pass
            return out
        return wrap
    return deco
