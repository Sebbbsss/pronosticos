"""Historial por partido desde el resumen de ESPN: cuotas de cierre de DraftKings (para el backtest contra el
mercado) y, en MLB, los lanzadores abridores con su línea del partido. Partidos terminados = no cambian, se
descargan una sola vez y se guardan por mes en data/{deporte}_hist.
"""
from __future__ import annotations

import csv
from concurrent.futures import ThreadPoolExecutor

import espn
import respaldo
import store
from common import DATA, american_to_decimal, safe

PATH = {"nba": "basketball/nba", "nfl": "football/nfl", "nhl": "hockey/nhl", "mlb": "baseball/mlb"}


def _am(v):
    try:
        return american_to_decimal(float(v)) if v not in (None, "", "OFF") else None
    except (TypeError, ValueError):
        return None


def _odds(j):
    pc = [x for x in (j.get("pickcenter") or []) if (x.get("provider") or {}).get("name") == "DraftKings"] or (j.get("pickcenter") or [])
    if not pc:
        return {}
    o = pc[0]
    h, a = o.get("homeTeamOdds") or {}, o.get("awayTeamOdds") or {}
    sp = o.get("spread")
    return {"ml_h": _am(h.get("moneyLine")), "ml_a": _am(a.get("moneyLine")), "spread": sp,
            "sp_h": _am(h.get("spreadOdds")), "sp_a": _am(a.get("spreadOdds")),
            "total": o.get("overUnder"), "ov": _am(o.get("overOdds")), "un": _am(o.get("underOdds"))}


def _ip(x):
    try:
        w, f = str(x).split(".")
        return int(w) + int(f) / 3
    except ValueError:
        return 0.0


def _starters(j):
    out = {}
    for t in (j.get("boxscore") or {}).get("players", []):
        side = "h" if t.get("homeAway") == "home" else None
        team = t["team"]["abbreviation"]
        for st in t.get("statistics", []):
            if (st.get("type") or st.get("name")) != "pitching":
                continue
            keys = st.get("keys") or []
            for a in st.get("athletes", []):
                if a.get("starter"):
                    v = dict(zip(keys, a.get("stats") or []))
                    try:
                        r, er = float(v.get("runs", 0)), float(v.get("earnedRuns", 0))
                    except ValueError:
                        r = er = 0.0
                    out[team] = {"id": a["athlete"]["id"], "name": a["athlete"]["displayName"],
                                 "ip": round(_ip(v.get("fullInnings.partInnings")), 3), "r": r, "er": er}
                    break
    return out


def _games(sport):
    if sport == "nba":
        with (DATA / "nba" / "games.csv").open(encoding="utf-8") as f:
            return [{"id": r["event_id"], "date": r["date"], "home": r["home"], "away": r["away"],
                     "hs": float(r["home_pts"]), "as": float(r["away_pts"])} for r in csv.DictReader(f)]
    games, _ = store.load(DATA / sport)
    return [g for g in games.values() if g["done"] and g.get("season_type") != 1]


def update(sport: str) -> dict:
    folder = DATA / f"{sport}_hist"
    hist, fetched = store.load(folder)
    todo = [g for g in _games(sport) if g["id"] not in hist and not respaldo.is_backup(g["id"])]

    def one(g):
        j = espn.summary(PATH[sport], g["id"])
        if j is None:
            return None
        row = {"date": g["date"], "home": g["home"], "away": g["away"], "hs": g["hs"], "as": g["as"], **_odds(j)}
        return {**row, "sp": _starters(j)} if sport == "mlb" else row

    with ThreadPoolExecutor(8) as ex:
        for g, row in zip(todo, ex.map(lambda g: safe(one, g), todo)):
            if row:
                hist[g["id"]] = row
    if todo:
        store.save(folder, hist, fetched)
    n_odds = sum(1 for h in hist.values() if h.get("ml_h"))
    print(f"Historial {sport.upper()}: {len(todo)} nuevos, {len(hist)} partidos, {n_odds} con cuotas de cierre")
    return hist


if __name__ == "__main__":
    import sys
    for s in sys.argv[1:] or PATH:
        update(s)
