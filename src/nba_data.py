"""Descarga de datos NBA desde la API pública de ESPN (sin clave).

Guarda de forma incremental:
  data/nba/games.csv    -> un registro por partido terminado
  data/nba/players.csv  -> un registro por jugador y partido
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from common import DATA, get, now_ec, american_to_decimal

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
DIR = DATA / "nba"
GAMES = DIR / "games.csv"
PLAYERS = DIR / "players.csv"
SEASON_START = date(2026, 10, 20)  # temporada 2026-27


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


def scoreboard(d: date) -> list[dict]:
    return get(f"{BASE}/scoreboard", {"dates": d.strftime("%Y%m%d")}).json().get("events", [])


def parse_game(event_id: str, d: date) -> tuple[dict, list[dict]] | None:
    s = get(f"{BASE}/summary", {"event": event_id}).json()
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


def update() -> tuple[pd.DataFrame, pd.DataFrame]:
    DIR.mkdir(parents=True, exist_ok=True)
    games = pd.read_csv(GAMES, dtype={"event_id": str}) if GAMES.exists() else pd.DataFrame()
    players = pd.read_csv(PLAYERS, dtype={"event_id": str, "player_id": str}) if PLAYERS.exists() else pd.DataFrame()
    done = set(games["event_id"]) if len(games) else set()
    # Reprocesa los 2 últimos días ya guardados por si algún partido terminó tarde
    start = SEASON_START
    if len(games):
        start = max(SEASON_START, date.fromisoformat(games["date"].max()) - timedelta(days=2))
    end = now_ec().date()
    new_g, new_p = [], []
    d = start
    while d <= end:
        for ev in scoreboard(d):
            if ev["id"] in done or ev["status"]["type"]["name"] != "STATUS_FINAL":
                continue
            if ev["competitions"][0].get("type", {}).get("abbreviation") == "ALLSTAR":
                continue
            parsed = parse_game(ev["id"], d)
            if parsed:
                new_g.append(parsed[0]); new_p.extend(parsed[1]); done.add(ev["id"])
        d += timedelta(days=1)
    if new_g:
        games = pd.concat([games, pd.DataFrame(new_g)], ignore_index=True)
        players = pd.concat([players, pd.DataFrame(new_p)], ignore_index=True)
        games.to_csv(GAMES, index=False)
        players.to_csv(PLAYERS, index=False)
    print(f"NBA: {len(new_g)} partidos nuevos, total {len(games)}")
    return games, players


def upcoming(days: int = 2) -> list[dict]:
    """Partidos de hoy y mañana (fecha Ecuador) con la cuota de referencia de ESPN (DraftKings)."""
    out = []
    today = now_ec().date()
    for k in range(days):
        d = today + timedelta(days=k)
        for ev in scoreboard(d):
            if ev["status"]["type"]["state"] != "pre":
                continue
            c = ev["competitions"][0]
            t = {x["homeAway"]: x["team"]["abbreviation"] for x in c["competitors"]}
            names = {x["homeAway"]: x["team"]["displayName"] for x in c["competitors"]}
            odds = (c.get("odds") or [{}])[0]
            close = lambda *path: _dig(odds, *path, "close")  # noqa: E731
            ml_h = close("moneyline", "home").get("odds") or (odds.get("homeTeamOdds") or {}).get("moneyLine")
            ml_a = close("moneyline", "away").get("odds") or (odds.get("awayTeamOdds") or {}).get("moneyLine")
            home_line = _num(str(close("pointSpread", "home").get("line", "")).replace("+", ""))
            if home_line is None and odds.get("spread") is not None:
                fav = (odds.get("details") or "").split(" ")[0]
                s = abs(float(odds["spread"]))
                home_line = -s if fav == t.get("home") else s
            over = close("total", "over")
            under = close("total", "under")
            total = _num(str(over.get("line", "")).lstrip("ou")) or _num(odds.get("overUnder"))
            out.append({
                "event_id": ev["id"], "date": ev["date"], "home": t.get("home"), "away": t.get("away"),
                "home_name": names.get("home"), "away_name": names.get("away"),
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
            })
    return out


def injuries() -> dict[str, str]:
    """{nombre_jugador: estado} para jugadores con estado Out / Doubtful / Questionable / Day-To-Day."""
    try:
        j = get(f"{BASE}/injuries").json()
    except Exception as e:  # no es crítico
        print("Aviso: no se pudieron leer lesiones:", e)
        return {}
    out = {}
    for team in j.get("injuries", []):
        for x in team.get("injuries", []):
            name = (x.get("athlete") or {}).get("displayName")
            if name:
                out[name] = x.get("status", "")
    return out


if __name__ == "__main__":
    update()
    print(upcoming()[:2])
