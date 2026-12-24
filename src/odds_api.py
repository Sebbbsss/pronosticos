"""The Odds API: cuotas de varias casas (región eu: Pinnacle, 1xBet, Betfair, William Hill, Marathon...).

Plan gratis = 500 créditos/mes. Cada consulta de cuotas cuesta (mercados × regiones); la lista de eventos es gratis.
Lo que queda del mes (menos una reserva) se reparte entre los días que faltan: sábado y domingo, el doble. El día es el de
Ecuador, para que la primera actualización de la mañana, que elige la combinada del día, tenga el presupuesto entero.
"""
from __future__ import annotations

import calendar
import difflib
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

import net
from common import DATA, ECUADOR, devig, ev, r3, env, devig_1x2, read_json, safe, when, write_json

BASE = "https://api.the-odds-api.com/v4"
DIR = DATA / "odds"
STATE = DIR / "state.json"
REGION = "eu"
RESERVE = 15
ASK_MAX = 20   # créditos al día, como mucho, para lo que paga 1xBet partido a partido (onexbet.py); nunca más de un tercio del día
REFRESH_H = 6  # se vuelve a pedir un deporte cada 6 h si el presupuesto diario alcanza (créditos que no se usan se pierden a fin de mes)
SHARP = ("pinnacle", "betfair_ex_eu", "matchbook")
EXCHANGES = {"betfair_ex_eu", "betfair_ex_uk", "matchbook", "smarkets", "betfair"}  # cobran comisión: solo referencia
MAX_EDGE = 0.08
CONS_ALPHA = 0.03
# Casas que liquidan el hockey con prórroga y penales incluidos (mercado de EE. UU.) + las sharp
OT_BOOKS = {"pinnacle", "betonlineag", "mybookieag", "betanysports", "gtbets", "everygame", "lowvig", "bovada",
            "betus", "draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers", "matchbook", "betfair_ex_eu"}
# Orden en que se piden: primero donde 1xBet cobra menos margen (NBA y las cinco ligas grandes), que es de donde puede salir
# una combinada del día bien pagada
BIG5 = ("soccer_epl", "soccer_spain_la_liga", "soccer_italy_serie_a", "soccer_germany_bundesliga", "soccer_france_ligue_one")
PRIORITY = {"basketball_nba": 0, **dict.fromkeys(BIG5, 1), "americanfootball_nfl": 2, "icehockey_nhl": 3, "baseball_mlb": 4}
SPORT_KEY = {"nba": "basketball_nba", "nfl": "americanfootball_nfl", "nhl": "icehockey_nhl", "mlb": "baseball_mlb"}
SKIP = {"soccer_germany_liga3", "soccer_germany_bundesliga_women", "soccer_england_league2"}


def _key():
    return env("ODDS_API_KEY")


def _state() -> dict:
    return read_json(STATE, {"fetched": {}, "spent": {}})


def header(r, name: str) -> int | None:
    """Un número de las cabeceras: créditos que quedan (`x-requests-remaining`) o que costó la consulta (`x-requests-last`)."""
    try:
        return int(float(r.headers.get(name)))
    except (TypeError, ValueError):
        return None


def _get(path, **params):
    """(lista recibida, créditos que quedan este mes). Lanza `net.Down` si la fuente no responde."""
    body, r = net.fetch(f"{BASE}{path}", {"apiKey": _key(), **params}, read=net.as_list, full=True)
    return body, header(r, "x-requests-remaining")


def _budget(now: datetime, remaining: int, spent: int) -> int:
    """Créditos que aún se pueden gastar hoy. La cuota se renueva el día 1 a las 00:00 UTC, 19:00 del día anterior en Ecuador:
    esa noche el día sigue siendo el mismo, así que no se gasta de golpe la del mes nuevo."""
    day, end = now.astimezone(ECUADOR).date(), date(now.year, now.month, calendar.monthrange(now.year, now.month)[1])
    w = [2 if (day + timedelta(n)).weekday() > 4 else 1 for n in range((end - day).days + 1)]
    return max(0, (remaining + spent - RESERVE) * w[0] // sum(w) - spent)


def _today(now: datetime) -> str:
    return now.astimezone(ECUADOR).date().isoformat()


def credits(least: int = 0) -> int:
    """Los que quedan para hoy después de lo ya pedido; 0 si no se sabe. `least`: los que se pueden usar aunque hoy no queden."""
    st, now = _state(), datetime.now(timezone.utc)
    if not _key() or not isinstance(st.get("left"), int):
        return 0
    return max(_budget(now, st["left"], st["spent"].get(_today(now), 0)), min(least, st["left"] - RESERVE))


def charge(cost: int, remaining: int | None) -> None:
    """Apunta lo que costó una consulta hecha fuera de `update`."""
    st, d = _state(), _today(datetime.now(timezone.utc))
    st["spent"] = {d: st["spent"].get(d, 0) + cost}
    st["left"] = remaining if remaining is not None else st.get("left", 0) - cost
    write_json(STATE, st)


def update(combo: bool = False, again=()) -> None:
    """`combo`: hoy todavía hay que elegir la combinada del día, y se guardan créditos para preguntar cuánto la paga 1xBet.
    `again`: ligas que se piden otra vez ya, aunque se pase del reparto de hoy (los días siguientes tocan a algo menos)."""
    if not _key():
        print("The Odds API: sin clave, se omite"); return
    st = _state()
    now = datetime.now(timezone.utc)
    today = _today(now)
    sports, remaining = _get("/sports")
    if sports is None or remaining is None:
        print("The Odds API: no responde"); return
    budget = _budget(now, remaining, st["spent"].get(today, 0))
    if combo:
        budget -= min(ASK_MAX, budget // 3)
    keys = [s["key"] for s in sports if isinstance(s, dict) and s.get("key") and s.get("active") and not s.get("has_outrights")
            and (s["key"] in PRIORITY or s.get("group") in ("Soccer", "Tennis")) and s["key"] not in SKIP]
    # eventos próximos (gratis) para decidir qué vale la pena pedir
    cand = []
    horizon = (now + timedelta(hours=36)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for k in keys:
        last = safe(when, st["fetched"].get(k)) if st["fetched"].get(k) else None
        age = (now - last).total_seconds() / 3600 if last else 999
        if age < REFRESH_H and k not in again:
            continue
        try:
            evs, _ = _get(f"/sports/{k}/events", commenceTimeTo=horizon)
        except net.Down:
            break
        n = len(evs or [])
        if n:
            # primero lo que hoy no se ha pedido, por prioridad; repetir algo, solo si sobra presupuesto
            cand.append((k not in again, last is not None and _today(last) == today, PRIORITY.get(k, 5 if k.startswith("tennis") else 9), -n, k))
    cand.sort()
    spent = 0
    for *_, k in cand:
        markets = ("h2h,spreads,totals" if k in SPORT_KEY.values() else "h2h" if k.startswith("tennis") else "h2h,totals")
        cost = len(markets.split(","))
        if spent + cost > budget and (k not in again or cost > remaining - RESERVE):
            continue
        try:
            data, rem = _get(f"/sports/{k}/odds", regions=REGION, markets=markets, oddsFormat="decimal",
                             commenceTimeTo=horizon)
        except net.Down:
            break
        if data is None:
            continue
        spent += cost
        write_json(DIR / f"{k}.json", {"fetched": now.isoformat(timespec="minutes"), "events": data})
        st["fetched"][k] = now.isoformat(timespec="minutes")
        remaining = rem if rem is not None else remaining - cost
    st["spent"], st["left"] = {today: st["spent"].get(today, 0) + spent}, remaining
    write_json(STATE, st)
    print(f"The Odds API: {spent} créditos hoy en esta corrida (presupuesto {budget}), quedan {remaining} este mes")


# ------------------------------------------------------------------ cruce con nuestros partidos
def _n(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(fc|cf|sc|ac|afc|cd|ca|club|de|la|the|u21|u23)\b", " ", s)
    return re.sub(r"[^a-z0-9]", "", s)


def _sim(a: str, b: str) -> float:
    a, b = _n(a), _n(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 0.95
    return difflib.SequenceMatcher(None, a, b).ratio()


def _event(e: dict) -> dict:
    """Solo lo que está entero: equipos, hora y cuotas que son números posibles."""
    def outcomes(m):
        return [o for o in m.get("outcomes") or [] if o.get("name") and isinstance(o.get("price"), (int, float)) and 1 < o["price"] < 1001]
    books = [{**b, "markets": [{**m, "outcomes": outcomes(m)} for m in b.get("markets") or []]}
             for b in e.get("bookmakers") or [] if b.get("key") and b.get("title")]
    if not e["home_team"] or not e["away_team"]:
        raise ValueError("partido sin equipos")
    return {**e, "_t": when(e["commence_time"]), "bookmakers": books}


def _events() -> list[dict]:
    """Partidos por jugar con las últimas cuotas guardadas (como mucho de hace día y medio: solo se piden los de 36 h)."""
    now, got = datetime.now(timezone.utc), []
    for f in sorted(DIR.glob("*.json")):
        if f.name != "state.json":
            j = read_json(f, {"events": []})
            got += [{**e, "_at": j.get("fetched")} for x in j["events"] if (e := safe(_event, x))]
    return [e for e in got if e["_t"] > now]


def find(evts: list[dict], home: str, away: str, at: str) -> dict | None:
    t = when(at)
    best, score = None, 0.0
    for e in evts:
        if abs((e["_t"] - t).total_seconds()) > 4 * 3600:
            continue
        s = min(_sim(home, e["home_team"]), _sim(away, e["away_team"]))
        if s > score:
            best, score = e, s
    return best if score >= 0.6 else None


def market(sport_key: str, home: str, away: str, at: str) -> dict:
    """Cuotas de una casa de referencia con la misma forma que las de ESPN, para los partidos que llegan de un respaldo."""
    e = find([x for x in _events() if x.get("sport_key") == sport_key], home, away, at)
    if not e:
        return {}
    hockey = sport_key.startswith("icehockey")
    for b in sorted((b for b in e["bookmakers"] if not hockey or b["key"] in OT_BOOKS), key=lambda b: (b["key"] != "pinnacle", -len(b["markets"]))):
        mk = {m.get("key"): {o["name"]: o for o in m["outcomes"]} for m in b["markets"]}
        h, a = ([(mk.get(k) or {}).get(e[f"{s}_team"]) or {} for k in ("h2h", "spreads")] for s in ("home", "away"))
        over, under = ((mk.get("totals") or {}).get(x) or {} for x in ("Over", "Under"))
        if h[0] and a[0]:
            return {"book": b["title"], "home_ml": h[0]["price"], "away_ml": a[0]["price"], "home_line": h[1].get("point"),
                    "home_line_odds": h[1].get("price"), "away_line_odds": a[1].get("price"), "total": over.get("point"),
                    "over_odds": over.get("price"), "under_odds": under.get("price")}
    return {}


def _collect(e: dict, market: str, point=None) -> dict:
    """{outcome_name: [(price, bookmaker_title, bookmaker_key)]}"""
    out: dict[str, list] = {}
    hockey = e.get("sport_key", "").startswith("icehockey")
    for b in e.get("bookmakers", []):
        if hockey and b["key"] not in OT_BOOKS:
            continue  # casas europeas: hockey en tiempo reglamentario, otro mercado
        for m in b.get("markets", []):
            if m["key"] != market:
                continue
            for o in m["outcomes"]:
                if point is not None and o.get("point") != point:
                    continue
                out.setdefault(o["name"] if market != "spreads" else f"{o['name']}|{o.get('point')}", []).append(
                    (o["price"], b["title"], b["key"]))
    return out


def _summary(groups: list[list]) -> tuple[list, list, list | None, str, list]:
    """Mejor cuota por resultado + prob. sin margen de la casa sharp (o del promedio)."""
    ref_p, ref = None, "Promedio"
    for sk in SHARP:
        prices = [next((p for p, _, k in g if k == sk), None) for g in groups]
        if all(prices):
            ref_p, ref = (devig_1x2(prices) if len(prices) == 3 else devig(prices)), {"pinnacle": "Pinnacle", "betfair_ex_eu": "Betfair", "matchbook": "Matchbook"}[sk]
            break
    if ref_p is None:
        avg = [sum(p for p, _, _ in g) / len(g) for g in groups]
        ref_p = devig_1x2(avg) if len(avg) == 3 else devig(avg)
    books_only = [[x for x in g if x[2] not in EXCHANGES] or g for g in groups]
    # Una cuota más de 8% por encima de la justa casi nunca es value: es otra regla de liquidación
    # (p. ej. hockey en tiempo reglamentario en casas europeas) o una cuota vieja. No cuenta como mejor cuota.
    sane = [[x for x in g if x[0] * rp - 1 <= MAX_EDGE] or [min(g)] for g, rp in zip(books_only, ref_p)]
    best = [max(g) for g in sane]
    # Consenso (Kaunitz, Zhong y Kreiner 2017): la mejor cuota supera la del promedio de casas con 3 puntos menos de
    # probabilidad. Backtest football-data (cuotas previas al cierre): EV>3% vs Pinnacle solo -> 3734 apuestas,
    # ROI +5.1%, CLV +5.1%; EV>3% Y consenso -> 300 apuestas, ROI +15.8%, CLV +7.9%, positivo los 4 años.
    avg = [sum(x[0] for x in g) / len(g) for g in books_only]
    cons = [len(g) >= 4 and b[0] > 1 / max(1 / a - CONS_ALPHA, 1e-6) for g, a, b in zip(books_only, avg, best)]
    return [b[0] for b in best], [b[1] for b in best], ref_p, ref, cons


def enrich_football(fut: dict | None) -> int:
    evts = _events()

    def one(m) -> bool:
        e = find(evts, m["home"], m["away"], m["kickoff"])
        if not e:
            return False
        g = _collect(e, "h2h")
        names = [e["home_team"], "Draw", e["away_team"]]
        if all(g.get(x) for x in names):
            odds, books, p, ref, cons = _summary([g[x] for x in names])
            m["mkt"].update({"ref": ref, "p": [r3(x) for x in p], "best_1x2": odds, "best_books": books,
                             "n_books": len(e.get("bookmakers", []))})
            m["picks"] = [x for x in m["picks"] if x["market"] != "1X2"]
            gm = m["goals"]
            for lab, key, o, b, mp, c in zip(("1 " + m["home"], "X", "2 " + m["away"]), ("1", "X", "2"), odds, books, p, cons):
                m["picks"].append({"market": "1X2", "pick": lab, "prob": gm[key], "odds": o, "book": b,
                                   "mkt_prob": r3(mp), "ev": r3(ev(gm[key], o)), "consensus": c})
        for line in (2.5, 1.5, 3.5):
            t = _collect(e, "totals", line)
            if t.get("Over") and t.get("Under") and f"o{line}" in m["goals"]:
                odds, books, p, ref, cons = _summary([t["Over"], t["Under"]])
                po = m["goals"][f"o{line}"]
                m["picks"] = [x for x in m["picks"] if not (x["market"] == "Goles" and str(line) in x["pick"])]
                for lab, pr, o, b, mp, c in ((f"Más de {line}", po, odds[0], books[0], p[0], cons[0]),
                                             (f"Menos de {line}", 1 - po, odds[1], books[1], p[1], cons[1])):
                    m["picks"].append({"market": "Goles", "pick": lab, "prob": r3(pr), "odds": o, "book": b,
                                       "mkt_prob": r3(mp), "ev": r3(ev(pr, o)), "consensus": c})
        return True
    return sum(bool(safe(one, m)) for m in (fut or {}).get("matches", []))


def enrich_tennis(ten: dict | None) -> int:
    """Ganador del partido: mejor cuota entre casas + probabilidad sin margen de Pinnacle."""
    evts = [e for e in _events() if e.get("sport_key", "").startswith("tennis")]

    def one(m) -> bool:
        e = find(evts, m["p1"], m["p2"], m["date"])
        flip = False
        if not e:
            e, flip = find(evts, m["p2"], m["p1"], m["date"]), True
        if not e:
            return False
        h = _collect(e, "h2h")
        a, b = (e["away_team"], e["home_team"]) if flip else (e["home_team"], e["away_team"])
        if not (h.get(a) and h.get(b)):
            return False
        odds, books, p, ref, cons = _summary([h[a], h[b]])
        m["mkt"] = {"ref": ref, "p": [r3(x) for x in p], "best": odds, "books": books, "n_books": len(e.get("bookmakers", []))}
        m["picks"] = [{"market": "Ganador", "pick": name, "prob": pr, "odds": o, "book": bk, "mkt_prob": r3(mp), "ev": r3(ev(pr, o)), "consensus": c}
                      for name, pr, o, bk, mp, c in zip((m["p1"], m["p2"]), (m["model"]["p1"], m["model"]["p2"]), odds, books, p, cons)]
        return True
    return sum(bool(safe(one, m)) for m in (ten or {}).get("matches", []))


def enrich_nba(nba: dict | None, sport_key: str = "basketball_nba") -> int:
    """Sirve para cualquier deporte de equipos con ganador / hándicap / total (NBA, NFL, NHL, MLB)."""
    evts = [e for e in _events() if e.get("sport_key") == sport_key]

    def one(g) -> bool:
        e = find(evts, g.get("home_name") or g["home"], g.get("away_name") or g["away"], g["date"])
        mdl = g.get("model") or {}
        if not e or not mdl.get("picks"):
            return False
        h = _collect(e, "h2h")
        if h.get(e["home_team"]) and h.get(e["away_team"]):
            odds, books, p, ref, cons = _summary([h[e["home_team"]], h[e["away_team"]]])
            for x in mdl["picks"]:
                if x["market"] == "Ganador":
                    i = 0 if x["pick"] in (g["home"], g.get("home_name")) else 1
                    x.update({"odds": odds[i], "book": books[i], "mkt_prob": r3(p[i]), "ev": r3(ev(x["prob"], odds[i])), "consensus": cons[i]})
            mdl["best_ml"] = {"odds": odds, "books": books}
        for x in mdl["picks"]:
            if x["market"] == "Total":
                line = float(x["pick"].split()[-1])
                t = _collect(e, "totals", line)
                if t.get("Over") and t.get("Under"):
                    odds, books, p, _, cons = _summary([t["Over"], t["Under"]])
                    i = 0 if x["pick"].startswith("Más") else 1
                    x.update({"odds": odds[i], "book": books[i], "mkt_prob": r3(p[i]), "ev": r3(ev(x["prob"], odds[i])), "consensus": cons[i]})
            elif x["market"] == "Hándicap":
                team, pt = x["pick"].rsplit(" ", 1)
                is_home = team in (g["home"], g.get("home_name"))
                name = e["home_team"] if is_home else e["away_team"]
                other = e["away_team"] if is_home else e["home_team"]
                s = _collect(e, "spreads")
                a, b = s.get(f"{name}|{float(pt)}"), s.get(f"{other}|{-float(pt)}")
                if a and b:
                    odds, books, p, _, cons = _summary([a, b])
                    x.update({"odds": odds[0], "book": books[0], "mkt_prob": r3(p[0]), "ev": r3(ev(x["prob"], odds[0])), "consensus": cons[0]})
        return True
    return sum(bool(safe(one, g)) for g in (nba or {}).get("games", []))
