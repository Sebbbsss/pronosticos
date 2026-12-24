"""Cuánto paga 1xBet por la combinada del día de «Todos los mercados», la que se juega.

De las casas que se usan es la única que está en The Odds API. El ganador y la línea principal de goles llegan con las cuotas
de cada liga (odds_api.update). La doble oportunidad, las otras líneas de goles y «no marcan ambos» se preguntan partido a
partido, a un crédito por mercado. No hay precio para «Marca el X», córners, tarjetas ni jugadores, ni para las ligas pequeñas.

Por qué se elige por precio: 1xBet cobra de 1.5% a 2.6% de margen en las cinco ligas grandes y de 5% a 7% en las demás. Con la
misma probabilidad de acertar, los 49 pares con precio del 26-12-2026 devolvían a la larga de 0.87 a 0.95 por unidad apostada:
el mejor pierde 5 de cada 100 y el del medio 9. A la mínima (1.03) no llegaba ninguno, y así será la mayoría de los días.

Un precio solo se puede juzgar con la probabilidad de ese mismo momento: si un equipo pierde a un titular su cuota sube, y con
la probabilidad de antes parecería que la casa paga de más. Por eso los dos tienen que ser de la misma tanda (SYNC).

La combinada sale a las 06:43 y las cuotas de una liga no se repiten hasta seis horas después, así que las de sus partidos se
piden otra vez poco antes de que empiece el primero (LAST), aunque se pase del reparto del día: son 6 créditos como mucho.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import net
import odds_api
from common import DATA, intact, read_json, safe, when, write_json

KEY, NAME = "onexbet", "1xBet"
FILE = DATA / "odds" / "casa" / "onexbet.json"   # en su carpeta: data/odds/*.json son las cuotas de cada liga
OLD = timedelta(hours=15)   # un precio de hace más ya no dice nada
SYNC = timedelta(minutes=80)   # entre el precio de 1xBet y las cuotas de las que sale la probabilidad
LAST = timedelta(minutes=90)   # con una actualización por hora, siempre cae al menos una dentro. Más que SYNC: también se pregunta otra vez
ASK = {"double_chance": "double_chance", "totals": "alternate_totals", "btts": "btts"}   # lo que se pregunta partido a partido
# Las otras líneas de goles solo las tiene donde menos cobra: 3 de 3 partidos de la Premier League y 0 de 19 de las demás
LINES = 1.04
MAX_CALLS = 25   # consultas por actualización: cada una tarda un cuarto de segundo y la fuente tiene su tope de tiempo (net.py)


def _market(l: dict, e: dict) -> tuple[str, set, float | None] | None:
    """Cómo se llama en The Odds API lo que pide una selección: (mercado, nombres del resultado, línea)."""
    s, h, a = l["spec"], e["home_team"], e["away_team"]
    t, k = s["t"], s.get("k")
    if t == "ml" and l["sport"] != "NHL":   # en hockey 1xBet paga a los 60 minutos y el ganador de la página cuenta la prórroga
        return "h2h", {h if s["side"] == "home" else a}, None
    if t == "res" and k in ("1", "2"):
        return "h2h", {h if k == "1" else a}, None
    if t == "res" and k in ("1X", "X2", "12"):
        x, y = {"1X": (h, "Draw"), "X2": (a, "Draw"), "12": (h, a)}[k]
        return "double_chance", {f"{x} or {y}", f"{y} or {x}"}, None
    if t == "ou" and s["stat"] == "goals" and s["side"] == "total":
        return "totals", {"Over" if s["over"] else "Under"}, s["line"]
    if t == "score" and k == "nbtts":
        return "btts", {"No"}, None
    return None


def _row(r: dict) -> dict:
    """Un partido preguntado antes, solo si está entero."""
    def clean(at, outs):
        return [when(at).isoformat(timespec="minutes"), [{"name": o["name"], "price": o["price"], "point": o.get("point")} for o in outs]]
    return {"start": when(r["start"]).isoformat(), "markets": {k: clean(*v) for k, v in r["markets"].items()}}


class Prices:
    """Lo que paga 1xBet por cada selección, con lo que ya está guardado y lo que se pregunte en esta actualización."""

    def __init__(self, nba: dict | None, extra: dict | None):
        self.now, self.evts = datetime.now(timezone.utc), [e for e in odds_api._events() if e.get("id") and safe(when, e["_at"])]
        self.names = {(lab, str(g["event_id"])): (g.get("home_name") or g["home"], g.get("away_name") or g["away"])
                      for lab, d in (("NBA", nba), *((k.upper(), v) for k, v in (extra or {}).items())) for g in (d or {}).get("games", [])}
        saved = {i: safe(_row, r) for i, r in intact(read_json(FILE, {"events": {}})["events"], "start", "markets").items()}
        self.asked = {i: r for i, r in saved.items() if r and when(r["start"]) > self.now}
        self.found: dict = {}

    def _event(self, l: dict) -> dict | None:
        """El partido de una selección entre los que trae The Odds API."""
        k = (l["sport"], l["event"], str(l["when"]))
        if k not in self.found:
            self.found[k] = safe(self._find, l)
        return self.found[k]

    def _find(self, l: dict) -> dict | None:
        if l["sport"] == "Fútbol":
            kind, pair = "soccer", (l["ids"]["home"], l["ids"]["away"])
        else:
            kind, pair = odds_api.SPORT_KEY[l["sport"].lower()], self.names.get((l["sport"], str(l["ids"]["eid"])))
        return pair and odds_api.find([e for e in self.evts if str(e.get("sport_key")).startswith(kind)], *pair, l["when"])

    def has(self, l: dict) -> bool:
        """¿Está el partido y es de un mercado que 1xBet puede tener?"""
        e = self._event(l)
        return bool(e and safe(_market, l, e))

    def open(self, legs: list[dict]) -> bool:
        """¿Siguen sin empezar todos sus partidos y puede tener 1xBet el precio de todos? Si falta uno, el otro no dice nada."""
        return all(when(l["when"]) > self.now and self.has(l) for l in legs)

    def late(self, legs: list[dict]) -> set:
        """Ligas de una combinada que toca pedir otra vez: empieza pronto y sus cuotas ya tienen un rato."""
        if not self.open(legs) or min(when(l["when"]) for l in legs) - self.now > LAST:
            return set()
        return {e["sport_key"] for e in map(self._event, legs) if self.now - when(e["_at"]) > LAST}

    def _quotes(self, e: dict) -> list[tuple[str, str, list]]:
        """[(mercado, hora, resultados)] de 1xBet en un partido."""
        b = next((b for b in e["bookmakers"] if b["key"] == KEY), {"markets": []})
        got = [(m["key"], e["_at"], m["outcomes"]) for m in b["markets"]]
        got += [(k, at, outs) for k, (at, outs) in self.asked.get(e["id"], {"markets": {}})["markets"].items()
                if abs(when(at) - when(e["_at"])) <= SYNC]
        return [q for q in got if self.now - when(q[1]) <= OLD]

    def of(self, l: dict) -> tuple[float, str] | None:
        """(cuota, hora en que se miró) de una selección; None si no se sabe."""
        return safe(self._of, l)

    def _of(self, l: dict) -> tuple[float, str] | None:
        e = self._event(l)
        w = e and _market(l, e)
        if not w:
            return None
        key, names, line = w
        got = []
        for k, at, outs in self._quotes(e):
            # el ganador es a tres resultados en fútbol y a dos en los demás: si no, es otro mercado (sin contar la prórroga)
            if k in (key, ASK.get(key)) and (k != "h2h" or any(o["name"] == "Draw" for o in outs) == (l["sport"] == "Fútbol")):
                got += [(at, o["price"]) for o in outs if o["name"] in names and o.get("point") == line]
        if not got:
            return None
        at, odds = max(got)
        return (odds, at) if odds * l["prob"] <= 1 + odds_api.MAX_EDGE else None   # más que eso es otro mercado o un error

    def put(self, c: dict) -> None:
        """Deja en una combinada lo que paga 1xBet por cada selección y por todas juntas (None si falta alguna)."""
        got = [self.of(l) for l in c["legs"]]
        for l, p in zip(c["legs"], got):
            l["house"] = p[0] if p else None
        c["house"] = {"name": NAME, "odds": None}
        if all(got):
            c["house"].update(odds=round(math.prod(p[0] for p in got), 2), at=min(p[1] for p in got))

    def _margin(self, e: dict) -> float | None:
        """Lo que cobra en el ganador de ese partido (en la doble oportunidad cobra parecido); None si no lo tiene."""
        h = next((outs for k, _, outs in self._quotes(e) if k == "h2h"), [])
        return sum(1 / o["price"] for o in h) if len(h) > 1 else None

    def ask(self, legs: list[dict], least: int = 0) -> None:
        """Pregunta lo que falta para estas selecciones, primero en los partidos donde menos margen cobra, con los créditos
        que quedan para hoy (`least`: con estos aunque hoy ya no queden)."""
        need: dict = {}
        for l in legs:
            e = self._event(l)
            w = e and safe(_market, l, e)
            mg = w and self._margin(e)
            if not mg or w[0] not in ASK or self.now - when(e["_at"]) > SYNC or (w[0] == "totals" and mg > LINES) or self.of(l):
                continue
            if ASK[w[0]] not in {k for k, _, _ in self._quotes(e)}:   # si ya se preguntó y no lo tiene, no se repite
                need.setdefault(e["id"], (mg, e, set()))[2].add(ASK[w[0]])
        left = first = min(odds_api.ASK_MAX, odds_api.credits(least))
        n, remaining = 0, None
        for _, e, mks in sorted(need.values(), key=lambda x: x[0])[:MAX_CALLS]:
            if left < 1:
                break
            mks = sorted(mks)[:left]
            try:
                body, r = net.fetch(f"{odds_api.BASE}/sports/{e['sport_key']}/events/{e['id']}/odds", full=True,
                                    params={"apiKey": odds_api._key(), "bookmakers": KEY, "markets": ",".join(mks), "oddsFormat": "decimal"})
            except net.Down:
                break
            n += 1
            cost, rem = (odds_api.header(r, f"x-requests-{x}") for x in ("last", "remaining"))
            left -= len(mks) if cost is None else cost
            remaining = rem if rem is not None else remaining
            got = safe(odds_api._event, {**e, **(body or {})}) or {"bookmakers": []}
            outs = {m["key"]: m["outcomes"] for b in got["bookmakers"] if b["key"] == KEY for m in b["markets"]}
            at = self.now.isoformat(timespec="minutes")
            row = self.asked.setdefault(e["id"], {"start": e["commence_time"], "markets": {}})
            row["markets"].update({k: [at, outs.get(k, [])] for k in mks})
        if n:
            odds_api.charge(first - left, remaining)
        write_json(FILE, {"events": self.asked})
        print(f"1xBet: {n} partidos preguntados aparte ({first - left} créditos)")


def prices(nba: dict | None, fut: dict | None, extra: dict | None, fixed: dict | None = None) -> Prices:
    """Si la combinada de hoy ya salió (`fixed`) solo se renueva su precio, mientras no empiece; si no, el de todas las
    selecciones entre las que se va a elegir."""
    import daily
    p = Prices(nba, extra)
    if not fixed:
        p.ask(daily.all_legs(nba, fut, extra))
    elif p.open(legs := fixed["display"]["legs"]):
        p.ask(legs, least=len(legs))
    return p
