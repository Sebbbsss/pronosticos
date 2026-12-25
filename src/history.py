"""Historial: registra cada pick de value y cada combinada publicada y las liquida solas con los resultados.

Tipos: simple (pick de value), sugerida (combinada de 2-3 picks de value), dia_cuotas (combinada del día con
cuotas reales), dia_todos (combinada del día de todos los mercados; sin cuota en los datos: se liquida a su
cuota mínima, que es lo que pagaría tu casa como poco si la juegas solo cuando cumple) y simple_1x (la apuesta simple del día
en 1xBet, a lo que pagaba; solo sirve para compararla con dia_todos y no sale en la portada).
Apuesta plana de 1 unidad. Las del día se fijan con la primera publicación del día (hora Ecuador): el Historial cuenta su cuota
de entonces, y también es de entonces el precio de 1xBet con el que se comparan (`_paid`). En dia_todos, `now` guarda la
probabilidad, la mínima y el precio de la última actualización antes de que empiece, que son los que enseña la portada.
Resultados: ESPN (NBA, NFL, NHL, MLB, tenis y fútbol), en cuanto da el partido por terminado; en las ligas que ESPN no
lleva, TheSportsDB, Wikipedia o API-Football, y football-data como último respaldo. Si un partido no aparece 4 días
después y su fuente sí ha respondido, la selección queda nula; si la fuente está caída, se la espera hasta 21 días.
Mientras tanto la página pregunta ella misma a ESPN (site/data/live.json).
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone

import net
from common import BAD, DATA, ECUADOR, SITE_DATA, read_json, read_own, safe, when as _t, write_json, write_own
from respaldo import is_backup

FILE = DATA / "history" / "entries.json"
VOID_AFTER = timedelta(days=4)
LISTED = timedelta(hours=5)   # lo que puede seguir en la lista un partido ya empezado (ver `run_all.playing`)
GIVE_UP = timedelta(days=21)   # ni con la fuente caída se espera más
# Etapas del modelo: cada pick pertenece a la etapa en la que se publicó. Al cambiar cálculos que muevan las
# probabilidades, añadir una fila con la hora (UTC) en que quedó publicado; la última es el modelo actual.
#   e2: marcador a los 90 en copas, una sola matriz de goles, 1.ª mitad NBA desde la línea, tarjetas, reparto de victorias por margen
#   e3: cuotas de ESPN en las ligas grandes donde football-data no las trae, y la línea de goles del mercado aunque no sea 2.5
STAGES = [{"id": "e1", "from": None},
          {"id": "e2", "from": "2026-12-22T03:00+00:00"},
          {"id": "e3", "from": "2026-12-24T06:22+00:00"}]
# Ligas de football-data -> misma liga en ESPN (resultados al día; football-data actualiza 1-2 veces por semana)
DIV_ESPN = {"E0": "eng.1", "E1": "eng.2", "E2": "eng.3", "E3": "eng.4", "SP1": "esp.1", "SP2": "esp.2", "D1": "ger.1",
            "D2": "ger.2", "I1": "ita.1", "I2": "ita.2", "F1": "fra.1", "F2": "fra.2", "N1": "ned.1", "P1": "por.1",
            "B1": "bel.1", "T1": "tur.1", "SC0": "sco.1", "SC1": "sco.2", "G1": "gre.1", "ARG": "arg.1", "BRA": "bra.1",
            "MEX": "mex.1", "USA": "usa.1", "AUT": "aut.1", "SWZ": "sui.1", "DNK": "den.1", "NOR": "nor.1",
            "SWE": "swe.1", "POL": "pol.1", "ROU": "rou.1", "RUS": "rus.1", "JPN": "jpn.1", "CHN": "chn.1",
            "IRL": "irl.1", "FIN": "fin.1"}
US_PATH = {"NBA": "basketball/nba", "NFL": "football/nfl", "NHL": "hockey/nhl", "MLB": "baseball/mlb"}
VERSUS = ("dia_todos", "simple_1x")   # la combinada que se juega y la simple con la que se compara, las dos a lo que paga 1xBet


def _leg(l: dict) -> dict:
    keep = ("sport", "event", "league", "when", "market", "pick", "odds", "book", "prob", "mkt_prob", "spec", "ids", "src", "tier")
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
        safe(_record_pick, h, p, now)
    for c in parlays or []:
        safe(_record_combo, h, c, now)


def _record_pick(h: dict, p: dict, now: datetime) -> None:
    if not p.get("spec") or _t(p["when"]) <= now:
        return
    # Una sola apuesta por partido y equipo (la primera publicada): LAC, LAC +8.5 y LAC +9.5 ganan o pierden juntas
    # y contarlas como tres exagera las rachas. La fecha va en el id para que valga otro cruce de los mismos equipos.
    i = _id("simple", [p], str(p["when"])[:10])
    if i not in h and not any(e["kind"] == "simple" and _same_bet(e["legs"][0], p) for e in h.values()):
        h[i] = _entry("simple", [p], p["odds"], p["prob"], round(1.03 / p["prob"], 2),
                      {"ev": p.get("ev"), "warning": p.get("warning"), "consensus": bool(p.get("consensus"))})


def _record_combo(h: dict, c: dict, now: datetime) -> None:
    legs = c["legs"]
    if any(not l.get("spec") for l in legs) or any(_t(l["when"]) <= now for l in legs):
        return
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
    """Combinada del día tal como se publicó, con sus últimos números, lo que pasó en cada pata y sus escudos (cuando empieza
    el partido, la página ya no lo tiene en la lista)."""
    now = e.get("now") or {}
    legs = [{**d, **n, **{k: l[k] for k in OUTCOME if k in l}, "logos": _logos(l)}
            for d, n, l in zip(e["display"]["legs"], now.get("legs") or [{}] * len(e["legs"]), e["legs"])]
    return {**e["display"], **now, "legs": legs, "locked": e["created"], "day": e["day"], "status": e["status"], "repeat": bool(e.get("repeat"))}


def fixed(kind: str) -> dict | None:
    """La combinada de hoy de esa clase, si ya salió."""
    return _today(read_own(FILE), kind)


def _today(h: dict, kind: str) -> dict | None:
    today = datetime.now(timezone.utc).astimezone(ECUADOR).date().isoformat()
    return next((e for e in h.values() if e["kind"] == kind and e["day"] == today), None)


def _renew(e: dict, fresh) -> None:
    """Mientras no empiece ninguno de sus partidos, los números de la combinada siguen al mercado."""
    now = datetime.now(timezone.utc)
    if all(_t(l["when"]) > now for l in e["legs"]):
        c, keep = fresh(e["display"]), ("prob", "fair", "min_odds", "house")
        e["now"] = {**{k: c.get(k) for k in keep}, "at": now.isoformat(timespec="minutes"), "legs": [{k: l.get(k) for k in keep} for l in c["legs"]]}


def _fix(holder: dict, best: dict) -> None:
    """Pone la combinada que queda fija. Las otras opciones se recalculan en cada actualización: no repiten sus partidos."""
    rest, mine = [c for c in (holder.get("best"), *(holder.get("alternatives") or [])) if c], {l["event"] for l in best["legs"]}
    holder["best"], holder["alternatives"] = best, [c for c in rest if mine.isdisjoint(l["event"] for l in c["legs"])][:3]


def lock_daily(h: dict, dd: dict, fresh=None) -> None:
    """La combinada del día queda fija con la primera publicación del día (las tres variantes). `fresh`: cómo se renuevan los
    números de la que se juega."""
    e = _today(h, "dia_todos")
    if e and fresh:
        safe(_renew, e, fresh)
    for kind, holder in (("dia_todos", dd["all"]), ("dia_cuotas", dd), ("dia_varios", dd["multi"])):   # primero la que se juega
        safe(_lock, h, kind, holder)


def _lock(h: dict, kind: str, holder: dict) -> None:
    """Si comparte un pick con otra ya registrada (de hoy o de otro día) se guarda igual, para que siga fija, pero con
    `repeat`: no cuenta. «Todos los mercados» y la simple con la que se compara solo las descuenta otra igual de su clase.
    `prev` es la del último día anterior, para poder ver cómo terminó."""
    now = datetime.now(timezone.utc).astimezone(ECUADOR)
    today, since = now.date().isoformat(), (now - timedelta(days=3)).date().isoformat()
    old = [e for e in h.values() if e["kind"] == kind and since <= e["day"] < today]
    if old:
        holder["prev"] = _shown(max(old, key=lambda e: e["day"]))
    locked = _today(h, kind)
    if locked:
        return _fix(holder, _shown(locked))
    b = holder.get("best")
    if b and all(l.get("spec") for l in b["legs"]):
        i = _id(kind, b["legs"], today)
        odds = b.get("odds") or b["min_odds"]  # sin cuota real: se liquida a la cuota mínima
        rep = any(e["kind"].startswith(kind if kind in VERSUS else "dia_") and not e.get("repeat")
                  and any(_same_bet(x, y) for x in e["legs"] for y in b["legs"]) for e in h.values())
        h[i] = _entry(kind, b["legs"], odds, b["prob"], b["min_odds"],
                      {"display": b, "odds_assumed": not b.get("odds"), **({"repeat": True} if rep else {})})
        _fix(holder, _shown(h[i]))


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

    def games(self, sport) -> dict:
        """Partidos de NBA, NFL, NHL o MLB por id."""
        def nba():
            import csv
            with (DATA / "nba" / "games.csv").open(encoding="utf-8") as fh:
                return {r["event_id"]: g for r in csv.DictReader(fh) if (g := safe(_nba_row, r))}

        def us():
            import us_sports
            return us_sports.load(sport.lower())["games"]
        return self._get(sport, nba if sport == "NBA" else us) or {}

    def game(self, l) -> dict:
        """El partido por su id; si entró por una fuente de respaldo (id «x…»), por los equipos y la fecha."""
        ids, gs = l.get("ids") or {}, self.games(l["sport"])
        g = gs.get(str(ids.get("eid"))) or {}
        if is_backup(ids.get("eid")) and not g.get("done") and " @ " in l.get("event", ""):
            a, h = l["event"].split(" @ ")
            at, hours = _t(l["when"]), 12 if l["sport"] == "MLB" else 30
            same = [r for r in gs.values() if r["home"] == h and r["away"] == a and abs(_t(r["date"]) - at) <= timedelta(hours=hours)]
            g = max(same, key=lambda r: bool(r.get("done")), default=g)
        return g

    def team(self, l) -> dict | None:
        g = self.game(l)
        return {"done": True, "hs": g["hs"], "as": g["as"]} if g.get("done") else None

    def box(self, sport, eid):
        import store
        b = self._get(sport + "_box", lambda: store.load(DATA / f"{sport.lower()}_box")[0])
        return (b or {}).get(str(eid))

    def lineup(self, eid) -> set | None:
        import espn
        return self._get(f"lineup_{eid}", lambda: espn.lineup(eid))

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
        if not div.startswith(("sdb.", "wiki.")) and net.healthy("ESPN") and datetime.now(timezone.utc) < when + timedelta(hours=6):
            return self._football_data(div, ids, when)   # ESPN lo dará en una de las próximas actualizaciones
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
                c = self._get("logos", lambda: read_json(DATA / "logos.json", {})) or {}
                out = [r.get(f"{s}_logo") or c.get(f"{ids.get('div')}|{ids[s]}") for s in ("home", "away")]
            elif sport == "NBA":
                out = [f"https://a.espncdn.com/i/teamlogos/nba/500/{t.lower()}.png" for t in l["event"].split(" @ ")]
            elif sport == "Tenis":   # en tenis, la foto de cada uno
                import photos
                out = photos.of(self.tennis(ids["tour"], ids["eid"])["pid"])
            else:
                g = self.game(l)
                out = [g.get("away_logo"), g.get("home_logo")]
            return out if any(out) else None
        except (OSError, *BAD):
            return None


def _nba_row(r: dict) -> dict:
    return {"done": True, "date": r["date"] + "T23:59Z", "home": r["home"], "away": r["away"], "hs": float(r["home_pts"]), "as": float(r["away_pts"])}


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
    r = R.football(ids) if sport == "Fútbol" else R.team(l)
    if t == "prop":
        b = R.box(sport, ids.get("eid"))
        if not b or not r:
            return None
        l["score"] = [_n(r["as"]), _n(r["hs"])]
        row = next((s for pid, n, tm, g, s in b["p"] if pid == sp["pid"]), None)
        if row is None:   # en la NFL puede haber jugado sin tocar el balón: hizo 0 y la casa no la anula
            who = R.lineup(ids["eid"]) if sport == "NFL" else ()
            if who is None or str(sp["pid"]) not in who:
                return None if who is None else "void"
            row = {}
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


def _source(l: dict) -> str:
    """De dónde sale el resultado de una selección."""
    div = str((l.get("ids") or {}).get("div"))
    return "TheSportsDB" if div.startswith("sdb.") else "Wikipedia" if div.startswith("wiki.") else "ESPN"


def _lost(l: dict, now: datetime) -> bool:
    """¿Se da por perdido el resultado? A los 4 días, si su fuente ha respondido después del partido y sigue sin traerlo en
    dos actualizaciones separadas; con la fuente caída se espera: anular una apuesta es para siempre."""
    at = _t(l["when"])
    if at + GIVE_UP < now:
        return True
    ok = net.last_ok(_source(l))
    if at + VOID_AFTER > now or not ok or ok < at + timedelta(days=1):
        return False
    first = l.setdefault("missing", now.isoformat(timespec="minutes"))
    return now - _t(first) > timedelta(hours=6)


def _settle_legs(e: dict, R: Results, now: datetime) -> None:
    """Todas las patas, también las de una combinada ya perdida: cada una tiene que enseñar cómo quedó."""
    for l in e["legs"]:
        late = _t(l["when"]) + VOID_AFTER < now
        if not late:
            _logos(l)
        if _t(l["when"]) > now or ("result" in l and ("score" in l or late)):
            continue
        r = safe(settle_leg, l, R)
        if "result" not in l and (r or _lost(l, now)):
            l["result"] = r or "void"
            l.pop("missing", None)


def settle(h: dict) -> int:
    R = results()
    now = datetime.now(timezone.utc)
    n = 0
    for e in h.values():
        safe(_settle_legs, e, R, now)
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


def _tier(e: dict, l: dict) -> int:
    """1 = mercado + modelo, 2 = solo modelo. Los registros de antes del 24-12-2026 no lo guardaban: las sugeridas y la de
    cuotas reales solo salen de picks con referencia de mercado, y las demás dejaron `src` o `mkt_prob`."""
    if l.get("tier"):
        return l["tier"]
    return 1 if e["kind"] in ("sugerida", "dia_cuotas") or l.get("mkt_prob") is not None or str(l.get("src")).startswith("mercado") else 2


def _house(e: dict) -> float | None:
    """Lo que pagaba 1xBet cuando salió; None si no se sabía. No el de después: al lado va la mínima de entonces, y si un equipo
    llega peor su cuota sube y parecería que alcanzaba."""
    return ((e.get("display") or {}).get("house") or {}).get("odds")


def _paid(es: list, kind: str) -> dict:
    """Una clase de registros cobrando lo que pagaba 1xBet de verdad, los días en que se sabía: días liquidados, unidades y lo
    que vuelve a la larga de cada una con ese precio y esa probabilidad (`back`), que dice algo mucho antes que el resultado."""
    es = [e for e in es if e["kind"] == kind and _house(e)]

    def one(e):
        return math.prod(d["house"] for d, l in zip(e["display"]["legs"], e["legs"]) if l["result"] == "won") - 1 if e["status"] == "won" else -1.0
    got = [u for e in es if e["status"] in ("won", "lost") and (u := safe(one, e)) is not None]
    back = [e["prob"] * _house(e) for e in es if e["status"] != "void"]
    return {"n": len(got), "units": round(sum(got), 4), "back": round(sum(back) / len(back), 4) if back else None}


def _slim(e: dict) -> dict:
    """Lo que la página necesita de un registro."""
    return ({k: e.get(k) for k in ("kind", "created", "day", "odds", "prob", "min_odds", "status", "profit", "odds_assumed", "warning")}
            | ({"house": o} if (o := _house(e)) else {})
            | {"legs": [{k: l.get(k) for k in ("sport", "event", "market", "pick", "odds", "when", "spec", "logos", *OUTCOME) if l.get(k) is not None}
                        | {"tier": _tier(e, l)} for l in e["legs"]]})


def _decided(e: dict) -> str:
    """Día (hora de Ecuador) en que se decidió: el del partido que la perdió o, si no, el del último. La hora de la
    liquidación no sirve: en los partidos de la noche ya es del día siguiente."""
    lost = [_t(l["when"]) for l in e["legs"] if e["status"] == "lost" and l.get("result") == "lost"]
    return (min(lost) if lost else max(_t(l["when"]) for l in e["legs"])).astimezone(ECUADOR).date().isoformat()


def calendar(h: dict) -> tuple[dict, dict]:
    """Para el calendario de la página, desde el primer día: {día: {tipo: [ganadas, perdidas, nulas, pendientes, unidades]}} y los
    registros completos de cada mes, que van en su propio archivo y se piden al tocar un día."""
    days, months = {}, {}

    def one(e):
        d, row = _decided(e), _slim(e)
        x = days.setdefault(d, {}).setdefault(e["kind"], [0, 0, 0, 0, 0.0])
        x[("won", "lost", "void", "pending").index(e["status"])] += 1
        x[4] = round(x[4] + (e.get("profit") or 0), 4)
        months.setdefault(d[:7], {}).setdefault(d, []).append(row)
    for e in sorted(h.values(), key=lambda e: e["created"]):
        if not e.get("repeat"):
            safe(one, e)
    return dict(sorted(days.items())), months


def _stats(es: list) -> dict:
    es = [e for e in es if not e.get("repeat")]

    def agg(es):
        st = [e for e in es if e["status"] in ("won", "lost")]
        won = sum(e["status"] == "won" for e in st)
        pnl = sum(e["profit"] for e in st)
        exp = sum(e["prob"] for e in st)
        return {"n": len(st), "won": won, "hit": round(won / len(st), 3) if st else None, "expected_hit": round(exp / len(st), 3) if st else None,
                "units": round(pnl, 4), "roi": round(pnl / len(st), 4) if st else None,
                "pending": sum(e["status"] == "pending" for e in es), "void": sum(e["status"] == "void" for e in es)}
    by_kind = {k: agg([e for e in es if e["kind"] == k]) for k in ("simple", "sugerida", "dia_cuotas", "dia_todos", "dia_varios", "simple_1x")}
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
    return {"total": agg(es), "by_kind": by_kind, "house": {k: _paid(es, k) for k in VERSUS},
            "by_sport": by_sport, "by_market": by_market, "by_consensus": by_cons, "curve": curve, "recent": [_slim(e) for e in recent]}


def run(value, parlays, dd, fresh=None, single=None) -> None:
    """Liquida, registra lo nuevo y fija en `dd` la combinada del día. `single`: la simple con la que se compara."""
    h = read_own(FILE)
    n = settle(h)
    record(h, value, parlays)
    lock_daily(h, dd, fresh)
    safe(_lock, h, "simple_1x", {"best": single})
    write_own(FILE, h, indent=0)
    s = summary(h)
    s["days"], months = calendar(h)
    for m, rows in months.items():
        write_json(SITE_DATA / f"historial-{m}.json", rows)
    write_json(SITE_DATA / "history.json", s)
    print(f"Historial: {len(h)} registros, {n} liquidados ahora, {s['total']['pending']} pendientes")


def keep_daily(dd: dict) -> None:
    """Si el Historial falló no se sabe qué combinada quedó fija hoy: sigue la que ya está publicada en la página."""
    now = datetime.now(timezone.utc)
    today = now.astimezone(ECUADOR).date().isoformat()
    old = read_json(SITE_DATA / "picks.json", {}).get("daily") or {}
    for new, was in ((dd, old), (dd["all"], old.get("all") or {}), (dd["multi"], old.get("multi") or {})):
        b = was.get("best") or {}
        if b.get("day") == today:
            _fix(new, b)
            new.update({"prev": was["prev"]} if was.get("prev") else {})
        elif new.get("best"):
            new["best"] = {**new["best"], "day": today, "locked": now.isoformat(timespec="minutes"), "status": "pending"}


# ------------------------------------------------------------------ resultados públicos (para «La aposté»)
EVENTS = DATA / "history" / "events.json"
KEEP_DAYS = 21


def prop_key(sp: dict) -> str:
    return f"{sp['pid']}|{sp['stat']}|{float(sp['line']):g}|{'mas' if sp['over'] else 'menos'}"


def _ek(vkey, when):
    return f"{vkey}|{str(when)[:16]}"


def track_events(nba, fut, extra, ten) -> None:
    """Guarda cada partido publicado (clave = la misma que usa la página) con lo necesario para buscar su resultado."""
    ev = read_own(EVENTS)
    for lab, d in [("NBA", nba)] + [((d or {}).get("label", sp.upper()), d) for sp, d in (extra or {}).items()]:
        for g in (d or {}).get("games", []):
            e = ev.setdefault(_ek(f"{lab}|{g['away']} @ {g['home']}", g["date"]), {"sport": lab, "when": g["date"], "ids": {}})
            if not e["ids"].get("eid") or is_backup(e["ids"]["eid"]):   # al volver ESPN, su id: con él se sigue en vivo
                e["ids"]["eid"] = g["event_id"]
    for m in (fut or {}).get("matches", []):
        ev.setdefault(_ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"]),
                      {"sport": "Fútbol", "when": m["kickoff"], "ids": {"div": m.get("div"), "home": m["home"], "away": m["away"], "when": m["kickoff"]}})
        if m.get("espn_id"):
            ev[_ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"])]["ids"]["eid"] = str(m["espn_id"])
    for m in (ten or {}).get("matches", []):
        ev.setdefault(_ek(f"Tenis|{m['p1']} vs {m['p2']}", m["date"]), {"sport": "Tenis", "when": m["date"], "ids": {"eid": m["id"], "tour": m["tour"]}})
    now = datetime.now(timezone.utc)
    R = results()

    def result(k: str, e: dict) -> dict | None:
        if e["sport"] == "Fútbol":
            return R.football(e["ids"])
        if e["sport"] == "Tenis":
            m = R.tennis(e["ids"].get("tour", "atp"), e["ids"]["eid"])
            return m and {"winner": m["winner"], "ret": bool(m.get("ret"))}
        return R.team({**e, "event": k.split("|")[1]})
    ev = {k: e for k, e in ev.items() if isinstance(e, dict) and (at := safe(_t, e.get("when"))) and at > now - timedelta(days=KEEP_DAYS)}
    for k, e in ev.items():
        # con resultado se vuelve a mirar unos días (las estadísticas llegan después del marcador y a veces la fuente lo
        # corrige); sin él, hasta el final: la fuente pudo estar caída
        if _t(e["when"]) > now or ("res" in e and _t(e["when"]) + VOID_AFTER < now):
            continue
        r = safe(result, k, e)
        if r:
            e["res"] = {k2: v for k2, v in r.items() if k2 != "done"}
    # Partidos en juego o por jugar: dónde pregunta la página el marcador sin esperar a la próxima actualización. Los que
    # acaban de terminar siguen un rato en la lista: de esos, el resultado
    live = {}
    for k, e in ev.items():
        if "res" in e:
            r = e["res"]
            if _t(e["when"]) > now - LISTED and r.get("hs") is not None and r.get("as") is not None and not r.get("et"):
                live[k] = ["fin", int(r["hs"]), int(r["as"])]
            continue
        if not now - VOID_AFTER < _t(e["when"]) < now + timedelta(hours=30):
            continue
        ids = e["ids"]
        if is_backup(ids.get("eid")):
            continue   # ESPN no conoce ese id
        if e["sport"] in US_PATH:
            live[k] = [US_PATH[e["sport"]], str(ids["eid"])]
        elif str(ids.get("div")).startswith("sdb."):
            r = safe(R.own_row, ids)
            if r:
                live[k] = ["sdb", str(r["id"])] + ([r["q"]] if r.get("q") else [])
        elif e["sport"] == "Fútbol":
            if not ids.get("eid"):
                r = safe(R.espn_row, ids, False)
                if r and not is_backup(r["id"]):
                    ids["eid"] = r["id"]
            if ids.get("eid"):
                live[k] = [f"soccer/{DIV_ESPN.get(ids['div'], ids['div'])}", str(ids["eid"])]
    write_json(SITE_DATA / "live.json", live)
    write_own(EVENTS, ev)
    out = {k: e["res"] for k, e in ev.items() if "res" in e}
    # Apuestas de jugadores de las combinadas publicadas: su resultado, para que «Mis apuestas» también las liquide
    for e in read_own(FILE).values():
        for l in e["legs"]:
            sp = l.get("spec") or {}
            if sp.get("t") == "prop" and l.get("result") and _t(l["when"]) > now - timedelta(days=KEEP_DAYS):
                k = _ek(f"{l['sport']}|{l['event']}", l["when"])
                out[k] = {**out.get(k, {}), "props": {**out.get(k, {}).get("props", {}), prop_key(sp): l["result"]}}
    write_json(SITE_DATA / "results.json", {"updated": now.isoformat(timespec="minutes"), "results": out})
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
    tr = read_own(TRACK)
    now = datetime.now(timezone.utc)
    for k, r in _preds(nba, fut, extra, ten).items():
        if _t(r["when"]) > now and "y" not in tr.get(k, {}):
            r["pred"] = {n: [None if x is None else round(float(x), 3) for x in v] for n, v in r["pred"].items()}
            tr[k] = r
    ev = read_own(EVENTS)
    for k, r in tr.items():
        if k not in ev or "res" not in ev[k]:
            continue   # los que ya tenían resultado se repasan: la fuente pudo corregirlo
        r["y"] = {n: _outcome(r, n, ev[k]["res"]) for n in r["pred"]}
    tr = {k: r for k, r in tr.items() if "y" in r or _t(r["when"]) + timedelta(days=KEEP_DAYS) > now}
    write_own(TRACK, tr)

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
    write_json(SITE_DATA / "tracking.json", {"updated": now.isoformat(timespec="minutes"), "since": since, "n_events": sum("y" in r for r in cur),
                                             "pending": sum("y" not in r and _t(r["when"]) + VOID_AFTER > now for r in cur), "markets": rows, "reliability": rel})
    print(f"Seguimiento del modelo: {sum('y' in r for r in cur)} partidos liquidados, {len(allp)} predicciones")
