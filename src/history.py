"""Historial: registra cada pick de value y cada combinada publicada y las liquida solas con los resultados.

Tipos: simple (pick de value), sugerida (combinada de 2-3 picks de value), dia_cuotas (combinada del día con
cuotas reales) y dia_todos (combinada del día de todos los mercados; sin cuota en los datos: se liquida a su
cuota mínima, que es lo que pagaría tu casa como poco si la juegas solo cuando cumple).
Apuesta plana de 1 unidad. Las combinadas del día se fijan con la primera publicación del día (hora Ecuador).
Resultados: ESPN (NBA, NFL, NHL, MLB, tenis y fútbol), en cuanto da el partido por terminado; en las ligas que ESPN no
lleva, TheSportsDB, Wikipedia o API-Football, y football-data como último respaldo. Si un partido no aparece 4 días
después, la selección queda nula. Mientras tanto la página pregunta ella misma a ESPN (site/data/live.json).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from common import DATA, ECUADOR, SITE_DATA

FILE = DATA / "history" / "entries.json"
VOID_AFTER = timedelta(days=4)
# Etapas del modelo: cada pick pertenece a la etapa en la que se publicó. Al cambiar cálculos que muevan las
# probabilidades, añadir una fila con la hora (UTC) en que quedó publicado; la última es el modelo actual.
STAGES = [{"id": "e1", "from": None},
          {"id": "e2", "from": "2026-12-22T03:00+00:00"}]  # marcador a los 90 en copas, una sola matriz de goles, 1.ª mitad NBA desde la línea, tarjetas, reparto de victorias por margen en todas las ligas
# Ligas de football-data -> misma liga en ESPN (resultados al día; football-data actualiza 1-2 veces por semana)
DIV_ESPN = {"E0": "eng.1", "E1": "eng.2", "E2": "eng.3", "E3": "eng.4", "SP1": "esp.1", "SP2": "esp.2", "D1": "ger.1",
            "D2": "ger.2", "I1": "ita.1", "I2": "ita.2", "F1": "fra.1", "F2": "fra.2", "N1": "ned.1", "P1": "por.1",
            "B1": "bel.1", "T1": "tur.1", "SC0": "sco.1", "SC1": "sco.2", "G1": "gre.1", "ARG": "arg.1", "BRA": "bra.1",
            "MEX": "mex.1", "USA": "usa.1", "AUT": "aut.1", "SWZ": "sui.1", "DNK": "den.1", "NOR": "nor.1",
            "SWE": "swe.1", "POL": "pol.1", "ROU": "rou.1", "RUS": "rus.1", "JPN": "jpn.1", "CHN": "chn.1",
            "IRL": "irl.1", "FIN": "fin.1"}
US_PATH = {"NBA": "basketball/nba", "NFL": "football/nfl", "NHL": "hockey/nhl", "MLB": "baseball/mlb"}


def _t(s):
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _load():
    return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}


def _save(h):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(h, ensure_ascii=False, indent=0), encoding="utf-8")


def _leg(l: dict) -> dict:
    keep = ("sport", "event", "league", "when", "market", "pick", "odds", "book", "prob", "mkt_prob", "spec", "ids", "src")
    return {k: l[k] for k in keep if l.get(k) is not None}


def _id(kind, legs, day=""):
    key = kind + day + "|".join(sorted(f"{l['event']}:{l['market']}:{l['pick']}" for l in legs))
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def _entry(kind, legs, odds, prob, min_odds, extra=None):
    now = datetime.now(timezone.utc)
    return {"kind": kind, "created": now.isoformat(timespec="minutes"),
            "day": now.astimezone(ECUADOR).date().isoformat(), "legs": [_leg(l) for l in legs],
            "odds": odds, "prob": prob, "min_odds": min_odds, "status": "pending", **(extra or {})}


# ------------------------------------------------------------------ registro
def _side(sp: dict) -> str:
    """A qué se apuesta, sin la línea: ganador y hándicap del mismo equipo son la misma apuesta; más de 2.5 y 3.5 también."""
    t = sp["t"]
    if t in ("ml", "spread"):
        return sp["side"]
    if t == "res":
        return {"1": "home", "2": "away"}.get(sp["k"], sp["k"])
    if t == "ou":
        return f"{sp['stat']}:{sp['side']}:{'mas' if sp['over'] else 'menos'}"
    return json.dumps(sp, sort_keys=True)


def _same_bet(a: dict, b: dict) -> bool:
    if a["sport"] != b["sport"] or _side(a["spec"]) != _side(b["spec"]):
        return False
    ea, eb = (a.get("ids") or {}).get("eid"), (b.get("ids") or {}).get("eid")
    if ea and eb:  # en béisbol los mismos equipos juegan varios días seguidos
        return str(ea) == str(eb)
    return a["event"] == b["event"] and abs(_t(a["when"]) - _t(b["when"])) < timedelta(days=3)


def record(h: dict, value: list, parlays: list) -> None:
    now = datetime.now(timezone.utc)
    for p in value:
        if not p.get("spec") or _t(p["when"]) <= now:
            continue
        # Una sola apuesta por partido y equipo (la primera publicada): LAC, LAC +8.5 y LAC +9.5 ganan o pierden juntas
        # y contarlas como tres exagera las rachas. La fecha va en el id para que valga otro cruce de los mismos equipos.
        i = _id("simple", [p], str(p["when"])[:10])
        if i not in h and not any(e["kind"] == "simple" and _same_bet(e["legs"][0], p) for e in h.values()):
            h[i] = _entry("simple", [p], p["odds"], p["prob"], round(1.03 / p["prob"], 2),
                          {"ev": p.get("ev"), "warning": p.get("warning"), "consensus": bool(p.get("consensus"))})
    for c in parlays or []:
        legs = c["legs"]
        if any(not l.get("spec") for l in legs) or any(_t(l["when"]) <= now for l in legs):
            continue
        # Cada pick cuenta en una sola combinada (la primera; en la misma tanda, la de más value): si no, un solo
        # partido fallado hacía perder cuatro combinadas a la vez
        i = _id("sugerida", legs, "|".join(sorted(str(l["when"])[:10] for l in legs)))
        if i not in h and not any(e["kind"] == "sugerida" and any(_same_bet(a, b) for a in e["legs"] for b in legs) for e in h.values()):
            h[i] = _entry("sugerida", legs, c["odds"], c["prob"], c["min_odds"], {"ev": c.get("ev")})


OUTCOME = ("result", "score", "val", "et")


def _logos(l: dict) -> list | None:
    """Escudos de la pata; se guardan con ella la primera vez."""
    if not l.get("logos"):
        l["logos"] = results().logos(l)
    return l["logos"]


def _shown(e: dict) -> dict:
    """Combinada del día tal como se publicó, con lo que pasó en cada pata y sus escudos (cuando empieza el partido, la
    página ya no lo tiene en la lista)."""
    legs = [{**d, **{k: l[k] for k in OUTCOME if k in l}, "logos": _logos(l)} for d, l in zip(e["display"]["legs"], e["legs"])]
    return {**e["display"], "legs": legs, "locked": e["created"], "day": e["day"], "status": e["status"], "repeat": bool(e.get("repeat"))}


def lock_daily(h: dict, dd: dict | None) -> dict | None:
    """La combinada del día queda fija con la primera publicación del día (las tres variantes). Si comparte un pick con
    otra ya registrada (de hoy o de otro día) se guarda igual, para que siga fija, pero con `repeat`: no cuenta.
    `prev` es la del último día anterior, para poder ver cómo terminó."""
    if not dd:
        return dd
    now = datetime.now(timezone.utc).astimezone(ECUADOR)
    today, since = now.date().isoformat(), (now - timedelta(days=3)).date().isoformat()
    for kind, holder in (("dia_cuotas", dd), ("dia_todos", dd.get("all") or {}), ("dia_varios", dd.get("multi") or {})):
        old = [e for e in h.values() if e["kind"] == kind and since <= e["day"] < today]
        if old:
            holder["prev"] = _shown(max(old, key=lambda e: e["day"]))
        locked = next((e for e in h.values() if e["kind"] == kind and e["day"] == today), None)
        if locked:
            holder["best"] = _shown(locked)
            continue
        b = holder.get("best")
        if b and all(l.get("spec") for l in b["legs"]):
            i = _id(kind, b["legs"], today)
            odds = b.get("odds") or b["min_odds"]  # sin cuota real: se liquida a la cuota mínima
            rep = any(e["kind"].startswith("dia_") and not e.get("repeat") and any(_same_bet(x, y) for x in e["legs"] for y in b["legs"])
                      for e in h.values())
            h[i] = _entry(kind, b["legs"], odds, b["prob"], b["min_odds"],
                          {"display": b, "odds_assumed": not b.get("odds"), **({"repeat": True} if rep else {})})
            holder["best"] = _shown(h[i])
    return dd


# ------------------------------------------------------------------ resultados
_R = None


def results() -> "Results":
    """Los resultados se leen una sola vez por actualización."""
    global _R
    _R = _R or Results()
    return _R


def _country(div: str) -> str | None:
    if div.startswith("sdb."):
        import sportsdb
        return sportsdb.TARGETS.get(div[4:], (None,))[0]
    if div.startswith("wiki."):
        import wikicups
        return wikicups.CUPS.get(div[5:], (None,))[0]
    import football
    return (football.MAIN.get(div) or football.NEW.get(div) or (None,))[0]


class Results:
    def __init__(self):
        self._cache = {}

    def _get(self, key, fn):
        if key not in self._cache:
            try:
                self._cache[key] = fn()
            except Exception as e:  # una fuente caída no debe frenar el resto
                print("Aviso historial:", key, e)
                self._cache[key] = None
        return self._cache[key]

    def team(self, sport, eid):
        if sport == "NBA":
            import csv
            def f():
                with (DATA / "nba" / "games.csv").open(encoding="utf-8") as fh:
                    return {r["event_id"]: {"hs": float(r["home_pts"]), "as": float(r["away_pts"])} for r in csv.DictReader(fh)}
            g = (self._get("nba", f) or {}).get(str(eid))
            return {"done": True, **g} if g else None
        import us_sports
        g = (self._get(sport, lambda: us_sports.load(sport.lower())["games"]) or {}).get(str(eid))
        if g and g.get("done"):
            return {"done": True, "hs": g["hs"], "as": g["as"]}
        return None

    def box(self, sport, eid):
        import store
        b = self._get(sport + "_box", lambda: store.load(DATA / f"{sport.lower()}_box")[0])
        return (b or {}).get(str(eid))

    def tennis(self, tour, mid):
        import tennis
        ms = self._get("ten_" + tour, lambda: tennis.load(tour.lower())["matches"])
        m = (ms or {}).get(str(mid))
        return m if m and m.get("done") else None

    def espn_row(self, ids, done=True) -> dict | None:
        """El partido en ESPN (terminado, o como esté si done=False). Con el id no hay duda; si no, por nombres y fecha."""
        import espn_soccer as E
        div = str(ids.get("div"))
        if div.startswith(("sdb.", "wiki.")):
            return None
        slug = DIV_ESPN.get(div, div)
        rows = self._get("espn_" + slug, lambda: E.load(slug)) or []
        ok = [r for r in rows if not done or (r.get("done") and r.get("hg") is not None)]
        return next((r for r in ok if ids.get("eid") and r["id"] == str(ids["eid"])), None) or E.find(ok, ids["home"], ids["away"], _t(ids["when"]))

    def own_row(self, ids) -> dict | None:
        """El partido en TheSportsDB o Wikipedia, cuando la liga sale de ahí."""
        from odds_api import _sim
        div, when = str(ids.get("div")), _t(ids["when"])
        if div.startswith("wiki."):
            import wikicups
            rows, hours = self._get(div, lambda: wikicups.update([div[5:]])[div[5:]]), 48
        elif div.startswith("sdb."):
            import sportsdb
            rows, hours = self._get(div, lambda: sportsdb.load(div[4:])), 36
        else:
            return None
        return next((r for r in rows or [] if abs((_t(r["date"]) - when).total_seconds()) <= hours * 3600
                     and _sim(ids["home"], r["home"]) >= 0.9 and _sim(ids["away"], r["away"]) >= 0.9), None)

    def football(self, ids):
        """Resultado a los 90 minutos, o None si todavía no se sabe. `et`: hubo prórroga, y entonces los córners, las
        tarjetas y los tiros la incluyen y no sirven para liquidar."""
        div, when = str(ids.get("div")), _t(ids["when"])
        r = self.espn_row(ids)
        if r:
            def pair(k):
                return r.get(f"h_{k}"), r.get(f"a_{k}")
            if r.get("et"):
                return {"done": True, "hs": r["hg"], "as": r["ag"], "stats": {}, "et": True}
            y, red = pair("yellow"), pair("red")
            stats = {"corners": pair("corners"), "cards": (None, None) if None in y else (y[0] + (red[0] or 0), y[1] + (red[1] or 0)),
                     "sot": pair("sot"), "shots": pair("shots")}
            if div in DIV_ESPN and any(None in v for v in stats.values()):   # lo que ESPN no publicó puede traerlo football-data
                fd = (self._football_data(div, ids, when) or {}).get("stats") or {}
                stats = {k: fd.get(k, v) if None in v else v for k, v in stats.items()}
            return {"done": True, "hs": r["hg"], "as": r["ag"], "stats": stats}
        o = self.own_row(ids)
        if o and o["done"] and not o.get("et") and (div.startswith("wiki.") or self._firm(o)):
            return {"done": True, "hs": o["hg"], "as": o["ag"], "stats": {}}
        import api_football
        return api_football.result(_country(div), ids["home"], ids["away"], when) or self._football_data(div, ids, when)

    def _firm(self, row):
        import sportsdb
        return sportsdb.firm(row)

    def _football_data(self, div, ids, when):
        import football
        from odds_api import _sim
        if (div not in football.MAIN and div not in football.NEW) or when + timedelta(hours=20) > datetime.now(timezone.utc):
            return None   # publica con uno o varios días de retraso: antes no vale la pena bajarlo todo
        df = (self._get("fd", football.load_results) or {}).get(div)
        if df is None:
            return None
        d = when.astimezone(ECUADOR).date()
        for _, r in df.iterrows():
            if abs((r["dt"].date() - d).days) <= 1 and _sim(ids["home"], r["home"]) >= 0.9 and _sim(ids["away"], r["away"]) >= 0.9:
                v = lambda k: None if k not in r or r[k] != r[k] else float(r[k])  # noqa: E731
                return {"done": True, "hs": float(r["hg"]), "as": float(r["ag"]),
                        "stats": {"corners": (v("HC"), v("AC")), "cards": (v("HCARDS"), v("ACARDS")),
                                  "sot": (v("HST"), v("AST")), "shots": (v("HS"), v("AS"))}}
        return None

    def logos(self, l) -> list | None:
        """Escudos de una pata, en el orden del nombre del partido."""
        ids, sport = l.get("ids") or {}, l["sport"]
        try:
            if sport == "Fútbol":
                r = self.espn_row(ids, done=False) or self.own_row(ids) or {}
                c = self._get("logos", lambda: json.loads((DATA / "logos.json").read_text(encoding="utf-8"))) or {}
                out = [r.get(f"{s}_logo") or c.get(f"{ids.get('div')}|{ids[s]}") for s in ("home", "away")]
            elif sport == "NBA":
                out = [f"https://a.espncdn.com/i/teamlogos/nba/500/{t.lower()}.png" for t in l["event"].split(" @ ")]
            else:
                import us_sports
                g = (self._get(sport, lambda: us_sports.load(sport.lower())["games"]) or {}).get(str(ids.get("eid"))) or {}
                out = [g.get("away_logo"), g.get("home_logo")]
            return out if any(out) else None
        except (KeyError, OSError, ValueError):
            return None


def _cmp(value, line, over):
    if value is None:
        return None
    if value == line:
        return "void"
    return "won" if (value > line) == over else "lost"


def _n(v):
    return int(v) if float(v).is_integer() else v


def settle_leg(l: dict, R: Results) -> str | None:
    """won / lost / void, o None si aún no hay resultado. Deja en la pata lo que pasó: `score` (marcador, en el orden del
    nombre del partido), `val` (córners, tarjetas, yardas...) y `et` (hubo prórroga: el marcador es el de los 90')."""
    sp, ids, sport = l.get("spec"), l.get("ids", {}), l.get("sport")
    if not sp:
        return "void"
    t = sp["t"]
    if t == "tml":
        m = R.tennis(ids.get("tour", "atp"), ids.get("eid"))
        if not m:
            return None
        s = [x for x in zip(*(m.get("sets") or [])) if None not in x]
        if s:
            l["score"] = [sum(a > b for a, b in s), sum(b > a for a, b in s)]
        return "void" if m.get("ret") else ("won" if m["winner"] == sp["p"] else "lost")
    r = R.football(ids) if sport == "Fútbol" else R.team(sport, ids.get("eid"))
    if t == "prop":
        b = R.box(sport, ids.get("eid"))
        if not b or not r:
            return None
        l["score"] = [_n(r["as"]), _n(r["hs"])]
        row = next((s for pid, n, tm, g, s in b["p"] if pid == sp["pid"]), None)
        if row is None:
            return "void"
        l["val"] = _n(row.get(sp["stat"], 0))
        return _cmp(l["val"], sp["line"], sp["over"])
    if not r:
        return None
    hs, as_ = r["hs"], r["as"]
    l["score"] = [_n(hs), _n(as_)] if sport == "Fútbol" else [_n(as_), _n(hs)]
    if r.get("et"):
        l["et"] = True
    if t == "res":
        ok = {"1": hs > as_, "X": hs == as_, "2": hs < as_, "1X": hs >= as_, "X2": hs <= as_, "12": hs != as_}[sp["k"]]
        return "won" if ok else "lost"
    if t == "ml":
        if hs == as_:
            return "void"
        return "won" if (hs > as_) == (sp["side"] == "home") else "lost"
    if t == "score":
        ok = {"home_scores": hs > 0, "away_scores": as_ > 0, "btts": hs > 0 and as_ > 0, "nbtts": not (hs > 0 and as_ > 0)}[sp["k"]]
        return "won" if ok else "lost"
    if t == "spread":
        d = (hs - as_ if sp["side"] == "home" else as_ - hs) + sp["line"]
        return "void" if d == 0 else ("won" if d > 0 else "lost")
    if t == "ou":
        if sp["stat"] in ("goals", "points"):
            v = {"total": hs + as_, "home": hs, "away": as_}[sp["side"]]
        else:
            h, a = (r.get("stats") or {}).get(sp["stat"], (None, None))
            if h is None or a is None:
                return "void" if r.get("et") else None   # la estadística puede llegar más tarde que el marcador
            v = {"total": h + a, "home": h, "away": a}[sp["side"]]
            l["val"] = _n(v)
        return _cmp(v, sp["line"], sp["over"])
    return "void"


def settle(h: dict) -> int:
    R = results()
    now = datetime.now(timezone.utc)
    n = 0
    for e in h.values():
        # Todas las patas, también las de una combinada ya perdida: cada una tiene que enseñar cómo quedó
        for l in e["legs"]:
            late = _t(l["when"]) + VOID_AFTER < now
            if not late:
                _logos(l)
            if _t(l["when"]) > now or ("result" in l and ("score" in l or late)):
                continue
            r = settle_leg(l, R)
            if "result" not in l and (r or late):
                l["result"] = r or "void"
        if e["status"] != "pending":
            continue
        res = [l.get("result") for l in e["legs"]]
        if any(r == "lost" for r in res):
            e["status"], e["profit"] = "lost", -1.0
        elif all(res):
            odds = 1.0
            for l in e["legs"]:
                if l["result"] == "won":
                    odds *= l.get("odds") or (e["odds"] ** (1 / len(e["legs"])))
            if all(r == "void" for r in res):
                e["status"], e["profit"] = "void", 0.0
            else:
                # combinadas: si no hubo patas nulas se usa la cuota total registrada
                odds = e["odds"] if all(r == "won" for r in res) else odds
                e["status"], e["profit"] = "won", round(odds - 1, 4)
        else:
            continue
        e["settled"] = now.isoformat(timespec="minutes")
        n += 1
    return n


def stage_of(created: str) -> str:
    return [s["id"] for s in STAGES if not s["from"] or _t(created) >= _t(s["from"])][-1]


def summary(h: dict) -> dict:
    """Totales de todo el historial y, aparte, los de cada etapa del modelo."""
    es = list(h.values())
    stages = [{**s, "to": STAGES[i + 1]["from"] if i + 1 < len(STAGES) else None,
               **_stats([e for e in es if stage_of(e["created"]) == s["id"]])} for i, s in enumerate(STAGES)]
    return {"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"), **_stats(es), "stages": stages}


def _stats(es: list) -> dict:
    es = [e for e in es if not e.get("repeat")]

    def agg(es):
        st = [e for e in es if e["status"] in ("won", "lost")]
        won = sum(e["status"] == "won" for e in st)
        pnl = sum(e["profit"] for e in st)
        exp = sum(e["prob"] for e in st)
        return {"n": len(st), "won": won, "hit": round(won / len(st), 3) if st else None, "expected_hit": round(exp / len(st), 3) if st else None,
                "units": round(pnl, 2), "roi": round(pnl / len(st), 4) if st else None,
                "pending": sum(e["status"] == "pending" for e in es), "void": sum(e["status"] == "void" for e in es)}
    by_kind = {k: agg([e for e in es if e["kind"] == k]) for k in ("simple", "sugerida", "dia_cuotas", "dia_todos", "dia_varios")}
    sports = sorted({e["legs"][0]["sport"] for e in es if e["kind"] == "simple"})
    by_sport = {s: agg([e for e in es if e["kind"] == "simple" and e["legs"][0]["sport"] == s]) for s in sports}
    simple = [e for e in es if e["kind"] == "simple"]
    by_cons = {"Con doble confirmación": agg([e for e in simple if e.get("consensus")]),
               "Solo contra Pinnacle": agg([e for e in simple if not e.get("consensus")])}
    markets = sorted({e["legs"][0]["market"] for e in es if e["kind"] == "simple"})
    by_market = {m: agg([e for e in es if e["kind"] == "simple" and e["legs"][0]["market"] == m]) for m in markets}
    curve, acc = [], 0.0
    for e in sorted((e for e in es if e["status"] in ("won", "lost")), key=lambda e: e["settled"]):
        acc += e["profit"]
        curve.append([(datetime.fromisoformat(e["settled"]) - timedelta(hours=5)).strftime("%Y-%m-%d"), e["kind"], round(acc, 2)])
    recent = sorted(es, key=lambda e: e["created"], reverse=True)[:120]
    slim = [{k: e.get(k) for k in ("kind", "created", "day", "odds", "prob", "min_odds", "status", "profit", "odds_assumed", "warning")}
            | {"legs": [{k: l.get(k) for k in ("sport", "event", "market", "pick", "odds", "when", "spec", "logos", *OUTCOME) if l.get(k) is not None}
                        for l in e["legs"]]}
            for e in recent]
    return {"total": agg(es), "by_kind": by_kind,
            "by_sport": by_sport, "by_market": by_market, "by_consensus": by_cons, "curve": curve, "recent": slim}


def run(value, parlays, dd):
    h = _load()
    n = settle(h)
    record(h, value, parlays)
    dd = lock_daily(h, dd)
    _save(h)
    s = summary(h)
    (SITE_DATA / "history.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    print(f"Historial: {len(h)} registros, {n} liquidados ahora, {s['total']['pending']} pendientes")
    return dd


# ------------------------------------------------------------------ resultados públicos (para «La aposté»)
EVENTS = DATA / "history" / "events.json"
KEEP_DAYS = 21


def prop_key(sp: dict) -> str:
    return f"{sp['pid']}|{sp['stat']}|{float(sp['line']):g}|{'mas' if sp['over'] else 'menos'}"


def _ek(vkey, when):
    return f"{vkey}|{str(when)[:16]}"


def track_events(nba, fut, extra, ten) -> None:
    """Guarda cada partido publicado (clave = la misma que usa la página) con lo necesario para buscar su resultado."""
    ev = json.loads(EVENTS.read_text(encoding="utf-8")) if EVENTS.exists() else {}
    for g in (nba or {}).get("games", []):
        ev.setdefault(_ek(f"NBA|{g['away']} @ {g['home']}", g["date"]), {"sport": "NBA", "when": g["date"], "ids": {"eid": g["event_id"]}})
    for sp, d in (extra or {}).items():
        lab = (d or {}).get("label", sp.upper())
        for g in (d or {}).get("games", []):
            ev.setdefault(_ek(f"{lab}|{g['away']} @ {g['home']}", g["date"]), {"sport": lab, "when": g["date"], "ids": {"eid": g["event_id"]}})
    for m in (fut or {}).get("matches", []):
        ev.setdefault(_ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"]),
                      {"sport": "Fútbol", "when": m["kickoff"], "ids": {"div": m.get("div"), "home": m["home"], "away": m["away"], "when": m["kickoff"]}})
        if m.get("espn_id"):
            ev[_ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"])]["ids"]["eid"] = str(m["espn_id"])
    for m in (ten or {}).get("matches", []):
        ev.setdefault(_ek(f"Tenis|{m['p1']} vs {m['p2']}", m["date"]), {"sport": "Tenis", "when": m["date"], "ids": {"eid": m["id"], "tour": m["tour"]}})
    now = datetime.now(timezone.utc)
    R = results()
    for k, e in ev.items():
        # se vuelve a mirar unos días: las estadísticas llegan después del marcador y a veces la fuente lo corrige
        if _t(e["when"]) > now or _t(e["when"]) + VOID_AFTER < now:
            continue
        r = None
        if e["sport"] == "Fútbol":
            r = R.football(e["ids"])
        elif e["sport"] == "Tenis":
            m = R.tennis(e["ids"].get("tour", "atp"), e["ids"]["eid"])
            r = m and {"winner": m["winner"], "ret": bool(m.get("ret"))}
        else:
            r = R.team(e["sport"], e["ids"]["eid"])
        if r:
            e["res"] = {k2: v for k2, v in r.items() if k2 != "done"}
    ev = {k: e for k, e in ev.items() if _t(e["when"]) > now - timedelta(days=KEEP_DAYS)}
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    # Partidos en juego o por jugar: dónde le pregunta la página a ESPN el marcador sin esperar a la próxima actualización
    live = {}
    for k, e in ev.items():
        if "res" in e or not now - VOID_AFTER < _t(e["when"]) < now + timedelta(hours=30):
            continue
        ids = e["ids"]
        if e["sport"] in US_PATH:
            live[k] = [US_PATH[e["sport"]], str(ids["eid"])]
        elif e["sport"] == "Fútbol":
            if not ids.get("eid"):
                r = R.espn_row(ids, done=False)
                if r:
                    ids["eid"] = r["id"]
            if ids.get("eid"):
                live[k] = [f"soccer/{DIV_ESPN.get(ids['div'], ids['div'])}", str(ids["eid"])]
    (SITE_DATA / "live.json").write_text(json.dumps(live, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    EVENTS.write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
    out = {k: e["res"] for k, e in ev.items() if "res" in e}
    # Apuestas de jugadores de las combinadas publicadas: su resultado, para que «Mis apuestas» también las liquide
    for e in _load().values():
        for l in e["legs"]:
            sp = l.get("spec") or {}
            if sp.get("t") == "prop" and l.get("result") and _t(l["when"]) > now - timedelta(days=KEEP_DAYS):
                k = _ek(f"{l['sport']}|{l['event']}", l["when"])
                out[k] = {**out.get(k, {}), "props": {**out.get(k, {}).get("props", {}), prop_key(sp): l["result"]}}
    (SITE_DATA / "results.json").write_text(json.dumps({"updated": now.isoformat(timespec="minutes"), "results": out}, ensure_ascii=False), encoding="utf-8")
    print(f"Resultados públicos: {len(out)} de {len(ev)} partidos seguidos")


# ------------------------------------------------------------------ seguimiento del modelo en TODOS los partidos
TRACK = DATA / "history" / "tracking.json"


def _pk(picks, market, pick):
    return next((p.get("mkt_prob") for p in picks or [] if p.get("market") == market and p.get("pick") == pick), None)


def _preds(nba, fut, extra, ten) -> dict:
    """Probabilidad del modelo (y del mercado sin margen cuando la hay) de cada partido publicado."""
    out = {}
    for m in (fut or {}).get("matches", []):
        g, mk, st = m["goals"], m.get("mkt") or {}, m.get("stats") or {}
        mp = mk.get("p") or [None] * 3
        pr = {"1": [g["1"], mp[0]], "X": [g["X"], mp[1]], "2": [g["2"], mp[2]],
              "Más de 2.5 goles": [g["o2.5"], _pk(m.get("picks"), "Goles", "Más de 2.5")], "Ambos marcan": [g["btts"], None]}
        if (st.get("corners") or {}).get("total", {}).get("9.5") is not None:
            pr["Más de 9.5 córners"] = [st["corners"]["total"]["9.5"], None]
        if (st.get("cards") or {}).get("total", {}).get("4.5") is not None:
            pr["Más de 4.5 tarjetas"] = [st["cards"]["total"]["4.5"], None]
        src = m.get("source") or "football-data"
        out[_ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"])] = {"sport": "Fútbol", "src": src, "when": m["kickoff"], "pred": pr}
    teams = [("NBA", nba)] + [((d or {}).get("label", sp.upper()), d) for sp, d in (extra or {}).items()]
    for lab, d in teams:
        for g in (d or {}).get("games", []):
            md, mk = g.get("model") or {}, g.get("mkt") or {}
            if md.get("p_home") is None:
                continue
            pm = None
            if mk.get("home_ml") and mk.get("away_ml"):
                a, b = 1 / mk["home_ml"], 1 / mk["away_ml"]
                pm = round(a / (a + b), 3)
            pr = {"Gana el local": [md["p_home"], md.get("mkt_p_home", pm)]}
            if md.get("p_over_mkt") is not None and mk.get("total"):
                po = None
                if mk.get("over_odds") and mk.get("under_odds"):
                    a, b = 1 / mk["over_odds"], 1 / mk["under_odds"]
                    po = round(a / (a + b), 3)
                pr["Más de la línea de total"] = [md["p_over_mkt"], po]
            out[_ek(f"{lab}|{g['away']} @ {g['home']}", g["date"])] = {"sport": lab, "when": g["date"], "pred": pr,
                                                                        "line": mk.get("total")}
    for m in (ten or {}).get("matches", []):
        p1 = (m.get("model") or {}).get("p1")
        if p1 is not None:
            out[_ek(f"Tenis|{m['p1']} vs {m['p2']}", m["date"])] = {"sport": "Tenis", "when": m["date"],
                                                                     "pred": {"Gana el jugador 1": [p1, _pk(m.get("picks"), "Ganador", m["p1"])]}}
    return out


def _outcome(rec, name, res):
    if rec["sport"] == "Tenis":
        return None if res.get("ret") or res.get("winner") is None else int(res["winner"] == 0)
    hs, as_ = res.get("hs"), res.get("as")
    if hs is None or as_ is None:
        return None
    if name in ("1", "X", "2"):
        return int({"1": hs > as_, "X": hs == as_, "2": hs < as_}[name])
    if name == "Más de 2.5 goles":
        return int(hs + as_ > 2.5)
    if name == "Ambos marcan":
        return int(hs > 0 and as_ > 0)
    if name in ("Más de 9.5 córners", "Más de 4.5 tarjetas"):
        h, a = (res.get("stats") or {}).get("corners" if "córners" in name else "cards", (None, None))
        return None if h is None or a is None else int(h + a > (9.5 if "córners" in name else 4.5))
    if name == "Gana el local":
        return None if hs == as_ else int(hs > as_)
    if name == "Más de la línea de total":
        ln = rec.get("line")
        return None if ln is None or hs + as_ == ln else int(hs + as_ > ln)
    return None


def track_model(nba, fut, extra, ten) -> None:
    """Guarda la última predicción antes de cada partido y la compara con el resultado: ¿el 60% del modelo sale el 60%
    de las veces? ¿predice mejor o peor que el mercado? Usa todos los partidos, no solo los picks, así que en pocos
    días hay cientos de casos (con los picks solos harían falta meses)."""
    import math
    tr = json.loads(TRACK.read_text(encoding="utf-8")) if TRACK.exists() else {}
    now = datetime.now(timezone.utc)
    for k, r in _preds(nba, fut, extra, ten).items():
        if _t(r["when"]) > now and "y" not in tr.get(k, {}):
            r["pred"] = {n: [None if x is None else round(float(x), 3) for x in v] for n, v in r["pred"].items()}
            tr[k] = r
    ev = json.loads(EVENTS.read_text(encoding="utf-8")) if EVENTS.exists() else {}
    for k, r in tr.items():
        if k not in ev or "res" not in ev[k]:
            continue   # los que ya tenían resultado se repasan: la fuente pudo corregirlo
        r["y"] = {n: _outcome(r, n, ev[k]["res"]) for n in r["pred"]}
    tr = {k: r for k, r in tr.items() if "y" in r or _t(r["when"]) + VOID_AFTER > now}
    TRACK.write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")

    def ll(p, y):
        p = min(max(p, 1e-3), 1 - 1e-3)
        return -math.log(p if y else 1 - p)
    groups: dict = {}
    allp = []
    # solo el modelo actual: si el partido empezó antes del último cambio, su predicción es del modelo anterior
    since = STAGES[-1]["from"]
    cur = [r for r in tr.values() if not since or _t(r["when"]) > _t(since)]
    for r in cur:
        for n, (pm, pk) in r["pred"].items():
            y = (r.get("y") or {}).get(n)
            if y is None:
                continue
            sport = r["sport"] if r["sport"] != "Fútbol" else ("Fútbol (sin cuotas)" if r.get("src") in ("TheSportsDB", "Wikipedia") else "Fútbol")
            groups.setdefault((sport, n), []).append((pm, pk, y))
            allp.append((pm, y))
    rows = []
    for (sport, n), v in sorted(groups.items()):
        wm = [x for x in v if x[1] is not None]
        rows.append({"sport": sport, "market": n, "n": len(v), "pred": round(sum(x[0] for x in v) / len(v), 3),
                     "real": round(sum(x[2] for x in v) / len(v), 3),
                     "ll_model": round(sum(ll(x[0], x[2]) for x in v) / len(v), 4),
                     "n_mkt": len(wm),
                     "ll_model_m": round(sum(ll(x[0], x[2]) for x in wm) / len(wm), 4) if wm else None,
                     "ll_market": round(sum(ll(x[1], x[2]) for x in wm) / len(wm), 4) if wm else None})
    rel = []
    for lo in [i / 10 for i in range(10)]:
        b = [(p, y) for p, y in allp if lo <= p < lo + 0.1]
        if len(b) >= 10:
            rel.append({"bin": f"{int(lo * 100)}-{int(lo * 100) + 10}%", "n": len(b), "pred": round(sum(p for p, _ in b) / len(b), 3),
                        "real": round(sum(y for _, y in b) / len(b), 3)})
    (SITE_DATA / "tracking.json").write_text(json.dumps({"updated": now.isoformat(timespec="minutes"), "since": since, "n_events": sum("y" in r for r in cur),
                                                         "pending": sum("y" not in r for r in cur), "markets": rows, "reliability": rel},
                                                        ensure_ascii=False), encoding="utf-8")
    print(f"Seguimiento del modelo: {sum('y' in r for r in cur)} partidos liquidados, {len(allp)} predicciones")
