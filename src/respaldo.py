"""Fuentes de respaldo del calendario y los resultados, para cuando ESPN no responde.

  NHL     api-web.nhle.com (la propia liga)       MLB   statsapi.mlb.com (la propia liga)
  NFL     nflverse, en GitHub                     NBA   The Odds API (calendario gratis; resultados, 2 créditos)
  Fútbol  API-Football: ayer, hoy y mañana
El tenis no tiene respaldo gratis. Solo se les pregunta si ESPN no contesta o si a un partido que ya tendría que haber
acabado le falta el resultado, así que en un día normal no cambian nada. Un partido que ESPN ya tenía en su calendario
conserva su id; uno que no, entra con un id que empieza por «x» y se quita cuando ESPN vuelve a traerlo.
Traen marcadores, no estadísticas: esas llegan cuando ESPN se recupera.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import net
from common import safe, when, write_json

LATE = timedelta(hours=6)      # un partido que empezó hace más de esto ya tendría que tener resultado
FORGET = timedelta(days=21)    # más atrás no se busca
NEAR = {"mlb": 12}             # horas de margen para reconocer un partido (en béisbol se repite rival al día siguiente)
NHL = {"SJS": "SJ", "NJD": "NJ", "TBL": "TB", "LAK": "LA"}     # siglas que ESPN escribe de otra forma
NFL = {"LA": "LAR", "WAS": "WSH"}
NBA = {"Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI",
       "Cleveland Cavaliers": "CLE", "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET",
       "Golden State Warriors": "GS", "Houston Rockets": "HOU", "Indiana Pacers": "IND", "Los Angeles Clippers": "LAC",
       "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL",
       "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NO", "New York Knicks": "NY", "Oklahoma City Thunder": "OKC",
       "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX", "Portland Trail Blazers": "POR",
       "Sacramento Kings": "SAC", "San Antonio Spurs": "SA", "Toronto Raptors": "TOR", "Utah Jazz": "UTAH", "Washington Wizards": "WSH"}
ET = ZoneInfo("America/New_York")   # los días de la NBA se cuentan en esta hora


def _now() -> datetime:
    return datetime.now(timezone.utc)


def waiting(rows) -> list[dict]:
    """Partidos que ya tendrían que haber terminado y siguen sin resultado."""
    now = _now()
    return [r for r in rows if not r.get("done") and r.get("state") != "post" and now - FORGET < when(r["date"]) < now - LATE]


def is_backup(i) -> bool:
    return str(i).startswith("x")


def _near(rows, home: str, away: str, at: datetime, hours: float) -> dict | None:
    ok = [(abs(when(r["date"]) - at), r) for r in rows if r["home"] == home and r["away"] == away]
    ok = [x for x in ok if x[0] <= timedelta(hours=hours)]
    return min(ok, key=lambda x: x[0])[1] if ok else None


def forget(items: dict, new: list[dict]) -> None:
    """Quita los partidos que entraron por el respaldo cuando la fuente principal trae los mismos."""
    for i in [i for i, r in items.items() if is_backup(i) and _near(new, r["home"], r["away"], when(r["date"]), 36)]:
        del items[i]


# ------------------------------------------------------------------ NFL, NHL y MLB
def _nhl(since: date) -> list[dict]:
    out, d = [], since
    while d <= _now().date():
        j = net.fetch(f"https://api-web.nhle.com/v1/schedule/{d.isoformat()}")   # una semana por consulta
        for g in [g for w in (j or {}).get("gameWeek") or [] for g in w.get("games") or []]:
            if g.get("gameType") in (2, 3) and g.get("gameScheduleState", "OK") == "OK":
                h, a = g["homeTeam"], g["awayTeam"]
                out.append({"id": g["id"], "home": NHL.get(h["abbrev"], h["abbrev"]), "away": NHL.get(a["abbrev"], a["abbrev"]),
                            "date": g["startTimeUTC"], "done": g["gameState"] in ("OFF", "FINAL"), "hs": h.get("score"), "as": a.get("score")})
        d += timedelta(days=7)
    return out


def _mlb(since: date, names: dict) -> list[dict]:
    j = net.fetch("https://statsapi.mlb.com/api/v1/schedule",
                  {"sportId": 1, "startDate": since.isoformat(), "endDate": (_now().date() + timedelta(days=3)).isoformat()})
    out = []
    for g in [g for d in (j or {}).get("dates") or [] for g in d.get("games") or []]:
        h, a = g["teams"]["home"], g["teams"]["away"]
        home, away, st = names.get(h["team"]["name"]), names.get(a["team"]["name"]), g["status"]["codedGameState"]
        if home and away and st not in ("D", "C") and g.get("gameType") not in ("S", "E", "A"):   # aplazado, cancelado, exhibición
            out.append({"id": g["gamePk"], "home": home, "away": away, "date": g["gameDate"], "done": st in ("F", "O"),
                        "hs": h.get("score"), "as": a.get("score")})
    return out


def _nfl(since: date) -> list[dict]:
    t = net.text("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv")
    out = []
    for g in csv.DictReader(io.StringIO(t or "")):
        if g["gameday"] < since.isoformat() or g["gameday"] > (_now().date() + timedelta(days=7)).isoformat():
            continue
        at = datetime.fromisoformat(f"{g['gameday']}T{g['gametime'] or '13:00'}").replace(tzinfo=ET).astimezone(timezone.utc)
        out.append({"id": g["espn"] or g["game_id"], "espn": bool(g["espn"]), "home": NFL.get(g["home_team"], g["home_team"]),
                    "away": NFL.get(g["away_team"], g["away_team"]), "date": at.strftime("%Y-%m-%dT%H:%MZ"),
                    "done": g["home_score"] != "", "hs": g["home_score"], "as": g["away_score"]})
    return out


def us(sport: str, games: dict) -> int:
    """Completa `games` (los partidos guardados de la NFL, la NHL o la MLB). Devuelve cuántos cambió o añadió."""
    late = waiting(games.values())
    if net.healthy("ESPN") and not late:
        return 0
    last = max((when(r["date"]) for r in games.values() if r["done"]), default=_now())
    since = max(min([when(r["date"]) for r in late] + [last, _now()]) - timedelta(days=1), _now() - FORGET).date()
    team = {}
    for r in sorted(games.values(), key=lambda r: r["date"]):
        for s in ("home", "away"):
            team[r[s]] = {"name": r[f"{s}_name"], "logo": r.get(f"{s}_logo")}
    try:
        got = _nhl(since) if sport == "nhl" else _nfl(since) if sport == "nfl" else _mlb(since, {v["name"]: k for k, v in team.items()})
    except net.Down as e:
        print("Aviso respaldo:", e)
        return 0
    def one(g: dict) -> bool:
        at = when(g["date"])
        r = games.get(str(g["id"])) if g.get("espn") else None
        r = r or _near(games.values(), g["home"], g["away"], at, NEAR.get(sport, 36))
        if (r and r["done"]) or (not g["done"] and net.healthy("ESPN")):
            return False
        score = {"hs": int(float(g["hs"])), "as": int(float(g["as"]))} if g["done"] else {}
        if not r:
            if net.healthy("ESPN") or g["home"] not in team or g["away"] not in team:
                return False   # ESPN funciona: si no lo trae, sus razones tendrá
            i = str(g["id"]) if g.get("espn") else f"x{g['id']}"
            r = {"id": i, "state": "pre", "done": False, "season_type": 2, "home": g["home"], "away": g["away"], "neutral": False,
                 **{f"{s}_{k}": team[g[s]][k] for s in ("home", "away") for k in ("name", "logo")}}
            games[i] = r
        r["date"], r["src"] = at.strftime("%Y-%m-%dT%H:%MZ"), "respaldo"
        if score:
            r.update(state="post", done=True, **score)
            r.pop("mkt", None)
        return True
    n = sum(bool(safe(one, g)) for g in got)
    if n:
        print(f"Respaldo {sport.upper()}: {n} partidos completados")
    return n


def odds(sport: str, g: dict, asked: str | None) -> dict:
    """Cuotas de un partido por jugar: las de ESPN mientras sean de hoy; si no, las últimas de The Odds API. Con una línea
    vieja saldría un «value» que ya no existe."""
    if asked and _now() - when(asked) < timedelta(hours=24):
        return g.get("mkt") or {}
    import odds_api
    return safe(odds_api.market, odds_api.SPORT_KEY[sport], g["home_name"], g["away_name"], g["date"]) or {}


# ------------------------------------------------------------------ NBA
def nba_calendar(plan: dict, days: list[str]) -> None:
    """Añade a `plan` ({día: partidos}) los que tiene The Odds API (no gasta créditos)."""
    import odds_api
    try:
        evs, _ = odds_api._get("/sports/basketball_nba/events")
    except net.Down as e:
        print("Aviso respaldo:", e)
        return
    for e in evs or []:
        g = safe(_nba_event, e)
        if not g or g["day"] not in days or any(_near(v, g["home"], g["away"], when(g["date"]), 20) for v in plan.values()):
            continue
        plan.setdefault(g.pop("day"), []).append(g)


def _nba_event(e: dict) -> dict:
    at = when(e["commence_time"])
    return {"event_id": f"x{e['id']}", "date": at.strftime("%Y-%m-%dT%H:%MZ"), "day": at.astimezone(ET).date().isoformat(),
            "home": NBA[e["home_team"]], "away": NBA[e["away_team"]], "home_name": e["home_team"], "away_name": e["away_team"]}


def nba_results(st: dict, done: set) -> list[dict]:
    """Marcadores de los últimos 3 días de los partidos que ya tendrían que haber terminado y no están en `done`. Cada
    consulta gasta 2 créditos: como mucho una cada 3 horas."""
    import odds_api
    late = [(d, g) for d, gs in st["upcoming"].items() for g in gs
            if g["event_id"] not in done and _now() - timedelta(days=3) < when(g["date"]) < _now() - LATE]
    if not late or net.healthy("ESPN") or (st.get("scores") and _now() - when(st["scores"]) < timedelta(hours=3)):
        return []
    st["scores"] = _now().isoformat(timespec="minutes")
    try:
        evs, _ = odds_api._get("/sports/basketball_nba/scores", daysFrom=3)
    except net.Down as e:
        print("Aviso respaldo:", e)
        return []
    got = [x for e in evs or [] if e.get("completed") and (x := safe(_nba_score, e))]
    out = []
    for d, g in late:
        r = _near(got, g["home"], g["away"], when(g["date"]), 20)
        if r:
            out.append({"event_id": g["event_id"], "date": d, "home": g["home"], "away": g["away"], "home_pts": r["hs"], "away_pts": r["as"],
                        "home_h1": None, "away_h1": None})
    print(f"Respaldo NBA: {len(out)} resultados")
    return out


def _nba_score(e: dict) -> dict:
    pts = {s["name"]: float(s["score"]) for s in e["scores"]}
    return {**_nba_event(e), "hs": pts[e["home_team"]], "as": pts[e["away_team"]]}


# ------------------------------------------------------------------ fútbol
def soccer() -> int:
    """Calendario y resultados de ayer, hoy y mañana en las competencias que ESPN llevaba, con los nombres de ESPN."""
    import api_football as A
    import espn_soccer as E
    from football import namer
    if net.healthy("ESPN"):
        return 0
    by, n = {}, 0
    for k in (-1, 0, 1):
        for r in A.day((_now().date() + timedelta(days=k)).isoformat()):
            if r["league"] in A.LEAGUES:
                by.setdefault(A.LEAGUES[r["league"]], []).append(r)
    for slug, rows in by.items():
        data = E._load(slug)
        if not data["events"]:
            continue
        ev, team = data["events"], {}
        for r in sorted(ev.values(), key=lambda r: r["date"]):
            for s in ("home", "away"):
                team[r[s]] = {"id": r.get(f"{s}_id"), "logo": r.get(f"{s}_logo")}
        name, hit = namer(sorted(team), 0.8), 0
        for g in rows:
            home, away = name(g["home"]), name(g["away"])
            fin = g["state"] in A.DONE and g["hg"] is not None and g["ag"] is not None
            if home and away:
                r = _near(ev.values(), home, away, g["date"], 36)
            else:   # un nombre irreconocible («Olympiakos Piraeus», «Inverness CT»): vale el otro si coincide la hora exacta
                r = [x for x in ev.values() if (home or away) and x["home" if home else "away"] == (home or away) and abs(when(x["date"]) - g["date"]) <= timedelta(minutes=20)]
                r = r[0] if len(r) == 1 else None
            if home == away or (r and r["done"]) or not (r or (home and away)) or not (fin or g["state"] in ("NS", "TBD")):
                continue
            if not r:
                r = ev[f"x{g['id']}"] = {"id": f"x{g['id']}", "home": home, "away": away, "state": "pre", "done": False,
                                         **{f"{s}_{k}": team[t][k] for s, t in (("home", home), ("away", away)) for k in ("id", "logo")}}
            r["date"], r["src"] = g["date"].strftime("%Y-%m-%dT%H:%MZ"), "respaldo"
            if fin:
                r.update(state="post", done=True, hg=int(g["hg"]), ag=int(g["ag"]), **({"et": True} if g["state"] != "FT" else {}))
            hit += 1
        if hit:
            write_json(E.DIR / f"{slug}.json", data)
            n += hit
    E._UP.clear()
    print(f"Respaldo de fútbol (API-Football): {n} partidos completados en {len(by)} competencias")
    return n
