"""Descarga de datos NBA desde la API pública de ESPN (sin clave).

Guarda de forma incremental:
  data/nba/games.csv    -> un registro por partido terminado
  data/nba/players.csv  -> un registro por jugador y partido
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pandas as pd

import espn
import net
import respaldo
from common import DATA, american_to_decimal, now_ec, read_json, safe, when, write_json, write_text

DIR = DATA / "nba"
GAMES = DIR / "games.csv"
PLAYERS = DIR / "players.csv"
DAYS = DIR / "days.json"   # días ya consultados y próximos partidos, por si ESPN no responde
SEASON_START = date(2026, 10, 20)  # temporada 2026-27
AHEAD = 4   # días de calendario que se guardan


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _dig(d, *path) -> dict:
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
        if d is None:
            return {}
    return d if isinstance(d, dict) else {}


def _made_att(x):
    try:
        m, a = str(x).split("-")
        return float(m), float(a)
    except ValueError:
        return None, None


_boards: dict[str, list | None] = {}


def scoreboard(d: date) -> list[dict] | None:
    """Partidos de un día; None si ESPN no responde."""
    k = d.isoformat()
    if k not in _boards:
        j = espn.scoreboard("basketball/nba", k)
        _boards[k] = None if j is None else j["events"]
    return _boards[k]


def _state() -> dict:
    st = read_json(DAYS, {"fetched": {}, "upcoming": {}})
    st["upcoming"] = {d: [g for g in v if isinstance(g, dict) and g.get("date") and g.get("event_id")]
                      for d, v in st["upcoming"].items() if isinstance(v, list)}
    return st


def parse_game(event_id: str, d: date) -> tuple[dict, list[dict]] | None:
    s = espn.summary("basketball/nba", event_id)
    if s is None:
        return None
    comp = s["header"]["competitions"][0]
    teams = {}
    for c in comp["competitors"]:
        ls = [_num(q.get("displayValue", q.get("value"))) for q in c.get("linescores", [])]
        teams[c["homeAway"]] = {
            "abbr": c["team"]["abbreviation"],
            "pts": _num(c.get("score")),
            "h1": sum(x or 0 for x in ls[:2]) if len(ls) >= 2 else None,
        }
    if "home" not in teams or "away" not in teams:
        return None
    g = {
        "event_id": event_id, "date": d.isoformat(),
        "home": teams["home"]["abbr"], "away": teams["away"]["abbr"],
        "home_pts": teams["home"]["pts"], "away_pts": teams["away"]["pts"],
        "home_h1": teams["home"]["h1"], "away_h1": teams["away"]["h1"],
    }
    if not g["home_pts"] or not g["away_pts"]:
        return None   # terminado pero todavía sin marcador: se vuelve a pedir
    rows = []
    for block in s.get("boxscore", {}).get("players", []):
        abbr = block["team"]["abbreviation"]
        is_home = abbr == g["home"]
        opp = g["away"] if is_home else g["home"]
        st = block["statistics"][0]
        keys = st.get("keys", [])
        for a in st.get("athletes", []):
            if a.get("didNotPlay") or not a.get("stats"):
                continue
            v = dict(zip(keys, a["stats"]))
            mins = _num(v.get("minutes"))
            if not mins:
                continue
            fg3m, fg3a = _made_att(v.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted"))
            fgm, fga = _made_att(v.get("fieldGoalsMade-fieldGoalsAttempted"))
            ftm, fta = _made_att(v.get("freeThrowsMade-freeThrowsAttempted"))
            rows.append({
                "event_id": event_id, "date": d.isoformat(), "team": abbr, "opp": opp, "home": int(is_home),
                "player_id": a["athlete"]["id"], "player": a["athlete"]["displayName"],
                "starter": int(bool(a.get("starter"))), "min": mins,
                "pts": _num(v.get("points")), "reb": _num(v.get("rebounds")), "ast": _num(v.get("assists")),
                "fg3m": fg3m, "fg3a": fg3a, "fga": fga, "fta": fta,
                "tov": _num(v.get("turnovers")), "stl": _num(v.get("steals")), "blk": _num(v.get("blocks")),
            })
    return g, rows


def _read(path, ids: dict) -> pd.DataFrame:
    try:
        return pd.read_csv(path, dtype=ids)
    except FileNotFoundError:
        return pd.DataFrame()
    except (ValueError, OSError) as e:   # dañado: se vuelve a descargar la temporada
        print(f"Aviso: {path.name} está dañado ({type(e).__name__}); se empieza de nuevo")
        return pd.DataFrame()


def _finished(ev: dict) -> bool:
    return ev["status"]["type"]["name"] == "STATUS_FINAL" and (ev["competitions"][0].get("type") or {}).get("abbreviation") != "ALLSTAR"


def update() -> tuple[pd.DataFrame, pd.DataFrame]:
    games, players = _read(GAMES, {"event_id": str}), _read(PLAYERS, {"event_id": str, "player_id": str})
    # los que entraron por el respaldo solo traen el marcador final: no cuentan como hechos hasta tener la ficha de ESPN
    done = set(games.loc[games["home_h1"].notna(), "event_id"]) if len(games) else set()
    st, end = _state(), now_ec().date()
    if not st["fetched"] and len(games):   # primera vez: lo anterior al último partido guardado ya está
        last = date.fromisoformat(games["date"].max()) - timedelta(days=2)
        st["fetched"] = {(SEASON_START + timedelta(days=k)).isoformat(): end.isoformat() for k in range((last - SEASON_START).days)}
    new_g, new_p = [], []
    d = SEASON_START
    while d <= end:
        key, evs, whole = d.isoformat(), None, True
        if not espn.closed(key, st["fetched"].get(key) if len(games) else None):
            evs = scoreboard(d)
        for ev in evs or []:
            if not safe(_finished, ev) or ev["id"] in done:
                continue
            parsed = safe(parse_game, ev["id"], d)
            if parsed:
                new_g.append(parsed[0]); new_p.extend(parsed[1]); done.add(ev["id"])
            else:
                whole = False
        if evs is not None and whole:
            st["fetched"][key] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        d += timedelta(days=1)
    known = set(games["event_id"]) if len(games) else set()
    extra = respaldo.nba_results(st, known | done)
    if new_g:   # la ficha de ESPN sustituye a lo que trajo el respaldo del mismo partido
        same = {(g["home"], g["away"], g["date"]) for g in new_g}
        old = [r.event_id in done and r.home_h1 == r.home_h1 or (r.home, r.away, r.date) not in same for r in games.itertuples()]
        games = games[old] if len(games) else games
    if new_g or extra:
        games = pd.concat([games, pd.DataFrame(new_g + extra)], ignore_index=True)
        players = pd.concat([players, pd.DataFrame(new_p)], ignore_index=True)
        write_text(GAMES, games.to_csv(index=False, lineterminator="\n"))
        write_text(PLAYERS, players.to_csv(index=False, lineterminator="\n"))
    write_json(DAYS, st)
    print(f"NBA: {len(new_g)} partidos nuevos, total {len(games)}")
    return games, players


def _next(ev: dict) -> dict | None:
    if ev["status"]["type"]["state"] != "pre":
        return None
    c = ev["competitions"][0]
    t = {x["homeAway"]: x["team"]["abbreviation"] for x in c["competitors"]}
    names = {x["homeAway"]: x["team"]["displayName"] for x in c["competitors"]}
    odds = (c.get("odds") or [None])[0] or {}
    close = lambda *path: _dig(odds, *path, "close")  # noqa: E731
    ml_h = close("moneyline", "home").get("odds") or (odds.get("homeTeamOdds") or {}).get("moneyLine")
    ml_a = close("moneyline", "away").get("odds") or (odds.get("awayTeamOdds") or {}).get("moneyLine")
    home_line = _num(str(close("pointSpread", "home").get("line", "")).replace("+", ""))
    if home_line is None and _num(odds.get("spread")) is not None:
        fav = (odds.get("details") or "").split(" ")[0]
        s = abs(float(odds["spread"]))
        home_line = -s if fav == t["home"] else s
    over = close("total", "over")
    under = close("total", "under")
    total = _num(str(over.get("line", "")).lstrip("ou")) or _num(odds.get("overUnder"))
    when(ev["date"])   # sin una fecha válida no se guarda
    return {
        "event_id": ev["id"], "date": ev["date"], "home": t["home"], "away": t["away"],
        "home_name": names["home"], "away_name": names["away"],
        "post": (ev.get("season") or {}).get("type") == 3,   # eliminatorias
        "mkt": {
            "book": (odds.get("provider") or {}).get("name"),
            "home_ml": american_to_decimal(ml_h), "away_ml": american_to_decimal(ml_a),
            "home_line": home_line,
            "home_line_odds": american_to_decimal(close("pointSpread", "home").get("odds")),
            "away_line_odds": american_to_decimal(close("pointSpread", "away").get("odds")),
            "total": total,
            "over_odds": american_to_decimal(over.get("odds")),
            "under_odds": american_to_decimal(under.get("odds")),
        },
    }


def upcoming(days: int = 2) -> list[dict]:
    """Partidos de hoy y mañana (fecha Ecuador) con la cuota de referencia de ESPN (DraftKings). Se guardan algunos días
    más: si ESPN deja de responder, el calendario sale de ahí."""
    st, today, now = _state(), now_ec().date(), datetime.now(timezone.utc)
    keys = [(today + timedelta(days=k)).isoformat() for k in range(AHEAD)]
    plan = {k: v for k, v in st["upcoming"].items() if (today - timedelta(days=3)).isoformat() <= k <= keys[-1]}   # los pasados, por si falta su resultado
    for k in keys:
        evs = scoreboard(date.fromisoformat(k))
        if evs is not None:
            got = [{**g, "at": now.isoformat(timespec="minutes")} for ev in evs if (g := safe(_next, ev))]
            if evs or len(plan.get(k, [])) < 2:   # un día que tenía varios partidos y ahora llega vacío es un fallo de ESPN
                plan[k] = got
    if not net.healthy("ESPN"):
        respaldo.nba_calendar(plan, keys)
    write_json(DAYS, {**st, "upcoming": plan})
    return [{**g, "mkt": respaldo.odds("nba", g, g.get("at"))} for k in keys[:days] for g in plan.get(k, [])
            if when(g["date"]) > now - timedelta(minutes=10)]


def injuries() -> dict[str, str]:
    """{nombre_jugador: estado} para jugadores con estado Out / Doubtful / Questionable / Day-To-Day."""
    return espn.injuries("basketball/nba")


if __name__ == "__main__":
    update()
    print(upcoming()[:2])
